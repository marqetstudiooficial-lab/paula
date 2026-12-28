#!/usr/bin/env python3
"""Cambia la palabra del reel del ladrillo (101_HOGAR) por otra, letra a letra.

El reel tiene dos partes, y en las dos el ladrillo es una imagen fija:
  1. 0 → ~6,3 s: manos sujetando un ladrillo; las letras aparecen una a una y cuatro
     líneas blancas van enmarcando el ladrillo.
  2. desde ~6,3 s: fotos de reformas con una etiqueta de ladrillo y la palabra completa.

Para borrar la palabra original:
  - parte 1: se pega el ladrillo limpio del primer fotograma (todavía sin letras);
  - parte 2: la etiqueta no aparece nunca limpia, así que se reconstruye una vez copiando
    la textura de ladrillo de encima y de debajo del texto, con costuras suavizadas.
Después se escribe la palabra nueva con la misma tipografía (Montserrat SemiBold 46 px,
espaciado 0,24) y la misma colocación: la primera letra no se mueve mientras se escribe
y la palabra completa queda centrada en el ladrillo. El audio se copia tal cual.

  python3 video/cambiar_palabra.py entrada.mp4 salida.mp4 --palabra CASA \
      --tiempos 0.97 2.27 3.73 4.83
"""
import argparse
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "Montserrat[wght].ttf")
# zona del texto original («HOGAR»: x 457–674, y 850–882) con margen, dentro del ladrillo
BX0, BX1, BY0, BY1 = 448, 684, 842, 891
LABEL = (806, 926, 396, 734)          # interior del ladrillo/etiqueta: y0, y1, x0, x1
CENTRO_X, TOPE_Y = 565.5, 850          # centro del ladrillo y altura de las mayúsculas
SIZE, WEIGHT, TRACK = 46, 600, 0.24


def frames(path):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    size = W * H * 3
    while True:
        b = p.stdout.read(size)
        if len(b) < size:
            break
        yield np.frombuffer(b, np.uint8).reshape(H, W, 3).copy()
    p.wait()


def limpia_etiqueta(fr):
    """Reconstruye la franja del texto copiando textura de encima y de debajo."""
    y0, y1, x0, x1 = LABEL
    out = fr.copy().astype(np.float32)
    band = BY1 - BY0                                  # alto de la franja a tapar
    half = band // 2
    top_src = fr[BY0 - half - 2:BY0 - 2, BX0:BX1].astype(np.float32)        # justo encima
    bot_src = fr[BY1 + 2:BY1 + 2 + (band - half), BX0:BX1].astype(np.float32)  # justo debajo
    patch = np.concatenate([top_src, bot_src], 0)
    # igualar el tono medio de cada fila con el de los bordes para que no haya escalón
    edge_top = fr[BY0 - 3:BY0, BX0:BX1].astype(np.float32).mean((0, 1))
    edge_bot = fr[BY1:BY1 + 3, BX0:BX1].astype(np.float32).mean((0, 1))
    ramp = np.linspace(0, 1, band)[:, None, None]
    target = edge_top * (1 - ramp) + edge_bot * ramp
    patch += target - patch.mean(1, keepdims=True)
    patch = np.clip(patch, 0, 255)
    # fundido suave en los cuatro bordes (4 px)
    a = np.ones((band, BX1 - BX0), np.float32)
    k = 4
    for i in range(k):
        w = (i + 1) / (k + 1)
        a[i, :] *= w; a[-1 - i, :] *= w; a[:, i] *= w; a[:, -1 - i] *= w
    reg = out[BY0:BY1, BX0:BX1]
    out[BY0:BY1, BX0:BX1] = reg * (1 - a[..., None]) + patch * a[..., None]
    return out.astype(np.uint8)


def capa_texto(palabra, n_letras):
    """Las primeras n letras, colocadas como en el original (inicio fijo, final centrado)."""
    f = ImageFont.truetype(FONT, SIZE)
    f.set_variation_by_axes([WEIGHT])
    d = ImageDraw.Draw(Image.new("L", (8, 8)))
    track = TRACK * SIZE
    adv = [d.textlength(c, font=f) for c in palabra]
    # ancho real de la palabra completa (de la tinta de la 1.ª letra a la de la última)
    first = d.textbbox((0, 0), palabra[0], font=f)
    x, last_right = 0.0, 0
    for c, w in zip(palabra, adv):
        bb = d.textbbox((x, 0), c, font=f)
        last_right = bb[2]
        x += w + track
    width = last_right - first[0]
    x0 = CENTRO_X - width / 2 - first[0]
    top = d.textbbox((0, 0), "H", font=f)[1]
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer)
    x = x0
    for c, w in list(zip(palabra, adv))[:n_letras]:
        dl.text((x, TOPE_Y - top), c, font=f, fill=(255, 255, 255, 255))
        x += w + track
    return layer


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("entrada")
    ap.add_argument("salida")
    ap.add_argument("--palabra", default="CASA")
    ap.add_argument("--tiempos", type=float, nargs="+", required=True,
                    help="segundo en que aparece cada letra")
    a = ap.parse_args()
    if len(a.tiempos) != len(a.palabra):
        sys.exit("hace falta un tiempo por letra")

    capas = [capa_texto(a.palabra, n) for n in range(len(a.palabra) + 1)]
    letra_f = [round(t * FPS) for t in a.tiempos]
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", a.entrada,
                            "-map", "0:v", "-map", "1:a", "-c:a", "copy", "-c:v", "libx264",
                            "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", "-shortest", a.salida],
                           stdin=subprocess.PIPE)
    ladrillo = None            # ladrillo limpio de la parte 1 (primer fotograma)
    etiqueta = None            # etiqueta limpia de la parte 2 (se reconstruye una vez)
    y0, y1, x0, x1 = LABEL
    for i, fr in enumerate(frames(a.entrada)):
        if ladrillo is None:
            ladrillo = fr[y0:y1, x0:x1].copy()
        # ¿parte 1 (mismo ladrillo que al principio) o parte 2 (etiqueta)?
        ref = fr[y0:y0 + 30, x0:x1].astype(int)       # franja alta, sin texto
        parte1 = np.abs(ref - ladrillo[:30].astype(int)).mean() < 8
        if parte1:
            fr[BY0:BY1, BX0:BX1] = ladrillo[BY0 - y0:BY1 - y0, BX0 - x0:BX1 - x0]
            n = sum(1 for lf in letra_f if i >= lf)
        else:
            if etiqueta is None:
                etiqueta = limpia_etiqueta(fr)[BY0:BY1, BX0:BX1]
            fr[BY0:BY1, BX0:BX1] = etiqueta
            n = len(a.palabra)
        if n:
            img = Image.fromarray(fr).convert("RGBA")
            img.alpha_composite(capas[n])
            fr = np.asarray(img.convert("RGB"))
        enc.stdin.write(fr.tobytes())
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg ha fallado")
    print("OK", a.salida)


if __name__ == "__main__":
    main()
