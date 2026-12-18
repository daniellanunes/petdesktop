"""Testes de barra_tarefas: funções puras, VigiaChao e Win32 simulada.

A Win32 é trocada por um objeto falso via ``monkeypatch`` em ``barra_tarefas._api``.
As funções falsas recebem os mesmos ``ctypes.byref(...)`` que o código real envia
e preenchem as estruturas (RECT, MONITORINFOEXW, APPBARDATA) como o Windows faria.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, replace
from types import SimpleNamespace

import pytest

from pet_desktop import barra_tarefas as bt
from pet_desktop.barra_tarefas import (
    BarraTarefas,
    Borda,
    ErroWin32,
    Monitor,
    Retangulo as R,
    VigiaChao,
    calcular_chao,
    escolher_monitor,
    inferir_borda,
    medir_chao,
    monitor_da_barra,
)

so_windows = pytest.mark.skipif(
    sys.platform != "win32", reason="as estruturas ctypes.wintypes só existem no Windows"
)

TELA = R(0, 0, 1920, 1080)
DISPLAY1 = r"\\.\DISPLAY1"
DISPLAY2 = r"\\.\DISPLAY2"


def _barra(borda: Borda, ret: R, oculta: bool = False) -> BarraTarefas:
    return BarraTarefas(borda=borda, retangulo=ret, oculta_automaticamente=oculta, sempre_no_topo=True)


def _monitor(handle=1, total=TELA, trabalho=None, escala=1.0, principal=True, nome=DISPLAY1) -> Monitor:
    return Monitor(handle, total, trabalho or total, escala, principal, nome)


# ===========================================================================
# Funções puras
# ===========================================================================


class TestCalcularChao:
    @pytest.mark.parametrize(
        "trabalho, esperado",
        [
            pytest.param(R(0, 0, 1920, 1032), R(0, 1032, 1920, 1080), id="inferior"),
            pytest.param(R(0, 48, 1920, 1080), R(0, 1080, 1920, 1080), id="superior"),
            pytest.param(R(62, 0, 1920, 1080), R(62, 1080, 1920, 1080), id="esquerda"),
            pytest.param(R(0, 0, 1858, 1080), R(0, 1080, 1858, 1080), id="direita"),
            pytest.param(TELA, R(0, 1080, 1920, 1080), id="oculta-sem-residuo"),
        ],
    )
    def test_chao_por_borda(self, trabalho, esperado):
        chao = calcular_chao(TELA, trabalho)
        assert chao == esperado

    def test_barra_inferior_tem_altura_da_barra_e_lateral_tem_altura_zero(self):
        assert calcular_chao(TELA, R(0, 0, 1920, 1032)).altura == 48
        assert calcular_chao(TELA, R(62, 0, 1920, 1080)).altura == 0

    @pytest.mark.parametrize("escala, altura_barra", [(1.0, 48), (1.25, 60), (1.5, 72)])
    def test_pixels_fisicos_sem_conversao_de_dpi(self, escala, altura_barra):
        total = R(0, 0, 2560, 1440)
        monitor = _monitor(total=total, trabalho=R(0, 0, 2560, 1440 - altura_barra), escala=escala)
        estado = medir_chao(monitor, None)
        assert estado.chao == R(0, 1440 - altura_barra, 2560, 1440)
        assert estado.linha == 1440 - altura_barra

    def test_area_trabalho_vazia_usa_monitor_inteiro(self):
        assert calcular_chao(TELA, R(0, 0, 0, 0)) == R(0, 1080, 1920, 1080)

    def test_area_trabalho_fora_do_monitor_usa_largura_toda(self):
        assert calcular_chao(TELA, R(3000, 0, 4000, 1000)) == R(0, 1000, 1920, 1080)

    def test_area_total_vazia_levanta(self):
        with pytest.raises(ValueError):
            calcular_chao(R(0, 0, 0, 0), TELA)

    def test_coordenadas_negativas_de_monitor_secundario(self):
        total = R(-1920, -200, 0, 880)
        assert calcular_chao(total, R(-1920, -200, 0, 832)) == R(-1920, 832, 0, 880)


class TestAreaUtil:
    @pytest.mark.parametrize(
        "trabalho, esperado",
        [
            pytest.param(R(0, 0, 1920, 1032), R(0, 0, 1920, 1032), id="inferior"),
            pytest.param(R(0, 48, 1920, 1080), R(0, 48, 1920, 1080), id="superior"),
            pytest.param(R(62, 0, 1920, 1080), R(62, 0, 1920, 1080), id="esquerda"),
        ],
    )
    def test_area_util(self, trabalho, esperado):
        estado = medir_chao(_monitor(trabalho=trabalho), None)
        assert estado.area_util == esperado
        assert estado.area_util.base == estado.linha


class TestOcultacaoAutomatica:
    @staticmethod
    def _oculta(folga: int) -> BarraTarefas:
        return _barra(Borda.INFERIOR, R(0, 1080 - folga, 1920, 1080 - folga + 48), oculta=True)

    @pytest.mark.parametrize("folga", [1, 2, 3, bt.RESIDUO_MAXIMO_OCULTACAO])
    def test_residuo_vai_para_a_borda_do_monitor(self, folga):
        monitor = _monitor(trabalho=R(0, 0, 1920, 1080 - folga))
        assert medir_chao(monitor, self._oculta(folga)).linha == 1080

    def test_folga_maior_que_o_residuo_e_outra_appbar(self):
        folga = bt.RESIDUO_MAXIMO_OCULTACAO + 1
        monitor = _monitor(trabalho=R(0, 0, 1920, 1080 - folga))
        assert medir_chao(monitor, self._oculta(folga)).linha == 1080 - folga

    def test_sem_ocultacao_a_folga_e_mantida(self):
        monitor = _monitor(trabalho=R(0, 0, 1920, 1078))
        barra = _barra(Borda.INFERIOR, R(0, 1078, 1920, 1080), oculta=False)
        assert medir_chao(monitor, barra).linha == 1078

    def test_ocultacao_em_outra_borda_nao_mexe_na_base(self):
        monitor = _monitor(trabalho=R(0, 2, 1920, 1078))
        barra = _barra(Borda.SUPERIOR, R(0, -46, 1920, 2), oculta=True)
        assert medir_chao(monitor, barra).linha == 1078

    def test_barra_desconhecida_mantem_rcwork(self):
        assert medir_chao(_monitor(trabalho=R(0, 0, 1920, 1078)), None).linha == 1078

    def test_win11_rcwork_igual_ao_monitor(self):
        monitor = _monitor(trabalho=TELA)
        assert medir_chao(monitor, self._oculta(0)).linha == 1080

    def test_ocultacao_vale_para_monitor_secundario(self):
        sec = _monitor(2, R(1920, 0, 4480, 1440), R(1920, 0, 4480, 1437), 1.5, False, DISPLAY2)
        assert medir_chao(sec, self._oculta(2)).linha == 1440


class TestGeometria:
    @pytest.mark.parametrize(
        "barra, borda",
        [
            (R(0, 1032, 1920, 1080), Borda.INFERIOR),
            (R(0, 0, 1920, 48), Borda.SUPERIOR),
            (R(0, 0, 62, 1080), Borda.ESQUERDA),
            (R(1858, 0, 1920, 1080), Borda.DIREITA),
        ],
    )
    def test_inferir_borda(self, barra, borda):
        assert inferir_borda(barra, TELA) is borda

    def test_monitor_da_barra(self):
        prin = _monitor(1)
        sec = _monitor(2, R(1920, 0, 3840, 1080), principal=False, nome=DISPLAY2)
        barra = _barra(Borda.INFERIOR, R(1920, 1032, 3840, 1080))
        assert monitor_da_barra(barra, [prin, sec]) is sec
        fora = _barra(Borda.INFERIOR, R(9000, 0, 9100, 48))
        assert monitor_da_barra(fora, [prin, sec]) is None

    def test_escolher_monitor_contem_ou_mais_proximo(self):
        prin = _monitor(1)
        sec = _monitor(2, R(1920, -360, 4480, 1080), principal=False, nome=DISPLAY2)
        assert escolher_monitor([prin, sec], 3000, -100) is sec
        assert escolher_monitor([prin, sec], 1000, -100) is prin  # vão acima do principal
        with pytest.raises(ValueError):
            escolher_monitor([], 0, 0)


# ===========================================================================
# VigiaChao com fontes injetadas (sem Win32)
# ===========================================================================


class Relogio:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class Fontes:
    def __init__(self, monitores, barra=None) -> None:
        self.monitores = list(monitores)
        self.barra = barra
        self.falhar = False
        self.chamadas = 0

    def listar(self):
        self.chamadas += 1
        if self.falhar:
            raise ErroWin32("falha simulada")
        return list(self.monitores)

    def consultar(self):
        return self.barra


def _vigia(fontes: Fontes, relogio: Relogio | None = None, handle=None) -> VigiaChao:
    return VigiaChao(
        handle, 1.0, relogio=relogio or Relogio(), fonte_monitores=fontes.listar, fonte_barra=fontes.consultar
    )


PRIN = _monitor(1, trabalho=R(0, 0, 1920, 1032))
SEC = _monitor(2, R(1920, 0, 3840, 1080), R(1920, 0, 3840, 1032), 1.5, False, DISPLAY2)


class TestVigiaChao:
    def test_comeca_no_principal(self):
        v = _vigia(Fontes([SEC, PRIN]))
        assert v.estado.monitor.handle == 1
        assert v.estado.linha == 1032

    def test_respeita_intervalo(self):
        relogio, fontes = Relogio(), Fontes([PRIN])
        v = _vigia(fontes, relogio)
        relogio.t = 0.5
        assert v.reconsultar() is None
        assert fontes.chamadas == 1
        relogio.t = 1.0
        assert v.reconsultar() is None  # consultou, mas nada mudou
        assert fontes.chamadas == 2

    def test_forcar_ignora_intervalo(self):
        fontes = Fontes([PRIN])
        v = _vigia(fontes)
        fontes.monitores = [replace(PRIN, area_trabalho=TELA)]
        mudanca = v.reconsultar(forcar=True)
        assert mudanca is not None and mudanca.atual.linha == 1080

    def test_barra_vai_de_baixo_para_a_esquerda(self):
        fontes = Fontes([PRIN], _barra(Borda.INFERIOR, R(0, 1032, 1920, 1080)))
        v = _vigia(fontes)
        fontes.monitores = [replace(PRIN, area_trabalho=R(62, 0, 1920, 1080))]
        fontes.barra = _barra(Borda.ESQUERDA, R(0, 0, 62, 1080))
        mudanca = v.reconsultar(forcar=True)
        assert mudanca.chao_mudou and mudanca.barra_mudou
        assert not mudanca.monitor_mudou and not mudanca.escala_mudou
        assert mudanca.atual.chao == R(62, 1080, 1920, 1080)
        assert v.estado is mudanca.atual

    def test_liga_ocultacao_automatica(self):
        fontes = Fontes([PRIN], _barra(Borda.INFERIOR, R(0, 1032, 1920, 1080)))
        v = _vigia(fontes)
        fontes.monitores = [replace(PRIN, area_trabalho=R(0, 0, 1920, 1078))]
        fontes.barra = _barra(Borda.INFERIOR, R(0, 1078, 1920, 1126), oculta=True)
        mudanca = v.reconsultar(forcar=True)
        assert mudanca.barra_mudou and mudanca.chao_mudou
        assert mudanca.atual.linha == 1080

    def test_retangulo_da_barra_oculta_oscilando_nao_e_mudanca(self):
        trabalho = replace(PRIN, area_trabalho=TELA)
        fontes = Fontes([trabalho], _barra(Borda.INFERIOR, R(0, 1078, 1920, 1126), oculta=True))
        v = _vigia(fontes)
        fontes.barra = _barra(Borda.INFERIOR, R(0, 1032, 1920, 1080), oculta=True)  # deslizou para dentro
        assert v.reconsultar(forcar=True) is None

    def test_mudanca_de_escala(self):
        fontes = Fontes([PRIN])
        v = _vigia(fontes)
        fontes.monitores = [replace(PRIN, escala=1.25)]
        mudanca = v.reconsultar(forcar=True)
        assert mudanca.escala_mudou and not mudanca.chao_mudou

    def test_falha_mantem_ultimo_estado_e_recupera(self):
        fontes = Fontes([PRIN])
        v = _vigia(fontes)
        anterior = v.estado
        fontes.falhar = True
        assert v.reconsultar(forcar=True) is None
        assert v.estado is anterior
        fontes.falhar = False
        fontes.monitores = [replace(PRIN, area_trabalho=TELA)]
        assert v.reconsultar(forcar=True).atual.linha == 1080

    def test_hot_plug_volta_para_o_principal(self):
        fontes = Fontes([PRIN, SEC])
        v = _vigia(fontes, handle=2)
        assert v.estado.monitor.handle == 2
        fontes.monitores = [PRIN]
        mudanca = v.reconsultar(forcar=True)
        assert mudanca.monitor_mudou and mudanca.escala_mudou
        assert mudanca.atual.monitor.handle == 1

    def test_reencontra_pelo_nome_quando_o_handle_muda(self):
        fontes = Fontes([PRIN, SEC])
        v = _vigia(fontes, handle=2)
        fontes.monitores = [PRIN, replace(SEC, handle=22)]
        mudanca = v.reconsultar(forcar=True)
        assert mudanca.atual.monitor.nome == DISPLAY2
        # Comportamento atual: troca só de handle conta como monitor_mudou (ver REVISAO P5).
        assert mudanca.monitor_mudou

    def test_seguir_monitor(self):
        v = _vigia(Fontes([PRIN, SEC]))
        mudanca = v.seguir_monitor(2)
        assert mudanca.monitor_mudou and mudanca.atual.monitor.handle == 2

    @pytest.mark.parametrize("intervalo", [0, -1.0])
    def test_intervalo_invalido(self, intervalo):
        fontes = Fontes([PRIN])
        with pytest.raises(ValueError):
            VigiaChao(None, intervalo, relogio=Relogio(), fonte_monitores=fontes.listar, fonte_barra=fontes.consultar)

    def test_sem_monitores_na_inicializacao_levanta(self):
        with pytest.raises(ErroWin32):
            _vigia(Fontes([]))


# ===========================================================================
# Win32 simulada
# ===========================================================================

H1, H2 = 0x10001, 0x20003


@dataclass
class MonFalso:
    handle: int
    total: tuple[int, int, int, int]
    trabalho: tuple[int, int, int, int]
    dpi: int = 96
    principal: bool = False
    nome: str = DISPLAY1


def _alvo(ref):
    """Objeto apontado por ``ctypes.byref(obj)``."""
    return getattr(ref, "_obj", ref)


def _preencher(rect, valores) -> None:
    rect.left, rect.top, rect.right, rect.bottom = valores


class Win32Falso:
    def __init__(
        self,
        monitores,
        *,
        barra_rc=None,
        uedge=bt._ABE_BOTTOM,
        flags_barra=bt._ABS_ALWAYSONTOP,
        enum_ok=True,
        info_falha=frozenset(),
        tela=(1920, 1080),
        trabalho_spi=None,
        notificacao=1,
        hr_notificacao=0,
        com_shcore=True,
    ) -> None:
        self.monitores = list(monitores)
        self.barra_rc = barra_rc
        self.uedge = uedge
        self.flags_barra = flags_barra
        self.enum_ok = enum_ok
        self.info_falha = info_falha
        self.tela = tela
        self.trabalho_spi = trabalho_spi
        self.notificacao = notificacao
        self.hr_notificacao = hr_notificacao
        self.user32 = SimpleNamespace(
            EnumDisplayMonitors=self._enum,
            GetMonitorInfoW=self._info,
            MonitorFromPoint=self._do_ponto,
            GetSystemMetrics=self._metricas,
            SystemParametersInfoW=self._spi,
        )
        self.shell32 = SimpleNamespace(
            SHAppBarMessage=self._appbar, SHQueryUserNotificationState=self._estado_notificacao
        )
        self.shcore = SimpleNamespace(GetDpiForMonitor=self._dpi) if com_shcore else None

    def _achar(self, handle):
        return next((m for m in self.monitores if m.handle == handle), None)

    def _enum(self, _hdc, _clip, callback, _dados):
        if not self.enum_ok:
            return 0
        for m in self.monitores:
            callback(m.handle, None, None, 0)
        return 1

    def _info(self, handle, ref):
        m = self._achar(handle)
        if m is None or handle in self.info_falha:
            return 0
        info = _alvo(ref)
        _preencher(info.rcMonitor, m.total)
        _preencher(info.rcWork, m.trabalho)
        info.dwFlags = bt._MONITORINFOF_PRIMARY if m.principal else 0
        info.szDevice = m.nome
        return 1

    def _dpi(self, handle, _tipo, ref_x, ref_y):
        m = self._achar(handle)
        if m is None:
            return -2147024809  # E_INVALIDARG
        _alvo(ref_x).value = m.dpi
        _alvo(ref_y).value = m.dpi
        return 0

    def _do_ponto(self, ponto, _flags):
        for m in self.monitores:
            esq, topo, dir_, base = m.total
            if esq <= ponto.x < dir_ and topo <= ponto.y < base:
                return m.handle
        return 0  # o Windows real nunca devolve 0 aqui; força o fallback escolher_monitor

    def _metricas(self, indice):
        return self.tela[indice]

    def _spi(self, _acao, _param, ref, _ini):
        if self.trabalho_spi is None:
            return 0
        _preencher(_alvo(ref), self.trabalho_spi)
        return 1

    def _appbar(self, mensagem, ref):
        if mensagem == bt._ABM_GETTASKBARPOS:
            if self.barra_rc is None:
                return 0
            dados = _alvo(ref)
            dados.uEdge = self.uedge
            _preencher(dados.rc, self.barra_rc)
            return 1
        if mensagem == bt._ABM_GETSTATE:
            return self.flags_barra
        return 0

    def _estado_notificacao(self, ref):
        _alvo(ref).value = self.notificacao
        return self.hr_notificacao


@pytest.fixture
def win32(monkeypatch):
    def instalar(*monitores, **opcoes) -> Win32Falso:
        falso = Win32Falso(monitores, **opcoes)
        monkeypatch.setattr(bt, "_api", lambda: falso)
        return falso

    return instalar


T_1080 = (0, 0, 1920, 1080)


@so_windows
class TestWin32UmMonitor:
    @pytest.mark.parametrize(
        "uedge, trabalho, barra_rc, borda, chao, area_util",
        [
            pytest.param(bt._ABE_BOTTOM, (0, 0, 1920, 1032), (0, 1032, 1920, 1080), Borda.INFERIOR,
                         R(0, 1032, 1920, 1080), R(0, 0, 1920, 1032), id="inferior"),
            pytest.param(bt._ABE_TOP, (0, 48, 1920, 1080), (0, 0, 1920, 48), Borda.SUPERIOR,
                         R(0, 1080, 1920, 1080), R(0, 48, 1920, 1080), id="superior"),
            pytest.param(bt._ABE_LEFT, (62, 0, 1920, 1080), (0, 0, 62, 1080), Borda.ESQUERDA,
                         R(62, 1080, 1920, 1080), R(62, 0, 1920, 1080), id="esquerda"),
            pytest.param(bt._ABE_RIGHT, (0, 0, 1858, 1080), (1858, 0, 1920, 1080), Borda.DIREITA,
                         R(0, 1080, 1858, 1080), R(0, 0, 1858, 1080), id="direita"),
        ],
    )
    def test_barra_em_cada_borda(self, win32, uedge, trabalho, barra_rc, borda, chao, area_util):
        win32(MonFalso(H1, T_1080, trabalho, principal=True), barra_rc=barra_rc, uedge=uedge)
        [monitor] = bt.listar_monitores()
        assert monitor == Monitor(H1, R(*T_1080), R(*trabalho), 1.0, True, DISPLAY1)
        barra = bt.consultar_barra()
        assert barra.borda is borda and not barra.oculta_automaticamente and barra.sempre_no_topo
        assert bt.obter_chao(monitor) == chao
        assert VigiaChao().estado.area_util == area_util

    @pytest.mark.parametrize(
        "trabalho",
        [
            pytest.param((0, 0, 1920, 1078), id="residuo-2px"),
            pytest.param((0, 0, 1920, 1077), id="residuo-3px-150pct"),
            pytest.param(T_1080, id="win11-sem-residuo"),
        ],
    )
    def test_ocultacao_automatica(self, win32, trabalho):
        win32(
            MonFalso(H1, T_1080, trabalho, principal=True),
            barra_rc=(0, 1078, 1920, 1126),
            flags_barra=bt._ABS_AUTOHIDE | bt._ABS_ALWAYSONTOP,
        )
        assert bt.consultar_barra().oculta_automaticamente
        [monitor] = bt.listar_monitores()
        assert bt.obter_chao(monitor).topo == 1080

    @pytest.mark.parametrize("dpi, escala, barra", [(96, 1.0, 48), (120, 1.25, 60), (144, 1.5, 72)])
    def test_escala_vem_do_dpi_e_nao_altera_o_chao(self, win32, dpi, escala, barra):
        win32(MonFalso(H1, (0, 0, 2560, 1440), (0, 0, 2560, 1440 - barra), dpi, True),
              barra_rc=(0, 1440 - barra, 2560, 1440))
        [monitor] = bt.listar_monitores()
        assert monitor.escala == escala
        assert bt.obter_chao(monitor) == R(0, 1440 - barra, 2560, 1440)

    def test_sem_shcore_escala_1(self, win32):
        win32(MonFalso(H1, T_1080, T_1080, 144, True), com_shcore=False)
        assert bt.listar_monitores()[0].escala == 1.0

    def test_sem_barra_usa_so_rcwork(self, win32):
        win32(MonFalso(H1, T_1080, (0, 0, 1920, 1032), principal=True), barra_rc=None)
        assert bt.consultar_barra() is None
        assert bt.obter_chao(bt.listar_monitores()[0]) == R(0, 1032, 1920, 1080)

    def test_uedge_invalido_infere_pela_geometria(self, win32):
        win32(MonFalso(H1, T_1080, (62, 0, 1920, 1080), principal=True), barra_rc=(0, 0, 62, 1080), uedge=99)
        assert bt.consultar_barra().borda is Borda.ESQUERDA

    def test_enum_falha_usa_monitor_de_emergencia(self, win32):
        win32(enum_ok=False, tela=(1920, 1080), trabalho_spi=(0, 0, 1920, 1040))
        assert bt.listar_monitores() == [Monitor(0, R(*T_1080), R(0, 0, 1920, 1040), 1.0, True)]

    def test_emergencia_sem_spi_usa_monitor_inteiro(self, win32):
        win32(enum_ok=False, trabalho_spi=None)
        [m] = bt.listar_monitores()
        assert m.area_trabalho == m.area_total

    def test_sem_dimensoes_levanta(self, win32):
        win32(enum_ok=False, tela=(0, 0))
        with pytest.raises(ErroWin32):
            bt.listar_monitores()

    @pytest.mark.parametrize(
        "estado, hr, esperado",
        [(1, 0, False), (2, 0, True), (3, 0, True), (4, 0, True), (5, 0, False), (2, -2147467259, False)],
    )
    def test_tela_cheia(self, win32, estado, hr, esperado):
        win32(MonFalso(H1, T_1080, T_1080, principal=True), notificacao=estado, hr_notificacao=hr)
        assert bt.tela_cheia_ativa() is esperado


@so_windows
class TestWin32DoisMonitores:
    PRINCIPAL = MonFalso(H1, T_1080, (0, 0, 1920, 1032), 96, True, DISPLAY1)
    SECUNDARIO = MonFalso(H2, (1920, -360, 4480, 1080), (1920, -360, 4480, 1008), 144, False, DISPLAY2)

    def test_lista_principal_primeiro_com_escala_propria(self, win32):
        win32(self.SECUNDARIO, self.PRINCIPAL, barra_rc=(0, 1032, 1920, 1080))
        prin, sec = bt.listar_monitores()
        assert (prin.handle, sec.handle) == (H1, H2)
        assert prin.principal and not sec.principal
        assert (prin.escala, sec.escala) == (1.0, 1.5)
        assert sec.nome == DISPLAY2

    def test_chao_independente_por_monitor(self, win32):
        win32(self.PRINCIPAL, self.SECUNDARIO, barra_rc=(0, 1032, 1920, 1080))
        prin, sec = bt.listar_monitores()
        assert bt.obter_chao(prin) == R(0, 1032, 1920, 1080)
        assert bt.obter_chao(sec) == R(1920, 1008, 4480, 1080)

    def test_monitor_do_ponto(self, win32):
        win32(self.PRINCIPAL, self.SECUNDARIO)
        assert bt.monitor_do_ponto(3000, -100).handle == H2
        assert bt.monitor_do_ponto(500, 500).handle == H1
        assert bt.monitor_do_ponto(1000, -100).handle == H1  # vão: fallback ao mais próximo

    def test_secundario_a_esquerda_com_coordenadas_negativas(self, win32):
        sec = MonFalso(H2, (-2560, 0, 0, 1440), (-2560, 0, 0, 1392), 120, False, DISPLAY2)
        win32(sec, self.PRINCIPAL)
        prin, secundario = bt.listar_monitores()
        assert prin.handle == H1
        assert bt.obter_chao(secundario) == R(-2560, 1392, 0, 1440)
        assert bt.monitor_do_ponto(-100, 500).handle == H2

    def test_sem_flag_de_principal_escolhe_o_que_contem_a_origem(self, win32):
        win32(replace(self.SECUNDARIO), replace(self.PRINCIPAL, principal=False))
        prin, sec = bt.listar_monitores()
        assert prin.handle == H1 and prin.principal and not sec.principal

    def test_dois_principais_vira_um(self, win32):
        win32(self.PRINCIPAL, replace(self.SECUNDARIO, principal=True))
        assert [m.principal for m in bt.listar_monitores()] == [True, False]

    def test_monitor_com_getmonitorinfo_falhando_e_ignorado(self, win32):
        win32(self.PRINCIPAL, self.SECUNDARIO, info_falha={H2})
        assert [m.handle for m in bt.listar_monitores()] == [H1]

    def test_vigia_no_secundario_e_hot_plug(self, win32):
        falso = win32(self.PRINCIPAL, self.SECUNDARIO, barra_rc=(0, 1032, 1920, 1080))
        vigia = VigiaChao(H2)
        assert vigia.estado.linha == 1008
        falso.monitores.remove(self.SECUNDARIO)
        mudanca = vigia.reconsultar(forcar=True)
        assert mudanca.monitor_mudou and mudanca.escala_mudou
        assert mudanca.atual.monitor.handle == H1 and mudanca.atual.linha == 1032
