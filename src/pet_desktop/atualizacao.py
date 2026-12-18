"""Verificar atualização: compara a versão do app com o último release do GitHub.

A consulta é assíncrona (QNetworkAccessManager), então o pet não trava enquanto espera.
Nada é enviado além do pedido público à API do GitHub.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

__all__ = [
    "REPOSITORIO",
    "URL_RELEASES",
    "VERSAO",
    "Resultado",
    "VerificadorAtualizacao",
    "comparar_versoes",
    "interpretar_release",
]

logger = logging.getLogger(__name__)

VERSAO = "1.1.0"  # versão deste código; o release no GitHub usa a tag "v" + VERSAO
REPOSITORIO = "daniellanunes/petdesktop"
URL_API = f"https://api.github.com/repos/{REPOSITORIO}/releases/latest"
URL_RELEASES = f"https://github.com/{REPOSITORIO}/releases/latest"
_TEMPO_LIMITE_MS = 10_000


def _partes(versao: str) -> tuple[int, ...]:
    numeros = re.findall(r"\d+", versao.split("-")[0].split("+")[0])
    if not numeros:
        raise ValueError(f"versão inválida: {versao!r}")
    partes = [int(n) for n in numeros[:3]]
    return tuple(partes + [0] * (3 - len(partes)))


def comparar_versoes(a: str, b: str) -> int:
    """-1 se ``a`` é mais antiga que ``b``, 0 se iguais, 1 se mais nova. Aceita "v1.2.3"."""
    pa, pb = _partes(a), _partes(b)
    return (pa > pb) - (pa < pb)


@dataclass(frozen=True)
class Resultado:
    status: str  # "nova" | "atual" | "erro"
    versao_atual: str
    versao_remota: str = ""
    url: str = URL_RELEASES
    mensagem: str = ""


def interpretar_release(dados: bytes | str, versao_atual: str = VERSAO) -> Resultado:
    """Lê a resposta de /releases/latest e diz se há versão nova."""
    try:
        release = json.loads(dados)
        tag = str(release["tag_name"])
        url = str(release.get("html_url") or URL_RELEASES)
        nova = comparar_versoes(tag, versao_atual) > 0
    except (ValueError, KeyError, TypeError) as erro:
        return Resultado("erro", versao_atual, mensagem=f"resposta inesperada do GitHub ({erro})")
    return Resultado("nova" if nova else "atual", versao_atual, tag.lstrip("vV"), url)


class VerificadorAtualizacao(QObject):
    """Faz a consulta e emite ``terminou(Resultado)``."""

    terminou = Signal(object)

    def __init__(self, parent: QObject | None = None, *, versao_atual: str = VERSAO) -> None:
        super().__init__(parent)
        self._versao = versao_atual
        self._rede: QNetworkAccessManager | None = None
        self._resposta: QNetworkReply | None = None

    @property
    def verificando(self) -> bool:
        return self._resposta is not None

    def verificar(self) -> bool:
        """Começa a verificação. False se já houver uma em andamento."""
        if self._resposta is not None:
            return False
        if self._rede is None:
            self._rede = QNetworkAccessManager(self)
        pedido = QNetworkRequest(QUrl(URL_API))
        pedido.setRawHeader(b"Accept", b"application/vnd.github+json")
        pedido.setRawHeader(b"User-Agent", f"pet-desktop/{self._versao}".encode())
        pedido.setTransferTimeout(_TEMPO_LIMITE_MS)
        self._resposta = self._rede.get(pedido)
        self._resposta.finished.connect(self._ao_terminar)
        return True

    def _ao_terminar(self) -> None:
        resposta, self._resposta = self._resposta, None
        if resposta is None:
            return
        try:
            codigo = resposta.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if resposta.error() != QNetworkReply.NetworkError.NoError:
                if codigo == 404:
                    resultado = Resultado("erro", self._versao, mensagem="nenhum release publicado ainda")
                else:
                    resultado = Resultado("erro", self._versao, mensagem=resposta.errorString())
            else:
                resultado = interpretar_release(bytes(resposta.readAll().data()), self._versao)
        finally:
            resposta.deleteLater()
        logger.info("verificação de atualização: %s", resultado)
        self.terminou.emit(resultado)
