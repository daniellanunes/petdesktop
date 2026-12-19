"""Janela transparente, sempre no topo, sem foco e sem ícone na barra de tarefas.

Responsável apenas por exibir o quadro atual do pet na posição fornecida,
manter a janela acima das demais sem roubar foco, traduzir gestos do mouse
(clique simples, duplo clique, arrasto e clique direito) em sinais Qt e,
somente em ``dev_mode``, desenhar a camada visual de depuração sem capturar
cliques.

Não toma decisões de comportamento, física ou geometria de monitores
(ver docs/ARQUITETURA.md §4.5 e §7).
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from dataclasses import dataclass
from functools import cache

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QFont,
    QHideEvent,
    QImage,
    QMouseEvent,
    QMoveEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QScreen,
)
from PySide6.QtWidgets import QApplication, QWidget

from pet_desktop import macos
from pet_desktop.janela_aviso import JanelaFala
from pet_desktop.plataforma import FONTE_MONO

__all__ = ["InfoDepuracao", "JanelaPet"]

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constantes Win32 e interação
# ---------------------------------------------------------------------------

_GWL_EXSTYLE = -20
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW = 0x00040000
_WS_EX_NOACTIVATE = 0x08000000

_SW_SHOWNOACTIVATE = 4

_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020

_WM_MOUSEACTIVATE = 0x0021
_WM_NCHITTEST = 0x0084
_WM_DPICHANGED = 0x02E0

_MA_NOACTIVATE = 3
_HTTRANSPARENT = -1
_HTCLIENT = 1

# Limiar mínimo de alfa (0..255) para um pixel do sprite capturar o mouse.
_LIMIAR_ALFA_CLIQUE = 16
# Deslocamento mínimo (px físicos) para diferenciar arrasto de clique simples.
_LIMIAR_ARRASTO_MIN = 5
_LIMIAR_ARRASTO_MAX = 12
# Atraso máximo (ms) para distinguir clique simples de duplo clique.
_ATRASO_CLIQUE_SIMPLES_MAX_MS = 260
# Limite de entradas no cache de retângulos clicáveis por chave de QPixmap.
_MAX_CACHE_AREA_CLICAVEL = 128

if sys.platform == "win32":
    from ctypes import wintypes

    _HWND_TOPMOST = ctypes.c_void_p(-1)
    _LONG_PTR = ctypes.c_ssize_t


def _em_modo_dev() -> bool:
    """Consulta ``dev.dev_mode`` sem forçar o import de ``pet_desktop.dev`` fora de dev."""
    mod = sys.modules.get("pet_desktop.dev")
    if mod is not None:
        return bool(getattr(mod, "dev_mode", False))
    return os.environ.get("PET_DESKTOP_DEV") == "1"


def _extrair_retangulo_chao(chao: object | None) -> tuple[int, int, int, int] | None:
    """Converte ``Retangulo`` (ou tupla de 4 ints) em ``(esquerda, topo, direita, base)``."""
    if chao is None:
        return None
    if isinstance(chao, tuple) and len(chao) == 4:
        return (int(chao[0]), int(chao[1]), int(chao[2]), int(chao[3]))
    try:
        return (
            int(getattr(chao, "esquerda")),
            int(getattr(chao, "topo")),
            int(getattr(chao, "direita")),
            int(getattr(chao, "base")),
        )
    except (AttributeError, TypeError, ValueError):
        return None


def _calcular_area_clicavel(imagem: QImage) -> QRect:
    """Calcula o menor QRect envolvendo todos os pixels opacos clicáveis do quadro."""
    largura = imagem.width()
    altura = imagem.height()
    if largura <= 0 or altura <= 0:
        return QRect()

    rgba = imagem.convertToFormat(QImage.Format.Format_RGBA8888)
    stride = rgba.bytesPerLine()
    try:
        buf = memoryview(rgba.constBits())
    except TypeError:
        buf = None

    min_x, min_y = largura, altura
    max_x, max_y = -1, -1

    if buf is not None and len(buf) >= stride * altura:
        for y in range(altura):
            inicio = y * stride
            alfas = buf[inicio + 3 : inicio + largura * 4 : 4]
            if not any(alfas):
                continue
            for x, alfa in enumerate(alfas):
                if alfa >= _LIMIAR_ALFA_CLIQUE:
                    if y < min_y:
                        min_y = y
                    if y > max_y:
                        max_y = y
                    if x < min_x:
                        min_x = x
                    if x > max_x:
                        max_x = x
    else:
        for y in range(altura):
            for x in range(largura):
                if rgba.pixelColor(x, y).alpha() >= _LIMIAR_ALFA_CLIQUE:
                    if y < min_y:
                        min_y = y
                    if y > max_y:
                        max_y = y
                    if x < min_x:
                        min_x = x
                    if x > max_x:
                        max_x = x

    if max_x < min_x or max_y < min_y:
        return QRect()
    return QRect(min_x, min_y, max_x - min_x + 1, max_y - min_y + 1)


@dataclass(frozen=True)
class InfoDepuracao:
    """Instantâneo exibido pela camada de depuração no modo dev."""

    estado: str = "?"
    quadro: int = 0
    total_quadros: int = 0
    chao: tuple[int, int, int, int] | None = None
    margem_pe: int = 0

    @property
    def texto_curto(self) -> str:
        """Texto compacto com estado atual e quadro da animação."""
        if self.total_quadros > 0:
            indice = min(max(0, self.quadro), self.total_quadros - 1) + 1
            return f"{self.estado} {indice}/{self.total_quadros}"
        return f"{self.estado} #{max(0, self.quadro)}"


class _ApiJanela:
    """Wrapper mínimo das chamadas Win32 usadas pela janela do pet."""

    def __init__(self, user32: ctypes.WinDLL) -> None:
        self.user32 = user32
        self._get_long_ptr = (
            user32.GetWindowLongPtrW
            if hasattr(user32, "GetWindowLongPtrW")
            else user32.GetWindowLongW
        )
        self._set_long_ptr = (
            user32.SetWindowLongPtrW
            if hasattr(user32, "SetWindowLongPtrW")
            else user32.SetWindowLongW
        )

    def obter_exstyle(self, hwnd: int) -> int:
        return int(self._get_long_ptr(hwnd, _GWL_EXSTYLE))

    def definir_exstyle(self, hwnd: int, estilo: int) -> None:
        self._set_long_ptr(hwnd, _GWL_EXSTYLE, estilo)

    def mostrar_sem_ativar(self, hwnd: int) -> None:
        self.user32.ShowWindow(hwnd, _SW_SHOWNOACTIVATE)

    def definir_posicao(
        self,
        hwnd: int,
        insert_after: ctypes.c_void_p | int,
        x: int,
        y: int,
        largura: int,
        altura: int,
        flags: int,
    ) -> None:
        self.user32.SetWindowPos(hwnd, insert_after, x, y, largura, altura, flags)

    def retangulo_janela(self, hwnd: int) -> tuple[int, int, int, int] | None:
        rect = wintypes.RECT()
        if not self.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


@cache
def _api_janela() -> _ApiJanela | None:
    """Carrega user32 isolado e declara argtypes/restype uma única vez."""
    if sys.platform != "win32":
        return None

    user32 = ctypes.WinDLL("user32", use_last_error=True)

    get_long = (
        user32.GetWindowLongPtrW
        if hasattr(user32, "GetWindowLongPtrW")
        else user32.GetWindowLongW
    )
    set_long = (
        user32.SetWindowLongPtrW
        if hasattr(user32, "SetWindowLongPtrW")
        else user32.SetWindowLongW
    )

    get_long.argtypes = [wintypes.HWND, ctypes.c_int]
    get_long.restype = _LONG_PTR

    set_long.argtypes = [wintypes.HWND, ctypes.c_int, _LONG_PTR]
    set_long.restype = _LONG_PTR

    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL

    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL

    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL

    return _ApiJanela(user32)


class _FaixaChaoJanela(QWidget):
    """Linha vermelha atravessável que marca o chão (topo da barra de tarefas) em dev."""

    _ALTURA_FAIXA = 2

    def __init__(self) -> None:
        super().__init__(None)
        self._estilos_aplicados = False
        self._chao: tuple[int, int, int, int] | None = None
        self._configurar_janela()

    def atualizar_chao(self, chao: tuple[int, int, int, int]) -> None:
        if chao == self._chao:
            return
        self._chao = chao
        esquerda, topo, direita, base = chao
        largura = max(1, direita - esquerda)
        # Se o chão coincide com a borda inferior do monitor (barra oculta/lateral),
        # desloca a faixa 2 px para cima para que a linha continue visível na tela.
        y = topo - self._ALTURA_FAIXA if topo >= base else topo - 1
        self.setFixedSize(largura, self._ALTURA_FAIXA)
        self.move(esquerda, y)
        self.update()

    def exibir(self) -> None:
        if self._chao is None:
            return
        api = _api_janela()
        if not self._estilos_aplicados:
            self.winId()
            self._aplicar_estilos_win32()
            self.show()
            self._aplicar_estilos_win32()
            self._estilos_aplicados = True
            if api is not None:
                api.mostrar_sem_ativar(int(self.winId()))
        elif api is not None:
            self.show()
            self._aplicar_estilos_win32()
            api.mostrar_sem_ativar(int(self.winId()))
        else:
            self.show()
            self._aplicar_estilos_win32()
        self.manter_no_topo()

    def manter_no_topo(self) -> None:
        if not self.isVisible():
            return
        api = _api_janela()
        if api is None:
            macos.trazer_para_frente(self)
            return
        api.definir_posicao(
            int(self.winId()),
            _HWND_TOPMOST,
            0,
            0,
            0,
            0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE,
        )

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(0, 0, self.width(), 1, QColor(235, 45, 45, 130))
        if self.height() > 1:
            painter.fillRect(0, 1, self.width(), self.height() - 1, QColor(235, 45, 45, 235))
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        event.ignore()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        event.ignore()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        event.ignore()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        event.ignore()

    def nativeEvent(self, eventType, message):  # noqa: N802, ANN001, ANN201
        if sys.platform != "win32":
            return super().nativeEvent(eventType, message)
        if bytes(eventType) not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            return super().nativeEvent(eventType, message)
        try:
            msg = wintypes.MSG.from_address(int(message))
        except (ValueError, TypeError):
            return super().nativeEvent(eventType, message)
        if msg.message == _WM_MOUSEACTIVATE:
            return True, _MA_NOACTIVATE
        if msg.message == _WM_NCHITTEST:
            return True, _HTTRANSPARENT
        return super().nativeEvent(eventType, message)

    def _configurar_janela(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        # macOS: janelas Qt.Tool somem quando o app perde o foco, a menos deste atributo.
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def _aplicar_estilos_win32(self) -> None:
        api = _api_janela()
        if api is None:
            if macos.NO_MAC:
                macos.configurar_janela(self, atravessavel=True)
            return
        hwnd = int(self.winId())
        exstyle = api.obter_exstyle(hwnd)
        exstyle |= _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW | _WS_EX_TRANSPARENT
        exstyle &= ~_WS_EX_APPWINDOW
        api.definir_exstyle(hwnd, exstyle)
        api.definir_posicao(
            hwnd,
            0,
            0,
            0,
            0,
            0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE | _SWP_FRAMECHANGED,
        )


class JanelaPet(QWidget):
    """Janela frameless e transparente que exibe o pet e emite eventos de interação."""

    escala_mudou = Signal(float)
    clique_simples = Signal()
    duplo_clique = Signal()
    arrasto_iniciado = Signal(int, int)
    arrasto_movido = Signal(int, int)
    arrasto_finalizado = Signal()
    menu_contexto_solicitado = Signal(int, int)

    def __init__(
        self,
        atravessavel: bool = True,
        *,
        dev_mode: bool | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._atravessavel = bool(atravessavel)
        self._estilos_aplicados = False

        self._dev_mode = _em_modo_dev() if dev_mode is None else bool(dev_mode)
        self._depuracao_visivel = self._dev_mode
        self._info_depuracao = InfoDepuracao()
        self._faixa_chao: _FaixaChaoJanela | None = None
        self._cache_area_clicavel: dict[int, QRect] = {}

        self._quadro: QPixmap | None = None
        self._ultima_chave_quadro: int = -1
        self._ultima_pos: tuple[int, int] | None = None
        self._imagem_hit_test: QImage | None = None

        # Estado de interação por mouse
        self._pressionado = False
        self._arrastando = False
        self._ignorar_proximo_release = False
        self._pos_pressao_global = QPoint()
        self._deslocamento_arrasto = QPoint()

        self._timer_clique = QTimer(self)
        self._timer_clique.setSingleShot(True)
        self._timer_clique.timeout.connect(self._emitir_clique_simples)

        # Reação visual temporária (ex.: "miau!", "♥", "zzz")
        self._fala: JanelaFala | None = None
        self._sobre_tela_cheia = False
        self._timer_reacao = QTimer(self)
        self._timer_reacao.setSingleShot(True)
        self._timer_reacao.timeout.connect(self._limpar_reacao)

        self._configurar_janela()

    # -- Propriedades e API pública ------------------------------------------

    @property
    def atravessavel(self) -> bool:
        """Indica se todos os cliques atravessam a janela (WS_EX_TRANSPARENT)."""
        return self._atravessavel

    @property
    def dev_mode(self) -> bool:
        """Indica se a janela foi aberta em modo de desenvolvimento."""
        return self._dev_mode

    @property
    def depuracao_visivel(self) -> bool:
        """Indica se a camada de depuração está visível (sempre False fora de dev)."""
        return self._dev_mode and self._depuracao_visivel

    @property
    def info_depuracao(self) -> InfoDepuracao:
        """Últimos metadados de depuração fornecidos à janela."""
        return self._info_depuracao

    def definir_depuracao_visivel(self, visivel: bool) -> None:
        """Mostra ou oculta a camada de depuração. Sem efeito fora de ``dev_mode``."""
        if not self._dev_mode:
            self._depuracao_visivel = False
            self._ocultar_faixa_chao()
            return
        novo = bool(visivel)
        if novo == self._depuracao_visivel:
            return
        self._depuracao_visivel = novo
        if novo:
            if self.isVisible():
                self._sincronizar_faixa_chao()
        else:
            self._ocultar_faixa_chao()
        self.update()

    def atualizar_depuracao(
        self,
        *,
        estado: str,
        quadro: int,
        total_quadros: int = 0,
        chao: object | None = None,
        margem_pe: int | None = None,
    ) -> None:
        """Atualiza os dados da camada de depuração. No-op fora de ``dev_mode``."""
        if not self._dev_mode:
            return
        ret_chao = _extrair_retangulo_chao(chao) if chao is not None else self._info_depuracao.chao
        margem = self._info_depuracao.margem_pe if margem_pe is None else max(0, int(margem_pe))
        novo = InfoDepuracao(
            estado=str(estado),
            quadro=max(0, int(quadro)),
            total_quadros=max(0, int(total_quadros)),
            chao=ret_chao,
            margem_pe=margem,
        )
        chao_mudou = novo.chao != self._info_depuracao.chao
        info_mudou = novo != self._info_depuracao
        self._info_depuracao = novo

        if chao_mudou and self._depuracao_visivel and self.isVisible():
            self._sincronizar_faixa_chao()
        if info_mudou and self._depuracao_visivel:
            self.update()

    def area_clicavel_atual(self) -> QRect:
        """Retorna o QRect em coordenadas locais da área clicável do quadro atual."""
        if self._quadro is None or self._quadro.isNull():
            return QRect()
        chave = self._ultima_chave_quadro
        em_cache = self._cache_area_clicavel.get(chave)
        if em_cache is not None:
            return QRect(em_cache)
        if self._imagem_hit_test is None:
            self._imagem_hit_test = self._quadro.toImage()
        ret = _calcular_area_clicavel(self._imagem_hit_test)
        if len(self._cache_area_clicavel) >= _MAX_CACHE_AREA_CLICAVEL:
            self._cache_area_clicavel.clear()
        self._cache_area_clicavel[chave] = ret
        return QRect(ret)

    def cursor_sobre_pet(self, sx: int, sy: int) -> bool:
        """True se o ponto de tela (sx, sy) estiver sobre a área desenhada do pet.

        Usa o retângulo envolvente do quadro (e não o pixel exato) para que a troca
        de quadros da animação não faça o "mouse em cima" piscar.
        """
        if not self.isVisible():
            return False
        area = self.area_clicavel_atual()
        if area.isEmpty():
            return False
        return area.contains(sx - self.x(), sy - self.y())

    def definir_tamanho(self, largura: int, altura: int) -> None:
        """Define o tamanho fixo da janela em pixels físicos."""
        largura = max(1, int(largura))
        altura = max(1, int(altura))
        if self.width() != largura or self.height() != altura:
            self._cache_area_clicavel.clear()
            self.setFixedSize(largura, altura)

    def apresentar(self, x: int, y: int, quadro: QPixmap) -> None:
        """Atualiza posição e quadro, evitando chamadas desnecessárias de move/update."""
        pos = (int(x), int(y))
        y_mudou = self._ultima_pos is None or pos[1] != self._ultima_pos[1]
        if pos != self._ultima_pos:
            self.move(pos[0], pos[1])
            self._ultima_pos = pos

        chave = int(quadro.cacheKey()) if not quadro.isNull() else -1
        precisa_repintar = False
        if chave != self._ultima_chave_quadro:
            self._quadro = quadro
            self._ultima_chave_quadro = chave
            self._imagem_hit_test = None
            precisa_repintar = True
        elif y_mudou and self.depuracao_visivel:
            precisa_repintar = True

        if precisa_repintar:
            self.update()

    def exibir(self) -> None:
        """Exibe a janela sem ativar nem roubar o foco da janela atual."""
        if self.depuracao_visivel:
            self._sincronizar_faixa_chao()
        api = _api_janela()
        if not self._estilos_aplicados:
            self.winId()
            self._aplicar_estilos_win32()
            self.show()
            self._aplicar_estilos_win32()
            self._estilos_aplicados = True
            if api is not None:
                api.mostrar_sem_ativar(self._hwnd())
        elif api is not None:
            self.show()
            self._aplicar_estilos_win32()
            api.mostrar_sem_ativar(self._hwnd())
        else:
            self.show()
            self._aplicar_estilos_win32()
        self.manter_no_topo()

    def ocultar(self) -> None:
        """Oculta a janela e cancela qualquer arrasto em andamento."""
        self._cancelar_interacao_em_curso()
        self._ocultar_faixa_chao()
        self.hide()

    def manter_no_topo(self) -> None:
        """Reafirma HWND_TOPMOST sem ativar a janela."""
        if not self.isVisible():
            return
        if self._faixa_chao is not None and self._faixa_chao.isVisible():
            self._faixa_chao.manter_no_topo()
        api = _api_janela()
        if api is None:
            macos.trazer_para_frente(self)
            return
        api.definir_posicao(
            self._hwnd(),
            _HWND_TOPMOST,
            0,
            0,
            0,
            0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE,
        )

    def definir_atravessavel(self, valor: bool) -> None:
        """Liga ou desliga o modo atravessável (WS_EX_TRANSPARENT)."""
        novo = bool(valor)
        if novo == self._atravessavel:
            return
        self._atravessavel = novo
        if novo:
            self._cancelar_interacao_em_curso()
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        if self._estilos_aplicados:
            self._aplicar_estilos_win32()
        if self.depuracao_visivel:
            self.update()

    def mostrar_reacao(self, texto: str, duracao_ms: int = 1200) -> None:
        """Mostra uma reação visual curta (ex.: 'miau!', '♥') sobre o pet."""
        texto = texto.strip()
        if not texto or not self.isVisible():
            self._limpar_reacao()
            return
        if self._fala is None:
            self._fala = JanelaFala()
        self._fala.mostrar(texto, self._tela().logicalDotsPerInch() / 96.0)
        self._posicionar_fala()
        self._fala.show()
        self._fala.raise_()
        # uma frase maior fica mais tempo, para dar para ler
        self._timer_reacao.start(max(150, int(duracao_ms), 60 * len(texto) + 600 if len(texto) > 12 else 0))

    def definir_sobre_tela_cheia(self, valor: bool) -> None:
        """macOS: deixa o pet aparecer (ou não) na mesa de um app em tela cheia."""
        if macos.NO_MAC and valor != self._sobre_tela_cheia:
            self._sobre_tela_cheia = valor
            self._aplicar_estilos_win32()
            self.manter_no_topo()

    @property
    def falando(self) -> bool:
        return self._fala is not None and self._fala.isVisible()

    def calar(self) -> None:
        """Esconde a fala (há um aviso maior no mesmo lugar)."""
        self._limpar_reacao()

    def _tela(self) -> QScreen:
        return QApplication.screenAt(self.geometry().center()) or self.screen()

    def _posicionar_fala(self) -> None:
        if self._fala is not None:
            self._fala.acompanhar(self.geometry(), self._tela().geometry())

    # -- Eventos Qt e Win32 --------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._ocultar_faixa_chao(fechar=True)
        self._limpar_reacao()
        if self._fala is not None:
            self._fala.close()
            self._fala.deleteLater()
            self._fala = None
        super().closeEvent(event)

    def moveEvent(self, event: QMoveEvent) -> None:  # noqa: N802
        super().moveEvent(event)
        if self.falando:
            self._posicionar_fala()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        self._limpar_reacao()
        super().hideEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - nome definido pelo Qt
        painter = QPainter(self)
        # Nearest neighbor para manter o pixel art nítido.
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        if self._quadro is not None and not self._quadro.isNull():
            painter.drawPixmap(0, 0, self._quadro)

        if self._dev_mode and self._depuracao_visivel:
            self._desenhar_depuracao(painter)

        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._atravessavel:
            event.ignore()
            return

        if event.button() == Qt.MouseButton.RightButton:
            pos_global = event.globalPosition().toPoint()
            self.menu_contexto_solicitado.emit(pos_global.x(), pos_global.y())
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            pos_global = event.globalPosition().toPoint()
            self._pressionado = True
            self._arrastando = False
            self._pos_pressao_global = pos_global
            self._deslocamento_arrasto = pos_global - self.pos()
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._atravessavel or not self._pressionado:
            super().mouseMoveEvent(event)
            return

        if not (event.buttons() & Qt.MouseButton.LeftButton):
            self._cancelar_interacao_em_curso()
            return

        pos_global = event.globalPosition().toPoint()
        if not self._arrastando:
            distancia = (pos_global - self._pos_pressao_global).manhattanLength()
            if distancia < self._limiar_arrasto():
                event.accept()
                return
            self._timer_clique.stop()
            self._ignorar_proximo_release = False
            self._arrastando = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            destino = pos_global - self._deslocamento_arrasto
            self.arrasto_iniciado.emit(destino.x(), destino.y())
            self.arrasto_movido.emit(destino.x(), destino.y())
            event.accept()
            return

        destino = pos_global - self._deslocamento_arrasto
        self.arrasto_movido.emit(destino.x(), destino.y())
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._atravessavel or event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return

        if self._ignorar_proximo_release:
            self._ignorar_proximo_release = False
            self._pressionado = False
            self._arrastando = False
            event.accept()
            return

        if not self._pressionado:
            event.accept()
            return

        self._pressionado = False
        if self._arrastando:
            self._arrastando = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.arrasto_finalizado.emit()
        else:
            atraso = min(QApplication.doubleClickInterval(), _ATRASO_CLIQUE_SIMPLES_MAX_MS)
            self._timer_clique.start(max(120, atraso))

        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._atravessavel or event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event)
            return

        self._timer_clique.stop()
        if self._arrastando:
            self._arrastando = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.arrasto_finalizado.emit()
        self._pressionado = False
        self._ignorar_proximo_release = True
        self.duplo_clique.emit()
        event.accept()

    def nativeEvent(self, eventType, message):  # noqa: N802, ANN001, ANN201 - assinatura Qt
        if sys.platform != "win32":
            return super().nativeEvent(eventType, message)

        if bytes(eventType) not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            return super().nativeEvent(eventType, message)

        try:
            msg = wintypes.MSG.from_address(int(message))
        except (ValueError, TypeError):
            return super().nativeEvent(eventType, message)

        if msg.message == _WM_MOUSEACTIVATE:
            return True, _MA_NOACTIVATE

        if msg.message == _WM_DPICHANGED:
            dpi_x = msg.wParam & 0xFFFF
            if dpi_x > 0:
                self.escala_mudou.emit(dpi_x / 96.0)
            # Impede o Windows de redimensionar automaticamente a arte pixelada.
            return True, 0

        if msg.message == _WM_NCHITTEST:
            if self._atravessavel:
                return True, _HTTRANSPARENT
            if self._arrastando or self._pressionado:
                return True, _HTCLIENT

            sx = ctypes.c_short(msg.lParam & 0xFFFF).value
            sy = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
            if self._ponto_tela_opaco(sx, sy):
                return True, _HTCLIENT
            return True, _HTTRANSPARENT

        return super().nativeEvent(eventType, message)

    # -- Auxiliares internos -------------------------------------------------

    def _configurar_janela(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        # macOS: janelas Qt.Tool somem quando o app perde o foco, a menos deste atributo.
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(
            Qt.CursorShape.ArrowCursor
            if self._atravessavel
            else Qt.CursorShape.PointingHandCursor
        )

    def _hwnd(self) -> int:
        return int(self.winId())

    def _aplicar_estilos_win32(self) -> None:
        """Estilos nativos: WS_EX_* no Windows; nível/Spaces/ignoresMouseEvents no macOS."""
        api = _api_janela()
        if api is None:
            if macos.NO_MAC:
                macos.configurar_janela(
                    self, atravessavel=self._atravessavel, sobre_tela_cheia=self._sobre_tela_cheia
                )
            return
        hwnd = self._hwnd()
        exstyle = api.obter_exstyle(hwnd)
        exstyle |= _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW
        exstyle &= ~_WS_EX_APPWINDOW
        if self._atravessavel:
            exstyle |= _WS_EX_TRANSPARENT
        else:
            exstyle &= ~_WS_EX_TRANSPARENT

        api.definir_exstyle(hwnd, exstyle)
        api.definir_posicao(
            hwnd,
            0,
            0,
            0,
            0,
            0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE | _SWP_FRAMECHANGED,
        )

    def _sincronizar_faixa_chao(self) -> None:
        """Exibe e posiciona a linha vermelha do chão (somente em dev_mode)."""
        if not self.depuracao_visivel or self._info_depuracao.chao is None:
            self._ocultar_faixa_chao()
            return
        if self._faixa_chao is None:
            self._faixa_chao = _FaixaChaoJanela()
        self._faixa_chao.atualizar_chao(self._info_depuracao.chao)
        self._faixa_chao.exibir()

    def _ocultar_faixa_chao(self, *, fechar: bool = False) -> None:
        if self._faixa_chao is None:
            return
        self._faixa_chao.hide()
        if fechar:
            self._faixa_chao.close()
            self._faixa_chao = None

    def _limiar_arrasto(self) -> int:
        return max(_LIMIAR_ARRASTO_MIN, min(QApplication.startDragDistance(), _LIMIAR_ARRASTO_MAX))

    def _emitir_clique_simples(self) -> None:
        if not self._arrastando and not self._atravessavel:
            self.clique_simples.emit()

    def _limpar_reacao(self) -> None:
        self._timer_reacao.stop()
        if self._fala is not None:
            self._fala.hide()

    def _cancelar_interacao_em_curso(self) -> None:
        self._timer_clique.stop()
        estava_arrastando = self._arrastando
        self._pressionado = False
        self._arrastando = False
        self._ignorar_proximo_release = False
        if estava_arrastando:
            self.setCursor(
                Qt.CursorShape.ArrowCursor
                if self._atravessavel
                else Qt.CursorShape.PointingHandCursor
            )
            self.arrasto_finalizado.emit()

    def _ponto_tela_opaco(self, sx: int, sy: int) -> bool:
        api = _api_janela()
        ret = api.retangulo_janela(self._hwnd()) if api is not None else None
        if ret is not None:
            lx, ly = sx - ret[0], sy - ret[1]
        else:
            lx, ly = sx - self.x(), sy - self.y()

        if self._quadro is None or self._quadro.isNull():
            return False
        if lx < 0 or ly < 0 or lx >= self._quadro.width() or ly >= self._quadro.height():
            return False

        if self._imagem_hit_test is None:
            self._imagem_hit_test = self._quadro.toImage()
        return self._imagem_hit_test.pixelColor(lx, ly).alpha() >= _LIMIAR_ALFA_CLIQUE

    def _y_chao_local(self) -> int | None:
        """Posição Y do chão em coordenadas locais da janela, se interceptar a janela."""
        if self._info_depuracao.chao is not None:
            y_janela = self._ultima_pos[1] if self._ultima_pos is not None else self.y()
            y_local = self._info_depuracao.chao[1] - y_janela
        else:
            y_local = self.height() - self._info_depuracao.margem_pe

        if y_local == self.height():
            y_local = self.height() - 1
        if 0 <= y_local < self.height():
            return y_local
        return None

    def _desenhar_depuracao(self, painter: QPainter) -> None:
        """Desenha linha do chão, retângulo clicável e rótulo de estado/quadro."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        # 1. Retângulo da área clicável real do gato (bounding box dos pixels opacos).
        area_clicavel = self.area_clicavel_atual()
        if not area_clicavel.isEmpty():
            ret_desenho = QRect(
                area_clicavel.left(),
                area_clicavel.top(),
                max(1, area_clicavel.width() - 1),
                max(1, area_clicavel.height() - 1),
            )
            if self._atravessavel:
                caneta_area = QPen(QColor(255, 200, 40, 210), 1, Qt.PenStyle.DashLine)
                painter.setBrush(Qt.BrushStyle.NoBrush)
            else:
                caneta_area = QPen(QColor(0, 220, 255, 225), 1, Qt.PenStyle.SolidLine)
                painter.setBrush(QColor(0, 220, 255, 24))
            painter.setPen(caneta_area)
            painter.drawRect(ret_desenho)

        # 2. Linha vermelha no "chão" (borda superior da barra de tarefas).
        y_chao = self._y_chao_local()
        if y_chao is not None:
            painter.setPen(QPen(QColor(235, 45, 45, 240), 1))
            painter.drawLine(0, y_chao, self.width() - 1, y_chao)
            if y_chao > 0:
                painter.setPen(QPen(QColor(235, 45, 45, 110), 1))
                painter.drawLine(0, y_chao - 1, self.width() - 1, y_chao - 1)

        # 3. Texto pequeno com estado atual e quadro da animação.
        texto = self._info_depuracao.texto_curto
        if texto:
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            tamanho_px = max(9, min(12, round(self.height() * 0.105)))
            fonte = QFont(FONTE_MONO)
            fonte.setStyleHint(QFont.StyleHint.Monospace)
            fonte.setPixelSize(tamanho_px)
            painter.setFont(fonte)

            metricas = painter.fontMetrics()
            pad_x = 3
            pad_y = 1
            largura_max = max(12, self.width() - 4)
            texto_visivel = metricas.elidedText(
                texto,
                Qt.TextElideMode.ElideRight,
                max(8, largura_max - pad_x * 2),
            )
            largura_caixa = min(largura_max, metricas.horizontalAdvance(texto_visivel) + pad_x * 2)
            altura_caixa = min(self.height() - 4, metricas.height() + pad_y * 2)

            y_caixa = 2

            ret_texto = QRect(2, y_caixa, largura_caixa, altura_caixa)
            painter.setPen(QPen(QColor(255, 255, 255, 95), 1))
            painter.setBrush(QColor(15, 18, 24, 210))
            painter.drawRect(ret_texto)

            painter.setPen(QColor(245, 248, 255, 255))
            painter.drawText(
                ret_texto.adjusted(pad_x, 0, -pad_x, 0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                texto_visivel,
            )

        painter.restore()
