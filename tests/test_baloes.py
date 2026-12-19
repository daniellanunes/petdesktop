"""Nenhuma fala pode ser cortada: o balão cresce com o texto."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QRect, Qt

from pet_desktop.janela_aviso import JanelaAviso, JanelaFala

TELA = QRect(0, 0, 1920, 1080)
TEXTOS = [
    "♥",
    "auau! ♥",
    "essa eu não consegui fechar…",
    "Ligar para o cliente e confirmar a reunião de amanhã às 14h30, sem esquecer de levar o contrato assinado",
    "https://exemplo.com/" + "a" * 100,
    "W" * 120,
    "linha curta\numa segunda linha bem mais comprida do que a primeira, para quebrar",
]


def _cabe(medida, texto: str, largura: int, altura: int) -> bool:
    ret = medida.boundingRect(QRect(0, 0, largura, 10_000), int(Qt.TextFlag.TextWordWrap), texto)
    return ret.width() <= largura and ret.height() <= altura


@pytest.mark.parametrize("escala", [1.0, 1.25, 1.5, 2.0])
@pytest.mark.parametrize("texto", TEXTOS)
def test_texto_inteiro_cabe(qapp, texto, escala):
    fala = JanelaFala()
    fala.mostrar(texto, escala)
    assert _cabe(fala.fontMetrics(), fala.texto, fala.width() - round(20 * escala), fala.height() - round(9 * escala))
    assert fala.texto.replace("\u200b", "") == texto

    aviso = JanelaAviso()
    aviso.mostrar(texto, [("feito", "Feito"), ("adiar", "Adiar 10 min")], escala)
    rotulo = aviso._texto
    assert _cabe(rotulo.fontMetrics(), rotulo.text(), rotulo.width(), rotulo.height())
    assert aviso.rect().contains(rotulo.geometry())
    aviso.hide()


def test_mesmo_texto_em_outra_escala_recalcula(qapp):
    aviso = JanelaAviso()
    aviso.mostrar("Bora beber água!", [("feito", "Feito")], 1.0)
    antes = aviso.width()
    aviso.mostrar("Bora beber água!", [("feito", "Feito")], 2.0)
    assert aviso.width() > antes * 1.5
    aviso.hide()


@pytest.mark.parametrize("x", [0, 900, 1870])
def test_no_canto_fica_na_tela_e_aponta_para_o_pet(qapp, x):
    fala, pet = JanelaFala(), QRect(x, 900, 50, 60)
    fala.mostrar(TEXTOS[3])
    fala.acompanhar(pet, TELA)
    assert TELA.contains(fala.geometry())
    assert fala.x() + fala._bico_x == pet.center().x()
