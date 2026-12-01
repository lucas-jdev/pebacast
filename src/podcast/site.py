"""Páginas do Pebacast no GitHub Pages.

Gera o index.html (vitrine: último episódio e o próximo), o episodios.html (arquivo
de tudo que já foi publicado), uma página por episódio publicado em episodios/<id>/
e o sobre/ (o que é o podcast e quem faz) a partir do que está no repositório, e
copia os arquivos estáticos de site/. O feed continua saindo de podcast.publicacao.

    python -m podcast.publicacao --site _site feed
"""

import hashlib
import json
import re
import shutil
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from html import escape
from itertools import groupby
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlencode

from podcast.curriculo import SAGAS
from podcast.roteiro import (
    AGUARDANDO_COTA,
    AGUARDANDO_PUBLICACAO,
    DIAS_DA_SEMANA,
    FUSO_BRASILIA,
    Projeto,
    Proximo,
    data_de_publicacao,
    proximo_a_publicar,
)
from podcast.validacao import NOTICIA, PASTA_REVISOES, PUBLICACAO, ROTEIRO, max_revisoes

ARQUIVOS_ESTATICOS = "site"
# O ícone oficial do Spotify, sem nenhuma alteração: Primary_Logo_White_RGB.svg do pacote 2024-spotify-logo-icon.zip
# do kit de design (developer.spotify.com/documentation/design), porque marca não se redesenha. É a versão branca
# porque o botão é escuro, e as regras reservam o verde para fundo preto ou branco puro. Sem o arquivo, o botão
# "Ouvir no Spotify" fica só com o texto.
ICONE_DO_SPOTIFY = "icones/spotify.svg"
# Mesma regra: só o ícone oficial do kit de marca do YouTube, posto à mão. Sem o arquivo, o botão fica só com o texto.
ICONE_DO_YOUTUBE_MUSIC = "icones/youtube-music.svg"
ANTENNAPOD_ASSINAR = "https://antennapod.org/deeplink/subscribe"
PAGINA_EPISODIOS = "episodios.html"
PAGINA_SOBRE = "sobre/"
PASTA_DOS_EPISODIOS = "episodios"
SITEMAP = "sitemap.xml"
ARQUIVO_FEED = "feed.xml"
# Gerada de assets/og.svg por scripts/gerar_imagens.sh; o tamanho vai nas meta tags de Open Graph.
IMAGEM_COMPARTILHAMENTO = "og.jpg"
TAMANHO_DA_IMAGEM_COMPARTILHAMENTO = (1200, 630)
DESCRICAO_DA_IMAGEM = "Capa de cordel do Pebacast com o tatu-peba e a frase: cava até achar o porquê."

MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro")



def escrever_pagina(projeto: Projeto, site: Path, arquivo_feed: str) -> None:
    estaticos = projeto.raiz / ARQUIVOS_ESTATICOS
    if estaticos.is_dir():
        shutil.copytree(estaticos, site, dirs_exist_ok=True)
    (site / "index.html").write_text(gerar_index(projeto, arquivo_feed), encoding="utf-8")
    (site / PAGINA_EPISODIOS).write_text(gerar_pagina_episodios(projeto, arquivo_feed), encoding="utf-8")
    (site / PAGINA_SOBRE).mkdir(exist_ok=True)
    (site / PAGINA_SOBRE / "index.html").write_text(gerar_pagina_sobre(projeto, arquivo_feed), encoding="utf-8")
    for item in _publicados(projeto):
        pasta = site / caminho_do_episodio(item["episodio"]["id"])
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "index.html").write_text(
            gerar_pagina_do_episodio(projeto, arquivo_feed, item["episodio"]["id"]), encoding="utf-8")
    (site / SITEMAP).write_text(gerar_sitemap(projeto), encoding="utf-8")


def nome_nos_apps(meta: Mapping[str, Any]) -> str:
    """O nome do programa nos apps e na home: a marca com o descritor que a separa dos homônimos; sem ele, só a marca."""
    return meta.get("nome_nos_apps") or meta["titulo"]


def caminho_do_episodio(episodio_id: str) -> str:
    """URL permanente do episódio, relativa ao url_site: não muda nunca (ADR 0010)."""
    return f"{PASTA_DOS_EPISODIOS}/{episodio_id}/"


def gerar_index(projeto: Projeto, arquivo_feed: str, data: date | None = None) -> str:
    config = projeto.config()
    meta = config["feed"]
    sagas = projeto.sagas()
    personas = projeto.personas()
    publicados = _publicados(projeto)
    ultimo = publicados[0] if publicados else None
    proximo = proximo_a_publicar(projeto, data or data_de_publicacao())

    secoes = [
        _hero(ultimo),
        _faixa(),
        _secao_ultimo(ultimo, personas, total_publicados=len(publicados), votos=_config_do_site(config)["votos"]),
        _secao_proximo(proximo, config),
        _secao_vozes(personas),
        _secao_sagas(sagas, publicados),
        _secao_como(config),
        _secao_assinar(_url_feed(meta, arquivo_feed), meta, beta=_config_do_site(config)["beta"],
                       apps=_com_os_icones_postos(_apps_de_um_toque(config), projeto.raiz / ARQUIVOS_ESTATICOS)),
    ]
    return _documento(
        config, arquivo_feed,
        titulo=f"{nome_nos_apps(meta)} · um porquê por dia",
        descricao=_config_do_site(config)["descricao"],
        url=meta["url_site"],
        estaticos=projeto.raiz / ARQUIVOS_ESTATICOS,
        dados_estruturados=_serie(config, arquivo_feed),
        pular_para="episodios",
        cabecalho=_cabecalho(meta, atual="inicio", beta=_config_do_site(config)["beta"]),
        conteudo="\n".join(s for s in secoes if s),
        scripts=("varal.js",),
    )


def gerar_pagina_episodios(projeto: Projeto, arquivo_feed: str) -> str:
    config = projeto.config()
    meta = config["feed"]
    publicados = _publicados(projeto)
    serie = _serie(config, arquivo_feed)
    serie["episode"] = [_episodio_estruturado(item, meta, serie["@id"]) for item in publicados]
    return _documento(
        config, arquivo_feed,
        titulo=f"Episódios · {meta['titulo']}",
        descricao=f"Todos os episódios do {meta['titulo']}, do mais recente ao mais antigo, com áudio, desafio, transcrição e fontes.",
        url=_url(meta, PAGINA_EPISODIOS),
        estaticos=projeto.raiz / ARQUIVOS_ESTATICOS,
        dados_estruturados=serie,
        pular_para="arquivo",
        cabecalho=_cabecalho(meta, atual="episodios", beta=_config_do_site(config)["beta"]),
        conteudo=_secao_arquivo(publicados, projeto.personas(), votos=_config_do_site(config)["votos"]),
    )


def gerar_pagina_sobre(projeto: Projeto, arquivo_feed: str) -> str:
    """O que é o podcast e quem faz, em texto corrido: é a página que uma IA cita para responder isso."""
    config = projeto.config()
    meta = config["feed"]
    url = _url(meta, PAGINA_SOBRE)
    serie = _serie(config, arquivo_feed)
    del serie["@context"]
    sobre = {
        "@context": "https://schema.org",
        "@type": "AboutPage",
        "@id": f"{url}#pagina",
        "url": url,
        "name": f"Sobre o {meta['titulo']}",
        "inLanguage": "pt-BR",
        "mainEntity": serie,
    }
    criador = _criador(config)
    return _documento(
        config, arquivo_feed,
        titulo=f"Sobre o {meta['titulo']} · o que é e quem faz",
        descricao=(f"O {meta['titulo']} é um podcast diário de arquitetura de software em português, "
                   f"criado por {criador['name']}. A proposta, como é feito e quem faz."),
        url=url,
        estaticos=projeto.raiz / ARQUIVOS_ESTATICOS,
        dados_estruturados=sobre,
        pular_para="sobre",
        pular_texto="Pular para o conteúdo",
        raiz="../",
        cabecalho=_cabecalho(meta, atual="sobre", raiz="../", beta=_config_do_site(config)["beta"]),
        conteudo="\n".join([
            _sobre_definicao(meta, criador["name"]),
            _sobre_proposta(),
            _sobre_como(meta),
            _sobre_quem_faz(_config_do_site(config)["criador"]),
            _sobre_beta(meta, no_spotify=bool(_config_do_site(config)["spotify"])) if _config_do_site(config)["beta"] else "",
            _sobre_fala_comigo(meta),
            _sobre_nome(meta),
        ]),
    )


def gerar_pagina_do_episodio(projeto: Projeto, arquivo_feed: str, episodio_id: str) -> str:
    """Página de um episódio publicado, com URL própria: é o endereço que buscadores e IAs citam."""
    config = projeto.config()
    meta = config["feed"]
    publicados = _publicados(projeto)
    item = next(i for i in publicados if i["episodio"]["id"] == episodio_id)
    episodio, saga = item["episodio"], item["saga"]
    url = _url(meta, caminho_do_episodio(episodio_id))
    serie = _serie(config, arquivo_feed)
    del serie["@context"]
    dados = {
        "@context": "https://schema.org",
        **_episodio_estruturado(item, meta, serie["@id"]),
        "partOfSeries": serie,
        "author": serie["author"],
        "inLanguage": "pt-BR",
    }
    fontes = item["roteiro"].get("fontes", [])
    if fontes:
        dados["citation"] = [{"@type": "CreativeWork", "name": fonte} for fonte in fontes]
    return _documento(
        config, arquivo_feed,
        titulo=f"{episodio['titulo']} · {saga.rotulo_do(episodio_id)} · {meta['titulo']}",
        descricao=_resumo(episodio, meta["titulo"]),
        url=url,
        estaticos=projeto.raiz / ARQUIVOS_ESTATICOS,
        dados_estruturados=dados,
        pular_para="episodio",
        pular_texto="Pular para o episódio",
        raiz="../../",
        cabecalho=_cabecalho(meta, atual="episodio", raiz="../../", beta=_config_do_site(config)["beta"]),
        conteudo=_secao_do_episodio(item, publicados, projeto.personas(), _config_do_site(config)["votos"], meta),
    )


def _objetivos_em_frases(episodio: Mapping[str, Any]) -> str:
    """Os objetivos como frases: juntos sem pontuação, a prévia do WhatsApp lia "…do STRIDE Relacionar…" (#118)."""
    return " ".join(f"{' '.join(o.split()).rstrip('.;')}." for o in episodio.get("objetivos", []) if o.strip())


def _resumo(episodio: Mapping[str, Any], nome: str, limite: int = 155) -> str:
    """Descrição para buscadores e para a prévia de compartilhamento: os objetivos, cortados numa palavra até o limite."""
    texto = _objetivos_em_frases(episodio) or f"Episódio do {nome}."
    if len(texto) <= limite:
        return texto
    return texto[: limite - 1].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def _vizinhos(item: Mapping[str, Any], publicados: Sequence[Mapping[str, Any]]) -> tuple[Any, Any]:
    """O anterior e o próximo publicados da mesma saga, na ordem do currículo."""
    saga = item["saga"]
    no_ar = {i["episodio"]["id"]: i for i in publicados if i["saga"].id == saga.id}
    ordem = [e.id for e in saga.episodios if e.id in no_ar]
    posicao = ordem.index(item["episodio"]["id"])
    anterior = no_ar[ordem[posicao - 1]] if posicao > 0 else None
    proximo = no_ar[ordem[posicao + 1]] if posicao + 1 < len(ordem) else None
    return anterior, proximo


def _secao_do_episodio(item: Mapping[str, Any], publicados: Sequence[Mapping[str, Any]],
                       personas: Mapping[str, Any], votos: str, meta: Mapping[str, Any]) -> str:
    """A página de quem chega por um link: diz o que é o podcast, o que ouvir antes e o que vem depois."""
    saga = item["saga"]
    anterior, proximo = _vizinhos(item, publicados)

    def vizinho(outro: Mapping[str, Any] | None, rotulo: str, classe: str) -> str:
        if outro is None:
            return ""
        return (f'<a class="vizinhos__link vizinhos__link--{classe}" href="../../{caminho_do_episodio(outro["episodio"]["id"])}">'
                f'<span class="vizinhos__rotulo">{rotulo}</span>{escape(outro["episodio"]["titulo"])}</a>')

    links = vizinho(anterior, "← Anterior", "anterior") + (
        vizinho(proximo, "Próximo →", "proximo") if proximo else _proximo_que_nao_saiu(item, publicados))
    return f"""<section class="secao" id="episodio">
  <div class="largura">
    <p class="apresenta"><strong>{escape(meta['titulo'])}</strong> · podcast diário de arquitetura de software,
      em diálogos de 15 a 20 min · <a href="../../{PAGINA_SOBRE}">O que é →</a></p>
    <p class="voltar"><a href="../../{PAGINA_EPISODIOS}?saga={escape(saga.id)}">← Episódios da saga {escape(saga.nome_curto)}</a></p>
    {_antes_ouca(item, publicados)}
    {_episodio_destaque(item, personas, votos, na_propria_pagina=True)}
    <nav class="vizinhos" aria-label="Outros episódios da saga {escape(saga.nome_curto)}">{links}</nav>
  </div>
</section>"""


def _antes_ouca(item: Mapping[str, Any], publicados: Sequence[Mapping[str, Any]]) -> str:
    """Os pré-requisitos publicados que ficam fora do caminho da saga.

    Um pré-requisito da mesma saga vem antes no currículo, e quem segue o "← Anterior" passa por ele.
    Citá-lo ao lado do anterior ("continua SW 001" junto de "Anterior: SW 002") parecia dizer que a
    pessoa pulou um episódio (#120). Fica o aviso para o pré-requisito de outra saga.
    """
    no_ar = {i["episodio"]["id"]: i["episodio"]["titulo"] for i in publicados}
    da_saga = {episodio.id for episodio in item["saga"].episodios}
    antes = [eid for eid in item["episodio"].get("pre_requisitos", []) if eid in no_ar and eid not in da_saga]
    if not antes:
        return ""
    links = " e ".join(f'<a href="../../{caminho_do_episodio(eid)}">{escape(no_ar[eid])}</a>' for eid in antes)
    return f'<p class="antes">Este episódio continua {links}. Se ainda não ouviu, vale começar por lá.</p>'


def _proximo_que_nao_saiu(item: Mapping[str, Any], publicados: Sequence[Mapping[str, Any]]) -> str:
    """Sem próximo publicado na saga: diz qual é o próximo do currículo, ou que a saga acabou, e não deixa a
    pessoa num beco: oferece o episódio mais recente de outra saga para ouvir enquanto isso."""
    saga, episodio_id = item["saga"], item["episodio"]["id"]
    ordem = [e.id for e in saga.episodios]
    seguinte = saga.episodios[ordem.index(episodio_id) + 1] if ordem.index(episodio_id) + 1 < len(ordem) else None
    if seguinte is None:
        texto = f"Este é o último episódio da saga {escape(saga.nome_curto)} no currículo."
    else:
        texto = (f"O ep. {saga.posicao_do(seguinte.id)} da saga {escape(saga.nome_curto)}, "
                 f"<em>{escape(seguinte.titulo)}</em>, ainda não saiu. As sagas se revezam, então pode levar alguns dias.")
    # O ep. 1 da outra saga com episódio mais recente: o meio de outra trilha não serve a quem está começando.
    no_ar = {i["episodio"]["id"]: i for i in publicados}
    outra = next((i["saga"] for i in publicados if i["saga"].id != saga.id and i["saga"].episodios[0].id in no_ar), None)
    inicio = None if outra is None else no_ar[outra.episodios[0].id]
    enquanto_isso = "" if inicio is None else (
        f'<span class="vizinhos__enquanto">Enquanto isso, comece a saga {escape(outra.nome_curto)}:'
        f'<a href="../../{caminho_do_episodio(inicio["episodio"]["id"])}">{escape(inicio["episodio"]["titulo"])}</a></span>')
    return f"""<div class="vizinhos__link vizinhos__link--proximo vizinhos__em-breve">
      <span class="vizinhos__rotulo">Próximo</span>{texto}{enquanto_isso}
      <a class="vizinhos__assinar" href="../../#assinar">Assinar para receber</a>
    </div>"""


def gerar_sitemap(projeto: Projeto) -> str:
    meta = projeto.config()["feed"]
    publicados = _publicados(projeto)
    ultima = (f"<lastmod>{_data_iso(publicados[0]['publicacao']['publicado_em'])}</lastmod>" if publicados else "")
    urls = "".join(f"<url><loc>{escape(_url(meta, caminho))}</loc>{ultima}</url>" for caminho in ("", PAGINA_EPISODIOS))
    urls += f"<url><loc>{escape(_url(meta, PAGINA_SOBRE))}</loc></url>"
    urls += "".join(
        f"<url><loc>{escape(_url(meta, caminho_do_episodio(item['episodio']['id'])))}</loc>"
        f"<lastmod>{_data_iso(item['publicacao']['publicado_em'])}</lastmod></url>"
        for item in publicados
    )
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n')


def _config_do_site(config: Mapping[str, Any]) -> dict[str, Any]:
    site = config.get("site") or {}
    descricao = site.get("descricao") or config["feed"]["descricao"]
    return {
        "descricao": " ".join(descricao.split()),
        "imagem": site.get("imagem_compartilhamento") or IMAGEM_COMPARTILHAMENTO,
        "goatcounter": site.get("goatcounter") or "",
        "votos": _api_de_votos(site.get("votos_api") or ""),
        "beta": bool(site.get("beta", False)),
        "spotify": _programa_no_spotify(site.get("spotify") or ""),
        "youtube_music": _podcast_no_youtube_music(site.get("youtube_music") or ""),
        "criador": _config_do_criador(site.get("criador") or {}, config["feed"]["autor"]),
    }


def _config_do_criador(criador: Mapping[str, Any], autor: str) -> dict[str, Any]:
    """Quem faz o podcast. Só entra o que está na configuração: sem bio, a página não inventa uma."""
    links = [
        {"rotulo": str(link.get("rotulo") or ""), "url": str(link["url"]).rstrip("/")}
        for link in criador.get("links") or []
        if isinstance(link, Mapping) and _link_seguro(str(link.get("url") or ""))
    ]
    return {
        "nome": " ".join(str(criador.get("nome") or autor).split()),
        "papel": " ".join(str(criador.get("papel") or "").split()),
        "cidade": " ".join(str(criador.get("cidade") or "").split()),
        "bio": " ".join(str(criador.get("bio") or "").split()),
        "foto": foto if re.fullmatch(r"[a-z0-9_-]+\.(?:jpg|jpeg|png|webp)", foto := str(criador.get("foto") or "")) else "",
        "links": links,
    }


def _link_seguro(url: str) -> bool:
    """O link vai parar num href e no sameAs: só https, sem aspas nem espaço que fechem o atributo."""
    return re.fullmatch(r"https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9._~%-]*)*/?", url) is not None


def _api_de_votos(url: str) -> str:
    """Só aceita https num host simples: o endereço vai parar num atributo do HTML e no fetch do navegador."""
    url = url.rstrip("/")
    return url if re.fullmatch(r"https://[a-z0-9.-]+(?:/[a-z0-9._-]+)*", url) else ""


def _programa_no_spotify(url: str) -> str:
    """Só a página de um programa no Spotify: o endereço vai parar num href e no sameAs da série."""
    url = url.strip().split("?")[0].rstrip("/")
    return url if re.fullmatch(r"https://open\.spotify\.com/show/[A-Za-z0-9]+", url) else ""


def _podcast_no_youtube_music(url: str) -> str:
    """A playlist do podcast, aberta direto no YouTube Music: o link do YouTube comum, que é o que o Studio
    compartilha, vira o do app. Só o id da lista passa adiante; o resto da query (si, index) fica de fora."""
    lista = re.fullmatch(r"https://(?:music\.|www\.)?youtube\.com/playlist\?list=([A-Za-z0-9_-]+)(?:&\S*)?", url.strip())
    return f"https://music.youtube.com/playlist?list={lista.group(1)}" if lista else ""


class AppDeUmToque(NamedTuple):
    nome: str
    url: str
    icone: str
    largura_do_icone: int


def _apps_de_um_toque(config: Mapping[str, Any]) -> list[AppDeUmToque]:
    """Os programas que leem este mesmo feed e abrem sem pedir que se saiba o que é RSS, na ordem dos botões.
    Só entra o que está configurado."""
    site = _config_do_site(config)
    apps = [AppDeUmToque("Spotify", site["spotify"], ICONE_DO_SPOTIFY, 23),
            AppDeUmToque("YouTube Music", site["youtube_music"], ICONE_DO_YOUTUBE_MUSIC, 22)]
    return [app for app in apps if app.url]


def _com_os_icones_postos(apps: Sequence[AppDeUmToque], estaticos: Path) -> list[AppDeUmToque]:
    """O ícone só entra quando o arquivo oficial foi posto à mão em site/: marca não se redesenha."""
    return [app._replace(icone=app.icone if (estaticos / app.icone).is_file() else "") for app in apps]


def _serie(config: Mapping[str, Any], arquivo_feed: str) -> dict[str, Any]:
    meta = config["feed"]
    no_ar = [app.url for app in _apps_de_um_toque(config)]
    serie = {
        "@context": "https://schema.org",
        "@type": "PodcastSeries",
        "@id": _url(meta, "#podcast"),
        "name": meta["titulo"],
        "description": " ".join(meta["descricao"].split()),
        "url": meta["url_site"],
        "webFeed": _url_feed(meta, arquivo_feed),
        "image": _url(meta, meta["capa"]),
        "inLanguage": "pt-BR",
        "author": _criador(config),
    }
    if no_ar:
        serie["sameAs"] = no_ar
    return serie


def _criador(config: Mapping[str, Any]) -> dict[str, Any]:
    """A mesma Person, com o mesmo @id, em toda página: é o que liga o podcast a quem o faz."""
    meta = config["feed"]
    criador = _config_do_site(config)["criador"]
    pessoa: dict[str, Any] = {
        "@type": "Person",
        "@id": _url(meta, f"{PAGINA_SOBRE}#criador"),
        "name": criador["nome"],
        "url": _url(meta, PAGINA_SOBRE),
    }
    if criador["papel"]:
        pessoa["jobTitle"] = criador["papel"]
    if criador["cidade"]:
        pessoa["homeLocation"] = {"@type": "Place", "name": criador["cidade"]}
    if criador["foto"]:
        pessoa["image"] = _url(meta, criador["foto"])
    if criador["links"]:
        pessoa["sameAs"] = [link["url"] for link in criador["links"]]
    return pessoa


def _episodio_estruturado(item: Mapping[str, Any], meta: Mapping[str, Any], serie: str) -> dict[str, Any]:
    episodio, publicacao = item["episodio"], item["publicacao"]
    return {
        "@type": "PodcastEpisode",
        "name": episodio["titulo"],
        "url": _url(meta, caminho_do_episodio(episodio["id"])),
        "datePublished": publicacao["publicado_em"],
        "timeRequired": f"PT{max(1, round(publicacao['duracao_segundos'] / 60))}M",
        "description": _objetivos_em_frases(episodio),
        "associatedMedia": {"@type": "MediaObject", "contentUrl": publicacao["url_audio"]},
        "partOfSeries": {"@id": serie},
    }


def _json_ld(dados: Mapping[str, Any]) -> str:
    """JSON dentro de <script>: escapa o < para nenhum texto do conteúdo fechar a tag antes da hora."""
    return json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _analytics(codigo: str) -> str:
    """GoatCounter: sem cookie e sem dado pessoal, então dispensa banner de consentimento. Sem código, nada é carregado."""
    if not re.fullmatch(r"[a-z0-9-]+", codigo):
        return ""
    return f'<script data-goatcounter="https://{codigo}.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>'


# Verificação de dono no Search Console (Gemini, AI Overviews) e no Bing Webmaster Tools (ChatGPT,
# Copilot). Numa subpasta do github.io não dá para pôr arquivo na raiz do domínio, então vai por meta tag.
_VERIFICACOES = {"google": "google-site-verification", "bing": "msvalidate.01"}


def _verificacao(config: Mapping[str, Any]) -> str:
    codigos = (config.get("site") or {}).get("verificacao") or {}
    return "".join(
        f'<meta name="{nome}" content="{codigo}">\n'
        for chave, nome in _VERIFICACOES.items()
        if re.fullmatch(r"[A-Za-z0-9_-]{8,128}", codigo := str(codigos.get(chave) or ""))
    )


def _url(meta: Mapping[str, Any], caminho: str) -> str:
    return meta["url_site"].rstrip("/") + "/" + caminho


def _versionada(url: str, arquivo: Path) -> str:
    """Põe um hash curto do conteúdo na URL: quando a imagem muda, redes sociais e apps buscam a nova em vez do cache."""
    if not arquivo.exists():
        return url
    return f"{url}?v={hashlib.sha256(arquivo.read_bytes()).hexdigest()[:8]}"


def _documento(config: Mapping[str, Any], arquivo_feed: str, *, titulo: str, descricao: str, url: str, estaticos: Path,
               dados_estruturados: Mapping[str, Any], pular_para: str, cabecalho: str, conteudo: str,
               pular_texto: str = "Pular para os episódios", raiz: str = "", scripts: Sequence[str] = ()) -> str:
    """`raiz` leva das páginas em subpasta (sobre/) aos arquivos da raiz do site: CSS, JS, fontes e ícones.
    `scripts` são os JS que só uma página usa, carregados depois do app.js."""
    meta = config["feed"]
    site = _config_do_site(config)
    largura, altura = TAMANHO_DA_IMAGEM_COMPARTILHAMENTO
    return _PAGINA.format(
        titulo=escape(titulo),
        nome=escape(meta["titulo"]),
        autor=escape(meta["autor"]),
        descricao=escape(descricao),
        url=escape(url),
        url_feed=escape(_url_feed(meta, arquivo_feed)),
        imagem=escape(_versionada(_url(meta, site["imagem"]), estaticos / site["imagem"])),
        imagem_largura=largura,
        imagem_altura=altura,
        imagem_descricao=escape(DESCRICAO_DA_IMAGEM),
        dados_estruturados=_json_ld(dados_estruturados),
        analytics=_analytics(site["goatcounter"]),
        verificacao=_verificacao(config),
        simbolos=_SIMBOLOS,
        pular_para=pular_para,
        pular_texto=escape(pular_texto),
        raiz=raiz,
        scripts="".join(f'<script defer src="{raiz}{escape(nome)}"></script>\n' for nome in scripts),
        cabecalho=cabecalho,
        conteudo=conteudo,
        rodape=_rodape(meta, config, raiz),
    )


def _url_feed(meta: Mapping[str, Any], arquivo_feed: str) -> str:
    return _url(meta, arquivo_feed)


# ---------------------------------------------------------------- dados


def _publicados(projeto: Projeto) -> list[dict[str, Any]]:
    repositorio = projeto.config()["feed"]["url_repositorio"].rstrip("/")
    itens = []
    for saga in projeto.sagas().values():
        for episodio in saga.episodios:
            pasta = projeto.episodios / episodio.id
            if not (pasta / PUBLICACAO).exists():
                continue
            revisoes = sorted((pasta / PASTA_REVISOES).glob("*.json"), key=lambda a: int(a.stem))
            itens.append({
                "saga": saga,
                "episodio": episodio.dados,
                "publicacao": _ler_json(pasta / PUBLICACAO),
                "roteiro": _ler_json(pasta / ROTEIRO),
                "noticia": _ler_json(pasta / NOTICIA) if (pasta / NOTICIA).exists() else {},
                "revisoes": [_ler_json(arquivo) for arquivo in revisoes],
                "relatorio": (f"{repositorio}/blob/main/{pasta.relative_to(projeto.raiz).as_posix()}/"
                              f"{PASTA_REVISOES}/{revisoes[-1].name}" if revisoes else ""),
            })
    itens.sort(key=lambda item: item["publicacao"]["publicado_em"], reverse=True)
    return itens


def _ler_json(arquivo: Path) -> Any:
    return json.loads(arquivo.read_text(encoding="utf-8"))


def _data_por_extenso(iso: str) -> str:
    data = datetime.fromisoformat(iso).astimezone(FUSO_BRASILIA)
    return f"{data.day} de {MESES[data.month - 1]} de {data.year}"


def _data_iso(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(FUSO_BRASILIA).date().isoformat()


def _mes_por_extenso(iso: str) -> str:
    data = datetime.fromisoformat(iso).astimezone(FUSO_BRASILIA)
    return f"{MESES[data.month - 1].capitalize()} de {data.year}"


def _duracao(segundos: int) -> str:
    return f"{segundos // 60}:{segundos % 60:02d}"


def _minutos(segundos: int) -> str:
    return f"{round(segundos / 60)} min"


def _codigo(episodio_id: str) -> str:
    """O id do episódio na capa: a sigla da saga sobre o número, para "001" nunca aparecer sozinho."""
    sigla, numero = episodio_id.upper().rsplit("-", 1)
    return f'<span class="codigo__sigla">{escape(sigla)}</span>{escape(numero)}'


# ---------------------------------------------------------------- seções


def _cabecalho(meta: Mapping[str, Any], atual: str, raiz: str = "", beta: bool = False) -> str:
    """`atual` é a página aberta ("inicio", "episodios" ou "sobre"): ganha aria-current e, na inicial, as
    âncoras ficam na própria página. `beta` põe o carimbo ao lado da marca, levando à explicação na Sobre."""
    inicial = "" if atual == "inicio" else (raiz or "./")
    carimbo = (f'<a class="carimbo-beta" href="{raiz}{PAGINA_SOBRE}#beta" '
               'aria-label="Versão beta: o que isso quer dizer"><span class="carimbo-beta__tinta">beta</span></a>' if beta else "")

    def corrente(pagina: str) -> str:
        if atual == pagina:
            return ' aria-current="page"'
        return ' aria-current="true"' if (atual, pagina) == ("episodio", "episodios") else ""

    return f"""<header class="topo">
  <div class="largura topo__linha">
    <div class="topo__marca">
    <a class="marca" href="{inicial}#inicio" aria-label="{escape(meta['titulo'])}, início">
      <svg class="marca__peba" viewBox="0 0 128 80" aria-hidden="true"><use href="#peba"/></svg>
      <span class="marca__nome">{escape(meta['titulo'])}</span>
    </a>{carimbo}
    </div>
    <nav class="topo__nav" aria-label="Seções">
      <a href="{raiz}{PAGINA_EPISODIOS}"{corrente("episodios")}>Episódios</a>
      <a href="{inicial}#sagas">Sagas</a>
      <a href="{inicial}#como">Como funciona</a>
      <a href="{raiz}{PAGINA_SOBRE}"{corrente("sobre")}>Sobre</a>
      <a class="botao botao--pequeno" href="{inicial}#assinar">Assinar</a>
    </nav>
  </div>
</header>"""


def _hero(ultimo: Mapping[str, Any] | None) -> str:
    acao = (
        '<a class="botao" href="#episodios"><svg aria-hidden="true" viewBox="0 0 24 24"><use href="#i-play"/></svg>'
        "Ouvir o último episódio</a>"
        if ultimo else '<a class="botao" href="#sagas">Ver o que vem por aí</a>'
    )
    return f"""<section class="hero" id="inicio">
  <div class="largura hero__grade">
    <div class="hero__texto">
      <p class="sobretitulo">Podcast diário de arquitetura de software</p>
      <h1>Cava até achar o <em>porquê</em>.</h1>
      <p class="hero__lead">Uma conversa de 15 a 20 minutos por dia sobre como sistemas são pensados.
        Cada episódio parte de um caso (real quando há notícia boa, hipotético e avisado quando não há),
        pesa os trade-offs sem torcida e termina com um desafio pra você levar pro trabalho.</p>
      <div class="hero__acoes">
        {acao}
        <a class="botao botao--contorno" href="#assinar">Assinar o feed</a>
      </div>
    </div>
    {_ILUSTRACAO_TOCA}
  </div>
</section>"""


def _faixa() -> str:
    return '<div class="faixa" role="presentation"></div>'


def _secao_ultimo(item: Mapping[str, Any] | None, personas: Mapping[str, Any], total_publicados: int, votos: str = "") -> str:
    if item is None:
        return """<section class="secao" id="episodios">
  <div class="largura"><h2 class="secao__titulo">Episódios</h2>
  <p class="vazio">O primeiro episódio está sendo cavado. Assine o feed pra receber assim que sair.</p></div>
</section>"""
    arquivo = ""
    if total_publicados > 1:
        arquivo = (f'<p class="chamada-arquivo"><a class="botao botao--contorno" href="{PAGINA_EPISODIOS}">'
                   f"Ver os {total_publicados} episódios publicados</a></p>")
    return f"""<section class="secao" id="episodios">
  <div class="largura">
    <div class="secao__cabeca">
      <p class="sobretitulo">Episódio mais recente</p>
      <h2 class="secao__titulo">Pra ouvir agora</h2>
    </div>
    {_episodio_destaque(item, personas, votos)}
    {arquivo}
  </div>
</section>"""


def _episodio_destaque(item: Mapping[str, Any], personas: Mapping[str, Any], votos: str = "",
                       na_propria_pagina: bool = False) -> str:
    """O card grande do episódio. Na página dele, o título é o h1 e não é link (já se está lá), e o play
    vem antes do ponto de partida: quem abriu a página já escolheu o episódio e quer ouvir."""
    episodio, roteiro, saga = item["episodio"], item["roteiro"], item["saga"]
    eid = escape(episodio["id"])
    link = "./" if na_propria_pagina else caminho_do_episodio(episodio["id"])
    titulo = (f'<h1 class="episodio__titulo" id="titulo-{eid}">{escape(episodio["titulo"])}</h1>' if na_propria_pagina else
              f'<h3 class="episodio__titulo" id="titulo-{eid}"><a href="{escape(link)}">{escape(episodio["titulo"])}</a></h3>')
    caso, player = _caso(item["noticia"]), _player(item)
    abertura = f"{player}\n    {caso}" if na_propria_pagina else f"{caso}\n    {player}"
    classe = "episodio episodio--destaque" + (" episodio--pagina" if na_propria_pagina else "")
    return f"""<article class="{classe}" id="{eid}" data-saga="{escape(saga.id)}">
  {_etiqueta(saga, episodio["id"])}
  <div class="episodio__capa" aria-hidden="true">
    <span class="episodio__codigo">{_codigo(episodio['id'])}</span>
    <svg class="episodio__peba" viewBox="0 0 128 80"><use href="#peba"/></svg>
  </div>
  <div class="episodio__corpo">
    {_meta(item)}
    {titulo}
    {abertura}{_votos(episodio["id"], votos)}
    {_objetivos_e_desafio(episodio, roteiro, nivel="h2" if na_propria_pagina else "h4")}
    {_selo(item)}
    {_dobra_transcricao(roteiro, personas, link=None if na_propria_pagina else link)}
    <details class="dobra">
      <summary>Fontes</summary>
      {_fontes(roteiro)}
    </details>
    {_links(item, link)}
  </div>
</article>"""


def _secao_arquivo(publicados: Sequence[Mapping[str, Any]], personas: Mapping[str, Any], votos: str = "") -> str:
    total = len(publicados)
    if not publicados:
        lead = "Nenhum episódio publicado ainda. O primeiro está sendo cavado."
    elif total == 1:
        lead = "1 episódio publicado, com áudio, desafio, transcrição e fontes."
    else:
        lead = f"{total} episódios publicados, do mais recente ao mais antigo, com áudio, desafio, transcrição e fontes."
    meses = groupby(publicados, key=lambda item: _mes_por_extenso(item["publicacao"]["publicado_em"]))
    grupos = "\n".join(
        f"""<section class="mes" aria-labelledby="mes-{indice}">
  <h2 class="mes__titulo" id="mes-{indice}">{escape(mes)}</h2>
  <ol class="mes__lista">{''.join(_episodio_compacto(item, personas, votos) for item in itens)}</ol>
</section>"""
        for indice, (mes, itens) in enumerate(meses, start=1)
    )
    return f"""<section class="secao" id="arquivo">
  <div class="largura">
    <div class="secao__cabeca">
      <p class="sobretitulo">Arquivo</p>
      <h1 class="secao__titulo" data-arquivo-titulo>Todos os episódios</h1>
      <p class="secao__lead" data-arquivo-lead>{escape(lead)}</p>
    </div>
    {_filtro_por_saga(publicados)}
    <div class="arquivo">{grupos}</div>
    {_proximos_por_saga(publicados)}
  </div>
</section>"""


def _proximos_por_saga(publicados: Sequence[Mapping[str, Any]]) -> str:
    """No fim da lista filtrada por uma saga, o próximo dela que ainda não saiu. O JS mostra o da saga escolhida."""
    no_ar = {item["episodio"]["id"] for item in publicados}
    sagas = {item["saga"].id: item["saga"] for item in publicados}
    notas = []
    for saga in sagas.values():
        seguinte = next((e for e in saga.episodios if e.id not in no_ar), None)
        if seguinte is None:
            texto = f"Por enquanto, a saga {escape(saga.nome_curto)} acaba aqui."
        else:
            texto = (f"Próximo da saga: <strong>{escape(seguinte.titulo)}</strong>, o ep. {saga.posicao_do(seguinte.id)}, "
                     "ainda não saiu. As sagas se revezam, então pode levar alguns dias.")
        notas.append(f'<p class="arquivo__proximo" data-proximo-da-saga="{escape(saga.id)}" hidden>{texto} '
                     '<a class="vizinhos__assinar" href="./#assinar">Assinar para receber</a></p>')
    return "".join(notas)


def _filtro_por_saga(publicados: Sequence[Mapping[str, Any]]) -> str:
    """Só aparece com duas sagas ou mais, e só com JS (classe .js no <html>), já que sem JS não filtra nada."""
    contagem: dict[str, int] = {}
    for item in publicados:
        contagem[item["saga"].id] = contagem.get(item["saga"].id, 0) + 1
    if len(contagem) < 2:
        return ""
    opcoes = [("", "Todas", len(publicados))] + [
        (sid, nome, contagem[sid]) for sid, nome, _ in SAGAS if sid in contagem
    ]
    botoes = "".join(
        f'<button class="filtro__opcao" type="button" data-saga="{escape(sid)}" data-nome="{escape(nome)}" aria-pressed="{"true" if not sid else "false"}">'
        f'{escape(nome)} <span class="filtro__total">{quantos}</span></button>'
        for sid, nome, quantos in opcoes
    )
    return f"""<div class="filtro" role="group" aria-label="Filtrar por saga">{botoes}
  <p class="so-leitor" role="status" data-filtro-status></p>
</div>"""


def _episodio_compacto(item: Mapping[str, Any], personas: Mapping[str, Any], votos: str = "") -> str:
    episodio, roteiro, saga = item["episodio"], item["roteiro"], item["saga"]
    eid = escape(episodio["id"])
    return f"""<li class="item" id="{eid}" data-saga="{escape(saga.id)}">
  {_etiqueta(saga, episodio["id"])}
  <div class="item__capa" aria-hidden="true">
    <span class="item__codigo">{_codigo(episodio['id'])}</span>
  </div>
  <article class="item__corpo" aria-labelledby="titulo-{eid}">
    {_meta(item)}
    <h3 class="item__titulo" id="titulo-{eid}"><a href="{escape(caminho_do_episodio(episodio['id']))}">{escape(episodio['titulo'])}</a></h3>
    {_caso(item["noticia"])}
    {_player(item)}{_votos(episodio["id"], votos)}
    <details class="dobra">
      <summary>Objetivos e desafio</summary>
      {_objetivos_e_desafio(episodio, roteiro)}
    </details>
    {_dobra_transcricao(roteiro, personas, link=caminho_do_episodio(episodio["id"]))}
    <details class="dobra">
      <summary>Fontes</summary>
      {_selo(item)}
      {_fontes(roteiro)}
    </details>
    {_links(item, caminho_do_episodio(episodio["id"]))}
  </article>
</li>"""


def _meta(item: Mapping[str, Any]) -> str:
    publicacao = item["publicacao"]
    return f"""<p class="episodio__meta">
      <time datetime="{escape(publicacao['publicado_em'])}">{escape(_data_por_extenso(publicacao['publicado_em']))}</time>
      <span aria-hidden="true">·</span> {escape(_minutos(publicacao['duracao_segundos']))}
      <span class="progresso" data-progresso="{escape(item['episodio']['id'])}" hidden></span>
    </p>"""


def _etiqueta(saga: Any, episodio_id: str) -> str:
    """Etiqueta da saga amarrada ao card. O cordão é o mesmo em todo card e vem dos SVGs de site/."""
    posicao = f"{saga.posicao_do(episodio_id)} de {len(saga.episodios)}"
    return (f'<p class="etiqueta"><span class="etiqueta__papel">Saga {escape(saga.nome_curto)}'
            f'<span class="etiqueta__posicao">· <span class="etiqueta__longo">episódio</span>'
            f'<span class="etiqueta__curto">ep.</span> {posicao}</span></span></p>'
            '<span class="amarracao" aria-hidden="true"></span>'
            '<span class="amarracao amarracao--verso" aria-hidden="true"></span>')


def _caso(noticia: Mapping[str, Any]) -> str:
    if noticia.get("tipo") == "noticia":
        return (f'<p class="caso"><span class="caso__rotulo">Ponto de partida</span>'
                f'<a href="{escape(noticia["url"])}" rel="noopener">{escape(noticia["titulo"])}</a>'
                f' <span class="caso__fonte">{escape(noticia["fonte"])}</span></p>')
    cenario = _primeira_frase(noticia.get("cenario", ""))
    if not cenario:
        return ""
    return (f'<p class="caso"><span class="caso__rotulo">Ponto de partida · cenário hipotético</span>'
            f"{escape(cenario)}</p>")


def _primeira_frase(texto: str, limite: int = 180) -> str:
    """A primeira frase do cenário, que basta para o ouvinte saber de onde a conversa parte."""
    texto = " ".join(texto.split())
    frase = re.match(r".+?[.!?](?=\s|$)", texto)
    frase = frase.group(0) if frase else texto
    if len(frase) <= limite:
        return frase
    return frase[: limite - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def _player(item: Mapping[str, Any]) -> str:
    """O título e a saga vão em data-* para a tela de bloqueio do celular (Media Session), que não lê a página.
    A caixa em volta é o container das consultas do CSS: o layout depende da largura do player, e não da tela,
    porque no tablet o card estreita o player tanto quanto um celular."""
    publicacao, episodio, saga = item["publicacao"], item["episodio"], item["saga"]
    episodio_id, duracao = episodio["id"], publicacao["duracao_segundos"]
    return f"""<div class="player-caixa"><div class="player" role="group" aria-labelledby="titulo-{escape(episodio_id)}" data-duracao="{duracao}" data-episodio="{escape(episodio_id)}"
      data-titulo="{escape(episodio['titulo'])}" data-rotulo="{escape(saga.rotulo_do(episodio_id))}">
      <audio controls preload="none"><source src="{escape(publicacao['url_audio'])}" type="audio/mpeg"></audio>
      <button class="player__play" type="button" aria-label="Tocar">
        <svg class="player__icone-play" aria-hidden="true" viewBox="0 0 24 24"><use href="#i-play"/></svg>
        <svg class="player__icone-pausa" aria-hidden="true" viewBox="0 0 24 24"><use href="#i-pause"/></svg>
      </button>
      <button class="player__pular" type="button" data-pular="-15" aria-label="Voltar 15 segundos">−15</button>
      <button class="player__pular" type="button" data-pular="30" aria-label="Avançar 30 segundos">+30</button>
      <div class="player__trilha">
        <input class="player__barra" type="range" min="0" max="{duracao}" value="0" step="1" aria-label="Posição no episódio">
        <div class="player__tempos"><span class="player__atual">0:00</span><span><span class="so-leitor">de </span>{escape(_duracao(duracao))}</span></div>
      </div>
      <button class="player__velocidade" type="button"><span class="so-leitor">Velocidade de reprodução: </span><span class="player__velocidade-valor">1×</span></button>
      <div class="player__volume">
        <button class="player__volume-botao" type="button" aria-label="Volume" aria-expanded="false" aria-controls="volume-{escape(episodio_id)}">
          <svg class="player__icone-volume" aria-hidden="true" viewBox="0 0 24 24"><use href="#i-volume"/></svg>
          <svg class="player__icone-volume-baixo" aria-hidden="true" viewBox="0 0 24 24"><use href="#i-volume-baixo"/></svg>
          <svg class="player__icone-mudo" aria-hidden="true" viewBox="0 0 24 24"><use href="#i-mudo"/></svg>
        </button>
        <div class="player__volume-painel" id="volume-{escape(episodio_id)}" hidden>
          <input class="player__nivel" type="range" min="0" max="100" step="5" value="100" aria-label="Volume" aria-orientation="vertical">
        </div>
      </div>
      <p class="player__retomar" data-retomar hidden><span><span data-retomar-motivo>Você parou em</span> <span data-retomar-tempo></span>.</span>
        <button class="player__onde-parei" type="button" hidden></button>
        <button class="player__do-comeco" type="button" aria-label="Ouvir do começo">Do começo</button></p>
      <p class="player__aviso" role="status" data-player-aviso></p>
    </div></div>"""


def _votos(episodio_id: str, api: str) -> str:
    """Curti / não curti. Sem API configurada, nada aparece; sem JS, o CSS esconde (o voto depende do fetch)."""
    if not api:
        return ""
    eid = escape(episodio_id)
    opcoes = "".join(
        f'''<button class="votos__opcao" type="button" data-voto="{voto}" aria-pressed="false">'''
        f'''<svg aria-hidden="true" viewBox="0 0 24 24"><use href="#i-{voto}"/></svg>{rotulo}</button>'''
        for voto, rotulo in (("curti", "Curti"), ("nao_curti", "Não curti"))
    )
    return f"""
    <div class="votos" role="group" aria-labelledby="votos-{eid}" data-episodio="{eid}" data-api="{escape(api)}">
      <p class="votos__pergunta" id="votos-{eid}">Curtiu o episódio?</p>{opcoes}
      <button class="votos__recado" type="button" data-abrir-recado aria-expanded="false"
        aria-controls="form-recado-{eid}">Deixar um recado</button>
      <form class="recado" id="form-recado-{eid}" data-recado hidden>
        <label class="recado__rotulo" for="recado-{eid}">Seu recado sobre o episódio <span>Vai só pra quem faz o podcast.</span></label>
        <textarea class="recado__texto" id="recado-{eid}" name="texto" rows="3" minlength="3" maxlength="1000" required></textarea>
        <div class="recado__isca"><label>Site <input name="site" tabindex="-1" autocomplete="off"></label></div>
        <button class="votos__opcao" type="submit">Enviar recado</button>
        <p class="recado__aviso" data-recado-aviso></p>
      </form>
      <p class="so-leitor" role="status" data-votos-status></p>
    </div>"""


def _objetivos_e_desafio(episodio: Mapping[str, Any], roteiro: Mapping[str, Any], nivel: str = "h4") -> str:
    """`nivel` é h2 na página do episódio (logo abaixo do h1) e h4 nas listas, para os títulos não pularem nível."""
    objetivos = "".join(f"<li>{escape(o)}</li>" for o in episodio.get("objetivos", []))
    return f"""<div class="episodio__detalhes">
      <div>
        <{nivel} class="detalhes__titulo">Ao final, você deve conseguir</{nivel}>
        <ul class="lista-marcada">{objetivos}</ul>
      </div>
      <div class="desafio">
        <{nivel} class="detalhes__titulo">Desafio do episódio</{nivel}>
        <p>{_texto_quebravel(roteiro.get('desafio', ''))}</p>
        {_desafio_iniciante(roteiro)}
      </div>
    </div>"""


def _desafio_iniciante(roteiro: Mapping[str, Any]) -> str:
    """A variante para quem ainda não trabalha na área. Roteiros antigos não têm, e aí nada aparece."""
    texto = " ".join(str(roteiro.get("desafio_iniciante") or "").split())
    if not texto:
        return ""
    return f'<p class="desafio__iniciante"><strong>Ainda não trabalha na área?</strong> {_texto_quebravel(texto)}</p>'


def _texto_quebravel(texto: str) -> str:
    """O texto escapado, com ponto de quebra depois de cada barra: um caminho como .github/workflows/x.yml
    quebra entre as pastas em tela estreita, em vez de no meio do nome."""
    return "/<wbr>".join(escape(parte) for parte in str(texto).split("/"))


def _selo(item: Mapping[str, Any]) -> str:
    """Quantas afirmações a segunda IA revisou, e o link para o relatório: quem duvidar confere."""
    revisoes = item["revisoes"]
    if not revisoes:
        return ""
    afirmacoes = len(revisoes[-1].get("afirmacoes", []))
    relatorio = item["relatorio"]
    return (f'<p class="selo"><svg aria-hidden="true" viewBox="0 0 24 24"><use href="#i-check"/></svg>'
            f"{afirmacoes} afirmações revisadas por uma 2ª IA, aprovado na {len(revisoes)}ª revisão · "
            f'<a href="{escape(relatorio)}" rel="noopener">ver o relatório</a></p>')


def _dobra_transcricao(roteiro: Mapping[str, Any], personas: Mapping[str, Any], link: str | None = None) -> str:
    """Na página do episódio, a transcrição inteira, em texto corrido. Nas listas (`link` dado), só o caminho até
    ela: as transcrições eram 75% do peso do arquivo, e a mesma fala em duas URLs dividia o buscador."""
    falas = roteiro.get("falas", [])
    palavras = f'{sum(len(f["texto"].split()) for f in falas):,}'.replace(",", ".")
    if link is not None:
        return (f'<a class="dobra dobra--link" href="{escape(link)}#transcricao">Transcrição '
                f'<span class="dobra__extra">{palavras} palavras</span><span aria-hidden="true">→</span></a>')
    transcricao = "\n".join(
        f'<p><span class="fala__quem fala__quem--{escape(f["persona"])}">'
        f'{escape(personas.get(f["persona"], {}).get("nome", f["persona"]))}</span>{escape(f["texto"])}</p>'
        for f in falas
    )
    return f"""<details class="dobra" id="transcricao">
      <summary>Transcrição <span class="dobra__extra">{palavras} palavras</span></summary>
      <div class="transcricao transcricao--corrida" role="region" aria-label="Transcrição do episódio">{transcricao}</div>
    </details>"""


def _fontes(roteiro: Mapping[str, Any]) -> str:
    return f'<ul class="fontes">{"".join(f"<li>{escape(f)}</li>" for f in roteiro.get("fontes", []))}</ul>'


def _links(item: Mapping[str, Any], link_permanente: str) -> str:
    """Sem JS, "Compartilhar" é só o link da página. Com JS, ele abre o compartilhar do aparelho ou copia o
    endereço, sem recarregar a página nem cortar o áudio (#118)."""
    eid = escape(item["episodio"]["id"])
    return f"""<p class="episodio__links"><a href="{escape(item['publicacao']['url_audio'])}" download>Baixar o MP3</a>
      <span aria-hidden="true">·</span> <a href="{escape(link_permanente)}" data-compartilhar="{eid}">Compartilhar</a></p>"""


_ESTADO_DO_PROXIMO = {
    AGUARDANDO_PUBLICACAO: "Já está escrito e revisado: sai na próxima publicação.",
    AGUARDANDO_COTA: "Tivemos um problema interno ao gravar a voz deste episódio. O roteiro já está pronto, e ele sai em breve.",
}
# Para o ouvinte, e não no vocabulário da pipeline (achado B2 da investigação de HX, #5).
_ESTADO_PADRAO = "É o próximo da fila: as fontes já foram conferidas, e ele deve sair na próxima publicação."


_DIAS_POR_EXTENSO = {"segunda": "segunda", "terca": "terça", "quarta": "quarta", "quinta": "quinta",
                     "sexta": "sexta", "sabado": "sábado", "domingo": "domingo"}


def _nome_da_saga(sid: str) -> str:
    return next((nome for id_, nome, _ in SAGAS if id_ == sid), sid)


def _vez_da_saga(config: Mapping[str, Any], saga_id: str) -> str:
    """Por que o próximo é desta saga, lido de agenda.modo para o texto não mentir quando o modo mudar."""
    agenda = config["agenda"]
    vez = f"Agora é a vez da saga {_nome_da_saga(saga_id)}"
    if agenda["modo"] == "rotacao_semanal":
        return f"{vez}: cada dia da semana é de uma saga, e o episódio sai na saga do dia."
    if agenda["modo"] == "saga_unica":
        return f"{vez}: por enquanto, todos os episódios saem dela, na ordem do currículo."
    return f"{vez}: as sagas se revezam, e sai a que está há mais tempo sem episódio novo."


def _ordem_dos_episodios(config: Mapping[str, Any]) -> str:
    agenda = config["agenda"]
    if agenda["modo"] == "rotacao_semanal":
        rotacao = agenda["rotacao_semanal"]
        dias = ", ".join(f"{_DIAS_POR_EXTENSO[dia]} {_nome_da_saga(rotacao[dia])}"
                         for dia in DIAS_DA_SEMANA if dia in rotacao)
        regra = f"Cada dia da semana é de uma saga ({dias}), e dentro dela os episódios seguem o currículo."
    elif agenda["modo"] == "saga_unica":
        regra = (f"Por enquanto sai uma saga só, {_nome_da_saga(agenda['saga_unica'])}, "
                 "um episódio depois do outro, na ordem do currículo.")
    else:
        regra = ("As sagas se revezam: sai a que está há mais tempo sem episódio novo, "
                 "e dentro dela o próximo do currículo.")
    if config["episodio"].get("exigir_referencias_verificadas"):
        regra += " Só entra na vez o episódio com as referências já conferidas no livro; se não tiver, passa a vez."
    return regra


def _secao_proximo(proximo: Proximo | None, config: Mapping[str, Any]) -> str:
    if proximo is None:
        return _secao_proximo_vazio()
    objetivos = "".join(f"<li>{escape(o)}</li>" for o in proximo.episodio.dados.get("objetivos", []))
    aprendizado = f"""
      <h3 class="proximo__rotulo">Ao final, você deve conseguir</h3>
      <ul class="lista-marcada">{objetivos}</ul>""" if objetivos else ""
    estado = _ESTADO_DO_PROXIMO.get(proximo.estado, _ESTADO_PADRAO)
    return f"""<section class="secao secao--sem-topo" id="proximo">
  <div class="largura">
    <article class="proximo" data-saga="{escape(proximo.saga.id)}">
      {_etiqueta(proximo.saga, proximo.episodio.id)}
      <div class="proximo__capa" aria-hidden="true"><span class="proximo__codigo">{_codigo(proximo.episodio.id)}</span></div>
      <div class="proximo__corpo">
        <p class="sobretitulo">Próximo episódio</p>
        <h2 class="proximo__titulo">{escape(proximo.episodio.titulo)}</h2>
        <p class="proximo__vez">{escape(_vez_da_saga(config, proximo.saga.id))}</p>{aprendizado}
        <p class="proximo__estado">{escape(estado)}</p>
      </div>
    </article>
  </div>
</section>"""


def _secao_proximo_vazio() -> str:
    return """<section class="secao secao--sem-topo" id="proximo">
  <div class="largura">
    <article class="proximo proximo--vazio">
      <div class="proximo__capa" aria-hidden="true"><svg class="proximo__peba" viewBox="0 0 128 80"><use href="#peba"/></svg></div>
      <div class="proximo__corpo">
        <p class="sobretitulo">Próximo episódio</p>
        <h2 class="proximo__titulo">Ainda cavando o próximo</h2>
        <p class="proximo__texto">Episódio novo só sai depois que as referências dele são conferidas no livro.
          Assim que isso acontecer, ele aparece aqui e chega sozinho no seu app de podcast.</p>
        <p class="proximo__acao"><a class="botao botao--contorno" href="#assinar">Assinar o feed</a></p>
      </div>
    </article>
  </div>
</section>"""


def _secao_vozes(personas: Mapping[str, Any]) -> str:
    nomes_saga = {sid: nome for sid, nome, _ in SAGAS}
    cartoes = []
    ordem = sorted(personas.values(), key=lambda p: (p.get("papel") != "apresentador", p["nome"]))
    for persona in ordem:
        cor = ""
        if persona.get("papel") == "apresentador":
            papel = "Apresentador, em todas as sagas"
        else:
            sagas_da_voz = [s for s in persona.get("sagas", []) if s in nomes_saga]
            nomes = [nomes_saga[s] for s in sagas_da_voz]
            papel = f"Voz convidada da saga {', '.join(nomes)}" if nomes else "Voz convidada"
            # A voz convidada veste a cor da saga dela; o apresentador fica sem, porque está em todas.
            cor = f' data-saga="{escape(sagas_da_voz[0])}"' if sagas_da_voz else ""
        bordao = (persona.get("bordoes") or [""])[0]
        cartoes.append(f"""<article class="voz voz--{escape(persona['id'])}"{cor}>
  <img class="voz__retrato" src="avatares/cartao/{escape(persona['id'])}.svg" alt="" width="400" height="400" loading="lazy">
  <h3>{escape(persona['nome'])}</h3>
  <p class="voz__papel">{escape(papel)}</p>
  <p class="voz__historico" id="historico-{escape(persona['id'])}">{escape(' '.join(persona.get('historico', '').split()))}</p>
  <button class="voz__mais" type="button" aria-expanded="false" aria-controls="historico-{escape(persona['id'])}">Ler a história</button>
  {f'<blockquote class="voz__bordao">{escape(bordao)}</blockquote>' if bordao else ''}
</article>""")
    return f"""<section class="secao secao--alternada" id="vozes">
  <div class="largura">
    <div class="secao__cabeca">
      <p class="sobretitulo">Quem conversa</p>
      <h2 class="secao__titulo">Uma pessoa pergunta, a outra já errou antes</h2>
      <p class="secao__lead">As vozes são personagens fictícios, com história fixa e voz sintética. Quem apresenta faz
        as perguntas que você faria; quem é convidado desmonta a resposta fácil e conta o que viu dar errado. As
        histórias são inventadas para ilustrar; os conceitos passam pela revisão.</p>
    </div>
    <div class="vozes">{''.join(cartoes)}</div>
  </div>
</section>"""


def _secao_sagas(sagas: Mapping[str, Any], publicados: Sequence[Mapping[str, Any]]) -> str:
    por_saga: dict[str, int] = {}
    for item in publicados:
        por_saga[item["saga"].id] = por_saga.get(item["saga"].id, 0) + 1
    cartoes = []
    for indice, (sid, nome, pergunta) in enumerate(SAGAS, start=1):
        saga = sagas.get(sid)
        feitos = por_saga.get(sid, 0)
        if saga and feitos:
            total = len(saga.episodios)
            estado = f'<span class="saga__estado saga__estado--ativa">No ar · {feitos} de {total}</span>'
            progresso = f'<span class="saga__progresso" style="--p:{feitos / total if total else 0:.3f}"></span>'
            classe = "saga saga--ativa"
            # Sem JS o filtro não roda e o link abre a lista completa, que continua servindo.
            titulo = (f'<a class="saga__link" href="{PAGINA_EPISODIOS}?saga={escape(sid)}">{escape(nome)}'
                      '<span class="so-leitor">: ver os episódios</span></a>')
            ver = '<span class="saga__ver" aria-hidden="true">Ver episódios →</span>'
        else:
            estado = '<span class="saga__estado">Em breve</span>'
            progresso = ""
            classe = "saga"
            titulo = escape(nome)
            ver = ""
        cartoes.append(f"""<li class="{classe}" data-saga="{escape(sid)}">
  <span class="saga__numero">{indice:02d}</span>
  <h3>{titulo}</h3>
  <p>{escape(pergunta)}</p>
  {estado}{progresso}{ver}
</li>""")
    return f"""<section class="secao" id="sagas">
  <div class="largura">
    <div class="secao__cabeca">
      <p class="sobretitulo">O caminho inteiro</p>
      <h2 class="secao__titulo">Sete sagas, uma pergunta cada</h2>
      <p class="secao__lead">Do código à estratégia da empresa. Cada saga tem seu currículo, suas referências
        e sua convidada, e um tema pertence à saga cuja pergunta ele responde.</p>
    </div>
    <div class="varal">
      <ol class="sagas">{''.join(cartoes)}</ol>
    </div>
  </div>
</section>"""


def _secao_como(config: Mapping[str, Any]) -> str:
    """As etapas num cordão, com quem faz cada uma (humano, IA ou código): gente nas duas pontas, máquina no meio.
    O processo diz que há gente, e não quem: a autoria do projeto fica na Sobre."""
    revisoes = max_revisoes(config["revisao"]["max_ciclos"])
    quem = {"humano": "Humano", "ia": "IA", "codigo": "Código"}
    passos = [
        ("humano", "Currículo", "Uma pessoa escolhe a obra e o capítulo de cada episódio e confere que a fonte "
                                "existe e trata do tema. Objetivos e pré-requisitos também são escritos à mão."),
        ("codigo", "A vez de cada saga", _ordem_dos_episodios(config)),
        ("ia", "Caso", "Busca uma notícia recente que ilustre o tema. Se nenhuma servir, usa um cenário hipotético "
                       "e avisa."),
        ("ia", "Roteiro", "Uma IA escreve o diálogo seguindo a história e o jeito de falar de cada personagem."),
        ("ia", "Revisão", f"Uma nova sessão da IA, que não viu como o roteiro foi feito, revisa cada afirmação com o que "
                          f"sabe e, na dúvida, com uma busca. São até {revisoes} revisões."),
        ("codigo", "Voz e feed", "O áudio é sintetizado, montado com a vinheta e publicado no feed, com as fontes "
                                 "nas notas."),
        ("humano", "Escuta", "Depois de publicado, o episódio é ouvido por uma pessoa, que registra o que achou e "
                             "manda regravar se o áudio saiu ruim."),
    ]
    # O "reprovou" diz "não sai hoje" porque o episódio volta à fila depois de corrigido (docs/fluxo-do-episodio.md).
    carimbos = {"Revisão": f'<p class="carimbo-regra"><strong class="so-leitor">Regra: </strong>'
                           f"Reprovou {revisoes} vezes?<br>Não sai hoje.</p>"}
    itens = "\n".join(
        f'<li class="passo passo--{papel}"><h3><span class="passo__num">{i}</span> {escape(t)}</h3>'
        f'<span class="passo__quem passo__quem--{papel}"><span class="so-leitor">Quem faz: </span>{escape(quem[papel])}</span>'
        f"<p>{escape(d)}</p>{carimbos.get(t, '')}</li>"
        for i, (papel, t, d) in enumerate(passos, start=1)
    )
    return f"""<section class="secao secao--escura" id="como">
  <div class="largura">
    <div class="secao__cabeca">
      <p class="sobretitulo">Como cada episódio nasce</p>
      <h2 class="secao__titulo">Feito por IA, com gente nas duas pontas</h2>
      <p class="secao__lead">Ninguém grava: as vozes são sintéticas. Mas tem curadoria humana das fontes antes e
        escuta humana depois, e cada etapa fica registrada no repositório, com uma regra simples: roteiro que a
        revisão reprova não vai ao ar.</p>
    </div>
    <ol class="cordao" role="list">{itens}</ol>
  </div>
</section>"""


def _quebravel(url: str) -> str:
    """O endereço escapado, com ponto de quebra depois de cada barra do caminho, para caber em tela estreita sem cortar."""
    esquema, separador, resto = url.partition("://")
    if not separador:
        return escape(url)
    return escape(esquema + separador) + "/<wbr>".join(escape(parte) for parte in resto.split("/"))


def link_do_antennapod(url_feed: str, titulo: str) -> str:
    """O link de assinar documentado pelo AntennaPod: com o app, o Android abre direto na tela de assinar; sem
    ele, a página do AntennaPod explica como instalar ou assinar à mão (#116)."""
    return f"{ANTENNAPOD_ASSINAR}?{urlencode({'url': url_feed, 'title': titulo})}"


def _secao_assinar(url_feed: str, meta: Mapping[str, Any], beta: bool = False,
                   apps: Sequence[AppDeUmToque] = ()) -> str:
    """Os apps de um toque vêm primeiro: são os únicos caminhos que não pedem saber o que é RSS. Só o primeiro
    é cheio, porque uma ação principal só aponta para um lugar; os outros e o AntennaPod, que é um toque mas só
    no Android, vêm em contorno."""
    antennapod = (f'<a class="botao botao--contorno" href="{escape(link_do_antennapod(url_feed, nome_nos_apps(meta)))}">'
                  "Assinar no AntennaPod</a>")
    outros_apps = ("Em qualquer outro app de podcast que aceite RSS, como Pocket Casts, Apple Podcasts\n"
                   "        ou Overcast, cole o endereço do feed. Episódio novo chega sozinho.")
    if apps:
        nos_apps = [f"no {app.nome}" for app in apps]
        titulo = f"Assine {_lista(nos_apps + ['pelo feed'], 'ou')}"
        um_toque = _lista(nos_apps + ["no AntennaPod"], "e")
        lead = f"{um_toque[0].upper()}{um_toque[1:]} é um toque. {outros_apps}"
        botoes = "\n        ".join([_botao_do_app(app, principal=posicao == 0) for posicao, app in enumerate(apps)]
                                   + [antennapod])
    else:
        titulo = "Assine pelo feed"
        em_breve = " No Spotify em breve; por enquanto, pelo feed." if beta else ""
        lead = f"No AntennaPod é um toque. {outros_apps}{em_breve}"
        botoes = antennapod
    acao = f'\n      <p class="assinar__acoes">{botoes}</p>'
    return f"""<section class="secao" id="assinar">
  <div class="largura assinar">
    <div>
      <p class="sobretitulo">Ouça no seu app</p>
      <h2 class="secao__titulo">{titulo}</h2>
      <p class="secao__lead">{lead}</p>{acao}
    </div>
    <div class="feed">
      <p class="feed__rotulo">Endereço do feed</p>
      <div class="feed__linha">
        <code id="url-feed" class="feed__url">{_quebravel(url_feed)}</code>
        <button class="botao feed__copiar" type="button" data-copiar="url-feed">Copiar</button>
      </div>
      <p class="feed__extra"><a href="{escape(url_feed)}">Feed em XML, para quem já usa RSS</a>
        <a href="{escape(meta['url_repositorio'])}">Código e roteiros no GitHub</a></p>
    </div>
  </div>
</section>"""


def _botao_do_app(app: AppDeUmToque, principal: bool) -> str:
    # alt vazio: o texto do botão já diz a marca, e o leitor de tela não precisa ouvi-la duas vezes.
    icone = (f'<img class="botao__marca" src="{app.icone}" alt="" width="{app.largura_do_icone}" height="22">'
             if app.icone else "")
    classe = "botao" if principal else "botao botao--contorno"
    return f'<a class="{classe}" href="{escape(app.url)}">{icone}Ouvir no {escape(app.nome)}</a>'


def _lista(itens: Sequence[str], conjuncao: str) -> str:
    """Enumeração em português: "a", "a e b", "a, b e c"."""
    return f" {conjuncao} ".join([", ".join(itens[:-1]), itens[-1]]) if len(itens) > 1 else "".join(itens)


# ---------------------------------------------------------------- sobre


def _sobre_definicao(meta: Mapping[str, Any], criador: str) -> str:
    """O primeiro parágrafo responde sozinho o que é o podcast: é o trecho que uma IA tende a citar."""
    sagas = _lista([nome for _, nome, _ in SAGAS], "e")
    return f"""<section class="secao sobre" id="sobre">
  <div class="largura">
    <div class="secao__cabeca">
      <p class="sobretitulo">Sobre</p>
      <h1 class="secao__titulo">O que é o {escape(meta['titulo'])}</h1>
    </div>
    <p class="sobre__definicao">O {escape(meta['titulo'])} é um podcast diário em português sobre arquitetura
      de software, criado por {escape(criador)}. São sete sagas ({escape(sagas)}), com episódios de 15 a
      20 minutos em forma de diálogo e um desafio prático no fim de cada um. O conteúdo é gerado por
      inteligência artificial, com curadoria humana: as fontes de cada episódio são escolhidas e conferidas à
      mão, uma segunda IA revisa as afirmações do roteiro antes do áudio, e cada episódio é ouvido por uma pessoa
      depois de publicado.</p>
  </div>
</section>"""


def _sobre_proposta() -> str:
    sagas = "".join(
        f'<li data-saga="{escape(sid)}"><strong>{escape(nome)}</strong> {escape(pergunta)}</li>'
        for sid, nome, pergunta in SAGAS
    )
    return f"""<section class="secao secao--sem-topo" id="proposta">
  <div class="largura sobre__bloco">
    <h2 class="secao__titulo secao__titulo--menor">Pra quem é</h2>
    <div class="sobre__texto">
      <p>Pra quem programa e quer entender por que os sistemas são desenhados do jeito que são: de quem está
        começando na área a quem já escreve código todo dia e quer dar o passo para a arquitetura.</p>
      <p>Cada saga tem um currículo próprio, com os episódios em ordem, e responde a uma pergunta:</p>
      <ul class="sobre__sagas">{sagas}</ul>
    </div>
  </div>
</section>"""


def _sobre_como(meta: Mapping[str, Any]) -> str:
    return f"""<section class="secao secao--alternada" id="como-e-feito">
  <div class="largura sobre__bloco">
    <h2 class="secao__titulo secao__titulo--menor">Como é feito</h2>
    <div class="sobre__texto">
      <p>Antes de tudo, uma pessoa escolhe a obra e o capítulo de cada episódio e confere que a fonte existe e
        trata do tema. Uma IA escreve o roteiro a partir desse currículo. Outra IA, sem ver como o roteiro foi
        feito, revisa cada afirmação com o que sabe e, na dúvida, com uma busca; se o roteiro não for
        aprovado, o episódio não sai. Depois, as vozes são sintetizadas e o episódio vai para o feed.</p>
      <p>Por último, cada episódio é ouvido por uma pessoa depois de publicado, que registra o que achou e manda
        regravar quando o áudio sai ruim. A revisão tem um limite que vale dizer: a revisora é do mesmo modelo que a roteirista e
        pode ter os mesmos pontos cegos. Por isso cada relatório de revisão fica aberto, ao lado do roteiro.</p>
      <p>Tudo fica registrado e aberto no repositório: currículo, roteiros, revisões e código.</p>
      <p class="sobre__acoes"><a class="botao botao--contorno" href="../#como">Ver as etapas</a>
        <a class="botao botao--contorno" href="{escape(meta['url_repositorio'])}">Código e roteiros no GitHub</a></p>
    </div>
  </div>
</section>"""


def _sobre_quem_faz(criador: Mapping[str, Any]) -> str:
    # Cada pedaço entre "·" não quebra por dentro: a linha quebra entre eles ("Natal, RN" fica junto).
    partes = [p.strip() for campo in (criador["papel"], criador["cidade"]) for p in campo.split("·") if p.strip()]
    linha = " · ".join(f'<span class="criador__parte">{escape(parte)}</span>' for parte in partes)
    papel = f'<p class="criador__papel">{linha}</p>' if linha else ""
    bio = f'<p class="criador__bio">{escape(criador["bio"])}</p>' if criador["bio"] else ""
    links = "".join(
        f'<a class="botao botao--contorno botao--pequeno" href="{escape(link["url"])}" rel="me noopener">'
        f'{escape(_rotulo_do_link(link))}<svg aria-hidden="true" viewBox="0 0 24 24"><use href="#i-fora"/></svg></a>'
        for link in criador["links"]
    )
    links_html = f'<p class="criador__links">{links}</p>' if links else ""
    retrato = (f'<img class="criador__foto" src="../{escape(criador["foto"])}" alt="Foto de {escape(criador["nome"])}"'
               ' width="104" height="104" loading="lazy" decoding="async">'
               if criador["foto"] else
               f'<div class="criador__inicial" aria-hidden="true">{escape(criador["nome"][:1])}</div>')
    return f"""<section class="secao" id="quem-faz">
  <div class="largura sobre__bloco">
    <h2 class="secao__titulo secao__titulo--menor">Quem faz</h2>
    <article class="criador">
      {retrato}
      <div>
        <h3 class="criador__nome">{escape(criador["nome"])}</h3>
        {papel}
        {bio}
        {links_html}
      </div>
    </article>
  </div>
</section>"""


def _sobre_beta(meta: Mapping[str, Any], no_spotify: bool = False) -> str:
    """Recado do criador, em primeira pessoa: o que já é firme, o que pode mudar e como avisar um erro."""
    ainda_fora = "" if no_spotify else " Ainda não está no\n        Spotify."
    return f"""<section class="secao secao--sem-topo" id="beta">
  <div class="largura sobre__bloco">
    <h2 class="secao__titulo secao__titulo--menor">Ainda é beta</h2>
    <div class="sobre__texto">
      <p>O {escape(meta['titulo'])} sai todo dia, mas o jeito de fazer ainda está mudando, e por isso a sua opinião
        pesa agora mais do que vai pesar depois.</p>
      <p><strong>O que já é firme:</strong> as fontes de cada episódio são escolhidas e conferidas à mão, nenhum
        roteiro sai sem passar na revisão, e o link de cada episódio não muda.</p>
      <p><strong>O que pode mudar:</strong> as vozes, o visual, a numeração e a ordem das sagas.{ainda_fora}</p>
      <p><strong>O que pode dar errado:</strong> uma voz que tropeça, um dia sem episódio, um erro que passou na
        revisão. Achou um? Me conta. Eu corrijo e, se precisar, regravo.</p>
    </div>
  </div>
</section>"""


def _sobre_fala_comigo(meta: Mapping[str, Any]) -> str:
    repositorio = meta["url_repositorio"].rstrip("/")
    return f"""<section class="secao secao--sem-topo" id="fala-comigo">
  <div class="largura sobre__bloco">
    <h2 class="secao__titulo secao__titulo--menor">Fala comigo</h2>
    <div class="sobre__texto">
      <p>Sobre um episódio, use o <strong>Deixar um recado</strong> na página dele: chega só pra mim. Para uma ideia
        ou um problema no site ou no podcast, abra uma issue no GitHub. Lá fica público, e dá pra acompanhar.</p>
      <p class="sobre__acoes">
        <a class="botao botao--contorno" href="{escape(repositorio)}/issues/new?template=1-ideia.yml">Sugerir uma ideia</a>
        <a class="botao botao--contorno" href="{escape(repositorio)}/issues/new?template=2-bug.yml">Avisar um problema</a>
      </p>
    </div>
  </div>
</section>"""


def _rotulo_do_link(link: Mapping[str, str]) -> str:
    """"GitHub · lucas-jdev": o nome do serviço e o usuário, que é o último pedaço da URL."""
    usuario = link["url"].rsplit("/", 1)[-1]
    rotulo = link["rotulo"] or link["url"].split("/")[2]
    return f"{rotulo} · {usuario}" if usuario and "." not in usuario else rotulo


def _sobre_nome(meta: Mapping[str, Any]) -> str:
    return f"""<section class="secao secao--sem-topo" id="nome">
  <div class="largura sobre__bloco">
    <div>
      <h2 class="secao__titulo secao__titulo--menor">Por que {escape(meta['titulo'])}</h2>
      <svg class="sobre__peba" viewBox="0 0 128 80" aria-hidden="true"><use href="#peba"/></svg>
    </div>
    <div class="sobre__texto">
      <p>O nome vem do tatu-peba, bicho do Nordeste, de onde o {escape(meta['titulo'])} é feito, que cava a terra
        até achar o que procura. Daí o lema: cava até achar o porquê. Não tem relação com PEBCAK, a gíria de
        suporte técnico.</p>
    </div>
  </div>
</section>"""


def _rodape(meta: Mapping[str, Any], config: Mapping[str, Any], raiz: str = "") -> str:
    credito = (config.get("audio", {}).get("vinheta") or {}).get("credito", "")
    credito_html = f"<p>{escape(credito)}</p>" if credito else ""
    return f"""<footer class="rodape">
  <div class="faixa faixa--fina" role="presentation"></div>
  <div class="largura rodape__grade">
    <div class="rodape__marca">
      <svg viewBox="0 0 128 80" aria-hidden="true"><use href="#peba"/></svg>
      <p><strong>{escape(meta['titulo'])}</strong><br>Cava até achar o porquê.</p>
    </div>
    <div class="rodape__texto">
      <p>Conteúdo gerado por inteligência artificial, com fontes escolhidas à mão e afirmações revisadas por
        uma segunda IA.
        Episódios e roteiros sob {escape(meta['licenca'])}; código sob MIT.</p>
      {credito_html}
      <p class="rodape__links"><a href="{escape(meta['url_repositorio'])}" data-repositorio>Repositório</a> · <a href="{raiz}feed.xml">RSS</a>
        · <a href="{raiz}{PAGINA_SOBRE}">{escape(_config_do_site(config)["criador"]["nome"])}</a></p>
    </div>
  </div>
</footer>"""


# ---------------------------------------------------------------- SVG e esqueleto


# O tatu-peba em traço de xilogravura: massa de tinta com os cortes das cintas.
_SIMBOLOS = """<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <symbol id="peba" viewBox="0 0 128 80">
    <path fill="currentColor" d="M104 55c9 1 16 6 22 15-8-3-15-6-23-7z"/>
    <path fill="currentColor" d="M36 59h8v9a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2zm14 0h8v9a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2zm34 0h8v9a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2zm14 0h8v9a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2z"/>
    <path fill="currentColor" d="M28 60c0-27 19-44 42-44s40 17 40 44z"/>
    <path fill="currentColor" d="M36 44c-9-2-18 2-25 8L3 59c-1 1-1 4 2 4h30z"/>
    <path fill="currentColor" d="M33 47c-3-6-2-13 2-15 3 3 3 10 0 15z"/>
    <g fill="none" stroke="var(--corte, #f4ecdd)" stroke-linecap="round">
      <path stroke-width="2.4" d="M50 23c-3 11-4 24-4 34M61 18c-2 12-2 26-2 39M72 17c0 13 0 27 0 40M83 19c2 12 2 25 2 38M94 25c3 10 4 21 4 32"/>
      <path stroke-width="1.6" d="M32 56c24-3 50-3 76 0"/>
      <path stroke-width="1.4" d="M38 30l4 3m-6 4 4 2m62-9-4 3m6 4-4 2"/>
    </g>
    <circle cx="16" cy="54" r="1.8" fill="var(--corte, #f4ecdd)"/>
  </symbol>
  <symbol id="i-play" viewBox="0 0 24 24"><path fill="currentColor" d="M7 4.5v15a1 1 0 0 0 1.5.86l12.5-7.5a1 1 0 0 0 0-1.72L8.5 3.64A1 1 0 0 0 7 4.5z"/></symbol>
  <symbol id="i-pause" viewBox="0 0 24 24"><path fill="currentColor" d="M6 4h4v16H6zm8 0h4v16h-4z"/></symbol>
  <symbol id="i-volume" viewBox="0 0 24 24"><path fill="currentColor" d="M3 9.5v5h4l5.5 4.5v-14L7 9.5z"/><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" d="M15.5 9a4 4 0 0 1 0 6M18.5 6.5a7.5 7.5 0 0 1 0 11"/></symbol>
  <symbol id="i-volume-baixo" viewBox="0 0 24 24"><path fill="currentColor" d="M3 9.5v5h4l5.5 4.5v-14L7 9.5z"/><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" d="M15.5 9a4 4 0 0 1 0 6"/></symbol>
  <symbol id="i-mudo" viewBox="0 0 24 24"><path fill="currentColor" d="M3 9.5v5h4l5.5 4.5v-14L7 9.5z"/><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" d="m16 9.5 5 5m0-5-5 5"/></symbol>
  <symbol id="i-curti" viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round" d="M3 10h4v10H3zm4 0 4-7c1.6 0 2.6 1.3 2.2 2.8L12.6 9H19a2 2 0 0 1 2 2.3l-1.2 6.9A2 2 0 0 1 17.8 20H7"/></symbol>
  <symbol id="i-nao_curti" viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round" transform="rotate(180 12 12)" d="M3 10h4v10H3zm4 0 4-7c1.6 0 2.6 1.3 2.2 2.8L12.6 9H19a2 2 0 0 1 2 2.3l-1.2 6.9A2 2 0 0 1 17.8 20H7"/></symbol>
  <symbol id="i-fora" viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" d="M14 4h6v6m0-6-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></symbol>
  <symbol id="i-compartilhar" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="18" cy="5.5" r="2.6"/><circle cx="6" cy="12" r="2.6"/><circle cx="18" cy="18.5" r="2.6"/><path d="m8.3 10.8 7.4-4.1m-7.4 6.5 7.4 4.1"/></g></symbol>
  <symbol id="i-check" viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" d="m5 12.5 4.5 4.5L19 7.5"/></symbol>
</svg>"""


# A toca: do chão até o porquê, atravessando as camadas de terra.
_ILUSTRACAO_TOCA = """<figure class="toca" aria-label="Ilustração: um tatu-peba cava um túnel que atravessa três camadas de terra, chamadas o quê, como e por quê.">
  <svg viewBox="0 0 440 420" role="img" aria-hidden="true">
    <rect class="toca__camada1" x="0" y="120" width="440" height="100"/>
    <rect class="toca__camada2" x="0" y="220" width="440" height="100"/>
    <rect class="toca__camada3" x="0" y="320" width="440" height="100"/>
    <g class="toca__pedras">
      <circle cx="58" cy="168" r="5"/><circle cx="392" cy="196" r="4"/><circle cx="150" cy="270" r="6"/>
      <circle cx="402" cy="282" r="5"/><circle cx="40" cy="372" r="6"/><circle cx="118" cy="402" r="4"/>
      <ellipse cx="250" cy="190" rx="9" ry="5"/><ellipse cx="320" cy="350" rx="10" ry="5"/>
    </g>
    <path class="toca__tunel" d="M300 120c0 40-70 40-80 85s70 55 50 105-120 25-120 70"/>
    <path class="toca__tunel-borda" d="M300 120c0 40-70 40-80 85s70 55 50 105-120 25-120 70"/>
    <path class="toca__chao" d="M0 120h440"/>
    <g class="toca__mato">
      <path d="M40 120c2-10 6-16 12-20m-6 20c0-8-4-14-10-18m60 18c1-12 6-18 12-22m-6 22c-1-8-5-12-11-15"/>
      <path d="M352 120c2-12 7-19 14-23m-8 23c-1-9-6-15-12-18m50 18c1-8 4-13 9-16"/>
    </g>
    <ellipse class="toca__boca" cx="300" cy="121" rx="22" ry="5"/>
    <g class="toca__rotulos">
      <text x="424" y="176" text-anchor="end">o quê</text>
      <text x="424" y="276" text-anchor="end">como</text>
      <text x="424" y="376" text-anchor="end" class="toca__rotulo-fundo">por quê</text>
    </g>
    <svg x="40" y="334" width="140" height="88" viewBox="0 0 128 80" class="toca__peba"><use href="#peba"/></svg>
    <g class="toca__brilho"><circle cx="40" cy="392" r="3"/><circle cx="30" cy="378" r="2"/><circle cx="46" cy="374" r="2"/></g>
  </svg>
</figure>"""


_PAGINA = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script>document.documentElement.classList.add("js")</script>
<title>{titulo}</title>
<meta name="description" content="{descricao}">
<meta name="author" content="{autor}">
<meta name="robots" content="index, follow, max-image-preview:large">
{verificacao}<meta name="theme-color" content="#efe4c8">
<meta property="og:type" content="website">
<meta property="og:title" content="{titulo}">
<meta property="og:description" content="{descricao}">
<meta property="og:url" content="{url}">
<meta property="og:locale" content="pt_BR">
<meta property="og:site_name" content="{nome}">
<meta property="og:image" content="{imagem}">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="{imagem_largura}">
<meta property="og:image:height" content="{imagem_altura}">
<meta property="og:image:alt" content="{imagem_descricao}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{titulo}">
<meta name="twitter:description" content="{descricao}">
<meta name="twitter:image" content="{imagem}">
<meta name="twitter:image:alt" content="{imagem_descricao}">
<link rel="canonical" href="{url}">
<link rel="alternate" type="application/rss+xml" title="{nome}" href="{url_feed}">
<link rel="icon" href="{raiz}favicon.ico" sizes="48x48">
<link rel="icon" href="{raiz}favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{raiz}apple-touch-icon.png">
<link rel="preload" href="{raiz}fontes/literata-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="{raiz}fontes/literata-latin-700-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="{raiz}fontes/alfa-slab-one-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="{raiz}amarracao-verso.svg" as="image" fetchpriority="high">
<link rel="preload" href="{raiz}amarracao-frente.svg" as="image" fetchpriority="high">
<link rel="stylesheet" href="{raiz}estilo.css">
<script defer src="{raiz}app.js"></script>
{scripts}<script type="application/ld+json">{dados_estruturados}</script>
{analytics}
</head>
<body>
{simbolos}
<a class="pular" href="#{pular_para}">{pular_texto}</a>
{cabecalho}
<main>
{conteudo}
</main>
{rodape}
</body>
</html>
"""
