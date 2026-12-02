#!/usr/bin/env python3
"""Reel «ARQU┃TECTURA»: una mano sujeta objetos de trabajo que hacen de «I».

El texto (Playfair Display) no se mueve: «ARQU» arriba a la izquierda del hueco y
«TECTURA» abajo a la derecha; el objeto, vertical, ocupa el hueco de la I entre las dos
líneas. Cada corte cambia de objeto. Todas las fotos llevan el mismo zoom (mano igual de
grande), se colocan con la punta del objeto a la misma altura y centradas en el hueco, y
se igualan de color tomando la pared como referencia. Cierre con el logotipo.

  python3 video/arquitectura_reel.py --shots foto1.png:504:472 foto2.png:757:438 ... \
      --logo-from lona_rect.png --out arquitectura.mp4 [--music cancion.mp3]

Cada --shots es RUTA:Y_PUNTA:X_CENTRO, medidos en la foto original.
"""
import argparse
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
WALL = np.array([228, 223, 216], np.float32)   # color de pared común
INK = (38, 33, 30)


def font(size, weight=500, italic=False):
    name = "PlayfairDisplay-Italic[wght].ttf" if italic else "PlayfairDisplay[wght].ttf"
    f = ImageFont.truetype(os.path.join(FONTS, name), size)
    f.set_variation_by_axes([weight])
    return f


def layout(size, gap_ratio, margin=70):
    d = ImageDraw.Draw(Image.new("L", (8, 8)))
    while True:  # reduce el tamaño hasta que quepa con margen a los lados
        f = font(size)
        b1, b2 = d.textbbox((0, 0), "ARQU", font=f), d.textbbox((0, 0), "TECTURA", font=f)
        w1, w2 = b1[2] - b1[0], b2[2] - b2[0]
        gap = int(size * gap_ratio)
        if w1 + gap + w2 <= W - 2 * margin or size < 40:
            break
        size -= 2
    x0 = (W - (w1 + gap + w2)) // 2
    return f, b1, b2, x0, w1, gap


def text_layer(size, gap_ratio, y1, y2):
    f, b1, b2, x0, w1, gap = layout(size, gap_ratio)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((x0 - b1[0], y1 - b1[1]), "ARQU", font=f, fill=INK + (255,))
    d.text((x0 + w1 + gap - b2[0], y2 - b2[1]), "TECTURA", font=f, fill=INK + (255,))
    return layer, x0 + w1 + gap / 2


def place(path, tip_y, cx, scale, top, gx):
    im = Image.open(path).convert("RGB")
    a = np.asarray(im).astype(np.float32)
    # igualar color con la pared (zona alta, siempre pared lisa)
    ref = np.median(a[int(a.shape[0] * 0.08):int(a.shape[0] * 0.25),
                      int(a.shape[1] * 0.55):int(a.shape[1] * 0.9)].reshape(-1, 3), 0)
    a = np.clip(a * (WALL / ref), 0, 255).astype(np.uint8)
    im = Image.fromarray(a)
    im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    ox, oy = round(gx - cx * scale), round(top - tip_y * scale)
    can = Image.new("RGB", (W, H), tuple(int(v) for v in WALL))
    can.paste(im, (ox, oy))
    gaps = []
    if oy > 0:
        gaps.append("arriba")
    if oy + im.height < H:
        gaps.append("abajo")
    if ox > 0 or ox + im.width < W:
        gaps.append("lados")
    return can, gaps


def logo_card(lona_path):
    """Logotipo (símbolo + «l'aixeta») extraído de la lona real, en tinta sobre la pared."""
    lona = Image.open(lona_path).convert("L")
    lw, lh = lona.size
    a = np.asarray(lona).astype(np.float32)
    ink = np.clip((105 - a) / 45, 0, 1)                      # oscuro = tinta (sin el fondo)

    def bbox(region, pad=18):
        """Caja de la tinta dentro de una zona de la lona, con margen (sin recortar trazos).
        Ignora manchas pequeñas sueltas (ollaos, bridas) que no forman parte del logo."""
        import cv2
        x0, y0, x1, y1 = region
        sub = (ink[y0:y1, x0:x1] > 0.35).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
        big = st[1:, cv2.CC_STAT_AREA].max()
        keep = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= big * 0.02]
        xs0 = min(st[i, cv2.CC_STAT_LEFT] for i in keep)
        ys0 = min(st[i, cv2.CC_STAT_TOP] for i in keep)
        xs1 = max(st[i, cv2.CC_STAT_LEFT] + st[i, cv2.CC_STAT_WIDTH] for i in keep)
        ys1 = max(st[i, cv2.CC_STAT_TOP] + st[i, cv2.CC_STAT_HEIGHT] for i in keep)
        mask = np.isin(lab, keep)
        clean = np.zeros_like(ink)
        clean[y0:y1, x0:x1] = ink[y0:y1, x0:x1] * cv2.dilate(mask.astype(np.uint8),
                                                              np.ones((5, 5), np.uint8))
        box = (max(x0 + xs0 - pad, 0), max(y0 + ys0 - pad, 0),
               min(x0 + xs1 + pad, lw), min(y0 + ys1 + pad, lh))
        return box, clean
    # símbolo: mitad izquierda; «l'aixeta»: derecha, por encima de «PROYECTOS & REFORMAS»
    (sx0, sy0, sx1, sy1), sym_ink = bbox((0, int(lh * 0.03), int(lw * 0.40), int(lh * 0.85)))
    (wx0, wy0, wx1, wy1), word_ink = bbox((int(lw * 0.40), int(lh * 0.10), lw - 10, int(lh * 0.56)))
    sym = sym_ink[sy0:sy1, sx0:sx1]
    word = word_ink[wy0:wy1, wx0:wx1]

    def to_img(m, width):
        img = Image.fromarray((m * 255).astype(np.uint8))
        return img.resize((width, round(m.shape[0] * width / m.shape[1])), Image.LANCZOS)
    sym_i, word_i = to_img(sym, 330), to_img(word, 560)
    card = Image.new("RGB", (W, H), tuple(int(v) for v in WALL))
    y = 640
    card.paste(Image.new("RGB", sym_i.size, INK), ((W - sym_i.width) // 2, y), sym_i)
    y += sym_i.height + 70
    card.paste(Image.new("RGB", word_i.size, INK), ((W - word_i.width) // 2, y), word_i)
    y += word_i.height + 40
    # «PROYECTOS & REFORMAS» en Montserrat (la tipografía de marca), espaciada y del mismo
    # ancho que «l'aixeta», como en la lona
    d = ImageDraw.Draw(card)
    t = "PROYECTOS & REFORMAS"
    target = word_i.width * (word.shape[1] - 36) / word.shape[1]   # ancho de la tinta, sin margen
    size = 40
    while True:
        f = ImageFont.truetype(os.path.join(FONTS, "Montserrat[wght].ttf"), size)
        f.set_variation_by_axes([400])
        track = size * 0.22
        ws = [d.textlength(c, font=f) for c in t]
        total = sum(ws) + track * (len(t) - 1)
        if total <= target or size <= 12:
            break
        size -= 1
    x = (W - total) / 2
    for c, w in zip(t, ws):
        d.text((x, y), c, font=f, fill=INK)
        x += w + track
    return card


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--shots", nargs="+", required=True, help="RUTA:Y_PUNTA:X_CENTRO")
    ap.add_argument("--scale", type=float, default=1.55, help="zoom común (mano igual)")
    ap.add_argument("--top", type=int, default=650, help="altura de la punta del objeto")
    ap.add_argument("--size", type=int, default=150, help="tamaño del texto")
    ap.add_argument("--gap", type=float, default=0.42, help="ancho del hueco de la I / tamaño")
    ap.add_argument("--y1", type=int, default=720)
    ap.add_argument("--y2", type=int, default=880)
    ap.add_argument("--hold", type=float, default=0.5, help="segundos por objeto")
    ap.add_argument("--loops", type=int, default=2)
    ap.add_argument("--cuts", type=float, nargs="+",
                    help="segundo en que entra cada plano a partir del segundo (uno por plano "
                         "después del primero) y, al final, el segundo en que entra el logo; "
                         "el vídeo dura lo que la música")
    ap.add_argument("--holds", type=float, nargs="+",
                    help="duración de cada plano en segundos (en el orden de --shots); "
                         "si se da, sustituye a --hold y --loops")
    ap.add_argument("--logo-from", help="lona enderezada para sacar el logotipo")
    ap.add_argument("--end", type=float, default=2.5)
    ap.add_argument("--music")
    ap.add_argument("--music-start", type=float, default=0.0)
    ap.add_argument("--stills", help="carpeta donde guardar cada plano como imagen")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    txt, gx = text_layer(a.size, a.gap, a.y1, a.y2)
    frames = []
    for spec in a.shots:
        path, ty, cx = spec.rsplit(":", 2)
        can, gaps = place(path, float(ty), float(cx), a.scale, a.top, gx)
        if gaps:
            print(f"aviso: {os.path.basename(path)} deja hueco {gaps}", file=sys.stderr)
        out = Image.alpha_composite(can.convert("RGBA"), txt).convert("RGB")
        frames.append(out)
        if a.stills:
            os.makedirs(a.stills, exist_ok=True)
            out.save(os.path.join(a.stills, os.path.splitext(os.path.basename(path))[0] + ".jpg"),
                     quality=93)
    end = logo_card(a.logo_from) if a.logo_from else None

    if a.cuts:
        if len(a.cuts) != len(frames):
            sys.exit("--cuts necesita un tiempo por cada plano después del primero, más el del logo")
        bounds = [0] + [round(t * FPS) for t in a.cuts]
        seq = [(fr, b - a_) for fr, a_, b in zip(frames, bounds, bounds[1:])]
        if a.music:
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                        "-of", "csv=p=0", a.music], capture_output=True,
                                       text=True).stdout) - a.music_start
            a.end = dur - a.cuts[-1]
    elif a.holds:
        if len(a.holds) != len(frames):
            sys.exit("--holds necesita una duración por cada --shots")
        seq = list(zip(frames, [round(h * FPS) for h in a.holds]))
    else:
        seq = [(fr, round(a.hold * FPS)) for _ in range(a.loops) for fr in frames]
    end_n = round(a.end * FPS) if end is not None else 0
    total = sum(n for _, n in seq) + end_n
    enc = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if a.music:
        enc += ["-ss", str(a.music_start), "-i", a.music, "-map", "0:v", "-map", "1:a",
                "-c:a", "aac", "-b:a", "192k",
                "-af", f"afade=t=out:st={total / FPS - 0.3:.2f}:d=0.3"]
    enc += ["-t", f"{total / FPS:.3f}", "-c:v", "libx264", "-preset", "slow", "-crf", "18",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", a.out]
    proc = subprocess.Popen(enc, stdin=subprocess.PIPE)
    rng = np.random.default_rng(2)
    for fr, hold in seq:
        base = np.asarray(fr).astype(np.int16)
        for _ in range(hold):
            n = rng.normal(0, 2.0, base.shape[:2]).astype(np.int16)[..., None]
            proc.stdin.write(np.clip(base + n, 0, 255).astype(np.uint8).tobytes())
    if end is not None:
        e = np.asarray(end).astype(np.float32)
        last = np.asarray(seq[-1][0]).astype(np.float32)
        for i in range(end_n):
            k = min(1.0, i / 8)          # fundido de 8 fotogramas
            proc.stdin.write((last * (1 - k) + e * k).astype(np.uint8).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        sys.exit("ffmpeg ha fallado")
    print(f"OK {a.out}: {total / FPS:.2f}s, {len(seq)} planos")


if __name__ == "__main__":
    main()
