"""Janela transparente que desenha os efeitos visuais dos poderes na tela.

Segue o mesmo padrão seguro de ``janela_brinquedo.py``: sempre no topo, sem
foco e completamente atravessável por cliques. Coordenadas em pixels físicos.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QWidget

from pet_desktop import macos
from pet_desktop.poderes import EfeitoPoder, Particula, RaioSegmento

__all__ = ["JanelaPoder"]

_FOLGA = 14


class JanelaPoder(QWidget):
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
        self._efeito: EfeitoPoder | None = None
        self._origem = QPointF(0.0, 0.0)

    def mostrar(self, efeito: EfeitoPoder | None) -> None:
        """Atualiza a geometria e redesenha o efeito (ou esconde se acabou)."""
        if efeito is None or efeito.terminou:
            self.esconder()
            return
        limites = efeito.limites()
        if limites is None:
            self.esconder()
            return
        self._efeito = efeito
        x0, y0, x1, y1 = limites
        ix0, iy0 = math.floor(x0) - _FOLGA, math.floor(y0) - _FOLGA
        ix1, iy1 = math.ceil(x1) + _FOLGA, math.ceil(y1) + _FOLGA
        self._origem = QPointF(float(ix0), float(iy0))
        largura, altura = max(1, ix1 - ix0), max(1, iy1 - iy0)
        if self.width() != largura or self.height() != altura:
            self.setFixedSize(largura, altura)
        if self.x() != ix0 or self.y() != iy0:
            self.move(ix0, iy0)
        if not self.isVisible():
            self.show()
            macos.configurar_janela(self, atravessavel=True)  # acima do Dock, em todas as mesas
        self.update()

    def esconder(self) -> None:
        self._efeito = None
        if self.isVisible():
            self.hide()

    def paintEvent(self, _evento) -> None:  # noqa: N802 - assinatura Qt
        efeito = self._efeito
        if efeito is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.translate(-self._origem.x(), -self._origem.y())
        for raio in efeito.raios:
            self._desenhar_raio(p, raio)
        for particula in efeito.particulas:
            self._desenhar_particula(p, particula)
        p.end()

    @staticmethod
    def _desenhar_raio(p: QPainter, raio: RaioSegmento) -> None:
        if len(raio.pontos) < 2:
            return
        caminho = QPainterPath(QPointF(*raio.pontos[0]))
        for px, py in raio.pontos[1:]:
            caminho.lineTo(QPointF(px, py))

        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        # Brilho externo suave
        cor_ext = QColor(raio.cor_externa)
        cor_ext.setAlphaF(max(0.0, min(1.0, raio.opacidade * 0.45)))
        pen_brilho = QPen(cor_ext, raio.largura * 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen_brilho)
        p.drawPath(caminho)

        # Corpo colorido
        cor_meio = QColor(raio.cor_externa)
        cor_meio.setAlphaF(max(0.0, min(1.0, raio.opacidade * 0.92)))
        pen_meio = QPen(cor_meio, raio.largura, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen_meio)
        p.drawPath(caminho)

        # Núcleo claro
        cor_int = QColor(raio.cor_interna)
        cor_int.setAlphaF(max(0.0, min(1.0, raio.opacidade)))
        pen_int = QPen(cor_int, max(1.5, raio.largura * 0.42), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen_int)
        p.drawPath(caminho)
        p.restore()

    @staticmethod
    def _desenhar_particula(p: QPainter, pt: Particula) -> None:
        alpha = max(0.0, min(1.0, pt.opacidade))
        if alpha <= 0.01 or pt.raio <= 0.2:
            return
        cor = QColor(pt.cor)
        r = pt.raio
        p.save()
        p.setOpacity(alpha)
        p.translate(pt.x, pt.y)
        if pt.angulo:
            p.rotate(math.degrees(pt.angulo))

        if pt.forma == "anel":
            pen = QPen(cor, max(2.0, r * 0.16))
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0.0, 0.0), r, r * 0.72)

        elif pt.forma == "bolha":
            cor_preench = QColor(cor)
            cor_preench.setAlpha(155)
            p.setBrush(cor_preench)
            p.setPen(QPen(cor.darker(125), max(1.0, r * 0.14)))
            p.drawEllipse(QPointF(0.0, 0.0), r, r)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 210))
            p.drawEllipse(QPointF(-r * 0.32, -r * 0.32), r * 0.26, r * 0.2)

        elif pt.forma == "folha":
            caminho = QPainterPath()
            caminho.moveTo(-r * 1.25, 0.0)
            caminho.quadTo(0.0, -r * 0.9, r * 1.25, 0.0)
            caminho.quadTo(0.0, r * 0.9, -r * 1.25, 0.0)
            p.setPen(QPen(cor.darker(145), max(1.0, r * 0.14)))
            p.setBrush(cor)
            p.drawPath(caminho)
            p.drawLine(QPointF(-r * 0.9, 0.0), QPointF(r * 0.9, 0.0))

        elif pt.forma == "estrela":
            pts = []
            for i in range(8):
                ang = i * (math.pi / 4.0)
                dist = r * (1.25 if i % 2 == 0 else 0.42)
                pts.append(QPointF(math.cos(ang) * dist, math.sin(ang) * dist))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(cor)
            p.drawPolygon(QPolygonF(pts))

        elif pt.forma == "cristal":
            pts = [
                QPointF(0.0, -r * 1.3),
                QPointF(r * 0.7, 0.0),
                QPointF(0.0, r * 1.3),
                QPointF(-r * 0.7, 0.0),
            ]
            p.setPen(QPen(QColor(255, 255, 255, 220), max(1.0, r * 0.14)))
            p.setBrush(cor)
            p.drawPolygon(QPolygonF(pts))

        elif pt.forma == "rocha":
            pts = [
                QPointF(-r * 0.9, -r * 0.4),
                QPointF(-r * 0.2, -r),
                QPointF(r * 0.85, -r * 0.55),
                QPointF(r, r * 0.35),
                QPointF(r * 0.25, r * 0.95),
                QPointF(-r * 0.75, r * 0.65),
            ]
            p.setPen(QPen(cor.darker(155), max(1.2, r * 0.16)))
            p.setBrush(cor)
            p.drawPolygon(QPolygonF(pts))

        elif pt.forma == "linha":
            pen = QPen(cor, max(2.0, r * 0.35), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(-r * 1.4, 0.0), QPointF(r * 1.4, 0.0))

        else:
            grad = QRadialGradient(QPointF(0.0, 0.0), r)
            brilho = QColor(cor).lighter(145)
            brilho.setAlpha(245)
            borda = QColor(cor)
            borda.setAlpha(0)
            grad.setColorAt(0.0, brilho)
            grad.setColorAt(0.55, cor)
            grad.setColorAt(1.0, borda)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(grad))
            p.drawEllipse(QRectF(-r, -r, r * 2.0, r * 2.0))

        p.restore()
