"""Dupla de experts com vozes distintas (#40): a validação usa a referência e a conta do QA de voz."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from podcast import qualidade_voz
from podcast.qualidade_voz import REFERENCIA, Referencia, semelhanca_de_voz
from podcast.roteiro import Projeto, regras_para, vozes_para
from podcast.validacao import VozesDasExperts, _validar_dupla_de_experts, _validar_roteiro

RAIZ = Path(__file__).resolve().parents[1]
PROJETO = Projeto(RAIZ)


def _vozes():
    return vozes_para(PROJETO, PROJETO.config(), PROJETO.personas())


def _falas(*personas):
    return [{"persona": persona, "texto": "Uma fala."} for persona in personas]


def test_camila_e_helena_reprovam_com_o_par_e_o_valor():
    [problema] = _validar_dupla_de_experts(_falas("davi", "camila", "davi", "helena"), "davi", _vozes())
    assert problema == ("roteiro.json: Camila e Helena soam parecidas demais para o mesmo episódio: 0,78 (máx. 0,61). "
                        "Escolha outra dupla.")


def test_helena_e_beatriz_passam():
    assert _validar_dupla_de_experts(_falas("davi", "helena", "beatriz", "davi"), "davi", _vozes()) == []


def test_o_apresentador_nao_entra_na_conta():
    vozes = VozesDasExperts({"davi": "Davi", "helena": "Helena"}, 0.0, lambda uma, outra: 1.0)
    assert _validar_dupla_de_experts(_falas("davi", "helena", "davi"), "davi", vozes) == []


def test_expert_sem_impressao_de_referencia_nao_barra():
    referencia = Referencia.ler(RAIZ / REFERENCIA)
    assert referencia.semelhanca("camila", "estreante") is None
    vozes = VozesDasExperts({"camila": "Camila", "estreante": "Estreante"}, 0.61, referencia.semelhanca)
    assert _validar_dupla_de_experts(_falas("davi", "camila", "estreante"), "davi", vozes) == []


def test_sem_arquivo_de_referencia_nada_barra(tmp_path):
    assert Referencia.ler(tmp_path / "nao-existe.json").semelhanca("camila", "helena") is None


def test_sem_limite_na_config_nao_ha_checagem():
    assert vozes_para(PROJETO, {"qa_voz": {"limites": {}}}, PROJETO.personas()) is None
    assert vozes_para(PROJETO, {}, PROJETO.personas()) is None


def test_a_semelhanca_e_uma_conta_so_no_laudo_e_na_validacao(monkeypatch):
    monkeypatch.setattr(qualidade_voz, "semelhanca_de_voz", lambda a, b: 0.99)
    [problema] = _validar_dupla_de_experts(_falas("davi", "helena", "beatriz"), "davi", _vozes())
    assert "0,99" in problema


def test_referencia_usa_o_cosseno_das_impressoes():
    referencia = Referencia.ler(RAIZ / REFERENCIA)
    camila, helena = referencia.personas["camila"].vetor, referencia.personas["helena"].vetor
    assert referencia.semelhanca("camila", "helena") == semelhanca_de_voz(camila, helena)
    assert semelhanca_de_voz([1.0, 0.0], [2.0, 0.0]) == pytest.approx(1.0)


def test_pelo_validar_uma_dupla_parecida_reprova_quando_as_duas_estao_permitidas():
    sagas = PROJETO.sagas()
    saga = next(s for s in sagas.values() if s.expert == "helena")
    episodio = saga.episodios[0].id
    regras = regras_para(PROJETO, saga, episodio)
    regras = replace(regras, personas_permitidas=regras.personas_permitidas | {"camila"})
    roteiro = json.loads((PROJETO.episodios / episodio / "roteiro.json").read_text(encoding="utf-8"))
    roteiro["falas"].append({"persona": "camila", "texto": "Eu também acho."})

    problemas = _validar_roteiro(roteiro, regras)

    assert ("roteiro.json: Helena e Camila soam parecidas demais para o mesmo episódio: 0,78 (máx. 0,61). "
            "Escolha outra dupla.") in problemas


def _episodios_com_roteiro():
    sagas = PROJETO.sagas().values()
    for arquivo in sorted(PROJETO.episodios.glob("*/roteiro.json")):
        episodio = arquivo.parent.name
        saga = next((s for s in sagas if any(e.id == episodio for e in s.episodios)), None)
        if saga is not None:
            yield saga, episodio


@pytest.mark.parametrize(("saga", "episodio"), list(_episodios_com_roteiro()),
                         ids=lambda valor: valor if isinstance(valor, str) else "")
def test_episodios_de_saga_nao_mudam(saga, episodio):
    regras = regras_para(PROJETO, saga, episodio)
    falas = json.loads((PROJETO.episodios / episodio / "roteiro.json").read_text(encoding="utf-8"))["falas"]
    assert regras.vozes is not None
    assert _validar_dupla_de_experts(falas, regras.apresentador, regras.vozes) == []
