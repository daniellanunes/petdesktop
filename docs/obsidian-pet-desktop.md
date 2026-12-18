---
tags: [projeto, claude, python, windows]
status: mvp
atualizado: 2026-12-17
---

# pet-desktop

> Nota para `Memoria-Unificada/projetos/pet-desktop.md`. Veja também [[INDEX]] e [[claude]].

## Objetivo

Um pet em pixel art que anda pela área de trabalho do **Windows 10/11** usando a
borda superior da barra de tarefas como chão. O primeiro pet é um **gatinho**.
Ele não rouba foco, não aparece no Alt+Tab e é controlado pela bandeja.

## Stack

- **Python 3.12** — iteração rápida; carga mínima (um sprite + timer).
- **PySide6-Essentials** — janela transparente por pixel, `QTimer`, `QSystemTrayIcon`, DPI por monitor.
- **ctypes** (sem `pywin32`) — ~6 chamadas Win32: monitores, DPI, estilos de janela, tela cheia.
- **PyInstaller** `--onedir --windowed` — build que abre rápido e evita falso positivo de antivírus.
- **pytest** — lógica pura (comportamento, movimento, chão, parsing) testável sem GUI.

## Decisões

- [[0001-stack]] — stack acima; descartados Tkinter (sem alfa), pygame (sem janela transparente), Electron/WPF (pesados).
- [[0002-chao-e-coordenadas]] — três decisões-chave:
  - **Chão = `rcWork.bottom`** de cada monitor; não se procura `Shell_TrayWnd`. Barra lateral/topo/oculta ⇒ chão na borda inferior.
  - **Tudo em pixels físicos**: processo Per-Monitor V2 + `QT_ENABLE_HIGHDPI_SCALING=0`; DPI afeta só o zoom inteiro da arte.
  - **Janela atravessável por padrão** (`WS_EX_TRANSPARENT`); interações futuras desligam sob demanda.
- Loop a **30 FPS** com `dt` de `perf_counter`; `apresentar` só move/repinta quando algo muda (meta: <1% CPU parado).
- Novo pet = nova pasta em `assets/<id>/` com PNG + `pet.json`; **zero código**.

## Estrutura

```
src/pet_desktop/
  main.py           # DPI antes do QApplication, mutex instância única, loop
  barra_tarefas.py  # monitores, DPI, chão (Win32/ctypes)  ← revisado
  comportamento.py  # máquina de estados (Python puro)
  movimento.py      # física 1D: andar, cair, quicar, arrastar
  janela.py         # QWidget frameless transparente topmost sem foco
  sprites.py        # carga do pet.json + animação + zoom/espelho
  bandeja.py        # ícone e menu da bandeja
assets/gato/        # gato.json + gato.png (placeholder 32x32/quadro)
tools/gerar_sprites_placeholder.py
tests/              # test_barra_tarefas, test_comportamento, test_movimento
docs/               # ARQUITETURA.md, REVISAO.md, decisoes/
```

## Status

- **MVP entregue** (7 etapas): arquitetura, back-end (barra, comportamento, movimento), front-end (janela, sprites, bandeja, main), QA e documentação.
- `barra_tarefas.py` revisado inteiro com testes (4 bordas, auto-hide, 2 monitores, hot-plug).
- `docs/REVISAO.md` tem **7 achados P1/P2** (gravidade média) e checklist manual de CPU, escala, bordas e dois monitores.
- **Próximo passo**: rodar `python -m pytest`, validar manualmente no Windows real e tratar os achados da revisão.
- **Roadmap**: outros pets, interações entre pets, andar entre monitores, interações de mouse, suporte a Linux/macOS.
