"""Janela ativa do macOS: ler, fechar a aba ou a janela e voltar para outra (API de Acessibilidade).

Mesma interface de ``janela_ativa.SistemaJanelas``, via ``ctypes`` e sem PyObjC. Tudo
depende de uma única permissão, que a pessoa concede em Ajustes do Sistema →
Privacidade e Segurança → Acessibilidade. Sem ela, ``ativa`` devolve ``None`` e o
guardião simplesmente não age.

A aba é fechada pelo item de menu do navegador com o atalho Cmd+W, acionado direto no
app certo. Assim nenhuma tecla é simulada e o idioma do teclado não importa.
"""

from __future__ import annotations

import ctypes
import logging
import os
from typing import Any

from pet_desktop import macos
from pet_desktop.distracoes import NAVEGADORES, JanelaInfo

__all__ = ["SistemaJanelasMac"]

logger = logging.getLogger(__name__)

_UTF8 = 0x08000100
_AX_NAO_RESPONDEU = -25204  # kAXErrorCannotComplete
_AX_PONTO, _AX_TAMANHO = 1, 2
_TEMPO_LIMITE_S = 0.25  # um app travado não pode travar o pet
_MAX_JANELAS = 64

_SERVICOS = "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
_FUNDACAO = "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"


class _Par(ctypes.Structure):  # CGPoint e CGSize
    _fields_ = [("a", ctypes.c_double), ("b", ctypes.c_double)]


class SistemaJanelasMac:
    def __init__(self) -> None:
        p, i32 = ctypes.c_void_p, ctypes.c_int32
        ax = self._ax = ctypes.cdll.LoadLibrary(_SERVICOS)
        cf = self._cf = ctypes.cdll.LoadLibrary(_FUNDACAO)
        for lib, nome, retorno, args in (
            (cf, "CFRelease", None, [p]),
            (cf, "CFRetain", p, [p]),
            (cf, "CFEqual", ctypes.c_bool, [p, p]),
            (cf, "CFGetTypeID", ctypes.c_ulong, [p]),
            (cf, "CFStringGetTypeID", ctypes.c_ulong, []),
            (cf, "CFArrayGetTypeID", ctypes.c_ulong, []),
            (cf, "CFNumberGetTypeID", ctypes.c_ulong, []),
            (cf, "CFBooleanGetTypeID", ctypes.c_ulong, []),
            (cf, "CFStringCreateWithCString", p, [p, ctypes.c_char_p, ctypes.c_uint32]),
            (cf, "CFStringGetLength", ctypes.c_long, [p]),
            (cf, "CFStringGetCString", ctypes.c_bool, [p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]),
            (cf, "CFArrayGetCount", ctypes.c_long, [p]),
            (cf, "CFArrayGetValueAtIndex", p, [p, ctypes.c_long]),
            (cf, "CFNumberGetValue", ctypes.c_bool, [p, ctypes.c_int, p]),
            (cf, "CFBooleanGetValue", ctypes.c_bool, [p]),
            (cf, "CFDictionaryCreate", p, [p, p, p, ctypes.c_long, p, p]),
            (ax, "AXIsProcessTrusted", ctypes.c_bool, []),
            (ax, "AXIsProcessTrustedWithOptions", ctypes.c_bool, [p]),
            (ax, "AXUIElementGetTypeID", ctypes.c_ulong, []),
            (ax, "AXUIElementCreateApplication", p, [i32]),
            (ax, "AXUIElementSetMessagingTimeout", i32, [p, ctypes.c_float]),
            (ax, "AXUIElementCopyAttributeValue", i32, [p, p, ctypes.POINTER(p)]),
            (ax, "AXUIElementSetAttributeValue", i32, [p, p, p]),
            (ax, "AXUIElementPerformAction", i32, [p, p]),
            (ax, "AXValueGetValue", ctypes.c_bool, [p, i32, p]),
        ):
            funcao = getattr(lib, nome)
            funcao.restype, funcao.argtypes = retorno, args
        self._verdadeiro = p.in_dll(cf, "kCFBooleanTrue")
        self._falso = p.in_dll(cf, "kCFBooleanFalse")
        self._textos: dict[str, int] = {}
        # A Acessibilidade não dá um número à janela: guardamos cada uma com um id nosso.
        self._janelas: dict[int, tuple[int, int]] = {}  # id -> (AXUIElement, pid)
        self._proximo_id = 1
        self._ultima: tuple[int, JanelaInfo] | None = None  # (pid, janela)

    # -- Permissão -----------------------------------------------------------------

    def permitido(self) -> bool:
        return bool(self._ax.AXIsProcessTrusted())

    def pedir_permissao(self) -> None:
        """Mostra o pedido do macOS, com o botão que abre os Ajustes do Sistema."""
        chave = ctypes.c_void_p.in_dll(self._ax, "kAXTrustedCheckOptionPrompt")
        chaves = (ctypes.c_void_p * 1)(chave.value)
        valores = (ctypes.c_void_p * 1)(self._verdadeiro.value)
        opcoes = self._cf.CFDictionaryCreate(None, chaves, valores, 1, None, None)
        if opcoes:
            self._ax.AXIsProcessTrustedWithOptions(opcoes)
            self._cf.CFRelease(opcoes)

    # -- Mesma interface do Windows --------------------------------------------------

    def ativa(self) -> JanelaInfo | None:
        """A janela em uso. ``None`` sem permissão, sem janela ou se for do próprio pet."""
        app = self._app_da_frente()
        if app is None or not self.permitido():
            return None
        pid, processo = app
        if pid == os.getpid():
            return None
        elemento = self._app(pid)
        try:
            erro, janela = self._ler(elemento, "AXFocusedWindow")
            if erro == _AX_NAO_RESPONDEU and self._ultima is not None and self._ultima[0] == pid:
                return self._ultima[1]  # ocupado: considera que nada mudou
            if not janela:  # sem foco no teclado (um painel por cima), a principal continua valendo
                _erro, janela = self._ler(elemento, "AXMainWindow")
            if not janela:
                return None
        finally:
            self._cf.CFRelease(elemento)
        id_ = self._registrar(janela, pid)
        janela = self._janelas[id_][0]
        erro, titulo = self._texto(janela, "AXTitle")
        if erro == _AX_NAO_RESPONDEU and self._ultima is not None and self._ultima[1].hwnd == id_:
            return self._ultima[1]
        x, y = self._par(janela, "AXPosition", _AX_PONTO)
        largura, altura = self._par(janela, "AXSize", _AX_TAMANHO)
        info = JanelaInfo(id_, processo, titulo, round(x), round(y), round(x + largura), round(y + altura))
        self._ultima = pid, info
        return info

    def existe(self, hwnd: int) -> bool:
        guardada = self._janelas.get(hwnd)
        return guardada is not None and bool(self._texto(guardada[0], "AXRole")[1])

    def fechar(self, janela: JanelaInfo) -> bool:
        """Fecha a aba (navegador) ou a janela do app. False se não deu para pedir."""
        atual = self.ativa()
        guardada = self._janelas.get(janela.hwnd)
        if guardada is None or atual is None or atual.hwnd != janela.hwnd:
            return False
        elemento, pid = guardada
        if janela.navegador:
            return self._fechar_aba(pid)
        _erro, botao = self._ler(elemento, "AXCloseButton")
        if not botao:
            return False
        try:
            return self._agir(botao, "AXPress")
        finally:
            self._cf.CFRelease(botao)

    def trazer_para_frente(self, hwnd: int) -> bool:
        guardada = self._janelas.get(hwnd)
        if guardada is None or not self.existe(hwnd):
            return False
        janela, pid = guardada
        self._ax.AXUIElementSetAttributeValue(janela, self._str("AXMinimized"), self._falso)
        self._agir(janela, "AXRaise")
        app = self._app(pid)
        try:
            return self._ax.AXUIElementSetAttributeValue(app, self._str("AXFrontmost"), self._verdadeiro) == 0
        finally:
            self._cf.CFRelease(app)

    # -- Detalhes --------------------------------------------------------------------

    def _app_da_frente(self) -> tuple[int, str] | None:
        """(pid, programa): o identificador, nos navegadores; o nome do app, nos outros."""
        objc = macos._objc()
        if objc is None:
            return None
        espaco = objc.enviar(objc.classe("NSAutoreleasePool"), "new")
        try:
            app = objc.enviar(objc.enviar(objc.classe("NSWorkspace"), "sharedWorkspace"), "frontmostApplication")
            if not app:
                return None
            pid = objc.enviar(app, "processIdentifier", restype=ctypes.c_int)
            pacote = self._para_str(objc.enviar(app, "bundleIdentifier")).lower()
            nome = self._para_str(objc.enviar(app, "localizedName")).lower()
            return pid, (pacote if pacote in NAVEGADORES else nome or pacote)
        finally:
            objc.enviar(espaco, "drain", restype=None)

    def _fechar_aba(self, pid: int) -> bool:
        """Aciona o item de menu cujo atalho é Cmd+W, sem Shift (que fecharia a janela toda)."""
        app = self._app(pid)
        soltar = [app]
        try:
            _erro, barra = self._ler(app, "AXMenuBar")
            if not barra:
                return False
            soltar.append(barra)
            for menu in self._filhos(barra, soltar):
                for lista in self._filhos(menu, soltar):
                    for item in self._filhos(lista, soltar):
                        if self._texto(item, "AXMenuItemCmdChar")[1].upper() != "W":
                            continue
                        if self._numero(item, "AXMenuItemCmdModifiers") == 0 and self._numero(item, "AXEnabled"):
                            return self._agir(item, "AXPress")
            return False
        finally:
            for ref in reversed(soltar):
                self._cf.CFRelease(ref)

    def _app(self, pid: int) -> int:
        elemento = self._ax.AXUIElementCreateApplication(pid)
        self._ax.AXUIElementSetMessagingTimeout(elemento, _TEMPO_LIMITE_S)
        return elemento

    def _registrar(self, janela: int, pid: int) -> int:
        """Id estável da janela. Assume a posse da referência recebida."""
        for id_, (conhecida, _pid) in self._janelas.items():
            if self._cf.CFEqual(conhecida, janela):
                self._cf.CFRelease(janela)
                return id_
        if len(self._janelas) >= _MAX_JANELAS:
            antiga = next(iter(self._janelas))
            self._cf.CFRelease(self._janelas.pop(antiga)[0])
        self._ax.AXUIElementSetMessagingTimeout(janela, _TEMPO_LIMITE_S)
        id_, self._proximo_id = self._proximo_id, self._proximo_id + 1
        self._janelas[id_] = (janela, pid)
        return id_

    def _str(self, texto: str) -> int:
        ref = self._textos.get(texto)
        if ref is None:
            ref = self._textos[texto] = self._cf.CFStringCreateWithCString(None, texto.encode(), _UTF8)
        return ref

    def _para_str(self, ref: int | None) -> str:
        if not ref or self._cf.CFGetTypeID(ref) != self._cf.CFStringGetTypeID():
            return ""
        tamanho = self._cf.CFStringGetLength(ref) * 4 + 1
        destino = ctypes.create_string_buffer(tamanho)
        return destino.value.decode() if self._cf.CFStringGetCString(ref, destino, tamanho, _UTF8) else ""

    def _ler(self, elemento: int, atributo: str) -> tuple[int, int | None]:
        """(erro, valor). Quem chama solta o valor com ``CFRelease``."""
        valor = ctypes.c_void_p()
        erro = self._ax.AXUIElementCopyAttributeValue(elemento, self._str(atributo), ctypes.byref(valor))
        return erro, valor.value if erro == 0 else None

    def _texto(self, elemento: int, atributo: str) -> tuple[int, str]:
        erro, valor = self._ler(elemento, atributo)
        texto = self._para_str(valor)
        if valor:
            self._cf.CFRelease(valor)
        return erro, texto

    def _numero(self, elemento: int, atributo: str) -> int | None:
        _erro, valor = self._ler(elemento, atributo)
        if not valor:
            return None
        try:
            tipo = self._cf.CFGetTypeID(valor)
            if tipo == self._cf.CFBooleanGetTypeID():
                return int(self._cf.CFBooleanGetValue(valor))
            destino = ctypes.c_int64(0)
            if tipo == self._cf.CFNumberGetTypeID() and self._cf.CFNumberGetValue(valor, 4, ctypes.byref(destino)):
                return destino.value
            return None
        finally:
            self._cf.CFRelease(valor)

    def _par(self, elemento: int, atributo: str, tipo: int) -> tuple[float, float]:
        _erro, valor = self._ler(elemento, atributo)
        par = _Par()
        if valor:
            self._ax.AXValueGetValue(valor, tipo, ctypes.byref(par))
            self._cf.CFRelease(valor)
        return par.a, par.b

    def _filhos(self, elemento: int, soltar: list[int]) -> list[int]:
        _erro, lista = self._ler(elemento, "AXChildren")
        if not lista:
            return []
        soltar.append(lista)  # os filhos valem enquanto a lista existir
        if self._cf.CFGetTypeID(lista) != self._cf.CFArrayGetTypeID():
            return []
        return [self._cf.CFArrayGetValueAtIndex(lista, i) for i in range(self._cf.CFArrayGetCount(lista))]

    def _agir(self, elemento: Any, acao: str) -> bool:
        erro = self._ax.AXUIElementPerformAction(elemento, self._str(acao))
        # sem resposta a tempo, o pedido já foi entregue (ex.: a janela abriu uma pergunta)
        return erro in (0, _AX_NAO_RESPONDEU)
