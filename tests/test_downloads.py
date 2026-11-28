import csv
import json
from datetime import date

import pytest

from podcast.downloads import Contagem, MP3NoAr, contar, ler_releases, main, mp3_no_ar, publicados, registrar
from podcast.roteiro import Projeto

URL = "https://github.com/lucas-jdev/pebacast/releases/download/episodio-sw-001/pebacast-sw-001.mp3"


def _release(tag, *assets):
    return {"tag_name": tag, "assets": [{"id": i, "name": n, "download_count": d} for i, n, d in assets]}


def _publicar(raiz, episodio, url):
    pasta = raiz / "episodios" / episodio
    pasta.mkdir(parents=True)
    (pasta / "publicacao.json").write_text(json.dumps({"url_audio": url}), encoding="utf-8")


def _linhas(arquivo):
    with arquivo.open(encoding="utf-8", newline="") as entrada:
        return list(csv.DictReader(entrada))


def test_url_do_audio_vira_tag_e_nome_do_asset():
    assert mp3_no_ar(URL, "sw-001") == MP3NoAr("sw-001", "episodio-sw-001", "pebacast-sw-001.mp3")


def test_url_fora_do_formato_de_release_e_erro():
    with pytest.raises(ValueError, match="sw-001"):
        mp3_no_ar("https://exemplo.com/pebacast-sw-001.mp3", "sw-001")


def test_conta_so_o_mp3_no_ar_sem_anterior_nem_candidata():
    releases = [_release("episodio-sw-001",
                         (1, "pebacast-sw-001.mp3", 40),
                         (2, "pebacast-sw-001-anterior.mp3", 90),
                         (3, "pebacast-sw-001-candidata.mp3", 2))]
    assert contar(releases, [mp3_no_ar(URL, "sw-001")]) == [Contagem("sw-001", 1, 40)]


def test_episodio_sem_o_asset_fica_de_fora_com_aviso(caplog):
    no_ar = [mp3_no_ar(URL, "sw-001"), MP3NoAr("sw-002", "episodio-sw-002", "pebacast-sw-002.mp3")]
    contagens = contar([_release("episodio-sw-001", (1, "pebacast-sw-001.mp3", 40))], no_ar)
    assert contagens == [Contagem("sw-001", 1, 40)]
    assert "sw-002" in caplog.text


def test_le_uma_release_por_linha_ignorando_linha_vazia():
    linhas = [json.dumps(_release("episodio-sw-001")), "", json.dumps(_release("episodio-sw-002"))]
    assert [r["tag_name"] for r in ler_releases(linhas)] == ["episodio-sw-001", "episodio-sw-002"]


def test_publicados_le_o_url_audio_de_cada_episodio(tmp_path):
    _publicar(tmp_path, "sw-001", URL)
    (tmp_path / "episodios" / "sw-002").mkdir()
    assert publicados(Projeto(tmp_path)) == [mp3_no_ar(URL, "sw-001")]


def test_cada_registro_acrescenta_sem_apagar_os_anteriores(tmp_path):
    arquivo = tmp_path / "metricas" / "downloads.csv"
    registrar(arquivo, date(2026, 11, 23), [Contagem("sw-001", 1, 30)])
    registrar(arquivo, date(2026, 11, 30), [Contagem("sw-001", 1, 41), Contagem("sw-002", 7, 5)])
    assert _linhas(arquivo) == [
        {"data": "2026-11-23", "episodio": "sw-001", "asset_id": "1", "downloads": "30"},
        {"data": "2026-11-30", "episodio": "sw-001", "asset_id": "1", "downloads": "41"},
        {"data": "2026-11-30", "episodio": "sw-002", "asset_id": "7", "downloads": "5"},
    ]


def test_registrar_de_novo_no_mesmo_dia_troca_as_linhas_do_dia(tmp_path):
    arquivo = tmp_path / "downloads.csv"
    registrar(arquivo, date(2026, 11, 23), [Contagem("sw-001", 1, 30)])
    registrar(arquivo, date(2026, 11, 30), [Contagem("sw-001", 1, 40)])
    registrar(arquivo, date(2026, 11, 30), [Contagem("sw-001", 1, 41)])
    assert [(l["data"], l["downloads"]) for l in _linhas(arquivo)] == [("2026-11-23", "30"), ("2026-11-30", "41")]


def test_main_registra_a_partir_das_releases(tmp_path, capsys):
    _publicar(tmp_path, "sw-001", URL)
    releases = tmp_path / "releases.jsonl"
    releases.write_text(json.dumps(_release("episodio-sw-001", (9, "pebacast-sw-001.mp3", 12))) + "\n", encoding="utf-8")
    saida = tmp_path / "downloads.csv"

    assert main(["registrar", "--releases", str(releases), "--csv", str(saida), "--raiz", str(tmp_path),
                 "--data", "2026-11-30"]) == 0

    assert _linhas(saida) == [{"data": "2026-11-30", "episodio": "sw-001", "asset_id": "9", "downloads": "12"}]
    assert "12 downloads somados em 1 episódio." in capsys.readouterr().out
