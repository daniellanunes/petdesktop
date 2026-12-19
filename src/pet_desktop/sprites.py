"""Carga da definição do pet, folha de sprites e controle de animação.

Segue o contrato de ``docs/ARQUITETURA.md`` (§4.4, §6 e §8):

* **Sem dependência de GUI para validar e simular:** ``carregar_definicao``,
  ``listar_pets``, ``pasta_assets`` e os cálculos de ``Sprites`` (zoom,
  dimensões físicas, ``tocar``, ``atualizar``, ``indice_quadro`` e
  ``redimensionar``) não exigem ``QApplication``. A folha só é carregada em
  ``QImage`` e convertida para ``QPixmap`` de forma preguiçosa em
  ``quadro_atual()`` (e ``icone()``).
* **Descoberta do JSON:** ``carregar_definicao`` aceita tanto um arquivo
  ``.json`` quanto uma pasta ``assets/<id>/``. Na pasta, procura primeiro
  ``pet.json``, depois ``<pasta.name>.json`` (ex.: ``gato.json``) e, por fim,
  um único ``*.json`` existente.
* **Pixel art nítido:** o zoom é sempre inteiro (``max(1, round(zoom_base *
  escala_dpi))``) e o redimensionamento usa vizinho mais próximo
  (``Qt.FastTransformation``).
* **Espelhamento:** ``tocar("andando", Direcao.ESQUERDA)`` procura primeiro
  ``andando_esquerda``. Se não existir, usa ``andando`` e espelha
  horizontalmente quando ``direcao != direcao_arte``. Animações ausentes caem
  em ``parado``.
"""

from __future__ import annotations

import json
import logging
import math
import struct
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pet_desktop.comportamento import (
    Direcao,
    PerfilComportamento,
    PerfilInvalidoError,
    indice_quadro as _calcular_indice_quadro,
)
from pet_desktop.poderes import DefinicaoPoder

if TYPE_CHECKING:
    from PySide6.QtGui import QIcon, QImage, QPixmap

__all__ = [
    "ANIMACOES_OBRIGATORIAS",
    "Animacao",
    "DefinicaoPet",
    "PetInvalidoError",
    "Sprites",
    "calcular_zoom",
    "carregar_definicao",
    "listar_pets",
    "pasta_assets",
]

logger = logging.getLogger(__name__)

ANIMACOES_OBRIGATORIAS = frozenset({"parado", "andando"})
_VERSAO_SUPORTADA = 1
_ASSINATURA_PNG = b"\x89PNG\r\n\x1a\n"
_DIRECOES_TEXTO = {
    "esquerda": Direcao.ESQUERDA,
    "direita": Direcao.DIREITA,
}
_SUFIXO_DIRECAO = {
    Direcao.ESQUERDA: "esquerda",
    Direcao.DIREITA: "direita",
}


class PetInvalidoError(ValueError):
    """Definição ou folha de sprites inválida. ``campo`` aponta a origem do erro."""

    def __init__(self, mensagem: str, *, campo: str | None = None) -> None:
        if campo is not None and not mensagem.startswith(f"{campo}:"):
            texto = f"{campo}: {mensagem}"
        else:
            texto = mensagem
        super().__init__(texto)
        self.campo = campo


@dataclass(frozen=True)
class Animacao:
    """Metadados de uma animação em linha na folha de sprites."""

    nome: str
    linha: int
    quadros: int
    fps: float
    loop: bool = True


@dataclass(frozen=True)
class DefinicaoPet:
    """Definição validada de um pet carregada a partir de seu JSON."""

    id: str
    nome: str
    folha: Path
    largura_quadro: int
    altura_quadro: int
    direcao_arte: Direcao
    margem_pe: int
    zoom_base: int
    velocidade: float
    animacoes: dict[str, Animacao]
    comportamento: dict[str, Any]
    voz: str = "miau"   # som mostrado nos balões de reação (ex.: "miau", "au")
    especie: str = ""   # agrupa no menu "Trocar pet" (ex.: "Gato", "Cachorro", "Pokémon")
    raca: str = ""      # 2º nível do menu (ex.: "Salsichinha", ou tipo do Pokémon)
    cor: str = ""       # 3º nível do menu (ex.: "Preto e fogo", ou nome do Pokémon)
    ordem: int = 0      # posição no menu "Trocar pet" (menor primeiro)
    som: str = ""       # caminho relativo em assets/sons/ sem .wav (ex.: "pokemon/025")
    tipos: tuple[str, ...] = ()
    poder: DefinicaoPoder | None = None
    numero: int = 0     # número na Pokédex (0 para pets comuns)


# ---------------------------------------------------------------------------
# Funções puras de cálculo e validação
# ---------------------------------------------------------------------------


def calcular_zoom(zoom_base: int, escala_dpi: float) -> int:
    """Fator inteiro de ampliação para manter o pixel art sem borrado."""
    if isinstance(zoom_base, bool) or not isinstance(zoom_base, int) or zoom_base < 1:
        raise ValueError(f"zoom_base deve ser um inteiro >= 1 (recebido {zoom_base!r})")
    if (
        isinstance(escala_dpi, bool)
        or not isinstance(escala_dpi, (int, float))
        or not math.isfinite(escala_dpi)
        or escala_dpi <= 0
    ):
        raise ValueError(f"escala_dpi deve ser um número finito > 0 (recebido {escala_dpi!r})")
    return max(1, round(zoom_base * float(escala_dpi)))


def pasta_assets() -> Path:
    """Resolve a pasta ``assets/`` tanto em desenvolvimento quanto no PyInstaller."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "assets"  # type: ignore[attr-defined]
    candidata = Path(__file__).resolve().parents[2] / "assets"
    if candidata.is_dir():
        return candidata
    atual = Path.cwd() / "assets"
    if atual.is_dir():
        return atual
    return candidata


def _int_positivo(valor: object, campo: str, *, minimo: int = 1) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise PetInvalidoError(f"deve ser um inteiro >= {minimo} (recebido {valor!r})", campo=campo)
    return valor


def _float_positivo(valor: object, campo: str) -> float:
    if (
        isinstance(valor, bool)
        or not isinstance(valor, (int, float))
        or not math.isfinite(valor)
        or valor <= 0
    ):
        raise PetInvalidoError(f"deve ser um número finito > 0 (recebido {valor!r})", campo=campo)
    return float(valor)


def _texto_nao_vazio(valor: object, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise PetInvalidoError(f"deve ser um texto não vazio (recebido {valor!r})", campo=campo)
    return valor.strip()


def _localizar_json(caminho: Path) -> tuple[Path, Path]:
    """Devolve ``(pasta_pet, arquivo_json)`` para uma pasta ou caminho de arquivo."""
    if caminho.is_file():
        return caminho.parent, caminho
    if not caminho.is_dir():
        raise PetInvalidoError(f"pasta ou arquivo não encontrado: {caminho}", campo="caminho")

    candidatos = [caminho / "pet.json", caminho / f"{caminho.name}.json"]
    for candidato in candidatos:
        if candidato.is_file():
            return caminho, candidato

    jsons = sorted(p for p in caminho.glob("*.json") if p.is_file())
    if len(jsons) == 1:
        return caminho, jsons[0]

    raise PetInvalidoError(
        f"nenhum arquivo pet.json ou {caminho.name}.json encontrado em {caminho}",
        campo="arquivo",
    )


def _ler_dimensoes_imagem(caminho: Path) -> tuple[int, int]:
    """Lê (largura, altura) da folha sem exigir QApplication.

    Faz leitura direta do cabeçalho IHDR para PNG (padrão do projeto) e usa
    ``QImageReader`` como fallback para outros formatos suportados pelo Qt.
    """
    try:
        with caminho.open("rb") as arq:
            cabecalho = arq.read(24)
    except OSError as exc:
        raise PetInvalidoError(f"não foi possível abrir a imagem {caminho}: {exc}", campo="folha") from exc

    if len(cabecalho) >= 24 and cabecalho[:8] == _ASSINATURA_PNG and cabecalho[12:16] == b"IHDR":
        largura, altura = struct.unpack(">II", cabecalho[16:24])
        if largura > 0 and altura > 0:
            return int(largura), int(altura)
        raise PetInvalidoError(f"cabeçalho PNG com dimensões inválidas ({largura}x{altura})", campo="folha")

    try:
        from PySide6.QtGui import QImageReader
    except ImportError as exc:
        raise PetInvalidoError(
            f"arquivo {caminho} não é um PNG válido (e PySide6 indisponível para outros formatos)",
            campo="folha",
        ) from exc

    leitor = QImageReader(str(caminho))
    tamanho = leitor.size()
    if not tamanho.isValid() or tamanho.width() <= 0 or tamanho.height() <= 0:
        raise PetInvalidoError(
            f"imagem inválida ou corrompida em {caminho}: {leitor.errorString()}",
            campo="folha",
        )
    return tamanho.width(), tamanho.height()


def _resolver_folha(pasta: Path, valor: object) -> Path:
    relativo = _texto_nao_vazio(valor, "folha")
    pasta_resolvida = pasta.resolve()
    caminho = (pasta_resolvida / relativo).resolve()
    try:
        caminho.relative_to(pasta_resolvida)
    except ValueError:
        raise PetInvalidoError("caminho da folha deve ficar dentro da pasta do pet", campo="folha") from None
    if not caminho.is_file():
        raise PetInvalidoError(f"arquivo de sprites não encontrado: {caminho}", campo="folha")
    return caminho


def _carregar_animacoes(
    bruto: object,
    largura_quadro: int,
    altura_quadro: int,
    img_largura: int,
    img_altura: int,
) -> dict[str, Animacao]:
    if not isinstance(bruto, Mapping) or not bruto:
        raise PetInvalidoError("deve ser um objeto com ao menos parado e andando", campo="animacoes")

    animacoes: dict[str, Animacao] = {}
    for nome_bruto, dados in bruto.items():
        nome = _texto_nao_vazio(nome_bruto, "animacoes")
        prefixo = f"animacoes.{nome}"
        if not isinstance(dados, Mapping):
            raise PetInvalidoError("esperado um objeto com linha, quadros, fps e loop", campo=prefixo)

        linha = _int_positivo(dados.get("linha"), f"{prefixo}.linha", minimo=0)
        quadros = _int_positivo(dados.get("quadros"), f"{prefixo}.quadros", minimo=1)
        fps = _float_positivo(dados.get("fps"), f"{prefixo}.fps")
        loop = dados.get("loop", True)
        if not isinstance(loop, bool):
            raise PetInvalidoError(f"deve ser booleano (recebido {loop!r})", campo=f"{prefixo}.loop")

        if (linha + 1) * altura_quadro > img_altura:
            raise PetInvalidoError(
                f"linha {linha} ultrapassa a altura da folha ({img_altura} px para quadros de {altura_quadro} px)",
                campo=f"{prefixo}.linha",
            )
        if quadros * largura_quadro > img_largura:
            raise PetInvalidoError(
                f"{quadros} quadros ultrapassam a largura da folha ({img_largura} px para quadros de {largura_quadro} px)",
                campo=f"{prefixo}.quadros",
            )

        animacoes[nome] = Animacao(nome=nome, linha=linha, quadros=quadros, fps=fps, loop=loop)

    for obrigatoria in sorted(ANIMACOES_OBRIGATORIAS):
        if obrigatoria not in animacoes:
            raise PetInvalidoError(f"animação obrigatória {obrigatoria!r} ausente", campo="animacoes")

    return animacoes


def _validar_comportamento(bruto: object, animacoes: Mapping[str, Animacao]) -> dict[str, Any]:
    if not isinstance(bruto, Mapping) or not bruto:
        raise PetInvalidoError("bloco comportamento obrigatório", campo="comportamento")

    try:
        PerfilComportamento.de_dict(dict(bruto))
    except PerfilInvalidoError as exc:
        raise PetInvalidoError(str(exc), campo=exc.campo) from exc

    for estado_nome in bruto:
        if estado_nome not in animacoes:
            raise PetInvalidoError(
                f"animação {estado_nome!r} referenciada em comportamento não existe em animacoes",
                campo=f"comportamento.{estado_nome}",
            )

    return dict(bruto)


def _ordem_do_menu(valor: object) -> int:
    """Lê ``ordem`` (opcional) sem invalidar o pet por causa dela."""
    try:
        return int(valor)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def carregar_definicao(pasta: Path | str) -> DefinicaoPet:
    """Carrega e valida a definição de um pet. Levanta ``PetInvalidoError`` se algo falhar."""
    pasta_pet, arquivo_json = _localizar_json(Path(pasta))

    try:
        conteudo = arquivo_json.read_text(encoding="utf-8")
    except OSError as exc:
        raise PetInvalidoError(f"não foi possível ler {arquivo_json}: {exc}", campo="arquivo") from exc

    try:
        dados = json.loads(conteudo)
    except json.JSONDecodeError as exc:
        raise PetInvalidoError(f"JSON inválido em {arquivo_json}: {exc}", campo="arquivo") from exc

    if not isinstance(dados, dict):
        raise PetInvalidoError("raiz do JSON deve ser um objeto", campo="arquivo")

    if "versao" in dados:
        versao = dados["versao"]
        if isinstance(versao, bool) or versao != _VERSAO_SUPORTADA:
            raise PetInvalidoError(
                f"versão {versao!r} não suportada (esperado {_VERSAO_SUPORTADA})",
                campo="versao",
            )

    pet_id = _texto_nao_vazio(dados.get("id"), "id")
    if "/" in pet_id or "\\" in pet_id or ".." in pet_id:
        raise PetInvalidoError(f"id inválido: {pet_id!r}", campo="id")
    nome = _texto_nao_vazio(dados.get("nome"), "nome")

    quadro = dados.get("quadro")
    if not isinstance(quadro, Mapping):
        raise PetInvalidoError("esperado objeto com largura e altura", campo="quadro")
    largura_quadro = _int_positivo(quadro.get("largura"), "quadro.largura")
    altura_quadro = _int_positivo(quadro.get("altura"), "quadro.altura")

    direcao_bruta = dados.get("direcao_arte", "direita")
    if not isinstance(direcao_bruta, str) or direcao_bruta.lower() not in _DIRECOES_TEXTO:
        raise PetInvalidoError(
            f"deve ser 'direita' ou 'esquerda' (recebido {direcao_bruta!r})",
            campo="direcao_arte",
        )
    direcao_arte = _DIRECOES_TEXTO[direcao_bruta.lower()]

    margem_pe = _int_positivo(dados.get("margem_pe", 0), "margem_pe", minimo=0)
    if margem_pe >= altura_quadro:
        raise PetInvalidoError(
            f"deve ser menor que quadro.altura ({altura_quadro}), recebido {margem_pe}",
            campo="margem_pe",
        )

    zoom_base = _int_positivo(dados.get("zoom_base", 1), "zoom_base", minimo=1)
    velocidade = _float_positivo(dados.get("velocidade"), "velocidade")

    folha = _resolver_folha(pasta_pet, dados.get("folha"))
    img_largura, img_altura = _ler_dimensoes_imagem(folha)

    animacoes = _carregar_animacoes(
        dados.get("animacoes"),
        largura_quadro=largura_quadro,
        altura_quadro=altura_quadro,
        img_largura=img_largura,
        img_altura=img_altura,
    )
    comportamento = _validar_comportamento(dados.get("comportamento"), animacoes)

    som = str(dados.get("som") or "").strip().replace("\\", "/").strip("/")
    if ".." in som.split("/"):
        som = ""
    tipos_brutos = dados.get("tipos")
    tipos = tuple(str(t).strip() for t in tipos_brutos if str(t).strip()) if isinstance(tipos_brutos, list) else ()
    poder_bruto = dados.get("poder")
    poder: DefinicaoPoder | None = None
    if isinstance(poder_bruto, Mapping):
        try:
            poder = DefinicaoPoder.de_dict(dict(poder_bruto))
        except ValueError as exc:
            raise PetInvalidoError(str(exc), campo="poder") from exc

    return DefinicaoPet(
        id=pet_id,
        nome=nome,
        folha=folha,
        largura_quadro=largura_quadro,
        altura_quadro=altura_quadro,
        direcao_arte=direcao_arte,
        margem_pe=margem_pe,
        zoom_base=zoom_base,
        velocidade=velocidade,
        animacoes=animacoes,
        comportamento=comportamento,
        voz=str(dados.get("voz") or "miau").strip() or "miau",
        especie=str(dados.get("especie") or "").strip(),
        raca=str(dados.get("raca") or "").strip(),
        cor=str(dados.get("cor") or "").strip(),
        ordem=_ordem_do_menu(dados.get("ordem", 0)),
        som=som,
        tipos=tipos,
        poder=poder,
        numero=max(0, _ordem_do_menu(dados.get("numero", 0))),
    )


def listar_pets(pasta: Path | str, *, ignorar_invalidos: bool = True) -> list[DefinicaoPet]:
    """Lista os pets válidos em ``assets/``, ordenados por ``id``."""
    raiz = Path(pasta)
    if not raiz.is_dir():
        return []

    pets: list[DefinicaoPet] = []
    for subpasta in sorted(raiz.iterdir(), key=lambda p: p.name.lower()):
        if not subpasta.is_dir() or subpasta.name.startswith("."):
            continue
        tem_json = (
            (subpasta / "pet.json").is_file()
            or (subpasta / f"{subpasta.name}.json").is_file()
            or any(subpasta.glob("*.json"))
        )
        if not tem_json:
            continue
        try:
            pets.append(carregar_definicao(subpasta))
        except PetInvalidoError:
            if not ignorar_invalidos:
                raise
            logger.warning("pet ignorado em %s por definição inválida", subpasta, exc_info=True)

    return sorted(pets, key=lambda p: p.id.lower())


# ---------------------------------------------------------------------------
# Reprodutor de sprites com cache de QPixmap e espelhamento
# ---------------------------------------------------------------------------


def _espelhar_horizontal(imagem: QImage) -> QImage:
    """Espelha a QImage horizontalmente sem avisos de depreciação entre versões do Qt 6."""
    from PySide6.QtCore import Qt

    if hasattr(imagem, "flipped"):
        return imagem.flipped(Qt.Orientation.Horizontal)
    return imagem.mirrored(True, False)


class Sprites:
    """Gerencia a animação atual, o espelhamento, o zoom inteiro e o cache de quadros."""

    def __init__(self, definicao: DefinicaoPet, escala_dpi: float = 1.0) -> None:
        self._definicao = definicao
        self._zoom = calcular_zoom(definicao.zoom_base, escala_dpi)
        self._escala_dpi = float(escala_dpi)

        self._folha_imagem: QImage | None = None
        self._cache: dict[tuple[str, int, bool], QPixmap] = {}

        self._direcao: Direcao = definicao.direcao_arte
        self._animacao: Animacao = definicao.animacoes["parado"]
        self._espelhado: bool = False
        self._tempo: float = 0.0
        self.tocar("parado", definicao.direcao_arte)

    @property
    def definicao(self) -> DefinicaoPet:
        return self._definicao

    @property
    def escala_dpi(self) -> float:
        return self._escala_dpi

    @property
    def zoom(self) -> int:
        return self._zoom

    @property
    def largura(self) -> int:
        """Largura do quadro escalado, em pixels físicos."""
        return self._definicao.largura_quadro * self._zoom

    @property
    def altura(self) -> int:
        """Altura do quadro escalado, em pixels físicos."""
        return self._definicao.altura_quadro * self._zoom

    @property
    def margem_pe(self) -> int:
        """Pixels físicos transparentes abaixo das patas no quadro escalado."""
        return self._definicao.margem_pe * self._zoom

    @property
    def velocidade_fisica(self) -> float:
        """Velocidade de caminhada em pixels físicos por segundo."""
        return self._definicao.velocidade * self._zoom

    @property
    def animacao_atual(self) -> Animacao:
        return self._animacao

    @property
    def direcao(self) -> Direcao:
        return self._direcao

    @property
    def espelhado(self) -> bool:
        return self._espelhado

    @property
    def indice_quadro(self) -> int:
        return _calcular_indice_quadro(
            self._tempo,
            self._animacao.quadros,
            self._animacao.fps,
            self._animacao.loop,
        )

    def _resolver_animacao(self, nome: str, direcao: Direcao) -> tuple[Animacao, bool]:
        """Resolve (Animacao, espelhado) aplicando variante por lado e fallback em parado."""
        animacoes = self._definicao.animacoes
        sufixo = _SUFIXO_DIRECAO[direcao]

        variante = animacoes.get(f"{nome}_{sufixo}")
        if variante is not None:
            return variante, False

        base = animacoes.get(nome)
        if base is not None:
            return base, direcao is not self._definicao.direcao_arte

        if nome != "parado":
            return self._resolver_animacao("parado", direcao)
        return animacoes["parado"], direcao is not self._definicao.direcao_arte

    def tocar(self, nome: str, direcao: Direcao) -> None:
        """Seleciona a animação e direção. Não reinicia o relógio se a animação não mudou."""
        if not isinstance(direcao, Direcao):
            raise TypeError(f"direcao deve ser Direcao (recebido {type(direcao).__name__})")
        nova_animacao, novo_espelhado = self._resolver_animacao(str(nome), direcao)
        if nova_animacao is self._animacao and novo_espelhado == self._espelhado and direcao is self._direcao:
            return

        animacao_mudou = nova_animacao.nome != self._animacao.nome
        self._animacao = nova_animacao
        self._espelhado = novo_espelhado
        self._direcao = direcao
        if animacao_mudou:
            self._tempo = 0.0

    def atualizar(self, dt: float) -> None:
        """Avança o relógio da animação em ``dt`` segundos."""
        if isinstance(dt, bool) or not isinstance(dt, (int, float)):
            raise TypeError(f"dt deve ser numérico (recebido {type(dt).__name__})")
        if not math.isfinite(dt) or dt <= 0:
            return
        self._tempo += float(dt)
        if self._animacao.loop:
            ciclo = self._animacao.quadros / self._animacao.fps
            # Evita perda de precisão de float após horas no mesmo estado.
            if ciclo > 0 and self._tempo > ciclo * 10_000:
                self._tempo %= ciclo

    def redimensionar(self, escala_dpi: float) -> None:
        """Recalcula o zoom para um novo DPI e invalida o cache se o zoom mudar."""
        novo_zoom = calcular_zoom(self._definicao.zoom_base, escala_dpi)
        self._escala_dpi = float(escala_dpi)
        if novo_zoom != self._zoom:
            self._zoom = novo_zoom
            self._cache.clear()

    def _carregar_folha(self) -> QImage:
        if self._folha_imagem is not None:
            return self._folha_imagem

        from PySide6.QtGui import QImage

        imagem = QImage(str(self._definicao.folha))
        if imagem.isNull():
            raise PetInvalidoError(
                f"não foi possível decodificar a folha de sprites: {self._definicao.folha}",
                campo="folha",
            )
        self._folha_imagem = imagem.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        return self._folha_imagem

    def _recortar_imagem(self, animacao: Animacao, indice: int, espelhado: bool, largura: int, altura: int) -> QImage:
        from PySide6.QtCore import Qt

        folha = self._carregar_folha()
        w = self._definicao.largura_quadro
        h = self._definicao.altura_quadro
        quadro = folha.copy(indice * w, animacao.linha * h, w, h)
        if espelhado:
            quadro = _espelhar_horizontal(quadro)
        if largura != w or altura != h:
            quadro = quadro.scaled(
                largura,
                altura,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
        return quadro

    def quadro_atual(self) -> QPixmap:
        """Devolve o ``QPixmap`` do quadro atual, escalado em nearest neighbor e em cache."""
        chave = (self._animacao.nome, self.indice_quadro, self._espelhado)
        em_cache = self._cache.get(chave)
        if em_cache is not None:
            return em_cache

        from PySide6.QtGui import QPixmap

        imagem = self._recortar_imagem(
            self._animacao,
            chave[1],
            self._espelhado,
            self.largura,
            self.altura,
        )
        pixmap = QPixmap.fromImage(imagem)
        self._cache[chave] = pixmap
        return pixmap

    def icone(self, tamanho: int = 32) -> QIcon:
        """Gera um ``QIcon`` nítido a partir do primeiro quadro de ``parado`` (útil para a bandeja)."""
        from PySide6.QtGui import QIcon, QPixmap

        anim = self._definicao.animacoes["parado"]
        lado = max(1, int(tamanho))
        imagem = self._recortar_imagem(anim, 0, False, lado, lado)
        return QIcon(QPixmap.fromImage(imagem))
