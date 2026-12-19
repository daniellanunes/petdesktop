"""Assistente dentro da Aplicacao: relógio controlado e janelas simuladas."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from pet_desktop.distracoes import JanelaInfo
from pet_desktop.foco import ConfigFoco, Fase
from pet_desktop.lembretes import Lembrete, TipoLembrete

RAIZ = Path(__file__).resolve().parents[1]

PLANILHA = JanelaInfo(10, "excel.exe", "Vendas - Excel", 0, 0, 800, 600)
INSTA = JanelaInfo(20, "chrome.exe", "Instagram - Google Chrome", 0, 0, 800, 600)
NOVA_GUIA = JanelaInfo(20, "chrome.exe", "Nova guia - Google Chrome", 0, 0, 800, 600)


class Relogio:
    def __init__(self) -> None:
        self.s = 0.0

    def time(self) -> float:
        return 1_800_000_000.0 + self.s

    def monotonic(self) -> float:
        return self.s


class JanelasFalsas:
    def __init__(self) -> None:
        self.atual: JanelaInfo | None = PLANILHA
        self.fechadas: list[JanelaInfo] = []
        self.na_frente: list[int] = []
        self.aceita = True
        self.tem_permissao = True
        self.pedidos = 0

    def ativa(self):
        return self.atual

    def fechar(self, janela):
        if not self.aceita:
            return False
        self.fechadas.append(janela)
        return True

    def permitido(self):
        return self.tem_permissao

    def pedir_permissao(self):
        self.pedidos += 1

    def trazer_para_frente(self, hwnd):
        self.na_frente.append(hwnd)
        return True


class Config:
    def __init__(self, *_a):
        self.d = {}

    def value(self, chave, padrao=None, *_a, **_k):
        return self.d.get(chave, padrao)

    def setValue(self, chave, valor):  # noqa: N802 (nome do Qt)
        self.d[chave] = valor


class Cena:
    def __init__(self, app, relogio, janelas, sons, notas):
        self.app, self.a = app, app.assistente
        self.relogio, self.janelas, self.sons, self.notas = relogio, janelas, sons, notas

    def passar(self, segundos: float, passo: float = 0.2) -> None:
        for _ in range(round(segundos / passo)):
            self.relogio.s += passo
            self.a.tick()


@pytest.fixture()
def cena(qapp, monkeypatch):
    from pet_desktop import assistente as mod_assistente
    from pet_desktop import main as modulo

    relogio = Relogio()
    inicio = datetime(2026, 12, 21, 9, 0)

    class DataFalsa(datetime):
        @classmethod
        def now(cls, tz=None):
            return inicio + timedelta(seconds=relogio.s)

    monkeypatch.setattr(modulo, "QSettings", Config)
    monkeypatch.setattr(modulo, "tela_cheia_ativa", lambda: False)
    monkeypatch.setattr(mod_assistente, "time", relogio)
    monkeypatch.setattr(mod_assistente, "datetime", DataFalsa)
    app = modulo.Aplicacao(qapp, RAIZ / "assets", dev_mode=False)
    sons, notas = [], []
    monkeypatch.setattr(app.assistente.sons, "tocar", lambda nome: sons.append(nome) or True)
    monkeypatch.setattr(app.bandeja, "notificar", lambda titulo, texto: notas.append(texto))
    app.assistente.janelas = janelas = JanelasFalsas()
    yield Cena(app, relogio, janelas, sons, notas)
    app.limpar_recursos()


def test_foco_aba_do_instagram_e_fechada_uma_vez_e_volta_ao_trabalho(cena):
    cena.a.iniciar_foco(25, 5)
    assert cena.sons == ["sininho_foco"]
    cena.passar(2)
    cena.janelas.atual = NOVA_GUIA  # passou pelo navegador a caminho do Instagram
    cena.passar(3)
    cena.janelas.atual = INSTA
    cena.passar(1)
    assert cena.a._tipo_aviso == "guardiao" and cena.a._aviso.isVisible()
    assert cena.sons[-1] == "miado" and cena.app.selecionado._missao_x == 400
    cena.passar(4)
    assert cena.janelas.fechadas == []  # ainda contando
    cena.passar(2)
    assert cena.janelas.fechadas == [INSTA]  # uma única vez
    cena.janelas.atual = NOVA_GUIA
    cena.passar(0.4)
    assert cena.janelas.na_frente == [PLANILHA.hwnd]
    assert cena.a.resumo.barradas == 1 and not cena.a._aviso.isVisible()
    assert cena.app.selecionado._missao_x is None
    assert json.loads(cena.app.settings.d["resumo"])["barradas"] == 1


def test_sem_foco_ou_na_pausa_o_instagram_esta_liberado(cena):
    cena.janelas.atual = INSTA
    cena.passar(20)
    cena.a.iniciar_foco(25, 5)
    cena.a.pular_etapa()
    assert cena.a.foco.fase is Fase.PAUSA
    cena.passar(20)
    assert cena.janelas.fechadas == []


@pytest.mark.parametrize("botao", ["trabalho", "deixar"])
def test_botoes_do_guardiao_liberam(cena, botao):
    cena.a.iniciar_foco()
    cena.janelas.atual = INSTA
    cena.passar(2)
    cena.a._ao_responder(botao)
    cena.passar(290)
    assert cena.janelas.fechadas == [] and cena.a._tipo_aviso is None
    cena.passar(30)
    assert bool(cena.janelas.fechadas) == (botao == "deixar")


def test_trocar_de_janela_durante_a_contagem_cancela(cena):
    cena.a.iniciar_foco()
    cena.janelas.atual = INSTA
    cena.passar(3)
    cena.janelas.atual = PLANILHA
    cena.passar(10)
    assert cena.janelas.fechadas == [] and cena.a.resumo.barradas == 0


def test_se_nao_der_para_fechar_avisa_e_descansa(cena):
    cena.janelas.aceita = False
    cena.a.iniciar_foco()
    cena.janelas.atual = INSTA
    cena.passar(12)
    assert cena.a._tipo_aviso is None and cena.a.resumo.barradas == 0
    assert cena.app.selecionado._missao_x is None


def test_encerrar_foco_no_meio_da_contagem_nao_fecha(cena):
    cena.a.iniciar_foco()
    cena.janelas.atual = INSTA
    cena.passar(3)
    cena.a.encerrar_foco()
    cena.passar(10)
    assert cena.janelas.fechadas == [] and not cena.a._aviso.isVisible()


def test_remover_o_pet_que_esta_em_missao(cena):
    novo = cena.app.adicionar_pet("capitu")
    cena.app.selecionado = novo
    cena.a.iniciar_foco()
    cena.janelas.atual = INSTA
    cena.passar(2)
    cena.app.remover_pet(novo)
    cena.passar(6)
    assert cena.janelas.fechadas == [INSTA]


def test_agua_lembra_conta_e_adia(cena):
    cena.passar(3601, 1)
    assert cena.a._tipo_aviso == "lembrete" and cena.sons == ["miado"]
    cena.a._ao_responder("feito")
    assert cena.a.resumo.agua == 1
    cena.passar(3601, 1)
    cena.a._ao_responder("adiar")
    cena.passar(598, 1)
    assert cena.a._tipo_aviso is None
    cena.passar(3, 1)
    assert cena.a._tipo_aviso == "lembrete"


def test_lembrete_sem_resposta_toca_tres_vezes_e_para(cena):
    cena.passar(3600 + 400, 1)
    assert cena.sons == ["miado"] * 3 and cena.a._tipo_aviso is None


def test_lembrete_comum_espera_a_pausa_e_importante_nao(cena):
    cena.a.agenda.definir([Lembrete("comum", minutos=1), Lembrete("urgente", minutos=2, importante=True)],
                          cena.a.agenda._base["agua"])
    cena.a.iniciar_foco(5, 5)
    cena.passar(90, 1)
    assert cena.a._tipo_aviso is None
    cena.passar(40, 1)
    assert cena.a._lembrete.texto == "urgente"
    cena.a._ao_responder("feito")
    cena.a.agenda.achar(cena.a.agenda.lembretes[1].id).ligado = False
    cena.passar(175, 1)
    assert cena.a.foco.fase is Fase.PAUSA and cena.a.resumo.ciclos == 1
    assert cena.a._tipo_aviso == "recado" and "sininho_pausa" in cena.sons
    cena.a._ao_responder("ok")
    cena.passar(1)
    assert cena.a._lembrete.texto == "comum"


def test_tela_cheia_notifica_sem_som_e_mostra_depois(cena):
    cena.app._em_tela_cheia = True
    cena.passar(3700, 1)
    assert cena.sons == [] and len(cena.notas) == 1
    cena.app._em_tela_cheia = False
    cena.passar(1)
    assert cena.a._tipo_aviso == "lembrete" and cena.sons == ["miado"]


def test_pets_ocultos_ou_pausados_nao_param_os_lembretes(cena):
    cena.app.pausar(True)
    cena.passar(3601, 1)
    assert cena.a._tipo_aviso == "lembrete"
    cena.a._ao_responder("feito")
    cena.app.alternar_visibilidade()
    cena.passar(3601, 1)
    assert len(cena.notas) == 1 and len(cena.sons) == 2 and cena.a._tipo_aviso is None


def test_pets_ficam_quietos_no_foco(cena):
    cena.app.adicionar_pet("capitu")
    cena.a.iniciar_foco()
    for _ in range(30 * 120):
        cena.app._tick_convivios(1 / 30)
        for pet in cena.app.vivos:
            pet.tick(1 / 30)
            assert pet.comportamento.estado.value in ("sentado", "dormindo", "caindo")
    assert cena.app._convivios == []


def test_config_salva_e_volta(cena):
    from pet_desktop.janela_config import DialogoLembrete, JanelaConfig

    janela = JanelaConfig(cena.a)
    janela.foco_min.setValue(40)
    janela.nova_distracao.setText("Reddit")
    janela._adicionar_distracao()
    janela.so_avisar.setChecked(True)
    janela.volume.setValue(33)
    dialogo = DialogoLembrete(Lembrete("Reunião", TipoLembrete.HORARIO, hora="14:30", dias=(0, 2)))
    feito = dialogo.resultado()
    assert (feito.texto, feito.hora, feito.dias) == ("Reunião", "14:30", (0, 2))
    from PySide6.QtWidgets import QListWidgetItem

    janela._por_lembrete(QListWidgetItem(janela.lembretes), feito)
    janela.accept()
    a = cena.a
    assert a.config_foco_salva() == ConfigFoco(40, 5, 15, 4)
    assert a.guardiao.distracoes[-1].nome == "Reddit" and not a.guardiao.fechar and a.sons.volume == 33
    assert [x.texto for x in a._ler_lembretes()][-1] == "Reunião"
    a.iniciar_foco()
    assert a.foco.restante == 40 * 60


def test_configuracao_salva_estragada_nao_derruba(cena):
    d = cena.app.settings.d
    d.update(foco="{", lembretes='[1, {"texto": ""}]', distracoes="null", som_volume="alto")
    assert cena.a.config_foco_salva() == ConfigFoco()
    assert cena.a._ler_lembretes() == [] and cena.a._ler_volume() == 70


def test_sem_permissao_pede_uma_vez_e_o_foco_segue(cena):
    from pet_desktop.janela_config import JanelaConfig

    cena.janelas.tem_permissao = False
    cena.a.iniciar_foco()
    cena.a.encerrar_foco()
    cena.a.iniciar_foco()
    assert cena.janelas.pedidos == 1 and cena.a.focando
    JanelaConfig(cena.a).deleteLater()


@pytest.mark.parametrize(("processo", "titulo", "esperado"), [
    ("com.apple.safari", "Instagram", "instagram"),
    ("com.apple.safari", "Pessoal — Instagram", "instagram"),
    ("com.google.chrome", "Instagram - Google Chrome - Levi", "instagram"),
    ("com.google.chrome", "instagram - Search - Google Chrome - Levi", None),
    ("com.google.chrome", "Campanha Instagram - Google Docs - Google Chrome", None),
    ("org.mozilla.firefox", "(3) YouTube", "youtube"),
    ("tiktok", "Para você", "tiktok"),
    ("finder", "Instagram", None),
])
def test_reconhece_no_mac(processo, titulo, esperado):
    from pet_desktop.distracoes import distracoes_padrao, identificar

    achada = identificar(JanelaInfo(1, processo, titulo), distracoes_padrao())
    assert (achada and achada.id) == esperado
