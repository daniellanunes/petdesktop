"""Teste real dos poderes, dos sons e da Pokédex no macOS (GitHub Actions).

Confere a janela do poder (nível, cliques, teclado), o tocador de som e se a Pokédex abre
e recebe o teclado.

    python tools/teste_poderes_mac.py pasta_das_fotos
"""

from __future__ import annotations

import ctypes
import faulthandler
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from pet_desktop import macos  # noqa: E402
from pet_desktop import main as m  # noqa: E402
from pet_desktop.poderes import DefinicaoPoder, EstiloPoder  # noqa: E402

faulthandler.dump_traceback_later(200, exit=True)
FOTOS = Path(sys.argv[1])
FOTOS.mkdir(parents=True, exist_ok=True)


class Config:
    d: dict = {"som_volume": 30, "pet_atual": "raposa_vermelha"}

    def __init__(self, *_a) -> None: ...

    def value(self, chave, padrao=None, *_a, **_k):
        return Config.d.get(chave, padrao)

    def setValue(self, chave, valor):  # noqa: N802
        Config.d[chave] = valor


m.QSettings = Config
app = QApplication(sys.argv)
macos.ocultar_icone_do_dock()
erros: list[str] = []


def esperar(segundos: float) -> None:
    fim = time.time() + segundos
    while time.time() < fim:
        app.processEvents()
        time.sleep(0.01)


def conferir(certo: bool, texto: str) -> None:
    print("ok    " if certo else "FALHOU", texto)
    if not certo:
        erros.append(texto)


def ativo() -> bool:
    objc = macos._objc()
    ns = objc.enviar(objc.classe("NSApplication"), "sharedApplication")
    return bool(objc.enviar(ns, "isActive", restype=ctypes.c_bool))


# Um programa em uso na frente: sem ele, o macOS ativa o único app aberto, que é o pet.
nota = FOTOS / "nota.txt"
nota.write_text("trabalho", encoding="utf-8")
aplicacao = m.Aplicacao(app)
esperar(1)
subprocess.run(["open", "-a", "TextEdit", str(nota)], check=False, timeout=20)
esperar(5)
pet = aplicacao.selecionado
esperar(3)
conferir(not ativo(), "o pet não pega o teclado ao abrir")

for estilo in EstiloPoder:
    pet.definicao = replace(pet.definicao, poder=DefinicaoPoder(nome="Teste", tipo="Fogo", estilo=estilo))
    usou = pet.usar_poder()
    esperar(0.5)
    janela = pet._janela_poder
    conferir(usou and janela.isVisible(), f"{estilo.value}: aparece")
    if estilo is EstiloPoder.CHAMAS:
        objc, ns = macos._nswindow(janela)
        conferir(objc.enviar(ns, "level", restype=ctypes.c_long) == macos.NIVEL_STATUS, "poder acima do Dock")
        conferir(bool(objc.enviar(ns, "ignoresMouseEvents", restype=ctypes.c_bool)), "clique atravessa o poder")
        conferir(not ativo(), "o poder não pega o teclado")
        subprocess.run(["screencapture", "-x", str(FOTOS / "poder.png")], check=False, timeout=15)
    esperar(1.4)
    conferir(not janela.isVisible(), f"{estilo.value}: some no fim")

sons = aplicacao.assistente.sons
sons._aviso_ate = 0.0
sons.ambiente = True  # a opção vem desligada
conferir(sons.tocar_ambiente("raposa"), "som de pet toca")
conferir(sons.tocar("sininho_pausa"), "aviso toca por cima")
conferir(not sons.tocar_ambiente("raposa"), "som de pet espera o aviso")
inicio = time.time()
while sons._afplay.poll() is None and time.time() - inicio < 15:
    esperar(0.1)
print(f"afplay: código {sons._afplay.poll()} em {time.time() - inicio:.1f} s")
conferir(sons._afplay.poll() == 0, "afplay terminou sem erro")

aplicacao.abrir_pokedex()
esperar(3)
dialogo = aplicacao._janela_pokedex
conferir(dialogo is not None and dialogo.isVisible() and dialogo.isActiveWindow(), "a Pokédex abre na frente")
if dialogo is not None:
    tela = dialogo.screen().availableGeometry()
    conferir(tela.contains(dialogo.frameGeometry()), "a Pokédex cabe na tela")
    conferir(dialogo._lista.count() == len(dialogo._pokemons), "a Pokédex lista tudo")
    dialogo.close()
    esperar(0.5)
    conferir(aplicacao._janela_pokedex is None, "a Pokédex fecha")

aplicacao.limpar_recursos()
print("erros:", erros or "nenhum")
sys.stdout.flush()
os._exit(1 if erros else 0)
