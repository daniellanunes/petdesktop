# 0002 — Chão e coordenadas

**Status:** aceita (2026-12-17)

**Decisão 1 — Chão pela área de trabalho.** O chão é `rcWork.bottom` de cada monitor (`area_trabalho.base`). Não procuramos a janela `Shell_TrayWnd`.
- Funciona em qualquer monitor, inclusive nos secundários.
- Com a barra em outra borda ou em auto-hide, o chão vira a borda inferior do monitor.
- Efeito colateral aceito: outras appbars também alteram o chão.

**Decisão 2 — Tudo em pixels físicos.** O processo é Per-Monitor V2 e `QT_ENABLE_HIGHDPI_SCALING=0`. Win32 e Qt usam a mesma unidade, sem conversão. A escala de DPI afeta apenas o zoom inteiro da arte.

**Decisão 3 — Janela atravessável por padrão** (`WS_EX_TRANSPARENT`). O pet nunca bloqueia cliques. As interações futuras desligam isso sob demanda.

**A validar:** menu da bandeja em DPI alto e troca de monitor com DPI diferente (ver ARQUITETURA §11).
