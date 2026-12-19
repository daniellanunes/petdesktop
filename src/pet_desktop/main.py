"""Ponto de entrada, loop principal (QTimer) e orquestração do pet-desktop.

Ordem obrigatória de inicialização (ver docs/ARQUITETURA.md §4.7 e §6):
1. Configurar variáveis de ambiente de DPI antes de criar o ``QApplication``.
2. Garantir instância única: mutex nomeado (``CreateMutexW``) no Windows,
   trava de arquivo (``flock``) no macOS.
3. Criar ``QApplication`` e chamar ``setQuitOnLastWindowClosed(False)``.
4. Montar ``Aplicacao`` (chão, sprites, comportamento, movimento, janela e bandeja)
   e iniciar o loop.
"""

from __future__ import annotations

import ctypes
import json
import logging
import random
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from pet_desktop import macos
from pet_desktop.assistente import Assistente
from pet_desktop.atualizacao import Resultado, VerificadorAtualizacao
from pet_desktop.bandeja import Bandeja, criar_icone_padrao
from pet_desktop.brincadeira import Brincadeira, EstadoPet, Ordem, Tipo, brincadeiras_da_especie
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
from pet_desktop.convivio import Agenda, Convivio, Participante, TipoConvivio, escolher_tipo
from pet_desktop.janela import JanelaPet
from pet_desktop.janela_brinquedo import JanelaBrinquedo
from pet_desktop.janela_mao import JanelaMao
from pet_desktop.janela_poder import JanelaPoder
from pet_desktop.movimento import Movimento
from pet_desktop.plataforma import FONTE_INTERFACE, TravaArquivo
from pet_desktop.poderes import EfeitoPoder
from pet_desktop.sons import som_da_voz
from pet_desktop.sprites import DefinicaoPet, Sprites, listar_pets, pasta_assets

__all__ = ["Aplicacao", "PetVivo", "configurar_ambiente_dpi", "main"]

logger = logging.getLogger(__name__)

_NOME_MUTEX = "Local\\PetDesktop_InstanciaUnica_v1"
_ERROR_ALREADY_EXISTS = 183

_FPS_PADRAO = 30
_DT_MAXIMO = 0.1
_INTERVALO_AMBIENTE_MS = 1000
_INTERVALO_REAFIRMAR_TOPO_S = 5.0
MAXIMO_PETS = 6  # pets ao mesmo tempo na tela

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
    """Garante uma única instância do app: CreateMutexW no Windows, flock nos outros sistemas."""

    def __init__(self, nome: str = _NOME_MUTEX) -> None:
        self._nome = nome
        self._handle: int | None = None
        self._kernel32: ctypes.WinDLL | None = None
        self._trava: TravaArquivo | None = None

    def adquirir(self) -> bool:
        """Retorna True se esta for a única instância; False se já houver outra."""
        if sys.platform != "win32":
            self._trava = TravaArquivo("pet-desktop.instancia")
            return self._trava.adquirir()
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
        if self._trava is not None:
            self._trava.liberar()
            self._trava = None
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


class PetVivo(QObject):
    """Um pet na tela: chão, comportamento, física, sprites, janela, carinho e brincadeiras.

    Os controles globais (velocidade, pausa, ocultar, ignorar cliques, tela cheia), o menu
    e os timers ficam na ``Aplicacao``, que pode ter vários pets ao mesmo tempo.
    """

    def __init__(
        self,
        pai: Aplicacao,
        definicao: DefinicaoPet,
        *,
        monitor: str = "",
        x: float | None = None,
        fracao: float | None = None,
    ) -> None:
        super().__init__(pai)
        self.pai = pai
        self._arrastando = False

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

        # Convívio com outro pet (pega-pega, lutinha, batalha...): a Aplicacao manda as ordens.
        self._convivio: Convivio | None = None
        self._ordem_convivio: Ordem | None = None

        # Poderes (golpes assinatura com efeito visual e disparo espontâneo)
        self._efeito_poder: EfeitoPoder | None = None
        self._janela_poder: JanelaPoder | None = None
        self._poder_anim_restante = 0.0
        self._prox_poder_auto = random.uniform(22.0, 50.0)

        # Missão de guardião: correr até a janela que está distraindo a pessoa.
        self._missao_x: float | None = None
        self._missao_vx = 0.0
        self._monitor_de_casa: int | None = None  # para voltar, se a janela era em outra tela

        # Cada pet acompanha o chão da sua própria tela.
        self.vigia = VigiaChao(intervalo=_INTERVALO_AMBIENTE_MS / 1000.0)
        self._restaurar_monitor(monitor)
        estado_chao = self.vigia.estado

        self.definicao: DefinicaoPet
        self.sprites: Sprites
        self.comportamento: Comportamento
        self.movimento: Movimento
        self._montar_pet(definicao, estado_chao, preservar_x=x)
        if x is None and fracao is not None:
            chao = estado_chao.chao
            self.movimento.posicionar(chao.esquerda + max(0.0, chao.largura - self.sprites.largura) * fracao)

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
        if self._dev_mode:
            self.janela.definir_depuracao_visivel(self._depuracao_visivel)

        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self._apresentar_agora()
        if self._visivel_usuario and not self._em_tela_cheia:
            self.janela.exibir()

    # -- O que vem da Aplicacao (vale para todos os pets) ---------------------

    @property
    def _dev_mode(self) -> bool:
        return self.pai._dev_mode

    @property
    def _depuracao_visivel(self) -> bool:
        return self.pai._depuracao_visivel

    @property
    def _fator_velocidade(self) -> float:
        return self.pai._fator_velocidade

    @property
    def _atravessavel(self) -> bool:
        return self.pai._atravessavel

    @property
    def _pausado(self) -> bool:
        return self.pai._pausado

    @property
    def _visivel_usuario(self) -> bool:
        return self.pai._visivel_usuario

    @property
    def _em_tela_cheia(self) -> bool:
        return self.pai._em_tela_cheia

    @property
    def settings(self) -> QSettings:
        return self.pai.settings

    @property
    def id(self) -> str:
        return self.definicao.id

    @property
    def monitor_nome(self) -> str:
        return self.vigia.estado.monitor.nome or ""

    @property
    def monitor_chave(self) -> str:
        monitor = self.vigia.estado.monitor
        return monitor.nome or str(monitor.handle)

    # -- Controles públicos --------------------------------------------------

    def trocar_pet(self, pet_id: str) -> None:
        """Troca o pet ativo em tempo real, preservando a posição horizontal."""
        nova_definicao = self.pai.pets.get(pet_id)
        if nova_definicao is None or nova_definicao.id == self.definicao.id:
            return

        self._cancelar_arrasto_se_ativo()
        self.pai.cancelar_convivio_de(self)
        self._encerrar_brincadeira()
        self._encerrar_poder()
        self._encerrar_carinho(reagir=False)
        x_anterior = self.movimento.x
        self._montar_pet(nova_definicao, self.vigia.estado, preservar_x=x_anterior)
        self.janela.definir_tamanho(self.sprites.largura, self.sprites.altura)

        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self._apresentar_agora()
        self.janela.mostrar_reacao(f"{self.definicao.voz}!", 1200)
        if self.definicao.som:
            self.tocar_som()
        self._prox_poder_auto = random.uniform(18.0, 45.0)
        self.pai._ao_pet_mudar(self)

    def mover_para_monitor(self, chave: str) -> None:
        """Leva o pet para a tela escolhida no menu e lembra a escolha."""
        monitor = self._achar_monitor(chave)
        if monitor is None:
            logger.warning("tela %r não encontrada", chave)
            return

        self._cancelar_arrasto_se_ativo()
        self.pai.cancelar_convivio_de(self)
        self._encerrar_brincadeira()
        self._encerrar_carinho(reagir=False)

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
        self.pai._ao_pet_mudar(self)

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

    def mostrar(self) -> None:
        self._apresentar_agora()
        self.janela.exibir()

    def ocultar(self) -> None:
        self._cancelar_arrasto_se_ativo()
        self._encerrar_poder()
        self.janela.ocultar()

    def limpar_recursos(self) -> None:
        """Encerra a brincadeira e fecha as janelas deste pet."""
        self._cancelar_arrasto_se_ativo()
        self._encerrar_brincadeira()
        self._encerrar_poder()
        for janela in (self._janela_brinquedo, self._janela_mao, self._janela_poder, self.janela):
            if janela is not None:
                janela.hide()
                janela.close()
                janela.deleteLater()  # libera a memória (pets podem ser adicionados e removidos)
        self._janela_brinquedo = None
        self._janela_mao = None
        self._janela_poder = None

    # -- Loop principal e checagem de ambiente -------------------------------

    def tick(self, dt: float) -> None:
        """Avança um quadro deste pet (chamado pelo loop da Aplicacao)."""
        self._tick_poder(dt)
        if self._arrastando:
            self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
            self.sprites.atualizar(dt)
            self._apresentar_agora()
            return

        if self._missao_x is not None:
            self._tick_missao(dt)
            return

        if self._brincadeira is not None:
            self._tick_brincadeira(dt)
            return

        if self._convivio is not None:
            ordem, self._ordem_convivio = self._ordem_convivio, None
            if ordem is not None:
                self._aplicar_ordem(ordem, dt)
            return

        if self._poder_anim_restante > 0.0:
            self._poder_anim_restante = max(0.0, self._poder_anim_restante - dt)
        # No ar ele não para para posar: segue o fluxo normal e continua caindo.
        if self._poder_anim_restante > 0.0 and getattr(self.movimento, "no_chao", True):
            anim, mult = self._escolher_animacao(("atacando", "brincando", "pulando", "parado"))
            self.sprites.tocar(anim, self.comportamento.direcao)
            self.sprites.atualizar(dt * mult)
            self._apresentar_agora()
            return

        self._atualizar_carinho(dt)
        self._atualizar_poder_espontaneo(dt)
        self.comportamento.atualizar(dt)
        if self.pai.focando:
            self._ficar_quieto()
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

    def checar_ambiente(self, reafirmar_topo: bool) -> None:
        """Acompanha mudanças do chão/monitor (chamado a cada segundo pela Aplicacao)."""
        mudanca = self.vigia.reconsultar(forcar=True)
        if mudanca is not None:
            self._aplicar_mudanca_ambiente(mudanca)
        if reafirmar_topo:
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
        if self.definicao.som:
            self.tocar_som()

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
        self.pai.cancelar_convivio_de(self)
        self._missao_x = None
        self._monitor_de_casa = None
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
        self.pai.abrir_menu_do_pet(self, x, y)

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
            self.pai._ao_mudar_escala(self, escala)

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

    def _restaurar_monitor(self, nome: str) -> None:
        """Na abertura, volta para a tela salva deste pet (se ainda existir)."""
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
            self.pai._ao_pet_mudar(self)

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
        em_ordem = self._brincadeira is not None or self._convivio is not None or self._missao_x is not None
        if em_ordem and self._anim_brincadeira:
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
        self.pai.cancelar_convivio_de(self)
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
        self.pai._sincronizar_menu(self)

    def _preparar_mao(self) -> None:
        """Cria a "mão" que pega o clique e avisa (uma vez) como se joga."""
        if self._janela_mao is None:
            self._janela_mao = JanelaMao()
            self._janela_mao.apertou.connect(self._ao_apertar_mao)
            self._janela_mao.soltou.connect(self._ao_soltar_mao)
            self._janela_mao.cancelou.connect(self.parar_brincadeira)
        if not self.pai._ler_bool_salvo("dica_jogar_vista", False) and self.pai.bandeja is not None:
            self.settings.setValue("dica_jogar_vista", True)
            self.pai.bandeja.notificar(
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
        self._aplicar_ordem(ordem, dt)
        if self._janela_brinquedo is not None:
            self._janela_brinquedo.mostrar(brincadeira.brinquedo if brincadeira.tem_brinquedo else None)
        if self._janela_mao is not None:
            if brincadeira.na_mao:
                self._janela_mao.acompanhar(cursor.x(), cursor.y())
            elif not self._janela_mao.apertado:
                self._janela_mao.esconder()

        if ordem.terminou:
            self._encerrar_brincadeira(natural=True)

    def _aplicar_ordem(self, ordem: Ordem, dt: float) -> None:
        """Executa uma ordem de brincadeira ou de convívio: anda, pula, vira e fala."""
        no_chao = bool(getattr(self.movimento, "no_chao", True))
        if ordem.pular is not None and no_chao:
            self.movimento.pular(*ordem.pular)
        self.movimento.atualizar(dt, ordem.vx if no_chao else 0.0)

        direcao = Direcao.DIREITA if ordem.direcao > 0 else Direcao.ESQUERDA
        self.comportamento.definir_direcao(direcao)
        if ordem.reacao:
            self.janela.mostrar_reacao(ordem.reacao, ordem.duracao_reacao_ms)
        if ordem.usar_poder_em is not None:
            self.usar_poder(alvo=ordem.usar_poder_em)

        preferidas = ordem.animacoes
        if not getattr(self.movimento, "no_chao", True):
            preferidas = ("pulando", "caindo")
        self._anim_brincadeira, self._mult_anim_brincadeira = self._escolher_animacao(preferidas)
        self.sprites.tocar(self._anim_brincadeira, direcao)
        self.sprites.atualizar(dt * self._mult_anim_brincadeira)
        self._apresentar_agora()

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
        self.pai._sincronizar_menu(self)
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

    # -- Foco, lembretes e guardião -------------------------------------------

    def _ficar_quieto(self) -> None:
        """Durante o foco o pet só senta e dorme, para não distrair."""
        if self.comportamento.estado not in (Estado.PARADO, Estado.ANDANDO, Estado.CORRENDO):
            return
        estado, duracao = random.choice(((Estado.SENTADO, 20.0), (Estado.DORMINDO, 90.0)))
        try:
            self.comportamento.forcar(estado, duracao=duracao)
        except (ValueError, KeyError):
            self._forcar_estado_seguro(Estado.SENTADO)

    def chamar_atencao(self) -> None:
        """Acorda e dá um pulinho: tem recado para a pessoa."""
        if self._arrastando or self._brincadeira is not None or self._missao_x is not None:
            return
        self.pai.cancelar_convivio_de(self)
        if self.comportamento.estado in (Estado.DORMINDO, Estado.ANDANDO, Estado.CORRENDO, Estado.PARADO):
            try:
                self.comportamento.forcar(Estado.SENTADO, duracao=30.0)
            except (ValueError, KeyError):
                pass
        self.movimento.pular(0.0, -self.sprites.altura * 5.0)

    def comemorar(self) -> None:
        """Começou a pausa do foco."""
        self.chamar_atencao()
        self.janela.mostrar_reacao("♥", 1800)

    def correr_para(self, x: int, y: int) -> None:
        """Larga tudo e corre até embaixo do ponto (x, y), mudando de tela se preciso."""
        if self._arrastando:
            return
        self.pai.cancelar_convivio_de(self)
        self._encerrar_brincadeira()
        self._encerrar_carinho(reagir=False)
        try:
            destino = monitor_do_ponto(x, y)
        except Exception:  # noqa: BLE001 - falha de ambiente não pode derrubar o app
            destino = None
        atual = self.vigia.estado.monitor.handle
        if destino is not None and destino.handle != atual:
            if self._monitor_de_casa is None:
                self._monitor_de_casa = atual
            self._ir_para_tela(destino.handle)
        self._missao_x = float(x)
        distancia = abs(x - (self.movimento.x + self.sprites.largura / 2.0))
        # chega em até ~2,5 s, mesmo numa tela larga
        self._missao_vx = max(self.sprites.velocidade_fisica * 2.2, distancia / 2.5)

    def _tick_missao(self, dt: float) -> None:
        assert self._missao_x is not None
        dx = self._missao_x - (self.movimento.x + self.sprites.largura / 2.0)
        direcao = 1 if dx >= 0 else -1
        if abs(dx) <= max(4.0, self._missao_vx * dt):
            ordem = Ordem(direcao=self.comportamento.direcao.value, animacoes=("brincando", "parado"))
        else:
            ordem = Ordem(vx=direcao * self._missao_vx, direcao=direcao, animacoes=("correndo", "andando"))
        self._aplicar_ordem(ordem, dt)

    def dar_o_bote(self) -> None:
        """Pulão em cima da janela, na hora de fechar."""
        self.movimento.pular(0.0, -self.sprites.altura * 10.0)

    def largar_missao(self) -> None:
        if self._missao_x is None:
            return
        self._missao_x = None
        self._anim_brincadeira = None
        self._mult_anim_brincadeira = 1.0
        casa, self._monitor_de_casa = self._monitor_de_casa, None
        if self._arrastando:
            return
        if casa is not None:
            self._ir_para_tela(casa)
        if not getattr(self.movimento, "no_chao", True):
            self.comportamento.cair()
        else:
            self._forcar_estado_seguro(Estado.SENTADO)

    def _ir_para_tela(self, handle: int) -> None:
        mudanca = self.vigia.seguir_monitor(handle)
        if mudanca is not None:
            self._aplicar_mudanca_ambiente(mudanca)
        _definir_chao(self.movimento, self.vigia.estado, cair=False)
        self.movimento.centralizar()

    # -- Convívio com outros pets --------------------------------------------

    @property
    def dormindo(self) -> bool:
        return self.comportamento.estado is Estado.DORMINDO

    @property
    def em_convivio(self) -> bool:
        return self._convivio is not None

    def livre_para_conviver(self) -> bool:
        """Pode ser chamado para brincar com outro pet agora?"""
        if self._arrastando or self._brincadeira is not None or self._carinho_ativo or self._convivio:
            return False
        if self._missao_x is not None:
            return False
        if self.comportamento.estado in (Estado.ARRASTADO, Estado.CAINDO):
            return False
        return bool(getattr(self.movimento, "no_chao", True))

    def participante(self) -> Participante:
        return Participante(
            x_centro=self.movimento.x + self.sprites.largura / 2.0,
            largura=float(self.sprites.largura),
            altura=float(self.sprites.altura),
            velocidade=self.sprites.velocidade_fisica * self._fator_velocidade,
            especie=self.definicao.especie,
            voz=self.definicao.voz,
            no_chao=bool(getattr(self.movimento, "no_chao", True)),
            dormindo=self.dormindo,
            monitor=self.monitor_chave,
            tem_poder=self.definicao.poder is not None,
            y_centro=self.movimento.y + self.sprites.altura * 0.48,
        )

    def preparar_para_conviver(self) -> bool:
        """Larga o que estiver fazendo (e acorda) para brincar. False se não der agora."""
        if self._arrastando:
            return False
        self._encerrar_brincadeira()
        self._encerrar_carinho(reagir=False)
        if self.dormindo:
            self._forcar_estado_seguro(Estado.PARADO)
            self.janela.mostrar_reacao("!", 900)
        return bool(getattr(self.movimento, "no_chao", True))

    def entrar_no_convivio(self, convivio: Convivio) -> None:
        self._encerrar_carinho(reagir=False)
        self._convivio = convivio
        self._ordem_convivio = None

    def receber_ordem(self, ordem: Ordem) -> None:
        self._ordem_convivio = ordem

    def sair_do_convivio(self, *, natural: bool, deitar: bool = False) -> None:
        if self._convivio is None:
            return
        self._convivio = None
        self._ordem_convivio = None
        self._anim_brincadeira = None
        self._mult_anim_brincadeira = 1.0
        if not getattr(self.movimento, "no_chao", True):
            self.comportamento.cair()
        elif deitar:
            if not self._forcar_estado_seguro(Estado.DORMINDO):
                self._forcar_estado_seguro(Estado.SENTADO)
        elif natural:
            try:
                self.comportamento.forcar(Estado.SENTADO, duracao=3.0)
            except (ValueError, KeyError):
                self._forcar_estado_seguro(Estado.PARADO)
        else:
            self._forcar_estado_seguro(Estado.PARADO)
        self.sprites.tocar(self._animacao_atual(), self.comportamento.direcao)
        self._apresentar_agora()

    # -- Poderes e sons do pet -----------------------------------------------

    def tocar_som(self) -> None:
        """Toca o som próprio do pet. É som ambiente: dá para desligar e não corta avisos."""
        # No Mac quem sabe da tela cheia é o assistente (o pet some com a troca de mesa).
        if self.pai.assistente is None or self.pai.assistente.em_tela_cheia:
            return
        nome = som_da_voz(self.definicao.voz, self.definicao.som)
        self.pai.assistente.sons.tocar_ambiente(nome)

    def _origem_poder(self) -> tuple[float, float]:
        dx = self.sprites.largura * (0.68 if self.comportamento.direcao is Direcao.DIREITA else 0.32)
        return (self.movimento.x + dx, self.movimento.y + self.sprites.altura * 0.48)

    def usar_poder(
        self,
        *,
        alvo: tuple[float, float] | None = None,
        espontaneo: bool = False,
    ) -> bool:
        """Dispara o poder assinatura do pet com som, balão e efeito visual."""
        poder = self.definicao.poder
        if poder is None or self._arrastando or not self._visivel_usuario or self._em_tela_cheia:
            return False
        if not espontaneo and alvo is None:
            self.pai.cancelar_convivio_de(self)
            self._encerrar_brincadeira()
            self._encerrar_carinho(reagir=False)
            if self.dormindo:
                self._forcar_estado_seguro(Estado.PARADO)

        direcao = self.comportamento.direcao.value
        if alvo is not None:
            centro = self.movimento.x + self.sprites.largura / 2.0
            direcao = 1 if alvo[0] >= centro else -1
            self.comportamento.definir_direcao(Direcao.DIREITA if direcao > 0 else Direcao.ESQUERDA)

        duracao = 1.15 if espontaneo else 1.55
        self._efeito_poder = EfeitoPoder(
            poder,
            origem=self._origem_poder(),
            direcao=direcao,
            altura_pet=float(self.sprites.altura),
            alvo=alvo,
            duracao=duracao,
            rng=self.pai._rng,
        )
        if self._janela_poder is None:
            self._janela_poder = JanelaPoder()
        if alvo is None:
            self._poder_anim_restante = 0.85
        self.janela.mostrar_reacao(poder.texto_balao, 1700)
        self.tocar_som()
        self._efeito_poder.atualizar(0.016, self._origem_poder())
        self._janela_poder.mostrar(self._efeito_poder)
        return True

    def _tick_poder(self, dt: float) -> None:
        if self._efeito_poder is None:
            return
        vivo = self._efeito_poder.atualizar(dt, self._origem_poder())
        if self._janela_poder is not None:
            self._janela_poder.mostrar(self._efeito_poder if vivo else None)
        if not vivo:
            self._efeito_poder = None

    def _atualizar_poder_espontaneo(self, dt: float) -> None:
        if self.definicao.poder is None or self.pai.focando or self._carinho_ativo:
            return
        if self.comportamento.estado in (Estado.DORMINDO, Estado.ARRASTADO, Estado.CAINDO):
            return
        if not getattr(self.movimento, "no_chao", True):
            return
        self._prox_poder_auto -= dt
        if self._prox_poder_auto <= 0.0:
            self._prox_poder_auto = self.pai._rng.uniform(28.0, 62.0)
            self.usar_poder(espontaneo=True)

    def _encerrar_poder(self) -> None:
        if self._efeito_poder is not None:
            self._efeito_poder.cancelar()
            self._efeito_poder = None
        self._poder_anim_restante = 0.0
        if self._janela_poder is not None:
            self._janela_poder.esconder()


# ---------------------------------------------------------------------------
# Aplicação: bandeja, timers e os pets na tela (um ou vários)
# ---------------------------------------------------------------------------


class Aplicacao(QObject):
    """Liga a bandeja, os timers e os pets. O menu age sobre o pet ``selecionado``:
    o último em que se clicou com o botão direito (ou o primeiro, pela bandeja)."""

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

        self._fator_velocidade = self._ler_velocidade_salva()
        self._atravessavel = self._ler_bool_salvo("atravessavel", False)
        self._pausado = False
        self._visivel_usuario = True
        self._em_tela_cheia = False
        self._encerrando = False

        self.bandeja: Bandeja | None = None
        self.assistente: Assistente | None = None
        self.vivos: list[PetVivo] = []
        self._convivios: list[tuple[Convivio, PetVivo, PetVivo]] = []
        self._rng = random.Random()
        self._agenda = Agenda(self._rng)

        salvos = self._ler_pets_salvos()
        for indice, (pet_id, monitor) in enumerate(salvos):
            fracao = None if len(salvos) == 1 else (indice + 1) / (len(salvos) + 1)
            self.vivos.append(PetVivo(self, self.pets[pet_id], monitor=monitor, fracao=fracao))
        self.selecionado: PetVivo = self.vivos[0]

        # Bandeja
        ordem_especies = {"Gato": 0, "Cachorro": 1, "Pokémon": 2}
        definicoes_menu = sorted(
            definicoes,
            key=lambda d: (
                ordem_especies.get(d.especie, 9),
                d.especie,
                d.id not in ("gato", "capitu"),  # pets "da casa" primeiro
                d.ordem,  # ordem do gerador: raças agrupadas, cores na sequência
                d.numero,
                d.id,
            ),
        )
        self._janela_pokedex = None
        lista_pets = [(d.id, d.nome, d.especie, d.raca, d.cor) for d in definicoes_menu]
        self.bandeja = Bandeja(
            _criar_icone_pet(self.selecionado.sprites),
            lista_pets,
            self.selecionado.id,
            velocidade_inicial=self._fator_velocidade,
            atravessavel_inicial=self._atravessavel,
            escala_dpi=self.selecionado.vigia.estado.monitor.escala,
            dev_mode=self._dev_mode,
            depuracao_inicial=self._depuracao_visivel,
            parent=self,
        )
        self.bandeja.alternar_visibilidade.connect(self.alternar_visibilidade)
        self.bandeja.pausar_alternado.connect(self.pausar)
        self.bandeja.velocidade_alterada.connect(self.definir_velocidade)
        self.bandeja.atravessavel_alternado.connect(self.definir_atravessavel)
        self.bandeja.pet_escolhido.connect(self.trocar_pet)
        self.bandeja.pet_adicionado.connect(self.adicionar_pet)
        self.bandeja.remover_pet.connect(self.remover_pet_selecionado)
        self.bandeja.brincar_juntos.connect(self.brincar_juntos)
        self.bandeja.brincadeira_escolhida.connect(self.iniciar_brincadeira)
        self.bandeja.parar_brincadeira.connect(self.parar_brincadeira)
        self.bandeja.usar_poder.connect(self.usar_poder)
        self.bandeja.pokedex_pedida.connect(self.abrir_pokedex)
        self.bandeja.definir_fonte_monitores(lambda: self.selecionado._opcoes_monitores())
        self.bandeja.monitor_escolhido.connect(self.mover_para_monitor)
        if self._dev_mode:
            self.bandeja.depuracao_alternada.connect(self.definir_depuracao_visivel)
            self.bandeja.reiniciar_posicao.connect(self.reiniciar_posicao)
        self._verificador = VerificadorAtualizacao(self)
        self._verificador.terminou.connect(self._ao_verificar_atualizacao)
        self.bandeja.verificar_atualizacao.connect(self.verificar_atualizacao)
        self.bandeja.sair.connect(self.encerrar)
        self._sincronizar_menu(completo=True)
        self.bandeja.mostrar()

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

        # Foco, lembretes e guardião (com relógio próprio)
        self.assistente = Assistente(self)
        self.bandeja.foco_iniciado.connect(lambda f, p: self.assistente.iniciar_foco(f or None, p or None))
        self.bandeja.foco_pausa_alternada.connect(self.assistente.alternar_pausa_foco)
        self.bandeja.foco_pulado.connect(self.assistente.pular_etapa)
        self.bandeja.foco_encerrado.connect(self.assistente.encerrar_foco)
        self.bandeja.config_pedida.connect(self.assistente.abrir_config)

        self._checar_ambiente()
        self._atualizar_execucao_loop()

    @property
    def focando(self) -> bool:
        return self.assistente is not None and self.assistente.focando

    @property
    def dev_mode(self) -> bool:
        """Indica se a aplicação está rodando com os recursos de desenvolvimento."""
        return self._dev_mode

    # -- Ações do menu sobre o pet selecionado --------------------------------

    def trocar_pet(self, pet_id: str) -> None:
        self.selecionado.trocar_pet(pet_id)

    def iniciar_brincadeira(self, brincadeira_id: str) -> None:
        self.selecionado.iniciar_brincadeira(brincadeira_id)

    def parar_brincadeira(self) -> None:
        self.selecionado.parar_brincadeira()

    def usar_poder(self) -> None:
        self.selecionado.usar_poder()

    def abrir_pokedex(self) -> None:
        """Abre a janela Pokédex pesquisável com os Pokémon instalados."""
        pokemons = [d for d in self.pets.values() if d.especie == "Pokémon"]
        if not pokemons:
            return
        from pet_desktop.janela_pokedex import JanelaPokedex

        if self._janela_pokedex is None:
            self._janela_pokedex = JanelaPokedex(
                pokemons,
                tocar_som=self._tocar_som_definicao,
                escala=self.selecionado.vigia.estado.monitor.escala,
                pode_adicionar=len(self.vivos) < MAXIMO_PETS,
            )
            self._janela_pokedex.pet_escolhido.connect(self.trocar_pet)
            self._janela_pokedex.pet_adicionado.connect(self.adicionar_pet)
            self._janela_pokedex.finished.connect(self._ao_fechar_pokedex)
        else:
            self._janela_pokedex.definir_pode_adicionar(len(self.vivos) < MAXIMO_PETS)
        self._janela_pokedex.show()
        self._janela_pokedex.raise_()
        self._janela_pokedex.activateWindow()

    def _ao_fechar_pokedex(self) -> None:
        if self._janela_pokedex is not None:
            self._janela_pokedex.deleteLater()
            self._janela_pokedex = None

    def _tocar_som_definicao(self, defn: DefinicaoPet) -> None:
        if self.assistente is not None:
            self.assistente.sons.tocar(som_da_voz(defn.voz, defn.som))

    def mover_para_monitor(self, chave: str) -> None:
        self.selecionado.mover_para_monitor(chave)

    def reiniciar_posicao(self) -> None:
        self.selecionado.reiniciar_posicao()

    # -- Atualização ------------------------------------------------------------

    def verificar_atualizacao(self) -> None:
        """Consulta o último release no GitHub (sem travar o pet)."""
        if self._verificador.verificar() and self.bandeja is not None:
            self.bandeja.definir_verificando(True)

    def _ao_verificar_atualizacao(self, resultado: Resultado) -> None:
        if self.bandeja is not None:
            self.bandeja.definir_verificando(False)
        if self._encerrando:
            return
        caixa = QMessageBox()
        caixa.setWindowTitle("pet-desktop")
        caixa.setWindowIcon(_criar_icone_pet(self.selecionado.sprites))
        fonte = QFont(FONTE_INTERFACE)
        fonte.setPixelSize(round(13 * max(1.0, self.selecionado.vigia.estado.monitor.escala)))
        caixa.setFont(fonte)
        caixa.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        if resultado.status == "nova":
            caixa.setIcon(QMessageBox.Icon.Information)
            caixa.setText(f"Tem versão nova: v{resultado.versao_remota} 🎉")
            caixa.setInformativeText(
                f"Você está na v{resultado.versao_atual}.\nQuer abrir a página de download?"
            )
            caixa.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            caixa.button(QMessageBox.StandardButton.Yes).setText("Baixar")
            caixa.button(QMessageBox.StandardButton.No).setText("Agora não")
            if caixa.exec() == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl(resultado.url))
        elif resultado.status == "atual":
            caixa.setIcon(QMessageBox.Icon.Information)
            caixa.setText(f"Você já está na versão mais recente (v{resultado.versao_atual}). ♥")
            caixa.exec()
        else:
            caixa.setIcon(QMessageBox.Icon.Warning)
            caixa.setText("Não foi possível verificar atualizações agora.")
            caixa.setInformativeText(f"Confira sua internet e tente de novo.\n({resultado.mensagem})")
            caixa.exec()

    # -- Vários pets ------------------------------------------------------------

    def adicionar_pet(self, pet_id: str) -> PetVivo | None:
        """Põe mais um pet na tela, ao lado do selecionado."""
        definicao = self.pets.get(pet_id)
        if definicao is None or len(self.vivos) >= MAXIMO_PETS:
            return None
        ref = self.selecionado
        chao = ref.vigia.estado.chao
        x = ref.movimento.x + ref.sprites.largura * 1.3
        if x + ref.sprites.largura * 2 > chao.direita:  # sem espaço à direita: vai para a esquerda
            x = ref.movimento.x - ref.sprites.largura * 1.6
        novo = PetVivo(self, definicao, monitor=ref.monitor_nome, x=x)
        self.vivos.append(novo)
        novo.janela.mostrar_reacao(f"{definicao.voz}! ♥", 1500)
        if definicao.som:
            novo.tocar_som()
        self._agenda.adiar(self._rng.uniform(4.0, 8.0))  # logo vão se conhecer
        self._salvar_pets()
        self._sincronizar_menu()
        if self._janela_pokedex is not None:
            self._janela_pokedex.definir_pode_adicionar(len(self.vivos) < MAXIMO_PETS)
        return novo

    def remover_pet_selecionado(self) -> None:
        self.remover_pet(self.selecionado)

    def remover_pet(self, pet: PetVivo) -> None:
        """Tira um pet da tela (sempre fica pelo menos um)."""
        if pet not in self.vivos or len(self.vivos) <= 1:
            return
        self.cancelar_convivio_de(pet, incluindo_soneca=True)
        pet.limpar_recursos()
        self.vivos.remove(pet)
        pet.deleteLater()
        if self.selecionado is pet:
            self.selecionado = self.vivos[0]
        self._salvar_pets()
        self._sincronizar_menu(completo=True)
        if self._janela_pokedex is not None:
            self._janela_pokedex.definir_pode_adicionar(len(self.vivos) < MAXIMO_PETS)

    def brincar_juntos(self) -> None:
        """Pelo menu: o pet selecionado chama o pet mais perto (na mesma tela) para brincar."""
        pet = self.selecionado
        if self._pausado or not self._visivel_usuario or self._em_tela_cheia:
            return
        outros = [p for p in self.vivos if p is not pet and p.monitor_chave == pet.monitor_chave]
        if not outros:
            pet.janela.mostrar_reacao(f"{pet.definicao.voz}?", 1400)
            if self.bandeja is not None and len(self.vivos) == 1:
                self.bandeja.notificar("Brincar juntos", "Adicione outro pet pelo menu \"Adicionar pet\".")
            return
        meu_x = pet.participante().x_centro
        outro = min(outros, key=lambda p: abs(p.participante().x_centro - meu_x))
        for p in (pet, outro):
            self.cancelar_convivio_de(p)
        if not (pet.preparar_para_conviver() and outro.preparar_para_conviver()):
            return
        pa, pb = pet.participante(), outro.participante()
        tipo = TipoConvivio.BATALHA if (pa.tem_poder and pb.tem_poder) else escolher_tipo(pa, pb, self._rng)
        self._iniciar_convivio(tipo, pet, outro)

    def abrir_menu_do_pet(self, pet: PetVivo, x: int, y: int) -> None:
        """Clique direito num pet: o menu passa a valer para ele."""
        if pet is not self.selecionado:
            self.selecionado = pet
            self._sincronizar_menu(completo=True)
        if self.bandeja is not None:
            self.bandeja.abrir_menu_em(x, y)

    def cancelar_convivio_de(self, pet: PetVivo, *, incluindo_soneca: bool = False) -> None:
        for conv, a, b in list(self._convivios):
            if pet is a or (pet is b and (not conv.soneca or incluindo_soneca)):
                conv.cancelar()
                self._finalizar_convivio(conv, a, b, natural=False)

    # -- Convívio automático ---------------------------------------------------

    def _iniciar_convivio(self, tipo, a: PetVivo, b: PetVivo) -> None:
        chao = a.vigia.estado.chao
        conv = Convivio(
            tipo,
            a.participante(),
            b.participante(),
            chao_esquerda=chao.esquerda,
            chao_direita=chao.direita,
            rng=self._rng,
        )
        a.entrar_no_convivio(conv)
        if not conv.soneca:
            b.entrar_no_convivio(conv)
        self._convivios.append((conv, a, b))
        logger.info("convívio %s: %s e %s", tipo.value, a.id, b.id)

    def _finalizar_convivio(self, conv: Convivio, a: PetVivo, b: PetVivo, *, natural: bool) -> None:
        if (conv, a, b) in self._convivios:
            self._convivios.remove((conv, a, b))
        a.sair_do_convivio(natural=natural, deitar=conv.deitar_a)
        if not conv.soneca:
            b.sair_do_convivio(natural=natural)

    def _ocupado_em_convivio(self, pet: PetVivo) -> bool:
        return any(pet is a or (pet is b and not c.soneca) for c, a, b in self._convivios)

    def _tick_convivios(self, dt: float) -> None:
        for conv, a, b in list(self._convivios):
            if not conv.terminou:
                oa, ob = conv.atualizar(dt, a.participante(), b.participante())
                a.receber_ordem(oa)
                if ob is not None:
                    b.receber_ordem(ob)
            if conv.terminou:
                self._finalizar_convivio(conv, a, b, natural=True)

        if len(self.vivos) < 2 or self.focando:  # no foco, ninguém bagunça sozinho
            return
        livres = [
            (i, p.participante())
            for i, p in enumerate(self.vivos)
            if p.livre_para_conviver() and not self._ocupado_em_convivio(p)
        ]
        escolha = self._agenda.atualizar(dt, livres)
        if escolha is not None:
            tipo, ia, ib = escolha
            self._iniciar_convivio(tipo, self.vivos[ia], self.vivos[ib])

    # -- Controles globais (todos os pets) -------------------------------------

    def pausar(self, pausado: bool) -> None:
        """Pausa ou retoma todos os pets."""
        novo = bool(pausado)
        if novo == self._pausado:
            return
        self._pausado = novo
        if novo:
            for pet in self.vivos:
                pet._cancelar_arrasto_se_ativo()
        if self.bandeja is not None:
            self.bandeja.definir_pausado(novo)
        self._atualizar_execucao_loop()

    def definir_velocidade(self, fator: float) -> None:
        """Ajusta o multiplicador de velocidade da caminhada/corrida."""
        valor = max(0.25, min(float(fator), 4.0))
        self._fator_velocidade = valor
        if self.bandeja is not None:
            self.bandeja.definir_velocidade(valor)
        self.settings.setValue("velocidade", valor)

    def alternar_visibilidade(self) -> None:
        """Mostra ou oculta os pets a pedido do usuário."""
        self._visivel_usuario = not self._visivel_usuario
        for pet in self.vivos:
            if self._visivel_usuario:
                if not self._em_tela_cheia:
                    pet.mostrar()
            else:
                pet.ocultar()
        if self.bandeja is not None:
            self.bandeja.definir_visivel(self._visivel_usuario)
        self._atualizar_execucao_loop()

    def definir_atravessavel(self, atravessavel: bool) -> None:
        """Alterna o modo atravessável (ignorar cliques) de todos os pets."""
        novo = bool(atravessavel)
        self._atravessavel = novo
        for pet in self.vivos:
            if novo:
                pet._cancelar_arrasto_se_ativo()
            pet.janela.definir_atravessavel(novo)
        if self.bandeja is not None:
            self.bandeja.definir_atravessavel(novo)
        self.settings.setValue("atravessavel", novo)

    def definir_depuracao_visivel(self, visivel: bool) -> None:
        """Mostra ou oculta a camada de depuração (exclusivo do modo dev)."""
        if not self._dev_mode:
            return
        novo = bool(visivel)
        self._depuracao_visivel = novo
        for pet in self.vivos:
            pet.janela.definir_depuracao_visivel(novo)
            if novo:
                pet._sincronizar_depuracao()
        if self.bandeja is not None:
            self.bandeja.definir_depuracao_visivel(novo)

    def alternar_depuracao(self) -> None:
        """Alterna a visibilidade da camada de depuração no modo dev."""
        self.definir_depuracao_visivel(not self._depuracao_visivel)

    def limpar_recursos(self) -> None:
        """Para timers e oculta janelas/bandeja sem chamar app.quit()."""
        if self._encerrando:
            return
        self._encerrando = True
        self._timer_loop.stop()
        self._timer_ambiente.stop()
        if self.assistente is not None:
            self.assistente.limpar_recursos()
        for conv, a, b in list(self._convivios):
            conv.cancelar()
            self._finalizar_convivio(conv, a, b, natural=False)
        for pet in self.vivos:
            pet.limpar_recursos()
        if self._janela_pokedex is not None:
            self._janela_pokedex.close()
        if self.bandeja is not None:
            self.bandeja.ocultar()

    def encerrar(self) -> None:
        """Encerra a aplicação de forma limpa."""
        self.limpar_recursos()
        self.app.quit()

    # -- Loop principal e ambiente -----------------------------------------------

    def _tick(self) -> None:
        agora = time.perf_counter()
        dt = min(agora - self._ultimo_tick, _DT_MAXIMO)
        self._ultimo_tick = agora
        self._tick_convivios(dt)
        for pet in list(self.vivos):
            pet.tick(dt)
        if self.assistente is not None:
            self.assistente.acompanhar()

    def _checar_ambiente(self) -> None:
        em_tela_cheia = tela_cheia_ativa() and not (
            self.assistente is not None and self.assistente.precisa_aparecer
        )
        if em_tela_cheia != self._em_tela_cheia:
            self._em_tela_cheia = em_tela_cheia
            for pet in self.vivos:
                if em_tela_cheia:
                    pet.ocultar()
                elif self._visivel_usuario:
                    pet.mostrar()
            self._atualizar_execucao_loop()

        if self._em_tela_cheia:
            return

        agora = time.perf_counter()
        reafirmar = agora >= self._proximo_topo
        if reafirmar:
            self._proximo_topo = agora + _INTERVALO_REAFIRMAR_TOPO_S
        for pet in list(self.vivos):
            pet.checar_ambiente(reafirmar and self._visivel_usuario)

    def _atualizar_execucao_loop(self) -> None:
        deve_rodar = self._visivel_usuario and not self._pausado and not self._em_tela_cheia
        if not deve_rodar:
            for conv, a, b in list(self._convivios):
                conv.cancelar()
                self._finalizar_convivio(conv, a, b, natural=False)
            for pet in self.vivos:
                pet._encerrar_brincadeira()
        if deve_rodar:
            if not self._timer_loop.isActive():
                self._ultimo_tick = time.perf_counter()
                self._timer_loop.start()
        elif self._timer_loop.isActive():
            self._timer_loop.stop()

    # -- Menu e configurações --------------------------------------------------

    def _ao_pet_mudar(self, pet: PetVivo) -> None:
        """Um pet trocou de raça/cor ou de tela: grava e atualiza o menu."""
        self._salvar_pets()
        self._sincronizar_menu(pet, completo=True)

    def _ao_mudar_escala(self, pet: PetVivo, escala: float) -> None:
        if self.bandeja is not None and pet is self.selecionado:
            self.bandeja.atualizar_escala(escala)

    def _sincronizar_menu(self, pet: PetVivo | None = None, *, completo: bool = False) -> None:
        """Deixa o menu com a cara do pet selecionado (ícone, brincadeiras, marcação)."""
        if self.bandeja is None or self._encerrando:
            return
        sel = self.selecionado
        if pet is not None and pet is not sel:
            return
        if completo:
            self.bandeja.definir_pet_atual(sel.id)
            self.bandeja.atualizar_icone(_criar_icone_pet(sel.sprites))
            itens = [(t.value, rotulo) for t, rotulo in brincadeiras_da_especie(sel.definicao.especie)]
            self.bandeja.definir_brincadeiras(itens)
            self.bandeja.atualizar_escala(sel.vigia.estado.monitor.escala)
        self.bandeja.definir_brincando(sel._brincadeira is not None)
        self.bandeja.definir_poder(
            f"{sel.definicao.poder.emoji} {sel.definicao.poder.nome}" if sel.definicao.poder else None
        )
        total_poke = sum(1 for d in self.pets.values() if d.especie == "Pokémon")
        self.bandeja.definir_tem_pokedex(total_poke)
        self.bandeja.definir_pets_na_tela(
            len(self.vivos), MAXIMO_PETS, sel.definicao.nome if len(self.vivos) > 1 else None
        )

    def _salvar_pets(self) -> None:
        if not self.vivos:
            return
        dados = [{"id": p.id, "monitor": p.monitor_nome} for p in self.vivos]
        self.settings.setValue("pets", json.dumps(dados, ensure_ascii=False))
        self.settings.setValue("pet_atual", self.vivos[0].id)  # compatível com a v1.0.0
        self.settings.setValue("monitor", self.vivos[0].monitor_nome)

    def _ler_pets_salvos(self) -> list[tuple[str, str]]:
        """Pets da última vez: [(id, monitor)]. Sem lista salva, usa o pet único da v1.0.0."""
        lista: list[tuple[str, str]] = []
        bruto = self.settings.value("pets", "")
        try:
            for item in json.loads(str(bruto)) if bruto else []:
                pet_id = str(item.get("id", ""))
                if pet_id in self.pets:
                    lista.append((pet_id, str(item.get("monitor") or "")))
        except (ValueError, TypeError, AttributeError):
            logger.warning("lista de pets salva inválida; usando o pet padrão")
            lista = []
        if lista:
            return lista[:MAXIMO_PETS]

        pet_salvo = str(self.settings.value("pet_atual", "gato"))
        if pet_salvo not in self.pets:
            pet_salvo = "gato" if "gato" in self.pets else next(iter(self.pets))
        return [(pet_salvo, str(self.settings.value("monitor", "") or ""))]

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
        # macOS: sem ícone no Dock nem no Cmd+Tab; o controle fica na barra de menus.
        macos.ocultar_icone_do_dock()

        aplicacao = Aplicacao(app)
        app.aboutToQuit.connect(aplicacao.limpar_recursos)
        return int(app.exec())
    finally:
        trava.liberar()


if __name__ == "__main__":
    raise SystemExit(main())
