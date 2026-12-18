# Roteiro de teste manual: modo dev

Atualizado em 2026-12-17. Marque `[x]` ao passar. Se falhar, anote o item, o que aconteceu e o trecho de `logs\dev.log`.

## 0. Preparação

- [ ] Rodar `scripts\run_dev.cmd -Testes`.
  **Esperado:** pytest verde, depois "Iniciando: python -m pet_desktop --dev". O gato aparece andando sobre a barra de tarefas.
- [ ] Abrir `logs\dev.log`.
  **Esperado:** as linhas `Modo dev ligado | Python ... | PID ...`, `Atalho global Ctrl+Alt+Q registrado`, `monitores (N): ...`, `chão: pés em y=...` e `estado inicial: ...`. Nenhuma linha `CRITICAL Exceção não tratada`.
- [ ] Rodar `scripts\run_dev.cmd` de novo em outro terminal.
  **Esperado:** sai com código 1 e a mensagem "já está rodando em modo dev". A primeira instância continua normal.
- [ ] Depuração visível (padrão no dev).
  **Esperado:** uma linha vermelha no topo da barra, um retângulo da área clicável justo ao sprite e um rótulo com o estado e o quadro (ex.: `andando 3/8`).

> **Windows 11:** as Configurações não deixam mover a barra para cima, para a esquerda ou para a direita. Use o ExplorerPatcher (estilo de barra do Windows 10 → posição da barra) ou uma VM com Windows 10, e anote o método no resultado. Se `docs/ARQUITETURA.md` definir outro comportamento para os itens 1.2 a 1.4, vale o da arquitetura; registre a divergência.

## 1. Posição da barra de tarefas

- [ ] **1.1 Barra embaixo (padrão).**
  **Esperado:** os pés do gato encostam na linha vermelha (±1 px) por toda a largura do monitor. Ele não entra na barra nem flutua. Log: `borda_barra=inferior (Npx)`, onde N é a altura da barra.
- [ ] **1.2 Barra em cima** (mover com o app aberto).
  **Esperado:** em até ~1 s o log mostra `borda_barra=superior` e um novo `chão:`. O gato passa a andar na base da tela (o chão vira a base da área de trabalho), sem ficar preso no topo nem atrás da barra. A linha vermelha fica rente à base da tela.
- [ ] **1.3 Barra à esquerda.**
  **Esperado:** log `borda_barra=esquerda`. O gato anda na base da tela e não passa por baixo da barra lateral (o limite x do `chão:` começa na borda da barra).
- [ ] **1.4 Barra à direita.**
  **Esperado:** é o mesmo caso de 1.3, espelhado. O gato vira antes de chegar à barra.
- [ ] **1.5 Voltar a barra para baixo.**
  **Esperado:** o gato volta a pisar no topo da barra sem precisar reiniciar o app. O log registra uma única mudança, sem rajada de linhas repetidas.

## 2. Ocultar a barra automaticamente

- [ ] **2.1 Ligar a ocultação** (Configurações → Personalização → Barra de tarefas → Comportamentos).
  **Esperado:** log `borda_barra=nenhuma (oculta/ausente)` ou `inferior (2px)`. O gato desce para a base da tela, e a linha vermelha continua visível (deslocada 2 px para cima).
- [ ] **2.2 Passar o mouse na base para a barra aparecer e sumir algumas vezes.**
  **Esperado:** o gato não pula nem treme, o app não rouba o foco e o log não ganha uma linha por aparição.
- [ ] **2.3 Desligar a ocultação.**
  **Esperado:** o gato volta para o topo da barra em até ~1 s.

## 3. Dois monitores

- [ ] **3.1 Iniciar com dois monitores.**
  **Esperado:** `monitores (2)`, com um deles marcado `[principal]`. O gato anda no principal, sobre a barra.
- [ ] **3.2 Arrastar o gato para o segundo monitor e soltar.**
  **Esperado:** ele cai e pousa no chão do segundo monitor (topo da barra dele ou base da tela, se não houver barra). Aparece um novo `chão:` com o handle do monitor 2.
- [ ] **3.3 Monitores com escalas diferentes** (ex.: 100% e 150%). Arrastar entre eles.
  **Esperado:** ao cruzar, o sprite troca de escala sem ficar borrado e os pés continuam na linha. O log mostra `escala=` do monitor novo.
- [ ] **3.4 Desconectar o monitor onde o gato está** (hot-plug).
  **Esperado:** em até ~2 s ele reaparece no chão do monitor restante, e o log mostra `monitores (1)`. Sem exceção.
- [ ] **3.5 Reconectar.**
  **Esperado:** `monitores (2)` de novo. O app não trava e não duplica janelas.

## 4. Escala de tela (Configurações → Sistema → Tela → Escala)

Para cada escala, teste com o app aberto ao trocar e também abrindo o app já nela.

- [ ] **4.1 Escala de 100%.**
  **Esperado:** log `escala=1.0 dpi=96`. O pixel art fica nítido, os pés ficam na linha (±1 px) e o retângulo clicável fica justo ao sprite.
- [ ] **4.2 Escala de 125%.**
  **Esperado:** log `escala=1.25 dpi=120`. O gato fica proporcionalmente maior e nítido, sem desalinhar da linha vermelha e sem precisar reiniciar.
- [ ] **4.3 Escala de 150%.**
  **Esperado:** log `escala=1.5 dpi=144`. Mesmos critérios de 4.2. O clique no gato acerta o sprite, não uma área deslocada.

## 5. Arrastar e soltar o gato

> Se os cliques atravessarem o gato (modo atravessável), desligue esse modo pela bandeja antes.

- [ ] **5.1 Clicar e mover menos de 5 px.**
  **Esperado:** conta como clique simples, não como arrasto. O gato reage e o log registra a mudança de estado.
- [ ] **5.2 Clicar e arrastar.**
  **Esperado:** o cursor vira a mão fechada e o gato segue o mouse sem atraso visível. O log mostra a transição para o estado de arrasto.
- [ ] **5.3 Soltar no meio da tela.**
  **Esperado:** ele cai e pousa sobre a linha vermelha, e o log mostra arrasto → queda → pouso/andando.
- [ ] **5.4 Soltar abaixo da linha** (sobre a barra).
  **Esperado:** ele é reposicionado no chão e não fica dentro da barra.
- [ ] **5.5 Foco:** com o Bloco de Notas ativo, clicar e arrastar o gato e depois continuar digitando.
  **Esperado:** o texto continua indo para o Bloco de Notas, porque o pet não rouba o foco.
- [ ] **5.6 Clicar na área transparente ao redor do sprite.**
  **Esperado:** o clique atravessa e atinge a janela de trás.

## 6. Menu da bandeja

- [ ] **6.1 Ícone presente** na área de notificação (ou no menu de ícones ocultos).
  **Esperado:** clicar com o botão direito abre o menu, com **Mostrar/ocultar depuração**, **Reiniciar posição** e **Sair**.
- [ ] **6.2 Mostrar/ocultar depuração.**
  **Esperado:** a linha vermelha, o retângulo e o rótulo somem; ao clicar de novo, voltam. O gato continua andando normalmente.
- [ ] **6.3 Reiniciar posição** (com o gato no segundo monitor ou no meio da tela).
  **Esperado:** ele volta ao chão do monitor principal.
- [ ] **6.4 Sair.**
  **Esperado:** o app fecha em até 1 s, o ícone some da bandeja (sem ícone fantasma ao passar o mouse) e o script termina sem a mensagem amarela de erro. O log mostra `Modo dev encerrado.`

## 7. Encerramento por Ctrl+Alt+Q

- [ ] **7.1 Com o foco em outro programa** (Bloco de Notas), pressionar Ctrl+Alt+Q.
  **Esperado:** o app fecha em até 1 s. O log mostra `Ctrl+Alt+Q: encerrando o pet_desktop.` e depois `Modo dev encerrado.` O terminal volta ao prompt.
- [ ] **7.2 Depois de encerrar, pressionar Ctrl+Alt+Q de novo.**
  **Esperado:** nada acontece, porque o atalho foi liberado.
- [ ] **7.3 Reabrir com `scripts\run_dev.cmd`.**
  **Esperado:** abre normalmente, porque o mutex foi liberado. Não aparece "já está rodando".
- [ ] **7.4 Conflito:** com outro programa usando Ctrl+Alt+Q, abrir o app.
  **Esperado:** o log mostra o aviso `Ctrl+Alt+Q indisponível (erro Win32 1409 ...)`, o app funciona e **Sair** na bandeja encerra.

## Registro

| Data | Build do Windows | Monitores / escalas | Itens com falha | Observações |
|---|---|---|---|---|
| | | | | |
