# Status do ambiente de desenvolvimento

Atualizado em 2026-12-17.

## Como rodar

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_dev.ps1
```

O script verifica o Python 3.11+, cria `.venv`, instala `requirements.txt` + `requirements-dev.txt` (só quando eles mudam) e executa `python -m pet_desktop --dev` com `PYTHONPATH=src`.

## O que o `--dev` liga (`src/pet_desktop/dev.py`)

| Recurso | Onde |
|---|---|
| Log DEBUG no console e em `logs/dev.log` (rotativo, 2 MB × 3), mensagens do Qt e exceções não tratadas | `configurar_log`, `_instalar_handler_qt` |
| Log das mudanças de estado/direção do pet (logger `pet_desktop.dev.estado`) | `instrumentar_comportamento` |
| Log de monitores, chão, borda da barra, escala/DPI e tela cheia, só quando mudam (logger `pet_desktop.dev.barra`) | `instrumentar_barra_tarefas` |
| Ctrl+Alt+Q global encerra o app | `AtalhoGlobal` |
| Instância única no modo dev (mutex `Local\pet-desktop.dev`) | `adquirir_instancia_unica` |
| `dev_mode` para a interface | `from pet_desktop import dev` → `dev.dev_mode` / `dev.em_modo_dev()`; env `PET_DESKTOP_DEV=1` |

## Arquivos pedidos na etapa 1

| Arquivo | Situação |
|---|---|
| `docs/ARQUITETURA.md` | Lido. |
| `requirements.txt` | Lido. Ainda contém `pytest` e `pyinstaller`. |
| `pyproject.toml` | **Não existe.** Por isso o script define `PYTHONPATH=src`. |
| `src/pet_desktop/__main__.py` | **Não existia.** Foi criado nesta etapa. |
| `src/pet_desktop/app.py` | **Não existe.** O ponto de entrada é `main.py` (ARQUITETURA §4.7). |
| `src/pet_desktop/main.py` | Existe, mas o conteúdo não veio nesta etapa, então **não foi alterado**. O `--dev` é tratado em `__main__.py`, que chama `main.main()`. |

## Decisões e pendências

- **Instrumentação por envoltório.** `dev.py` envolve, em tempo de execução, os métodos públicos de `Comportamento` e as funções `listar_monitores`, `obter_chao`, `tela_cheia_ativa` e `VigiaChao.reconsultar`. Isso acontece antes de importar `main`, e nenhum módulo do domínio foi modificado. Um nome ausente é ignorado com log DEBUG.
- **Borda da barra.** É inferida pelo maior recuo entre `rcMonitor` e `rcWork`. Com auto-hide, o resíduo de poucos px aparece como "inferior (Npx)". O valor real de `SHAppBarMessage` ainda não entra no log.
- **Thread auxiliar do atalho.** É uma exceção à §3 (um único thread) e vale só no modo dev. O thread não toca em Qt; apenas agenda `QCoreApplication.quit` via `QueuedConnection`.
- **Mutex do dev.** O nome é separado do mutex de `main()`, para não bloquear a própria instância. Uma segunda instância dev sai com código 1 e mensagem clara, não em silêncio.
- **Win32 fora de `barra_tarefas.py`/`janela.py`.** Existe em `dev.py`, mas só é carregado com `--dev`.
- **Já existe `scripts/dev.ps1`**, que não foi revisado nesta etapa. Avaliar se ele duplica `run_dev.ps1` e remover um deles.
- **Fora de `src/pet_desktop/`:** não há `__init__.py` no pacote. Ele funciona como namespace package, mas a §2 da arquitetura prevê o arquivo.
- **Sobra de backup:** `src/pet_desktop/janela.py.bak` pode ser removido.
- **Sugestão:** mover `pytest`/`pyinstaller` de `requirements.txt` para `requirements-dev.txt`.
