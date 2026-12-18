"""Janela transparente que desenha o brinquedo da brincadeira (bola, ossinho, novelo...).

Fica por cima de tudo, não pega foco e deixa os cliques passarem: é só desenho.
A posição vem de ``brincadeira.Brinquedo``, em pixels físicos de tela (o app roda
com QT_ENABLE_HIGHDPI_SCALING=0, então coordenadas do Qt = pixels físicos).
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import macos
from .brincadeira import Brinquedo, Tipo

__all__ = ["JanelaBrinquedo"]

_FOLGA = 6  # px em volta do desenho


class JanelaBrinquedo(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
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
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._b: Brinquedo | None = None
        self._origem = QPointF(0, 0)

    def mostrar(self, brinquedo: Brinquedo | None) -> None:
        """Desenha o brinquedo onde ele está agora (ou esconde, se não houver)."""
        if brinquedo is None or not brinquedo.visivel:
            self.esconder()
            return
        self._b = brinquedo
        x0, y0, x1, y1 = self._limites(brinquedo)
        x0, y0 = math.floor(x0) - _FOLGA, math.floor(y0) - _FOLGA
        x1, y1 = math.ceil(x1) + _FOLGA, math.ceil(y1) + _FOLGA
        self._origem = QPointF(x0, y0)
        largura, altura = max(1, x1 - x0), max(1, y1 - y0)
        if self.width() != largura or self.height() != altura:
            self.setFixedSize(largura, altura)
        if self.x() != x0 or self.y() != y0:
            self.move(x0, y0)
        if not self.isVisible():
            self.show()
            macos.configurar_janela(self, atravessavel=True)
        self.update()

    def esconder(self) -> None:
        self._b = None
        if self.isVisible():
            self.hide()

    # -- desenho -----------------------------------------------------------------

    @staticmethod
    def _limites(b: Brinquedo) -> tuple[float, float, float, float]:
        r = b.raio * (1.6 if b.tipo in (Tipo.OSSO, Tipo.PEIXINHO) else 1.25)
        if b.tipo is Tipo.LASER:
            r = b.raio * 3.0
        x0, y0, x1, y1 = b.x - r, b.y - r, b.x + r, b.y + r
        pontos: list[tuple[float, float]] = []
        if b.tipo is Tipo.CORDINHA and b.ancora is not None:
            pontos.append(b.ancora)
        if b.tipo is Tipo.NOVELO:
            pontos.extend(b.rastro[-6:])
        for px, py in pontos:
            x0, y0, x1, y1 = min(x0, px), min(y0, py), max(x1, px), max(y1, py)
        return x0, y0, x1, y1

    def paintEvent(self, _evento) -> None:  # noqa: N802 (nome do Qt)
        b = self._b
        if b is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setOpacity(max(0.0, min(1.0, b.opacidade)))
        p.translate(-self._origem.x(), -self._origem.y())
        desenhar = {
            Tipo.BOLA: self._bola,
            Tipo.OSSO: self._osso,
            Tipo.NOVELO: self._novelo,
            Tipo.CORDINHA: self._cordinha,
            Tipo.LASER: self._laser,
            Tipo.PETISCO: self._petisco,
            Tipo.PEIXINHO: self._peixinho,
        }.get(b.tipo)
        if desenhar is not None:
            desenhar(p, b)
        p.end()

    @staticmethod
    def _contorno(r: float) -> QPen:
        pen = QPen(QColor(40, 26, 30))
        pen.setWidthF(max(1.0, r * 0.16))
        return pen

    def _bola(self, p: QPainter, b: Brinquedo) -> None:
        r = b.raio
        p.save()
        p.translate(b.x, b.y)
        p.rotate(math.degrees(b.angulo))
        grad = QRadialGradient(QPointF(-r * 0.35, -r * 0.35), r * 1.4)
        grad.setColorAt(0.0, QColor(255, 130, 120))
        grad.setColorAt(1.0, QColor(214, 40, 52))
        p.setPen(self._contorno(r))
        p.setBrush(QBrush(grad))
        p.drawEllipse(QPointF(0, 0), r, r)
        # faixa branca, que mostra a bola girando
        faixa = QPen(QColor(255, 244, 236))
        faixa.setWidthF(r * 0.32)
        p.setPen(faixa)
        p.drawArc(QRectF(-r * 0.78, -r * 0.78, r * 1.56, r * 1.56), 20 * 16, 140 * 16)
        p.restore()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 200))
        p.drawEllipse(QPointF(b.x - r * 0.38, b.y - r * 0.42), r * 0.18, r * 0.14)

    def _osso(self, p: QPainter, b: Brinquedo) -> None:
        r = b.raio
        p.save()
        p.translate(b.x, b.y)
        p.rotate(math.degrees(b.angulo))
        caminho = QPainterPath()
        caminho.addRoundedRect(QRectF(-r * 1.05, -r * 0.28, r * 2.1, r * 0.56), r * 0.2, r * 0.2)
        for sx in (-1, 1):
            for sy in (-1, 1):
                caminho.addEllipse(QPointF(sx * r * 1.1, sy * r * 0.3), r * 0.38, r * 0.38)
        caminho = caminho.simplified()
        p.setPen(self._contorno(r))
        p.setBrush(QColor(250, 240, 214))
        p.drawPath(caminho)
        p.setPen(QPen(QColor(222, 204, 168), max(1.0, r * 0.12)))
        p.drawLine(QPointF(-r * 0.7, r * 0.1), QPointF(r * 0.7, r * 0.1))
        p.restore()

    def _novelo(self, p: QPainter, b: Brinquedo) -> None:
        r = b.raio
        # fio solto arrastando atrás do novelo
        if len(b.rastro) >= 3:
            fio = QPainterPath(QPointF(*b.rastro[-6 if len(b.rastro) >= 6 else 0]))
            for ponto in b.rastro[-5:]:
                fio.lineTo(QPointF(ponto[0], ponto[1] + r * 0.6))
            fio.lineTo(QPointF(b.x, b.y))
            p.setPen(QPen(QColor(236, 120, 170), max(1.0, r * 0.14)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(fio)
        p.save()
        p.translate(b.x, b.y)
        p.rotate(math.degrees(b.angulo))
        p.setPen(self._contorno(r))
        p.setBrush(QColor(242, 128, 178))
        p.drawEllipse(QPointF(0, 0), r, r)
        linha = QPen(QColor(255, 196, 222))
        linha.setWidthF(max(1.0, r * 0.13))
        p.setPen(linha)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(3):
            ang = i * 60
            p.save()
            p.rotate(ang)
            p.drawEllipse(QPointF(0, 0), r * 0.82, r * 0.38)
            p.restore()
        p.restore()

    def _cordinha(self, p: QPainter, b: Brinquedo) -> None:
        r = b.raio
        if b.ancora is not None:
            ax, ay = b.ancora
            meio = QPointF((ax + b.x) / 2 + (b.x - ax) * 0.15, (ay + b.y) / 2 + r * 1.5)
            fio = QPainterPath(QPointF(ax, ay))
            fio.quadTo(meio, QPointF(b.x, b.y - r))
            p.setPen(QPen(QColor(120, 84, 60), max(1.0, r * 0.18)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(fio)
        # pompom com uma peninha
        p.setPen(self._contorno(r))
        p.setBrush(QColor(255, 206, 64))
        p.drawEllipse(QPointF(b.x, b.y), r, r)
        pena = QPainterPath(QPointF(b.x, b.y + r * 0.6))
        pena.cubicTo(QPointF(b.x - r * 1.2, b.y + r * 1.6), QPointF(b.x - r * 0.4, b.y + r * 2.6),
                     QPointF(b.x + r * 0.3, b.y + r * 2.4))
        pena.cubicTo(QPointF(b.x + r * 0.8, b.y + r * 1.8), QPointF(b.x + r * 0.5, b.y + r * 1.0),
                     QPointF(b.x, b.y + r * 0.6))
        p.setBrush(QColor(110, 190, 240))
        p.drawPath(pena)

    def _laser(self, p: QPainter, b: Brinquedo) -> None:
        r = b.raio
        brilho = QRadialGradient(QPointF(b.x, b.y), r * 3.0)
        brilho.setColorAt(0.0, QColor(255, 40, 40, 200))
        brilho.setColorAt(0.35, QColor(255, 30, 30, 110))
        brilho.setColorAt(1.0, QColor(255, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(brilho))
        p.drawEllipse(QPointF(b.x, b.y), r * 3.0, r * 3.0)
        p.setBrush(QColor(255, 236, 236))
        p.drawEllipse(QPointF(b.x, b.y), r * 0.6, r * 0.6)

    def _petisco(self, p: QPainter, b: Brinquedo) -> None:
        # biscoitinho em forma de osso, cor de bolacha
        r = b.raio
        caminho = QPainterPath()
        caminho.addRoundedRect(QRectF(b.x - r, b.y - r * 0.35, r * 2, r * 0.7), r * 0.2, r * 0.2)
        for sx in (-1, 1):
            for sy in (-1, 1):
                caminho.addEllipse(QPointF(b.x + sx * r, b.y + sy * r * 0.35), r * 0.4, r * 0.4)
        p.setPen(self._contorno(r))
        p.setBrush(QColor(200, 132, 70))
        p.drawPath(caminho.simplified())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(150, 92, 44))
        for dx in (-0.4, 0.1, 0.5):
            p.drawEllipse(QPointF(b.x + dx * r, b.y), r * 0.09, r * 0.09)

    def _peixinho(self, p: QPainter, b: Brinquedo) -> None:
        r = b.raio
        corpo = QPainterPath(QPointF(b.x + r * 1.1, b.y))
        corpo.quadTo(QPointF(b.x + r * 0.2, b.y - r * 0.9), QPointF(b.x - r * 0.7, b.y))
        corpo.quadTo(QPointF(b.x + r * 0.2, b.y + r * 0.9), QPointF(b.x + r * 1.1, b.y))
        cauda = QPainterPath(QPointF(b.x - r * 0.6, b.y))
        cauda.lineTo(QPointF(b.x - r * 1.3, b.y - r * 0.55))
        cauda.lineTo(QPointF(b.x - r * 1.3, b.y + r * 0.55))
        cauda.closeSubpath()
        p.setPen(self._contorno(r))
        p.setBrush(QColor(120, 176, 220))
        p.drawPath(cauda)
        p.drawPath(corpo)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(30, 30, 40))
        p.drawEllipse(QPointF(b.x + r * 0.6, b.y - r * 0.12), r * 0.12, r * 0.12)
