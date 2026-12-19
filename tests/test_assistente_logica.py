"""Testes da lógica de foco, lembretes, distrações e resumo (sem Qt)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from pet_desktop.distracoes import (
    Acao,
    Distracao,
    Guardiao,
    JanelaInfo,
    distracoes_padrao,
    identificar,
    ler_distracoes,
)
from pet_desktop.foco import ConfigFoco, Evento, Fase, Foco
from pet_desktop.lembretes import AgendaLembretes, Lembrete, TipoLembrete, lembretes_padrao
from pet_desktop.resumo import Resumo

# -- foco --------------------------------------------------------------------


def correr(foco: Foco, t: float, segundos: int) -> tuple[float, list[Evento]]:
    eventos = []
    for _ in range(segundos):
        t += 1
        if (e := foco.avancar(t)) is not None:
            eventos.append(e)
    return t, eventos


def test_ciclo_de_foco_e_pausa_longa():
    foco = Foco(ConfigFoco(2, 1, 3, 2))
    foco.iniciar(0)
    t, ev = correr(foco, 0, 120)
    assert ev == [Evento.PAUSA_COMECOU] and foco.restante == 60 and foco.ciclos_completos == 1
    t, ev = correr(foco, t, 60)
    assert ev == [Evento.FOCO_COMECOU] and foco.focando
    correr(foco, t, 120)
    assert foco.fase is Fase.PAUSA and foco.restante == 180  # pausa longa no 2º ciclo
    assert foco.recolher_focados() == pytest.approx(240)
    assert foco.recolher_focados() == 0


def test_foco_pausado_e_pc_suspenso_nao_contam():
    foco = Foco(ConfigFoco(25))
    foco.iniciar(0)
    foco.avancar(10)
    foco.alternar_pausa(10)
    assert not foco.focando
    foco.avancar(60)
    foco.alternar_pausa(60)
    foco.avancar(61)
    assert foco.restante == 25 * 60 - 11
    foco.avancar(61 + 3600)  # suspenso por 1 h
    assert foco.restante == 25 * 60 - 11 and foco.focando


def test_pular_foco_nao_conta_ciclo():
    foco = Foco()
    foco.iniciar(0)
    assert foco.pular(5) is Evento.PAUSA_COMECOU
    assert foco.ciclos_completos == 0 and foco.texto_restante() == "05:00"


def test_config_de_foco_estranha_vira_valor_valido():
    assert ConfigFoco.de_dict({"foco_min": "abc", "pausa_min": -3}) == ConfigFoco(25, 1, 15, 4)
    assert ConfigFoco.de_dict(None) == ConfigFoco()


# -- lembretes ---------------------------------------------------------------

SEG_9H = datetime(2026, 12, 21, 9, 0)  # segunda-feira


def test_intervalo_vence_uma_vez_mesmo_depois_de_horas():
    agenda = AgendaLembretes([Lembrete("água", minutos=60)], SEG_9H)
    assert agenda.vencidos(SEG_9H + timedelta(minutes=59)) == []
    assert len(agenda.vencidos(SEG_9H + timedelta(hours=8))) == 1
    assert agenda.vencidos(SEG_9H + timedelta(hours=8, minutes=1)) == []


def test_horario_respeita_dias_e_nao_dispara_o_que_passou():
    x = Lembrete("reunião", TipoLembrete.HORARIO, hora="08:30", dias=(0, 1))
    agenda = AgendaLembretes([x], SEG_9H)
    assert agenda.vencidos(SEG_9H) == []  # criado depois das 8:30
    terca = SEG_9H + timedelta(days=1)
    assert agenda.vencidos(terca) == [x]  # PC ligado às 9:00: avisa uma vez
    assert agenda.vencidos(terca + timedelta(hours=1)) == []
    assert agenda.vencidos(SEG_9H + timedelta(days=2)) == []  # quarta não


def test_uma_vez_desliga_e_pode_ser_adiado():
    x = Lembrete("ligar", TipoLembrete.UMA_VEZ, quando=SEG_9H)
    agenda = AgendaLembretes([x], SEG_9H - timedelta(hours=1))
    assert agenda.vencidos(SEG_9H) == [x] and not x.ligado
    agenda.adiar(x.id, 10, SEG_9H)
    assert agenda.vencidos(SEG_9H + timedelta(minutes=9)) == []
    assert agenda.vencidos(SEG_9H + timedelta(minutes=10)) == [x]
    assert agenda.vencidos(SEG_9H + timedelta(minutes=30)) == []


def test_editar_a_lista_nao_zera_os_outros_intervalos():
    a = Lembrete("a", minutos=60)
    agenda = AgendaLembretes([a], SEG_9H)
    agenda.definir([Lembrete.de_dict(a.para_dict()), Lembrete("b", minutos=60)], SEG_9H + timedelta(minutes=30))
    assert [x.texto for x in agenda.vencidos(SEG_9H + timedelta(minutes=60))] == ["a"]


def test_lembrete_vai_e_volta_do_dict():
    x = Lembrete("x", TipoLembrete.HORARIO, hora="14:05", dias=(4,), importante=True, ultimo=SEG_9H)
    assert Lembrete.de_dict(x.para_dict()) == x
    for ruim in ({"texto": " "}, {"texto": "a", "hora": "99:99"}, {"texto": "a", "tipo": "nada"}, {}):
        with pytest.raises((ValueError, KeyError)):
            Lembrete.de_dict(ruim)


def test_so_a_agua_vem_ligada():
    assert [x.id for x in lembretes_padrao() if x.ligado] == ["agua"]


# -- distrações --------------------------------------------------------------

LISTA = distracoes_padrao()


def jan(titulo: str, processo: str = "chrome.exe", hwnd: int = 1) -> JanelaInfo:
    return JanelaInfo(hwnd, processo, titulo)


@pytest.mark.parametrize("titulo,processo,esperado", [
    ("Instagram - Google Chrome", "chrome.exe", "instagram"),
    ("(3) Instagram - Google Chrome", "chrome.exe", "instagram"),
    ("Instagram e mais 3 páginas - Pessoal — Microsoft​ Edge", "msedge.exe", "instagram"),
    ("Instagram and 1 more page - Personal - Microsoft​ Edge", "msedge.exe", "instagram"),
    ("Instagram - Pessoal — Microsoft​ Edge", "msedge.exe", "instagram"),
    ("Fulana (@fulana) • Fotos e vídeos do Instagram — Mozilla Firefox", "firefox.exe", "instagram"),
    ('Fulano no Instagram: "oi" - Google Chrome', "chrome.exe", "instagram"),
    ("Instagram • Direct - Google Chrome", "chrome.exe", "instagram"),
    ("Gatinhos fofos - YouTube - Google Chrome", "chrome.exe", "youtube"),
    ("(1) Página Inicial / X - Google Chrome", "chrome.exe", "x"),
    ("Dança | TikTok - Brave", "brave.exe", "tiktok"),
    ("Instagram", "applicationframehost.exe", "instagram"),
    ("qualquer", "tiktok.exe", "tiktok"),
])
def test_reconhece_distracao(titulo, processo, esperado):
    achada = identificar(jan(titulo, processo), LISTA)
    assert achada is not None and achada.id == esperado


@pytest.mark.parametrize("titulo,processo", [
    ("Campanha Instagram - Documentos Google - Google Chrome", "chrome.exe"),
    ("Instagram - Documentos Google - Google Chrome", "chrome.exe"),
    ("instagram - Pesquisa Google - Google Chrome", "chrome.exe"),
    ("Métricas do Instagram da loja - Google Chrome", "chrome.exe"),
    ("YouTube Music - Google Chrome", "chrome.exe"),
    ("instagram.py - projeto - Visual Studio Code", "code.exe"),
    ("Instagram", "notepad.exe"),
    ("Plano X - Google Chrome", "chrome.exe"),
    ("", "chrome.exe"),
])
def test_nao_confunde_trabalho_com_distracao(titulo, processo):
    assert identificar(jan(titulo, processo), LISTA) is None


def test_distracao_desligada_e_cadastrada():
    assert identificar(jan("Instagram"), [Distracao("instagram", "Instagram", False)]) is None
    meus = ler_distracoes([{"nome": "Reddit"}, {"nome": "Steam"}, "lixo", {}])
    assert len(meus) == 2
    assert identificar(jan("r/brasil - Reddit - Google Chrome"), meus).nome == "Reddit"
    assert identificar(jan("Biblioteca", "steam.exe"), meus).nome == "Steam"


def test_guardiao_avisa_conta_e_fecha():
    g = Guardiao(LISTA)
    insta = jan("Instagram")
    assert g.atualizar(0.0, insta, True) is None
    assert g.atualizar(0.7, insta, True) is Acao.AVISAR
    assert g.atualizar(3.0, insta, True) is None and 2 < g.restante(3.0) < 3
    assert g.atualizar(5.8, insta, True) is Acao.FECHAR and g.confere(insta)
    assert not g.confere(jan("Planilha")) and not g.confere(jan("Instagram", hwnd=2))
    assert g.atualizar(6.0, jan("Planilha"), True) is Acao.FECHOU
    assert g.vezes == 1 and g.contagem() == 4.0


def test_guardiao_desiste_se_a_pessoa_sair_sozinha():
    g = Guardiao(LISTA)
    g.atualizar(0, jan("Instagram"), True)
    g.atualizar(1, jan("Instagram"), True)
    assert g.atualizar(2, jan("Planilha"), True) is Acao.DESISTIU and g.vezes == 0


def test_guardiao_ignora_passagem_rapida():
    g = Guardiao(LISTA)
    g.atualizar(0, jan("Instagram"), True)
    assert g.atualizar(0.3, jan("Planilha"), True) is None and not g.ocupado


def test_guardiao_so_age_no_foco_e_respeita_liberacao():
    g, insta = Guardiao(LISTA), jan("Instagram")
    for t in range(10):
        assert g.atualizar(t, insta, False) is None
    g.atualizar(10, insta, True)
    assert g.atualizar(11, insta, True) is Acao.AVISAR
    g.liberar(11, 300)
    assert all(g.atualizar(t, insta, True) is None for t in range(12, 311))
    g.atualizar(312, insta, True)
    assert g.atualizar(313, insta, True) is Acao.AVISAR
    g.liberar(313)  # "é trabalho": até o fim do foco
    assert all(g.atualizar(t, insta, True) is None for t in range(314, 9000, 50))
    g.reiniciar()
    g.atualizar(9001, insta, True)
    assert g.atualizar(9002, insta, True) is Acao.AVISAR


def test_guardiao_so_avisar_e_falha_ao_fechar_dao_um_descanso():
    insta = jan("Instagram")
    g = Guardiao(LISTA, fechar=False)
    g.atualizar(0, insta, True)
    g.atualizar(1, insta, True)
    assert g.atualizar(7, insta, True) is Acao.DESISTIU
    assert g.atualizar(30, insta, True) is None and g.vezes == 0
    g = Guardiao(LISTA)
    g.atualizar(0, insta, True)
    g.atualizar(1, insta, True)
    assert g.atualizar(6.1, insta, True) is Acao.FECHAR
    assert g.atualizar(9, insta, True) is Acao.NAO_FECHOU
    assert g.atualizar(20, insta, True) is None and g.vezes == 0


# -- resumo ------------------------------------------------------------------


def test_resumo_zera_no_dia_seguinte():
    hoje = date(2026, 12, 19)
    r = Resumo(hoje.isoformat(), 3900, 2, 3, 4)
    assert r.texto_foco() == "1 h 05 min"
    assert Resumo.de_dict(r.para_dict(), hoje) == r
    assert Resumo.de_dict(r.para_dict(), hoje + timedelta(days=1)).agua == 0
    assert Resumo.de_dict("lixo", hoje).ciclos == 0
    assert Resumo.de_dict({"dia": hoje.isoformat()}, hoje).ciclos == 0
