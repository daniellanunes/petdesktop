"""Testes dos poderes, da batalha amigável e dos sons por pet."""

from __future__ import annotations

import os
import random
import wave
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from pet_desktop.convivio import Convivio, Participante, TipoConvivio, escolher_tipo
from pet_desktop.poderes import DefinicaoPoder, EfeitoPoder, EstiloPoder, estilo_do_tipo
from pet_desktop.sons import Sons, som_da_voz


@pytest.mark.parametrize("estilo", list(EstiloPoder))
def test_todos_estilos_de_poder_simulam_e_terminam(estilo: EstiloPoder) -> None:
    poder = DefinicaoPoder(nome=f"Golpe {estilo.value}", tipo="Elétrico", estilo=estilo)
    efeito = EfeitoPoder(
        poder,
        origem=(100.0, 500.0),
        direcao=1,
        altura_pet=96.0,
        alvo=(340.0, 500.0),
        duracao=1.0,
        rng=random.Random(42),
    )
    teve_visual = False
    for _ in range(160):
        ativo = efeito.atualizar(0.02, (100.0, 500.0))
        if efeito.particulas or efeito.raios:
            teve_visual = True
            lim = efeito.limites()
            assert lim is not None and lim[2] > lim[0] and lim[3] > lim[1]
        if not ativo:
            break
    assert teve_visual, f"estilo {estilo} não gerou partículas nem raios"
    assert efeito.terminou


def test_definicao_poder_fallback_de_estilo_pelo_tipo() -> None:
    p = DefinicaoPoder.de_dict({"nome": "Choque", "tipo": "Elétrico", "estilo": "desconhecido"})
    assert p.estilo is EstiloPoder.RAIO
    assert p.emoji == "⚡"
    assert "Choque!" in p.texto_balao
    assert estilo_do_tipo("Fogo") is EstiloPoder.CHAMAS


def test_som_da_voz_prioriza_som_do_pet() -> None:
    assert som_da_voz("iap", "extra/meu") == "extra/meu"
    assert som_da_voz("miau", "") == "miado"
    assert som_da_voz("au", "") == "latido"


def test_sons_prepara_subpasta_em_diretorio_temporario(tmp_path: Path) -> None:
    sub = tmp_path / "extra"
    sub.mkdir()
    wav_orig = sub / "025.wav"
    with wave.open(str(wav_orig), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\x00\x10" * 200)

    sons = Sons(tmp_path, volume=50)
    try:
        pronto = sons._preparar("extra/025", 50)
        assert pronto.is_file()
        assert pronto.name == "extra_025-50.wav"
    finally:
        sons.encerrar()


def test_convivio_escolhe_batalha_entre_dois_pets_com_poder() -> None:
    p1 = Participante(100, 96, 96, 80, especie="Raposa", voz="iap", tem_poder=True, y_centro=500)
    p2 = Participante(400, 96, 96, 80, especie="Pato", voz="quá", tem_poder=True, y_centro=500)
    rng = random.Random(123)
    tipos = [escolher_tipo(p1, p2, rng) for _ in range(100)]
    assert tipos.count(TipoConvivio.BATALHA) > 30


def test_batalha_amigavel_dispara_poderes_e_termina_bem() -> None:
    a = Participante(150.0, 96.0, 96.0, 120.0, especie="Raposa", voz="iap", tem_poder=True, y_centro=600.0)
    b = Participante(420.0, 96.0, 96.0, 120.0, especie="Pato", voz="quá", tem_poder=True, y_centro=600.0)
    conv = Convivio(TipoConvivio.BATALHA, a, b, chao_esquerda=0.0, chao_direita=1000.0, rng=random.Random(7))

    poderes_a = 0
    poderes_b = 0
    pulos = 0
    dt = 0.05
    for _ in range(600):
        oa, ob = conv.atualizar(dt, a, b)
        assert ob is not None
        a.x_centro += oa.vx * dt
        b.x_centro += ob.vx * dt
        if oa.usar_poder_em is not None:
            poderes_a += 1
        if ob.usar_poder_em is not None:
            poderes_b += 1
        if oa.pular is not None or ob.pular is not None:
            pulos += 1
        if conv.terminou:
            break

    assert conv.terminou
    assert poderes_a >= 1 and poderes_b >= 1
    assert pulos >= 2
