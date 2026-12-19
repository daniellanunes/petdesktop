"""Monitores, DPI, barra de tarefas e o "chão" em que o pet anda.

Este é o único módulo do projeto que fala com o Win32 para descobrir a geometria
da tela. Ele usa só ``ctypes``, sem ``pywin32``.

Regras de uso (ver docs/ARQUITETURA.md §4.1 e §6 e o ADR 0002):

* **Unidade:** todos os retângulos estão em **pixels físicos**. Isso só vale se o
  processo for Per-Monitor DPI Aware V2. Quem declara isso é o Qt, ao criar o
  ``QApplication``. Por isso, **chame as funções Win32 deste módulo somente depois
  de criar o QApplication**. Antes disso o Windows "virtualiza" as coordenadas e o
  chão sai errado.
* **Chão:** é ``rcWork.bottom`` de cada monitor (``area_trabalho.base``).
  - Barra embaixo: o chão é a faixa da barra, e o pet pisa no topo dela.
  - Barra lateral, no topo ou oculta: ``rcWork.bottom == rcMonitor.bottom``. O chão
    cai sozinho na borda inferior do monitor (altura 0), e o eixo X respeita a
    área de trabalho para não entrar numa barra lateral.
* **Barra de tarefas:** ``SHAppBarMessage`` (ABM_GETTASKBARPOS/ABM_GETSTATE) informa
  a borda e a ocultação automática. Ela serve para diagnóstico e para corrigir o
  resíduo de poucos pixels que a ocultação automática pode deixar no ``rcWork``.
* **Falhas:** nada aqui derruba o loop. Consultas da barra devolvem ``None`` quando
  falham. ``listar_monitores`` tem um fallback de emergência e só levanta
  ``ErroWin32`` se nem isso funcionar. ``VigiaChao.reconsultar`` nunca levanta.

**macOS:** a geometria vem do Qt (``QScreen``), em pontos lógicos, que é a unidade
que o Qt usa para mover janelas e ler o cursor no Mac. ``availableGeometry`` já
desconta a barra de menus e o Dock, então o "chão" é o topo do Dock quando ele está
embaixo, ou a borda inferior da tela quando ele está na lateral ou oculto. A escala
é sempre 1.0: o próprio macOS cuida do Retina. Tela cheia não precisa ser detectada:
apps em tela cheia ganham um Space próprio, onde a janela do pet não aparece.

As funções puras (``calcular_chao``, ``calcular_area_util``,
``ajustar_para_ocultacao``, ``inferir_borda``, ``escolher_monitor``…) não tocam no
Win32. Por isso o módulo pode ser importado e testado em qualquer sistema.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from functools import cache

__all__ = [
    "Borda",
    "BarraTarefas",
    "ErroWin32",
    "EstadoChao",
    "Monitor",
    "Mudanca",
    "Retangulo",
    "VigiaChao",
    "ajustar_para_ocultacao",
    "calcular_area_util",
    "calcular_chao",
    "consultar_barra",
    "escolher_monitor",
    "inferir_borda",
    "listar_monitores",
    "medir_chao",
    "monitor_da_barra",
    "monitor_do_ponto",
    "obter_chao",
    "tela_cheia_ativa",
]

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constantes Win32
# ---------------------------------------------------------------------------

# SHAppBarMessage
_ABM_GETSTATE = 0x00000004
_ABM_GETTASKBARPOS = 0x00000005
_ABS_AUTOHIDE = 0x0000001
_ABS_ALWAYSONTOP = 0x0000002
_ABE_LEFT, _ABE_TOP, _ABE_RIGHT, _ABE_BOTTOM = 0, 1, 2, 3

# Monitores
_MONITORINFOF_PRIMARY = 0x00000001
_MONITOR_DEFAULTTONEAREST = 0x00000002
_MDT_EFFECTIVE_DPI = 0
_CCHDEVICENAME = 32

# Fallback de emergência
_SPI_GETWORKAREA = 0x0030
_SM_CXSCREEN = 0
_SM_CYSCREEN = 1

# SHQueryUserNotificationState: estados que indicam tela cheia ou apresentação.
_QUNS_BUSY = 2                       # app em tela cheia (vídeo, jogo em janela sem borda...)
_QUNS_RUNNING_D3D_FULL_SCREEN = 3    # Direct3D em tela cheia exclusiva
_QUNS_PRESENTATION_MODE = 4          # modo apresentação
_ESTADOS_TELA_CHEIA = frozenset({_QUNS_BUSY, _QUNS_RUNNING_D3D_FULL_SCREEN, _QUNS_PRESENTATION_MODE})

_S_OK = 0
DPI_PADRAO = 96

# Com a barra oculta, o Windows deixa uma tira de ~2 px lógicos para o mouse a
# "acordar". Em alguns casos essa tira aparece descontada do rcWork. Uma folga até
# este limite (px físicos, cobre 2 px a 300 %) com ocultação ativa é tratada como
# resíduo, e o chão vai para a borda do monitor. Folgas maiores são de outra appbar
# acoplada embaixo e são respeitadas.
RESIDUO_MAXIMO_OCULTACAO = 8


class ErroWin32(OSError):
    """Falha irrecuperável ao consultar o Win32 (ou sistema que não é Windows)."""


# ---------------------------------------------------------------------------
# Tipos de dados (puros)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Retangulo:
    """Retângulo em pixels físicos. ``direita`` e ``base`` são exclusivos, como no RECT."""

    esquerda: int
    topo: int
    direita: int
    base: int

    @property
    def largura(self) -> int:
        return self.direita - self.esquerda

    @property
    def altura(self) -> int:
        return self.base - self.topo

    @property
    def vazio(self) -> bool:
        return self.largura <= 0 or self.altura <= 0

    def contem(self, x: int, y: int) -> bool:
        return self.esquerda <= x < self.direita and self.topo <= y < self.base

    def area_intersecao(self, outro: Retangulo) -> int:
        """Área (px²) em comum com ``outro``. Devolve 0 se não houver sobreposição."""
        largura = min(self.direita, outro.direita) - max(self.esquerda, outro.esquerda)
        altura = min(self.base, outro.base) - max(self.topo, outro.topo)
        return largura * altura if largura > 0 and altura > 0 else 0


@dataclass(frozen=True)
class Monitor:
    handle: int                 # HMONITOR (0 no monitor de emergência)
    area_total: Retangulo       # rcMonitor
    area_trabalho: Retangulo    # rcWork (já descontadas a barra e outras appbars)
    escala: float               # DPI efetivo / 96 (1.0, 1.25, 1.5 ...)
    principal: bool
    nome: str = ""              # ex.: r"\\.\DISPLAY1"; ajuda a reencontrar o monitor após hot-plug


class Borda(Enum):
    """Borda do monitor em que a barra de tarefas está acoplada."""

    ESQUERDA = "esquerda"
    SUPERIOR = "superior"
    DIREITA = "direita"
    INFERIOR = "inferior"


_BORDA_POR_ABE = {
    _ABE_LEFT: Borda.ESQUERDA,
    _ABE_TOP: Borda.SUPERIOR,
    _ABE_RIGHT: Borda.DIREITA,
    _ABE_BOTTOM: Borda.INFERIOR,
}


@dataclass(frozen=True)
class BarraTarefas:
    """Situação da barra de tarefas **principal** (a do Shell_TrayWnd)."""

    borda: Borda
    retangulo: Retangulo          # no momento da consulta; oculta, fica quase fora da tela
    oculta_automaticamente: bool
    sempre_no_topo: bool

    @property
    def horizontal(self) -> bool:
        return self.borda in (Borda.INFERIOR, Borda.SUPERIOR)


@dataclass(frozen=True)
class EstadoChao:
    """Tudo o que o pet precisa saber sobre onde pode andar em um monitor."""

    monitor: Monitor
    chao: Retangulo        # faixa do chão; o pet pisa em chao.topo
    area_util: Retangulo   # onde o pet pode existir: X do chão, Y do topo útil até o chão
    barra: BarraTarefas | None

    @property
    def linha(self) -> int:
        """Coordenada Y (px físicos) em que as patas encostam."""
        return self.chao.topo


@dataclass(frozen=True)
class Mudanca:
    """Diferença entre duas medições consecutivas do ``VigiaChao``."""

    anterior: EstadoChao
    atual: EstadoChao

    @property
    def monitor_mudou(self) -> bool:
        return self.anterior.monitor.handle != self.atual.monitor.handle

    @property
    def chao_mudou(self) -> bool:
        return self.anterior.chao != self.atual.chao or self.anterior.area_util != self.atual.area_util

    @property
    def escala_mudou(self) -> bool:
        return self.anterior.monitor.escala != self.atual.monitor.escala

    @property
    def barra_mudou(self) -> bool:
        # Só borda e ocultação contam. O retângulo da barra oculta oscila quando
        # ela desliza para dentro e para fora, e isso não afeta o chão.
        return _resumo_barra(self.anterior.barra) != _resumo_barra(self.atual.barra)

    @property
    def relevante(self) -> bool:
        return self.monitor_mudou or self.chao_mudou or self.escala_mudou or self.barra_mudou


def _resumo_barra(barra: BarraTarefas | None) -> tuple[Borda, bool] | None:
    return None if barra is None else (barra.borda, barra.oculta_automaticamente)


# ---------------------------------------------------------------------------
# Funções puras (testáveis sem Windows)
# ---------------------------------------------------------------------------


def _limitar(valor: int, minimo: int, maximo: int) -> int:
    return max(minimo, min(valor, maximo))


def calcular_chao(area_total: Retangulo, area_trabalho: Retangulo) -> Retangulo:
    """Calcula a faixa do chão de um monitor. Função pura.

    ``topo`` é ``area_trabalho.base`` (onde os pés encostam) e ``base`` é
    ``area_total.base``. Com a barra embaixo, a altura é a da barra. Com a barra
    lateral, no topo ou oculta, a altura é 0 e o chão é a borda inferior do monitor.

    O ``rcWork`` é saneado para caber no ``rcMonitor``. Se vier degenerado, o
    monitor inteiro é usado.
    """
    if area_total.vazio:
        raise ValueError(f"area_total vazia: {area_total}")
    if area_trabalho.vazio:
        area_trabalho = area_total

    esquerda = _limitar(area_trabalho.esquerda, area_total.esquerda, area_total.direita)
    direita = _limitar(area_trabalho.direita, esquerda, area_total.direita)
    if direita <= esquerda:  # rcWork fora do monitor: usa a largura toda
        esquerda, direita = area_total.esquerda, area_total.direita

    topo = _limitar(area_trabalho.base, area_total.topo, area_total.base)
    return Retangulo(esquerda=esquerda, topo=topo, direita=direita, base=area_total.base)


def calcular_area_util(area_total: Retangulo, area_trabalho: Retangulo, chao: Retangulo) -> Retangulo:
    """Região em que o pet pode existir: X do chão, Y do topo útil até a linha do chão."""
    topo_trabalho = area_total.topo if area_trabalho.vazio else area_trabalho.topo
    topo = _limitar(topo_trabalho, area_total.topo, chao.topo)
    return Retangulo(esquerda=chao.esquerda, topo=topo, direita=chao.direita, base=chao.topo)


def ajustar_para_ocultacao(
    area_total: Retangulo, area_trabalho: Retangulo, barra: BarraTarefas | None
) -> Retangulo:
    """Remove o resíduo que a barra embaixo com ocultação automática deixa no rcWork.

    A ocultação automática é uma opção global, que vale para a barra principal e
    para as secundárias. Por isso a regra se aplica a qualquer monitor. Uma folga
    maior que ``RESIDUO_MAXIMO_OCULTACAO`` é outra appbar e é mantida.
    """
    if barra is None or not barra.oculta_automaticamente or barra.borda is not Borda.INFERIOR:
        return area_trabalho
    folga = area_total.base - area_trabalho.base
    if 0 < folga <= RESIDUO_MAXIMO_OCULTACAO:
        return replace(area_trabalho, base=area_total.base)
    return area_trabalho


def inferir_borda(barra: Retangulo, monitor: Retangulo) -> Borda:
    """Deduz a borda pela geometria. Fallback para quando uEdge vem inválido."""
    if barra.largura >= barra.altura:
        distancia_topo = abs(barra.topo - monitor.topo)
        distancia_base = abs(monitor.base - barra.base)
        return Borda.SUPERIOR if distancia_topo < distancia_base else Borda.INFERIOR
    distancia_esquerda = abs(barra.esquerda - monitor.esquerda)
    distancia_direita = abs(monitor.direita - barra.direita)
    return Borda.ESQUERDA if distancia_esquerda < distancia_direita else Borda.DIREITA


def monitor_da_barra(barra: BarraTarefas, monitores: Sequence[Monitor]) -> Monitor | None:
    """Monitor que contém a maior parte da barra, ou ``None`` se ela não tocar nenhum."""
    melhor = max(monitores, key=lambda m: m.area_total.area_intersecao(barra.retangulo), default=None)
    if melhor is None or melhor.area_total.area_intersecao(barra.retangulo) == 0:
        return None
    return melhor


def escolher_monitor(monitores: Sequence[Monitor], x: int, y: int) -> Monitor:
    """Monitor que contém o ponto ou, se nenhum contiver, o mais próximo dele."""
    if not monitores:
        raise ValueError("lista de monitores vazia")
    for monitor in monitores:
        if monitor.area_total.contem(x, y):
            return monitor

    def distancia2(monitor: Monitor) -> int:
        r = monitor.area_total
        dx = max(r.esquerda - x, 0, x - (r.direita - 1))
        dy = max(r.topo - y, 0, y - (r.base - 1))
        return dx * dx + dy * dy

    return min(monitores, key=distancia2)


def _reencontrar(monitores: Sequence[Monitor], handle: int | None, nome: str) -> Monitor:
    """Acha o monitor anterior pelo handle ou pelo nome. Se ele sumiu (hot-plug), usa o principal."""
    if not monitores:
        raise ValueError("lista de monitores vazia")
    if handle is not None:
        for monitor in monitores:
            if monitor.handle == handle:
                return monitor
    if nome:
        for monitor in monitores:
            if monitor.nome == nome:
                return monitor
    return next((m for m in monitores if m.principal), monitores[0])


def _normalizar_principal(monitores: list[Monitor]) -> list[Monitor]:
    """Garante exatamente um principal e ordena: principal primeiro, depois da esquerda para a direita."""
    principais = [m for m in monitores if m.principal]
    if len(principais) != 1:
        # O principal é, por definição, o que contém a origem (0, 0).
        escolhido = next((m for m in monitores if m.area_total.contem(0, 0)), monitores[0])
        monitores = [replace(m, principal=(m is escolhido)) for m in monitores]
    return sorted(monitores, key=lambda m: (not m.principal, m.area_total.esquerda, m.area_total.topo))


def medir_chao(monitor: Monitor, barra: BarraTarefas | None) -> EstadoChao:
    """Monta o ``EstadoChao`` de um monitor a partir de dados já consultados. Função pura."""
    trabalho = ajustar_para_ocultacao(monitor.area_total, monitor.area_trabalho, barra)
    chao = calcular_chao(monitor.area_total, trabalho)
    area_util = calcular_area_util(monitor.area_total, trabalho, chao)
    return EstadoChao(monitor=monitor, chao=chao, area_util=area_util, barra=barra)


# ---------------------------------------------------------------------------
# Ligação com o Win32 (ctypes)
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    from ctypes import wintypes

    class _APPBARDATA(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uCallbackMessage", wintypes.UINT),
            ("uEdge", wintypes.UINT),
            ("rc", wintypes.RECT),
            ("lParam", wintypes.LPARAM),
        ]

    class _MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * _CCHDEVICENAME),
        ]

    _MONITORENUMPROC = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
    )


@dataclass(frozen=True)
class _Api:
    user32: ctypes.WinDLL
    shell32: ctypes.WinDLL
    shcore: ctypes.WinDLL | None   # ausente só em Windows muito antigo


@cache
def _api() -> _Api:
    """Carrega as DLLs e declara argtypes/restype uma única vez.

    Usa instâncias próprias de ``WinDLL``, e não ``ctypes.windll``, para que as
    declarações daqui não conflitem com as de outros módulos (``janela.py``) nem
    com bibliotecas de terceiros.
    """
    if sys.platform != "win32":
        raise ErroWin32("barra_tarefas: API Win32 disponível apenas no Windows")

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
    except OSError:
        shcore = None

    user32.EnumDisplayMonitors.argtypes = [
        wintypes.HDC, ctypes.POINTER(wintypes.RECT), _MONITORENUMPROC, wintypes.LPARAM,
    ]
    user32.EnumDisplayMonitors.restype = wintypes.BOOL

    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFOEXW)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL

    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HMONITOR

    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int

    user32.SystemParametersInfoW.argtypes = [
        wintypes.UINT, wintypes.UINT, ctypes.POINTER(wintypes.RECT), wintypes.UINT,
    ]
    user32.SystemParametersInfoW.restype = wintypes.BOOL

    shell32.SHAppBarMessage.argtypes = [wintypes.DWORD, ctypes.POINTER(_APPBARDATA)]
    shell32.SHAppBarMessage.restype = ctypes.c_size_t      # UINT_PTR

    shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
    shell32.SHQueryUserNotificationState.restype = ctypes.c_long   # HRESULT, checado à mão

    if shcore is not None:
        shcore.GetDpiForMonitor.argtypes = [
            wintypes.HMONITOR, ctypes.c_int, ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT),
        ]
        shcore.GetDpiForMonitor.restype = ctypes.c_long

    return _Api(user32=user32, shell32=shell32, shcore=shcore)


def _de_rect(rect: wintypes.RECT) -> Retangulo:
    return Retangulo(int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


def _escala_do_monitor(api: _Api, handle: int) -> float:
    """DPI efetivo / 96. Em caso de falha, usa 1.0 (o pet só fica menor, nunca quebra)."""
    if api.shcore is None:
        return 1.0
    dpi_x, dpi_y = wintypes.UINT(0), wintypes.UINT(0)
    resultado = api.shcore.GetDpiForMonitor(handle, _MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
    if resultado != _S_OK or dpi_x.value == 0:
        logger.debug("GetDpiForMonitor falhou (hr=%#x); usando escala 1.0", resultado & 0xFFFFFFFF)
        return 1.0
    return dpi_x.value / DPI_PADRAO


def _ler_monitor(api: _Api, handle: int) -> Monitor | None:
    info = _MONITORINFOEXW()
    info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
    if not api.user32.GetMonitorInfoW(handle, ctypes.byref(info)):
        logger.warning("GetMonitorInfoW falhou para %#x (erro %d)", handle, ctypes.get_last_error())
        return None
    area_total = _de_rect(info.rcMonitor)
    if area_total.vazio:
        return None
    return Monitor(
        handle=handle,
        area_total=area_total,
        area_trabalho=_de_rect(info.rcWork),
        escala=_escala_do_monitor(api, handle),
        principal=bool(info.dwFlags & _MONITORINFOF_PRIMARY),
        nome=info.szDevice,
    )


def _monitor_de_emergencia(api: _Api) -> Monitor:
    """Monitor principal montado com GetSystemMetrics/SPI_GETWORKAREA, para quando EnumDisplayMonitors falha."""
    largura = api.user32.GetSystemMetrics(_SM_CXSCREEN)
    altura = api.user32.GetSystemMetrics(_SM_CYSCREEN)
    if largura <= 0 or altura <= 0:
        raise ErroWin32("não foi possível obter as dimensões da tela")
    area_total = Retangulo(0, 0, largura, altura)
    rect = wintypes.RECT()
    if api.user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        area_trabalho = _de_rect(rect)
    else:
        area_trabalho = area_total
    logger.warning("usando monitor de emergência %s", area_total)
    return Monitor(handle=0, area_total=area_total, area_trabalho=area_trabalho, escala=1.0, principal=True)


# ---------------------------------------------------------------------------
# API pública com Win32
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# macOS: geometria pelo Qt (QScreen)
# ---------------------------------------------------------------------------

_NO_MAC = sys.platform == "darwin"


def _de_qrect(rect) -> Retangulo:  # noqa: ANN001 - QRect
    return Retangulo(rect.x(), rect.y(), rect.x() + rect.width(), rect.y() + rect.height())


def _handle_tela(nome: str) -> int:
    """Identificador estável de uma QScreen (o nome não muda enquanto ela estiver conectada)."""
    import zlib

    return zlib.crc32(nome.encode("utf-8")) or 1


def _telas_qt() -> list:
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.instance() is None:
        raise ErroWin32("crie o QApplication antes de consultar as telas")
    return list(QGuiApplication.screens())


def _monitor_da_tela(tela, principal) -> Monitor:  # noqa: ANN001 - QScreen
    nome = tela.name() or tela.model() or "tela"
    return Monitor(
        handle=_handle_tela(nome),
        area_total=_de_qrect(tela.geometry()),
        area_trabalho=_de_qrect(tela.availableGeometry()),
        escala=1.0,
        principal=tela is principal or tela == principal,
        nome=nome,
    )


def _listar_monitores_mac() -> list[Monitor]:
    from PySide6.QtGui import QGuiApplication

    telas = _telas_qt()
    if not telas:
        raise ErroWin32("nenhuma tela disponível")
    principal = QGuiApplication.primaryScreen()
    monitores = [m for t in telas if not (m := _monitor_da_tela(t, principal)).area_total.vazio]
    if not monitores:
        raise ErroWin32("nenhuma tela com área válida")
    return _normalizar_principal(monitores)


def _consultar_dock_mac() -> BarraTarefas | None:
    """Descreve o Dock pela folga entre ``geometry`` e ``availableGeometry`` das telas.

    A barra de menus (topo) não conta. Sem folga embaixo/nas laterais, o Dock está
    oculto (ou em outra tela) e a função devolve ``None``.
    """
    try:
        monitores = _listar_monitores_mac()
    except ErroWin32:
        return None
    melhor: tuple[int, Borda, Retangulo] | None = None
    for m in monitores:
        t, w = m.area_total, m.area_trabalho
        folgas = (
            (t.base - w.base, Borda.INFERIOR, Retangulo(t.esquerda, w.base, t.direita, t.base)),
            (w.esquerda - t.esquerda, Borda.ESQUERDA, Retangulo(t.esquerda, w.topo, w.esquerda, t.base)),
            (t.direita - w.direita, Borda.DIREITA, Retangulo(w.direita, w.topo, t.direita, t.base)),
        )
        for folga, borda, ret in folgas:
            if folga > 0 and (melhor is None or folga > melhor[0]):
                melhor = (folga, borda, ret)
    if melhor is None:
        return None
    return BarraTarefas(borda=melhor[1], retangulo=melhor[2], oculta_automaticamente=False, sempre_no_topo=True)


def _monitor_do_ponto_mac(x: int, y: int) -> Monitor:
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication

    monitores = _listar_monitores_mac()
    tela = QGuiApplication.screenAt(QPoint(x, y))
    if tela is not None:
        handle = _handle_tela(tela.name() or tela.model() or "tela")
        for monitor in monitores:
            if monitor.handle == handle:
                return monitor
    return escolher_monitor(monitores, x, y)


def listar_monitores() -> list[Monitor]:
    """Lista os monitores ativos, com o principal primeiro. Nunca devolve uma lista vazia.

    Levanta ``ErroWin32`` apenas em sistema sem suporte ou se nem o fallback funcionar.
    """
    if _NO_MAC:
        return _listar_monitores_mac()
    api = _api()
    handles: list[int] = []

    # O callback fica numa variável local para sobreviver até o fim da chamada.
    # Ele só coleta handles; qualquer trabalho fica fora, para não haver exceção
    # dentro do callback C.
    @_MONITORENUMPROC
    def _coletar(hmonitor, _hdc, _rect, _dados):  # noqa: ANN001 - assinatura definida pelo ctypes
        if hmonitor:
            handles.append(int(hmonitor))
        return True

    if not api.user32.EnumDisplayMonitors(None, None, _coletar, 0):
        logger.warning("EnumDisplayMonitors falhou (erro %d)", ctypes.get_last_error())

    monitores = [m for h in handles if (m := _ler_monitor(api, h)) is not None]
    if not monitores:
        monitores = [_monitor_de_emergencia(api)]
    return _normalizar_principal(monitores)


def monitor_do_ponto(x: int, y: int) -> Monitor:
    """Monitor que contém (x, y) ou o mais próximo dele. Nunca falha no Windows."""
    x, y = int(x), int(y)
    if _NO_MAC:
        return _monitor_do_ponto_mac(x, y)
    monitores = listar_monitores()
    api = _api()
    try:
        handle = api.user32.MonitorFromPoint(wintypes.POINT(x, y), _MONITOR_DEFAULTTONEAREST)
    except (OSError, ctypes.ArgumentError):  # coordenada fora do intervalo de LONG, por exemplo
        handle = None
    if handle:
        for monitor in monitores:
            if monitor.handle == handle:
                return monitor
    return escolher_monitor(monitores, x, y)


def consultar_barra() -> BarraTarefas | None:
    """Consulta a barra de tarefas principal via SHAppBarMessage.

    Devolve ``None`` se não houver barra, por exemplo com o Explorer reiniciando,
    em outro shell ou em sistema sem suporte. No macOS descreve o Dock. Nunca levanta exceção.
    """
    if _NO_MAC:
        return _consultar_dock_mac()
    try:
        api = _api()
    except ErroWin32:
        return None

    posicao = _APPBARDATA()
    posicao.cbSize = ctypes.sizeof(_APPBARDATA)
    if not api.shell32.SHAppBarMessage(_ABM_GETTASKBARPOS, ctypes.byref(posicao)):
        logger.debug("ABM_GETTASKBARPOS falhou: barra de tarefas indisponível")
        return None
    retangulo = _de_rect(posicao.rc)

    estado = _APPBARDATA()
    estado.cbSize = ctypes.sizeof(_APPBARDATA)
    flags = int(api.shell32.SHAppBarMessage(_ABM_GETSTATE, ctypes.byref(estado)))

    borda = _BORDA_POR_ABE.get(int(posicao.uEdge))
    if borda is None:
        borda = _inferir_borda_pelos_monitores(retangulo)

    return BarraTarefas(
        borda=borda,
        retangulo=retangulo,
        oculta_automaticamente=bool(flags & _ABS_AUTOHIDE),
        sempre_no_topo=bool(flags & _ABS_ALWAYSONTOP),
    )


def _inferir_borda_pelos_monitores(retangulo: Retangulo) -> Borda:
    """Caminho raro: uEdge inválido. A borda é deduzida pelo monitor que contém a barra."""
    try:
        monitores = listar_monitores()
    except ErroWin32:
        return Borda.INFERIOR
    provisoria = BarraTarefas(Borda.INFERIOR, retangulo, False, False)
    monitor = monitor_da_barra(provisoria, monitores) or monitores[0]
    return inferir_borda(retangulo, monitor.area_total)


def obter_chao(monitor: Monitor, barra: BarraTarefas | None = None) -> Retangulo:
    """Faixa do chão do monitor (o pet pisa em ``chao.topo``).

    Se ``barra`` não for informada, a barra é consultada agora. Se a consulta
    falhar, vale só o rcWork, que é o comportamento definido na arquitetura.
    """
    if barra is None:
        barra = consultar_barra()
    return medir_chao(monitor, barra).chao


def tela_cheia_ativa() -> bool:
    """True se houver app em tela cheia ou modo apresentação. Em caso de dúvida, False.

    No macOS é sempre False: o app em tela cheia ocupa um Space próprio e a janela
    do pet (sem ``FullScreenAuxiliary``) já não aparece lá.
    """
    try:
        api = _api()
    except ErroWin32:
        return False
    estado = ctypes.c_int(0)
    if api.shell32.SHQueryUserNotificationState(ctypes.byref(estado)) != _S_OK:
        return False
    return estado.value in _ESTADOS_TELA_CHEIA


# ---------------------------------------------------------------------------
# Reconsulta periódica
# ---------------------------------------------------------------------------


class VigiaChao:
    """Acompanha o chão de um monitor e avisa quando algo muda.

    A barra pode mudar de borda, de tamanho (ícones pequenos, outra escala), ligar
    ou desligar a ocultação, e monitores podem entrar ou sair. Uso típico no
    ``_checar_ambiente`` do ``main``::

        vigia = VigiaChao()                        # depois do QApplication!
        movimento.definir_chao(vigia.estado.chao)
        ...
        if (mudanca := vigia.reconsultar()) is not None:
            if mudanca.escala_mudou: ...          # sprites/janela/movimento.redimensionar
            if mudanca.chao_mudou or mudanca.monitor_mudou:
                movimento.definir_chao(mudanca.atual.chao)

    ``reconsultar`` respeita ``intervalo``. Pode ser chamado a cada tick (é barato
    até vencer o prazo) ou com ``forcar=True`` por um timer próprio. Ele nunca
    levanta exceção: se a consulta falhar, o último estado bom é mantido.
    """

    def __init__(
        self,
        handle_monitor: int | None = None,
        intervalo: float = 1.0,
        *,
        relogio: Callable[[], float] = time.perf_counter,
        fonte_monitores: Callable[[], list[Monitor]] = listar_monitores,
        fonte_barra: Callable[[], BarraTarefas | None] = consultar_barra,
    ) -> None:
        if not intervalo > 0:
            raise ValueError(f"intervalo deve ser > 0 (recebido {intervalo!r})")
        self._intervalo = float(intervalo)
        self._relogio = relogio
        self._fonte_monitores = fonte_monitores
        self._fonte_barra = fonte_barra
        self._falhando = False
        # Na inicialização a falha sobe (ErroWin32). Sem uma medição inicial não há onde pôr o pet.
        self._estado = self._medir(handle_monitor, nome="")
        self._proxima_consulta = self._relogio() + self._intervalo

    @property
    def estado(self) -> EstadoChao:
        """Última medição válida."""
        return self._estado

    def reconsultar(self, forcar: bool = False) -> Mudanca | None:
        """Mede de novo se o intervalo venceu (ou se ``forcar``). Devolve a mudança relevante, se houver."""
        agora = self._relogio()
        if not forcar and agora < self._proxima_consulta:
            return None
        self._proxima_consulta = agora + self._intervalo
        atual = self._estado.monitor
        return self._aplicar(self._medir_com_seguranca(atual.handle, atual.nome))

    def seguir_monitor(self, handle: int) -> Mudanca | None:
        """Passa a acompanhar outro monitor (evolução: andar entre monitores)."""
        self._proxima_consulta = self._relogio() + self._intervalo
        return self._aplicar(self._medir_com_seguranca(handle, nome=""))

    # -- interno -------------------------------------------------------------

    def _medir(self, handle: int | None, nome: str) -> EstadoChao:
        monitores = self._fonte_monitores()
        if not monitores:
            raise ErroWin32("nenhum monitor disponível")
        monitor = _reencontrar(monitores, handle, nome)
        return medir_chao(monitor, self._fonte_barra())

    def _medir_com_seguranca(self, handle: int | None, nome: str) -> EstadoChao | None:
        try:
            estado = self._medir(handle, nome)
        except Exception:  # noqa: BLE001 - regra do projeto: falha de ambiente nunca derruba o loop
            if not self._falhando:  # registra só na transição, para não inundar o log a cada segundo
                logger.warning("falha ao reconsultar o chão; mantendo o último estado", exc_info=True)
            self._falhando = True
            return None
        if self._falhando:
            logger.info("reconsulta do chão voltou a funcionar")
        self._falhando = False
        return estado

    def _aplicar(self, novo: EstadoChao | None) -> Mudanca | None:
        if novo is None:
            return None
        mudanca = Mudanca(anterior=self._estado, atual=novo)
        self._estado = novo
        if mudanca.relevante:
            logger.debug(
                "chão atualizado: monitor=%s linha=%d largura=%d escala=%.2f barra=%s",
                novo.monitor.nome or novo.monitor.handle, novo.linha, novo.chao.largura,
                novo.monitor.escala, _resumo_barra(novo.barra),
            )
            return mudanca
        return None
