"""Poderes e golpes dos pets (ex.: Pokémon): lógica pura e simulação de partículas.

Sem dependência de Qt para permitir testes unitários rápidos. A camada visual
(``janela_poder.py``) apenas lê ``EfeitoPoder`` e desenha as partículas, raios e
ondas na tela em pixels físicos.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from enum import Enum

__all__ = [
    "CORES_TIPO",
    "EMOJIS_TIPO",
    "DefinicaoPoder",
    "EfeitoPoder",
    "EstiloPoder",
    "Particula",
    "RaioSegmento",
    "estilo_do_tipo",
]


class EstiloPoder(Enum):
    """Família visual do golpe (controla física, partículas e desenho)."""

    RAIO = "raio"              # Elétrico: raios em zigue-zague + faíscas
    CHAMAS = "chamas"          # Fogo: jato de chamas e brasas
    JATO_AGUA = "jato_agua"    # Água: jato pressurizado + respingos
    BOLHAS = "bolhas"          # Água suave: bolhas brilhantes subindo/estourando
    FOLHAS = "folhas"          # Planta: folhas navalha giratórias
    RAIO_SOLAR = "raio_solar"  # Planta/Luz: carga dourada + feixe intenso
    GELO = "gelo"              # Gelo: feixe gelado + flocos/cristais
    PSIQUICO = "psiquico"      # Psíquico: anéis telecinéticos + aura violeta
    SOMBRAS = "sombras"        # Fantasma: esfera sombria + névoa espectral
    VENENO = "veneno"          # Venenoso: gotas tóxicas e fumaça roxa
    PEDRA = "pedra"            # Pedra/Terrestre: rochas voando + poeira
    VENTO = "vento"            # Voador: lâminas de ar e redemoinho
    SOCO = "soco"              # Lutador: onda de impacto e faíscas cinéticas
    DRAGAO = "dragao"          # Dragão: chamas/esferas ciano-violeta
    FADA = "fada"              # Fada: estrelas brilhantes, notas e confete mágico
    INSETO = "inseto"          # Inseto: ferrões/agulhas e pó luminoso
    HIPER_RAIO = "hiper_raio"  # Normal/Aço: esfera carregada + raio dourado
    EXPLOSAO = "explosao"      # Explosão/Autodestruição: clarão + anel de choque


CORES_TIPO: dict[str, tuple[str, str]] = {
    "Normal": ("#A8A77A", "#E6E4C8"),
    "Fogo": ("#EE8130", "#FFD452"),
    "Água": ("#4A90E2", "#9EE4FF"),
    "Elétrico": ("#F7D02C", "#FFF6A8"),
    "Planta": ("#57B846", "#B6F074"),
    "Gelo": ("#76D7EA", "#E4FAFF"),
    "Lutador": ("#C22E28", "#FF9A62"),
    "Venenoso": ("#A33EA1", "#DF88E8"),
    "Terrestre": ("#D4A359", "#F3DCA8"),
    "Voador": ("#8FA8FF", "#DCE8FF"),
    "Psíquico": ("#F95587", "#FFB6E6"),
    "Inseto": ("#A6B91A", "#E4F277"),
    "Pedra": ("#B6A136", "#E6D79A"),
    "Fantasma": ("#735797", "#C6A8F0"),
    "Dragão": ("#6F35FC", "#76E5FF"),
    "Aço": ("#9EB0C4", "#E6F0FA"),
    "Fada": ("#F28CB1", "#FFE0F2"),
}

EMOJIS_TIPO: dict[str, str] = {
    "Normal": "⭐",
    "Fogo": "🔥",
    "Água": "💧",
    "Elétrico": "⚡",
    "Planta": "🍃",
    "Gelo": "❄️",
    "Lutador": "💥",
    "Venenoso": "☠️",
    "Terrestre": "🪨",
    "Voador": "🌪️",
    "Psíquico": "🔮",
    "Inseto": "🪲",
    "Pedra": "🪨",
    "Fantasma": "👻",
    "Dragão": "🐉",
    "Aço": "⚙️",
    "Fada": "✨",
}

_ESTILO_PADRAO_POR_TIPO: dict[str, EstiloPoder] = {
    "Elétrico": EstiloPoder.RAIO,
    "Fogo": EstiloPoder.CHAMAS,
    "Água": EstiloPoder.JATO_AGUA,
    "Planta": EstiloPoder.FOLHAS,
    "Gelo": EstiloPoder.GELO,
    "Psíquico": EstiloPoder.PSIQUICO,
    "Fantasma": EstiloPoder.SOMBRAS,
    "Venenoso": EstiloPoder.VENENO,
    "Pedra": EstiloPoder.PEDRA,
    "Terrestre": EstiloPoder.PEDRA,
    "Voador": EstiloPoder.VENTO,
    "Lutador": EstiloPoder.SOCO,
    "Dragão": EstiloPoder.DRAGAO,
    "Fada": EstiloPoder.FADA,
    "Inseto": EstiloPoder.INSETO,
    "Aço": EstiloPoder.HIPER_RAIO,
    "Normal": EstiloPoder.HIPER_RAIO,
}


def estilo_do_tipo(tipo: str) -> EstiloPoder:
    """Devolve o estilo visual padrão para um tipo elemental."""
    return _ESTILO_PADRAO_POR_TIPO.get(tipo, EstiloPoder.HIPER_RAIO)


@dataclass(frozen=True)
class DefinicaoPoder:
    """Metadados do poder assinatura de um pet (lidos do JSON do pet)."""

    nome: str
    tipo: str
    estilo: EstiloPoder
    fala: str = ""

    @property
    def emoji(self) -> str:
        return EMOJIS_TIPO.get(self.tipo, "✨")

    @property
    def cores(self) -> tuple[str, str]:
        return CORES_TIPO.get(self.tipo, ("#F7D02C", "#FFF6A8"))

    @property
    def texto_balao(self) -> str:
        if self.fala:
            return self.fala
        return f"{self.nome}! {self.emoji}"

    @classmethod
    def de_dict(cls, dados: dict[str, object]) -> DefinicaoPoder:
        nome = str(dados.get("nome") or "").strip()
        if not nome:
            raise ValueError("poder.nome deve ser um texto não vazio")
        tipo = str(dados.get("tipo") or "Normal").strip() or "Normal"
        estilo_bruto = str(dados.get("estilo") or "").strip().lower()
        if estilo_bruto:
            try:
                estilo = EstiloPoder(estilo_bruto)
            except ValueError:
                estilo = estilo_do_tipo(tipo)
        else:
            estilo = estilo_do_tipo(tipo)
        fala = str(dados.get("fala") or "").strip()
        return cls(nome=nome, tipo=tipo, estilo=estilo, fala=fala)


@dataclass
class Particula:
    """Uma partícula viva na simulação (chama, gota, folha, estrela, rocha...)."""

    x: float
    y: float
    vx: float
    vy: float
    raio: float
    cor: str
    forma: str = "circulo"  # circulo | estrela | folha | cristal | rocha | bolha | anel | linha
    vida: float = 0.0
    vida_max: float = 0.6
    angulo: float = 0.0
    vel_angulo: float = 0.0
    gravidade: float = 0.0

    @property
    def viva(self) -> bool:
        return self.vida < self.vida_max

    @property
    def opacidade(self) -> float:
        if self.vida_max <= 0:
            return 0.0
        t = self.vida / self.vida_max
        if t < 0.12:
            return t / 0.12
        return max(0.0, 1.0 - (t - 0.12) / 0.88)


@dataclass(frozen=True)
class RaioSegmento:
    """Polilinha luminosa (relâmpago, feixe solar, hiper raio, onda de vento)."""

    pontos: tuple[tuple[float, float], ...]
    largura: float
    cor_externa: str
    cor_interna: str
    opacidade: float = 1.0


class EfeitoPoder:
    """Simulação de um poder ativo na tela (coordenadas em pixels físicos).

    Pode ser disparado livremente para a direção em que o pet olha (poder
    espontâneo ou pelo menu) ou mirando um alvo específico (batalha amigável).
    """

    def __init__(
        self,
        poder: DefinicaoPoder,
        *,
        origem: tuple[float, float],
        direcao: int,
        altura_pet: float,
        alvo: tuple[float, float] | None = None,
        duracao: float = 1.5,
        rng: random.Random | None = None,
    ) -> None:
        self.poder = poder
        self.ox, self.oy = float(origem[0]), float(origem[1])
        self.direcao = 1 if direcao >= 0 else -1
        self.h = max(24.0, float(altura_pet))
        if alvo is not None:
            self.ax, self.ay = float(alvo[0]), float(alvo[1])
            self.direcao = 1 if self.ax >= self.ox else -1
        else:
            alcance = self.h * 2.6
            self.ax = self.ox + self.direcao * alcance
            self.ay = self.oy
        self.duracao = max(0.6, float(duracao))
        self._rng = rng or random.Random()
        self.tempo = 0.0
        self.particulas: list[Particula] = []
        self.raios: list[RaioSegmento] = []
        self._prox_emissao = 0.0
        self._emitiu_burst = False
        self._terminou = False

    @property
    def terminou(self) -> bool:
        return self._terminou

    @property
    def ativo(self) -> bool:
        return not self._terminou

    def cancelar(self) -> None:
        self._terminou = True
        self.particulas.clear()
        self.raios.clear()

    def limites(self) -> tuple[float, float, float, float] | None:
        """Retângulo envolvente (x0, y0, x1, y1) de tudo que está visível agora."""
        if self._terminou:
            return None
        xs: list[float] = []
        ys: list[float] = []
        margem = self.h * 0.35
        for p in self.particulas:
            r = p.raio + 4.0
            xs.extend((p.x - r, p.x + r))
            ys.extend((p.y - r, p.y + r))
        for raio in self.raios:
            r = raio.largura + 6.0
            for px, py in raio.pontos:
                xs.extend((px - r, px + r))
                ys.extend((py - r, py + r))
        if not xs:
            return (self.ox - margem, self.oy - margem, self.ox + margem, self.oy + margem)
        return (min(xs), min(ys), max(xs), max(ys))

    def atualizar(self, dt: float, origem: tuple[float, float] | None = None) -> bool:
        """Avança a simulação em ``dt`` s. Devolve True enquanto ainda está rodando."""
        if self._terminou:
            return False
        if dt <= 0 or not math.isfinite(dt):
            return True
        if origem is not None:
            dx = float(origem[0]) - self.ox
            dy = float(origem[1]) - self.oy
            self.ox, self.oy = float(origem[0]), float(origem[1])
            # Só desloca o alvo junto quando era um poder livre (sem alvo fixo distante)
            if abs(dx) < self.h * 0.5 and abs(dy) < self.h * 0.5:
                self.ax += dx
                self.ay += dy

        self.tempo += dt
        emissao_ativa = self.tempo <= self.duracao * 0.72

        # Atualiza partículas vivas
        vivas: list[Particula] = []
        for p in self.particulas:
            p.vida += dt
            if not p.viva:
                continue
            p.vy += p.gravidade * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.angulo += p.vel_angulo * dt
            if p.forma == "anel":
                p.raio += self.h * 1.45 * dt
            vivas.append(p)
        self.particulas = vivas

        # Emissão de acordo com o estilo
        self.raios.clear()
        if emissao_ativa:
            self._emitir()

        if self.tempo >= self.duracao and not self.particulas and not self.raios:
            self._terminou = True
            return False
        if self.tempo >= self.duracao + 0.9:
            self._terminou = True
            return False
        return True

    # -- Geradores por estilo ------------------------------------------------

    def _vetor_alvo(self) -> tuple[float, float, float]:
        dx, dy = self.ax - self.ox, self.ay - self.oy
        dist = math.hypot(dx, dy)
        if dist < 1e-3:
            return float(self.direcao), 0.0, self.h * 2.2
        return dx / dist, dy / dist, dist

    def _emitir(self) -> None:
        estilo = self.poder.estilo
        cor1, cor2 = self.poder.cores
        ux, uy, dist = self._vetor_alvo()
        prog = min(1.0, self.tempo / (self.duracao * 0.72))

        if estilo is EstiloPoder.RAIO:
            self._emitir_raio(ux, uy, dist, cor1, cor2, prog)
        elif estilo is EstiloPoder.CHAMAS:
            self._emitir_jato(ux, uy, dist, cor1, cor2, forma="circulo", grav=-self.h * 1.2, espalha=0.35)
        elif estilo is EstiloPoder.JATO_AGUA:
            self._emitir_jato(ux, uy, dist, cor1, cor2, forma="bolha", grav=self.h * 2.2, espalha=0.22)
        elif estilo is EstiloPoder.BOLHAS:
            self._emitir_bolhas(ux, uy, cor1, cor2)
        elif estilo is EstiloPoder.FOLHAS:
            self._emitir_jato(ux, uy, dist, cor1, cor2, forma="folha", grav=0.0, espalha=0.32)
        elif estilo in (EstiloPoder.RAIO_SOLAR, EstiloPoder.HIPER_RAIO):
            self._emitir_feixe(ux, uy, dist, cor1, cor2, prog)
        elif estilo is EstiloPoder.GELO:
            self._emitir_feixe(ux, uy, dist, cor1, cor2, prog, largura_fator=0.14)
            self._emitir_jato(ux, uy, dist, cor1, cor2, forma="cristal", grav=self.h * 0.4, espalha=0.30)
        elif estilo is EstiloPoder.PSIQUICO:
            self._emitir_ondas(ux, uy, dist, cor1, cor2)
        elif estilo is EstiloPoder.SOMBRAS:
            self._emitir_esfera_sombria(ux, uy, dist, cor1, cor2, prog)
        elif estilo is EstiloPoder.VENENO:
            self._emitir_jato(ux, uy, dist, cor1, cor2, forma="bolha", grav=self.h * 1.1, espalha=0.38)
        elif estilo is EstiloPoder.PEDRA:
            self._emitir_pedras(ux, uy, dist, cor1, cor2)
        elif estilo is EstiloPoder.VENTO:
            self._emitir_vento(ux, uy, dist, cor1, cor2, prog)
        elif estilo is EstiloPoder.SOCO:
            self._emitir_impacto(ux, uy, dist, cor1, cor2)
        elif estilo is EstiloPoder.DRAGAO:
            self._emitir_feixe(ux, uy, dist, cor1, cor2, prog, largura_fator=0.18)
            self._emitir_jato(ux, uy, dist, cor1, cor2, forma="estrela", grav=-self.h * 0.5, espalha=0.4)
        elif estilo is EstiloPoder.FADA:
            self._emitir_fada(ux, uy, dist, cor1, cor2)
        elif estilo is EstiloPoder.INSETO:
            self._emitir_jato(ux, uy, dist, cor1, cor2, forma="linha", grav=0.0, espalha=0.25)
        elif estilo is EstiloPoder.EXPLOSAO:
            self._emitir_explosao(cor1, cor2)

    def _emitir_raio(self, ux: float, uy: float, dist: float, c1: str, c2: str, prog: float) -> None:
        # Polilinha em zigue-zague do pet até o alvo (ou para frente)
        passos = 7
        px_perp, py_perp = -uy, ux
        for ramo in range(2):
            pts: list[tuple[float, float]] = [(self.ox, self.oy)]
            for i in range(1, passos):
                f = i / passos
                jitter = self._rng.uniform(-0.22, 0.22) * self.h * (1.0 if ramo == 0 else 1.5)
                pts.append((self.ox + ux * dist * f + px_perp * jitter, self.oy + uy * dist * f + py_perp * jitter))
            pts.append((self.ax, self.ay))
            self.raios.append(
                RaioSegmento(
                    pontos=tuple(pts),
                    largura=self.h * (0.11 if ramo == 0 else 0.06),
                    cor_externa=c1,
                    cor_interna=c2,
                    opacidade=max(0.25, 1.0 - prog * 0.5),
                )
            )
        if self.tempo >= self._prox_emissao:
            self._prox_emissao = self.tempo + 0.05
            for _ in range(3):
                ang = self._rng.uniform(0, math.tau)
                vel = self._rng.uniform(0.8, 2.2) * self.h
                base_x = self.ax if self._rng.random() < 0.7 else self.ox
                base_y = self.ay if self._rng.random() < 0.7 else self.oy
                self.particulas.append(
                    Particula(
                        base_x, base_y, math.cos(ang) * vel, math.sin(ang) * vel,
                        raio=self._rng.uniform(0.05, 0.11) * self.h,
                        cor=c2 if self._rng.random() < 0.5 else c1,
                        forma="estrela", vida_max=0.35, vel_angulo=6.0,
                    )
                )

    def _emitir_jato(
        self, ux: float, uy: float, dist: float, c1: str, c2: str, *, forma: str, grav: float, espalha: float
    ) -> None:
        if self.tempo < self._prox_emissao:
            return
        self._prox_emissao = self.tempo + 0.035
        ang_base = math.atan2(uy, ux)
        vel_base = max(dist / 0.45, self.h * 3.4)
        for _ in range(3):
            ang = ang_base + self._rng.uniform(-espalha, espalha)
            vel = vel_base * self._rng.uniform(0.75, 1.15)
            self.particulas.append(
                Particula(
                    self.ox + ux * self.h * 0.25,
                    self.oy + self._rng.uniform(-0.12, 0.12) * self.h,
                    math.cos(ang) * vel,
                    math.sin(ang) * vel,
                    raio=self._rng.uniform(0.08, 0.18) * self.h,
                    cor=c2 if self._rng.random() < 0.4 else c1,
                    forma=forma,
                    vida_max=self._rng.uniform(0.35, 0.65),
                    angulo=ang,
                    vel_angulo=self._rng.uniform(-8.0, 8.0),
                    gravidade=grav,
                )
            )

    def _emitir_bolhas(self, ux: float, uy: float, c1: str, c2: str) -> None:
        if self.tempo < self._prox_emissao:
            return
        self._prox_emissao = self.tempo + 0.06
        for _ in range(2):
            self.particulas.append(
                Particula(
                    self.ox + ux * self.h * 0.3 + self._rng.uniform(-0.2, 0.2) * self.h,
                    self.oy + self._rng.uniform(-0.15, 0.15) * self.h,
                    ux * self._rng.uniform(1.5, 3.0) * self.h,
                    uy * self.h - self._rng.uniform(0.5, 1.5) * self.h,
                    raio=self._rng.uniform(0.08, 0.18) * self.h,
                    cor=c2 if self._rng.random() < 0.5 else c1,
                    forma="bolha",
                    vida_max=self._rng.uniform(0.5, 0.9),
                    gravidade=-self.h * 0.4,
                )
            )

    def _emitir_feixe(
        self, ux: float, uy: float, dist: float, c1: str, c2: str, prog: float, *, largura_fator: float = 0.22
    ) -> None:
        if prog < 0.25:
            # Fase de carga: faíscas convergindo na origem
            if self.tempo >= self._prox_emissao:
                self._prox_emissao = self.tempo + 0.05
                ang = self._rng.uniform(0, math.tau)
                r = self.h * 0.6
                self.particulas.append(
                    Particula(
                        self.ox + math.cos(ang) * r,
                        self.oy + math.sin(ang) * r,
                        -math.cos(ang) * r * 3.0,
                        -math.sin(ang) * r * 3.0,
                        raio=self.h * 0.09,
                        cor=c2,
                        forma="estrela",
                        vida_max=0.25,
                    )
                )
            return
        alcance = dist * min(1.0, (prog - 0.25) / 0.2)
        fim_x, fim_y = self.ox + ux * alcance, self.oy + uy * alcance
        pulso = 1.0 + 0.2 * math.sin(self.tempo * 35.0)
        self.raios.append(
            RaioSegmento(
                pontos=((self.ox, self.oy), (fim_x, fim_y)),
                largura=self.h * largura_fator * pulso,
                cor_externa=c1,
                cor_interna=c2,
                opacidade=max(0.3, 1.0 - (prog - 0.25) * 0.7),
            )
        )
        if self.tempo >= self._prox_emissao:
            self._prox_emissao = self.tempo + 0.06
            self.particulas.append(
                Particula(
                    fim_x, fim_y,
                    self._rng.uniform(-1.5, 1.5) * self.h,
                    self._rng.uniform(-1.5, 1.5) * self.h,
                    raio=self.h * 0.11,
                    cor=c2,
                    forma="estrela",
                    vida_max=0.35,
                    vel_angulo=7.0,
                )
            )

    def _emitir_ondas(self, ux: float, uy: float, dist: float, c1: str, c2: str) -> None:
        if self.tempo < self._prox_emissao:
            return
        self._prox_emissao = self.tempo + 0.14
        vel = max(dist / 0.55, self.h * 2.5)
        self.particulas.append(
            Particula(
                self.ox + ux * self.h * 0.2, self.oy,
                ux * vel, uy * vel,
                raio=self.h * 0.18,
                cor=c1 if len(self.particulas) % 2 == 0 else c2,
                forma="anel",
                vida_max=0.55,
            )
        )

    def _emitir_esfera_sombria(self, ux: float, uy: float, dist: float, c1: str, c2: str, prog: float) -> None:
        x = self.ox + ux * dist * prog
        y = self.oy + uy * dist * prog
        self.particulas.append(
            Particula(
                x, y, 0.0, 0.0,
                raio=self.h * (0.22 + 0.06 * math.sin(self.tempo * 25.0)),
                cor=c1,
                forma="circulo",
                vida_max=0.06,
            )
        )
        if self.tempo >= self._prox_emissao:
            self._prox_emissao = self.tempo + 0.04
            self.particulas.append(
                Particula(
                    x + self._rng.uniform(-0.15, 0.15) * self.h,
                    y + self._rng.uniform(-0.15, 0.15) * self.h,
                    -ux * self.h * 0.6,
                    self._rng.uniform(-0.7, 0.7) * self.h,
                    raio=self._rng.uniform(0.08, 0.15) * self.h,
                    cor=c2,
                    forma="circulo",
                    vida_max=0.4,
                )
            )

    def _emitir_pedras(self, ux: float, uy: float, dist: float, c1: str, c2: str) -> None:
        if self.tempo < self._prox_emissao:
            return
        self._prox_emissao = self.tempo + 0.09
        for _ in range(2):
            vel_x = ux * max(dist / 0.55, self.h * 2.8) * self._rng.uniform(0.7, 1.15)
            vel_y = uy * self.h - self._rng.uniform(1.6, 3.0) * self.h
            self.particulas.append(
                Particula(
                    self.ox + ux * self.h * 0.25,
                    self.oy + self.h * 0.15,
                    vel_x, vel_y,
                    raio=self._rng.uniform(0.11, 0.20) * self.h,
                    cor=c1 if self._rng.random() < 0.7 else c2,
                    forma="rocha",
                    vida_max=0.65,
                    vel_angulo=self._rng.uniform(-10.0, 10.0),
                    gravidade=self.h * 7.5,
                )
            )

    def _emitir_vento(self, ux: float, uy: float, dist: float, c1: str, c2: str, prog: float) -> None:
        pts: list[tuple[float, float]] = []
        px_perp, py_perp = -uy, ux
        for i in range(9):
            f = i / 8.0
            onda = math.sin(f * math.tau * 1.5 - self.tempo * 20.0) * self.h * 0.22
            pts.append((self.ox + ux * dist * f + px_perp * onda, self.oy + uy * dist * f + py_perp * onda))
        self.raios.append(
            RaioSegmento(
                pontos=tuple(pts),
                largura=self.h * 0.12,
                cor_externa=c1,
                cor_interna=c2,
                opacidade=max(0.25, 1.0 - prog * 0.6),
            )
        )
        if self.tempo >= self._prox_emissao:
            self._prox_emissao = self.tempo + 0.06
            self.particulas.append(
                Particula(
                    self.ox + ux * self.h * 0.2, self.oy + self._rng.uniform(-0.3, 0.3) * self.h,
                    ux * self.h * 3.8, self._rng.uniform(-0.8, 0.8) * self.h,
                    raio=self.h * 0.12, cor=c2, forma="linha", vida_max=0.4,
                    angulo=math.atan2(uy, ux),
                )
            )

    def _emitir_impacto(self, ux: float, uy: float, dist: float, c1: str, c2: str) -> None:
        if self._emitiu_burst:
            return
        self._emitiu_burst = True
        cx = self.ox + ux * min(dist, self.h * 1.8)
        cy = self.oy + uy * min(dist, self.h * 1.8)
        self.particulas.append(
            Particula(cx, cy, 0.0, 0.0, raio=self.h * 0.18, cor=c1, forma="anel", vida_max=0.45)
        )
        for i in range(10):
            ang = i * (math.tau / 10.0) + self._rng.uniform(-0.15, 0.15)
            vel = self._rng.uniform(1.6, 3.2) * self.h
            self.particulas.append(
                Particula(
                    cx, cy, math.cos(ang) * vel, math.sin(ang) * vel,
                    raio=self.h * 0.12, cor=c2 if i % 2 == 0 else c1,
                    forma="estrela", vida_max=0.45, vel_angulo=8.0,
                )
            )

    def _emitir_fada(self, ux: float, uy: float, dist: float, c1: str, c2: str) -> None:
        if self.tempo < self._prox_emissao:
            return
        self._prox_emissao = self.tempo + 0.05
        for _ in range(3):
            f = self._rng.uniform(0.0, 1.0)
            px = self.ox + ux * dist * f + self._rng.uniform(-0.35, 0.35) * self.h
            py = self.oy + uy * dist * f + self._rng.uniform(-0.4, 0.25) * self.h
            self.particulas.append(
                Particula(
                    px, py,
                    ux * self.h * 0.6 + self._rng.uniform(-0.5, 0.5) * self.h,
                    -self._rng.uniform(0.4, 1.4) * self.h,
                    raio=self._rng.uniform(0.09, 0.18) * self.h,
                    cor=c2 if self._rng.random() < 0.5 else c1,
                    forma="estrela",
                    vida_max=0.6,
                    vel_angulo=self._rng.uniform(-5.0, 5.0),
                )
            )

    def _emitir_explosao(self, c1: str, c2: str) -> None:
        if self._emitiu_burst:
            return
        self._emitiu_burst = True
        self.particulas.append(
            Particula(self.ox, self.oy, 0.0, 0.0, raio=self.h * 0.25, cor=c2, forma="anel", vida_max=0.6)
        )
        self.particulas.append(
            Particula(self.ox, self.oy, 0.0, 0.0, raio=self.h * 0.12, cor=c1, forma="anel", vida_max=0.5)
        )
        for i in range(16):
            ang = i * (math.tau / 16.0) + self._rng.uniform(-0.1, 0.1)
            vel = self._rng.uniform(1.5, 3.8) * self.h
            self.particulas.append(
                Particula(
                    self.ox, self.oy, math.cos(ang) * vel, math.sin(ang) * vel,
                    raio=self._rng.uniform(0.11, 0.22) * self.h,
                    cor=c2 if i % 2 == 0 else "#FF6B35",
                    forma="circulo" if i % 3 else "estrela",
                    vida_max=self._rng.uniform(0.45, 0.75),
                    gravidade=self.h * 1.2,
                )
            )
