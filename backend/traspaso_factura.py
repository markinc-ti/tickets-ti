"""📄 Traspaso → factura (módulo aparte, web /traspaso-factura). Solo Mark·Inc.

Folio(s) de traspaso → factura en Microsip SIN timbrar con los mismos artículos, cantidades y todas sus series/lotes,
o completar las series que le faltan a una factura ya empezada (reemplaza los renglones «SIN SERIE»).
La escritura en Microsip está en microsip_traspaso_factura.py.

- Acceso: los administradores de la empresa siempre; los demás, por usuario o por departamento (⚙ Configuración y accesos),
  y cada acceso se puede pausar. El módulo completo se puede apagar: apagado, solo el admin lo ve.
- Solo empresas Mark·Inc (no Peymar).
- Base: en la real solo se guarda cuando el admin activa «Guardar en la base real»; mientras no, en la real solo se puede
  «Probar sin guardar». El admin también puede trabajar en la base de PRUEBAS (Administrar → Microsip → 🧪).
- Cada factura creada o completada queda en tf_facturas (quién, cuándo, base, folios).
"""
import json
import os
import threading
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import auth
import db
import microsip_escritura as esc
import microsip_traspaso_factura as mtf

router = APIRouter()
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
_LISTO = False
_CANDADO = threading.Lock()


def _asegurar():
    global _LISTO
    if _LISTO:
        return
    with _CANDADO:
        if _LISTO:
            return
        conn = db.get_connection()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS tf_accesos (
                empresa_id INTEGER NOT NULL,
                tipo TEXT NOT NULL,              -- 'depto' | 'usuario'
                valor TEXT NOT NULL,
                activo BOOLEAN NOT NULL DEFAULT TRUE,
                creado_por TEXT,
                creado_en TIMESTAMP DEFAULT NOW(),
                PRIMARY KEY (empresa_id, tipo, valor)
            );
            CREATE TABLE IF NOT EXISTS tf_config (
                empresa_id INTEGER PRIMARY KEY,
                modulo_activo BOOLEAN NOT NULL DEFAULT TRUE,
                real_activo BOOLEAN NOT NULL DEFAULT FALSE,
                actualizado_por TEXT,
                actualizado_en TIMESTAMP DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS tf_facturas (
                id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, creado_en TIMESTAMP DEFAULT NOW(), usuario TEXT, base TEXT,
                traspaso TEXT, folio TEXT, cliente TEXT, series INTEGER, importe NUMERIC, total NUMERIC, salida TEXT, detalle TEXT
            );
            ALTER TABLE tf_facturas ADD COLUMN IF NOT EXISTS usuario_id INTEGER;
            ALTER TABLE tf_facturas ADD COLUMN IF NOT EXISTS tipo TEXT;          -- 'nueva' | 'completar'""")
        conn.commit()
        cur.close(); conn.close()
        _LISTO = True


def _q(sql, vals=(), uno=False, todos=False, commit=False):
    _asegurar()
    conn = db.get_connection()
    cur = conn.cursor()
    try:
        cur.execute(sql, vals)
        r = None
        if uno:
            r = cur.fetchone()
            r = dict(r) if r else None
        elif todos:
            r = [dict(x) for x in cur.fetchall()]
        if commit:
            conn.commit()
        return r
    finally:
        cur.close(); conn.close()


def _norm(t):
    return " ".join(str(t or "").upper().split())


def es_markinc(eid):
    try:
        return db.app_movil_de(db.obtener_empresa(eid)) == "markinc"
    except Exception:
        return False


def _cfg_modulo(eid):
    c = _q("SELECT modulo_activo, real_activo FROM tf_config WHERE empresa_id = %s", (eid,), uno=True) or {}
    return {"modulo_activo": c.get("modulo_activo") is not False, "real_activo": bool(c.get("real_activo"))}


def _permiso(usuario):
    """'admin' | 'usar' | None."""
    eid = usuario.get("empresa_id")
    if not eid or usuario.get("rol") in ("superadmin", "master") or not es_markinc(eid):
        return None
    if usuario.get("rol") == "admin":
        return "admin"
    if not _cfg_modulo(eid)["modulo_activo"]:
        return None
    u = _q("SELECT departamento FROM users WHERE id = %s AND empresa_id = %s AND activo", (usuario["id"], eid), uno=True)
    if not u:
        return None
    depto = _norm(u.get("departamento"))
    for f in _q("SELECT tipo, valor, activo FROM tf_accesos WHERE empresa_id = %s", (eid,), todos=True) or []:
        if f.get("activo") is False:
            continue
        if (f["tipo"] == "usuario" and f["valor"] == str(usuario["id"])) or (f["tipo"] == "depto" and depto and _norm(f["valor"]) == depto):
            return "usar"
    return None


def acceso(usuario):
    """Para /api/meta (mostrar el botón en el menú)."""
    try:
        return _permiso(usuario)
    except Exception:
        return None


def _dep(admin_solo=False):
    def dep(usuario: dict = Depends(auth.get_current_user)) -> dict:
        p = _permiso(usuario)
        if not p:
            raise HTTPException(status_code=403, detail="No tienes acceso a Traspaso → factura (o está desactivado).")
        if admin_solo and p != "admin":
            raise HTTPException(status_code=403, detail="Solo el administrador.")
        return {**usuario, "permiso_tf": p}
    return dep


usar = _dep()
admin = _dep(True)


def _cfg_microsip(u, base):
    """Config de Microsip para la base pedida. Solo el admin puede usar la base de pruebas."""
    eid = u["empresa_id"]
    cfg = db.obtener_config_microsip_escritura(eid) or {}
    if not cfg.get("microsip_host"):
        raise HTTPException(status_code=400, detail="Microsip no está configurado todavía (Administrar → Microsip).")
    cfg = {k: v for k, v in cfg.items() if k != "_escritura_bloqueada"}
    if base != "pruebas":
        return cfg
    if u["permiso_tf"] != "admin":
        raise HTTPException(status_code=403, detail="La base de pruebas solo la usa el administrador.")
    p = db.config_microsip_pruebas(eid, cfg)
    if not p:
        raise HTTPException(status_code=400, detail="No hay base de pruebas configurada (Administrar → Microsip → 🧪 Base de pruebas).")
    return p


def _puede_guardar(u, base, probar):
    if probar or base == "pruebas":
        return
    if not _cfg_modulo(u["empresa_id"])["real_activo"]:
        raise HTTPException(status_code=403, detail="Todavía no está activado «Guardar en la base real»: solo puedes Probar sin guardar. "
                                                    "El administrador lo activa en ⚙ Configuración y accesos.")


def _err(e):
    if isinstance(e, esc.ErrorMicrosip):
        return HTTPException(status_code=400, detail=str(e))
    if isinstance(e, HTTPException):
        return e
    return HTTPException(status_code=400, detail=f"No se pudo completar: {str(e)[-300:]}")


def _quien(u):
    return u.get("nombre_completo") or u.get("nombre") or u.get("username") or "?"


def _bitacora(u, tipo, base, r):
    try:
        _q("""INSERT INTO tf_facturas (empresa_id, usuario_id, usuario, tipo, base, traspaso, folio, cliente, series, importe, total, salida, detalle)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
           (u["empresa_id"], u.get("id"), _quien(u), tipo, base, r.get("traspaso"), r.get("folio"), r.get("cliente"),
            r.get("series_lotes") if tipo == "nueva" else r.get("agregadas"), r.get("importe_neto") or 0, r.get("total") or 0,
            (r.get("salida_inventario") or {}).get("folio"),
            json.dumps(r.get("partidas") or r.get("renglones") or [], ensure_ascii=False, default=str)), commit=True)
    except Exception:
        r.setdefault("avisos", []).append("Se guardó en Microsip, pero no se pudo anotar en el historial de tickets-ti.")


# ------------------------------------------------------------------ uso

@router.get("/api/traspaso-factura/meta")
def api_meta(u: dict = Depends(usar)):
    c = _cfg_modulo(u["empresa_id"])
    ruta = None
    if u["permiso_tf"] == "admin":
        pr = db.obtener_microsip_pruebas(u["empresa_id"]) or {}
        ruta = (pr.get("ruta_db") or "").strip() or None
    return {"permiso": u["permiso_tf"], "usuario": _quien(u), **c, "ruta_pruebas": ruta}


@router.get("/api/traspaso-factura/traspaso")
def api_traspaso(folio: str, base: str = "real", cliente_id: Optional[int] = None, u: dict = Depends(usar)):
    try:
        return mtf.leer_traspaso(_cfg_microsip(u, base), folio, cliente_id)
    except Exception as e:
        raise _err(e)


@router.get("/api/traspaso-factura/clientes")
def api_clientes(q: str, base: str = "real", u: dict = Depends(usar)):
    try:
        return {"clientes": mtf.buscar_clientes(_cfg_microsip(u, base), q)}
    except Exception as e:
        raise _err(e)


class CrearIn(BaseModel):
    folio: str = Field(min_length=2, max_length=300)
    cliente_id: int
    precios: dict
    base: str = "real"
    probar: bool = True
    descripcion: Optional[str] = Field(default=None, max_length=200)
    forzar: bool = False


@router.post("/api/traspaso-factura/crear")
def api_crear(datos: CrearIn, u: dict = Depends(usar)):
    base = "pruebas" if datos.base == "pruebas" else "real"
    _puede_guardar(u, base, datos.probar)
    try:
        r = mtf.crear_factura(_cfg_microsip(u, base), folio_traspaso=datos.folio, cliente_id=datos.cliente_id, precios=datos.precios,
                              probar=datos.probar, usuario="TICKETS-TI", descripcion=datos.descripcion, forzar=datos.forzar)
    except Exception as e:
        raise _err(e)
    r["base_nombre"] = base
    if not datos.probar:
        _bitacora(u, "nueva", base, r)
    return r


@router.get("/api/traspaso-factura/completar")
def api_completar_ver(factura: str, traspasos: str, base: str = "real", u: dict = Depends(usar)):
    try:
        return mtf.leer_completar(_cfg_microsip(u, base), factura, traspasos)
    except Exception as e:
        raise _err(e)


class CompletarIn(BaseModel):
    factura: str = Field(min_length=2, max_length=30)
    traspasos: str = Field(min_length=2, max_length=300)
    base: str = "real"
    probar: bool = True
    precios: dict = {}


@router.post("/api/traspaso-factura/completar")
def api_completar(datos: CompletarIn, u: dict = Depends(usar)):
    base = "pruebas" if datos.base == "pruebas" else "real"
    _puede_guardar(u, base, datos.probar)
    try:
        r = mtf.completar_factura(_cfg_microsip(u, base), folio_factura=datos.factura, folios_traspaso=datos.traspasos,
                                  probar=datos.probar, usuario="TICKETS-TI", precios=datos.precios)
    except Exception as e:
        raise _err(e)
    r["base_nombre"] = base
    if not datos.probar:
        _bitacora(u, "completar", base, r)
    return r


@router.get("/api/traspaso-factura/historial")
def api_historial(u: dict = Depends(usar)):
    filas = _q("""SELECT creado_en, usuario, tipo, base, traspaso, folio, cliente, series, importe, total, salida FROM tf_facturas
                  WHERE empresa_id = %s ORDER BY id DESC LIMIT 300""", (u["empresa_id"],), todos=True) or []
    for f in filas:
        f["creado_en"] = f["creado_en"].strftime("%Y-%m-%d %H:%M") if f.get("creado_en") else None
        f["importe"], f["total"] = float(f["importe"] or 0), float(f["total"] or 0)
        f["tipo"] = f.get("tipo") or ("completar" if "(series agregadas)" in (f.get("folio") or "") else "nueva")
    return {"historial": filas}


# ------------------------------------------------------------------ admin

@router.get("/api/traspaso-factura/admin")
def api_admin(u: dict = Depends(admin)):
    eid = u["empresa_id"]
    filas = _q("SELECT tipo, valor, activo, creado_por, creado_en FROM tf_accesos WHERE empresa_id = %s ORDER BY tipo, valor", (eid,), todos=True) or []
    usuarios = _q("""SELECT id, nombre_completo, username, departamento FROM users WHERE empresa_id = %s AND activo
                     AND COALESCE(TRIM(username), '') <> '' AND COALESCE(maquila, FALSE) = FALSE ORDER BY nombre_completo""", (eid,), todos=True) or []
    deptos = sorted({(x.get("departamento") or "").strip() for x in usuarios if (x.get("departamento") or "").strip()} |
                    {d["nombre"] for d in (_q("SELECT nombre FROM departamentos WHERE empresa_id = %s AND activo", (eid,), todos=True) or [])})
    por_id = {str(x["id"]): x for x in usuarios}
    for f in filas:
        f["activo"] = f.get("activo") is not False
        f["creado_en"] = f["creado_en"].strftime("%Y-%m-%d") if f.get("creado_en") else None
        f["nombre"] = ((por_id.get(f["valor"]) or {}).get("nombre_completo") or f["valor"]) if f["tipo"] == "usuario" else f["valor"]
    return {"accesos": filas, "departamentos": deptos, "config": _cfg_modulo(eid),
            "usuarios": [{"id": x["id"], "nombre": x["nombre_completo"] or x["username"], "departamento": x.get("departamento") or ""} for x in usuarios]}


class AccesoIn(BaseModel):
    tipo: str
    valor: str = Field(max_length=200)
    quitar: bool = False
    activo: Optional[bool] = None


@router.put("/api/traspaso-factura/accesos")
def api_acceso(datos: AccesoIn, u: dict = Depends(admin)):
    if datos.tipo not in ("depto", "usuario"):
        raise HTTPException(status_code=400, detail="Tipo inválido.")
    valor = datos.valor.strip()
    if not valor:
        raise HTTPException(status_code=400, detail="Elige a quién.")
    if datos.quitar:
        _q("DELETE FROM tf_accesos WHERE empresa_id = %s AND tipo = %s AND valor = %s", (u["empresa_id"], datos.tipo, valor), commit=True)
    else:
        _q("""INSERT INTO tf_accesos (empresa_id, tipo, valor, creado_por, activo) VALUES (%s,%s,%s,%s,COALESCE(%s, TRUE))
              ON CONFLICT (empresa_id, tipo, valor) DO UPDATE SET activo = COALESCE(%s, tf_accesos.activo)""",
           (u["empresa_id"], datos.tipo, valor, u.get("username"), datos.activo, datos.activo), commit=True)
    return {"ok": True}


class ConfigIn(BaseModel):
    modulo_activo: Optional[bool] = None
    real_activo: Optional[bool] = None


@router.put("/api/traspaso-factura/config")
def api_config(datos: ConfigIn, u: dict = Depends(admin)):
    a = _cfg_modulo(u["empresa_id"])
    mod = a["modulo_activo"] if datos.modulo_activo is None else datos.modulo_activo
    real = a["real_activo"] if datos.real_activo is None else datos.real_activo
    _q("""INSERT INTO tf_config (empresa_id, modulo_activo, real_activo, actualizado_por, actualizado_en) VALUES (%s,%s,%s,%s,NOW())
          ON CONFLICT (empresa_id) DO UPDATE SET modulo_activo = EXCLUDED.modulo_activo, real_activo = EXCLUDED.real_activo,
          actualizado_por = EXCLUDED.actualizado_por, actualizado_en = NOW()""", (u["empresa_id"], mod, real, u.get("username")), commit=True)
    return {"ok": True}


@router.get("/traspaso-factura")
def pagina():
    return FileResponse(os.path.join(FRONTEND_DIR, "traspaso_factura.html"))
