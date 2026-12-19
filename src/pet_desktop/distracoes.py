"""Pet guardião: reconhece distrações e decide quando avisar e fechar (lógica pura).

O reconhecimento usa só o nome do programa e o título da janela ativa. Como o título
de uma página de trabalho pode citar o site ("Campanha Instagram - Documentos Google"),
os sites da lista inicial só valem quando o nome aparece no formato que o próprio site
usa, e nunca em páginas de busca ou de documentos.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

__all__ = [
    "NAVEGADORES",
    "Acao",
    "Distracao",
    "Guardiao",
    "JanelaInfo",
    "distracoes_padrao",
    "identificar",
    "ler_distracoes",
]

NAVEGADORES = frozenset({
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe",
    "vivaldi.exe", "arc.exe", "zen.exe", "chromium.exe", "librewolf.exe",
    # macOS: identificador do app
    "com.apple.safari", "com.google.chrome", "com.microsoft.edgemac", "org.mozilla.firefox",
    "com.brave.browser", "com.operasoftware.opera", "com.operasoftware.operagx", "com.vivaldi.vivaldi",
    "company.thebrowser.browser", "company.thebrowser.dia", "app.zen-browser.zen", "org.chromium.chromium",
    "io.gitlab.librewolf-community",
})
_HOSPEDEIRO_DE_APPS = "applicationframehost.exe"  # apps da Microsoft Store


@dataclass(frozen=True)
class JanelaInfo:
    hwnd: int
    processo: str  # em minúsculas: "chrome.exe"; no Mac, "com.google.chrome" ou o nome do app
    titulo: str
    esquerda: int = 0
    topo: int = 0
    direita: int = 0
    base: int = 0

    @property
    def navegador(self) -> bool:
        return self.processo in NAVEGADORES

    @property
    def centro(self) -> tuple[int, int]:
        return (self.esquerda + self.direita) // 2, (self.topo + self.base) // 2


@dataclass(frozen=True)
class Distracao:
    id: str
    nome: str
    ligada: bool = True


# Segmentos inteiros do título, ou expressões que só o próprio site usa.
_PADROES: dict[str, tuple[str, ...]] = {
    "instagram": (
        r"^instagram$", r"\binstagram photos and videos\b", r"\bfotos e videos do instagram\b",
        r"\b(on|no) instagram:", r"^instagram\s*•", r"•\s*instagram$",
    ),
    "tiktok": (r"^tiktok$",),
    "facebook": (r"^facebook$",),
    "x": (r" / x$", r"^x$", r"\b(on|no) x:", r"^twitter$"),
    "youtube": (r"^youtube$",),
    "netflix": (r"^netflix$",),
}
_NAO_E_DISTRACAO = re.compile(
    r"pesquisa google|google search|- pesquisar$|- search$|- bing$|duckduckgo|"
    r"documentos google|google docs|planilhas google|google sheets|apresentacoes google|google slides|"
    r"\b(gmail|outlook|notion|figma|canva|trello|jira|github)\b"
)


def distracoes_padrao() -> list[Distracao]:
    return [
        Distracao("instagram", "Instagram"),
        Distracao("tiktok", "TikTok"),
        Distracao("facebook", "Facebook"),
        Distracao("x", "X (Twitter)"),
        Distracao("youtube", "YouTube"),
        Distracao("netflix", "Netflix"),
    ]


def ler_distracoes(dados: object) -> list[Distracao]:
    """Lê a lista salva. Itens estranhos são ignorados; sem lista, vale a padrão."""
    if not isinstance(dados, list):
        return distracoes_padrao()
    lista = []
    for d in dados:
        if isinstance(d, dict) and str(d.get("nome") or "").strip():
            nome = str(d["nome"]).strip()
            lista.append(Distracao(str(d.get("id") or f"meu:{nome.lower()}"), nome, bool(d.get("ligada", True))))
    return lista


def _normalizar(texto: str) -> str:
    texto = "".join(c for c in texto if unicodedata.category(c) != "Cf")  # o Edge põe caracteres invisíveis
    texto = unicodedata.normalize("NFKD", texto.casefold())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = texto.replace("—", "-").replace("–", "-")
    return re.sub(r"\s+", " ", texto).strip()


def _limpar_titulo(titulo: str) -> str:
    """Tira o nome do navegador, o "e mais 3 páginas" do Edge e o contador "(2)"."""
    t = _normalizar(titulo)
    # no Mac, o navegador pode pôr o nome do perfil depois do próprio nome
    t = re.sub(r" - (google chrome|microsoft edge|brave( browser)?|chromium|vivaldi) - [^-|]+$", r" - \1", t)
    t = re.sub(r" - (google chrome|mozilla firefox.*|brave|opera( gx)?|vivaldi|chromium|librewolf)$", "", t)
    if t.endswith(" - microsoft edge"):
        t = t[: -len(" - microsoft edge")]
        # O perfil ("Pessoal") só aparece em parte dos títulos, depois da contagem de páginas.
        t = re.sub(r" (e mais \d+ paginas?|and \d+ more pages?)( - .+)?$", "", t)
        t = re.sub(r" - (pessoal|personal|trabalho|work|perfil \d+|profile \d+)$", "", t)
    return re.sub(r"^\(\d+\+?\) ", "", t)


def identificar(janela: JanelaInfo | None, distracoes: Sequence[Distracao]) -> Distracao | None:
    """Qual distração ligada está nesta janela, se houver."""
    if janela is None:
        return None
    ligadas = [d for d in distracoes if d.ligada]
    if not janela.navegador:
        programa = re.sub(r"\.exe$", "", janela.processo)
        titulo = _normalizar(janela.titulo)
        for d in ligadas:
            # "x.exe" poderia ser qualquer programa
            nomes = {"twitter"} if d.id == "x" else {d.id, re.sub(r"\.exe$", "", _normalizar(d.nome))}
            if programa in nomes or (janela.processo == _HOSPEDEIRO_DE_APPS and titulo in nomes):
                return d
        return None

    titulo = _limpar_titulo(janela.titulo)
    if not titulo or _NAO_E_DISTRACAO.search(titulo):
        return None
    trechos = [titulo, *(s.strip() for s in re.split(r" [-|] ", titulo))]
    for d in ligadas:
        padroes = _PADROES.get(d.id)
        if padroes is not None:
            if any(re.search(p, trecho) for p in padroes for trecho in trechos):
                return d
        elif re.search(rf"(?<!\w){re.escape(_normalizar(d.nome))}(?!\w)", titulo):
            return d  # cadastrada pela pessoa: basta o nome aparecer no título
    return None


class Acao(Enum):
    AVISAR = "avisar"  # a contagem começou
    FECHAR = "fechar"
    DESISTIU = "desistiu"  # a distração saiu da frente ou foi liberada: some o aviso
    FECHOU = "fechou"
    NAO_FECHOU = "nao_fechou"


class Guardiao:
    """Máquina de estados: percebe a distração, conta e manda fechar.

    ``atualizar`` é chamado algumas vezes por segundo com a janela ativa e devolve a
    ação a executar agora, se houver.
    """

    CONFIRMAR_S = 0.6  # passar rapidinho pela janela (Alt+Tab) não conta
    CONTAGENS_S = (5.0, 4.0, 3.0)  # insistindo, a contagem diminui
    ESPERA_FECHAR_S = 2.5
    DESCANSO_S = 60.0  # no modo só avisar, ou se não deu para fechar

    def __init__(self, distracoes: Sequence[Distracao] = (), *, fechar: bool = True) -> None:
        self.distracoes = list(distracoes)
        self.fechar = fechar
        self.alvo: Distracao | None = None
        self.janela: JanelaInfo | None = None
        self.vezes = 0  # distrações barradas neste foco
        self._fase = "livre"  # livre | percebeu | contando | fechando
        self._desde = 0.0
        self._liberadas: dict[str, float] = {}

    @property
    def contando(self) -> bool:
        return self._fase == "contando"

    @property
    def ocupado(self) -> bool:
        return self._fase != "livre"

    def contagem(self) -> float:
        return self.CONTAGENS_S[min(self.vezes, len(self.CONTAGENS_S) - 1)]

    def restante(self, agora: float) -> float:
        return max(0.0, self.contagem() - (agora - self._desde)) if self.contando else 0.0

    def reiniciar(self) -> None:
        """Novo foco: zera a insistência e as liberações."""
        self.vezes = 0
        self._liberadas.clear()
        self._largar()

    def liberar(self, agora: float, segundos: float | None = None) -> None:
        """Libera a distração atual por um tempo, ou até o fim do foco (None)."""
        if self.alvo is not None:
            self._liberadas[self.alvo.id] = float("inf") if segundos is None else agora + segundos
        self._largar()

    def confere(self, janela: JanelaInfo | None) -> bool:
        """A janela ainda é a distração a fechar? Consultado logo antes de fechar."""
        return self._mesma(identificar(janela, self.distracoes), janela)

    def atualizar(self, agora: float, janela: JanelaInfo | None, focando: bool) -> Acao | None:
        alvo = identificar(janela, self.distracoes) if focando else None
        if alvo is not None and self._liberadas.get(alvo.id, 0.0) > agora:
            alvo = None

        if not self._mesma(alvo, janela):
            fase = self._fase
            self._largar()
            if alvo is not None:
                self.alvo, self.janela = alvo, janela
                self._fase, self._desde = "percebeu", agora
            if fase == "fechando":
                self.vezes += 1
                return Acao.FECHOU
            return Acao.DESISTIU if fase == "contando" else None

        self.janela = janela
        decorrido = agora - self._desde
        if self._fase == "percebeu" and decorrido >= self.CONFIRMAR_S:
            self._fase, self._desde = "contando", agora
            return Acao.AVISAR
        if self._fase == "contando" and decorrido >= self.contagem():
            if not self.fechar:
                self.liberar(agora, self.DESCANSO_S)
                return Acao.DESISTIU
            self._fase, self._desde = "fechando", agora
            return Acao.FECHAR
        if self._fase == "fechando" and decorrido >= self.ESPERA_FECHAR_S:
            self.liberar(agora, self.DESCANSO_S)
            return Acao.NAO_FECHOU
        return None

    def _mesma(self, alvo: Distracao | None, janela: JanelaInfo | None) -> bool:
        return (
            alvo is not None and self.alvo is not None and alvo.id == self.alvo.id
            and janela is not None and self.janela is not None and janela.hwnd == self.janela.hwnd
        )

    def _largar(self) -> None:
        self.alvo = None
        self.janela = None
        self._fase = "livre"
