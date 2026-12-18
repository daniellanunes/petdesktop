"""Posição, limites horizontais e queda do pet. Ver docs/ARQUITETURA.md §4.2.

Python puro: não conhece Qt nem o estado do pet (``comportamento.py``). Todas as
coordenadas estão em **pixels físicos**. ``x``/``y`` são o canto superior esquerdo
da janela.

Fases:

* ``NO_CHAO``: ``y`` fica preso à linha do chão. ``atualizar(dt, vx)`` anda e
  devolve True ao bater numa borda.
* ``NO_AR``: gravidade até pousar. A velocidade horizontal herdada do arremesso
  sofre arrasto e é refletida nas bordas. ``velocidade_x`` é ignorada. Ao tocar o
  chão, ``pousou`` fica True durante aquele passo.
* ``ARRASTADO``: a posição vem de ``arrastar_para``. ``atualizar`` só estima a
  velocidade do mouse, que é herdada no ``soltar()``.

Os parâmetros físicos usam a **altura do pet** como unidade (alturas/s,
alturas/s²). Assim a queda parece igual em qualquer DPI sem este módulo conhecer
a escala.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from enum import Enum

from pet_desktop.barra_tarefas import Retangulo

__all__ = ["Fase", "Movimento", "ParametrosFisica"]

logger = logging.getLogger(__name__)

# Abaixo disso (px/s), a velocidade horizontal no ar é zerada para não "escorregar" para sempre.
_VELOCIDADE_DESPREZIVEL = 1.0
# Desnível mínimo (px) para o pet cair, em vez de só reposicionar, quando o chão desce.
_DESNIVEL_MINIMO_QUEDA = 1.0


class Fase(Enum):
    NO_CHAO = "no_chao"
    NO_AR = "no_ar"
    ARRASTADO = "arrastado"


def _exigir_finito(valor: object, nome: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise TypeError(f"{nome} deve ser numérico (recebido {type(valor).__name__})")
    if not math.isfinite(valor):
        raise ValueError(f"{nome} deve ser finito (recebido {valor!r})")
    return float(valor)


def _passo_de_tempo(dt: object) -> float:
    """Tipo errado é bug e levanta erro. dt negativo, NaN ou infinito vira 0 e não derruba o loop."""
    if isinstance(dt, bool) or not isinstance(dt, (int, float)):
        raise TypeError(f"dt deve ser numérico (recebido {type(dt).__name__})")
    if not math.isfinite(dt) or dt <= 0:
        if dt != 0:
            logger.debug("dt inválido ignorado: %r", dt)
        return 0.0
    return float(dt)


def _velocidade_segura(vx: object) -> float:
    if isinstance(vx, bool) or not isinstance(vx, (int, float)):
        raise TypeError(f"velocidade_x deve ser numérica (recebido {type(vx).__name__})")
    if not math.isfinite(vx):
        logger.debug("velocidade_x inválida ignorada: %r", vx)
        return 0.0
    return float(vx)


def _validar_dimensoes(largura: object, altura: object, margem_pe: object) -> tuple[int, int, int]:
    for nome, valor in (("largura", largura), ("altura", altura), ("margem_pe", margem_pe)):
        if isinstance(valor, bool) or not isinstance(valor, int):
            raise TypeError(f"{nome} deve ser int (recebido {valor!r})")
    if largura <= 0 or altura <= 0:  # type: ignore[operator]
        raise ValueError(f"largura e altura devem ser > 0 (recebido {largura}x{altura})")
    if not 0 <= margem_pe < altura:  # type: ignore[operator]
        raise ValueError(f"margem_pe deve estar em [0, altura) (recebido {margem_pe} para altura {altura})")
    return int(largura), int(altura), int(margem_pe)  # type: ignore[arg-type]


def _limitar(valor: float, minimo: float, maximo: float) -> float:
    return max(minimo, min(valor, maximo))


@dataclass(frozen=True)
class ParametrosFisica:
    """Física da queda, em unidades de altura do pet (independentes de DPI)."""

    gravidade: float = 25.0                  # alturas/s²
    velocidade_terminal: float = 30.0        # alturas/s
    arrasto_ar: float = 1.2                  # 1/s; decaimento exponencial do vx no ar
    restituicao_parede: float = 0.4          # fração do vx que sobra ao quicar na borda
    velocidade_lancamento_max: float = 15.0  # alturas/s; limite por eixo ao soltar
    suavizacao_arrasto: float = 0.06         # s; constante de tempo da média da velocidade do mouse

    def __post_init__(self) -> None:
        for nome in (
            "gravidade", "velocidade_terminal", "arrasto_ar",
            "restituicao_parede", "velocidade_lancamento_max", "suavizacao_arrasto",
        ):
            _exigir_finito(getattr(self, nome), nome)
        if self.gravidade <= 0 or self.velocidade_terminal <= 0 or self.suavizacao_arrasto <= 0:
            raise ValueError("gravidade, velocidade_terminal e suavizacao_arrasto devem ser > 0")
        if self.arrasto_ar < 0 or self.velocidade_lancamento_max < 0:
            raise ValueError("arrasto_ar e velocidade_lancamento_max devem ser >= 0")
        if not 0 <= self.restituicao_parede <= 1:
            raise ValueError("restituicao_parede deve estar em [0, 1]")


class Movimento:
    """Posição da janela do pet e sua física 1D, com queda."""

    def __init__(
        self,
        largura: int,
        altura: int,
        margem_pe: int = 0,
        *,
        fisica: ParametrosFisica | None = None,
    ) -> None:
        self._largura, self._altura, self._margem_pe = _validar_dimensoes(largura, altura, margem_pe)
        if fisica is not None and not isinstance(fisica, ParametrosFisica):
            raise TypeError("fisica deve ser ParametrosFisica")
        self._fisica = fisica or ParametrosFisica()
        self._x = 0.0
        self._y = 0.0
        self._chao: Retangulo | None = None
        self._teto: int | None = None
        self._fase = Fase.NO_CHAO
        self._vx_ar = 0.0
        self._vy = 0.0
        self._pousou = False
        self._ref_arrasto = (0.0, 0.0)
        self._vel_arrasto = (0.0, 0.0)

    def __repr__(self) -> str:
        return f"Movimento(x={self._x:.1f}, y={self._y:.1f}, fase={self._fase.name}, chao={self._chao})"

    # -- leitura -------------------------------------------------------------

    @property
    def x(self) -> float:
        return self._x

    @property
    def y(self) -> float:
        return self._y

    @property
    def posicao(self) -> tuple[int, int]:
        """(x, y) arredondados (meio para cima) para ``janela.apresentar``."""
        return math.floor(self._x + 0.5), math.floor(self._y + 0.5)

    @property
    def chao(self) -> Retangulo | None:
        return self._chao

    @property
    def teto(self) -> int | None:
        return self._teto

    @property
    def largura(self) -> int:
        return self._largura

    @property
    def altura(self) -> int:
        return self._altura

    @property
    def margem_pe(self) -> int:
        return self._margem_pe

    @property
    def fisica(self) -> ParametrosFisica:
        return self._fisica

    @property
    def fase(self) -> Fase:
        return self._fase

    @property
    def no_chao(self) -> bool:
        return self._fase is Fase.NO_CHAO

    @property
    def caindo(self) -> bool:
        return self._fase is Fase.NO_AR

    @property
    def arrastado(self) -> bool:
        return self._fase is Fase.ARRASTADO

    @property
    def pousou(self) -> bool:
        """True apenas depois do ``atualizar`` em que o pet tocou o chão."""
        return self._pousou

    @property
    def velocidade(self) -> tuple[float, float]:
        """(vx, vy) em px/s. No ar é a velocidade física, arrastando é a estimada do mouse e no chão é (0, 0)."""
        if self._fase is Fase.NO_AR:
            return self._vx_ar, self._vy
        if self._fase is Fase.ARRASTADO:
            return self._vel_arrasto
        return 0.0, 0.0

    @property
    def y_chao(self) -> int | None:
        """``y`` da janela com as patas na linha do chão, ou None sem chão definido."""
        if self._chao is None:
            return None
        return self._chao.topo - self._altura + self._margem_pe

    # -- configuração --------------------------------------------------------

    def definir_chao(self, chao: Retangulo, *, teto: int | None = None, cair: bool = False) -> None:
        """Define o chão (ex.: ``EstadoChao.chao``) e reposiciona o pet.

        * ``teto``: menor ``y`` permitido para a janela (ex.: ``EstadoChao.area_util.topo``).
          Impede que um arremesso tire o pet pelo topo da tela.
        * ``cair``: se o chão descer com o pet apoiado, ele cai até o novo chão em vez
          de ser teletransportado. Use False ao trocar de monitor.

        Sempre prende ``x`` entre as bordas. Depois de trocar de monitor, chame
        ``centralizar()`` ou ``posicionar()``.
        """
        if not isinstance(chao, Retangulo):
            raise TypeError(f"chao deve ser Retangulo (recebido {type(chao).__name__})")
        if chao.largura <= 0:
            raise ValueError(f"chão sem largura: {chao}")
        if teto is not None and (isinstance(teto, bool) or not isinstance(teto, int)):
            raise TypeError(f"teto deve ser int ou None (recebido {teto!r})")

        havia_chao = self._chao is not None
        self._chao = chao
        self._teto = teto
        self._x = self._prender_x(self._x)
        y_chao = float(self.y_chao)  # type: ignore[arg-type]

        if self._fase is Fase.NO_CHAO:
            if cair and havia_chao and y_chao - self._y > _DESNIVEL_MINIMO_QUEDA:
                self._fase = Fase.NO_AR
                self._vx_ar = self._vy = 0.0
            else:
                self._y = y_chao
        else:
            # No ar ou arrastado: só garante que não fique abaixo do chão nem acima do teto.
            # Se ficar exatamente no chão, o próximo passo no ar faz o pouso.
            self._y = self._prender_y(self._y)

    def redimensionar(self, largura: int, altura: int, margem_pe: int) -> None:
        """Mudança de DPI ou escala: mantém o centro horizontal e a linha das patas."""
        nova_largura, nova_altura, nova_margem = _validar_dimensoes(largura, altura, margem_pe)
        centro = self._x + self._largura / 2
        linha_pes = self._y + self._altura - self._margem_pe
        proporcao = nova_altura / self._altura

        self._largura, self._altura, self._margem_pe = nova_largura, nova_altura, nova_margem
        self._x = self._prender_x(centro - nova_largura / 2)
        if self._fase is Fase.NO_CHAO and self._chao is not None:
            self._y = float(self.y_chao)  # type: ignore[arg-type]
        else:
            self._y = self._prender_y(linha_pes - nova_altura + nova_margem)
        # As velocidades estão em px. Escalar mantém a trajetória coerente com o novo tamanho.
        self._vx_ar *= proporcao
        self._vy *= proporcao
        self._vel_arrasto = (self._vel_arrasto[0] * proporcao, self._vel_arrasto[1] * proporcao)
        self._ref_arrasto = (self._x, self._y)

    def posicionar(self, x: float) -> None:
        """Move horizontalmente, respeitando as bordas do chão."""
        self._x = self._prender_x(_exigir_finito(x, "x"))
        if self._fase is Fase.ARRASTADO:
            self._ref_arrasto = (self._x, self._y)

    def centralizar(self) -> None:
        """Põe o pet no meio do chão (útil ao nascer ou trocar de monitor)."""
        if self._chao is not None:
            self.posicionar(self._chao.esquerda + (self._chao.largura - self._largura) / 2)

    # -- tick ----------------------------------------------------------------

    def atualizar(self, dt: float, velocidade_x: float = 0.0) -> bool:
        """Avança a física. ``velocidade_x`` em px físicos/s, com sinal (só vale no chão).

        Devolve True se o pet bateu numa borda do chão andando em direção a ela, ou
        se quicou nela durante a queda. Depois de chamar, consulte ``pousou``.
        """
        self._pousou = False
        dt = _passo_de_tempo(dt)
        vx = _velocidade_segura(velocidade_x)
        if dt == 0.0:
            return False
        if self._fase is Fase.ARRASTADO:
            self._estimar_velocidade_arrasto(dt)
            return False
        if self._chao is None:
            return False
        if self._fase is Fase.NO_AR:
            return self._passo_no_ar(dt)
        return self._passo_no_chao(dt, vx)

    def pular(self, vx: float, vy: float) -> bool:
        """Dá um pulo a partir do chão (vy negativo = para cima). Devolve True se pulou."""
        if self._fase is not Fase.NO_CHAO or self._chao is None:
            return False
        vx, vy = _velocidade_segura(vx), _velocidade_segura(vy)
        limite = self._fisica.velocidade_lancamento_max * self._altura
        self._vx_ar = _limitar(vx, -limite, limite)
        self._vy = _limitar(vy, -limite, limite)
        self._fase = Fase.NO_AR
        return True

    # -- arrastar ------------------------------------------------------------

    def agarrar(self) -> None:
        """Começa um arrasto. A física fica suspensa até ``soltar``."""
        self._fase = Fase.ARRASTADO
        self._vx_ar = self._vy = 0.0
        self._vel_arrasto = (0.0, 0.0)
        self._ref_arrasto = (self._x, self._y)

    def arrastar_para(self, x: float, y: float) -> None:
        """Posiciona o canto superior esquerdo da janela durante o arrasto.

        Agarra automaticamente se necessário. Coordenadas não finitas são ignoradas.
        """
        if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            raise TypeError("x e y devem ser numéricos")
        if not (math.isfinite(x) and math.isfinite(y)):
            logger.debug("posição de arrasto inválida ignorada: (%r, %r)", x, y)
            return
        if self._fase is not Fase.ARRASTADO:
            self.agarrar()
        self._x = self._prender_x(float(x))
        self._y = self._prender_y(float(y))

    def soltar(self) -> None:
        """Encerra o arrasto: o pet cai com a velocidade do mouse, limitada por eixo."""
        if self._fase is not Fase.ARRASTADO:
            return
        limite = self._fisica.velocidade_lancamento_max * self._altura
        vx, vy = self._vel_arrasto
        self._vx_ar = _limitar(vx, -limite, limite)
        self._vy = _limitar(vy, -limite, limite)
        self._vel_arrasto = (0.0, 0.0)
        self._fase = Fase.NO_AR

    # -- interno -------------------------------------------------------------

    def _limites_x(self) -> tuple[float, float] | None:
        """Faixa permitida para ``x``. Se o chão for mais estreito que o pet, a faixa é só o centro."""
        if self._chao is None:
            return None
        minimo = float(self._chao.esquerda)
        maximo = float(self._chao.direita - self._largura)
        if maximo < minimo:
            centro = self._chao.esquerda + (self._chao.largura - self._largura) / 2
            return centro, centro
        return minimo, maximo

    def _prender_x(self, x: float) -> float:
        limites = self._limites_x()
        return x if limites is None else _limitar(x, *limites)

    def _prender_y(self, y: float) -> float:
        y_chao = self.y_chao
        if y_chao is not None:
            y = min(y, float(y_chao))
        if self._teto is not None:
            teto = self._teto if y_chao is None else min(self._teto, y_chao)
            y = max(y, float(teto))
        return y

    def _passo_no_chao(self, dt: float, vx: float) -> bool:
        self._y = float(self.y_chao)  # type: ignore[arg-type]
        if vx == 0.0:
            return False
        minimo, maximo = self._limites_x()  # type: ignore[misc]
        if maximo <= minimo:  # chão mais estreito que o pet: não anda e não fica virando a cada tick
            self._x = minimo
            return False
        novo = self._x + vx * dt
        if vx < 0 and novo <= minimo:
            self._x = minimo
            return True
        if vx > 0 and novo >= maximo:
            self._x = maximo
            return True
        self._x = novo
        return False

    def _passo_no_ar(self, dt: float) -> bool:
        f, h = self._fisica, self._altura
        # Euler semi-implícito: atualiza a velocidade e depois a posição.
        self._vy = min(self._vy + f.gravidade * h * dt, f.velocidade_terminal * h)
        if f.arrasto_ar > 0:
            self._vx_ar *= math.exp(-f.arrasto_ar * dt)
        if abs(self._vx_ar) < _VELOCIDADE_DESPREZIVEL:
            self._vx_ar = 0.0

        bateu = False
        minimo, maximo = self._limites_x()  # type: ignore[misc]
        if maximo <= minimo:
            self._x, self._vx_ar = minimo, 0.0
        else:
            novo = self._x + self._vx_ar * dt
            if novo < minimo or novo > maximo:
                bateu = (novo < minimo and self._vx_ar < 0) or (novo > maximo and self._vx_ar > 0)
                novo = _limitar(novo, minimo, maximo)
                self._vx_ar = -self._vx_ar * f.restituicao_parede
            self._x = novo

        self._y += self._vy * dt
        if self._teto is not None and self._y < self._teto:
            self._y = float(self._teto)
            self._vy = max(self._vy, 0.0)  # bateu no teto: começa a descer
        if self._y >= self.y_chao:  # type: ignore[operator]
            self._pousar()
        return bateu

    def _pousar(self) -> None:
        self._y = float(self.y_chao)  # type: ignore[arg-type]
        self._fase = Fase.NO_CHAO
        self._vx_ar = self._vy = 0.0
        self._pousou = True

    def _estimar_velocidade_arrasto(self, dt: float) -> None:
        """Média exponencial da velocidade do mouse, herdada no ``soltar``."""
        ref_x, ref_y = self._ref_arrasto
        inst_x = (self._x - ref_x) / dt
        inst_y = (self._y - ref_y) / dt
        alfa = 1.0 - math.exp(-dt / self._fisica.suavizacao_arrasto)
        vx, vy = self._vel_arrasto
        self._vel_arrasto = (vx + (inst_x - vx) * alfa, vy + (inst_y - vy) * alfa)
        self._ref_arrasto = (self._x, self._y)
