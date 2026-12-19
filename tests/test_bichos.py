"""Os bichos gerados por tools/gerar_bichos.py: definição, voz e desenho."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QImage

from pet_desktop.sons import som_da_voz
from pet_desktop.sprites import DefinicaoPet, listar_pets

ASSETS = Path(__file__).resolve().parent.parent / "assets"
PETS = listar_pets(ASSETS, ignorar_invalidos=False)
NOVOS = [p for p in PETS if p.especie not in ("Gato", "Cachorro", "Pokémon")]


def test_especies_novas() -> None:
    assert {p.especie for p in NOVOS} == {
        "Ave", "Capivara", "Coelho", "Hamster", "Jabuti", "Pato", "Porquinho-da-índia", "Raposa",
    }


@pytest.mark.parametrize("pet", PETS, ids=lambda p: p.id)
def test_toda_voz_tem_som_proprio(pet: DefinicaoPet) -> None:
    som = som_da_voz(pet.voz, pet.som)
    assert (ASSETS / "sons" / f"{som}.wav").is_file()
    assert (som == "latido") == (pet.especie == "Cachorro")
    assert (som == "miado") == (pet.especie == "Gato")


@pytest.mark.parametrize("pet", NOVOS, ids=lambda p: p.id)
def test_quadros_desenhados_e_sem_corte(pet: DefinicaoPet) -> None:
    folha = QImage(str(ASSETS / pet.id / f"{pet.id}.png"))
    for nome, anim in pet.animacoes.items():
        for q in range(anim.quadros):
            x0, y0 = q * 32, anim.linha * 32
            def cheios(pontos: list[tuple[int, int]]) -> int:
                return sum(folha.pixelColor(x0 + x, y0 + y).alpha() > 0 for x, y in pontos)  # noqa: B023
            assert cheios([(x, y) for x in range(32) for y in range(32)]) > 120, (nome, q)
            # encostar de leve na borda pode; corpo cortado, não
            for borda in ([(x, 0) for x in range(32)], [(0, y) for y in range(32)], [(31, y) for y in range(32)]):
                assert cheios(borda) <= 5, (nome, q, borda[0])
