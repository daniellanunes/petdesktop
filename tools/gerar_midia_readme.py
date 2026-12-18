"""Gera as imagens do README (docs/midia/) a partir dos próprios sprites e do menu real.

Duas etapas, porque o Qt fica na .venv e o Pillow (para os GIFs) pode estar em outro Python:

  .venv\\Scripts\\python tools/gerar_midia_readme.py          # PNGs + quadros dos GIFs (Qt)
  python tools/gerar_midia_readme.py --gifs                  # junta os quadros em GIF (Pillow)

Tudo é desenhado do zero (papel de parede e barra de tarefas genéricos), sem capturar a tela.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ASSETS = RAIZ / "assets"
MIDIA = RAIZ / "docs" / "midia"
QUADROS = MIDIA / "_quadros"

ALTURA_BARRA = 44


# ---------------------------------------------------------------------------
# Etapa 2: GIFs (só Pillow)
# ---------------------------------------------------------------------------


def juntar_gifs() -> None:
    from PIL import Image

    for pasta in sorted(p for p in QUADROS.iterdir() if p.is_dir()):
        arquivos = sorted(pasta.glob("*.png"))
        if not arquivos:
            continue
        info = json.loads((pasta / "info.json").read_text(encoding="utf-8"))
        imagens = [Image.open(a).convert("RGBA") for a in arquivos]
        # Paleta única para todos os quadros: sem "piscar" de cores no GIF.
        base = imagens[0].convert("RGB").quantize(colors=255, method=Image.Quantize.MEDIANCUT)
        quadros = [im.convert("RGB").quantize(palette=base, dither=Image.Dither.NONE) for im in imagens]
        destino = MIDIA / f"{pasta.name}.gif"
        quadros[0].save(
            destino,
            save_all=True,
            append_images=quadros[1:],
            duration=info["ms"],
            loop=0,
            optimize=True,
        )
        print(f"GIF: {destino.relative_to(RAIZ)} ({len(quadros)} quadros)")


# ---------------------------------------------------------------------------
# Etapa 1: PNGs (Qt)
# ---------------------------------------------------------------------------


def gerar_pngs() -> None:
    # Plataforma normal (tem as fontes do sistema); nada é mostrado na tela, só desenhado em memória.
    os.environ.setdefault("QT_QPA_PLATFORM", "windows:dpiawareness=2" if sys.platform == "win32" else "offscreen")
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")
    sys.path.insert(0, str(RAIZ / "src"))

    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QFont,
        QImage,
        QLinearGradient,
        QPainter,
        QPainterPath,
        QPen,
    )
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    _ = app
    MIDIA.mkdir(parents=True, exist_ok=True)

    definicoes: dict[str, dict] = {}
    folhas: dict[str, QImage] = {}
    for pasta in ASSETS.iterdir():
        arquivo = pasta / f"{pasta.name}.json"
        if arquivo.is_file():
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            definicoes[dados["id"]] = dados
            folhas[dados["id"]] = QImage(str(pasta / dados["folha"]))

    def quadro(pet: str, anim: str, indice: int = 0, *, esquerda: bool = False, zoom: int | None = None) -> QImage:
        d = definicoes[pet]
        a = d["animacoes"].get(anim) or d["animacoes"]["parado"]
        w, h = d["quadro"]["largura"], d["quadro"]["altura"]
        z = zoom or d["zoom_base"]
        img = folhas[pet].copy((indice % a["quadros"]) * w, a["linha"] * h, w, h)
        if esquerda:
            img = img.flipped(Qt.Orientation.Horizontal)
        return img.scaled(w * z, h * z, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)

    def margem(pet: str, zoom: int | None = None) -> int:
        d = definicoes[pet]
        return d["margem_pe"] * (zoom or d["zoom_base"])

    def fonte(px: int, peso: QFont.Weight = QFont.Weight.Normal) -> QFont:
        f = QFont("Segoe UI")
        f.setPixelSize(px)
        f.setWeight(peso)
        return f

    def papel_de_parede(p: QPainter, largura: int, altura: int) -> None:
        g = QLinearGradient(0, 0, largura, altura)
        g.setColorAt(0.0, QColor(120, 160, 230))
        g.setColorAt(0.55, QColor(170, 150, 225))
        g.setColorAt(1.0, QColor(235, 170, 200))
        p.fillRect(0, 0, largura, altura, g)
        # morros suaves
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 38))
        caminho = QPainterPath(QPointF(0, altura))
        for x in range(0, largura + 20, 20):
            caminho.lineTo(x, altura - ALTURA_BARRA - 40 - 26 * math.sin(x / 90.0))
        caminho.lineTo(largura, altura)
        p.drawPath(caminho)

    def barra_de_tarefas(p: QPainter, largura: int, altura: int) -> int:
        """Desenha uma barra genérica e devolve o y do topo (o "chão" do pet)."""
        topo = altura - ALTURA_BARRA
        p.fillRect(0, topo, largura, ALTURA_BARRA, QColor(30, 32, 42, 235))
        p.fillRect(0, topo, largura, 1, QColor(255, 255, 255, 40))
        cores = [QColor(90, 160, 240), QColor(250, 190, 70), QColor(120, 200, 120), QColor(230, 110, 110),
                 QColor(170, 130, 230)]
        tam, folga = 26, 12
        total = len(cores) * tam + (len(cores) - 1) * folga
        x = (largura - total) // 2
        for cor in cores:
            p.setBrush(cor)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(x, topo + (ALTURA_BARRA - tam) / 2, tam, tam), 6, 6)
            x += tam + folga
        p.setPen(QColor(230, 230, 240))
        p.setFont(fonte(12))
        p.drawText(QRectF(largura - 70, topo, 60, ALTURA_BARRA), Qt.AlignmentFlag.AlignCenter, "12:00")
        return topo

    def no_chao(p: QPainter, pet: str, img: QImage, x: float, chao: int) -> QRectF:
        y = chao - img.height() + margem(pet)
        p.drawImage(QPointF(x, y), img)
        return QRectF(x, y, img.width(), img.height())

    def balao(p: QPainter, texto: str, centro_x: float, topo: float) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(fonte(15, QFont.Weight.DemiBold))
        m = p.fontMetrics()
        w, h = m.horizontalAdvance(texto) + 18, m.height() + 6
        r = QRectF(centro_x - w / 2, topo - h - 2, w, h)
        p.setPen(QPen(QColor(55, 45, 50, 225), 1.5))
        p.setBrush(QColor(255, 252, 245, 240))
        p.drawRoundedRect(r, h / 2, h / 2)
        p.setPen(QColor(45, 35, 40))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, texto)
        p.restore()

    def bola(p: QPainter, x: float, y: float, raio: float, angulo: float = 0.0) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(40, 26, 30), max(1.0, raio * 0.16)))
        p.setBrush(QColor(232, 70, 70))
        p.drawEllipse(QPointF(x, y), raio, raio)
        p.setPen(QPen(QColor(255, 240, 240), max(1.0, raio * 0.18)))
        p.drawArc(QRectF(x - raio * 0.7, y - raio * 0.7, raio * 1.4, raio * 1.4),
                  int(math.degrees(angulo) * 16), 120 * 16)
        p.restore()

    def novo(largura: int, altura: int, cor: QColor | None = None) -> tuple[QImage, QPainter]:
        img = QImage(largura, altura, QImage.Format.Format_ARGB32)
        img.fill(cor if cor is not None else QColor(0, 0, 0, 0))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        return img, p

    # -- 1) banner ------------------------------------------------------------
    L, A = 1100, 300
    img, p = novo(L, A)
    papel_de_parede(p, L, A)
    chao = barra_de_tarefas(p, L, A)
    p.setPen(QColor(255, 255, 255))
    p.setFont(fonte(44, QFont.Weight.Bold))
    p.drawText(QRectF(40, 28, L - 80, 60), Qt.AlignmentFlag.AlignLeft, "pet-desktop")
    p.setFont(fonte(19))
    p.drawText(QRectF(42, 88, L - 80, 30), Qt.AlignmentFlag.AlignLeft,
               "Bichinhos em pixel art que passeiam em cima da sua barra de tarefas")
    r = no_chao(p, "gato", quadro("gato", "andando", 1), 70, chao)
    r = no_chao(p, "salsicha_vermelho", quadro("salsicha_vermelho", "andando", 0), 200, chao)
    balao(p, "au!", r.center().x() + 30, r.top() + 30)
    r = no_chao(p, "labrador_amarelo", quadro("labrador_amarelo", "sentado", 0), 390, chao)
    r = no_chao(p, "siames", quadro("siames", "carinho", 0), 560, chao)
    balao(p, "prrr ♥", r.center().x(), r.top() + 6)
    r = no_chao(p, "pinscher_preto", quadro("pinscher_preto", "andando", 2, esquerda=True), 700, chao)
    bola(p, 790, chao - 12, 10)
    r = no_chao(p, "capitu", quadro("capitu", "parado", 0, esquerda=True), 830, chao)
    r = no_chao(p, "cinzento", quadro("cinzento", "dormindo", 0), 960, chao)
    p.end()
    img.save(str(MIDIA / "banner.png"))

    # -- 2) raças e cores -------------------------------------------------------
    grupos: dict[tuple[str, str], list[dict]] = {}
    for d in sorted(definicoes.values(), key=lambda d: (d.get("especie") != "Gato", d.get("ordem", 0))):
        grupos.setdefault((d.get("especie", ""), d.get("raca", "")), []).append(d)
    zoom_tabela = 3
    celula_w, celula_h, rotulo_w = 150, 130, 210
    colunas = max(len(v) for v in grupos.values())
    L = rotulo_w + colunas * celula_w + 20
    A = 20 + len(grupos) * celula_h
    img, p = novo(L, A, QColor(250, 248, 244))
    y = 20
    for (especie, raca), itens in grupos.items():
        p.setPen(QColor(60, 50, 56))
        p.setFont(fonte(13))
        p.drawText(QRectF(20, y + 30, rotulo_w, 20), Qt.AlignmentFlag.AlignLeft, especie)
        p.setFont(fonte(19, QFont.Weight.DemiBold))
        p.drawText(QRectF(20, y + 50, rotulo_w - 10, 28), Qt.AlignmentFlag.AlignLeft, raca)
        for i, d in enumerate(itens):
            x0 = rotulo_w + i * celula_w
            # tamanho relativo real: zoom da raça / 3 (o "normal")
            z = max(1, round(zoom_tabela * d["zoom_base"] / 3))
            q = quadro(d["id"], "parado", 0, zoom=z)
            if q.width() > celula_w - 8:
                q = q.scaledToWidth(celula_w - 8, Qt.TransformationMode.FastTransformation)
            chao_cel = y + celula_h - 30
            p.drawImage(QPointF(x0 + (celula_w - q.width()) / 2, chao_cel - q.height() + margem(d["id"], z)), q)
            p.setPen(QColor(90, 80, 86))
            p.setFont(fonte(12))
            p.drawText(QRectF(x0, chao_cel + 4, celula_w, 20), Qt.AlignmentFlag.AlignCenter, d.get("cor", ""))
        p.fillRect(20, y + celula_h - 2, L - 40, 1, QColor(225, 218, 210))
        y += celula_h
    p.end()
    img.save(str(MIDIA / "racas.png"))

    # -- 3) animações ----------------------------------------------------------
    nomes = [("parado", "parado"), ("andando", "andando"), ("sentado", "sentado"),
             ("dormindo", "dormindo"), ("carinho", "carinho"), ("arrastado", "no colo"), ("caindo", "caindo")]
    pet = "cachorro"
    celula = 140
    img, p = novo(celula * len(nomes) + 20, 175, QColor(250, 248, 244))
    for i, (anim, rotulo) in enumerate(nomes):
        q = quadro(pet, anim, 0, zoom=4)
        x0 = 10 + i * celula
        p.drawImage(QPointF(x0 + (celula - q.width()) / 2, 10), q)
        p.setPen(QColor(70, 60, 66))
        p.setFont(fonte(14, QFont.Weight.DemiBold))
        p.drawText(QRectF(x0, 145, celula, 22), Qt.AlignmentFlag.AlignCenter, rotulo)
    p.end()
    img.save(str(MIDIA / "animacoes.png"))

    # -- 4) menu real -----------------------------------------------------------
    try:
        gerar_menu(definicoes)
    except Exception as erro:  # noqa: BLE001 - o menu é um extra; os outros PNGs já valem
        print(f"aviso: não foi possível desenhar o menu ({erro})")

    # -- 5) quadros dos GIFs ----------------------------------------------------
    def salvar_quadros(nome: str, quadros_img: list[QImage], ms: int) -> None:
        pasta = QUADROS / nome
        pasta.mkdir(parents=True, exist_ok=True)
        for antigo in pasta.glob("*.png"):
            antigo.unlink()
        for i, q in enumerate(quadros_img):
            q.save(str(pasta / f"{i:03d}.png"))
        (pasta / "info.json").write_text(json.dumps({"ms": ms}), encoding="utf-8")

    # demo: salsichinha e labrador passeando, gato recebendo carinho, siamês dormindo
    L, A, n = 760, 230, 64
    lista = []
    for f in range(n):
        img, p = novo(L, A)
        papel_de_parede(p, L, A)
        chao = barra_de_tarefas(p, L, A)
        ciclo = L + 160
        xs = (f * ciclo / n) - 130
        no_chao(p, "salsicha_vermelho", quadro("salsicha_vermelho", "andando", f // 2), xs, chao)
        xl = L - (f * ciclo / n) % ciclo + 20
        no_chao(p, "labrador_amarelo", quadro("labrador_amarelo", "andando", f // 2, esquerda=True), xl, chao)
        r = no_chao(p, "gato", quadro("gato", "carinho", f // 6), 330, chao)
        if (f // 16) % 2 == 0:
            balao(p, "prrr ♥", r.center().x(), r.top() + 6)
        r = no_chao(p, "siames_blue", quadro("siames_blue", "dormindo", f // 8), 560, chao)
        p.end()
        lista.append(img)
    salvar_quadros("demo", lista, 80)

    # buscar a bolinha: a bola sai da mão (cursor), quica, o cachorro busca e traz
    L, A = 760, 260
    pet = "cachorro"
    zq = definicoes[pet]["zoom_base"]
    w_pet = definicoes[pet]["quadro"]["largura"] * zq
    lista = []
    xp = 60.0
    raio = 10.0
    cursor = [170.0, 80.0]
    bx, by, bvx, bvy, ang = cursor[0], cursor[1], 0.0, 0.0, 0.0
    fase = "mao"
    t_fase = 0
    dt = 0.07
    for f in range(130):
        img, p = novo(L, A)
        papel_de_parede(p, L, A)
        chao = barra_de_tarefas(p, L, A)
        t_fase += 1
        alvo = xp
        if fase == "mao":
            if 10 <= f < 16:  # arrasta o mouse para a direita/cima e solta
                cursor[0] += 18
                cursor[1] -= 5
            bx, by = cursor
            if f == 16:
                fase, t_fase = "voando", 0
                bvx, bvy = 430.0, -300.0
        elif fase == "voando":
            bvy += 900 * dt
            bx += bvx * dt
            by += bvy * dt
            if bx > L - 20 - raio:
                bx, bvx = L - 20 - raio, -abs(bvx) * 0.6
            if by > chao - raio:
                by = chao - raio
                bvy = -bvy * 0.45 if abs(bvy) > 120 else 0.0
                bvx *= 0.8
            ang += bvx * dt / raio
            alvo = bx - w_pet / 2
            if abs(xp + w_pet / 2 - bx) < 26 and by >= chao - raio - 1:
                fase, t_fase = "trazendo", 0
        elif fase == "trazendo":
            alvo = cursor[0] - w_pet / 2
            if abs(xp - alvo) < 4:
                fase, t_fase = "de_novo", 0
        elif fase == "de_novo" and t_fase > 12:
            fase, t_fase = "mao_de_novo", 0

        passo = max(-12.0, min(12.0, alvo - xp))
        xp += passo
        andando = abs(passo) > 1
        esquerda = fase in ("trazendo", "de_novo") or (fase == "voando" and passo < 0)
        anim = "andando" if andando else ("carinho" if fase == "de_novo" else "sentado")
        r = no_chao(p, pet, quadro(pet, anim, f // 2, esquerda=esquerda), xp, chao)
        if fase in ("trazendo", "de_novo"):
            bx, by = r.left() + w_pet * 0.12, chao - w_pet * 0.25
        if fase == "mao_de_novo":
            bx, by = cursor
        if fase == "mao" and f < 10:
            balao(p, "au! au!", r.center().x(), r.top() + 18)
        if fase == "de_novo" or (fase == "mao_de_novo" and t_fase < 14):
            balao(p, "de novo! de novo!", r.center().x() + 20, r.top() + 18)
        bola(p, bx, by, raio, ang)
        # cursor (setinha) segurando o brinquedo
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = cursor[0] + 4, cursor[1] + 4
        seta = QPainterPath(QPointF(cx, cy))
        for dx, dy in ((0, 22), (6, 16), (10, 25), (14, 23), (10, 15), (18, 15)):
            seta.lineTo(cx + dx, cy + dy)
        seta.closeSubpath()
        p.setPen(QPen(QColor(20, 20, 20), 1.2))
        p.setBrush(QColor(255, 255, 255))
        p.drawPath(seta)
        p.end()
        lista.append(img)
    salvar_quadros("brincar", lista, 70)

    print(f"PNGs gerados em {MIDIA.relative_to(RAIZ)}; quadros dos GIFs em {QUADROS.relative_to(RAIZ)}")


def gerar_menu(definicoes: dict[str, dict]) -> None:
    """Desenha o menu "Trocar pet ▸ Cachorro ▸ Salsichinha" com o QMenu de verdade."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QMenu

    from pet_desktop.bandeja import Bandeja

    ordem_especies = {"Gato": 0, "Cachorro": 1}
    pets = sorted(definicoes.values(), key=lambda d: (ordem_especies.get(d.get("especie"), 9),
                                                       d["id"] not in ("gato", "capitu"), d.get("ordem", 0)))
    lista = [(d["id"], d["nome"], d.get("especie", ""), d.get("raca", ""), d.get("cor", "")) for d in pets]
    bandeja = Bandeja(None, lista, "salsicha_preto", dev_mode=False)
    from pet_desktop.brincadeira import brincadeiras_da_especie

    bandeja.definir_brincadeiras([(t.value, r) for t, r in brincadeiras_da_especie("Cachorro")])
    bandeja.atualizar_escala(1.25)

    def achar(menu: QMenu, texto: str) -> QMenu:
        for acao in menu.actions():
            if acao.text() == texto and acao.menu() is not None:
                return acao.menu()
        raise LookupError(texto)

    raiz = bandeja._menu  # noqa: SLF001 - ferramenta de documentação
    nivel1 = achar(raiz, "Trocar pet")
    nivel2 = achar(nivel1, "Cachorro")
    nivel3 = achar(nivel2, "Salsichinha")
    menus = [raiz, nivel1, nivel2, nivel3]
    imagens = []
    for m in menus:
        m.ensurePolished()
        m.adjustSize()
        imagens.append(m.grab().toImage())

    # cascata: cada submenu abre à direita, na altura do item que o abriu
    def y_do_item(menu: QMenu, texto: str) -> int:
        for acao in menu.actions():
            if acao.text() == texto:
                return menu.actionGeometry(acao).top()
        return 0

    deslocamentos = [QPoint(0, 0)]
    for anterior, (menu_pai, texto) in zip(menus[:-1], ((raiz, "Trocar pet"), (nivel1, "Cachorro"),
                                                       (nivel2, "Salsichinha"))):
        base = deslocamentos[-1]
        deslocamentos.append(QPoint(base.x() + anterior.width() - 4, base.y() + y_do_item(menu_pai, texto)))
    largura = max(d.x() + im.width() for d, im in zip(deslocamentos, imagens)) + 24
    altura = max(d.y() + im.height() for d, im in zip(deslocamentos, imagens)) + 24
    folha = QImage(largura, altura, QImage.Format.Format_ARGB32)
    folha.fill(QColor(0, 0, 0, 0))
    p = QPainter(folha)
    for d, im in zip(deslocamentos, imagens):
        p.fillRect(d.x() + 12 + 3, d.y() + 12 + 3, im.width(), im.height(), QColor(0, 0, 0, 40))
        p.drawImage(d.x() + 12, d.y() + 12, im)
    p.end()
    folha.save(str(MIDIA / "menu.png"))
    bandeja.ocultar()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gifs", action="store_true", help="só junta os quadros em GIF (precisa do Pillow)")
    args = parser.parse_args()
    if args.gifs:
        juntar_gifs()
    else:
        gerar_pngs()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
