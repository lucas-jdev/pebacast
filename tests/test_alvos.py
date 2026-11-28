"""Alvos de toque do site (#152, scripts/alvos.py): a regra de quem conta e a medida num Chromium de verdade."""

import importlib.util
import sys
from pathlib import Path

import pytest

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(_SCRIPTS))
_spec = importlib.util.spec_from_file_location("alvos", _SCRIPTS / "alvos.py")
alvos = importlib.util.module_from_spec(_spec)
sys.modules["alvos"] = alvos
_spec.loader.exec_module(alvos)


def _medida(largura=100, altura=44, fora=""):
    return {"tag": "a", "texto": "link", "largura": largura, "altura": altura, "fora": fora}


def test_controle_solto_abaixo_de_44_px_e_violacao():
    assert alvos.violacoes([_medida(altura=40), _medida(largura=29)]) == [_medida(altura=40), _medida(largura=29)]


def test_controle_com_44_px_nos_dois_lados_passa():
    assert alvos.violacoes([_medida(largura=44, altura=44)]) == []


def test_link_no_meio_de_frase_fica_de_fora():
    assert alvos.violacoes([_medida(altura=20, fora="Episódios sob  e código sob MIT.")]) == []


def test_links_separados_so_por_ponto_contam_como_soltos():
    medida = _medida(largura=29, altura=35, fora="  ·  · ")
    assert alvos.violacoes([medida]) == [medida]


def test_relatorio_lista_cada_alvo_uma_vez_por_pagina():
    texto, ok = alvos.relatorio({"index.html": [_medida(altura=40), _medida(altura=40)]}, 360)
    assert not ok
    assert texto.count('index.html: <a> "link" 100×40 px') == 1


def test_relatorio_sem_violacao_passa():
    texto, ok = alvos.relatorio({"index.html": [_medida()]}, 360)
    assert ok
    assert "Nenhum alvo de toque abaixo de 44 px" in texto


sync_api = None
try:
    from playwright import sync_api
except ImportError:
    pass


@pytest.fixture(scope="module")
def aba():
    if sync_api is None:
        pytest.skip("Playwright ausente")
    with sync_api.sync_playwright() as p:
        try:
            navegador = p.chromium.launch()
        except Exception as erro:
            pytest.skip(f"Chromium indisponível: {erro}")
        yield navegador.new_page(viewport={"width": 360, "height": 600})
        navegador.close()


def test_mede_o_card_inteiro_de_um_link_esticado(aba):
    aba.set_content('<style>.card{position:relative;width:300px;height:120px}'
                    '.card a::after{content:"";position:absolute;inset:0}</style>'
                    '<div class="card"><h3><a href="#">título</a></h3></div>')
    [medida] = aba.evaluate(alvos.MEDIR)
    assert (medida["largura"], medida["altura"]) == (300, 120)


def test_separa_frase_de_lista_de_links(aba):
    aba.set_content('<p>Feito por <a href="#">Lucas</a> em Natal.</p><p><a href="#">RSS</a> · <a href="#">Repo</a></p>')
    frase, rss, repo = aba.evaluate(alvos.MEDIR)
    assert alvos.no_meio_de_frase(frase)
    assert not alvos.no_meio_de_frase(rss) and not alvos.no_meio_de_frase(repo)


def test_ignora_o_que_nao_aparece(aba):
    aba.set_content('<a href="#" hidden>oculto</a><button style="display:none">x</button><a href="#">visível</a>')
    assert [m["texto"] for m in aba.evaluate(alvos.MEDIR)] == ["visível"]
