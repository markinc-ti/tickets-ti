"""Soporte técnico: reportes fijos (un clic y sale, como los reportes de Microsip).

Cada reporte es una definición (id, categoría, título, descripción, si lleva costos) y una función que,
con los reportes de soporte ya filtrados, regresa:
    {"resumen": [{"t": etiqueta, "v": valor, "tipo": "n|d|p|t"}],
     "secciones": [{"titulo", "columnas": [[etiqueta, clave, tipo]], "filas": [...], "totales": {clave: valor}}],
     "nota": texto}
tipo de columna: t texto · n número · d dinero · p porcentaje · f fecha · s semáforo.
El mismo resultado se pinta en pantalla, en PDF (formato tipo Microsip) y en Excel.
Los reportes con costos solo los ve Administración (rol administrador).
"""
import base64
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime

import db

ESTADOS = db.ESTADOS_SOPORTE
ESTADOS_CORTOS = {"orden_pendiente_firma": "Falta firma", "diagnostico": "En diagnóstico", "resolucion_enviada": "Resolución enviada",
                  "enviado": "Enviado", "instalado": "Instalado", "cerrado": "Cerrado", "cancelado": "Cancelado"}
VEREDICTOS = {"ajuste": "Ajuste sencillo", "aplica": "Aplica garantía", "no_aplica": "No aplica garantía"}

# ------------------------------------------------------------------ datos

_COLS = """r.id, r.folio, r.tipo_servicio, r.estado, r.cliente_nombre, r.cliente_telefono, r.cliente_ciudad, r.cliente_estado,
    r.tipo_unidad, r.modelo, r.numero_serie, r.problema, r.firma_en, r.firma_origen, r.resolucion_enviada_en, r.encuesta_en,
    r.encuesta_json, r.creado_en, r.actualizado_en, u.nombre_completo AS creado_por_nombre, r.aprob_estado, r.aprob_en,
    r.conformidad_en, r.veredicto, r.veredicto_en, r.cliente_tipo, r.deposito_venta, r.tecnico_instalo, r.fallas_json,
    r.fallas_esp_json, r.fecha_instalacion, r.paqueteria, r.refacciones_json, r.interno_json, r.importado_json,
    r.seguimiento_json, r.motivo_cancelacion"""


def _j(v, d):
    if v in (None, ""):
        return d
    if isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v)
    except Exception:
        return d


def cargar(empresa_id):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute(f"""SELECT {_COLS} FROM soporte_reportes r LEFT JOIN users u ON u.id = r.creado_por_id
                    WHERE r.empresa_id = %s ORDER BY r.folio DESC""", (empresa_id,))
    filas = [dict(x) for x in cur.fetchall()]
    ids = [f["id"] for f in filas]
    hist = defaultdict(dict)
    if ids:
        cur.execute("""SELECT reporte_id, estado, MIN(creado_en) AS en FROM soporte_historial
                       WHERE reporte_id = ANY(%s) AND estado IS NOT NULL GROUP BY reporte_id, estado""", (ids,))
        for h in cur.fetchall():
            hist[h["reporte_id"]][h["estado"]] = h["en"]
    cur.close(); conn.close()
    for f in filas:
        f["interno"] = _j(f.pop("interno_json"), {}) or {}
        f["refacciones"] = _j(f.pop("refacciones_json"), []) or []
        f["importado"] = _j(f.pop("importado_json"), {}) or {}
        f["seguimiento"] = _j(f.pop("seguimiento_json"), {}) or {}
        f["encuesta"] = _j(f.pop("encuesta_json"), {}) or {}
        f["fallas"] = _j(f.pop("fallas_json"), []) or []
        f["fallas_esp"] = _j(f.pop("fallas_esp_json"), []) or []
        f["hist"] = hist.get(f["id"], {})
    return filas


def _d(v):
    """'AAAA-MM-DD...' → date (o None)."""
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _dias(a, b):
    a, b = _d(a), _d(b)
    if a and b:
        n = (b - a).days
        return n if 0 <= n <= 1000 else None
    return None


def folio(r):
    return f"SOP-{int(r['folio']):06d}"


def _norm(t):
    return " ".join(str(t or "").split())


def _llave(t):
    return _norm(t).casefold()


def fallas_de(r):
    fs = [x for x in (r.get("fallas") or []) if x]
    if not fs and r["importado"].get("tipo_falla"):
        fs = [r["importado"]["tipo_falla"]]
    return [_norm(x) for x in fs]


def modelo_de(r):
    return _norm(r.get("modelo") or r.get("tipo_unidad")) or "Sin modelo"


def deposito_de(r):
    return _norm(r.get("deposito_venta") or r["interno"].get("distribuidor")) or "Sin dato"


def tecnico_de(r):
    return _norm(r.get("tecnico_instalo") or r["importado"].get("tecnico")) or "Sin dato"


def instalacion_de(r):
    v = r.get("fecha_instalacion")
    if v and _d(v):
        return v[:10]
    v = r["importado"].get("fecha_compra")
    return v[:10] if v and _d(v) else None


def fecha_envio_de(r):
    return (r["hist"].get("enviado") or r["importado"].get("fecha_envio") or "")[:10] or None


def fecha_cierre_de(r):
    return (r["hist"].get("cerrado") or r.get("conformidad_en") or r["importado"].get("fecha_cierre") or "")[:10] or None


def servicio_de(r):
    return db.TIPOS_SERVICIO_SOPORTE.get(r["tipo_servicio"], (r["tipo_servicio"] or "").title())


def costo_de(r):
    try:
        return float(r["interno"].get("costo_total") or 0)
    except (TypeError, ValueError):
        return 0.0


def causas_de(r):
    return [_norm(c) for c in (r["interno"].get("causas") or []) if c] or ([_norm(r["importado"]["causa"])] if r["importado"].get("causa") else [])


def filtrar(filas, f):
    d, h = f.get("desde") or "0000-00-00", f.get("hasta") or "9999-99-99"
    out = []
    for r in filas:
        if not (d <= (r["creado_en"] or "")[:10] <= h):
            continue
        if f.get("tipo") and r["tipo_servicio"] != f["tipo"]:
            continue
        if f.get("modelo") and _llave(f["modelo"]) not in (_llave(r.get("modelo")), _llave(r.get("tipo_unidad"))):
            continue
        if f.get("deposito") and _llave(f["deposito"]) != _llave(deposito_de(r)):
            continue
        if f.get("estado_mx") and _llave(f["estado_mx"]) != _llave(r.get("cliente_estado")):
            continue
        out.append(r)
    return out


def _contar(filas, fn):
    c, etq = Counter(), {}
    for r in filas:
        for k in fn(r):
            if k:
                ll = _llave(k); etq.setdefault(ll, _norm(k)); c[ll] += 1
    return [(etq[k], n) for k, n in c.most_common()]


def _pct(a, b):
    return round(a / b * 100, 1) if b else 0


def _mediana(v):
    v = sorted(x for x in v if x is not None)
    return v[len(v) // 2] if v else None


def _prom(v):
    v = [x for x in v if x is not None]
    return round(sum(v) / len(v), 1) if v else None


def _fila_base(r):
    return {"folio": folio(r), "fecha": (r["creado_en"] or "")[:10], "cliente": r["cliente_nombre"], "modelo": modelo_de(r),
            "serie": r.get("numero_serie") or "", "servicio": servicio_de(r), "estatus": ESTADOS_CORTOS.get(r["estado"], r["estado"]),
            "falla": ", ".join(fallas_de(r)), "deposito": deposito_de(r), "ciudad": ", ".join(x for x in (r.get("cliente_ciudad"), r.get("cliente_estado")) if x)}


COL_BASE = [["Folio", "folio", "t"], ["Fecha", "fecha", "f"], ["Cliente", "cliente", "t"], ["Modelo", "modelo", "t"], ["Serie", "serie", "t"]]

# ------------------------------------------------------------------ reportes


def r_abiertos(filas, f, todos):
    hoy = date.today()
    ab = [r for r in todos if r["estado"] not in ("cerrado", "cancelado")]
    ab = filtrar(ab, {**f, "desde": None, "hasta": None})
    out = []
    for r in ab:
        dias = (hoy - (_d(r["creado_en"]) or hoy)).days
        out.append({**_fila_base(r), "dias": dias, "semaforo": "verde" if dias <= 7 else "amarillo" if dias <= 15 else "rojo"})
    out.sort(key=lambda x: -x["dias"])
    por_est = Counter(x["estatus"] for x in out)
    return {"resumen": [{"t": "Abiertos", "v": len(out), "tipo": "n"},
                        {"t": "Hasta 7 días", "v": sum(1 for x in out if x["semaforo"] == "verde"), "tipo": "n"},
                        {"t": "8 a 15 días", "v": sum(1 for x in out if x["semaforo"] == "amarillo"), "tipo": "n"},
                        {"t": "Más de 15 días", "v": sum(1 for x in out if x["semaforo"] == "rojo"), "tipo": "n"}],
            "secciones": [{"titulo": "Por estatus", "columnas": [["Estatus", "e", "t"], ["Reportes", "n", "n"]],
                           "filas": [{"e": k, "n": v} for k, v in por_est.most_common()], "totales": {"e": "Total", "n": len(out)}},
                          {"titulo": "Reportes abiertos (los más antiguos primero)",
                           "columnas": [["", "semaforo", "s"], ["Días", "dias", "n"]] + COL_BASE + [["Servicio", "servicio", "t"], ["Estatus", "estatus", "t"]],
                           "filas": out}],
            "nota": "Semáforo: verde hasta 7 días, amarillo de 8 a 15, rojo más de 15 días desde que se creó el reporte. "
                    "Toma todos los abiertos, sin importar las fechas del filtro."}


def r_pendientes(filas, f, todos):
    ab = filtrar(todos, {**f, "desde": None, "hasta": None})
    hoy = date.today()

    def sec(titulo, cond, fecha_ref):
        fl = []
        for r in ab:
            if cond(r):
                ref = fecha_ref(r) or r["creado_en"]
                fl.append({**_fila_base(r), "desde": (ref or "")[:10], "dias": (hoy - (_d(ref) or hoy)).days})
        fl.sort(key=lambda x: -x["dias"])
        return {"titulo": f"{titulo} ({len(fl)})", "columnas": COL_BASE + [["Esperando desde", "desde", "f"], ["Días", "dias", "n"]], "filas": fl}
    s = [
        sec("Falta la firma del cliente en la orden", lambda r: r["estado"] == "orden_pendiente_firma", lambda r: r["creado_en"]),
        sec("Por aprobar de Dirección", lambda r: r.get("aprob_estado") == "pendiente" and r["estado"] not in ("cerrado", "cancelado"),
            lambda r: r["hist"].get("diagnostico")),
        sec("Resolución enviada, falta mandar refacciones o visita", lambda r: r["estado"] == "resolucion_enviada", lambda r: r.get("resolucion_enviada_en")),
        sec("Enviados, falta instalar", lambda r: r["estado"] == "enviado", lambda r: fecha_envio_de(r)),
        sec("Instalados, falta firma de conformidad", lambda r: r["estado"] == "instalado", lambda r: r["hist"].get("instalado")),
        sec("Resolución enviada sin encuesta contestada",
            lambda r: r.get("resolucion_enviada_en") and not r.get("encuesta_en") and r["estado"] != "cancelado" and not r["importado"],
            lambda r: r.get("resolucion_enviada_en")),
    ]
    return {"resumen": [{"t": x["titulo"].rsplit(" (", 1)[0], "v": len(x["filas"]), "tipo": "n"} for x in s], "secciones": s,
            "nota": "Muestra lo pendiente a hoy, sin importar las fechas del filtro."}


def r_periodo(filas, f, todos):
    fl = [{**_fila_base(r), "veredicto": VEREDICTOS.get(r.get("veredicto"), r.get("veredicto") or "")} for r in filas]
    por_est = Counter(x["estatus"] for x in fl)
    por_tipo = Counter(x["servicio"] for x in fl)
    return {"resumen": [{"t": "Reportes", "v": len(fl), "tipo": "n"}] + [{"t": k, "v": v, "tipo": "n"} for k, v in por_tipo.most_common(3)]
            + [{"t": "Cerrados", "v": por_est.get("Cerrado", 0), "tipo": "n"}],
            "secciones": [{"titulo": "Reportes", "columnas": COL_BASE + [["Servicio", "servicio", "t"], ["Falla", "falla", "t"],
                                                                        ["Veredicto", "veredicto", "t"], ["Estatus", "estatus", "t"]], "filas": fl,
                           "totales": {"folio": f"{len(fl)} reportes"}}]}


def r_tiempos(filas, f, todos):
    det = []
    for r in filas:
        c = r["creado_en"]
        det.append({**_fila_base(r), "persona": r.get("creado_por_nombre") or ("Histórico" if r["importado"] else "—"),
                    "a_firma": _dias(c, r.get("firma_en")) if r.get("firma_origen") != "importado" else None,
                    "a_diag": _dias(c, r.get("veredicto_en") or r["hist"].get("diagnostico")),
                    "a_resol": _dias(c, r.get("resolucion_enviada_en")), "a_envio": _dias(c, fecha_envio_de(r)), "a_cierre": _dias(c, fecha_cierre_de(r))})
    claves = [("a_firma", "A firma"), ("a_diag", "A diagnóstico"), ("a_resol", "A resolución"), ("a_envio", "A envío"), ("a_cierre", "A cierre")]

    def agrupa(fn, nombre):
        g = defaultdict(list)
        for x in det:
            g[fn(x)].append(x)
        out = []
        for k in sorted(g):
            row = {"g": k, "n": len(g[k])}
            for c, _ in claves:
                row[c] = _prom([x[c] for x in g[k]])
            out.append(row)
        return {"titulo": f"Promedio de días por {nombre}", "columnas": [[nombre.capitalize(), "g", "t"], ["Reportes", "n", "n"]] + [[e, c, "n"] for c, e in claves],
                "filas": out}
    return {"resumen": [{"t": f"Mediana {e.lower()}", "v": _mediana([x[c] for x in det]), "tipo": "n"} for c, e in claves if c != "a_firma"],
            "secciones": [agrupa(lambda x: x["fecha"][:7], "mes"), agrupa(lambda x: x["persona"], "persona"),
                          {"titulo": "Detalle (días desde que se creó el reporte)", "columnas": [["Folio", "folio", "t"], ["Fecha", "fecha", "f"], ["Cliente", "cliente", "t"],
                                                                                                  ["Persona", "persona", "t"]] + [[e, c, "n"] for c, e in claves], "filas": det}],
            "nota": "Días naturales desde que se creó el reporte hasta cada paso. Vacío = el paso no ha pasado o no hay fecha."}


def r_fallas_modelo(filas, f, todos):
    top_f = [k for k, _ in _contar(filas, fallas_de)[:8]]
    g = defaultdict(Counter); tot = Counter()
    for r in filas:
        m = modelo_de(r); tot[m] += 1
        for x in fallas_de(r):
            g[m][_llave(x)] += 1
    cols = [["Modelo", "modelo", "t"], ["Reportes", "n", "n"]] + [[k, f"f{i}", "n"] for i, k in enumerate(top_f)]
    out = []
    for m, n in tot.most_common():
        row = {"modelo": m, "n": n}
        for i, k in enumerate(top_f):
            row[f"f{i}"] = g[m].get(_llave(k), 0) or None
        out.append(row)
    lista = [{"falla": k, "n": n, "p": _pct(n, len(filas))} for k, n in _contar(filas, fallas_de)]
    return {"resumen": [{"t": "Reportes", "v": len(filas), "tipo": "n"}, {"t": "Modelos", "v": len(tot), "tipo": "n"},
                        {"t": "Falla más común", "v": top_f[0] if top_f else "—", "tipo": "t"}],
            "secciones": [{"titulo": "Modelo contra las 8 fallas más comunes", "columnas": cols, "filas": out, "apaisado": True},
                          {"titulo": "Todas las fallas", "columnas": [["Falla", "falla", "t"], ["Reportes", "n", "n"], ["% de reportes", "p", "p"]], "filas": lista}]}


def r_causas(filas, f, todos):
    lista = _contar(filas, causas_de)
    sin = sum(1 for r in filas if not causas_de(r))
    return {"resumen": [{"t": "Reportes", "v": len(filas), "tipo": "n"}, {"t": "Con causa", "v": len(filas) - sin, "tipo": "n"},
                        {"t": "Causa principal", "v": lista[0][0] if lista else "—", "tipo": "t"}],
            "secciones": [{"titulo": "El problema fue por", "columnas": [["Causa", "c", "t"], ["Reportes", "n", "n"], ["% con causa", "p", "p"]],
                           "filas": [{"c": k, "n": n, "p": _pct(n, len(filas) - sin)} for k, n in lista] + ([{"c": "Sin clasificar", "n": sin, "p": None}] if sin else [])},
                          {"titulo": "Causa por modelo", "columnas": [["Modelo", "m", "t"], ["Causa", "c", "t"], ["Reportes", "n", "n"]],
                           "filas": [{"m": m, "c": c, "n": n} for (m, c), n in Counter((modelo_de(r), c) for r in filas for c in causas_de(r)).most_common(60)]}],
            "nota": "Los costos por causa están en el reporte \"Costo de garantías\" (solo Administración)."}


def r_reincidentes(filas, f, todos):
    g = defaultdict(list)
    for r in filas:
        s = re.sub(r"[^A-Z0-9]", "", (r.get("numero_serie") or "").upper())
        if s and s not in ("NA", "SN", "NOTIENE", "SINSERIE", "0"):
            g[s].append(r)
    out = []
    for s, rs in g.items():
        if len(rs) < 2:
            continue
        rs.sort(key=lambda r: r["creado_en"] or "")
        out.append({"serie": rs[-1].get("numero_serie"), "modelo": modelo_de(rs[-1]), "cliente": rs[-1]["cliente_nombre"], "n": len(rs),
                    "folios": ", ".join(folio(r) for r in rs), "primero": (rs[0]["creado_en"] or "")[:10], "ultimo": (rs[-1]["creado_en"] or "")[:10],
                    "fallas": ", ".join(k for k, _ in _contar(rs, fallas_de)[:4]), "deposito": deposito_de(rs[-1])})
    out.sort(key=lambda x: (-x["n"], x["ultimo"]))
    return {"resumen": [{"t": "Unidades con 2+ reportes", "v": len(out), "tipo": "n"}, {"t": "Con 3 o más", "v": sum(1 for x in out if x["n"] >= 3), "tipo": "n"},
                        {"t": "Reportes de reincidentes", "v": sum(x["n"] for x in out), "tipo": "n"}],
            "secciones": [{"titulo": "Unidades reincidentes", "columnas": [["Serie", "serie", "t"], ["Modelo", "modelo", "t"], ["Cliente", "cliente", "t"], ["Reportes", "n", "n"],
                                                                         ["Primero", "primero", "f"], ["Último", "ultimo", "f"], ["Fallas", "fallas", "t"], ["Folios", "folios", "t"]],
                           "filas": out, "apaisado": True}],
            "nota": "Junta la misma serie aunque se haya escrito con guiones o espacios. Cuenta solo los reportes dentro de las fechas del filtro."}


def r_tempranas(filas, f, todos):
    out = []
    con_fecha = 0
    for r in filas:
        inst = instalacion_de(r)
        if not inst:
            continue
        con_fecha += 1
        d = _dias(inst, r["creado_en"])
        if d is not None and d <= 90:
            out.append({**_fila_base(r), "instalacion": inst, "dias": d, "rango": "0 a 30 días" if d <= 30 else "31 a 90 días", "tecnico": tecnico_de(r)})
    out.sort(key=lambda x: x["dias"])
    a30 = sum(1 for x in out if x["dias"] <= 30)
    return {"resumen": [{"t": "Reportes con fecha de instalación", "v": con_fecha, "tipo": "n"}, {"t": "Falla en 0–30 días", "v": a30, "tipo": "n"},
                        {"t": "Falla en 31–90 días", "v": len(out) - a30, "tipo": "n"}, {"t": "% en los primeros 30 días", "v": _pct(a30, con_fecha), "tipo": "p"}],
            "secciones": [{"titulo": "Fallas por modelo (primeros 90 días)", "columnas": [["Modelo", "m", "t"], ["0–30 días", "a", "n"], ["31–90 días", "b", "n"]],
                           "filas": sorted([{"m": m, "a": sum(1 for x in out if x["modelo"] == m and x["dias"] <= 30) or None,
                                             "b": sum(1 for x in out if x["modelo"] == m and x["dias"] > 30) or None} for m in {x["modelo"] for x in out}],
                                           key=lambda y: -((y["a"] or 0) + (y["b"] or 0)))},
                          {"titulo": "Detalle", "columnas": COL_BASE + [["Instalación", "instalacion", "f"], ["Días", "dias", "n"], ["Falla", "falla", "t"],
                                                                      ["Técnico", "tecnico", "t"], ["Depósito", "deposito", "t"]], "filas": out, "apaisado": True}],
            "nota": "Días entre la fecha de instalación (o la fecha de compra del histórico) y el reporte."}


def r_ficha(filas, f, todos):
    s = re.sub(r"[^A-Z0-9]", "", (f.get("serie") or "").upper())
    if not s:
        return {"resumen": [], "secciones": [], "nota": "Escribe el número de serie."}
    rs = sorted([r for r in todos if re.sub(r"[^A-Z0-9]", "", (r.get("numero_serie") or "").upper()) == s], key=lambda r: r["creado_en"] or "")
    if not rs:
        return {"resumen": [{"t": "Reportes", "v": 0, "tipo": "n"}], "secciones": [], "nota": f"No hay reportes con la serie {f.get('serie')}."}
    u = rs[-1]
    datos = [{"c": "Número de serie", "v": u.get("numero_serie")}, {"c": "Modelo", "v": modelo_de(u)}, {"c": "Cliente", "v": u["cliente_nombre"]},
             {"c": "Teléfono", "v": u.get("cliente_telefono") or ""}, {"c": "Ciudad", "v": _fila_base(u)["ciudad"]},
             {"c": "Depósito que vendió", "v": deposito_de(u)}, {"c": "Técnico que instaló", "v": tecnico_de(u)},
             {"c": "Fecha de instalación", "v": instalacion_de(u) or "No se sabe"}]
    hist = []
    for r in rs:
        refs = "; ".join(f"{x.get('cantidad') or 1} × {x.get('descripcion')}" for x in r["refacciones"] if x.get("descripcion"))
        hist.append({**_fila_base(r), "veredicto": VEREDICTOS.get(r.get("veredicto"), r.get("veredicto") or ""), "refacciones": refs,
                     "diagnostico": _norm(r["importado"].get("causa") or "")[:120], "cierre": fecha_cierre_de(r) or ""})
    return {"resumen": [{"t": "Reportes", "v": len(rs), "tipo": "n"}, {"t": "Primero", "v": (rs[0]["creado_en"] or "")[:10], "tipo": "f"},
                        {"t": "Último", "v": (u["creado_en"] or "")[:10], "tipo": "f"}],
            "secciones": [{"titulo": "Datos de la unidad", "columnas": [["Dato", "c", "t"], ["Valor", "v", "t"]], "filas": datos},
                          {"titulo": "Historial de reportes", "columnas": [["Folio", "folio", "t"], ["Fecha", "fecha", "f"], ["Servicio", "servicio", "t"], ["Falla", "falla", "t"],
                                                                          ["Veredicto", "veredicto", "t"], ["Refacciones", "refacciones", "t"], ["Estatus", "estatus", "t"],
                                                                          ["Cierre", "cierre", "f"]], "filas": hist, "apaisado": True}],
            "nota": "Muestra todos los reportes de esa serie, sin importar las fechas del filtro."}


def r_refacciones(filas, f, todos):
    g = {}
    for r in filas:
        for x in r["refacciones"]:
            k = _norm(x.get("descripcion")).upper()
            if not k:
                continue
            e = g.setdefault(k, {"r": k, "parte": "", "reportes": 0, "piezas": 0.0, "modelos": Counter(), "meses": Counter()})
            e["reportes"] += 1
            try:
                q = float(x.get("cantidad") or 1)
            except (TypeError, ValueError):
                q = 1
            e["piezas"] += q
            e["parte"] = e["parte"] or _norm(x.get("no_parte") or x.get("numero_parte") or "")
            e["modelos"][modelo_de(r)] += 1
            e["meses"][(r["creado_en"] or "")[:7]] += q
    out = sorted(g.values(), key=lambda e: -e["piezas"])
    meses = sorted({m for e in out for m in e["meses"] if m})
    lista = [{"r": e["r"], "parte": e["parte"], "reportes": e["reportes"], "piezas": e["piezas"],
              "modelos": ", ".join(f"{m} ({n})" for m, n in e["modelos"].most_common(3))} for e in out]
    por_mes = [{"mes": m, "piezas": sum(e["meses"].get(m, 0) for e in out), "reportes": sum(1 for r in filas if (r["creado_en"] or "")[:7] == m and r["refacciones"])} for m in meses]
    return {"resumen": [{"t": "Piezas enviadas", "v": sum(e["piezas"] for e in out), "tipo": "n"}, {"t": "Refacciones distintas", "v": len(out), "tipo": "n"},
                        {"t": "Reportes con refacción", "v": sum(1 for r in filas if r["refacciones"]), "tipo": "n"},
                        {"t": "La más enviada", "v": out[0]["r"] if out else "—", "tipo": "t"}],
            "secciones": [{"titulo": "Refacciones (más piezas primero)", "columnas": [["Refacción", "r", "t"], ["No. de parte", "parte", "t"], ["Reportes", "reportes", "n"],
                                                                                    ["Piezas", "piezas", "n"], ["Modelos", "modelos", "t"]], "filas": lista,
                           "totales": {"r": "Total", "reportes": sum(e["reportes"] for e in out), "piezas": sum(e["piezas"] for e in out)}},
                          {"titulo": "Piezas por mes", "columnas": [["Mes", "mes", "t"], ["Reportes", "reportes", "n"], ["Piezas", "piezas", "n"]], "filas": por_mes}]}


def _grupo_costos(filas, fn, nombre, por_clave=False):
    g = defaultdict(lambda: [0, 0.0])
    for r in filas:
        for k in fn(r):
            g[k][0] += 1; g[k][1] += costo_de(r)
    tot = sum(costo_de(r) for r in filas)
    return {"titulo": f"Por {nombre}", "columnas": [[nombre.capitalize(), "k", "t"], ["Reportes", "n", "n"], ["Costo", "c", "d"], ["Promedio", "p", "d"], ["% del costo", "pc", "p"]],
            "filas": [{"k": k, "n": n, "c": round(c, 2), "p": round(c / n, 2) if n else 0, "pc": _pct(c, tot)}
                      for k, (n, c) in sorted(g.items(), key=(lambda x: x[0]) if por_clave else (lambda x: -x[1][1]))],
            "totales": {"k": "Total", "n": len(filas), "c": round(tot, 2)}}


def r_costos(filas, f, todos):
    con = [r for r in filas if costo_de(r)]
    tot = sum(costo_de(r) for r in filas)
    conceptos = defaultdict(float)
    for r in filas:
        for c in r["interno"].get("costos") or []:
            try:
                conceptos[_norm(c.get("concepto")) or "Sin concepto"] += float(c.get("monto") or 0)
            except (TypeError, ValueError):
                pass
    return {"resumen": [{"t": "Costo total", "v": round(tot, 2), "tipo": "d"}, {"t": "Reportes con costo", "v": len(con), "tipo": "n"},
                        {"t": "Promedio por reporte con costo", "v": round(tot / len(con), 2) if con else 0, "tipo": "d"},
                        {"t": "Garantías", "v": sum(1 for r in filas if r["tipo_servicio"] == "garantia"), "tipo": "n"}],
            "secciones": [_grupo_costos(filas, lambda r: [(r["creado_en"] or "")[:7]], "mes", por_clave=True),
                          _grupo_costos(filas, lambda r: causas_de(r) or ["Sin clasificar"], "causa"),
                          _grupo_costos(filas, lambda r: [modelo_de(r)], "modelo"),
                          _grupo_costos(filas, lambda r: [deposito_de(r)], "depósito"),
                          {"titulo": "Por concepto", "columnas": [["Concepto", "k", "t"], ["Costo", "c", "d"]],
                           "filas": [{"k": k, "c": round(v, 2)} for k, v in sorted(conceptos.items(), key=lambda x: -x[1])]}],
            "nota": "Costos para la empresa capturados en el apartado interno (y TOTAL / COSTO DE ENVÍO del histórico). Un reporte con varias causas suma su costo en cada causa."}


def r_envios(filas, f, todos):
    g = defaultdict(lambda: {"n": 0, "dias": [], "costo": 0.0, "guias": 0})
    det = []
    for r in filas:
        i = r["interno"]
        p = _norm(i.get("paqueteria_nombre") or r.get("paqueteria") or r["importado"].get("paqueteria"))
        if not p:
            continue
        e = g[p.upper()]
        e["n"] += 1
        d = _dias(r["creado_en"], fecha_envio_de(r))
        e["dias"].append(d)
        ce = 0.0
        for c in i.get("costos") or []:
            if re.search(r"env[ií]o|paquet|flete|gu[ií]a", str(c.get("concepto") or ""), re.I):
                try:
                    ce += float(c.get("monto") or 0)
                except (TypeError, ValueError):
                    pass
        if not ce and r["importado"].get("costo_envio"):
            try:
                ce = float(r["importado"]["costo_envio"])
            except (TypeError, ValueError):
                pass
        e["costo"] += ce
        if i.get("guia"):
            e["guias"] += 1
        det.append({**_fila_base(r), "paq": p.upper(), "guia": i.get("guia") or "", "envio": fecha_envio_de(r) or "", "dias": d, "costo": round(ce, 2)})
    out = [{"p": k, "n": v["n"], "guias": v["guias"], "dias": _prom(v["dias"]), "costo": round(v["costo"], 2), "prom": round(v["costo"] / v["n"], 2) if v["n"] else 0}
           for k, v in sorted(g.items(), key=lambda x: -x[1]["n"])]
    return {"resumen": [{"t": "Envíos", "v": sum(x["n"] for x in out), "tipo": "n"}, {"t": "Costo de envío", "v": round(sum(x["costo"] for x in out), 2), "tipo": "d"},
                        {"t": "Días promedio al envío", "v": _prom([d["dias"] for d in det]), "tipo": "n"}],
            "secciones": [{"titulo": "Por paquetería", "columnas": [["Paquetería", "p", "t"], ["Envíos", "n", "n"], ["Con guía", "guias", "n"], ["Días al envío (prom.)", "dias", "n"],
                                                                  ["Costo de envío", "costo", "d"], ["Promedio", "prom", "d"]], "filas": out,
                           "totales": {"p": "Total", "n": sum(x["n"] for x in out), "costo": round(sum(x["costo"] for x in out), 2)}},
                          {"titulo": "Detalle", "columnas": [["Folio", "folio", "t"], ["Fecha", "fecha", "f"], ["Cliente", "cliente", "t"], ["Paquetería", "paq", "t"],
                                                             ["Guía", "guia", "t"], ["Enviado", "envio", "f"], ["Días", "dias", "n"], ["Costo envío", "costo", "d"]], "filas": det}],
            "nota": "Costo de envío = conceptos del apartado interno que dicen envío, paquetería, flete o guía (o COSTO DE ENVÍO del histórico)."}


def r_depositos(filas, f, todos):
    g = defaultdict(list)
    for r in filas:
        g[deposito_de(r)].append(r)
    out = []
    for k, rs in sorted(g.items(), key=lambda x: -len(x[1])):
        gar = [r for r in rs if r["tipo_servicio"] == "garantia"]
        con_v = [r for r in gar if r.get("veredicto") in ("aplica", "no_aplica")]
        out.append({"d": k, "n": len(rs), "gar": len(gar), "aplica": _pct(sum(1 for r in con_v if r["veredicto"] == "aplica"), len(con_v)) if con_v else None,
                    "modelo": (_contar(rs, lambda r: [modelo_de(r)]) or [("—", 0)])[0][0], "falla": (_contar(rs, fallas_de) or [("—", 0)])[0][0],
                    "clientes": len({_llave(r["cliente_nombre"]) for r in rs})})
    return {"resumen": [{"t": "Depósitos", "v": len(out), "tipo": "n"}, {"t": "Reportes", "v": len(filas), "tipo": "n"},
                        {"t": "El de más reportes", "v": out[0]["d"] if out else "—", "tipo": "t"}],
            "secciones": [{"titulo": "Por depósito dental (quien vendió)", "columnas": [["Depósito", "d", "t"], ["Reportes", "n", "n"], ["Clientes", "clientes", "n"],
                                                                                      ["Garantías", "gar", "n"], ["% aplica garantía", "aplica", "p"],
                                                                                      ["Modelo más reportado", "modelo", "t"], ["Falla más común", "falla", "t"]],
                           "filas": out, "apaisado": True, "totales": {"d": "Total", "n": len(filas)}}],
            "nota": "% aplica garantía: de las garantías con veredicto, cuántas fueron \"Aplica garantía\"."}


def r_tecnicos(filas, f, todos):
    g = defaultdict(list)
    for r in filas:
        g[tecnico_de(r)].append(r)
    out = []
    for k, rs in sorted(g.items(), key=lambda x: -len(x[1])):
        temp = [r for r in rs if (lambda d: d is not None and d <= 30)(_dias(instalacion_de(r), r["creado_en"]))]
        out.append({"t": k, "n": len(rs), "temp": len(temp), "modelo": (_contar(rs, lambda r: [modelo_de(r)]) or [("—", 0)])[0][0],
                    "falla": (_contar(rs, fallas_de) or [("—", 0)])[0][0]})
    return {"resumen": [{"t": "Técnicos", "v": len(out), "tipo": "n"}, {"t": "Reportes", "v": len(filas), "tipo": "n"}],
            "secciones": [{"titulo": "Por técnico que instaló", "columnas": [["Técnico", "t", "t"], ["Reportes", "n", "n"], ["Fallas en 30 días", "temp", "n"],
                                                                            ["Modelo más reportado", "modelo", "t"], ["Falla más común", "falla", "t"]], "filas": out}]}


def r_geografia(filas, f, todos):
    g = defaultdict(list)
    for r in filas:
        g[_norm(r.get("cliente_estado")) or "Sin estado"].append(r)
    est = [{"e": k, "n": len(rs), "c": len({_llave(r["cliente_nombre"]) for r in rs}), "p": _pct(len(rs), len(filas))}
           for k, rs in sorted(g.items(), key=lambda x: -len(x[1]))]
    ciu = Counter((_norm(r.get("cliente_estado")) or "Sin estado", _norm(r.get("cliente_ciudad")) or "Sin ciudad") for r in filas)
    return {"resumen": [{"t": "Estados", "v": sum(1 for x in est if x["e"] != "Sin estado"), "tipo": "n"}, {"t": "Reportes", "v": len(filas), "tipo": "n"},
                        {"t": "Estado con más reportes", "v": est[0]["e"] if est else "—", "tipo": "t"}],
            "secciones": [{"titulo": "Por estado", "columnas": [["Estado", "e", "t"], ["Reportes", "n", "n"], ["Clientes", "c", "n"], ["%", "p", "p"]], "filas": est,
                           "totales": {"e": "Total", "n": len(filas)}},
                          {"titulo": "Por ciudad", "columnas": [["Estado", "e", "t"], ["Ciudad", "c", "t"], ["Reportes", "n", "n"]],
                           "filas": [{"e": e, "c": c, "n": n} for (e, c), n in ciu.most_common()]}]}


def r_encuesta(filas, f, todos):
    enc = [r for r in filas if r.get("encuesta_en") and r["encuesta"]]

    def prom(k):
        v = []
        for r in enc:
            try:
                v.append(float(r["encuesta"].get(k)))
            except (TypeError, ValueError):
                pass
        return round(sum(v) / len(v), 2) if v else None
    rec = []
    for r in enc:
        try:
            rec.append(float(r["encuesta"].get("recomendaria")))
        except (TypeError, ValueError):
            pass
    nps = round((sum(1 for x in rec if x >= 9) - sum(1 for x in rec if x <= 6)) / len(rec) * 100) if rec else None
    det = [{**_fila_base(r), "prod": r["encuesta"].get("satisfaccion_producto"), "aten": r["encuesta"].get("atencion"), "rap": r["encuesta"].get("rapidez"),
            "rec": r["encuesta"].get("recomendaria"), "com": _norm(r["encuesta"].get("comentarios"))} for r in enc]
    con_res = sum(1 for r in filas if r.get("resolucion_enviada_en") and not r["importado"])
    return {"resumen": [{"t": "Encuestas", "v": len(enc), "tipo": "n"}, {"t": "% contestadas", "v": _pct(len(enc), con_res), "tipo": "p"},
                        {"t": "Producto (1–5)", "v": prom("satisfaccion_producto"), "tipo": "n"}, {"t": "Atención (1–5)", "v": prom("atencion"), "tipo": "n"},
                        {"t": "Rapidez (1–5)", "v": prom("rapidez"), "tipo": "n"}, {"t": "Recomendaría (0–10)", "v": prom("recomendaria"), "tipo": "n"},
                        {"t": "NPS", "v": nps, "tipo": "n"}],
            "secciones": [{"titulo": "Respuestas", "columnas": [["Folio", "folio", "t"], ["Fecha", "fecha", "f"], ["Cliente", "cliente", "t"], ["Modelo", "modelo", "t"],
                                                              ["Producto", "prod", "n"], ["Atención", "aten", "n"], ["Rapidez", "rap", "n"], ["Recomendaría", "rec", "n"],
                                                              ["Comentarios", "com", "t"]], "filas": det, "apaisado": True}],
            "nota": "NPS = % que recomendaría con 9–10 menos % con 0–6. % contestadas: de los reportes a los que se les mandó la resolución."}


CATALOGO = [
    ("Operación", [
        ("abiertos", "Reportes abiertos", "Todo lo que sigue abierto, con días y semáforo, por estatus.", r_abiertos, False),
        ("pendientes", "Pendientes", "Falta firma del cliente, Dirección, envío, instalación, conformidad y encuesta.", r_pendientes, False),
        ("periodo", "Reportes del periodo", "Listado completo: folio, cliente, modelo, serie, falla, veredicto y estatus.", r_periodo, False),
        ("tiempos", "Tiempos de atención", "Días a la firma, diagnóstico, resolución, envío y cierre, por mes y persona.", r_tiempos, False),
    ]),
    ("Calidad del producto", [
        ("fallas_modelo", "Fallas por modelo", "Qué falla en cada modelo (modelo contra falla).", r_fallas_modelo, False),
        ("causas", "Causas", "\"El problema fue por\": cuántos reportes por causa y por modelo.", r_causas, False),
        ("reincidentes", "Unidades reincidentes", "Números de serie con 2 o más reportes.", r_reincidentes, False),
        ("tempranas", "Fallas tempranas", "Reportes en los primeros 30 y 90 días después de la instalación.", r_tempranas, False),
        ("ficha", "Ficha de una unidad", "Escribe el número de serie y sale todo su historial.", r_ficha, False),
    ]),
    ("Refacciones y costos", [
        ("refacciones", "Refacciones enviadas", "Piezas por refacción y por mes, y en qué modelos.", r_refacciones, False),
        ("costos", "Costo de garantías", "Costo para la empresa por mes, causa, modelo, depósito y concepto.", r_costos, True),
        ("envios", "Envíos por paquetería", "Envíos, guías, días al envío y costo de envío por paquetería.", r_envios, True),
    ]),
    ("Clientes", [
        ("depositos", "Por depósito dental", "Reportes, garantías y % que aplica garantía por depósito que vendió.", r_depositos, False),
        ("tecnicos", "Por técnico que instaló", "Reportes y fallas en los primeros 30 días por técnico.", r_tecnicos, False),
        ("geografia", "Por estado y ciudad", "Reportes y clientes por estado y ciudad.", r_geografia, False),
        ("encuesta", "Encuesta de satisfacción", "Promedios, NPS y comentarios de los clientes.", r_encuesta, False),
    ]),
]
REPORTES = {rid: {"id": rid, "categoria": cat, "titulo": t, "descripcion": d, "fn": fn, "costos": c}
            for cat, lista in CATALOGO for rid, t, d, fn, c in lista}


def puede_costos(usuario):
    return usuario.get("rol") in ("admin", "master")


def catalogo(usuario):
    pc = puede_costos(usuario)
    return [{"categoria": cat, "reportes": [{"id": rid, "titulo": t, "descripcion": d, "costos": c} for rid, t, d, fn, c in lista if pc or not c]}
            for cat, lista in CATALOGO]


def generar(empresa_id, rid, filtros, usuario):
    rep = REPORTES[rid]
    todos = cargar(empresa_id)
    filas = filtrar(todos, filtros)
    res = rep["fn"](filas, filtros, todos)
    partes = []
    if filtros.get("tipo"):
        partes.append("Servicio: " + db.TIPOS_SERVICIO_SOPORTE.get(filtros["tipo"], filtros["tipo"]))
    for k, e in (("modelo", "Modelo"), ("deposito", "Depósito"), ("estado_mx", "Estado"), ("serie", "Serie")):
        if filtros.get(k):
            partes.append(f"{e}: {filtros[k]}")
    sin_fechas = rid in ("abiertos", "pendientes", "ficha")
    return {"id": rid, "titulo": rep["titulo"], "categoria": rep["categoria"], "descripcion": rep["descripcion"],
            "periodo": f"Al {_fecha_txt(date.today().isoformat())}" if sin_fechas else _txt_periodo(filtros), "filtros_txt": " · ".join(partes), "reportes_en_filtro": len(filas),
            "generado_en": datetime.now().strftime("%Y-%m-%d %H:%M"), "generado_por": usuario.get("nombre_completo") or usuario.get("nombre") or usuario.get("username"), **res}


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _fecha_txt(v):
    d = _d(v)
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}" if d else ""


def _txt_periodo(f):
    if f.get("desde") and f.get("hasta"):
        return f"Del {_fecha_txt(f['desde'])} al {_fecha_txt(f['hasta'])}"
    if f.get("desde"):
        return f"Desde el {_fecha_txt(f['desde'])}"
    if f.get("hasta"):
        return f"Hasta el {_fecha_txt(f['hasta'])}"
    return "Todo el historial"


def opciones(empresa_id):
    todos = cargar(empresa_id)
    return {"modelos": [k for k, _ in _contar(todos, lambda r: [r.get("modelo") or r.get("tipo_unidad")])],
            "depositos": [k for k, _ in _contar(todos, lambda r: [deposito_de(r)]) if k != "Sin dato"],
            "estados": [k for k, _ in _contar(todos, lambda r: [r.get("cliente_estado")])],
            "tipos": sorted({r["tipo_servicio"] for r in todos}),
            "tipos_nombres": {t: db.TIPOS_SERVICIO_SOPORTE.get(t, t.title()) for t in {r["tipo_servicio"] for r in todos}}}


# ------------------------------------------------------------------ uso (los que más usa cada quien)

def asegurar_tabla():
    conn = db.get_connection(); cur = conn.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS soporte_reportes_uso (
                       empresa_id INTEGER NOT NULL, usuario_id INTEGER NOT NULL, reporte TEXT NOT NULL,
                       veces INTEGER NOT NULL DEFAULT 0, ultimo TIMESTAMP NOT NULL DEFAULT NOW(),
                       PRIMARY KEY (empresa_id, usuario_id, reporte))""")
    conn.commit(); cur.close(); conn.close()


_TABLA = False


def _tabla():
    global _TABLA
    if not _TABLA:
        asegurar_tabla(); _TABLA = True


def registrar_uso(empresa_id, usuario_id, rid):
    _tabla()
    conn = db.get_connection(); cur = conn.cursor()
    cur.execute("""INSERT INTO soporte_reportes_uso (empresa_id, usuario_id, reporte, veces, ultimo) VALUES (%s,%s,%s,1,NOW())
                   ON CONFLICT (empresa_id, usuario_id, reporte) DO UPDATE SET veces = soporte_reportes_uso.veces + 1, ultimo = NOW()""",
                (empresa_id, usuario_id, rid))
    conn.commit(); cur.close(); conn.close()


def mas_usados(empresa_id, usuario_id, n=6):
    _tabla()
    conn = db.get_connection(); cur = conn.cursor()
    cur.execute("""SELECT reporte, veces, ultimo FROM soporte_reportes_uso WHERE empresa_id = %s AND usuario_id = %s
                   ORDER BY veces DESC, ultimo DESC LIMIT %s""", (empresa_id, usuario_id, n))
    out = [{"id": x["reporte"], "veces": x["veces"]} for x in cur.fetchall()]
    cur.close(); conn.close()
    return [x for x in out if x["id"] in REPORTES]


# ------------------------------------------------------------------ PDF (formato tipo Microsip) y Excel

def _fmt(v, tipo):
    if v is None or v == "":
        return ""
    if tipo == "d":
        try:
            return f"${float(v):,.2f}"
        except (TypeError, ValueError):
            return str(v)
    if tipo == "n":
        try:
            x = float(v)
            return f"{x:,.0f}" if x == int(x) else f"{x:,.1f}"
        except (TypeError, ValueError):
            return str(v)
    if tipo == "p":
        try:
            return f"{float(v):.1f}%"
        except (TypeError, ValueError):
            return str(v)
    if tipo == "f":
        d = _d(v)
        return d.strftime("%d/%m/%Y") if d else str(v)
    if tipo == "s":
        return {"verde": "●", "amarillo": "●", "rojo": "●"}.get(v, "")
    return str(v)


def pdf(r, empresa):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    import soporte_pdf
    F, FB = "Helvetica", "Helvetica-Bold"
    try:
        from minuta_ia import _fuentes
        F, FB, _ = _fuentes()
    except Exception:
        pass
    acento = soporte_pdf._acento(empresa)
    apaisado = any(s.get("apaisado") or len(s["columnas"]) > 7 for s in r["secciones"])
    tam = landscape(letter) if apaisado else letter
    ancho = tam[0] - 2.4 * cm
    base = ParagraphStyle("b", fontName=F, fontSize=8, leading=10)
    st = {"celda": base, "num": ParagraphStyle("n", parent=base, alignment=2), "enc": ParagraphStyle("e", parent=base, fontName=FB, textColor=colors.white),
          "encn": ParagraphStyle("en", parent=base, fontName=FB, textColor=colors.white, alignment=2),
          "tit": ParagraphStyle("t", parent=base, fontName=FB, fontSize=14, leading=17), "sub": ParagraphStyle("s", parent=base, fontSize=9, leading=12),
          "sec": ParagraphStyle("se", parent=base, fontName=FB, fontSize=10, leading=13, textColor=acento, spaceBefore=8, spaceAfter=4),
          "nota": ParagraphStyle("no", parent=base, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#5B5D62"))}
    e = lambda t: escape(str(t if t is not None else ""))
    hist = []
    logo = soporte_pdf._logo_de(empresa)
    izq = []
    if logo:
        try:
            from reportlab.lib.utils import ImageReader
            ir = ImageReader(io.BytesIO(logo)); w, h = ir.getSize(); esc = min(4.2 * cm / w, 1.5 * cm / h)
            izq = [Image(io.BytesIO(logo), w * esc, h * esc)]
        except Exception:
            izq = []
    if not izq:
        izq = [Paragraph(e((empresa or {}).get("nombre", "")), st["tit"])]
    der = [Paragraph(e(r["titulo"]), st["tit"]), Paragraph(e(r["periodo"]) + (f" · {e(r['filtros_txt'])}" if r["filtros_txt"] else ""), st["sub"])]
    enc = Table([[izq, der]], colWidths=[5 * cm, ancho - 5 * cm])
    enc.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, 0), 1.5, acento), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    hist += [enc, Spacer(1, 8)]
    if r.get("resumen"):
        cel = [[Paragraph(f"<font size=7 color='#5B5D62'>{e(x['t'])}</font><br/><b>{e(_fmt(x['v'], x['tipo']) if x['v'] is not None else '—')}</b>", base)
                for x in r["resumen"]]]
        n = len(r["resumen"])
        t = Table(cel, colWidths=[ancho / n] * n)
        t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .5, colors.HexColor("#D9D4CF")), ("INNERGRID", (0, 0), (-1, -1), .5, colors.HexColor("#D9D4CF")),
                               ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F4F6FA")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        hist += [t, Spacer(1, 6)]
    sem = {"verde": "#1F8A5B", "amarillo": "#E0B000", "rojo": "#D8192F"}
    for s in r["secciones"]:
        semaforos = []
        cols = s["columnas"]
        pesos = [0.5 if c[2] == "s" else (2.6 if c[1] in ("cliente", "falla", "fallas", "folios", "com", "refacciones", "modelos", "r", "c", "d", "t", "k", "falla_txt")
                                          and c[2] == "t" else 1.6 if c[2] == "t" else 1.0) for c in cols]
        tot = sum(pesos); anchos = [ancho * p / tot for p in pesos]
        datos = [[Paragraph(e(c[0]), st["encn"] if c[2] in ("n", "d", "p") else st["enc"]) for c in cols]]
        for fila in s["filas"]:
            renglon = []
            for c in cols:
                v = fila.get(c[1])
                if c[2] == "s":
                    renglon.append("")
                else:
                    renglon.append(Paragraph(e(_fmt(v, c[2])), st["num"] if c[2] in ("n", "d", "p") else st["celda"]))
            datos.append(renglon)
        if s.get("totales"):
            datos.append([Paragraph(f"<b>{e(_fmt(s['totales'].get(c[1]), c[2]) if c[1] in s['totales'] else '')}</b>",
                                    st["num"] if c[2] in ("n", "d", "p") else st["celda"]) for c in cols])
        if len(datos) == 1:
            datos.append([Paragraph("Sin datos.", st["nota"])] + [""] * (len(cols) - 1))
        for ci, c in enumerate(cols):
            if c[2] == "s":
                for ri, fila in enumerate(s["filas"], 1):
                    if fila.get(c[1]) in sem:
                        semaforos.append(("BACKGROUND", (ci, ri), (ci, ri), colors.HexColor(sem[fila[c[1]]])))
        t = Table(datos, colWidths=anchos, repeatRows=1)
        estilo = [("BACKGROUND", (0, 0), (-1, 0), acento), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 1), (-1, -1), .3, colors.HexColor("#E3E0DC")),
                  ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        for i in range(2, len(datos), 2):
            estilo.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F7F8FA")))
        if s.get("totales"):
            estilo += [("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor("#1B1B1D")), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#EEF0F4"))]
        t.setStyle(TableStyle(estilo + semaforos))
        hist += [KeepTogether([Paragraph(e(s["titulo"]), st["sec"])]), t]
    if r.get("nota"):
        hist += [Spacer(1, 8), Paragraph(e(r["nota"]), st["nota"])]
    pie = f"{(empresa or {}).get('nombre', '')} · Soporte técnico · Impreso el {r['generado_en'][:10]} a las {r['generado_en'][11:16]} por {r.get('generado_por') or ''}"

    def marco(c, doc):
        c.saveState(); c.setFont(F, 7); c.setFillColor(colors.HexColor("#5B5D62"))
        c.drawString(1.2 * cm, 0.8 * cm, pie); c.drawRightString(tam[0] - 1.2 * cm, 0.8 * cm, f"Página {doc.page}")
        c.restoreState()
    b = io.BytesIO()
    doc = SimpleDocTemplate(b, pagesize=tam, leftMargin=1.2 * cm, rightMargin=1.2 * cm, topMargin=1.1 * cm, bottomMargin=1.4 * cm, title=r["titulo"])
    doc.build(hist, onFirstPage=marco, onLaterPages=marco)
    return b.getvalue()


def excel(r, empresa):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook(); wb.remove(wb.active)
    neg = Font(name="Arial", bold=True, color="FFFFFF"); fill = PatternFill("solid", fgColor="0E4C92"); base = Font(name="Arial", size=10)
    fmt = {"d": '$#,##0.00', "n": '#,##0.##', "p": '0.0"%"', "f": "dd/mm/yyyy"}
    usados = set()
    if r.get("resumen"):
        ws = wb.create_sheet("Resumen")
        ws.append([r["titulo"]]); ws["A1"].font = Font(name="Arial", bold=True, size=13)
        ws.append([f"{(empresa or {}).get('nombre', '')} · {r['periodo']}" + (f" · {r['filtros_txt']}" if r["filtros_txt"] else "")])
        ws.append([])
        for x in r["resumen"]:
            ws.append([x["t"], x["v"]])
            if x["tipo"] in fmt:
                ws.cell(ws.max_row, 2).number_format = fmt[x["tipo"]]
        if r.get("nota"):
            ws.append([]); ws.append([r["nota"]])
        ws.column_dimensions["A"].width = 40; ws.column_dimensions["B"].width = 22
    for s in r["secciones"]:
        nombre = re.sub(r"[\[\]\*\?/\\:]", "", s["titulo"])[:28] or "Hoja"
        k = nombre; i = 2
        while k in usados:
            k = f"{nombre[:25]} {i}"; i += 1
        usados.add(k)
        ws = wb.create_sheet(k)
        ws.append([s["titulo"]]); ws["A1"].font = Font(name="Arial", bold=True, size=12)
        ws.append([r["periodo"]]); ws.append([])
        cols = [c for c in s["columnas"] if c[2] != "s"]
        ws.append([c[0] for c in cols])
        for c in ws[4]:
            c.font = neg; c.fill = fill; c.alignment = Alignment(horizontal="center", wrap_text=True)
        for f in s["filas"]:
            vals = []
            for c in cols:
                v = f.get(c[1])
                if c[2] == "f" and v:
                    v = _d(v) or v
                vals.append(v)
            ws.append(vals)
            for j, c in enumerate(cols, 1):
                ws.cell(ws.max_row, j).font = base
                if c[2] in fmt:
                    ws.cell(ws.max_row, j).number_format = fmt[c[2]]
        if s.get("totales"):
            ws.append([s["totales"].get(c[1]) for c in cols])
            for j, c in enumerate(cols, 1):
                ws.cell(ws.max_row, j).font = Font(name="Arial", bold=True)
                if c[2] in fmt:
                    ws.cell(ws.max_row, j).number_format = fmt[c[2]]
        for j, c in enumerate(cols, 1):
            ws.column_dimensions[get_column_letter(j)].width = 34 if c[2] == "t" and c[1] in ("cliente", "falla", "folios", "com", "refacciones", "r", "c", "fallas") else 16
        ws.freeze_panes = "A5"
    if not wb.sheetnames:
        wb.create_sheet("Reporte")
    b = io.BytesIO(); wb.save(b)
    return b.getvalue()
