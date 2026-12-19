"""Janela de configuração do assistente: Foco, Lembretes, Distrações, Sons e Hoje."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QDateTime, Qt, QTime
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from pet_desktop.distracoes import Distracao
from pet_desktop.foco import ConfigFoco
from pet_desktop.lembretes import NOMES_DIAS, TODOS_OS_DIAS, Lembrete, TipoLembrete
from pet_desktop.plataforma import FONTE_INTERFACE
from pet_desktop.sons import som_da_voz

if TYPE_CHECKING:
    from pet_desktop.assistente import Assistente

__all__ = ["DialogoLembrete", "JanelaConfig"]

_DADO = Qt.ItemDataRole.UserRole


def _minutos(valor: int, maximo: int) -> QSpinBox:
    campo = QSpinBox()
    campo.setRange(1, maximo)
    campo.setValue(valor)
    campo.setSuffix(" min")
    return campo


def _nota(texto: str) -> QLabel:
    rotulo = QLabel(texto)
    rotulo.setWordWrap(True)
    rotulo.setEnabled(False)
    return rotulo


def _botoes_salvar(dialogo: QDialog) -> QDialogButtonBox:
    caixa = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    caixa.button(QDialogButtonBox.StandardButton.Save).setText("Salvar")
    caixa.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
    caixa.accepted.connect(dialogo.accept)
    caixa.rejected.connect(dialogo.reject)
    return caixa


class DialogoLembrete(QDialog):
    """Cria ou edita um lembrete."""

    def __init__(self, lembrete: Lembrete | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Editar lembrete" if lembrete else "Novo lembrete")
        self._original = lembrete
        x = lembrete or Lembrete("")

        self.texto = QLineEdit(x.texto)
        self.texto.setPlaceholderText("Ex.: Ligar para o cliente")
        self.texto.setMaxLength(120)
        self.tipo = QComboBox()
        for tipo, rotulo in (
            (TipoLembrete.INTERVALO, "A cada X minutos"),
            (TipoLembrete.HORARIO, "Em um horário, nos dias escolhidos"),
            (TipoLembrete.UMA_VEZ, "Uma vez só"),
        ):
            self.tipo.addItem(rotulo, tipo.value)
        self.tipo.setCurrentIndex(self.tipo.findData(x.tipo.value))

        self.minutos = _minutos(x.minutos, 24 * 60)
        self.hora = QTimeEdit(QTime.fromString(x.hora, "HH:mm"))
        self.hora.setDisplayFormat("HH:mm")
        self.dias = [QCheckBox(nome) for nome in NOMES_DIAS]
        for i, caixa in enumerate(self.dias):
            caixa.setChecked(i in x.dias)
        quando = x.quando if x.quando and x.quando > datetime.now() else datetime.now() + timedelta(minutes=30)
        self.quando = QDateTimeEdit(QDateTime.fromString(quando.strftime("%Y-%m-%dT%H:%M"), "yyyy-MM-ddTHH:mm"))
        self.quando.setDisplayFormat("dd/MM/yyyy HH:mm")
        self.quando.setCalendarPopup(True)

        pagina_horario = QWidget()
        caixa_horario = QVBoxLayout(pagina_horario)
        caixa_horario.setContentsMargins(0, 0, 0, 0)
        caixa_horario.addWidget(self.hora)
        linha_dias = QHBoxLayout()
        for caixa in self.dias:
            linha_dias.addWidget(caixa)
        caixa_horario.addLayout(linha_dias)

        self._paginas = QStackedWidget()
        for pagina in (self.minutos, pagina_horario, self.quando):
            moldura = QWidget()
            externo = QVBoxLayout(moldura)
            externo.setContentsMargins(0, 0, 0, 0)
            externo.addWidget(pagina)
            externo.addStretch(1)
            self._paginas.addWidget(moldura)
        self._paginas.setCurrentIndex(self.tipo.currentIndex())
        self.tipo.currentIndexChanged.connect(self._paginas.setCurrentIndex)

        self.importante = QCheckBox("Importante: avisar mesmo durante o foco")
        self.importante.setChecked(x.importante)

        formulario = QFormLayout(self)
        formulario.addRow("Lembrar de", self.texto)
        formulario.addRow("Quando", self.tipo)
        formulario.addRow("", self._paginas)
        formulario.addRow("", self.importante)
        formulario.addRow(_botoes_salvar(self))

    def resultado(self) -> Lembrete:
        base = self._original or Lembrete("")
        return replace(
            base,
            texto=self.texto.text().strip(),
            tipo=TipoLembrete(self.tipo.currentData()),
            minutos=self.minutos.value(),
            hora=self.hora.time().toString("HH:mm"),
            dias=tuple(i for i, c in enumerate(self.dias) if c.isChecked()) or TODOS_OS_DIAS,
            quando=datetime.strptime(self.quando.dateTime().toString("yyyy-MM-dd HH:mm"), "%Y-%m-%d %H:%M"),
            ligado=True,
            importante=self.importante.isChecked(),
        )

    def accept(self) -> None:
        erro = ""
        if not self.texto.text().strip():
            erro = "Escreva do que o pet deve lembrar você."
        elif self.tipo.currentData() == TipoLembrete.HORARIO.value and not any(c.isChecked() for c in self.dias):
            erro = "Escolha pelo menos um dia da semana."
        elif (
            self.tipo.currentData() == TipoLembrete.UMA_VEZ.value
            and self.quando.dateTime() <= QDateTime.currentDateTime()
        ):
            erro = "Esse horário já passou. Escolha um mais tarde."
        if erro:
            QMessageBox.information(self, self.windowTitle(), erro)
            return
        super().accept()


class JanelaConfig(QDialog):
    def __init__(self, assistente: Assistente) -> None:
        super().__init__(None)
        self._assistente = assistente
        escala = max(1.0, assistente.app.selecionado.vigia.estado.monitor.escala)
        fonte = QFont(FONTE_INTERFACE)
        fonte.setPixelSize(round(13 * escala))
        self.setFont(fonte)
        self.setWindowTitle("pet-desktop: foco e lembretes")
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        self.abas = QTabWidget()
        self.abas.addTab(self._aba_foco(), "Foco")
        self.abas.addTab(self._aba_lembretes(), "Lembretes")
        self.abas.addTab(self._aba_distracoes(), "Distrações")
        self.abas.addTab(self._aba_sons(), "Sons")
        self.abas.addTab(self._aba_hoje(), "Hoje")

        caixa = QVBoxLayout(self)
        caixa.addWidget(self.abas)
        caixa.addWidget(_botoes_salvar(self))
        self.resize(round(470 * escala), round(420 * escala))

    # -- abas ------------------------------------------------------------------

    def _aba_foco(self) -> QWidget:
        c = self._assistente.config_foco_salva()
        self.foco_min = _minutos(c.foco_min, 240)
        self.pausa_min = _minutos(c.pausa_min, 120)
        self.pausa_longa_min = _minutos(c.pausa_longa_min, 180)
        self.ciclos = QSpinBox()
        self.ciclos.setRange(1, 12)
        self.ciclos.setValue(c.ciclos)
        self.ciclos.setSuffix(" focos")
        aba = QWidget()
        formulario = QFormLayout(aba)
        formulario.addRow("Tempo de foco", self.foco_min)
        formulario.addRow("Pausa", self.pausa_min)
        formulario.addRow("Pausa longa", self.pausa_longa_min)
        formulario.addRow("Pausa longa a cada", self.ciclos)
        formulario.addRow(_nota(
            "Comece pelo menu do pet, em Foco. Se já houver um foco em andamento, os tempos novos valem no próximo."
        ))
        return aba

    def _aba_lembretes(self) -> QWidget:
        self.lembretes = QListWidget()
        for x in self._assistente.agenda.lembretes:
            self._por_lembrete(QListWidgetItem(self.lembretes), replace(x))
        self.lembretes.itemDoubleClicked.connect(lambda _i: self._editar_lembrete())
        aba = QWidget()
        caixa = QVBoxLayout(aba)
        caixa.addWidget(_nota("Marque os que quer usar. Durante o foco, só os importantes avisam; o resto espera a pausa."))
        caixa.addWidget(self.lembretes)
        linha = QHBoxLayout()
        for rotulo, acao in (
            ("Adicionar", self._adicionar_lembrete),
            ("Editar", self._editar_lembrete),
            ("Remover", lambda: self._remover(self.lembretes)),
        ):
            botao = QPushButton(rotulo)
            botao.setAutoDefault(False)
            botao.clicked.connect(lambda _c=False, a=acao: a())
            linha.addWidget(botao)
        caixa.addLayout(linha)
        return aba

    def _aba_distracoes(self) -> QWidget:
        g = self._assistente.guardiao
        self.avisar_e_fechar = QRadioButton("Avisar, contar e fechar")
        self.so_avisar = QRadioButton("Só avisar")
        (self.avisar_e_fechar if g.fechar else self.so_avisar).setChecked(True)
        self.distracoes = QListWidget()
        for d in g.distracoes:
            self._por_distracao(d)
        self.nova_distracao = QLineEdit()
        self.nova_distracao.setPlaceholderText("Nome do site ou programa, ex.: Reddit ou Steam")
        self.nova_distracao.setMaxLength(60)
        adicionar = QPushButton("Adicionar")
        adicionar.setAutoDefault(False)
        adicionar.clicked.connect(self._adicionar_distracao)
        remover = QPushButton("Remover")
        remover.setAutoDefault(False)
        remover.clicked.connect(lambda: self._remover(self.distracoes))

        aba = QWidget()
        caixa = QVBoxLayout(aba)
        caixa.addWidget(QLabel("Se eu abrir um destes durante o foco, o pet deve:"))
        caixa.addWidget(self.avisar_e_fechar)
        caixa.addWidget(self.so_avisar)
        caixa.addWidget(self.distracoes)
        linha = QHBoxLayout()
        linha.addWidget(self.nova_distracao, 1)
        linha.addWidget(adicionar)
        linha.addWidget(remover)
        caixa.addLayout(linha)
        if not self._assistente.janelas.permitido():
            caixa.addWidget(_nota(
                "Falta uma permissão: em Ajustes do Sistema → Privacidade e Segurança → Acessibilidade, "
                "ligue o Pet Desktop. Sem ela, o pet não vê nem fecha as distrações."
            ))
            permitir = QPushButton("Permitir no Mac…")
            permitir.setAutoDefault(False)
            permitir.clicked.connect(lambda _c=False: self._assistente.janelas.pedir_permissao())
            caixa.addWidget(permitir)
        caixa.addWidget(_nota(
            "O pet fecha só a aba, mas um texto não enviado nela se perde. Ele reconhece o site pelo "
            "título da janela ativa, só durante o foco, e não grava nem envia o que você abre."
        ))
        return aba

    def _aba_sons(self) -> QWidget:
        sons = self._assistente.sons
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(sons.volume)
        self.mudo = QCheckBox("Sem som")
        self.mudo.setChecked(sons.mudo)
        self.sons_dos_pets = QCheckBox("Som dos pets também fora dos avisos (poderes e cliques)")
        self.sons_dos_pets.setChecked(sons.ambiente)
        self.sons_dos_pets.setToolTip("Desligado, o pet só faz som nos lembretes, no foco e quando avisa de uma distração.")
        aba = QWidget()
        formulario = QFormLayout(aba)
        formulario.addRow("Volume", self.volume)
        formulario.addRow("", self.mudo)
        formulario.addRow("", self.sons_dos_pets)
        pet = self._assistente.app.selecionado.definicao
        voz = som_da_voz(pet.voz, pet.som)
        linha = QHBoxLayout()
        for rotulo, nome in (("Voz do pet", voz), ("Pausa", "sininho_pausa"), ("Foco", "sininho_foco")):
            botao = QPushButton(f"▶ {rotulo}")
            botao.setAutoDefault(False)
            botao.clicked.connect(lambda _c=False, n=nome: self._testar_som(n))
            linha.addWidget(botao)
        formulario.addRow("Testar", linha)
        return aba

    def _aba_hoje(self) -> QWidget:
        r = self._assistente.resumo
        aba = QWidget()
        formulario = QFormLayout(aba)
        for rotulo, valor in (
            ("Tempo focado", r.texto_foco()),
            ("Focos completos", str(r.ciclos)),
            ("Copos de água", str(r.agua)),
            ("Distrações barradas", str(r.barradas)),
        ):
            formulario.addRow(rotulo, QLabel(valor))
        formulario.addRow(_nota("Conta a água quando você clica em Feito no lembrete. Fica salvo só neste PC."))
        return aba

    # -- ações -------------------------------------------------------------------

    @staticmethod
    def _por_lembrete(item: QListWidgetItem, x: Lembrete) -> None:
        item.setText(f"{x.texto}  ({x.descricao()}{', importante' if x.importante else ''})")
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if x.ligado else Qt.CheckState.Unchecked)
        item.setData(_DADO, x)

    def _por_distracao(self, d: Distracao) -> None:
        item = QListWidgetItem(d.nome, self.distracoes)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if d.ligada else Qt.CheckState.Unchecked)
        item.setData(_DADO, d)

    def _adicionar_lembrete(self) -> None:
        dialogo = DialogoLembrete(parent=self)
        if dialogo.exec():
            self._por_lembrete(QListWidgetItem(self.lembretes), dialogo.resultado())

    def _editar_lembrete(self) -> None:
        item = self.lembretes.currentItem()
        if item is None:
            return
        dialogo = DialogoLembrete(item.data(_DADO), self)
        if dialogo.exec():
            self._por_lembrete(item, dialogo.resultado())

    @staticmethod
    def _remover(lista: QListWidget) -> None:
        if lista.currentRow() >= 0:
            lista.takeItem(lista.currentRow())

    def _adicionar_distracao(self) -> None:
        nome = self.nova_distracao.text().strip()
        ja_tem = {self.distracoes.item(i).text().casefold() for i in range(self.distracoes.count())}
        if nome and nome.casefold() not in ja_tem:
            self._por_distracao(Distracao(f"meu:{nome.lower()}", nome))
        self.nova_distracao.clear()

    def _testar_som(self, nome: str) -> None:
        sons = self._assistente.sons
        antes = sons.volume, sons.mudo
        sons.volume, sons.mudo = self.volume.value(), False
        sons.tocar(nome)
        sons.volume, sons.mudo = antes

    def accept(self) -> None:
        def itens(lista: QListWidget):
            for i in range(lista.count()):
                item = lista.item(i)
                yield item.data(_DADO), item.checkState() is Qt.CheckState.Checked

        vencidos = [
            x.texto for x, ligado in itens(self.lembretes)
            if ligado and x.tipo is TipoLembrete.UMA_VEZ and (x.quando is None or x.quando <= datetime.now())
            and not x.ligado
        ]
        if vencidos:
            QMessageBox.information(
                self, self.windowTitle(),
                "O horário deste lembrete já passou. Edite para escolher outro:\n" + "\n".join(vencidos),
            )
            return
        self._assistente.aplicar_config(
            foco=ConfigFoco(
                self.foco_min.value(), self.pausa_min.value(), self.pausa_longa_min.value(), self.ciclos.value()
            ),
            lembretes=[replace(x, ligado=ligado) for x, ligado in itens(self.lembretes)],
            distracoes=[replace(d, ligada=ligada) for d, ligada in itens(self.distracoes)],
            fechar=self.avisar_e_fechar.isChecked(),
            volume=self.volume.value(),
            mudo=self.mudo.isChecked(),
            sons_dos_pets=self.sons_dos_pets.isChecked(),
        )
        super().accept()
