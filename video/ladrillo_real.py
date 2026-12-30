#!/usr/bin/env python3
"""Reel del ladrillo (101) con la foto real al principio, sin modificar la foto.

La foto (ya en 9:16) entra tal cual y manda su ladrillo: el marco de líneas, la palabra
y la etiqueta de la segunda parte toman su medida, así que nada salta al pasar a las fotos.

  1. Parte 1: foto + las cuatro líneas (mismos tiempos que el original) hasta los bordes
     del ladrillo + la palabra letra a letra.
  2. Parte 2: en cada foto de reforma (son fijas) se borran las líneas antiguas de 4 px,
     se amplía un 3 % para que la etiqueta antigua quede bajo la nueva, y se ponen la
     etiqueta (cara del ladrillo real), las líneas y la palabra a la medida nueva.

  python3 video/ladrillo_real.py --foto foto_9x16.webp --video 101_HOGAR.mp4 --out salida.mp4
"""
import argparse
import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cambiar_palabra as C  # noqa: E402

W, H, FPS = 1080, 1920, 30
G = 4                                       # grosor de línea
VIEJAS_V, VIEJAS_H = (390, 736), (800, 930)  # primer píxel de cada línea del original
ZOOM = 1.03
EASE = 2.5


def limpia(fr):
    """Foto de reforma sin las líneas antiguas, ampliada un 3 %."""
    m = np.zeros((H, W), np.uint8)
    for x in VIEJAS_V:
        m[:, x - 1:x + G + 1] = 255
    for y in VIEJAS_H:
        m[y - 1:y + G + 1, :] = 255
    out = cv2.inpaint(fr, m, 3, cv2.INPAINT_TELEA)
    big = cv2.resize(out, None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_LANCZOS4)
    x0 = (big.shape[1] - W) // 2
    return big[:H, x0:x0 + W].copy()


def cara_ladrillo(foto, caja, pulgares):
    """Cara del ladrillo real sin los pulgares: las estrías son horizontales, así que cada
    zona tapada se rellena con la que tiene al lado, a la misma altura."""
    x0, y0, x1, y1 = caja
    a = foto.astype(np.float32).copy()
    for px0, py0, px1, py1, lado in pulgares:
        w = px1 - px0
        src = a[py0:py1, px0 + lado * w:px1 + lado * w][:, ::-1].copy()   # espejo
        k = np.zeros((py1 - py0, w), np.float32)
        k[:] = 1
        r = 10
        ramp = np.linspace(0, 1, r + 2)[1:-1]
        k[:r] *= ramp[:, None]
        k[-r:] *= ramp[::-1][:, None]
        if lado > 0:
            k[:, -r:] *= ramp[::-1]
        else:
            k[:, :r] *= ramp
        a[py0:py1, px0:px1] = a[py0:py1, px0:px1] * (1 - k[..., None]) + src * k[..., None]
    b = 3                                    # sin el canto irregular
    cara = np.clip(a[y0 + b:y1 - b, x0 + b:x1 - b], 0, 255).astype(np.uint8)
    return cv2.resize(cara, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LANCZOS4)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--foto", required=True)
    ap.add_argument("--video", required=True, help="reel original")
    ap.add_argument("--out", required=True)
    ap.add_argument("--caja", type=int, nargs=4, default=[255, 813, 823, 1089],
                    help="ladrillo en la foto a 1080x1920: x0 y0 x1 y1")
    ap.add_argument("--palabra", default="CASA")
    ap.add_argument("--tiempos", type=float, nargs="+", default=[0.97, 2.27, 3.73, 4.83])
    ap.add_argument("--corte", type=int, default=189, help="fotograma donde empiezan las fotos")
    a = ap.parse_args()

    x0, y0, x1, y1 = a.caja
    foto = np.asarray(Image.open(a.foto).convert("RGB").resize((W, H), Image.LANCZOS))
    # la palabra guarda con el ladrillo la misma proporción que en el original (46 px / 345 px)
    C.SIZE = round(46 * (x1 - x0) / 345)
    C.CENTRO_X = (x0 + x1) / 2
    C.TOPE_Y = round((y0 + y1) / 2 - C.SIZE * 0.70 / 2)
    capas = [np.asarray(C.capa_texto(a.palabra, n)).astype(np.float32)
             for n in range(len(a.palabra) + 1)]
    letra_f = [round(t * FPS) for t in a.tiempos]
    lineas = [("h", -G, y0 - G, 0, 36), ("v", -G, x0 - G, 37, 60),
              ("h", H, y1, 75, 115), ("v", W, x1, 120, 145)]
    etiqueta = cara_ladrillo(foto, a.caja, [(250, 900, 325, 1040, 1), (745, 925, 828, 1070, -1)])

    def dibuja(base, f, n):
        out = base.copy()
        for tipo, desde, hasta, f0, f1 in lineas:
            if f < f0:
                continue
            p = min(1.0, (f - f0) / (f1 - f0))
            pos = round(desde + (hasta - desde) * (1 - (1 - p) ** EASE))
            s = slice(max(pos, 0), max(pos + G, 0))
            if tipo == "h":
                out[s, :] = 255
            else:
                out[:, s] = 255
        if n:
            al = capas[n][..., 3:] / 255
            out = (out * (1 - al) + 255 * al + 0.5).astype(np.uint8)
        return out

    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", a.video,
                            "-map", "0:v", "-map", "1:a", "-c:a", "copy", "-c:v", "libx264",
                            "-preset", "slow", "-crf", "17", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    ant = listo = None
    for i, fr in enumerate(C.frames(a.video)):
        if i < a.corte:
            out = dibuja(foto, i, sum(i >= lf for lf in letra_f))
        else:
            mini = fr[::6, ::6].astype(np.int16)
            if ant is None or np.abs(mini - ant).mean() > 5:      # foto nueva
                base = limpia(fr)
                base[y0:y1, x0:x1] = etiqueta
                listo = dibuja(base, 10 ** 6, len(a.palabra))
            ant, out = mini, listo
        enc.stdin.write(out.tobytes())
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg ha fallado")
    print("OK", a.out, "fotogramas", i + 1)


if __name__ == "__main__":
    main()
