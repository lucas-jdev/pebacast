import json
import subprocess

from podcast.avisos import Aviso, IncidentesDeAvisos, encaminhar_avisos
from podcast.publicacao import Resultado, relatorio
from tests.test_publicacao import _configurar_vinheta, _publicar, precisa_ffmpeg
from tests.test_qualidade_audio import GhFalso
from tests.test_roteiro import _escrever_episodio, projeto  # noqa: F401 (fixture)

TITULO = "Avisos na publicação do sw-001"


def _encaminhar(avisos, gh):
    encaminhar_avisos(avisos, IncidentesDeAvisos("dono/repo", "https://run/1", gh))


def _issues_criadas(gh):
    return [comando for comando in gh.acoes() if comando[1:3] == ["issue", "create"]]


def _argumento(comando, nome):
    return comando[comando.index(nome) + 1]


@precisa_ffmpeg
def test_publicacao_sem_vinheta_abre_a_issue_de_avisos(projeto, tmp_path):
    _configurar_vinheta(projeto)
    _escrever_episodio(projeto, "sw-001")
    resultado = _publicar(projeto, tmp_path)
    gh = GhFalso()

    _encaminhar(resultado.avisos, gh)

    [criar] = _issues_criadas(gh)
    assert _argumento(criar, "--title") == TITULO
    assert _argumento(criar, "--label") == "incidente"
    corpo = _argumento(criar, "--body")
    assert "- publicado sem vinheta." in corpo and "VINHETA_SENHA" in corpo and "https://run/1" in corpo


def test_qa_que_nao_rodou_e_issue_da_espera_vao_para_a_mesma_issue_de_avisos():
    avisos = [
        Aviso("sw-001", "publicado, mas o QA do áudio não rodou até o fim. RuntimeError: ffmpeg"),
        Aviso("sw-001", "a issue da espera pelo Gemini não foi fechada. CalledProcessError: gh"),
        Aviso("sw-002", "a issue da espera pelo Gemini não foi aberta. CalledProcessError: gh"),
    ]
    gh = GhFalso()

    _encaminhar(avisos, gh)

    sw001, sw002 = _issues_criadas(gh)
    assert _argumento(sw001, "--title") == TITULO
    assert "QA do áudio não rodou" in _argumento(sw001, "--body")
    assert "não foi fechada" in _argumento(sw001, "--body")
    assert _argumento(sw002, "--title") == "Avisos na publicação do sw-002"


def test_com_a_issue_de_avisos_aberta_um_novo_aviso_so_comenta():
    gh = GhFalso([{"number": 42, "title": TITULO}])

    _encaminhar([Aviso("sw-001", "publicado sem vinheta. Falta o arquivo.")], gh)

    [comentar] = gh.acoes()
    assert comentar[:4] == ["gh", "issue", "comment", "42"]
    assert "publicado sem vinheta" in _argumento(comentar, "--body")


def test_titulo_da_issue_de_avisos_nao_termina_em_dois_pontos_e_id():
    # O passo "Atualizar issues" do publicar.yml fecha as issues que terminam em ": <id>".
    assert not IncidentesDeAvisos.titulo("sw-001").endswith(": sw-001")


def test_falha_do_gh_ao_abrir_a_issue_de_avisos_nao_derruba_a_publicacao(capsys):
    def gh_quebrado(comando, **_):
        raise subprocess.CalledProcessError(1, comando)

    _encaminhar([Aviso("sw-001", "publicado sem vinheta.")], gh_quebrado)

    assert "::warning::sw-001: a issue de avisos não foi aberta" in capsys.readouterr().out


def test_relatorio_lista_os_avisos():
    resultado = Resultado(publicados=["sw-001"], reprovados={}, avisos=[Aviso("sw-001", "publicado sem vinheta.")])

    dados = json.loads(json.dumps(relatorio(resultado)))

    assert dados["avisos"] == ["sw-001: publicado sem vinheta."]
