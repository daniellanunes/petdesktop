"""Gera a Capitu: cachorrinha preta em pixel art, desenhada a partir de fotos dela.

Traços da Capitu que o desenho guarda:
  - pelagem preta e brilhante (realce azulado no dorso);
  - mancha branca no peito;
  - focinho e queixo grisalhos;
  - olhos cor de âmbar;
  - orelhas semi-eretas com a pontinha dobrada;
  - corpo esguio, pernas finas e compridas, rabo fino;
  - coleirinha rosa de crochê.

Usa só a biblioteca padrão. Grava ``assets/capitu/capitu.png`` e ``capitu.json``.

Uso:
  python tools/gerar_capitu.py
  python tools/gerar_capitu.py --previa previa.png   (folha ampliada 6x, para conferir)
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

Q = 32  # lado do quadro em pixels de arte
CHAO = 29  # última linha com pé (30 e 31 ficam vazias: margem_pe = 2)

# Paleta RGBA
CORES: dict[str, tuple[int, int, int, int]] = {
    "B": (38, 34, 44, 255),  # pelo preto
    "D": (22, 20, 27, 255),  # pernas do lado de lá (mais escuras)
    "L": (84, 82, 104, 255),  # brilho do pelo
    "H": (122, 122, 148, 255),  # brilho mais forte (topo da cabeça)
    "K": (104, 96, 116, 255),  # contorno claro: a Capitu aparece em fundo escuro
    "W": (246, 242, 236, 255),  # mancha branca do peito
    "G": (156, 150, 158, 255),  # focinho grisalho
    "g": (118, 112, 122, 255),  # grisalho escuro (transição)
    "N": (14, 12, 16, 255),  # nariz
    "n": (96, 92, 110, 255),  # brilho do nariz
    "E": (222, 132, 46, 255),  # olho âmbar
    "e": (146, 74, 24, 255),  # âmbar escuro (pupila/borda)
    "P": (214, 130, 140, 255),  # rosa de dentro da orelha
    "T": (236, 110, 128, 255),  # língua
    "R": (234, 92, 150, 255),  # coleira de crochê
    "r": (252, 176, 206, 255),  # pontos claros do crochê
    "C": (242, 84, 120, 255),  # coração
    "c": (255, 170, 190, 255),  # brilho do coração
}
CORPO = set("BDLHWGgEePTNnRr")  # pixels que recebem contorno


class Tela:
    def __init__(self) -> None:
        self.p: list[list[str]] = [["." for _ in range(Q)] for _ in range(Q)]

    def pos(self, x: float, y: float, c: str) -> None:
        xi, yi = int(round(x)), int(round(y))
        if 0 <= xi < Q and 0 <= yi < Q:
            self.p[yi][xi] = c

    def get(self, x: int, y: int) -> str:
        return self.p[y][x] if 0 <= x < Q and 0 <= y < Q else "."

    def elipse(self, cx: float, cy: float, rx: float, ry: float, c: str) -> None:
        for y in range(Q):
            for x in range(Q):
                if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                    self.p[y][x] = c

    def linha(self, x0: float, y0: float, x1: float, y1: float, c: str, largura: float = 1.0) -> None:
        passos = max(1, int(math.hypot(x1 - x0, y1 - y0) * 3))
        r = largura / 2.0
        for i in range(passos + 1):
            t = i / passos
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            if largura <= 1.0:
                self.pos(x, y, c)
            else:
                for yy in range(int(math.floor(y - r)), int(math.ceil(y + r)) + 1):
                    for xx in range(int(math.floor(x - r)), int(math.ceil(x + r)) + 1):
                        if (xx - x) ** 2 + (yy - y) ** 2 <= r * r + 0.15:
                            self.pos(xx, yy, c)

    def curva(self, pontos: list[tuple[float, float]], c: str, largura: float = 1.0) -> None:
        for a, b in zip(pontos, pontos[1:]):
            self.linha(*a, *b, c, largura)

    def acabamento(self) -> None:
        """Brilho no dorso (pixel de pelo com vazio acima) e contorno em volta de tudo."""
        orig = [linha[:] for linha in self.p]
        for y in range(Q):
            for x in range(Q):
                if orig[y][x] == "B" and (y == 0 or orig[y - 1][x] == "."):
                    self.p[y][x] = "L"
        orig = [linha[:] for linha in self.p]
        for y in range(Q):
            for x in range(Q):
                if orig[y][x] != ".":
                    continue
                vizinhos = [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
                if any(0 <= vx < Q and 0 <= vy < Q and orig[vy][vx] in CORPO for vx, vy in vizinhos):
                    self.p[y][x] = "K"


# --------------------------------------------------------------------------
# Partes do corpo (olhando para a direita)
# --------------------------------------------------------------------------


@dataclass
class Pose:
    tronco: list[tuple[float, float, float, float]]  # elipses (cx, cy, rx, ry)
    cabeca: tuple[float, float]  # centro do crânio
    pernas_la: list[tuple[float, float, float, float]] = field(default_factory=list)
    pernas_ca: list[tuple[float, float, float, float]] = field(default_factory=list)
    cauda: list[tuple[float, float]] = field(default_factory=list)
    olhos: str = "aberto"  # aberto | fechado | feliz | arregalado
    orelhas: str = "normal"  # normal | alerta | pra_tras | caidas
    boca: str = "fechada"  # fechada | aberta
    peito: tuple[float, float] | None = None  # centro da mancha branca
    coxa: tuple[float, float, float, float] | None = None
    coracao: tuple[int, int] | None = None
    patas_deitada: list[tuple[float, float, float, float]] = field(default_factory=list)
    cabeca_inclinada: bool = False


def desenhar_orelhas(t: Tela, hx: float, hy: float, tipo: str, inclinada: bool) -> None:
    """Orelhas pixel a pixel. (dx, dy) relativos ao centro do crânio."""
    if tipo == "alerta":  # bem em pé (susto, pulo)
        la = [(-3, -3), (-3, -4), (-3, -5), (-3, -6), (-2, -7)]
        ca = [(-1, -3), (0, -3), (-1, -4), (0, -4), (0, -5), (1, -5), (0, -6), (1, -6), (1, -7)]
        rosa = [(0, -4), (0, -5)]
    elif tipo == "pra_tras":  # correndo: orelhas deitadas para trás
        la = [(-3, -3), (-4, -3), (-5, -3), (-6, -2)]
        ca = [(-1, -3), (-2, -3), (-2, -4), (-3, -4), (-4, -4), (-5, -4), (-6, -3)]
        rosa = []
    elif tipo == "caidas":  # dormindo / relaxada
        la = [(-3, -2), (-4, -2), (-5, -1)]
        ca = [(-1, -3), (-2, -3), (-3, -3), (-4, -2), (-4, -1)]
        rosa = []
    else:  # normal: semi-eretas com a pontinha dobrada para frente
        la = [(-3, -3), (-3, -4), (-3, -5), (-2, -6), (-1, -6)]
        ca = [(-1, -3), (0, -3), (-1, -4), (0, -4), (0, -5), (1, -5), (0, -6), (1, -6), (2, -6), (3, -5)]
        rosa = [(0, -4), (0, -5)]
        if inclinada:  # cabecinha de lado: a orelha de cá abre mais
            ca = [(-1, -3), (0, -3), (0, -4), (1, -4), (1, -5), (2, -5), (2, -6), (3, -6), (4, -5)]
            rosa = [(1, -4)]
    for dx, dy in la:
        t.pos(hx + dx, hy + dy, "D")
    for dx, dy in ca:
        t.pos(hx + dx, hy + dy, "B")
    for dx, dy in rosa:
        t.pos(hx + dx, hy + dy, "P")


def desenhar_cabeca(t: Tela, pose: Pose) -> None:
    hx, hy = round(pose.cabeca[0]), round(pose.cabeca[1])
    t.elipse(hx, hy - 0.3, 3.3, 2.9, "B")  # crânio
    desenhar_orelhas(t, hx, hy, pose.orelhas, pose.cabeca_inclinada)
    # focinho comprido e afinando, com a ponta e o queixo grisalhos
    pixels = [
        (2, 0, "B"), (3, 0, "B"), (4, 0, "B"), (5, 0, "B"), (6, 0, "B"), (7, 0, "N"),
        (2, 1, "B"), (3, 1, "B"), (4, 1, "g"), (5, 1, "G"), (6, 1, "G"), (7, 1, "G"),
        (1, 2, "g"), (2, 2, "G"), (3, 2, "G"), (4, 2, "G"), (5, 2, "G"),
        (0, 2, "B"), (-1, 2, "B"), (0, 3, "g"), (1, 3, "g"),
    ]
    for dx, dy, c in pixels:
        t.pos(hx + dx, hy + dy, c)
    t.pos(hx + 6, hy - 1, "n")  # brilho do nariz
    t.pos(hx - 1, hy - 2, "H")  # cabeça brilhando
    t.pos(hx, hy - 2, "L")
    if pose.boca == "aberta":
        for dx, dy, c in [(2, 2, "e"), (3, 2, "e"), (4, 2, "e"), (3, 3, "T"), (4, 3, "T"), (4, 4, "T")]:
            t.pos(hx + dx, hy + dy, c)
    ox, oy = hx + 1, hy - 1
    if pose.olhos == "aberto":
        t.pos(ox, oy, "E")
        t.pos(ox + 1, oy, "e")
        t.pos(ox, oy - 1, "L")  # sobrancelha clarinha
    elif pose.olhos == "arregalado":
        for dx, dy, c in [(0, 0, "E"), (1, 0, "e"), (0, -1, "E"), (1, -1, "E")]:
            t.pos(ox + dx, oy + dy, c)
    elif pose.olhos == "feliz":
        t.pos(ox - 1, oy, "H")
        t.pos(ox, oy - 1, "H")
        t.pos(ox + 1, oy, "H")
    else:  # fechado
        t.pos(ox, oy, "L")
        t.pos(ox + 1, oy, "L")


def desenhar(pose: Pose) -> Tela:
    t = Tela()
    # pernas do lado de lá primeiro
    for x0, y0, x1, y1 in pose.pernas_la:
        t.linha(x0, y0, x1, y1, "D", 1.3)
        t.pos(x1 + 1, y1, "D")
    for x0, y0, x1, y1 in pose.patas_deitada:
        t.linha(x0, y0, x1, y1, "D", 2.0)
    if pose.cauda:
        t.curva(pose.cauda, "B", 1.6)
    for cx, cy, rx, ry in pose.tronco:
        t.elipse(cx, cy, rx, ry, "B")
    if pose.coxa:
        t.elipse(*pose.coxa, "B")
    # pescoço até a cabeça
    hx, hy = pose.cabeca
    frente = max(pose.tronco, key=lambda e: e[0] + e[2])
    pescoco = (frente[0] + frente[2] * 0.55, frente[1] - frente[3] * 0.35)
    t.linha(pescoco[0], pescoco[1], hx - 0.5, hy + 1.5, "B", 4.2)
    if pose.peito:
        px, py = pose.peito
        t.elipse(px, py, 1.6, 2.4, "W")
    # coleira de crochê
    mx, my = (pescoco[0] + hx) / 2.0, (pescoco[1] + hy + 2) / 2.0
    dx, dy = hx - pescoco[0], hy - pescoco[1]
    comp = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / comp, dx / comp  # perpendicular ao pescoço
    for i in range(-2, 3):
        c = "r" if i % 2 == 0 else "R"
        t.pos(mx + nx * i * 0.9, my + ny * i * 0.9, c)
        t.pos(mx + nx * i * 0.9 + dx / comp * 0.8, my + ny * i * 0.9 + dy / comp * 0.8, "R")
    for x0, y0, x1, y1 in pose.pernas_ca:
        t.linha(x0, y0, x1, y1, "B", 1.3)
        t.pos(x1 + 1, y1, "B")  # pata
    for x0, y0, x1, y1 in pose.patas_deitada:
        t.linha(x0, y0 + 1, x1, y1 + 1, "B", 2.0)
    desenhar_cabeca(t, pose)
    t.acabamento()
    if pose.coracao:
        cx, cy = pose.coracao
        for dx_, dy_, c in [(0, 0, "C"), (2, 0, "C"), (-1, 1, "C"), (0, 1, "c"), (1, 1, "C"), (2, 1, "C"),
                            (3, 1, "C"), (0, 2, "C"), (1, 2, "C"), (2, 2, "C"), (1, 3, "C")]:
            t.pos(cx + dx_, cy + dy_, c)
    return t


# --------------------------------------------------------------------------
# Poses de cada animação
# --------------------------------------------------------------------------

TRONCO_EM_PE = [(14, 18.4, 7.6, 3.4)]
COXA_EM_PE = (9.6, 18.6, 3.0, 3.4)
PEITO_EM_PE = (19.6, 19.4)


def em_pe(passo: int, cauda_alta: bool = True, olhos: str = "aberto", boca: str = "fechada") -> Pose:
    # deslocamento dos pés por quadro: (frente cá, frente lá, trás cá, trás lá, pé levantado)
    ciclo = [(2, -2, -2, 2), (0, 0, 0, 0), (-2, 2, 2, -2), (0, 0, 0, 0)]
    fc, fl, tc, tl = ciclo[passo % 4]
    levanta_ca = passo % 4 == 1
    levanta_la = passo % 4 == 3
    sobe = 0.5 if passo % 2 else 0.0
    cauda = [(6.5, 16), (4.5, 13.5), (3.5, 10.5), (4, 8.5)] if cauda_alta else [(6.5, 16), (4, 15), (2, 15)]
    if passo % 2:
        cauda = [(6.5, 16), (5, 13), (5, 10.5), (6, 8.5)] if cauda_alta else cauda
    return Pose(
        tronco=[(17, 18.2 - sobe, 4.0, 3.9), (12, 17.6 - sobe, 5.2, 2.9)],
        coxa=(9.4, 18.2 - sobe, 2.8, 3.3),
        cabeca=(23, 9 - sobe),
        pernas_la=[(18, 20, 18 + fl, CHAO), (11, 20, 11 + tl, CHAO - (1 if levanta_la else 0))],
        pernas_ca=[(20, 20, 20 + fc, CHAO - (1 if levanta_ca else 0)), (9, 20, 9 + tc, CHAO)],
        cauda=cauda,
        peito=(19.8, 19.6 - sobe),
        olhos=olhos,
        boca=boca,
    )


def correndo(q: int) -> Pose:
    cauda = [(6.5, 16), (3, 15), (0.5, 14)]
    if q == 0:  # esticada no ar
        return Pose(tronco=[(14, 16.5, 8.2, 3.2)], coxa=(9.5, 16.8, 3, 3.2), cabeca=(25, 9.5),
                    pernas_la=[(18, 18, 24, 23), (11, 18, 4, 23)],
                    pernas_ca=[(20, 18, 26, 24), (9, 18, 2, 24)],
                    cauda=cauda, peito=(20, 18), orelhas="pra_tras", boca="aberta")
    if q == 1:  # recolhida
        return Pose(tronco=[(14, 18, 7.2, 3.6)], coxa=(10, 18.5, 3, 3.4), cabeca=(23.5, 10),
                    pernas_la=[(18, 20, 15, CHAO - 1), (11, 20, 15, CHAO)],
                    pernas_ca=[(20, 20, 17, CHAO), (9, 20, 13, CHAO - 1)],
                    cauda=[(6.5, 17), (4, 16), (2, 16.5)], peito=(19.5, 19), orelhas="pra_tras", boca="aberta")
    if q == 2:  # aterrissando na frente
        return Pose(tronco=[(14, 17.5, 7.8, 3.4)], coxa=(9.5, 17, 3, 3.3), cabeca=(24.5, 10.5),
                    pernas_la=[(18, 19, 21, CHAO), (11, 19, 6, 26)],
                    pernas_ca=[(20, 19, 22, CHAO), (9, 19, 4, 25)],
                    cauda=cauda, peito=(20, 19), orelhas="pra_tras", boca="aberta")
    return Pose(tronco=[(14, 17.5, 7.8, 3.4)], coxa=(10, 18, 3, 3.3), cabeca=(24, 9.5),  # empurrando com trás
                pernas_la=[(18, 19, 15, 26), (11, 19, 12, CHAO)],
                pernas_ca=[(20, 19, 17, 25), (9, 19, 10, CHAO)],
                cauda=cauda, peito=(19.5, 18.5), orelhas="pra_tras", boca="aberta")


def sentada(q: int, olhos: str = "aberto", boca: str = "fechada", coracao: bool = False) -> Pose:
    cauda = [(9, 28), (6, 28.5), (3, 28)] if q == 0 else [(9, 28), (6, 28), (3.5, 26.5)]
    return Pose(
        tronco=[(15.5, 19.5, 4.6, 6.2)],
        coxa=(12, 25, 4.6, 4.0),
        cabeca=(21.5, 7.5 + (0.5 if q else 0)),
        pernas_la=[(17, 22, 17, CHAO)],
        pernas_ca=[(19, 22, 19, CHAO), (13, 27, 15, CHAO)],
        cauda=cauda,
        peito=(18.6, 18.5),
        olhos=olhos,
        boca=boca,
        cabeca_inclinada=q == 1,
        coracao=(25, 1 - q) if coracao else None,
    )


def dormindo(q: int) -> Pose:
    return Pose(
        tronco=[(14, 25.5, 9.4, 3.4 + 0.35 * q)],
        coxa=(8, 25.5, 4, 3.4 + 0.3 * q),
        cabeca=(23, 24.5),
        patas_deitada=[(19, 27.5, 28, 27.5)],
        cauda=[(5, 27), (2, 28), (1, 26.5)],
        olhos="fechado",
        orelhas="caidas",
    )


def roendo(q: int) -> Pose:
    return Pose(
        tronco=[(13, 25.5, 9, 3.4)],
        coxa=(7.5, 25.5, 4, 3.4),
        cabeca=(22.5 + 0.4 * q, 21.5 + q),
        patas_deitada=[(19, 27.5, 27, 27.5)],
        cauda=[(4.5, 26), (2, 25), (1, 23 + q)],
        peito=(19.5, 25),
        olhos="feliz" if q else "aberto",
    )


def brincando(q: int) -> Pose:
    # "vem brincar": peito no chão, bumbum pra cima, rabo abanando
    cauda = [(6, 15), (4, 11.5), (3.5, 8)] if q == 0 else [(6, 15), (6.5, 11), (8, 8)]
    return Pose(
        tronco=[(11, 17.5, 4.6, 3.6), (17, 21.5, 4.8, 3.2)],
        coxa=(9, 18, 3, 3.4),
        cabeca=(23.5, 20 - q * 0.5),
        pernas_la=[(10.5, 19, 10.5, CHAO)],
        pernas_ca=[(8.5, 19, 8.5, CHAO)],
        patas_deitada=[(18, 26.5, 27, 27.5)],
        cauda=cauda,
        peito=(20, 23),
        boca="aberta",
        olhos="aberto",
    )


def pulando(q: int) -> Pose:
    if q == 0:  # subindo
        return Pose(tronco=[(11, 19, 4.6, 3.4), (17, 14.5, 4.8, 3.2)], coxa=(9, 19.5, 3, 3.4),
                    cabeca=(24, 8), pernas_la=[(19, 15, 23, 11), (11, 21, 5, 26)],
                    pernas_ca=[(20, 16, 25, 13), (9, 21, 3, 27)],
                    cauda=[(6, 18), (3, 17), (1, 15)], peito=(20.5, 15), boca="aberta", orelhas="alerta")
    return Pose(tronco=[(14, 15, 8, 3.3)], coxa=(9.5, 15.5, 3, 3.3), cabeca=(25, 9),  # no alto
                pernas_la=[(18, 17, 22, 21), (11, 17, 7, 22)],
                pernas_ca=[(20, 17, 25, 20), (9, 17, 5, 21)],
                cauda=[(6.5, 14), (3.5, 12), (2, 9)], peito=(20.5, 16.5), boca="aberta", orelhas="alerta")


def caindo() -> Pose:
    return Pose(tronco=[(14, 15, 7.6, 3.4)], coxa=(9.5, 15.2, 3, 3.3), cabeca=(24, 7),
                pernas_la=[(18, 17, 21, 24), (11, 17, 8, 24)],
                pernas_ca=[(20, 17, 24, 23), (9, 17, 5, 23)],
                cauda=[(6.5, 13), (4.5, 10), (4.5, 7)], peito=(19.5, 16),
                olhos="arregalado", orelhas="alerta", boca="aberta")


def arrastada() -> Pose:
    return Pose(tronco=[(15, 16.5, 4.2, 6.6)], cabeca=(17.5, 6.5),
                pernas_la=[(13, 21, 13, CHAO - 1), (17, 13, 20, 17)],
                pernas_ca=[(16, 21, 16, CHAO), (18, 14, 22, 16)],
                cauda=[(13, 22), (11, 25), (11, 28)], peito=(17.5, 14),
                olhos="aberto", orelhas="caidas")


ANIMACOES: list[tuple[str, list[Pose], float, bool]] = [
    ("parado", [em_pe(1), em_pe(3)], 2, True),
    ("andando", [em_pe(i) for i in range(4)], 8, True),
    ("sentado", [sentada(0), sentada(1)], 1.2, True),
    ("dormindo", [dormindo(0), dormindo(1)], 1.5, True),
    ("caindo", [caindo()], 4, True),
    ("arrastado", [arrastada()], 4, True),
    ("carinho", [sentada(0, "feliz", "aberta", True), sentada(1, "feliz", "aberta", True)], 2.5, True),
    ("correndo", [correndo(i) for i in range(4)], 12, True),
    ("brincando", [brincando(0), brincando(1)], 5, True),
    ("pulando", [pulando(0), pulando(1)], 6, False),
    ("roendo", [roendo(0), roendo(1)], 4, True),
]


def png_rgba(largura: int, altura: int, pixels: bytes) -> bytes:
    def bloco(tipo: bytes, dados: bytes) -> bytes:
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)

    linhas = b"".join(b"\x00" + pixels[y * largura * 4:(y + 1) * largura * 4] for y in range(altura))
    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 8, 6, 0, 0, 0))
            + bloco(b"IDAT", zlib.compress(linhas, 9)) + bloco(b"IEND", b""))


def montar_folha(ampliar: int = 1) -> tuple[int, int, bytes]:
    colunas = max(len(q) for _, q, _, _ in ANIMACOES)
    larg, alt = colunas * Q * ampliar, len(ANIMACOES) * Q * ampliar
    buf = bytearray(larg * alt * 4)
    for linha, (_, quadros, _, _) in enumerate(ANIMACOES):
        for col, pose in enumerate(quadros):
            tela = desenhar(pose)
            for y in range(Q):
                for x in range(Q):
                    c = tela.p[y][x]
                    if c == ".":
                        continue
                    rgba = bytes(CORES[c])
                    for ay in range(ampliar):
                        for ax in range(ampliar):
                            px = (col * Q + x) * ampliar + ax
                            py = (linha * Q + y) * ampliar + ay
                            i = (py * larg + px) * 4
                            buf[i:i + 4] = rgba
    return larg, alt, bytes(buf)


def definicao() -> dict:
    return {
        "versao": 1,
        "id": "capitu",
        "nome": "Capitu",
        "especie": "Cachorro",
        "raca": "Capitu",
        "cor": "Capitu",
        "ordem": -1,
        "voz": "au",
        "folha": "capitu.png",
        "quadro": {"largura": Q, "altura": Q},
        "direcao_arte": "direita",
        "margem_pe": 2,
        "zoom_base": 3,
        "velocidade": 38,
        "animacoes": {
            nome: {"linha": i, "quadros": len(q), "fps": fps, "loop": loop}
            for i, (nome, q, fps, loop) in enumerate(ANIMACOES)
        },
        "comportamento": {
            "parado": {"duracao": [1, 3], "proximos": {"andando": 5, "sentado": 3, "correndo": 1}},
            "andando": {"duracao": [3, 9], "proximos": {"parado": 4, "sentado": 2, "andando": 3, "correndo": 1}},
            "correndo": {"duracao": [1.5, 3.5], "proximos": {"parado": 3, "andando": 2}},
            "sentado": {"duracao": [4, 12], "proximos": {"parado": 3, "dormindo": 2}},
            "dormindo": {"duracao": [20, 60], "proximos": {"sentado": 1}},
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--assets", type=Path, default=Path(__file__).resolve().parent.parent / "assets")
    ap.add_argument("--previa", type=Path, help="grava também a folha ampliada 6x neste arquivo")
    args = ap.parse_args(argv)
    pasta = args.assets / "capitu"
    pasta.mkdir(parents=True, exist_ok=True)
    larg, alt, px = montar_folha()
    (pasta / "capitu.png").write_bytes(png_rgba(larg, alt, px))
    (pasta / "capitu.json").write_text(json.dumps(definicao(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Capitu gerada em {pasta} ({larg}x{alt} px, {len(ANIMACOES)} animações)")
    if args.previa:
        larg, alt, px = montar_folha(6)
        args.previa.write_bytes(png_rgba(larg, alt, px))
        print(f"Prévia ampliada: {args.previa}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
