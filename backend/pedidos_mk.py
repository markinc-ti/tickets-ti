"""Módulo «Pedidos» (Mark·Inc, dic 2026).

Pedido de David (22 dic 2026): un apartado propio con la consulta "Pedidos: % pagado, OC, factura y entrega" del
Dashboard, para dejarla visible al departamento o usuario que él elija, con la interfaz del módulo de Pedidos de
distribuidor pero en el rojo de Mark·Inc.

- Página: /pedidos  (frontend/pedidos_mk.html). Botón «📦 Pedidos» en el menú principal si tienes acceso.
- Datos: la misma consulta direccion.CONSULTAS["pedidos_pagos"] (Microsip, solo lectura) con las posposiciones.
- Accesos (tabla pm_accesos, se crea sola): por departamento o por usuario, con permiso
    ver       — ve los pedidos, pagos, OC, facturas y exporta Excel.
    posponer  — además puede posponer la fecha de entrega (con motivo; se guarda en tickets-ti, no en Microsip).
  Los administradores de la empresa siempre entran y son los únicos que dan accesos.
"""
import os
import threading
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import auth
import db
import direccion
import microsip
import pedidos_posponer

router = APIRouter()
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
PERMISOS = ("ver", "posponer")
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
            CREATE TABLE IF NOT EXISTS pm_accesos (
                empresa_id INTEGER NOT NULL,
                tipo TEXT NOT NULL,              -- 'depto' | 'usuario'
                valor TEXT NOT NULL,             -- nombre del departamento o id del usuario
                permiso TEXT NOT NULL DEFAULT 'ver',
                creado_por TEXT,
                creado_en TIMESTAMP DEFAULT NOW(),
                PRIMARY KEY (empresa_id, tipo, valor)
            );""")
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


def _config(eid):
    c = db.obtener_config_microsip(eid)
    return c if c and c.get("microsip_host") else None


def permiso_de(usuario):
    """'admin' | 'posponer' | 'ver' | None."""
    eid = usuario.get("empresa_id")
    if not eid or usuario.get("rol") in ("superadmin", "master"):
        return None
    try:
        if not _config(eid):
            return None
    except Exception:
        return None
    if usuario.get("rol") == "admin":
        return "admin"
    u = _q("SELECT departamento FROM users WHERE id = %s AND empresa_id = %s AND activo", (usuario["id"], eid), uno=True)
    if not u:
        return None
    filas = _q("SELECT tipo, valor, permiso FROM pm_accesos WHERE empresa_id = %s", (eid,), todos=True) or []
    depto = _norm(u.get("departamento"))
    mejor = None
    for f in filas:
        if (f["tipo"] == "usuario" and f["valor"] == str(usuario["id"])) or (f["tipo"] == "depto" and depto and _norm(f["valor"]) == depto):
            if f["permiso"] == "posponer" or mejor is None:
                mejor = f["permiso"]
    return mejor


def acceso(usuario):
    try:
        return permiso_de(usuario)
    except Exception:
        return None


def _con_permiso(*necesarios):
    def dep(usuario: dict = Depends(auth.get_current_user)) -> dict:
        p = permiso_de(usuario)
        if not p:
            raise HTTPException(status_code=403, detail="No tienes acceso al módulo de Pedidos.")
        if necesarios and p not in necesarios and p != "admin":
            raise HTTPException(status_code=403, detail="Tu permiso en Pedidos no alcanza para esto.")
        return {**usuario, "permiso_pm": p}
    return dep


cualquiera = _con_permiso()
posponer = _con_permiso("posponer")
admin = _con_permiso("admin")


@router.get("/api/pm/meta")
def api_meta(u: dict = Depends(cualquiera)):
    emp = _q("SELECT nombre FROM empresas WHERE id = %s", (u["empresa_id"],), uno=True) or {}
    return {"permiso": u["permiso_pm"], "usuario": u.get("nombre") or u.get("nombre_completo") or u.get("username"),
            "empresa": emp.get("nombre", "")}


@router.get("/api/pm/sucursales")
def api_sucursales(u: dict = Depends(cualquiera)):
    try:
        return {"sucursales": microsip.listar_sucursales_venta(_config(u["empresa_id"]))}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error consultando Microsip: {e}")


@router.get("/api/pm/pedidos")
def api_pedidos(request: Request, u: dict = Depends(cualquiera)):
    params = {k: v for k, v in request.query_params.items() if k in ("sucursal_venta", "estado", "periodo")}
    try:
        params["_pospuestas"] = pedidos_posponer.por_pedido(u["empresa_id"])
    except Exception:
        params["_pospuestas"] = {}
    try:
        return direccion.ejecutar("pedidos_pagos", _config(u["empresa_id"]), params)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error consultando Microsip: {e}")


class PosponerIn(BaseModel):
    docto_ve_id: int
    folio: str = ""
    fecha_anterior: Optional[str] = None
    fecha_nueva: str
    motivo: str = Field(max_length=500)


@router.post("/api/pm/posponer-entrega")
def api_posponer(datos: PosponerIn, u: dict = Depends(posponer)):
    try:
        return pedidos_posponer.guardar(u["empresa_id"], u, datos.docto_ve_id, datos.folio, datos.fecha_anterior,
                                        datos.fecha_nueva, datos.motivo)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ---------------------------------------------------------------- accesos (solo administradores)

@router.get("/api/pm/accesos")
def api_accesos(u: dict = Depends(admin)):
    eid = u["empresa_id"]
    filas = _q("SELECT tipo, valor, permiso, creado_por, creado_en FROM pm_accesos WHERE empresa_id = %s ORDER BY tipo, valor",
               (eid,), todos=True) or []
    usuarios = _q("""SELECT id, nombre_completo, username, rol, departamento FROM users
                     WHERE empresa_id = %s AND activo AND COALESCE(TRIM(username), '') <> ''
                       AND COALESCE(maquila, FALSE) = FALSE ORDER BY nombre_completo""", (eid,), todos=True) or []
    deptos = {(_norm(d["nombre"])): d["nombre"] for d in (_q(
        "SELECT nombre FROM departamentos WHERE empresa_id = %s AND activo ORDER BY nombre", (eid,), todos=True) or [])}
    for x in usuarios:
        if x.get("departamento") and _norm(x["departamento"]) not in deptos:
            deptos[_norm(x["departamento"])] = x["departamento"].strip()
    por_id = {str(x["id"]): x for x in usuarios}
    cuantos = {}
    for x in usuarios:
        k = _norm(x.get("departamento"))
        if k:
            cuantos[k] = cuantos.get(k, 0) + 1
    salida = []
    for f in filas:
        if f["tipo"] == "usuario":
            x = por_id.get(f["valor"]) or {}
            nombre = x.get("nombre_completo") or x.get("username") or f"Usuario {f['valor']} (ya no activo)"
            detalle = x.get("departamento") or ""
        else:
            nombre, detalle = f["valor"], f"{cuantos.get(_norm(f['valor']), 0)} usuario(s) con cuenta"
        salida.append({**f, "creado_en": f["creado_en"].isoformat() if f.get("creado_en") else None, "nombre": nombre, "detalle": detalle})
    return {"accesos": salida, "departamentos": sorted(deptos.values()),
            "usuarios": [{"id": x["id"], "nombre": x["nombre_completo"] or x["username"], "departamento": x.get("departamento") or "",
                          "es_admin": x["rol"] == "admin"} for x in usuarios]}


class AccesoIn(BaseModel):
    tipo: str
    valor: str = Field(max_length=200)
    permiso: Optional[str] = "ver"


@router.put("/api/pm/accesos")
def api_poner_acceso(datos: AccesoIn, u: dict = Depends(admin)):
    if datos.tipo not in ("depto", "usuario"):
        raise HTTPException(status_code=400, detail="Tipo no válido.")
    valor = datos.valor.strip()
    if not valor:
        raise HTTPException(status_code=400, detail="Elige el departamento o el usuario.")
    if datos.tipo == "usuario":
        if not valor.isdigit() or not _q("SELECT 1 FROM users WHERE id = %s AND empresa_id = %s", (int(valor), u["empresa_id"]), uno=True):
            raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    if datos.permiso and datos.permiso not in PERMISOS:
        raise HTTPException(status_code=400, detail="Permiso no válido.")
    if datos.permiso:
        _q("""INSERT INTO pm_accesos (empresa_id, tipo, valor, permiso, creado_por) VALUES (%s,%s,%s,%s,%s)
              ON CONFLICT (empresa_id, tipo, valor) DO UPDATE SET permiso = EXCLUDED.permiso""",
           (u["empresa_id"], datos.tipo, valor, datos.permiso, u.get("nombre") or u.get("username") or ""), commit=True)
    else:
        _q("DELETE FROM pm_accesos WHERE empresa_id = %s AND tipo = %s AND valor = %s", (u["empresa_id"], datos.tipo, valor), commit=True)
    return {"ok": True}


@router.get("/pedidos")
def pagina():
    return FileResponse(os.path.join(FRONTEND_DIR, "pedidos_mk.html"))
