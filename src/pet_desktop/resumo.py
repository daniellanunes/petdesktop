"""Resumo do dia: tempo focado, ciclos, água e distrações barradas (só contagens)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

__all__ = ["Resumo"]


@dataclass
class Resumo:
    dia: str
    segundos_focados: float = 0.0
    ciclos: int = 0
    agua: int = 0
    barradas: int = 0

    @classmethod
    def de_dict(cls, dados: object, hoje: date) -> Resumo:
        """O resumo salvo, se for de hoje; senão, um zerado."""
        if isinstance(dados, dict) and dados.get("dia") == hoje.isoformat():
            try:
                return cls(
                    hoje.isoformat(), float(dados["segundos_focados"]), int(dados["ciclos"]),
                    int(dados["agua"]), int(dados["barradas"]),
                )
            except (KeyError, TypeError, ValueError):
                pass
        return cls(hoje.isoformat())

    def para_dict(self) -> dict[str, object]:
        return asdict(self)

    def texto_foco(self) -> str:
        minutos = int(self.segundos_focados // 60)
        return f"{minutos // 60} h {minutos % 60:02d} min" if minutos >= 60 else f"{minutos} min"
