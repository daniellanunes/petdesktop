"""Testes de movimento.py: chão, caminhada, viradas nas bordas, gravidade e pouso.

Escritos sobre o contrato de ARQUITETURA §4.2 e o docstring de comportamento.py
(``caindo``, ``pousou``, ``agarrar``, ``arrastar_para``, ``soltar``,
``definir_chao(..., cair=)``). O ``movimento.py`` não foi recebido nesta revisão.
Quando falta um atributo, o teste é pulado com o motivo (``-ra``).
"""

from __future__ import annotations

import inspect
import random

import pytest

from pet_desktop.barra_tarefas import Retangulo as R
from pet_desktop.comportamento import Comportamento, Estado, PerfilComportamento
from pet_desktop.movimento import Movimento

LARG, ALT, MARGEM = 96, 96, 6
DT = 1 / 30
CHAO_INFERIOR = R(0, 1032, 1920, 1080)
CHAO_LATERAL = R(62, 1080, 1920, 1080)      # barra à esquerda: chão na borda, X a partir de 62
CHAO_BORDA = R(0, 1080, 1920, 1080)          # barra oculta/superior


def _exigir(obj, *nomes: str) -> None:
    faltando = [n for n in nomes if not hasattr(obj, n)]
    if faltando:
        pytest.skip(f"API do contrato ausente: {', '.join(faltando)}")


def _y_no_chao(chao: R, alt: int = ALT, margem: int = MARGEM) -> int:
    return chao.topo - alt + margem


def _definir_chao(m: Movimento, chao: R, *, cair: bool = False) -> None:
    if "cair" in inspect.signature(m.definir_chao).parameters:
        m.definir_chao(chao, cair=cair)
    elif cair:
        pytest.skip("definir_chao não aceita 'cair'")
    else:
        m.definir_chao(chao)


def _no_chao(chao: R = CHAO_INFERIOR, x: float = 500) -> Movimento:
    m = Movimento(LARG, ALT, MARGEM)
    _definir_chao(m, chao)
    m.posicionar(x)
    return m


def _simular(m: Movimento, segundos: float, vx: float = 0.0) -> tuple[list[float], bool]:
    ys, pousou = [], False
    for _ in range(round(segundos / DT)):
        m.atualizar(DT, vx)
        ys.append(m.y)
        pousou = pousou or bool(getattr(m, "pousou", False))
    return ys, pousou


# ---------------------------------------------------------------------------
# Chão e posição
# ---------------------------------------------------------------------------


class TestChao:
    @pytest.mark.parametrize("chao", [CHAO_INFERIOR, CHAO_LATERAL, CHAO_BORDA], ids=["inferior", "lateral", "borda"])
    def test_y_derivado_do_chao(self, chao):
        m = _no_chao(chao, x=500)
        assert m.y == pytest.approx(_y_no_chao(chao))
        assert m.posicao == (500, _y_no_chao(chao))

    def test_margem_pe_zero(self):
        m = Movimento(LARG, ALT, 0)
        _definir_chao(m, CHAO_INFERIOR)
        assert m.y == pytest.approx(1032 - ALT)

    def test_posicao_arredonda_para_inteiros(self):
        m = _no_chao(x=500.6)
        x, y = m.posicao
        assert (x, y) == (501, _y_no_chao(CHAO_INFERIOR))
        assert isinstance(x, int) and isinstance(y, int)

    def test_chao_mais_estreito_reaplica_limite_em_x(self):
        m = _no_chao(x=1800)
        _definir_chao(m, R(0, 1032, 1280, 1080))
        assert 0 <= m.x <= 1280 - LARG

    def test_posicao_fora_fica_presa_apos_atualizar(self):
        m = _no_chao(CHAO_LATERAL, x=-500)
        m.atualizar(DT, 0)
        assert m.x >= CHAO_LATERAL.esquerda


# ---------------------------------------------------------------------------
# Caminhada e bordas
# ---------------------------------------------------------------------------


class TestCaminhada:
    @pytest.mark.parametrize("vx, esperado", [(100, 550), (-100, 450)])
    def test_desloca_vx_vezes_dt(self, vx, esperado):
        m = _no_chao(x=500)
        assert m.atualizar(0.5, vx) is False
        assert m.x == pytest.approx(esperado)
        assert m.y == pytest.approx(_y_no_chao(CHAO_INFERIOR))

    @pytest.mark.parametrize("dt, vx", [(0.0, 100), (DT, 0.0)])
    def test_sem_tempo_ou_sem_velocidade_nao_move(self, dt, vx):
        m = _no_chao(x=500)
        assert m.atualizar(dt, vx) is False
        assert m.x == pytest.approx(500)

    def test_independe_da_taxa_de_quadros(self):
        a, b = _no_chao(x=500), _no_chao(x=500)
        for _ in range(30):
            a.atualizar(1 / 30, 90)
        for _ in range(60):
            b.atualizar(1 / 60, 90)
        assert a.x == pytest.approx(b.x) == pytest.approx(590)

    def test_bate_na_borda_direita(self):
        limite = CHAO_INFERIOR.direita - LARG
        m = _no_chao(x=limite - 5)
        assert m.atualizar(1.0, 100) is True
        assert m.x == pytest.approx(limite)

    def test_bate_na_borda_esquerda_respeitando_barra_lateral(self):
        m = _no_chao(CHAO_LATERAL, x=70)
        assert m.atualizar(1.0, -100) is True
        assert m.x == pytest.approx(CHAO_LATERAL.esquerda)

    def test_afastar_da_borda_nao_conta_como_batida(self):
        m = _no_chao(x=CHAO_INFERIOR.direita - LARG)
        assert m.atualizar(DT, -100) is False

    def test_vira_nas_duas_bordas_sem_sair_do_chao(self):
        chao = R(0, 1032, 400, 1080)
        perfil = PerfilComportamento.de_dict({
            "parado": {"duracao": [1, 1], "proximos": {"andando": 1}},
            "andando": {"duracao": [1000, 1000], "proximos": {"andando": 1}},
        })
        c = Comportamento(perfil, rng=random.Random(0))
        c.forcar(Estado.ANDANDO)
        m = _no_chao(chao, x=150)
        viradas = 0
        for _ in range(round(30 / DT)):
            c.atualizar(DT)
            if m.atualizar(DT, c.fator_vx() * 120):
                antes = c.direcao
                c.ao_bater_na_borda()
                viradas += c.direcao is not antes
            assert chao.esquerda <= m.x <= chao.direita - LARG
            assert m.posicao[1] == _y_no_chao(chao)
        assert viradas >= 4


# ---------------------------------------------------------------------------
# Redimensionamento (troca de DPI)
# ---------------------------------------------------------------------------


class TestRedimensionar:
    def test_mantem_centro_e_recalcula_y(self):
        m = _no_chao(x=500)
        m.redimensionar(120, 120, 7)
        assert m.x == pytest.approx(500 + LARG / 2 - 60)
        assert m.y == pytest.approx(1032 - 120 + 7)

    def test_crescer_encostado_na_borda_nao_sai_da_tela(self):
        m = _no_chao(x=CHAO_INFERIOR.direita - LARG)
        m.redimensionar(144, 144, 9)
        assert m.x <= CHAO_INFERIOR.direita - 144


# ---------------------------------------------------------------------------
# Gravidade, arrasto e pouso
# ---------------------------------------------------------------------------


class TestGravidade:
    ALTO = R(0, 500, 1920, 520)  # trecho de chão no meio da tela: queda de 580 px até CHAO_BORDA

    def _caindo(self) -> Movimento:
        m = Movimento(LARG, ALT, MARGEM)
        _exigir(m, "caindo", "pousou")
        _definir_chao(m, self.ALTO)
        m.posicionar(500)
        _definir_chao(m, CHAO_BORDA, cair=True)
        return m

    def test_chao_some_cai_acelerando(self):
        m = self._caindo()
        anterior = _y_no_chao(self.ALTO)
        quedas = []
        for _ in range(3):
            m.atualizar(DT, 0)
            assert m.caindo
            quedas.append(m.y - anterior)
            anterior = m.y
        assert 0 < quedas[0] < quedas[1] < quedas[2]

    def test_pousa_no_chao_sem_atravessar_e_fica(self):
        m = self._caindo()
        alvo = _y_no_chao(CHAO_BORDA)
        ys, pousou = _simular(m, 10)
        assert pousou
        assert not m.caindo
        assert max(ys) <= alvo + 0.5
        assert m.posicao[1] == alvo
        ys, _ = _simular(m, 2)
        assert all(y == pytest.approx(alvo) for y in ys)

    def test_dt_grande_nao_tunela(self):
        m = self._caindo()
        m.atualizar(5.0, 0)
        assert m.y <= _y_no_chao(CHAO_BORDA) + 0.5

    def test_chao_que_sobe_reposiciona_o_pet(self):
        m = Movimento(LARG, ALT, MARGEM)
        _exigir(m, "caindo")
        _definir_chao(m, CHAO_BORDA)
        m.posicionar(500)
        _definir_chao(m, CHAO_INFERIOR, cair=True)
        _simular(m, 1)
        assert not m.caindo
        assert m.posicao[1] == _y_no_chao(CHAO_INFERIOR)

    def test_arrastado_ignora_velocidade_e_gravidade(self):
        m = _no_chao()
        _exigir(m, "agarrar", "arrastar_para")
        m.agarrar()
        m.arrastar_para(500, 300)
        for _ in range(30):
            m.atualizar(DT, 100)
        assert m.posicao == (500, 300)

    def test_soltar_no_ar_pousa_dentro_dos_limites(self):
        m = _no_chao()
        _exigir(m, "agarrar", "arrastar_para", "soltar", "caindo", "pousou")
        m.agarrar()
        m.arrastar_para(500, 200)
        for _ in range(10):  # segura parado por alguns ticks
            m.atualizar(DT, 0)
            m.arrastar_para(500, 200)
        m.soltar()
        alvo = _y_no_chao(CHAO_INFERIOR)
        ys, pousou = _simular(m, 10)
        assert pousou and not m.caindo
        assert max(ys) <= alvo + 0.5
        assert m.posicao[1] == alvo
        assert CHAO_INFERIOR.esquerda <= m.x <= CHAO_INFERIOR.direita - LARG
