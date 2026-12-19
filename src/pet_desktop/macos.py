"""Integração com o macOS (Cocoa) via ``ctypes``, sem PyObjC.

É o equivalente, no Mac, das chamadas Win32 de ``janela.py`` e ``barra_tarefas.py``.
Fala direto com o runtime do Objective-C (``objc_msgSend``) para ajustar o que o
Qt não expõe:

* **Nível da janela:** acima do Dock (``NSStatusWindowLevel``), para o pet poder
  andar e ser arrastado por cima dele.
* **Spaces:** o pet aparece em todas as mesas (``CanJoinAllSpaces``), fica parado
  quando a pessoa troca de mesa (``Stationary``) e não entra no Cmd+Tab/Exposé
  (``IgnoresCycle``/``Transient``). Como a janela **não** é ``FullScreenAuxiliary``,
  ela some sozinha quando um app está em tela cheia (que tem um Space próprio). É o
  equivalente ao ``tela_cheia_ativa`` do Windows.
* **Sem roubar o foco:** painel não ativável e ``hidesOnDeactivate = NO``.
* **Atravessável:** ``setIgnoresMouseEvents:`` (o ``WS_EX_TRANSPARENT`` do Windows).
* **Sem ícone no Dock:** política de ativação ``Accessory`` (como ``LSUIElement``).
* **Iniciar com o Mac:** um LaunchAgent em ``~/Library/LaunchAgents``.

Todas as funções são tolerantes: fora do macOS, ou se algo falhar, não fazem nada
e devolvem ``False``. O pet continua funcionando, só sem o ajuste fino.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import plistlib
import sys
from functools import cache
from pathlib import Path
from typing import Any

__all__ = [
    "ROTULO_LAUNCH_AGENT",
    "NO_MAC",
    "caminho_launch_agent",
    "comando_inicializacao",
    "configurar_janela",
    "definir_atravessavel",
    "definir_inicializacao",
    "inicializacao_ativa",
    "na_mesa_ativa",
    "ocultar_icone_do_dock",
]

logger = logging.getLogger(__name__)

NO_MAC = sys.platform == "darwin"

ROTULO_LAUNCH_AGENT = "io.github.daniellanunes.petdesktop"

# NSWindowLevel: o Dock fica no 20 (kCGDockWindowLevel); a barra de menus no 24.
NIVEL_STATUS = 25  # NSStatusWindowLevel

# NSWindowCollectionBehavior
_CAN_JOIN_ALL_SPACES = 1 << 0
_TRANSIENT = 1 << 3
_STATIONARY = 1 << 4
_IGNORES_CYCLE = 1 << 6
_FULL_SCREEN_AUXILIARY = 1 << 8
_FULL_SCREEN_NONE = 1 << 9
_COMPORTAMENTO_TELA_CHEIA = _CAN_JOIN_ALL_SPACES | _TRANSIENT | _IGNORES_CYCLE | _FULL_SCREEN_AUXILIARY
_COMPORTAMENTO_PET = _CAN_JOIN_ALL_SPACES | _TRANSIENT | _STATIONARY | _IGNORES_CYCLE | _FULL_SCREEN_NONE

_NS_NONACTIVATING_PANEL = 1 << 7          # NSWindowStyleMaskNonactivatingPanel
_NS_ACTIVATION_POLICY_ACCESSORY = 1       # NSApplicationActivationPolicyAccessory


# ---------------------------------------------------------------------------
# Runtime do Objective-C
# ---------------------------------------------------------------------------


class _ObjC:
    """Chamadas mínimas ao runtime: classes, seletores e ``objc_msgSend`` tipado."""

    def __init__(self) -> None:
        caminho = ctypes.util.find_library("objc") or "/usr/lib/libobjc.A.dylib"
        self.lib = ctypes.cdll.LoadLibrary(caminho)
        # AppKit já está carregado pelo Qt; carregar de novo só garante os símbolos.
        ctypes.cdll.LoadLibrary("/System/Library/Frameworks/AppKit.framework/AppKit")

        self.lib.objc_getClass.argtypes = [ctypes.c_char_p]
        self.lib.objc_getClass.restype = ctypes.c_void_p
        self.lib.sel_registerName.argtypes = [ctypes.c_char_p]
        self.lib.sel_registerName.restype = ctypes.c_void_p
        self._endereco_msg = ctypes.cast(self.lib.objc_msgSend, ctypes.c_void_p).value
        self._funcoes: dict[tuple[Any, ...], Any] = {}

    def classe(self, nome: str) -> int | None:
        return self.lib.objc_getClass(nome.encode())

    def enviar(self, alvo: int | None, seletor: str, *args: Any, restype: Any = ctypes.c_void_p,
               argtypes: tuple[Any, ...] = ()) -> Any:
        """``[alvo seletor:args...]``. Cada assinatura vira um protótipo próprio (obrigatório no arm64)."""
        if not alvo:
            return None
        chave = (restype, *argtypes)
        funcao = self._funcoes.get(chave)
        if funcao is None:
            prototipo = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)
            funcao = prototipo(self._endereco_msg)
            self._funcoes[chave] = funcao
        return funcao(alvo, self.lib.sel_registerName(seletor.encode()), *args)

    def responde(self, alvo: int | None, seletor: str) -> bool:
        if not alvo:
            return False
        sel = self.lib.sel_registerName(seletor.encode())
        return bool(self.enviar(alvo, "respondsToSelector:", sel, restype=ctypes.c_bool,
                                argtypes=(ctypes.c_void_p,)))


@cache
def _objc() -> _ObjC | None:
    if not NO_MAC:
        return None
    try:
        return _ObjC()
    except (OSError, AttributeError):
        logger.warning("runtime do Objective-C indisponível; seguindo sem ajustes nativos", exc_info=True)
        return None


def _qt_no_cocoa() -> bool:
    """True só com o Qt usando a plataforma nativa (nos testes ``offscreen`` não há NSView)."""
    try:
        from PySide6.QtGui import QGuiApplication
    except ImportError:
        return False
    return QGuiApplication.instance() is not None and QGuiApplication.platformName() == "cocoa"


def _nswindow(widget: Any) -> tuple[_ObjC, int] | None:
    """NSWindow da janela de topo de um QWidget (``winId()`` no Mac é o NSView)."""
    if not _qt_no_cocoa():
        return None
    objc = _objc()
    if objc is None:
        return None
    try:
        nsview = int(widget.winId())
    except (RuntimeError, TypeError, ValueError):
        return None
    if not nsview:
        return None
    nswindow = objc.enviar(nsview, "window")
    if not nswindow:
        return None
    return objc, nswindow


# ---------------------------------------------------------------------------
# Janelas
# ---------------------------------------------------------------------------


def configurar_janela(widget: Any, *, atravessavel: bool | None = None, nivel: int = NIVEL_STATUS,
                      sobre_tela_cheia: bool = False) -> bool:
    """Aplica nível, comportamento em Spaces, não-ativação e (opcional) o modo atravessável.

    Pode ser chamada várias vezes (o Qt às vezes refaz a NSWindow ao mostrar ou ao
    trocar flags). Só funciona depois de a janela nativa existir (``winId()``).
    ``sobre_tela_cheia`` deixa a janela aparecer também na mesa de um app em tela cheia
    (o aviso do guardião precisa ser visto antes de fechar alguma coisa).
    """
    alvo = _nswindow(widget)
    if alvo is None:
        return False
    objc, janela = alvo
    try:
        objc.enviar(janela, "setLevel:", nivel, restype=None, argtypes=(ctypes.c_long,))
        objc.enviar(janela, "setCollectionBehavior:",
                    _COMPORTAMENTO_TELA_CHEIA if sobre_tela_cheia else _COMPORTAMENTO_PET,
                    restype=None, argtypes=(ctypes.c_ulong,))
        objc.enviar(janela, "setHidesOnDeactivate:", False, restype=None, argtypes=(ctypes.c_bool,))
        objc.enviar(janela, "setHasShadow:", False, restype=None, argtypes=(ctypes.c_bool,))
        classe_painel = objc.classe("NSPanel")
        eh_painel = classe_painel and objc.enviar(janela, "isKindOfClass:", classe_painel,
                                                  restype=ctypes.c_bool, argtypes=(ctypes.c_void_p,))
        if eh_painel:
            mascara = int(objc.enviar(janela, "styleMask", restype=ctypes.c_ulong))
            if not mascara & _NS_NONACTIVATING_PANEL:
                objc.enviar(janela, "setStyleMask:", mascara | _NS_NONACTIVATING_PANEL, restype=None,
                            argtypes=(ctypes.c_ulong,))
            objc.enviar(janela, "setBecomesKeyOnlyIfNeeded:", True, restype=None, argtypes=(ctypes.c_bool,))
        if atravessavel is not None:
            objc.enviar(janela, "setIgnoresMouseEvents:", bool(atravessavel), restype=None,
                        argtypes=(ctypes.c_bool,))
        return True
    except (OSError, ctypes.ArgumentError):
        logger.debug("falha ao configurar a NSWindow", exc_info=True)
        return False


def definir_atravessavel(widget: Any, atravessavel: bool) -> bool:
    """Liga/desliga ``ignoresMouseEvents`` (os cliques passam para o que estiver embaixo)."""
    alvo = _nswindow(widget)
    if alvo is None:
        return False
    objc, janela = alvo
    objc.enviar(janela, "setIgnoresMouseEvents:", bool(atravessavel), restype=None, argtypes=(ctypes.c_bool,))
    return True


def trazer_para_frente(widget: Any, nivel: int = NIVEL_STATUS) -> bool:
    """Reafirma o nível e põe a janela na frente **sem** ativar o app (``orderFrontRegardless``)."""
    alvo = _nswindow(widget)
    if alvo is None:
        return False
    objc, janela = alvo
    objc.enviar(janela, "setLevel:", nivel, restype=None, argtypes=(ctypes.c_long,))
    objc.enviar(janela, "orderFrontRegardless", restype=None)
    return True


def na_mesa_ativa(widget: Any) -> bool:
    """False se a pessoa está em uma mesa onde a janela não aparece (um app em tela cheia)."""
    alvo = _nswindow(widget)
    if alvo is None:
        return True
    objc, janela = alvo
    return bool(objc.enviar(janela, "isOnActiveSpace", restype=ctypes.c_bool))


def ocultar_icone_do_dock() -> bool:
    """Tira o app do Dock e do Cmd+Tab (``NSApplicationActivationPolicyAccessory``).

    Chamar depois de criar o ``QApplication``. No .app empacotado o ``Info.plist``
    já traz ``LSUIElement``; esta chamada cobre a execução pelo código-fonte.
    """
    objc = _objc() if _qt_no_cocoa() else None
    if objc is None:
        return False
    app = objc.enviar(objc.classe("NSApplication"), "sharedApplication")
    if not app:
        return False
    return bool(objc.enviar(app, "setActivationPolicy:", _NS_ACTIVATION_POLICY_ACCESSORY,
                            restype=ctypes.c_bool, argtypes=(ctypes.c_long,)))


# ---------------------------------------------------------------------------
# Iniciar com o Mac (LaunchAgent)
# ---------------------------------------------------------------------------


def caminho_launch_agent() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{ROTULO_LAUNCH_AGENT}.plist"


def comando_inicializacao() -> list[str]:
    """Argumentos que o launchd usa para abrir o pet no login."""
    executavel = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        # Dentro do .app: Contents/MacOS/pet-desktop. "open" respeita o bundle (LSUIElement etc.).
        for pai in executavel.parents:
            if pai.suffix == ".app":
                return ["/usr/bin/open", "-a", str(pai)]
        return [str(executavel)]
    return [str(executavel), "-m", "pet_desktop"]


def _conteudo_launch_agent(argumentos: list[str]) -> dict[str, Any]:
    conteudo: dict[str, Any] = {
        "Label": ROTULO_LAUNCH_AGENT,
        "ProgramArguments": argumentos,
        "RunAtLoad": True,
        "ProcessType": "Interactive",
    }
    if not getattr(sys, "frozen", False):
        # Rodando pelo código: o pacote fica em <raiz>/src.
        conteudo["EnvironmentVariables"] = {"PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    return conteudo


def inicializacao_ativa(caminho: Path | None = None) -> bool:
    caminho = caminho or caminho_launch_agent()
    try:
        with caminho.open("rb") as arquivo:
            dados = plistlib.load(arquivo)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return False
    return bool(dados.get("ProgramArguments"))


def definir_inicializacao(ativar: bool, *, argumentos: list[str] | None = None,
                          caminho: Path | None = None) -> bool:
    """Cria ou apaga o LaunchAgent. Vale a partir do próximo login. Nunca levanta exceção."""
    caminho = caminho or caminho_launch_agent()
    try:
        if ativar:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            conteudo = _conteudo_launch_agent(argumentos if argumentos is not None else comando_inicializacao())
            with caminho.open("wb") as arquivo:
                plistlib.dump(conteudo, arquivo)
        else:
            caminho.unlink(missing_ok=True)
        return True
    except OSError:
        logger.warning("falha ao atualizar o LaunchAgent %s", caminho, exc_info=True)
        return False
