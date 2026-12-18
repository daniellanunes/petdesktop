"""Gera as folhas de sprites 32x32 em pixel art de todos os pets (e seus JSON).

Usa apenas a biblioteca padrão do Python (sem Pillow nem Qt) para gravar, para
cada variante de pelagem em ``VARIANTES``, ``assets/<id>/<id>.png`` e
``assets/<id>/<id>.json`` já alinhados entre si.

Layout da folha (128x224 px, 4 colunas x 7 linhas de quadros 32x32):
  Linha 0 — parado    (2 quadros)
  Linha 1 — andando   (4 quadros)
  Linha 2 — sentado   (2 quadros)
  Linha 3 — dormindo  (2 quadros)
  Linha 4 — caindo    (1 quadro)
  Linha 5 — arrastado (1 quadro)
  Linha 6 — carinho   (2 quadros, mouse parado em cima do pet)

Uso:
  python tools/gerar_sprites_placeholder.py
  python tools/gerar_sprites_placeholder.py --assets caminho/para/assets
"""

from __future__ import annotations

import argparse
import json
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

LARGURA_QUADRO = 32
ALTURA_QUADRO = 32
MARGEM_PE = 2  # linhas 30 e 31 vazias nos estados no chão

# Paleta RGBA (gato laranja rajado com detalhes brancos e contorno escuro)
PALETA: dict[str, tuple[int, int, int, int]] = {
    ".": (0, 0, 0, 0),          # transparente
    "K": (42, 30, 38, 255),     # contorno escuro quente
    "O": (238, 148, 62, 255),   # pelo laranja principal
    "L": (252, 188, 112, 255),  # brilho laranja claro
    "D": (192, 98, 36, 255),    # listra / sombra laranja escura
    "W": (250, 244, 232, 255),  # branco creme (focinho, peito, patas)
    "S": (222, 208, 192, 255),  # creme sombreado (patas de trás)
    "P": (242, 146, 162, 255),  # rosa (orelha interna e nariz)
    "E": (32, 40, 50, 255),     # pupila escura
    "G": (118, 202, 102, 255),  # íris verde
    "H": (255, 255, 255, 255),  # brilho do olho
    "Z": (132, 182, 238, 255),  # "z" de sono
    "R": (232, 64, 96, 255),    # coraçãozinho do carinho
    "B": (92, 56, 34, 255),     # orelha caída (só no cachorro)
    "X": (84, 58, 44, 255),     # pontas escuras (siamês)
}


def _validar_quadro(nome: str, linhas: list[str], largura: int = LARGURA_QUADRO) -> list[str]:
    if len(linhas) != ALTURA_QUADRO:
        raise ValueError(f"{nome}: esperado {ALTURA_QUADRO} linhas, obtido {len(linhas)}")
    for idx, linha in enumerate(linhas):
        if len(linha) != largura:
            raise ValueError(
                f"{nome} linha {idx}: esperado {largura} colunas, obtido {len(linha)}"
            )
        desconhecidos = set(linha) - PALETA.keys()
        if desconhecidos:
            raise ValueError(f"{nome} linha {idx}: cores inválidas {sorted(desconhecidos)}")
    return linhas


# ---------------------------------------------------------------------------
# Linha 0: PARADO (2 quadros — respiração sutil e cauda balançando)
# ---------------------------------------------------------------------------

_PARADO_0 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    ".................KK....KK.......",
    "................KOKK..KKOK......",
    "................KPOKKKKOPK......",
    "................KOODDDDOOK......",
    "....KK.........KLLOOODOOOK......",
    "...KOK.........KLOOOOOOOOOK.....",
    "...KDK........KLOOGEOOGEOOK.....",
    "....KOK.......KLOOHEOOHEOOK.....",
    ".....KOK......KOOOWWPPWWOOK.....",
    ".....KDK.......KOOOWWWWWOK......",
    "......KOK..KKKKKKKKOOWWWK.......",
    "......KOOOKOOODDOOOKKKKK........",
    ".......KOOODLOOODLOOWK..........",
    "........KOODLOOODLOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KDOOOOOOOOOOWK..........",
    ".........KDOOOOOOOOWK...........",
    ".........KOOOKKKKOOOK...........",
    ".........KOOKSSK.KOOKSSK........",
    ".........KOOKSSK.KOOKSSK........",
    ".........KWWKKK..KWWKKK.........",
    ".........KWWK....KWWK...........",
    ".........KKKK....KKKK...........",
    "................................",
    "................................",
]

_PARADO_1 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    ".................KK....KK.......",
    "................KOKK..KKOK......",
    "................KPOKKKKOPK......",
    ".....KK.........KOODDDDOOK......",
    "....KOK........KLLOOODOOOK......",
    "....KDK........KLOOOOOOOOOK.....",
    ".....KOK......KLOOGEOOGEOOK.....",
    ".....KDK......KLOOHEOOHEOOK.....",
    "......KOK.....KOOOWWPPWWOOK.....",
    "......KOOOKKKKKKOOOWWWWWOK......",
    ".......KOOOOODDOOOKOOWWWK.......",
    "........KOODLOOODLOOOKKK........",
    "........KOODLOOODLOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KDOOOOOOOOOOWK..........",
    ".........KDOOOOOOOOWK...........",
    ".........KOOOKKKKOOOK...........",
    ".........KOOKSSK.KOOKSSK........",
    ".........KOOKSSK.KOOKSSK........",
    ".........KWWKKK..KWWKKK.........",
    ".........KWWK....KWWK...........",
    ".........KKKK....KKKK...........",
    "................................",
    "................................",
]

# ---------------------------------------------------------------------------
# Linha 1: ANDANDO (4 quadros — ciclo completo de caminhada para a direita)
# ---------------------------------------------------------------------------

_ANDANDO_0 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "..................KK....KK......",
    ".................KOKK..KKOK.....",
    ".................KPOKKKKOPK.....",
    "...KK............KOODDDDOOK.....",
    "..KOK...........KLLOOODOOOK.....",
    "..KDK...........KLOOOOOOOOOK....",
    "...KOK.........KLOOGEOOGEOOK....",
    "....KOK........KLOOHEOOHEOOK....",
    ".....KOK.......KOOOWWPPWWOOK....",
    "......KDK.......KOOOWWWWWOK.....",
    "......KOOOKKKKKKKKOOOWWWK.......",
    ".......KOOOODDOOOOKKKKKK........",
    "........KOODLOOODLOOWK..........",
    "........KOODLOOODLOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KDOOOOOOOOOOWK..........",
    "........KKOOKKKKOOOKK...........",
    ".......KOOK..KSK..KOOK..........",
    "......KOOK....KSK..KOOK.........",
    "......KWWK....KSSK..KWWK........",
    ".....KWWK......KK....KWWK.......",
    ".....KWWK.............KWWK......",
    ".....KKKK.............KKKK......",
    "................................",
    "................................",
]

_ANDANDO_1 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "..................KK....KK......",
    ".................KOKK..KKOK.....",
    ".................KPOKKKKOPK.....",
    ".................KOODDDDOOK.....",
    "....KK..........KLLOOODOOOK.....",
    "...KOK..........KLOOOOOOOOOK....",
    "...KDK.........KLOOGEOOGEOOK....",
    "....KOK........KLOOHEOOHEOOK....",
    ".....KOK.......KOOOWWPPWWOOK....",
    ".....KDK........KOOOWWWWWOK.....",
    "......KOK..KKKKKKKKOOWWWK.......",
    "......KOOOKOOODDOOOKKKKK........",
    ".......KOOODLOOODLOOWK..........",
    "........KOODLOOODLOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KDOOOOOOOOOOWK..........",
    ".........KDOOOOOOOOWK...........",
    ".........KOOOKKKKOOOK...........",
    ".........KOOKSSK.KOOKSSK........",
    ".........KOOKSSK..KOOKSSK.......",
    "..........KWWKK...KWWKK.........",
    "..........KWWK....KWWK..........",
    "..........KWWK....KWWK..........",
    "..........KKKK....KKKK..........",
    "................................",
    "................................",
]

_ANDANDO_2 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "..................KK....KK......",
    ".................KOKK..KKOK.....",
    ".................KPOKKKKOPK.....",
    ".................KOODDDDOOK.....",
    ".....KK.........KLLOOODOOOK.....",
    "....KOK.........KLOOOOOOOOOK....",
    "....KDK........KLOOGEOOGEOOK....",
    ".....KOK.......KLOOHEOOHEOOK....",
    ".....KDK.......KOOOWWPPWWOOK....",
    "......KOK.......KOOOWWWWWOK.....",
    "......KOOOKKKKKKKKOOOWWWK.......",
    ".......KOOOODDOOOOKKKKKK........",
    "........KOODLOOODLOOWK..........",
    "........KOODLOOODLOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KDOOOOOOOOOOWK..........",
    ".........KKOOKKKKOOOK...........",
    "........KSKKOOK.KOOKKSK.........",
    ".......KSSK.KOOK.KOOKSSK........",
    ".......KK...KWWK..KWWKKK........",
    "............KWWK..KWWK..........",
    "...........KWWK....KWWK.........",
    "...........KKKK....KKKK.........",
    "................................",
    "................................",
]

_ANDANDO_3 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "..................KK....KK......",
    ".................KOKK..KKOK.....",
    ".................KPOKKKKOPK.....",
    "....KK...........KOODDDDOOK.....",
    "...KOK..........KLLOOODOOOK.....",
    "...KDK..........KLOOOOOOOOOK....",
    "....KOK........KLOOGEOOGEOOK....",
    ".....KOK.......KLOOHEOOHEOOK....",
    ".....KDK.......KOOOWWPPWWOOK....",
    "......KOK.......KOOOWWWWWOK.....",
    "......KOOOKKKKKKKKOOOWWWK.......",
    ".......KOOOODDOOOOKKKKKK........",
    "........KOODLOOODLOOWK..........",
    "........KOODLOOODLOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KOOOOOOOOOOOWWK.........",
    "........KDOOOOOOOOOOWK..........",
    ".........KDOOOOOOOOWK...........",
    ".........KOOOKKKKOOOK...........",
    ".........KSKKOOKKOOK............",
    ".........KSKKOOKKOOK............",
    "..........KKKWWKKWWK............",
    "............KWWKKWWK............",
    "............KWWKKWWK............",
    "............KKKKKKKK............",
    "................................",
    "................................",
]

# ---------------------------------------------------------------------------
# Linha 2: SENTADO (2 quadros — postura ereta, piscada sutil e cauda)
# ---------------------------------------------------------------------------

_SENTADO_0 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "..............KK....KK..........",
    ".............KOKK..KKOK.........",
    ".............KPOKKKKOPK.........",
    ".............KOODDDDOOK.........",
    "............KLLOOODOOOK.........",
    "............KLOOOOOOOOOK........",
    "...........KLOOGEOOGEOOK........",
    "...........KLOOHEOOHEOOK........",
    "...........KOOOWWPPWWOOK........",
    "............KOOOWWWWWOK.........",
    "...........KKKKKOOWWWK..........",
    "..........KOOODDOOOKK...........",
    ".........KOOODLOOOWWK...........",
    ".........KOOODLOOOWWWK..........",
    "........KOOOOOOOOOWWWK..........",
    "........KOOOOOOOOWWWWK..........",
    ".......KDOOOOOOOOWWWK...........",
    "....KKKKDOOOOOOOOWWWK...........",
    "...KOOOKDOOOOOOOOWWWK...........",
    "..KODK.KDOOOOOOOOWWK............",
    "..KOK..KDOOOOOOKOWWK............",
    "..KOK...KOOOOOKKWWWK............",
    "...KOK..KOOOOOKKWWWK............",
    "....KKKKKOOOWWKWWWWK............",
    "........KKKKKKKKKKKK............",
    "................................",
    "................................",
]

_SENTADO_1 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "..............KK....KK..........",
    ".............KOKK..KKOK.........",
    ".............KPOKKKKOPK.........",
    ".............KOODDDDOOK.........",
    "............KLLOOODOOOK.........",
    "............KLOOOOOOOOOK........",
    "...........KLOOOOOOOOOK.........",
    "...........KLOOKKOOOKKOK........",
    "...........KOOOWWPPWWOOK........",
    "............KOOOWWWWWOK.........",
    "...........KKKKKOOWWWK..........",
    "..........KOOODDOOOKK...........",
    ".........KOOODLOOOWWK...........",
    ".........KOOODLOOOWWWK..........",
    "........KOOOOOOOOOWWWK..........",
    "........KOOOOOOOOWWWWK..........",
    "...KK..KDOOOOOOOOWWWK...........",
    "..KOKKKKDOOOOOOOOWWWK...........",
    "..KDK..KDOOOOOOOOWWWK...........",
    "...KOK.KDOOOOOOOOWWK............",
    "...KOK.KDOOOOOOKOWWK............",
    "....KOK.KOOOOOKKWWWK............",
    ".....KKKKOOOOOKKWWWK............",
    "........KOOOWWKWWWWK............",
    "........KKKKKKKKKKKK............",
    "................................",
    "................................",
]

# ---------------------------------------------------------------------------
# Linha 3: DORMINDO (2 quadros — enroladinho com respiração e "zZ")
# ---------------------------------------------------------------------------

_DORMINDO_0 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "......................ZZZ.......",
    ".......................Z........",
    "......................ZZZ.......",
    "................................",
    "..................ZZ............",
    "...................Z............",
    ".............KKKKKKKK...........",
    "..........KKKOOODDOOOKKK........",
    "........KKOOODLOOODLOOOOKK......",
    ".......KOOOODLOOODLOOOOKKK......",
    "......KOOOOOOOOOOOOOOOKOPK......",
    ".....KDOOOOOOOOOOOOOOOKODK......",
    ".....KDOOOOOOOOOOOOLLOOOKK......",
    ".....KOOOKKKKKOOOOOOKKOOOK......",
    ".....KOOOKODDKOOOOWWPPWWOK......",
    "......KOOOKOKKOOOOWWWWWWOK......",
    ".......KOOOKKKOOOOOOWWWWK.......",
    "........KKKWWOOOOOOWWWKK........",
    "..........KKKKKKKKKKKK..........",
    "................................",
    "................................",
]

_DORMINDO_1 = [
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    "................................",
    ".......................ZZZ......",
    "........................Z.......",
    ".......................ZZZ......",
    "................................",
    "...................ZZ...........",
    "....................Z...........",
    "................................",
    "................................",
    "................................",
    "............KKKKKKKKK...........",
    ".........KKKOOODDOOOOKKK........",
    ".......KKOOODLOOODLOOOOOKK......",
    "......KOOOODLOOODLOOOOOKKK......",
    ".....KOOOOOOOOOOOOOOOOKOPK......",
    ".....KDOOOOOOOOOOOOOOOKODK......",
    ".....KDOOOOOOOOOOOOLLOOOKK......",
    ".....KOOOKKKKKOOOOOOKKOOOK......",
    ".....KOOOKODDKOOOOWWPPWWOK......",
    "......KOOOKOKKOOOOWWWWWWOK......",
    ".......KOOOKKKWWOOOWWWWKK.......",
    ".........KKKKKKKKKKKKKK.........",
    "................................",
    "................................",
]

# ---------------------------------------------------------------------------
# Linha 4: CAINDO (1 quadro — patas abertas, orelhas para trás, olhos arregalados)
# ---------------------------------------------------------------------------

_CAINDO_0 = [
    "................................",
    "................................",
    ".....KK.........................",
    "....KOK.........................",
    "....KDK.........................",
    ".....KOK.......KK.....KK........",
    ".....KDK......KOKK...KKOK.......",
    "......KOK.....KPOKKKKKOPK.......",
    "......KDK.....KOODDDDDOOK.......",
    ".......KOK...KLLOOODDOOOK.......",
    ".......KOOOKKKLOOOOOOOOOK.......",
    "........KOOOOKLOHHEOOHHEK.......",
    "........KOODLKLOHGEOHGEOK.......",
    ".........KOODKOOOWWPPWWOK.......",
    ".........KOOOKOOOWWKKWWOK.......",
    ".........KOOOOOKKOWWWWK.........",
    "........KOOOOOOOOOKKKK..........",
    ".......KOOODLOOOOOOOOK..........",
    "......KOOODLOOOOOOOOOOK.........",
    ".....KOOOKOOOOOOOOOKOOOK........",
    "....KWWKK.KOOOOOOOK.KWWKK.......",
    "...KWWK...KDOOOOOWK..KWWK.......",
    "...KKK....KDOOOOOWK...KKK.......",
    ".........KOOOKKOOOK.............",
    "........KOOOK..KOOOK............",
    ".......KWWKK....KKWWK...........",
    "......KWWK........KWWK..........",
    "......KKK..........KKK..........",
    "................................",
    "................................",
    "................................",
    "................................",
]

# ---------------------------------------------------------------------------
# Linha 5: ARRASTADO (1 quadro — segurado pelo cangote, corpo alongado e patas penduradas)
# ---------------------------------------------------------------------------

_ARRASTADO_0 = [
    "................................",
    "................................",
    "...........KK.....KK............",
    "..........KOKK...KKOK...........",
    "..........KPOKKKKKOPK...........",
    "..........KOODDDDDOOK...........",
    ".........KLLOOODDOOOK...........",
    ".........KLOOOOOOOOOK...........",
    "........KLOOHGEOHGEOOK..........",
    "........KLOOKEEOKEEOOK..........",
    "........KOOOWWPPWWOOOK..........",
    ".........KOOOWWWWWWOK...........",
    "..........KKKOOWWWKK............",
    "...........KOOODDOOK............",
    "..........KOOODLOOWWK...........",
    "..........KOOODLOOWWK...........",
    ".........KOOOOOOOWWWK...........",
    ".........KOOOOOOOWWWK...........",
    "........KWWKOOOOOWKWWK..........",
    "........KWWKDOOOOWKWWK..........",
    "........KKKKDOOOOWKKKK..........",
    ".........KDKDOOOOWK.............",
    "........KOK.KOOOOK..............",
    "........KDK.KOOOKK..............",
    ".........KOKKOOKOK..............",
    ".........KDK.KWKWWK.............",
    "..........KK.KWKWWK.............",
    ".............KWWKWK.............",
    ".............KKKWWK.............",
    "................KKK.............",
    "................................",
    "................................",
]

# ---------------------------------------------------------------------------
# Linha 6: CARINHO (2 quadros — sentado de olhos fechados, coração subindo)
# Usada quando o mouse fica parado em cima do pet por um tempo.
# ---------------------------------------------------------------------------

_CORACAO = [
    ".R.R.",
    "RRRRR",
    ".RRR.",
    "..R..",
]


def _com_coracao(base: list[str], topo: int, esquerda: int) -> list[str]:
    """Copia ``base`` desenhando o coração com o canto superior em (topo, esquerda)."""
    linhas = [list(linha) for linha in base]
    for dy, linha_coracao in enumerate(_CORACAO):
        for dx, codigo in enumerate(linha_coracao):
            if codigo != ".":
                linhas[topo + dy][esquerda + dx] = codigo
    return ["".join(linha) for linha in linhas]


_CARINHO_0 = _com_coracao(_SENTADO_1, topo=1, esquerda=24)
_CARINHO_1 = _com_coracao(_SENTADO_1, topo=0, esquerda=25)

ANIMACOES_LINHAS: list[tuple[str, list[list[str]]]] = [
    ("parado", [_PARADO_0, _PARADO_1]),
    ("andando", [_ANDANDO_0, _ANDANDO_1, _ANDANDO_2, _ANDANDO_3]),
    ("sentado", [_SENTADO_0, _SENTADO_1]),
    ("dormindo", [_DORMINDO_0, _DORMINDO_1]),
    ("caindo", [_CAINDO_0]),
    ("arrastado", [_ARRASTADO_0]),
    ("carinho", [_CARINHO_0, _CARINHO_1]),
]

# FPS e loop de cada animação, gravados no JSON de cada pet.
_PARAMETROS_ANIMACAO: dict[str, tuple[float, bool]] = {
    "parado": (2, True),
    "andando": (8, True),
    "sentado": (2, True),
    "dormindo": (1.5, True),
    "caindo": (4, True),
    "arrastado": (4, True),
    "carinho": (2.5, True),
}


# ---------------------------------------------------------------------------
# Raças (forma do corpo) e cores (paleta). Cada par raça+cor vira um pet em assets/<id>/
# ---------------------------------------------------------------------------

Cor = tuple[int, int, int, int]
Grade = list[str]

# Linhas das patas que a forma "pernas_curtas" remove (o resto desce 2 px).
_LINHAS_PERNAS = (25, 26)
_ANIMACOES_COM_PERNAS = {"parado", "andando", "sentado", "carinho"}
_COLUNAS_CORPO_LONGO = 8


def _base_orelhas(grade: Grade) -> tuple[int, int, int] | None:
    """(linha, coluna esquerda, coluna direita) da base das orelhas: 1ª linha com rosa ``P``."""
    base = next((i for i, linha in enumerate(grade) if "P" in linha), None)
    if base is None:
        return None
    linha = grade[base]
    c0 = linha.rfind("K", 0, linha.index("P"))
    c1 = linha.find("K", linha.rindex("P"))
    if c0 < 0 or c1 < 0:
        return None
    return base, c0, c1


# Orelhas caídas (4 colunas x 6 linhas), presas na lateral do topo da cabeça.
_ORELHA_ESQ = [".KKK", "KBBB", "KBBB", "KBBK", "KBBK", ".KK."]
_ORELHA_DIR = ["KKK.", "BBBK", "BBBK", "KBBK", "KBBK", ".KK."]


def _orelhas_caidas(nome: str, grade: Grade) -> Grade:
    """Tira as orelhas pontudas do gato e põe orelhas caídas de cachorro."""
    if nome == "dormindo":  # dormindo a orelha já fica deitada
        return grade
    achado = _base_orelhas(grade)
    if achado is None:
        return grade
    base, c0, c1 = achado
    largura = len(grade[0])
    linhas = [list(linha) for linha in grade]

    # Some com as pontas das orelhas e fecha o topo (cantos abertos = cabeça redonda).
    for r in range(max(0, base - 3), base):
        for c in range(max(0, c0 - 1), min(largura, c1 + 2)):
            linhas[r][c] = "."
    for c in range(c0 + 1, c1):
        linhas[base][c] = "K"
    # Sem as listras de gato na testa.
    for r in range(base + 1, min(len(linhas), base + 3)):
        for c in range(c0, c1 + 1):
            if linhas[r][c] == "D":
                linhas[r][c] = "O"

    for orelha, origem in ((_ORELHA_ESQ, c0 - 2), (_ORELHA_DIR, c1 - 1)):
        for dy, texto in enumerate(orelha):
            for dx, codigo in enumerate(texto):
                y, x = base + dy, origem + dx
                if codigo != "." and 0 <= y < len(linhas) and 0 <= x < largura:
                    linhas[y][x] = codigo
    return ["".join(linha) for linha in linhas]


def _pernas_curtas(nome: str, grade: Grade) -> Grade:
    """Encurta as patas (Munchkin, salsichinha): remove 2 linhas das pernas e desce o corpo."""
    if nome not in _ANIMACOES_COM_PERNAS:
        return grade
    vazia = "." * len(grade[0])
    restantes = [linha for i, linha in enumerate(grade) if i not in _LINHAS_PERNAS]
    return [vazia] * len(_LINHAS_PERNAS) + restantes


def _coluna_do_tronco(grade: Grade) -> int:
    """Escolhe uma coluna que corte só o tronco, para esticar o corpo sem deformar o resto.

    A coluna ideal tem um único trecho preenchido, com contorno (``K``) em cima e embaixo:
    passa pelo dorso e pela barriga sem pegar cabeça, rabo ou patas.
    """
    candidatas = []
    for c in range(7, 22):
        linhas_cheias = [r for r, linha in enumerate(grade) if linha[c] != "."]
        if len(linhas_cheias) < 5:
            continue
        topo, fim = linhas_cheias[0], linhas_cheias[-1]
        trecho_unico = fim - topo + 1 == len(linhas_cheias)
        miolo_de_pelo = sum(1 for r in range(topo + 1, fim) if grade[r][c] == "K") <= 1
        abaixo_da_cabeca = topo >= 15
        if (
            trecho_unico and miolo_de_pelo and abaixo_da_cabeca
            and grade[topo][c] == "K" and grade[fim][c] == "K"
        ):
            # Prefere trechos de altura de tronco e colunas perto do meio do corpo.
            candidatas.append((abs(len(linhas_cheias) - 9) + abs(c - 13) * 0.3, c))
    if candidatas:
        return min(candidatas)[1]

    return 14  # meio do tronco nos quadros em pé


# Sentado, no colo e caindo o corpo não fica deitado: esticar deformaria. Só ganham espaço à esquerda.
_SEM_ESTICAR = {"sentado", "carinho", "arrastado", "caindo"}


def _corpo_longo(nome: str, grade: Grade) -> Grade:
    """Estica o tronco na horizontal repetindo uma coluna do meio do corpo (salsichinha)."""
    extra = _COLUNAS_CORPO_LONGO
    if nome in _SEM_ESTICAR:
        return ["." * extra + linha for linha in grade]
    c = _coluna_do_tronco(grade)
    return [linha[:c] + linha[c] * extra + linha[c:] for linha in grade]


def _pontas_escuras(nome: str, grade: Grade) -> Grade:
    """Orelhas e patas na cor ``X`` (padrão "point" do siamês)."""
    linhas = [list(linha) for linha in grade]
    pelo = {"O", "L", "D"}
    achado = _base_orelhas(grade)
    if achado is not None and nome != "dormindo":
        base, c0, c1 = achado
        for r in range(max(0, base - 3), base + 1):
            for c in range(max(0, c0 - 1), min(len(linhas[0]), c1 + 2)):
                if linhas[r][c] in pelo:
                    linhas[r][c] = "X"
    com_pixel = [i for i, linha in enumerate(grade) if linha.strip(".")]
    if com_pixel and nome not in {"dormindo", "arrastado", "caindo"}:
        ultima = com_pixel[-1]
        for r in range(max(0, ultima - 2), ultima + 1):
            for c, codigo in enumerate(linhas[r]):
                if codigo in pelo | {"W", "S"}:
                    linhas[r][c] = "X"
    return ["".join(linha) for linha in linhas]


FORMAS: dict[str, Callable[[str, Grade], Grade]] = {
    "orelhas_caidas": _orelhas_caidas,
    "pernas_curtas": _pernas_curtas,
    "corpo_longo": _corpo_longo,
    "pontas_escuras": _pontas_escuras,
}


@dataclass(frozen=True)
class Raca:
    especie: str                     # "Gato", "Cachorro" (1º nível do menu)
    nome: str                        # 2º nível do menu
    formas: tuple[str, ...] = ()     # chaves de FORMAS, aplicadas em ordem
    zoom_base: int = 3               # 2 = pequeno, 3 = normal, 4 = grande
    velocidade: int = 24
    voz: str = "miau"
    duracoes: dict[str, tuple[float, float]] = field(default_factory=dict)
    cores_base: dict[str, Cor] = field(default_factory=dict)  # valem para todas as cores

    @property
    def largura_quadro(self) -> int:
        return LARGURA_QUADRO + (_COLUNAS_CORPO_LONGO if "corpo_longo" in self.formas else 0)


@dataclass(frozen=True)
class Variante:
    id: str
    raca: Raca
    cor: str                         # 3º nível do menu
    cores: dict[str, Cor] = field(default_factory=dict)

    @property
    def nome(self) -> str:
        return f"{self.raca.nome} ({self.cor})"


# --- Paletas reaproveitadas -------------------------------------------------

_GATO_PRETO = {"K": (14, 12, 18, 255), "O": (52, 50, 62, 255), "L": (84, 82, 98, 255),
               "D": (34, 32, 42, 255), "G": (240, 200, 70, 255)}
_GATO_CINZA = {"O": (146, 152, 166, 255), "L": (190, 196, 208, 255), "D": (96, 102, 118, 255),
               "G": (236, 176, 60, 255)}
_GATO_BRANCO = {"K": (92, 84, 96, 255), "O": (246, 242, 236, 255), "L": (255, 255, 255, 255),
                "D": (216, 208, 200, 255), "W": (255, 255, 255, 255), "S": (226, 220, 214, 255),
                "G": (92, 170, 236, 255)}
_GATO_CREME = {"O": (238, 214, 170, 255), "L": (250, 232, 200, 255), "D": (214, 182, 134, 255),
               "G": (200, 150, 60, 255)}

_CAO_CARAMELO = {"K": (46, 30, 22, 255), "O": (184, 124, 70, 255), "L": (214, 162, 104, 255),
                 "D": (156, 102, 58, 255), "W": (248, 236, 214, 255), "S": (222, 206, 182, 255),
                 "B": (92, 56, 34, 255)}
_CAO_PRETO_FOGO = {"K": (12, 10, 14, 255), "O": (46, 42, 50, 255), "L": (78, 74, 84, 255),
                   "D": (36, 32, 40, 255), "W": (190, 116, 60, 255), "S": (162, 96, 50, 255),
                   "B": (26, 22, 28, 255)}
_CAO_BRANCO = {"K": (92, 84, 88, 255), "O": (246, 242, 236, 255), "L": (255, 255, 255, 255),
               "D": (226, 218, 208, 255), "W": (255, 255, 255, 255), "S": (226, 220, 214, 255),
               "B": (214, 176, 140, 255)}
_CAO_CHOCOLATE = {"K": (34, 20, 14, 255), "O": (112, 66, 38, 255), "L": (144, 92, 58, 255),
                  "D": (92, 54, 30, 255), "W": (236, 214, 186, 255), "S": (206, 184, 158, 255),
                  "B": (66, 38, 22, 255)}
_CAO_CINZA = {"K": (36, 38, 46, 255), "O": (130, 136, 150, 255), "L": (170, 176, 190, 255),
              "D": (112, 118, 132, 255), "W": (240, 240, 244, 255), "S": (210, 212, 220, 255),
              "B": (78, 82, 96, 255)}
_CAO_VERMELHO = {"K": (52, 24, 14, 255), "O": (178, 86, 42, 255), "L": (206, 116, 64, 255),
                 "D": (156, 72, 34, 255), "W": (206, 124, 74, 255), "S": (186, 104, 58, 255),
                 "B": (124, 54, 26, 255)}
_CAO_CHOCOLATE_FOGO = {**_CAO_CHOCOLATE, "W": (200, 140, 88, 255), "S": (178, 120, 74, 255)}

_FOCINHO_CAO = {"P": (40, 28, 28, 255), "G": (92, 58, 34, 255)}

# --- Raças ------------------------------------------------------------------

GATO_SRD = Raca("Gato", "Sem raça definida")
SIAMES = Raca("Gato", "Siamês", formas=("pontas_escuras",), velocidade=22,
              duracoes={"sentado": (6, 16)})
MAINE_COON = Raca("Gato", "Maine Coon", zoom_base=4, velocidade=20,
                  duracoes={"dormindo": (30, 80), "sentado": (6, 14)})
MUNCHKIN = Raca("Gato", "Munchkin", formas=("pernas_curtas",), velocidade=18)

VIRA_LATA = Raca("Cachorro", "Vira-lata", formas=("orelhas_caidas",), velocidade=34, voz="au",
                 duracoes={"andando": (4, 12), "dormindo": (15, 45), "sentado": (3, 9)},
                 cores_base=_FOCINHO_CAO)
SALSICHINHA = Raca("Cachorro", "Salsichinha", formas=("orelhas_caidas", "pernas_curtas", "corpo_longo"),
                   velocidade=26, voz="au",
                   duracoes={"andando": (4, 12), "dormindo": (20, 60), "sentado": (3, 9)},
                   cores_base=_FOCINHO_CAO)
LABRADOR = Raca("Cachorro", "Labrador", formas=("orelhas_caidas",), zoom_base=4, velocidade=36,
                voz="au", duracoes={"andando": (4, 12), "dormindo": (15, 45), "sentado": (3, 9)},
                cores_base=_FOCINHO_CAO)
# Pinscher: desenhado a partir da Capitu, em tools/gerar_pinscher.py.

# Ordem = ordem do menu. Ids antigos (gato, pretinho, cachorro...) mantidos para não perder a escolha salva.
VARIANTES: tuple[Variante, ...] = (
    Variante("gato", GATO_SRD, "Laranja"),
    Variante("pretinho", GATO_SRD, "Preto", _GATO_PRETO),
    Variante("cinzento", GATO_SRD, "Cinza", _GATO_CINZA),
    Variante("floquinho", GATO_SRD, "Branco", _GATO_BRANCO),

    Variante("siames", SIAMES, "Seal point (marrom)", {
        "O": (236, 222, 196, 255), "L": (250, 242, 226, 255), "D": (222, 206, 178, 255),
        "S": (208, 194, 172, 255), "W": (250, 246, 236, 255), "X": (84, 58, 44, 255),
        "G": (92, 162, 232, 255)}),
    Variante("siames_blue", SIAMES, "Blue point (azulado)", {
        "O": (232, 232, 236, 255), "L": (246, 246, 250, 255), "D": (216, 216, 224, 255),
        "S": (210, 210, 218, 255), "W": (250, 250, 252, 255), "X": (108, 116, 140, 255),
        "G": (92, 162, 232, 255)}),

    Variante("mainecoon_marrom", MAINE_COON, "Marrom rajado", {
        "O": (150, 108, 68, 255), "L": (188, 146, 100, 255), "D": (82, 56, 34, 255),
        "G": (196, 170, 60, 255)}),
    Variante("mainecoon_cinza", MAINE_COON, "Cinza rajado", {
        "O": (140, 140, 148, 255), "L": (182, 182, 190, 255), "D": (76, 76, 86, 255),
        "G": (196, 170, 60, 255)}),
    Variante("mainecoon_ruivo", MAINE_COON, "Ruivo", {
        "O": (214, 120, 54, 255), "L": (238, 160, 94, 255), "D": (158, 72, 26, 255)}),

    Variante("munchkin_laranja", MUNCHKIN, "Laranja"),
    Variante("munchkin_cinza", MUNCHKIN, "Cinza", _GATO_CINZA),
    Variante("munchkin_creme", MUNCHKIN, "Creme", _GATO_CREME),

    Variante("cachorro", VIRA_LATA, "Caramelo", _CAO_CARAMELO),
    Variante("cachorro_preto", VIRA_LATA, "Preto", _CAO_PRETO_FOGO),
    Variante("cachorro_branco", VIRA_LATA, "Branco", _CAO_BRANCO),
    Variante("cachorro_chocolate", VIRA_LATA, "Chocolate", _CAO_CHOCOLATE),
    Variante("cachorro_cinza", VIRA_LATA, "Cinza", _CAO_CINZA),

    Variante("salsicha_vermelho", SALSICHINHA, "Vermelho", _CAO_VERMELHO),
    Variante("salsicha_preto", SALSICHINHA, "Preto e fogo", _CAO_PRETO_FOGO),
    Variante("salsicha_chocolate", SALSICHINHA, "Chocolate", _CAO_CHOCOLATE_FOGO),

    Variante("labrador_amarelo", LABRADOR, "Amarelo", {
        "K": (70, 50, 34, 255), "O": (232, 196, 130, 255), "L": (244, 216, 160, 255),
        "D": (222, 184, 118, 255), "W": (246, 226, 186, 255), "S": (230, 206, 160, 255),
        "B": (206, 164, 98, 255)}),
    Variante("labrador_preto", LABRADOR, "Preto", {
        "K": (8, 8, 10, 255), "O": (40, 40, 44, 255), "L": (72, 72, 80, 255),
        "D": (36, 36, 40, 255), "W": (52, 52, 58, 255), "S": (46, 46, 52, 255),
        "B": (28, 28, 32, 255)}),
    Variante("labrador_chocolate", LABRADOR, "Chocolate", {
        "K": (36, 22, 14, 255), "O": (110, 68, 40, 255), "L": (140, 92, 58, 255),
        "D": (104, 64, 38, 255), "W": (126, 82, 50, 255), "S": (116, 74, 44, 255),
        "B": (84, 50, 28, 255)}),

)

_DURACOES_PADRAO: dict[str, tuple[float, float]] = {
    "parado": (1, 3),
    "andando": (3, 10),
    "sentado": (4, 12),
    "dormindo": (20, 60),
}

_PROXIMOS: dict[str, dict[str, int]] = {
    "parado": {"andando": 5, "sentado": 3},
    "andando": {"parado": 4, "sentado": 2, "andando": 4},
    "sentado": {"parado": 3, "dormindo": 2},
    "dormindo": {"sentado": 1},
}


def _bloco_png(tipo: bytes, dados: bytes) -> bytes:
    crc = zlib.crc32(tipo + dados) & 0xFFFFFFFF
    return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", crc)


def codificar_png_rgba(largura: int, altura: int, pixels: bytes) -> bytes:
    """Codifica um buffer RGBA (row-major, 4 bytes/px) em PNG 8-bit válido."""
    esperado = largura * altura * 4
    if len(pixels) != esperado:
        raise ValueError(f"esperado {esperado} bytes de pixels, obtido {len(pixels)}")

    stride = largura * 4
    bruto = bytearray()
    for y in range(altura):
        bruto.append(0)  # filtro PNG None
        inicio = y * stride
        bruto.extend(pixels[inicio : inicio + stride])

    ihdr = struct.pack(">IIBBBBB", largura, altura, 8, 6, 0, 0, 0)
    comprimido = zlib.compress(bytes(bruto), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _bloco_png(b"IHDR", ihdr)
        + _bloco_png(b"IDAT", comprimido)
        + _bloco_png(b"IEND", b"")
    )





def _quadros_da_raca(raca: Raca) -> list[tuple[str, list[Grade]]]:
    """Aplica as formas da raça a todos os quadros do gato base."""
    resultado = []
    for nome, quadros in ANIMACOES_LINHAS:
        novos = []
        for indice, grade in enumerate(quadros):
            _validar_quadro(f"{nome}[{indice}]", grade)
            for forma in raca.formas:
                grade = FORMAS[forma](nome, grade)
            novos.append(_validar_quadro(f"{raca.nome}/{nome}[{indice}]", grade, raca.largura_quadro))
        resultado.append((nome, novos))
    return resultado


def montar_folha(variante: Variante | None = None) -> tuple[int, int, bytes]:
    """Monta a grade RGBA com todas as animações na forma da raça e na paleta da cor."""
    variante = variante or VARIANTES[0]
    raca = variante.raca
    paleta = {**PALETA, **raca.cores_base, **variante.cores}
    largura_quadro = raca.largura_quadro
    linhas_animacoes = _quadros_da_raca(raca)

    colunas = max(len(quadros) for _, quadros in linhas_animacoes)
    largura_total = colunas * largura_quadro
    altura_total = len(linhas_animacoes) * ALTURA_QUADRO
    buffer = bytearray(largura_total * altura_total * 4)

    for indice_linha, (_nome, quadros) in enumerate(linhas_animacoes):
        for indice_coluna, grade in enumerate(quadros):
            origem_x = indice_coluna * largura_quadro
            origem_y = indice_linha * ALTURA_QUADRO
            for y, linha_texto in enumerate(grade):
                base_linha = ((origem_y + y) * largura_total + origem_x) * 4
                for x, codigo in enumerate(linha_texto):
                    r, g, b, a = paleta[codigo]
                    if a == 0:
                        continue
                    pos = base_linha + x * 4
                    buffer[pos : pos + 4] = bytes((r, g, b, a))

    return largura_total, altura_total, bytes(buffer)


def gerar_folha(destino: Path, variante: Variante | None = None) -> tuple[int, int]:
    """Gera e grava o arquivo PNG da folha de sprites em ``destino``."""
    largura, altura, pixels = montar_folha(variante)
    png = codificar_png_rgba(largura, altura, pixels)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(png)
    return largura, altura


def gerar_folha_gato(destino: Path) -> tuple[int, int]:
    """Compatibilidade: gera a folha do gato laranja original."""
    return gerar_folha(destino)


def definicao_json(variante: Variante, ordem: int = 0) -> dict:
    """Monta o ``<id>.json`` de uma variante, alinhado com a folha gerada."""
    raca = variante.raca
    animacoes = {}
    for indice, (nome, quadros) in enumerate(ANIMACOES_LINHAS):
        fps, loop = _PARAMETROS_ANIMACAO[nome]
        animacoes[nome] = {"linha": indice, "quadros": len(quadros), "fps": fps, "loop": loop}

    comportamento = {}
    for estado, proximos in _PROXIMOS.items():
        minimo, maximo = raca.duracoes.get(estado, _DURACOES_PADRAO[estado])
        comportamento[estado] = {"duracao": [minimo, maximo], "proximos": dict(proximos)}

    return {
        "versao": 1,
        "id": variante.id,
        "nome": variante.nome,
        "especie": raca.especie,
        "raca": raca.nome,
        "cor": variante.cor,
        "ordem": ordem,
        "voz": raca.voz,
        "folha": f"{variante.id}.png",
        "quadro": {"largura": raca.largura_quadro, "altura": ALTURA_QUADRO},
        "direcao_arte": "direita",
        "margem_pe": MARGEM_PE,
        "zoom_base": raca.zoom_base,
        "velocidade": raca.velocidade,
        "animacoes": animacoes,
        "comportamento": comportamento,
    }


def gerar_todos(pasta_assets: Path) -> list[Path]:
    """Gera folha PNG e JSON de todas as variantes em ``pasta_assets/<id>/``."""
    ids = [v.id for v in VARIANTES]
    if len(ids) != len(set(ids)):
        raise ValueError("ids de variantes repetidos")
    gerados = []
    for ordem, variante in enumerate(VARIANTES):
        pasta = pasta_assets / variante.id
        gerar_folha(pasta / f"{variante.id}.png", variante)
        arquivo_json = pasta / f"{variante.id}.json"
        arquivo_json.write_text(
            json.dumps(definicao_json(variante, ordem), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        gerados.append(pasta)
    return gerados


def main(argv: list[str] | None = None) -> int:
    raiz = Path(__file__).resolve().parent.parent
    padrao = raiz / "assets"

    parser = argparse.ArgumentParser(
        description="Gera as folhas de sprites (e os JSON) de todos os pets: espécie ▸ raça ▸ cor."
    )
    parser.add_argument(
        "-o",
        "--assets",
        type=Path,
        default=padrao,
        help=f"pasta assets de saída (padrão: {padrao})",
    )
    args = parser.parse_args(argv)
    pastas = gerar_todos(args.assets)
    print(f"{len(pastas)} pets gerados em {args.assets}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
