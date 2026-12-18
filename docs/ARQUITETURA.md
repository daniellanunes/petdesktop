# Arquitetura do pet-desktop

Um gatinho que anda pela área de trabalho do Windows 10/11 usando a borda superior da barra de tarefas como chão.

Decisões detalhadas ficam em `docs/decisoes/`:

- `0001-stack.md`: stack
- `0002-chao-e-coordenadas.md`: cálculo do chão e pixels físicos

## 1. Stack

**Decisão: manter a stack sugerida, com dois ajustes.**

| Item | Escolha | Justificativa |
|---|---|---|
| Linguagem | Python 3.12 | Iteração rápida. O pet não tem carga pesada (um sprite e um timer). |
| GUI | **PySide6-Essentials** (em vez de `PySide6` completo) | Janela transparente por pixel, `QTimer`, `QSystemTrayIcon` e DPI por monitor já vêm prontos. O pacote *Essentials* traz só QtCore/Gui/Widgets, que bastam e deixam o build bem menor. |
| Win32 | `ctypes` (sem `pywin32`) | Só precisamos de ~6 chamadas: monitores, DPI, estilos da janela e detecção de tela cheia. Uma dependência a menos. |
| Empacotamento | PyInstaller `--onedir --windowed` | `onedir` abre mais rápido e dispara menos falso positivo de antivírus que `--onefile`. |
| Testes | pytest | A lógica (comportamento, movimento, cálculo do chão, parsing do JSON) é Python puro e testável sem GUI. |

Alternativas descartadas:

- **Tkinter**: não tem transparência por pixel, só cor-chave, o que deixa borda serrilhada.
- **pygame**: não tem janela transparente de forma nativa.
- **Electron/Tauri**: pesados demais para um sprite.
- **C#/WPF**: encaixaria bem, mas exigiria outra toolchain e não foi o pedido.

Custo assumido: o executável ocupa dezenas de MB e o processo usa algumas dezenas de MB de RAM. O alvo é **< 1% de CPU** com o pet parado e **< 100 MB de RAM**.

Escopo: **somente Windows**. Os módulos que usam `ctypes.windll` ficam isolados em `barra_tarefas.py` e `janela.py`.

## 2. Estrutura de pastas

```
pet-desktop/
├─ assets/
│  └─ gato/
│     ├─ pet.json            # definição do pet (ver §7)
│     └─ gato.png            # folha de sprites
├─ docs/
│  ├─ ARQUITETURA.md
│  └─ decisoes/              # ADRs curtos
├─ src/pet_desktop/
│  ├─ __init__.py
│  ├─ main.py                # ponto de entrada, loop e orquestração
│  ├─ barra_tarefas.py       # monitores, DPI, chão (Win32/ctypes)
│  ├─ comportamento.py       # máquina de estados (Python puro)
│  ├─ movimento.py           # posição e física 1D (Python puro)
│  ├─ janela.py              # janela transparente (Qt + Win32)
│  ├─ sprites.py             # carga do pet.json e animação (Qt Gui)
│  └─ bandeja.py             # ícone e menu da bandeja
├─ tests/
│  ├─ test_barra_tarefas.py
│  ├─ test_comportamento.py
│  ├─ test_movimento.py
│  └─ test_sprites.py
├─ pytest.ini                # pythonpath = src
├─ requirements.txt
└─ README.md
```

Dependências entre módulos (sem ciclos):

```
main ──► bandeja, janela, sprites, comportamento, movimento, barra_tarefas
sprites ──► comportamento (só o enum Direcao)
movimento ──► barra_tarefas (só o tipo Retangulo)
comportamento, barra_tarefas: não dependem de nenhum outro módulo do projeto
```

`comportamento` e `movimento` não importam Qt. Por isso os testes deles rodam sem GUI.

## 3. Convenções globais

- **Todas as coordenadas e tamanhos internos estão em pixels físicos** (inteiros nas bordas, `float` na posição). Veja §6.
- **Tempo em segundos** (`dt: float`). Nada depende da taxa do tick.
- **Um único thread**, o da GUI. Sem asyncio e sem threads.
- Erros esperados (pet inválido, chamada Win32 falhou) viram exceções próprias ou valores de fallback documentados. O loop nunca deve cair por causa de uma falha de ambiente.
- Toda função `ctypes` declara `argtypes` e `restype`. Handles têm 64 bits e o padrão `int` os trunca.

## 4. Módulos: API pública

### 4.1 `barra_tarefas.py`

Descobre monitores, DPI e o chão. Só `ctypes`.

```python
@dataclass(frozen=True)
class Retangulo:
    esquerda: int; topo: int; direita: int; base: int   # pixels físicos, base/direita exclusivos
    largura: int   # propriedade
    altura: int    # propriedade

@dataclass(frozen=True)
class Monitor:
    handle: int
    area_total: Retangulo      # rcMonitor
    area_trabalho: Retangulo   # rcWork (descontada a barra de tarefas)
    escala: float              # DPI efetivo / 96 (1.0, 1.25, 1.5 ...)
    principal: bool

def listar_monitores() -> list[Monitor]
def monitor_do_ponto(x: int, y: int) -> Monitor        # o mais próximo, nunca falha
def calcular_chao(area_total: Retangulo, area_trabalho: Retangulo) -> Retangulo   # puro, testável
def obter_chao(monitor: Monitor) -> Retangulo
def tela_cheia_ativa() -> bool                          # SHQueryUserNotificationState
```

**Contrato de `obter_chao`:** devolve o retângulo ocupado pela barra de tarefas no ppé do monitor. O pet pisa em `chao.topo`.

```
chao = Retangulo(
    esquerda = area_trabalho.esquerda,
    direita  = area_trabalho.direita,
    topo     = area_trabalho.base,     # linha onde os pés encostam
    base     = area_total.base,
)
```

- **Barra embaixo:** `altura` é a da barra (~48 px a 100% no Win11) e o pet anda sobre ela.
- **Barra à esquerda, à direita ou no topo, ou oculta (auto-hide):** `altura == 0`. O chão é a borda inferior do monitor, e o eixo X respeita o `area_trabalho` para não entrar na barra lateral.
- Isso dispensa procurar a janela `Shell_TrayWnd`, e funciona igual em monitores secundários.
- Efeito colateral aceito: outras appbars acopladas à borda também mudam o chão.

### 4.2 `movimento.py`

Posição e limites. Não conhece Qt nem o estado do pet.

```python
class Movimento:
    def __init__(self, largura: int, altura: int, margem_pe: int = 0): ...
        # largura/altura da janela em px físicos;
        # margem_pe = px transparentes abaixo dos pés no quadro

    x: float                      # canto esquerdo da janela
    y: float                      # canto superior (derivado do chão)
    chao: Retangulo | None
    posicao: tuple[int, int]      # (x, y) arredondados para mover a janela

    def definir_chao(self, chao: Retangulo) -> None
        # recalcula y = chao.topo - altura + margem_pe e reaplica o limite em x
    def redimensionar(self, largura: int, altura: int, margem_pe: int) -> None
        # mudança de DPI/escala; mantém o centro horizontal
    def posicionar(self, x: float) -> None
    def atualizar(self, dt: float, velocidade_x: float) -> bool
        # velocidade em px físicos/s com sinal. Devolve True se bateu na borda
        # (x preso em [chao.esquerda, chao.direita - largura])
```

### 4.3 `comportamento.py`

Máquina de estados: decide o que o pet faz. Não sabe nada sobre pixels.

```python
class Estado(Enum):   PARADO, ANDANDO, SENTADO, DORMINDO    # value = nome da animação
class Direcao(Enum):  ESQUERDA = -1; DIREITA = 1

@dataclass(frozen=True)
class PerfilComportamento:
    duracoes: dict[Estado, tuple[float, float]]            # (mín, máx) em segundos
    transicoes: dict[Estado, dict[Estado, int]]            # pesos
    @classmethod
    def de_dict(cls, dados: dict) -> "PerfilComportamento" # lê o bloco "comportamento" do pet.json

class Comportamento:
    def __init__(self, perfil: PerfilComportamento, rng: random.Random | None = None): ...
    estado: Estado                    # somente leitura
    direcao: Direcao                  # somente leitura
    def atualizar(self, dt: float) -> bool   # avança o timer; True se estado ou direção mudou
    def ao_bater_na_borda(self) -> None      # inverte a direção
    def fator_vx(self) -> int                # -1, 0 ou +1 (0 se não estiver ANDANDO)
    def forcar(self, estado: Estado) -> None # uso futuro: arrastar, clique, evento externo
```

Funcionamento:

- Cada estado dura um tempo sorteado em `[mín, máx]`.
- Ao expirar, sorteia o próximo estado pelos pesos.
- `ANDANDO → ANDANDO` sorteia uma nova direção.
- `DORMINDO` só é alcançado a partir de `SENTADO`.
- O `rng` é injetável para testes determinísticos.

Fora do MVP, mas reservados: `ARRASTADO` e `CAINDO`.

### 4.4 `sprites.py`

Carrega o pet e fornece o quadro atual já escalado e espelhado.

```python
class PetInvalidoError(ValueError): ...

@dataclass(frozen=True)
class Animacao:  nome: str; linha: int; quadros: int; fps: float; loop: bool

@dataclass(frozen=True)
class DefinicaoPet:
    id: str; nome: str; folha: Path
    largura_quadro: int; altura_quadro: int
    direcao_arte: Direcao            # para onde o desenho original olha
    margem_pe: int                   # px transparentes sob os pés, na arte original
    zoom_base: int                   # ampliação a 100% de DPI (inteiro)
    velocidade: float                # px da arte/s (a 100%, antes do zoom)
    animacoes: dict[str, Animacao]
    comportamento: dict              # bloco bruto, convertido por PerfilComportamento.de_dict

def carregar_definicao(pasta: Path) -> DefinicaoPet      # valida; levanta PetInvalidoError
def listar_pets(pasta_assets: Path) -> list[DefinicaoPet]
def pasta_assets() -> Path                               # resolve dev vs. PyInstaller (sys._MEIPASS)

class Sprites:
    def __init__(self, definicao: DefinicaoPet, escala_dpi: float): ...
    largura: int; altura: int; margem_pe: int            # px físicos, já com zoom
    velocidade_fisica: float                             # px físicos/s
    indice_quadro: int                                   # puro, testável
    def tocar(self, nome: str, direcao: Direcao) -> None # não reinicia se nada mudou
    def atualizar(self, dt: float) -> None               # avança o relógio da animação
    def quadro_atual(self) -> QPixmap                    # cache por (animação, índice, espelhado)
    def redimensionar(self, escala_dpi: float) -> None   # troca de monitor/DPI; limpa o cache
```

Regras:

- **Zoom:** `zoom = max(1, round(zoom_base * escala_dpi))`. É sempre inteiro, escalado por vizinho mais próximo (`Qt.FastTransformation`), para manter o pixel art nítido.
- **Resolução da animação:** `tocar("andando", ESQUERDA)` procura primeiro `andando_esquerda`. Se não existir, usa `andando`, espelhando quando `direcao != direcao_arte`.
- **Fallback:** animação ausente cai em `parado`. `parado` e `andando` são obrigatórias.
- **Pixmaps:** a conversão `QImage → QPixmap` é preguiçosa, só em `quadro_atual()`. Assim carregar e validar não exige `QApplication`.

### 4.5 `janela.py`

A janela do pet. Só desenha e posiciona; não toma decisões.

```python
class JanelaPet(QWidget):
    escala_mudou = Signal(float)                  # a janela passou para um monitor com outro DPI

    def __init__(self, atravessavel: bool = True): ...
    def definir_tamanho(self, largura: int, altura: int) -> None   # px físicos
    def apresentar(self, x: int, y: int, quadro: QPixmap) -> None
        # move só se (x, y) mudou; repinta só se quadro.cacheKey() mudou
    def exibir(self) -> None                      # ShowWindow(SW_SHOWNOACTIVATE)
    def ocultar(self) -> None
    def manter_no_topo(self) -> None              # reafirma HWND_TOPMOST sem ativar
    def definir_atravessavel(self, valor: bool) -> None   # liga ou desliga WS_EX_TRANSPARENT
```

### 4.6 `bandeja.py`

O pet não tem ícone na barra de tarefas, então a bandeja é o único controle do usuário.

```python
class Bandeja(QObject):
    alternar_visibilidade = Signal()
    pausar_alternado = Signal(bool)
    pet_escolhido = Signal(str)      # id do pet
    sair = Signal()

    def __init__(self, icone: QIcon, pets: list[tuple[str, str]], pet_atual: str): ...  # (id, nome)
    def mostrar(self) -> None
    def notificar(self, titulo: str, mensagem: str) -> None
```

Menu: *Mostrar/Ocultar*, *Pausar*, *Trocar pet ▸*, *Sair*. Opcional depois: *Iniciar com o Windows* (chave `HKCU\...\Run` via `winreg`).

### 4.7 `main.py`

```python
def main() -> int
class Aplicacao:
    def __init__(self, app: QApplication, pasta: Path): ...
    def trocar_pet(self, pet_id: str) -> None
    def pausar(self, pausado: bool) -> None
    def _tick(self) -> None
    def _checar_ambiente(self) -> None       # 1x por segundo
```

Responsabilidades de `main()`:

1. Definir as variáveis de ambiente de DPI (§6) **antes** de criar o `QApplication`.
2. Garantir instância única, com mutex nomeado via `CreateMutexW`. Uma segunda instância sai em silêncio.
3. Chamar `setQuitOnLastWindowClosed(False)`.
4. Montar a `Aplicacao` e iniciar o loop.

A preferência mínima (pet atual) fica em `QSettings`. Não há arquivo de configuração próprio no MVP.

## 5. Loop principal

Um `QTimer` com `Qt.PreciseTimer`, a **30 FPS por padrão** (33 ms), configurável até 60. O pet é lento (dezenas de px/s), então 30 FPS parece fluido e custa metade da CPU. O `dt` vem de `time.perf_counter()` e não do intervalo nominal.

```python
def _tick(self):
    agora = perf_counter()
    dt = min(agora - self._ultimo, 0.1)          # evita saltos após suspensão ou travada
    self._ultimo = agora

    if agora >= self._proxima_checagem:          # a cada ~1 s
        self._checar_ambiente()

    self.comportamento.atualizar(dt)
    vx = self.comportamento.fator_vx() * self.sprites.velocidade_fisica
    if self.movimento.atualizar(dt, vx):
        self.comportamento.ao_bater_na_borda()

    self.sprites.tocar(self.comportamento.estado.value, self.comportamento.direcao)
    self.sprites.atualizar(dt)
    x, y = self.movimento.posicao
    self.janela.apresentar(x, y, self.sprites.quadro_atual())
```

`_checar_ambiente()`, que roda a cada ~1 s e não a cada tick, faz o seguinte:

1. Reconsulta `listar_monitores()` e acha o monitor atual pelo `handle`. Se ele sumiu (hot-plug), usa o principal.
2. Recalcula `obter_chao(monitor)`. Se mudou, chama `movimento.definir_chao(...)`.
3. Se a `escala` mudou, chama `sprites.redimensionar`, `janela.definir_tamanho` e `movimento.redimensionar`.
4. Se `tela_cheia_ativa()`, oculta o pet e suspende o timer principal. Mantém só a checagem de 1 s para retomar.
5. Chama `janela.manter_no_topo()` a cada ~5 s.

No MVP o pet **fica no monitor em que nasceu** (o principal) e inverte a direção nas bordas. Andar entre monitores é uma evolução. As APIs já recebem `Monitor`, então ela não exige mudar contratos.

Economia de CPU:

- `apresentar` só chama `move()` e `update()` quando algo mudou.
- Parado, sentado ou dormindo, a janela não é tocada, só o relógio da animação avança.
- O pet pausado ou em tela cheia tem o timer parado.

## 6. DPI e coordenadas

- O processo é **Per-Monitor DPI Aware V2**. Quem declara isso é o Qt, via `os.environ["QT_QPA_PLATFORM"] = "windows:dpiawareness=2"`. Não chamamos `SetProcessDpiAwarenessContext` por conta própria, para não conflitar com o Qt.
- `QT_ENABLE_HIGHDPI_SCALING=0`: o Qt passa a trabalhar em pixels físicos (`devicePixelRatio == 1`). Assim `rcWork`/`rcMonitor` do Win32, `QWidget.move()` e o tamanho da janela usam a **mesma unidade**, e não há conversão lógico↔físico.
- A escala vem **só** do tamanho da arte: `Sprites` aplica `zoom`, e a velocidade é `velocidade * zoom`. O resto do código ignora DPI.
- A escala por monitor vem de `GetDpiForMonitor(MDT_EFFECTIVE_DPI) / 96`.
- Sem Per-Monitor V2 o Windows "virtualiza" as coordenadas e o chão ficaria errado. Por isso a ordem de inicialização em `main()` é obrigatória.

## 7. Janela transparente, sem foco e sem ícone

Flags do Qt:

```python
Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
```

Atributos: `WA_TranslucentBackground`, `WA_NoSystemBackground`, `WA_ShowWithoutActivating`.

Estilos Win32, aplicados via `ctypes` depois do primeiro `show`, com `Get/SetWindowLongPtrW`:

- `WS_EX_NOACTIVATE`: nunca rouba foco.
- `WS_EX_TOOLWINDOW` (e remover `WS_EX_APPWINDOW`): sem botão na barra de tarefas e fora do Alt+Tab.
- `WS_EX_TRANSPARENT`: clique atravessa a janela. **Padrão do MVP: ligado**, para o pet nunca atrapalhar o uso do PC. As interações futuras (carinho, arrastar) usam `definir_atravessavel(False)`.

Exibição com `ShowWindow(SW_SHOWNOACTIVATE)`. A janela tem o tamanho do quadro e é redimensionada só quando a escala muda.

## 8. Formato dos sprites

Cada pet é uma pasta `assets/<id>/` com **uma folha PNG** (RGBA, fundo transparente) e **um `pet.json`**.

Layout da folha, grade uniforme: **uma animação por linha**, quadros em colunas da esquerda para a direita. Todos os quadros têm o mesmo tamanho.

`assets/gato/pet.json`:

```json
{
  "versao": 1,
  "id": "gato",
  "nome": "Gatinho",
  "folha": "gato.png",
  "quadro": { "largura": 32, "altura": 32 },
  "direcao_arte": "direita",
  "margem_pe": 2,
  "zoom_base": 3,
  "velocidade": 24,
  "animacoes": {
    "parado":   { "linha": 0, "quadros": 4, "fps": 4,  "loop": true },
    "andando":  { "linha": 1, "quadros": 6, "fps": 8,  "loop": true },
    "sentado":  { "linha": 2, "quadros": 4, "fps": 3,  "loop": true },
    "dormindo": { "linha": 3, "quadros": 4, "fps": 2,  "loop": true }
  },
  "comportamento": {
    "parado":   { "duracao": [1, 3],   "proximos": { "andando": 5, "sentado": 3 } },
    "andando":  { "duracao": [3, 10],  "proximos": { "parado": 4, "sentado": 2, "andando": 4 } },
    "sentado":  { "duracao": [4, 12],  "proximos": { "parado": 3, "dormindo": 2 } },
    "dormindo": { "duracao": [20, 60], "proximos": { "sentado": 1 } }
  }
}
```

Regras:

- `direcao_arte`: para onde o desenho original olha. Se o pet andar para o lado oposto, o quadro é espelhado.
- Arte diferente por lado: crie `andando_esquerda` além de `andando`, e o loader prefere a variante específica.
- `margem_pe`: px transparentes sob as patas no quadro. O loader usa esse valor para as patas encostarem exatamente no chão.
- `velocidade`: px da arte por segundo. Ela é multiplicada pelo zoom real.
- Chaves de `comportamento` são os nomes dos `Estado`. O loader valida que toda animação referenciada existe, que `linha * altura + altura` cabe na imagem e que `fps > 0`. Qualquer falha levanta `PetInvalidoError` com mensagem apontando o campo.

## 9. Como adicionar um novo pet

1. Copie `assets/gato/` para `assets/<novo_id>/`.
2. Troque o PNG pela nova folha (mesma regra de grade) e ajuste `quadro`, `margem_pe`, `animacoes` e `velocidade` no `pet.json`.
3. Mantenha ao menos `parado` e `andando`. `sentado` e `dormindo` são opcionais; se faltarem, remova-os das transições.
4. Pronto: **nenhum código muda**. O pet aparece sozinho em *Trocar pet* na bandeja.
5. `test_sprites.py` roda parametrizado sobre todo `assets/*/pet.json`, então um pet quebrado falha nos testes.

Limite do desenho: todo pet é **terrestre e anda em 1D** (mesmos `Estado`s). Um pet com outro tipo de movimento, como um pássaro que voa, exige novos estados e uma estratégia de movimento extra. Esse ponto de extensão fica **não implementado** de propósito (YAGNI) e será decidido quando houver um caso real.

## 10. Testes e build

Testes (`pytest`, com `pythonpath = src`):

| Arquivo | Cobre |
|---|---|
| `test_barra_tarefas.py` | `calcular_chao` (barra embaixo, lateral, topo, oculta) |
| `test_comportamento.py` | transições com `rng` semeado, borda, durações |
| `test_movimento.py` | limites, `y` a partir do chão, redimensionamento |
| `test_sprites.py` | parsing e validação dos `pet.json`, `indice_quadro` com `dt`, resolução esquerda/espelho |

Os testes que tocam Qt usam `QT_QPA_PLATFORM=offscreen`. O Win32 real e a janela são validados manualmente.

Build:

```
pyinstaller --noconfirm --windowed --onedir --name pet-desktop ^
  --paths src --add-data "assets;assets" src/pet_desktop/main.py
```

`main.py` usa imports absolutos (`from pet_desktop import ...`) para funcionar tanto no PyInstaller quanto em `python -m pet_desktop.main` com `PYTHONPATH=src`.

## 11. Riscos a validar no protótipo

1. **Mover entre monitores de DPI diferentes** pode fazer o Windows sugerir um novo retângulo (`WM_DPICHANGED`). Se houver tremor ou redimensionamento, a saída é mover com `SetWindowPos` direto, em vez de `QWidget.move()`.
2. **Menu da bandeja com `QT_ENABLE_HIGHDPI_SCALING=0`** pode ficar pequeno em telas com escala alta. Se ficar, aplicar um estilo ou fonte maior só no `QMenu`.
3. **Ficar acima da barra de tarefas.** A barra também é *topmost*. O pet fica sobre o chão e não a sobrepõe, mas `manter_no_topo()` precisa ser testado depois de abrir o menu Iniciar.
4. **Auto-hide:** com a barra oculta o chão é a borda do monitor, e a barra reaparece por cima do pet quando o mouse chega lá. Comportamento aceito.
