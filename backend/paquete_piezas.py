"""Inventarios → 📦 Paquete a piezas (web /inventarios y app).

CEDIS agarra una caja (paquete), la convierte en piezas en Microsip para poder traspasarlas a sucursales:
salida DESENSAMBLE PARA PIEZA de la caja (con su lote) + entrada ENSAMBLE PARA PIEZA de las piezas
(costo de la caja ÷ piezas). Ver microsip_paquete_piezas.py.

- Parejas caja → pieza: las mismas de Dashboard → Sugerencia → 📦 Cajas y piezas (tabla surtido_cajas_piezas
  + las que tienen el mismo nombre).
- Sucursales (pp_puntos): cada una con su almacén y su sucursal de Microsip (serie de folios DCD/ENC de esa sucursal).
  Cada quien convierte solo en las sucursales que le dieron; el admin en todas. La sucursal va en el encabezado X-PP-Punto.
- Acceso: el admin lo da por departamento o por usuario, para una o varias sucursales, y lo puede pausar.
  El módulo completo se puede apagar (pp_config.modulo_activo): apagado, solo el admin lo ve.
- Seguridad: las rutas viven bajo /api/inventarios, así que quien tenga marcada la base de PRUEBAS de Microsip en
  "Inventarios" (MARK INC SALDOS) escribe ahí. En la base real solo se guarda cuando el admin activa
  "Guardar en la base real"; mientras no, en la real solo se puede "Probar sin guardar".
- Cada conversión queda en pp_conversiones (quién, cuándo, folios, costo, base).
"""
import json
import os
import threading
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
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
            );
            CREATE TABLE IF NOT EXISTS pp_puntos (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                nombre TEXT NOT NULL,
                almacen_id INTEGER NOT NULL,
                almacen_nombre TEXT,
                sucursal_id INTEGER,             -- sucursal de Microsip (serie de folios); NULL = la del último documento del almacén
                sucursal_nombre TEXT,
                activo BOOLEAN NOT NULL DEFAULT TRUE,
                creado_por TEXT,
                creado_en TIMESTAMP DEFAULT NOW()
            );
            ALTER TABLE pp_config ADD COLUMN IF NOT EXISTS modulo_activo BOOLEAN NOT NULL DEFAULT TRUE;
            ALTER TABLE pp_accesos ADD COLUMN IF NOT EXISTS puntos TEXT;          -- JSON [id,...]; vacío = la sucursal principal
            ALTER TABLE pp_accesos ADD COLUMN IF NOT EXISTS activo BOOLEAN NOT NULL DEFAULT TRUE;
            ALTER TABLE pp_conversiones ADD COLUMN IF NOT EXISTS punto_id INTEGER;
            ALTER TABLE pp_conversiones ADD COLUMN IF NOT EXISTS punto TEXT;
            ALTER TABLE pp_puntos ADD COLUMN IF NOT EXISTS almacenes TEXT;      -- JSON [{almacen_id, nombre}]: otros almacenes de la sucursal""")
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


def _puntos(eid, cfg=None):
    """Sucursales donde se convierte. La primera vez se crea «CEDIS» con el almacén que ya estaba configurado."""
    filas = _q("SELECT * FROM pp_puntos WHERE empresa_id = %s ORDER BY id", (eid,), todos=True) or []
    if not filas:
        m = _cfg_modulo(eid, cfg)
        if m.get("almacen_id"):
            _q("""INSERT INTO pp_puntos (empresa_id, nombre, almacen_id, almacen_nombre, creado_por)
                  VALUES (%s, 'CEDIS', %s, %s, 'sistema')""", (eid, m["almacen_id"], m.get("almacen_nombre")), commit=True)
            filas = _q("SELECT * FROM pp_puntos WHERE empresa_id = %s ORDER BY id", (eid,), todos=True) or []
    for f in filas:
        f.pop("creado_en", None)
        f["almacenes"] = _lista_almacenes(f.get("almacenes"), f.get("almacen_id"))
    return filas


def _lista_almacenes(valor, principal=None):
    """Otros almacenes de la sucursal (además del principal): [{almacen_id, nombre}]."""
    try:
        datos = json.loads(valor or "[]")
    except (ValueError, TypeError):
        return []
    r, vistos = [], {principal}
    for x in datos if isinstance(datos, list) else []:
        try:
            aid = int(x.get("almacen_id"))
        except (TypeError, ValueError, AttributeError):
            continue
        if aid not in vistos:
            vistos.add(aid)
            r.append({"almacen_id": aid, "nombre": str(x.get("nombre") or "")})
    return r


def almacenes_de(pt):
    """Todos los almacenes de una sucursal: el principal primero y luego los demás."""
    if not pt or not pt.get("almacen_id"):
        return []
    principal = pt.get("almacen_principal_id") or pt["almacen_id"]
    nom = pt.get("almacen_principal_nombre") if pt.get("almacen_principal_id") else pt.get("almacen_nombre")
    return [{"almacen_id": principal, "nombre": nom or "", "principal": True}] + \
           [{**a, "principal": False} for a in pt.get("almacenes") or []]


def con_almacen(pt, request):
    """La sucursal con el almacén que se eligió (encabezado X-PP-Almacen o ?almacen=); si no es suyo, el principal."""
    if not pt:
        return pt
    pedido = request.headers.get("x-pp-almacen") or request.query_params.get("almacen")
    try:
        pedido = int(pedido) if pedido else None
    except ValueError:
        pedido = None
    for a in pt.get("almacenes") or []:
        if a["almacen_id"] == pedido:
            return {**pt, "almacen_principal_id": pt["almacen_id"], "almacen_principal_nombre": pt.get("almacen_nombre"),
                    "almacen_id": a["almacen_id"], "almacen_nombre": a["nombre"]}
    return pt


def puntos_por_almacen(puntos):
    """{almacen_id: sucursal} con el principal y los demás almacenes de cada sucursal activa."""
    r = {}
    for p in puntos:
        if p.get("activo"):
            for a in almacenes_de(p):
                r.setdefault(a["almacen_id"], {**p, "almacen_id": a["almacen_id"], "almacen_nombre": a["nombre"]})
    return r


def _lista_puntos(valor):
    try:
        return [int(x) for x in json.loads(valor or "[]")]
    except (ValueError, TypeError):
        return []


def _permiso(usuario):
    """(permiso, ids de sucursales que puede usar). permiso: 'admin' | 'usar' | None."""
    eid = usuario.get("empresa_id")
    if not eid or usuario.get("rol") in ("superadmin", "master"):
        return None, []
    puntos = [p for p in _puntos(eid) if p["activo"]]
    if usuario.get("rol") == "admin":
        return "admin", [p["id"] for p in puntos]
    cfg = _q("SELECT modulo_activo FROM pp_config WHERE empresa_id = %s", (eid,), uno=True)
    if cfg and cfg.get("modulo_activo") is False:
        return None, []
    u = _q("SELECT departamento FROM users WHERE id = %s AND empresa_id = %s AND activo", (usuario["id"], eid), uno=True)
    if not u:
        return None, []
    filas = _q("SELECT tipo, valor, puntos, activo FROM pp_accesos WHERE empresa_id = %s", (eid,), todos=True) or []
    depto = _norm(u.get("departamento"))
    mias = [f for f in filas if f.get("activo") is not False and (
        (f["tipo"] == "usuario" and f["valor"] == str(usuario["id"])) or (f["tipo"] == "depto" and depto and _norm(f["valor"]) == depto))]
    if not mias:
        return None, []
    activos = {p["id"] for p in puntos}
    principal = puntos[0]["id"] if puntos else None
    ids = []
    for f in mias:
        for pid in (_lista_puntos(f.get("puntos")) or ([principal] if principal else [])):
            if pid in activos and pid not in ids:
                ids.append(pid)
    return ("usar", ids) if ids else (None, [])


def acceso(usuario):
    """'admin' | 'usar' | None (para /api/meta y para mostrar el módulo)."""
    try:
        return _permiso(usuario)[0]
    except Exception:
        return None


def _dep(admin_solo=False):
    def dep(request: Request, usuario: dict = Depends(auth.get_current_user)) -> dict:
        p, ids = _permiso(usuario)
        if not p:
            raise HTTPException(status_code=403, detail="No tienes acceso a Paquete a piezas (o está desactivado).")
        if admin_solo and p != "admin":
            raise HTTPException(status_code=403, detail="Solo el administrador.")
        puntos = {x["id"]: x for x in _puntos(usuario["empresa_id"])}
        pedido = request.headers.get("x-pp-punto") or request.query_params.get("punto")
        try:
            pedido = int(pedido) if pedido else None
        except ValueError:
            pedido = None
        if pedido and pedido not in ids and not admin_solo:
            raise HTTPException(status_code=403, detail="No tienes acceso a esa sucursal en Paquete a piezas.")
        pid = pedido if pedido in ids else (ids[0] if ids else None)
        return {**usuario, "permiso_pp": p, "puntos_pp": [puntos[i] for i in ids if i in puntos], "punto": con_almacen(puntos.get(pid), request)}
    return dep


usar = _dep()
admin = _dep(True)


def _cfg_modulo(eid, cfg=None):
    c = _q("SELECT almacen_id, almacen_nombre, real_activo, modulo_activo FROM pp_config WHERE empresa_id = %s", (eid,), uno=True) or {}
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
    c["modulo_activo"] = c.get("modulo_activo") is not False
    return c


def _punto(u):
    pt = u.get("punto")
    if not pt or not pt.get("almacen_id"):
        raise HTTPException(status_code=400, detail="No hay sucursal con almacén para convertir: el administrador la da de alta en ⚙ Configuración.")
    return pt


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
    pt = u.get("punto") or {}
    return {"permiso": u["permiso_pp"], "almacen_id": pt.get("almacen_id"), "almacen": pt.get("almacen_nombre") or "",
            "punto_id": pt.get("id"), "punto": pt.get("nombre") or "", "modulo_activo": m.get("modulo_activo", True),
            "puntos": [{"id": x["id"], "nombre": x["nombre"], "almacen": x.get("almacen_nombre") or ""} for x in u.get("puntos_pp") or []],
            "almacenes": almacenes_de(pt),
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
    m = _punto(u)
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
    m = _punto(u)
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
    pt = _punto(u)
    try:
        _, por_caja = _pares(cfg, u["empresa_id"])
        if datos.caja_id not in por_caja:
            raise HTTPException(status_code=404, detail="Esa caja no tiene pieza ligada.")
        p, n = por_caja[datos.caja_id]
        quien = (u.get("username") or "TICKETS-TI")
        r = mpp.convertir(cfg, almacen_id=pt["almacen_id"], sucursal_id=pt.get("sucursal_id"), caja_id=datos.caja_id, pieza_id=p, piezas_por_caja=n,
                          cajas=datos.cajas, lotes_caja=[x.dict() for x in datos.lotes], lote_pieza=(datos.lote_pieza or "").strip() or None,
                          descripcion=datos.descripcion or f"Paquete a piezas {pt['nombre']} · {u.get('nombre_completo') or quien}",
                          usuario=quien, probar=datos.probar)
    except HTTPException:
        raise
    except Exception as e:
        raise _err(e)
    if r.get("guardado"):
        _q("""INSERT INTO pp_conversiones (empresa_id, usuario_id, usuario, base, almacen_id, caja_id, caja, pieza_id, pieza, cajas, piezas,
                                           costo_total, folio_salida, folio_entrada, lotes, punto_id, punto)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
           (u["empresa_id"], u["id"], u.get("nombre_completo") or u.get("username"), "pruebas" if pruebas else "real", pt["almacen_id"],
            datos.caja_id, r["salida"]["articulo"], p, r["entrada"]["articulo"], datos.cajas, r["entrada"]["unidades"],
            r["salida"]["costo_total"], r["salida"]["folio"], r["entrada"]["folio"],
            json.dumps({"caja": r["salida"]["lotes"], "pieza": r["entrada"]["lote"]}, ensure_ascii=False), pt["id"], pt["nombre"]), commit=True)
    return r


@router.get("/api/inventarios/paquete-piezas/historial")
def api_historial(u: dict = Depends(usar)):
    ids = [p["id"] for p in u.get("puntos_pp") or []]
    principal = (_puntos(u["empresa_id"]) or [{}])[0].get("id")
    if u["permiso_pp"] == "admin":
        filas = _q("""SELECT id, usuario, creado_en, base, caja, pieza, cajas, piezas, costo_total, folio_salida, folio_entrada, lotes, punto_id, punto
                      FROM pp_conversiones WHERE empresa_id = %s ORDER BY id DESC LIMIT 300""", (u["empresa_id"],), todos=True) or []
    else:  # solo lo de sus sucursales (lo de antes de las sucursales cuenta como de la principal)
        filas = _q("""SELECT id, usuario, creado_en, base, caja, pieza, cajas, piezas, costo_total, folio_salida, folio_entrada, lotes, punto_id, punto
                      FROM pp_conversiones WHERE empresa_id = %s AND COALESCE(punto_id, %s) = ANY(%s) ORDER BY id DESC LIMIT 300""",
                   (u["empresa_id"], principal, ids or [0]), todos=True) or []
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
    filas = _q("SELECT tipo, valor, creado_por, creado_en, puntos, activo FROM pp_accesos WHERE empresa_id = %s ORDER BY tipo, valor", (eid,), todos=True) or []
    usuarios = _q("""SELECT id, nombre_completo, username, departamento FROM users WHERE empresa_id = %s AND activo
                     AND COALESCE(TRIM(username), '') <> '' AND COALESCE(maquila, FALSE) = FALSE ORDER BY nombre_completo""", (eid,), todos=True) or []
    deptos = sorted({(x.get("departamento") or "").strip() for x in usuarios if (x.get("departamento") or "").strip()} |
                    {d["nombre"] for d in (_q("SELECT nombre FROM departamentos WHERE empresa_id = %s AND activo", (eid,), todos=True) or [])})
    por_id = {str(x["id"]): x for x in usuarios}
    puntos = _puntos(eid, cfg)
    for f in filas:
        f["puntos"] = _lista_puntos(f.get("puntos")) or ([puntos[0]["id"]] if puntos else [])
        f["activo"] = f.get("activo") is not False
        f["creado_en"] = f["creado_en"].isoformat() if f.get("creado_en") else None
        f["nombre"] = (por_id.get(f["valor"]) or {}).get("nombre_completo") or f["valor"] if f["tipo"] == "usuario" else f["valor"]
    try:
        almacenes = mpp.listar_almacenes(cfg) if cfg else []
    except Exception:
        almacenes = []
    nombres = {a["almacen_id"]: a["nombre"] for a in almacenes}
    for pt in puntos:   # corrige nombres guardados con el acento mal leído
        bien = nombres.get(pt["almacen_id"])
        if bien and bien != pt.get("almacen_nombre"):
            _q("UPDATE pp_puntos SET almacen_nombre = %s WHERE id = %s", (bien, pt["id"]), commit=True)
            pt["almacen_nombre"] = bien
    try:
        sucursales = mpp.listar_sucursales(cfg) if cfg else []
    except Exception:
        sucursales = []
    return {"accesos": filas, "departamentos": deptos, "almacenes": almacenes, "sucursales": sucursales, "puntos": puntos,
            "config": _cfg_modulo(eid, cfg),
            "usuarios": [{"id": x["id"], "nombre": x["nombre_completo"] or x["username"], "departamento": x.get("departamento") or ""} for x in usuarios]}


class AccesoIn(BaseModel):
    tipo: str
    valor: str = Field(max_length=200)
    quitar: bool = False
    puntos: Optional[List[int]] = None   # sucursales que puede usar (None = no cambiar)
    activo: Optional[bool] = None        # pausar / reanudar (None = no cambiar)


@router.put("/api/inventarios/paquete-piezas/accesos")
def api_acceso(datos: AccesoIn, u: dict = Depends(admin)):
    if datos.tipo not in ("depto", "usuario"):
        raise HTTPException(status_code=400, detail="Tipo inválido.")
    valor = datos.valor.strip()
    if datos.quitar:
        _q("DELETE FROM pp_accesos WHERE empresa_id = %s AND tipo = %s AND valor = %s", (u["empresa_id"], datos.tipo, valor), commit=True)
    else:
        validos = {p["id"] for p in _puntos(u["empresa_id"])}
        pts = json.dumps([p for p in datos.puntos if p in validos]) if datos.puntos is not None else None
        _q("""INSERT INTO pp_accesos (empresa_id, tipo, valor, creado_por, puntos, activo) VALUES (%s,%s,%s,%s,%s,COALESCE(%s, TRUE))
              ON CONFLICT (empresa_id, tipo, valor) DO UPDATE SET puntos = COALESCE(EXCLUDED.puntos, pp_accesos.puntos),
              activo = COALESCE(%s, pp_accesos.activo)""",
           (u["empresa_id"], datos.tipo, valor, u.get("username"), pts, datos.activo, datos.activo), commit=True)
    return {"ok": True}


class PuntoIn(BaseModel):
    id: Optional[int] = None
    nombre: Optional[str] = Field(default=None, max_length=80)
    almacen_id: Optional[int] = None
    almacen_nombre: Optional[str] = Field(default=None, max_length=200)
    sucursal_id: Optional[int] = None
    sucursal_nombre: Optional[str] = Field(default=None, max_length=200)
    sin_sucursal: bool = False   # True = sucursal_id NULL (la del último documento del almacén)
    activo: Optional[bool] = None
    almacenes: Optional[List[dict]] = None   # otros almacenes de la sucursal [{almacen_id, nombre}] (None = no cambiar)


@router.put("/api/inventarios/paquete-piezas/puntos")
def api_punto(datos: PuntoIn, u: dict = Depends(admin)):
    """Alta o cambio de una sucursal de Paquete a piezas (almacén + sucursal de Microsip para la serie de folios)."""
    eid = u["empresa_id"]
    if datos.id:
        act = _q("SELECT * FROM pp_puntos WHERE id = %s AND empresa_id = %s", (datos.id, eid), uno=True)
        if not act:
            raise HTTPException(status_code=404, detail="No existe esa sucursal.")
        suc = None if datos.sin_sucursal else (datos.sucursal_id if datos.sucursal_id is not None else act.get("sucursal_id"))
        sucn = None if datos.sin_sucursal else (datos.sucursal_nombre if datos.sucursal_id is not None else act.get("sucursal_nombre"))
        _q("""UPDATE pp_puntos SET nombre = %s, almacen_id = %s, almacen_nombre = %s, sucursal_id = %s, sucursal_nombre = %s, activo = %s
              WHERE id = %s AND empresa_id = %s""",
           ((datos.nombre or act["nombre"]).strip(), datos.almacen_id or act["almacen_id"],
            datos.almacen_nombre if datos.almacen_id else act.get("almacen_nombre"), suc, sucn,
            act["activo"] if datos.activo is None else datos.activo, datos.id, eid), commit=True)
        if datos.almacenes is not None:
            _q("UPDATE pp_puntos SET almacenes = %s WHERE id = %s AND empresa_id = %s",
               (json.dumps(_lista_almacenes(json.dumps(datos.almacenes), datos.almacen_id or act["almacen_id"]), ensure_ascii=False), datos.id, eid), commit=True)
        return {"ok": True, "id": datos.id}
    if not (datos.nombre or "").strip() or not datos.almacen_id:
        raise HTTPException(status_code=400, detail="Pon el nombre de la sucursal y su almacén.")
    r = _q("""INSERT INTO pp_puntos (empresa_id, nombre, almacen_id, almacen_nombre, sucursal_id, sucursal_nombre, activo, creado_por)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
           (eid, datos.nombre.strip(), datos.almacen_id, datos.almacen_nombre, datos.sucursal_id, datos.sucursal_nombre,
            True if datos.activo is None else datos.activo, u.get("username")), uno=True, commit=True)
    if datos.almacenes:
        _q("UPDATE pp_puntos SET almacenes = %s WHERE id = %s",
           (json.dumps(_lista_almacenes(json.dumps(datos.almacenes), datos.almacen_id), ensure_ascii=False), r["id"]), commit=True)
    return {"ok": True, "id": r["id"]}


class ConfigIn(BaseModel):
    almacen_id: Optional[int] = None
    almacen_nombre: Optional[str] = Field(default=None, max_length=200)
    real_activo: Optional[bool] = None
    modulo_activo: Optional[bool] = None


@router.put("/api/inventarios/paquete-piezas/config")
def api_config(datos: ConfigIn, u: dict = Depends(admin)):
    actual = _cfg_modulo(u["empresa_id"])
    alm = datos.almacen_id if datos.almacen_id is not None else actual.get("almacen_id")
    nom = datos.almacen_nombre if datos.almacen_nombre is not None else actual.get("almacen_nombre")
    real = datos.real_activo if datos.real_activo is not None else actual["real_activo"]
    mod = datos.modulo_activo if datos.modulo_activo is not None else actual["modulo_activo"]
    _q("""INSERT INTO pp_config (empresa_id, almacen_id, almacen_nombre, real_activo, modulo_activo, actualizado_por, actualizado_en)
          VALUES (%s,%s,%s,%s,%s,%s,NOW()) ON CONFLICT (empresa_id) DO UPDATE SET almacen_id = EXCLUDED.almacen_id,
          almacen_nombre = EXCLUDED.almacen_nombre, real_activo = EXCLUDED.real_activo, modulo_activo = EXCLUDED.modulo_activo,
          actualizado_por = EXCLUDED.actualizado_por, actualizado_en = NOW()""", (u["empresa_id"], alm, nom, real, mod, u.get("username")), commit=True)
    return {"ok": True}


@router.get("/inventarios")
def pagina():
    return FileResponse(os.path.join(FRONTEND_DIR, "inventarios.html"))
