"""Convívio entre pets: com mais de um pet na mesma tela, de vez em quando dois deles
se encontram e brincam sozinhos.

Lógica pura (sem Qt), no mesmo estilo de ``brincadeira.py``: a cada quadro recebe onde
cada pet está (``Participante``) e devolve uma ``Ordem`` para cada um (velocidade,
direção, animação preferida, pulo e balão de fala).

Brincadeiras:
  - CUMPRIMENTAR: um vai até o outro, se cheiram, trocam um "oi" e sentam juntos.
  - PEGA_PEGA: um foge e o outro persegue; quem é pego vira o pegador. Encurralado na
    borda, o fugitivo às vezes pula por cima do outro. O gato sempre foge do cachorro.
  - LUTINHA: ficam de frente e dão pulinhos um no outro, de brincadeira.
  - SONECA: um pet acordado vai até um que está dormindo e deita do lado dele.

``Agenda`` decide quando e quem: a cada 20 a 45 s escolhe um par de pets livres na
mesma tela e uma brincadeira que combine com eles.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from pet_desktop.brincadeira import Ordem

__all__ = ["Agenda", "Convivio", "Participante", "TipoConvivio", "escolher_tipo"]


class TipoConvivio(Enum):
    CUMPRIMENTAR = "cumprimentar"
    PEGA_PEGA = "pega_pega"
    LUTINHA = "lutinha"
    SONECA = "soneca"
    BATALHA = "batalha"


@dataclass
class Participante:
    """Foto de um pet num quadro (coordenadas em pixels físicos)."""

    x_centro: float
    largura: float
    altura: float
    velocidade: float  # px/s andando
    especie: str = "Gato"
    voz: str = "miau"
    no_chao: bool = True
    dormindo: bool = False
    monitor: str = ""
    tem_poder: bool = False
    y_centro: float = 0.0


DURACAO_MAXIMA = 25.0  # s: segurança, nenhum convívio passa disso
_APROXIMAR_MAX = 15.0  # s tentando chegar perto antes de desistir de esperar
_ANDANDO = ("andando",)
_CORRENDO = ("correndo", "andando")
_SENTADO = ("sentado", "parado")
_PARADO = ("parado",)


def _sinal(valor: float) -> int:
    return 1 if valor >= 0 else -1


def _som_bravo(p: Participante) -> str:
    return {"miau": "fsss!", "au": "grr!"}.get(p.voz, f"{p.voz}!!")


def escolher_tipo(a: Participante, b: Participante, rng: random.Random) -> TipoConvivio:
    """Brincadeira para dois pets acordados.

    Dois pets com poderes (ex.: Pokémon) preferem uma batalha amigável; gato e
    cachorro brincam mais de pega-pega.
    """
    if a.tem_poder and b.tem_poder:
        pesos = {
            TipoConvivio.BATALHA: 5,
            TipoConvivio.CUMPRIMENTAR: 2,
            TipoConvivio.PEGA_PEGA: 2,
            TipoConvivio.LUTINHA: 1,
        }
    elif a.especie != b.especie:
        pesos = {TipoConvivio.PEGA_PEGA: 3, TipoConvivio.CUMPRIMENTAR: 2, TipoConvivio.LUTINHA: 1}
    else:
        pesos = {TipoConvivio.PEGA_PEGA: 2, TipoConvivio.CUMPRIMENTAR: 2, TipoConvivio.LUTINHA: 2}
    tipos = list(pesos)
    return rng.choices(tipos, weights=[pesos[t] for t in tipos])[0]


class Convivio:
    """Um convívio entre o pet ``a`` e o pet ``b``.

    Na SONECA só ``a`` participa ativamente (``b`` continua dormindo): a ordem de ``b``
    é sempre ``None``. Ao terminar, ``deitar_a`` diz se ``a`` deve terminar dormindo.
    """

    def __init__(
        self,
        tipo: TipoConvivio,
        a: Participante,
        b: Participante,
        *,
        chao_esquerda: float,
        chao_direita: float,
        rng: random.Random | None = None,
    ) -> None:
        self.tipo = tipo
        self._rng = rng or random.Random()
        self._esq = float(chao_esquerda)
        self._dir = float(chao_direita)
        self.tempo = 0.0
        self._t_fase = 0.0
        self._terminou = False
        self.deitar_a = False
        self._falados: set[str] = set()
        self.fase = "aproximar"

        # pega-pega
        self._fugitivo = 0 if (b.especie == "Cachorro" and a.especie == "Gato") else 1
        self._duracao_pega = self._rng.uniform(7.0, 10.0)
        self._trocas = 0
        self._vai_pular = False
        self._encurralado_ate = -1.0
        # lutinha
        self._duracao_luta = self._rng.uniform(4.0, 6.0)
        self._vez = 0
        self._proximo_pulo = 0.0
        # batalha amigável (poderes)
        self._turnos_batalha = self._rng.randint(3, 4)
        self._turno_atual = 0
        self._desvio_feito = False

        if tipo is TipoConvivio.PEGA_PEGA:
            self.fase = "correr"

    # -- estado --------------------------------------------------------------

    @property
    def terminou(self) -> bool:
        return self._terminou

    @property
    def soneca(self) -> bool:
        return self.tipo is TipoConvivio.SONECA

    def cancelar(self) -> None:
        self._terminou = True
        self.deitar_a = False

    # -- quadro a quadro -----------------------------------------------------

    def atualizar(self, dt: float, a: Participante, b: Participante) -> tuple[Ordem, Ordem | None]:
        self.tempo += dt
        self._t_fase += dt
        if self.tempo >= DURACAO_MAXIMA:
            self._terminou = True
        if self._terminou:
            return self._fim_imediato(a, b)

        if self.tipo is TipoConvivio.CUMPRIMENTAR:
            return self._cumprimentar(a, b)
        if self.tipo is TipoConvivio.PEGA_PEGA:
            return self._pega_pega(a, b)
        if self.tipo is TipoConvivio.LUTINHA:
            return self._lutinha(a, b)
        if self.tipo is TipoConvivio.BATALHA:
            return self._batalha(a, b)
        return self._soneca(a, b)

    # -- auxiliares ----------------------------------------------------------

    def _mudar_fase(self, fase: str) -> None:
        self.fase = fase
        self._t_fase = 0.0

    def _falar_uma_vez(self, chave: str, quando: float) -> bool:
        """True uma única vez, no primeiro quadro em que a fase passou de ``quando`` s."""
        if chave in self._falados or self._t_fase < quando:
            return False
        self._falados.add(chave)
        return True

    def _prender(self, x: float, p: Participante) -> float:
        meia = p.largura / 2.0
        if self._dir - self._esq <= p.largura:
            return (self._esq + self._dir) / 2.0
        return min(max(x, self._esq + meia), self._dir - meia)

    def _alvos_lado_a_lado(self, a: Participante, b: Participante, fator: float) -> tuple[float, float, int]:
        """Pontos de encontro: um de frente para o outro, separados por ``fator`` das larguras."""
        s = 1 if a.x_centro <= b.x_centro else -1  # para que lado ``a`` olha
        meio = (a.x_centro + b.x_centro) / 2.0
        folga = (a.largura + b.largura) / 2.0 * fator / 2.0
        alvo_a = self._prender(meio - s * folga, a)
        alvo_b = self._prender(meio + s * folga, b)
        return alvo_a, alvo_b, s

    @staticmethod
    def _andar_ate(p: Participante, alvo: float, olhar: int, fator: float = 1.0) -> tuple[Ordem, bool]:
        dx = alvo - p.x_centro
        tolerancia = max(2.0, p.largura * 0.08)
        if abs(dx) <= tolerancia:
            return Ordem(vx=0.0, direcao=olhar, animacoes=_PARADO), True
        if abs(dx) > p.largura * 3:  # longe: vai correndo
            fator = max(fator, 1.6)
        anim = _CORRENDO if fator > 1.2 else _ANDANDO
        return Ordem(vx=_sinal(dx) * p.velocidade * fator, direcao=_sinal(dx), animacoes=anim), False

    def _fim_imediato(self, a: Participante, b: Participante) -> tuple[Ordem, Ordem | None]:
        s = 1 if a.x_centro <= b.x_centro else -1
        oa = Ordem(direcao=s, animacoes=("dormindo",) if self.deitar_a else _SENTADO, terminou=True)
        ob = None if self.soneca else Ordem(direcao=-s, animacoes=_SENTADO, terminou=True)
        return oa, ob

    def _sentar_juntos(self, a: Participante, b: Participante, s: int, duracao: float,
                       fala_a: str | None, fala_b: str | None) -> tuple[Ordem, Ordem]:
        oa = Ordem(direcao=s, animacoes=_SENTADO)
        ob = Ordem(direcao=-s, animacoes=_SENTADO)
        if fala_a and self._falar_uma_vez("fim_a", 0.0):
            oa.reacao = fala_a
        if fala_b and self._falar_uma_vez("fim_b", 0.4):
            ob.reacao = fala_b
        if self._t_fase >= duracao:
            self._terminou = True
            oa.terminou = ob.terminou = True
        return oa, ob

    # -- cumprimentar --------------------------------------------------------

    def _cumprimentar(self, a: Participante, b: Participante) -> tuple[Ordem, Ordem]:
        alvo_a, alvo_b, s = self._alvos_lado_a_lado(a, b, 0.55)
        if self.fase == "aproximar":
            oa, chegou_a = self._andar_ate(a, alvo_a, s)
            ob, chegou_b = self._andar_ate(b, alvo_b, -s, 0.6)
            if (chegou_a and chegou_b) or self._t_fase >= _APROXIMAR_MAX:
                self._mudar_fase("cheirar")
            return oa, ob

        if self.fase == "cheirar":
            oa = Ordem(direcao=s, animacoes=_PARADO)
            ob = Ordem(direcao=-s, animacoes=_PARADO)
            if self._falar_uma_vez("oi_a", 0.1):
                oa.reacao = f"{a.voz}?"
            if self._falar_uma_vez("oi_b", 1.2):
                ob.reacao = "♥" if a.especie == b.especie else f"{b.voz}!"
            if self._falar_uma_vez("oi_a2", 2.2):
                oa.reacao = "♥"
            if self._t_fase >= 3.0:
                self._mudar_fase("fim")
            return oa, ob

        return self._sentar_juntos(a, b, s, 1.4, None, None)

    # -- pega-pega -----------------------------------------------------------

    def _pega_pega(self, a: Participante, b: Participante) -> tuple[Ordem, Ordem]:
        pets = (a, b)
        fug, per = pets[self._fugitivo], pets[1 - self._fugitivo]
        dx = fug.x_centro - per.x_centro
        perto = (fug.largura + per.largura) / 2.0

        if self.fase == "fim":
            s = 1 if a.x_centro <= b.x_centro else -1
            fala_a = "ufa!" if self._fugitivo == 0 else "♥"
            fala_b = "♥" if self._fugitivo == 0 else "ufa!"
            return self._sentar_juntos(a, b, s, 1.6, fala_a, fala_b)

        if self.fase == "pegou":
            o_fug = Ordem(direcao=_sinal(-dx), animacoes=_PARADO)
            o_per = Ordem(direcao=_sinal(dx), animacoes=_PARADO)
            if self._falar_uma_vez(f"pegou{self._trocas}", 0.0):
                o_per.reacao = "peguei!"
            if self._t_fase >= 0.8:
                self._fugitivo = 1 - self._fugitivo  # quem foi pego vira o pegador
                self._mudar_fase("correr")
                if self.tempo >= self._duracao_pega or self._trocas >= 3:
                    self._mudar_fase("fim")
            return self._na_ordem(o_fug, o_per)

        # correr
        d = _sinal(dx)
        margem = fug.largura * 0.35
        frente = fug.x_centro + d * fug.largura / 2.0
        encurralado = frente >= self._dir - margem or frente <= self._esq + margem
        if encurralado and self.tempo >= self._encurralado_ate:
            self._encurralado_ate = self.tempo + 1.2
            self._vai_pular = self._rng.random() < 0.5
        voltando = self.tempo < self._encurralado_ate
        if voltando:  # encurralado: corre de volta para o meio do chão
            d = 1 if fug.x_centro < (self._esq + self._dir) / 2.0 else -1

        o_fug = Ordem(vx=d * fug.velocidade * 1.4, direcao=d, animacoes=_CORRENDO)
        o_per = Ordem(vx=_sinal(dx) * per.velocidade * 1.75, direcao=_sinal(dx), animacoes=_CORRENDO)
        contando = self._trocas > 0 and self._t_fase < 1.0  # dá vantagem a quem foge
        if contando:
            o_per = Ordem(direcao=_sinal(dx), animacoes=_PARADO)
        if self._falar_uma_vez(f"corre{self._trocas}", 0.1):
            o_per.reacao = f"{per.voz}! {per.voz}!"

        indo_para_o_outro = _sinal(-dx) == d
        if (voltando and self._vai_pular and indo_para_o_outro and fug.no_chao
                and abs(dx) < perto * 1.8):
            self._vai_pular = False
            o_fug.pular = (d * fug.altura * 4.5, -fug.altura * 5.5)
            o_fug.reacao = "hop!"
        elif abs(dx) < perto * 0.5 and fug.no_chao and per.no_chao and self._t_fase >= 2.0:
            self._trocas += 1
            self._mudar_fase("pegou")

        if self.tempo >= self._duracao_pega + 4.0:  # demorou demais: encerra mesmo assim
            self._mudar_fase("fim")
        return self._na_ordem(o_fug, o_per)

    def _na_ordem(self, o_fug: Ordem, o_per: Ordem) -> tuple[Ordem, Ordem]:
        return (o_fug, o_per) if self._fugitivo == 0 else (o_per, o_fug)

    # -- lutinha -------------------------------------------------------------

    def _lutinha(self, a: Participante, b: Participante) -> tuple[Ordem, Ordem]:
        alvo_a, alvo_b, s = self._alvos_lado_a_lado(a, b, 0.8)
        if self.fase == "aproximar":
            oa, chegou_a = self._andar_ate(a, alvo_a, s, 1.3)
            ob, chegou_b = self._andar_ate(b, alvo_b, -s, 1.3)
            if (chegou_a and chegou_b) or self._t_fase >= _APROXIMAR_MAX:
                self._mudar_fase("lutar")
                self._proximo_pulo = 0.3
            return oa, ob

        if self.fase == "lutar":
            brincando = ("brincando", "parado")
            oa = Ordem(direcao=s, animacoes=brincando)
            ob = Ordem(direcao=-s, animacoes=brincando)
            # se se afastaram demais com os pulos, chegam perto de novo
            distancia = abs(a.x_centro - b.x_centro)
            if distancia > (a.largura + b.largura) / 2.0 * 1.3:
                oa, _ = self._andar_ate(a, alvo_a, s)
                ob, _ = self._andar_ate(b, alvo_b, -s)
            if self._falar_uma_vez("grr_a", 0.2):
                oa.reacao = _som_bravo(a)
            if self._falar_uma_vez("grr_b", 0.9):
                ob.reacao = _som_bravo(b)
            if self._t_fase >= self._proximo_pulo:
                self._proximo_pulo = self._t_fase + 0.6
                quem, o, olhar = (a, oa, s) if self._vez == 0 else (b, ob, -s)
                if quem.no_chao:
                    # longe: pula em cima do outro; já colado: pulinho para trás
                    ideal = (a.largura + b.largura) / 2.0 * 0.8
                    sentido = olhar if distancia > ideal else -olhar
                    o.pular = (sentido * quem.altura * 0.6, -quem.altura * 3.8)
                self._vez = 1 - self._vez
            if self._t_fase >= self._duracao_luta:
                self._mudar_fase("fim")
            return oa, ob

        return self._sentar_juntos(a, b, s, 1.4, "♥", "♥")

    # -- batalha amigável (poderes) ------------------------------------------

    def _batalha(self, a: Participante, b: Participante) -> tuple[Ordem, Ordem]:
        alvo_a, alvo_b, s = self._alvos_lado_a_lado(a, b, 2.5)
        if self.fase == "aproximar":
            oa, chegou_a = self._andar_ate(a, alvo_a, s, 1.35)
            ob, chegou_b = self._andar_ate(b, alvo_b, -s, 1.35)
            if self._falar_uma_vez("desafio_a", 0.1):
                oa.reacao = f"{a.voz}!"
            if self._falar_uma_vez("desafio_b", 0.5):
                ob.reacao = f"{b.voz}!"
            if (chegou_a and chegou_b) or self._t_fase >= _APROXIMAR_MAX:
                self._mudar_fase("batalhar")
                self._turno_atual = 0
                self._desvio_feito = False
            return oa, ob

        if self.fase == "batalhar":
            atacando = ("atacando", "brincando", "parado")
            oa = Ordem(direcao=s, animacoes=_PARADO)
            ob = Ordem(direcao=-s, animacoes=_PARADO)

            atacante_e_a = (self._turno_atual % 2) == 0
            atacante, defensor = (a, b) if atacante_e_a else (b, a)
            o_at, o_def = (oa, ob) if atacante_e_a else (ob, oa)
            olhar_def = -s if atacante_e_a else s

            if self._t_fase < 0.85:
                o_at.animacoes = atacando
            if self._falar_uma_vez(f"golpe_{self._turno_atual}", 0.15):
                o_at.usar_poder_em = (defensor.x_centro, defensor.y_centro)
            if not self._desvio_feito and self._t_fase >= 0.45:
                self._desvio_feito = True
                if defensor.no_chao:
                    o_def.pular = (-olhar_def * defensor.altura * 0.5, -defensor.altura * 3.8)
                o_def.reacao = self._rng.choice(("uau!", "opa!", "desviou!", "boa!"))
            if self._t_fase >= 1.75:
                self._turno_atual += 1
                self._desvio_feito = False
                self._t_fase = 0.0
                if self._turno_atual >= self._turnos_batalha:
                    self._mudar_fase("fim")
            return oa, ob

        return self._sentar_juntos(a, b, s, 1.6, "gg! ♥", "boa luta! ♥")

    # -- soneca --------------------------------------------------------------

    def _soneca(self, a: Participante, b: Participante) -> tuple[Ordem, None]:
        if not b.dormindo:  # o outro acordou: não tem mais soneca
            self.cancelar()
            return Ordem(animacoes=_PARADO, terminou=True), None
        lado = 1 if a.x_centro >= b.x_centro else -1
        alvo = self._prender(b.x_centro + lado * (a.largura + b.largura) / 2.0 * 0.7, a)
        olhar = -lado
        if self.fase == "aproximar":
            oa, chegou = self._andar_ate(a, alvo, olhar)
            if chegou or self._t_fase >= _APROXIMAR_MAX:
                self._mudar_fase("deitar")
            return oa, None
        oa = Ordem(direcao=olhar, animacoes=("dormindo",))
        if self._falar_uma_vez("zzz", 0.0):
            oa.reacao = "zzz…"
        if self._t_fase >= 0.6:
            self.deitar_a = True
            self._terminou = True
            oa.terminou = True
        return oa, None


class Agenda:
    """Decide quando dois pets vão conviver e quais.

    ``atualizar`` recebe os pets livres (índice, Participante) e, de tempos em tempos,
    devolve ``(tipo, índice de a, índice de b)``. Só junta pets da mesma tela, e quem
    está dormindo só entra como o "b" de uma soneca.
    """

    def __init__(
        self,
        rng: random.Random | None = None,
        *,
        intervalo: tuple[float, float] = (20.0, 45.0),
        primeiro: float = 12.0,
    ) -> None:
        self._rng = rng or random.Random()
        self._intervalo = intervalo
        self._espera = float(primeiro)

    @property
    def espera(self) -> float:
        return self._espera

    def adiar(self, segundos: float | None = None) -> None:
        self._espera = segundos if segundos is not None else self._rng.uniform(*self._intervalo)

    def atualizar(
        self, dt: float, livres: Sequence[tuple[int, Participante]]
    ) -> tuple[TipoConvivio, int, int] | None:
        self._espera -= dt
        if self._espera > 0:
            return None
        self.adiar()
        return self.escolher(livres)

    def escolher(
        self, livres: Sequence[tuple[int, Participante]], *, permitir_soneca: bool = True
    ) -> tuple[TipoConvivio, int, int] | None:
        pares: list[tuple[int, Participante, int, Participante]] = []
        for i, (ia, pa) in enumerate(livres):
            for ib, pb in livres[i + 1:]:
                if pa.monitor != pb.monitor or not (pa.no_chao and pb.no_chao):
                    continue
                if pa.dormindo and pb.dormindo:
                    continue
                pares.append((ia, pa, ib, pb))
        if not pares:
            return None
        ia, pa, ib, pb = self._rng.choice(pares)
        if pa.dormindo or pb.dormindo:
            if not permitir_soneca or self._rng.random() >= 0.6:
                return None
            if pa.dormindo:  # "a" é sempre o acordado
                ia, pa, ib, pb = ib, pb, ia, pa
            return TipoConvivio.SONECA, ia, ib
        if self._rng.random() < 0.5:
            ia, pa, ib, pb = ib, pb, ia, pa
        return escolher_tipo(pa, pb, self._rng), ia, ib


def distancia(a: Participante, b: Participante) -> float:
    return math.fabs(a.x_centro - b.x_centro)
