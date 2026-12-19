"""Modo foco: ciclos de foco e pausa (lógica pura, sem Qt).

Quem usa chama ``avancar(agora)`` de tempos em tempos, com ``agora`` em segundos do
relógio da máquina. Se o intervalo entre duas chamadas for grande demais, o PC estava
suspenso: esse tempo não conta como foco nem como pausa.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum

__all__ = ["SALTO_SUSPENSAO_S", "ConfigFoco", "Evento", "Fase", "Foco"]

SALTO_SUSPENSAO_S = 120.0


class Fase(Enum):
    LIVRE = "livre"
    FOCO = "foco"
    PAUSA = "pausa"


class Evento(Enum):
    FOCO_COMECOU = "foco_comecou"
    PAUSA_COMECOU = "pausa_comecou"


def _limitar(valor: object, minimo: int, maximo: int, padrao: int) -> int:
    try:
        return max(minimo, min(int(valor), maximo))  # type: ignore[call-overload]
    except (TypeError, ValueError, OverflowError):
        return padrao


@dataclass(frozen=True)
class ConfigFoco:
    foco_min: int = 25
    pausa_min: int = 5
    pausa_longa_min: int = 15
    ciclos: int = 4  # a cada tantos focos, a pausa é a longa

    @classmethod
    def de_dict(cls, dados: object) -> ConfigFoco:
        d = dados if isinstance(dados, dict) else {}
        return cls(
            _limitar(d.get("foco_min"), 1, 240, cls.foco_min),
            _limitar(d.get("pausa_min"), 1, 120, cls.pausa_min),
            _limitar(d.get("pausa_longa_min"), 1, 180, cls.pausa_longa_min),
            _limitar(d.get("ciclos"), 1, 12, cls.ciclos),
        )

    def para_dict(self) -> dict[str, int]:
        return asdict(self)


class Foco:
    def __init__(self, config: ConfigFoco | None = None) -> None:
        self.config = config or ConfigFoco()
        self.fase = Fase.LIVRE
        self.pausado = False
        self.ciclos_completos = 0
        self.restante = 0.0
        self._focados = 0.0  # segundos ainda não recolhidos por ``recolher_focados``
        self._ultimo: float | None = None

    @property
    def ativo(self) -> bool:
        return self.fase is not Fase.LIVRE

    @property
    def focando(self) -> bool:
        """Em foco de verdade (não na pausa nem com o relógio parado)."""
        return self.fase is Fase.FOCO and not self.pausado

    def iniciar(self, agora: float, config: ConfigFoco | None = None) -> None:
        if config is not None:
            self.config = config
        self.ciclos_completos = 0
        self.pausado = False
        self._entrar(Fase.FOCO, agora)

    def encerrar(self) -> None:
        self.fase = Fase.LIVRE
        self.pausado = False
        self.restante = 0.0
        self._ultimo = None

    def alternar_pausa(self, agora: float) -> None:
        if self.ativo:
            self.avancar(agora)
            self.pausado = not self.pausado

    def pular(self, agora: float) -> Evento | None:
        """Vai para a próxima etapa. Um foco pulado não conta como ciclo completo."""
        if not self.ativo:
            return None
        self.pausado = False
        if self.fase is Fase.FOCO:
            self._entrar(Fase.PAUSA, agora, longa=False)
            return Evento.PAUSA_COMECOU
        self._entrar(Fase.FOCO, agora)
        return Evento.FOCO_COMECOU

    def avancar(self, agora: float) -> Evento | None:
        if not self.ativo:
            return None
        dt = agora - (self._ultimo if self._ultimo is not None else agora)
        self._ultimo = agora
        if self.pausado or dt <= 0 or dt > SALTO_SUSPENSAO_S:
            return None
        if self.fase is Fase.FOCO:
            self._focados += min(dt, self.restante)
        self.restante -= dt
        if self.restante > 0:
            return None
        if self.fase is Fase.FOCO:
            self.ciclos_completos += 1
            self._entrar(Fase.PAUSA, agora, longa=self.ciclos_completos % self.config.ciclos == 0)
            return Evento.PAUSA_COMECOU
        self._entrar(Fase.FOCO, agora)
        return Evento.FOCO_COMECOU

    def recolher_focados(self) -> float:
        """Segundos focados desde a última chamada (para somar ao resumo do dia)."""
        segundos, self._focados = self._focados, 0.0
        return segundos

    def texto_restante(self) -> str:
        total = max(0, int(self.restante + 0.999))
        return f"{total // 60:02d}:{total % 60:02d}"

    def _entrar(self, fase: Fase, agora: float, *, longa: bool = False) -> None:
        self.fase = fase
        self._ultimo = agora
        c = self.config
        if fase is Fase.FOCO:
            minutos = c.foco_min
        else:
            minutos = c.pausa_longa_min if longa else c.pausa_min
        self.restante = minutos * 60.0
