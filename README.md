<p align="center">
  <img src="docs/midia/banner.png" alt="pet-desktop: bichinhos em pixel art andando em cima da barra de tarefas" width="100%">
</p>

<p align="center">
  <b>Um bichinho de estimação em pixel art que mora na sua área de trabalho do Windows e do Mac.</b><br>
  Ele usa a barra de tarefas (ou o Dock, no Mac) como chão: anda, senta, dorme, gosta de carinho e corre atrás da bolinha que você joga com o mouse.
</p>

<p align="center">
  <a href="https://github.com/daniellanunes/petdesktop/releases/latest"><b>⬇️ Baixar para Windows</b></a>
  &nbsp;·&nbsp;
  <a href="#como-usar">Como usar</a>
  &nbsp;·&nbsp;
  <a href="#rodando-a-partir-do-código">Rodar pelo código</a>
</p>

---

<p align="center">
  <img src="docs/midia/demo.gif" alt="Salsichinha e labrador passeando, gatinho recebendo carinho e siamês dormindo" width="760">
</p>

## O que ele faz

- 🐾 **Anda em cima da barra de tarefas**, sempre por cima das janelas, sem roubar o foco e sem aparecer no Alt+Tab.
- 🐶🐱🐰⚡ **200 pets para escolher:** 50 bichinhos (gatos, cachorros, coelhos, hamsters, porquinhos-da-índia, capivaras, patos, papagaio, araras, calopsitas, jabutis e raposas) + os **150 primeiros Pokémon** (`#001 Bulbasaur` a `#150 Mewtwo`), cada um com seu som e seu poder característico.
- ⚡ **Poderes e batalha amigável:** use o poder do Pokémon pelo menu, veja ele soltar um poderzinho sozinho na barra de tarefas e assista a batalhas amigáveis quando há dois Pokémon na tela.
- 🎯 **Ajuda você a focar:** ciclos de foco e pausa, com o tempo aparecendo em cima do pet.
- 🛡️ **Pet guardião:** abriu o Instagram no meio do foco? Ele corre até a janela, avisa, fecha a aba e traz você de volta ao trabalho.
- 💧 **Lembretes com som:** beber água, alongar ou o que você escrever, por intervalo, horário ou uma vez só.
- 🖱️ **Carinho com o mouse:** deixe o cursor parado em cima dele. Ele senta, fecha os olhos e solta coraçõezinhos. Se o carinho durar bastante, ele pega no sono.
- 🎾 **Brincar de verdade:** o brinquedo fica na sua mão e você joga arrastando o mouse. O cachorro busca a bolinha e traz de volta.
- 🐕‍🦺🐈 **Vários pets ao mesmo tempo (até 6):** eles brincam entre si sozinhos de vez em quando: se cumprimentam, brincam de pega-pega (o gato sempre foge do cachorro!), fazem lutinha de brincadeira, e quem está acordado deita do lado de quem está dormindo.
- 🖥️ **Vários monitores:** escolha em qual tela o pet vai morar. Ele lembra da escolha na próxima vez.
- ✋ **Pegar no colo:** arraste o pet com o mouse. Se soltar no alto, ele cai até a barra.
- 💤 **Vida própria:** ele alterna sozinho entre ficar parado, andar, sentar e dormir.
- 🎮 **Some em tela cheia:** se você estiver num jogo ou vendo um vídeo, ele se esconde e depois volta.

## Download

1. Vá em **[Releases](https://github.com/daniellanunes/petdesktop/releases/latest)** e baixe o arquivo `pet-desktop-v...-windows.zip` da versão mais recente.
2. Extraia o zip em qualquer pasta.
3. Abra `pet-desktop\pet-desktop.exe`.

Não precisa instalar nada, nem Python. O Windows pode mostrar o aviso **"O Windows protegeu o computador"**, porque o executável não tem assinatura digital: clique em **Mais informações → Executar assim mesmo**.

> Requer **Windows 10 ou 11** (64 bits).

### macOS

1. Baixe o instalador `pet-desktop-v...-macos.dmg` em **[Releases](https://github.com/daniellanunes/petdesktop/releases)** (ou gere o seu, veja [Gerando o app para Mac](#gerando-o-app-para-mac)).
2. Abra o `.dmg` e arraste **Pet Desktop** para a pasta **Aplicativos**.
3. Na primeira vez, o macOS avisa que o app não é de um desenvolvedor identificado (ele não é assinado pela Apple). Vá em **Ajustes do Sistema → Privacidade e Segurança** e clique em **Abrir Mesmo Assim** (em versões mais antigas do macOS, basta **botão direito → Abrir**).

O pet não aparece no Dock: o menu fica no ícone da **barra de menus**, lá em cima, perto do relógio.

**Permissão para o pet guardião:** no primeiro foco, o macOS pede para ligar o Pet Desktop em **Ajustes do Sistema → Privacidade e Segurança → Acessibilidade**. É o que deixa o pet ver o título da janela ativa e fechar a aba. Sem ela, foco, lembretes e sons funcionam; só o guardião não age. Depois de instalar uma versão nova, pode ser preciso remover o Pet Desktop dessa lista e permitir de novo.

> Requer **macOS 12 ou mais novo**. O app é para Intel; em Mac com Apple Silicon (M1, M2...) ele roda pelo Rosetta 2, que o macOS oferece instalar na primeira vez.

## Como usar

Tudo fica no menu: clique com o **botão direito no pet** ou no **ícone da bandeja**, ao lado do relógio (no Mac, na barra de menus).

<p align="center">
  <img src="docs/midia/menu.png" alt="Menu do pet: Trocar pet > Cachorro > Salsichinha > cores" width="600">
</p>

| Item do menu | O que faz |
|---|---|
| **Foco** | Começa, para, pula ou encerra um ciclo de foco e pausa. |
| **Configurar foco e lembretes…** | Tempos, lembretes, lista de distrações, sons e o resumo de hoje. |
| **Usar poder** | Dispara o golpe assinatura do Pokémon (com efeito visual e som próprio). |
| **Brincar** | Bolinha, ossinho e petisco para cachorros; novelo, cordinha, laser e peixinho para gatos; e "Chamar aqui". |
| **Ocultar pet / Pausar** | Esconde o pet ou congela ele no lugar. |
| **Velocidade** | Lenta, normal, rápida ou turbo. |
| **Tela** | Lista os monitores conectados; escolha onde o pet vai ficar. |
| **Trocar pet** | **Animal ▸ Raça ▸ Cor.** A troca é na hora e o pet continua no mesmo lugar. |
| **Adicionar pet** | Põe mais um pet na tela (até 6), também por **Animal ▸ Raça ▸ Cor**. |
| **Pokédex (150 Pokémon)…** | Janela pesquisável por número, nome, tipo ou poder, com prévia de som e sprite. |
| **Brincar juntos** | O pet chama o vizinho mais perto para brincar (ou batalhar, se forem dois Pokémon). |
| **Remover este pet** | Tira o pet da tela (sempre fica pelo menos um). |
| **Ignorar cliques** | O mouse passa "através" do pet (bom para não atrapalhar o trabalho). |
| **Iniciar com o Windows / com o Mac** | Abre o pet sozinho quando você liga o computador (no Mac, cria um LaunchAgent em `~/Library/LaunchAgents`). |
| **Verificar atualização** | Confere se saiu versão nova no GitHub e oferece abrir a página de download. |

Com mais de um pet, o menu mostra no topo o nome do pet a que ele se refere: é o último em que você clicou com o botão direito. Velocidade, pausa, ocultar e ignorar cliques valem para todos.

### Foco, lembretes e pet guardião

<p align="center">
  <img src="docs/midia/guardiao.png" alt="O pet avisa: Ei! Bora focar! Vou fechar: Instagram em 2, com os botões É trabalho e Deixa 5 min" width="270">
</p>

Em **Foco ▸ Começar**, o pet fica quietinho e mostra o tempo que falta. O padrão é 25 min de foco e 5 de pausa, com uma pausa de 15 a cada 4 focos.

**Se você abrir uma distração durante o foco**, ele corre até a janela, reclama e conta 5 segundos (insistindo, a contagem diminui). Depois fecha a aba e volta para o programa em que você estava. **É trabalho** libera aquele site até o fim do foco; **Deixa 5 min** libera por 5 minutos. Na pausa e fora do foco, ele não fecha nada.

- A lista começa com Instagram, TikTok, Facebook, X, YouTube e Netflix. Dá para desligar, adicionar outros sites ou programas, ou escolher **Só avisar**.
- No navegador, só a aba é fechada. Se ela for a única aberta, a janela fecha junto. **Um texto não enviado na aba se perde.**
- O site é reconhecido pelo título da janela ativa, então pode haver engano. A contagem existe para você cancelar.
- **Privacidade:** o nome do programa e o título da janela ativa são lidos só durante o foco. Não são gravados nem enviados; o resumo guarda apenas contagens, no seu PC.

**Lembretes:** o de água já vem ligado, a cada 60 min. Na hora, o pet faz um som e mostra o balão com **Feito** e **Adiar 10 min**. Durante o foco, os comuns esperam a pausa; os marcados como importantes avisam na hora. Com um programa em tela cheia, sai só uma notificação sem som, e o balão aparece quando você sair dela.

No **Mac**, com um app em tela cheia os pets não aparecem, mas o aviso do guardião aparece por cima dele.

### Interações com o mouse

| Você faz | O pet faz |
|---|---|
| Deixa o mouse parado em cima dele | Senta, fecha os olhos e pede mais carinho ("prrr ♥", "au! ♥"). Com carinho bastante, ele dorme. |
| Um clique | Para e fala com você: mia, late, grasna, assobia… |
| Clique duplo | Sai correndo (ou acorda, se estiver dormindo). |
| Arrasta | Pega o pet no colo. Ao soltar, ele cai até a barra de tarefas. |

### Brincar com o mouse

<p align="center">
  <img src="docs/midia/brincar.gif" alt="A bolinha sai da mão (cursor), o cachorro busca e traz de volta" width="760">
</p>

1. No menu, escolha **Brincar ▸ Jogar bolinha** (ou ossinho, novelo, petisco, peixinho).
2. O brinquedo **gruda no cursor**, e o pet fica olhando, animado.
3. **Segure o botão esquerdo, arraste e solte.** O brinquedo sai na direção e com a força do seu movimento. Um clique sem arrastar só deixa ele cair.
4. Com a **bolinha**, o cachorro busca, traz até o seu mouse e a bola volta para a sua mão: é só jogar de novo. O **ossinho** ele fica roendo, e o **petisco** ele come.
5. **Botão direito** encerra a brincadeira.

Enquanto o brinquedo está na mão, o clique não vai para a área de trabalho nem para outra janela.

## Os pets

Cada raça tem formato e tamanho próprios (o salsichinha é comprido e baixinho, o labrador e o Maine Coon são grandões, o pinscher é pequenininho), e cada cor é uma variação da raça.

<p align="center">
  <img src="docs/midia/racas.png" alt="Tabela com todos os bichos, raças e cores" width="820">
</p>

Todos têm as mesmas animações:

<p align="center">
  <img src="docs/midia/animacoes.png" alt="Animações: parado, andando, sentado, dormindo, carinho, no colo e caindo" width="820">
</p>

## Rodando a partir do código

Requisitos: **Windows 10/11** e **Python 3.11 ou mais novo**.

```powershell
git clone https://github.com/daniellanunes/petdesktop.git
cd petdesktop
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:PYTHONPATH = "src"
.\.venv\Scripts\python -m pet_desktop
```

Ou, de uma vez (cria a `.venv`, instala as dependências e abre em modo de desenvolvimento):

```powershell
.\scripts\run_dev.cmd
```

O **modo dev** (`python -m pet_desktop --dev`) mostra logs detalhados (em `logs/dev.log`), uma camada visual de depuração (linha do chão, área clicável, estado da animação) e liga o atalho **Ctrl+Alt+Q** para fechar. Roteiro de teste manual: [docs/TESTE-DEV.md](docs/TESTE-DEV.md).

No **macOS** (Python 3.11 ou mais novo):

```bash
git clone https://github.com/daniellanunes/petdesktop.git
cd petdesktop
./scripts/run_dev.sh          # cria a .venv, instala e abre em modo dev
# ou, sem modo dev:
PYTHONPATH=src .venv/bin/python -m pet_desktop
```

No Mac o atalho **Ctrl+Alt+Q** não existe (um atalho global pediria permissão de Acessibilidade): para fechar, use **Sair** no menu.

### Testes

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
```

### Gerando o executável

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build.ps1 -Versao 1.3.0
```

O resultado fica em `dist\pet-desktop\pet-desktop.exe`, e o zip do release em `dist\pet-desktop-v1.3.0-windows.zip` (PyInstaller `--onedir`, que abre mais rápido e gera menos alarme falso de antivírus que `--onefile`).

### Gerando o app para Mac

```bash
./scripts/build_macos.sh 1.3.0
```

O resultado fica em `dist/Pet Desktop.app`, com o instalador em `dist/pet-desktop-v1.3.0-macos.dmg` e o zip em `dist/pet-desktop-v1.3.0-macos.zip`. O script marca o app como `LSUIElement` (sem ícone no Dock) e o assina ad-hoc. O app gerado roda na arquitetura do Python usado no build (Intel ou Apple Silicon).

O número passado em `-Versao` (ou para `build_macos.sh`) precisa ser igual ao `VERSAO` de `src/pet_desktop/atualizacao.py`: é com ele que o app compara as versões em "Verificar atualização".

## Criando e editando pets

Os sprites são gerados por código, em pixel art 32×32, sem depender de nenhum programa de desenho:

| Script | O que gera |
|---|---|
| `tools/gerar_sprites_placeholder.py` | Gatos e cachorros por **raça** (formato) × **cor** (paleta). Para criar uma cor nova, basta uma linha em `VARIANTES`. |
| `tools/gerar_pinscher.py` | O pinscher, derivado do desenho da Capitu. |
| `tools/gerar_capitu.py` | A Capitu, uma cachorrinha desenhada à parte. |
| `tools/gerar_bichos.py` | Coelhos, hamsters, porquinhos-da-índia, capivaras, patos, aves, jabutis e raposas. |
| `tools/gerar_pokemons.py` | Os 150 primeiros Pokémon (sprites animados + cries `.wav` + poderes). |
| `tools/gerar_sons.py` | Os sons dos pets e os sininhos. |
| `tools/gerar_midia_readme.py` | As imagens e os GIFs deste README. |

Cada pet é uma pasta em `assets/<id>/` com a folha de sprites (`<id>.png`) e um JSON que diz o nome, a espécie, a raça e a cor (é isso que monta o menu), o tamanho do quadro, o zoom, a velocidade, a "voz" (`miau`, `au`), as animações (linha, quadros, fps) e as regras de comportamento (quanto tempo fica em cada estado e para qual estado vai depois). Qualquer pasta válida em `assets/` aparece sozinha no menu.

## Como funciona por dentro

- **Python 3.12 + PySide6 (Qt)**: janela transparente por pixel, sempre no topo, sem foco e fora da barra de tarefas.
- **Win32 via `ctypes`**: monitores, DPI por monitor, posição da barra de tarefas e detecção de tela cheia.
- **macOS**: monitores e Dock pelo `QScreen` do Qt (a área útil já desconta a barra de menus e o Dock); nível da janela, Spaces e "ignorar cliques" via runtime do Objective-C com `ctypes` (`macos.py`), sem PyObjC. Apps em tela cheia ganham um Space próprio, onde o pet não aparece.
- **O chão** é a borda de cima da área útil de cada monitor (`rcWork`). Se a barra estiver na lateral ou oculta, o pet anda na borda de baixo da tela.
- **Tudo em pixels físicos** (Per-Monitor DPI v2): o pixel art fica nítido em qualquer escala.
- A lógica (comportamento, física, brincadeiras) é Python puro e tem testes automatizados. Detalhes em [docs/ARQUITETURA.md](docs/ARQUITETURA.md).

```
src/pet_desktop/
  main.py             orquestra tudo (loop, carinho, telas, brincadeiras)
  comportamento.py    máquina de estados: parado, andando, sentado, dormindo...
  movimento.py        posição, física da queda e arrasto
  barra_tarefas.py    monitores, DPI e o "chão"
  sprites.py          carrega os pets (JSON + PNG) e anima os quadros
  janela.py           janela transparente do pet
  bandeja.py          ícone da bandeja e menu
  brincadeira.py      lógica das brincadeiras
  convivio.py         brincadeiras entre pets (pega-pega, lutinha...) e quando acontecem
  assistente.py       foco, lembretes e guardião ligados ao app (relógio próprio)
  foco.py             ciclos de foco e pausa
  lembretes.py        quando cada lembrete vence
  distracoes.py       reconhece distrações e decide quando avisar e fechar
  janela_ativa.py     lê a janela ativa, fecha a aba e volta ao trabalho (Win32)
  janela_aviso.py     balão com botões e contador do foco
  janela_config.py    configuração de foco, lembretes, distrações e sons
  sons.py             toca os sons, com volume
  resumo.py           contagens do dia
  atualizacao.py      versão do app e verificação de atualização no GitHub
  janela_brinquedo.py desenha o brinquedo
  janela_mao.py       "mão" que segura o brinquedo e pega o clique de arremesso
  janela_ativa_mac.py o mesmo no macOS (API de Acessibilidade)
  macos.py            integração com o Cocoa (nível, Spaces, Dock, LaunchAgent)
  plataforma.py       fontes e instância única por sistema
  poderes.py          simulação de partículas e golpes assinatura (18 estilos)
  janela_poder.py     desenha os efeitos visuais dos poderes na tela
  janela_pokedex.py   seletor Pokédex pesquisável dos 150 Pokémon
```

## Limitações conhecidas

- Funciona no **Windows** (10 e 11) e no **macOS** (12+).
- No **Mac**, o pet anda na altura do topo do Dock pela largura toda da tela (o Dock costuma ser mais estreito que ela). Com o Dock na lateral ou oculto, ele anda na borda de baixo da tela.
- Com a barra de tarefas em **ocultar automaticamente**, o pet anda na borda de baixo da tela.
- O executável não é assinado digitalmente, por isso aparece o aviso do SmartScreen na primeira vez.
