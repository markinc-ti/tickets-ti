"""Estados, municipios/ciudades y códigos postales de México (para capturar direcciones rápido).

Datos: Catálogo Nacional de Códigos Postales de SEPOMEX (Correos de México), tomado del paquete
mx-codigos-postales (licencia MIT), en backend/datos/geo_mx.json:
  estados: [[nombre, [municipios], [ciudades]], ...]
  cp: {"estado.municipio.ciudad": ["72820", ...]}  (índices; -1 = sin dato)
"""
import json
import os
import unicodedata
from functools import lru_cache

_RUTA = os.path.join(os.path.dirname(__file__), "datos", "geo_mx.json")


@lru_cache(maxsize=1)
def _datos():
    with open(_RUTA, encoding="utf-8") as f:
        d = json.load(f)
    por_cp = {}
    for clave, cps in d["cp"].items():
        ei, mi, ci = (int(x) for x in clave.split("."))
        for cp in cps:
            por_cp[cp] = (ei, mi, ci)
    return d, por_cp


def _sin_acentos(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t or "")) if unicodedata.category(c) != "Mn").lower().strip()


def catalogo():
    """Lo que necesita la pantalla: estados y, por estado, municipios + ciudades (sin repetir)."""
    d, _ = _datos()
    estados = []
    for nombre, muns, ciudades in d["estados"]:
        vistos, lugares = set(), []
        for x in list(muns) + list(ciudades):
            k = _sin_acentos(x)
            if x and k not in vistos:
                vistos.add(k); lugares.append(x)
        estados.append({"nombre": nombre, "ciudades": sorted(lugares, key=_sin_acentos)})
    return {"estados": estados, "fuente": d.get("fuente"), "fecha": d.get("fecha")}


def buscar_cp(cp):
    """{"cp", "estado", "municipio", "ciudad"} o None si el código no existe."""
    cp = "".join(ch for ch in str(cp or "") if ch.isdigit())
    if len(cp) != 5:
        return None
    d, por_cp = _datos()
    x = por_cp.get(cp)
    if not x:
        return None
    ei, mi, ci = x
    nombre, muns, ciudades = d["estados"][ei]
    municipio = muns[mi] if 0 <= mi < len(muns) else None
    ciudad = ciudades[ci] if 0 <= ci < len(ciudades) else None
    return {"cp": cp, "estado": nombre, "municipio": municipio, "ciudad": ciudad or municipio}


def lugar(ciudad=None, estado=None, cp=None):
    """'Puebla, Puebla 72820' (lo que haya)."""
    partes = [x for x in (ciudad, estado) if x]
    txt = ", ".join(partes)
    if cp:
        txt = f"{txt} {cp}".strip() if txt else f"C.P. {cp}"
    return txt or None
