"""Pedidos de distribuidor (Peymar, dic 2026).

Flujo:
  1. El distribuidor (o cliente del público en general) entra a su link fijo /pedido/{token} y pide unidades.
     Ventas también puede capturar un pedido que llegó por correo o WhatsApp.
  2. Ventas lo revisa y lo convierte en cotización (precios de la lista del cliente, editables).
  3. Se le manda la cotización; el cliente la firma en su link (o en persona) → Confirmado.
  4. Ventas le pone a cada unidad su No. de serie y su NIP (código interno de Peymar). Con todas las
     unidades ancladas, el pedido pasa solo a "Entró a producción".
  5. Producción → Fabricación → Embalaje → Listo para embarcar → Enviado (paquetería + guía, o
     transporte de la empresa) → Entregado. Cancelado con motivo en cualquier momento antes de enviarse.

Permisos (dentro del módulo, los da el administrador en la pestaña Accesos):
  ventas     — pedidos, cotizaciones, clientes, series/NIP y todos los estatus.
  produccion — ve los pedidos y mueve producción, fabricación, embalaje y listo para embarcar.
  admin      — todo lo anterior + catálogos (artículos y precios, colores, paqueterías, listas) y accesos.
El administrador de la empresa siempre es admin del módulo. El módulo se prende por empresa (Superadmin).
"""
import os
import re
import time
from collections import defaultdict, deque
from datetime import date
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

import auth
import avisos
import pedidos_dist_db as pdb
import pedidos_dist_pdf

router = APIRouter()
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")


# ---------------------------------------------------------------- utilidades

def _base_url(request: Request):
    base = os.getenv("APP_BASE_URL_PUBLICA") or os.getenv("APP_BASE_URL")
    if base:
        return base.rstrip("/")
    return f"{request.headers.get('x-forwarded-proto', request.url.scheme)}://{request.headers.get('host', request.url.netloc)}"


def _link(request, token):
    return f"{_base_url(request)}/pedido/{token}"


def _limpio(v):
    if v is None:
        return None
    v = str(v).strip()
    return v or None


def _tel(t):
    d = re.sub(r"\D", "", t or "")
    if len(d) == 10:
        d = "52" + d
    return d or None


def rol_de(usuario):
    """'admin' | 'ventas' | 'produccion' | None (sin acceso o módulo apagado)."""
    eid = usuario.get("empresa_id")
    if not eid or usuario.get("rol") in ("superadmin", "master") or not pdb.modulo_activo(eid):
        return None
    rol = pdb.rol_usuario(eid, usuario["id"])
    if rol:
        return rol
    # Solo entran los de la lista de Accesos, aunque sean administradores de la empresa. Excepción: mientras
    # nadie sea Admin del módulo, los administradores de la empresa entran como Admin para configurarlo.
    if usuario.get("rol") == "admin" and not pdb.hay_admin_modulo(eid):
        return "admin"
    return None


def _con_rol(*roles):
    def dep(usuario: dict = Depends(auth.get_current_user)) -> dict:
        r = rol_de(usuario)
        if not r:
            raise HTTPException(status_code=403, detail="No tienes acceso a Pedidos de distribuidor.")
        if roles and r not in roles and r != "admin":
            raise HTTPException(status_code=403, detail="Tu permiso en Pedidos de distribuidor no alcanza para esto.")
        return {**usuario, "rol_pd": r}
    return dep


cualquiera = _con_rol()
ventas = _con_rol("ventas")
admin = _con_rol("admin")


def _quien(u):
    return u.get("nombre") or u.get("nombre_completo") or u.get("username")


def _pedido_o_404(eid, pid, con_firma=False):
    p = pdb.obtener_pedido(eid, pid, con_firma)
    if not p:
        raise HTTPException(status_code=404, detail="Pedido no encontrado.")
    return p


def _wa(p, texto):
    tel = _tel(p.get("telefono") or p.get("cliente_telefono"))
    return {"telefono": tel, "texto": texto}


def _texto_estado(p, request, estado):
    folio = pedidos_dist_pdf.folio_txt(p)
    link = _link(request, p["cliente_token"])
    t = {
        "cotizacion": f"Hola {p['cliente']}, te compartimos la cotización de tu pedido {folio}. Revísala y fírmala aquí para confirmarlo: {link}",
        "confirmado": f"¡Gracias! Recibimos tu cotización firmada del pedido {folio}. En breve lo programamos.",
        "produccion": f"Tu pedido {folio} ya entró a producción. Sigue su avance aquí: {link}",
        "fabricacion": f"Tu pedido {folio} está en fabricación. Sigue su avance aquí: {link}",
        "embalaje": f"Tu pedido {folio} se está empaquetando. Sigue su avance aquí: {link}",
        "listo": f"Tu pedido {folio} ya está listo para embarcar.",
        "enviado": f"Tu pedido {folio} ya va en camino" + (
            f" por {p.get('paqueteria')}, guía {p.get('guia')}" if p.get("envio_tipo") == "paqueteria" and p.get("guia")
            else " en transporte de la empresa") + f". Detalles: {link}",
        "entregado": f"Tu pedido {folio} quedó entregado. ¡Gracias por tu compra!",
    }.get(estado)
    return _wa(p, t) if t else None


_RATE = defaultdict(deque)


def _limitar(request: Request, maximo=40, ventana=60):
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "") or "").split(",")[0].strip()
    ahora = time.time()
    q = _RATE[ip]
    while q and ahora - q[0] > ventana:
        q.popleft()
    if len(q) >= maximo:
        raise HTTPException(status_code=429, detail="Demasiadas solicitudes; espera un momento.")
    q.append(ahora)
    return ip


# ---------------------------------------------------------------- superadmin: prender el módulo

def _requiere_superadmin(usuario: dict = Depends(auth.get_current_user)):
    if usuario.get("rol") != "superadmin":
        raise HTTPException(status_code=403, detail="Solo el superadministrador.")
    return usuario


class ModuloIn(BaseModel):
    activo: bool


@router.get("/api/empresas/{empresa_id}/pedidos-dist")
def api_modulo_estado(empresa_id: int, _: dict = Depends(_requiere_superadmin)):
    return {"activo": pdb.modulo_activo(empresa_id)}


@router.patch("/api/empresas/{empresa_id}/pedidos-dist")
def api_modulo_poner(empresa_id: int, payload: ModuloIn, _: dict = Depends(_requiere_superadmin)):
    pdb.poner_modulo(empresa_id, payload.activo)
    return {"activo": pdb.modulo_activo(empresa_id)}


# ---------------------------------------------------------------- meta, accesos y catálogos

@router.get("/api/pd/meta")
def api_meta(u: dict = Depends(cualquiera)):
    eid = u["empresa_id"]
    emp = pdb.datos_empresa(eid)
    return {"rol": u["rol_pd"], "usuario": _quien(u), "empresa": emp.get("nombre"), "color": emp.get("color_acento"),
            "estados": [{"clave": k, "nombre": n} for k, n in pdb.ESTADOS],
            "catalogo": pdb.listar_catalogo(eid), "articulos": pdb.listar_articulos(eid),
            "contadores": pdb.contar_por_estado(eid)}


@router.get("/api/pd/accesos")
def api_accesos(u: dict = Depends(admin)):
    """En la lista solo salen los que el admin agregó; los demás usuarios con cuenta se pueden agregar."""
    todos = pdb.listar_accesos(u["empresa_id"])
    return {"usuarios": [x for x in todos if x["rol"]], "disponibles": [x for x in todos if not x["rol"]],
            "hay_admin": any(x["rol"] == "admin" for x in todos), "yo": u["id"]}


class AccesoIn(BaseModel):
    rol: Optional[str] = None


@router.put("/api/pd/accesos/{usuario_id}")
def api_poner_acceso(usuario_id: int, payload: AccesoIn, u: dict = Depends(admin)):
    if payload.rol and payload.rol not in pdb.ROLES:
        raise HTTPException(status_code=400, detail="Permiso no válido.")
    lista = pdb.listar_accesos(u["empresa_id"])
    if not any(x["id"] == usuario_id for x in lista):
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    admins = [x["id"] for x in lista if x["rol"] == "admin"]
    if payload.rol != "admin" and admins == [usuario_id]:
        raise HTTPException(status_code=400, detail="Debe quedar al menos un Admin en la lista (si no, nadie podría administrar el módulo).")
    pdb.poner_acceso(u["empresa_id"], usuario_id, payload.rol)
    return {"ok": True}


class CatalogoIn(BaseModel):
    tipo: Optional[str] = None
    nombre: Optional[str] = Field(default=None, max_length=120)
    detalle: Optional[str] = Field(default=None, max_length=300)
    activo: Optional[bool] = None


@router.post("/api/pd/catalogo")
def api_crear_catalogo(payload: CatalogoIn, u: dict = Depends(admin)):
    if payload.tipo not in pdb.TIPOS_CATALOGO or not _limpio(payload.nombre):
        raise HTTPException(status_code=400, detail="Falta el nombre.")
    if any(x["nombre"].lower() == payload.nombre.strip().lower() for x in pdb.listar_catalogo(u["empresa_id"], payload.tipo)):
        raise HTTPException(status_code=400, detail="Ya existe.")
    return {"id": pdb.crear_catalogo(u["empresa_id"], payload.tipo, payload.nombre.strip(), _limpio(payload.detalle))}


@router.put("/api/pd/catalogo/{cid}")
def api_editar_catalogo(cid: int, payload: CatalogoIn, u: dict = Depends(admin)):
    if not pdb.editar_catalogo(u["empresa_id"], cid, _limpio(payload.nombre), payload.detalle, payload.activo):
        raise HTTPException(status_code=404, detail="No encontrado.")
    return {"ok": True}


@router.delete("/api/pd/catalogo/{cid}")
def api_borrar_catalogo(cid: int, u: dict = Depends(admin)):
    r = pdb.borrar_catalogo(u["empresa_id"], cid)
    if not r:
        raise HTTPException(status_code=404, detail="No encontrado.")
    return {"resultado": r}


class ArticuloIn(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=150)
    clave: Optional[str] = Field(default=None, max_length=60)
    descripcion: Optional[str] = Field(default=None, max_length=600)
    es_unidad: Optional[bool] = None
    activo: Optional[bool] = None
    precios: Optional[Dict[str, Optional[float]]] = None
    kit: Optional[List[Dict[str, int]]] = None


def _validar_kit(eid, aid, kit):
    """Kit = artículos que se incluyen de regalo. Un solo nivel: un regalo no puede ser a su vez un kit."""
    arts = {a["id"]: a for a in pdb.listar_articulos(eid)}
    out, vistos = [], set()
    for k in kit or []:
        cid, cant = int(k.get("componente_id") or 0), int(k.get("cantidad") or 1)
        if cid not in arts:
            raise HTTPException(status_code=400, detail="Un artículo del kit no existe.")
        if aid and cid == aid:
            raise HTTPException(status_code=400, detail="Un artículo no puede incluirse a sí mismo.")
        if arts[cid]["kit"]:
            raise HTTPException(status_code=400, detail=f"«{arts[cid]['nombre']}» ya es un kit: no se puede meter dentro de otro.")
        if aid and any(c["componente_id"] == aid for a in arts.values() if a["id"] == cid for c in a["kit"]):
            raise HTTPException(status_code=400, detail="Ese artículo ya incluye a este.")
        if not 1 <= cant <= 99:
            raise HTTPException(status_code=400, detail="Cantidad del kit no válida.")
        if cid in vistos:
            raise HTTPException(status_code=400, detail=f"«{arts[cid]['nombre']}» está repetido en el kit.")
        vistos.add(cid)
        out.append({"componente_id": cid, "cantidad": cant})
    if out and aid and any(c["componente_id"] == aid for a in arts.values() for c in a["kit"]):
        raise HTTPException(status_code=400, detail="Este artículo es regalo dentro de otro kit: no puede ser kit también.")
    return out


def _datos_articulo(payload, nuevo):
    d = {k: v for k, v in payload.model_dump(exclude_unset=True).items()}
    for k in ("nombre", "clave", "descripcion"):
        if k in d:
            d[k] = _limpio(d[k])
    if nuevo and not d.get("nombre"):
        raise HTTPException(status_code=400, detail="Falta el nombre del artículo.")
    if "nombre" in d and not d["nombre"]:
        raise HTTPException(status_code=400, detail="El nombre no puede quedar vacío.")
    for v in (d.get("precios") or {}).values():
        if v is not None and v < 0:
            raise HTTPException(status_code=400, detail="Un precio no puede ser negativo.")
    return d


@router.post("/api/pd/articulos")
def api_crear_articulo(payload: ArticuloIn, u: dict = Depends(admin)):
    d = _datos_articulo(payload, True)
    if "kit" in d:
        d["kit"] = _validar_kit(u["empresa_id"], None, d["kit"])
    return {"id": pdb.guardar_articulo(u["empresa_id"], d)}


@router.put("/api/pd/articulos/{aid}")
def api_editar_articulo(aid: int, payload: ArticuloIn, u: dict = Depends(admin)):
    if not pdb.obtener_articulo(u["empresa_id"], aid):
        raise HTTPException(status_code=404, detail="Artículo no encontrado.")
    d = _datos_articulo(payload, False)
    if "kit" in d:
        d["kit"] = _validar_kit(u["empresa_id"], aid, d["kit"])
    pdb.guardar_articulo(u["empresa_id"], d, aid)
    return {"ok": True}


@router.delete("/api/pd/articulos/{aid}")
def api_borrar_articulo(aid: int, u: dict = Depends(admin)):
    r = pdb.borrar_articulo(u["empresa_id"], aid)
    if not r:
        raise HTTPException(status_code=404, detail="Artículo no encontrado.")
    return {"resultado": r}


# ---------------------------------------------------------------- clientes

class ClienteIn(BaseModel):
    tipo: Optional[str] = None
    nombre: Optional[str] = Field(default=None, max_length=150)
    contacto: Optional[str] = Field(default=None, max_length=120)
    telefono: Optional[str] = Field(default=None, max_length=30)
    correo: Optional[str] = Field(default=None, max_length=150)
    ciudad: Optional[str] = Field(default=None, max_length=120)
    direccion: Optional[str] = Field(default=None, max_length=400)
    rfc: Optional[str] = Field(default=None, max_length=13)
    lista_id: Optional[int] = None
    activo: Optional[bool] = None


def _datos_cliente(eid, payload, nuevo):
    d = payload.model_dump(exclude_unset=True)
    for k in ("nombre", "contacto", "telefono", "correo", "ciudad", "direccion", "rfc"):
        if k in d:
            d[k] = _limpio(d[k])
    if d.get("rfc"):
        d["rfc"] = d["rfc"].upper()
    if "tipo" in d and d["tipo"] not in ("distribuidor", "publico"):
        raise HTTPException(status_code=400, detail="Tipo de cliente no válido.")
    if nuevo and not d.get("nombre"):
        raise HTTPException(status_code=400, detail="Falta el nombre del cliente.")
    if d.get("lista_id") and not any(x["id"] == d["lista_id"] for x in pdb.listar_catalogo(eid, "lista")):
        raise HTTPException(status_code=400, detail="Lista de precios no válida.")
    return d


@router.get("/api/pd/clientes")
def api_clientes(request: Request, u: dict = Depends(cualquiera)):
    cl = pdb.listar_clientes(u["empresa_id"])
    for c in cl:
        c["link"] = _link(request, c["token"])
        if u["rol_pd"] == "produccion":
            c.pop("token", None); c.pop("link", None)
    return {"clientes": cl}


@router.post("/api/pd/clientes")
def api_crear_cliente(payload: ClienteIn, request: Request, u: dict = Depends(ventas)):
    cid = pdb.guardar_cliente(u["empresa_id"], _datos_cliente(u["empresa_id"], payload, True))
    c = pdb.obtener_cliente(u["empresa_id"], cid)
    return {"id": cid, "link": _link(request, c["token"])}


@router.put("/api/pd/clientes/{cid}")
def api_editar_cliente(cid: int, payload: ClienteIn, u: dict = Depends(ventas)):
    if not pdb.obtener_cliente(u["empresa_id"], cid):
        raise HTTPException(status_code=404, detail="Cliente no encontrado.")
    pdb.guardar_cliente(u["empresa_id"], _datos_cliente(u["empresa_id"], payload, False), cid)
    return {"ok": True}


@router.post("/api/pd/clientes/{cid}/nuevo-link")
def api_nuevo_link(cid: int, request: Request, u: dict = Depends(ventas)):
    """Por si el link se compartió con quien no debía: el anterior deja de servir."""
    if not pdb.obtener_cliente(u["empresa_id"], cid):
        raise HTTPException(status_code=404, detail="Cliente no encontrado.")
    return {"link": _link(request, pdb.nuevo_token_cliente(u["empresa_id"], cid))}


# ---------------------------------------------------------------- pedidos

class PartidaIn(BaseModel):
    articulo_id: Optional[int] = None
    descripcion: Optional[str] = Field(default=None, max_length=300)
    color: Optional[str] = Field(default=None, max_length=120)
    cantidad: int = Field(ge=1, le=999)
    precio_unit: Optional[float] = Field(default=None, ge=0, le=100_000_000)
    descuento_pct: Optional[float] = Field(default=0, ge=0, le=100)
    es_unidad: Optional[bool] = None
    nota: Optional[str] = Field(default=None, max_length=300)
    regalo: Optional[bool] = None


def _partidas(eid, partidas, con_precio):
    """Partidas del pedido. Las de regalo (de un kit) no se capturan: se ignoran las que vengan y se vuelven a
    armar aquí, después de cada artículo que es kit, con precio $0 y la cantidad × la del kit."""
    arts = {a["id"]: a for a in pdb.listar_articulos(eid)}
    colores = {c["nombre"] for c in pdb.listar_catalogo(eid, "color")}
    out = []
    for x in partidas:
        if x.regalo:
            continue
        a = arts.get(x.articulo_id) if x.articulo_id else None
        if x.articulo_id and not a:
            raise HTTPException(status_code=400, detail="Un artículo del pedido ya no existe.")
        desc = _limpio(x.descripcion) or (a or {}).get("nombre")
        if not desc:
            raise HTTPException(status_code=400, detail="A una partida le falta la descripción.")
        color = _limpio(x.color)
        if color and not con_precio and color not in colores:
            raise HTTPException(status_code=400, detail="Color no válido.")
        out.append({"articulo_id": x.articulo_id, "descripcion": desc, "color": color, "cantidad": x.cantidad,
                    "precio_unit": x.precio_unit if con_precio else None, "descuento_pct": (x.descuento_pct or 0) if con_precio else 0,
                    "es_unidad": x.es_unidad if x.es_unidad is not None else (a["es_unidad"] if a else True),
                    "nota": _limpio(x.nota)})
        for k in (a or {}).get("kit") or []:
            out.append({"articulo_id": k["componente_id"], "descripcion": k["nombre"], "color": None,
                        "cantidad": k["cantidad"] * x.cantidad, "precio_unit": 0, "descuento_pct": 0,
                        "es_unidad": k["es_unidad"], "nota": f"Regalo incluido con {a['nombre']}", "regalo": True})
    if not out:
        raise HTTPException(status_code=400, detail="El pedido no tiene artículos.")
    return out


@router.get("/api/pd/pedidos")
def api_pedidos(estado: Optional[str] = None, q: Optional[str] = None, cliente_id: Optional[int] = None,
                u: dict = Depends(cualquiera)):
    eid = u["empresa_id"]
    return {"pedidos": pdb.listar_pedidos(eid, estado, _limpio(q), cliente_id), "contadores": pdb.contar_por_estado(eid)}


class PedidoInternoIn(BaseModel):
    cliente_id: int
    partidas: List[PartidaIn]
    notas_cliente: Optional[str] = Field(default=None, max_length=1500)
    contacto: Optional[str] = Field(default=None, max_length=120)
    telefono: Optional[str] = Field(default=None, max_length=30)
    direccion_entrega: Optional[str] = Field(default=None, max_length=400)


@router.post("/api/pd/pedidos")
def api_crear_pedido_interno(payload: PedidoInternoIn, u: dict = Depends(ventas)):
    """Pedido que llegó por correo o WhatsApp y lo captura Ventas."""
    eid = u["empresa_id"]
    if not pdb.obtener_cliente(eid, payload.cliente_id):
        raise HTTPException(status_code=404, detail="Cliente no encontrado.")
    pid, folio = pdb.crear_pedido(eid, payload.cliente_id, _partidas(eid, payload.partidas, True),
                                  {k: _limpio(getattr(payload, k)) for k in ("notas_cliente", "contacto", "telefono", "direccion_entrega")},
                                  "interno", u["id"], _quien(u))
    return {"id": pid, "folio": folio}


@router.get("/api/pd/pedidos/{pid}")
def api_pedido(pid: int, request: Request, u: dict = Depends(cualquiera)):
    p = _pedido_o_404(u["empresa_id"], pid)
    p["link"] = _link(request, p.pop("cliente_token"))
    if u["rol_pd"] == "produccion":
        p.pop("link", None)
        for x in p["partidas"]:
            x.pop("precio_unit", None); x.pop("importe", None)
        for k in ("subtotal", "iva", "total"):
            p.pop(k, None)
    return p


class CotizacionIn(BaseModel):
    partidas: List[PartidaIn]
    iva_pct: float = Field(default=16, ge=0, le=100)
    tiempo_entrega: Optional[str] = Field(default=None, max_length=200)
    vigencia: Optional[str] = Field(default=None, max_length=200)
    condiciones: Optional[str] = Field(default=None, max_length=2000)
    notas_internas: Optional[str] = Field(default=None, max_length=2000)
    contacto: Optional[str] = Field(default=None, max_length=120)
    telefono: Optional[str] = Field(default=None, max_length=30)
    direccion_entrega: Optional[str] = Field(default=None, max_length=400)


@router.put("/api/pd/pedidos/{pid}/cotizacion")
def api_guardar_cotizacion(pid: int, payload: CotizacionIn, u: dict = Depends(ventas)):
    """Revisar el pedido y convertirlo en cotización. Solo mientras está en «Pedido recibido»: en cuanto cambia
    de estatus ya no se modifica (para corregir, un admin lo regresa un paso)."""
    eid = u["empresa_id"]
    p = _pedido_o_404(eid, pid)
    if p["estado"] != "recibido":
        raise HTTPException(status_code=400, detail=_BLOQUEADO)
    pdb.reemplazar_partidas(pid, _partidas(eid, payload.partidas, True))
    cambios = payload.model_dump(exclude={"partidas"}, exclude_unset=True)
    for k in ("tiempo_entrega", "vigencia", "condiciones", "notas_internas", "contacto", "telefono", "direccion_entrega"):
        if k in cambios:
            cambios[k] = _limpio(cambios[k])
    pdb.actualizar_pedido(eid, pid, cambios)
    return {"ok": True}


@router.post("/api/pd/pedidos/{pid}/enviar-cotizacion")
def api_enviar_cotizacion(pid: int, request: Request, u: dict = Depends(ventas)):
    eid = u["empresa_id"]
    p = _pedido_o_404(eid, pid)
    if p["estado"] != "recibido":
        raise HTTPException(status_code=400, detail=_BLOQUEADO)
    if not p["cotizada"]:
        raise HTTPException(status_code=400, detail="A todas las partidas les falta poner precio.")
    pdb.actualizar_pedido(eid, pid, {"cotizacion_enviada_en": db_ahora()})
    pdb.cambiar_estado(eid, pid, "cotizacion", "Cotización enviada al cliente", u["id"], _quien(u))
    p = _pedido_o_404(eid, pid)
    return {"ok": True, "link": _link(request, p["cliente_token"]), "whatsapp": _texto_estado(p, request, "cotizacion")}


def db_ahora():
    import db
    return db.ahora()


class FirmaIn(BaseModel):
    nombre: str = Field(min_length=2, max_length=120)
    firma_base64: str = Field(min_length=200, max_length=600_000)


def _validar_firma(b64):
    if not b64.startswith("data:image/png;base64,"):
        raise HTTPException(status_code=400, detail="La firma no es válida.")


def _avisar_confirmado(eid, p):
    avisos.avisar_seguro(pdb.ids_con_rol(eid, ("ventas", "admin")), "✍️ Cotización firmada",
                         f"{pedidos_dist_pdf.folio_txt(p)} · {p['cliente']}: ya firmó. Captura las series y NIP para pasarlo a producción.",
                         modulo="pedidos_dist", ref=p["id"])


@router.post("/api/pd/pedidos/{pid}/firmar")
def api_firmar_en_persona(pid: int, payload: FirmaIn, request: Request, u: dict = Depends(ventas)):
    eid = u["empresa_id"]
    p = _pedido_o_404(eid, pid)
    if p["estado"] != "cotizacion" or p["firmada"]:
        raise HTTPException(status_code=400, detail="Primero envía la cotización; o ya estaba firmada.")
    _validar_firma(payload.firma_base64)
    if not pdb.firmar(eid, pid, payload.nombre.strip(), payload.firma_base64, _limitar(request), "persona"):
        raise HTTPException(status_code=409, detail="El pedido ya cambió; recarga.")
    pdb.historial(pid, "confirmado", f"Firmó en persona: {payload.nombre.strip()}", u["id"], _quien(u))
    pdb.armar_unidades(eid, pid)
    return {"ok": True}


@router.get("/api/pd/pedidos/{pid}/cotizacion.pdf")
def api_pdf_cotizacion(pid: int, u: dict = Depends(ventas)):
    p = _pedido_o_404(u["empresa_id"], pid, con_firma=True)
    return _pdf(p, u["empresa_id"])


def _pdf(p, eid):
    pdf = pedidos_dist_pdf.cotizacion(p, pdb.datos_empresa(eid))
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="Cotizacion_{pedidos_dist_pdf.folio_txt(p)}.pdf"'})


class UnidadIn(BaseModel):
    id: int
    serie: Optional[str] = Field(default=None, max_length=60)
    nip: Optional[str] = Field(default=None, max_length=60)


class UnidadesIn(BaseModel):
    unidades: List[UnidadIn]


@router.put("/api/pd/pedidos/{pid}/unidades")
def api_unidades(pid: int, payload: UnidadesIn, request: Request, u: dict = Depends(ventas)):
    """No. de serie y NIP de cada unidad. Con todas completas, un pedido confirmado pasa solo a producción."""
    eid = u["empresa_id"]
    p = _pedido_o_404(eid, pid)
    if p["estado"] in ("recibido", "cotizacion", "cancelado"):
        raise HTTPException(status_code=400, detail="Las series se capturan cuando el cliente ya firmó la cotización.")
    if p["estado"] != "confirmado":
        raise HTTPException(status_code=400, detail=_BLOQUEADO)
    mias = {x["id"] for x in p["unidades"]}
    vistas = set()
    datos = []
    for x in payload.unidades:
        if x.id not in mias:
            raise HTTPException(status_code=400, detail="Unidad no válida.")
        serie, nip = (_limpio(x.serie) or None), (_limpio(x.nip) or None)
        serie = serie.upper() if serie else None
        if serie:
            if serie in vistas:
                raise HTTPException(status_code=400, detail=f"La serie {serie} está repetida en este pedido.")
            vistas.add(serie)
            otro = pdb.serie_en_otro(eid, serie, x.id)
            if otro:
                raise HTTPException(status_code=400, detail=f"La serie {serie} ya está en el pedido PED-{otro['folio']:05d}.")
        datos.append({"id": x.id, "serie": serie, "nip": nip})
    pdb.guardar_unidades(eid, pid, datos)
    p = _pedido_o_404(eid, pid)
    completas = bool(p["unidades"]) and all(x.get("serie") and x.get("nip") for x in p["unidades"])
    r = {"ok": True, "completas": completas, "a_produccion": False}
    if completas and p["estado"] == "confirmado":
        pdb.cambiar_estado(eid, pid, "produccion", "Series y NIP capturados", u["id"], _quien(u))
        _avisar_produccion(eid, p)
        r.update(a_produccion=True, whatsapp=_texto_estado(p, request, "produccion"))
    return r


def _avisar_produccion(eid, p):
    avisos.avisar_seguro(pdb.ids_con_rol(eid, ("produccion",)), "🏭 Pedido a producción",
                         f"{pedidos_dist_pdf.folio_txt(p)} · {p['cliente']}: {sum(x['cantidad'] for x in p['partidas'] if x['es_unidad'])} unidad(es).",
                         modulo="pedidos_dist", ref=p["id"])


class EstadoIn(BaseModel):
    estado: str
    nota: Optional[str] = Field(default=None, max_length=500)
    envio_tipo: Optional[str] = None
    paqueteria: Optional[str] = Field(default=None, max_length=120)
    guia: Optional[str] = Field(default=None, max_length=120)
    rastreo_url: Optional[str] = Field(default=None, max_length=500)
    envio_chofer: Optional[str] = Field(default=None, max_length=120)
    envio_fecha: Optional[str] = None
    envio_notas: Optional[str] = Field(default=None, max_length=500)


_PRODUCCION = ("produccion", "fabricacion", "embalaje", "listo")
_BLOQUEADO = ("El pedido ya cambió de estatus y ya no se puede modificar. "
              "Si hay que corregir algo, un administrador lo regresa un paso («Regresar un paso», con el motivo).")


@router.post("/api/pd/pedidos/{pid}/estado")
def api_estado(pid: int, payload: EstadoIn, request: Request, u: dict = Depends(cualquiera)):
    """Avanza un paso: producción → fabricación → embalaje → listo → enviado → entregado.
    (Confirmado → producción también a mano, si el pedido no lleva unidades con serie.)"""
    eid = u["empresa_id"]
    p = _pedido_o_404(eid, pid)
    actual, nuevo = p["estado"], payload.estado
    orden = pdb.ORDEN_ESTADO
    if actual == "cancelado" or nuevo not in orden or orden[nuevo] != orden.get(actual, -9) + 1 or orden[nuevo] < orden["produccion"]:
        raise HTTPException(status_code=400, detail=f"Del estatus «{pdb.NOMBRE_ESTADO.get(actual)}» no se puede pasar a ese.")
    if u["rol_pd"] == "produccion" and nuevo not in ("fabricacion", "embalaje", "listo"):
        raise HTTPException(status_code=403, detail="Producción mueve fabricación, embalaje y listo para embarcar.")
    if nuevo == "produccion" and p["unidades"] and not all(x.get("serie") and x.get("nip") for x in p["unidades"]):
        raise HTTPException(status_code=400, detail="Faltan No. de serie y NIP de las unidades.")
    nota = _limpio(payload.nota)
    if nuevo == "enviado":
        tipo = payload.envio_tipo
        if tipo not in ("paqueteria", "empresa"):
            raise HTTPException(status_code=400, detail="Elige si se envía por paquetería o con transporte de la empresa.")
        cambios = {"envio_tipo": tipo, "envio_notas": _limpio(payload.envio_notas)}
        if tipo == "paqueteria":
            paq, guia = _limpio(payload.paqueteria), _limpio(payload.guia)
            if not paq or not guia:
                raise HTTPException(status_code=400, detail="Falta la paquetería y el número de guía.")
            cambios.update(paqueteria=paq, guia=guia, rastreo_url=_limpio(payload.rastreo_url), envio_chofer=None)
            nota = nota or f"{paq} · guía {guia}"
        else:
            cambios.update(paqueteria=None, guia=None, rastreo_url=None, envio_chofer=_limpio(payload.envio_chofer))
            nota = nota or "Transporte de la empresa" + (f" · {cambios['envio_chofer']}" if cambios["envio_chofer"] else "")
        if payload.envio_fecha:
            try:
                cambios["envio_fecha"] = date.fromisoformat(payload.envio_fecha[:10]).isoformat()
            except ValueError:
                raise HTTPException(status_code=400, detail="Fecha de envío inválida.")
        pdb.actualizar_pedido(eid, pid, cambios)
    pdb.cambiar_estado(eid, pid, nuevo, nota, u["id"], _quien(u))
    if nuevo == "produccion":
        _avisar_produccion(eid, p)
    p = _pedido_o_404(eid, pid)
    return {"ok": True, "estado": nuevo, "whatsapp": _texto_estado(p, request, nuevo) if u["rol_pd"] != "produccion" else None}


class MotivoIn(BaseModel):
    motivo: str = Field(min_length=3, max_length=500)


@router.post("/api/pd/pedidos/{pid}/cancelar")
def api_cancelar(pid: int, payload: MotivoIn, u: dict = Depends(ventas)):
    eid = u["empresa_id"]
    p = _pedido_o_404(eid, pid)
    if p["estado"] in ("enviado", "entregado", "cancelado"):
        raise HTTPException(status_code=400, detail="Este pedido ya no se puede cancelar.")
    pdb.actualizar_pedido(eid, pid, {"cancelado_motivo": payload.motivo.strip()})
    pdb.cambiar_estado(eid, pid, "cancelado", payload.motivo.strip(), u["id"], _quien(u))
    return {"ok": True}


@router.post("/api/pd/pedidos/{pid}/regresar")
def api_regresar(pid: int, payload: MotivoIn, u: dict = Depends(admin)):
    """Admin: regresa un paso (por un error), o reabre uno cancelado como Pedido recibido."""
    eid = u["empresa_id"]
    p = _pedido_o_404(eid, pid)
    if p["estado"] == "cancelado":
        anterior = "cotizacion" if p.get("cotizacion_enviada_en") and not p["firmada"] else ("confirmado" if p["firmada"] else "recibido")
    else:
        i = pdb.ORDEN_ESTADO[p["estado"]]
        if i == 0 or p["estado"] == "confirmado":
            raise HTTPException(status_code=400, detail="Este estatus no se puede regresar (la firma del cliente se queda).")
        anterior = pdb.ESTADOS[i - 1][0]
    pdb.cambiar_estado(eid, pid, anterior, f"Regresado: {payload.motivo.strip()}", u["id"], _quien(u))
    return {"ok": True, "estado": anterior}


@router.get("/api/pd/series")
def api_series(q: str, u: dict = Depends(cualquiera)):
    if len(q.strip()) < 3:
        return {"unidades": []}
    out = pdb.buscar_serie(u["empresa_id"], q.strip())
    if u["rol_pd"] == "produccion":
        pass
    return {"unidades": out}


# ---------------------------------------------------------------- página interna

@router.get("/pedidos-distribuidor")
def pagina_interna():
    return FileResponse(os.path.join(FRONTEND_DIR, "pedidos_dist.html"))


# ---------------------------------------------------------------- link público del cliente

@router.get("/pedido/{token}")
def pagina_publica(token: str):
    return FileResponse(os.path.join(FRONTEND_DIR, "pedido_cliente.html"))


def _cliente_publico(token):
    c = pdb.cliente_por_token(token)
    if not c or not pdb.modulo_activo(c["empresa_id"]):
        raise HTTPException(status_code=404, detail="Este link ya no es válido. Pide uno nuevo a tu asesor.")
    return c


def _pedido_publico(p):
    mostrar_precios = p["estado"] != "recibido" and p.get("cotizacion_enviada_en")
    return {
        "id": p["id"], "folio": pedidos_dist_pdf.folio_txt(p), "estado": p["estado"],
        "estado_nombre": pdb.NOMBRE_ESTADO.get(p["estado"]), "creado_en": p["creado_en"],
        "partidas": [{"descripcion": x["descripcion"], "color": x.get("color"), "cantidad": x["cantidad"], "nota": x.get("nota"),
                      "regalo": x.get("regalo"),
                      **({"precio_unit": x.get("precio_unit"), "descuento_pct": x.get("descuento_pct"), "importe": x.get("importe")}
                         if mostrar_precios else {})} for x in p["partidas"]],
        **({"subtotal": p["subtotal"], "iva": p["iva"], "iva_pct": p.get("iva_pct"), "total": p["total"],
            "tiempo_entrega": p.get("tiempo_entrega"), "vigencia": p.get("vigencia"), "condiciones": p.get("condiciones")}
           if mostrar_precios else {}),
        "cotizacion": bool(mostrar_precios), "firmada": p["firmada"], "firma_nombre": p.get("firma_nombre"), "firma_en": p.get("firma_en"),
        "series": [{"descripcion": x["descripcion"], "serie": x["serie"]} for x in p["unidades"] if x.get("serie")],
        "envio": ({"tipo": p.get("envio_tipo"), "paqueteria": p.get("paqueteria"), "guia": p.get("guia"),
                   "rastreo_url": p.get("rastreo_url"), "fecha": p.get("envio_fecha")} if p["estado"] in ("enviado", "entregado") else None),
        "notas_cliente": p.get("notas_cliente"), "cancelado_motivo": p.get("cancelado_motivo") if p["estado"] == "cancelado" else None,
        "historial": [{"estado": h["estado"], "nombre": pdb.NOMBRE_ESTADO.get(h["estado"]), "en": h["en"]}
                      for h in p["historial"] if h.get("estado")],
    }


@router.get("/api/publico/pedido/{token}")
def api_publico(token: str, request: Request):
    _limitar(request)
    c = _cliente_publico(token)
    eid = c["empresa_id"]
    emp = pdb.datos_empresa(eid)
    pedidos = [_pedido_publico(pdb.obtener_pedido(eid, x["id"])) for x in pdb.pedidos_de_cliente(c["id"])[:30]]
    return {"empresa": emp.get("nombre"), "color": emp.get("color_acento"), "tiene_logo": bool(emp.get("logo_base64")),
            "cliente": {"nombre": c["nombre"], "contacto": c.get("contacto"), "telefono": c.get("telefono"),
                        "direccion": c.get("direccion"), "tipo": c["tipo"]},
            "estados": [{"clave": k, "nombre": n} for k, n in pdb.ESTADOS],
            "articulos": [{"id": a["id"], "nombre": a["nombre"], "descripcion": a.get("descripcion"), "es_unidad": a["es_unidad"],
                           "kit": [{"nombre": k["nombre"], "cantidad": k["cantidad"]} for k in a["kit"]]}
                          for a in pdb.listar_articulos(eid, solo_activos=True)],
            "colores": [x["nombre"] for x in pdb.listar_catalogo(eid, "color", solo_activos=True)],
            "pedidos": pedidos}


@router.get("/api/publico/pedido/{token}/logo")
def api_publico_logo(token: str):
    import base64
    c = _cliente_publico(token)
    datos = pdb.datos_empresa(c["empresa_id"]).get("logo_base64")
    if not datos:
        raise HTTPException(status_code=404, detail="Sin logo")
    tipo = "image/png"
    if datos.startswith("data:"):
        tipo = datos[5:datos.index(";")] if ";" in datos else tipo
        datos = datos.split(",", 1)[1]
    return Response(content=base64.b64decode(datos), media_type=tipo, headers={"Cache-Control": "max-age=3600"})


class PedidoPublicoIn(BaseModel):
    partidas: List[PartidaIn]
    notas: Optional[str] = Field(default=None, max_length=1500)
    contacto: Optional[str] = Field(default=None, max_length=120)
    telefono: Optional[str] = Field(default=None, max_length=30)
    direccion_entrega: Optional[str] = Field(default=None, max_length=400)


@router.post("/api/publico/pedido/{token}")
def api_publico_crear(token: str, payload: PedidoPublicoIn, request: Request):
    _limitar(request, maximo=8)
    c = _cliente_publico(token)
    eid = c["empresa_id"]
    for x in payload.partidas:
        if not x.articulo_id:
            raise HTTPException(status_code=400, detail="Elige los artículos del catálogo.")
        x.precio_unit = None
    if len(payload.partidas) > 40:
        raise HTTPException(status_code=400, detail="Son demasiadas partidas en un pedido.")
    pid, folio = pdb.crear_pedido(eid, c["id"], _partidas(eid, payload.partidas, False),
                                  {"notas_cliente": _limpio(payload.notas), "contacto": _limpio(payload.contacto) or c.get("contacto"),
                                   "telefono": _limpio(payload.telefono) or c.get("telefono"),
                                   "direccion_entrega": _limpio(payload.direccion_entrega) or c.get("direccion")}, "link",
                                  None, c["nombre"])
    avisos.avisar_seguro(pdb.ids_con_rol(eid, ("ventas", "admin")), "🧾 Nuevo pedido de distribuidor",
                         f"PED-{folio:05d} · {c['nombre']}", modulo="pedidos_dist", ref=pid)
    return {"ok": True, "folio": f"PED-{folio:05d}"}


def _pedido_de_token(token, pid, con_firma=False):
    c = _cliente_publico(token)
    p = pdb.obtener_pedido(c["empresa_id"], pid, con_firma)
    if not p or p["cliente_id"] != c["id"]:
        raise HTTPException(status_code=404, detail="Pedido no encontrado.")
    return c, p


@router.get("/api/publico/pedido/{token}/{pid}/cotizacion.pdf")
def api_publico_pdf(token: str, pid: int, request: Request):
    _limitar(request)
    c, p = _pedido_de_token(token, pid, con_firma=True)
    if not p.get("cotizacion_enviada_en") or p["estado"] == "recibido":
        raise HTTPException(status_code=404, detail="La cotización todavía no está lista.")
    return _pdf(p, c["empresa_id"])


@router.post("/api/publico/pedido/{token}/{pid}/firmar")
def api_publico_firmar(token: str, pid: int, payload: FirmaIn, request: Request):
    ip = _limitar(request, maximo=10)
    c, p = _pedido_de_token(token, pid)
    if p["estado"] != "cotizacion" or p["firmada"]:
        raise HTTPException(status_code=400, detail="Esta cotización ya no se puede firmar.")
    _validar_firma(payload.firma_base64)
    if not pdb.firmar(c["empresa_id"], pid, payload.nombre.strip(), payload.firma_base64, ip, "link"):
        raise HTTPException(status_code=409, detail="La cotización ya cambió; recarga la página.")
    pdb.historial(pid, "confirmado", f"Firmó en el link: {payload.nombre.strip()}", None, c["nombre"])
    pdb.armar_unidades(c["empresa_id"], pid)
    _avisar_confirmado(c["empresa_id"], p)
    return {"ok": True}
