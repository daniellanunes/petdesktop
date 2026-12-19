"""Partes do suporte ao macOS que dá para testar em qualquer sistema."""

from __future__ import annotations

import plistlib

import pytest

from pet_desktop import barra_tarefas as bt
from pet_desktop import macos
from pet_desktop.barra_tarefas import Borda, Monitor, Retangulo, medir_chao
from pet_desktop.plataforma import TravaArquivo


def _monitor(total: Retangulo, trabalho: Retangulo, nome: str = "tela") -> Monitor:
    return Monitor(handle=1, area_total=total, area_trabalho=trabalho, escala=1.0, principal=True, nome=nome)


TELA = Retangulo(0, 0, 1440, 900)


class TestDock:
    def test_dock_embaixo_vira_o_chao(self, monkeypatch):
        # barra de menus de 25 pt em cima, Dock de 70 pt embaixo
        monitor = _monitor(TELA, Retangulo(0, 25, 1440, 830))
        monkeypatch.setattr(bt, "_listar_monitores_mac", lambda: [monitor])
        dock = bt._consultar_dock_mac()
        assert dock is not None and dock.borda is Borda.INFERIOR
        assert dock.retangulo == Retangulo(0, 830, 1440, 900)
        estado = medir_chao(monitor, dock)
        assert estado.linha == 830           # o pet pisa no topo do Dock
        assert estado.area_util.topo == 25   # e não entra na barra de menus

    def test_dock_na_lateral_chao_na_borda_da_tela(self, monkeypatch):
        monitor = _monitor(TELA, Retangulo(60, 25, 1440, 900))
        monkeypatch.setattr(bt, "_listar_monitores_mac", lambda: [monitor])
        dock = bt._consultar_dock_mac()
        assert dock is not None and dock.borda is Borda.ESQUERDA
        estado = medir_chao(monitor, dock)
        assert estado.linha == 900
        assert estado.chao.esquerda == 60

    def test_dock_oculto(self, monkeypatch):
        monitor = _monitor(TELA, Retangulo(0, 25, 1440, 900))
        monkeypatch.setattr(bt, "_listar_monitores_mac", lambda: [monitor])
        assert bt._consultar_dock_mac() is None
        assert medir_chao(monitor, None).linha == 900

    def test_handle_estavel_pelo_nome(self):
        assert bt._handle_tela("Built-in Retina Display") == bt._handle_tela("Built-in Retina Display")
        assert bt._handle_tela("A") != bt._handle_tela("B")


class TestLaunchAgent:
    def test_liga_e_desliga(self, tmp_path):
        caminho = tmp_path / "LaunchAgents" / "pet.plist"
        assert not macos.inicializacao_ativa(caminho)
        assert macos.definir_inicializacao(True, argumentos=["/bin/pet"], caminho=caminho)
        assert macos.inicializacao_ativa(caminho)
        with caminho.open("rb") as arquivo:
            dados = plistlib.load(arquivo)
        assert dados["Label"] == macos.ROTULO_LAUNCH_AGENT
        assert dados["ProgramArguments"] == ["/bin/pet"]
        assert dados["RunAtLoad"] is True
        assert macos.definir_inicializacao(False, caminho=caminho)
        assert not caminho.exists()
        assert macos.definir_inicializacao(False, caminho=caminho)  # apagar de novo não é erro

    def test_comando_pelo_codigo_fonte(self):
        argumentos = macos.comando_inicializacao()
        assert argumentos[-2:] == ["-m", "pet_desktop"]


@pytest.mark.skipif(not hasattr(__import__("os"), "fork"), reason="flock só em sistemas Unix")
def test_trava_de_instancia_unica(tmp_path):
    primeira = TravaArquivo("pet-teste", pasta=tmp_path)
    segunda = TravaArquivo("pet-teste", pasta=tmp_path)
    assert primeira.adquirir()
    assert not segunda.adquirir()
    primeira.liberar()
    assert segunda.adquirir()
    segunda.liberar()


def test_funcoes_nativas_sem_cocoa_nao_fazem_nada():
    # Sem QApplication na plataforma "cocoa" (testes rodam offscreen), nada é chamado.
    assert macos.configurar_janela(object()) is False
    assert macos.definir_atravessavel(object(), True) is False
