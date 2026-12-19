"""Balões do pet: fala curta, aviso com botões (lembretes e guardião) e contador do foco.

As janelas ficam por cima de tudo e não roubam o foco do programa em uso. Elas não
são afetadas por "Ignorar cliques": os botões do balão sempre funcionam.
Coordenadas em pixels físicos de tela.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from pet_desktop import macos
from pet_desktop.plataforma import FONTE_INTERFACE

__all__ = ["JanelaAviso", "JanelaContador", "JanelaFala"]

_WM_MOUSEACTIVATE = 0x0021
_MA_NOACTIVATE = 3

_FUNDO = QColor(255, 252, 247)
_BORDA = QColor(58, 50, 66)
_DESTAQUE = "#e2572b"
_BICO = 9  # altura do biquinho, na escala 1
_PALAVRA_LONGA = 16


def _quebravel(texto: str) -> str:
    """Deixa uma palavra enorme (um link, por exemplo) quebrar de linha em vez de ser cortada."""
    return re.sub(
        rf"\S{{{_PALAVRA_LONGA + 1},}}", lambda m: "\u200b".join(re.findall(rf".{{1,{_PALAVRA_LONGA}}}", m[0])), texto
    )


def _medir(medida: QFontMetrics, texto: str, largura_max: int) -> QSize:
    """Espaço que o texto ocupa, quebrando linha ao chegar em ``largura_max``."""
    opcoes = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
    ret = medida.boundingRect(QRect(0, 0, largura_max, 100_000), opcoes, texto)
    folga = medida.height() // 4  # emojis e acentos passam um pouco da medida
    return QSize(min(ret.width() + folga, largura_max + folga), ret.height())


class _JanelaFlutuante(QWidget):
    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # macOS: janelas Qt.Tool somem quando o app perde o foco, a menos deste atributo.
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.sobre_tela_cheia = False  # só no macOS; ver macos.configurar_janela
        self._bico_x = -1  # onde o biquinho aponta; -1 = meio

    def show(self) -> None:
        super().show()
        if macos.NO_MAC:
            passa = bool(self.windowFlags() & Qt.WindowType.WindowTransparentForInput)
            macos.configurar_janela(self, atravessavel=passa, sobre_tela_cheia=self.sobre_tela_cheia)
            macos.trazer_para_frente(self)

    def raise_(self) -> None:
        # No macOS, o raise_ do Qt ativa o app inteiro e tira o teclado de quem está digitando.
        if macos.NO_MAC:
            macos.trazer_para_frente(self)
        else:
            super().raise_()

    def _pintar_balao(self, p: QPainter, e: float) -> None:
        """Corpo arredondado com o biquinho apontando para o pet."""
        bico = round(_BICO * e)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(_BORDA, 1.5 * e))
        p.setBrush(_FUNDO)
        corpo = QRectF(self.rect()).adjusted(e, e, -e, -bico)
        raio = min(11 * e, corpo.height() / 2)
        p.drawRoundedRect(corpo, raio, raio)
        meia = bico * 0.8
        limite = min(raio + meia, self.width() / 2.0)
        cx = self.width() / 2.0 if self._bico_x < 0 else float(self._bico_x)
        cx, base = max(limite, min(cx, self.width() - limite)), corpo.bottom()
        # sem a linha que separaria o biquinho do balão
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(QRectF(cx - meia, base - 2 * e, meia * 2, 3 * e))
        esq, ponta, dir_ = QPointF(cx - meia, base), QPointF(cx, base + bico - e), QPointF(cx + meia, base)
        p.drawPolygon([esq, ponta, dir_])
        p.setPen(QPen(_BORDA, 1.5 * e))
        p.drawLine(esq, ponta)
        p.drawLine(ponta, dir_)

    def acompanhar(self, pet: QRect, area: QRect) -> None:
        """Fica centralizada acima do pet, sem sair da área da tela."""
        x = pet.center().x() - self.width() // 2
        y = pet.top() - self.height() - 4
        x = max(area.left() + 4, min(x, area.right() - self.width() - 4))
        y = max(area.top() + 4, min(y, area.bottom() - self.height() - 4))
        if (self.x(), self.y()) != (x, y):
            self.move(x, y)
        if pet.center().x() - x != self._bico_x:  # no canto da tela, o biquinho continua no pet
            self._bico_x = pet.center().x() - x
            self.update()

    def nativeEvent(self, eventType, message):  # noqa: N802, ANN001, ANN201 - assinatura Qt
        # Clicar no balão não tira o foco da janela em que a pessoa está.
        if sys.platform == "win32" and bytes(eventType) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            from ctypes import wintypes

            try:
                msg = wintypes.MSG.from_address(int(message))
            except (ValueError, TypeError):
                return super().nativeEvent(eventType, message)
            if msg.message == _WM_MOUSEACTIVATE:
                return True, _MA_NOACTIVATE
        return super().nativeEvent(eventType, message)


class JanelaAviso(_JanelaFlutuante):
    """Balão com um texto e botões. Emite ``respondeu(id do botão)``."""

    respondeu = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._texto = QLabel(self)
        self._texto.setTextFormat(Qt.TextFormat.PlainText)
        self._texto.setWordWrap(True)
        self._texto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._botoes = QHBoxLayout()
        self._caixa = QVBoxLayout(self)
        self._caixa.addWidget(self._texto)
        self._caixa.addLayout(self._botoes)
        self._escala = 1.0

    def mostrar(self, texto: str, botoes: Sequence[tuple[str, str]], escala: float = 1.0) -> None:
        """``botoes``: (id, rótulo); o primeiro fica em destaque."""
        e = self._escala = max(1.0, float(escala))
        fonte = QFont(FONTE_INTERFACE)
        fonte.setPixelSize(round(14 * e))
        fonte.setWeight(QFont.Weight.DemiBold)
        self._texto.setFont(fonte)
        self._texto.setStyleSheet("color: #3a3242;")
        while self._botoes.count():
            item = self._botoes.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        for i, (id_, rotulo) in enumerate(botoes):
            botao = QPushButton(rotulo, self)
            botao.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            botao.setCursor(Qt.CursorShape.PointingHandCursor)
            fundo, cor, passou = (_DESTAQUE, "white", "#c94a21") if i == 0 else ("#ece5dc", "#3a3242", "#ddd3c6")
            botao.setStyleSheet(
                f"QPushButton {{ background: {fundo}; color: {cor}; border: none;"
                f" border-radius: {round(6 * e)}px; padding: {round(5 * e)}px {round(12 * e)}px;"
                f" font: 600 {round(12 * e)}px '{FONTE_INTERFACE}'; }}"
                f"QPushButton:hover {{ background: {passou}; }}"
            )
            botao.clicked.connect(lambda _c=False, b=id_: self.respondeu.emit(b))
            self._botoes.addWidget(botao)
        m = round(12 * e)
        self._caixa.setContentsMargins(m, m, m, m + round(_BICO * e))  # embaixo fica o biquinho
        self._caixa.setSpacing(round(9 * e))
        self._botoes.setSpacing(round(6 * e))
        self._ajustar(texto)
        self.show()
        self.raise_()

    def atualizar_texto(self, texto: str) -> None:
        if _quebravel(texto) != self._texto.text():
            self._ajustar(texto)

    def _ajustar(self, texto: str) -> None:
        texto = _quebravel(texto)
        self._texto.setText(texto)
        e = self._escala
        tamanho = _medir(self._texto.fontMetrics(), texto, round(320 * e))
        largura = max(round(180 * e), tamanho.width())
        altura = max(tamanho.height(), self._texto.heightForWidth(largura))
        self._texto.setFixedSize(largura, altura)
        self._caixa.activate()
        self.setFixedSize(self._caixa.sizeHint())
        self.update()

    def paintEvent(self, _evento: QPaintEvent) -> None:  # noqa: N802 - nome do Qt
        p = QPainter(self)
        self._pintar_balao(p, self._escala)
        p.end()


class JanelaFala(_JanelaFlutuante):
    """Fala curta do pet ("miau! ♥"). Cresce com o texto; os cliques passam através dela."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, True)
        self._texto = ""
        self._escala = 1.0

    @property
    def texto(self) -> str:
        return self._texto

    def mostrar(self, texto: str, escala: float = 1.0) -> None:
        e = self._escala = max(1.0, float(escala))
        self._texto = _quebravel(texto)
        fonte = QFont(FONTE_INTERFACE)
        fonte.setPixelSize(round(14 * e))
        fonte.setWeight(QFont.Weight.DemiBold)
        self.setFont(fonte)
        tamanho = _medir(self.fontMetrics(), self._texto, round(240 * e))
        self.setFixedSize(
            max(tamanho.width(), round(16 * e)) + round(22 * e), tamanho.height() + round(10 * e) + round(_BICO * e)
        )
        self.update()

    def paintEvent(self, _evento: QPaintEvent) -> None:  # noqa: N802 - nome do Qt
        e = self._escala
        p = QPainter(self)
        self._pintar_balao(p, e)
        p.setPen(QColor("#3a3242"))
        area = self.rect().adjusted(0, 0, 0, -round(_BICO * e))
        margem = round(11 * e) - 1
        p.drawText(
            area.adjusted(margem, 0, -margem, 0),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            self._texto,
        )
        p.end()


class JanelaContador(_JanelaFlutuante):
    """Pílula com o tempo que falta ("🎯 24:59"). Os cliques passam através dela."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, True)
        self._texto = ""
        self._cor = QColor(_DESTAQUE)

    def mostrar(self, texto: str, *, descanso: bool, escala: float = 1.0) -> None:
        cor = QColor("#2e8b57") if descanso else QColor(_DESTAQUE)
        fonte = QFont(FONTE_INTERFACE)
        fonte.setPixelSize(round(12 * max(1.0, escala)))
        fonte.setWeight(QFont.Weight.Bold)
        if texto != self._texto or cor != self._cor or fonte != self.font():
            self._texto, self._cor = texto, cor
            self.setFont(fonte)
            medida = self.fontMetrics()
            self.setFixedSize(medida.horizontalAdvance(texto) + medida.height(), round(medida.height() * 1.35))
            self.update()
        if not self.isVisible():
            self.show()

    def paintEvent(self, _evento: QPaintEvent) -> None:  # noqa: N802 - nome do Qt
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._cor)
        p.drawRoundedRect(self.rect(), self.height() / 2, self.height() / 2)
        p.setPen(QColor("white"))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._texto)
        p.end()
