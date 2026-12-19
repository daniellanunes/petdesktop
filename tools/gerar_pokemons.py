"""Baixa e converte os 150 primeiros Pokémon (sprites PMDCollab + cries PokeAPI).

Para cada Pokémon (#001 Bulbasaur até #150 Mewtwo), gera:
  - ``assets/pokemon_<NNN>_<slug>/pokemon_<NNN>_<slug>.png`` (folha de sprites)
  - ``assets/pokemon_<NNN>_<slug>/pokemon_<NNN>_<slug>.json`` (definição completa)
  - ``assets/sons/pokemon/<NNN>.wav`` (cry real em PCM 16-bit mono para winsound)

Fontes públicas da comunidade:
  - Sprites animados: PMDCollab SpriteCollab (Walk, Idle, Sleep, Hurt, Hop, Attack...)
  - Cries oficiais: PokeAPI/cries (OGG Vorbis -> WAV PCM via soundfile)

Uso:
  python tools/gerar_pokemons.py
  python tools/gerar_pokemons.py --somente 1,4,7,25,150
  python tools/gerar_pokemons.py --forcar
"""

from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import wave
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dados_pokemon_gen1 import POKEMONS_GEN1, DadosPokemon  # noqa: E402

PMD_BASE = "https://raw.githubusercontent.com/PMDCollab/SpriteCollab/master/sprite"
CRY_BASE = "https://raw.githubusercontent.com/PokeAPI/cries/main/cries/pokemon/latest"
MARGEM_PE = 2
MAX_QUADROS = 6
MAX_LADO = 88  # comporta até chefões grandes (Onix, Gyarados, Articuno, Moltres) sem corte
HEADERS = {"User-Agent": "pet-desktop-pokemon-generator/1.0"}

# Ordem de preferência no AnimData.xml para cada animação do pet-desktop
MAPA_ANIMACOES: tuple[tuple[str, tuple[str, ...], int, float, bool], ...] = (
    ("parado", ("Idle", "Walk"), 4, 4.0, True),
    ("andando", ("Walk", "Idle"), 6, 8.0, True),
    ("sentado", ("Sit", "Pose", "Idle", "Walk"), 3, 2.5, True),
    ("dormindo", ("Sleep", "EventSleep", "Laying", "Idle", "Walk"), 2, 1.8, True),
    ("caindo", ("Hurt", "Tumble", "Hop", "Walk"), 2, 5.0, True),
    ("arrastado", ("Hurt", "Cringe", "LostBalance", "Walk"), 2, 4.0, True),
    ("carinho", ("Pose", "Nod", "Hop", "Idle", "Walk"), 3, 3.5, True),
    ("correndo", ("Charge", "Walk", "Idle"), 6, 12.0, True),
    ("brincando", ("Hop", "Pose", "Attack", "Walk"), 4, 6.0, True),
    ("pulando", ("Hop", "LeapForth", "Attack", "Walk"), 3, 6.5, False),
    ("atacando", ("Shoot", "Attack", "Special0", "Charge", "Strike", "Swing", "Double", "Hop", "Walk"), 5, 9.0, True),
)

# Coraçãozinho em pixel art para a animação de carinho
_CORACAO = (
    ".RR.RR.",
    "RRRRRRR",
    "RRRRRRR",
    ".RRRRR.",
    "..RRR..",
    "...R...",
)


@dataclass
class AnimPMD:
    nome: str
    largura: int
    altura: int
    quadros: int
    copia_de: str | None = None


def slugify(nome: str) -> str:
    texto = nome.replace("♀", "_f").replace("♂", "_m").replace("'", "").replace(".", "")
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-zA-Z0-9_]+", "_", texto.lower()).strip("_")
    return texto


def baixar_bytes(url: str, *, tentativas: int = 3, timeout: float = 20.0) -> bytes:
    ultimo_erro: Exception | None = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            ultimo_erro = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 404:
                raise
            time.sleep(0.4 * (i + 1))
    assert ultimo_erro is not None
    raise ultimo_erro


def ler_anim_data(xml_bytes: bytes) -> dict[str, AnimPMD]:
    raiz = ET.fromstring(xml_bytes)
    mapa: dict[str, AnimPMD] = {}
    for elem in raiz.findall(".//Anim"):
        nome = (elem.findtext("Name") or "").strip()
        if not nome:
            continue
        copia = (elem.findtext("CopyOf") or "").strip() or None
        fw = int(elem.findtext("FrameWidth") or 0)
        fh = int(elem.findtext("FrameHeight") or 0)
        durs = elem.findall(".//Duration")
        mapa[nome] = AnimPMD(nome=nome, largura=fw, altura=fh, quadros=max(1, len(durs)), copia_de=copia)
    return mapa


def resolver_anim(mapa: dict[str, AnimPMD], nome: str) -> AnimPMD | None:
    visto: set[str] = set()
    atual = nome
    while atual and atual not in visto:
        visto.add(atual)
        info = mapa.get(atual)
        if info is None:
            return None
        if info.copia_de:
            atual = info.copia_de
            continue
        if info.largura > 0 and info.altura > 0:
            return info
        return None
    return None


def extrair_quadros_pmd(img: Image.Image, info: AnimPMD, max_quadros: int) -> list[Image.Image]:
    rgba = img.convert("RGBA")
    cols = max(1, rgba.width // info.largura)
    rows = max(1, rgba.height // info.altura)
    # No PMDCollab, folhas de 8 direções têm: 0=S, 1=SE, 2=Leste (direita), ...
    linha = 2 if rows >= 8 else (rows // 2 if rows >= 4 else 0)
    y0 = linha * info.altura
    total = min(cols, max(1, info.quadros))

    # Amostra uniformemente se houver quadros demais
    if total <= max_quadros:
        indices = list(range(total))
    else:
        indices = [round(i * (total - 1) / (max_quadros - 1)) for i in range(max_quadros)]

    quadros: list[Image.Image] = []
    for idx in indices:
        x0 = idx * info.largura
        recorte = rgba.crop((x0, y0, x0 + info.largura, y0 + info.altura))
        # Evita quadro completamente vazio
        if recorte.getbbox() is not None:
            quadros.append(recorte)
    if not quadros:
        quadros.append(rgba.crop((0, y0, info.largura, y0 + info.altura)))
    return quadros


def desenhar_coracao(frame: Image.Image, deslocamento_y: int = 0) -> Image.Image:
    copia = frame.copy()
    w, h = copia.size
    x0 = max(1, w - len(_CORACAO[0]) - 2)
    y0 = max(1, 2 + deslocamento_y)
    px = copia.load()
    for dy, linha in enumerate(_CORACAO):
        for dx, c in enumerate(linha):
            if c == "R" and 0 <= x0 + dx < w and 0 <= y0 + dy < h:
                px[x0 + dx, y0 + dy] = (238, 66, 102, 255)
    return copia


def normalizar_quadro(img: Image.Image, largura: int, altura: int) -> Image.Image:
    """Alinha o sprite no centro horizontal com os pés encostados em ``altura - MARGEM_PE``."""
    bbox = img.getbbox()
    canvas = Image.new("RGBA", (largura, altura), (0, 0, 0, 0))
    if bbox is None:
        return canvas
    rec = img.crop(bbox)
    rw, rh = rec.size
    # Se um quadro de ataque extrapolar o tamanho do canvas, recorta pelo centro inferior (sem borrar)
    max_h = altura - MARGEM_PE
    if rw > largura or rh > max_h:
        cx = rw // 2
        x0 = max(0, cx - largura // 2)
        y0 = max(0, rh - max_h)
        rec = rec.crop((x0, y0, min(rw, x0 + largura), min(rh, y0 + max_h)))
        rw, rh = rec.size
    dest_x = (largura - rw) // 2
    dest_y = max(0, altura - MARGEM_PE - rh)
    canvas.paste(rec, (dest_x, dest_y), rec)
    return canvas


def escolher_dimensoes(quadros_base: list[Image.Image]) -> tuple[int, int, int]:
    """Escolhe (largura, altura, zoom_base) a partir do tamanho real do Pokémon parado/andando."""
    max_w = 16
    max_h = 16
    for q in quadros_base:
        bbox = q.getbbox()
        if bbox is not None:
            max_w = max(max_w, bbox[2] - bbox[0])
            max_h = max(max_h, bbox[3] - bbox[1])
    # Margem de respiro para animações e coraçãozinho
    largura = min(MAX_LADO, max(32, ((max_w + 7) // 4) * 4))
    altura = min(MAX_LADO, max(32, ((max_h + MARGEM_PE + 7) // 4) * 4))
    zoom_base = 3 if altura <= 36 else 2
    return largura, altura, zoom_base


def converter_cry_wav(ogg_bytes: bytes, destino_wav: Path) -> None:
    data, sr = sf.read(io.BytesIO(ogg_bytes), dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    pico = float(np.max(np.abs(data))) if data.size else 0.0
    if pico > 1e-4:
        # Normaliza suavemente para ~0.78 do fundo de escala (sem clipar)
        data = np.clip(data * (0.78 / pico), -1.0, 1.0)
    pcm = (data * 32767.0).astype("<i2")
    destino_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(destino_wav), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(int(sr))
        wav.writeframes(pcm.tobytes())


def comportamento_pokemon(dados: DadosPokemon) -> dict:
    # Pokémon mais lentos dormem/sentam um pouco mais; os rápidos correm mais
    peso_correr = 2 if dados.velocidade >= 32 else 1
    return {
        "parado": {"duracao": [1.5, 4.0], "proximos": {"andando": 5, "sentado": 3, "correndo": peso_correr}},
        "andando": {"duracao": [3.0, 9.0], "proximos": {"parado": 4, "sentado": 2, "andando": 3, "correndo": peso_correr}},
        "correndo": {"duracao": [1.5, 3.5], "proximos": {"parado": 3, "andando": 2}},
        "sentado": {"duracao": [4.0, 11.0], "proximos": {"parado": 3, "andando": 2, "dormindo": 2}},
        "dormindo": {"duracao": [18.0, 45.0], "proximos": {"sentado": 2, "parado": 1}},
    }


def gerar_um(dados: DadosPokemon, pasta_assets: Path, *, forcar: bool) -> tuple[int, str, str]:
    slug = slugify(dados.nome)
    pet_id = f"pokemon_{dados.numero:03d}_{slug}"
    pasta_pet = pasta_assets / pet_id
    arquivo_png = pasta_pet / f"{pet_id}.png"
    arquivo_json = pasta_pet / f"{pet_id}.json"
    arquivo_wav = pasta_assets / "sons" / "pokemon" / f"{dados.numero:03d}.wav"

    if not forcar and arquivo_png.is_file() and arquivo_json.is_file() and arquivo_wav.is_file():
        return dados.numero, "skip", dados.nome

    codigo = f"{dados.numero:04d}"
    xml_bytes = baixar_bytes(f"{PMD_BASE}/{codigo}/AnimData.xml")
    anim_map = ler_anim_data(xml_bytes)

    # Baixa cada folha PMD necessária uma única vez por Pokémon
    cache_imgs: dict[str, Image.Image] = {}
    selecionadas: list[tuple[str, AnimPMD, int, float, bool]] = []
    for nome_pet, candidatas, max_q, fps, loop in MAPA_ANIMACOES:
        escolhida: AnimPMD | None = None
        for cand in candidatas:
            res = resolver_anim(anim_map, cand)
            if res is not None:
                escolhida = res
                break
        if escolhida is None:
            # Fallback de segurança: qualquer animação disponível
            for cand_info in anim_map.values():
                res = resolver_anim(anim_map, cand_info.nome)
                if res is not None:
                    escolhida = res
                    break
        if escolhida is None:
            raise RuntimeError(f"Sem animações em AnimData.xml para #{dados.numero:03d} {dados.nome}")
        if escolhida.nome not in cache_imgs:
            png_bytes = baixar_bytes(f"{PMD_BASE}/{codigo}/{escolhida.nome}-Anim.png")
            cache_imgs[escolhida.nome] = Image.open(io.BytesIO(png_bytes))
        selecionadas.append((nome_pet, escolhida, max_q, fps, loop))

    quadros_por_anim: dict[str, tuple[list[Image.Image], float, bool]] = {}
    for nome_pet, info, max_q, fps, loop in selecionadas:
        quadros = extrair_quadros_pmd(cache_imgs[info.nome], info, max_q)
        if nome_pet == "parado" and len(quadros) > 4:
            quadros = quadros[:4]
        quadros_por_anim[nome_pet] = (quadros, fps, loop)

    # Tamanho ideal baseado nos quadros de caminhada/parado
    base_frames = quadros_por_anim["parado"][0] + quadros_por_anim["andando"][0]
    largura, altura, zoom_base = escolher_dimensoes(base_frames)

    max_cols = max(len(qs) for qs, _, _ in quadros_por_anim.values())
    n_linhas = len(MAPA_ANIMACOES)
    folha = Image.new("RGBA", (max_cols * largura, n_linhas * altura), (0, 0, 0, 0))

    animacoes_json: dict[str, dict] = {}
    for idx_linha, (nome_pet, _, _, _, _) in enumerate(MAPA_ANIMACOES):
        quadros, fps, loop = quadros_por_anim[nome_pet]
        for idx_col, q in enumerate(quadros):
            norm = normalizar_quadro(q, largura, altura)
            if nome_pet == "carinho":
                norm = desenhar_coracao(norm, deslocamento_y=-(idx_col % 2))
            folha.paste(norm, (idx_col * largura, idx_linha * altura), norm)
        animacoes_json[nome_pet] = {
            "linha": idx_linha,
            "quadros": len(quadros),
            "fps": fps,
            "loop": loop,
        }

    # Baixa e converte o cry oficial do PokeAPI
    if forcar or not arquivo_wav.is_file():
        ogg_bytes = baixar_bytes(f"{CRY_BASE}/{dados.numero}.ogg")
        converter_cry_wav(ogg_bytes, arquivo_wav)

    pasta_pet.mkdir(parents=True, exist_ok=True)
    folha.save(arquivo_png, format="PNG", optimize=True)

    definicao = {
        "versao": 1,
        "id": pet_id,
        "nome": dados.nome,
        "especie": "Pokémon",
        "raca": dados.tipos[0],
        "cor": f"#{dados.numero:03d} {dados.nome}",
        "ordem": dados.numero,
        "numero": dados.numero,
        "tipos": list(dados.tipos),
        "voz": dados.voz,
        "som": f"pokemon/{dados.numero:03d}",
        "poder": {
            "nome": dados.poder_nome,
            "tipo": dados.poder_tipo,
            "estilo": dados.poder_estilo,
        },
        "folha": arquivo_png.name,
        "quadro": {"largura": largura, "altura": altura},
        "direcao_arte": "direita",
        "margem_pe": MARGEM_PE,
        "zoom_base": zoom_base,
        "velocidade": dados.velocidade,
        "animacoes": animacoes_json,
        "comportamento": comportamento_pokemon(dados),
    }
    arquivo_json.write_text(json.dumps(definicao, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dados.numero, "ok", f"{dados.nome} ({largura}x{altura} z{zoom_base})"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera os 150 primeiros Pokémon (sprites + cries + JSON).")
    parser.add_argument("--assets", type=Path, default=Path(__file__).resolve().parents[1] / "assets")
    parser.add_argument("--somente", type=str, default="", help="Lista de números separados por vírgula (ex.: 1,4,7,25)")
    parser.add_argument("--workers", type=int, default=12, help="Downloads simultâneos")
    parser.add_argument("--forcar", action="store_true", help="Regera mesmo os já existentes")
    args = parser.parse_args(argv)

    alvo = list(POKEMONS_GEN1)
    if args.somente.strip():
        nums = {int(x.strip()) for x in args.somente.split(",") if x.strip()}
        alvo = [p for p in alvo if p.numero in nums]

    inicio = time.perf_counter()
    ok = skip = 0
    erros: list[tuple[int, str, str]] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futuros = {pool.submit(gerar_um, p, args.assets, forcar=args.forcar): p for p in alvo}
        feitos = 0
        for fut in concurrent.futures.as_completed(futuros):
            p = futuros[fut]
            feitos += 1
            try:
                num, status, detalhe = fut.result()
                if status == "ok":
                    ok += 1
                else:
                    skip += 1
                if feitos % 15 == 0 or feitos == len(alvo):
                    print(f"[{feitos:3d}/{len(alvo)}] #{num:03d} {detalhe} ({status})", flush=True)
            except Exception as exc:
                erros.append((p.numero, p.nome, str(exc)))
                print(f"[ERRO] #{p.numero:03d} {p.nome}: {exc}", flush=True)

    dur = time.perf_counter() - inicio
    print(f"\nConcluído em {dur:.1f}s — gerados: {ok}, já prontos: {skip}, erros: {len(erros)}")
    if erros:
        for num, nome, msg in sorted(erros):
            print(f"  FALHA #{num:03d} {nome}: {msg}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
