"""A "mão" da pessoa enquanto segura um brinquedo para jogar ao pet.

É uma janelinha quase invisível que acompanha o cursor. Ela existe para pegar o
clique: sem ela, apertar o botão para arremessar clicaria no que estivesse
embaixo (área de trabalho, outra janela). O desenho do brinquedo continua na
``JanelaBrinquedo``; esta janela só recebe o mouse.

Uso pela ``Aplicacao``: ``acompanhar(x, y)`` a cada quadro enquanto o brinquedo
está na mão; sinais ``apertou``/``soltou`` (botão esquerdo) e ``cancelou``
(botão direito). Coordenadas em pixels físicos de tela.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from pet_desktop import macos

__all__ = ["JanelaMao"]

_WM_MOUSEACTIVATE = 0x0021
_MA_NOACTIVATE = 3
_TAMANHO = 56  # px: área que pega o clique em volta do cursor


class JanelaMao(QWidget):
    apertou = Signal()
    soltou = Signal()
    cancelou = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(_TAMANHO, _TAMANHO)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._apertado = False

    @property
    def apertado(self) -> bool:
        return self._apertado

    def acompanhar(self, x: int, y: int) -> None:
        """Centraliza a janela no cursor e garante que ela está visível e por cima."""
        destino_x, destino_y = int(x) - _TAMANHO // 2, int(y) - _TAMANHO // 2
        if self.x() != destino_x or self.y() != destino_y:
            self.move(destino_x, destino_y)
        if not self.isVisible():
            self.show()
            # macOS: um nível acima do pet e do brinquedo, para a mão sempre ganhar o clique.
            macos.configurar_janela(self, atravessavel=False, nivel=macos.NIVEL_STATUS + 1)
        # no macOS, o raise_ do Qt ativaria o app inteiro
        if not macos.trazer_para_frente(self, nivel=macos.NIVEL_STATUS + 1):
            self.raise_()  # o pet e o brinquedo também ficam no topo; a mão tem que ganhar

    def esconder(self) -> None:
        self._apertado = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if self.isVisible():
            self.hide()

    # -- eventos -----------------------------------------------------------------

    def paintEvent(self, _evento: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        # Alfa 1/255: invisível, mas o Windows (e o macOS) só entregam clique a pixel com alfa > 0.
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 1))
        p.drawEllipse(self.rect())
        p.end()

    def mousePressEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if evento.button() == Qt.MouseButton.LeftButton:
            self._apertado = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.apertou.emit()
        elif evento.button() == Qt.MouseButton.RightButton:
            self.cancelou.emit()
        evento.accept()

    def mouseReleaseEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        if evento.button() == Qt.MouseButton.LeftButton and self._apertado:
            self._apertado = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.soltou.emit()
        evento.accept()

    def mouseDoubleClickEvent(self, evento: QMouseEvent) -> None:  # noqa: N802
        # Clique duplo rápido conta como apertar de novo (senão o 2º clique se perde).
        self.mousePressEvent(evento)

    def nativeEvent(self, eventType, message):  # noqa: N802, ANN001, ANN201 - assinatura Qt
        # Clicar não deve roubar o foco da janela em que a pessoa está trabalhando.
        if sys.platform == "win32" and bytes(eventType) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            from ctypes import wintypes

            try:
                msg = wintypes.MSG.from_address(int(message))
            except (ValueError, TypeError):
                return super().nativeEvent(eventType, message)
            if msg.message == _WM_MOUSEACTIVATE:
                return True, _MA_NOACTIVATE
        return super().nativeEvent(eventType, message)

