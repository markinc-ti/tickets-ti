"""Inventarios → 📋 Inventarios físicos (arreglar SIN LOTE / SIN SERIE / negativos contando el producto).

- Usa las mismas sucursales que Paquete a piezas (pp_puntos: nombre + almacén + sucursal de Microsip para la serie).
- Accesos propios (if_accesos) por departamento o usuario, con sus sucursales y pausa; el módulo se puede apagar.
- La base real se activa aparte (if_config.real_activo); antes solo «Probar sin guardar» o base de pruebas.
- Cada conteo guardado queda en if_conteos. Ver microsip_inv_fisico.py.
"""
import json
import re
import os
import threading
import time
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import auth
import db
import microsip
import microsip_inv_fisico as mif
import microsip_transito as mt
import push_notifications
import paquete_piezas as pp

router = APIRouter()
FRONTEND_DIR = pp.FRONTEND_DIR
_LISTO = False
_CANDADO = threading.Lock()
_CACHE = {}   # (empresa, almacén, base) → (hora, lista)


_RESOLVIENDO = set()          # traspasos que se están resolviendo ahorita (evita hacer la merma dos veces)
_CANDADO_TR = threading.Lock()


def _mx(dt):
    """TIMESTAMP de Postgres (UTC, sin zona) → texto en hora de México."""
    if not dt:
        return None
    import datetime as _dt
    from zoneinfo import ZoneInfo
    return dt.replace(tzinfo=_dt.timezone.utc).astimezone(ZoneInfo("America/Mexico_City")).strftime("%Y-%m-%d %H:%M")


def _hora(ts):
    """Hora de México de un time.time() (el servidor está en UTC)."""
    import datetime as _dt
    from zoneinfo import ZoneInfo
    return _dt.datetime.fromtimestamp(ts, ZoneInfo("America/Mexico_City")).strftime("%H:%M")


def _asegurar():
    global _LISTO
    if _LISTO:
        return
    with _CANDADO:
        if _LISTO:
            return
        pp._asegurar()
        conn = db.get_connection()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS if_accesos (
                empresa_id INTEGER NOT NULL,
                tipo TEXT NOT NULL,              -- 'depto' | 'usuario'
                valor TEXT NOT NULL,
                puntos TEXT,                     -- JSON [id,...] de pp_puntos; vacío = la principal
                activo BOOLEAN NOT NULL DEFAULT TRUE,
                creado_por TEXT,
                creado_en TIMESTAMP DEFAULT NOW(),
                PRIMARY KEY (empresa_id, tipo, valor)
            );
            CREATE TABLE IF NOT EXISTS if_config (
                empresa_id INTEGER PRIMARY KEY,
                modulo_activo BOOLEAN NOT NULL DEFAULT TRUE,
                real_activo BOOLEAN NOT NULL DEFAULT FALSE,
                actualizado_por TEXT,
                actualizado_en TIMESTAMP DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS if_conteos (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                usuario_id INTEGER,
                usuario TEXT,
                creado_en TIMESTAMP DEFAULT NOW(),
                base TEXT,
                punto_id INTEGER, punto TEXT, almacen_id INTEGER,
                articulo_id INTEGER, articulo TEXT, clave TEXT,
                sin_existencia BOOLEAN,
                existencia_antes NUMERIC, existencia_despues NUMERIC,
                folio_entrada TEXT, folio_salida TEXT,
                costo_entrada NUMERIC, costo_salida NUMERIC,
                detalle TEXT                     -- JSON: movimientos por lote
            );
            ALTER TABLE if_conteos ADD COLUMN IF NOT EXISTS nota TEXT;
            CREATE TABLE IF NOT EXISTS if_revisados (     -- traspasos ya revisados sin nada en tránsito (se ocultan)
                empresa_id INTEGER NOT NULL,
                traspaso_id BIGINT NOT NULL,
                creado_en TIMESTAMP DEFAULT NOW(),
                PRIMARY KEY (empresa_id, traspaso_id)
            );
            CREATE TABLE IF NOT EXISTS if_avisos (
                empresa_id INTEGER NOT NULL,
                folio TEXT NOT NULL,
                ultimo TIMESTAMP DEFAULT NOW(),
                veces INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (empresa_id, folio)
            );
            CREATE TABLE IF NOT EXISTS if_mermas (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                usuario_id INTEGER,
                usuario TEXT,
                creado_en TIMESTAMP DEFAULT NOW(),
                base TEXT,
                punto_id INTEGER, punto TEXT,
                traspaso TEXT, folio_merma TEXT,
                unidades NUMERIC, costo_total NUMERIC, observaciones INTEGER,
                detalle TEXT                     -- JSON: lo que salió de tránsito
            );""")
        conn.commit()
        cur.close(); conn.close()
        _LISTO = True


def _q(sql, vals=(), **kw):
    _asegurar()
    return pp._q(sql, vals, **kw)


def _cfg(eid):
    c = _q("SELECT modulo_activo, real_activo FROM if_config WHERE empresa_id = %s", (eid,), uno=True) or {}
    return {"modulo_activo": c.get("modulo_activo") is not False, "real_activo": bool(c.get("real_activo"))}


def _permiso(usuario):
    eid = usuario.get("empresa_id")
    if not eid or usuario.get("rol") in ("superadmin", "master"):
        return None, []
    puntos = [p for p in pp._puntos(eid) if p["activo"]]
    if usuario.get("rol") == "admin":
        return "admin", [p["id"] for p in puntos]
    if not _cfg(eid)["modulo_activo"]:
        return None, []
    u = _q("SELECT departamento FROM users WHERE id = %s AND empresa_id = %s AND activo", (usuario["id"], eid), uno=True)
    if not u:
        return None, []
    filas = _q("SELECT tipo, valor, puntos, activo FROM if_accesos WHERE empresa_id = %s", (eid,), todos=True) or []
    depto = pp._norm(u.get("departamento"))
    mias = [f for f in filas if f.get("activo") is not False and (
        (f["tipo"] == "usuario" and f["valor"] == str(usuario["id"])) or (f["tipo"] == "depto" and depto and pp._norm(f["valor"]) == depto))]
    activos = {p["id"] for p in puntos}
    principal = puntos[0]["id"] if puntos else None
    ids = []
    for f in mias:
        for pid in (pp._lista_puntos(f.get("puntos")) or ([principal] if principal else [])):
            if pid in activos and pid not in ids:
                ids.append(pid)
    return ("usar", ids) if ids else (None, [])


def acceso(usuario):
    try:
        return _permiso(usuario)[0]
    except Exception:
        return None


def _dep(admin_solo=False):
    def dep(request: Request, usuario: dict = Depends(auth.get_current_user)) -> dict:
        p, ids = _permiso(usuario)
        if not p:
            raise HTTPException(status_code=403, detail="No tienes acceso a Inventarios físicos (o está desactivado).")
        if admin_solo and p != "admin":
            raise HTTPException(status_code=403, detail="Solo el administrador.")
        puntos = {x["id"]: x for x in pp._puntos(usuario["empresa_id"])}
        pedido = request.headers.get("x-pp-punto") or request.query_params.get("punto")
        try:
            pedido = int(pedido) if pedido else None
        except ValueError:
            pedido = None
        if pedido and pedido not in ids and not admin_solo:
            raise HTTPException(status_code=403, detail="No tienes acceso a esa sucursal en Inventarios físicos.")
        pid = pedido if pedido in ids else (ids[0] if ids else None)
        return {**usuario, "permiso_if": p, "puntos_if": [puntos[i] for i in ids if i in puntos], "punto": pp.con_almacen(puntos.get(pid), request)}
    return dep


usar = _dep()
admin = _dep(True)


def _punto(u):
    pt = u.get("punto")
    if not pt or not pt.get("almacen_id"):
        raise HTTPException(status_code=400, detail="No hay sucursal con almacén: el administrador la da de alta en ⚙ Configuración.")
    return pt


@router.get("/api/inventarios/fisico/meta")
def api_meta(u: dict = Depends(usar)):
    cfg = pp._microsip(u)
    m = _cfg(u["empresa_id"])
    pruebas = bool(cfg.get("_pruebas"))
    pt = u.get("punto") or {}
    return {"permiso": u["permiso_if"], "almacen_id": pt.get("almacen_id"), "almacen": pt.get("almacen_nombre") or "",
            "punto_id": pt.get("id"), "punto": pt.get("nombre") or "", "modulo_activo": m["modulo_activo"],
            "puntos": [{"id": x["id"], "nombre": x["nombre"], "almacen": x.get("almacen_nombre") or ""} for x in u.get("puntos_if") or []],
            "almacenes": pp.almacenes_de(pt),
            "base": "pruebas" if pruebas else "real", "ruta_pruebas": cfg.get("microsip_ruta_db") if pruebas else None,
            "real_activo": m["real_activo"], "puede_guardar": pruebas or m["real_activo"]}


@router.get("/api/inventarios/fisico/pendientes")
def api_pendientes(q: str = "", recargar: bool = False, u: dict = Depends(usar)):
    """Productos con SIN LOTE / SIN SERIE / negativos en el almacén de la sucursal, primero lo que más sale."""
    cfg = pp._microsip(u)
    pt = _punto(u)
    llave = (u["empresa_id"], pt["almacen_id"], bool(cfg.get("_pruebas")))
    hit = _CACHE.get(llave)
    if recargar or not hit or time.time() - hit[0] > 300:
        try:
            lista = mif.problemas(cfg, pt["almacen_id"])
        except Exception as e:
            raise pp._err(e)
        _CACHE[llave] = hit = (time.time(), lista)
    lista = hit[1]
    qq = pp._norm(q)
    if qq:
        exactos = [x for x in lista if any(pp._norm(c) == qq for c in x["claves"])]
        lista = exactos or [x for x in lista if all(w in pp._norm(f"{x['nombre']} {' '.join(x['claves'])}") for w in qq.split())]
    return {"productos": lista[:500], "total": len(hit[1]), "filtrados": len(lista),
            "valor": round(sum(x["valor_problema"] for x in hit[1]), 2),
            "actualizado": _hora(hit[0])}


@router.get("/api/inventarios/fisico/buscar")
def api_buscar(clave: str, u: dict = Depends(usar)):
    """Escanear la clave de un producto (aunque no esté en la lista)."""
    cfg = pp._microsip(u)
    try:
        con = microsip._conectar(cfg)
        try:
            aid = mif.mpp.articulo_por_clave(con.cursor(), clave.strip())
        finally:
            con.close()
    except Exception as e:
        raise pp._err(e)
    if not aid:
        raise HTTPException(status_code=404, detail=f"No encontré la clave {clave} en Microsip.")
    return {"articulo_id": aid}


@router.get("/api/inventarios/fisico/articulo/{articulo_id}")
def api_articulo(articulo_id: int, u: dict = Depends(usar)):
    cfg = pp._microsip(u)
    pt = _punto(u)
    try:
        r = mif.detalle(cfg, pt["almacen_id"], articulo_id)
    except Exception as e:
        raise pp._err(e)
    return {**r, "almacen_id": pt["almacen_id"], "almacen": pt.get("almacen_nombre")}


@router.get("/api/inventarios/fisico/lote")
def api_lote(articulo_id: int, lote: str, u: dict = Depends(usar)):
    cfg = pp._microsip(u)
    pt = _punto(u)
    try:
        return mif.buscar_lote(cfg, articulo_id, lote, pt["almacen_id"])
    except Exception as e:
        raise pp._err(e)


class ConteoIn(BaseModel):
    lote: str = Field(max_length=30)
    cantidad: float = Field(ge=0, le=1000000)
    caducidad: Optional[str] = Field(default=None, max_length=10)


class AplicarIn(BaseModel):
    articulo_id: int
    conteo: List[ConteoIn] = []
    sin_existencia: bool = False
    descripcion: Optional[str] = Field(default="", max_length=200)
    probar: bool = False
    sin_traspasos: bool = False   # confirmó que NO está contando la mercancía de un traspaso que todavía no se recibe


@router.post("/api/inventarios/fisico/aplicar")
def api_aplicar(datos: AplicarIn, u: dict = Depends(usar)):
    cfg = pp._microsip(u)
    m = _cfg(u["empresa_id"])
    pruebas = bool(cfg.get("_pruebas"))
    if not datos.probar and not pruebas and not m["real_activo"]:
        raise HTTPException(status_code=403, detail="La base real todavía no está activada para Inventarios físicos: "
                                                    "solo puedes «Probar sin guardar» (o usar la base de pruebas).")
    pt = _punto(u)
    quien = u.get("username") or "TICKETS-TI"
    try:
        r = mif.aplicar(cfg, almacen_id=pt["almacen_id"], sucursal_id=pt.get("sucursal_id"), articulo_id=datos.articulo_id,
                        conteo=[x.dict() for x in datos.conteo], sin_existencia=datos.sin_existencia, usuario=quien,
                        descripcion=datos.descripcion or f"Inventario físico {pt['nombre']} · {u.get('nombre_completo') or quien}",
                        probar=datos.probar, sin_traspasos=datos.sin_traspasos)
    except Exception as e:
        raise pp._err(e)
    if r.get("guardado"):
        e, s = r.get("entrada") or {}, r.get("salida") or {}
        _q("""INSERT INTO if_conteos (empresa_id, usuario_id, usuario, base, punto_id, punto, almacen_id, articulo_id, articulo, clave,
                                      sin_existencia, existencia_antes, existencia_despues, folio_entrada, folio_salida,
                                      costo_entrada, costo_salida, detalle, nota)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
           (u["empresa_id"], u["id"], u.get("nombre_completo") or quien, "pruebas" if pruebas else "real", pt["id"], pt["nombre"],
            pt["almacen_id"], datos.articulo_id, r["articulo"], r["clave"], datos.sin_existencia, r["existencia_antes"],
            r.get("existencia_despues"), e.get("folio"), s.get("folio"), e.get("costo_total"), s.get("costo_total"),
            json.dumps([{k: m_[k] for k in ("lote", "antes", "despues", "delta")} for m_ in r["movimientos"]], ensure_ascii=False),
            ("Contado sin la mercancía de " + ", ".join(r.get("traspasos_pendientes") or []) + " (pendiente de recibir)")
            if r.get("traspasos_pendientes") else None),
           commit=True)
        _CACHE.pop((u["empresa_id"], pt["almacen_id"], pruebas), None)
    return r


@router.get("/api/inventarios/fisico/transito")
def api_transito(recargar: bool = False, u: dict = Depends(usar)):
    """Traspasos a mi almacén con observaciones sin resolver o mercancía que se quedó en tránsito, y envíos sin recibir."""
    cfg = pp._microsip(u)
    pt = _punto(u)
    llave = ("tr", u["empresa_id"], pt["almacen_id"], bool(cfg.get("_pruebas")))
    hit = _CACHE.get(llave)
    if recargar or not hit or time.time() - hit[0] > 180:
        try:
            datos = mt.pendientes(cfg, pt["almacen_id"])
        except Exception as e:
            raise pp._err(e)
        _CACHE[llave] = hit = (time.time(), datos)
    d = hit[1]
    ocultos = {r["traspaso_id"] for r in (_q("SELECT traspaso_id FROM if_revisados WHERE empresa_id = %s", (u["empresa_id"],), todos=True) or [])}
    d = {**d, "traspasos": [t for t in d["traspasos"] if t["id"] not in ocultos or any(not o["resuelta"] for o in t["observaciones"])]}
    return {**d, "valor_sin_recibir": round(sum(t["valor"] for t in d["sin_recibir"]), 2),
            "actualizado": _hora(hit[0])}


@router.get("/api/inventarios/fisico/recepciones")
def api_recepciones(todas: bool = False, recargar: bool = False, u: dict = Depends(usar)):
    """📦 Recepciones (solo consulta): observaciones sin resolver, enviados sin recibir y lo que queda en tránsito.
    Normal: lo que va a los almacenes de mi sucursal. Administrador con todas=1: toda la empresa."""
    cfg = pp._microsip(u)
    pt = _punto(u)
    todas = bool(todas and u.get("permiso_if") == "admin")
    llave = ("rec", u["empresa_id"], bool(cfg.get("_pruebas")))
    hit = _CACHE.get(llave)
    if recargar or not hit or time.time() - hit[0] > 180:
        try:
            datos = mt.recepciones(cfg)
        except Exception as e:
            raise pp._err(e)
        _CACHE[llave] = hit = (time.time(), datos)
    d = hit[1]
    puntos = pp.puntos_por_almacen(pp._puntos(u["empresa_id"]))
    def suc(aid):
        return (puntos.get(aid) or {}).get("nombre")
    if todas:
        obs, sr = d["observaciones"], d["sin_recibir"]
        tr = d["transito"]
    else:
        mios = {a["almacen_id"] for a in pp.almacenes_de(pt)}
        obs = [t for t in d["observaciones"] if t["destino_id"] in mios]
        sr = [t for t in d["sin_recibir"] if t["destino_id"] in mios]
        tr = []
        for x in d["transito"]:
            dest = [y for y in x["destinos"] if y["almacen_id"] in mios]
            if dest:
                q = sum(y["unidades"] for y in dest)
                tr.append({**x, "destinos": dest, "en_camino": q, "existencia": q, "valor": round(q * x["costo"], 2),
                           "sobrante": 0, "valor_sobrante": 0})
    for t in obs + sr:
        t["sucursal"] = suc(t["destino_id"])
    return {"todas": todas, "almacenes": [a["nombre"] for a in pp.almacenes_de(pt)],
            "observaciones": obs, "sin_recibir": sr, "transito": tr,
            "resumen": {"observaciones": len(obs), "faltante": sum(t["faltante"] for t in obs),
                        "sin_recibir": len(sr), "valor_sin_recibir": round(sum(t["valor"] for t in sr), 2),
                        "transito": len(tr), "valor_transito": round(sum(x["valor"] for x in tr), 2),
                        "valor_sobrante": round(sum(x["valor_sobrante"] for x in tr), 2)},
            "actualizado": _hora(hit[0])}


@router.get("/api/inventarios/fisico/transito/{traspaso_id}/sobrantes")
def api_sobrantes(traspaso_id: int, u: dict = Depends(usar)):
    """Lo que de ese traspaso sigue en tránsito (se pide al abrir el traspaso)."""
    cfg = pp._microsip(u)
    pt = _punto(u)
    try:
        return mt.sobrantes_traspaso(cfg, traspaso_id, pt["almacen_id"])
    except Exception as e:
        raise pp._err(e)


@router.get("/api/inventarios/fisico/auditoria-costos")
def api_auditoria_costos(u: dict = Depends(admin)):
    """Administrador, solo lectura: artículos con costo raro y la entrada (folio, concepto, usuario) que lo causó."""
    cfg = pp._microsip(u)
    try:
        return {"articulos": mt.auditoria_costos(cfg)}
    except Exception as e:
        raise pp._err(e)


@router.get("/api/inventarios/fisico/transito/todos")
def api_transito_todos(u: dict = Depends(admin)):
    """Administrador: todos los traspasos enviados que no se han recibido, de todas las sucursales y almacenes."""
    cfg = pp._microsip(u)
    try:
        lista = mt.sin_recibir_todos(cfg)
    except Exception as e:
        raise pp._err(e)
    puntos = pp.puntos_por_almacen(pp._puntos(u["empresa_id"]))
    for x in lista:
        x["sucursal_modulo"] = (puntos.get(x["destino_id"]) or {}).get("nombre")
    return {"traspasos": lista, "valor": round(sum(x["valor"] for x in lista), 2),
            "viejos": len([x for x in lista if x["dias"] > 7])}


# ---------------------------------------------------------------- aviso automático de traspasos sin recibir

DIAS_AVISO = 3


def _destinatarios(eid, punto_id):
    """Usuarios con acceso a Inventarios físicos en esa sucursal (por usuario o por departamento) que tienen la app."""
    filas = _q("SELECT tipo, valor, puntos, activo FROM if_accesos WHERE empresa_id = %s", (eid,), todos=True) or []
    principal = (pp._puntos(eid) or [{}])[0].get("id")
    ids, deptos = set(), set()
    for f in filas:
        if f.get("activo") is False:
            continue
        if punto_id not in (pp._lista_puntos(f.get("puntos")) or [principal]):
            continue
        if f["tipo"] == "usuario":
            ids.add(str(f["valor"]))
        else:
            deptos.add(pp._norm(f["valor"]))
    usuarios = _q("""SELECT id, departamento, fcm_token FROM users WHERE empresa_id = %s AND activo AND fcm_token IS NOT NULL""", (eid,), todos=True) or []
    return [x for x in usuarios if str(x["id"]) in ids or pp._norm(x.get("departamento")) in deptos]


def _fol(folio):
    """Folio como lo muestra Microsip: sin los ceros de en medio (CDS006932 → CDS6932)."""
    return re.sub(r"^([A-Za-z]+)0+(?=\d)", r"\1", str(folio or ""))


def revisar_sin_recibir():
    """Diario: a quien cuenta en la sucursal destino, push por cada traspaso que lleva 3+ días sin recibir (cada 3 días)."""
    try:
        _asegurar()
        empresas = [r["empresa_id"] for r in (_q("SELECT DISTINCT empresa_id FROM pp_puntos WHERE activo", todos=True) or [])]
    except Exception as e:
        print(f"[inv-fisico] avisos: {e}")
        return
    for eid in empresas:
        try:
            if not _cfg(eid)["modulo_activo"]:
                continue
            cfg = pp._config(eid)
            if not cfg:
                continue
            puntos = pp.puntos_por_almacen(pp._puntos(eid, cfg))
            for t in mt.sin_recibir_todos(cfg):
                pt = puntos.get(t["destino_id"])
                if not pt or t["dias"] < DIAS_AVISO:
                    continue
                ya = _q("SELECT ultimo FROM if_avisos WHERE empresa_id = %s AND folio = %s AND ultimo > NOW() - INTERVAL '3 days'",
                        (eid, t["folio"]), uno=True)
                if ya:
                    continue
                fol = _fol(t["folio"])
                titulo = f"🚚 Traspaso sin recibir: {fol}"
                texto = (f"El traspaso {fol} de {t['origen']} a {pt['nombre']} ({pt['almacen_nombre']}) lleva {t['dias']} días sin recibirse "
                         f"({t['articulos']} artículos, {t['unidades']:g} unidades). Recíbelo en Microsip (Recepción de mercancía); "
                         "si algo no llegó, al recibir queda la observación.")
                enviados = 0
                for d in _destinatarios(eid, pt["id"]):
                    try:
                        if push_notifications.enviar(d.get("fcm_token"), titulo, texto, {"tipo": "traspaso_sin_recibir", "folio": t["folio"]}) is True:
                            enviados += 1
                    except Exception:
                        pass
                _q("""INSERT INTO if_avisos (empresa_id, folio, ultimo) VALUES (%s, %s, NOW())
                      ON CONFLICT (empresa_id, folio) DO UPDATE SET ultimo = NOW(), veces = if_avisos.veces + 1""", (eid, t["folio"]), commit=True)
                print(f"[inv-fisico] aviso {t['folio']} ({t['dias']} días) → {enviados} push")
        except Exception as e:
            print(f"[inv-fisico] avisos empresa {eid}: {e}")


@router.on_event("startup")
def _programar_avisos():
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        import datetime as _dt
    except Exception:
        return
    sched = BackgroundScheduler(timezone=str(db.ZONA_MX))
    sched.add_job(revisar_sin_recibir, "cron", hour=9, minute=20, id="if_sin_recibir")
    sched.add_job(revisar_sin_recibir, "date", run_date=db.ahora() + _dt.timedelta(minutes=6), id="if_sin_recibir_arranque")
    sched.start()


@router.get("/api/inventarios/fisico/transito/limpieza")
def api_limpieza(u: dict = Depends(admin)):
    """Administrador: lo que hay en tránsito que no viene en ningún traspaso enviado sin recibir."""
    cfg = pp._microsip(u)
    try:
        return mt.limpieza_preview(cfg)
    except Exception as e:
        raise pp._err(e)


class LimpiezaIn(BaseModel):
    articulos: List[int]
    probar: bool = False
    forzar: bool = False


@router.post("/api/inventarios/fisico/transito/limpieza")
def api_limpieza_aplicar(datos: LimpiezaIn, u: dict = Depends(admin)):
    cfg = pp._microsip(u)
    pruebas = bool(cfg.get("_pruebas"))
    if not datos.probar and not pruebas and not _cfg(u["empresa_id"])["real_activo"]:
        raise HTTPException(status_code=403, detail="La base real todavía no está activada para Inventarios físicos.")
    llave_tr = (u["empresa_id"], "limpieza")
    with _CANDADO_TR:
        if llave_tr in _RESOLVIENDO:
            raise HTTPException(status_code=409, detail="La limpieza ya se está haciendo. Espera a que termine.")
        _RESOLVIENDO.add(llave_tr)
    try:
        r = mt.limpieza_aplicar(cfg, articulos=datos.articulos, usuario=u.get("username") or "TICKETS-TI", probar=datos.probar, forzar=datos.forzar)
    except Exception as e:
        raise pp._err(e)
    finally:
        with _CANDADO_TR:
            _RESOLVIENDO.discard(llave_tr)
    if r.get("guardado"):
        mm = r.get("merma") or {}
        _q("""INSERT INTO if_mermas (empresa_id, usuario_id, usuario, base, punto_id, punto, traspaso, folio_merma, unidades, costo_total,
                                     observaciones, detalle) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
           (u["empresa_id"], u["id"], u.get("nombre_completo") or u.get("username"), "pruebas" if pruebas else "real", None, "Tránsito",
            "LIMPIEZA", mm.get("folio"), mm.get("unidades") or 0, mm.get("costo_total") or 0, 0,
            json.dumps({"articulos": datos.articulos}, ensure_ascii=False)), commit=True)
    return r


class ResolverIn(BaseModel):
    traspaso_id: int
    probar: bool = False


@router.post("/api/inventarios/fisico/transito/resolver")
def api_resolver(datos: ResolverIn, u: dict = Depends(usar)):
    cfg = pp._microsip(u)
    m = _cfg(u["empresa_id"])
    pruebas = bool(cfg.get("_pruebas"))
    if not datos.probar and not pruebas and not m["real_activo"]:
        raise HTTPException(status_code=403, detail="La base real todavía no está activada para Inventarios físicos: solo puedes «Probar».")
    pt = _punto(u)
    llave_tr = (u["empresa_id"], datos.traspaso_id)
    with _CANDADO_TR:
        if llave_tr in _RESOLVIENDO:
            raise HTTPException(status_code=409, detail="Ese traspaso ya se está resolviendo (¿le diste dos veces?). Espera a que termine.")
        _RESOLVIENDO.add(llave_tr)
    try:
        r = mt.resolver(cfg, traspaso_id=datos.traspaso_id, almacen_id=pt["almacen_id"], usuario=u.get("username") or "TICKETS-TI",
                        probar=datos.probar)
    except Exception as e:
        raise pp._err(e)
    finally:
        with _CANDADO_TR:
            _RESOLVIENDO.discard(llave_tr)
    if r.get("sin_cambios") and not datos.probar:
        # ya no queda nada en tránsito y las observaciones ya estaban resueltas: se deja de mostrar
        _q("INSERT INTO if_revisados (empresa_id, traspaso_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (u["empresa_id"], datos.traspaso_id), commit=True)
    if r.get("guardado"):
        mm = r.get("merma") or {}
        _q("""INSERT INTO if_mermas (empresa_id, usuario_id, usuario, base, punto_id, punto, traspaso, folio_merma, unidades, costo_total,
                                     observaciones, detalle) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
           (u["empresa_id"], u["id"], u.get("nombre_completo") or u.get("username"), "pruebas" if pruebas else "real", pt["id"], pt["nombre"],
            r["folio_traspaso"], mm.get("folio"), mm.get("unidades") or 0, mm.get("costo_total") or 0, r.get("observaciones") or 0,
            json.dumps([{"articulo_id": s_["articulo_id"], "unidades": s_["unidades"], "lotes": [l["lote"] for l in s_["lotes"]]} for s_ in r["sobrantes"]],
                       ensure_ascii=False)), commit=True)
        _CACHE.pop(("tr", u["empresa_id"], pt["almacen_id"], pruebas), None)
    return r


@router.get("/api/inventarios/fisico/historial")
def api_historial(u: dict = Depends(usar)):
    ids = [p["id"] for p in u.get("puntos_if") or []]
    sql = """SELECT id, usuario, creado_en, base, punto, articulo, clave, sin_existencia, existencia_antes, existencia_despues,
                    folio_entrada, folio_salida, costo_entrada, costo_salida, detalle, nota FROM if_conteos WHERE empresa_id = %s"""
    if u["permiso_if"] == "admin":
        filas = _q(sql + " ORDER BY id DESC LIMIT 300", (u["empresa_id"],), todos=True) or []
    else:
        filas = _q(sql + " AND punto_id = ANY(%s) ORDER BY id DESC LIMIT 300", (u["empresa_id"], ids or [0]), todos=True) or []
    for f in filas:
        f["creado_en"] = _mx(f.get("creado_en"))
        for k in ("existencia_antes", "existencia_despues", "costo_entrada", "costo_salida"):
            f[k] = float(f[k]) if f.get(k) is not None else None
        try:
            f["detalle"] = json.loads(f.get("detalle") or "[]")
        except ValueError:
            f["detalle"] = []
    sqlm = """SELECT id, usuario, creado_en, base, punto, traspaso, folio_merma, unidades, costo_total, observaciones FROM if_mermas WHERE empresa_id = %s"""
    if u["permiso_if"] == "admin":
        mermas = _q(sqlm + " ORDER BY id DESC LIMIT 200", (u["empresa_id"],), todos=True) or []
    else:
        mermas = _q(sqlm + " AND punto_id = ANY(%s) ORDER BY id DESC LIMIT 200", (u["empresa_id"], ids or [0]), todos=True) or []
    for f in mermas:
        f["creado_en"] = _mx(f.get("creado_en"))
        f["unidades"], f["costo_total"] = float(f["unidades"] or 0), float(f["costo_total"] or 0)
    return {"conteos": filas, "mermas": mermas}


# ---------------------------------------------------------------- administración

@router.get("/api/inventarios/fisico/admin")
def api_admin(u: dict = Depends(admin)):
    eid = u["empresa_id"]
    cfg = pp._config(eid)
    filas = _q("SELECT tipo, valor, puntos, activo FROM if_accesos WHERE empresa_id = %s ORDER BY tipo, valor", (eid,), todos=True) or []
    usuarios = _q("""SELECT id, nombre_completo, username, departamento FROM users WHERE empresa_id = %s AND activo
                     AND COALESCE(TRIM(username), '') <> '' AND COALESCE(maquila, FALSE) = FALSE ORDER BY nombre_completo""", (eid,), todos=True) or []
    deptos = sorted({(x.get("departamento") or "").strip() for x in usuarios if (x.get("departamento") or "").strip()} |
                    {d["nombre"] for d in (_q("SELECT nombre FROM departamentos WHERE empresa_id = %s AND activo", (eid,), todos=True) or [])})
    por_id = {str(x["id"]): x for x in usuarios}
    puntos = pp._puntos(eid, cfg)
    for f in filas:
        f["puntos"] = pp._lista_puntos(f.get("puntos")) or ([puntos[0]["id"]] if puntos else [])
        f["activo"] = f.get("activo") is not False
        f["nombre"] = (por_id.get(f["valor"]) or {}).get("nombre_completo") or f["valor"] if f["tipo"] == "usuario" else f["valor"]
    try:
        almacenes = mif.mpp.listar_almacenes(cfg) if cfg else []
    except Exception:
        almacenes = []
    try:
        sucursales = mif.mpp.listar_sucursales(cfg) if cfg else []
    except Exception:
        sucursales = []
    return {"accesos": filas, "departamentos": deptos, "puntos": puntos, "almacenes": almacenes, "sucursales": sucursales,
            "config": _cfg(eid),
            "usuarios": [{"id": x["id"], "nombre": x["nombre_completo"] or x["username"], "departamento": x.get("departamento") or ""} for x in usuarios]}


class AccesoIn(BaseModel):
    tipo: str
    valor: str = Field(max_length=200)
    quitar: bool = False
    puntos: Optional[List[int]] = None
    activo: Optional[bool] = None


@router.put("/api/inventarios/fisico/accesos")
def api_acceso(datos: AccesoIn, u: dict = Depends(admin)):
    if datos.tipo not in ("depto", "usuario"):
        raise HTTPException(status_code=400, detail="Tipo inválido.")
    valor = datos.valor.strip()
    if datos.quitar:
        _q("DELETE FROM if_accesos WHERE empresa_id = %s AND tipo = %s AND valor = %s", (u["empresa_id"], datos.tipo, valor), commit=True)
    else:
        validos = {p["id"] for p in pp._puntos(u["empresa_id"])}
        pts = json.dumps([p for p in datos.puntos if p in validos]) if datos.puntos is not None else None
        _q("""INSERT INTO if_accesos (empresa_id, tipo, valor, creado_por, puntos, activo) VALUES (%s,%s,%s,%s,%s,COALESCE(%s, TRUE))
              ON CONFLICT (empresa_id, tipo, valor) DO UPDATE SET puntos = COALESCE(EXCLUDED.puntos, if_accesos.puntos),
              activo = COALESCE(%s, if_accesos.activo)""",
           (u["empresa_id"], datos.tipo, valor, u.get("username"), pts, datos.activo, datos.activo), commit=True)
    return {"ok": True}


class ConfigIn(BaseModel):
    real_activo: Optional[bool] = None
    modulo_activo: Optional[bool] = None


@router.put("/api/inventarios/fisico/config")
def api_config(datos: ConfigIn, u: dict = Depends(admin)):
    act = _cfg(u["empresa_id"])
    real = act["real_activo"] if datos.real_activo is None else datos.real_activo
    mod = act["modulo_activo"] if datos.modulo_activo is None else datos.modulo_activo
    _q("""INSERT INTO if_config (empresa_id, modulo_activo, real_activo, actualizado_por, actualizado_en) VALUES (%s,%s,%s,%s,NOW())
          ON CONFLICT (empresa_id) DO UPDATE SET modulo_activo = EXCLUDED.modulo_activo, real_activo = EXCLUDED.real_activo,
          actualizado_por = EXCLUDED.actualizado_por, actualizado_en = NOW()""", (u["empresa_id"], mod, real, u.get("username")), commit=True)
    return {"ok": True}


@router.get("/inventarios/fisico")
def pagina():
    return FileResponse(os.path.join(FRONTEND_DIR, "inventario_fisico.html"))
