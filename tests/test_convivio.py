"""Testes da lógica de convívio entre pets (sem Qt)."""

from __future__ import annotations

import random

import pytest

from pet_desktop.convivio import (
    DURACAO_MAXIMA,
    Agenda,
    Convivio,
    Participante,
    TipoConvivio,
    escolher_tipo,
)

ESQ, DIR = 0.0, 1600.0
DT = 1 / 30


class PetSimulado:
    """Física mínima: anda no chão, pula com gravidade e fica dentro do chão."""

    def __init__(self, x: float, especie: str = "Cachorro", dormindo: bool = False, monitor: str = "A"):
        self.x = x
        self.y = 0.0  # altura acima do chão (positivo = no ar)
        self.vy = 0.0
        self.vx_ar = 0.0
        self.especie = especie
        self.dormindo = dormindo
        self.monitor = monitor
        self.largura = 96.0
        self.altura = 96.0
        self.reacoes: list[str] = []
        self.pulos = 0

    def foto(self) -> Participante:
        return Participante(
            x_centro=self.x, largura=self.largura, altura=self.altura, velocidade=110.0,
            especie=self.especie, voz="au" if self.especie == "Cachorro" else "miau",
            no_chao=self.y <= 0, dormindo=self.dormindo, monitor=self.monitor,
        )

    def aplicar(self, ordem, dt: float) -> None:
        if ordem is None:
            return
        if ordem.reacao:
            self.reacoes.append(ordem.reacao)
        if ordem.pular is not None and self.y <= 0:
            self.vx_ar, self.vy = ordem.pular[0], -ordem.pular[1]
            self.y = 0.001
            self.pulos += 1
        if self.y > 0:
            self.x += self.vx_ar * dt
            self.vy -= 25.0 * self.altura * dt
            self.y += self.vy * dt
            if self.y <= 0:
                self.y = 0.0
        else:
            self.x += ordem.vx * dt
        meia = self.largura / 2
        self.x = min(max(self.x, ESQ + meia), DIR - meia)


def rodar(tipo, a: PetSimulado, b: PetSimulado, semente: int = 1, limite: float = DURACAO_MAXIMA + 1):
    conv = Convivio(tipo, a.foto(), b.foto(), chao_esquerda=ESQ, chao_direita=DIR, rng=random.Random(semente))
    fases = []
    t = 0.0
    while not conv.terminou and t < limite:
        oa, ob = conv.atualizar(DT, a.foto(), b.foto())
        a.aplicar(oa, DT)
        b.aplicar(ob, DT)
        if not fases or fases[-1] != conv.fase:
            fases.append(conv.fase)
        t += DT
    return conv, fases, t


@pytest.mark.parametrize("semente", range(5))
def test_cumprimentar_chega_perto_e_termina_sentado(semente):
    a, b = PetSimulado(200), PetSimulado(1200, "Gato")
    conv, fases, t = rodar(TipoConvivio.CUMPRIMENTAR, a, b, semente)
    assert conv.terminou
    assert fases == ["aproximar", "cheirar", "fim"]
    assert abs(a.x - b.x) < a.largura  # ficaram juntinhos
    assert "au?" in a.reacoes and "miau!" in b.reacoes
    assert t < DURACAO_MAXIMA


@pytest.mark.parametrize("semente", range(8))
def test_pega_pega_troca_de_pegador_e_termina(semente):
    a, b = PetSimulado(700), PetSimulado(900)
    conv, fases, t = rodar(TipoConvivio.PEGA_PEGA, a, b, semente)
    assert conv.terminou
    assert "correr" in fases and fases[-1] == "fim"
    assert "pegou" in fases, "ninguém foi pego"
    assert any("peguei!" in p.reacoes for p in (a, b))
    assert t < DURACAO_MAXIMA


def test_no_pega_pega_o_gato_foge_do_cachorro():
    gato, cachorro = PetSimulado(800, "Gato"), PetSimulado(600, "Cachorro")
    conv = Convivio(TipoConvivio.PEGA_PEGA, gato.foto(), cachorro.foto(),
                    chao_esquerda=ESQ, chao_direita=DIR, rng=random.Random(0))
    o_gato, o_cachorro = conv.atualizar(DT, gato.foto(), cachorro.foto())
    assert o_gato.vx > 0  # foge para longe do cachorro
    assert o_cachorro.vx > 0  # vai atrás


def test_pega_pega_as_vezes_pula_por_cima():
    pulou = False
    for semente in range(20):
        a, b = PetSimulado(1250), PetSimulado(1500)  # fugitivo (b) encurralado na borda direita
        rodar(TipoConvivio.PEGA_PEGA, a, b, semente)
        pulou |= a.pulos + b.pulos > 0
    assert pulou


@pytest.mark.parametrize("semente", range(5))
def test_lutinha_tem_pulinhos_alternados(semente):
    a, b = PetSimulado(300), PetSimulado(900, "Gato")
    conv, fases, t = rodar(TipoConvivio.LUTINHA, a, b, semente)
    assert conv.terminou
    assert fases == ["aproximar", "lutar", "fim"]
    assert a.pulos >= 2 and b.pulos >= 2
    assert abs(a.x - b.x) > a.largura * 0.3  # não terminam um em cima do outro
    assert "grr!" in a.reacoes and "fsss!" in b.reacoes


def test_soneca_deita_do_lado_de_quem_dorme():
    a, b = PetSimulado(100), PetSimulado(1000, dormindo=True)
    conv, fases, _ = rodar(TipoConvivio.SONECA, a, b)
    assert conv.terminou and conv.deitar_a
    assert abs(a.x - b.x) < a.largura
    assert a.x < b.x  # deitou do lado de onde veio


def test_soneca_cancela_se_o_outro_acordar():
    a, b = PetSimulado(100), PetSimulado(1000, dormindo=True)
    conv = Convivio(TipoConvivio.SONECA, a.foto(), b.foto(), chao_esquerda=ESQ, chao_direita=DIR)
    conv.atualizar(DT, a.foto(), b.foto())
    b.dormindo = False
    oa, ob = conv.atualizar(DT, a.foto(), b.foto())
    assert conv.terminou and not conv.deitar_a and oa.terminou and ob is None


def test_cancelar_encerra_na_hora():
    a, b = PetSimulado(100), PetSimulado(1000)
    conv = Convivio(TipoConvivio.LUTINHA, a.foto(), b.foto(), chao_esquerda=ESQ, chao_direita=DIR)
    conv.cancelar()
    oa, ob = conv.atualizar(DT, a.foto(), b.foto())
    assert conv.terminou and oa.terminou and ob.terminou


def test_agenda_espera_e_so_junta_pets_da_mesma_tela():
    agenda = Agenda(random.Random(3), intervalo=(20, 45), primeiro=12)
    livres = [(0, PetSimulado(100, monitor="A").foto()), (1, PetSimulado(500, monitor="B").foto())]
    assert agenda.atualizar(11.0, livres) is None
    assert agenda.atualizar(2.0, livres) is None  # venceu, mas não há par na mesma tela
    assert 20 <= agenda.espera <= 45

    livres.append((2, PetSimulado(900, monitor="A").foto()))
    agenda.adiar(0.0)
    tipo, ia, ib = agenda.atualizar(DT, livres)
    assert {ia, ib} == {0, 2}
    assert tipo is not TipoConvivio.SONECA


def test_agenda_soneca_tem_o_acordado_como_a():
    vistos = set()
    for semente in range(30):
        agenda = Agenda(random.Random(semente), primeiro=0)
        livres = [(0, PetSimulado(100, dormindo=True).foto()), (1, PetSimulado(500).foto())]
        escolha = agenda.atualizar(DT, livres)
        if escolha is not None:
            vistos.add(escolha)
    assert vistos == {(TipoConvivio.SONECA, 1, 0)}


def test_agenda_dois_dormindo_nao_brincam():
    agenda = Agenda(random.Random(1), primeiro=0)
    livres = [(0, PetSimulado(100, dormindo=True).foto()), (1, PetSimulado(500, dormindo=True).foto())]
    assert agenda.atualizar(DT, livres) is None


def test_gato_e_cachorro_brincam_mais_de_pega_pega():
    rng = random.Random(0)
    gato, cachorro = PetSimulado(0, "Gato").foto(), PetSimulado(0).foto()
    tipos = [escolher_tipo(gato, cachorro, rng) for _ in range(600)]
    assert tipos.count(TipoConvivio.PEGA_PEGA) > tipos.count(TipoConvivio.LUTINHA) * 2
