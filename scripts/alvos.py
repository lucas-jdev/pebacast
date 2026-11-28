"""Alvos de toque do site no celular (#152): nenhum controle solto menor que 44 × 44 px.

    python scripts/alvos.py --site <site gerado> [--largura 360]

Mede no Chromium cada link, botão, summary e campo visível das mesmas páginas dos prints (index.html,
episodios.html, sobre/ e uma página de episódio) e sai com erro listando os que ficam abaixo do mínimo.
Ficam de fora, como no WCAG 2.5.8:
- o link no meio de uma frase: o bloco em volta tem texto fora dos links, além de separadores como "·";
- o link esticado, cujo `::after` absoluto cobre o card inteiro: conta o tamanho do card.

Precisa do extra `prints` (Playwright); roda no workflow Capturar prints, sobre o site do PR.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from prints import PAGINAS, caminho_da_pagina

MINIMO_PX = 44
ALTURA_DA_TELA = 780
SEPARADORES = re.compile(r"[\s·•|/,–—-]+")

MEDIR = """() => {
  const visivel = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const textoFora = el => {
    const bloco = el.closest('p, li, dd, td, figcaption, blockquote');
    if (!bloco) return '';
    const copia = bloco.cloneNode(true);
    copia.querySelectorAll('a').forEach(a => a.remove());
    return copia.textContent;
  };
  const alvos = document.querySelectorAll('a[href], button, summary, input:not([type=hidden]), select, textarea, [role=button]');
  return [...alvos].filter(visivel).map(el => {
    const caixa = el.getBoundingClientRect();
    const depois = getComputedStyle(el, '::after');
    const esticado = depois.content !== 'none' && depois.position === 'absolute' && el.offsetParent !== null;
    const card = esticado ? el.offsetParent.getBoundingClientRect() : caixa;
    return {
      tag: el.tagName.toLowerCase(),
      texto: (el.getAttribute('aria-label') || el.textContent || el.value || '').trim().replace(/\\s+/g, ' ').slice(0, 50),
      largura: Math.round(esticado ? card.width : caixa.width),
      altura: Math.round(esticado ? card.height : caixa.height),
      fora: el.tagName === 'A' ? textoFora(el) : '',
    };
  });
}"""


def no_meio_de_frase(medida: Mapping[str, Any]) -> bool:
    return bool(SEPARADORES.sub("", medida.get("fora", "")))


def violacoes(medidas: Iterable[Mapping[str, Any]], minimo: int = MINIMO_PX) -> list[Mapping[str, Any]]:
    return [m for m in medidas
            if not no_meio_de_frase(m) and (m["largura"] < minimo or m["altura"] < minimo)]


def medir(site: Path, largura: int, paginas: Sequence[str] = PAGINAS) -> dict[str, list[dict[str, Any]]]:
    from playwright.sync_api import sync_playwright

    medidas = {}
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        aba = navegador.new_page(viewport={"width": largura, "height": ALTURA_DA_TELA}, is_mobile=True, has_touch=True)
        for pagina in paginas:
            caminho = caminho_da_pagina(site, pagina)
            if caminho is None:
                continue
            arquivo = site / caminho / "index.html" if caminho.endswith("/") else site / caminho
            aba.goto(arquivo.resolve().as_uri())
            aba.wait_for_load_state("load")
            medidas[caminho] = aba.evaluate(MEDIR)
        navegador.close()
    return medidas


def relatorio(por_pagina: Mapping[str, Sequence[Mapping[str, Any]]], largura: int) -> tuple[str, bool]:
    linhas = []
    for pagina, medidas in por_pagina.items():
        vistos = set()
        for m in violacoes(medidas):
            chave = (m["tag"], m["texto"], m["largura"], m["altura"])
            if chave not in vistos:
                vistos.add(chave)
                linhas.append(f"{pagina}: <{m['tag']}> \"{m['texto']}\" {m['largura']}×{m['altura']} px")
    if not linhas:
        return f"Nenhum alvo de toque abaixo de {MINIMO_PX} px a {largura} px de largura.", True
    cabeca = f"Alvos de toque abaixo de {MINIMO_PX} px a {largura} px de largura:"
    return "\n".join([cabeca, *linhas]), False


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--largura", type=int, default=360)
    args = parser.parse_args(argv)
    texto, ok = relatorio(medir(args.site, args.largura), args.largura)
    print(texto)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
