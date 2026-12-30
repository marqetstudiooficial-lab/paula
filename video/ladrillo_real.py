#!/usr/bin/env python3
"""Sustituye el fondo de la primera parte del reel del ladrillo (101) por una foto real.

- La foto se adapta a 9:16 (escala común y recorte) colocando el ladrillo con su centro
  en el centro del marco del vídeo original (x 565, y 865), y se mejora la luz:
  balance de blancos parcial, exposición, contraste suave y algo más de viveza.
- El marco de líneas y las letras se redibujan igual que en el original (mismas
  posiciones, tiempos y suavizado), así que el paso a la segunda parte es continuo.
- La segunda parte (fotos con la etiqueta) se toma del vídeo ya corregido, tal cual.

  python3 video/ladrillo_real.py --foto ladrillo.jpg --video 101_CASA.mp4 --out salida.mp4
"""
import argparse
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cambiar_palabra as C  # noqa: E402

W, H, FPS = 1080, 1920, 30
# marco del original: y 800 / 930, x 390 / 736 (líneas de 4 px)
LINEAS = [  # (tipo, desde, hasta, fotograma inicio, fotograma fin)
    ("h", 0, 800, 0, 36),      # arriba: baja desde el borde superior
    ("v", 0, 390, 37, 60),     # izquierda: entra desde el borde izquierdo
    ("h", H, 930, 75, 115),    # abajo: sube desde el borde inferior
    ("v", W, 736, 120, 145),   # derecha: entra desde el borde derecho
]
GROSOR = 4
EASE = 2.5                    # salida suave, medida en el original


def mejora_luz(img):
    a = np.asarray(img).astype(np.float32) / 255
    L = np.array([0.299, 0.587, 0.114], np.float32)
    lum = a @ L
    sat = a.max(2) - a.min(2)
    # balance de blancos tomando como blanco solo el yeso (lo más claro y neutro de la pared)
    m = (lum > np.percentile(lum, 85)) & (sat < 0.10)
    ref = a[m].mean(0) if m.sum() > 1000 else a.reshape(-1, 3).mean(0)
    gains = ref.max() / ref
    gains = 1 + (gains - 1) * 0.85
    a = np.clip(a * gains, 0, 1)
    # niveles: negro al 0,5 % y blanco al 99,5 % de la luminancia (blancos limpios)
    lum = a @ L
    lo, hi = np.percentile(lum, 0.5), np.percentile(lum, 99.5)
    a = np.clip((a - lo) / max(hi - lo, 1e-3) * 0.97 + 0.02, 0, 1)
    # exposición: aclarar los medios (nunca oscurecer) hacia una mediana de 0,68
    lum = a @ L
    gamma = min(1.0, np.log(0.68) / np.log(max(float(np.median(lum)), 1e-3)))
    a = a ** gamma
    # contraste en S (sin quemar blancos) y un poco más de viveza
    a = a + 0.12 * (a - 0.5) * (1 - np.abs(2 * a - 1))
    lum = a @ L
    a = lum[..., None] + (a - lum[..., None]) * 1.10
    # calidez muy ligera para que el yeso no se vea azulado
    a = a * np.array([1.012, 1.0, 0.985], np.float32)
    return Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))


def fondo(foto, brick, escala):
    img = ImageOps.exif_transpose(Image.open(foto)).convert("RGB")
    img = mejora_luz(img)
    bx0, by0, bx1, by1 = brick
    cx, cy = (bx0 + bx1) / 2 * escala, (by0 + by1) / 2 * escala
    img = img.resize((round(img.width * escala), round(img.height * escala)), Image.LANCZOS)
    ox, oy = round(cx - C.CENTRO_X), round(cy - 865)
    if ox < 0 or oy < 0 or ox + W > img.width or oy + H > img.height:
        sys.exit(f"la foto no cubre el 9:16 con escala {escala}: sube --escala")
    return img.crop((ox, oy, ox + W, oy + H))


def lineas(img, f):
    a = np.asarray(img).copy()
    for tipo, desde, hasta, f0, f1 in LINEAS:
        if f < f0:
            continue
        p = min(1.0, (f - f0) / max(f1 - f0, 1))
        pos = round(desde + (hasta - desde) * (1 - (1 - p) ** EASE))
        g0 = pos - GROSOR // 2
        if tipo == "h":
            a[max(g0, 0):max(g0 + GROSOR, 0), :] = 255
        else:
            a[:, max(g0, 0):max(g0 + GROSOR, 0)] = 255
    return Image.fromarray(a)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--foto", help="foto sin preparar (se recorta y se corrige la luz)")
    ap.add_argument("--fondo", help="fondo 1080x1920 ya preparado con encajar_ladrillo.py")
    ap.add_argument("--marco", type=int, nargs=2, metavar=("ARRIBA", "ABAJO"),
                    help="altura de las líneas horizontales en la primera parte")
    ap.add_argument("--video", required=True, help="reel ya corregido (con CASA)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--brick", type=int, nargs=4, default=[282, 762, 1190, 1195],
                    help="caja del ladrillo en la foto: x0 y0 x1 y1")
    ap.add_argument("--escala", type=float, default=1.10)
    ap.add_argument("--palabra", default="CASA")
    ap.add_argument("--tiempos", type=float, nargs="+", default=[0.97, 2.27, 3.73, 4.83])
    ap.add_argument("--corte", type=int, default=189, help="fotograma donde empiezan las fotos")
    ap.add_argument("--muestra", help="guarda solo un fotograma de prueba (segundo:ruta)")
    a = ap.parse_args()

    if a.marco:
        LINEAS[0] = ("h", 0, a.marco[0], 0, 36)
        LINEAS[2] = ("h", H, a.marco[1], 75, 115)
    base = Image.open(a.fondo).convert("RGB") if a.fondo else fondo(a.foto, a.brick, a.escala)
    capas = [C.capa_texto(a.palabra, n) for n in range(len(a.palabra) + 1)]
    letra_f = [round(t * FPS) for t in a.tiempos]

    def parte1(f):
        img = lineas(base, f).convert("RGBA")
        n = sum(1 for lf in letra_f if f >= lf)
        if n:
            img.alpha_composite(capas[n])
        return img.convert("RGB")

    if a.muestra:
        t, ruta = a.muestra.split(":", 1)
        parte1(round(float(t) * FPS)).save(ruta)
        return

    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", a.video,
                            "-map", "0:v", "-map", "1:a", "-c:a", "copy", "-c:v", "libx264",
                            "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", "-shortest", a.out], stdin=subprocess.PIPE)
    for i, fr in enumerate(C.frames(a.video)):
        out = np.asarray(parte1(i)) if i < a.corte else fr
        enc.stdin.write(np.ascontiguousarray(out).tobytes())
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg ha fallado")
    print("OK", a.out)


if __name__ == "__main__":
    main()
