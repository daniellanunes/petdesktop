"""Janela Pokédex para buscar, ouvir e escolher entre os 150 Pokémon."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from pet_desktop.plataforma import FONTE_INTERFACE
from pet_desktop.sprites import DefinicaoPet, Sprites

__all__ = ["JanelaPokedex"]


class JanelaPokedex(QDialog):
    """Seletor pesquisável dos Pokémon com prévia do sprite, tipo, poder e som."""

    pet_escolhido = Signal(str)
    pet_adicionado = Signal(str)

    def __init__(
        self,
        pokemons: Sequence[DefinicaoPet],
        *,
        tocar_som: Callable[[DefinicaoPet], None] | None = None,
        escala: float = 1.0,
        pode_adicionar: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pokédex — pet-desktop")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self._pokemons = sorted(pokemons, key=lambda d: (d.numero or 9999, d.nome.lower()))
        self._por_id = {d.id: d for d in self._pokemons}
        self._tocar_som = tocar_som
        self._icones: dict[str, QIcon] = {}

        e = max(1.0, float(escala))
        fonte = QFont(FONTE_INTERFACE)
        fonte.setPixelSize(round(13 * e))
        self.setFont(fonte)
        self.resize(round(520 * e), round(560 * e))

        layout = QVBoxLayout(self)
        layout.setSpacing(round(8 * e))

        topo = QHBoxLayout()
        self._busca = QLineEdit(self)
        self._busca.setPlaceholderText("Buscar por nome, número (#025), tipo ou poder…")
        self._busca.setClearButtonEnabled(True)
        self._busca.textChanged.connect(self._filtrar)
        topo.addWidget(self._busca, 3)

        self._filtro_tipo = QComboBox(self)
        self._filtro_tipo.addItem("Todos os tipos", "")
        tipos = sorted({t for d in self._pokemons for t in d.tipos})
        for tipo in tipos:
            self._filtro_tipo.addItem(tipo, tipo)
        self._filtro_tipo.currentIndexChanged.connect(self._filtrar)
        topo.addWidget(self._filtro_tipo, 1)
        layout.addLayout(topo)

        self._contador = QLabel(self)
        self._contador.setStyleSheet("color: #666;")
        layout.addWidget(self._contador)

        self._lista = QListWidget(self)
        self._lista.setIconSize(QSize(round(40 * e), round(40 * e)))
        self._lista.setUniformItemSizes(True)
        self._lista.itemDoubleClicked.connect(self._ao_trocar)
        self._lista.currentItemChanged.connect(self._atualizar_botoes)
        layout.addWidget(self._lista, 1)

        botoes = QHBoxLayout()
        self._btn_som = QPushButton("🔊 Ouvir som", self)
        self._btn_som.clicked.connect(self._ao_ouvir)
        botoes.addWidget(self._btn_som)

        botoes.addStretch(1)

        self._btn_adicionar = QPushButton("Adicionar na tela", self)
        self._btn_adicionar.setEnabled(pode_adicionar)
        self._btn_adicionar.clicked.connect(self._ao_adicionar)
        botoes.addWidget(self._btn_adicionar)

        self._btn_trocar = QPushButton("Trocar pet", self)
        self._btn_trocar.setDefault(True)
        self._btn_trocar.clicked.connect(self._ao_trocar)
        botoes.addWidget(self._btn_trocar)

        btn_fechar = QPushButton("Fechar", self)
        btn_fechar.clicked.connect(self.close)
        botoes.addWidget(btn_fechar)
        layout.addLayout(botoes)

        self._pode_adicionar = pode_adicionar
        self._filtrar()

    def definir_pode_adicionar(self, pode: bool) -> None:
        self._pode_adicionar = bool(pode)
        self._atualizar_botoes()

    def _icone(self, defn: DefinicaoPet) -> QIcon:
        icone = self._icones.get(defn.id)
        if icone is None:
            try:
                icone = Sprites(defn, 1.0).icone(40)
            except Exception:  # noqa: BLE001
                icone = QIcon()
            self._icones[defn.id] = icone
        return icone

    def _filtrar(self) -> None:
        termo = self._busca.text().strip().lower().lstrip("#")
        tipo = str(self._filtro_tipo.currentData() or "")
        self._lista.clear()
        encontrados = 0
        for d in self._pokemons:
            if tipo and tipo not in d.tipos:
                continue
            num_txt = f"{d.numero:03d}" if d.numero else ""
            poder_txt = d.poder.nome if d.poder else ""
            alvo = f"{num_txt} {d.numero} {d.nome} {' '.join(d.tipos)} {poder_txt}".lower()
            if termo and termo not in alvo:
                continue
            tipos_str = " / ".join(d.tipos) if d.tipos else d.raca
            poder_str = f"  ·  {d.poder.emoji} {d.poder.nome}" if d.poder else ""
            prefixo = f"#{d.numero:03d} " if d.numero else ""
            rotulo = f"{prefixo}{d.nome}  ({tipos_str}){poder_str}"
            item = QListWidgetItem(self._icone(d), rotulo)
            item.setData(Qt.ItemDataRole.UserRole, d.id)
            self._lista.addItem(item)
            encontrados += 1
        self._contador.setText(f"{encontrados} de {len(self._pokemons)} Pokémon")
        if self._lista.count() > 0:
            self._lista.setCurrentRow(0)
        self._atualizar_botoes()

    def _selecionado(self) -> DefinicaoPet | None:
        item = self._lista.currentItem()
        if item is None:
            return None
        return self._por_id.get(str(item.data(Qt.ItemDataRole.UserRole) or ""))

    def _atualizar_botoes(self) -> None:
        tem = self._selecionado() is not None
        self._btn_trocar.setEnabled(tem)
        self._btn_adicionar.setEnabled(tem and self._pode_adicionar)
        self._btn_som.setEnabled(tem and self._tocar_som is not None)

    def _ao_trocar(self) -> None:
        defn = self._selecionado()
        if defn is not None:
            self.pet_escolhido.emit(defn.id)

    def _ao_adicionar(self) -> None:
        defn = self._selecionado()
        if defn is not None and self._pode_adicionar:
            self.pet_adicionado.emit(defn.id)

    def _ao_ouvir(self) -> None:
        defn = self._selecionado()
        if defn is not None and self._tocar_som is not None:
            self._tocar_som(defn)
