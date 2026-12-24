"""Inventarios → 📦 Paquete a piezas (web /inventarios y app).

CEDIS agarra una caja (paquete), la convierte en piezas en Microsip para poder traspasarlas a sucursales:
salida DESENSAMBLE PARA PIEZA de la caja (con su lote) + entrada ENSAMBLE PARA PIEZA de las piezas
(costo de la caja ÷ piezas). Ver microsip_paquete_piezas.py.

- Parejas caja → pieza: las mismas de Dashboard → Sugerencia → 📦 Cajas y piezas (tabla surtido_cajas_piezas
  + las que tienen el mismo nombre).
- Acceso: el admin lo da por departamento o por usuario (como en Pedidos). Solo en el almacén configurado (CEDIS).
- Seguridad: las rutas viven bajo /api/inventarios, así que quien tenga marcada la base de PRUEBAS de Microsip en
  "Inventarios" (MARK INC SALDOS) escribe ahí. En la base real solo se guarda cuando el admin activa
  "Guardar en la base real"; mientras no, en la real solo se puede "Probar sin guardar".
- Cada conversión queda en pp_conversiones (quién, cuándo, folios, costo, base).
"""
import json
import os
import threading
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import auth
import db
import microsip
import microsip_escritura as esc
import microsip_paquete_piezas as mpp
import microsip_surtido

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
            CREATE TABLE IF NOT EXISTS pp_accesos (
                empresa_id INTEGER NOT NULL,
                tipo TEXT NOT NULL,              -- 'depto' | 'usuario'
                valor TEXT NOT NULL,
                creado_por TEXT,
                creado_en TIMESTAMP DEFAULT NOW(),
                PRIMARY KEY (empresa_id, tipo, valor)
            );
            CREATE TABLE IF NOT EXISTS pp_config (
                empresa_id INTEGER PRIMARY KEY,
                almacen_id INTEGER,
                almacen_nombre TEXT,
                real_activo BOOLEAN NOT NULL DEFAULT FALSE,
                actualizado_por TEXT,
                actualizado_en TIMESTAMP DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS pp_conversiones (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                usuario_id INTEGER,
                usuario TEXT,
                creado_en TIMESTAMP DEFAULT NOW(),
                base TEXT,                       -- 'pruebas' | 'real'
                almacen_id INTEGER,
                caja_id INTEGER, caja TEXT,
                pieza_id INTEGER, pieza TEXT,
                cajas NUMERIC, piezas NUMERIC,
                costo_total NUMERIC,
                folio_salida TEXT, folio_entrada TEXT,
                lotes TEXT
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


def acceso(usuario):
    """'admin' | 'usar' | None (para /api/meta y para mostrar el módulo)."""
    try:
        eid = usuario.get("empresa_id")
        if not eid or usuario.get("rol") in ("superadmin", "master"):
            return None
        if usuario.get("rol") == "admin":
            return "admin"
        u = _q("SELECT departamento FROM users WHERE id = %s AND empresa_id = %s AND activo", (usuario["id"], eid), uno=True)
        if not u:
            return None
        filas = _q("SELECT tipo, valor FROM pp_accesos WHERE empresa_id = %s", (eid,), todos=True) or []
        depto = _norm(u.get("departamento"))
        if any(f["tipo"] == "usuario" and f["valor"] == str(usuario["id"]) for f in filas) or \
                any(f["tipo"] == "depto" and depto and _norm(f["valor"]) == depto for f in filas):
            return "usar"
        return None
    except Exception:
        return None


def _dep(admin_solo=False):
    def dep(usuario: dict = Depends(auth.get_current_user)) -> dict:
        p = acceso(usuario)
        if not p:
            raise HTTPException(status_code=403, detail="No tienes acceso a Paquete a piezas.")
        if admin_solo and p != "admin":
            raise HTTPException(status_code=403, detail="Solo el administrador.")
        return {**usuario, "permiso_pp": p}
    return dep


usar = _dep()
admin = _dep(True)


def _cfg_modulo(eid, cfg=None):
    c = _q("SELECT almacen_id, almacen_nombre, real_activo FROM pp_config WHERE empresa_id = %s", (eid,), uno=True) or {}
    if not c.get("almacen_id"):
        # Por omisión, el almacén CEDIS (el de los DESENSAMBLE que ya se capturan).
        try:
            for a in microsip.listar_almacenes(cfg or _config(eid)) or []:
                n = _norm(a.get("nombre"))
                if "CEDIS" in n:
                    c.update(almacen_id=a.get("almacen_id") or a.get("id"), almacen_nombre=a.get("nombre"))
                    break
        except Exception:
            pass
    c["real_activo"] = bool(c.get("real_activo"))
    return c


def _microsip(u):
    cfg = _config(u["empresa_id"])
    if not cfg:
        raise HTTPException(status_code=400, detail="La empresa no tiene Microsip configurado.")
    return cfg


def _err(e):
    if isinstance(e, esc.ErrorMicrosip):
        return HTTPException(status_code=400, detail=f"{e.paso}: {e.detalle}")
    return HTTPException(status_code=502, detail=f"No se pudo leer Microsip: {str(e)[-200:]}")


@router.get("/api/inventarios/paquete-piezas/meta")
def api_meta(u: dict = Depends(usar)):
    cfg = _microsip(u)
    m = _cfg_modulo(u["empresa_id"], cfg)
    pruebas = bool(cfg.get("_pruebas"))
    return {"permiso": u["permiso_pp"], "almacen_id": m.get("almacen_id"), "almacen": m.get("almacen_nombre") or "",
            "base": "pruebas" if pruebas else "real", "ruta_pruebas": cfg.get("microsip_ruta_db") if pruebas else None,
            "real_activo": m["real_activo"], "puede_guardar": pruebas or m["real_activo"]}


def _pares(cfg, eid):
    arts = microsip_surtido.articulos_para_cajas(cfg)
    pares = microsip_surtido.pares_efectivos(arts, db.listar_cajas_piezas(eid))
    return arts, {c: (p, n) for p, (c, n) in pares.items()}


@router.get("/api/inventarios/paquete-piezas/cajas")
def api_cajas(q: str = "", u: dict = Depends(usar)):
    """Cajas que tienen pareja de pieza y existencia en el almacén de CEDIS."""
    cfg = _microsip(u)
    m = _cfg_modulo(u["empresa_id"], cfg)
    if not m.get("almacen_id"):
        raise HTTPException(status_code=400, detail="Falta elegir el almacén (CEDIS) en ⚙ Configuración.")
    try:
        arts, por_caja = _pares(cfg, u["empresa_id"])
        con = microsip._conectar(cfg)
        try:
            cur = con.cursor()
            cur.execute("""SELECT ARTICULO_ID, SUM(EXISTENCIA) FROM CAPAS_COSTOS WHERE ALMACEN_ID = ? AND CAPA_AGOTADA = 'N'
                           GROUP BY ARTICULO_ID HAVING SUM(EXISTENCIA) > 0""", (m["almacen_id"],))
            exis = {a: float(e or 0) for a, e in cur.fetchall()}
        finally:
            con.close()
    except Exception as e:
        raise _err(e)
    qq = _norm(q)
    out = []
    for c, (p, n) in por_caja.items():
        if exis.get(c, 0) <= 0:
            continue
        ca, pa = arts.get(c) or {}, arts.get(p) or {}
        cc = ca.get("claves") or ([ca["clave"]] if ca.get("clave") else [])
        cp = pa.get("claves") or ([pa["clave"]] if pa.get("clave") else [])
        texto = _norm(f"{ca.get('nombre')} {' '.join(cc)} {pa.get('nombre')} {' '.join(cp)}")
        exacta = bool(qq) and any(_norm(x) == qq for x in cc + cp)
        if qq and not exacta and not all(w in texto for w in qq.split()):
            continue
        out.append({"caja_id": c, "caja": ca.get("nombre"), "clave_caja": ca.get("clave"), "claves_caja": cc, "existencia": exis.get(c, 0),
                    "pieza_id": p, "pieza": pa.get("nombre"), "clave_pieza": pa.get("clave"), "claves_pieza": cp, "piezas": n,
                    "existencia_pieza": exis.get(p, 0), "exacta": exacta})
    out.sort(key=lambda x: (not x["exacta"], x["caja"] or ""))
    return {"cajas": out[:300], "total": len(out)}


@router.get("/api/inventarios/paquete-piezas/caja/{caja_id}")
def api_caja(caja_id: int, u: dict = Depends(usar)):
    cfg = _microsip(u)
    m = _cfg_modulo(u["empresa_id"], cfg)
    try:
        _, por_caja = _pares(cfg, u["empresa_id"])
        if caja_id not in por_caja:
            raise HTTPException(status_code=404, detail="Esa caja no tiene pieza ligada. Lígala en Dashboard → Sugerencia → 📦 Cajas y piezas.")
        p, n = por_caja[caja_id]
        return {**mpp.info_caja(cfg, m["almacen_id"], caja_id, p, n), "almacen_id": m["almacen_id"]}
    except HTTPException:
        raise
    except Exception as e:
        raise _err(e)


class EscaneoIn(BaseModel):
    texto: Optional[str] = Field(default="", max_length=500)   # QR combinado (clave TAB 1 ENTER lote …)
    clave: Optional[str] = Field(default=None, max_length=100)  # QR 1: solo la clave
    lote: Optional[str] = Field(default=None, max_length=60)    # QR 2: solo el lote


@router.post("/api/inventarios/paquete-piezas/escanear")
def api_escanear(datos: EscaneoIn, u: dict = Depends(usar)):
    """Lo que manda el lector con el QR de lote (clave TAB 1 ENTER lote …) → caja y lote."""
    if (datos.clave or "").strip():
        clave, lote = datos.clave.strip(), ((datos.lote or "").strip() or None)
    else:
        clave, lote = mpp.leer_qr(datos.texto)
    if not clave:
        raise HTTPException(status_code=400, detail="No leí nada del código.")
    cfg = _microsip(u)
    try:
        con = microsip._conectar(cfg)
        try:
            aid = mpp.articulo_por_clave(con.cursor(), clave)
        finally:
            con.close()
        if not aid:
            raise HTTPException(status_code=404, detail=f"No encontré la clave {clave} en Microsip.")
        _, por_caja = _pares(cfg, u["empresa_id"])
        es_pieza = next((c for c, (p, _n) in por_caja.items() if p == aid), None)
        if aid not in por_caja and not es_pieza:
            raise HTTPException(status_code=404, detail=f"La clave {clave} no es una caja con pieza ligada.")
        return {"caja_id": aid if aid in por_caja else es_pieza, "clave": clave, "lote": lote, "es_pieza": bool(es_pieza and aid not in por_caja)}
    except HTTPException:
        raise
    except Exception as e:
        raise _err(e)


class LoteIn(BaseModel):
    lote: str = Field(max_length=60)
    cajas: int = Field(ge=0, le=100000)


class ConvertirIn(BaseModel):
    caja_id: int
    cajas: int = Field(ge=1, le=100000)
    lotes: List[LoteIn] = []
    lote_pieza: Optional[str] = Field(default=None, max_length=60)
    descripcion: Optional[str] = Field(default="", max_length=200)
    probar: bool = False


@router.post("/api/inventarios/paquete-piezas/convertir")
def api_convertir(datos: ConvertirIn, u: dict = Depends(usar)):
    cfg = _microsip(u)
    m = _cfg_modulo(u["empresa_id"], cfg)
    pruebas = bool(cfg.get("_pruebas"))
    if not datos.probar and not pruebas and not m["real_activo"]:
        raise HTTPException(status_code=403, detail="La base real todavía no está activada para Paquete a piezas: "
                                                    "solo puedes «Probar sin guardar» (o usar la base de pruebas).")
    if not m.get("almacen_id"):
        raise HTTPException(status_code=400, detail="Falta elegir el almacén (CEDIS) en ⚙ Configuración.")
    try:
        _, por_caja = _pares(cfg, u["empresa_id"])
        if datos.caja_id not in por_caja:
            raise HTTPException(status_code=404, detail="Esa caja no tiene pieza ligada.")
        p, n = por_caja[datos.caja_id]
        quien = (u.get("username") or "TICKETS-TI")
        r = mpp.convertir(cfg, almacen_id=m["almacen_id"], caja_id=datos.caja_id, pieza_id=p, piezas_por_caja=n,
                          cajas=datos.cajas, lotes_caja=[x.dict() for x in datos.lotes], lote_pieza=(datos.lote_pieza or "").strip() or None,
                          descripcion=datos.descripcion or f"Paquete a piezas · {u.get('nombre_completo') or quien}",
                          usuario=quien, probar=datos.probar)
    except HTTPException:
        raise
    except Exception as e:
        raise _err(e)
    if r.get("guardado"):
        _q("""INSERT INTO pp_conversiones (empresa_id, usuario_id, usuario, base, almacen_id, caja_id, caja, pieza_id, pieza, cajas, piezas,
                                           costo_total, folio_salida, folio_entrada, lotes)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
           (u["empresa_id"], u["id"], u.get("nombre_completo") or u.get("username"), "pruebas" if pruebas else "real", m["almacen_id"],
            datos.caja_id, r["salida"]["articulo"], p, r["entrada"]["articulo"], datos.cajas, r["entrada"]["unidades"],
            r["salida"]["costo_total"], r["salida"]["folio"], r["entrada"]["folio"],
            json.dumps({"caja": r["salida"]["lotes"], "pieza": r["entrada"]["lote"]}, ensure_ascii=False)), commit=True)
    return r


@router.get("/api/inventarios/paquete-piezas/historial")
def api_historial(u: dict = Depends(usar)):
    filas = _q("""SELECT id, usuario, creado_en, base, caja, pieza, cajas, piezas, costo_total, folio_salida, folio_entrada, lotes
                  FROM pp_conversiones WHERE empresa_id = %s ORDER BY id DESC LIMIT 300""", (u["empresa_id"],), todos=True) or []
    for f in filas:
        f["creado_en"] = f["creado_en"].strftime("%Y-%m-%d %H:%M") if f.get("creado_en") else None
        for k in ("cajas", "piezas", "costo_total"):
            f[k] = float(f[k] or 0)
        try:
            f["lotes"] = json.loads(f.get("lotes") or "{}")
        except ValueError:
            f["lotes"] = {}
    return {"conversiones": filas}


# ---------------------------------------------------------------- administración

@router.get("/api/inventarios/paquete-piezas/admin")
def api_admin(u: dict = Depends(admin)):
    eid = u["empresa_id"]
    cfg = _config(eid)
    filas = _q("SELECT tipo, valor, creado_por, creado_en FROM pp_accesos WHERE empresa_id = %s ORDER BY tipo, valor", (eid,), todos=True) or []
    usuarios = _q("""SELECT id, nombre_completo, username, departamento FROM users WHERE empresa_id = %s AND activo
                     AND COALESCE(TRIM(username), '') <> '' AND COALESCE(maquila, FALSE) = FALSE ORDER BY nombre_completo""", (eid,), todos=True) or []
    deptos = sorted({(x.get("departamento") or "").strip() for x in usuarios if (x.get("departamento") or "").strip()} |
                    {d["nombre"] for d in (_q("SELECT nombre FROM departamentos WHERE empresa_id = %s AND activo", (eid,), todos=True) or [])})
    por_id = {str(x["id"]): x for x in usuarios}
    for f in filas:
        f["creado_en"] = f["creado_en"].isoformat() if f.get("creado_en") else None
        f["nombre"] = (por_id.get(f["valor"]) or {}).get("nombre_completo") or f["valor"] if f["tipo"] == "usuario" else f["valor"]
    try:
        almacenes = microsip.listar_almacenes(cfg) if cfg else []
    except Exception:
        almacenes = []
    return {"accesos": filas, "departamentos": deptos, "almacenes": almacenes, "config": _cfg_modulo(eid, cfg),
            "usuarios": [{"id": x["id"], "nombre": x["nombre_completo"] or x["username"], "departamento": x.get("departamento") or ""} for x in usuarios]}


class AccesoIn(BaseModel):
    tipo: str
    valor: str = Field(max_length=200)
    quitar: bool = False


@router.put("/api/inventarios/paquete-piezas/accesos")
def api_acceso(datos: AccesoIn, u: dict = Depends(admin)):
    if datos.tipo not in ("depto", "usuario"):
        raise HTTPException(status_code=400, detail="Tipo inválido.")
    valor = datos.valor.strip()
    if datos.quitar:
        _q("DELETE FROM pp_accesos WHERE empresa_id = %s AND tipo = %s AND valor = %s", (u["empresa_id"], datos.tipo, valor), commit=True)
    else:
        _q("""INSERT INTO pp_accesos (empresa_id, tipo, valor, creado_por) VALUES (%s,%s,%s,%s)
              ON CONFLICT (empresa_id, tipo, valor) DO NOTHING""", (u["empresa_id"], datos.tipo, valor, u.get("username")), commit=True)
    return {"ok": True}


class ConfigIn(BaseModel):
    almacen_id: Optional[int] = None
    almacen_nombre: Optional[str] = Field(default=None, max_length=200)
    real_activo: Optional[bool] = None


@router.put("/api/inventarios/paquete-piezas/config")
def api_config(datos: ConfigIn, u: dict = Depends(admin)):
    actual = _cfg_modulo(u["empresa_id"])
    alm = datos.almacen_id if datos.almacen_id is not None else actual.get("almacen_id")
    nom = datos.almacen_nombre if datos.almacen_nombre is not None else actual.get("almacen_nombre")
    real = datos.real_activo if datos.real_activo is not None else actual["real_activo"]
    _q("""INSERT INTO pp_config (empresa_id, almacen_id, almacen_nombre, real_activo, actualizado_por, actualizado_en)
          VALUES (%s,%s,%s,%s,%s,NOW()) ON CONFLICT (empresa_id) DO UPDATE SET almacen_id = EXCLUDED.almacen_id,
          almacen_nombre = EXCLUDED.almacen_nombre, real_activo = EXCLUDED.real_activo, actualizado_por = EXCLUDED.actualizado_por,
          actualizado_en = NOW()""", (u["empresa_id"], alm, nom, real, u.get("username")), commit=True)
    return {"ok": True}


@router.get("/inventarios")
def pagina():
    return FileResponse(os.path.join(FRONTEND_DIR, "inventarios.html"))
