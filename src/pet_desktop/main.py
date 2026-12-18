"""Ponto de entrada, loop principal (QTimer) e orquestração do pet-desktop.

Ordem obrigatória de inicialização (ver docs/ARQUITETURA.md §4.7 e §6):
1. Configurar variáveis de ambiente de DPI antes de criar o ``QApplication``.
2. Garantir instância única no Windows via mutex nomeado (``CreateMutexW``).
3. Criar ``QApplication`` e chamar ``setQuitOnLastWindowClosed(False)``.
4. Montar ``Aplicacao`` (chão, sprites, comportamento, movimento, janela e bandeja)
   e iniciar o loop.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Qt, QTimer
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import QApplication

from pet_desktop.bandeja import Bandeja, criar_icone_padrao
from pet_desktop.brincadeira import Brincadeira, EstadoPet, Tipo, brincadeiras_da_especie
from pet_desktop.barra_tarefas import (
    EstadoChao,
    Monitor,
    Mudanca,
    VigiaChao,
    listar_monitores,
    monitor_do_ponto,
    tela_cheia_ativa,
)
from pet_desktop.comportamento import Comportamento, Direcao, Estado, PerfilComportamento
from pet_desktop.janela import JanelaPet
from pet_desktop.janela_brinquedo import JanelaBrinquedo
from pet_desktop.janela_mao import JanelaMao
from pet_desktop.movimento import Movimento
from pet_desktop.sprites import DefinicaoPet, Sprites, listar_pets, pasta_assets

__all__ = ["Aplicacao", "configurar_ambiente_dpi", "main"]

logger = logging.getLogger(__name__)

_NOME_MUTEX = "Local\\PetDesktop_InstanciaUnica_v1"
_ERROR_ALREADY_EXISTS = 183

_FPS_PADRAO = 30
_DT_MAXIMO = 0.1
_INTERVALO_AMBIENTE_MS = 1000
_INTERVALO_REAFIRMAR_TOPO_S = 5.0

# Carinho: mouse parado em cima do pet.
_CARINHO_INICIO_S = 1.2        # tempo com o mouse em cima até o pet reagir
_CARINHO_TOLERANCIA_S = 0.35   # saídas rápidas do cursor não interrompem o carinho
_CARINHO_BOLHA_S = 2.6         # intervalo entre os balões enquanto recebe carinho
_CARINHO_SONO_S = 14.0         # carinho contínuo por esse tempo faz o pet dormir
_FALAS_CARINHO_GATO = ("prrr…", "♥", "purr ♥", "prrrr ♥", "miau ♥")


def _falas_carinho(voz: str) -> tuple[str, ...]:
    """Balões do carinho: gatos ronronam, os outros usam a própria voz."""
    if voz == "miau":
        return _FALAS_CARINHO_GATO
    return ("♥", f"{voz}! ♥", "♥♥", f"{voz} {voz} ♥")


def _em_modo_dev() -> bool:
    """Consulta ``dev.dev_mode`` sem forçar o import de ``pet_desktop.dev`` fora de dev."""
    mod = sys.modules.get("pet_desktop.dev")
    if mod is not None:
        return bool(getattr(mod, "dev_mode", False))
    return os.environ.get("PET_DESKTOP_DEV") == "1"


# ---------------------------------------------------------------------------
# Inicialização de ambiente (DPI e instância única)
# ---------------------------------------------------------------------------


def configurar_ambiente_dpi() -> None:
    """Declara Per-Monitor DPI Aware V2 em pixels físicos antes do QApplication."""
    if sys.platform == "win32":
        os.environ.setdefault("QT_QPA_PLATFORM", "windows:dpiawareness=2")
        os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")


class _InstanciaUnica:
    """Garante uma única instância do app no Windows usando CreateMutexW."""

    def __init__(self, nome: str = _NOME_MUTEX) -> None:
        self._nome = nome
        self._handle: int | None = None
        self._kernel32: ctypes.WinDLL | None = None

    def adquirir(self) -> bool:
        """Retorna True se esta for a única instância; False se já houver outra."""
        if sys.platform != "win32":
            return True
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateMutexW(None, False, self._nome)
        erro = ctypes.get_last_error()
        if not handle:
            logger.warning("CreateMutexW falhou (erro %d); seguindo sem trava", erro)
            return True

        self._kernel32 = kernel32
        self._handle = int(handle)
        if erro == _ERROR_ALREADY_EXISTS:
            self.liberar()
            return False
        return True

    def liberar(self) -> None:
        if self._handle is not None and self._kernel32 is not None:
            self._kernel32.CloseHandle(self._handle)
            self._handle = None


# ---------------------------------------------------------------------------
# Auxiliares de integração entre módulos
# ---------------------------------------------------------------------------


def _definir_chao(movimento: Movimento, estado_chao: EstadoChao, *, cair: bool) -> None:
    """Aplica o chão ao Movimento usando teto/cair quando suportado."""
    try:
        movimento.definir_chao(
            estado_chao.chao,
            teto=estado_chao.area_util.topo,
            cair=cair,
        )
    except TypeError:
        movimento.definir_chao(estado_chao.chao)


def _criar_icone_pet(sprites: Sprites) -> QIcon:
    quadro = sprites.quadro_atual()
    if quadro.isNull():
        return criar_icone_padrao()
    reduzido = quadro.scaled(
        32,
        32,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    return QIcon(reduzido)


# ---------------------------------------------------------------------------
# Orquestração da aplicação
# ---------------------------------------------------------------------------


class Aplicacao(QObject):
    """Liga chão, comportamento, física, sprites, janela e bandeja."""

    def __init__(
        self,
        app: QApplication,
        pasta: Path | None = None,
        *,
        fps: int = _FPS_PADRAO,
        dev_mode: bool | None = None,
    ) -> None:
        super().__init__()
        self.app = app
        self.settings = QSettings("PetDesktop", "pet-desktop")
        self.pasta_assets = pasta if pasta is not None else pasta_assets()
        self._dev_mode = _em_modo_dev() if dev_mode is None else bool(dev_mode)
        self._depuracao_visivel = self._dev_mode

        definicoes = listar_pets(self.pasta_assets)
        if not definicoes:
            raise RuntimeError(f"Nenhum pet válido encontrado em {self.pasta_assets}")
        self.pets: dict[str, DefinicaoPet] = {d.id: d for d in definicoes}

        pet_salvo = str(self.settings.value("pet_atual", "gato"))
        if pet_salvo in self.pets:
            pet_inicial = pet_salvo
        elif "gato" in self.pets:
            pet_inicial = "gato"
        else:
            pet_inicial = definicoes[0].id

        self._fator_velocidade = self._ler_velocidade_salva()
        self._atravessavel = self._ler_bool_salvo("atravessavel", False)
        self._pausado = False
        self._visivel_usuario = True
        self._em_tela_cheia = False
        self._arrastando = False
        self._encerrando = False

        # Estado do carinho (mouse parado em cima do pet)
        self._tempo_sobre = 0.0
        self._tempo_fora = 0.0
        self._carinho_ativo = False
        self._tempo_carinho = 0.0
        self._proxima_bolha = 0.0
        self._indice_fala = 0

        # Brincadeira em andamento (bola, novelo...) e a janela que desenha o brinquedo
        self._brincadeira: Brincadeira | None = None
        self._janela_brinquedo: JanelaBrinquedo | None = None
        self._janela_mao: JanelaMao | None = None  # pega o clique de arremesso
        self._anim_brincadeira: str | None = None
        self._mult_anim_brincadeira = 1.0
        self._pos_menu_pet: tuple[int, int, float] | None = None

        # Medição inicial do chão (sempre após o QApplication existir).
        self.vigia = VigiaChao(intervalo=_INTERVALO_AMBIENTE_MS / 1000.0)
        self._restaurar_monitor_salvo()
        estado_chao = self.vigia.estado

        self.definicao: DefinicaoPet
        self.sprites: Sprites
        self.comportamento: Comportamento
        self.movimento: Movimento
        self._montar_pet(self.pets[pet_inicial], estado_chao, preservar_x=None)

        # Janela do pet
        self.janela = JanelaPet(atravessavel=self._atravessavel, dev_mode=self._dev_mode)
        self.janela.definir_tamanho(self.sprites.largura, self.sprites.altura)
        self.janela.escala_mudou.connect(self._ao_mudar_escala_janela)
        self.janela.clique_simples.connect(self._ao_clique_simples)
        self.janela.duplo_clique.connect(self._ao_duplo_clique)
        self.janela.arrasto_iniciado.connect(self._ao_iniciar_arrasto)
        self.janela.arrasto_movido.connect(self._ao_mover_arrasto)
        self.janela.arrasto_finalizado.connect(self._ao_finalizar_arrasto)
        self.janela.menu_contexto_solicitado.connect(self._ao_abrir_menu_contexto)

        # Bandeja
        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        icone = _criar_icone_pet(self.sprites)
        ordem_especies = {"Gato": 0, "Cachorro": 1}
        definicoes_menu = sorted(
            definicoes,
            key=lambda d: (
                ordem_especies.get(d.especie, 9),
                d.especie,
                d.id not in ("gato", "capitu"),  # pets "da casa" primeiro
                d.ordem,  # ordem do gerador: raças agrupadas, cores na sequência
                d.id,
            ),
        )
        lista_pets = [(d.id, d.nome, d.especie, d.raca, d.cor) for d in definicoes_menu]
        self.bandeja = Bandeja(
            icone,
            lista_pets,
            self.definicao.id,
            velocidade_inicial=self._fator_velocidade,
            atravessavel_inicial=self._atravessavel,
            escala_dpi=estado_chao.monitor.escala,
            dev_mode=self._dev_mode,
            depuracao_inicial=self._depuracao_visivel,
            parent=self,
        )
        self.bandeja.alternar_visibilidade.connect(self.alternar_visibilidade)
        self.bandeja.pausar_alternado.connect(self.pausar)
        self.bandeja.velocidade_alterada.connect(self.definir_velocidade)
        self.bandeja.atravessavel_alternado.connect(self.definir_atravessavel)
        self.bandeja.pet_escolhido.connect(self.trocar_pet)
        self.bandeja.brincadeira_escolhida.connect(self.iniciar_brincadeira)
        self.bandeja.parar_brincadeira.connect(self.parar_brincadeira)
        self._atualizar_menu_brincar()
        self.bandeja.definir_fonte_monitores(self._opcoes_monitores)
        self.bandeja.monitor_escolhido.connect(self.mover_para_monitor)
        if self._dev_mode:
            self.bandeja.depuracao_alternada.connect(self.definir_depuracao_visivel)
            self.bandeja.reiniciar_posicao.connect(self.reiniciar_posicao)
        self.bandeja.sair.connect(self.encerrar)
        self.bandeja.mostrar()

        # Primeiro quadro e exibição
        self._apresentar_agora()
        self.janela.exibir()

        # Timers
        agora = time.perf_counter()
        self._ultimo_tick = agora
        self._proximo_topo = agora + _INTERVALO_REAFIRMAR_TOPO_S

        intervalo_ms = max(16, round(1000 / max(1, min(int(fps), 60))))
        self._timer_loop = QTimer(self)
        self._timer_loop.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer_loop.setInterval(intervalo_ms)
        self._timer_loop.timeout.connect(self._tick)

        self._timer_ambiente = QTimer(self)
        self._timer_ambiente.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer_ambiente.setInterval(_INTERVALO_AMBIENTE_MS)
        self._timer_ambiente.timeout.connect(self._checar_ambiente)
        self._timer_ambiente.start()

        self._checar_ambiente()
        self._atualizar_execucao_loop()

    # -- Controles públicos --------------------------------------------------

    @property
    def dev_mode(self) -> bool:
        """Indica se a aplicação está rodando com os recursos de desenvolvimento."""
        return self._dev_mode

    def trocar_pet(self, pet_id: str) -> None:
        """Troca o pet ativo em tempo real, preservando a posição horizontal."""
        nova_definicao = self.pets.get(pet_id)
        if nova_definicao is None or nova_definicao.id == self.definicao.id:
            return

        self._cancelar_arrasto_se_ativo()
        self._encerrar_brincadeira()
        self._encerrar_carinho(reagir=False)
        x_anterior = self.movimento.x
        self._montar_pet(nova_definicao, self.vigia.estado, preservar_x=x_anterior)
        self.janela.definir_tamanho(self.sprites.largura, self.sprites.altura)

        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self.bandeja.atualizar_icone(_criar_icone_pet(self.sprites))
        self.bandeja.definir_pet_atual(pet_id)
        self._atualizar_menu_brincar()
        self.settings.setValue("pet_atual", pet_id)
        self._apresentar_agora()

    def mover_para_monitor(self, chave: str) -> None:
        """Leva o pet para a tela escolhida no menu e lembra a escolha."""
        monitor = self._achar_monitor(chave)
        if monitor is None:
            logger.warning("tela %r não encontrada", chave)
            return

        self._cancelar_arrasto_se_ativo()
        self._encerrar_brincadeira()
        self._encerrar_carinho(reagir=False)
        self.settings.setValue("monitor", monitor.nome)

        if monitor.handle != self.vigia.estado.monitor.handle:
            mudanca = self.vigia.seguir_monitor(monitor.handle)
            if mudanca is not None:
                self._aplicar_mudanca_ambiente(mudanca)
            # Na troca de tela o pet aparece no meio do chão da tela nova (sem cair).
            _definir_chao(self.movimento, self.vigia.estado, cair=False)
            self.movimento.centralizar()

        self._forcar_estado_seguro(Estado.PARADO)
        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self._apresentar_agora()
        if self._visivel_usuario and not self._em_tela_cheia:
            self.janela.exibir()
        self.janela.mostrar_reacao(f"{self.definicao.voz}!", 1200)

    def pausar(self, pausado: bool) -> None:
        """Pausa ou retoma o loop principal do pet."""
        novo = bool(pausado)
        if novo == self._pausado:
            return
        self._pausado = novo
        if novo:
            self._cancelar_arrasto_se_ativo()
        self.bandeja.definir_pausado(novo)
        self._atualizar_execucao_loop()

    def definir_velocidade(self, fator: float) -> None:
        """Ajusta o multiplicador de velocidade da caminhada/corrida."""
        valor = max(0.25, min(float(fator), 4.0))
        self._fator_velocidade = valor
        self.bandeja.definir_velocidade(valor)
        self.settings.setValue("velocidade", valor)

    def alternar_visibilidade(self) -> None:
        """Mostra ou oculta a janela do pet a pedido do usuário."""
        self._visivel_usuario = not self._visivel_usuario
        if self._visivel_usuario:
            if not self._em_tela_cheia:
                self._apresentar_agora()
                self.janela.exibir()
        else:
            self._cancelar_arrasto_se_ativo()
            self.janela.ocultar()
        self.bandeja.definir_visivel(self._visivel_usuario)
        self._atualizar_execucao_loop()

    def definir_atravessavel(self, atravessavel: bool) -> None:
        """Alterna o modo atravessável (ignorar cliques) da janela."""
        novo = bool(atravessavel)
        self._atravessavel = novo
        if novo:
            self._cancelar_arrasto_se_ativo()
        self.janela.definir_atravessavel(novo)
        self.bandeja.definir_atravessavel(novo)
        self.settings.setValue("atravessavel", novo)

    def definir_depuracao_visivel(self, visivel: bool) -> None:
        """Mostra ou oculta a camada de depuração (exclusivo do modo dev)."""
        if not self._dev_mode:
            return
        novo = bool(visivel)
        self._depuracao_visivel = novo
        self.janela.definir_depuracao_visivel(novo)
        self.bandeja.definir_depuracao_visivel(novo)
        if novo:
            self._sincronizar_depuracao()

    def alternar_depuracao(self) -> None:
        """Alterna a visibilidade da camada de depuração no modo dev."""
        self.definir_depuracao_visivel(not self._depuracao_visivel)

    def reiniciar_posicao(self) -> None:
        """Reposiciona o pet no centro do chão atual em estado parado (uso em dev)."""
        self._cancelar_arrasto_se_ativo()
        mudanca = self.vigia.reconsultar(forcar=True)
        if mudanca is not None:
            self._aplicar_mudanca_ambiente(mudanca)

        estado_chao = self.vigia.estado
        self.movimento = Movimento(
            self.sprites.largura,
            self.sprites.altura,
            self.sprites.margem_pe,
        )
        _definir_chao(self.movimento, estado_chao, cair=False)
        self.movimento.centralizar()
        self._forcar_estado_seguro(Estado.PARADO)
        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self._apresentar_agora()
        if self._visivel_usuario and not self._em_tela_cheia:
            self.janela.exibir()
        logger.info("posição do pet reiniciada para %s", self.movimento.posicao)

    def limpar_recursos(self) -> None:
        """Para timers e oculta janela/bandeja sem chamar app.quit()."""
        if self._encerrando:
            return
        self._encerrando = True
        self._timer_loop.stop()
        self._timer_ambiente.stop()
        self._encerrar_brincadeira()
        if self._janela_brinquedo is not None:
            self._janela_brinquedo.close()
        if self._janela_mao is not None:
            self._janela_mao.close()
        self.janela.ocultar()
        self.janela.close()
        self.bandeja.ocultar()

    def encerrar(self) -> None:
        """Encerra a aplicação de forma limpa."""
        self.limpar_recursos()
        self.app.quit()

    # -- Loop principal e checagem de ambiente -------------------------------

    def _tick(self) -> None:
        agora = time.perf_counter()
        dt = min(agora - self._ultimo_tick, _DT_MAXIMO)
        self._ultimo_tick = agora

        if self._arrastando:
            self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
            self.sprites.atualizar(dt)
            self._apresentar_agora()
            return

        if self._brincadeira is not None:
            self._tick_brincadeira(dt)
            return

        self._atualizar_carinho(dt)
        self.comportamento.atualizar(dt)
        vx = (
            self.comportamento.fator_vx()
            * self.sprites.velocidade_fisica
            * self._fator_velocidade
        )
        if self.movimento.atualizar(dt, vx):
            self.comportamento.ao_bater_na_borda()

        if getattr(self.movimento, "pousou", False):
            self.comportamento.ao_pousar()
        elif getattr(self.movimento, "caindo", False):
            self.comportamento.cair()
        elif self.comportamento.estado is Estado.CAINDO:
            self.comportamento.ao_pousar()

        dt_anim = dt * self._fator_velocidade if self.comportamento.estado.em_movimento else dt
        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self.sprites.atualizar(dt_anim)
        self._apresentar_agora()

    def _checar_ambiente(self) -> None:
        em_tela_cheia = tela_cheia_ativa()
        if em_tela_cheia != self._em_tela_cheia:
            self._em_tela_cheia = em_tela_cheia
            if em_tela_cheia:
                self._cancelar_arrasto_se_ativo()
                self.janela.ocultar()
            elif self._visivel_usuario:
                self._apresentar_agora()
                self.janela.exibir()
            self._atualizar_execucao_loop()

        if self._em_tela_cheia:
            return

        mudanca = self.vigia.reconsultar(forcar=True)
        if mudanca is not None:
            self._aplicar_mudanca_ambiente(mudanca)

        agora = time.perf_counter()
        if agora >= self._proximo_topo:
            self._proximo_topo = agora + _INTERVALO_REAFIRMAR_TOPO_S
            if self._visivel_usuario:
                self.janela.manter_no_topo()

    # -- Interações do mouse -------------------------------------------------

    def _ao_clique_simples(self) -> None:
        if not self._pode_interagir() or self._arrastando or self._brincadeira is not None:
            return
        estado = self.comportamento.estado
        if estado in (Estado.ARRASTADO, Estado.CAINDO):
            return

        if estado is Estado.DORMINDO:
            self.janela.mostrar_reacao("zzz", 900)
            return

        if estado is Estado.SENTADO:
            self._forcar_estado_seguro(Estado.SENTADO)
            self.janela.mostrar_reacao(f"{self.definicao.voz}! ♥", 1200)
        else:
            self._forcar_estado_seguro(Estado.SENTADO)
            self.janela.mostrar_reacao(f"{self.definicao.voz}!", 1200)

        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self._apresentar_agora()

    def _ao_duplo_clique(self) -> None:
        if not self._pode_interagir() or self._arrastando or self._brincadeira is not None:
            return
        estado = self.comportamento.estado
        if estado in (Estado.ARRASTADO, Estado.CAINDO):
            return

        if estado is Estado.DORMINDO:
            if not self._forcar_estado_seguro(Estado.PARADO):
                self._forcar_estado_seguro(Estado.ANDANDO)
            self.janela.mostrar_reacao(f"{self.definicao.voz}!", 1200)
        else:
            if not self._forcar_estado_seguro(Estado.CORRENDO):
                self._forcar_estado_seguro(Estado.ANDANDO)
            self.janela.mostrar_reacao("♥", 1000)

        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self._apresentar_agora()

    def _ao_iniciar_arrasto(self, x: int, y: int) -> None:
        if not self._pode_interagir():
            return
        self._encerrar_brincadeira()
        self._encerrar_carinho(reagir=False)
        self._arrastando = True
        self.comportamento.agarrar()
        self.movimento.agarrar()
        self.movimento.arrastar_para(x, y)
        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self._apresentar_agora()

    def _ao_mover_arrasto(self, x: int, y: int) -> None:
        if not self._arrastando:
            return
        self.movimento.arrastar_para(x, y)
        self._apresentar_agora()

    def _ao_finalizar_arrasto(self) -> None:
        if not self._arrastando:
            return
        self._arrastando = False

        # Se o usuário soltou o pet em outro monitor, passa a acompanhar esse monitor.
        self._atualizar_monitor_por_posicao()

        self.comportamento.soltar()
        self.movimento.soltar()
        if not getattr(self.movimento, "caindo", True):
            self.comportamento.ao_pousar()

        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self._apresentar_agora()

    def _ao_abrir_menu_contexto(self, x: int, y: int) -> None:
        # Lembra onde foi o clique: é dali que a pessoa "joga" o brinquedo.
        self._pos_menu_pet = (int(x), int(y), time.perf_counter())
        self.bandeja.abrir_menu_em(x, y)

    def _ao_mudar_escala_janela(self, _escala: float) -> None:
        mudanca = self.vigia.reconsultar(forcar=True)
        if mudanca is not None:
            self._aplicar_mudanca_ambiente(mudanca)

    # -- Auxiliares internos -------------------------------------------------

    def _montar_pet(
        self,
        definicao: DefinicaoPet,
        estado_chao: EstadoChao,
        *,
        preservar_x: float | None,
    ) -> None:
        self.definicao = definicao
        self.sprites = Sprites(definicao, estado_chao.monitor.escala)
        perfil = (
            PerfilComportamento.de_dict(definicao.comportamento)
            if definicao.comportamento
            else PerfilComportamento.padrao()
        )
        self.comportamento = Comportamento(perfil)
        self.movimento = Movimento(
            self.sprites.largura,
            self.sprites.altura,
            self.sprites.margem_pe,
        )
        _definir_chao(self.movimento, estado_chao, cair=False)

        if preservar_x is not None:
            self.movimento.posicionar(preservar_x)
        else:
            centro_x = estado_chao.chao.esquerda + max(
                0.0,
                (estado_chao.chao.largura - self.sprites.largura) / 2.0,
            )
            self.movimento.posicionar(centro_x)

    def _aplicar_mudanca_ambiente(self, mudanca: Mudanca) -> None:
        if mudanca.escala_mudou:
            escala = mudanca.atual.monitor.escala
            self.sprites.redimensionar(escala)
            self.janela.definir_tamanho(self.sprites.largura, self.sprites.altura)
            self.movimento.redimensionar(
                self.sprites.largura,
                self.sprites.altura,
                self.sprites.margem_pe,
            )
            self.bandeja.atualizar_escala(escala)

        if mudanca.chao_mudou or mudanca.monitor_mudou or mudanca.escala_mudou:
            _definir_chao(self.movimento, mudanca.atual, cair=not self._arrastando)

        if self._visivel_usuario and not self._em_tela_cheia:
            self._apresentar_agora()

    # -- Telas (monitores) -----------------------------------------------------

    @staticmethod
    def _monitores_ordenados() -> list[Monitor]:
        """Monitores da esquerda para a direita (e de cima para baixo), como no Windows."""
        return sorted(
            listar_monitores(),
            key=lambda m: (m.area_total.esquerda, m.area_total.topo),
        )

    @staticmethod
    def _chave_monitor(monitor: Monitor) -> str:
        return monitor.nome or str(monitor.handle)

    def _achar_monitor(self, chave: str) -> Monitor | None:
        try:
            monitores = self._monitores_ordenados()
        except Exception:  # noqa: BLE001 - falha de ambiente não pode derrubar o app
            logger.debug("falha ao listar monitores", exc_info=True)
            return None
        for monitor in monitores:
            if self._chave_monitor(monitor) == chave:
                return monitor
        return None

    def _opcoes_monitores(self) -> list[tuple[str, str, bool]]:
        """Itens do submenu "Tela": (chave, rótulo, é a tela atual do pet)."""
        atual = self.vigia.estado.monitor
        opcoes = []
        for indice, monitor in enumerate(self._monitores_ordenados(), start=1):
            area = monitor.area_total
            rotulo = f"Tela {indice} — {area.largura}×{area.altura}"
            if monitor.principal:
                rotulo += " (principal)"
            eh_atual = monitor.handle == atual.handle or (
                bool(monitor.nome) and monitor.nome == atual.nome
            )
            opcoes.append((self._chave_monitor(monitor), rotulo, eh_atual))
        return opcoes

    def _restaurar_monitor_salvo(self) -> None:
        """Na abertura, volta para a tela escolhida da última vez (se ainda existir)."""
        nome = str(self.settings.value("monitor", "") or "")
        if not nome:
            return
        monitor = self._achar_monitor(nome)
        if monitor is not None and monitor.handle != self.vigia.estado.monitor.handle:
            self.vigia.seguir_monitor(monitor.handle)

    def _atualizar_monitor_por_posicao(self) -> None:
        try:
            cx = round(self.movimento.x + self.sprites.largura / 2.0)
            cy = round(self.movimento.y + self.sprites.altura / 2.0)
            monitor_alvo = monitor_do_ponto(cx, cy)
        except Exception:  # noqa: BLE001 - falha de ambiente não pode derrubar o loop
            logger.debug("não foi possível detectar o monitor ao soltar o pet", exc_info=True)
            return

        if monitor_alvo.handle != self.vigia.estado.monitor.handle:
            mudanca = self.vigia.seguir_monitor(monitor_alvo.handle)
            if mudanca is not None:
                self._aplicar_mudanca_ambiente(mudanca)

    def _cancelar_arrasto_se_ativo(self) -> None:
        if not self._arrastando:
            return
        self._arrastando = False
        self.comportamento.soltar()
        self.movimento.soltar()
        if not getattr(self.movimento, "caindo", True):
            self.comportamento.ao_pousar()

    def _pode_interagir(self) -> bool:
        return self._visivel_usuario and not self._pausado and not self._em_tela_cheia

    def _animacao_atual(self) -> str:
        if self._brincadeira is not None and self._anim_brincadeira:
            return self._anim_brincadeira
        if (
            self._carinho_ativo
            and self.comportamento.estado is Estado.SENTADO
            and "carinho" in self.definicao.animacoes
        ):
            return "carinho"
        return str(getattr(self.comportamento, "animacao", self.comportamento.estado.value))

    # -- Carinho (mouse parado em cima do pet) -------------------------------

    def _atualizar_carinho(self, dt: float) -> None:
        """Detecta o mouse parado em cima do pet e faz ele reagir ao "carinho"."""
        estado = self.comportamento.estado
        pode = (
            self._pode_interagir()
            and not self._atravessavel
            and estado not in (Estado.ARRASTADO, Estado.CAINDO)
        )
        cursor = QCursor.pos()
        sobre = pode and self.janela.cursor_sobre_pet(cursor.x(), cursor.y())

        if not sobre:
            self._tempo_fora += dt
            if self._tempo_fora >= _CARINHO_TOLERANCIA_S:
                self._tempo_sobre = 0.0
                if self._carinho_ativo:
                    self._encerrar_carinho(reagir=pode)
            return

        self._tempo_fora = 0.0
        self._tempo_sobre += dt

        if not self._carinho_ativo:
            if self._tempo_sobre >= _CARINHO_INICIO_S:
                self._iniciar_carinho(cursor.x())
            return

        self._tempo_carinho += dt
        if estado is Estado.DORMINDO:
            # Dormindo: continua dormindo, mas mostra que está gostando.
            if self._tempo_carinho >= self._proxima_bolha:
                self._proxima_bolha = self._tempo_carinho + _CARINHO_BOLHA_S * 1.5
                self.janela.mostrar_reacao("zzz ♥", 1600)
            return

        if self._tempo_carinho >= _CARINHO_SONO_S:
            # Tanto carinho que pegou no sono.
            if self._forcar_estado_seguro(Estado.DORMINDO):
                self._proxima_bolha = self._tempo_carinho + _CARINHO_BOLHA_S
                self.janela.mostrar_reacao("zzz…", 1800)
                return

        if estado is not Estado.SENTADO:
            # Algo tirou o pet do lugar (ex.: clique); volta a sentar para o carinho.
            self._forcar_estado_seguro(Estado.SENTADO)

        if self._tempo_carinho >= self._proxima_bolha:
            self._proxima_bolha = self._tempo_carinho + _CARINHO_BOLHA_S
            falas = _falas_carinho(self.definicao.voz)
            fala = falas[self._indice_fala % len(falas)]
            if self._tempo_carinho >= _CARINHO_SONO_S * 0.6:
                fala = "♥♥♥"
            self._indice_fala += 1
            self.janela.mostrar_reacao(fala, 1800)

    def _iniciar_carinho(self, cursor_x: int) -> None:
        self._carinho_ativo = True
        self._tempo_carinho = 0.0
        self._proxima_bolha = 0.0
        if self.comportamento.estado is Estado.DORMINDO:
            return

        centro = self.movimento.x + self.sprites.largura / 2.0
        direcao = Direcao.DIREITA if cursor_x >= centro else Direcao.ESQUERDA
        try:
            self.comportamento.forcar(Estado.SENTADO, duracao=600.0, direcao=direcao)
        except (ValueError, KeyError):
            self._carinho_ativo = False

    def _encerrar_carinho(self, *, reagir: bool) -> None:
        if not self._carinho_ativo:
            self._tempo_sobre = 0.0
            return
        self._carinho_ativo = False
        self._tempo_sobre = 0.0
        self._tempo_carinho = 0.0
        if self.comportamento.estado is Estado.SENTADO:
            # Fica mais um pouquinho sentado e depois volta à rotina normal.
            try:
                self.comportamento.forcar(Estado.SENTADO, duracao=2.0)
            except (ValueError, KeyError):
                pass
            if reagir:
                self.janela.mostrar_reacao(f"{self.definicao.voz}?", 1200)

    # -- Brincadeiras (menu Brincar) ----------------------------------------

    def iniciar_brincadeira(self, brincadeira_id: str) -> None:
        """Começa uma brincadeira (ex.: "bola"). Ignora se o pet não puder brincar agora."""
        try:
            tipo = Tipo(brincadeira_id)
        except ValueError:
            logger.warning("brincadeira desconhecida: %r", brincadeira_id)
            return
        if not self._pode_interagir() or self._arrastando:
            return
        if not getattr(self.movimento, "no_chao", True) or self.movimento.y_chao is None:
            return
        self._encerrar_brincadeira()
        self._encerrar_carinho(reagir=False)

        origem = QCursor.pos()
        ox, oy = origem.x(), origem.y()
        if self._pos_menu_pet is not None and time.perf_counter() - self._pos_menu_pet[2] < 30.0:
            ox, oy = self._pos_menu_pet[0], self._pos_menu_pet[1]
        self._pos_menu_pet = None

        chao = self.vigia.estado.chao
        linha_chao = self.movimento.y_chao + self.sprites.altura - self.sprites.margem_pe
        self._brincadeira = Brincadeira(
            tipo,
            especie=self.definicao.especie,
            pet_largura=self.sprites.largura,
            pet_altura=self.sprites.altura,
            chao_esquerda=chao.esquerda,
            chao_direita=chao.direita,
            linha_chao=linha_chao,
            origem=(ox, oy),
            pet_x_centro=self.movimento.x + self.sprites.largura / 2.0,
            velocidade_pet=self.sprites.velocidade_fisica * self._fator_velocidade,
            voz=self.definicao.voz,
            jogar_com_mouse=True,
        )
        if self._janela_brinquedo is None:
            self._janela_brinquedo = JanelaBrinquedo()
        if self._brincadeira.com_mouse:
            self._preparar_mao()
        self.bandeja.definir_brincando(True)

    def _preparar_mao(self) -> None:
        """Cria a "mão" que pega o clique e avisa (uma vez) como se joga."""
        if self._janela_mao is None:
            self._janela_mao = JanelaMao()
            self._janela_mao.apertou.connect(self._ao_apertar_mao)
            self._janela_mao.soltou.connect(self._ao_soltar_mao)
            self._janela_mao.cancelou.connect(self.parar_brincadeira)
        if not self._ler_bool_salvo("dica_jogar_vista", False):
            self.settings.setValue("dica_jogar_vista", True)
            self.bandeja.notificar(
                "Jogar com o mouse",
                "Segure o botão esquerdo, arraste e solte para jogar. "
                "Um clique só deixa cair. Botão direito para a brincadeira.",
            )

    def _ao_apertar_mao(self) -> None:
        if self._brincadeira is not None:
            self._brincadeira.segurar()

    def _ao_soltar_mao(self) -> None:
        if self._brincadeira is not None:
            self._brincadeira.soltar()

    def parar_brincadeira(self) -> None:
        """Encerra a brincadeira atual pelo menu."""
        if self._brincadeira is not None:
            self._encerrar_brincadeira(natural=True)

    def _atualizar_menu_brincar(self) -> None:
        itens = [(tipo.value, rotulo) for tipo, rotulo in brincadeiras_da_especie(self.definicao.especie)]
        self.bandeja.definir_brincadeiras(itens)
        self.bandeja.definir_brincando(self._brincadeira is not None)

    def _escolher_animacao(self, preferidas: tuple[str, ...]) -> tuple[str, float]:
        """Primeira animação que o pet tem. Correr com o sprite de andar acelera os passos."""
        disponiveis = self.definicao.animacoes
        for nome in preferidas:
            if nome in disponiveis:
                mult = 1.8 if nome == "andando" and preferidas[0] == "correndo" else 1.0
                return nome, mult
        return "parado", 1.0

    def _tick_brincadeira(self, dt: float) -> None:
        brincadeira = self._brincadeira
        assert brincadeira is not None
        cursor = QCursor.pos()
        no_chao = bool(getattr(self.movimento, "no_chao", True))
        pet = EstadoPet(self.movimento.x + self.sprites.largura / 2.0, no_chao)
        ordem = brincadeira.atualizar(dt, pet, (cursor.x(), cursor.y()))

        if ordem.pular is not None and no_chao:
            self.movimento.pular(*ordem.pular)
        self.movimento.atualizar(dt, ordem.vx if no_chao else 0.0)

        direcao = Direcao.DIREITA if ordem.direcao > 0 else Direcao.ESQUERDA
        self.comportamento.definir_direcao(direcao)
        if ordem.reacao:
            self.janela.mostrar_reacao(ordem.reacao, ordem.duracao_reacao_ms)

        preferidas = ordem.animacoes
        if not getattr(self.movimento, "no_chao", True):
            preferidas = ("pulando", "caindo")
        self._anim_brincadeira, self._mult_anim_brincadeira = self._escolher_animacao(preferidas)
        self.sprites.tocar(self._anim_brincadeira, direcao)
        self.sprites.atualizar(dt * self._mult_anim_brincadeira)
        self._apresentar_agora()
        if self._janela_brinquedo is not None:
            self._janela_brinquedo.mostrar(brincadeira.brinquedo if brincadeira.tem_brinquedo else None)
        if self._janela_mao is not None:
            if brincadeira.na_mao:
                self._janela_mao.acompanhar(cursor.x(), cursor.y())
            elif not self._janela_mao.apertado:
                self._janela_mao.esconder()

        if ordem.terminou:
            self._encerrar_brincadeira(natural=True)

    def _encerrar_brincadeira(self, *, natural: bool = False) -> None:
        brincadeira = self._brincadeira
        if brincadeira is None:
            return
        brincadeira.cancelar()
        self._brincadeira = None
        self._anim_brincadeira = None
        self._mult_anim_brincadeira = 1.0
        if self._janela_brinquedo is not None:
            self._janela_brinquedo.esconder()
        if self._janela_mao is not None:
            self._janela_mao.esconder()
        self.bandeja.definir_brincando(False)
        if not getattr(self.movimento, "no_chao", True):
            self.comportamento.cair()  # termina o pulo e pousa pela física normal
        elif natural:
            try:
                self.comportamento.forcar(Estado.SENTADO, duracao=2.5)
            except (ValueError, KeyError):
                self._forcar_estado_seguro(Estado.PARADO)
        else:
            self._forcar_estado_seguro(Estado.PARADO)

    def _forcar_estado_seguro(self, estado: Estado) -> bool:
        try:
            self.comportamento.forcar(estado)
            return True
        except (ValueError, KeyError):
            return False

    def _sincronizar_depuracao(self) -> None:
        if not self._dev_mode:
            return
        animacao = self.sprites.animacao_atual
        self.janela.atualizar_depuracao(
            estado=self.comportamento.estado.value,
            quadro=self.sprites.indice_quadro,
            total_quadros=animacao.quadros,
            chao=self.vigia.estado.chao,
            margem_pe=self.sprites.margem_pe,
        )

    def _apresentar_agora(self) -> None:
        x, y = self.movimento.posicao
        self.janela.apresentar(x, y, self.sprites.quadro_atual())
        if self._dev_mode:
            self._sincronizar_depuracao()

    def _atualizar_execucao_loop(self) -> None:
        deve_rodar = self._visivel_usuario and not self._pausado and not self._em_tela_cheia
        if not deve_rodar:
            self._encerrar_brincadeira()
        if deve_rodar:
            if not self._timer_loop.isActive():
                self._ultimo_tick = time.perf_counter()
                self._timer_loop.start()
        elif self._timer_loop.isActive():
            self._timer_loop.stop()

    def _ler_velocidade_salva(self) -> float:
        try:
            valor = float(self.settings.value("velocidade", 1.0))
        except (TypeError, ValueError):
            return 1.0
        return max(0.25, min(valor, 4.0))

    def _ler_bool_salvo(self, chave: str, padrao: bool) -> bool:
        valor = self.settings.value(chave, padrao)
        if isinstance(valor, bool):
            return valor
        if isinstance(valor, str):
            return valor.strip().lower() in {"1", "true", "sim", "yes"}
        return bool(valor)


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada do pet-desktop."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    configurar_ambiente_dpi()

    trava = _InstanciaUnica()
    if not trava.adquirir():
        return 0

    try:
        # Reaproveita a QApplication que já existir (testes, modo dev); só pode haver uma.
        app = QApplication.instance() or QApplication(sys.argv if argv is None else argv)
        app.setOrganizationName("PetDesktop")
        app.setApplicationName("pet-desktop")
        app.setQuitOnLastWindowClosed(False)

        aplicacao = Aplicacao(app)
        app.aboutToQuit.connect(aplicacao.limpar_recursos)
        return int(app.exec())
    finally:
        trava.liberar()


if __name__ == "__main__":
    raise SystemExit(main())
