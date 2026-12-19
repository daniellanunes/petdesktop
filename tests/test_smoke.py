"""Smoke test do modo dev: ``python -m pet_desktop --dev`` sem tela (QPA offscreen).

O que é verificado:
- ``executar(["--dev"])`` sobe o app e entra no loop de eventos;
- existe ao menos uma ``JanelaPet`` com ``dev_mode`` ligado;
- o app é encerrado por timer: inspeção em 1 s e vigia em 3 s;
- nenhuma exceção não tratada ou ERROR de ``pet_desktop.*`` durante a execução.

Isolamento: o mutex de instância única e o atalho global Ctrl+Alt+Q são
substituídos por versões falsas. Assim o teste roda mesmo com o app aberto em
outra janela e não rouba o atalho. O log vai para ``tmp_path``, não para
``logs/dev.log``.

Contrato exigido de ``pet_desktop.main.main()``:
- reaproveitar ``QApplication.instance()`` quando ela já existir;
- não abortar quando a bandeja do sistema não estiver disponível (offscreen).
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

# Precisa estar definido antes de o pytest-qt criar a QApplication. A coleta
# importa todos os módulos de teste antes de rodar qualquer um.
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

pytestmark = pytest.mark.skipif(
    sys.platform not in ("win32", "darwin"), reason="pet_desktop roda só no Windows e no macOS"
)

TEMPO_INSPECAO_MS = 1000
TEMPO_LIMITE_MS = 3000
# Folga para importação, montagem das janelas e encerramento fora do loop de eventos.
MARGEM_S = 2.0


@pytest.fixture
def ambiente_dev(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Prepara ``dev.ativar()`` sem efeitos globais e desfaz tudo ao final."""
    from pet_desktop import dev

    monkeypatch.setattr(sys, "argv", ["pet_desktop"])
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    # setenv registra o estado original; ativar() sobrescreve com "1" e o undo restaura.
    monkeypatch.setenv("PET_DESKTOP_DEV", "0")
    monkeypatch.setattr(dev, "dev_mode", False)
    monkeypatch.setattr(dev, "_sessao", None)
    monkeypatch.setattr(dev, "_pasta_logs", lambda: tmp_path / "logs")
    monkeypatch.setattr(dev, "adquirir_instancia_unica", lambda nome=dev.NOME_MUTEX: 0)
    monkeypatch.setattr(dev.AtalhoGlobal, "iniciar", lambda self, timeout=2.0: False)

    raiz = logging.getLogger()
    handlers_antes = list(raiz.handlers)
    nivel_antes = raiz.level

    yield dev

    for handler in list(raiz.handlers):
        if handler in handlers_antes or type(handler).__module__.startswith("_pytest"):
            continue
        raiz.removeHandler(handler)
        handler.close()
    raiz.setLevel(nivel_antes)
    try:
        from PySide6.QtCore import qInstallMessageHandler

        qInstallMessageHandler(None)
    except Exception:  # pragma: no cover - só limpeza
        pass


def _timer(ms: int, slot) -> QTimer:
    timer = QTimer()
    timer.setSingleShot(True)
    timer.setInterval(ms)
    timer.timeout.connect(slot)
    timer.start()
    return timer


def test_app_dev_cria_janela_do_pet_e_encerra_por_timer(qapp, ambiente_dev, caplog):
    if qapp.platformName() != "offscreen":
        pytest.skip(f"QApplication já criada com a plataforma '{qapp.platformName()}', não 'offscreen'.")

    from pet_desktop.__main__ import executar
    from pet_desktop.janela import JanelaPet

    caplog.set_level(logging.DEBUG)
    achado: dict[str, object] = {}
    inicio = time.monotonic()

    def inspecionar() -> None:
        janelas = [w for w in QApplication.topLevelWidgets() if isinstance(w, JanelaPet)]
        achado["janelas"] = len(janelas)
        achado["dev_mode"] = [j.dev_mode for j in janelas]
        achado["visiveis"] = [j.isVisible() for j in janelas]
        achado["t_inspecao"] = time.monotonic() - inicio
        QApplication.quit()

    def vigia() -> None:
        achado["vigia_disparou"] = True
        QApplication.quit()

    timers = [_timer(TEMPO_INSPECAO_MS, inspecionar), _timer(TEMPO_LIMITE_MS, vigia)]
    try:
        try:
            codigo = executar(["--dev"])
        except SystemExit as saida:  # main() pode chamar sys.exit(app.exec())
            codigo = saida.code if isinstance(saida.code, int) else (0 if saida.code is None else 1)
    finally:
        for timer in timers:
            timer.stop()
    duracao = time.monotonic() - inicio

    erros = [
        f"{r.name}: {r.getMessage()}"
        for r in caplog.records
        if r.levelno >= logging.ERROR and r.name.startswith("pet_desktop")
    ]

    assert "janelas" in achado, (
        f"O timer de inspeção não rodou: main() não entrou no loop de eventos da QApplication "
        f"existente (código {codigo}, {duracao:.1f}s). Erros: {erros or 'nenhum'}"
    )
    assert achado["janelas"] >= 1, f"Nenhuma JanelaPet criada. Erros: {erros or 'nenhum'}"
    assert all(achado["dev_mode"]), f"JanelaPet sem dev_mode em --dev: {achado['dev_mode']}"
    assert not erros, f"Erros registrados durante a execução: {erros}"
    assert codigo == 0, f"executar(['--dev']) retornou {codigo}"
    assert duracao < TEMPO_LIMITE_MS / 1000 + MARGEM_S, (
        f"O app levou {duracao:.1f}s; deveria encerrar em até {TEMPO_LIMITE_MS / 1000:.0f}s após subir."
    )


def test_segunda_instancia_dev_sai_com_codigo_1_sem_abrir_o_app(ambiente_dev, monkeypatch):
    dev = ambiente_dev

    def ja_existe(nome: str = dev.NOME_MUTEX) -> int:
        raise dev.JaEmExecucaoError("O pet_desktop já está rodando em modo dev.")

    monkeypatch.setattr(dev, "adquirir_instancia_unica", ja_existe)

    import pet_desktop.main as modulo_main

    monkeypatch.setattr(
        modulo_main, "main", lambda: pytest.fail("main() não deveria rodar com outra instância dev ativa")
    )

    from pet_desktop.__main__ import executar

    assert executar(["--dev"]) == 1
