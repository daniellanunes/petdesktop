"""Sons dos pets não cortam avisos, e o poder no ar não congela a queda."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pet_desktop import sons as mod_sons
from pet_desktop.poderes import DefinicaoPoder
from pet_desktop.sons import Sons
from tests.test_assistente import cena  # noqa: F401 - fixture

ASSETS = Path(__file__).resolve().parent.parent / "assets"


@pytest.fixture()
def sons(monkeypatch):
    s = Sons(ASSETS / "sons", ambiente=True)
    s.tocados = []
    s.agora = 100.0
    monkeypatch.setattr(s, "_tocar", lambda nome: s.tocados.append(nome) or True)
    monkeypatch.setattr(mod_sons.time, "monotonic", lambda: s.agora)
    return s


def test_som_de_pet_espera_o_aviso_terminar(sons):
    assert sons.tocar("sininho_pausa")  # dura 1,6 s
    sons.agora += 1.0
    assert not sons.tocar_ambiente("pato")
    sons.agora += 1.0
    assert sons.tocar_ambiente("pato")
    assert sons.tocar("miado")  # um aviso sempre passa na frente
    assert sons.tocados == ["sininho_pausa", "pato", "miado"]


def test_por_padrao_o_pet_so_faz_som_nos_avisos(sons):
    assert Sons(ASSETS / "sons").ambiente is False
    sons.ambiente = False
    assert not sons.tocar_ambiente("pato")
    assert sons.tocar("miado")


def test_opcao_aparece_na_janela_e_fica_salva(cena):  # noqa: F811
    from pet_desktop.janela_config import JanelaConfig

    janela = JanelaConfig(cena.a)
    assert not janela.sons_dos_pets.isChecked()
    janela.sons_dos_pets.setChecked(True)
    janela.accept()
    assert cena.a.sons.ambiente is True
    assert cena.app.settings.value("som_pets_sempre") is True
    janela.deleteLater()


def test_pet_com_som_proprio_avisa_com_ele_no_foco_e_no_lembrete(cena):  # noqa: F811
    pet = cena.app.selecionado
    pet.definicao = replace(pet.definicao, som="raposa")
    cena.a.iniciar_foco(25, 5)
    cena.a._tocar_voz()
    assert cena.sons == ["raposa", "raposa"]


def test_usar_poder_no_ar_nao_congela_a_queda(cena):  # noqa: F811
    pet = cena.app.selecionado
    pet.definicao = replace(pet.definicao, poder=DefinicaoPoder.de_dict({"nome": "Teste", "tipo": "Fogo"}))
    for _ in range(300):  # espera pousar
        pet.tick(0.03)
    assert pet.movimento.no_chao
    assert pet.movimento.pular(0.0, -4.0 * pet.sprites.altura)
    pet.tick(0.03)
    antes = pet.movimento.y
    assert pet.usar_poder()
    for _ in range(5):
        pet.tick(0.03)
    assert pet.movimento.y != antes
    for _ in range(100):
        pet.tick(0.03)
    assert pet.movimento.no_chao
