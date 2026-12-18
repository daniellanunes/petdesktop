"""Gera o Pinscher a partir do desenho da Capitu (tools/gerar_capitu.py).

A Capitu já tem corpo de cachorro esguio, pernas finas e focinho comprido. O pinscher
muda o que o diferencia dela:
  - orelhas sempre em pé (menos correndo e dormindo);
  - rabo cotó;
  - sem a coleirinha;
  - focinho, peito e "meias" das patas cor de fogo (no preto e fogo);
  - tamanho pequeno (zoom 2).

Não altera o gerador da Capitu: só troca as cores e ajusta as poses antes de desenhar.

Uso:
  python tools/gerar_pinscher.py
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gerar_capitu as capitu  # noqa: E402

# Cores sobrepostas às da Capitu. "W" (peito), "G"/"g" (focinho) e "F" (patas) = fogo.
_PRETO_E_FOGO = {
    "B": (34, 30, 38, 255), "D": (18, 16, 22, 255), "L": (78, 74, 92, 255), "H": (112, 110, 132, 255),
    "K": (96, 88, 104, 255),
    "W": (196, 116, 56, 255), "G": (204, 124, 62, 255), "g": (160, 92, 44, 255),
    "E": (110, 62, 30, 255), "e": (52, 30, 18, 255),
    "R": (34, 30, 38, 255), "r": (34, 30, 38, 255),
}
_VERMELHO = {
    "B": (170, 76, 36, 255), "D": (128, 54, 24, 255), "L": (200, 106, 60, 255), "H": (224, 138, 86, 255),
    "K": (64, 28, 14, 255),
    "W": (196, 98, 52, 255), "G": (186, 92, 48, 255), "g": (150, 66, 32, 255),
    "E": (74, 40, 20, 255), "e": (36, 20, 10, 255),
    "R": (170, 76, 36, 255), "r": (170, 76, 36, 255),
}

VARIANTES = (
    ("pinscher_preto", "Preto e fogo", _PRETO_E_FOGO, True, 100),
    ("pinscher_vermelho", "Vermelho", _VERMELHO, False, 101),
)

_ALTURA_MEIAS = 3  # linhas de baixo das patas que ficam cor de fogo


def _ajustar_pose(pose: capitu.Pose) -> capitu.Pose:
    orelhas = pose.orelhas if pose.orelhas in ("pra_tras", "caidas") else "alerta"
    if pose.orelhas == "caidas" and pose.patas_deitada == []:
        orelhas = "alerta"  # caídas só dormindo (deitado); no colo ficam em pé
    cauda = pose.cauda[:2] if len(pose.cauda) > 2 else pose.cauda  # rabo cotó
    return replace(pose, orelhas=orelhas, cauda=cauda)


def _desenhar(pose: capitu.Pose, meias: bool):
    tela = _desenhar_original(_ajustar_pose(pose))
    if meias and not pose.patas_deitada:
        for y in range(capitu.CHAO - _ALTURA_MEIAS + 1, capitu.CHAO + 1):
            for x in range(capitu.Q):
                if tela.p[y][x] in ("B", "D"):
                    tela.p[y][x] = "W"
    return tela


_desenhar_original = capitu.desenhar


def gerar(pasta_assets: Path) -> list[Path]:
    cores_originais = dict(capitu.CORES)
    gerados = []
    try:
        for pet_id, cor, paleta, meias, ordem in VARIANTES:
            capitu.CORES.clear()
            capitu.CORES.update({**cores_originais, **paleta})
            capitu.desenhar = lambda pose, m=meias: _desenhar(pose, m)
            larg, alt, px = capitu.montar_folha()

            pasta = pasta_assets / pet_id
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / f"{pet_id}.png").write_bytes(capitu.png_rgba(larg, alt, px))
            definicao = capitu.definicao()
            definicao.update({
                "id": pet_id,
                "nome": f"Pinscher ({cor})",
                "raca": "Pinscher",
                "cor": cor,
                "ordem": ordem,
                "folha": f"{pet_id}.png",
                "zoom_base": 2,
                "velocidade": 42,
            })
            definicao["comportamento"]["parado"]["duracao"] = [0.5, 2]
            definicao["comportamento"]["sentado"]["duracao"] = [2, 6]
            definicao["comportamento"]["dormindo"]["duracao"] = [10, 30]
            (pasta / f"{pet_id}.json").write_text(
                json.dumps(definicao, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            gerados.append(pasta)
    finally:
        capitu.CORES.clear()
        capitu.CORES.update(cores_originais)
        capitu.desenhar = _desenhar_original
    return gerados


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--assets", type=Path, default=Path(__file__).resolve().parent.parent / "assets")
    args = ap.parse_args(argv)
    for pasta in gerar(args.assets):
        print(f"Pinscher gerado em {pasta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
