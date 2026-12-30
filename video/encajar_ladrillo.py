#!/usr/bin/env python3
"""Prepara la foto real del ladrillo para el reel 101 trabajando por capas.

La pared y el techo se quedan como en la foto (escala uniforme a 1080x1920). Los brazos con
el ladrillo se recortan y se reducen para que el ladrillo mida 345 px de ancho, como el del
vídeo original; las mangas crecen poco a poco hacia los bordes (más cerca de la cámara) y se
prolongan con su propio tejido. El hueco que dejan en la pared se rellena con pared.

  python3 video/encajar_ladrillo.py foto.webp mascara.png fondo.png
"""
import argparse
import os
import sys

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
W, H = 1080, 1920
CX, CY, ANCHO = 563, 865, 345
BRICK = (222, 709, 718, 947)      # ladrillo en la foto de 941x1672
Y_MANOS = 1035                    # hasta aquí (manos y puños) la escala es uniforme
PAD = 320


def rellenar_pared(im, mask):
    m = cv2.dilate(mask, np.ones((15, 15), np.uint8))
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2Lab)
    out = lab.copy()
    cv2.xphoto.inpaint(lab, 255 - m, out, cv2.xphoto.INPAINT_SHIFTMAP)
    out = cv2.cvtColor(out, cv2.COLOR_Lab2BGR)
    # el relleno puede arrastrar restos del propio ladrillo: la franja inferior del hueco se
    # rehace reflejando hacia arriba la pared que hay justo debajo
    o = out.astype(int)
    resto = ((o[..., 2] - o[..., 0] > 75) & (o[..., 2] - o[..., 1] > 35) & (m > 0)).astype(np.uint8)
    resto = cv2.dilate(resto, np.ones((13, 13), np.uint8))
    out = cv2.inpaint(out, resto, 7, cv2.INPAINT_TELEA)
    y1, n, r = BRICK[3] + 14, 190, 26

    def pegar(parche, x0, x1, abajo):
        al = np.ones((n, x1 - x0), np.float32)
        t = np.linspace(0, 1, r)
        al[:, :r] *= t; al[:, -r:] *= t[::-1]; al[:r] *= t[:, None]
        if abajo:
            al[-r:] *= t[::-1][:, None]
        z = out[y1 - n:y1, x0:x1].astype(np.float32)
        out[y1 - n:y1, x0:x1] = (z * (1 - al[..., None]) + parche * al[..., None]).astype(np.uint8)

    # izquierda: pared lisa tomada de más abajo, igualada al tono de la zona
    lisa = im[1400:1400 + n, 215:400].astype(np.float32)
    tono = im[y1 + 40:y1 + 130, 262:318].reshape(-1, 3).mean(0)
    lisa = np.clip(lisa + tono - lisa.reshape(-1, 3).mean(0), 0, 255)
    pegar(lisa, 244, 429, True)
    # derecha: reflejo de las franjas de yeso, que así continúan hacia arriba
    pegar(out[y1:y1 + n, 403:BRICK[2] - 42][::-1].astype(np.float32), 403, BRICK[2] - 42, False)
    # borde recto del yeso junto a la mano derecha
    el = np.zeros(m.shape, np.float32)
    cv2.ellipse(el, (682, 797), (46, 20), 0, 0, 360, 1.0, -1)
    el = cv2.GaussianBlur(el, (0, 0), 8)[..., None]
    out = (out * (1 - el) + cv2.GaussianBlur(out, (0, 0), 13) * el).astype(np.uint8)
    a = cv2.GaussianBlur((m > 0).astype(np.float32), (0, 0), 3)[..., None]
    return np.clip(im * (1 - a) + out * a, 0, 255).astype(np.uint8)


def ampliar_mangas(im, mask):
    """Añade manga fuera de los bordes: tejido reflejado y silueta prolongada."""
    h, w = mask.shape
    # corregir los dos bordes exteriores del recorte donde la manga toca el límite
    izq = np.array([[-PAD, 1660], [-150, 1405], [0, 1157], [40, 1088], [97, 1010]])
    der = np.array([[822, 1020], [880, 1060], [941, 1108], [1010, 1175], [1110, 1300],
                    [1261, 1530]])
    big = cv2.copyMakeBorder(im, 0, PAD, PAD, PAD, cv2.BORDER_REFLECT_101)
    m = cv2.copyMakeBorder(mask, 0, PAD, PAD, PAD, cv2.BORDER_CONSTANT, value=0)
    m[h:, :] = cv2.flip(m[h - PAD:h, :], 0)
    # izquierda
    zona = np.zeros_like(m)
    cv2.fillPoly(zona, [np.vstack([izq, [[97, 1200], [97, h + PAD], [-PAD, h + PAD]]]) + [PAD, 0]], 255)
    lim = np.zeros_like(m); lim[:, :PAD + 60] = 255
    m = np.where((lim > 0) & (np.arange(m.shape[0])[:, None] > 1080), zona, m)
    # derecha
    zona = np.zeros_like(m)
    cv2.fillPoly(zona, [np.vstack([der, [[1261, h + PAD], [930, h + PAD], [930, 1300], [835, 1150], [800, 1060]]])
                        + [PAD, 0]], 255)
    m[1015:, PAD + 818:] = np.maximum(m[1015:, PAD + 818:], zona[1015:, PAD + 818:])
    m[:, PAD:] = cv2.morphologyEx(m[:, PAD:], cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8))
    return big, m.astype(np.uint8)


def capa_brazos(im, mask, sy_rel=0.90, k_fin=1.70, forma=1.2):
    big, m = ampliar_mangas(im, mask)
    h = im.shape[0]
    bcx, bcy = (BRICK[0] + BRICK[2]) / 2, (BRICK[1] + BRICK[3]) / 2
    k0 = ANCHO / (BRICK[2] - BRICK[0])
    ys = np.arange(0, h + PAD, 0.25)
    t = np.clip((ys - Y_MANOS) / (h - Y_MANOS), 0, 1.4) ** forma
    k = k0 + (k_fin - k0) * t
    c = sy_rel + (1.18 - sy_rel) * np.clip((ys - Y_MANOS) / 200, 0, 1)
    v = k * c
    out_y = np.cumsum(v) * 0.25
    out_y += CY - np.interp(bcy, ys, out_y)
    sy = np.interp(np.arange(H), out_y, ys, left=-10, right=h + PAD - 1)
    kk = np.interp(sy, ys, k)
    mapx = (bcx + (np.arange(W)[None] - CX) / kk[:, None] + PAD).astype(np.float32)
    mapy = np.repeat(sy[:, None], W, 1).astype(np.float32)
    # al reducir hay que suavizar antes para que las ranuras del ladrillo no hagan muaré
    suave = cv2.GaussianBlur(big, (0, 0), 0.55)
    rgb = cv2.remap(suave, mapx, mapy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101)
    me = cv2.erode(m, np.ones((3, 3), np.uint8))
    al = cv2.remap(cv2.GaussianBlur(me, (0, 0), 0.9), mapx, mapy, cv2.INTER_LINEAR)
    caja = (CX - ANCHO / 2, np.interp(BRICK[1], ys, out_y), CX + ANCHO / 2,
            np.interp(BRICK[3], ys, out_y))
    return rgb, al.astype(np.float32) / 255, caja


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("foto"); ap.add_argument("mascara"); ap.add_argument("salida")
    ap.add_argument("--pared", help="guarda también la pared sin brazos")
    a = ap.parse_args()
    im = cv2.cvtColor(np.asarray(Image.open(a.foto).convert("RGB")), cv2.COLOR_RGB2BGR)
    mask = cv2.imread(a.mascara, 0)
    pared = rellenar_pared(im, mask)
    pared = cv2.resize(pared, (W, H), interpolation=cv2.INTER_LANCZOS4)
    if a.pared:
        cv2.imwrite(a.pared, pared)
    rgb, al, caja = capa_brazos(im, mask)
    # limpiar las manchas blancas del ladrillo solo detrás de la palabra, para que se lea bien
    y0, y1, x0, x1 = 832, 915, 470, 665
    z = np.clip(rgb[y0:y1, x0:x1], 0, 255).astype(np.uint8)
    claro = (z[..., 0].astype(int) > np.median(z[..., 0]) + 22).astype(np.uint8)
    claro = cv2.dilate(claro, np.ones((3, 5), np.uint8))
    rgb[y0:y1, x0:x1] = cv2.inpaint(z, claro, 3, cv2.INPAINT_TELEA)
    # aclarar un poco manos, mangas y ladrillo, que estaban a contraluz de la pared
    rgb = 255 * (rgb.astype(np.float32) / 255) ** 0.84
    al = al[..., None]
    out = np.clip(pared * (1 - al) + rgb * al, 0, 255).astype(np.uint8)
    from ladrillo_real import mejora_luz
    mejora_luz(Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))).save(a.salida)
    print("ladrillo: x %.0f-%.0f  y %.0f-%.0f  (%.0f x %.0f px)" %
          (caja[0], caja[2], caja[1], caja[3], caja[2] - caja[0], caja[3] - caja[1]))


if __name__ == "__main__":
    main()
