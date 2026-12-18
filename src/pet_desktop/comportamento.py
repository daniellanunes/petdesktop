"""Máquina de estados do pet. Decide *o que* ele faz, nunca *onde* ele está.

Python puro: sem Qt, sem Win32 e sem pixels. Ver docs/ARQUITETURA.md §4.3.

Estados:

* **Automáticos** (sorteados pelos pesos do perfil): PARADO, ANDANDO, CORRENDO
  (opcional), SENTADO e DORMINDO. Cada um dura um tempo sorteado em [mín, máx].
  DORMINDO só pode ser alcançado a partir de SENTADO.
* **De evento** (nunca sorteados e sem prazo): ARRASTADO, enquanto o usuário
  segura o pet, e CAINDO, do momento em que ele é solto até ``ao_pousar()``.

``Estado.value`` é o nome da animação no pet.json. Se a animação não existir, o
``sprites.py`` usa ``parado``.

Uso no tick. O ``main`` faz a ponte com ``movimento.py``::

    comportamento.atualizar(dt)
    vx = comportamento.fator_vx() * sprites.velocidade_fisica
    if movimento.atualizar(dt, vx):
        comportamento.ao_bater_na_borda()
    if movimento.pousou:
        comportamento.ao_pousar()
    elif movimento.caindo:
        comportamento.cair()          # o chão sumiu sob o pet; é no-op se já estiver caindo
    sprites.tocar(comportamento.animacao, comportamento.direcao)

Arrastar (quando a janela deixar de ser atravessável)::

    comportamento.agarrar();  movimento.agarrar()
    movimento.arrastar_para(x, y)            # a cada movimento do mouse
    comportamento.soltar();   movimento.soltar()
"""

from __future__ import annotations

import logging
import math
import random
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any

__all__ = [
    "ESTADOS_AUTOMATICOS",
    "ESTADOS_DE_EVENTO",
    "ESTADOS_EM_MOVIMENTO",
    "FATORES_VELOCIDADE_PADRAO",
    "Comportamento",
    "Direcao",
    "Estado",
    "PerfilComportamento",
    "PerfilInvalidoError",
    "indice_quadro",
]

logger = logging.getLogger(__name__)

# Proteção contra laço infinito quando um dt grande encontra durações muito curtas.
_MAX_TRANSICOES_POR_PASSO = 16
# Margem que evita perder um quadro por erro de arredondamento (ex.: 0.75 * 4 = 2.9999…).
_EPSILON_QUADRO = 1e-9


class PerfilInvalidoError(ValueError):
    """Bloco ``comportamento`` inválido. ``campo`` aponta o caminho no pet.json.

    O ``sprites.py`` pode converter este erro em ``PetInvalidoError``, preservando
    a mensagem. Este módulo não importa o ``sprites``, para não criar ciclo.
    """

    def __init__(self, campo: str, mensagem: str) -> None:
        super().__init__(f"{campo}: {mensagem}")
        self.campo = campo


class Estado(Enum):
    """O que o pet está fazendo. ``value`` é o nome da animação."""

    PARADO = "parado"
    ANDANDO = "andando"
    CORRENDO = "correndo"
    SENTADO = "sentado"
    DORMINDO = "dormindo"
    CAINDO = "caindo"
    ARRASTADO = "arrastado"

    @property
    def automatico(self) -> bool:
        return self in ESTADOS_AUTOMATICOS

    @property
    def em_movimento(self) -> bool:
        return self in ESTADOS_EM_MOVIMENTO


class Direcao(Enum):
    ESQUERDA = -1
    DIREITA = 1

    @property
    def oposta(self) -> Direcao:
        return Direcao.DIREITA if self is Direcao.ESQUERDA else Direcao.ESQUERDA


ESTADOS_AUTOMATICOS = frozenset(
    {Estado.PARADO, Estado.ANDANDO, Estado.CORRENDO, Estado.SENTADO, Estado.DORMINDO}
)
ESTADOS_DE_EVENTO = frozenset({Estado.CAINDO, Estado.ARRASTADO})
ESTADOS_EM_MOVIMENTO = frozenset({Estado.ANDANDO, Estado.CORRENDO})

# Multiplicam a velocidade base do pet (sprites.velocidade_fisica).
FATORES_VELOCIDADE_PADRAO: Mapping[Estado, float] = MappingProxyType(
    {Estado.ANDANDO: 1.0, Estado.CORRENDO: 2.0}
)

_CHAVES_BLOCO = frozenset({"duracao", "proximos", "fator_velocidade"})
_NOMES_CONFIGURAVEIS = ", ".join(e.value for e in Estado if e in ESTADOS_AUTOMATICOS)


# ---------------------------------------------------------------------------
# Funções auxiliares puras
# ---------------------------------------------------------------------------


def indice_quadro(tempo: float, quadros: int, fps: float, loop: bool = True) -> int:
    """Índice do quadro de uma animação após ``tempo`` segundos. Função pura.

    Com ``loop`` o índice volta ao 0. Sem ``loop`` ele para no último quadro.
    """
    if isinstance(quadros, bool) or not isinstance(quadros, int) or quadros < 1:
        raise ValueError(f"quadros deve ser um inteiro >= 1 (recebido {quadros!r})")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps) or fps <= 0:
        raise ValueError(f"fps deve ser um número finito > 0 (recebido {fps!r})")
    if not isinstance(tempo, (int, float)) or not math.isfinite(tempo) or tempo <= 0:
        return 0
    n = math.floor(tempo * fps + _EPSILON_QUADRO)
    return n % quadros if loop else min(n, quadros - 1)


def _passo_de_tempo(dt: object) -> float:
    """Normaliza o dt. Tipo errado é bug e levanta erro. Valor absurdo vira 0 e não derruba o loop."""
    if isinstance(dt, bool) or not isinstance(dt, (int, float)):
        raise TypeError(f"dt deve ser numérico (recebido {type(dt).__name__})")
    if not math.isfinite(dt) or dt <= 0:
        if dt != 0:
            logger.debug("dt inválido ignorado: %r", dt)
        return 0.0
    return float(dt)


def _numero(valor: object, campo: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise PerfilInvalidoError(campo, f"esperado um número, recebido {valor!r}")
    if not math.isfinite(valor):
        raise PerfilInvalidoError(campo, f"número precisa ser finito, recebido {valor!r}")
    return float(valor)


def _estado_por_nome(nome: object, campo: str) -> Estado:
    if not isinstance(nome, str):
        raise PerfilInvalidoError(campo, f"nome de estado deve ser texto, recebido {nome!r}")
    try:
        return Estado(nome)
    except ValueError:
        raise PerfilInvalidoError(
            campo, f"estado desconhecido {nome!r}; válidos: {_NOMES_CONFIGURAVEIS}"
        ) from None


def _estado_automatico(chave: object, prefixo: str) -> Estado:
    if not isinstance(chave, Estado):
        raise PerfilInvalidoError(prefixo, f"chave {chave!r} não é um Estado")
    if chave not in ESTADOS_AUTOMATICOS:
        raise PerfilInvalidoError(
            f"{prefixo}.{chave.value}",
            "estado controlado por evento (agarrar/soltar/pousar); não entra no sorteio",
        )
    return chave


def _validar_duracoes(bruto: object) -> dict[Estado, tuple[float, float]]:
    if not isinstance(bruto, Mapping):
        raise PerfilInvalidoError("comportamento", "duracoes deve ser um mapeamento Estado -> (mín, máx)")
    saida: dict[Estado, tuple[float, float]] = {}
    for chave, faixa in bruto.items():
        estado = _estado_automatico(chave, "comportamento")
        campo = f"comportamento.{estado.value}.duracao"
        if isinstance(faixa, (str, bytes)):
            raise PerfilInvalidoError(campo, "esperado [mín, máx] em segundos")
        try:
            minimo_bruto, maximo_bruto = faixa  # type: ignore[misc]
        except (TypeError, ValueError):
            raise PerfilInvalidoError(campo, f"esperado [mín, máx] em segundos, recebido {faixa!r}") from None
        minimo, maximo = _numero(minimo_bruto, campo), _numero(maximo_bruto, campo)
        if minimo < 0 or maximo <= 0 or minimo > maximo:
            raise PerfilInvalidoError(campo, f"exige 0 <= mín <= máx e máx > 0 (recebido [{minimo}, {maximo}])")
        saida[estado] = (minimo, maximo)
    return saida


def _validar_transicoes(
    bruto: object, duracoes: Mapping[Estado, tuple[float, float]]
) -> dict[Estado, Mapping[Estado, int]]:
    if not isinstance(bruto, Mapping):
        raise PerfilInvalidoError("comportamento", "transicoes deve ser um mapeamento Estado -> {Estado: peso}")
    saida: dict[Estado, Mapping[Estado, int]] = {}
    for chave, destinos in bruto.items():
        origem = _estado_automatico(chave, "comportamento")
        campo = f"comportamento.{origem.value}.proximos"
        if origem not in duracoes:
            raise PerfilInvalidoError(f"comportamento.{origem.value}.duracao", "obrigatório")
        if not isinstance(destinos, Mapping):
            raise PerfilInvalidoError(campo, "esperado um objeto {estado: peso}")
        pesos: dict[Estado, int] = {}
        for chave_destino, peso in destinos.items():
            destino = _estado_automatico(chave_destino, campo)
            campo_peso = f"{campo}.{destino.value}"
            if isinstance(peso, bool) or not isinstance(peso, int) or peso < 0:
                raise PerfilInvalidoError(campo_peso, f"peso deve ser um inteiro >= 0, recebido {peso!r}")
            if peso == 0:
                continue
            if destino not in duracoes:
                raise PerfilInvalidoError(
                    campo_peso, f"estado {destino.value!r} não está configurado (falta comportamento.{destino.value})"
                )
            if destino is Estado.DORMINDO and origem is not Estado.SENTADO:
                raise PerfilInvalidoError(campo_peso, "dormindo só pode ser alcançado a partir de sentado")
            pesos[destino] = peso
        if not pesos:
            raise PerfilInvalidoError(campo, "precisa de ao menos um destino com peso > 0")
        saida[origem] = MappingProxyType(pesos)

    for estado in Estado:  # ordem fixa, para a mensagem de erro ser estável
        if estado in duracoes and estado not in saida:
            raise PerfilInvalidoError(f"comportamento.{estado.value}.proximos", "obrigatório")
    return saida


def _validar_fatores(bruto: object) -> dict[Estado, float]:
    if not isinstance(bruto, Mapping):
        raise PerfilInvalidoError("comportamento", "fatores_velocidade deve ser um mapeamento Estado -> fator")
    saida = dict(FATORES_VELOCIDADE_PADRAO)
    for estado, fator in bruto.items():
        if not isinstance(estado, Estado) or estado not in ESTADOS_EM_MOVIMENTO:
            nome = estado.value if isinstance(estado, Estado) else repr(estado)
            raise PerfilInvalidoError(
                f"comportamento.{nome}.fator_velocidade", "só se aplica a andando e correndo"
            )
        campo = f"comportamento.{estado.value}.fator_velocidade"
        valor = _numero(fator, campo)
        if valor <= 0:
            raise PerfilInvalidoError(campo, f"deve ser > 0, recebido {valor}")
        saida[estado] = valor
    return saida


# ---------------------------------------------------------------------------
# Perfil
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PerfilComportamento:
    """Durações e pesos de transição. A validação ocorre na construção.

    Os mapeamentos são copiados e ficam somente leitura, então alterar os dicts
    originais depois não afeta o perfil.
    """

    duracoes: Mapping[Estado, tuple[float, float]]            # (mín, máx) em segundos
    transicoes: Mapping[Estado, Mapping[Estado, int]]         # pesos inteiros
    fatores_velocidade: Mapping[Estado, float] = field(default_factory=dict)
    estado_inicial: Estado = Estado.PARADO
    estado_apos_pouso: Estado = Estado.PARADO

    def __post_init__(self) -> None:
        duracoes = _validar_duracoes(self.duracoes)
        transicoes = _validar_transicoes(self.transicoes, duracoes)
        fatores = _validar_fatores(self.fatores_velocidade)
        for nome, estado in (("estado_inicial", self.estado_inicial), ("estado_apos_pouso", self.estado_apos_pouso)):
            if not isinstance(estado, Estado) or estado not in ESTADOS_AUTOMATICOS:
                raise PerfilInvalidoError(nome, f"deve ser um estado automático, recebido {estado!r}")
            if estado not in duracoes:
                raise PerfilInvalidoError(f"comportamento.{estado.value}", f"obrigatório ({nome})")
        object.__setattr__(self, "duracoes", MappingProxyType(duracoes))
        object.__setattr__(self, "transicoes", MappingProxyType(transicoes))
        object.__setattr__(self, "fatores_velocidade", MappingProxyType(fatores))

    @property
    def estados(self) -> frozenset[Estado]:
        """Estados automáticos configurados."""
        return frozenset(self.duracoes)

    @classmethod
    def de_dict(cls, dados: Mapping[str, Any]) -> PerfilComportamento:
        """Lê o bloco ``comportamento`` do pet.json.

        Formato de cada estado::

            "andando": {"duracao": [3, 10], "proximos": {"parado": 4}, "fator_velocidade": 1.0}

        ``fator_velocidade`` é opcional e só vale para ``andando`` e ``correndo``.
        Levanta ``PerfilInvalidoError`` indicando o campo com problema.
        """
        if not isinstance(dados, Mapping):
            raise PerfilInvalidoError("comportamento", f"esperado um objeto, recebido {type(dados).__name__}")
        duracoes: dict[Estado, Any] = {}
        transicoes: dict[Estado, dict[Estado, Any]] = {}
        fatores: dict[Estado, Any] = {}
        for nome, bloco in dados.items():
            campo = f"comportamento.{nome}"
            estado = _estado_por_nome(nome, campo)
            if not isinstance(bloco, Mapping):
                raise PerfilInvalidoError(campo, "esperado um objeto com 'duracao' e 'proximos'")
            desconhecidas = sorted(str(k) for k in set(bloco) - _CHAVES_BLOCO)
            if desconhecidas:
                raise PerfilInvalidoError(
                    campo, f"chave(s) desconhecida(s) {desconhecidas}; válidas: {sorted(_CHAVES_BLOCO)}"
                )
            for obrigatoria in ("duracao", "proximos"):
                if obrigatoria not in bloco:
                    raise PerfilInvalidoError(f"{campo}.{obrigatoria}", "obrigatório")
            proximos = bloco["proximos"]
            if not isinstance(proximos, Mapping):
                raise PerfilInvalidoError(f"{campo}.proximos", "esperado um objeto {estado: peso}")
            duracoes[estado] = bloco["duracao"]
            transicoes[estado] = {
                _estado_por_nome(destino, f"{campo}.proximos.{destino}"): peso for destino, peso in proximos.items()
            }
            if "fator_velocidade" in bloco:
                if estado not in ESTADOS_EM_MOVIMENTO:
                    raise PerfilInvalidoError(f"{campo}.fator_velocidade", "só se aplica a andando e correndo")
                fatores[estado] = bloco["fator_velocidade"]
        return cls(duracoes=duracoes, transicoes=transicoes, fatores_velocidade=fatores)

    @classmethod
    def padrao(cls) -> PerfilComportamento:
        """Perfil do gato de referência (ARQUITETURA §8). Útil em testes e como fallback."""
        return cls.de_dict({
            "parado": {"duracao": [1, 3], "proximos": {"andando": 5, "sentado": 3}},
            "andando": {"duracao": [3, 10], "proximos": {"parado": 4, "sentado": 2, "andando": 4}},
            "sentado": {"duracao": [4, 12], "proximos": {"parado": 3, "dormindo": 2}},
            "dormindo": {"duracao": [20, 60], "proximos": {"sentado": 1}},
        })


# ---------------------------------------------------------------------------
# Máquina de estados
# ---------------------------------------------------------------------------


class Comportamento:
    """Decide estado e direção do pet. O ``rng`` é injetável para testes determinísticos."""

    def __init__(
        self,
        perfil: PerfilComportamento,
        rng: random.Random | None = None,
        *,
        direcao_inicial: Direcao | None = None,
    ) -> None:
        if not isinstance(perfil, PerfilComportamento):
            raise TypeError(f"perfil deve ser PerfilComportamento (recebido {type(perfil).__name__})")
        if direcao_inicial is not None and not isinstance(direcao_inicial, Direcao):
            raise TypeError(f"direcao_inicial deve ser Direcao (recebido {direcao_inicial!r})")
        self._perfil = perfil
        self._rng = rng if rng is not None else random.Random()
        self._direcao = direcao_inicial if direcao_inicial is not None else self._sortear_direcao()
        self._estado = perfil.estado_inicial
        self._tempo = 0.0
        self._duracao: float | None = self._sortear_duracao(self._estado)

    def __repr__(self) -> str:
        return (
            f"Comportamento(estado={self._estado.name}, direcao={self._direcao.name}, "
            f"tempo={self._tempo:.2f}, duracao={self._duracao})"
        )

    # -- leitura -------------------------------------------------------------

    @property
    def perfil(self) -> PerfilComportamento:
        return self._perfil

    @property
    def estado(self) -> Estado:
        return self._estado

    @property
    def direcao(self) -> Direcao:
        return self._direcao

    @property
    def animacao(self) -> str:
        """Nome da animação a tocar (``estado.value``)."""
        return self._estado.value

    @property
    def tempo_no_estado(self) -> float:
        """Segundos desde a última entrada em um estado. Também serve de relógio da animação."""
        return self._tempo

    @property
    def duracao_atual(self) -> float | None:
        """Duração sorteada do estado atual. ``None`` em estado de evento, que não tem prazo."""
        return self._duracao

    @property
    def tempo_restante(self) -> float | None:
        return None if self._duracao is None else max(0.0, self._duracao - self._tempo)

    def fator_vx(self) -> float:
        """Sinal e multiplicador da velocidade horizontal.

        Vale 0.0 fora de ANDANDO/CORRENDO, ±1.0 andando e ±fator correndo (2.0
        por padrão). Multiplique por ``sprites.velocidade_fisica``.
        """
        if self._estado not in ESTADOS_EM_MOVIMENTO:
            return 0.0
        return self._direcao.value * self._perfil.fatores_velocidade.get(self._estado, 1.0)

    def indice_quadro(self, quadros: int, fps: float, loop: bool = True) -> int:
        """Quadro atual da animação, contado desde a entrada no estado."""
        return indice_quadro(self._tempo, quadros, fps, loop)

    # -- tick ----------------------------------------------------------------

    def atualizar(self, dt: float) -> bool:
        """Avança o relógio e sorteia o próximo estado quando o atual expira.

        Devolve True se o estado ou a direção mudaram. Um dt muito grande pode
        encadear várias transições (com limite). dt negativo, NaN ou infinito é
        ignorado.
        """
        dt = _passo_de_tempo(dt)
        if dt == 0.0:
            return False
        antes = (self._estado, self._direcao)
        self._tempo += dt
        trocas = 0
        while self._duracao is not None and self._tempo >= self._duracao:
            if trocas >= _MAX_TRANSICOES_POR_PASSO:
                logger.debug("limite de transições por passo atingido; tempo excedente descartado")
                self._tempo = 0.0
                break
            sobra = self._tempo - self._duracao
            self._entrar(self._sortear_proximo(self._estado))
            self._tempo = sobra
            trocas += 1
        return (self._estado, self._direcao) != antes

    # -- eventos -------------------------------------------------------------

    def ao_bater_na_borda(self) -> None:
        """Inverte a direção. O tempo do estado não é reiniciado."""
        self._direcao = self._direcao.oposta

    def definir_direcao(self, direcao: Direcao) -> None:
        if not isinstance(direcao, Direcao):
            raise TypeError(f"direcao deve ser Direcao (recebido {direcao!r})")
        self._direcao = direcao

    def forcar(self, estado: Estado, *, duracao: float | None = None, direcao: Direcao | None = None) -> None:
        """Entra em ``estado`` imediatamente, mesmo fora das transições do perfil.

        ``duracao`` substitui o sorteio e só vale para estados automáticos.
        Levanta ``ValueError`` se o estado automático não estiver no perfil.
        """
        if not isinstance(estado, Estado):
            raise TypeError(f"estado deve ser Estado (recebido {estado!r})")
        if direcao is not None and not isinstance(direcao, Direcao):
            raise TypeError(f"direcao deve ser Direcao (recebido {direcao!r})")
        if estado in ESTADOS_AUTOMATICOS and estado not in self._perfil.duracoes:
            raise ValueError(f"estado {estado.value!r} não está configurado no perfil deste pet")
        if duracao is not None:
            if estado in ESTADOS_DE_EVENTO:
                raise ValueError(f"estado {estado.value!r} é de evento e não aceita duração")
            if isinstance(duracao, bool) or not isinstance(duracao, (int, float)) or not (
                math.isfinite(duracao) and duracao > 0
            ):
                raise ValueError(f"duracao deve ser um número finito > 0 (recebido {duracao!r})")
            duracao = float(duracao)
        self._entrar(estado, duracao=duracao, direcao=direcao)

    def agarrar(self) -> bool:
        """O usuário segurou o pet. Devolve True se o estado mudou."""
        if self._estado is Estado.ARRASTADO:
            return False
        self._entrar(Estado.ARRASTADO)
        return True

    def soltar(self) -> bool:
        """O usuário soltou o pet, que passa a cair. Só tem efeito em ARRASTADO."""
        if self._estado is not Estado.ARRASTADO:
            return False
        self._entrar(Estado.CAINDO)
        return True

    def cair(self) -> bool:
        """O chão sumiu sob o pet. Ignorado se ele já estiver caindo ou sendo arrastado."""
        if self._estado in ESTADOS_DE_EVENTO:
            return False
        self._entrar(Estado.CAINDO)
        return True

    def ao_pousar(self) -> bool:
        """Tocou o chão: volta a ``perfil.estado_apos_pouso``. Só tem efeito em CAINDO."""
        if self._estado is not Estado.CAINDO:
            return False
        self._entrar(self._perfil.estado_apos_pouso)
        return True

    # -- interno -------------------------------------------------------------

    def _entrar(self, estado: Estado, *, duracao: float | None = None, direcao: Direcao | None = None) -> None:
        if direcao is not None:
            self._direcao = direcao
        elif estado in ESTADOS_EM_MOVIMENTO:
            # Cada entrada em movimento, inclusive ANDANDO → ANDANDO, sorteia a direção.
            self._direcao = self._sortear_direcao()
        self._estado = estado
        self._tempo = 0.0
        self._duracao = duracao if duracao is not None else self._sortear_duracao(estado)

    def _sortear_direcao(self) -> Direcao:
        return self._rng.choice((Direcao.ESQUERDA, Direcao.DIREITA))

    def _sortear_duracao(self, estado: Estado) -> float | None:
        faixa = self._perfil.duracoes.get(estado)
        if faixa is None:  # estado de evento: sem prazo
            return None
        minimo, maximo = faixa
        return self._rng.uniform(minimo, maximo)

    def _sortear_proximo(self, estado: Estado) -> Estado:
        pesos = self._perfil.transicoes.get(estado)
        if not pesos:  # não ocorre com perfil validado; defesa extra
            return self._perfil.estado_inicial
        return self._rng.choices(list(pesos), weights=list(pesos.values()), k=1)[0]
