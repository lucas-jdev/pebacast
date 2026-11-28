"""Etapas mecânicas da pipeline: voz, montagem e publicação.

Roda no GitHub Actions depois do push da rotina do roteirista. Antes de gastar qualquer
chamada de TTS, valida o roteiro de novo: a rotina não é a fonte de verdade da aprovação.

    python -m podcast.publicacao --site _site publicar --repo dono/repo
    python -m podcast.publicacao --site _site feed
"""

import argparse
import json
import logging
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any, Protocol
from xml.etree import ElementTree as ET

from podcast.audio import Audio, Vinheta, duracao_mp3, exportar_mp3
from podcast.avisos import Aviso, IncidentesDeAvisos, encaminhar_avisos
from podcast.curriculo import Saga
from podcast.dominio import Fala, Persona
from podcast.espera_de_cota import IncidentesDeCota, RegistroDeEspera, encerrar_espera, marcar_espera
from podcast.indexacao import escrever_chave
from podcast.personas import carregar_personas
from podcast.pronuncia import aplicar_pronuncias, carregar_pronuncias
from podcast.qualidade_audio import IncidentesDeAudio, Laudo, Limites, RegistroDeIncidentes, avaliar, medir
from podcast.qualidade_pronuncia import IncidentesDePronuncia, LaudoDePronuncia, QaDePronuncia
from podcast.qualidade_texto import IncidentesDeTexto, LaudoDeTexto, QaDeTexto
from podcast.qualidade_voz import REFERENCIA, IncidentesDeVoz, LaudoDeVoz, QaDeVoz, a_regravar
from podcast.roteiro import Projeto, regras_para
from podcast.site import caminho_do_episodio, escrever_pagina, nome_nos_apps
from podcast.tts.provedor import CotaDiariaEsgotada, RequisicaoRecusada, TtsProvider
from podcast.validacao import ESPERA_DE_COTA, NOTICIA, PASTA_REVISOES, PUBLICACAO, ROTEIRO, validar_episodio

log = logging.getLogger(__name__)

ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"
ATOM = "http://www.w3.org/2005/Atom"
PODCAST = "https://podcastindex.org/namespace/1.0"
ARQUIVO_FEED = "feed.xml"
# As show notes abrem com o mesmo aviso que o áudio fala (#112), lido de `roteiro.aviso_ia`.
# Esta frase só vale para uma config sem os textos fixos.
AVISO_IA_SEM_TEXTOS_FIXOS = ("Conteúdo gerado por inteligência artificial, com fontes escolhidas à mão e "
                             "afirmações revisadas por uma segunda IA.")


class AudioStorage(Protocol):
    def publicar(self, episodio_id: str, titulo: str, arquivo: Path) -> str:
        """Publica o arquivo e devolve a URL pública e estável do áudio."""
        ...


@dataclass(frozen=True)
class GitHubReleases:
    """Um release por episódio, com o MP3 como asset (ADR 0002)."""

    repositorio: str
    executar: Callable[..., subprocess.CompletedProcess] = subprocess.run

    def publicar(self, episodio_id: str, titulo: str, arquivo: Path) -> str:
        tag = self._tag(episodio_id)
        ja_existe = self.executar(["gh", "release", "view", tag, *self._repo], capture_output=True).returncode == 0
        if ja_existe:
            # Republicação do mesmo episódio: a URL e o GUID continuam os mesmos.
            return self.anexar(episodio_id, arquivo)
        self.executar(
            ["gh", "release", "create", tag, str(arquivo), "--title", titulo,
             "--notes", f"Áudio do episódio {episodio_id}.", *self._repo],
            check=True,
        )
        return self._url(episodio_id, arquivo.name)

    def anexar(self, episodio_id: str, arquivo: Path) -> str:
        """Sobe o arquivo no release do episódio, substituindo o asset de mesmo nome."""
        self.executar(["gh", "release", "upload", self._tag(episodio_id), str(arquivo), "--clobber", *self._repo], check=True)
        return self._url(episodio_id, arquivo.name)

    def baixar(self, episodio_id: str, nome: str, pasta: Path) -> Path:
        pasta.mkdir(parents=True, exist_ok=True)
        self.executar(
            ["gh", "release", "download", self._tag(episodio_id), "--pattern", nome,
             "--dir", str(pasta), "--clobber", *self._repo],
            check=True,
        )
        return pasta / nome

    def remover(self, episodio_id: str, nome: str) -> None:
        self.executar(["gh", "release", "delete-asset", self._tag(episodio_id), nome, "--yes", *self._repo], check=True)

    @property
    def _repo(self) -> list[str]:
        return ["--repo", self.repositorio]

    @staticmethod
    def _tag(episodio_id: str) -> str:
        return f"episodio-{episodio_id}"

    def _url(self, episodio_id: str, nome: str) -> str:
        return f"https://github.com/{self.repositorio}/releases/download/{self._tag(episodio_id)}/{nome}"


@dataclass(frozen=True)
class Resultado:
    publicados: list[str]
    reprovados: dict[str, list[str]]
    avisos: list[Aviso]
    qualidade: dict[str, Laudo] = field(default_factory=dict)
    aguardando: list[str] = field(default_factory=list)
    texto: dict[str, LaudoDeTexto] = field(default_factory=dict)
    # Fora dos avisos de propósito: 503 da transcrição é comum e abriria issue demais. Fica no resumo e no ::warning::.
    texto_nao_rodou: dict[str, str] = field(default_factory=dict)
    pronuncia: dict[str, LaudoDePronuncia] = field(default_factory=dict)
    # Fora dos avisos pelo mesmo motivo do texto.
    pronuncia_nao_rodou: dict[str, str] = field(default_factory=dict)
    voz: dict[str, LaudoDeVoz] = field(default_factory=dict)
    voz_nao_rodou: dict[str, str] = field(default_factory=dict)
    # Modo regravar do QA de voz (ADR 0012): no máximo um id, que o publicar.yml manda para o regravar.yml.
    regravar_automatico: list[str] = field(default_factory=list)


def episodios_pendentes(projeto: Projeto) -> list[str]:
    """Pastas com roteiro e sem publicação: aprovadas, a publicar, ou reprovadas, a reportar."""
    if not projeto.episodios.is_dir():
        return []
    return sorted(
        pasta.name
        for pasta in projeto.episodios.iterdir()
        if (pasta / ROTEIRO).exists() and not (pasta / PUBLICACAO).exists()
    )


def episodios_aguardando_cota(projeto: Projeto) -> list[str]:
    """O que o agendamento diário existe para resolver (ADR 0011): episódio que espera a cota e não saiu.

    Um roteiro reprovado parado na pasta fica de fora: tentar de novo todo dia só repetiria o comentário
    na issue dele e publicaria o site sem nada novo.
    """
    if not projeto.episodios.is_dir():
        return []
    return sorted(
        pasta.name
        for pasta in projeto.episodios.iterdir()
        if (pasta / ESPERA_DE_COTA).exists() and not (pasta / PUBLICACAO).exists()
    )


def saga_do_episodio(sagas: Mapping[str, Saga], episodio_id: str) -> Saga | None:
    return next((saga for saga in sagas.values() if any(e.id == episodio_id for e in saga.episodios)), None)


def falas_do_episodio(pasta: Path, personas: Mapping[str, Persona], config_tts: Mapping[str, Any]) -> list[Fala]:
    """As falas do roteiro, já com o dicionário de pronúncia aplicado."""
    return aplicar_pronuncias(carregar_falas(_ler_json(pasta / ROTEIRO), personas), carregar_pronuncias(config_tts))


def medir_mp3(mp3: Path) -> dict[str, int]:
    return {"tamanho_bytes": mp3.stat().st_size, "duracao_segundos": round(duracao_mp3(mp3))}


def carregar_falas(roteiro: Mapping[str, Any], personas: Mapping[str, Persona]) -> list[Fala]:
    return [
        Fala(persona=personas[fala["persona"]], texto=fala["texto"], estilo=fala.get("estilo"))
        for fala in roteiro["falas"]
    ]


def sintetizar_com_fallback(
    falas: Sequence[Fala],
    criar_principal: Callable[[], TtsProvider],
    criar_fallback: Callable[[], TtsProvider],
) -> tuple[Audio, str, str | None]:
    """Devolve o áudio, o provedor usado e, se houve fallback, o erro do principal."""
    try:
        principal = criar_principal()
        return principal.sintetizar(falas), principal.nome, None
    except (RequisicaoRecusada, CotaDiariaEsgotada):
        raise
    except Exception as erro:
        log.exception("Provedor principal falhou; usando o fallback.")
        fallback = criar_fallback()
        return fallback.sintetizar(falas), fallback.nome, f"{type(erro).__name__}: {erro}"


def carregar_vinheta(projeto: Projeto, config_audio: Mapping[str, Any]) -> tuple[Vinheta | None, str | None]:
    """Devolve a vinheta configurada ou, se o arquivo decifrado não estiver lá, um aviso."""
    dados = config_audio.get("vinheta")
    if not dados:
        return None, None
    arquivo = projeto.raiz / dados["arquivo"]
    if not arquivo.exists():
        return None, f"vinheta configurada, mas {dados['arquivo']} não existe (o secret VINHETA_SENHA está definido?)"
    return Vinheta.de_config(arquivo, dados), None


def publicar_pendentes(
    projeto: Projeto,
    storage: AudioStorage,
    criar_provedor: Callable[[str], TtsProvider],
    trabalho: Path,
    agora: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    incidentes: RegistroDeIncidentes | None = None,
    esperas: RegistroDeEspera | None = None,
    qa_texto: QaDeTexto | None = None,
    qa_pronuncia: QaDePronuncia | None = None,
    qa_voz: QaDeVoz | None = None,
) -> Resultado:
    config = projeto.config()
    personas = carregar_personas(projeto.raiz / "curriculum" / "personas")
    sagas = projeto.sagas()
    publicados, reprovados, avisos, qualidade, aguardando = [], {}, [], {}, []
    texto, texto_nao_rodou = {}, {}
    pronuncia, pronuncia_nao_rodou = {}, {}
    voz, voz_nao_rodou = {}, {}

    for episodio_id in episodios_pendentes(projeto):
        saga = saga_do_episodio(sagas, episodio_id)
        if saga is None:
            reprovados[episodio_id] = ["a pasta não corresponde a nenhum episódio do currículo"]
            continue
        pasta = projeto.episodios / episodio_id
        problemas = validar_episodio(pasta, regras_para(projeto, saga, episodio_id))
        if problemas:
            reprovados[episodio_id] = problemas
            continue

        falas = falas_do_episodio(pasta, personas, config["tts"])
        try:
            audio, provedor, erro_principal = sintetizar_com_fallback(
                falas,
                lambda: criar_provedor(config["tts"]["principal"]),
                lambda: criar_provedor(config["tts"]["fallback"]),
            )
        except RequisicaoRecusada as erro:
            reprovados[episodio_id] = [f"o TTS principal recusou o pedido (configuração?): {erro}"]
            continue
        except CotaDiariaEsgotada as erro:
            # Voz ruim fica para sempre no feed; um dia de atraso some no dia seguinte (ADR 0011).
            marcar_espera(pasta, agora())
            aguardando.append(episodio_id)
            if esperas is not None:
                motivo = str(erro)
                _avisar_sem_segurar(avisos, episodio_id, "a issue da cota esgotada não foi aberta",
                                    lambda: esperas.registrar(episodio_id, motivo))
            continue
        if erro_principal:
            avisos.append(Aviso(episodio_id, f"sintetizado com o fallback {provedor}. Erro do principal: {erro_principal}",
                                fallback=True))

        vinheta, aviso_vinheta = carregar_vinheta(projeto, config["audio"])
        if aviso_vinheta:
            avisos.append(Aviso(episodio_id, f"publicado sem vinheta. {aviso_vinheta}"))

        mp3 = trabalho / f"pebacast-{episodio_id}.mp3"
        trechos = exportar_mp3(audio, mp3, config["audio"]["bitrate_kbps"], vinheta=vinheta)
        episodio = saga.episodio(episodio_id)
        url = storage.publicar(episodio_id, episodio.titulo, mp3)

        publicacao = {
            "guid": f"pebacast-{episodio_id}",
            "url_audio": url,
            **medir_mp3(mp3),
            "publicado_em": agora().isoformat(timespec="seconds"),
            "tts": {"provedor": provedor, "fallback": erro_principal is not None},
            "vinheta": vinheta is not None,
        }
        (pasta / PUBLICACAO).write_text(json.dumps(publicacao, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        publicados.append(episodio_id)
        if encerrar_espera(pasta) and esperas is not None:
            _avisar_sem_segurar(avisos, episodio_id, "a issue da cota esgotada não foi fechada",
                                lambda: esperas.resolver(episodio_id))

        # Depois de publicar: o QA não segura o episódio, nem quando ele próprio quebra.
        try:
            limites = Limites.de_config(config["audio"])
            qualidade[episodio_id] = avaliar(medir(mp3, trechos, limites), limites)
            if incidentes is not None:
                incidentes.registrar(episodio_id, qualidade[episodio_id])
        except Exception as erro:
            log.exception("O QA do áudio de %s falhou.", episodio_id)
            avisos.append(Aviso(episodio_id, f"publicado, mas o QA do áudio não rodou até o fim. {type(erro).__name__}: {erro}"))

        # Os dois QAs leem o roteiro original: o de pronúncia procura o termo antes da grafia trocada.
        def originais() -> list[Fala]:
            return carregar_falas(_ler_json(pasta / ROTEIRO), personas)

        if qa_texto is not None:
            _rodar_qa_sem_segurar("texto", episodio_id, texto, texto_nao_rodou,
                                  lambda: qa_texto.rodar(episodio_id, mp3, trechos, originais()))
        if qa_pronuncia is not None:
            _rodar_qa_sem_segurar("pronúncia", episodio_id, pronuncia, pronuncia_nao_rodou,
                                  lambda: qa_pronuncia.rodar(episodio_id, mp3, trechos, originais()))
        if qa_voz is not None:
            # As falas que foram ao TTS, com a pronúncia: o tamanho de cada turno guia a separação.
            _rodar_qa_sem_segurar("voz", episodio_id, voz, voz_nao_rodou,
                                  lambda: qa_voz.rodar(episodio_id, mp3, trechos, falas, fallback=erro_principal is not None))

    regravar = a_regravar(qa_voz.modo, publicados, aguardando, voz) if qa_voz is not None else []
    return Resultado(publicados, reprovados, avisos, qualidade, aguardando, texto, texto_nao_rodou,
                     pronuncia, pronuncia_nao_rodou, voz, voz_nao_rodou, regravar)


def _rodar_qa_sem_segurar(nome: str, episodio_id: str, laudos: dict[str, Any], nao_rodou: dict[str, str],
                          rodar: Callable[[], Any]) -> None:
    """Roda um QA que depende de modelo externo; se ele quebrar, o motivo vai para o resumo, não para os avisos."""
    try:
        if (laudo := rodar()) is not None:
            laudos[episodio_id] = laudo
    except Exception as erro:
        log.exception("O QA de %s de %s não rodou.", nome, episodio_id)
        nao_rodou[episodio_id] = f"QA de {nome} não rodou. {type(erro).__name__}: {erro}"


def _avisar_sem_segurar(avisos: list[Aviso], episodio_id: str, falha: str, acao: Callable[[], object]) -> None:
    """Roda uma ação acessória da publicação; se ela quebrar, vira aviso e a publicação segue."""
    try:
        acao()
    except Exception as erro:
        log.exception("%s: %s.", episodio_id, falha)
        avisos.append(Aviso(episodio_id, f"{falha}. {type(erro).__name__}: {erro}"))


# Vai no fim da descrição do canal enquanto site.beta estiver ligado: quem acha o feed num app também fica sabendo.
AVISO_BETA = "Em beta: o formato, as vozes e o visual ainda podem mudar."


def _descricao_do_canal(config: Mapping[str, Any]) -> str:
    descricao = " ".join(config["feed"]["descricao"].split())
    return f"{descricao} {AVISO_BETA}" if (config.get("site") or {}).get("beta") else descricao


def gerar_feed(projeto: Projeto) -> str:
    config = projeto.config()
    meta = config["feed"]
    url_site = meta["url_site"].rstrip("/") + "/"
    url_feed = url_site + ARQUIVO_FEED
    url_capa = url_site + meta["capa"]

    ET.register_namespace("itunes", ITUNES)
    ET.register_namespace("atom", ATOM)
    ET.register_namespace("podcast", PODCAST)
    rss = ET.Element("rss", {"version": "2.0"})
    canal = ET.SubElement(rss, "channel")
    _sub(canal, "title", nome_nos_apps(meta))
    _sub(canal, "link", url_site)
    _sub(canal, "description", _descricao_do_canal(config))
    _sub(canal, "language", meta["idioma"])
    _sub(canal, "copyright", f"{meta['autor']}, {meta['licenca']}")
    ET.SubElement(canal, f"{{{ATOM}}}link", {"href": url_feed, "rel": "self", "type": "application/rss+xml"})
    imagem = ET.SubElement(canal, "image")
    _sub(imagem, "url", url_capa)
    _sub(imagem, "title", nome_nos_apps(meta))
    _sub(imagem, "link", url_site)
    _sub(canal, f"{{{ITUNES}}}author", meta["autor"])
    dono = ET.SubElement(canal, f"{{{ITUNES}}}owner")
    _sub(dono, f"{{{ITUNES}}}name", meta["autor"])
    _sub(dono, f"{{{ITUNES}}}email", meta["email_dono"])
    ET.SubElement(canal, f"{{{ITUNES}}}image", {"href": url_capa})
    _sub(canal, f"{{{ITUNES}}}explicit", "false")
    ET.SubElement(canal, f"{{{ITUNES}}}category", {"text": meta["categoria"]})
    _sub(canal, f"{{{ITUNES}}}type", "episodic")
    if meta.get("guid"):
        _sub(canal, f"{{{PODCAST}}}guid", meta["guid"])
    _sub(canal, f"{{{PODCAST}}}locked", "yes").set("owner", meta["email_dono"])

    itens = sorted(_episodios_publicados(projeto), key=lambda item: item["publicacao"]["publicado_em"], reverse=True)
    for item in itens:
        _adicionar_item(canal, item, url_site)

    ET.indent(rss)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="unicode") + "\n"


def escrever_site(projeto: Projeto, site: Path) -> None:
    site.mkdir(parents=True, exist_ok=True)
    (site / ARQUIVO_FEED).write_text(gerar_feed(projeto), encoding="utf-8")
    escrever_pagina(projeto, site, ARQUIVO_FEED)
    escrever_chave(projeto.config(), site)


def show_notes(episodio: Mapping[str, Any], roteiro: Mapping[str, Any], noticia: Mapping[str, Any],
               revisoes: Sequence[Mapping[str, Any]], url_do_episodio: str, aviso_ia: str,
               credito_vinheta: str | None = None) -> str:
    linhas = [
        aviso_ia,
        "",
        # O áudio termina pedindo retorno "pelo link na descrição" (#112): é este.
        f"Vote e deixe um recado: {url_do_episodio}",
        "",
        "Objetivos:",
        *[f"- {objetivo}" for objetivo in episodio.get("objetivos", [])],
        "",
    ]
    if noticia.get("tipo") == "noticia":
        linhas += [f"Notícia: {noticia['titulo']} ({noticia['fonte']}, {noticia['data']}) {noticia['url']}", ""]
    else:
        linhas += ["Caso usado no episódio: cenário hipotético.", ""]
    linhas += [f"Desafio: {roteiro['desafio']}", "", "Fontes:", *[f"- {fonte}" for fonte in roteiro["fontes"]], ""]

    ultima = revisoes[-1] if revisoes else {"afirmacoes": []}
    linhas.append(
        f"Revisão: {len(ultima['afirmacoes'])} afirmações verificadas, "
        f"aprovado na revisão {len(revisoes)}."
    )
    if credito_vinheta:
        linhas += ["", credito_vinheta]
    return "\n".join(linhas)


def _episodios_publicados(projeto: Projeto) -> list[dict[str, Any]]:
    config = projeto.config()
    credito = (config["audio"].get("vinheta") or {}).get("credito")
    aviso_ia = (config.get("roteiro") or {}).get("aviso_ia", AVISO_IA_SEM_TEXTOS_FIXOS)
    itens = []
    for saga in projeto.sagas().values():
        for episodio in saga.episodios:
            pasta = projeto.episodios / episodio.id
            if not (pasta / PUBLICACAO).exists():
                continue
            publicacao = _ler_json(pasta / PUBLICACAO)
            revisoes = sorted((pasta / PASTA_REVISOES).glob("*.json"), key=lambda a: int(a.stem))
            itens.append({
                "episodio": episodio.dados,
                "rotulo": saga.rotulo_do(episodio.id),
                "publicacao": publicacao,
                "notas": show_notes(
                    episodio.dados,
                    _ler_json(pasta / ROTEIRO),
                    _ler_json(pasta / NOTICIA),
                    [_ler_json(arquivo) for arquivo in revisoes],
                    config["feed"]["url_site"] + caminho_do_episodio(episodio.id),
                    aviso_ia,
                    credito if publicacao.get("vinheta") else None,
                ),
            })
    return itens


def _adicionar_item(canal: ET.Element, item: Mapping[str, Any], url_site: str) -> None:
    episodio, publicacao = item["episodio"], item["publicacao"]
    no = ET.SubElement(canal, "item")
    _sub(no, "title", f"{item['rotulo']} — {episodio['titulo']}")
    # Apps e diretórios de podcast mostram este link como "página do episódio".
    _sub(no, "link", url_site + caminho_do_episodio(episodio["id"]))
    _sub(no, "description", item["notas"])
    ET.SubElement(no, "guid", {"isPermaLink": "false"}).text = publicacao["guid"]
    _sub(no, "pubDate", format_datetime(datetime.fromisoformat(publicacao["publicado_em"])))
    ET.SubElement(no, "enclosure", {
        "url": publicacao["url_audio"],
        "length": str(publicacao["tamanho_bytes"]),
        "type": "audio/mpeg",
    })
    _sub(no, f"{{{ITUNES}}}duration", str(publicacao["duracao_segundos"]))
    _sub(no, f"{{{ITUNES}}}explicit", "false")


def _sub(pai: ET.Element, tag: str, texto: str) -> ET.Element:
    no = ET.SubElement(pai, tag)
    no.text = texto
    return no


def _ler_json(arquivo: Path) -> Any:
    return json.loads(arquivo.read_text(encoding="utf-8"))


def resumo_da_qualidade(resultado: Resultado) -> str:
    """O QA do áudio, o de texto, o de pronúncia e o de voz de cada episódio, para o resumo da execução no Actions."""
    partes = [laudo.markdown(f"Qualidade do áudio do {episodio_id}") for episodio_id, laudo in resultado.qualidade.items()]
    partes += [laudo.markdown(f"Texto do {episodio_id}") for episodio_id, laudo in resultado.texto.items()]
    partes += [f"### Texto do {episodio_id}\n\n{motivo}\n" for episodio_id, motivo in resultado.texto_nao_rodou.items()]
    partes += [laudo.markdown(f"Pronúncia do {episodio_id}") for episodio_id, laudo in resultado.pronuncia.items()]
    partes += [f"### Pronúncia do {episodio_id}\n\n{motivo}\n"
               for episodio_id, motivo in resultado.pronuncia_nao_rodou.items()]
    partes += [laudo.markdown(f"Voz do {episodio_id}") for episodio_id, laudo in resultado.voz.items()]
    partes += [f"### Voz do {episodio_id}\n\n{motivo}\n" for episodio_id, motivo in resultado.voz_nao_rodou.items()]
    return "\n".join(partes)


def relatorio(resultado: Resultado) -> dict[str, Any]:
    """Uma entrada por episódio: o workflow abre (ou comenta) uma issue por reprovado e fecha as dos publicados."""
    return {
        "publicados": resultado.publicados,
        "aguardando_cota": resultado.aguardando,
        "regravar_automatico": resultado.regravar_automatico,
        "avisos": {
            "fallback": [str(aviso) for aviso in resultado.avisos if aviso.fallback],
            "outros": [str(aviso) for aviso in resultado.avisos if not aviso.fallback],
        },
        "reprovados": {
            episodio_id: "\n".join([
                "O roteiro não passou na validação e o episódio não foi publicado.",
                "",
                *[f"- {p}" for p in problemas],
                "",
                f"A rotina tenta de novo na próxima execução. Veja `episodios/{episodio_id}/revisoes/`.",
            ])
            for episodio_id, problemas in resultado.reprovados.items()
        },
    }


def _criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="publicacao", description="Voz, montagem e publicação dos episódios.")
    parser.add_argument("--raiz", type=Path, default=Path.cwd())
    parser.add_argument("--site", type=Path, default=Path("_site"), help="Onde gravar o feed para o Pages.")
    comandos = parser.add_subparsers(dest="comando", required=True)

    publicar = comandos.add_parser("publicar", help="Valida, sintetiza e publica os episódios pendentes.")
    publicar.add_argument("--repo", required=True, help="dono/repositorio do GitHub Releases.")
    publicar.add_argument("--trabalho", type=Path, default=Path("_trabalho"), help="Pasta temporária dos MP3.")
    publicar.add_argument("--relatorio", type=Path, default=Path("relatorio.json"), help="Publicados e reprovados, para as issues.")
    publicar.add_argument("--avisos", type=Path, default=Path("avisos.md"),
                          help="Avisos de fallback de voz, para a issue de fallback. Os outros abrem a issue de avisos.")
    publicar.add_argument("--qualidade", type=Path, default=Path("qualidade.md"),
                          help="Laudos dos QAs de áudio, texto, pronúncia e voz, para o resumo da execução.")
    publicar.add_argument("--execucao", help="URL da execução, citada nas issues de incidente.")

    comandos.add_parser("feed", help="Só regenera o feed.")
    comandos.add_parser("aguardando", help="Lista, separados por espaço, os episódios que aguardam a cota do Gemini.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = _criar_parser().parse_args(argv)
    projeto = Projeto(args.raiz)

    if args.comando == "feed":
        escrever_site(projeto, args.site)
        return 0
    if args.comando == "aguardando":
        print(" ".join(episodios_aguardando_cota(projeto)))
        return 0

    from podcast.tts.fabrica import fabrica_da_config

    incidentes = IncidentesDeAudio(args.repo, args.execucao)
    esperas = IncidentesDeCota(args.repo, args.execucao)
    config = projeto.config()
    criar_provedor = fabrica_da_config(config["tts"])
    qa_texto = (QaDeTexto.de_config(config["qualidade_texto"], IncidentesDeTexto(args.repo, args.execucao))
                if config.get("qualidade_texto") else None)
    qa_pronuncia = (QaDePronuncia.de_config(config["qualidade_pronuncia"], config["tts"],
                                            IncidentesDePronuncia(args.repo, args.execucao))
                    if config.get("qualidade_pronuncia") else None)
    qa_voz = (QaDeVoz.de_config(config["qa_voz"], config["tts"], carregar_personas(projeto.raiz / "curriculum" / "personas"),
                                projeto.raiz / REFERENCIA, IncidentesDeVoz(args.repo, args.execucao))
              if config.get("qa_voz") else None)
    resultado = publicar_pendentes(projeto, GitHubReleases(args.repo), criar_provedor, args.trabalho,
                                   incidentes=incidentes, esperas=esperas, qa_texto=qa_texto, qa_pronuncia=qa_pronuncia,
                                   qa_voz=qa_voz)
    escrever_site(projeto, args.site)

    print(f"Publicados: {', '.join(resultado.publicados) or 'nenhum'}")
    if resultado.aguardando:
        print(f"Aguardando a cota do Gemini: {', '.join(resultado.aguardando)}")
    args.relatorio.write_text(json.dumps(relatorio(resultado), ensure_ascii=False, indent=2), encoding="utf-8")
    resumo = resumo_da_qualidade(resultado)
    if resumo:
        args.qualidade.write_text(resumo, encoding="utf-8")
    for episodio_id, motivo in [*resultado.texto_nao_rodou.items(), *resultado.pronuncia_nao_rodou.items(),
                                *resultado.voz_nao_rodou.items()]:
        print(f"::warning::{episodio_id}: {motivo}")
    encaminhar_avisos(resultado.avisos, args.avisos, IncidentesDeAvisos(args.repo, args.execucao))
    if resultado.reprovados:
        print(f"Reprovados: {', '.join(resultado.reprovados)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
