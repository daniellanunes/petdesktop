"""Pequenas diferenças entre Windows e macOS que vários módulos usam.

* Fontes da interface (Segoe UI/Consolas no Windows; Helvetica Neue/Menlo no Mac).
* Nome do sistema nos textos do menu ("Iniciar com o Windows" / "Iniciar com o Mac").
* Instância única fora do Windows (trava de arquivo com ``fcntl``). No Windows o
  projeto continua usando o mutex nomeado (``CreateMutexW``).
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
from pathlib import Path

__all__ = [
    "FONTE_INTERFACE",
    "FONTE_MONO",
    "NO_MAC",
    "NO_WINDOWS",
    "NOME_SISTEMA",
    "TravaArquivo",
]

logger = logging.getLogger(__name__)

NO_WINDOWS = sys.platform == "win32"
NO_MAC = sys.platform == "darwin"

if NO_MAC:
    FONTE_INTERFACE = "Helvetica Neue"
    FONTE_MONO = "Menlo"
    NOME_SISTEMA = "Mac"
elif NO_WINDOWS:
    FONTE_INTERFACE = "Segoe UI"
    FONTE_MONO = "Consolas"
    NOME_SISTEMA = "Windows"
else:
    FONTE_INTERFACE = "Sans Serif"
    FONTE_MONO = "Monospace"
    NOME_SISTEMA = "sistema"


class TravaArquivo:
    """Instância única via ``flock`` num arquivo em ``$TMPDIR``. O SO libera a trava se o processo morrer."""

    def __init__(self, nome: str, pasta: Path | None = None) -> None:
        seguro = "".join(c if c.isalnum() or c in "-_." else "_" for c in nome)
        self.caminho = (pasta or Path(tempfile.gettempdir())) / f"{seguro}.lock"
        self._fd: int | None = None

    def adquirir(self) -> bool:
        """True se esta for a única instância. Se a trava não puder ser criada, segue sem ela."""
        try:
            import fcntl
        except ImportError:  # Windows: quem chama usa o mutex
            return True
        try:
            fd = os.open(self.caminho, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError:
            logger.warning("não foi possível criar %s; seguindo sem trava", self.caminho, exc_info=True)
            return True
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        self._fd = fd
        return True

    def liberar(self) -> None:
        if self._fd is None:
            return
        try:
            import fcntl

            fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            os.close(self._fd)
            self._fd = None
