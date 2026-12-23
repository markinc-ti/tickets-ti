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
- Cada acceso puede limitarse a una sucursal de Microsip (encargadas de sucursal): solo ve los pedidos de esa sucursal.
  El acceso por usuario manda sobre el de su departamento.
- Avisos (push): a todos los que tienen acceso (por usuario o por su departamento, cualquier nivel) les llega
  "💰 el pedido ya lleva 80% pagado" y "✔ pedido entregado", solo de su sucursal si están limitados.
  Revisión cada 30 minutos de 7 a 21 h (tabla pm_avisos: cada aviso sale una sola vez; la primera revisión
  solo marca lo que ya estaba, para no mandar avisos viejos).
- Link de avance (para Dirección): /avance/{token}, página pública con la silla dental que avanza por las etapas del
  pedido (recibido → anticipo → orden de compra → pedida al proveedor → llegó a CEDIS → facturado → entregado).
  Tabla pm_links; se puede desactivar. Los datos se leen de Microsip al abrir el link (caché de 10 min).
- Link de lista (tipo 'lista'): el mismo /avance/{token} con todos los pedidos del filtro que estaba elegido
  (ej. 🦷 Unidades) — cada uno con su silla, etapa, vendedor y las unidades/muebles que lleva.
- Movimientos (23 dic 2026, solo administradores): Microsip no guarda historial de cambios del pedido, así que
  cada revisión (cada 30 min, y al abrir la pestaña si la última tiene más de 10 min) toma una "foto" de cada pedido
  (tabla pm_snap: estatus, observaciones, datos adicionales como la fecha de entrega, artículos con cantidades,
  surtido y notas, OC, facturas/remisiones y % pagado) y anota en pm_mov lo que cambió contra la foto anterior.
  Quién: el usuario de Microsip de la última modificación del pedido (USUARIO_ULT_MODIF) o el que creó la OC.
  También se anotan los pedidos creados en la semana y las posposiciones hechas en el módulo.
"""
import json
import os
import secrets
import threading
import time
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import auth
import avisos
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
            );
            ALTER TABLE pm_accesos ADD COLUMN IF NOT EXISTS sucursal_id INTEGER;
            ALTER TABLE pm_accesos ADD COLUMN IF NOT EXISTS sucursal_nombre TEXT;
            CREATE TABLE IF NOT EXISTS pm_avisos (
                empresa_id INTEGER NOT NULL,
                docto_ve_id INTEGER NOT NULL,
                tipo TEXT NOT NULL,              -- '80' | 'entregado' | 'inicio'
                folio TEXT,
                enviado_en TIMESTAMP DEFAULT NOW(),
                PRIMARY KEY (empresa_id, docto_ve_id, tipo)
            );
            CREATE TABLE IF NOT EXISTS pm_links (
                token TEXT PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                docto_ve_id INTEGER NOT NULL,
                folio TEXT,
                fecha DATE,
                sucursal_id INTEGER,
                activo BOOLEAN NOT NULL DEFAULT TRUE,
                creado_por TEXT,
                creado_en TIMESTAMP DEFAULT NOW()
            );
            ALTER TABLE pm_links ADD COLUMN IF NOT EXISTS tipo TEXT NOT NULL DEFAULT 'pedido';
            ALTER TABLE pm_links ADD COLUMN IF NOT EXISTS filtros TEXT;
            CREATE TABLE IF NOT EXISTS pm_snap (
                empresa_id INTEGER NOT NULL,
                docto_ve_id INTEGER NOT NULL,
                folio TEXT,
                datos TEXT NOT NULL,
                visto_en TIMESTAMP DEFAULT NOW(),
                PRIMARY KEY (empresa_id, docto_ve_id)
            );
            CREATE TABLE IF NOT EXISTS pm_snap_corridas (
                empresa_id INTEGER PRIMARY KEY,
                corrido_en TIMESTAMP NOT NULL,
                primera_en TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS pm_mov (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                docto_ve_id INTEGER NOT NULL,
                folio TEXT,
                cliente TEXT,
                cuando TIMESTAMP NOT NULL,
                usuario TEXT,
                tipo TEXT,                       -- datos | articulos | surtido | oc | factura | pago | estatus | nuevo | modificado | posposicion
                campo TEXT,
                antes TEXT,
                despues TEXT
            );
            CREATE INDEX IF NOT EXISTS pm_mov_emp_cuando ON pm_mov (empresa_id, cuando);""")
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


def _entrada_de(filas, uid, depto):
    """El acceso que le toca a un usuario: el suyo propio manda; si no, el mejor de su departamento."""
    propia = next((f for f in filas if f["tipo"] == "usuario" and f["valor"] == str(uid)), None)
    if propia:
        return propia
    mejor = None
    for f in filas:
        if f["tipo"] == "depto" and depto and _norm(f["valor"]) == depto:
            if mejor is None or (f["permiso"] == "posponer" and mejor["permiso"] != "posponer"):
                mejor = f
    return mejor


def alcance(usuario):
    """{"permiso": 'admin' | 'posponer' | 'ver', "sucursal_id": int | None, "sucursal": str} o None si no tiene acceso."""
    eid = usuario.get("empresa_id")
    if not eid or usuario.get("rol") in ("superadmin", "master"):
        return None
    try:
        if not _config(eid):
            return None
    except Exception:
        return None
    if usuario.get("rol") == "admin":
        return {"permiso": "admin", "sucursal_id": None, "sucursal": ""}
    u = _q("SELECT departamento FROM users WHERE id = %s AND empresa_id = %s AND activo", (usuario["id"], eid), uno=True)
    if not u:
        return None
    filas = _q("SELECT tipo, valor, permiso, sucursal_id, sucursal_nombre FROM pm_accesos WHERE empresa_id = %s", (eid,), todos=True) or []
    e = _entrada_de(filas, usuario["id"], _norm(u.get("departamento")))
    if not e:
        return None
    return {"permiso": e["permiso"], "sucursal_id": e.get("sucursal_id"), "sucursal": e.get("sucursal_nombre") or ""}


def permiso_de(usuario):
    a = alcance(usuario)
    return a["permiso"] if a else None


def acceso(usuario):
    try:
        return permiso_de(usuario)
    except Exception:
        return None


def _con_permiso(*necesarios):
    def dep(usuario: dict = Depends(auth.get_current_user)) -> dict:
        a = alcance(usuario)
        p = a["permiso"] if a else None
        if not p:
            raise HTTPException(status_code=403, detail="No tienes acceso al módulo de Pedidos.")
        if necesarios and p not in necesarios and p != "admin":
            raise HTTPException(status_code=403, detail="Tu permiso en Pedidos no alcanza para esto.")
        return {**usuario, "permiso_pm": p, "sucursal_pm": a.get("sucursal_id"), "sucursal_pm_nombre": a.get("sucursal", "")}
    return dep


cualquiera = _con_permiso()
posponer = _con_permiso("posponer")
admin = _con_permiso("admin")


@router.get("/api/pm/meta")
def api_meta(u: dict = Depends(cualquiera)):
    emp = _q("SELECT nombre FROM empresas WHERE id = %s", (u["empresa_id"],), uno=True) or {}
    return {"permiso": u["permiso_pm"], "usuario": u.get("nombre") or u.get("nombre_completo") or u.get("username"),
            "empresa": emp.get("nombre", ""), "sucursal_id": u.get("sucursal_pm"), "sucursal": u.get("sucursal_pm_nombre") or ""}


@router.get("/api/pm/sucursales")
def api_sucursales(u: dict = Depends(cualquiera)):
    if u.get("sucursal_pm"):
        return {"sucursales": [{"sucursal_id": u["sucursal_pm"], "nombre": u.get("sucursal_pm_nombre") or "Mi sucursal"}]}
    try:
        return {"sucursales": microsip.listar_sucursales_venta(_config(u["empresa_id"]))}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error consultando Microsip: {e}")


@router.get("/api/pm/series/{docto_ve_id}")
def api_series(docto_ve_id: int, u: dict = Depends(cualquiera)):
    """Trazabilidad de números de serie del pedido (OC → recepción → inventario → remisión/factura) y si alguna serie
    se usó en otro pedido o venta."""
    import series_pedido
    cfg = _config(u["empresa_id"])
    if not cfg:
        raise HTTPException(status_code=400, detail="La empresa no tiene Microsip configurado.")
    try:
        r = series_pedido.trazabilidad(cfg, docto_ve_id)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"No se pudo leer Microsip: {str(e)[-200:]}")
    if r.get("error"):
        raise HTTPException(status_code=404, detail=r["error"])
    return r


@router.get("/api/pm/pedidos")
def api_pedidos(request: Request, u: dict = Depends(cualquiera)):
    params = {k: v for k, v in request.query_params.items() if k in ("sucursal_venta", "estado", "periodo")}
    if u.get("sucursal_pm"):          # encargada de sucursal: solo los pedidos de su sucursal
        params["sucursal_venta"] = str(u["sucursal_pm"])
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
    filas = _q("""SELECT tipo, valor, permiso, sucursal_id, sucursal_nombre, creado_por, creado_en FROM pm_accesos
                  WHERE empresa_id = %s ORDER BY tipo, valor""",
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
    try:
        sucursales = microsip.listar_sucursales_venta(_config(eid))
    except Exception:
        sucursales = []
    return {"accesos": salida, "departamentos": sorted(deptos.values()), "sucursales": sucursales,
            "usuarios": [{"id": x["id"], "nombre": x["nombre_completo"] or x["username"], "departamento": x.get("departamento") or "",
                          "es_admin": x["rol"] == "admin"} for x in usuarios]}


class AccesoIn(BaseModel):
    tipo: str
    valor: str = Field(max_length=200)
    permiso: Optional[str] = "ver"
    sucursal_id: Optional[int] = None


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
        suc_nom = None
        if datos.sucursal_id:
            try:
                suc_nom = next((s["nombre"] for s in microsip.listar_sucursales_venta(_config(u["empresa_id"]))
                                if s["sucursal_id"] == datos.sucursal_id), None)
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"Error consultando Microsip: {e}")
            if not suc_nom:
                raise HTTPException(status_code=400, detail="Esa sucursal no existe en Microsip.")
        _q("""INSERT INTO pm_accesos (empresa_id, tipo, valor, permiso, sucursal_id, sucursal_nombre, creado_por) VALUES (%s,%s,%s,%s,%s,%s,%s)
              ON CONFLICT (empresa_id, tipo, valor) DO UPDATE SET permiso = EXCLUDED.permiso, sucursal_id = EXCLUDED.sucursal_id,
                                                                  sucursal_nombre = EXCLUDED.sucursal_nombre""",
           (u["empresa_id"], datos.tipo, valor, datos.permiso, datos.sucursal_id or None, suc_nom,
            u.get("nombre") or u.get("username") or ""), commit=True)
    else:
        _q("DELETE FROM pm_accesos WHERE empresa_id = %s AND tipo = %s AND valor = %s", (u["empresa_id"], datos.tipo, valor), commit=True)
    return {"ok": True}


# ---------------------------------------------------------------- link de avance (para Dirección)

class LinkIn(BaseModel):
    docto_ve_id: int
    folio: str = Field(default="", max_length=40)
    fecha: Optional[str] = None
    sucursal_id: Optional[int] = None


@router.post("/api/pm/links")
def api_crear_link(datos: LinkIn, u: dict = Depends(cualquiera)):
    if u.get("sucursal_pm") and datos.sucursal_id != u["sucursal_pm"]:
        raise HTTPException(status_code=403, detail="Ese pedido no es de tu sucursal.")
    try:
        f = date.fromisoformat((datos.fecha or "")[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail="Falta la fecha del pedido.")
    ya = _q("SELECT token FROM pm_links WHERE empresa_id = %s AND docto_ve_id = %s AND activo ORDER BY creado_en DESC LIMIT 1",
            (u["empresa_id"], datos.docto_ve_id), uno=True)
    if ya:
        return {"token": ya["token"], "ruta": f"/avance/{ya['token']}"}
    token = secrets.token_urlsafe(16)
    _q("""INSERT INTO pm_links (token, empresa_id, docto_ve_id, folio, fecha, sucursal_id, creado_por) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
       (token, u["empresa_id"], datos.docto_ve_id, datos.folio.strip(), f.isoformat(), datos.sucursal_id,
        u.get("nombre") or u.get("username") or ""), commit=True)
    return {"token": token, "ruta": f"/avance/{token}"}


FILTROS = {
    "": ("Todos los pedidos", lambda p: True),
    "unidades": ("🦷 Pedidos con unidad dental", lambda p: (p.get("unidades") or 0) > 0),
    "muebles": ("🪑 Pedidos con mueble", lambda p: (p.get("muebles") or 0) > 0),
    "urgente": ("🔴 Urgentes", lambda p: p.get("prioridad") == 1),
    "urgsinoc": ("🔴 Urgentes sin OC", lambda p: bool(p.get("urgente_sin_oc"))),
    "proxima": ("🟡 Próximos", lambda p: p.get("prioridad") == 2),
    "100": ("Pagados 100%", lambda p: (p.get("porcentaje") or 0) >= 100),
    "parcial": ("Con abono parcial", lambda p: 0 < (p.get("porcentaje") or 0) < 100),
    "cero": ("Sin pago", lambda p: not p.get("pagado")),
    "sinoc": ("Sin orden de compra", lambda p: not p.get("tiene_oc")),
    "ocenv": ("✉ OC pedida al proveedor", lambda p: bool(p.get("oc_enviada"))),
    "ocnoenv": ("⚠ OC sin enviar", lambda p: p.get("tiene_oc") and not p.get("oc_enviada") and not p.get("oc_solo_mueble")),
    "sinfac": ("Sin factura ni remisión", lambda p: str(p.get("facturacion") or "").startswith("Sin ")),
    "pagsinfac": ("Pagados 100% sin factura", lambda p: str(p.get("facturacion") or "").startswith("Sin ") and (p.get("porcentaje") or 0) >= 100),
    "incompleto": ("⚠ Surtido incompleto", lambda p: bool(p.get("surtido_parcial"))),
    "obsent": ("📝 Entregas en observaciones", lambda p: bool(p.get("obs_entrega"))),
}


def filtro_combinado(clave):
    """'unidades,obsent' → (título, fn) con todos los filtros a la vez. None si alguna clave no existe."""
    ks = [k for k in str(clave or "").split(",") if k]
    if any(k not in FILTROS for k in ks):
        return None
    if not ks:
        return FILTROS[""]
    fns = [FILTROS[k][1] for k in ks]
    return " + ".join(FILTROS[k][0] for k in ks), (lambda p: all(f(p) for f in fns))


class LinkListaIn(BaseModel):
    filtro: str = Field(default="", max_length=200)
    sucursal_id: Optional[int] = None
    estado: str = "pendientes"
    desde: Optional[str] = None
    hasta: Optional[str] = None
    vendedor: str = Field(default="", max_length=80)


@router.post("/api/pm/links-lista")
def api_crear_link_lista(datos: LinkListaIn, u: dict = Depends(cualquiera)):
    if filtro_combinado(datos.filtro) is None:
        raise HTTPException(status_code=400, detail="Filtro no válido.")
    suc = u.get("sucursal_pm") or datos.sucursal_id or None
    for v in (datos.desde, datos.hasta):
        if v:
            try:
                date.fromisoformat(v[:10])
            except ValueError:
                raise HTTPException(status_code=400, detail="Fecha no válida.")
    filtros = json.dumps({"filtro": datos.filtro, "estado": "todos" if datos.estado == "todos" else "pendientes",
                          "desde": (datos.desde or "")[:10] or None, "hasta": (datos.hasta or "")[:10] or None,
                          "vendedor": datos.vendedor.strip()}, ensure_ascii=False, sort_keys=True)
    ya = _q("""SELECT token FROM pm_links WHERE empresa_id = %s AND tipo = 'lista' AND activo AND filtros = %s
               AND COALESCE(sucursal_id, 0) = %s ORDER BY creado_en DESC LIMIT 1""", (u["empresa_id"], filtros, suc or 0), uno=True)
    if ya:
        return {"token": ya["token"], "ruta": f"/avance/{ya['token']}"}
    token = secrets.token_urlsafe(16)
    _q("""INSERT INTO pm_links (token, empresa_id, docto_ve_id, folio, sucursal_id, tipo, filtros, creado_por)
          VALUES (%s,%s,0,%s,%s,'lista',%s,%s)""",
       (token, u["empresa_id"], filtro_combinado(datos.filtro)[0][:40], suc, filtros, u.get("nombre") or u.get("username") or ""), commit=True)
    return {"token": token, "ruta": f"/avance/{token}"}


def _partidas_tipo(cfg, ids):
    """{docto_ve_id: [{nombre, clave, unidades, tipo}]} solo unidades dentales y muebles."""
    import microsip_pedidos_pagos as mpp
    out = {}
    con = microsip._conectar(cfg)
    try:
        cur = con.cursor()
        for lote in mpp._lotes(ids):
            cur.execute(f"""SELECT d.DOCTO_VE_ID, d.CLAVE_ARTICULO, a.NOMBRE, d.UNIDADES, d.NOTAS FROM DOCTOS_VE_DET d
                            JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID WHERE d.DOCTO_VE_ID IN ({','.join('?' * len(lote))})
                              AND (UPPER(a.NOMBRE) STARTING WITH 'UNIDAD DENTAL' OR UPPER(a.NOMBRE) STARTING WITH 'MUEBLE')""", tuple(lote))
            for did, clave, nombre, uni, notas in cur.fetchall():
                n = (nombre.decode("latin-1", "replace") if isinstance(nombre, bytes) else (nombre or "")).strip()
                out.setdefault(did, []).append({"clave": (clave or "").strip() if isinstance(clave, str) else "", "nombre": n,
                                                "unidades": float(uni or 0), "tipo": "unidad" if n.upper().startswith("UNIDAD") else "mueble",
                                                "notas": " · ".join(t for t in (mpp.color_en_nombre(n), mpp._texto(notas)) if t)})
        return out
    finally:
        con.close()


def _avance_lista(ln, cfg):
    import microsip_pedidos_pagos as mpp
    fl = json.loads(ln.get("filtros") or "{}")
    titulo, fn = filtro_combinado(fl.get("filtro", "")) or FILTROS[""]
    try:
        posp = pedidos_posponer.por_pedido(ln["empresa_id"])
    except Exception:
        posp = {}
    r = mpp.reporte(cfg, ln.get("sucursal_id"), fl.get("desde"), fl.get("hasta"), solo_pendientes=fl.get("estado") != "todos", pospuestas=posp)
    peds = [p for p in r["pedidos"] if fn(p) and (not fl.get("vendedor") or (p.get("vendedor") or "") == fl["vendedor"])]
    try:
        sucs = {s["sucursal_id"]: s["nombre"] for s in microsip.listar_sucursales_venta(cfg)}
    except Exception:
        sucs = {}
    try:
        arts = _partidas_tipo(cfg, {p["docto_ve_id"] for p in peds})
    except Exception:
        arts = {}
    iso = lambda v: v.isoformat() if hasattr(v, "isoformat") else v
    lista = []
    for p in sorted(peds, key=lambda x: (x.get("prioridad") or 9, iso(x.get("fecha")) or "")):
        etapas, ultimo = _etapas(p)
        lista.append({"folio": p["folio"], "fecha": iso(p.get("fecha")), "cliente": p.get("cliente", ""), "vendedor": p.get("vendedor", ""),
                      "sucursal": sucs.get(p.get("sucursal_id"), ""), "total": p.get("total"), "porcentaje": p.get("porcentaje"),
                      "saldo": p.get("saldo"), "entrega": p.get("entrega", ""), "tipo_pedido": p.get("tipo_pedido", ""),
                      "etapas": etapas, "etapa_actual": ultimo, "avance": round(ultimo * 100 / (len(etapas) - 1)),
                      "articulos": arts.get(p["docto_ve_id"], [])})
    nombres = [e["nombre"] for e in lista[0]["etapas"]] if lista else []
    por_etapa = [{"nombre": n, "pedidos": sum(1 for x in lista if x["etapa_actual"] == i)} for i, n in enumerate(nombres)]
    sub = " · ".join(t for t in ((sucs.get(ln.get("sucursal_id")) if ln.get("sucursal_id") else "Todas las sucursales"),
                                 "Incluye ya surtidos" if fl.get("estado") == "todos" else "Solo pendientes",
                                 f"Vendedor: {fl['vendedor']}" if fl.get("vendedor") else "",
                                 f"Desde {fl['desde']}" if fl.get("desde") else "", f"Hasta {fl['hasta']}" if fl.get("hasta") else "") if t)
    return {"tipo": "lista", "titulo": titulo, "subtitulo": sub, "pedidos": lista, "por_etapa": por_etapa,
            "unidades": sum(a["unidades"] for x in lista for a in x["articulos"] if a["tipo"] == "unidad"),
            "muebles": sum(a["unidades"] for x in lista for a in x["articulos"] if a["tipo"] == "mueble")}


@router.post("/api/pm/links/{token}/desactivar")
def api_desactivar_link(token: str, u: dict = Depends(posponer)):
    _q("UPDATE pm_links SET activo = FALSE WHERE token = %s AND empresa_id = %s", (token, u["empresa_id"]), commit=True)
    _CACHE.pop(token, None)
    return {"ok": True}


_CACHE = {}
_CACHE_SEG = 600


def _partidas(cfg, docto_ve_id):
    con = microsip._conectar(cfg)
    try:
        cur = con.cursor()
        cur.execute("""SELECT d.CLAVE_ARTICULO, a.NOMBRE, d.UNIDADES, d.NOTAS FROM DOCTOS_VE_DET d
                       LEFT JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID WHERE d.DOCTO_VE_ID = ? ORDER BY d.POSICION""", (docto_ve_id,))
        out = []
        import microsip_pedidos_pagos as mpp
        for clave, nombre, uni, notas in cur.fetchall():
            n = (nombre.decode("latin-1", "replace") if isinstance(nombre, bytes) else (nombre or "")).strip()
            out.append({"clave": (clave or "").strip() if isinstance(clave, str) else "", "nombre": n, "unidades": float(uni or 0),
                        "notas": " · ".join(t for t in (mpp.color_en_nombre(n) if n.upper().startswith("UNIDAD DENTAL") else "", mpp._texto(notas)) if t),
                        "tipo": "unidad" if n.upper().startswith("UNIDAD DENTAL") else ("mueble" if n.upper().startswith("MUEBLE") else "")})
        return out
    finally:
        con.close()


def _etapas(p):
    ocs = p.get("ordenes_compra") or []
    reales = [o for o in ocs if o.get("estatus") != "Datos particulares"]
    pedida = [o for o in reales if o.get("enviado") or o.get("es_mueble") or o.get("estatus") in ("Recibida", "Parcial", "Cerrada")]
    recibida = [o for o in reales if o.get("estatus") in ("Recibida", "Cerrada")]
    fx = p.get("facturas") or []
    f = lambda v: v.isoformat() if hasattr(v, "isoformat") else v
    pasos = [
        ("recibido", "Pedido recibido", True, f"Pedido {p['folio']}", f(p.get("fecha"))),
        ("anticipo", "Anticipo / pago", (p.get("porcentaje") or 0) > 0, f"{p.get('porcentaje', 0):g}% pagado", None),
        ("oc", "Orden de compra", bool(ocs), ", ".join(o["folio"] + (" (mueble)" if o.get("es_mueble") else "") for o in ocs), f(ocs[0].get("fecha")) if ocs else None),
        ("proveedor", "Pedida al proveedor", bool(pedida),
         ", ".join(f"{o['folio']}" + (f" · enviada {o['enviado_el']}" if o.get("enviado_el") else (" · carpintero" if o.get("es_mueble") else "")) for o in pedida), None),
        ("cedis", "Llegó a CEDIS", bool(recibida), ", ".join(f"{o['folio']} {o['estatus'].lower()}" for o in recibida), None),
        ("facturado", "Facturado / surtido", bool(fx) or p.get("prioridad") in (5, 6), ", ".join(f"{x['tipo']} {x['folio']}" for x in fx), f(fx[0]["fecha"]) if fx else None),
        ("entregado", "Entregado al doctor", p.get("prioridad") == 6, p.get("entrega", "") if p.get("prioridad") == 6 else "", None),
    ]
    out = [{"clave": c, "nombre": n, "hecho": bool(h), "detalle": d or "", "fecha": fe} for c, n, h, d, fe in pasos]
    ultimo = max(i for i, e in enumerate(out) if e["hecho"])
    return out, ultimo


@router.get("/api/publico/avance/{token}")
def api_avance(token: str):
    ahora = time.time()
    c = _CACHE.get(token)
    if c and ahora - c[0] < _CACHE_SEG:
        return c[1]
    ln = _q("SELECT * FROM pm_links WHERE token = %s", (token[:60],), uno=True)
    if not ln or not ln["activo"]:
        raise HTTPException(status_code=404, detail="Este link ya no está disponible.")
    cfg = _config(ln["empresa_id"])
    if not cfg:
        raise HTTPException(status_code=404, detail="Este link ya no está disponible.")
    import microsip_pedidos_pagos as mpp
    if ln.get("tipo") == "lista":
        try:
            out = _avance_lista(ln, cfg)
        except Exception as e:
            raise HTTPException(status_code=503, detail=f"No se pudo consultar Microsip en este momento ({str(e)[-80:]}). Intenta en unos minutos.")
        emp = _q("SELECT nombre FROM empresas WHERE id = %s", (ln["empresa_id"],), uno=True) or {}
        out.update({"empresa": emp.get("nombre", ""), "actualizado": db.ahora().strftime("%d/%m/%Y %H:%M")})
        _CACHE[token] = (ahora, out)
        return out
    try:
        posp = pedidos_posponer.por_pedido(ln["empresa_id"])
    except Exception:
        posp = {}
    try:
        f = ln["fecha"]
        r = mpp.reporte(cfg, ln.get("sucursal_id"), f.isoformat(), (f + timedelta(days=1)).isoformat(), solo_pendientes=False, pospuestas=posp)
        p = next((x for x in r["pedidos"] if x["docto_ve_id"] == ln["docto_ve_id"]), None)
        if not p:
            r = mpp.reporte(cfg, None, (f - timedelta(days=3)).isoformat(), (f + timedelta(days=4)).isoformat(), solo_pendientes=False, pospuestas=posp)
            p = next((x for x in r["pedidos"] if x["docto_ve_id"] == ln["docto_ve_id"]), None)
        if not p:
            raise HTTPException(status_code=404, detail="No encontré el pedido en Microsip (¿se canceló?).")
        partidas = _partidas(cfg, ln["docto_ve_id"])
        try:
            suc = next((s["nombre"] for s in microsip.listar_sucursales_venta(cfg) if s["sucursal_id"] == p.get("sucursal_id")), "")
        except Exception:
            suc = ""
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"No se pudo consultar Microsip en este momento ({str(e)[-80:]}). Intenta en unos minutos.")
    etapas, ultimo = _etapas(p)
    emp = _q("SELECT nombre FROM empresas WHERE id = %s", (ln["empresa_id"],), uno=True) or {}
    iso = lambda v: v.isoformat() if hasattr(v, "isoformat") else v
    out = {"empresa": emp.get("nombre", ""), "folio": p["folio"], "fecha": iso(p.get("fecha")), "cliente": p.get("cliente", ""),
           "vendedor": p.get("vendedor", ""), "sucursal": suc, "total": p.get("total"), "pagado": p.get("pagado"), "porcentaje": p.get("porcentaje"), "saldo": p.get("saldo"),
           "entrega": p.get("entrega", ""), "semaforo": p.get("semaforo", ""), "tipo_pedido": p.get("tipo_pedido", ""),
           "etapas": etapas, "etapa_actual": ultimo, "avance": round(ultimo * 100 / (len(etapas) - 1)),
           "partidas": partidas,
           "ordenes_compra": [{"folio": o["folio"], "estatus": o.get("estatus"), "proveedor": o.get("proveedor", ""),
                               "tipo": "Mueble" if o.get("es_mueble") else "Producto", "enviado_el": o.get("enviado_el"),
                               "fecha": iso(o.get("fecha"))} for o in p.get("ordenes_compra") or []],
           "facturas": [{"tipo": x["tipo"], "folio": x["folio"], "fecha": iso(x.get("fecha"))} for x in p.get("facturas") or []],
           "posposiciones": [{"fecha_nueva": iso(h.get("fecha_nueva")), "motivo": h.get("motivo", "")} for h in p.get("posposiciones") or []],
           "actualizado": db.ahora().strftime("%d/%m/%Y %H:%M")}
    _CACHE[token] = (ahora, out)
    return out


@router.get("/avance/{token}")
def pagina_avance(token: str):
    return FileResponse(os.path.join(FRONTEND_DIR, "pedido_avance.html"))


@router.get("/pedidos")
def pagina():
    return FileResponse(os.path.join(FRONTEND_DIR, "pedidos_mk.html"))


# ---------------------------------------------------------------- avisos: 80% pagado y entregado

def destinatarios(eid):
    """[(usuario_id, sucursal_id | None)] de todos los que tienen acceso (por usuario o por su departamento)."""
    filas = _q("SELECT tipo, valor, permiso, sucursal_id, sucursal_nombre FROM pm_accesos WHERE empresa_id = %s", (eid,), todos=True) or []
    if not filas:
        return []
    usuarios = _q("SELECT id, departamento FROM users WHERE empresa_id = %s AND activo", (eid,), todos=True) or []
    out = []
    for x in usuarios:
        e = _entrada_de(filas, x["id"], _norm(x.get("departamento")))
        if e:
            out.append((x["id"], e.get("sucursal_id")))
    return out


def _marcar(eid, docto_ve_id, tipo, folio):
    r = _q("""INSERT INTO pm_avisos (empresa_id, docto_ve_id, tipo, folio) VALUES (%s,%s,%s,%s)
              ON CONFLICT DO NOTHING RETURNING docto_ve_id""", (eid, int(docto_ve_id), tipo, folio), uno=True, commit=True)
    return bool(r)


def _dinero(v):
    return "${:,.2f}".format(float(v or 0))


def _reporte_revision(eid, cfg, hoy=None):
    import microsip_pedidos_pagos as mpp
    hoy = hoy or db.ahora().date()
    try:
        posp = pedidos_posponer.por_pedido(eid)
    except Exception:
        posp = {}
    return mpp.reporte(cfg, None, (hoy - timedelta(days=180)).isoformat(), None, solo_pendientes=False, pospuestas=posp)


def revisar_avisos_empresa(eid, cfg, hoy=None, r=None):
    """Manda los avisos nuevos de una empresa. Regresa cuántos avisos salieron."""
    dest = destinatarios(eid)
    if not dest:
        return 0
    r = r or _reporte_revision(eid, cfg, hoy)
    primera = _marcar(eid, 0, "inicio", "")     # primera revisión: solo marca lo que ya estaba
    mandados = 0
    for p in r["pedidos"]:
        eventos = []
        if (p.get("porcentaje") or 0) >= 80 and p.get("total", 0) > 0:
            eventos.append(("80", f"💰 Pedido {p['folio']} ya lleva {p['porcentaje']:g}% pagado",
                            f"{p.get('cliente', '')} · {_dinero(p.get('pagado'))} de {_dinero(p.get('total'))}"))
        if p.get("prioridad") == 6:
            eventos.append(("entregado", f"✔ Pedido {p['folio']} entregado", f"{p.get('cliente', '')} · {p.get('entrega', '')}"))
        for tipo, titulo, cuerpo in eventos:
            if not _marcar(eid, p["docto_ve_id"], tipo, p["folio"]) or primera:
                continue
            ids = [uid for uid, suc in dest if not suc or suc == p.get("sucursal_id")]
            if ids:
                avisos.avisar_seguro(ids, titulo, cuerpo, modulo="pedidos", ref=p["folio"])
                mandados += 1
    return mandados


def revisar_avisos():
    ahora = db.ahora()
    if not (7 <= ahora.hour < 21):
        return
    try:
        empresas = _q("SELECT DISTINCT empresa_id FROM pm_accesos", todos=True) or []
    except Exception as e:
        print(f"[pedidos-avisos] {e}")
        return
    for x in empresas:
        try:
            cfg = _config(x["empresa_id"])
            if cfg:
                r = _reporte_revision(x["empresa_id"], cfg)
                try:
                    registrar_movimientos(x["empresa_id"], r)
                except Exception as e:
                    print(f"[pedidos-movimientos] empresa {x['empresa_id']}: {e}")
                revisar_avisos_empresa(x["empresa_id"], cfg, r=r)
        except Exception as e:
            print(f"[pedidos-avisos] empresa {x['empresa_id']}: {e}")


@router.on_event("startup")
def _iniciar_avisos():
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except Exception:
        return
    sched = BackgroundScheduler(timezone=str(db.ZONA_MX))
    sched.add_job(revisar_avisos, "interval", minutes=30, id="pedidos_mk_avisos",
                  next_run_time=db.ahora() + timedelta(minutes=4), max_instances=1, coalesce=True)
    sched.start()


# ---------------------------------------------------------------- movimientos (solo administradores)

def _num(v):
    try:
        return f"{float(v):g}"
    except Exception:
        return str(v or "")


def foto(p):
    """Lo que se compara de un pedido entre una revisión y la siguiente."""
    arts, vistos = {}, {}
    for l in p.get("partidas") or []:
        base = l.get("clave") or l.get("nombre") or "?"
        vistos[base] = vistos.get(base, 0) + 1
        k = base if vistos[base] == 1 else f"{base} #{vistos[base]}"
        arts[k] = {"nombre": l.get("nombre", ""), "unidades": l.get("unidades", 0), "surtidas": l.get("surtidas", 0), "notas": l.get("notas", "")}
    return {"folio": p.get("folio"), "cliente": p.get("cliente", ""), "estatus": p.get("estatus", ""), "vendedor": p.get("vendedor", ""),
            "observaciones": p.get("observaciones", ""), "total": round(float(p.get("total") or 0), 2),
            "porcentaje": p.get("porcentaje", 0), "datos": p.get("datos_particulares") or {}, "articulos": arts,
            "ocs": {o["folio"]: {"estatus": o.get("estatus", ""), "enviado": bool(o.get("enviado")), "creada_por": o.get("creada_por", "")}
                    for o in p.get("ordenes_compra") or [] if o.get("folio")},
            "facturas": sorted(f"{f['tipo']} {f['folio']}" for f in p.get("facturas") or []),
            "creado_por": p.get("creado_por", ""), "creado_el": p.get("creado_el"),
            "modificado_por": p.get("modificado_por", ""), "modificado_el": p.get("modificado_el")}


def diferencias(a, b, usr=""):
    """[(tipo, campo, antes, despues, usuario)] entre la foto anterior `a` y la actual `b`. `usr`: quién modificó el
    pedido en Microsip, si la fecha de última modificación cambió entre las dos fotos."""
    out = []
    for campo, tipo in (("estatus", "estatus"), ("vendedor", "datos"), ("observaciones", "datos")):
        if (a.get(campo) or "") != (b.get(campo) or ""):
            out.append((tipo, {"estatus": "Estatus del pedido", "vendedor": "Vendedor", "observaciones": "Observaciones"}[campo],
                        a.get(campo) or "", b.get(campo) or "", usr))
    if abs(float(a.get("total") or 0) - float(b.get("total") or 0)) > 0.009:
        out.append(("articulos", "Total del pedido", "${:,.2f}".format(a.get("total") or 0), "${:,.2f}".format(b.get("total") or 0), usr))
    da, db_ = a.get("datos") or {}, b.get("datos") or {}
    for k in sorted(set(da) | set(db_)):
        if (da.get(k) or "") != (db_.get(k) or ""):
            out.append(("datos", f"Datos adicionales · {k}", da.get(k) or "", db_.get(k) or "", usr))
    aa, ab = a.get("articulos") or {}, b.get("articulos") or {}
    for k in ab:
        x = ab[k]
        if k not in aa:
            out.append(("articulos", f"Artículo agregado · {x['nombre']}", "", f"{_num(x['unidades'])} pza(s)", usr))
            continue
        y = aa[k]
        if float(y["unidades"]) != float(x["unidades"]):
            out.append(("articulos", f"Cantidad · {x['nombre']}", _num(y["unidades"]), _num(x["unidades"]), usr))
        if float(y["surtidas"]) != float(x["surtidas"]):
            out.append(("surtido", f"Surtido (entregado) · {x['nombre']}", f"{_num(y['surtidas'])} de {_num(y['unidades'])}",
                        f"{_num(x['surtidas'])} de {_num(x['unidades'])}", usr))
        if (y.get("notas") or "") != (x.get("notas") or ""):
            out.append(("articulos", f"Notas del artículo · {x['nombre']}", y.get("notas") or "", x.get("notas") or "", usr))
    for k in aa:
        if k not in ab:
            out.append(("articulos", f"Artículo quitado · {aa[k]['nombre']}", f"{_num(aa[k]['unidades'])} pza(s)", "", usr))
    oa, ob = a.get("ocs") or {}, b.get("ocs") or {}
    for f, o in ob.items():
        if f not in oa:
            out.append(("oc", "Orden de compra nueva", "", f"{f} ({o['estatus']})", o.get("creada_por") or ""))
        else:
            if oa[f]["estatus"] != o["estatus"]:
                out.append(("oc", f"Estatus de la OC {f}", oa[f]["estatus"], o["estatus"], o.get("creada_por") or ""))
            if o["enviado"] and not oa[f]["enviado"]:
                out.append(("oc", f"OC {f} enviada por correo al proveedor", "No", "Sí", o.get("creada_por") or ""))
    nuevas = [f for f in b.get("facturas") or [] if f not in (a.get("facturas") or [])]
    if nuevas:
        out.append(("factura", "Factura / remisión", ", ".join(a.get("facturas") or []), ", ".join(b.get("facturas") or []), ""))
    if float(a.get("porcentaje") or 0) != float(b.get("porcentaje") or 0):
        out.append(("pago", "% pagado", f"{_num(a.get('porcentaje'))}%", f"{_num(b.get('porcentaje'))}%", ""))
    return out


def _cuando(texto, ahora):
    from datetime import datetime
    try:
        return datetime.strptime(str(texto)[:16], "%Y-%m-%d %H:%M")
    except Exception:
        return ahora


def _lunes(ahora):
    from datetime import datetime
    d = ahora.date() - timedelta(days=ahora.weekday())
    return datetime(d.year, d.month, d.day)


def registrar_movimientos(eid, r):
    """Compara cada pedido del reporte con su foto anterior y anota lo que cambió. Regresa cuántos movimientos anotó."""
    ahora = db.ahora()
    lunes = _lunes(ahora)
    previas = {x["docto_ve_id"]: json.loads(x["datos"]) for x in
               (_q("SELECT docto_ve_id, datos FROM pm_snap WHERE empresa_id = %s", (eid,), todos=True) or [])}
    primera = not previas
    filas = []
    for p in r.get("pedidos") or []:
        did = int(p["docto_ve_id"])
        b = foto(p)
        a = previas.get(did)
        base = (eid, did, b["folio"], b["cliente"])
        creado = _cuando(b.get("creado_el"), None) if b.get("creado_el") else None
        if a is None:
            if creado and creado >= lunes:
                filas.append(base + (creado, b.get("creado_por") or "", "nuevo", "Pedido nuevo", "", ""))
            if primera:
                mod = _cuando(b.get("modificado_el"), None) if b.get("modificado_el") else None
                if mod and mod >= lunes and (not creado or mod > creado + timedelta(minutes=2)):
                    filas.append(base + (mod, b.get("modificado_por") or "", "modificado",
                                         "Pedido modificado en Microsip (antes de empezar a registrar el detalle)", "", ""))
        else:
            cambio_ms = (a.get("modificado_el") or "") != (b.get("modificado_el") or "")
            cuando = _cuando(b.get("modificado_el"), ahora) if cambio_ms else ahora
            difs = diferencias(a, b, (b.get("modificado_por") or "") if cambio_ms else "")
            for tipo, campo, antes, despues, usr in difs:
                filas.append(base + (cuando if tipo not in ("oc", "factura", "pago") else ahora, usr, tipo, campo, str(antes)[:1000], str(despues)[:1000]))
            if cambio_ms and not difs:
                filas.append(base + (cuando, b.get("modificado_por") or "", "modificado", "Pedido modificado en Microsip", "", ""))
    if filas:
        _asegurar()
        conn = db.get_connection()
        cur = conn.cursor()
        try:
            cur.executemany("""INSERT INTO pm_mov (empresa_id, docto_ve_id, folio, cliente, cuando, usuario, tipo, campo, antes, despues)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", filas)
            conn.commit()
        finally:
            cur.close(); conn.close()
    conn = db.get_connection()
    cur = conn.cursor()
    try:
        for p in r.get("pedidos") or []:
            cur.execute("""INSERT INTO pm_snap (empresa_id, docto_ve_id, folio, datos, visto_en) VALUES (%s,%s,%s,%s,%s)
                           ON CONFLICT (empresa_id, docto_ve_id) DO UPDATE SET folio = EXCLUDED.folio, datos = EXCLUDED.datos,
                           visto_en = EXCLUDED.visto_en""", (eid, int(p["docto_ve_id"]), p.get("folio"), json.dumps(foto(p), default=str), ahora))
        cur.execute("""INSERT INTO pm_snap_corridas (empresa_id, corrido_en, primera_en) VALUES (%s,%s,%s)
                       ON CONFLICT (empresa_id) DO UPDATE SET corrido_en = EXCLUDED.corrido_en""", (eid, ahora, ahora))
        conn.commit()
    finally:
        cur.close(); conn.close()
    return len(filas)


_CANDADO_MOV = threading.Lock()


@router.get("/api/pm/movimientos")
def api_movimientos(actualizar: bool = False, u: dict = Depends(admin)):
    eid = u["empresa_id"]
    ahora = db.ahora()
    lunes = _lunes(ahora)
    ult = _q("SELECT corrido_en, primera_en FROM pm_snap_corridas WHERE empresa_id = %s", (eid,), uno=True)
    aviso = ""
    if actualizar or not ult or ult["corrido_en"] < ahora - timedelta(minutes=10):
        cfg = _config(eid)
        if cfg and _CANDADO_MOV.acquire(blocking=False):
            try:
                registrar_movimientos(eid, _reporte_revision(eid, cfg))
                ult = _q("SELECT corrido_en, primera_en FROM pm_snap_corridas WHERE empresa_id = %s", (eid,), uno=True)
            except Exception as e:
                aviso = f"No se pudo revisar Microsip ahora: {str(e)[-160:]}"
            finally:
                _CANDADO_MOV.release()
    movs = _q("""SELECT id, docto_ve_id, folio, cliente, cuando, usuario, tipo, campo, antes, despues FROM pm_mov
                 WHERE empresa_id = %s AND cuando >= %s ORDER BY cuando DESC, id DESC LIMIT 3000""", (eid, lunes), todos=True) or []
    try:
        posp = _q("""SELECT docto_ve_id, folio, fecha_anterior, fecha_nueva, motivo, usuario_nombre, creado_en
                     FROM pedido_entrega_posposiciones WHERE empresa_id = %s AND creado_en >= %s""", (eid, lunes), todos=True) or []
    except Exception:
        posp = []
    for x in posp:
        movs.append({"id": f"p{x['docto_ve_id']}{x['creado_en']}", "docto_ve_id": x["docto_ve_id"], "folio": x["folio"], "cliente": "",
                     "cuando": x["creado_en"], "usuario": x.get("usuario_nombre") or "", "tipo": "posposicion",
                     "campo": "Posposición de entrega (módulo Pedidos)", "antes": str(x.get("fecha_anterior") or "Sin fecha"),
                     "despues": f"{x.get('fecha_nueva')} · {x.get('motivo') or ''}"})
    movs.sort(key=lambda m: m["cuando"], reverse=True)
    for m in movs:
        m["cuando"] = m["cuando"].strftime("%Y-%m-%d %H:%M") if hasattr(m["cuando"], "strftime") else str(m["cuando"])
    return {"desde": lunes.date().isoformat(), "hasta": ahora.strftime("%Y-%m-%d %H:%M"), "movimientos": movs, "aviso": aviso,
            "ultima_revision": ult["corrido_en"].strftime("%Y-%m-%d %H:%M") if ult and hasattr(ult["corrido_en"], "strftime") else None,
            "registro_desde": ult["primera_en"].strftime("%Y-%m-%d %H:%M") if ult and ult.get("primera_en") else None}
