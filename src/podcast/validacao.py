"""Validação dos artefatos que a rotina do roteirista grava em episodios/<id>/.

É o portão do roteiro: o GitHub Actions só sintetiza um episódio cuja pasta passa por aqui
sem nenhum problema. A validação não confia no que a rotina diz de si mesma; ela confere
os arquivos.
"""

import hashlib
import json
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from podcast.dominio import Fala, Persona
from podcast.pronuncia import Pronuncia, aplicar_pronuncias
from podcast.tts.blocos import MAX_FALANTES_POR_REQUISICAO, agrupar_em_blocos

ROTEIRO = "roteiro.json"
NOTICIA = "noticia.json"
PASTA_REVISOES = "revisoes"
PUBLICACAO = "publicacao.json"
# Episódio aprovado que aguarda a cota diária do Gemini renovar (ADR 0011).
ESPERA_DE_COTA = "aguardando_cota.json"

VEREDITOS = frozenset({"correta", "incorreta", "imprecisa", "nao_verificavel"})
TIPOS_DE_CONTEXTO = frozenset({"noticia", "hipotetico"})
AVISO_IA = re.compile(r"\bIA\b|intelig[êe]ncia artificial", re.IGNORECASE)
PALAVRA = re.compile(r"\w+")
# O revisor corta a citação com "[...]" quando pula parte da fala.
OMISSAO = re.compile(r"\[\s*(?:\.\.\.|…)\s*\]")
ESPACOS = re.compile(r"\s+")
PONTUACAO_NAS_PONTAS = " .,;:!?…\"'“”‘’()"
# O apresentador apresenta o podcast e a pessoa convidada logo no começo, antes de entrar no tema.
FALAS_DA_APRESENTACAO = 3
FALAS_DO_FECHAMENTO = 3
PROMESSA_DE_DATA = re.compile(r"\bamanh[ãa]\b", re.IGNORECASE)
NAO_PALAVRA = re.compile(r"[^\w]+")


@dataclass(frozen=True)
class Orientacao:
    """O que o áudio diz ao ouvinte sobre onde ele está e como responder (#112).

    No app de podcast o áudio é a única interface: sem isso, quem continua uma saga não sabe
    em que ponto está, e quem quer responder não sabe onde.
    """

    saga: str
    posicao_por_extenso: str
    tem_proximo: bool
    aviso_ia: str
    pedido_de_retorno: str


@dataclass(frozen=True)
class OrcamentoDoTts:
    """Quantas requisições ao TTS um roteiro pode custar (#39, ADR 0013).

    No free tier do Gemini, um roteiro que custe mais do que a cota livre do dia nunca sai: a cota acaba
    no meio, os blocos já sintetizados se perdem e ele recomeça do zero no dia seguinte (ADR 0011). A conta
    é a do TTS, com a pronúncia aplicada e o mesmo agrupamento em blocos.
    """

    max_requisicoes: int
    max_caracteres_por_bloco: int
    personas: Mapping[str, Persona]
    pronuncias: tuple[Pronuncia, ...] = ()

    def blocos(self, falas: Sequence[Mapping[str, Any]]) -> list[list[Fala]]:
        para_o_tts = [Fala(self.personas[fala["persona"]], fala["texto"]) for fala in falas]
        return agrupar_em_blocos(aplicar_pronuncias(para_o_tts, self.pronuncias), self.max_caracteres_por_bloco)


@dataclass(frozen=True)
class VozesDasExperts:
    """Duas experts no mesmo episódio precisam soar diferentes (#40).

    A semelhança vem das impressões de referência do QA de voz, com a conta e o limite dele
    (`qa_voz.limites.vozes_confundiveis_max`); quem monta é o `regras_para`, para esta validação não
    depender do QA. Uma expert sem impressão (estreia) não barra: o QA de voz mede depois de publicar.
    """

    nomes: Mapping[str, str]
    limite: float
    semelhanca: Callable[[str, str], float | None]


@dataclass(frozen=True)
class Regras:
    episodio_id: str
    nome_podcast: str
    apresentador: str
    expert: str
    nome_expert: str
    personas_permitidas: frozenset[str]
    palavras_min: int
    palavras_max: int
    max_ciclos: int
    vereditos_reprovam: frozenset[str]
    nota_minima_relevancia: float
    urls_ja_usadas: frozenset[str]
    # None para roteiro já publicado: a regra vale do próximo episódio em diante e não pode
    # reprovar a regravação de um episódio que saiu antes dela.
    orientacao: Orientacao | None = None
    # None quando a config não define o teto: sem ele, a validação não conta requisições.
    orcamento: OrcamentoDoTts | None = None
    # None quando a config não define o limite de vozes confundíveis.
    vozes: VozesDasExperts | None = None

    @property
    def max_revisoes(self) -> int:
        return max_revisoes(self.max_ciclos)


def max_revisoes(max_ciclos: int) -> int:
    """Cada ciclo é uma revisão seguida de correção; a última correção precisa de uma revisão final."""
    return max_ciclos + 1


def hash_do_roteiro(roteiro: Any) -> str:
    """Hash do conteúdo do roteiro, independente de formatação e quebras de linha."""
    canonico = json.dumps(roteiro, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def contar_palavras(roteiro: dict[str, Any]) -> int:
    return sum(len(PALAVRA.findall(fala.get("texto", ""))) for fala in roteiro.get("falas", []))


def roteiro_aprovado(pasta: Path, regras: Regras) -> bool:
    return (pasta / ROTEIRO).exists() and not validar_episodio(pasta, regras)


def validar_episodio(pasta: Path, regras: Regras) -> list[str]:
    roteiro, problemas = _ler_json(pasta / ROTEIRO)
    if roteiro is None:
        return problemas

    problemas += _validar_roteiro(roteiro, regras)

    noticia, problemas_noticia = _ler_json(pasta / NOTICIA)
    problemas += problemas_noticia
    if noticia is not None:
        problemas += _validar_noticia(noticia, regras)

    problemas += _validar_revisoes(pasta / PASTA_REVISOES, roteiro, regras)
    return problemas


def _ler_json(arquivo: Path) -> tuple[Any, list[str]]:
    if not arquivo.exists():
        return None, [f"{arquivo.name}: arquivo não encontrado"]
    try:
        return json.loads(arquivo.read_text(encoding="utf-8")), []
    except json.JSONDecodeError as erro:
        return None, [f"{arquivo.name}: JSON inválido ({erro})"]


def _validar_roteiro(roteiro: Any, regras: Regras) -> list[str]:
    if not isinstance(roteiro, dict):
        return [f"{ROTEIRO}: precisa ser um objeto"]

    problemas = []
    if roteiro.get("episodio") != regras.episodio_id:
        problemas.append(f"{ROTEIRO}: episodio {roteiro.get('episodio')!r}, esperado {regras.episodio_id!r}")

    falas = roteiro.get("falas")
    if not isinstance(falas, list) or not falas:
        return problemas + [f"{ROTEIRO}: falas precisa ser uma lista não vazia"]

    for indice, fala in enumerate(falas):
        problemas += _validar_fala(indice, fala, regras)

    primeira = falas[0] if isinstance(falas[0], dict) else {}
    if primeira.get("persona") != regras.apresentador:
        problemas.append(f"{ROTEIRO}: a primeira fala precisa ser do apresentador ({regras.apresentador})")
    if not AVISO_IA.search(str(primeira.get("texto", ""))):
        problemas.append(f"{ROTEIRO}: a primeira fala precisa trazer o aviso de conteúdo gerado por IA")
    if not _menciona(primeira.get("texto"), regras.nome_podcast):
        problemas.append(f"{ROTEIRO}: a primeira fala precisa apresentar o {regras.nome_podcast}")
    problemas += _validar_apresentacao_do_expert(falas[:FALAS_DA_APRESENTACAO], regras)
    if regras.orientacao is not None:
        problemas += _validar_orientacao(falas, regras.orientacao)

    if not _texto_preenchido(roteiro.get("desafio")):
        problemas.append(f"{ROTEIRO}: desafio vazio")
    # Opcional: os roteiros anteriores ao desafio para iniciantes (#58) não têm o campo.
    if "desafio_iniciante" in roteiro and not _texto_preenchido(roteiro["desafio_iniciante"]):
        problemas.append(f"{ROTEIRO}: desafio_iniciante, quando existe, não pode ser vazio")

    fontes = roteiro.get("fontes")
    if not isinstance(fontes, list) or not fontes or not all(_texto_preenchido(f) for f in fontes):
        problemas.append(f"{ROTEIRO}: fontes precisa ser uma lista não vazia de textos")

    if not problemas:
        palavras = contar_palavras(roteiro)
        if not regras.palavras_min <= palavras <= regras.palavras_max:
            problemas.append(
                f"{ROTEIRO}: {palavras} palavras, fora da faixa {regras.palavras_min}-{regras.palavras_max}"
            )
        if regras.orcamento is not None:
            problemas += _validar_orcamento(falas, regras.orcamento)
        if regras.vozes is not None:
            problemas += _validar_dupla_de_experts(falas, regras.apresentador, regras.vozes)
    return problemas


def _validar_dupla_de_experts(falas: list[Any], apresentador: str, vozes: VozesDasExperts) -> list[str]:
    experts = list(dict.fromkeys(fala["persona"] for fala in falas if fala["persona"] != apresentador))
    problemas = []
    for i, uma in enumerate(experts):
        for outra in experts[i + 1:]:
            valor = vozes.semelhanca(uma, outra)
            if valor is not None and valor > vozes.limite:
                problemas.append(
                    f"{ROTEIRO}: {vozes.nomes[uma]} e {vozes.nomes[outra]} soam parecidas demais para o mesmo "
                    f"episódio: {_numero(valor)} (máx. {_numero(vozes.limite)}). Escolha outra dupla."
                )
    return problemas


def _numero(valor: float) -> str:
    return f"{valor:.2f}".replace(".", ",")


def _validar_orcamento(falas: list[Any], orcamento: OrcamentoDoTts) -> list[str]:
    blocos = orcamento.blocos(falas)
    if len(blocos) <= orcamento.max_requisicoes:
        return []
    problema = f"{ROTEIRO}: o roteiro dá {len(blocos)} requisições ao TTS (teto {orcamento.max_requisicoes})"
    cortes = cortes_por_terceira_voz(blocos)
    if cortes:
        blocos_fecharam = "bloco fechou" if cortes == 1 else "blocos fecharam"
        problema += f": {cortes} {blocos_fecharam} porque entrou uma terceira voz"
    return [problema + ". Junte falas curtas seguidas da mesma persona ou enxugue o roteiro."]


def cortes_por_terceira_voz(blocos: Sequence[Sequence[Fala]]) -> int:
    """Quantas divisas entre blocos vêm do limite de vozes: o bloco já tinha duas e a fala seguinte traz outra."""
    cortes = 0
    for bloco, seguinte in zip(blocos, blocos[1:]):
        vozes = {fala.persona.id for fala in bloco} | {seguinte[0].persona.id}
        cortes += len(vozes) > MAX_FALANTES_POR_REQUISICAO
    return cortes


def _validar_apresentacao_do_expert(inicio: list[Any], regras: Regras) -> list[str]:
    falas = [fala for fala in inicio if isinstance(fala, dict)]
    problemas = []
    apresentou = any(
        fala.get("persona") == regras.apresentador and _menciona(fala.get("texto"), regras.nome_expert)
        for fala in falas
    )
    if not apresentou:
        problemas.append(
            f"{ROTEIRO}: o apresentador precisa apresentar {regras.nome_expert} pelo nome "
            f"nas {FALAS_DA_APRESENTACAO} primeiras falas"
        )
    if not any(fala.get("persona") == regras.expert for fala in falas):
        problemas.append(f"{ROTEIRO}: {regras.nome_expert} precisa falar nas {FALAS_DA_APRESENTACAO} primeiras falas")
    return problemas


def _validar_orientacao(falas: list[Any], orientacao: Orientacao) -> list[str]:
    textos = [str(fala.get("texto", "")) if isinstance(fala, dict) else "" for fala in falas]
    abertura = _simplificar(" ".join(textos[:FALAS_DA_APRESENTACAO]))
    fechamento_original = " ".join(textos[-FALAS_DO_FECHAMENTO:])
    fechamento = _simplificar(fechamento_original)
    saga = _simplificar(f"saga {orientacao.saga}")
    posicao = _simplificar(f"{orientacao.posicao_por_extenso} episódio")

    problemas = []
    if not _contem(_simplificar(textos[0]), _simplificar(orientacao.aviso_ia)):
        problemas.append(f"{ROTEIRO}: a primeira fala precisa trazer o aviso de IA com o texto padrão: "
                         f"{orientacao.aviso_ia!r}")
    if not _contem(abertura, saga) or not _contem(abertura, posicao):
        problemas.append(f"{ROTEIRO}: as {FALAS_DA_APRESENTACAO} primeiras falas precisam dizer a saga e a posição "
                         f"({orientacao.posicao_por_extenso} episódio da saga {orientacao.saga})")
    anuncio_do_proximo = re.compile(rf"\bproximo (?:episodio )?da {re.escape(saga)}\b")
    if orientacao.tem_proximo and not anuncio_do_proximo.search(fechamento):
        problemas.append(f"{ROTEIRO}: as {FALAS_DO_FECHAMENTO} últimas falas precisam anunciar o tema do "
                         f"\"próximo episódio da saga {orientacao.saga}\"")
    if PROMESSA_DE_DATA.search(fechamento_original):
        problemas.append(f"{ROTEIRO}: o fechamento não pode prometer data (\"amanhã\"): as sagas se revezam")
    if not _contem(fechamento, _simplificar(orientacao.pedido_de_retorno)):
        problemas.append(f"{ROTEIRO}: as {FALAS_DO_FECHAMENTO} últimas falas precisam trazer o pedido de retorno "
                         f"com o texto padrão: {orientacao.pedido_de_retorno!r}")
    return problemas


def _simplificar(texto: str) -> str:
    """Sem acento, pontuação e caixa: o texto padrão vale mesmo com outra vírgula ou um acento trocado."""
    decomposto = unicodedata.normalize("NFKD", texto.casefold())
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return NAO_PALAVRA.sub(" ", sem_acento).strip()


def _contem(texto: str, trecho: str) -> bool:
    return f" {trecho} " in f" {texto} "


def _menciona(texto: Any, nome: str) -> bool:
    return isinstance(texto, str) and re.search(rf"\b{re.escape(nome)}\b", texto, re.IGNORECASE) is not None


def _validar_fala(indice: int, fala: Any, regras: Regras) -> list[str]:
    if not isinstance(fala, dict):
        return [f"{ROTEIRO}: fala {indice} precisa ser um objeto"]
    problemas = []
    if fala.get("persona") not in regras.personas_permitidas:
        problemas.append(f"{ROTEIRO}: fala {indice} com persona {fala.get('persona')!r} fora do episódio")
    if not _texto_preenchido(fala.get("texto")):
        problemas.append(f"{ROTEIRO}: fala {indice} sem texto")
    if "estilo" in fala and not _texto_preenchido(fala["estilo"]):
        problemas.append(f"{ROTEIRO}: fala {indice} com estilo vazio")
    return problemas


def _validar_noticia(noticia: Any, regras: Regras) -> list[str]:
    if not isinstance(noticia, dict) or noticia.get("tipo") not in TIPOS_DE_CONTEXTO:
        return [f"{NOTICIA}: tipo precisa ser um de {sorted(TIPOS_DE_CONTEXTO)}"]

    if noticia["tipo"] == "hipotetico":
        return [] if _texto_preenchido(noticia.get("cenario")) else [f"{NOTICIA}: cenário hipotético vazio"]

    problemas = [
        f"{NOTICIA}: campo {campo} vazio"
        for campo in ("titulo", "url", "fonte", "data", "justificativa")
        if not _texto_preenchido(noticia.get(campo))
    ]
    nota = noticia.get("nota_relevancia")
    if not isinstance(nota, int | float) or isinstance(nota, bool):
        problemas.append(f"{NOTICIA}: nota_relevancia precisa ser um número")
    elif nota < regras.nota_minima_relevancia:
        problemas.append(f"{NOTICIA}: nota de relevância {nota} abaixo do mínimo {regras.nota_minima_relevancia}")
    if noticia.get("url") in regras.urls_ja_usadas:
        problemas.append(f"{NOTICIA}: notícia já usada em outro episódio ({noticia['url']})")
    return problemas


def _validar_revisoes(pasta: Path, roteiro: Any, regras: Regras) -> list[str]:
    arquivos = sorted(pasta.glob("*.json"), key=lambda a: (len(a.stem), a.stem)) if pasta.is_dir() else []
    if not arquivos:
        return [f"{PASTA_REVISOES}/: nenhuma revisão encontrada"]

    esperados = [f"{numero}.json" for numero in range(1, len(arquivos) + 1)]
    if [arquivo.name for arquivo in arquivos] != esperados:
        return [f"{PASTA_REVISOES}/: revisões precisam ser numeradas em sequência (1.json, 2.json, ...)"]

    problemas = []
    if len(arquivos) > regras.max_revisoes:
        problemas.append(
            f"{PASTA_REVISOES}/: {len(arquivos)} revisões, acima do limite de {regras.max_revisoes} "
            f"({regras.max_ciclos} ciclos de correção)"
        )

    for arquivo in arquivos:
        revisao, problemas_leitura = _ler_json(arquivo)
        problemas += [f"{PASTA_REVISOES}/{p}" for p in problemas_leitura]
        if revisao is not None:
            problemas += _validar_revisao(arquivo.name, revisao, regras)

    ultima, _ = _ler_json(arquivos[-1])
    if isinstance(ultima, dict):
        problemas += _validar_revisao_final(arquivos[-1].name, ultima, roteiro)
    return problemas


def _validar_revisao(nome: str, revisao: Any, regras: Regras) -> list[str]:
    prefixo = f"{PASTA_REVISOES}/{nome}"
    if not isinstance(revisao, dict):
        return [f"{prefixo}: precisa ser um objeto"]

    afirmacoes = revisao.get("afirmacoes")
    if not isinstance(revisao.get("aprovado"), bool) or not isinstance(afirmacoes, list):
        return [f"{prefixo}: precisa ter aprovado (booleano) e afirmacoes (lista)"]

    problemas = []
    for indice, afirmacao in enumerate(afirmacoes):
        if not isinstance(afirmacao, dict) or afirmacao.get("veredito") not in VEREDITOS:
            problemas.append(f"{prefixo}: afirmação {indice} com veredito inválido")

    reprovadas = [a for a in afirmacoes if isinstance(a, dict) and a.get("veredito") in regras.vereditos_reprovam]
    if revisao["aprovado"] and reprovadas:
        problemas.append(f"{prefixo}: marcada como aprovada, mas tem {len(reprovadas)} afirmação(ões) reprovada(s)")
    return problemas


def _validar_revisao_final(nome: str, revisao: dict[str, Any], roteiro: Any) -> list[str]:
    prefixo = f"{PASTA_REVISOES}/{nome}"
    problemas = []
    if revisao.get("aprovado") is not True:
        problemas.append(f"{prefixo}: a última revisão não aprovou o roteiro")
    if not revisao.get("afirmacoes"):
        problemas.append(f"{prefixo}: a última revisão não verificou nenhuma afirmação")
    if revisao.get("roteiro_sha256") != hash_do_roteiro(roteiro):
        problemas.append(f"{prefixo}: o roteiro mudou depois da última revisão (roteiro_sha256 não confere)")

    falas = roteiro.get("falas", []) if isinstance(roteiro, dict) else []
    for indice, afirmacao in enumerate(revisao.get("afirmacoes") or []):
        fala = afirmacao.get("fala") if isinstance(afirmacao, dict) else None
        if not isinstance(fala, int) or isinstance(fala, bool) or not 0 <= fala < len(falas):
            problemas.append(f"{prefixo}: afirmação {indice} aponta para uma fala inexistente ({fala!r})")
        elif not _trecho_esta_na_fala(afirmacao.get("afirmacao"), falas[fala]):
            problemas.append(
                f"{prefixo}: afirmação {indice} não aparece na fala {fala}; "
                "o índice da fala ou o trecho citado está errado"
            )
    return problemas


def _trecho_esta_na_fala(trecho: Any, fala: Any) -> bool:
    """Cada parte do trecho, separada por "[...]", precisa estar no texto da fala indicada."""
    texto = fala.get("texto") if isinstance(fala, dict) else None
    if not _texto_preenchido(trecho) or not isinstance(texto, str):
        return False
    partes = [_normalizar(parte) for parte in OMISSAO.split(trecho)]
    partes = [parte for parte in partes if parte]
    return bool(partes) and all(parte in _normalizar(texto) for parte in partes)


def _normalizar(texto: str) -> str:
    return ESPACOS.sub(" ", texto).strip(PONTUACAO_NAS_PONTAS).casefold()


def _texto_preenchido(valor: Any) -> bool:
    return isinstance(valor, str) and bool(valor.strip())
