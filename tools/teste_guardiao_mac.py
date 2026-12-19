"""Teste real do guardião no macOS, usado pelo GitHub Actions (.github/workflows/macos.yml).

Abre páginas de teste chamadas "Instagram" no navegador e confere se só essa aba é
fechada. Rode só em uma máquina de teste: ele age na janela que estiver na frente.

    python tools/teste_guardiao_mac.py config|chrome|chrome-cheia|safari|firefox|semfechar pasta_das_fotos
"""

from __future__ import annotations

import ctypes
import faulthandler
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from pet_desktop import macos  # noqa: E402
from pet_desktop import main as m  # noqa: E402

faulthandler.dump_traceback_later(200, exit=True)  # travou: mostra onde e sai

CASO, FOTOS = sys.argv[1], Path(sys.argv[2])
FOTOS.mkdir(parents=True, exist_ok=True)


class Config:
    d: dict = {"som_volume": 30}

    def __init__(self, *_a) -> None: ...

    def value(self, chave, padrao=None, *_a, **_k):
        return Config.d.get(chave, padrao)

    def setValue(self, chave, valor):  # noqa: N802
        Config.d[chave] = valor


m.QSettings = Config
app = QApplication(sys.argv)
macos.ocultar_icone_do_dock()


def esperar(segundos: float, ate=lambda: False) -> bool:
    fim = time.time() + segundos
    while time.time() < fim:
        app.processEvents()
        if ate():
            return True
        time.sleep(0.01)
    return False


def diagnostico(momento: str) -> None:
    """Diz se alguma janela do pet pegou o teclado (não pode)."""
    objc = macos._objc()
    ns = objc.enviar(objc.classe("NSApplication"), "sharedApplication")
    chave = objc.enviar(ns, "keyWindow")
    dono = next((type(w).__name__ for w in app.topLevelWidgets()
                 if w.isVisible() and objc.enviar(int(w.winId()), "window") == chave), None) if chave else None
    ativo = objc.enviar(ns, "isActive", restype=ctypes.c_bool)
    frente = a.janelas._app_da_frente()
    foco = None
    if frente:
        el = a.janelas._app(frente[0])
        foco = a.janelas._ler(el, "AXFocusedWindow")[0]
    if ativo:
        falhar(f"{momento}: o pet tirou o teclado do programa em uso")
    print(f"  [{momento}] pet ativo={ativo} janela com teclado={dono or chave} frente={frente} AXFocusedWindow erro={foco}")


def foto(nome: str) -> None:
    try:
        subprocess.run(["screencapture", "-x", str(FOTOS / f"{CASO}-{nome}.png")], check=False, timeout=15)
    except subprocess.TimeoutExpired:
        print("a foto travou:", nome)


def falhar(motivo: str) -> None:
    foto("falha")
    print("FALHOU:", motivo)
    sys.stdout.flush()
    os._exit(1)


pasta = Path(tempfile.mkdtemp())
for nome, titulo in (("trabalho", "Planilha de vendas"), ("insta", "Instagram")):
    (pasta / f"{nome}.html").write_text(
        f"<!doctype html><meta charset=utf-8><title>{titulo}</title><h1>{titulo} (teste)</h1>", encoding="utf-8"
    )
trabalho, insta = ((pasta / f"{n}.html").as_uri() for n in ("trabalho", "insta"))

aplicacao = m.Aplicacao(app)
a = aplicacao.assistente
print("sistema:", type(a.janelas).__name__, "| permitido:", a.janelas.permitido())
if not a.janelas.permitido():
    falhar("sem permissão de Acessibilidade")
print("som tocou:", a.sons.tocar("miado"))
esperar(1)
print("afplay terminou com:", a.sons._afplay and a.sons._afplay.poll())

if CASO == "config":
    a.abrir_config()
    for i, aba in enumerate(("foco", "lembretes", "distracoes", "sons", "hoje")):
        a._config.abas.setCurrentIndex(i)
        esperar(1)
        foto(aba)
    if a._config.isHidden() or app.activeWindow() is not a._config:
        falhar("a janela de configuração não recebeu o teclado")
    print("OK")
    os._exit(0)

FIREFOX = ["/Applications/Firefox.app/Contents/MacOS/firefox", "--profile", str(pasta / "firefox")]
(pasta / "firefox").mkdir()
(pasta / "relatorio.txt").write_text("trabalho", encoding="utf-8")
subprocess.run(["open", "-a", "TextEdit", str(pasta / "relatorio.txt")], check=True)
if not esperar(20, lambda: (j := a.janelas.ativa()) is not None and j.processo == "textedit"):
    falhar(f"TextEdit não veio para a frente: {a.janelas.ativa()}")
diagnostico('antes do foco')
a.iniciar_foco(25, 5)
for i in range(4):
    diagnostico(f'foco +{i * 0.5}s')
    esperar(0.5)
foto("foco")
print("trabalho lembrado:", a._trabalho, a.janelas.ativa())

if CASO.startswith("chrome"):
    subprocess.Popen([
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", f"--user-data-dir={pasta}/perfil",
        "--no-first-run", "--no-default-browser-check", "--disable-sync", "--use-mock-keychain",
        *(["--start-fullscreen"] if CASO.endswith("cheia") else []), trabalho,
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    nome_app = "Google Chrome"
elif CASO == "firefox":
    subprocess.Popen([*FIREFOX, trabalho], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    nome_app = "Firefox"
else:
    subprocess.run(["open", "-a", "Safari", trabalho], check=True)
    nome_app = "Safari"
if not esperar(120, lambda: (j := a.janelas.ativa()) is not None and "Planilha" in j.titulo):
    falhar(f"navegador não abriu: {a.janelas.ativa()}")
esperar(4)
id_navegador = a.janelas.ativa().hwnd
print("navegador:", a.janelas.ativa())
if CASO == "chrome-cheia":
    print("em tela cheia:", a.em_tela_cheia)
    if not a.em_tela_cheia:
        falhar("não percebeu a tela cheia")

if CASO == "semfechar":
    a.guardiao.fechar = False
if CASO == "firefox":
    subprocess.Popen([*FIREFOX, "-new-tab", insta], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
else:
    subprocess.run(["open", "-a", nome_app, insta], check=True)
if not esperar(20, lambda: a._tipo_aviso == "guardiao"):
    falhar(f"o guardião não reagiu: {a.janelas.ativa()}")
print("percebeu:", a.janelas.ativa())
diagnostico("aviso")
esperar(3)
foto("aviso")
if not a._aviso.isVisible() or not macos.na_mesa_ativa(a._aviso):
    falhar("o aviso não está visível")

if CASO == "semfechar":
    esperar(8)
    j = a.janelas.ativa()
    if a.resumo.barradas or j is None or "Instagram" not in j.titulo:
        falhar(f"deveria só avisar: {j}")
    print("OK: só avisou")
    os._exit(0)

if not esperar(10, lambda: a.resumo.barradas == 1):
    falhar(f"não fechou: fase={a.guardiao._fase} janela={a.janelas.ativa()}")
esperar(2.5)
foto("depois")
j = a.janelas.ativa()
print("depois de fechar, na frente:", j)
if j is None or j.processo != "textedit":
    falhar("não voltou para o programa de trabalho")
a.encerrar_foco()
if CASO == "firefox":  # "open" esbarraria na pergunta de primeira abertura do macOS
    a.janelas.trazer_para_frente(id_navegador)
else:
    subprocess.run(["open", "-a", nome_app], check=True)
esperar(3)
j = a.janelas.ativa()
print("sobrou no navegador:", j)
if j is None or "Planilha" not in j.titulo:
    falhar("a outra aba deveria continuar aberta")
aplicacao.limpar_recursos()
print("OK")
sys.stdout.flush()
os._exit(0)
