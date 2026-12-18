"""Testes das brincadeiras (lógica pura, sem Qt) e da Capitu."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from pet_desktop.brincadeira import (
    Brincadeira,
    EstadoPet,
    Tipo,
    brincadeiras_da_especie,
)
from pet_desktop.movimento import Movimento
from pet_desktop.barra_tarefas import Retangulo

RAIZ = Path(__file__).resolve().parent.parent
H = 96.0  # altura do pet em px
W = 96.0
CHAO = 1000.0


def _nova(tipo: Tipo, *, especie: str = "Cachorro", pet_x: float = 800.0, origem=(820.0, 900.0), semente=1):
    return Brincadeira(
        tipo,
        especie=especie,
        pet_largura=W,
        pet_altura=H,
        chao_esquerda=0,
        chao_direita=1920,
        linha_chao=CHAO,
        origem=origem,
        pet_x_centro=pet_x,
        velocidade_pet=40.0,
        voz="au" if especie == "Cachorro" else "miau",
        rng=random.Random(semente),
    )


def _simular(b: Brincadeira, *, pet_x: float = 800.0, cursor=(820.0, 900.0), segundos: float = 40.0, cursor_fn=None):
    """Roda a brincadeira com um pet 'de mentira' que obedece às ordens (inclusive pulos)."""
    dt = 1 / 30
    x, y_ar, vy, vx_ar = pet_x, 0.0, 0.0, 0.0  # y_ar = altura acima do chão
    fases, reacoes, pulos, animacoes = [], [], 0, set()
    t = 0.0
    while t < segundos:
        no_chao = y_ar <= 0.0
        c = cursor_fn(t) if cursor_fn else cursor
        ordem = b.atualizar(dt, EstadoPet(x, no_chao), c)
        if not fases or fases[-1] != b.fase:
            fases.append(b.fase)
        if ordem.reacao:
            reacoes.append(ordem.reacao)
        animacoes.update(ordem.animacoes)
        if ordem.pular and no_chao:
            vx_ar, vy = ordem.pular
            y_ar = 0.001
            pulos += 1
        if y_ar > 0:
            vy += 25 * H * dt
            y_ar -= vy * dt
            x += vx_ar * dt
            if y_ar <= 0:
                y_ar = 0.0
        else:
            x += ordem.vx * dt
        x = min(max(x, W / 2), 1920 - W / 2)
        if ordem.terminou:
            return {"fim": t, "fases": fases, "reacoes": reacoes, "pulos": pulos, "x": x, "anims": animacoes}
        t += dt
    return {"fim": None, "fases": fases, "reacoes": reacoes, "pulos": pulos, "x": x, "anims": animacoes}


def test_menu_por_especie():
    cao = [t for t, _ in brincadeiras_da_especie("Cachorro")]
    gato = [t for t, _ in brincadeiras_da_especie("Gato")]
    assert Tipo.BOLA in cao and Tipo.OSSO in cao
    assert Tipo.NOVELO in gato and Tipo.CORDINHA in gato
    assert Tipo.BOLA not in gato and Tipo.NOVELO not in cao
    rotulos = dict(brincadeiras_da_especie("Cachorro"))
    assert rotulos[Tipo.BOLA] == "Jogar bolinha"
    assert brincadeiras_da_especie("Dragão")  # espécie desconhecida ainda brinca


def test_bola_busca_e_traz_de_volta():
    b = _nova(Tipo.BOLA)
    r = _simular(b)
    assert r["fim"] is not None, r["fases"]
    for fase in ("preparo", "buscando", "trazendo", "orgulhoso"):
        assert fase in r["fases"]
    assert "peguei!" in r["reacoes"]
    assert abs(r["x"] - 820.0) < W  # voltou para perto de onde jogaram
    assert not b.tem_brinquedo


def test_bola_voa_longe_e_quica():
    b = _nova(Tipo.BOLA)
    alturas, xs = [], []
    for _ in range(60):
        b.atualizar(1 / 30, EstadoPet(800.0), (820.0, 900.0))
        assert b.brinquedo is not None
        alturas.append(b.brinquedo.y)
        xs.append(b.brinquedo.x)
    assert min(alturas) < 900.0 - H * 0.8  # subiu bem acima de onde saiu
    assert max(abs(x - 820.0) for x in xs) > H * 2  # foi longe
    assert max(alturas) <= CHAO  # nunca atravessa o chão


def test_ossinho_pet_fica_roendo():
    r = _simular(_nova(Tipo.OSSO))
    assert r["fim"] is not None
    assert "roendo" in r["fases"]
    assert any("nhac" in f or "crec" in f for f in r["reacoes"])
    assert "roendo" in r["anims"]


def test_novelo_gato_da_patadas_e_cansa():
    r = _simular(_nova(Tipo.NOVELO, especie="Gato", semente=3))
    assert r["fim"] is not None, r["fases"]
    assert r["pulos"] >= 3  # cada patada é um pulinho
    assert "cansou" in r["fases"]


def test_cordinha_gato_pula_atras_da_ponta():
    # o cursor balança a cordinha de um lado para o outro, perto do chão
    def cursor(t):
        return (700.0 + 150.0 * ((t * 0.7) % 2 - 1) ** 2 * 2, CHAO - H * 2.2)

    r = _simular(_nova(Tipo.CORDINHA, especie="Gato", origem=(700.0, CHAO - H * 2.2)), cursor_fn=cursor)
    assert r["fim"] is not None and r["fim"] >= 15.0
    assert r["pulos"] >= 2
    assert "miau ♥" in r["reacoes"]


def test_laser_segue_cursor_no_chao():
    b = _nova(Tipo.LASER, especie="Gato")
    for _ in range(40):
        b.atualizar(1 / 30, EstadoPet(800.0), (1300.0, 200.0))
    assert b.brinquedo is not None
    assert abs(b.brinquedo.x - 1300.0) < 5
    assert b.brinquedo.y == pytest.approx(CHAO - b.brinquedo.raio)  # pontinho no chão, não no ar


def test_petisco_e_comido():
    r = _simular(_nova(Tipo.PETISCO))
    assert r["fim"] is not None
    assert "comendo" in r["fases"] and "satisfeito" in r["fases"]


def test_chamar_vai_ate_o_cursor():
    r = _simular(_nova(Tipo.CHAMAR, pet_x=300.0), pet_x=300.0, cursor=(1500.0, 500.0))
    assert r["fim"] is not None
    assert abs(r["x"] - 1500.0) < W


def test_cancelar_termina_na_hora():
    b = _nova(Tipo.BOLA)
    b.atualizar(1 / 30, EstadoPet(800.0), (0, 0))
    b.cancelar()
    assert b.atualizar(1 / 30, EstadoPet(800.0), (0, 0)).terminou


def test_dt_invalido_nao_quebra():
    b = _nova(Tipo.BOLA)
    for dt in (float("nan"), -1.0, float("inf"), 0):
        b.atualizar(dt, EstadoPet(800.0), (0, 0))
    assert b.fase == "preparo"


def test_tipo_invalido():
    with pytest.raises(TypeError):
        _nova("bola")  # type: ignore[arg-type]


def test_movimento_pular_so_do_chao():
    m = Movimento(96, 96, 6)
    m.definir_chao(Retangulo(0, 1000, 1920, 1040))
    m.posicionar(500)
    assert m.no_chao
    assert m.pular(100.0, -800.0)
    assert m.caindo and not m.pular(0, -800.0)  # no ar não pula de novo
    for _ in range(200):
        m.atualizar(1 / 60)
        if m.no_chao:
            break
    assert m.no_chao and m.x > 500


def test_capitu_tem_todas_as_animacoes():
    pasta = RAIZ / "assets" / "capitu"
    dados = json.loads((pasta / "capitu.json").read_text(encoding="utf-8"))
    assert dados["nome"] == "Capitu" and dados["especie"] == "Cachorro"
    for nome in ("parado", "andando", "sentado", "dormindo", "caindo", "arrastado", "carinho",
                 "correndo", "brincando", "pulando", "roendo"):
        assert nome in dados["animacoes"], nome
    assert (pasta / "capitu.png").stat().st_size > 1000


def test_capitu_carrega_como_pet(qapp):
    from pet_desktop.sprites import listar_pets

    pets = {d.id: d for d in listar_pets(RAIZ / "assets")}
    assert "capitu" in pets
    assert pets["capitu"].nome == "Capitu"


class _ConfigFalsa:
    def __init__(self, *_a):
        self._d = {}

    def value(self, chave, padrao=None, *_a, **_k):
        return self._d.get(chave, padrao)

    def setValue(self, chave, valor):  # noqa: N802 (nome do Qt)
        self._d[chave] = valor


@pytest.mark.parametrize("pet_id,brincadeiras", [
    ("capitu", ["bola", "osso", "petisco", "chamar"]),
    ("gato", ["novelo", "cordinha", "laser", "peixinho", "chamar"]),
])
def test_aplicacao_brinca_de_verdade(qapp, monkeypatch, pet_id, brincadeiras):
    """Monta a Aplicacao, troca de pet e roda cada brincadeira até o fim pelo loop real."""
    from pet_desktop import main as modulo

    monkeypatch.setattr(modulo, "QSettings", _ConfigFalsa)
    app = modulo.Aplicacao(qapp, RAIZ / "assets", dev_mode=False)
    pet = app.selecionado
    try:
        app.trocar_pet(pet_id)
        assert pet.definicao.id == pet_id
        rotulos = [a.text() for a in app.bandeja._menu_brincar.actions() if a.text()]
        assert "Parar de brincar" in rotulos
        for nome in brincadeiras:
            app.iniciar_brincadeira(nome)
            assert pet._brincadeira is not None, nome
            assert app.bandeja._acao_parar_brincadeira.isEnabled()
            viu_brinquedo = nome == "chamar"
            for _ in range(30 * 40):
                pet._tick_brincadeira(1 / 30)
                if pet._janela_brinquedo is not None and pet._janela_brinquedo.isVisible():
                    viu_brinquedo = True
                if pet._brincadeira is None:
                    break
            assert pet._brincadeira is None, f"{nome} não terminou (fase {pet._brincadeira.fase})"
            assert viu_brinquedo, nome
            assert not pet._janela_brinquedo.isVisible()
            assert not app.bandeja._acao_parar_brincadeira.isEnabled()
            # depois de brincar o pet volta à rotina normal, no chão
            for _ in range(60):
                pet.tick(1 / 30)
            assert pet.movimento.no_chao
        # arrastar no meio da brincadeira cancela
        app.iniciar_brincadeira(brincadeiras[0])
        pet._ao_iniciar_arrasto(int(pet.movimento.x), int(pet.movimento.y) - 50)
        assert pet._brincadeira is None
        pet._ao_finalizar_arrasto()
    finally:
        app.limpar_recursos()
