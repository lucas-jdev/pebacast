"""Orçamento de requisições ao TTS na validação do roteiro (#39, ADR 0013)."""

import json
from pathlib import Path

import pytest

from podcast import validacao
from podcast.dominio import Fala, Persona, Voz
from podcast.pronuncia import Pronuncia
from podcast.roteiro import Projeto, orcamento_para, regras_para
from podcast.tts import blocos, gemini
from podcast.validacao import OrcamentoDoTts, _validar_orcamento, cortes_por_terceira_voz

RAIZ = Path(__file__).resolve().parents[1]
VOZ = Voz(gemini="Kore", kokoro="pf_dora", piper="cadu", estilo="")
PERSONAS = {nome: Persona(nome, nome.title(), VOZ) for nome in ("davi", "helena", "beatriz")}


def _orcamento(teto=6, max_caracteres=4_000, pronuncias=()):
    return OrcamentoDoTts(teto, max_caracteres, PERSONAS, tuple(pronuncias))


def _falas(*pares):
    return [{"persona": persona, "texto": texto} for persona, texto in pares]


def test_roteiro_de_duas_vozes_dentro_do_teto_passa():
    falas = _falas(*[("davi" if i % 2 == 0 else "helena", "x" * 500) for i in range(30)])
    assert _validar_orcamento(falas, _orcamento()) == []


def test_tres_vozes_alternando_reprovam_com_contagem_teto_e_cortes():
    falas = _falas(*[(("davi", "helena", "beatriz")[i % 3], "Fala curta.") for i in range(30)])

    [problema] = _validar_orcamento(falas, _orcamento())

    assert "dá 15 requisições ao TTS (teto 6)" in problema
    assert "14 blocos fecharam porque entrou uma terceira voz" in problema
    assert "Junte falas curtas" in problema


def test_duas_vozes_acima_de_24_mil_caracteres_reprovam_sem_citar_terceira_voz():
    falas = _falas(*[("davi" if i % 2 == 0 else "helena", "x" * 1_000) for i in range(25)])

    [problema] = _validar_orcamento(falas, _orcamento())

    assert "dá 7 requisições ao TTS (teto 6)" in problema
    assert "terceira voz" not in problema


@pytest.mark.parametrize(("max_caracteres", "esperado"), [(4_000, 3), (2_000, 5)])
def test_a_contagem_acompanha_o_maximo_de_caracteres_por_bloco(max_caracteres, esperado):
    falas = _falas(*[("davi" if i % 2 == 0 else "helena", "x" * 1_000) for i in range(10)])
    assert len(_orcamento(max_caracteres=max_caracteres).blocos(falas)) == esperado


def test_a_contagem_usa_o_texto_com_a_pronuncia_aplicada():
    falas = _falas(("davi", "AGPL " + "x" * 3_995), ("helena", "y"))
    sem = _orcamento(max_caracteres=4_001)
    com = _orcamento(max_caracteres=4_001, pronuncias=[Pronuncia("AGPL", escrever_como="A G P L")])
    assert (len(sem.blocos(falas)), len(com.blocos(falas))) == (1, 2)


def test_um_corte_de_terceira_voz_no_singular():
    falas = _falas(("davi", "a"), ("helena", "b"), ("beatriz", "c"))
    [problema] = _validar_orcamento(falas, _orcamento(teto=1))
    assert "1 bloco fechou porque entrou uma terceira voz" in problema


def test_corte_por_tamanho_nao_conta_como_terceira_voz():
    davi, helena = PERSONAS["davi"], PERSONAS["helena"]
    assert cortes_por_terceira_voz([[Fala(davi, "a"), Fala(helena, "b")], [Fala(davi, "c")]]) == 0


def test_agrupamento_existe_num_lugar_so():
    assert validacao.agrupar_em_blocos is blocos.agrupar_em_blocos
    assert gemini.agrupar_em_blocos is blocos.agrupar_em_blocos
    assert not hasattr(gemini, "MAX_FALANTES_POR_REQUISICAO")


def test_sem_teto_na_config_nao_ha_orcamento():
    assert orcamento_para(Projeto(RAIZ), {"tts": {"max_caracteres_por_bloco": 4_000}}) is None


def test_orcamento_le_teto_caracteres_e_pronuncias_da_config():
    config = {"tts": {"max_caracteres_por_bloco": 3_000, "gemini": {"max_requisicoes_por_episodio": 6},
                      "pronuncia": [{"termo": "Pebacast", "instrucao": "PÉ-ba-cast"}]}}
    orcamento = orcamento_para(Projeto(RAIZ), config)
    assert (orcamento.max_requisicoes, orcamento.max_caracteres_por_bloco) == (6, 3_000)
    assert [p.termo for p in orcamento.pronuncias] == ["Pebacast"]
    assert {"davi", "helena"} <= set(orcamento.personas)


def _episodios_com_roteiro():
    projeto = Projeto(RAIZ)
    sagas = projeto.sagas().values()
    for pasta in sorted(projeto.episodios.glob("*/roteiro.json")):
        episodio = pasta.parent.name
        saga = next((s for s in sagas if any(e.id == episodio for e in s.episodios)), None)
        if saga is not None:
            yield projeto, saga, episodio


@pytest.mark.parametrize(("projeto", "saga", "episodio"), list(_episodios_com_roteiro()),
                         ids=lambda valor: valor if isinstance(valor, str) else "")
def test_episodios_do_repositorio_cabem_no_teto(projeto, saga, episodio):
    regras = regras_para(projeto, saga, episodio)
    falas = json.loads((projeto.episodios / episodio / "roteiro.json").read_text(encoding="utf-8"))["falas"]
    assert regras.orcamento is not None
    assert _validar_orcamento(falas, regras.orcamento) == []
