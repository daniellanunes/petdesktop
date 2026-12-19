"""Janela ativa do Windows: ler, fechar a aba ou o app e voltar para outra janela (Win32).

Só é consultada durante o foco. Lê o nome do programa, o título e a posição da janela;
nada disso é gravado nem enviado.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from ctypes import wintypes

from pet_desktop.distracoes import JanelaInfo

__all__ = ["SistemaJanelas", "sistema_de_janelas"]

logger = logging.getLogger(__name__)

_WM_CLOSE = 0x0010
_SW_RESTORE = 9
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_VK_CONTROL = 0x11
_VK_W = 0x57
_MODIFICADORES = (0x10, 0x11, 0x12, 0x5B, 0x5C)  # Shift, Ctrl, Alt, Win esquerda e direita
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MOUSEINPUT(ctypes.Structure):  # só para a união ter o tamanho que o Windows espera
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _UNIAO(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _UNIAO)]


class SistemaJanelas:
    """Acesso às janelas dos outros programas. Fora do Windows, não faz nada."""

    def __init__(self) -> None:
        self._user32 = None
        if sys.platform != "win32":
            return
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
        u.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
        u.SendInput.restype = wintypes.UINT
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        for nome in ("IsWindow", "IsWindowVisible", "IsIconic", "SetForegroundWindow"):
            getattr(u, nome).argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
        ]
        self._user32, self._kernel32 = u, k

    def ativa(self) -> JanelaInfo | None:
        """A janela em primeiro plano. ``None`` se não houver ou se for do próprio pet."""
        if self._user32 is None:
            return None
        hwnd = self._user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD(0)
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return None
        titulo = ctypes.create_unicode_buffer(1024)
        self._user32.GetWindowTextW(hwnd, titulo, len(titulo))
        rect = wintypes.RECT()
        self._user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return JanelaInfo(
            int(hwnd), self._nome_processo(pid.value), titulo.value,
            rect.left, rect.top, rect.right, rect.bottom,
        )

    def permitido(self) -> bool:
        return True  # só o macOS exige permissão

    def pedir_permissao(self) -> None:
        pass

    def existe(self, hwnd: int) -> bool:
        return self._user32 is not None and bool(self._user32.IsWindow(hwnd) and self._user32.IsWindowVisible(hwnd))

    def modificador_apertado(self) -> bool:
        """Shift, Ctrl, Alt ou Win apertado agora (Ctrl+Shift+W fecharia o navegador inteiro)."""
        return self._user32 is not None and any(self._user32.GetAsyncKeyState(vk) & 0x8000 for vk in _MODIFICADORES)

    def fechar(self, janela: JanelaInfo) -> bool:
        """Fecha a aba (navegador) ou pede ao app para fechar. False se não deu para pedir.

        No navegador o atalho vai para a janela em primeiro plano, então ela tem que ser
        a mesma, e nenhuma tecla modificadora pode estar apertada.
        """
        if self._user32 is None:
            return False
        if not janela.navegador:
            return bool(self._user32.PostMessageW(janela.hwnd, _WM_CLOSE, 0, 0))
        if self.modificador_apertado() or self._user32.GetForegroundWindow() != janela.hwnd:
            return False
        teclas = ((_VK_CONTROL, 0), (_VK_W, 0), (_VK_W, _KEYEVENTF_KEYUP), (_VK_CONTROL, _KEYEVENTF_KEYUP))
        entradas = (_INPUT * len(teclas))()
        for entrada, (vk, flags) in zip(entradas, teclas, strict=True):
            entrada.type = _INPUT_KEYBOARD
            entrada.u.ki = _KEYBDINPUT(vk, 0, flags, 0, 0)
        return self._user32.SendInput(len(teclas), entradas, ctypes.sizeof(_INPUT)) == len(teclas)

    def trazer_para_frente(self, hwnd: int) -> bool:
        """Volta para a janela de trabalho. O Windows pode recusar (aí o ícone só pisca)."""
        if not self.existe(hwnd):
            return False
        if self._user32.IsIconic(hwnd):
            self._user32.ShowWindow(hwnd, _SW_RESTORE)
        self._user32.SetForegroundWindow(hwnd)
        return self._user32.GetForegroundWindow() == hwnd

    def _nome_processo(self, pid: int) -> str:
        handle = self._kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            tamanho = wintypes.DWORD(1024)
            caminho = ctypes.create_unicode_buffer(tamanho.value)
            if not self._kernel32.QueryFullProcessImageNameW(handle, 0, caminho, ctypes.byref(tamanho)):
                return ""
            return os.path.basename(caminho.value).lower()
        finally:
            self._kernel32.CloseHandle(handle)


def sistema_de_janelas():  # noqa: ANN201 - SistemaJanelas ou SistemaJanelasMac
    if sys.platform == "darwin":
        from pet_desktop.janela_ativa_mac import SistemaJanelasMac

        try:
            return SistemaJanelasMac()
        except (OSError, AttributeError, ValueError):
            logger.warning("API de Acessibilidade indisponível; o guardião não vai agir", exc_info=True)
    return SistemaJanelas()
