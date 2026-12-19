"""Gera os sons do app (vozes dos bichos e sininhos) por síntese, só com a stdlib.

Uso:
  python tools/gerar_sons.py
"""

from __future__ import annotations

import argparse
import math
import random
import struct
import wave
from collections.abc import Callable
from pathlib import Path

TAXA = 22050


def _envelope(t: float, duracao: float, ataque: float, queda: float) -> float:
    return min(1.0, t / ataque) * min(1.0, max(0.0, duracao - t) / queda)


def _voz(duracao: float, tom: Callable[[float], float], formantes: Callable[[float], list[tuple[float, float, float]]],
         *, ataque: float, queda: float, sopro: float, semente: int = 1) -> list[float]:
    """Soma de harmônicos de ``tom(t)``, com mais força perto dos formantes (Hz, largura, ganho)."""
    rng = random.Random(semente)
    fase, saida, ruido = 0.0, [], 0.0
    for i in range(int(duracao * TAXA)):
        t = i / TAXA
        f0 = tom(t / duracao)
        fase += 2 * math.pi * f0 / TAXA
        fs = formantes(t / duracao)
        valor = 0.0
        for h in range(1, 26):
            f = f0 * h
            if f > TAXA / 2.2:
                break
            ganho = sum(g * math.exp(-(((f - c) / larg) ** 2)) for c, larg, g in fs) + 0.03
            valor += ganho / math.sqrt(h) * math.sin(fase * h)
        ruido = 0.6 * ruido + 0.4 * rng.uniform(-1, 1)
        saida.append((valor + sopro * ruido) * _envelope(t, duracao, ataque, queda))
    return saida


def _silencio(segundos: float) -> list[float]:
    return [0.0] * int(segundos * TAXA)


def latido() -> list[float]:
    def um(duracao: float, agudo: float, semente: int) -> list[float]:
        return _voz(
            duracao,
            lambda p: agudo * (0.75 + 0.6 * math.sin(math.pi * min(1.0, p * 1.4)) * (1 - 0.5 * p)),
            lambda p: [(650 + 250 * math.sin(math.pi * p), 260, 1.0), (1400, 350, 0.6), (2600, 500, 0.2)],
            ataque=0.008, queda=0.09, sopro=0.5, semente=semente,
        )
    return um(0.17, 330, 1) + _silencio(0.11) + um(0.19, 350, 2)


def miado() -> list[float]:
    return _voz(
        0.75,
        lambda p: 430 + 330 * math.sin(math.pi * min(1.0, p * 1.15)) ** 1.2 - 60 * p,
        lambda p: [(500 + 750 * math.sin(math.pi * p), 320, 1.0), (2300 - 500 * p, 450, 0.45), (3600, 600, 0.12)],
        ataque=0.07, queda=0.28, sopro=0.05,
    )


def _assobio(duracao: float, tom: Callable[[float], float], *, brilho: float = 0.2, sopro: float = 0.04,
             semente: int = 1) -> list[float]:
    """Som agudo e limpo (aves e roedores): fundamental, um pouco do 2º harmônico e sopro."""
    rng, fase, saida = random.Random(semente), 0.0, []
    for i in range(int(duracao * TAXA)):
        t = i / TAXA
        fase += 2 * math.pi * tom(t / duracao) / TAXA
        valor = math.sin(fase) + brilho * math.sin(2 * fase) + sopro * rng.uniform(-1, 1)
        saida.append(valor * _envelope(t, duracao, 0.012, duracao * 0.45))
    return saida


def _arco(base: float, sobe: float) -> Callable[[float], float]:
    return lambda p: base + sobe * math.sin(math.pi * p)


def coelho() -> list[float]:  # fungadinhas
    def uma(semente: int) -> list[float]:
        rng, ant, saida = random.Random(semente), 0.0, []
        for i in range(int(0.07 * TAXA)):
            ruido = rng.uniform(-1, 1)
            saida.append((ruido - 0.7 * ant) * _envelope(i / TAXA, 0.07, 0.02, 0.045))
            ant = ruido
        return saida
    return uma(1) + _silencio(0.07) + uma(2) + _silencio(0.05) + uma(3)


def hamster() -> list[float]:
    return _assobio(0.07, _arco(2300, 700)) + _silencio(0.05) + _assobio(0.09, _arco(2500, 800), semente=2)


def porquinho() -> list[float]:  # "cuí, cuí": sobe no fim
    um = _assobio(0.24, lambda p: 900 + 1500 * p**2, brilho=0.5)
    return um + _silencio(0.07) + um


def capivara() -> list[float]:  # estalinhos graves e um assobio
    estalo = _voz(0.05, lambda p: 190 - 50 * p, lambda _p: [(500, 250, 1.0), (1200, 300, 0.4)],
                  ataque=0.004, queda=0.03, sopro=0.3)
    return (estalo + _silencio(0.06)) * 3 + _assobio(0.22, _arco(1100, 350), brilho=0.3)


def pato() -> list[float]:
    def um(tom: float, semente: int) -> list[float]:
        return _voz(0.2, lambda p: tom * (1.1 - 0.3 * p), lambda _p: [(1150, 260, 1.0), (2300, 380, 0.7), (3300, 400, 0.3)],
                    ataque=0.01, queda=0.07, sopro=0.25, semente=semente)
    return um(230, 1) + _silencio(0.08) + um(215, 2)


def patinho() -> list[float]:
    um = _assobio(0.1, lambda p: 3100 - 900 * abs(p - 0.35), brilho=0.15)
    return um + _silencio(0.07) + um + _silencio(0.05) + um


def papagaio() -> list[float]:  # dois "crós" e um assobio
    cro = _voz(0.16, lambda p: 420 + 160 * math.sin(math.pi * p) + 35 * math.sin(p * 60),
               lambda p: [(1300 + 500 * p, 350, 1.0), (2800, 450, 0.6)], ataque=0.015, queda=0.06, sopro=0.4)
    return cro + _silencio(0.06) + cro + _silencio(0.06) + _assobio(0.2, lambda p: 1500 + 900 * p)


def arara() -> list[float]:
    return _voz(0.5, lambda p: 520 + 130 * math.sin(math.pi * p) + 45 * math.sin(p * 130),
                lambda p: [(1500 + 300 * math.sin(math.pi * p), 400, 1.0), (3000, 600, 0.8)],
                ataque=0.03, queda=0.15, sopro=0.6)


def calopsita() -> list[float]:  # "fiu-fiu"
    return _assobio(0.2, lambda p: 1700 + 1100 * p) + _silencio(0.06) + _assobio(0.3, lambda p: 2500 - 1000 * p)


def jabuti() -> list[float]:
    return _voz(0.45, lambda p: 150 - 35 * p, lambda p: [(380 + 120 * p, 180, 1.0), (900, 250, 0.3)],
                ataque=0.08, queda=0.2, sopro=0.25)


def raposa() -> list[float]:
    def um(tom: float, semente: int) -> list[float]:
        return _voz(0.12, lambda p: tom + 380 * math.sin(math.pi * p), lambda _p: [(1300, 400, 1.0), (2700, 500, 0.5)],
                    ataque=0.008, queda=0.06, sopro=0.3, semente=semente)
    return um(620, 1) + _silencio(0.07) + um(680, 2) + _silencio(0.07) + um(640, 3)


def _sino(notas: list[tuple[float, float]], duracao: float) -> list[float]:
    """Notas (início em s, frequência) com parciais de sininho."""
    saida = [0.0] * int(duracao * TAXA)
    for inicio, freq in notas:
        for i in range(int(inicio * TAXA), len(saida)):
            t = i / TAXA - inicio
            saida[i] += min(1.0, t / 0.004) * sum(
                g * math.exp(-t * q) * math.sin(2 * math.pi * freq * m * t)
                for m, g, q in ((1, 1.0, 3.5), (2.76, 0.35, 6.0), (5.4, 0.15, 11.0))
            )
    cauda = int(0.15 * TAXA)
    for i in range(cauda):
        saida[-1 - i] *= i / cauda
    return saida


def sininho_pausa() -> list[float]:  # subindo: hora de descansar
    return _sino([(0.0, 659.3), (0.16, 784.0), (0.32, 1046.5)], 1.6)


def sininho_foco() -> list[float]:  # descendo: de volta ao foco
    return _sino([(0.0, 784.0), (0.2, 587.3)], 1.4)


SONS = {
    "latido": latido,
    "miado": miado,
    "coelho": coelho,
    "hamster": hamster,
    "porquinho": porquinho,
    "capivara": capivara,
    "pato": pato,
    "patinho": patinho,
    "papagaio": papagaio,
    "arara": arara,
    "calopsita": calopsita,
    "jabuti": jabuti,
    "raposa": raposa,
    "sininho_pausa": sininho_pausa,
    "sininho_foco": sininho_foco,
}


def gravar(caminho: Path, amostras: list[float]) -> None:
    pico = max(abs(a) for a in amostras) or 1.0
    with wave.open(str(caminho), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes(b"".join(struct.pack("<h", int(a / pico * 0.85 * 32767)) for a in amostras))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--assets", type=Path, default=Path(__file__).resolve().parent.parent / "assets")
    args = ap.parse_args(argv)
    pasta = args.assets / "sons"
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, gerar in SONS.items():
        gravar(pasta / f"{nome}.wav", gerar())
        print(f"{pasta / nome}.wav")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
