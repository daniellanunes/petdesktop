"""Toca os sons do app (assets/sons/*.wav) sem travar o pet.

Usa ``winsound`` (já vem com o Python) no Windows e o ``afplay`` do sistema no Mac. O primeiro não tem controle de volume, então uma
cópia do som com o volume escolhido é feita na pasta temporária na primeira vez.
"""

from __future__ import annotations

import array
import logging
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

__all__ = ["Sons", "som_da_voz"]

logger = logging.getLogger(__name__)


def som_da_voz(voz: str) -> str:
    return "miado" if voz == "miau" else "latido"


class Sons:
    def __init__(self, pasta: Path, *, volume: int = 70, mudo: bool = False) -> None:
        self._pasta = Path(pasta)
        self._prontos: dict[tuple[str, int], Path] = {}
        self._temporaria: tempfile.TemporaryDirectory[str] | None = None
        self._afplay: subprocess.Popen[bytes] | None = None
        self.volume = volume
        self.mudo = mudo

    def tocar(self, nome: str) -> bool:
        """Começa a tocar e volta na hora. Um som novo interrompe o anterior."""
        volume = max(0, min(int(self.volume), 100))
        if self.mudo or volume == 0 or sys.platform not in ("win32", "darwin"):
            return False
        try:
            caminho = self._preparar(nome, volume)
            self._parar()
            if sys.platform == "darwin":
                self._afplay = subprocess.Popen(
                    ["/usr/bin/afplay", str(caminho)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            else:
                import winsound

                winsound.PlaySound(str(caminho), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except (OSError, RuntimeError, EOFError, wave.Error, subprocess.TimeoutExpired):
            logger.warning("não foi possível tocar o som %r", nome, exc_info=True)
            return False
        return True

    def _parar(self) -> None:
        if self._afplay is not None:
            if self._afplay.poll() is None:
                self._afplay.terminate()
            self._afplay.wait(timeout=1)
            self._afplay = None

    def encerrar(self) -> None:
        if self._temporaria is None:
            return
        try:
            if sys.platform == "win32":
                import winsound

                winsound.PlaySound(None, 0)  # solta o arquivo antes de apagar
            self._parar()
            self._temporaria.cleanup()
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            logger.debug("falha ao limpar os sons temporários", exc_info=True)
        self._temporaria = None
        self._prontos.clear()

    def _preparar(self, nome: str, volume: int) -> Path:
        original = self._pasta / f"{nome}.wav"
        if volume == 100:
            return original
        pronto = self._prontos.get((nome, volume))
        if pronto is not None:
            return pronto
        if self._temporaria is None:
            self._temporaria = tempfile.TemporaryDirectory(prefix="pet-desktop-", ignore_cleanup_errors=True)
        with wave.open(str(original), "rb") as entrada:
            parametros = entrada.getparams()
            amostras = array.array("h", entrada.readframes(entrada.getnframes()))
        ganho = (volume / 100.0) ** 2  # o ouvido percebe o volume em escala curva
        for i, a in enumerate(amostras):
            amostras[i] = int(a * ganho)
        pronto = Path(self._temporaria.name) / f"{nome}-{volume}.wav"
        with wave.open(str(pronto), "wb") as saida:
            saida.setparams(parametros)
            saida.writeframes(amostras.tobytes())
        self._prontos[(nome, volume)] = pronto
        return pronto
