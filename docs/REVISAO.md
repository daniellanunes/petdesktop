# Revisão — etapa 6

## 0. Escopo efetivamente revisado

| Arquivo | Situação |
|---|---|
| `docs/ARQUITETURA.md`, ADRs 0001/0002, `requirements.txt` | revisados |
| `src/pet_desktop/barra_tarefas.py` | revisado completo |
| `src/pet_desktop/comportamento.py` | recebido **truncado** (até `_validar_transicoes`); revisado só o trecho visível |
| `movimento.py`, `janela.py`, `sprites.py`, `bandeja.py`, `main.py` | **não recebidos**: não revisados |

Bugs, vazamentos, gasto de CPU e tratamento de DPI na janela, nos sprites, na bandeja e no loop **não foram avaliados**. Nenhum problema foi registrado para esses arquivos. A §3 lista o que conferir neles. Referências usam o nome do símbolo porque os arquivos chegaram sem numeração de linha.

## 1. Problemas encontrados (ordem de gravidade)

### P1 — Média: `pet.json` × `gato.json` pode esvaziar o teste de pets
- **Onde:** ARQUITETURA §2, §8 e §9.5 falam em `assets/gato/pet.json` e em um `test_sprites.py` parametrizado sobre `assets/*/pet.json`. A etapa 4 entregou `assets/gato/gato.json`.
- **Falha:** um glob de `pet.json` não acha nada. O pytest gera o caso como *skipped* ("empty parameter set") e a suíte passa mesmo com o pet quebrado.
- **Correção:** parametrizar `test_sprites.py` pela mesma função que o app usa (`listar_pets(pasta_assets())`) e garantir `assert len(pets) >= 1`. Atualizar §8/§9 para a regra real (`pet.json` ou `<id>.json`).

### P2 — Média (depende de `main.py`): `VigiaChao.reconsultar()` perde checagens com timer de 1 s
- **Onde:** `barra_tarefas.py`, `VigiaChao.reconsultar`: `self._proxima_consulta = agora + self._intervalo`.
- **Falha:** se o `main` chamar `reconsultar()` sem `forcar=True` a partir de um `QTimer` de 1000 ms, o `CoarseTimer` padrão do Qt tolera ±5 %. Um disparo em 0,95–0,99 s fica abaixo do prazo e devolve `None`, e o período real vira ~2 s, oscilando.
- **Correção:** a partir de um timer próprio, chamar `reconsultar(forcar=True)`. Se a chamada for a cada tick, aceitar uma folga: `if not forcar and agora + 0.05 < self._proxima_consulta`.

### P3 — Baixa: meta de CPU inconsistente
- ARQUITETURA §1 e ADR 0001 pedem **< 1 %**. Esta etapa pede **< 2 %**.
- **Correção:** fixar um número só e o método de medição da §4.1 abaixo. Sugestão: < 1 % por núcleo lógico normalizado, que é o `% Processor Time` dividido pelos núcleos.

### P4 — Baixa: ARQUITETURA §4.2/§4.3 desatualizada em relação ao código
- `Estado` hoje inclui `CORRENDO`, `CAINDO` e `ARRASTADO`.
- `fator_vx` deixou de ser `int` (-1/0/1): `FATORES_VELOCIDADE_PADRAO[CORRENDO] = 2.0`.
- `Movimento` ganhou `caindo`, `pousou`, `agarrar`, `arrastar_para`, `soltar` e `definir_chao(teto=, cair=)`.
- **Correção:** atualizar §4.2/§4.3 para que os testes de contrato e o código falem a mesma língua.

### P5 — Baixa: `Mudanca.monitor_mudou` compara só `handle`
- **Onde:** `barra_tarefas.py`, `Mudanca.monitor_mudou`.
- **Falha:** depois de uma reconfiguração de vídeo, o Windows pode trocar os `HMONITOR`. `_reencontrar` acha o mesmo monitor pelo `nome`, mas a mudança sai como "monitor mudou". Se o `main` reposicionar o pet nesse caso, ele pula sem motivo. O caso está documentado em `test_reencontra_pelo_nome_quando_o_handle_muda`.
- **Correção:** `monitor_mudou = (a.nome != b.nome) if a.nome and b.nome else (a.handle != b.handle)`.

### P6 — Baixa (risco a validar): polling da barra no thread da GUI
- Cada reconsulta chama `EnumDisplayMonitors`, depois `GetMonitorInfoW` e `GetDpiForMonitor` para cada monitor, e ainda 2× `SHAppBarMessage`, que é atendido pelo Explorer. O custo de CPU é desprezível. Não medi se a chamada demora enquanto o Explorer reinicia ou trava. Se demorar, o tick do pet congela junto.
- **Correção sugerida:** reagir a eventos via `nativeEventFilter`: `WM_SETTINGCHANGE` com `SPI_SETWORKAREA`, `WM_DISPLAYCHANGE`, `WM_DPICHANGED` e a mensagem registrada `TaskbarCreated`. O polling fica como rede de segurança, a cada 5 s.

### P7 — Baixa: `src/pet_desktop/__init__.py` e `pytest.ini` não constam nas entregas
- Sem `__init__.py`, `pet_desktop` funciona como *namespace package*. Mesmo assim, convém conferir o PyInstaller e o `python -m pet_desktop.main`.
- O `pytest.ini` (com `pythonpath = src`) foi criado nesta etapa.

## 2. Testes entregues

| Arquivo | Cobre | Base |
|---|---|---|
| `tests/test_barra_tarefas.py` | `calcular_chao`/área útil nas 4 bordas, ocultação (resíduo 1–8 px, outra appbar, Win11), escala 100/125/150 %, `VigiaChao` (intervalo, falha, hot-plug, nome, escala), Win32 simulada: 4 bordas, auto-hide, `uEdge` inválido, sem barra, monitor de emergência, 2 monitores (acima, à esquerda com coordenadas negativas, vão entre eles, sem flag de principal), `tela_cheia_ativa` | código real |
| `tests/test_comportamento.py` | `indice_quadro`, validação do perfil, prazo, pesos, peso 0, sentado→dormindo, dt inválido/enorme, inversão na borda, sorteio de direção, agarrar/soltar/cair/pousar | contrato |
| `tests/test_movimento.py` | y pelo chão, limites, viradas nas bordas (integrado com `Comportamento`), independência de FPS, redimensionar, queda com aceleração, pouso sem atravessar, dt grande sem tunelar, chão que sobe, arrasto | contrato |

Rodar com `python -m pytest`. O `-ra` já está no `pytest.ini`. **Todo SKIP com "API do contrato ausente" indica divergência entre código e documentação.** Nesse caso, corrija um dos dois. Não ignore.

Os testes com Win32 simulada rodam só no Windows, porque dependem das estruturas de `wintypes`.

## 3. O que conferir nos arquivos não recebidos

Lista de verificação. Nenhum item abaixo é defeito confirmado.

- **main.py:**
  - `QT_QPA_PLATFORM=windows:dpiawareness=2` e `QT_ENABLE_HIGHDPI_SCALING=0` definidos antes de importar ou criar o `QApplication`.
  - `VigiaChao` criado depois do `QApplication`.
  - Timer principal **parado** quando o pet está pausado, oculto ou em tela cheia.
  - `dt` limitado a 0,1 s.
  - O handle do mutex guardado durante toda a vida do processo.
- **janela.py:**
  - `apresentar` só chama `move`/`update` quando algo muda.
  - `WM_NCHITTEST` consulta um `QImage` em cache e não faz `grab()` por mensagem.
  - `manter_no_topo` roda a cada ~5 s, não por tick.
  - `nativeEvent` devolve a tupla esperada pelo PySide6.
  - Comportamento com `WM_DPICHANGED` (risco §11.1).
- **sprites.py:**
  - O cache de `QPixmap` é limpo em `redimensionar`, sem crescer a cada troca de DPI.
  - Nenhuma conversão `QImage→QPixmap` acontece por tick.
- **bandeja.py:**
  - Referências mantidas para o `QMenu`/`QAction`, para o GC não coletar.
  - O valor em `Run` usa o caminho do executável congelado (`sys.frozen`) e vem entre aspas.
- **movimento.py:** limitar a velocidade herdada do arrasto, para o pet não sair voando com um `arrastar_para` grande em poucos µs.

## 4. Checklist de teste manual

### 4.1 CPU e memória
- [ ] Pet parado/sentado/dormindo por 2 min: `Get-Counter '\Process(python*)\% Processor Time' -SampleInterval 1 -MaxSamples 60` (no build use `pet-desktop`). Divida pela quantidade de núcleos lógicos (`$env:NUMBER_OF_PROCESSORS`). Média abaixo da meta (P3).
- [ ] Pet andando: anotar a média.
- [ ] Pausado e em tela cheia: perto de 0 %.
- [ ] RAM (Working Set) < 100 MB, estável depois de 30 min e de 20 trocas de DPI/monitor.

### 4.2 Escala (repetir em 100 %, 125 % e 150 %)
- [ ] Patas encostam exatamente no topo da barra, sem vão nem sobreposição.
- [ ] Pixel art nítido (zoom inteiro) e velocidade proporcional ao tamanho.
- [ ] Trocar a escala com o app aberto: o pet se ajusta em até ~1 s, sem tremer.
- [ ] Menu da bandeja legível (risco §11.2).

### 4.3 Posição da barra
O Windows 11 só aceita a barra embaixo nas Configurações. Teste lateral e superior em uma VM com Windows 10 ou com ExplorerPatcher.
- [ ] **Inferior:** anda sobre a barra e vira nas bordas da tela.
- [ ] **Superior:** chão na borda inferior do monitor.
- [ ] **Esquerda/Direita:** chão na borda inferior e não entra na faixa da barra.
- [ ] Mudar a barra de lugar com o app aberto: o pet se reposiciona sozinho.
- [ ] **Ocultação automática:** chão na borda do monitor. A barra aparece por cima do pet ao passar o mouse (§11.4). Ligar e desligar com o app aberto.
- [ ] Menu Iniciar ou central de notificações abertos e fechados: o pet continua visível e por cima (§11.3).
- [ ] `taskkill /f /im explorer.exe` seguido de `start explorer`: o pet não trava e volta ao chão certo.

### 4.4 Dois monitores
- [ ] Mesmo DPI, secundário à direita: o pet fica no principal (MVP) e o chão está correto.
- [ ] DPI diferente (100 % + 150 %): trocar qual é o principal com o app aberto.
- [ ] Secundário à **esquerda** (coordenadas negativas) e **acima/abaixo** do principal.
- [ ] Barra de tarefas "em todos os monitores" ligada e desligada.
- [ ] Desconectar o monitor em que o pet está (hot-plug): ele volta para o principal sem sumir.
- [ ] Reconectar: nenhum salto estranho (P5).
- [ ] Suspender e retomar: sem salto de posição (dt limitado).

### 4.5 Geral
- [ ] O pet não rouba foco ao aparecer, ao clicar nele nem ao arrastá-lo.
- [ ] Não aparece no Alt+Tab nem na barra.
- [ ] Vídeo em tela cheia ou jogo: o pet some e volta ao sair.
- [ ] Segunda instância sai em silêncio.
