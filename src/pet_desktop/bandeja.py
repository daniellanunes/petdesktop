"""Ícone e menu da bandeja do sistema + inicialização automática (Windows e macOS).

No macOS o "ícone da bandeja" é um item da barra de menus, e a inicialização
automática é um LaunchAgent (ver ``macos.py``).

O pet não possui ícone na barra de tarefas; a bandeja é o ponto principal de
controle do usuário (ver docs/ARQUITETURA.md §4.6).
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from pet_desktop import macos
from pet_desktop.plataforma import FONTE_INTERFACE, NOME_SISTEMA

__all__ = [
    "CHAVE_RUN",
    "NOME_VALOR_RUN",
    "VELOCIDADES",
    "Bandeja",
    "comando_inicializacao",
    "criar_icone_padrao",
    "definir_inicializacao_windows",
    "inicializacao_ativa",
]

logger = logging.getLogger(__name__)

CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOME_VALOR_RUN = "PetDesktop"

VELOCIDADES: tuple[tuple[str, float], ...] = (
    ("Lenta (0,5×)", 0.5),
    ("Normal (1×)", 1.0),
    ("Rápida (1,5×)", 1.5),
    ("Turbo (2×)", 2.0),
)


def _em_modo_dev() -> bool:
    """Consulta ``dev.dev_mode`` sem forçar o import de ``pet_desktop.dev`` fora de dev."""
    mod = sys.modules.get("pet_desktop.dev")
    if mod is not None:
        return bool(getattr(mod, "dev_mode", False))
    return os.environ.get("PET_DESKTOP_DEV") == "1"


# ---------------------------------------------------------------------------
# Inicialização com o Windows (HKCU\...\Run via winreg)
# ---------------------------------------------------------------------------


def comando_inicializacao() -> str:
    """Monta a linha de comando gravada em HKCU\\...\\Run."""
    executavel = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        return f'"{executavel}"'

    # Em execução via Python, prefere pythonw.exe para não abrir janela de console.
    if executavel.name.lower() == "python.exe":
        pythonw = executavel.with_name("pythonw.exe")
        if pythonw.is_file():
            executavel = pythonw
    return f'"{executavel}" -m pet_desktop.main'


def inicializacao_ativa(nome_valor: str = NOME_VALOR_RUN) -> bool:
    """Retorna True se o app estiver registrado em HKCU\\...\\Run (ou no LaunchAgent, no Mac)."""
    if macos.NO_MAC:
        return macos.inicializacao_ativa()
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0, winreg.KEY_READ) as chave:
            valor, _ = winreg.QueryValueEx(chave, nome_valor)
            return bool(str(valor).strip())
    except FileNotFoundError:
        return False
    except OSError:
        logger.warning("não foi possível consultar a inicialização do Windows", exc_info=True)
        return False


def definir_inicializacao_windows(
    ativar: bool,
    *,
    comando: str | None = None,
    nome_valor: str = NOME_VALOR_RUN,
) -> bool:
    """Grava ou remove a entrada do pet em HKCU\\...\\Run (LaunchAgent no Mac). Nunca levanta exceção."""
    if macos.NO_MAC:
        return macos.definir_inicializacao(ativar)
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            CHAVE_RUN,
            0,
            winreg.KEY_SET_VALUE,
        ) as chave:
            if ativar:
                cmd = comando if comando is not None else comando_inicializacao()
                winreg.SetValueEx(chave, nome_valor, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(chave, nome_valor)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        logger.warning("falha ao atualizar a chave HKCU\\%s", CHAVE_RUN, exc_info=True)
        return False


# ---------------------------------------------------------------------------
# Ícone de fallback (pixel art simples de gatinho)
# ---------------------------------------------------------------------------


def criar_icone_padrao() -> QIcon:
    """Desenha um ícone simples de gatinho (32×32) para fallback da bandeja."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

    laranja = QColor("#E88B3C")
    creme = QColor("#FFF3DF")
    contorno = QColor("#3A2A22")
    rosa = QColor("#E87A90")

    # Orelhas
    painter.fillRect(5, 4, 6, 8, contorno)
    painter.fillRect(6, 5, 4, 6, laranja)
    painter.fillRect(7, 7, 2, 3, rosa)

    painter.fillRect(21, 4, 6, 8, contorno)
    painter.fillRect(22, 5, 4, 6, laranja)
    painter.fillRect(23, 7, 2, 3, rosa)

    # Cabeça
    painter.fillRect(4, 10, 24, 17, contorno)
    painter.fillRect(5, 11, 22, 15, laranja)
    painter.fillRect(8, 19, 16, 6, creme)

    # Olhos e focinho
    painter.fillRect(9, 14, 3, 4, contorno)
    painter.fillRect(20, 14, 3, 4, contorno)
    painter.fillRect(10, 14, 1, 1, QColor("#FFFFFF"))
    painter.fillRect(21, 14, 1, 1, QColor("#FFFFFF"))
    painter.fillRect(15, 19, 2, 2, rosa)

    painter.end()
    return QIcon(pixmap)


# ---------------------------------------------------------------------------
# Bandeja
# ---------------------------------------------------------------------------


class Bandeja(QObject):
    """Controlador do ícone na área de notificação e do menu de contexto."""

    alternar_visibilidade = Signal()
    pausar_alternado = Signal(bool)
    velocidade_alterada = Signal(float)
    atravessavel_alternado = Signal(bool)
    iniciar_com_windows_alternado = Signal(bool)
    pet_escolhido = Signal(str)
    pet_adicionado = Signal(str)  # "Adicionar pet": mais um pet na tela
    remover_pet = Signal()  # tira da tela o pet do menu
    brincar_juntos = Signal()  # o pet do menu chama outro para brincar
    verificar_atualizacao = Signal()
    foco_iniciado = Signal(int, int)  # (foco, pausa) em minutos; (0, 0) = os da configuração
    foco_pausa_alternada = Signal()
    foco_pulado = Signal()
    foco_encerrado = Signal()
    config_pedida = Signal()  # janela de foco, lembretes, distrações e sons
    brincadeira_escolhida = Signal(str)
    parar_brincadeira = Signal()
    usar_poder = Signal()
    pokedex_pedida = Signal()
    monitor_escolhido = Signal(str)
    depuracao_alternada = Signal(bool)
    reiniciar_posicao = Signal()
    sair = Signal()

    def __init__(
        self,
        icone: QIcon | None = None,
        pets: Sequence[tuple[str, ...]] = (),
        pet_atual: str = "",
        *,
        velocidade_inicial: float = 1.0,
        atravessavel_inicial: bool = False,
        escala_dpi: float = 1.0,
        dev_mode: bool | None = None,
        depuracao_inicial: bool = True,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._pausado = False
        self._visivel = True
        self._atravessavel = bool(atravessavel_inicial)
        self._dev_mode = _em_modo_dev() if dev_mode is None else bool(dev_mode)
        self._depuracao_visivel = bool(depuracao_inicial) if self._dev_mode else False
        self._acoes_velocidade: dict[float, QAction] = {}
        self._acoes_pets: dict[str, QAction] = {}
        self._acoes_adicionar: dict[str, QAction] = {}
        self._quantidade_pets = 1
        self._menu_adicionar: QMenu | None = None
        self._acao_depuracao: QAction | None = None
        self._acao_reiniciar_posicao: QAction | None = None
        # Fonte das telas: devolve [(chave, rótulo, é_a_atual), ...]; consultada a cada abertura do menu.
        self._fonte_monitores: Callable[[], Sequence[tuple[str, str, bool]]] | None = None

        icone_efetivo = icone if (icone is not None and not icone.isNull()) else criar_icone_padrao()
        self._tray = QSystemTrayIcon(icone_efetivo, self)
        self._tray.activated.connect(self._ao_ativar_tray)

        self._menu = QMenu()
        self._construir_menu(pets, pet_atual, velocidade_inicial)
        self.atualizar_escala(escala_dpi)
        self._atualizar_tooltip()
        self._tray.setContextMenu(self._menu)

    # -- Propriedades e API pública ------------------------------------------

    @property
    def dev_mode(self) -> bool:
        """Indica se o menu inclui os itens exclusivos de desenvolvimento."""
        return self._dev_mode

    @property
    def depuracao_visivel(self) -> bool:
        """Estado atual marcado no item de depuração (sempre False fora de dev)."""
        return self._dev_mode and self._depuracao_visivel

    def mostrar(self) -> None:
        """Exibe o ícone na bandeja do sistema."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            logger.warning("bandeja do sistema indisponível")
            return
        self._tray.show()

    def ocultar(self) -> None:
        """Remove o ícone da bandeja."""
        self._tray.hide()

    def notificar(self, titulo: str, mensagem: str) -> None:
        """Exibe uma notificação discreta na bandeja, se suportado."""
        if QSystemTrayIcon.isSystemTrayAvailable() and self._tray.isVisible():
            self._tray.showMessage(titulo, mensagem, QSystemTrayIcon.MessageIcon.Information, 3000)

    def atualizar_icone(self, icone: QIcon) -> None:
        """Atualiza o ícone exibido na bandeja."""
        if not icone.isNull():
            self._tray.setIcon(icone)

    def atualizar_escala(self, escala_dpi: float) -> None:
        """Ajusta a fonte do menu para compensar QT_ENABLE_HIGHDPI_SCALING=0."""
        fator = max(1.0, float(escala_dpi))
        fonte = QFont(FONTE_INTERFACE)
        fonte.setPixelSize(round(13 * fator))
        # Inclui submenus aninhados (ex.: Trocar pet ▸ Gato). Nada de QAction.menu(): no
        # PySide6 6.8 ele apaga o submenu quando a referência da ação some.
        for menu in (self._menu, *self._menu.findChildren(QMenu)):
            menu.setFont(fonte)

    def abrir_menu_em(self, x: int, y: int) -> None:
        """Abre o menu de contexto na posição global (x, y), ex.: clique direito no pet."""
        self._menu.popup(QPoint(int(x), int(y)))

    def definir_visivel(self, visivel: bool) -> None:
        """Sincroniza o texto de Mostrar/Ocultar sem emitir sinais."""
        self._visivel = bool(visivel)
        self._atualizar_texto_visibilidade()
        self._atualizar_tooltip()

    def _atualizar_texto_visibilidade(self) -> None:
        plural = "s" if self._quantidade_pets > 1 else ""
        self._acao_visibilidade.setText(("Ocultar pet" if self._visivel else "Mostrar pet") + plural)

    def definir_pausado(self, pausado: bool) -> None:
        """Sincroniza o texto de Pausar/Retomar sem emitir sinais."""
        self._pausado = bool(pausado)
        self._acao_pausar.setText("Retomar" if self._pausado else "Pausar")
        self._atualizar_tooltip()

    def definir_velocidade(self, fator: float) -> None:
        """Seleciona a opção de velocidade correspondente sem reemitir sinal."""
        mais_proxima = min(self._acoes_velocidade, key=lambda v: abs(v - fator), default=None)
        if mais_proxima is not None:
            acao = self._acoes_velocidade[mais_proxima]
            acao.blockSignals(True)
            acao.setChecked(True)
            acao.blockSignals(False)

    def definir_atravessavel(self, atravessavel: bool) -> None:
        """Sincroniza o estado do modo atravessável sem reemitir sinal."""
        self._atravessavel = bool(atravessavel)
        self._acao_atravessavel.blockSignals(True)
        self._acao_atravessavel.setChecked(self._atravessavel)
        self._acao_atravessavel.blockSignals(False)

    def definir_brincadeiras(self, itens: Sequence[tuple[str, str]]) -> None:
        """Refaz o submenu Brincar com (id, rótulo) das brincadeiras do pet atual."""
        menu = self._menu_brincar
        menu.clear()
        for brincadeira_id, rotulo in itens:
            acao = menu.addAction(rotulo)
            acao.triggered.connect(
                lambda _checked=False, bid=brincadeira_id: self.brincadeira_escolhida.emit(bid)
            )
        if itens:
            menu.addSeparator()
        self._acao_parar_brincadeira = menu.addAction("Parar de brincar")
        self._acao_parar_brincadeira.setEnabled(False)
        self._acao_parar_brincadeira.triggered.connect(self.parar_brincadeira.emit)
        menu.setEnabled(bool(itens))

    def definir_brincando(self, brincando: bool) -> None:
        """Habilita o item "Parar de brincar" enquanto houver uma brincadeira."""
        if self._acao_parar_brincadeira is not None:
            self._acao_parar_brincadeira.setEnabled(bool(brincando))

    def definir_poder(self, rotulo: str | None) -> None:
        """Mostra ou esconde o botão "Usar poder" conforme o pet selecionado."""
        if rotulo:
            self._acao_usar_poder.setText(f"Usar poder: {rotulo}")
            self._acao_usar_poder.setVisible(True)
        else:
            self._acao_usar_poder.setVisible(False)

    def definir_tem_pokedex(self, total_pokemons: int) -> None:
        """Exibe o atalho da Pokédex quando houver Pokémon instalados."""
        tem = total_pokemons > 0
        self._acao_pokedex.setVisible(tem)
        if tem:
            self._acao_pokedex.setText(f"Pokédex ({total_pokemons} Pokémon)…")

    def definir_pet_atual(self, pet_id: str) -> None:
        """Marca o pet atual no submenu Trocar pet."""
        acao = self._acoes_pets.get(pet_id)
        if acao is not None:
            acao.blockSignals(True)
            acao.setChecked(True)
            acao.blockSignals(False)

    def definir_fonte_monitores(
        self, fonte: Callable[[], Sequence[tuple[str, str, bool]]] | None
    ) -> None:
        """Define quem lista as telas do submenu "Tela" (recalculado ao abrir o menu)."""
        self._fonte_monitores = fonte

    def definir_depuracao_visivel(self, visivel: bool) -> None:
        """Sincroniza o estado marcado do item de depuração sem reemitir sinal."""
        if not self._dev_mode or self._acao_depuracao is None:
            self._depuracao_visivel = False
            return
        self._depuracao_visivel = bool(visivel)
        self._acao_depuracao.blockSignals(True)
        self._acao_depuracao.setChecked(self._depuracao_visivel)
        self._acao_depuracao.blockSignals(False)

    # -- Construção do menu e handlers ---------------------------------------

    def _construir_menu(
        self,
        pets: Sequence[tuple[str, ...]],
        pet_atual: str,
        velocidade_inicial: float,
    ) -> None:
        # Nome do pet a que o menu se refere (só aparece com mais de um pet na tela)
        self._acao_titulo = self._menu.addAction("")
        self._acao_titulo.setEnabled(False)
        self._acao_titulo.setVisible(False)
        self._separador_titulo = self._menu.addSeparator()
        self._separador_titulo.setVisible(False)

        # Foco e lembretes
        self._menu_foco = self._menu.addMenu("Foco")
        self._acoes_comecar_foco = []
        for rotulo, foco, pausa in (
            ("Começar (meus tempos)", 0, 0),
            ("Começar 25 min / pausa 5", 25, 5),
            ("Começar 50 min / pausa 10", 50, 10),
        ):
            acao = self._menu_foco.addAction(rotulo)
            acao.triggered.connect(lambda _c=False, f=foco, p=pausa: self.foco_iniciado.emit(f, p))
            self._acoes_comecar_foco.append(acao)
        self._acao_pausar_foco = self._menu_foco.addAction("Parar o relógio")
        self._acao_pausar_foco.triggered.connect(self.foco_pausa_alternada.emit)
        self._acao_pular_foco = self._menu_foco.addAction("Ir para a pausa")
        self._acao_pular_foco.triggered.connect(self.foco_pulado.emit)
        self._acao_encerrar_foco = self._menu_foco.addAction("Encerrar foco")
        self._acao_encerrar_foco.triggered.connect(self.foco_encerrado.emit)
        self.definir_foco(False, False, False)
        self._menu.addAction("Configurar foco e lembretes…").triggered.connect(self.config_pedida.emit)
        self._menu.addSeparator()

        # Usar poder (visível só para pets com poder, ex.: Pokémon)
        self._acao_usar_poder = self._menu.addAction("Usar poder")
        self._acao_usar_poder.setVisible(False)
        self._acao_usar_poder.triggered.connect(self.usar_poder.emit)

        # Brincar (itens dependem da espécie do pet; ver definir_brincadeiras)
        self._menu_brincar = self._menu.addMenu("Brincar")
        self._acao_parar_brincadeira: QAction | None = None
        self.definir_brincadeiras(())
        self._menu.addSeparator()

        # Mostrar / Ocultar
        self._acao_visibilidade = self._menu.addAction("Ocultar pet")
        self._acao_visibilidade.triggered.connect(self.alternar_visibilidade.emit)

        # Pausar / Retomar
        self._acao_pausar = self._menu.addAction("Pausar")
        self._acao_pausar.triggered.connect(self._ao_alternar_pausa)

        # Velocidade
        menu_velocidade = self._menu.addMenu("Velocidade")
        grupo_velocidade = QActionGroup(self)
        grupo_velocidade.setExclusive(True)
        for rotulo, fator in VELOCIDADES:
            acao = QAction(rotulo, self, checkable=True)
            acao.triggered.connect(lambda _checked=False, f=fator: self.velocidade_alterada.emit(f))
            grupo_velocidade.addAction(acao)
            menu_velocidade.addAction(acao)
            self._acoes_velocidade[fator] = acao
        self.definir_velocidade(velocidade_inicial)

        # Tela (monitor) onde o pet fica; preenchido na hora de abrir o menu,
        # porque monitores podem ser conectados/desconectados a qualquer momento.
        self._menu_telas = self._menu.addMenu("Tela")
        self._menu_telas.aboutToShow.connect(self._preencher_menu_telas)
        self._preencher_menu_telas()

        # Trocar pet (quando houver pets registrados)
        if pets:
            menu_pets = self._menu.addMenu("Trocar pet")
            grupo_pets = QActionGroup(self)
            grupo_pets.setExclusive(True)
            self._acoes_pets = self._montar_arvore_pets(
                menu_pets, pets, self.pet_escolhido.emit, grupo_pets
            )
            self.definir_pet_atual(pet_atual)

            # Vários pets ao mesmo tempo
            self._menu_adicionar = self._menu.addMenu("Adicionar pet")
            self._acoes_adicionar = self._montar_arvore_pets(
                self._menu_adicionar, pets, self.pet_adicionado.emit, None
            )
        self._acao_pokedex = self._menu.addAction("Pokédex…")
        self._acao_pokedex.setVisible(False)
        self._acao_pokedex.triggered.connect(self.pokedex_pedida.emit)
        self._acao_brincar_juntos = self._menu.addAction("Brincar juntos")
        self._acao_brincar_juntos.triggered.connect(self.brincar_juntos.emit)
        self._acao_remover_pet = self._menu.addAction("Remover este pet")
        self._acao_remover_pet.triggered.connect(self.remover_pet.emit)
        self.definir_pets_na_tela(1, 1, None)

        self._menu.addSeparator()

        # Modo atravessável (ignorar cliques)
        self._acao_atravessavel = QAction("Ignorar cliques", self, checkable=True)
        self._acao_atravessavel.setChecked(self._atravessavel)
        self._acao_atravessavel.toggled.connect(self._ao_alternar_atravessavel)
        self._menu.addAction(self._acao_atravessavel)

        # Iniciar com o sistema (HKCU\...\Run no Windows; LaunchAgent no macOS)
        self._acao_iniciar_windows = QAction(f"Iniciar com o {NOME_SISTEMA}", self, checkable=True)
        ativo = inicializacao_ativa()
        self._acao_iniciar_windows.setChecked(ativo)
        self._acao_iniciar_windows.setEnabled(sys.platform in ("win32", "darwin"))
        self._acao_iniciar_windows.triggered.connect(self._ao_alternar_inicializacao)
        self._menu.addAction(self._acao_iniciar_windows)

        # Verificar atualização (último release no GitHub)
        self._acao_atualizacao = self._menu.addAction("Verificar atualização")
        self._acao_atualizacao.triggered.connect(self.verificar_atualizacao.emit)

        # Itens exclusivos do modo de desenvolvimento
        if self._dev_mode:
            self._menu.addSeparator()

            self._acao_depuracao = QAction("Mostrar/ocultar depuração", self, checkable=True)
            self._acao_depuracao.setChecked(self._depuracao_visivel)
            self._acao_depuracao.toggled.connect(self._ao_alternar_depuracao)
            self._menu.addAction(self._acao_depuracao)

            self._acao_reiniciar_posicao = self._menu.addAction("Reiniciar posição")
            self._acao_reiniciar_posicao.triggered.connect(self.reiniciar_posicao.emit)

        self._menu.addSeparator()

        # Sair
        acao_sair = self._menu.addAction("Sair")
        acao_sair.triggered.connect(self.sair.emit)

    def _montar_arvore_pets(
        self,
        raiz: QMenu,
        pets: Sequence[tuple[str, ...]],
        ao_escolher: Callable[[str], object],
        grupo: QActionGroup | None,
    ) -> dict[str, QAction]:
        """Monta "Cachorro ▸ Salsichinha ▸ Preto e fogo" dentro de ``raiz``.

        Cada item: (id, nome[, espécie[, raça[, cor]]]). Níveis vazios são pulados, e um
        pet único (raça == cor, ex.: Capitu) fica direto na espécie. Com ``grupo`` os
        itens são marcáveis (só um marcado).
        """
        submenus: dict[tuple[str, ...], QMenu] = {}
        acoes: dict[str, QAction] = {}

        def _submenu(caminho: tuple[str, ...]) -> QMenu:
            menu = submenus.get(caminho)
            if menu is None:
                pai = _submenu(caminho[:-1]) if len(caminho) > 1 else raiz
                menu = pai.addMenu(caminho[-1])
                submenus[caminho] = menu
            return menu

        for item in pets:
            pet_id, nome = item[0], item[1]
            especie = item[2] if len(item) > 2 else ""
            raca = item[3] if len(item) > 3 else ""
            cor = item[4] if len(item) > 4 else ""
            if len(item) == 4:  # formato antigo (id, nome, espécie, cor)
                raca, cor = "", item[3]
            if raca and (not cor or cor == raca):
                caminho, rotulo = tuple(n for n in (especie,) if n), raca
            else:
                caminho = tuple(n for n in (especie, raca) if n)
                rotulo = cor or nome
            destino = _submenu(caminho) if caminho else raiz
            acao = QAction(rotulo, self, checkable=grupo is not None)
            acao.triggered.connect(lambda _checked=False, pid=pet_id: ao_escolher(pid))
            if grupo is not None:
                grupo.addAction(acao)
            destino.addAction(acao)
            acoes[pet_id] = acao
        return acoes

    def definir_foco(self, ativo: bool, relogio_parado: bool, na_pausa: bool) -> None:
        """Sem foco, mostra só os "Começar"; em andamento, só os controles."""
        for acao in self._acoes_comecar_foco:
            acao.setVisible(not ativo)
        for acao in (self._acao_pausar_foco, self._acao_pular_foco, self._acao_encerrar_foco):
            acao.setVisible(ativo)
        self._acao_pausar_foco.setText("Continuar o relógio" if relogio_parado else "Parar o relógio")
        self._acao_pular_foco.setText("Voltar ao foco" if na_pausa else "Ir para a pausa")

    def definir_verificando(self, verificando: bool) -> None:
        """Enquanto a consulta ao GitHub não volta, o item fica desabilitado."""
        self._acao_atualizacao.setEnabled(not verificando)
        self._acao_atualizacao.setText("Verificando…" if verificando else "Verificar atualização")

    def definir_pets_na_tela(self, quantidade: int, maximo: int, titulo: str | None) -> None:
        """Atualiza os itens de vários pets e o nome do pet no topo do menu."""
        varios = quantidade > 1
        self._acao_titulo.setText(f"🐾 {titulo}" if titulo else "")
        self._acao_titulo.setVisible(bool(titulo))
        self._separador_titulo.setVisible(bool(titulo))
        self._acao_remover_pet.setVisible(varios)
        self._acao_brincar_juntos.setVisible(varios)
        if self._menu_adicionar is not None:
            self._menu_adicionar.setEnabled(quantidade < maximo)
            self._menu_adicionar.setTitle(
                "Adicionar pet" if quantidade < maximo else f"Adicionar pet (máximo {maximo})"
            )
        self._quantidade_pets = quantidade
        self._atualizar_texto_visibilidade()

    def _preencher_menu_telas(self) -> None:
        menu = self._menu_telas
        menu.clear()
        try:
            telas = list(self._fonte_monitores()) if self._fonte_monitores is not None else []
        except Exception:  # noqa: BLE001 - falha de ambiente não pode quebrar o menu
            logger.debug("falha ao listar as telas", exc_info=True)
            telas = []

        if not telas:
            menu.addAction("Nenhuma tela detectada").setEnabled(False)
            return

        grupo = QActionGroup(menu)
        grupo.setExclusive(True)
        for chave, rotulo, atual in telas:
            acao = QAction(rotulo, menu, checkable=True)
            acao.setChecked(bool(atual))
            acao.triggered.connect(lambda _checked=False, c=chave: self.monitor_escolhido.emit(c))
            grupo.addAction(acao)
            menu.addAction(acao)
        if len(telas) == 1:
            menu.addSeparator()
            menu.addAction("Só há uma tela conectada").setEnabled(False)

    def _ao_ativar_tray(self, motivo: QSystemTrayIcon.ActivationReason) -> None:
        if motivo == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.alternar_visibilidade.emit()

    def _ao_alternar_pausa(self) -> None:
        self.definir_pausado(not self._pausado)
        self.pausar_alternado.emit(self._pausado)

    def _ao_alternar_atravessavel(self, marcado: bool) -> None:
        self._atravessavel = bool(marcado)
        self.atravessavel_alternado.emit(self._atravessavel)

    def _ao_alternar_depuracao(self, marcado: bool) -> None:
        if not self._dev_mode:
            return
        self._depuracao_visivel = bool(marcado)
        self.depuracao_alternada.emit(self._depuracao_visivel)

    def _ao_alternar_inicializacao(self, marcado: bool) -> None:
        ok = definir_inicializacao_windows(bool(marcado))
        estado_real = inicializacao_ativa() if not ok else bool(marcado)
        self._acao_iniciar_windows.blockSignals(True)
        self._acao_iniciar_windows.setChecked(estado_real)
        self._acao_iniciar_windows.blockSignals(False)
        if not ok:
            self.notificar(
                "Pet Desktop",
                f"Não foi possível atualizar a inicialização automática do {NOME_SISTEMA}.",
            )
        self.iniciar_com_windows_alternado.emit(estado_real)

    def _atualizar_tooltip(self) -> None:
        sufixo = " [DEV]" if self._dev_mode else ""
        if not self._visivel:
            self._tray.setToolTip(f"Pet Desktop{sufixo} — Oculto")
        elif self._pausado:
            self._tray.setToolTip(f"Pet Desktop{sufixo} — Pausado")
        else:
            self._tray.setToolTip(f"Pet Desktop{sufixo}")
