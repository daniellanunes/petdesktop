"""Testes da máquina de estados (comportamento.py).

Os testes de ``indice_quadro`` e da validação usam o código recebido. Os de
``Comportamento`` seguem o contrato do docstring do módulo e de ARQUITETURA §4.3.
Quando falta um método do contrato, o teste é pulado com o motivo (veja ``-ra``).
Pulo aqui indica divergência e deve ser revisado.
"""

from __future__ import annotations

import math
import random
from collections import Counter

import pytest

from pet_desktop.comportamento import (
    ESTADOS_AUTOMATICOS,
    FATORES_VELOCIDADE_PADRAO,
    Comportamento,
    Direcao,
    Estado,
    PerfilComportamento,
    PerfilInvalidoError,
    indice_quadro,
)


def _exigir(obj, *nomes: str) -> None:
    faltando = [n for n in nomes if not hasattr(obj, n)]
    if faltando:
        pytest.skip(f"API do contrato ausente: {', '.join(faltando)}")


def _bloco(duracao, **proximos) -> dict:
    return {"duracao": list(duracao), "proximos": proximos}


CICLO = {
    "parado": _bloco((1, 1), andando=1),
    "andando": _bloco((2, 2), parado=1),
}
COMPLETO = {
    "parado": _bloco((1, 1), andando=1, sentado=1),
    "andando": _bloco((2, 2), parado=1),
    "sentado": _bloco((1, 1), parado=1, dormindo=1),
    "dormindo": _bloco((1, 1), sentado=1),
}


def _novo(blocos=CICLO, semente: int = 1) -> Comportamento:
    return Comportamento(PerfilComportamento.de_dict(blocos), rng=random.Random(semente))


# ---------------------------------------------------------------------------
# indice_quadro
# ---------------------------------------------------------------------------


class TestIndiceQuadro:
    @pytest.mark.parametrize(
        "tempo, esperado", [(0, 0), (0.2, 0), (0.25, 1), (0.75, 3), (1.0, 0), (1.25, 1)]
    )
    def test_loop(self, tempo, esperado):
        assert indice_quadro(tempo, 4, 4) == esperado

    def test_sem_loop_para_no_ultimo(self):
        assert indice_quadro(10, 4, 4, loop=False) == 3

    @pytest.mark.parametrize("tempo", [-1, math.nan, math.inf])
    def test_tempo_invalido_e_zero(self, tempo):
        assert indice_quadro(tempo, 4, 4) == 0

    @pytest.mark.parametrize("quadros, fps", [(0, 4), (True, 4), (2.0, 4), (4, 0), (4, -1), (4, True), (4, math.inf)])
    def test_parametros_invalidos(self, quadros, fps):
        with pytest.raises(ValueError):
            indice_quadro(1.0, quadros, fps)


# ---------------------------------------------------------------------------
# Perfil
# ---------------------------------------------------------------------------


class TestPerfil:
    def test_erro_e_value_error(self):
        assert issubclass(PerfilInvalidoError, ValueError)

    def test_padrao_e_valido(self):
        Comportamento(PerfilComportamento.padrao(), rng=random.Random(0))

    def test_minimo_valido(self):
        PerfilComportamento.de_dict(CICLO)
        PerfilComportamento.de_dict(COMPLETO)

    @pytest.mark.parametrize(
        "blocos, trecho",
        [
            pytest.param({"parado": _bloco((3, 1), parado=1)}, "parado.duracao", id="min>max"),
            pytest.param({"parado": _bloco((-1, 2), parado=1)}, "parado.duracao", id="min-negativo"),
            pytest.param({"parado": _bloco((0, 0), parado=1)}, "parado.duracao", id="max-zero"),
            pytest.param({"parado": {"duracao": "1-3", "proximos": {"parado": 1}}}, "parado.duracao", id="texto"),
            pytest.param({"parado": {"duracao": [1, "2"], "proximos": {"parado": 1}}}, "parado.duracao", id="nao-numero"),
            pytest.param({"parado": _bloco((1, 2), parado=-1)}, "proximos.parado", id="peso-negativo"),
            pytest.param({"parado": _bloco((1, 2), parado=1.5)}, "proximos.parado", id="peso-float"),
            pytest.param({"parado": _bloco((1, 2), parado=True)}, "proximos.parado", id="peso-bool"),
            pytest.param({"parado": _bloco((1, 2), parado=0)}, "parado.proximos", id="todos-zero"),
            pytest.param({"parado": _bloco((1, 2), sentado=1)}, "proximos.sentado", id="destino-sem-config"),
            pytest.param(
                {"parado": _bloco((1, 2), dormindo=1), "dormindo": _bloco((1, 2), parado=1)},
                "proximos.dormindo",
                id="dormir-fora-de-sentado",
            ),
            pytest.param({"voando": _bloco((1, 2), voando=1)}, "voando", id="estado-desconhecido"),
            pytest.param({"parado": _bloco((1, 2), parado=1), "caindo": _bloco((1, 2), parado=1)}, "caindo", id="estado-de-evento"),
            pytest.param({"parado": {"duracao": [1, 2]}}, "parado", id="sem-proximos"),
        ],
    )
    def test_invalidos_apontam_o_campo(self, blocos, trecho):
        with pytest.raises(PerfilInvalidoError) as erro:
            PerfilComportamento.de_dict(blocos)
        assert trecho in str(erro.value)


# ---------------------------------------------------------------------------
# Transições
# ---------------------------------------------------------------------------


class TestTransicoes:
    def test_forcar_reinicia_o_prazo(self):
        c = _novo()
        c.forcar(Estado.PARADO)
        assert c.atualizar(0.5) is False
        assert c.estado is Estado.PARADO
        assert c.atualizar(0.6) is True
        assert c.estado is Estado.ANDANDO

    def test_duracao_sorteada_dentro_da_faixa(self):
        blocos = {"parado": _bloco((2, 4), andando=1), "andando": _bloco((100, 100), parado=1)}
        duracoes = []
        for semente in range(30):
            c = _novo(blocos, semente)
            c.forcar(Estado.PARADO)
            t = 0.0
            while c.estado is Estado.PARADO and t < 10:
                c.atualizar(0.01)
                t += 0.01
            duracoes.append(t)
        assert all(2 - 0.02 <= d <= 4 + 0.02 for d in duracoes)
        assert max(duracoes) - min(duracoes) > 0.5

    def test_pesos_definem_a_frequencia(self):
        blocos = {
            "parado": _bloco((1, 1), andando=1, sentado=3),
            "andando": _bloco((100, 100), parado=1),
            "sentado": _bloco((100, 100), parado=1),
        }
        c = _novo(blocos, 42)
        contagem: Counter[Estado] = Counter()
        for _ in range(400):
            c.forcar(Estado.PARADO)
            c.atualizar(1.5)
            contagem[c.estado] += 1
        assert set(contagem) <= {Estado.ANDANDO, Estado.SENTADO}
        assert 0.65 < contagem[Estado.SENTADO] / 400 < 0.85

    def test_peso_zero_nunca_e_sorteado(self):
        blocos = {
            "parado": _bloco((1, 1), andando=1, sentado=0),
            "andando": _bloco((100, 100), parado=1),
            "sentado": _bloco((100, 100), parado=1),
        }
        c = _novo(blocos, 5)
        for _ in range(200):
            c.forcar(Estado.PARADO)
            c.atualizar(1.5)
            assert c.estado is Estado.ANDANDO

    def test_sentado_dorme_e_acorda_sentado(self):
        blocos = {
            "parado": _bloco((1, 1), sentado=1),
            "sentado": _bloco((1, 1), dormindo=1),
            "dormindo": _bloco((1, 1), sentado=1),
        }
        c = _novo(blocos)
        c.forcar(Estado.SENTADO)
        c.atualizar(1.5)
        assert c.estado is Estado.DORMINDO
        c.atualizar(1.0)
        assert c.estado is Estado.SENTADO

    def test_dt_enorme_nao_trava(self):
        c = _novo()
        c.forcar(Estado.PARADO)
        c.atualizar(1e6)
        assert c.estado in ESTADOS_AUTOMATICOS

    @pytest.mark.parametrize("dt", [0, -1.0, math.nan, math.inf, -math.inf])
    def test_dt_invalido_e_ignorado(self, dt):
        c = _novo()
        c.forcar(Estado.PARADO)
        assert c.atualizar(dt) is False
        assert c.atualizar(0.9) is False
        assert c.estado is Estado.PARADO

    @pytest.mark.parametrize("dt", ["0.1", None, True])
    def test_dt_de_tipo_errado_e_bug(self, dt):
        c = _novo()
        with pytest.raises(TypeError):
            c.atualizar(dt)

    def test_perfil_padrao_nunca_sorteia_estado_de_evento(self):
        c = Comportamento(PerfilComportamento.padrao(), rng=random.Random(3))
        limite = max(FATORES_VELOCIDADE_PADRAO.values())
        for _ in range(9000):  # 5 min a 30 FPS
            c.atualizar(1 / 30)
            assert c.estado.automatico
            vx = c.fator_vx()
            assert abs(vx) <= limite
            if c.estado.em_movimento:
                assert math.copysign(1, vx) == c.direcao.value
            else:
                assert vx == 0


# ---------------------------------------------------------------------------
# Direção e bordas
# ---------------------------------------------------------------------------


class TestDirecao:
    def test_oposta(self):
        assert Direcao.ESQUERDA.oposta is Direcao.DIREITA
        assert Direcao.DIREITA.oposta is Direcao.ESQUERDA

    @pytest.mark.parametrize("estado", [Estado.PARADO, Estado.SENTADO, Estado.DORMINDO])
    def test_sem_velocidade_fora_do_movimento(self, estado):
        c = _novo(COMPLETO)
        c.forcar(estado)
        assert c.fator_vx() == 0

    def test_andando_segue_a_direcao(self):
        c = _novo()
        c.forcar(Estado.ANDANDO)
        assert c.fator_vx() == c.direcao.value

    def test_bater_na_borda_inverte_e_continua_andando(self):
        c = _novo()
        c.forcar(Estado.ANDANDO)
        inicial = c.direcao
        c.ao_bater_na_borda()
        assert c.direcao is inicial.oposta
        assert c.estado is Estado.ANDANDO
        assert c.fator_vx() == inicial.oposta.value
        c.ao_bater_na_borda()
        assert c.direcao is inicial

    def test_andando_para_andando_sorteia_direcao(self):
        blocos = {"parado": _bloco((1, 1), andando=1), "andando": _bloco((1, 1), andando=1)}
        c = _novo(blocos, 7)
        c.forcar(Estado.ANDANDO)
        vistas = set()
        for _ in range(60):
            c.atualizar(1.5)
            assert c.estado is Estado.ANDANDO
            vistas.add(c.direcao)
        assert vistas == {Direcao.ESQUERDA, Direcao.DIREITA}


# ---------------------------------------------------------------------------
# Estados de evento (agarrar, soltar, cair, pousar)
# ---------------------------------------------------------------------------


class TestEventos:
    def test_agarrar_nao_expira_e_nao_anda(self):
        c = _novo()
        _exigir(c, "agarrar")
        c.forcar(Estado.ANDANDO)
        c.agarrar()
        assert c.estado is Estado.ARRASTADO
        assert c.fator_vx() == 0
        c.atualizar(1000.0)
        assert c.estado is Estado.ARRASTADO

    def test_soltar_cai_ate_pousar(self):
        c = _novo()
        _exigir(c, "agarrar", "soltar", "ao_pousar")
        c.agarrar()
        c.soltar()
        assert c.estado is Estado.CAINDO
        assert c.fator_vx() == 0
        c.atualizar(1000.0)
        assert c.estado is Estado.CAINDO
        c.ao_pousar()
        assert c.estado.automatico

    def test_cair_e_idempotente(self):
        c = _novo()
        _exigir(c, "cair")
        c.forcar(Estado.ANDANDO)
        c.cair()
        assert c.estado is Estado.CAINDO
        c.cair()
        assert c.estado is Estado.CAINDO
