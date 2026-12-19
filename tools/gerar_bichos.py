"""Gera coelhos, hamsters, porquinhos-da-índia, capivara, patos, aves, jabutis e raposas.

Cada espécie tem um desenho próprio, montado com formas sombreadas numa grade de 32x32,
e todas as animações do app. Usa só a biblioteca padrão.

Uso:
  python tools/gerar_bichos.py
  python tools/gerar_bichos.py --previa pasta   (folhas ampliadas, para conferir)
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gerar_capitu import png_rgba  # noqa: E402

Q = 32
CHAO = 29  # última linha com pé (margem_pe = 2)

Cor = tuple[int, int, int]
Ponto = tuple[float, float]


def _mistura(a: Cor, b: Cor, t: float) -> Cor:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b, strict=True))  # type: ignore[return-value]


def _clara(c: Cor) -> Cor:
    return _mistura(c, (255, 250, 235), 0.28)


def _escura(c: Cor) -> Cor:
    return _mistura(c, (40, 24, 52), 0.26)


class Figura:
    """Formas sombreadas (luz de cima), com separação entre as partes e contorno no fim."""

    def __init__(self, contorno: Cor) -> None:
        self.p: list[list[Cor | None]] = [[None] * Q for _ in range(Q)]
        self.contorno = contorno
        self.sem_contorno: set[tuple[int, int]] = set()
        self._ang, self._cx, self._cy, self._dx, self._dy = 0.0, 16.0, 18.0, 0.0, 0.0

    def girar(self, graus: float, cx: float, cy: float, dx: float = 0.0, dy: float = 0.0) -> None:
        self._ang, self._cx, self._cy, self._dx, self._dy = math.radians(graus), cx, cy, dx, dy

    def ponto(self, x: float, y: float) -> Ponto:
        c, s = math.cos(self._ang), math.sin(self._ang)
        x, y = x - self._cx, y - self._cy
        return self._cx + x * c - y * s + self._dx, self._cy + x * s + y * c + self._dy

    def _pintar(self, dentro: Callable[[int, int], float | None], cor: Cor, separa: bool, liso: bool) -> None:
        """``dentro`` devolve a altura relativa na forma (-1 topo, 1 base), ou None fora dela."""
        area = {(x, y): a for y in range(Q) for x in range(Q) if (a := dentro(x, y)) is not None}
        if separa:
            for x, y in area:
                for v in ((x - 1, y), (x + 1, y), (x, y + 1), (x, y - 1)):
                    if v not in area and 0 <= v[0] < Q and 0 <= v[1] < Q and self.p[v[1]][v[0]] is not None:
                        self.p[v[1]][v[0]] = _escura(_escura(cor))
        for (x, y), a in area.items():
            self.p[y][x] = cor if liso else _clara(cor) if a < -0.5 else _escura(cor) if a > 0.55 else cor

    def elipse(self, cx: float, cy: float, rx: float, ry: float, cor: Cor, ang: float = 0.0,
               *, separa: bool = False, liso: bool = False) -> None:
        cx, cy = self.ponto(cx, cy)
        a = math.radians(ang) + self._ang
        c, s = math.cos(a), math.sin(a)
        alto = math.hypot(rx * s, ry * c)

        def dentro(x: int, y: int) -> float | None:
            dx, dy = x - cx, y - cy
            u, v = (dx * c + dy * s) / rx, (-dx * s + dy * c) / ry
            return dy / alto if u * u + v * v <= 1.0 else None

        self._pintar(dentro, cor, separa, liso)

    def traco(self, pontos: list[Ponto], cor: Cor, largura: float = 2.0, fim: float | None = None,
              *, separa: bool = False, liso: bool = False) -> None:
        """Linha grossa que pode afinar até ``fim``."""
        pts = [self.ponto(*p) for p in pontos]
        fim = largura if fim is None else fim
        total = sum(math.dist(a, b) for a, b in zip(pts, pts[1:], strict=False)) or 1.0

        def dentro(x: int, y: int) -> float | None:
            andado, melhor = 0.0, None
            for (ax, ay), (bx, by) in zip(pts, pts[1:], strict=False):
                comp = math.dist((ax, ay), (bx, by)) or 1e-6
                t = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / comp**2))
                raio = (largura + (fim - largura) * (andado + t * comp) / total) / 2
                d = math.dist((x, y), (ax + (bx - ax) * t, ay + (by - ay) * t))
                if d <= raio and (melhor is None or d < melhor[0]):
                    melhor = (d, (y - (ay + (by - ay) * t)) / max(raio, 0.5))
                andado += comp
            return None if melhor is None else melhor[1]

        self._pintar(dentro, cor, separa, liso or largura < 2.6)

    def poligono(self, pontos: list[Ponto], cor: Cor, *, separa: bool = False, liso: bool = True) -> None:
        pts = [self.ponto(*p) for p in pontos]
        topo, base = min(p[1] for p in pts), max(p[1] for p in pts)

        def dentro(x: int, y: int) -> float | None:
            px, py, par = x + 0.01, y + 0.01, False
            for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1], strict=True):
                if (ay > py) != (by > py) and px < (bx - ax) * (py - ay) / (by - ay) + ax:
                    par = not par
            return 2 * (y - topo) / max(base - topo, 1) - 1 if par else None

        self._pintar(dentro, cor, separa, liso)

    def pixel(self, x: float, y: float, cor: Cor, dx: int = 0, dy: int = 0) -> None:
        """Um pixel; ``dx``/``dy`` são deslocamentos na grade, sem girar (olhos, nariz)."""
        px, py = self.ponto(x, y)
        xi, yi = round(px) + dx, round(py) + dy
        if 0 <= xi < Q and 0 <= yi < Q:
            self.p[yi][xi] = cor

    def solto(self, x: int, y: int, cor: Cor) -> None:
        """Pixel fora do corpo (coração, zzz): não recebe contorno."""
        if 0 <= x < Q and 0 <= y < Q:
            self.p[y][x] = cor
            self.sem_contorno.add((x, y))

    def contornar(self, ultima_linha: int = CHAO + 1) -> None:
        novos = [
            (x, y) for y in range(Q) for x in range(Q) if self.p[y][x] is None and any(
                0 <= vx < Q and 0 <= vy < Q and self.p[vy][vx] is not None
                for vx, vy in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            )
        ]
        for x, y in novos:
            if y <= ultima_linha:
                self.p[y][x] = self.contorno


# --------------------------------------------------------------------------
# Poses
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Pose:
    acao: str  # em_pe | sentado | deitado | ar | colo | convite
    sobe: float = 0.0  # quanto o corpo sai do chão
    passos: tuple[float, float, float, float] = (0, 0, 0, 0)  # pés: frente cá, frente lá, trás cá, trás lá
    olhos: str = "aberto"  # aberto | fechado | feliz | susto
    boca: bool = False
    giro: float = 0.0
    q: int = 0  # quadro, para os detalhes que mexem (rabo, orelha, asa)
    asa: float = 0.0  # 0 fechada, 1 aberta para cima
    coracao: bool = False
    zzz: bool = False
    cabeca: Ponto = (0.0, 0.0)


_ANDAR = ((2.0, -2.0, -2.0, 2.0), (0.0, 0.0, 0.0, 0.0), (-2.0, 2.0, 2.0, -2.0), (0.0, 0.0, 0.0, 0.0))
_CORRER = ((3.5, 3.0, -3.5, -3.0), (0.5, 0.0, 0.5, 1.0), (-2.5, -2.0, 2.5, 2.0), (1.0, 1.5, -1.5, -1.0))


def animacoes(pula: bool) -> list[tuple[str, list[Pose], float, bool]]:
    """``pula``: anda aos pulinhos (coelho)."""
    alto = (0.0, 2.0, 3.0, 1.0) if pula else (0.0, 0.6, 0.0, 0.6)
    corre = (3.0, 1.0, 0.0, 2.0)
    sentado = [Pose("sentado", q=0), Pose("sentado", q=1, cabeca=(0, 0.6))]
    return [
        ("parado", [Pose("em_pe", q=0), Pose("em_pe", q=1, cabeca=(0, 0.6))], 2, True),
        ("andando", [Pose("em_pe", sobe=alto[i], passos=(_CORRER if pula else _ANDAR)[i], q=i) for i in range(4)],
         8, True),
        ("sentado", sentado, 1.2, True),
        ("dormindo", [Pose("deitado", olhos="fechado", q=0, zzz=True), Pose("deitado", olhos="fechado", q=1, zzz=True)],
         1.2, True),
        ("caindo", [Pose("ar", olhos="susto", boca=True, giro=-8, asa=1.0, passos=(2, 3, -2, -3))], 4, True),
        ("arrastado", [Pose("colo", giro=-52, asa=0.35, olhos="aberto")], 4, True),
        ("carinho", [replace(p, olhos="feliz", coracao=True) for p in sentado], 2.5, True),
        ("correndo", [Pose("em_pe", sobe=corre[i], passos=_CORRER[i], q=i, giro=(-5, 0, 5, 0)[i], asa=0.5 * (i % 2))
                      for i in range(4)], 12, True),
        ("brincando", [Pose("convite", q=i, boca=True, asa=0.6 * i) for i in range(2)], 5, True),
        ("pulando", [Pose("ar", giro=-22, q=0, asa=1.0, passos=(3, 2, -3, -2)),
                     Pose("ar", giro=-4, q=1, asa=0.4, passos=(3, 2, -3, -2))], 6, False),
        ("roendo", [Pose("sentado", q=i, cabeca=(0.5, 2.0 + i), olhos="feliz" if i else "aberto") for i in range(2)],
         4, True),
    ]


def _olho(f: Figura, x: float, y: float, estado: str, cor: Cor = (30, 22, 34), grande: bool = True) -> None:
    brilho = (255, 255, 255)
    if estado == "feliz":
        for dx, dy in ((-1, 0), (0, -1), (1, 0)):
            f.pixel(x, y, cor, dx, dy)
    elif estado == "fechado":
        for dx in (-1, 0, 1):
            f.pixel(x, y, cor, dx)
    else:
        altura = 3 if estado == "susto" else 2
        for dy in range(altura):
            for dx in range(2 if grande else 1):
                f.pixel(x, y, cor, dx, dy - 1)
        f.pixel(x, y, brilho, 0, -1)


def _enfeites(f: Figura, pose: Pose, x: int, y: int) -> None:
    if pose.coracao:
        cx, cy = min(x, 27), max(0, y - pose.q)
        for dx, dy, c in ((0, 0, 0), (2, 0, 0), (-1, 1, 0), (0, 1, 1), (1, 1, 0), (2, 1, 0), (3, 1, 0),
                          (0, 2, 0), (1, 2, 0), (2, 2, 0), (1, 3, 0)):
            f.solto(cx + dx, cy + dy, (255, 170, 190) if c else (242, 84, 120))
    if pose.zzz:
        zx, zy = min(x, 27), y - 2 * pose.q
        for dx, dy in ((0, 0), (1, 0), (2, 0), (3, 0), (2, 1), (1, 2), (0, 3), (1, 3), (2, 3), (3, 3)):
            f.solto(zx + dx, zy + dy, (206, 228, 255))


@dataclass(frozen=True)
class Quadrupede:
    corpo: tuple[float, float]  # raios do tronco
    perna: float  # quanto a perna aparece embaixo do tronco
    grossura: float
    cabeca: Ponto  # centro, em relação ao centro do corpo
    x: float = 13.0
    coxa: float = 0.0  # raio da coxa
    senta: float = 0.0  # graus que o tronco levanta ao sentar
    desce: float = 0.0  # folga para orelhas altas no pulo e no colo


def _rig(f: Figura, pose: Pose, r: Quadrupede, cor: Cor, pata: Cor,
         rabo: Callable[[Ponto], None], cabeca: Callable[[Ponto], None],
         tronco: Callable[[Ponto, float, float], None] | None = None, pescoco: float = 0.0) -> None:
    """Monta um bicho de quatro patas na pose pedida."""
    rx, ry = r.corpo
    cx, cy = r.x, CHAO + 0.4 - r.perna - ry - pose.sobe
    hx, hy = r.cabeca
    pes = True
    giro = pose.giro
    if pose.acao == "deitado":
        cy, pes, ry = CHAO + 0.4 - ry, False, ry + 0.35 * pose.q
        hy, hx = max(hy, 0.0) + ry * 0.42, hx + 0.5
    elif pose.acao == "sentado":
        giro = -r.senta
        cy += r.perna * 0.55 if r.senta == 0 else 0.3
    elif pose.acao == "ar":
        cy -= 5.0 - r.desce
    elif pose.acao == "convite":
        giro, cy = 14 if r.perna > 2 else 6, cy - (1.2 if pose.q else 0)
        hy -= 1.0
    elif pose.acao == "colo":
        cx, cy = 15.0, 17.0 + r.desce
    f.girar(giro, cx, cy)
    frente, tras = cx + rx * 0.52, cx - rx * 0.52
    quadril = cy + ry * 0.45

    def perna(x: float, desvio: float, escura: bool) -> None:
        c = _escura(cor) if escura else cor
        x0, y0 = f.ponto(x, quadril)
        ang, f._ang = f._ang, 0.0  # os pés ficam no chão, sem girar com o corpo
        guardado = (f._cx, f._cy, f._dx, f._dy)
        f._dx = f._dy = 0.0
        if pose.acao in ("ar", "colo"):
            pe = (x0 + desvio * 1.1 + (1.0 if pose.acao == "colo" else 0.0), y0 + r.perna + ry * 0.55 + 0.6)
        else:
            levanta = 1.2 if abs(desvio) < 0.1 and pose.q % 2 and any(pose.passos) else 0.0
            pe = (x0 + desvio, CHAO - 0.4 - levanta - pose.sobe * 0.75)
        f.traco([(x0, y0), pe], c, r.grossura)
        f.traco([pe, (pe[0] + 1.2, pe[1])], _escura(pata) if escura else pata, min(r.grossura, 2.0))
        f._ang = ang
        f._cx, f._cy, f._dx, f._dy = guardado

    fc, fl, tc, tl = pose.passos
    sentado_alto = pose.acao == "sentado" and r.senta > 0
    rabo((cx - rx, cy))
    if pes:
        perna(frente + 1.4, fl, True)
        if not sentado_alto:
            perna(tras + 1.4, tl, True)
    cabeca_em = (cx + hx + pose.cabeca[0], cy + hy + pose.cabeca[1])
    if pescoco:
        f.traco([(cx + rx * 0.45, cy - ry * 0.1), (cabeca_em[0] - 0.8, cabeca_em[1] + 1)], cor, pescoco)
    if tronco:
        tronco((cx, cy), rx, ry)
    else:
        f.elipse(cx, cy, rx, ry, cor)
    if pes:
        perna(frente, fc, False)
    if r.coxa and pose.acao != "ar":
        f.elipse(cx - rx * 0.45, cy + ry - r.coxa * (0.75 if pose.acao != "deitado" else 0.95), r.coxa * 1.1, r.coxa,
                 cor, separa=True)
    if pes and not sentado_alto:
        perna(tras, tc, False)
    if sentado_alto:
        f.girar(0, cx, cy)
        f.traco([(cx - 1.5, CHAO - 0.6), (cx + 1.5, CHAO - 0.6)], pata, 2.2)
        f.girar(giro, cx, cy)
    if pose.acao == "deitado":
        f.traco([(cx + rx * 0.5, CHAO - 0.6), (cx + rx * 0.5 + 4, CHAO - 0.6)], pata, 2.2, separa=True)
    f.girar(giro * 0.35, *f.ponto(*cabeca_em))  # a cabeça acompanha só um pouco o corpo
    destino = (f._cx, f._cy)
    cabeca(destino)
    f.girar(0, 0, 0)
    _enfeites(f, pose, round(destino[0]) + 4, max(0, round(destino[1]) - 12))


# --------------------------------------------------------------------------
# Espécies (olhando para a direita)
# --------------------------------------------------------------------------

Cores = dict[str, Cor]


def coelho(f: Figura, pose: Pose, c: Cores, lop: bool = False) -> None:
    pelo = c["pelo"]

    def rabo(p: Ponto) -> None:
        f.elipse(p[0] - 0.8, p[1] + 1.2, 2.3, 2.3, c["barriga"])

    def cabeca(p: Ponto) -> None:
        x, y = p
        atras = pose.acao == "deitado" or (pose.acao == "em_pe" and pose.sobe >= 2)
        mexe = 0.8 if pose.q % 2 else 0.0
        if lop:
            f.traco([(x - 2.2, y - 3), (x - 3.6, y + 0.5), (x - 3.2, y + 3.6)], _escura(pelo), 2.6, 3.2)
        elif atras:
            f.traco([(x - 1, y - 3), (x - 6, y - 5), (x - 9.5, y - 4.2)], _escura(pelo), 2.4, 2.0)
        else:
            f.traco([(x - 1.8, y - 3), (x - 2.8, y - 8), (x - 3.4 - mexe, y - 11)], _escura(pelo), 2.6, 2.0)
        f.elipse(x, y, 4.6, 4.2, pelo, separa=True)
        f.elipse(x + 2.6, y + 1.5, 2.6, 2.1, c["barriga"])
        if lop:
            f.traco([(x - 0.8, y - 3.2), (x - 1.8, y + 0.8), (x - 1.2, y + 4.4)], pelo, 3.0, 3.6, separa=True)
        elif atras:
            f.traco([(x, y - 3), (x - 5, y - 3.8), (x - 8.5, y - 2.4)], pelo, 3.2, 2.2, separa=True)
            f.traco([(x - 2, y - 3.4), (x - 6.5, y - 3.2)], c["rosa"], 1.0)
        else:
            f.traco([(x + 0.6, y - 3), (x + 1.0, y - 8), (x + 1.4 + mexe, y - 11.3)], pelo, 3.4, 2.2)
            f.traco([(x + 0.8, y - 5), (x + 1.2, y - 9.6)], c["rosa"], 1.1)
        _olho(f, x + 1.4, y - 0.2, pose.olhos, c["olho"])
        f.pixel(x + 4.6, y + 0.6, c["rosa"])
        f.pixel(x + 4.6, y + 0.6, c["rosa"], -1)

    _rig(f, pose, Quadrupede((6.8, 5.6), 1.2, 2.4, (7.6, -4.6), x=12.0, coxa=3.9, senta=0,
                             desce=0 if lop else 3), pelo, c["barriga"],
         rabo, cabeca)


def coelho_lop(f: Figura, pose: Pose, c: Cores) -> None:
    coelho(f, pose, c, lop=True)


def hamster(f: Figura, pose: Pose, c: Cores) -> None:
    pelo = c["pelo"]

    def rabo(p: Ponto) -> None:
        f.traco([(p[0] + 0.5, p[1] + 2.4), (p[0] - 0.9, p[1] + 2.0)], c["rosa"], 1.4)

    def tronco(p: Ponto, rx: float, ry: float) -> None:
        f.elipse(*p, rx, ry, pelo)
        f.elipse(p[0] + 1.5, p[1] + ry * 0.62, rx * 0.72, ry * 0.42, c["barriga"], liso=True)
        if "listra" in c:
            f.traco([(p[0] - rx * 0.75, p[1] - ry * 0.62), (p[0], p[1] - ry * 0.95), (p[0] + rx * 0.6, p[1] - ry * 0.75)],
                    c["listra"], 1.3)

    def cabeca(p: Ponto) -> None:
        x, y = p
        f.elipse(x - 3.2, y - 4.2, 1.9, 1.9, _escura(pelo))
        f.elipse(x, y, 5.0, 4.6, pelo)
        f.elipse(x + 1.6, y + 2.0, 3.4, 2.5, c["barriga"])  # bochechas
        f.elipse(x - 0.2, y - 4.2, 2.0, 2.0, pelo, separa=True)
        f.elipse(x - 0.1, y - 4.0, 1.0, 1.0, c["rosa"], liso=True)
        _olho(f, x + 1.6, y - 0.2, pose.olhos)
        f.pixel(x + 4.8, y + 0.8, c["rosa"])
        f.pixel(x + 2.8, y + 2.4, _mistura(c["rosa"], c["barriga"], 0.4))
        if pose.acao == "sentado" and pose.cabeca[0]:  # roendo uma sementinha
            f.elipse(x + 4.2, y + 4.2, 1.4, 1.2, (214, 170, 96), liso=True)

    _rig(f, pose, Quadrupede((6.6, 5.8), 0.6, 2.0, (5.4, -2.6), x=13.0), pelo, c["rosa"], rabo, cabeca, tronco)


def porquinho(f: Figura, pose: Pose, c: Cores) -> None:
    pelo = c["pelo"]

    def tronco(p: Ponto, rx: float, ry: float) -> None:
        x, y = p
        f.elipse(x, y, rx, ry, pelo)
        base = [row[:] for row in f.p]
        f.elipse(x + 1.0, y, 3.0, ry + 1.4, c["faixa"])
        f.elipse(x - rx * 0.86, y, 3.2, ry + 1, c["traseira"])
        for yy in range(Q):  # as manchas não saem do corpo
            for xx in range(Q):
                if base[yy][xx] is None:
                    f.p[yy][xx] = None

    def cabeca(p: Ponto) -> None:
        x, y = p
        f.elipse(x, y, 4.8, 4.2, c["traseira"])
        f.elipse(x + 2.2, y + 0.4, 2.0, 3.6, c["faixa"])
        f.elipse(x + 3.6, y + 1.4, 1.8, 1.9, pelo)
        f.elipse(x - 2.4, y - 2.0, 2.2, 1.6, _escura(c["traseira"]), 35, separa=True)
        f.pixel(x - 2.2, y - 1.8, c["rosa"])
        _olho(f, x + 1.2, y - 0.4, pose.olhos)
        f.pixel(x + 5.0, y + 0.8, c["rosa"])
        f.traco([(x - 0.8, y - 4.2), (x - 1.6, y - 5.4)], c["faixa"], 1.6)  # topetinho

    _rig(f, pose, Quadrupede((7.8, 5.2), 0.8, 2.0, (7.8, -1.0), x=12.0), pelo, c["rosa"], lambda _p: None, cabeca, tronco)


def capivara(f: Figura, pose: Pose, c: Cores) -> None:
    pelo = c["pelo"]

    def cabeca(p: Ponto) -> None:
        x, y = p
        f.elipse(x - 3.0, y - 3.2, 1.4, 1.5, _escura(pelo))
        f.traco([(x - 1.5, y - 0.4), (x + 3.4, y + 0.7)], pelo, 6.8, 6.0)  # cabeção retangular
        f.traco([(x + 4.0, y - 0.6), (x + 4.4, y + 1.9)], c["focinho"], 3.2)
        f.elipse(x - 1.6, y - 3.6, 1.3, 1.5, pelo, separa=True)
        f.pixel(x + 5.2, y - 1.0, (40, 26, 26))
        f.pixel(x + 5.2, y - 1.0, (40, 26, 26), -1)
        f.pixel(x + 3.4, y + 2.6, _escura(c["focinho"]))
        f.pixel(x + 3.4, y + 2.6, _escura(c["focinho"]), 1)
        _olho(f, x + 0.4, y - 1.2, "fechado" if pose.acao == "sentado" and pose.olhos == "aberto" and pose.q else pose.olhos)
        if c.get("laranja"):  # a famosa laranja na cabeça
            f.elipse(x - 0.2, y - 5.6, 2.1, 2.0, c["laranja"], separa=True)
            f.pixel(x + 0.2, y - 7.6, (86, 150, 60))

    _rig(f, pose, Quadrupede((8.0, 5.2), 3.0, 2.6, (8.0, -4.6), x=12.0, senta=22, coxa=0), pelo, _escura(pelo),
         lambda _p: None, cabeca, pescoco=6.4)


def raposa(f: Figura, pose: Pose, c: Cores) -> None:
    pelo = c["pelo"]

    def rabo(p: Ponto) -> None:
        x, y = p
        s = 1.4 if pose.q % 2 else 0.0
        if pose.acao in ("deitado",):
            pontos = [(x + 2, y + 1), (x - 1.5, y + 1.5), (x + 3, y + 2.2)]
        elif pose.acao == "sentado":
            pontos = [(x + 3, y + 3.5), (x - 1, y + 4), (x - 4 + s, y + 0.5)]
        else:
            pontos = [(x + 1.5, y), (x - 2.0, y - 0.8 - s), (x - 4.4, y - 3.2 - s)]
        f.traco(pontos, pelo, 3.0, 5.2)
        f.elipse(*pontos[-1], 2.2, 2.0, c["barriga"])

    def tronco(p: Ponto, rx: float, ry: float) -> None:
        f.elipse(*p, rx, ry, pelo)
        f.elipse(p[0] + rx * 0.62, p[1] + ry * 0.25, 2.5, ry * 0.8, c["barriga"])

    def cabeca(p: Ponto) -> None:
        x, y = p
        tras = -2.0 if pose.acao == "deitado" or (pose.acao == "em_pe" and pose.sobe >= 2) else 0.0
        f.poligono([(x - 4.4, y - 1.6), (x - 3.6 + tras, y - 8.4), (x - 0.4, y - 3)], _escura(pelo))
        f.elipse(x, y, 4.6, 3.9, pelo)
        f.poligono([(x - 1.2, y - 2.6), (x + 0.4 + tras, y - 8.8), (x + 3.2, y - 2.2)], pelo, separa=True)
        f.poligono([(x - 0.2, y - 3.4), (x + 0.5 + tras, y - 6.8), (x + 1.9, y - 3.2)], c["pata"])
        f.traco([(x + 1.6, y + 1.2), (x + 6.4, y + 1.4)], c["barriga"], 3.8, 1.8)
        f.traco([(x + 3.2, y - 0.2), (x + 6.0, y + 0.6)], pelo, 1.4)
        f.elipse(x - 1.0, y + 2.2, 2.8, 1.6, c["barriga"])
        f.pixel(x + 6.8, y + 0.6, (34, 24, 30))
        f.pixel(x + 6.8, y + 0.6, (34, 24, 30), 0, 1)
        _olho(f, x + 1.6, y - 0.6, pose.olhos, c.get("olho", (40, 26, 26)))
        if pose.boca:
            f.pixel(x + 4.2, y + 3.2, (236, 110, 128))

    _rig(f, pose, Quadrupede((6.4, 3.7), 4.8, 2.0, (6.8, -5.6), x=13.6, senta=38, coxa=0, desce=1.5), pelo, c["pata"],
         rabo, cabeca, tronco, pescoco=4.8)


def jabuti(f: Figura, pose: Pose, c: Cores) -> None:
    pele, casco = c["pele"], c["casco"]

    def rabo(p: Ponto) -> None:
        f.traco([(p[0] + 1, p[1] + 3), (p[0] - 1.4, p[1] + 3.8)], pele, 1.8, 1.0)

    def tronco(p: Ponto, rx: float, ry: float) -> None:
        x, y = p
        f.elipse(x, y + 0.6, rx, ry, casco)
        for dx, dy in ((-4.6, 0.4), (0, -1.4), (4.6, 0.4)):  # placas do casco
            f.elipse(x + dx, y + dy, 1.9, 2.3, c["placa"], separa=True)
            f.pixel(x + dx, y + dy, _clara(c["placa"]))
        f.traco([(x - rx + 0.6, y + ry * 0.62), (x + rx - 0.6, y + ry * 0.62)], c["borda"], 2.0, separa=True)

    def cabeca(p: Ponto) -> None:
        x, y = p
        if pose.acao == "deitado":  # dorme recolhido: só a pontinha do focinho aparece
            f.elipse(x - 2.6, y + 0.4, 2.4, 2.1, pele, separa=True)
            _olho(f, x - 1.8, y, "fechado")
            return
        f.traco([(x - 5, y + 2.6), (x - 1, y + 0.8)], _escura(pele), 2.8)
        f.elipse(x, y, 3.1, 2.8, pele)
        f.elipse(x + 0.2, y - 1.8, 1.9, 1.0, c["pinta"], liso=True)
        _olho(f, x + 0.9, y, pose.olhos)
        f.pixel(x + 2.6, y + 1.4, _escura(_escura(pele)))
        if pose.acao == "sentado" and pose.cabeca[0]:  # roendo: uma folhinha
            f.elipse(x + 3.6, y + 1.8, 1.8, 1.1, (104, 176, 74), -30, liso=True)

    _rig(f, pose, Quadrupede((8.4, 6.4), 1.8, 3.0, (10.2, -1.4), x=11.6), pele, pele, rabo, cabeca, tronco)


def _pes_de_ave(f: Figura, pose: Pose, x: float, y: float, cor: Cor, largo: bool) -> None:
    if pose.acao == "deitado":
        return
    for i, (dx, desvio) in enumerate(((1.6, pose.passos[1]), (-1.0, pose.passos[0]))):
        c = _escura(cor) if i == 0 else cor
        if pose.acao in ("ar", "colo"):
            f.traco([(x + dx, y), (x + dx - 1.2, y + 3.2)], c, 1.2)
            f.traco([(x + dx - 1.2, y + 3.2), (x + dx + 0.8, y + 3.6)], c, 1.2)
            continue
        levanta = 1.0 if pose.passos != (0, 0, 0, 0) and desvio > 0 else 0.0
        pe = CHAO - levanta - pose.sobe * 0.75
        f.traco([(x + dx, y), (x + dx + desvio * 0.7, pe)], c, 1.2)
        f.traco([(x + dx + desvio * 0.7 - (0.6 if largo else 1), pe), (x + dx + desvio * 0.7 + (2.4 if largo else 1.6), pe)],
                c, 1.4)


def pato(f: Figura, pose: Pose, c: Cores, filhote: bool = False) -> None:
    corpo = c["corpo"]
    rx, ry = (6.0, 5.0) if filhote else (7.4, 4.8)
    cx, perna = 12.6, 2.4
    cy = CHAO - perna - ry - pose.sobe
    if pose.acao == "deitado":
        cy = CHAO + 0.4 - ry
    elif pose.acao == "sentado":
        cy = CHAO - ry + 0.2
    elif pose.acao == "ar":
        cy -= 4
    elif pose.acao == "colo":
        cx, cy = 14, 17
    _pes_de_ave(f, pose, cx + 0.5, cy + ry * 0.7, c["bico"], True)
    f.girar(pose.giro * 0.6 + (8 if pose.acao == "convite" else 0), cx, cy)
    sacode = 1.0 if pose.q % 2 else 0.0
    f.poligono([(cx - rx * 0.6, cy - 3), (cx - rx - 2.6, cy - 3.6 - sacode), (cx - rx * 0.7, cy + 2.4)], c["cauda"])
    f.elipse(cx, cy, rx, ry, corpo)
    f.elipse(cx + rx * 0.5, cy + 0.8, rx * 0.5, ry * 0.74, c["peito"])
    hx, hy = cx + (4.6 if filhote else 6.4), cy - (6.4 if filhote else 8.6)
    if pose.acao == "deitado":
        hx, hy = cx + rx * 0.62, cy - ry * 0.95
    hx, hy = hx + pose.cabeca[0], hy + pose.cabeca[1]
    if not filhote:
        f.traco([(cx + rx * 0.62, cy - 1), (hx - 0.4, hy + 1)], c["cabeca"], 4.2, 3.6)
        if "colar" in c and pose.acao != "deitado":
            f.traco([(hx - 2.6, hy + 4.6), (hx + 1.6, hy + 4.8)], c["colar"], 1.4)
    r = 4.0 if filhote else 3.4
    bico = [(hx + r - 1.2, hy + 0.2), (hx + r + 2.8, hy + 1.2)]
    f.traco(bico, c["bico"], 2.4, 2.0, liso=True)
    if pose.boca:
        f.traco([(hx + r - 1, hy + 2.2), (hx + r + 1.8, hy + 3.4)], _escura(c["bico"]), 1.6)
    f.elipse(hx, hy, r, r - 0.2, c["cabeca"])
    _olho(f, hx + 0.8, hy - 0.4, pose.olhos)
    if pose.asa > 0.2:
        f.traco([(cx + 1, cy - 1.5), (cx - 2, cy - 3 - 5 * pose.asa), (cx - 5, cy - 4 - 6 * pose.asa)], c["asa"], 4.4, 2.4,
                separa=True)
    else:
        f.elipse(cx - 1.4, cy - 0.2 - 0.4 * (pose.q % 2), rx * 0.62, ry * 0.6, c["asa"], -8, separa=True)
        if "espelho" in c:
            f.traco([(cx - 4.2, cy + 0.8), (cx - 1.4, cy + 1.0)], c["espelho"], 1.4)
    f.girar(0, 0, 0)
    _enfeites(f, pose, round(hx) + 4, max(0, round(hy) - 8))


def patinho(f: Figura, pose: Pose, c: Cores) -> None:
    pato(f, pose, c, filhote=True)


def ave(f: Figura, pose: Pose, c: Cores, cauda: float, r: float, crista: bool) -> None:
    """Papagaio, arara e calopsita: corpo em pé, cauda para trás e bico curvo."""
    cx, cy = 14.0, 20.4 - pose.sobe
    inclina = 52.0
    if pose.acao == "deitado":
        cy, inclina = 23.2, 40.0
    elif pose.acao == "sentado":
        cy += 1.4
    elif pose.acao == "ar":
        cy, inclina = cy - 4, 25.0
    elif pose.acao == "colo":
        cx, cy = 15.0, 16.0
    elif pose.acao == "convite":
        inclina = 34.0
    _pes_de_ave(f, pose, cx + 0.4, cy + 4.4, c["pe"], False)
    rad = math.radians(inclina)
    ux, uy = math.cos(rad), -math.sin(rad)  # do rabo para a cabeça
    balanca = 0.8 if pose.q % 2 else 0.0
    ponta = (cx - ux * (5 + cauda), min(cy - uy * (5 + cauda) * 0.72 - balanca, CHAO - 0.6))
    f.traco([(cx - ux * 3, cy - uy * 3), ponta], c["cauda"], 4.2, 1.8)
    f.traco([(cx - ux * 3 + 1, cy - uy * 3 - 1), (ponta[0] + 1.2, ponta[1] - 1.2)], c["cauda2"], 1.6)
    f.elipse(cx, cy, 6.0, 4.4, c["corpo"], -inclina)
    f.elipse(cx + 1.9, cy + 0.6, 3.9, 2.4, c["peito"], -inclina)
    hx = cx + ux * 5.0 + 1.0 + pose.cabeca[0]
    hy = cy + uy * 6.6 - 1.0 + pose.cabeca[1]
    if pose.acao == "deitado":
        hy += 1.0
    if crista:
        levanta = 1.6 if pose.olhos == "susto" or pose.boca else 0.0
        for dx, dy in ((-1.2, -5.6), (-2.8, -5.0), (0.2, -5.4)):
            f.traco([(hx - 0.2, hy - 2), (hx + dx, hy + dy - levanta)], c["crista"], 1.6, 1.0)
    f.elipse(hx, hy, r, r, c["cabeca"], separa=False)
    f.elipse(hx + r * 0.55, hy + 0.2, r * 0.5, r * 0.6, c["face"], liso=True)
    f.traco([(hx + r - 0.6, hy - 0.4), (hx + r + 1.4, hy + 0.4), (hx + r + 1.0, hy + 2.4)], c["bico"], 2.6, 1.2, liso=True)
    if pose.boca:
        f.pixel(hx + r - 0.4, hy + 3.0, _escura(c["bico"]))
    _olho(f, hx + 0.8, hy - 0.4, pose.olhos)
    if crista:
        f.elipse(hx + 0.2, hy + 2.0, 1.2, 1.1, (240, 140, 70), liso=True)  # bochecha laranja
    if pose.asa > 0.2:
        f.traco([(cx + 0.5, cy - 1.5), (cx - 3.5, cy - 3 - 5 * pose.asa), (cx - 7, cy - 3.5 - 6 * pose.asa)],
                c["asa"], 5.0, 2.6, separa=True)
        f.traco([(cx - 4.5, cy - 2 - 5 * pose.asa), (cx - 7.4, cy - 2.5 - 6 * pose.asa)], c["asa2"], 1.8)
    else:
        f.elipse(cx - 1.6, cy + 0.4, 5.0, 2.5, c["asa"], -inclina - 4, separa=True)
        f.traco([(cx - 1.6 - ux * 3.4, cy + 0.4 - uy * 3.6), (cx - 1.6 - ux * 1.2, cy + 0.6 - uy * 1.4)], c["asa2"], 1.8)
    _enfeites(f, pose, round(hx) + 4, max(0, round(hy) - 8))


def papagaio(f: Figura, pose: Pose, c: Cores) -> None:
    ave(f, pose, c, 4.0, 3.9, False)


def arara(f: Figura, pose: Pose, c: Cores) -> None:
    ave(f, pose, c, 7.5, 3.8, False)


def calopsita(f: Figura, pose: Pose, c: Cores) -> None:
    ave(f, pose, c, 6.0, 3.6, True)


# --------------------------------------------------------------------------
# Raças e cores
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Bicho:
    especie: str
    raca: str
    voz: str
    desenho: Callable[[Figura, Pose, Cores], None]
    velocidade: int
    cores: list[tuple[str, str, Cores]] = field(default_factory=list)  # (id, nome da cor, cores)
    zoom: int = 3
    pula: bool = False
    calmo: bool = False  # fica mais tempo quieto


ROSA = (238, 158, 164)
BRANCO = (248, 244, 238)
ESCURO = (40, 26, 32)


def _coelho(pelo: Cor, barriga: Cor = BRANCO, olho: Cor = (34, 24, 32)) -> Cores:
    return {"pelo": pelo, "barriga": barriga, "rosa": ROSA, "olho": olho}


def _hamster(pelo: Cor, **extra: Cor) -> Cores:
    return {"pelo": pelo, "barriga": (252, 246, 236), "rosa": ROSA, **extra}


def _ave(**c: Cor) -> Cores:
    return {"pe": (120, 108, 112), "bico": (66, 58, 66), **c}


BICHOS = [
    Bicho("Coelho", "Orelha em pé", "snif", coelho, 34, pula=True, cores=[
        ("coelho_branco", "Branco", _coelho((244, 240, 238), olho=(176, 52, 78))),
        ("coelho_cinza", "Cinza", _coelho((148, 150, 164))),
        ("coelho_caramelo", "Caramelo", _coelho((204, 148, 92))),
    ]),
    Bicho("Coelho", "Mini lop", "snif", coelho_lop, 30, pula=True, cores=[
        ("lop_creme", "Creme", _coelho((232, 206, 168))),
        ("lop_chocolate", "Chocolate", _coelho((124, 84, 62), (226, 206, 186))),
    ]),
    Bicho("Hamster", "Sírio", "squic", hamster, 30, zoom=2, cores=[
        ("hamster_dourado", "Dourado", _hamster((226, 158, 82))),
        ("hamster_creme", "Creme", _hamster((244, 220, 178))),
    ]),
    Bicho("Hamster", "Anão russo", "squic", hamster, 34, zoom=2, cores=[
        ("hamster_cinza", "Cinza", _hamster((158, 156, 168), listra=(86, 82, 98))),
    ]),
    Bicho("Porquinho-da-índia", "Pelo curto", "cuí", porquinho, 26, cores=[
        ("porquinho_tricolor", "Tricolor",
         {"pelo": (62, 48, 52), "faixa": BRANCO, "traseira": (208, 138, 74), "rosa": ROSA}),
        ("porquinho_caramelo", "Caramelo e branco",
         {"pelo": (214, 156, 96), "faixa": BRANCO, "traseira": (206, 146, 88), "rosa": ROSA}),
    ]),
    Bicho("Capivara", "Capivara", "tchuc", capivara, 20, zoom=4, calmo=True, cores=[
        ("capivara", "Marrom", {"pelo": (164, 112, 70), "focinho": (112, 74, 54)}),
        ("capivara_laranja", "Com laranja na cabeça",
         {"pelo": (164, 112, 70), "focinho": (112, 74, 54), "laranja": (246, 148, 42)}),
    ]),
    Bicho("Pato", "Pato", "quá", pato, 24, cores=[
        ("pato_branco", "Branco", {"corpo": (246, 244, 240), "peito": (252, 250, 248), "cabeca": (248, 246, 242),
                                   "asa": (228, 226, 230), "cauda": (236, 234, 234), "bico": (246, 154, 42)}),
        ("pato_selvagem", "Cabeça verde",
         {"corpo": (178, 170, 164), "peito": (126, 78, 60), "cabeca": (32, 122, 84), "asa": (146, 134, 128),
          "cauda": (70, 62, 66), "bico": (236, 186, 62), "colar": BRANCO, "espelho": (64, 96, 196)}),
    ]),
    Bicho("Pato", "Patinho", "piu", patinho, 26, zoom=2, cores=[
        ("patinho", "Amarelo", {"corpo": (252, 214, 84), "peito": (254, 228, 124), "cabeca": (252, 216, 88),
                                "asa": (240, 190, 60), "cauda": (240, 192, 62), "bico": (242, 132, 46)}),
    ]),
    Bicho("Ave", "Papagaio", "loro", papagaio, 24, cores=[
        ("papagaio", "Verde", _ave(corpo=(66, 166, 76), peito=(112, 192, 84), cabeca=(78, 178, 82), face=(250, 214, 78),
                                   asa=(44, 138, 70), asa2=(214, 62, 58), cauda=(46, 132, 70), cauda2=(62, 120, 196))),
    ]),
    Bicho("Ave", "Arara", "arara", arara, 26, cores=[
        ("arara_azul", "Azul e amarela",
         _ave(corpo=(46, 124, 208), peito=(250, 190, 54), cabeca=(58, 138, 216), face=(250, 248, 244),
              asa=(36, 102, 188), asa2=(26, 72, 150), cauda=(38, 104, 190), cauda2=(26, 72, 150))),
        ("arara_vermelha", "Vermelha",
         _ave(corpo=(214, 50, 48), peito=(222, 62, 54), cabeca=(220, 56, 52), face=(250, 244, 240),
              asa=(190, 38, 44), asa2=(52, 132, 206), cauda=(196, 42, 46), cauda2=(48, 116, 196))),
    ]),
    Bicho("Ave", "Calopsita", "fiu", calopsita, 26, zoom=2, cores=[
        ("calopsita_cinza", "Cinza",
         _ave(corpo=(150, 152, 162), peito=(168, 170, 178), cabeca=(246, 222, 110), face=(250, 232, 140),
              crista=(240, 208, 84), asa=(126, 128, 140), asa2=(248, 246, 242), cauda=(112, 114, 126),
              cauda2=(96, 98, 110), bico=(150, 140, 140))),
        ("calopsita_lutino", "Lutino",
         _ave(corpo=(250, 244, 220), peito=(252, 248, 232), cabeca=(252, 230, 130), face=(254, 238, 160),
              crista=(246, 214, 92), asa=(240, 230, 196), asa2=(250, 226, 130), cauda=(242, 230, 180),
              cauda2=(236, 214, 130), bico=(226, 176, 150), pe=(214, 150, 140))),
    ]),
    Bicho("Jabuti", "Jabuti", "hmm", jabuti, 10, calmo=True, cores=[
        ("jabuti", "Casco marrom",
         {"pele": (138, 146, 88), "casco": (110, 76, 52), "placa": (212, 160, 80), "borda": (150, 106, 64),
          "pinta": (226, 120, 62)}),
        ("jabuti_verde", "Casco verde",
         {"pele": (124, 178, 94), "casco": (58, 108, 74), "placa": (126, 176, 92), "borda": (92, 142, 82),
          "pinta": (232, 206, 96)}),
    ]),
    Bicho("Raposa", "Raposa", "iap", raposa, 40, cores=[
        ("raposa_vermelha", "Vermelha", {"pelo": (228, 116, 48), "barriga": (252, 242, 228), "pata": (64, 40, 42)}),
        ("raposa_artica", "Ártica", {"pelo": (236, 240, 248), "barriga": (252, 252, 254), "pata": (176, 188, 208)}),
    ]),
]


def desenhar(bicho: Bicho, cores: Cores, pose: Pose) -> Figura:
    f = Figura(ESCURO)
    bicho.desenho(f, pose, cores)
    enfeite = {(x, y): f.p[y][x] for x, y in f.sem_contorno}
    for x, y in enfeite:
        f.p[y][x] = None
    f.contornar(Q - 1 if pose.acao in ("ar", "colo") else CHAO + 1)
    for (x, y), cor in enfeite.items():
        f.p[y][x] = cor
    return f


def montar_folha(bicho: Bicho, cores: Cores, ampliar: int = 1, fundo: Cor | None = None) -> tuple[int, int, bytes]:
    anims = animacoes(bicho.pula)
    colunas = max(len(q) for _, q, _, _ in anims)
    larg, alt = colunas * Q * ampliar, len(anims) * Q * ampliar
    buf = bytearray((bytes((*fundo, 255)) if fundo else bytes(4)) * (larg * alt))
    for linha, (_, quadros, _, _) in enumerate(anims):
        for col, pose in enumerate(quadros):
            f = desenhar(bicho, cores, pose)
            for y in range(Q):
                for x in range(Q):
                    cor = f.p[y][x]
                    if cor is None:
                        continue
                    trecho = bytes((*cor, 255)) * ampliar
                    for ay in range(ampliar):
                        i = (((linha * Q + y) * ampliar + ay) * larg + (col * Q + x) * ampliar) * 4
                        buf[i:i + 4 * ampliar] = trecho
    return larg, alt, bytes(buf)


def definicao(bicho: Bicho, pet_id: str, cor: str, ordem: int) -> dict:
    quieto = 2 if bicho.calmo else 1
    nome = bicho.raca if bicho.raca == bicho.especie or bicho.especie in ("Ave", "Pato") else f"{bicho.especie} {bicho.raca}"
    return {
        "versao": 1,
        "id": pet_id,
        "nome": f"{nome} ({cor})",
        "especie": bicho.especie,
        "raca": bicho.raca,
        "cor": cor,
        "ordem": ordem,
        "voz": bicho.voz,
        "folha": f"{pet_id}.png",
        "quadro": {"largura": Q, "altura": Q},
        "direcao_arte": "direita",
        "margem_pe": 2,
        "zoom_base": bicho.zoom,
        "velocidade": bicho.velocidade,
        "animacoes": {
            nome_a: {"linha": i, "quadros": len(q), "fps": fps, "loop": loop}
            for i, (nome_a, q, fps, loop) in enumerate(animacoes(bicho.pula))
        },
        "comportamento": {
            "parado": {"duracao": [1, 3 * quieto], "proximos": {"andando": 5, "sentado": 3 * quieto, "correndo": 1}},
            "andando": {"duracao": [3, 9], "proximos": {"parado": 4, "sentado": 2 * quieto, "andando": 3}},
            "correndo": {"duracao": [1.5, 3], "proximos": {"parado": 3, "andando": 2}},
            "sentado": {"duracao": [4, 12 * quieto], "proximos": {"parado": 3, "dormindo": 2}},
            "dormindo": {"duracao": [20, 60], "proximos": {"sentado": 1}},
        },
    }


def gerar(pasta_assets: Path) -> list[Path]:
    gerados, ordem = [], 200
    for bicho in BICHOS:
        for pet_id, cor, cores in bicho.cores:
            pasta = pasta_assets / pet_id
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"{pet_id}.png").write_bytes(png_rgba(*montar_folha(bicho, cores)))
            dados = definicao(bicho, pet_id, cor, ordem)
            (pasta / f"{pet_id}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            gerados.append(pasta)
            ordem += 1
    return gerados


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--assets", type=Path, default=Path(__file__).resolve().parent.parent / "assets")
    ap.add_argument("--previa", type=Path, help="grava só as folhas ampliadas nesta pasta")
    args = ap.parse_args(argv)
    if args.previa:
        args.previa.mkdir(parents=True, exist_ok=True)
        for bicho in BICHOS:
            for pet_id, _cor, cores in bicho.cores:
                (args.previa / f"{pet_id}.png").write_bytes(png_rgba(*montar_folha(bicho, cores, 5, (120, 150, 180))))
        return 0
    print(f"{len(gerar(args.assets))} bichos gerados em {args.assets}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
