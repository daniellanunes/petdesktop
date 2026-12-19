"""Lembretes: a cada X minutos, em horários fixos ou uma vez só (lógica pura, sem Qt).

``AgendaLembretes.vencidos(agora)`` devolve os que venceram desde a última consulta.
Cada lembrete vence no máximo uma vez por consulta: se o PC ficou desligado ou suspenso,
chega um aviso só, sem acumular.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import Enum

__all__ = ["ID_AGUA", "TODOS_OS_DIAS", "AgendaLembretes", "Lembrete", "TipoLembrete", "lembretes_padrao"]

ID_AGUA = "agua"
TODOS_OS_DIAS = (0, 1, 2, 3, 4, 5, 6)
NOMES_DIAS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")


class TipoLembrete(Enum):
    INTERVALO = "intervalo"
    HORARIO = "horario"
    UMA_VEZ = "uma_vez"


def _ler_data(valor: object) -> datetime | None:
    try:
        data = datetime.fromisoformat(str(valor)) if valor else None
    except ValueError:
        return None
    return data.replace(tzinfo=None) if data is not None else None


@dataclass
class Lembrete:
    texto: str
    tipo: TipoLembrete = TipoLembrete.INTERVALO
    minutos: int = 60  # INTERVALO
    hora: str = "09:00"  # HORARIO, "HH:MM"
    dias: tuple[int, ...] = TODOS_OS_DIAS  # HORARIO, 0 = segunda
    quando: datetime | None = None  # UMA_VEZ
    ligado: bool = True
    importante: bool = False  # avisa mesmo durante o foco
    adiado: datetime | None = None
    ultimo: datetime | None = None  # última vez que venceu (ou quando foi criado)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def para_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["tipo"] = self.tipo.value
        d["dias"] = list(self.dias)
        for campo in ("quando", "adiado", "ultimo"):
            valor = getattr(self, campo)
            d[campo] = valor.isoformat(timespec="seconds") if valor else None
        return d

    @classmethod
    def de_dict(cls, d: dict) -> Lembrete:
        """Levanta ``ValueError``, ``TypeError`` ou ``KeyError`` se os dados não servirem."""
        texto = str(d["texto"]).strip()
        if not texto:
            raise ValueError("lembrete sem texto")
        hora = str(d.get("hora") or "09:00")
        datetime.strptime(hora, "%H:%M")
        dias = tuple(sorted({int(x) for x in d.get("dias") or TODOS_OS_DIAS if 0 <= int(x) <= 6}))
        lembrete = cls(
            texto=texto,
            tipo=TipoLembrete(d.get("tipo", "intervalo")),
            minutos=max(1, min(int(d.get("minutos") or 60), 24 * 60)),
            hora=hora,
            dias=dias or TODOS_OS_DIAS,
            quando=_ler_data(d.get("quando")),
            ligado=bool(d.get("ligado", True)),
            importante=bool(d.get("importante", False)),
            adiado=_ler_data(d.get("adiado")),
            ultimo=_ler_data(d.get("ultimo")),
        )
        if d.get("id"):
            lembrete.id = str(d["id"])
        return lembrete

    def descricao(self) -> str:
        if self.tipo is TipoLembrete.INTERVALO:
            return f"a cada {self.minutos} min"
        if self.tipo is TipoLembrete.UMA_VEZ:
            return self.quando.strftime("%d/%m às %H:%M") if self.quando else "sem data"
        if self.dias == TODOS_OS_DIAS:
            return f"todo dia às {self.hora}"
        if self.dias == (0, 1, 2, 3, 4):
            return f"seg a sex às {self.hora}"
        return f"{', '.join(NOMES_DIAS[d] for d in self.dias)} às {self.hora}"


def lembretes_padrao() -> list[Lembrete]:
    return [
        Lembrete("Bora beber água! 💧", minutos=60, id=ID_AGUA),
        Lembrete("Levanta e dá uma alongada! 🙆", minutos=90, ligado=False, id="alongar"),
        Lembrete("Descansa a vista: olha para longe 👀", minutos=20, ligado=False, id="vista"),
    ]


class AgendaLembretes:
    def __init__(self, lembretes: Iterable[Lembrete], agora: datetime) -> None:
        self.lembretes: list[Lembrete] = []
        self._base: dict[str, datetime] = {}  # de quando conta cada intervalo
        self.definir(lembretes, agora)

    def definir(self, lembretes: Iterable[Lembrete], agora: datetime) -> None:
        """Troca a lista, mantendo a contagem dos intervalos que não mudaram."""
        antes = {x.id: x for x in self.lembretes}
        bases = self._base
        self.lembretes = list(lembretes)
        self._base = {}
        for x in self.lembretes:
            velho = antes.get(x.id)
            igual = velho is not None and velho.ligado and velho.tipo is x.tipo and velho.minutos == x.minutos
            self._base[x.id] = bases[x.id] if igual and x.id in bases else agora
            if x.ultimo is None:
                x.ultimo = agora  # um horário que já passou hoje não dispara na criação

    def achar(self, id_: str) -> Lembrete | None:
        return next((x for x in self.lembretes if x.id == id_), None)

    def vencidos(self, agora: datetime) -> list[Lembrete]:
        saida = []
        for x in self.lembretes:
            # O adiado vale mesmo com o lembrete desligado: "uma vez" desliga ao vencer.
            if x.adiado is not None and x.adiado <= agora:
                x.adiado = None
            elif not (x.ligado and x.adiado is None and self._venceu(x, agora)):
                continue
            x.ultimo = agora
            self._base[x.id] = agora
            if x.tipo is TipoLembrete.UMA_VEZ:
                x.ligado = False
            saida.append(x)
        return saida

    def adiar(self, id_: str, minutos: int, agora: datetime) -> None:
        lembrete = self.achar(id_)
        if lembrete is not None:
            lembrete.adiado = agora + timedelta(minutes=minutos)

    def _venceu(self, x: Lembrete, agora: datetime) -> bool:
        if x.tipo is TipoLembrete.INTERVALO:
            base = self._base.get(x.id, agora)
            if agora < base:  # o relógio do PC foi atrasado
                self._base[x.id] = agora
                return False
            return agora - base >= timedelta(minutes=x.minutos)
        if x.tipo is TipoLembrete.UMA_VEZ:
            return x.quando is not None and x.quando <= agora
        ocorrencia = datetime.combine(agora.date(), datetime.strptime(x.hora, "%H:%M").time())
        return (
            agora.weekday() in x.dias
            and ocorrencia <= agora
            and (x.ultimo is None or x.ultimo < ocorrencia)
        )
