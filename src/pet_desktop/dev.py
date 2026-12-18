"""Ferramentas do modo de desenvolvimento (``python -m pet_desktop --dev``).

O módulo só é importado em modo dev. Ele não altera a lógica do domínio:

- Log DEBUG no console e em ``logs/dev.log`` (rotativo), mais mensagens do Qt e
  exceções não tratadas.
- Log das mudanças de estado/direção do pet e da geometria da barra de tarefas.
  Isso é feito envolvendo métodos de ``comportamento`` e ``barra_tarefas`` em
  tempo de execução, e só registra quando o valor muda.
- Instância única via mutex nomeado próprio do modo dev. O nome é diferente do
  mutex de ``main()``, para não bloquear a própria instância.
- Atalho global Ctrl+Alt+Q para encerrar (``RegisterHotKey``). Só no Windows; no
  macOS um atalho global exigiria permissão de Acessibilidade, então use "Sair" no
  menu. No macOS a instância única é uma trava de arquivo (``flock``).

Exceção consciente à regra de "um único thread" (ARQUITETURA §3): o atalho
roda num thread auxiliar com fila de mensagens própria. O thread não toca em
Qt; só agenda ``QCoreApplication.quit`` via ``QueuedConnection``, que é thread-safe.

Para a interface: use ``from pet_desktop import dev`` e ``dev.dev_mode`` (ou
``dev.em_modo_dev()``). Não faça ``from pet_desktop.dev import dev_mode``, que
copia o valor no momento do import. A variável de ambiente ``PET_DESKTOP_DEV=1``
também é definida.
"""

from __future__ import annotations

import ctypes
import functools
import inspect
import logging
import logging.handlers
import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable

if sys.platform == "win32":
    from ctypes import wintypes

dev_mode: bool = False

NOME_MUTEX = "Local\\pet-desktop.dev"
ARQUIVO_LOG = "dev.log"

log = logging.getLogger("pet_desktop.dev")

_MARCA = "_pet_dev_instrumentado"
_sessao: "SessaoDev | None" = None
_handler_qt: Callable[..., None] | None = None  # mantém referência viva


def em_modo_dev() -> bool:
    """Leitura segura de ``dev_mode`` para a interface."""
    return dev_mode


class JaEmExecucaoError(RuntimeError):
    """Já existe outra instância do pet_desktop em modo dev."""


# --------------------------------------------------------------------------- log


def _pasta_logs() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "logs"
    return Path(__file__).resolve().parents[2] / "logs"  # raiz do projeto


def configurar_log() -> Path | None:
    """Configura o logger raiz em DEBUG. Devolve o caminho do arquivo de log, ou None."""
    raiz = logging.getLogger()
    raiz.setLevel(logging.DEBUG)

    if sys.stderr is not None:  # pythonw não tem console
        console = logging.StreamHandler(sys.stderr)
        console.setLevel(logging.DEBUG)
        console.setFormatter(
            logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-7s [%(name)s] %(message)s", "%H:%M:%S")
        )
        raiz.addHandler(console)

    caminho: Path | None = None
    pasta = _pasta_logs()
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        caminho = pasta / ARQUIVO_LOG
        arquivo = logging.handlers.RotatingFileHandler(
            caminho, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        arquivo.setLevel(logging.DEBUG)
        arquivo.setFormatter(
            logging.Formatter(
                "%(asctime)s.%(msecs)03d %(levelname)-7s [%(name)s] %(message)s", "%Y-%m-%d %H:%M:%S"
            )
        )
        raiz.addHandler(arquivo)
    except OSError as erro:
        caminho = None
        log.warning("Sem log em arquivo em %s: %s", pasta, erro)

    sys.excepthook = _excepthook
    return caminho


def _excepthook(tipo: type[BaseException], valor: BaseException, tb: Any) -> None:
    if issubclass(tipo, KeyboardInterrupt):
        sys.__excepthook__(tipo, valor, tb)
        return
    # Exceções dentro de slots do Qt também passam por aqui.
    logging.getLogger("pet_desktop").critical("Exceção não tratada", exc_info=(tipo, valor, tb))


def _instalar_handler_qt() -> None:
    global _handler_qt
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except ImportError:
        log.warning("PySide6 indisponível; mensagens do Qt não serão registradas.")
        return

    niveis = {
        QtMsgType.QtDebugMsg: logging.DEBUG,
        QtMsgType.QtInfoMsg: logging.INFO,
        QtMsgType.QtWarningMsg: logging.WARNING,
        QtMsgType.QtCriticalMsg: logging.ERROR,
        QtMsgType.QtFatalMsg: logging.CRITICAL,
    }
    logger_qt = logging.getLogger("qt")

    def handler(tipo: Any, _contexto: Any, mensagem: str) -> None:
        logger_qt.log(niveis.get(tipo, logging.WARNING), "%s", mensagem)

    _handler_qt = handler
    qInstallMessageHandler(handler)


# ------------------------------------------------------------------- Win32 (dev)

_ERROR_ALREADY_EXISTS = 183
_WM_QUIT = 0x0012
_WM_USER = 0x0400
_WM_HOTKEY = 0x0312
_PM_NOREMOVE = 0x0000
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_Q = 0x51

_win32_cache: tuple[Any, Any] | None = None


def _win32() -> tuple[Any, Any]:
    """Carrega kernel32/user32 sob demanda, com argtypes/restype declarados."""
    global _win32_cache
    if _win32_cache is not None:
        return _win32_cache

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32 = ctypes.WinDLL("user32", use_last_error=True)

    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    k32.GetCurrentThreadId.argtypes = []
    k32.GetCurrentThreadId.restype = wintypes.DWORD

    u32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    u32.RegisterHotKey.restype = wintypes.BOOL
    u32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.UnregisterHotKey.restype = wintypes.BOOL
    u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    u32.GetMessageW.restype = ctypes.c_int  # pode devolver -1
    u32.PeekMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT,
    ]
    u32.PeekMessageW.restype = wintypes.BOOL
    u32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u32.PostThreadMessageW.restype = wintypes.BOOL

    _win32_cache = (k32, u32)
    return _win32_cache


def adquirir_instancia_unica(nome: str = NOME_MUTEX) -> Any:
    """Cria o mutex nomeado (Windows) ou a trava de arquivo (macOS) e devolve o handle.

    Levanta ``JaEmExecucaoError`` se outra instância dev já o tiver, ou ``OSError``
    se a chamada Win32 falhar.
    """
    if sys.platform != "win32":
        from pet_desktop.plataforma import TravaArquivo

        trava = TravaArquivo("pet-desktop.dev")
        if not trava.adquirir():
            raise JaEmExecucaoError(
                "O pet_desktop já está rodando em modo dev. Encerre-o (menu > Sair) antes de abrir outro."
            )
        return trava
    k32, _ = _win32()
    handle = k32.CreateMutexW(None, False, nome)
    erro = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(erro)
    if erro == _ERROR_ALREADY_EXISTS:
        k32.CloseHandle(handle)
        raise JaEmExecucaoError(
            "O pet_desktop já está rodando em modo dev. Encerre-o (Ctrl+Alt+Q) antes de abrir outro."
        )
    return int(handle)


def _liberar_mutex(handle: Any) -> None:
    if handle is not None and hasattr(handle, "liberar"):
        handle.liberar()
        return
    if handle:
        k32, _ = _win32()
        k32.CloseHandle(handle)


class AtalhoGlobal:
    """Hotkey global registrada num thread auxiliar com fila de mensagens própria."""

    _ID = 0xB0A1

    def __init__(self, modificadores: int, tecla: int, ao_disparar: Callable[[], None]) -> None:
        self._modificadores = modificadores
        self._tecla = tecla
        self._ao_disparar = ao_disparar
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._pronto = threading.Event()
        self._registrado = False
        self.erro = 0

    def iniciar(self, timeout: float = 2.0) -> bool:
        self._thread = threading.Thread(target=self._executar, name="pet-dev-atalho", daemon=True)
        self._thread.start()
        if not self._pronto.wait(timeout):
            log.warning("Timeout ao registrar o atalho global.")
            return False
        return self._registrado

    def parar(self) -> None:
        if self._thread is None or not self._thread.is_alive() or not self._thread_id:
            return
        _, u32 = _win32()
        u32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
        self._thread.join(timeout=1.0)

    def _executar(self) -> None:
        k32, u32 = _win32()
        msg = wintypes.MSG()
        self._thread_id = k32.GetCurrentThreadId()
        # Garante que a fila de mensagens exista antes de aceitar PostThreadMessageW.
        u32.PeekMessageW(ctypes.byref(msg), None, _WM_USER, _WM_USER, _PM_NOREMOVE)

        self._registrado = bool(u32.RegisterHotKey(None, self._ID, self._modificadores, self._tecla))
        if not self._registrado:
            self.erro = ctypes.get_last_error()
        self._pronto.set()
        if not self._registrado:
            return

        try:
            while True:
                resultado = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if resultado in (0, -1):  # WM_QUIT ou erro
                    break
                if msg.message == _WM_HOTKEY and msg.wParam == self._ID:
                    try:
                        self._ao_disparar()
                    except Exception:
                        log.exception("Falha ao tratar o atalho global.")
        finally:
            u32.UnregisterHotKey(None, self._ID)


def _pedir_encerramento() -> None:
    """Chamada no thread do atalho; agenda o quit no thread da GUI."""
    log.info("Ctrl+Alt+Q: encerrando o pet_desktop.")
    try:
        from PySide6.QtCore import QCoreApplication, QMetaObject, Qt
    except ImportError:
        log.error("PySide6 indisponível; não foi possível encerrar pelo atalho.")
        return
    app = QCoreApplication.instance()
    if app is None:
        log.warning("QApplication ainda não existe; atalho ignorado.")
        return
    QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)


# --------------------------------------------------------------- instrumentação


def _nome(valor: Any) -> str:
    return "?" if valor is None else str(getattr(valor, "name", valor))


def _arg(args: tuple, kwargs: dict, indice: int, nome: str) -> Any:
    return args[indice] if len(args) > indice else kwargs.get(nome)


def _desc_ret(r: Any) -> str:
    try:
        e, t, d, b = r.esquerda, r.topo, r.direita, r.base
    except AttributeError:
        return repr(r)
    return f"({e},{t})-({d},{b}) {d - e}x{b - t}"


def _inferir_borda(total: Any, trabalho: Any) -> str:
    try:
        recuos = {
            "inferior": total.base - trabalho.base,
            "superior": trabalho.topo - total.topo,
            "esquerda": trabalho.esquerda - total.esquerda,
            "direita": total.direita - trabalho.direita,
        }
    except AttributeError:
        return "?"
    lado, px = max(recuos.items(), key=lambda kv: kv[1])
    return "nenhuma (oculta/ausente)" if px <= 0 else f"{lado} ({px}px)"


def _desc_monitor(m: Any) -> str:
    if m is None:
        return "monitor=None"
    handle = getattr(m, "handle", None)
    ident = getattr(m, "nome", None) or (f"0x{handle:X}" if isinstance(handle, int) else "?")
    escala = getattr(m, "escala", None)
    dpi = round(escala * 96) if isinstance(escala, (int, float)) else "?"
    total = getattr(m, "area_total", None)
    trabalho = getattr(m, "area_trabalho", None)
    return (
        f"monitor={ident}{' [principal]' if getattr(m, 'principal', False) else ''} "
        f"escala={escala} dpi={dpi} total={_desc_ret(total)} trabalho={_desc_ret(trabalho)} "
        f"borda_barra={_inferir_borda(total, trabalho)}"
    )


def _registrar_mudancas(
    alvo: Any,
    nome: str,
    descrever: Callable[[tuple, dict, Any], str],
    logger: logging.Logger,
    chave: Callable[[tuple, dict], Any] | None = None,
) -> bool:
    """Envolve ``alvo.nome`` (função de módulo ou método de classe) e loga quando a descrição muda."""
    original = vars(alvo).get(nome) if inspect.isclass(alvo) else getattr(alvo, nome, None)
    if not callable(original) or getattr(original, _MARCA, False):
        logger.debug("Não instrumentado (ausente ou já feito): %s.%s", getattr(alvo, "__name__", alvo), nome)
        return False

    ultimos: dict[Any, str] = {}

    @functools.wraps(original)
    def envolvida(*args: Any, **kwargs: Any) -> Any:
        resultado = original(*args, **kwargs)
        try:
            k = chave(args, kwargs) if chave else None
            texto = descrever(args, kwargs, resultado)
            if ultimos.get(k) != texto:
                ultimos[k] = texto
                logger.info("%s", texto)
        except Exception:
            logger.debug("Falha ao descrever %s", nome, exc_info=True)
        return resultado

    setattr(envolvida, _MARCA, True)
    setattr(alvo, nome, envolvida)
    return True


def instrumentar_barra_tarefas() -> None:
    logger = logging.getLogger("pet_desktop.dev.barra")
    try:
        from pet_desktop import barra_tarefas as bt
    except Exception:
        logger.exception("Não foi possível importar barra_tarefas para instrumentação.")
        return

    def desc_monitores(_a: tuple, _k: dict, r: Any) -> str:
        itens = list(r or [])
        return f"monitores ({len(itens)}): " + " | ".join(_desc_monitor(m) for m in itens)

    def desc_chao(a: tuple, k: dict, r: Any) -> str:
        monitor = _arg(a, k, 0, "monitor")
        altura = getattr(r, "altura", "?")
        return (
            f"chão: pés em y={getattr(r, 'topo', '?')} x=[{getattr(r, 'esquerda', '?')}, "
            f"{getattr(r, 'direita', '?')}) altura_barra={altura} ret={_desc_ret(r)} | {_desc_monitor(monitor)}"
        )

    def chave_monitor(a: tuple, k: dict) -> Any:
        return getattr(_arg(a, k, 0, "monitor"), "handle", None)

    _registrar_mudancas(bt, "listar_monitores", desc_monitores, logger)
    _registrar_mudancas(bt, "obter_chao", desc_chao, logger, chave=chave_monitor)
    _registrar_mudancas(bt, "tela_cheia_ativa", lambda _a, _k, r: f"tela cheia ativa: {r}", logger)

    vigia = getattr(bt, "VigiaChao", None)
    if inspect.isclass(vigia):
        _registrar_mudancas(
            vigia,
            "reconsultar",
            lambda _a, _k, r: f"vigia do chão: {repr(r)[:400]}",
            logger,
            chave=lambda a, _k: id(a[0]) if a else None,
        )


def instrumentar_comportamento() -> None:
    logger = logging.getLogger("pet_desktop.dev.estado")
    try:
        from pet_desktop import comportamento
    except Exception:
        logger.exception("Não foi possível importar comportamento para instrumentação.")
        return

    cls = getattr(comportamento, "Comportamento", None)
    if not inspect.isclass(cls):
        logger.warning("comportamento.Comportamento não encontrado; estados não serão registrados.")
        return

    em_curso: set[int] = set()

    def instantaneo(obj: Any) -> tuple[Any, Any]:
        try:
            return getattr(obj, "estado", None), getattr(obj, "direcao", None)
        except Exception:
            return None, None

    def envolver(nome: str, metodo: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(metodo)
        def envolvido(self: Any, *args: Any, **kwargs: Any) -> Any:
            chave = id(self)
            if chave in em_curso:  # chamada aninhada: só a externa registra
                return metodo(self, *args, **kwargs)
            antes = instantaneo(self) if nome != "__init__" else None
            em_curso.add(chave)
            try:
                return metodo(self, *args, **kwargs)
            finally:
                em_curso.discard(chave)
                depois = instantaneo(self)
                if antes is None:
                    logger.info("estado inicial: %s/%s", _nome(depois[0]), _nome(depois[1]))
                elif depois != antes:
                    logger.info(
                        "estado: %s/%s -> %s/%s (via %s)",
                        _nome(antes[0]), _nome(antes[1]), _nome(depois[0]), _nome(depois[1]), nome,
                    )

        setattr(envolvido, _MARCA, True)
        return envolvido

    envolvidos = []
    for nome, attr in list(vars(cls).items()):
        if (nome.startswith("_") and nome != "__init__") or not inspect.isfunction(attr):
            continue
        if getattr(attr, _MARCA, False):
            continue
        setattr(cls, nome, envolver(nome, attr))
        envolvidos.append(nome)
    logger.debug("Comportamento instrumentado: %s", ", ".join(envolvidos) or "(nada)")


# --------------------------------------------------------------------- sessão


class SessaoDev:
    def __init__(self, arquivo_log: Path | None, mutex: Any, atalho: AtalhoGlobal | None) -> None:
        self.arquivo_log = arquivo_log
        self._mutex = mutex
        self._atalho = atalho

    def encerrar(self) -> None:
        global _sessao
        if self._atalho is not None:
            self._atalho.parar()
            self._atalho = None
        _liberar_mutex(self._mutex)
        self._mutex = None
        _sessao = None
        log.info("Modo dev encerrado.")


def ativar() -> SessaoDev:
    """Liga o modo dev. Idempotente. Levanta ``JaEmExecucaoError`` se já houver instância dev."""
    global dev_mode, _sessao
    if _sessao is not None:
        return _sessao

    arquivo_log = configurar_log()
    dev_mode = True
    os.environ["PET_DESKTOP_DEV"] = "1"

    try:
        import PySide6

        versao_qt = PySide6.__version__
    except ImportError:
        versao_qt = "não instalado"
    log.info(
        "Modo dev ligado | Python %s | PySide6 %s | PID %d | log: %s",
        sys.version.split()[0], versao_qt, os.getpid(), arquivo_log or "(só console)",
    )

    mutex: Any
    try:
        mutex = adquirir_instancia_unica()
    except JaEmExecucaoError:
        raise
    except OSError as erro:
        mutex = None
        log.warning("Não foi possível garantir instância única: %s", erro)

    _instalar_handler_qt()
    instrumentar_comportamento()
    instrumentar_barra_tarefas()

    atalho: AtalhoGlobal | None = AtalhoGlobal(MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_Q, _pedir_encerramento)
    if sys.platform != "win32":
        log.info("Atalho global Ctrl+Alt+Q só existe no Windows; para encerrar use 'Sair' no menu do pet.")
        atalho = None
    elif atalho.iniciar():
        log.info("Atalho global Ctrl+Alt+Q registrado (encerra o app).")
    else:
        log.warning(
            "Ctrl+Alt+Q indisponível (erro Win32 %s; outro programa pode estar usando). "
            "Use 'Sair' na bandeja.",
            atalho.erro,
        )
        atalho.parar()
        atalho = None

    _sessao = SessaoDev(arquivo_log, mutex, atalho)
    return _sessao
