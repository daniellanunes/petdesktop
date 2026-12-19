"""Brincadeiras com o pet: bola, ossinho, novelo, cordinha, laser, petisco e "vem cá".

Lógica pura, sem Qt, para poder ser testada. A ``Aplicacao`` chama
``Brincadeira.atualizar`` a cada quadro com o estado do pet e a posição do cursor,
recebe uma ``Ordem`` (para onde andar, que animação tocar, se deve pular, que balão
mostrar) e desenha o brinquedo onde ``Brincadeira.brinquedo`` disser.

Unidades: pixels físicos de tela e segundos. As distâncias e velocidades são
proporcionais à altura do pet (``h``), então a brincadeira tem o mesmo jeito em
qualquer DPI e com qualquer zoom.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from enum import Enum

__all__ = [
    "BRINCADEIRAS_POR_ESPECIE",
    "Brincadeira",
    "Brinquedo",
    "EstadoPet",
    "Ordem",
    "Tipo",
    "brincadeiras_da_especie",
]


class Tipo(Enum):
    BOLA = "bola"
    OSSO = "osso"
    NOVELO = "novelo"
    CORDINHA = "cordinha"
    LASER = "laser"
    PETISCO = "petisco"
    PEIXINHO = "peixinho"
    CHAMAR = "chamar"


# (tipo, rótulo do menu). A ordem é a do menu.
BRINCADEIRAS_POR_ESPECIE: dict[str, tuple[tuple[Tipo, str], ...]] = {
    "Cachorro": (
        (Tipo.BOLA, "Jogar bolinha"),
        (Tipo.OSSO, "Jogar ossinho"),
        (Tipo.PETISCO, "Dar petisco"),
        (Tipo.CHAMAR, "Chamar aqui"),
    ),
    "Gato": (
        (Tipo.NOVELO, "Jogar novelo de lã"),
        (Tipo.CORDINHA, "Brincar com cordinha"),
        (Tipo.LASER, "Brincar com laser"),
        (Tipo.PEIXINHO, "Dar peixinho"),
        (Tipo.CHAMAR, "Chamar aqui"),
    ),
}
_BRINCADEIRAS_GENERICAS = ((Tipo.BOLA, "Jogar bolinha"), (Tipo.PETISCO, "Dar petisco"), (Tipo.CHAMAR, "Chamar aqui"))


def brincadeiras_da_especie(especie: str) -> tuple[tuple[Tipo, str], ...]:
    return BRINCADEIRAS_POR_ESPECIE.get(especie, _BRINCADEIRAS_GENERICAS)


# Física dos brinquedos, em alturas de pet (h) por segundo.
_GRAVIDADE = 25.0
_RESTITUICAO_CHAO = 0.5
_RESTITUICAO_PAREDE = 0.6
_ATRITO_ROLANDO = 1.8  # 1/s, decaimento do vx no chão
_PARADO = 0.25  # h/s: abaixo disso o brinquedo é dado como parado
_DURACAO_SUMIR = 0.8

# Jogar com o mouse: o brinquedo fica no cursor até a pessoa soltar o botão.
TIPOS_DE_MAO = frozenset({"bola", "osso", "novelo", "petisco", "peixinho"})
_JANELA_VELOCIDADE_S = 0.10   # quanto do movimento recente do mouse vira arremesso
_VELOCIDADE_MAXIMA = 16.0     # h/s: limite do arremesso
_SO_SOLTAR = 1.2              # h/s: abaixo disso, é só largar (sem arremesso)
_ESPERA_NA_MAO_MAX = 40.0     # s parado na mão sem jogar: a brincadeira acaba


@dataclass
class EstadoPet:
    """O que a brincadeira precisa saber do pet neste quadro."""

    x_centro: float
    no_chao: bool = True


@dataclass
class Ordem:
    """O que a brincadeira pede ao pet neste quadro."""

    vx: float = 0.0  # px/s com sinal (só vale no chão)
    direcao: int = 1  # 1 = direita, -1 = esquerda
    animacoes: tuple[str, ...] = ("parado",)  # preferência; usa a primeira que o pet tiver
    reacao: str | None = None
    duracao_reacao_ms: int = 1300
    pular: tuple[float, float] | None = None  # (vx, vy) em px/s, vy negativo = para cima
    terminou: bool = False
    usar_poder_em: tuple[float, float] | None = None  # (x, y) alvo em batalha amigável


@dataclass
class Brinquedo:
    """Estado visível do brinquedo, em coordenadas de tela (centro)."""

    tipo: Tipo
    x: float
    y: float
    raio: float
    vx: float = 0.0
    vy: float = 0.0
    angulo: float = 0.0  # radianos, para a bola rolar
    no_chao: bool = False
    na_boca: bool = False
    visivel: bool = True
    opacidade: float = 1.0
    # cordinha: ponto de onde ela pende (o cursor)
    ancora: tuple[float, float] | None = None
    rastro: list[tuple[float, float]] = field(default_factory=list)  # fio solto do novelo


class Brincadeira:
    """Uma rodada de brincadeira. Termina sozinha; ``cancelar`` encerra antes."""

    def __init__(
        self,
        tipo: Tipo,
        *,
        especie: str,
        pet_largura: float,
        pet_altura: float,
        chao_esquerda: float,
        chao_direita: float,
        linha_chao: float,
        origem: tuple[float, float],
        pet_x_centro: float,
        velocidade_pet: float,
        voz: str = "au",
        rng: random.Random | None = None,
        jogar_com_mouse: bool = False,
    ) -> None:
        if not isinstance(tipo, Tipo):
            raise TypeError(f"tipo deve ser Tipo (recebido {tipo!r})")
        if pet_altura <= 0 or pet_largura <= 0:
            raise ValueError("o pet precisa ter tamanho positivo")
        self.tipo = tipo
        self.especie = especie
        self.voz = voz or "au"
        self.w = float(pet_largura)
        self.h = float(pet_altura)
        self.esq = float(chao_esquerda)
        self.dir = float(max(chao_direita, chao_esquerda + 1))
        self.chao = float(linha_chao)
        self.rng = rng or random.Random()
        self.vel = max(float(velocidade_pet), self.h * 0.8)
        ox = min(max(float(origem[0]), self.esq + self.w * 0.5), self.dir - self.w * 0.5)
        oy = min(float(origem[1]), self.chao - self.h * 0.6)
        self.origem = (ox, oy)
        self.tempo = 0.0
        self.fase = "preparo"
        self.t_fase = 0.0
        self._ultima_direcao = 1 if ox >= pet_x_centro else -1
        self._acertos = 0
        self._acertos_meta = self.rng.randint(3, 5)
        self._proxima_fala = 0.0
        self._recarga_pulo = 0.0
        self._cancelada = False
        self.brinquedo: Brinquedo | None = None
        self.com_mouse = bool(jogar_com_mouse) and tipo.value in TIPOS_DE_MAO
        self._segurando = False
        self._soltar_pedido = False
        self._historico_cursor: list[tuple[float, float, float]] = []
        self._rodadas = 0
        self._criar_brinquedo(pet_x_centro)
        if self.com_mouse:
            self.fase = "na_mao"

    # -- API -----------------------------------------------------------------

    @property
    def tem_brinquedo(self) -> bool:
        return self.brinquedo is not None and self.brinquedo.visivel

    def cancelar(self) -> None:
        self._cancelada = True

    @property
    def na_mao(self) -> bool:
        """True enquanto o brinquedo está grudado no cursor esperando ser jogado."""
        return self.fase == "na_mao" and not self._cancelada

    def segurar(self) -> None:
        """A pessoa apertou o botão com o brinquedo na mão (vai arremessar ao soltar)."""
        if self.na_mao:
            self._segurando = True

    def soltar(self) -> None:
        """A pessoa soltou o botão: o brinquedo sai com a velocidade do mouse."""
        if self.na_mao:
            self._soltar_pedido = True

    def atualizar(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        dt = dt if isinstance(dt, (int, float)) and math.isfinite(dt) and dt > 0 else 0.0
        dt = min(dt, 0.1)
        self.tempo += dt
        self.t_fase += dt
        self._recarga_pulo = max(0.0, self._recarga_pulo - dt)
        if self._cancelada:
            return Ordem(direcao=self._ultima_direcao, terminou=True)
        if self.tempo > 45.0:  # trava de segurança: nenhuma brincadeira dura tanto
            return self._fim(pet)
        if self.com_mouse:
            self._historico_cursor.append((self.tempo, float(cursor[0]), float(cursor[1])))
            limite = self.tempo - _JANELA_VELOCIDADE_S
            while len(self._historico_cursor) > 2 and self._historico_cursor[1][0] <= limite:
                self._historico_cursor.pop(0)
        metodo = getattr(self, f"_fase_{self.fase}")
        ordem: Ordem = metodo(dt, pet, cursor)
        if self.brinquedo is not None:
            self._mover_brinquedo(dt, pet, cursor)
        if ordem.vx:
            ordem.direcao = 1 if ordem.vx > 0 else -1
        self._ultima_direcao = ordem.direcao
        return ordem

    # -- montagem ------------------------------------------------------------

    def _criar_brinquedo(self, pet_x: float) -> None:
        h = self.h
        ox, oy = self.origem
        t = self.tipo
        if t is Tipo.CHAMAR:
            return
        raios = {
            Tipo.BOLA: 0.13, Tipo.OSSO: 0.16, Tipo.NOVELO: 0.15, Tipo.CORDINHA: 0.11,
            Tipo.LASER: 0.05, Tipo.PETISCO: 0.11, Tipo.PEIXINHO: 0.14,
        }
        raio = h * raios[t]
        if t is Tipo.LASER:
            self.brinquedo = Brinquedo(t, ox, self.chao - raio, raio, no_chao=True)
        elif t is Tipo.CORDINHA:
            self.brinquedo = Brinquedo(t, ox, oy + h * 1.2, raio, ancora=(ox, oy))
        elif t in (Tipo.PETISCO, Tipo.PEIXINHO):
            # cai bem perto do pet, do lado do cursor
            lado = 1 if ox >= pet_x else -1
            x = min(max(pet_x + lado * self.w * 1.6, self.esq + raio), self.dir - raio)
            self.brinquedo = Brinquedo(t, x, max(oy, self.chao - h * 3.0), raio, vy=0.0)
            self.fase = "caindo"
        else:
            self.brinquedo = Brinquedo(t, ox, oy, raio)

    # -- fases -----------------------------------------------------------------

    def _fase_preparo(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        t = self.tipo
        if t is Tipo.CHAMAR:
            self._mudar("indo")
            return Ordem(direcao=self._lado(pet.x_centro, cursor[0]), reacao=f"{self.voz}?", animacoes=("parado",))
        if t is Tipo.CORDINHA or t is Tipo.LASER:
            self._mudar("cacando")
            return Ordem(direcao=self._lado(pet.x_centro, self.brinquedo.x), reacao="!",  # type: ignore[union-attr]
                         animacoes=("brincando", "sentado"))
        direcao = self._lado(pet.x_centro, self.origem[0])
        b = self.brinquedo
        assert b is not None
        b.vx = b.vy = 0.0
        b.x, b.y = self.origem
        if self.t_fase == dt:  # primeiro quadro
            fala = "!" if t is not Tipo.NOVELO else "!!"
            return Ordem(direcao=direcao, reacao=fala, animacoes=("brincando", "sentado"))
        if self.t_fase < 0.7:
            return Ordem(direcao=direcao, animacoes=("brincando", "sentado"))
        self._arremessar(pet)
        self._mudar("buscando")
        return Ordem(direcao=direcao, animacoes=("brincando", "sentado"))

    def _fase_caindo(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        b = self.brinquedo
        assert b is not None
        direcao = self._lado(pet.x_centro, b.x)
        if self.t_fase == dt:
            return Ordem(direcao=direcao, reacao="!", animacoes=("sentado", "parado"))
        if b.no_chao:
            self._mudar("buscando")
        return Ordem(direcao=direcao, animacoes=("sentado", "parado"))

    def _fase_buscando(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        b = self.brinquedo
        assert b is not None
        dx = b.x - pet.x_centro
        perto = abs(dx) < self.w * 0.28
        baixo = b.y > self.chao - self.h * 0.6
        devagar = abs(b.vx) < self.h * 3.0
        if perto and baixo and devagar and pet.no_chao:
            return self._alcancou(pet)
        if self.t_fase > 14.0:  # não conseguiu alcançar (brinquedo preso numa borda?)
            return self._fim(pet)
        return self._correr_ate(pet, b.x, rapido=True)

    def _alcancou(self, pet: EstadoPet) -> Ordem:
        b = self.brinquedo
        assert b is not None
        t = self.tipo
        direcao = self._lado(pet.x_centro, b.x)
        if t is Tipo.BOLA:
            b.na_boca = True
            self._mudar("trazendo")
            return Ordem(direcao=direcao, reacao="peguei!", animacoes=("parado",))
        if t is Tipo.OSSO:
            b.na_boca = True
            self._mudar("roendo")
            return Ordem(direcao=direcao, reacao="♥", animacoes=("roendo", "sentado"))
        if t in (Tipo.PETISCO, Tipo.PEIXINHO):
            b.na_boca = True
            self._mudar("comendo")
            return Ordem(direcao=direcao, reacao="nhac!", animacoes=("roendo", "sentado"))
        if t is Tipo.NOVELO:
            return self._dar_patada(pet)
        return self._fim(pet)

    def _fase_trazendo(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        alvo = self.origem[0]
        if self.com_mouse:  # traz até onde a pessoa está agora
            alvo = min(max(float(cursor[0]), self.esq + self.w * 0.5), self.dir - self.w * 0.5)
        if abs(alvo - pet.x_centro) < self.w * 0.3 or self.t_fase > 12.0:
            b = self.brinquedo
            assert b is not None
            b.na_boca = False
            direcao = self._ultima_direcao
            b.x = pet.x_centro + direcao * self.w * 0.42
            b.vx, b.vy, b.no_chao = direcao * self.h * 0.8, -self.h * 1.5, False
            self._mudar("orgulhoso")
            return Ordem(direcao=direcao, reacao=f"{self.voz}! de novo?", duracao_reacao_ms=2200,
                         animacoes=("sentado", "parado"))
        return self._correr_ate(pet, alvo, rapido=True)

    def _fase_orgulhoso(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        if self.com_mouse and self.tipo is Tipo.BOLA and self.t_fase > 1.4:
            return self._voltar_para_mao(pet, cursor)
        if self.t_fase > 2.6:
            return self._sumir_e_terminar(pet)
        return Ordem(direcao=self._ultima_direcao, animacoes=("sentado", "parado"))

    def _fase_roendo(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        reacao = None
        if self.t_fase >= self._proxima_fala:
            self._proxima_fala = self.t_fase + 1.8
            reacao = self.rng.choice(("nhac", "nhac nhac", "♥", "crec crec"))
        if self.t_fase > 8.0:
            b = self.brinquedo
            assert b is not None
            b.na_boca = False
            b.y = self.chao - b.raio
            self._mudar("orgulhoso")
            return Ordem(direcao=self._ultima_direcao, reacao=f"{self.voz}! ♥", animacoes=("carinho", "sentado"))
        return Ordem(direcao=self._ultima_direcao, reacao=reacao, animacoes=("roendo", "sentado"))

    def _fase_comendo(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        reacao = None
        if self.t_fase >= self._proxima_fala:
            self._proxima_fala = self.t_fase + 1.0
            reacao = self.rng.choice(("nhac", "nham nham", "hmm!"))
        if self.t_fase > 2.4:
            b = self.brinquedo
            assert b is not None
            b.visivel = False  # comeu tudo
            self._mudar("satisfeito")
            return Ordem(direcao=self._ultima_direcao, reacao="♥♥", animacoes=("carinho", "sentado"))
        return Ordem(direcao=self._ultima_direcao, reacao=reacao, animacoes=("roendo", "sentado"))

    def _fase_satisfeito(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        if self.t_fase > 2.2:
            return self._fim(pet)
        return Ordem(direcao=self._ultima_direcao, animacoes=("carinho", "sentado"))

    # novelo: o gato persegue e dá patadas até cansar
    def _dar_patada(self, pet: EstadoPet) -> Ordem:
        b = self.brinquedo
        assert b is not None
        self._acertos += 1
        lado = self.rng.choice((-1, 1)) if self._acertos < self._acertos_meta else self._ultima_direcao
        b.vx = lado * self.h * self.rng.uniform(3.0, 6.0)
        b.vy = -self.h * self.rng.uniform(3.0, 6.5)
        b.no_chao = False
        direcao = self._lado(pet.x_centro, b.x)
        fala = self.rng.choice(("!", "miau!", "pá!", "")) or None
        if self._acertos >= self._acertos_meta:
            self._mudar("cansou")
            return Ordem(direcao=direcao, reacao="miau ♥", animacoes=("sentado", "parado"),
                         pular=(direcao * self.h * 1.5, -self.h * 5.0))
        self._mudar("buscando")
        return Ordem(direcao=direcao, reacao=fala, animacoes=("pulando", "caindo"),
                     pular=(direcao * self.h * 1.5, -self.h * 5.0))

    def _fase_cansou(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        if not pet.no_chao:
            return Ordem(direcao=self._ultima_direcao, animacoes=("pulando", "caindo"))
        if self.t_fase > 3.0:
            return self._sumir_e_terminar(pet)
        return Ordem(direcao=self._ultima_direcao, animacoes=("sentado", "parado"))

    # cordinha e laser: persegue até o tempo acabar
    def _fase_cacando(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        b = self.brinquedo
        assert b is not None
        limite = 15.0 if self.tipo is Tipo.CORDINHA else 12.0
        if self.t_fase > limite:
            b.visivel = False
            self._mudar("satisfeito" if self.tipo is Tipo.CORDINHA else "confuso")
            fala = "miau ♥" if self.tipo is Tipo.CORDINHA else "miau?"
            return Ordem(direcao=self._ultima_direcao, reacao=fala, animacoes=("sentado", "parado"))
        if not pet.no_chao:
            return Ordem(direcao=self._ultima_direcao, animacoes=("pulando", "caindo"))
        dx = b.x - pet.x_centro
        altura = self.chao - b.y  # quanto o brinquedo está acima do chão
        alcance = self.h * 2.6
        if abs(dx) < self.w * 0.9 and altura < alcance and self._recarga_pulo == 0.0:
            self._recarga_pulo = self.rng.uniform(0.9, 1.6)
            subir = max(altura - self.h * 0.3, self.h * 0.5)
            vy = -math.sqrt(2 * _GRAVIDADE * self.h * subir)
            direcao = 1 if dx >= 0 else -1
            fala = self.rng.choice(("!", "miau!", None, None))
            return Ordem(direcao=direcao, reacao=fala, animacoes=("pulando", "caindo"),
                         pular=(dx * 2.0, vy))
        if abs(dx) > self.w * 0.35:
            return self._correr_ate(pet, b.x, rapido=abs(dx) > self.w * 1.6)
        return Ordem(direcao=self._lado(pet.x_centro, b.x), animacoes=("brincando", "sentado", "parado"))

    def _fase_confuso(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        if self.t_fase > 2.0:
            return self._fim(pet)
        # olha para um lado e para o outro procurando o pontinho
        direcao = 1 if int(self.t_fase / 0.6) % 2 == 0 else -1
        return Ordem(direcao=direcao, animacoes=("sentado", "parado"))

    # vem cá
    def _fase_indo(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        alvo = min(max(cursor[0], self.esq + self.w * 0.5), self.dir - self.w * 0.5)
        if abs(alvo - pet.x_centro) < self.w * 0.3:
            self._mudar("chegou")
            return Ordem(direcao=self._lado(pet.x_centro, cursor[0]), reacao=f"{self.voz}! ♥",
                         animacoes=("sentado", "parado"))
        if self.t_fase > 10.0:
            return self._fim(pet)
        return self._correr_ate(pet, alvo, rapido=abs(alvo - pet.x_centro) > self.w * 2)

    def _fase_chegou(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        if self.t_fase > 2.5:
            return self._fim(pet)
        return Ordem(direcao=self._lado(pet.x_centro, cursor[0]), animacoes=("sentado", "parado"))

    def _fase_sumindo(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        b = self.brinquedo
        if b is not None:
            b.opacidade = max(0.0, 1.0 - self.t_fase / _DURACAO_SUMIR)
            if b.opacidade == 0.0:
                b.visivel = False
        if b is None or not b.visivel:
            return self._fim(pet)
        return Ordem(direcao=self._ultima_direcao, animacoes=("sentado", "parado"))

    # -- auxiliares ------------------------------------------------------------

    # jogar com o mouse: o brinquedo espera na mão da pessoa
    def _fase_na_mao(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        b = self.brinquedo
        assert b is not None
        direcao = self._lado(pet.x_centro, b.x)
        if self._soltar_pedido:
            self._soltar_pedido = False
            self._segurando = False
            return self._lancar_da_mao(pet, cursor)
        if self.t_fase > _ESPERA_NA_MAO_MAX:
            return self._fim(pet)

        reacao = None
        if self.t_fase >= self._proxima_fala:
            primeira = self._proxima_fala == 0.0
            self._proxima_fala = self.t_fase + self.rng.uniform(2.5, 4.0)
            if primeira:
                reacao = f"{self.voz}! {self.voz}!" if self.voz != "miau" else "!!"
            else:
                reacao = self.rng.choice(("joga!", f"{self.voz}!", "!!", "♥"))

        # Acompanha o brinquedo pelo chão sem grudar: fica a uns passos de distância.
        dx = b.x - pet.x_centro
        if abs(dx) > self.w * 2.5:
            ordem = self._correr_ate(pet, b.x, rapido=abs(dx) > self.w * 6)
            ordem.reacao = reacao
            return ordem
        anim = ("brincando", "parado") if self._segurando else ("brincando", "sentado")
        return Ordem(direcao=direcao, reacao=reacao, animacoes=anim)

    def _lancar_da_mao(self, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        b = self.brinquedo
        assert b is not None
        vx, vy = self._velocidade_cursor()
        velocidade = math.hypot(vx, vy)
        maxima = self.h * _VELOCIDADE_MAXIMA
        if velocidade > maxima:
            vx, vy = vx * maxima / velocidade, vy * maxima / velocidade
        elif velocidade < self.h * _SO_SOLTAR:
            vx = vy = 0.0  # clique sem arrastar: só larga
        b.x = min(max(float(cursor[0]), self.esq + b.raio), self.dir - b.raio)
        b.y = min(float(cursor[1]), self.chao - b.raio)
        b.vx, b.vy, b.no_chao, b.na_boca = vx, vy, False, False
        self.origem = (b.x, b.y)
        self._rodadas += 1
        self.tempo = 0.0  # a trava de 45 s conta a partir do arremesso
        self._mudar("caindo" if self.tipo in (Tipo.PETISCO, Tipo.PEIXINHO) else "buscando")
        return Ordem(direcao=self._lado(pet.x_centro, b.x), reacao="!", animacoes=("correndo", "andando"))

    def _velocidade_cursor(self) -> tuple[float, float]:
        if len(self._historico_cursor) < 2:
            return 0.0, 0.0
        t0, x0, y0 = self._historico_cursor[0]
        t1, x1, y1 = self._historico_cursor[-1]
        if t1 - t0 <= 1e-6:
            return 0.0, 0.0
        return (x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0)

    def _voltar_para_mao(self, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        b = self.brinquedo
        assert b is not None
        b.na_boca = False
        b.vx = b.vy = 0.0
        b.x, b.y = float(cursor[0]), float(cursor[1])
        b.no_chao = False
        self._historico_cursor.clear()
        self._mudar("na_mao")
        self._proxima_fala = self.rng.uniform(2.5, 4.0)
        return Ordem(direcao=self._lado(pet.x_centro, b.x), reacao="de novo! de novo!",
                     duracao_reacao_ms=1800, animacoes=("brincando", "sentado"))

    def _mudar(self, fase: str) -> None:
        self.fase = fase
        self.t_fase = 0.0
        self._proxima_fala = 0.0

    def _fim(self, pet: EstadoPet) -> Ordem:
        if self.brinquedo is not None:
            self.brinquedo.visivel = False
        self.fase = "fim"
        return Ordem(direcao=self._ultima_direcao, animacoes=("sentado", "parado"), terminou=True)

    def _fase_fim(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> Ordem:
        return self._fim(pet)

    def _sumir_e_terminar(self, pet: EstadoPet) -> Ordem:
        self._mudar("sumindo")
        return Ordem(direcao=self._ultima_direcao, animacoes=("sentado", "parado"))

    @staticmethod
    def _lado(de: float, para: float) -> int:
        return 1 if para >= de else -1

    def _correr_ate(self, pet: EstadoPet, alvo: float, *, rapido: bool) -> Ordem:
        direcao = self._lado(pet.x_centro, alvo)
        if rapido:
            vel = max(self.vel * 2.4, self.h * 3.2)
            return Ordem(vx=direcao * vel, direcao=direcao, animacoes=("correndo", "andando"))
        return Ordem(vx=direcao * self.vel, direcao=direcao, animacoes=("andando",))

    def _arremessar(self, pet: EstadoPet) -> None:
        """Joga o brinquedo para o lado que tem mais espaço, para longe do pet."""
        b = self.brinquedo
        assert b is not None
        ox = self.origem[0]
        espaco_dir = self.dir - ox
        espaco_esq = ox - self.esq
        if self.rng.random() < 0.25:
            lado = self.rng.choice((-1, 1))
        else:
            lado = 1 if espaco_dir >= espaco_esq else -1
        forca = self.rng.uniform(4.0, 8.0)
        b.vx = lado * self.h * forca
        b.vy = -self.h * self.rng.uniform(7.0, 9.5)
        b.no_chao = False

    def _mover_brinquedo(self, dt: float, pet: EstadoPet, cursor: tuple[float, float]) -> None:
        b = self.brinquedo
        assert b is not None
        if not b.visivel:
            return
        h = self.h
        if b.na_boca:
            b.x = pet.x_centro + self._ultima_direcao * self.w * 0.42
            boca_alta = self.fase == "trazendo"
            b.y = self.chao - h * (0.42 if boca_alta else 0.2)
            b.vx = b.vy = 0.0
            return
        if b.tipo is Tipo.LASER:
            alvo = min(max(cursor[0], self.esq + b.raio), self.dir - b.raio)
            if self.fase == "cacando":
                b.x += (alvo - b.x) * min(1.0, dt * 18.0)
            b.y = self.chao - b.raio
            return
        if b.tipo is Tipo.CORDINHA:
            self._balancar_cordinha(dt, cursor)
            return
        if self.fase == "na_mao":
            b.x, b.y = float(cursor[0]), float(cursor[1])
            b.vx = b.vy = 0.0
            b.no_chao = False
            return
        if self.fase == "preparo":
            return

        g = _GRAVIDADE * h
        b.vy += g * dt
        b.x += b.vx * dt
        b.y += b.vy * dt
        if b.x - b.raio < self.esq:
            b.x = self.esq + b.raio
            b.vx = abs(b.vx) * _RESTITUICAO_PAREDE
        elif b.x + b.raio > self.dir:
            b.x = self.dir - b.raio
            b.vx = -abs(b.vx) * _RESTITUICAO_PAREDE
        piso = self.chao - b.raio
        if b.y >= piso:
            b.y = piso
            if b.vy > h * 2.0:
                b.vy = -b.vy * _RESTITUICAO_CHAO
                b.no_chao = False
            else:
                b.vy = 0.0
                b.no_chao = True
                b.vx *= math.exp(-_ATRITO_ROLANDO * dt)
                if abs(b.vx) < h * _PARADO:
                    b.vx = 0.0
        if b.tipo in (Tipo.BOLA, Tipo.NOVELO):
            b.angulo += b.vx * dt / max(b.raio, 1.0)
        elif b.tipo is Tipo.OSSO and not b.no_chao:
            b.angulo += 9.0 * dt * (1 if b.vx >= 0 else -1)
        elif b.tipo is Tipo.OSSO:
            b.angulo *= math.exp(-6.0 * dt)
        if b.tipo is Tipo.NOVELO:
            b.rastro.append((b.x, b.y))
            del b.rastro[:-14]

    def _balancar_cordinha(self, dt: float, cursor: tuple[float, float]) -> None:
        """A ponta da cordinha é um pêndulo preso ao cursor (mola amortecida)."""
        b = self.brinquedo
        assert b is not None
        if self.fase != "cacando":
            return
        ax, ay = float(cursor[0]), float(cursor[1])
        b.ancora = (ax, ay)
        h = self.h
        comprimento = h * 1.4
        b.vy += _GRAVIDADE * h * 0.6 * dt
        dx, dy = b.x - ax, b.y - ay
        dist = math.hypot(dx, dy) or 1.0
        excesso = dist - comprimento
        if excesso > 0:
            k = 60.0
            b.vx -= dx / dist * excesso * k * dt
            b.vy -= dy / dist * excesso * k * dt
        amortece = math.exp(-1.6 * dt)
        b.vx *= amortece
        b.vy *= amortece
        b.x += b.vx * dt
        b.y += b.vy * dt
        piso = self.chao - b.raio
        if b.y > piso:
            b.y = piso
            b.vy = min(b.vy, 0.0)
            b.vx *= math.exp(-4.0 * dt)
