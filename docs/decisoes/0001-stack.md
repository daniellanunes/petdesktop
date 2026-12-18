# 0001 — Stack

**Status:** aceita (2026-12-17)

**Decisão:** Python 3.12 + **PySide6-Essentials** + `ctypes` para Win32 + PyInstaller (`--onedir`).

**Motivos:**
- O Qt entrega janela transparente por pixel, timer, bandeja e DPI por monitor sem código extra.
- O pacote *Essentials* dispensa módulos que não usamos e reduz o tamanho do build.
- `ctypes` cobre as poucas chamadas Win32 necessárias, então `pywin32` não entra.
- `--onedir` abre mais rápido e causa menos falso positivo de antivírus que `--onefile`.

**Descartadas:**
- Tkinter: sem alfa por pixel.
- pygame: sem janela transparente nativa.
- Electron/Tauri: pesados para um sprite.
- C#/WPF: outra toolchain.

**Consequências:** somente Windows. Executável com dezenas de MB. Meta de < 1% de CPU parado.
