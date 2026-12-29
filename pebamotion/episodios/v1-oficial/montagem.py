"""Monta o anúncio da primeira versão oficial, em 16:9.

    python pebamotion/episodios/v1-oficial/montagem.py linha       grava linha.json a partir de montagem.json
    python pebamotion/episodios/v1-oficial/montagem.py produzir    renderiza, mixa e grava em pebamotion/saida/v1-oficial/

Não usa o `produzir` do pebamotion porque a voz vem de vários episódios e de uma gravação do Lucas, e a trilha é a
abertura e o final de um episódio publicado, com a duração ajustada à fala. A gravação fica fora do Git, em
pebamotion/.cache/v1-oficial/gravacao.m4a. Os tempos em `trechos` e `palavras` do montagem.json são os dela.
"""

from __future__ import annotations

import json
import sys
import zlib
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import pebamotion as pm  # noqa: E402

SR = pm.SR
EP = "v1-oficial"
PASTA = Path(__file__).resolve().parent
EPISODIO_DA_TRILHA = "sw-003"
INTRODUCAO_S = 7.05
INICIO_DO_FINAL_S = 1070.73
FINAL_S = 11.0
BATIDA_NO_FINAL_S = 5.18
COMPASSO_S = 2.753
TRATAMENTO_DA_VOZ = (
    "highpass=f=85,afftdn=nr=12:nf=-46:tn=1,equalizer=f=250:t=q:w=1:g=-1.5,equalizer=f=3500:t=q:w=1.2:g=2,"
    "deesser=i=0.35,acompressor=threshold=-22dB:ratio=2.8:attack=8:release=140:makeup=3dB,alimiter=limit=0.9"
)


def carregar() -> dict[str, Any]:
    return json.loads((PASTA / "montagem.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- linha do tempo

def duracao_do_recorte(recorte: dict[str, Any]) -> float:
    if recorte["persona"] == "lucas":
        return sum(b - a for a, b in recorte["trechos"])
    return recorte["saida"] - recorte["entrada"]


def palavras_do_recorte(recorte: dict[str, Any]) -> list[list[Any]]:
    """Palavra, início e fim, em segundos desde o começo do recorte."""
    if recorte["persona"] == "davi":
        de, ate = recorte["fala"]
        return pm.alinhar(recorte["texto"], [["", de, ate]])
    saida, antes = [], 0.0
    for a, b in recorte["trechos"]:
        saida += [[p, i - a + antes, f - a + antes] for p, i, f in recorte["palavras"] if a <= i < b]
        antes += b - a
    return saida


def montar_linha(dados: dict[str, Any]) -> dict[str, Any]:
    cursor, clipes = dados["inicio"], []
    for recorte in dados["recortes"]:
        cursor += recorte["respiro"]
        fim = cursor + duracao_do_recorte(recorte)
        palavras = [[p, round(cursor + a, 3), round(cursor + b, 3)] for p, a, b in palavras_do_recorte(recorte)]
        clipe = {"id": recorte["id"], "persona": recorte["persona"], "inicio": round(cursor, 3), "fim": round(fim, 3),
                 "texto": " ".join(p for p, _, _ in palavras), "palavras": palavras}
        clipes.append(clipe | ({"episodio": recorte["episodio"]} if "episodio" in recorte else {}))
        cursor = fim
    cartaz = cursor + dados["cartaz_depois_da_voz"]
    return {"duracao": round(cartaz + dados["duracao_do_cartaz"], 2), "clipes": clipes,
            "fim_da_voz": round(cursor, 3), "fim": round(cartaz, 3)}


# ---------------------------------------------------------------- som

def _aparar(x: np.ndarray, entrada_s: float, saida_s: float) -> np.ndarray:
    entrada, saida = int(entrada_s * SR), int(saida_s * SR)
    x = x.copy()
    x[:entrada] *= np.linspace(0, 1, entrada)
    x[-saida:] *= np.linspace(1, 0, saida)
    return x


def _nivelar(x: np.ndarray, alvo_db: float) -> np.ndarray:
    fala = x[np.abs(x) > 0.01]
    return x * 10 ** (alvo_db / 20) / np.sqrt(np.mean(fala ** 2))


def _voz_do_lucas() -> np.ndarray:
    cache = pm._cache(EP)
    gravacao, tratada = cache / "gravacao.m4a", cache / "gravacao-tratada.wav"
    if not gravacao.exists():
        raise SystemExit(f"falta a gravação do Lucas em {gravacao.relative_to(pm.RAIZ)}")
    pm._ffmpeg("-i", str(gravacao), "-ac", "1", "-ar", str(SR), "-af", TRATAMENTO_DA_VOZ, str(tratada))
    return pm.ler_audio(tratada, 0, None, 1, SR)


def montar_voz(dados: dict[str, Any], linha: dict[str, Any]) -> np.ndarray:
    lucas = _voz_do_lucas()
    voz = np.zeros(int(linha["duracao"] * SR))
    for recorte, clipe in zip(dados["recortes"], linha["clipes"]):
        if recorte["persona"] == "lucas":
            partes = [_aparar(lucas[int(a * SR):int(b * SR)], 0.02, 0.02) for a, b in recorte["trechos"]]
            fala = _nivelar(np.concatenate(partes), -19.5)
        else:
            audio = pm.audio_do_episodio(recorte["episodio"])
            fala = _nivelar(_aparar(pm.ler_audio(audio, recorte["entrada"], duracao_do_recorte(recorte), 1, SR), 0.012, 0.035), -20)
        pm.colocar(voz[:, None], fala[:, None], clipe["inicio"], 0, 0)
    return voz


def _repetir_compasso(introducao: np.ndarray, duracao_s: float) -> np.ndarray:
    """Estica a introdução repetindo o último compasso, com emenda de 15 ms."""
    emenda, compasso = int(0.015 * SR), int(COMPASSO_S * SR)
    trecho, x = introducao[-compasso - emenda:], introducao
    while len(x) < duracao_s * SR:
        cruzado = x[-emenda:] * np.linspace(1, 0, emenda) + trecho[:emenda] * np.linspace(0, 1, emenda)
        x = np.concatenate([x[:-emenda], cruzado, trecho[emenda:]])
    return x[:int(duracao_s * SR)]


def montar_trilha(linha: dict[str, Any]) -> np.ndarray:
    """A banda para no "perdido", volta em "Cinquenta" e faz a última batida cair no cartaz."""
    audio = pm.audio_do_episodio(EPISODIO_DA_TRILHA)
    introducao = pm.ler_audio(audio, 0, INTRODUCAO_S, 1, SR)
    final = pm.ler_audio(audio, INICIO_DO_FINAL_S, FINAL_S, 1, SR)
    clipes = {c["id"]: c for c in linha["clipes"]}
    perdido, cinquenta = clipes["d6"]["inicio"] - 0.04, clipes["l1"]["palavras"][4][1] - 0.02
    hoje, inicio_do_final = clipes["l2"]["palavras"][0][1], linha["fim"] - (FINAL_S - BATIDA_NO_FINAL_S)
    pular = max(0.0, hoje - inicio_do_final)
    trilha = np.zeros((int(linha["duracao"] * SR), 2))
    for x, em, fade_in, fade_out in (
        (_repetir_compasso(introducao, perdido), 0, 0.25, 0.02),
        (_repetir_compasso(introducao, clipes["l2"]["inicio"] - 0.32 - cinquenta) * 0.75, cinquenta, 0.05, 0.08),
        (final[int(pular * SR):], inicio_do_final + pular, 0.4, 0.3),
    ):
        pm.colocar(trilha, np.stack([x, x], axis=1), em, fade_in, fade_out)
    return trilha * _ganho_da_trilha(linha, len(trilha))[:, None]


def _ganho_da_trilha(linha: dict[str, Any], amostras: int) -> np.ndarray:
    """Sob o Davi a trilha recua mais 6 dB além do ducking: a voz dele tem menos presença que a gravada ao vivo."""
    davi = np.zeros(amostras)
    for clipe in linha["clipes"]:
        if clipe["persona"] == "davi":
            davi[int((clipe["inicio"] - 0.1) * SR):int((clipe["fim"] + 0.1) * SR)] = 1
    rampa = int(0.12 * SR)
    ganho = 0.62 * (1 - 0.5 * np.convolve(davi, np.ones(rampa) / rampa)[:amostras])
    ganho[int((linha["fim"] - 0.05) * SR):] = 0.68
    return ganho


def _sintetizar(nome: str, variacao: int) -> np.ndarray:
    return pm.sintetizar_efeito(nome, np.random.default_rng(zlib.crc32(nome.encode()) + variacao))


# ---------------------------------------------------------------- comandos

def gravar_linha() -> dict[str, Any]:
    linha = montar_linha(carregar())
    (PASTA / "linha.json").write_text(json.dumps(linha, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return linha


def produzir() -> None:
    dados, linha, cache = carregar(), gravar_linha(), pm._cache(EP)
    clipes = {c["id"]: c for c in linha["clipes"]}
    for trecho in cache.glob("*.mp4"):
        trecho.unlink()
    limites = [clipes["l1"]["inicio"] - 0.6, clipes["l2"]["inicio"] - 0.3, clipes["l2"]["palavras"][6][1] - 0.1, linha["fim"]]
    video = cache / "anuncio-16x9.mp4"
    eventos = pm.renderizar(EP, "horizontal", {}, video, limites)
    efeitos = pm.camada_de_efeitos(eventos, linha["duracao"], _sintetizar)
    mix, _ = pm.mixar(montar_voz(dados, linha), montar_trilha(linha), efeitos, nivel_musica=1.0, ducking=0.62, nivel_efeitos=0.34)
    bruto, final = cache / "anuncio.bruto.wav", cache / "anuncio.wav"
    pm.gravar_wav(bruto, np.tanh(mix * 0.9))
    pm.normalizar(bruto, final)
    saida = pm.MODULO / "saida" / EP
    saida.mkdir(parents=True, exist_ok=True)
    destino = saida / "pebacast-v1-oficial-16x9.mp4"
    pm._ffmpeg("-i", str(video), "-i", str(final), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
               "-af", f"volume={dados['ganho_final_db']}dB", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(destino))
    print(destino.relative_to(pm.RAIZ))


if __name__ == "__main__":
    comandos = {"linha": gravar_linha, "produzir": produzir}
    if len(sys.argv) != 2 or sys.argv[1] not in comandos:
        raise SystemExit(__doc__)
    comandos[sys.argv[1]]()
