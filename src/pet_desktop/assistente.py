"""Assistente: foco, lembretes com som e o pet guardião, ligados ao app.

Tem um relógio próprio (``_timer``), separado do loop dos pets: os lembretes continuam
valendo com os pets ocultos, pausados ou escondidos por um programa em tela cheia.

Regras principais:
  - no foco, os pets ficam quietos e lembretes comuns esperam a pausa;
  - em tela cheia sai só uma notificação, sem som, e o balão aparece depois;
  - só um pet dá o recado: o selecionado (o mesmo do menu);
  - o guardião só age durante o foco e manda fechar uma vez por distração.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QRect, Qt, QTimer

from pet_desktop import macos
from pet_desktop.distracoes import Acao, Distracao, Guardiao, JanelaInfo, identificar, ler_distracoes
from pet_desktop.foco import ConfigFoco, Evento, Fase, Foco
from pet_desktop.janela_aviso import JanelaAviso, JanelaContador
from pet_desktop.janela_ativa import SistemaJanelas, sistema_de_janelas
from pet_desktop.lembretes import ID_AGUA, AgendaLembretes, Lembrete, TipoLembrete, lembretes_padrao
from pet_desktop.resumo import Resumo
from pet_desktop.sons import Sons, som_da_voz

if TYPE_CHECKING:
    from pet_desktop.main import Aplicacao, PetVivo

__all__ = ["Assistente"]

logger = logging.getLogger(__name__)

_INTERVALO_MS = 200
_REPETIR_SOM_S = 60.0
_VEZES_SOM = 3  # sem resposta, toca 3 vezes e desiste
_ADIAR_MIN = 10
_DEIXAR_MIN = 5
_FICOU_TRABALHANDO_S = 15.0  # tempo numa janela para ela virar "o programa de trabalho"
_SALVAR_RESUMO_S = 30.0
_DURACAO_RECADO_S = 25.0


class Assistente(QObject):
    def __init__(self, app: Aplicacao, *, janelas: SistemaJanelas | None = None) -> None:
        super().__init__(app)
        self.app = app
        agora = datetime.now()
        self.foco = Foco(ConfigFoco.de_dict(self._ler("foco")))
        self.agenda = AgendaLembretes(self._ler_lembretes(), agora)
        self.guardiao = Guardiao(
            ler_distracoes(self._ler("distracoes")), fechar=app._ler_bool_salvo("guardiao_fechar", True)
        )
        self.resumo = Resumo.de_dict(self._ler("resumo"), agora.date())
        self.sons = Sons(
            app.pasta_assets / "sons",
            volume=self._ler_volume(),
            mudo=app._ler_bool_salvo("som_mudo", False),
            ambiente=app._ler_bool_salvo("som_pets_sempre", False),
        )
        self.janelas = janelas or sistema_de_janelas()
        self._pediu_permissao = False

        self._aviso = JanelaAviso()
        self._aviso.respondeu.connect(self._ao_responder)
        self._contador = JanelaContador()
        self._tipo_aviso: str | None = None  # "guardiao" | "lembrete" | "recado"
        self._lembrete: Lembrete | None = None
        self._aviso_desde = 0.0
        self._toques = 0
        self._fila: list[str] = []  # ids dos lembretes esperando a vez
        self._notificados: set[str] = set()  # já avisados por notificação em tela cheia
        self._porta_voz: PetVivo | None = None  # pet em missão de guardião

        self._trabalho: int | None = None  # janela para onde voltar
        self._janela_vista: tuple[int, float] = (0, 0.0)
        self._pediu_fechar = False
        self._resumo_salvo_em = 0.0
        self._config = None

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer.setInterval(_INTERVALO_MS)
        self._timer.timeout.connect(self.tick)
        self._timer.start()

    # -- Estado consultado pela Aplicacao -------------------------------------

    @property
    def focando(self) -> bool:
        return self.foco.focando

    @property
    def precisa_aparecer(self) -> bool:
        """O guardião está agindo: o pet aparece mesmo sobre um vídeo em tela cheia."""
        return self._tipo_aviso == "guardiao" or self._porta_voz is not None

    @property
    def em_tela_cheia(self) -> bool:
        """Há um app em tela cheia escondendo os pets."""
        if self.app._em_tela_cheia or not macos.NO_MAC or self.precisa_aparecer:
            return self.app._em_tela_cheia
        janela = self.app.selecionado.janela
        return janela.isVisible() and not macos.na_mesa_ativa(janela)

    # -- Foco --------------------------------------------------------------------

    def iniciar_foco(self, foco_min: int | None = None, pausa_min: int | None = None) -> None:
        """Começa um foco com os tempos dados, ou com os da configuração."""
        salvo = ConfigFoco.de_dict(self._ler("foco"))
        config = ConfigFoco(
            foco_min or salvo.foco_min, pausa_min or salvo.pausa_min, salvo.pausa_longa_min, salvo.ciclos
        )
        self.foco.iniciar(time.time(), config)
        self._trabalho = None
        self._janela_vista = (0, 0.0)
        self._comecar_foco()
        vigia_algo = any(d.ligada for d in self.guardiao.distracoes)
        if vigia_algo and not self._pediu_permissao and not self.janelas.permitido():
            self._pediu_permissao = True  # uma vez por execução; o foco funciona sem ela
            self.janelas.pedir_permissao()

    def alternar_pausa_foco(self) -> None:
        self.foco.alternar_pausa(time.time())
        self._sincronizar()

    def pular_etapa(self) -> None:
        self._tratar_evento(self.foco.pular(time.time()), completo=False)

    def encerrar_foco(self) -> None:
        if not self.foco.ativo:
            return
        self._somar_foco(salvar=True)
        self.foco.encerrar()
        self._fechar_aviso("recado")
        self._sincronizar()

    def _comecar_foco(self) -> None:
        self.guardiao.reiniciar()
        self._fechar_aviso("recado")
        for pet in self.app.vivos:
            self.app.cancelar_convivio_de(pet)
        self._avisar_rapido("sininho_foco", f"Bora focar! {self.foco.config.foco_min} min 🎯", "bora focar!")
        self._sincronizar()

    def _tratar_evento(self, evento: Evento | None, *, completo: bool) -> None:
        if evento is None:
            return
        self._somar_foco(salvar=not completo)
        if evento is Evento.FOCO_COMECOU:
            self._comecar_foco()
            return
        if completo:
            self.resumo.ciclos += 1
            self._salvar_resumo()
        minutos = round(self.foco.restante / 60)
        texto = f"Hora da pausa: {minutos} min! 🎉\nLevanta e respira um pouco."
        self._avisar_rapido("sininho_pausa", texto, "pausa! ♥")
        if self._pets_na_tela() and self._tipo_aviso is None:
            self._abrir_aviso("recado", texto, [("ok", "Beleza"), ("pular", "Pular pausa")])
            for pet in self.app.vivos:
                pet.comemorar()
        self._sincronizar()

    def _avisar_rapido(self, som: str, notificacao: str, reacao: str) -> None:
        """Som + balãozinho do pet; com os pets fora da tela, uma notificação."""
<<<<<<< HEAD
        if not self.em_tela_cheia:
=======
        if not self.app._em_tela_cheia:
>>>>>>> origin/main
            # quem tem som próprio avisa com ele; os outros usam o sininho
            self.sons.tocar(self.app.selecionado.definicao.som or som)
        if self._pets_na_tela():
            self.app.selecionado.janela.mostrar_reacao(reacao, 2500)
        else:
            self._notificar("pet-desktop", notificacao)

    def _somar_foco(self, *, salvar: bool) -> None:
        segundos = self.foco.recolher_focados()
        self.resumo.segundos_focados += segundos
        agora = time.monotonic()
        if salvar or (segundos and agora - self._resumo_salvo_em >= _SALVAR_RESUMO_S):
            self._salvar_resumo()

    # -- Relógio -----------------------------------------------------------------

    def tick(self) -> None:
        agora = datetime.now()
        if self.resumo.dia != agora.date().isoformat():
            self.resumo = Resumo(agora.date().isoformat())

        self._tratar_evento(self.foco.avancar(time.time()), completo=True)
        self._somar_foco(salvar=False)

        vencidos = self.agenda.vencidos(agora)
        if vencidos:
            self._salvar_lembretes()
            for x in vencidos:
                if x.id not in self._fila and (self._lembrete is None or self._lembrete.id != x.id):
                    self._fila.append(x.id)

        self._vigiar()
        self._cuidar_dos_lembretes()
        self._atualizar_contador()
        self.acompanhar()

    def acompanhar(self) -> None:
        """Balão e contador seguem o pet (chamado também a cada quadro do loop)."""
        aviso, contador = self._aviso.isVisible(), self._contador.isVisible()
        if not (aviso or contador):
            return
        if self._porta_voz is not None and self._porta_voz not in self.app.vivos:
            self._porta_voz = None  # foi removido no meio da missão
        pet = self._porta_voz or self.app.selecionado
        if aviso:
            pet.janela.calar()  # dois balões no mesmo lugar, não
        total = pet.vigia.estado.monitor.area_total
        tela = QRect(total.esquerda, total.topo, total.largura, total.altura)
        if self._pets_na_tela():
            alvo = pet.janela.geometry()
        else:  # pets ocultos: no canto, perto do relógio
            alvo = QRect(tela.right() - 220, tela.bottom() - 60, 1, 1)
        if aviso:
            self._aviso.acompanhar(alvo, tela)
        if contador:
            self._contador.acompanhar(alvo, tela)

    def _atualizar_contador(self) -> None:
        ocupado = self._aviso.isVisible() or self.app.selecionado.janela.falando
        if not self.foco.ativo or not self._pets_na_tela() or ocupado:
            self._contador.hide()
            return
        descanso = self.foco.fase is Fase.PAUSA
        icone = "⏸" if self.foco.pausado else ("☕" if descanso else "🎯")
        self._contador.mostrar(f"{icone} {self.foco.texto_restante()}", descanso=descanso, escala=self._escala())

    # -- Lembretes ---------------------------------------------------------------

    def _cuidar_dos_lembretes(self) -> None:
        agora = time.monotonic()
        if self._tipo_aviso == "recado" and agora - self._aviso_desde >= _DURACAO_RECADO_S:
            self._fechar_aviso()
        if self._tipo_aviso == "lembrete":
            if not self._pets_na_tela():  # sumiram no meio do aviso: volta para a fila
                assert self._lembrete is not None
                self._fila.insert(0, self._lembrete.id)
                self._fechar_aviso()
            elif agora - self._aviso_desde >= _REPETIR_SOM_S * self._toques:
                if self._toques >= _VEZES_SOM:
                    self._fechar_aviso()
                else:
                    self._toques += 1
                    self._tocar_voz()
            return
        if self._tipo_aviso is not None:
            return

        for id_ in list(self._fila):
            lembrete = self.agenda.achar(id_)
            if lembrete is None:  # foi removido enquanto esperava
                self._fila.remove(id_)
                continue
            if self.focando and not lembrete.importante:
                continue
            if self.em_tela_cheia:
                if id_ not in self._notificados:
                    self._notificados.add(id_)
                    self._notificar("Lembrete", lembrete.texto)
                continue  # o balão espera sair da tela cheia
            self._fila.remove(id_)
            self._notificados.discard(id_)
            self._tocar_voz()
            if not self._pets_na_tela():
                self._notificar("Lembrete", lembrete.texto)
                continue
            self._lembrete = lembrete
            self._toques = 1
            self._abrir_aviso(
                "lembrete", lembrete.texto, [("feito", "Feito"), ("adiar", f"Adiar {_ADIAR_MIN} min")]
            )
            self.app.selecionado.chamar_atencao()
            return

    # -- Guardião ------------------------------------------------------------------

    def _vigiar(self) -> None:
        agora = time.monotonic()
        if not self.focando and not self.guardiao.ocupado:
            return
        janela = self.janelas.ativa() if self.focando else None
        self._lembrar_trabalho(janela, agora)
        alvo, anterior = self.guardiao.alvo, self.guardiao.janela
        acao = self.guardiao.atualizar(agora, janela, self.focando)

        if acao is Acao.AVISAR:
            self._avisar_distracao()
        elif acao is Acao.FECHAR:
            self._pediu_fechar = False
        elif acao is Acao.FECHOU:
            self._distracao_fechou(anterior, alvo, agora)
        elif acao is Acao.NAO_FECHOU:
            self._terminar_missao("essa eu não consegui fechar…")
        elif acao is Acao.DESISTIU:
            self._terminar_missao("isso aí! ♥" if self.focando else "")

        if self.guardiao.contando:
            self._aviso.atualizar_texto(self._texto_guardiao(agora))
        elif self.guardiao.ocupado and self._tipo_aviso == "guardiao" and not self._pediu_fechar:
            self._tentar_fechar()

    def _texto_guardiao(self, agora: float) -> str:
        nome = self.guardiao.alvo.nome if self.guardiao.alvo else ""
        chamado = ("Ei! Bora focar! 🐾", "De novo?! Foco! 😾", "Grrr! FOCO! 😡")[min(self.guardiao.vezes, 2)]
        if not self.guardiao.fechar:
            return f"{chamado}\n{nome} fica para a pausa."
        return f"{chamado}\nVou fechar: {nome} em {int(self.guardiao.restante(agora)) + 1}"

    def _avisar_distracao(self) -> None:
        if self._tipo_aviso == "lembrete" and self._lembrete is not None:
            self._fila.insert(0, self._lembrete.id)  # volta depois
        self._fechar_aviso()
        self._porta_voz = self.app.selecionado
        self._tipo_aviso = "guardiao"
        self.app._checar_ambiente()  # traz o pet de volta se ele sumiu pela tela cheia
        self._porta_voz.janela.definir_sobre_tela_cheia(True)
        janela = self.guardiao.janela
        if janela is not None and self._pets_na_tela() and not self.app._pausado:
            self._porta_voz.correr_para(*janela.centro)
        self._abrir_aviso(
            "guardiao",
            self._texto_guardiao(time.monotonic()),
            [("trabalho", "É trabalho"), ("deixar", f"Deixa {_DEIXAR_MIN} min")],
        )
        self._tocar_voz()

    def _tentar_fechar(self) -> None:
        """Fecha a distração uma única vez, conferindo a janela no último instante."""
        janela = self.janelas.ativa()
        if not self.guardiao.confere(janela):
            return
        assert janela is not None
        if self.janelas.fechar(janela):
            self._pediu_fechar = True
            if self._porta_voz is not None:
                self._porta_voz.dar_o_bote()

    def _distracao_fechou(self, janela: JanelaInfo | None, alvo: Distracao | None, agora: float) -> None:
        if self._pediu_fechar:
            self.resumo.barradas += 1
            self._salvar_resumo()
        novo = self.guardiao.alvo
        if novo is not None and alvo is not None and novo.id == alvo.id and janela and not janela.navegador:
            # Outra janela do mesmo app: deve ser "deseja salvar?". A resposta é da pessoa.
            self.guardiao.liberar(agora, Guardiao.DESCANSO_S)
        elif (
            self._pediu_fechar and self._trabalho is not None
            and janela is not None and self._trabalho != janela.hwnd
        ):
            self.janelas.trazer_para_frente(self._trabalho)
        self._terminar_missao("bora trabalhar!" if self._pediu_fechar else "isso aí! ♥")

    def _terminar_missao(self, reacao: str) -> None:
        self._fechar_aviso("guardiao")
        pet, self._porta_voz = self._porta_voz, None
        self._pediu_fechar = False
        if pet is not None and pet in self.app.vivos:
            pet.janela.definir_sobre_tela_cheia(False)
            pet.largar_missao()
            if reacao:
                pet.janela.mostrar_reacao(reacao, 2200)

    def _lembrar_trabalho(self, janela: JanelaInfo | None, agora: float) -> None:
        if janela is None or not janela.titulo or self.guardiao.ocupado:
            return
        if janela.processo in ("explorer.exe", "finder") or identificar(janela, self.guardiao.distracoes) is not None:
            return
        if self._trabalho is None:
            self._trabalho = janela.hwnd
        if self._janela_vista[0] != janela.hwnd:
            self._janela_vista = (janela.hwnd, agora)
        elif agora - self._janela_vista[1] >= _FICOU_TRABALHANDO_S:
            self._trabalho = janela.hwnd

    # -- Balão ---------------------------------------------------------------------

    def _abrir_aviso(self, tipo: str, texto: str, botoes: list[tuple[str, str]]) -> None:
        self._tipo_aviso = tipo
        self._aviso_desde = time.monotonic()
        self._contador.hide()
        self._aviso.sobre_tela_cheia = tipo == "guardiao"
        self._aviso.mostrar(texto, botoes, self._escala())
        self.acompanhar()

    def _fechar_aviso(self, tipo: str | None = None) -> None:
        if tipo is not None and self._tipo_aviso != tipo:
            return
        self._tipo_aviso = None
        self._lembrete = None
        self._aviso.hide()

    def _ao_responder(self, botao: str) -> None:
        if self._tipo_aviso == "guardiao":
            segundos = _DEIXAR_MIN * 60.0 if botao == "deixar" else None
            self.guardiao.liberar(time.monotonic(), segundos)
            self._terminar_missao("tá bom… 5 min!" if botao == "deixar" else "ok, trabalho!")
            return
        if self._tipo_aviso == "lembrete" and self._lembrete is not None:
            lembrete, agora = self._lembrete, datetime.now()
            if botao == "adiar":
                self.agenda.adiar(lembrete.id, _ADIAR_MIN, agora)
                self._salvar_lembretes()
            else:
                if lembrete.id == ID_AGUA:
                    self.resumo.agua += 1
                    self._salvar_resumo()
                self.app.selecionado.janela.mostrar_reacao("♥", 1500)
        self._fechar_aviso()
        if botao == "pular":
            self.pular_etapa()

    # -- Auxiliares ----------------------------------------------------------------

    def _pets_na_tela(self) -> bool:
        return self.app._visivel_usuario and not self.em_tela_cheia

    def _escala(self) -> float:
        return (self._porta_voz or self.app.selecionado).vigia.estado.monitor.escala

    def _tocar_voz(self) -> None:
        pet = self._porta_voz or self.app.selecionado
        self.sons.tocar(som_da_voz(pet.definicao.voz, pet.definicao.som))

    def _notificar(self, titulo: str, texto: str) -> None:
        if self.app.bandeja is not None:
            self.app.bandeja.notificar(titulo, texto)

    def _sincronizar(self) -> None:
        if self.app.bandeja is not None:
            self.app.bandeja.definir_foco(self.foco.ativo, self.foco.pausado, self.foco.fase is Fase.PAUSA)
        self._atualizar_contador()
        self.acompanhar()

    # -- Configuração ----------------------------------------------------------------

    def abrir_config(self) -> None:
        from pet_desktop.janela_config import JanelaConfig

        if self._config is None:
            self._config = JanelaConfig(self)
            self._config.finished.connect(self._ao_fechar_config)
        self._config.show()
        self._config.raise_()
        self._config.activateWindow()

    def _ao_fechar_config(self) -> None:
        if self._config is not None:
            self._config.deleteLater()
            self._config = None

    def aplicar_config(
        self,
        *,
        foco: ConfigFoco,
        lembretes: list[Lembrete],
        distracoes: list[Distracao],
        fechar: bool,
        volume: int,
        mudo: bool,
        sons_dos_pets: bool = False,
    ) -> None:
        """Grava e passa a usar. Um foco em andamento mantém a etapa atual."""
        agora = datetime.now()
        for x in lembretes:
            atual = self.agenda.achar(x.id)
            mesmo_horario = atual is not None and (atual.tipo, atual.hora, atual.dias, atual.quando) == (
                x.tipo, x.hora, x.dias, x.quando
            )
            if atual is not None and mesmo_horario and (atual.ligado or not x.ligado):
                x.ultimo, x.adiado = atual.ultimo, atual.adiado
            else:
                x.ultimo, x.adiado = agora, None
            if x.tipo is TipoLembrete.UMA_VEZ and (x.quando is None or x.quando <= agora):
                x.ligado = False
        self.agenda.definir(lembretes, agora)
        self.guardiao.distracoes = list(distracoes)
        self.guardiao.fechar = fechar
        self.sons.volume, self.sons.mudo = volume, mudo
        self.sons.ambiente = sons_dos_pets

        self._gravar("foco", foco.para_dict())
        self._salvar_lembretes()
        self._gravar("distracoes", [asdict(d) for d in distracoes])
        s = self.app.settings
        s.setValue("guardiao_fechar", fechar)
        s.setValue("som_volume", volume)
        s.setValue("som_mudo", mudo)
        s.setValue("som_pets_sempre", sons_dos_pets)
        self._sincronizar()

    def config_foco_salva(self) -> ConfigFoco:
        return ConfigFoco.de_dict(self._ler("foco"))

    def _ler(self, chave: str) -> object:
        bruto = self.app.settings.value(chave, "")
        try:
            return json.loads(str(bruto)) if bruto else None
        except ValueError:
            logger.warning("configuração %r inválida; usando o padrão", chave)
            return None

    def _gravar(self, chave: str, valor: object) -> None:
        self.app.settings.setValue(chave, json.dumps(valor, ensure_ascii=False))

    def _ler_volume(self) -> int:
        try:
            return max(0, min(int(self.app.settings.value("som_volume", 70)), 100))
        except (TypeError, ValueError):
            return 70

    def _ler_lembretes(self) -> list[Lembrete]:
        dados = self._ler("lembretes")
        if not isinstance(dados, list):
            return lembretes_padrao()
        lista = []
        for d in dados:
            try:
                lista.append(Lembrete.de_dict(d))
            except (KeyError, TypeError, ValueError, AttributeError):
                logger.warning("lembrete salvo inválido, ignorado")
        return lista

    def _salvar_lembretes(self) -> None:
        self._gravar("lembretes", [x.para_dict() for x in self.agenda.lembretes])

    def _salvar_resumo(self) -> None:
        self._resumo_salvo_em = time.monotonic()
        self._gravar("resumo", self.resumo.para_dict())

    def limpar_recursos(self) -> None:
        self._timer.stop()
        if self.foco.ativo:
            self._somar_foco(salvar=True)
        self._porta_voz = None
        if self._config is not None:
            self._config.close()
        for janela in (self._aviso, self._contador):
            janela.hide()
            janela.deleteLater()
        self.sons.encerrar()
