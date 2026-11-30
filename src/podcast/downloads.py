"""Downloads semanais do MP3 no ar de cada episódio (#114).

    python -m podcast.downloads registrar --releases <releases.jsonl> --csv <downloads.csv> [--raiz .] [--data AAAA-MM-DD]

`--releases` traz uma release por linha, como sai de
`gh api --paginate repos/<dono>/<repo>/releases --jq '.[] | {tag_name, assets: [.assets[] | {id, name, download_count}]}'`.

O MP3 no ar é o do `url_audio` do `publicacao.json`, o mesmo que o feed aponta: ficam de fora o
`-anterior.mp3` e as candidatas da regravação. Cada execução acrescenta uma linha por episódio publicado;
rodar de novo no mesmo dia troca as linhas daquele dia, em vez de duplicar.

O número conta downloads, não ouvintes: um app que baixa de novo conta duas vezes. Serve para ver tendência.
Uma regravação substituída sobe um asset novo, e o GitHub recomeça a contagem dele do zero: o `asset_id`
diferente na série é o que explica a queda.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from podcast.roteiro import Projeto
from podcast.validacao import PUBLICACAO

log = logging.getLogger(__name__)

CABECALHO = ("data", "episodio", "asset_id", "downloads")


@dataclass(frozen=True)
class Contagem:
    episodio: str
    asset_id: int
    downloads: int


@dataclass(frozen=True)
class MP3NoAr:
    episodio: str
    tag: str
    nome: str


def mp3_no_ar(url_audio: str, episodio: str) -> MP3NoAr:
    """`.../releases/download/<tag>/<nome>` vira a tag do release e o nome do asset."""
    partes = [unquote(p) for p in urlparse(url_audio).path.split("/") if p]
    if len(partes) < 4 or partes[-3] != "download":
        raise ValueError(f"{episodio}: url_audio fora do formato de release do GitHub: {url_audio}")
    return MP3NoAr(episodio, partes[-2], partes[-1])


def publicados(projeto: Projeto) -> list[MP3NoAr]:
    no_ar = []
    for arquivo in sorted(projeto.episodios.glob(f"*/{PUBLICACAO}")):
        publicacao = json.loads(arquivo.read_text(encoding="utf-8"))
        no_ar.append(mp3_no_ar(publicacao["url_audio"], arquivo.parent.name))
    return no_ar


def ler_releases(linhas: Iterable[str]) -> list[dict[str, Any]]:
    return [json.loads(linha) for linha in linhas if linha.strip()]


def contar(releases: Sequence[Mapping[str, Any]], no_ar: Sequence[MP3NoAr]) -> list[Contagem]:
    """Uma contagem por episódio cujo MP3 no ar foi achado; o que faltar só vira aviso no log."""
    assets = {(r["tag_name"], a["name"]): a for r in releases for a in r.get("assets", [])}
    contagens = []
    for mp3 in no_ar:
        asset = assets.get((mp3.tag, mp3.nome))
        if asset is None:
            log.warning("%s: %s não está no release %s.", mp3.episodio, mp3.nome, mp3.tag)
            continue
        contagens.append(Contagem(mp3.episodio, int(asset["id"]), int(asset["download_count"])))
    return contagens


def registrar(arquivo: Path, dia: date, contagens: Sequence[Contagem]) -> int:
    """Acrescenta as linhas do dia ao CSV e devolve quantas gravou; as de um registro anterior do mesmo dia saem."""
    anteriores = []
    if arquivo.exists():
        with arquivo.open(encoding="utf-8", newline="") as entrada:
            anteriores = [linha for linha in csv.DictReader(entrada) if linha["data"] != dia.isoformat()]
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with arquivo.open("w", encoding="utf-8", newline="") as saida:
        escritor = csv.writer(saida, lineterminator="\n")
        escritor.writerow(CABECALHO)
        escritor.writerows([linha[c] for c in CABECALHO] for linha in anteriores)
        escritor.writerows((dia.isoformat(), c.episodio, c.asset_id, c.downloads) for c in contagens)
    return len(contagens)


def _criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="downloads", description="Downloads semanais do MP3 no ar de cada episódio.")
    comandos = parser.add_subparsers(dest="comando", required=True)
    reg = comandos.add_parser("registrar", help="Acrescenta ao CSV os downloads de hoje.")
    reg.add_argument("--releases", type=Path, required=True)
    reg.add_argument("--csv", type=Path, required=True)
    reg.add_argument("--raiz", type=Path, default=Path("."))
    reg.add_argument("--data", type=date.fromisoformat, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = _criar_parser().parse_args(argv)
    releases = ler_releases(args.releases.read_text(encoding="utf-8").splitlines())
    contagens = contar(releases, publicados(Projeto(args.raiz)))
    dia = args.data or datetime.now(timezone.utc).date()
    gravadas = registrar(args.csv, dia, contagens)
    total = sum(c.downloads for c in contagens)
    episodios = "episódio" if gravadas == 1 else "episódios"
    print(f"{dia.isoformat()}: {total} downloads somados em {gravadas} {episodios}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
