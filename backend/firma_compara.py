"""Comparación de firmas dibujadas en la pantalla (dic 2026).

Pedido de David: cuando la encargada (líder) firma para autorizar unas vacaciones, la firma se compara con
las que ya ha hecho antes; si no se parece, se le avisa que firme bien (como siempre lo hace).

No es un peritaje: es una comparación de forma para detectar firmas hechas "a la carrera" o por otra
persona. Mide qué tanto se parecen la forma general (proporción), dónde cae la tinta (cuadrícula y
perfiles) y la distancia entre los trazos (chamfer), contra cada firma anterior, y se queda con la más
parecida. Calibrado con firmas sintéticas: la misma firma con variaciones normales (tamaño, inclinación,
trazo) da 0.7–0.97 y firmas de otra persona 0.2–0.55; el umbral es 0.55.
"""
import base64
import io

import numpy as np
from PIL import Image

UMBRAL = 0.55          # parecido mínimo para aceptarla
MIN_TINTA = 60         # pixeles de tinta para considerarla una firma


class FirmaInvalida(ValueError):
    pass


def _mascara_tinta(data_url):
    """Pixeles con tinta. Las firmas de la web vienen con fondo transparente y tinta del color del tema (puede
    ser blanca en tema oscuro): ahí la tinta es lo que no es transparente. Las de la app vienen en blanco con
    tinta oscura."""
    if not data_url:
        raise FirmaInvalida("No llegó la firma.")
    crudo = base64.b64decode(str(data_url).split(",", 1)[-1])
    img = Image.open(io.BytesIO(crudo))
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = np.asarray(img.convert("RGBA"))
        alfa = rgba[:, :, 3]
        if (alfa < 20).mean() > 0.3:          # fondo transparente: la tinta es lo opaco
            return alfa > 80
        img = img.convert("RGBA")
        fondo = Image.new("RGBA", img.size, (255, 255, 255, 255))
        fondo.alpha_composite(img)
        img = fondo
    gris = np.asarray(img.convert("L"), dtype=np.float32)
    claro = (gris > 128).mean() > 0.5
    return gris < 150 if claro else gris > 105    # tinta clara sobre fondo oscuro también cuenta


def _tinta(data_url):
    tinta = _mascara_tinta(data_url)
    if tinta.sum() < MIN_TINTA:
        raise FirmaInvalida("La firma está vacía o es muy pequeña.")
    ys, xs = np.nonzero(tinta)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    return tinta[y0:y1, x0:x1]


def _redimensionar(mask, alto, ancho):
    img = Image.fromarray((mask * 255).astype(np.uint8)).resize((ancho, alto), Image.BILINEAR)
    return np.asarray(img, dtype=np.float32) / 255.0


def _engrosar(m, r=1):
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out = np.maximum(out, np.roll(np.roll(m, dy, 0), dx, 1))
    return out


def _distancia(mask):
    """Transformada de distancia aproximada (dos pasadas, métrica chamfer 3-4)."""
    INF = 1e6
    h, w = mask.shape
    d = np.where(mask, 0.0, INF)
    for y in range(h):
        for x in range(w):
            if d[y, x] == 0:
                continue
            v = d[y, x]
            if x > 0: v = min(v, d[y, x - 1] + 3)
            if y > 0:
                v = min(v, d[y - 1, x] + 3)
                if x > 0: v = min(v, d[y - 1, x - 1] + 4)
                if x < w - 1: v = min(v, d[y - 1, x + 1] + 4)
            d[y, x] = v
    for y in range(h - 1, -1, -1):
        for x in range(w - 1, -1, -1):
            v = d[y, x]
            if x < w - 1: v = min(v, d[y, x + 1] + 3)
            if y < h - 1:
                v = min(v, d[y + 1, x] + 3)
                if x < w - 1: v = min(v, d[y + 1, x + 1] + 4)
                if x > 0: v = min(v, d[y + 1, x - 1] + 4)
            d[y, x] = v
    return d / 3.0


def rasgos(data_url):
    """Lo que se compara de una firma (se puede guardar para no recalcular)."""
    t = _tinta(data_url)
    h, w = t.shape
    proporcion = float(np.log(max(w, 1) / max(h, 1)))
    norm = _redimensionar(t.astype(np.float32), 48, 144) > 0.2
    norm = _engrosar(norm, 1)
    cuad = _redimensionar(norm.astype(np.float32), 6, 18)
    cuad = cuad / (cuad.sum() or 1)
    perfil_x = norm.mean(axis=0)
    perfil_y = norm.mean(axis=1)
    return {"proporcion": proporcion, "mask": norm, "cuad": cuad, "px": perfil_x, "py": perfil_y,
            "dist": _distancia(norm)}


def _corr(a, b):
    a = a - a.mean(); b = b - b.mean()
    n = np.sqrt((a * a).sum() * (b * b).sum())
    return float((a * b).sum() / n) if n else 0.0


def parecido(ra, rb):
    """0 (nada que ver) a 1 (iguales)."""
    s_prop = float(np.exp(-abs(ra["proporcion"] - rb["proporcion"]) * 2.2))
    s_cuad = max(0.0, _corr(ra["cuad"].ravel(), rb["cuad"].ravel()))
    s_perf = max(0.0, (_corr(ra["px"], rb["px"]) + _corr(ra["py"], rb["py"])) / 2)
    # chamfer simétrico: qué tan lejos queda la tinta de una de la tinta de la otra (en pixeles de 48x144)
    da = rb["dist"][ra["mask"]].mean() if ra["mask"].any() else 20
    db_ = ra["dist"][rb["mask"]].mean() if rb["mask"].any() else 20
    s_cham = float(np.exp(-((da + db_) / 2) / 3.2))
    return round(0.15 * s_prop + 0.25 * s_cuad + 0.2 * s_perf + 0.4 * s_cham, 3)


def comparar(firma_nueva, anteriores, umbral=UMBRAL):
    """firma_nueva: data URL; anteriores: lista de data URLs. Regresa
    {"ok", "parecido" (el mejor), "comparadas", "primera"}. Sin anteriores: se acepta (queda de referencia)."""
    nueva = rasgos(firma_nueva)
    puntajes = []
    for f in anteriores:
        try:
            puntajes.append(parecido(nueva, rasgos(f)))
        except Exception:
            continue
    if not puntajes:
        return {"ok": True, "parecido": None, "comparadas": 0, "primera": True}
    mejor = max(puntajes)
    return {"ok": mejor >= umbral, "parecido": mejor, "comparadas": len(puntajes), "primera": False}
