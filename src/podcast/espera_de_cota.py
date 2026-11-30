"""Episódio que aguarda o Gemini: a cota diária renovar (ADR 0011) ou o serviço voltar (ADR 0014).

Nenhuma falha do Gemini manda o episódio para o Kokoro: ele fica com `aguardando_cota.json` na pasta,
com o motivo e o erro, o site avisa que sai em breve, e o `publicar.yml` agendado tenta de novo às
08:15 UTC. Uma issue `incidente` por episódio acompanha a espera, com o título do motivo, e fecha
quando ele sai. O nome do arquivo ainda cita a cota, de quando ela era o único motivo.
"""

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from podcast.issues import IssuesDeIncidente
from podcast.validacao import ESPERA_DE_COTA


MOTIVO_COTA = "cota"
MOTIVO_INDISPONIVEL = "indisponivel"


def marcar_espera(pasta: Path, agora: datetime, motivo: str, erro: str) -> None:
    """Grava a espera com o motivo e o erro da última tentativa; o início continua o da primeira falha."""
    arquivo = pasta / ESPERA_DE_COTA
    anterior = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else {}
    espera = {"desde": anterior.get("desde", agora.isoformat(timespec="seconds")), "motivo": motivo, "erro": erro}
    arquivo.write_text(json.dumps(espera, ensure_ascii=False) + "\n", encoding="utf-8")


def encerrar_espera(pasta: Path) -> bool:
    """Apaga a marca de espera e diz se o episódio estava aguardando."""
    arquivo = pasta / ESPERA_DE_COTA
    if not arquivo.exists():
        return False
    arquivo.unlink()
    return True


class RegistroDeEspera(Protocol):
    def registrar(self, episodio_id: str, motivo: str, erro: str) -> None:
        """Abre a issue do episódio que passou a aguardar, ou comenta na que já está aberta."""
        ...

    def resolver(self, episodio_id: str) -> None:
        """Fecha a issue do episódio que foi publicado."""
        ...


@dataclass(frozen=True)
class IncidentesDeEspera:
    """Uma issue `incidente` por episódio aguardando, com o título do motivo, que fecha quando ele sai."""

    repositorio: str
    execucao: str | None = None
    executar: Callable[..., subprocess.CompletedProcess] = subprocess.run

    def registrar(self, episodio_id: str, motivo: str, erro: str) -> None:
        self._issues.abrir_ou_comentar(
            self.titulo(episodio_id, motivo), self._corpo(episodio_id, motivo, erro),
            f"{_AINDA[motivo]}\n\n```\n{erro}\n```")

    def resolver(self, episodio_id: str) -> None:
        # O motivo pode ter mudado entre as tentativas: fecha a issue de cada um que estiver aberta.
        for motivo in _TITULOS:
            self._issues.fechar(self.titulo(episodio_id, motivo), f"O {episodio_id} foi publicado com o Gemini.")

    @staticmethod
    def titulo(episodio_id: str, motivo: str) -> str:
        return _TITULOS[motivo].format(id=episodio_id)

    @property
    def _issues(self) -> IssuesDeIncidente:
        return IssuesDeIncidente(self.repositorio, self.execucao, self.executar)

    @staticmethod
    def _corpo(episodio_id: str, motivo: str, erro: str) -> str:
        return "\n".join([
            _ABERTURA[motivo].format(id=episodio_id),
            "",
            "O `publicar.yml` agendado tenta de novo às 08:15 UTC (5h15 em Natal). "
            "Para tentar antes, rode o workflow **Publicar episódio** à mão.",
            "",
            "A issue fecha sozinha quando o episódio for publicado.",
            "",
            f"```\n{erro}\n```",
        ])


_TITULOS = {
    MOTIVO_COTA: "Cota do Gemini esgotada: {id} aguardando",
    MOTIVO_INDISPONIVEL: "Gemini indisponível: {id} aguardando",
}
_ABERTURA = {
    MOTIVO_COTA: ("A cota diária do Gemini acabou e o {id} não foi publicado. Ele não vai para o Kokoro: "
                  "aguarda a cota renovar, e o site avisa que sai em breve (ADR 0011)."),
    MOTIVO_INDISPONIVEL: ("O Gemini falhou por outro motivo que não a cota, e o {id} não foi publicado. Ele não vai "
                          "para o Kokoro: aguarda o serviço voltar, e o site avisa que sai em breve (ADR 0014). "
                          "Se o erro for de credencial (401 ou 403), a nova tentativa não resolve sozinha: "
                          "confira o secret `GEMINI_API_KEY`."),
}
_AINDA = {
    MOTIVO_COTA: "A cota continuava esgotada nesta tentativa.",
    MOTIVO_INDISPONIVEL: "O Gemini continuava falhando nesta tentativa.",
}
