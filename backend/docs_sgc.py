"""Documentos SGC (dic 2026, pedido de David para Mark·Inc): la documentación del sistema de gestión (ISO)
en la nube, por carpetas, con permisos por departamento o persona, versiones y bitácora.

- Mejora Continua (los administradores del módulo) crea las carpetas y da permiso de lectura o escritura a
  departamentos o personas. El permiso de una carpeta vale para todo lo que tiene adentro.
- Quien tiene escritura sube documentos y sube versiones nuevas. Renombrar, mover, borrar (a la papelera),
  ver el historial de versiones y regresar a una versión anterior es solo para los administradores.
- Se guardan TODAS las versiones de cada documento (ISO 7.5.3). La bitácora registra quién vio, bajó,
  subió, cambió, movió o borró cada documento, desde la web o desde Windows, con fecha e IP.
- Windows: cada persona genera su "clave de unidad" y conecta la carpeta como unidad de red (WebDAV) en
  https://<dominio>/dav con su usuario de tickets y esa clave. Ve solo las carpetas que tiene permitidas.
  Los archivos temporales que Office crea al guardar no se muestran ni hacen versiones.

Los administradores de la empresa entran como administradores del módulo mientras nadie más lo sea, para
poder configurarlo la primera vez. El módulo se prende por empresa (Superadmin).
"""
import base64
import email.utils
import hashlib
import io
import mimetypes
import re
import os
import secrets
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import quote, unquote, urlparse
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

import auth
import docs_sgc_db as ddb

router = APIRouter()
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
MAX_BYTES = 100 * 1024 * 1024
DAV = "/dav"


# ---------------------------------------------------------------- almacenamiento (R2 privado o la base)

def _r2():
    try:
        import r2
        if r2.configurado():
            return r2
    except Exception:
        pass
    return None


def _bucket(r2mod):
    return os.environ.get("R2_DOCS_BUCKET") or r2mod.R2_BUCKET_NAME


def guardar_contenido(empresa_id, nombre, fobj, tamano):
    """fobj = archivo ya leído hasta el final o bytes. Regresa (r2_key, bytes_o_None, sha256, tipo)."""
    tipo = mimetypes.guess_type(nombre or "")[0] or "application/octet-stream"
    if isinstance(fobj, (bytes, bytearray)):
        datos = bytes(fobj)
        sha = hashlib.sha256(datos).hexdigest()
        fobj = io.BytesIO(datos)
    else:
        fobj.seek(0)
        h = hashlib.sha256()
        for trozo in iter(lambda: fobj.read(1024 * 1024), b""):
            h.update(trozo)
        sha = h.hexdigest()
        fobj.seek(0)
        datos = None
    r2mod = _r2()
    if r2mod:
        key = f"docs_sgc/empresa_{empresa_id}/{uuid.uuid4().hex}"
        r2mod._cliente().upload_fileobj(fobj, _bucket(r2mod), key, ExtraArgs={"ContentType": tipo})
        return key, None, sha, tipo
    if tamano > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Sin Cloudflare R2 configurado, el máximo por archivo es 25 MB.")
    if datos is None:
        datos = fobj.read()
    return None, datos, sha, tipo


def leer_contenido(v):
    """Iterador de bytes de una versión."""
    if v.get("r2_key"):
        r2mod = _r2()
        if not r2mod:
            raise HTTPException(status_code=503, detail="El almacenamiento de archivos (R2) no está configurado.")
        obj = r2mod._cliente().get_object(Bucket=_bucket(r2mod), Key=v["r2_key"])
        cuerpo = obj["Body"]
        return iter(lambda: cuerpo.read(1024 * 256), b"")
    datos = bytes(v.get("contenido") or b"")
    return iter([datos])


# ---------------------------------------------------------------- permisos

def _ip(request):
    return (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "") or "").split(",")[0].strip()


class Contexto:
    """Qué puede hacer un usuario en cada carpeta (permiso heredado de las carpetas de arriba)."""

    def __init__(self, u, es_admin):
        self.u = u
        self.eid = u["empresa_id"]
        self.admin = es_admin
        self.carpetas = {c["id"]: c for c in ddb.carpetas(self.eid)}
        self.hijos = {}
        for c in self.carpetas.values():
            self.hijos.setdefault(c["parent_id"], []).append(c)
        depto = ddb.normal(u.get("departamento"))
        self.propio = {}
        self.con_descarga = set()     # carpetas donde algún permiso suyo deja descargar
        for p in ddb.permisos(self.eid):
            if (p["tipo"] == "usuario" and p["usuario_id"] == u["id"]) or (p["tipo"] == "depto" and depto and p["depto"] == depto):
                n = ddb.NIVELES.get(p["nivel"], 0)
                self.propio[p["carpeta_id"]] = max(self.propio.get(p["carpeta_id"], 0), n)
                if p.get("descarga", True) is not False:
                    self.con_descarga.add(p["carpeta_id"])
        self._nivel = {}

    def cadena(self, cid):
        out, vistos = [], set()
        while cid and cid in self.carpetas and cid not in vistos:
            vistos.add(cid)
            out.append(self.carpetas[cid])
            cid = self.carpetas[cid]["parent_id"]
        return list(reversed(out))

    def nivel(self, cid):
        """0 = nada, 1 = leer, 2 = escribir."""
        if cid not in self.carpetas:
            return 0
        if self.admin:
            return 2
        if cid not in self._nivel:
            self._nivel[cid] = max([self.propio.get(c["id"], 0) for c in self.cadena(cid)] or [0])
        return self._nivel[cid]

    def puede_descargar(self, cid):
        """Administradores siempre. Los demás, si alguno de sus permisos (de esta carpeta o de las de arriba)
        tiene "Puede descargar". Si no, solo consultan en el visor con marca de agua."""
        if self.admin:
            return True
        return any(c["id"] in self.con_descarga for c in self.cadena(cid))

    def de_paso(self, cid):
        """Sin permiso propio, pero con permiso en alguna subcarpeta: se ve para poder llegar a ella."""
        for h in self.hijos.get(cid, []):
            if self.nivel(h["id"]) or self.de_paso(h["id"]):
                return True
        return False

    def visible(self, cid):
        return bool(self.nivel(cid)) or self.de_paso(cid)

    def ruta(self, cid):
        return "/".join(c["nombre"] for c in self.cadena(cid))

    def hijas_visibles(self, cid):
        return sorted([c for c in self.hijos.get(cid, []) if self.visible(c["id"])], key=lambda c: c["nombre"].lower())

    def tiene_algo(self):
        return self.admin or bool(self.propio)


ver_calendario = None   # app.py pone aquí quién puede ver el Calendario SGC (acceso a Proyectos)


# Administradores fijos del módulo (además de los que agregue Mejora Continua): no se pueden quitar.
# Por default sysdba (Sistemas). Se cambia con DOCS_SGC_ADMINS_FIJOS="usuario1,usuario2".
def admins_fijos():
    return {x.strip().lower() for x in (os.getenv("DOCS_SGC_ADMINS_FIJOS") or "sysdba").split(",") if x.strip()}


def es_admin_fijo(u):
    return u.get("rol") == "admin" and (u.get("username") or "").strip().lower() in admins_fijos()


def es_admin(u):
    eid = u["empresa_id"]
    if es_admin_fijo(u) or ddb.es_admin_modulo(eid, u["id"]):
        return True
    return u.get("rol") == "admin" and not ddb.hay_admin_modulo(eid)


def _quien(u):
    return (u or {}).get("nombre_completo") or (u or {}).get("nombre") or (u or {}).get("username")


def _datos_usuario(token_user):
    if token_user.get("es_depto"):          # equipo de un departamento (clave de unidad del área)
        return dict(token_user)
    x = ddb.usuario(token_user["id"]) or {}
    return {**token_user, **{k: v for k, v in x.items() if v is not None}}


def contexto_de(token_user):
    eid = token_user.get("empresa_id")
    if not eid or token_user.get("rol") in ("superadmin", "master") or not ddb.modulo_activo(eid):
        return None
    u = _datos_usuario(token_user)
    ctx = Contexto(u, es_admin(u))
    return ctx if ctx.tiene_algo() else None


def tiene_acceso(token_user):
    """Ve el botón Documentos SGC: tiene carpetas, o al menos puede ver el Calendario SGC (que vive ahí)."""
    try:
        if contexto_de(token_user):
            return True
        eid = token_user.get("empresa_id")
        return bool(eid and token_user.get("rol") not in ("superadmin", "master") and ddb.modulo_activo(eid)
                    and _puede_calendario(token_user))
    except Exception:
        return False


def modulo_activo(empresa_id):
    try:
        return bool(empresa_id and ddb.modulo_activo(empresa_id))
    except Exception:
        return False


def _ctx(usuario: dict = Depends(auth.get_current_user)):
    ctx = contexto_de(usuario)
    if not ctx:
        raise HTTPException(status_code=403, detail="No tienes acceso a Documentos SGC.")
    return ctx


def _ctx_admin(ctx: Contexto = Depends(_ctx)):
    if not ctx.admin:
        raise HTTPException(status_code=403, detail="Solo Mejora Continua (administradores del módulo).")
    return ctx


def _nombre_valido(nombre):
    n = (nombre or "").strip().strip(".")
    if not n or any(c in n for c in '\\/:*?"<>|') or len(n) > 180:
        raise HTTPException(status_code=400, detail='Nombre no válido (no uses \\ / : * ? " < > |).')
    return n


def _ocupado(ctx, parent_id, nombre, excepto_carpeta=None, excepto_archivo=None):
    for c in ctx.hijos.get(parent_id, []):
        if c["nombre"].lower() == nombre.lower() and c["id"] != excepto_carpeta:
            return True
    if parent_id:
        a = ddb.archivo_por_nombre(ctx.eid, parent_id, nombre)
        if a and a["id"] != excepto_archivo and not a["temporal"]:
            return True
    return False


def _arch_json(a, ctx):
    a = ddb.limpia(a)
    return {"id": a["id"], "nombre": a["nombre"], "carpeta_id": a["carpeta_id"], "version": a.get("version"),
            "tamano": a.get("tamano") or 0, "tipo": a.get("tipo"), "actualizado_en": a.get("version_en") or a.get("actualizado_en"),
            "actualizado_por": a.get("version_por_nombre"), "creado_en": a.get("creado_en"), "creado_por": a.get("creado_por_nombre"),
            "ruta": ctx.ruta(a["carpeta_id"]) + "/" + a["nombre"], "descarga": ctx.puede_descargar(a["carpeta_id"]),
            "vista": tipo_vista(a["nombre"])}


def tipo_vista(nombre):
    """Qué se puede ver en el visor (sin descargar): pdf, imagen o nada."""
    n = (nombre or "").lower()
    if n.endswith(".pdf"):
        return "pdf"
    if re.search(r"\.(jpe?g|png|gif|webp|bmp)$", n):
        return "imagen"
    return None


# ---------------------------------------------------------------- superadmin

def _requiere_superadmin(usuario: dict = Depends(auth.get_current_user)):
    if usuario.get("rol") != "superadmin":
        raise HTTPException(status_code=403, detail="Solo el superadministrador.")
    return usuario


class ModuloIn(BaseModel):
    activo: bool


@router.get("/api/empresas/{empresa_id}/docs-sgc")
def api_modulo_estado(empresa_id: int, _: dict = Depends(_requiere_superadmin)):
    return {"activo": ddb.modulo_activo(empresa_id)}


@router.patch("/api/empresas/{empresa_id}/docs-sgc")
def api_modulo_poner(empresa_id: int, payload: ModuloIn, _: dict = Depends(_requiere_superadmin)):
    ddb.poner_modulo(empresa_id, payload.activo)
    return {"activo": ddb.modulo_activo(empresa_id)}


# ---------------------------------------------------------------- página y meta

@router.get("/documentos-sgc")
def pagina():
    return FileResponse(os.path.join(FRONTEND_DIR, "docs_sgc.html"))


def _base(request):
    b = os.getenv("APP_BASE_URL_PUBLICA") or os.getenv("APP_BASE_URL")
    if b:
        return b.rstrip("/")
    return f"{request.headers.get('x-forwarded-proto', request.url.scheme)}://{request.headers.get('host', request.url.netloc)}"


@router.get("/api/docs/meta")
def api_meta(request: Request, usuario: dict = Depends(auth.get_current_user)):
    ctx = contexto_de(usuario)
    if not ctx:
        if tiene_acceso(usuario):      # sin carpetas, pero sí el Calendario SGC
            u = _datos_usuario(usuario)
            return {"solo_calendario": True, "calendario_sgc": True, "admin": False,
                    "usuario": {"id": u["id"], "nombre": u.get("nombre_completo"), "username": u.get("username"),
                                "departamento": u.get("departamento")}}
        raise HTTPException(status_code=403, detail="No tienes acceso a Documentos SGC.")
    clave = ddb.clave_de(ctx.u["id"])
    r2_ok = bool(_r2())
    out = {"admin": ctx.admin, "usuario": {"id": ctx.u["id"], "nombre": ctx.u.get("nombre_completo"), "username": ctx.u.get("username"),
                                            "departamento": ctx.u.get("departamento")},
           "dav_url": _base(request) + DAV, "clave": ddb.limpia(clave and {"creada_en": clave["creada_en"], "ultimo_uso": clave["ultimo_uso"]}),
           "almacen": "r2" if r2_ok else "base", "max_mb": 100 if r2_ok else 25,
           "bootstrap": ctx.admin and not es_admin_fijo(ctx.u) and not ddb.hay_admin_modulo(ctx.eid),
           "admin_fijo": es_admin_fijo(ctx.u),
           "calendario_sgc": _puede_calendario(ctx.u)}
    if ctx.admin:
        out["uso"] = ddb.uso(ctx.eid)
    return out


def es_admin_de(token_user):
    """¿Es administrador de Documentos SGC (sysdba o Mejora Continua)? Solo si la empresa tiene el módulo."""
    try:
        eid = token_user.get("empresa_id")
        if not eid or token_user.get("rol") in ("superadmin", "master") or not ddb.modulo_activo(eid):
            return False
        return es_admin(_datos_usuario(token_user))
    except Exception:
        return False


def _puede_calendario(u):
    """El Calendario SGC es solo para los administradores del módulo (y necesitan acceso a Proyectos)."""
    try:
        return es_admin_de(u) and (bool(ver_calendario(u)) if ver_calendario else True)
    except Exception:
        return False


def puede_calendario(u):
    return _puede_calendario(u)


@router.get("/api/docs/arbol")
def api_arbol(ctx: Contexto = Depends(_ctx)):
    def nodo(c):
        return {"id": c["id"], "nombre": c["nombre"], "descripcion": c.get("descripcion"), "nivel": ctx.nivel(c["id"]),
                "hijos": [nodo(h) for h in ctx.hijas_visibles(c["id"])]}
    return {"carpetas": [nodo(c) for c in ctx.hijas_visibles(None)]}


@router.get("/api/docs/carpetas/{cid}")
def api_carpeta(cid: int, ctx: Contexto = Depends(_ctx)):
    if not ctx.visible(cid):
        raise HTTPException(status_code=404, detail="Carpeta no encontrada.")
    nivel = ctx.nivel(cid)
    c = ctx.carpetas[cid]
    out = {"id": cid, "nombre": c["nombre"], "descripcion": c.get("descripcion"), "nivel": nivel, "descarga": ctx.puede_descargar(cid),
           "camino": [{"id": x["id"], "nombre": x["nombre"]} for x in ctx.cadena(cid)],
           "subcarpetas": [{"id": h["id"], "nombre": h["nombre"], "nivel": ctx.nivel(h["id"])} for h in ctx.hijas_visibles(cid)],
           "archivos": [_arch_json(a, ctx) for a in ddb.archivos_de(ctx.eid, cid)] if nivel else []}
    if ctx.admin:
        out["permisos"] = [{"tipo": p["tipo"], "depto": p.get("depto_nombre"), "usuario_id": p.get("usuario_id"),
                            "usuario_nombre": p.get("usuario_nombre"), "nivel": p["nivel"], "descarga": p.get("descarga", True) is not False}
                           for p in ddb.permisos(ctx.eid) if p["carpeta_id"] == cid]
        heredados = []
        for x in ctx.cadena(cid)[:-1]:
            for p in ddb.permisos(ctx.eid):
                if p["carpeta_id"] == x["id"]:
                    heredados.append({"desde": x["nombre"], "tipo": p["tipo"], "depto": p.get("depto_nombre"),
                                      "usuario_nombre": p.get("usuario_nombre"), "nivel": p["nivel"],
                                      "descarga": p.get("descarga", True) is not False})
        out["heredados"] = heredados
    return out


@router.get("/api/docs/buscar")
def api_buscar(q: str, ctx: Contexto = Depends(_ctx)):
    q = (q or "").strip()
    if len(q) < 2:
        return {"archivos": []}
    return {"archivos": [_arch_json(a, ctx) for a in ddb.buscar_archivos(ctx.eid, q) if ctx.nivel(a["carpeta_id"])][:100]}


# ---------------------------------------------------------------- carpetas (solo administradores)

class CarpetaIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=180)
    parent_id: Optional[int] = None
    descripcion: Optional[str] = Field(default=None, max_length=500)


class CarpetaPatch(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=180)
    parent_id: Optional[int] = None
    mover: bool = False
    descripcion: Optional[str] = Field(default=None, max_length=500)


@router.post("/api/docs/carpetas")
def api_crear_carpeta(payload: CarpetaIn, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    nombre = _nombre_valido(payload.nombre)
    if payload.parent_id and payload.parent_id not in ctx.carpetas:
        raise HTTPException(status_code=404, detail="La carpeta de arriba no existe.")
    if _ocupado(ctx, payload.parent_id, nombre):
        raise HTTPException(status_code=409, detail="Ya hay algo con ese nombre ahí.")
    c = ddb.crear_carpeta(ctx.eid, payload.parent_id, nombre, ctx.u["id"], (payload.descripcion or "").strip() or None)
    ruta = (ctx.ruta(payload.parent_id) + "/" if payload.parent_id else "") + nombre
    ddb.registrar(ctx.eid, ctx.u, "crear_carpeta", carpeta_id=c["id"], ruta=ruta, ip=_ip(request))
    return {"id": c["id"]}


@router.patch("/api/docs/carpetas/{cid}")
def api_editar_carpeta(cid: int, payload: CarpetaPatch, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    if cid not in ctx.carpetas:
        raise HTTPException(status_code=404, detail="Carpeta no encontrada.")
    c = ctx.carpetas[cid]
    antes = ctx.ruta(cid)
    if payload.mover:
        destino = payload.parent_id
        if destino and (destino not in ctx.carpetas or cid in [x["id"] for x in ctx.cadena(destino)]):
            raise HTTPException(status_code=400, detail="No se puede mover una carpeta dentro de sí misma.")
        if _ocupado(ctx, destino, c["nombre"], excepto_carpeta=cid):
            raise HTTPException(status_code=409, detail="Ya hay algo con ese nombre en el destino.")
        ddb.mover_carpeta(cid, destino)
        ddb.registrar(ctx.eid, ctx.u, "mover_carpeta", carpeta_id=cid, ruta=antes,
                      detalle="a " + (ctx.ruta(destino) if destino else "(inicio)"), ip=_ip(request))
    if payload.nombre is not None or payload.descripcion is not None:
        nombre = _nombre_valido(payload.nombre) if payload.nombre is not None else c["nombre"]
        if nombre.lower() != c["nombre"].lower() and _ocupado(ctx, c["parent_id"], nombre, excepto_carpeta=cid):
            raise HTTPException(status_code=409, detail="Ya hay algo con ese nombre ahí.")
        ddb.renombrar_carpeta(cid, nombre, (payload.descripcion or "").strip() or None, payload.descripcion is not None)
        if nombre != c["nombre"]:
            ddb.registrar(ctx.eid, ctx.u, "renombrar_carpeta", carpeta_id=cid, ruta=antes, detalle=f"→ {nombre}", ip=_ip(request))
    return {"ok": True}


@router.delete("/api/docs/carpetas/{cid}")
def api_borrar_carpeta(cid: int, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    if cid not in ctx.carpetas:
        raise HTTPException(status_code=404, detail="Carpeta no encontrada.")
    ddb.eliminar_carpeta(cid, ctx.u["id"])
    ddb.registrar(ctx.eid, ctx.u, "eliminar_carpeta", carpeta_id=cid, ruta=ctx.ruta(cid), ip=_ip(request))
    return {"ok": True}


class PermisoIn(BaseModel):
    tipo: str = Field(pattern="^(depto|usuario)$")
    depto: Optional[str] = None
    usuario_id: Optional[int] = None
    nivel: str = Field(pattern="^(leer|escribir)$")
    descarga: bool = True


class PermisosIn(BaseModel):
    permisos: List[PermisoIn] = []


@router.put("/api/docs/carpetas/{cid}/permisos")
def api_permisos(cid: int, payload: PermisosIn, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    if cid not in ctx.carpetas:
        raise HTTPException(status_code=404, detail="Carpeta no encontrada.")
    lista, vistos = [], set()
    usuarios = {u["id"]: u for u in ddb.listar_usuarios(ctx.eid)}
    for p in payload.permisos:
        if p.tipo == "depto":
            if not (p.depto or "").strip():
                continue
            k = ("d", ddb.normal(p.depto))
        else:
            if p.usuario_id not in usuarios:
                raise HTTPException(status_code=400, detail="Ese usuario no es de la empresa.")
            k = ("u", p.usuario_id)
        if k in vistos:
            continue
        vistos.add(k)
        lista.append(p.model_dump())
    ddb.guardar_permisos(cid, lista, ctx.u["id"])
    resumen = "; ".join((x["depto"] if x["tipo"] == "depto" else usuarios[x["usuario_id"]]["nombre_completo"])
                        + (" (escritura)" if x["nivel"] == "escribir" else " (lectura)") + ("" if x.get("descarga", True) else " sin descarga")
                        for x in lista) or "sin permisos"
    ddb.registrar(ctx.eid, ctx.u, "permisos", carpeta_id=cid, ruta=ctx.ruta(cid), detalle=resumen[:1500], ip=_ip(request))
    return {"ok": True}


# ---------------------------------------------------------------- archivos

async def _subir(ctx, request, carpeta_id, upload: UploadFile, comentario, archivo_id=None):
    if ctx.nivel(carpeta_id) < 2:
        raise HTTPException(status_code=403, detail="Solo tienes permiso de lectura en esta carpeta.")
    nombre = _nombre_valido(os.path.basename((upload.filename or "").replace("\\", "/")))
    upload.file.seek(0, 2)
    tam = upload.file.tell()
    upload.file.seek(0)
    if tam > MAX_BYTES:
        raise HTTPException(status_code=413, detail="El archivo pasa de 100 MB.")
    if archivo_id:
        a = ddb.archivo(ctx.eid, archivo_id)
        if not a or a["eliminado_en"] or a["carpeta_id"] != carpeta_id:
            raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    else:
        a = ddb.archivo_por_nombre(ctx.eid, carpeta_id, nombre)
        if not a and any(c["nombre"].lower() == nombre.lower() for c in ctx.hijos.get(carpeta_id, [])):
            raise HTTPException(status_code=409, detail="Hay una carpeta con ese nombre.")
    key, datos, sha, tipo = await run_in_threadpool(guardar_contenido, ctx.eid, nombre, upload.file, tam)
    nuevo = not a or a["temporal"]
    if not a:
        a = ddb.crear_archivo(ctx.eid, carpeta_id, nombre, ctx.u["id"])
    elif a["temporal"]:
        ddb.renombrar_archivo(a["id"], a["nombre"], temporal=False)
    v = ddb.agregar_version(a["id"], tam, tipo, sha, key, datos, ctx.u["id"], "web", (comentario or "").strip() or None, nombre=_quien(ctx.u))
    ddb.registrar(ctx.eid, ctx.u, "subir" if nuevo else "nueva_version", carpeta_id=carpeta_id, archivo_id=a["id"],
                  version=v["version"], ruta=ctx.ruta(carpeta_id) + "/" + a["nombre"], detalle=(comentario or "").strip() or None,
                  ip=_ip(request))
    return {"id": a["id"], "version": v["version"], "nuevo": nuevo}


@router.post("/api/docs/archivos")
async def api_subir(request: Request, carpeta_id: int = Form(...), archivo: UploadFile = File(...),
                    comentario: Optional[str] = Form(None), ctx: Contexto = Depends(_ctx)):
    if not ctx.visible(carpeta_id):
        raise HTTPException(status_code=404, detail="Carpeta no encontrada.")
    return await _subir(ctx, request, carpeta_id, archivo, comentario)


@router.post("/api/docs/archivos/{aid}/version")
async def api_nueva_version(aid: int, request: Request, archivo: UploadFile = File(...), comentario: Optional[str] = Form(None),
                            ctx: Contexto = Depends(_ctx)):
    a = ddb.archivo(ctx.eid, aid)
    if not a or a["eliminado_en"] or not ctx.nivel(a["carpeta_id"]):
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    archivo.filename = a["nombre"]
    return await _subir(ctx, request, a["carpeta_id"], archivo, comentario, archivo_id=aid)


def _entregar(ctx, request, a, num=None, inline=False, origen="web"):
    v = ddb.version(a["id"], num)
    if not v:
        raise HTTPException(status_code=404, detail="Ese documento no tiene contenido.")
    if not ddb.descarga_reciente(ctx.eid, ctx.u["id"], a["id"], origen, nombre=_quien(ctx.u)) or num:
        ddb.registrar(ctx.eid, ctx.u, "ver" if inline else "descargar", carpeta_id=a["carpeta_id"], archivo_id=a["id"],
                      version=v["version"], ruta=ctx.ruta(a["carpeta_id"]) + "/" + a["nombre"],
                      detalle=f"versión {v['version']}" if num else None, origen=origen, ip=_ip(request))
    nombre = a["nombre"]
    disp = "inline" if inline else "attachment"
    cab = {"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(nombre)}", "Content-Length": str(v["tamano"] or 0),
           "Cache-Control": "private, no-store"}
    return StreamingResponse(leer_contenido(v), media_type=v.get("tipo") or "application/octet-stream", headers=cab)


@router.get("/api/docs/archivos/{aid}/contenido")
def api_descargar(aid: int, request: Request, version: Optional[int] = None, ver: bool = False, ctx: Contexto = Depends(_ctx)):
    a = ddb.archivo(ctx.eid, aid)
    if not a or (a["eliminado_en"] and not ctx.admin) or not ctx.nivel(a["carpeta_id"]):
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    if version and not ctx.admin:
        raise HTTPException(status_code=403, detail="Las versiones anteriores solo las ve Mejora Continua.")
    if not ctx.puede_descargar(a["carpeta_id"]):
        raise HTTPException(status_code=403, detail="Este documento es solo de consulta: se ve en el visor, no se puede descargar.")
    return _entregar(ctx, request, a, version, inline=ver)


# ---------------------------------------------------------------- visor (consulta sin descargar)
# Las páginas del PDF (o la imagen) se mandan como imágenes con marca de agua de quién las consulta.
# El documento original nunca sale del servidor. (Una captura de pantalla no se puede evitar.)

_VISOR_CACHE = {}          # version_id -> (expira, [bytes de páginas renderizadas]) — 10 min
_VISOR_LOCK = threading.Lock()
VISOR_MAX_PAGINAS = 300


def _bytes_version(v):
    return b"".join(leer_contenido(v))


def _paginas_pdf(v):
    ahora = time.time()
    with _VISOR_LOCK:
        for k in [k for k, (exp, _) in _VISOR_CACHE.items() if exp < ahora]:
            _VISOR_CACHE.pop(k, None)
        x = _VISOR_CACHE.get(v["id"])
        if x:
            return x[1]
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(_bytes_version(v))
    paginas = []
    try:
        for i in range(min(len(pdf), VISOR_MAX_PAGINAS)):
            img = pdf[i].render(scale=1.7).to_pil().convert("RGB")
            paginas.append(img)
    finally:
        pdf.close()
    with _VISOR_LOCK:
        if len(_VISOR_CACHE) > 12:
            _VISOR_CACHE.pop(next(iter(_VISOR_CACHE)))
        _VISOR_CACHE[v["id"]] = (ahora + 600, paginas)
    return paginas


def _imagen_visor(v, nombre):
    from PIL import Image
    if tipo_vista(nombre) == "pdf":
        return _paginas_pdf(v)
    img = Image.open(io.BytesIO(_bytes_version(v)))
    img = img.convert("RGB")
    img.thumbnail((2200, 2200))
    return [img]


def _marca_agua(img, texto):
    from PIL import Image, ImageDraw, ImageFont
    img = img.copy()
    w, h = img.size
    capa = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    tam = max(16, int(min(w, h) / 28))
    try:
        fuente = ImageFont.truetype("DejaVuSans.ttf", tam)
    except Exception:
        try:
            fuente = ImageFont.load_default(size=tam)
        except Exception:
            fuente = ImageFont.load_default()
    d = ImageDraw.Draw(capa)
    paso_x, paso_y = int(tam * len(texto) * 0.62) + tam * 3, tam * 7
    for fila, y in enumerate(range(-h, h * 2, paso_y)):
        for x in range(-w + (fila % 2) * paso_x // 2, w * 2, paso_x):
            d.text((x, y), texto, fill=(200, 30, 45, 46), font=fuente)
    capa = capa.rotate(28, resample=Image.BICUBIC, center=(w / 2, h / 2))
    pie = ImageDraw.Draw(capa)
    pie.rectangle([0, h - tam - 12, w, h], fill=(255, 255, 255, 200))
    pie.text((10, h - tam - 6), texto, fill=(120, 20, 30, 255), font=fuente)
    return Image.alpha_composite(img.convert("RGBA"), capa).convert("RGB")


@router.get("/api/docs/archivos/{aid}/vista")
def api_vista(aid: int, request: Request, ctx: Contexto = Depends(_ctx)):
    """Cuántas páginas tiene para el visor. Registra la consulta en la bitácora."""
    a = ddb.archivo(ctx.eid, aid)
    if not a or a["eliminado_en"] or not ctx.nivel(a["carpeta_id"]):
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    tv = tipo_vista(a["nombre"])
    if not tv:
        raise HTTPException(status_code=415, detail="Este tipo de archivo no se puede ver en el visor. "
                                                    "Para consulta sin descarga, súbanlo en PDF.")
    v = ddb.version(a["id"])
    if not v:
        raise HTTPException(status_code=404, detail="Ese documento no tiene contenido.")
    try:
        n = len(_imagen_visor(v, a["nombre"]))
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"No se pudo preparar el documento para verlo ({e.__class__.__name__}).")
    if not ddb.descarga_reciente(ctx.eid, ctx.u["id"], a["id"], "web", nombre=_quien(ctx.u)):
        ddb.registrar(ctx.eid, ctx.u, "ver", carpeta_id=a["carpeta_id"], archivo_id=a["id"], version=v["version"],
                      ruta=ctx.ruta(a["carpeta_id"]) + "/" + a["nombre"],
                      detalle=None if ctx.puede_descargar(a["carpeta_id"]) else "consulta sin descarga", ip=_ip(request))
    return {"paginas": n, "tipo": tv, "nombre": a["nombre"], "version": v["version"], "descarga": ctx.puede_descargar(a["carpeta_id"])}


@router.get("/api/docs/archivos/{aid}/vista/{pagina}")
def api_vista_pagina(aid: int, pagina: int, ctx: Contexto = Depends(_ctx)):
    a = ddb.archivo(ctx.eid, aid)
    if not a or a["eliminado_en"] or not ctx.nivel(a["carpeta_id"]) or not tipo_vista(a["nombre"]):
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    v = ddb.version(a["id"])
    paginas = _imagen_visor(v, a["nombre"]) if v else []
    if not 1 <= pagina <= len(paginas):
        raise HTTPException(status_code=404, detail="Página no encontrada.")
    try:
        from zoneinfo import ZoneInfo
        ahora = datetime.now(ZoneInfo("America/Mexico_City"))
    except Exception:
        ahora = datetime.now()
    texto = f"Solo consulta · {_quien(ctx.u)} · {ahora.strftime('%d/%m/%Y %H:%M')}"
    img = _marca_agua(paginas[pagina - 1], texto)
    b = io.BytesIO()
    img.save(b, "JPEG", quality=82)
    return Response(content=b.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


class ArchivoPatch(BaseModel):
    nombre: Optional[str] = Field(default=None, max_length=180)
    carpeta_id: Optional[int] = None


@router.patch("/api/docs/archivos/{aid}")
def api_editar_archivo(aid: int, payload: ArchivoPatch, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    a = ddb.archivo(ctx.eid, aid)
    if not a or a["eliminado_en"]:
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    antes = ctx.ruta(a["carpeta_id"]) + "/" + a["nombre"]
    destino = payload.carpeta_id or a["carpeta_id"]
    if destino not in ctx.carpetas:
        raise HTTPException(status_code=404, detail="Carpeta destino no encontrada.")
    nombre = _nombre_valido(payload.nombre) if payload.nombre else a["nombre"]
    if (destino != a["carpeta_id"] or nombre.lower() != a["nombre"].lower()) and _ocupado(ctx, destino, nombre, excepto_archivo=aid):
        raise HTTPException(status_code=409, detail="Ya hay un documento con ese nombre ahí.")
    ddb.mover_archivo(aid, destino, nombre)
    accion = "mover" if destino != a["carpeta_id"] else "renombrar"
    ddb.registrar(ctx.eid, ctx.u, accion, carpeta_id=destino, archivo_id=aid, ruta=antes,
                  detalle="→ " + ctx.ruta(destino) + "/" + nombre, ip=_ip(request))
    return {"ok": True}


@router.delete("/api/docs/archivos/{aid}")
def api_borrar_archivo(aid: int, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    a = ddb.archivo(ctx.eid, aid)
    if not a or a["eliminado_en"]:
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    ddb.eliminar_archivo(aid, ctx.u["id"])
    ddb.registrar(ctx.eid, ctx.u, "eliminar", carpeta_id=a["carpeta_id"], archivo_id=aid,
                  ruta=ctx.ruta(a["carpeta_id"]) + "/" + a["nombre"], ip=_ip(request))
    return {"ok": True}


@router.get("/api/docs/archivos/{aid}/versiones")
def api_versiones(aid: int, ctx: Contexto = Depends(_ctx_admin)):
    a = ddb.archivo(ctx.eid, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    return {"archivo": _arch_json(a, ctx), "versiones": [ddb.limpia(v) for v in ddb.versiones(aid)],
            "movimientos": [ddb.limpia(x) for x in ddb.bitacora(ctx.eid, archivo_id=aid, limite=300)]}


class RestaurarIn(BaseModel):
    version: int


@router.post("/api/docs/archivos/{aid}/restaurar-version")
def api_restaurar_version(aid: int, payload: RestaurarIn, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    a = ddb.archivo(ctx.eid, aid)
    if not a or a["eliminado_en"]:
        raise HTTPException(status_code=404, detail="Archivo no encontrado.")
    v = ddb.copiar_version(aid, aid, ctx.u["id"], "web", f"Se regresó a la versión {payload.version}", num=payload.version, nombre=_quien(ctx.u))
    if not v:
        raise HTTPException(status_code=404, detail="Esa versión no existe.")
    ddb.registrar(ctx.eid, ctx.u, "restaurar_version", carpeta_id=a["carpeta_id"], archivo_id=aid, version=v["version"],
                  ruta=ctx.ruta(a["carpeta_id"]) + "/" + a["nombre"], detalle=f"desde la versión {payload.version}", ip=_ip(request))
    return {"version": v["version"]}


@router.get("/api/docs/papelera")
def api_papelera(ctx: Contexto = Depends(_ctx_admin)):
    arch, carp = ddb.papelera(ctx.eid)
    todas = {c["id"]: c for c in ddb.carpetas(ctx.eid, incluir_eliminadas=True)}

    def ruta(cid):
        out, vistos = [], set()
        while cid and cid in todas and cid not in vistos:
            vistos.add(cid); out.append(todas[cid]["nombre"]); cid = todas[cid]["parent_id"]
        return "/".join(reversed(out))
    return {"archivos": [{**_arch_json(a, ctx), "ruta": ruta(a["carpeta_id"]) + "/" + a["nombre"], "eliminado_en": ddb.limpia(a)["eliminado_en"],
                          "eliminado_por": a.get("eliminado_por_nombre")} for a in arch],
            "carpetas": [{"id": c["id"], "nombre": c["nombre"], "ruta": ruta(c["id"]), "eliminado_en": ddb.limpia(c)["eliminado_en"],
                          "eliminado_por": c.get("eliminado_por_nombre")} for c in carp]}


class PapeleraIn(BaseModel):
    tipo: str = Field(pattern="^(archivo|carpeta)$")
    id: int


@router.post("/api/docs/papelera/restaurar")
def api_restaurar(payload: PapeleraIn, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    if payload.tipo == "carpeta":
        c = ddb.carpeta(ctx.eid, payload.id)
        if not c:
            raise HTTPException(status_code=404, detail="No encontrada.")
        ddb.restaurar_carpeta(c["id"])
        ddb.registrar(ctx.eid, ctx.u, "restaurar_carpeta", carpeta_id=c["id"], ruta=c["nombre"], ip=_ip(request))
    else:
        a = ddb.archivo(ctx.eid, payload.id)
        if not a:
            raise HTTPException(status_code=404, detail="No encontrado.")
        if ddb.archivo_por_nombre(ctx.eid, a["carpeta_id"], a["nombre"]):
            raise HTTPException(status_code=409, detail="Ya hay otro documento con ese nombre en la carpeta; renómbralo primero.")
        ddb.restaurar_archivo(a["id"])
        ddb.registrar(ctx.eid, ctx.u, "restaurar", carpeta_id=a["carpeta_id"], archivo_id=a["id"], ruta=a["nombre"], ip=_ip(request))
    return {"ok": True}


# ---------------------------------------------------------------- bitácora

ACCIONES = {"ver": "Vio", "descargar": "Descargó", "subir": "Subió", "nueva_version": "Subió versión nueva", "renombrar": "Renombró",
            "mover": "Movió", "eliminar": "Mandó a la papelera", "restaurar": "Sacó de la papelera", "restaurar_version": "Regresó a una versión",
            "crear_carpeta": "Creó carpeta", "renombrar_carpeta": "Renombró carpeta", "mover_carpeta": "Movió carpeta",
            "eliminar_carpeta": "Mandó carpeta a la papelera", "restaurar_carpeta": "Sacó carpeta de la papelera", "permisos": "Cambió permisos",
            "copiar": "Copió", "clave_unidad": "Generó su clave de unidad", "conectar_windows": "Se conectó desde Windows",
            "admins": "Cambió administradores", "clave_depto": "Clave de unidad de departamento"}


@router.get("/api/docs/bitacora")
def api_bitacora(desde: Optional[str] = None, hasta: Optional[str] = None, usuario_id: Optional[int] = None, accion: Optional[str] = None,
                 archivo_id: Optional[int] = None, q: Optional[str] = None, ctx: Contexto = Depends(_ctx_admin)):
    filas = ddb.bitacora(ctx.eid, desde, hasta, usuario_id, accion, archivo_id, q, limite=2000)
    return {"acciones": ACCIONES, "movimientos": [{**ddb.limpia(x), "accion_nombre": ACCIONES.get(x["accion"], x["accion"])} for x in filas]}


@router.get("/api/docs/bitacora/excel")
def api_bitacora_excel(desde: Optional[str] = None, hasta: Optional[str] = None, usuario_id: Optional[int] = None,
                       accion: Optional[str] = None, q: Optional[str] = None, ctx: Contexto = Depends(_ctx_admin)):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    filas = ddb.bitacora(ctx.eid, desde, hasta, usuario_id, accion, None, q, limite=20000)
    wb = Workbook()
    ws = wb.active
    ws.title = "Bitácora"
    ws["A1"] = "Documentos SGC · bitácora de movimientos"
    ws["A1"].font = Font(name="Arial", size=14, bold=True)
    ws["A2"] = f"Del {desde or 'inicio'} al {hasta or 'hoy'} · {len(filas)} movimientos · generado {datetime.now():%d/%m/%Y %H:%M}"
    ws["A2"].font = Font(name="Arial", size=9, color="595959")
    cols = ["Fecha y hora", "Persona", "Acción", "Documento o carpeta", "Versión", "Detalle", "Desde", "IP"]
    for i, t in enumerate(cols, 1):
        c = ws.cell(row=4, column=i, value=t)
        c.font = Font(name="Arial", bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="D8192F")
        c.alignment = Alignment(horizontal="center")
    for n, x in enumerate(filas, 5):
        vals = [x["en"], x.get("usuario_nombre"), ACCIONES.get(x["accion"], x["accion"]), x.get("ruta"), x.get("version"),
                x.get("detalle"), "Windows" if x.get("origen") == "windows" else "Web", x.get("ip")]
        for i, val in enumerate(vals, 1):
            c = ws.cell(row=n, column=i, value=val)
            c.font = Font(name="Arial", size=10)
            if i == 1:
                c.number_format = "dd/mm/yyyy hh:mm"
    for i, w in enumerate([18, 30, 24, 60, 9, 40, 10, 16], 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "A5"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(content=buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=bitacora_documentos_sgc.xlsx"})


# ---------------------------------------------------------------- catálogos y administradores

@router.get("/api/docs/catalogos")
def api_catalogos(ctx: Contexto = Depends(_ctx_admin)):
    return {"departamentos": ddb.listar_departamentos(ctx.eid), "usuarios": ddb.listar_usuarios(ctx.eid),
            "admins": ddb.listar_admins(ctx.eid), "fijos": _fijos(ctx.eid)}


def _fijos(eid):
    fijos = admins_fijos()
    return [{"id": u["id"], "nombre_completo": u["nombre_completo"], "username": u.get("username")}
            for u in ddb.listar_usuarios(eid)
            if (u.get("username") or "").strip().lower() in fijos and u.get("rol") == "admin"]


class AdminIn(BaseModel):
    usuario_id: int
    admin: bool


@router.put("/api/docs/admins")
def api_admins(payload: AdminIn, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    usuarios = {u["id"]: u for u in ddb.listar_usuarios(ctx.eid)}
    if payload.usuario_id not in usuarios:
        raise HTTPException(status_code=400, detail="Ese usuario no es de la empresa.")
    actuales = ddb.listar_admins(ctx.eid)
    if payload.admin and not actuales and payload.usuario_id != ctx.u["id"]:
        # El primer administrador lo pone un administrador de la empresa (que entraba "de paso"):
        # se queda también como administrador del módulo, para no perder el control.
        ddb.poner_admin(ctx.eid, ctx.u["id"], True)
    if not payload.admin and len(actuales) == 1 and actuales[0]["id"] == payload.usuario_id:
        raise HTTPException(status_code=400, detail="Tiene que quedar al menos un administrador.")
    ddb.poner_admin(ctx.eid, payload.usuario_id, payload.admin)
    ddb.registrar(ctx.eid, ctx.u, "admins", detalle=("agregó a " if payload.admin else "quitó a ") + usuarios[payload.usuario_id]["nombre_completo"],
                  ip=_ip(request))
    return {"admins": ddb.listar_admins(ctx.eid)}


# ---------------------------------------------------------------- clave de unidad (Windows)

@router.post("/api/docs/clave")
def api_generar_clave(request: Request, ctx: Contexto = Depends(_ctx)):
    alfabeto = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    clave = "-".join("".join(secrets.choice(alfabeto) for _ in range(4)) for _ in range(4))
    ddb.poner_clave(ctx.u["id"], auth.hash_password(clave))
    _AUTH_CACHE.clear()
    ddb.registrar(ctx.eid, ctx.u, "clave_unidad", ip=_ip(request))
    return {"clave": clave, "usuario": ctx.u.get("username"), "dav_url": _base(request) + DAV}


@router.delete("/api/docs/clave")
def api_quitar_clave(ctx: Contexto = Depends(_ctx)):
    ddb.quitar_clave(ctx.u["id"])
    _AUTH_CACHE.clear()
    return {"ok": True}


# Claves de unidad por DEPARTAMENTO (las genera un administrador; Sistemas las instala en los equipos del área).

@router.get("/api/docs/claves-depto")
def api_claves_depto(ctx: Contexto = Depends(_ctx_admin)):
    return {"claves": [ddb.limpia(k) for k in ddb.claves_depto(ctx.eid)], "departamentos": ddb.listar_departamentos(ctx.eid)}


class ClaveDeptoIn(BaseModel):
    depto: str = Field(min_length=1, max_length=120)


@router.post("/api/docs/claves-depto")
def api_generar_clave_depto(payload: ClaveDeptoIn, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    deptos = {d["clave"]: d["nombre"] for d in ddb.listar_departamentos(ctx.eid)}
    nombre = deptos.get(ddb.normal(payload.depto))
    if not nombre:
        raise HTTPException(status_code=400, detail="Ese departamento no existe en la empresa.")
    alfabeto = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    clave = "-".join("".join(secrets.choice(alfabeto) for _ in range(4)) for _ in range(4))
    usuario = ddb.poner_clave_depto(ctx.eid, nombre, auth.hash_password(clave), ctx.u["id"])
    _AUTH_CACHE.clear()
    ddb.registrar(ctx.eid, ctx.u, "clave_depto", detalle=f"generó la clave de unidad de {nombre} ({usuario})", ip=_ip(request))
    return {"depto": nombre, "usuario": usuario, "clave": clave}


@router.delete("/api/docs/claves-depto/{kid}")
def api_quitar_clave_depto(kid: int, request: Request, ctx: Contexto = Depends(_ctx_admin)):
    k = ddb.quitar_clave_depto(ctx.eid, kid)
    if not k:
        raise HTTPException(status_code=404, detail="No encontrada.")
    _AUTH_CACHE.clear()
    ddb.registrar(ctx.eid, ctx.u, "clave_depto", detalle=f"quitó la clave de unidad de {k['depto']} ({k['usuario']})", ip=_ip(request))
    return {"ok": True}


# ================================================================ WebDAV (unidad de red de Windows)

_AUTH_CACHE = {}
_AUTH_LOCK = threading.Lock()
_LOCKS = {}
_CONECTADOS = {}


def _no_autorizado():
    return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Documentos SGC", charset="UTF-8"',
                                              "MS-Author-Via": "DAV", "DAV": "1, 2"})


def _dav_usuario(request):
    cab = request.headers.get("authorization") or ""
    if not cab.lower().startswith("basic "):
        return None
    llave = hashlib.sha256(cab.encode()).hexdigest()
    ahora = time.time()
    with _AUTH_LOCK:
        x = _AUTH_CACHE.get(llave)
        if x and x[1] > ahora:
            return x[0]
    try:
        usuario, clave = base64.b64decode(cab.split(" ", 1)[1]).decode("utf-8").split(":", 1)
    except Exception:
        return None
    usuario = usuario.split("\\")[-1].strip()       # Windows a veces manda DOMINIO\usuario
    if usuario.lower().startswith("sgc-"):
        kd = ddb.clave_depto_por_usuario(usuario)
        if kd:
            if not auth.verificar_password(clave.strip().upper(), kd["clave_hash"]):
                return None
            nombre = f"Equipos de {kd['depto']}"
            tu = {"id": None, "empresa_id": kd["empresa_id"], "rol": "depto", "username": kd["usuario"], "nombre": nombre,
                  "nombre_completo": nombre, "departamento": kd["depto"], "es_depto": True}
            with _AUTH_LOCK:
                _AUTH_CACHE[llave] = (tu, ahora + 300)
            if _CONECTADOS.get(kd["usuario"], 0) < ahora - 3600:
                _CONECTADOS[kd["usuario"]] = ahora
                try:
                    ddb.clave_depto_usada(kd["id"])
                    ddb.registrar(kd["empresa_id"], tu, "conectar_windows", origen="windows", detalle="clave del departamento",
                                  ip=_ip(request))
                except Exception:
                    pass
            return tu
    u = ddb.usuario_por_username(usuario)
    if not u:
        return None
    k = ddb.clave_de(u["id"])
    if not k or not auth.verificar_password(clave.strip().upper(), k["clave_hash"]):
        return None
    tu = {"id": u["id"], "empresa_id": u["empresa_id"], "rol": u["rol"], "username": u["username"], "nombre": u["nombre_completo"]}
    with _AUTH_LOCK:
        _AUTH_CACHE[llave] = (tu, ahora + 300)
    if _CONECTADOS.get(u["username"], 0) < ahora - 3600:
        _CONECTADOS[u["username"]] = ahora
        try:
            ddb.clave_usada(u["id"])
            ddb.registrar(u["empresa_id"], {**tu, "nombre_completo": u["nombre_completo"]}, "conectar_windows", origen="windows",
                          ip=_ip(request))
        except Exception:
            pass
    return tu


def _segmentos(ruta):
    return [unquote(s) for s in (ruta or "").split("/") if s not in ("", ".")]


def _resolver(ctx, segs):
    """('raiz', None) | ('carpeta', carpeta) | ('archivo', archivo) | (None, (carpeta_padre_id o None, nombre)) si no existe."""
    if not segs:
        return "raiz", None
    padre = None
    for i, s in enumerate(segs):
        hijas = [c for c in ctx.hijos.get(padre, []) if c["nombre"].lower() == s.lower() and ctx.visible(c["id"])]
        if hijas:
            padre = hijas[0]["id"]
            continue
        if i == len(segs) - 1:
            if padre and ctx.nivel(padre):
                a = ddb.archivo_por_nombre(ctx.eid, padre, s)
                if a:
                    return "archivo", a
            return None, (padre, s)
        return None, None
    return "carpeta", ctx.carpetas[padre]


def _href(ctx, cid=None, nombre=None, coleccion=False):
    partes = [c["nombre"] for c in ctx.cadena(cid)] if cid else []
    if nombre:
        partes.append(nombre)
    h = DAV + "/" + "/".join(quote(p) for p in partes)
    if coleccion and not h.endswith("/"):
        h += "/"
    return h


def _http_fecha(dt):
    if not dt:
        dt = datetime.now(timezone.utc)
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return email.utils.format_datetime(dt.astimezone(timezone.utc), usegmt=True)


def _iso(dt):
    if not dt:
        dt = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resp_carpeta(href, nombre, creado, modificado, solo_lectura=False):
    attrs = "00000011" if solo_lectura else "00000010"
    return (f"<D:response><D:href>{escape(href)}</D:href><D:propstat><D:prop>"
            f"<D:displayname>{escape(nombre)}</D:displayname><D:resourcetype><D:collection/></D:resourcetype>"
            f"<D:creationdate>{_iso(creado)}</D:creationdate><D:getlastmodified>{_http_fecha(modificado)}</D:getlastmodified>"
            f"<Z:Win32FileAttributes>{attrs}</Z:Win32FileAttributes>"
            "<D:supportedlock><D:lockentry><D:lockscope><D:exclusive/></D:lockscope><D:locktype><D:write/></D:locktype></D:lockentry></D:supportedlock>"
            "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>")


def _resp_archivo(href, a, solo_lectura=False):
    attrs = "00000021" if solo_lectura else "00000020"
    etag = f'"{a["id"]}-{a.get("version") or 0}"'
    return (f"<D:response><D:href>{escape(href)}</D:href><D:propstat><D:prop>"
            f"<D:displayname>{escape(a['nombre'])}</D:displayname><D:resourcetype/>"
            f"<D:getcontentlength>{int(a.get('tamano') or 0)}</D:getcontentlength>"
            f"<D:getcontenttype>{escape(a.get('tipo') or 'application/octet-stream')}</D:getcontenttype>"
            f"<D:getetag>{etag}</D:getetag>"
            f"<D:creationdate>{_iso(a.get('creado_en'))}</D:creationdate>"
            f"<D:getlastmodified>{_http_fecha(a.get('version_en') or a.get('actualizado_en'))}</D:getlastmodified>"
            f"<Z:Win32FileAttributes>{attrs}</Z:Win32FileAttributes>"
            "<D:supportedlock><D:lockentry><D:lockscope><D:exclusive/></D:lockscope><D:locktype><D:write/></D:locktype></D:lockentry></D:supportedlock>"
            "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>")


def _multistatus(partes):
    cuerpo = ('<?xml version="1.0" encoding="utf-8"?><D:multistatus xmlns:D="DAV:" xmlns:Z="urn:schemas-microsoft-com:">'
              + "".join(partes) + "</D:multistatus>")
    return Response(content=cuerpo.encode("utf-8"), status_code=207, media_type="application/xml; charset=utf-8",
                    headers={"DAV": "1, 2", "MS-Author-Via": "DAV"})


def _propfind(ctx, tipo, obj, profundidad):
    partes = []
    if tipo == "raiz":
        partes.append(_resp_carpeta(DAV + "/", "Documentos SGC", None, None, solo_lectura=not ctx.admin))
        if profundidad != "0":
            for c in ctx.hijas_visibles(None):
                partes.append(_resp_carpeta(_href(ctx, c["id"], coleccion=True), c["nombre"], c["creado_en"], c["creado_en"],
                                            solo_lectura=ctx.nivel(c["id"]) < 2))
    elif tipo == "carpeta":
        cid = obj["id"]
        partes.append(_resp_carpeta(_href(ctx, cid, coleccion=True), obj["nombre"], obj["creado_en"], obj["creado_en"],
                                    solo_lectura=ctx.nivel(cid) < 2))
        if profundidad != "0":
            for c in ctx.hijas_visibles(cid):
                partes.append(_resp_carpeta(_href(ctx, c["id"], coleccion=True), c["nombre"], c["creado_en"], c["creado_en"],
                                            solo_lectura=ctx.nivel(c["id"]) < 2))
            if ctx.nivel(cid) and ctx.puede_descargar(cid):      # lo de solo consulta no sale en Windows
                for a in ddb.archivos_de(ctx.eid, cid, incluir_temporales=True):
                    partes.append(_resp_archivo(_href(ctx, cid, a["nombre"]), a, solo_lectura=ctx.nivel(cid) < 2))
    else:
        partes.append(_resp_archivo(_href(ctx, obj["carpeta_id"], obj["nombre"]), obj, solo_lectura=ctx.nivel(obj["carpeta_id"]) < 2))
    return _multistatus(partes)


def _destino(ctx, request):
    d = request.headers.get("destination") or ""
    ruta = urlparse(d).path if "://" in d else d
    if not ruta.startswith(DAV):
        return None
    return _resolver(ctx, _segmentos(ruta[len(DAV):]))


def _ruta_txt(ctx, cid, nombre):
    return (ctx.ruta(cid) + "/" if cid else "") + nombre


def _dav_cabeceras():
    return {"DAV": "1, 2", "MS-Author-Via": "DAV",
            "Allow": "OPTIONS, GET, HEAD, PUT, DELETE, PROPFIND, PROPPATCH, MKCOL, COPY, MOVE, LOCK, UNLOCK"}


@router.api_route("/", methods=["OPTIONS"], include_in_schema=False)
def dav_options_raiz():
    return Response(status_code=200, headers=_dav_cabeceras())


@router.api_route(DAV, methods=["OPTIONS", "PROPFIND", "PROPPATCH", "GET", "HEAD", "PUT", "DELETE", "MKCOL", "COPY", "MOVE", "LOCK", "UNLOCK"],
                  include_in_schema=False)
@router.api_route(DAV + "/{ruta:path}", methods=["OPTIONS", "PROPFIND", "PROPPATCH", "GET", "HEAD", "PUT", "DELETE", "MKCOL", "COPY", "MOVE",
                                                 "LOCK", "UNLOCK"], include_in_schema=False)
async def dav(request: Request, ruta: str = ""):
    metodo = request.method.upper()
    if metodo == "OPTIONS":
        return Response(status_code=200, headers=_dav_cabeceras())
    tu = await run_in_threadpool(_dav_usuario, request)
    if not tu:
        return _no_autorizado()
    ctx = await run_in_threadpool(contexto_de, tu)
    if not ctx:
        return Response(status_code=403, content="No tienes acceso a Documentos SGC.")
    segs = _segmentos(ruta)
    tipo, obj = await run_in_threadpool(_resolver, ctx, segs)
    ip = _ip(request)

    if metodo == "PROPFIND":
        await request.body()
        if tipo is None:
            return Response(status_code=404)
        return _propfind(ctx, tipo, obj, request.headers.get("depth", "1"))

    if metodo == "PROPPATCH":
        cuerpo = (await request.body()).decode("utf-8", "replace")
        if tipo is None:
            return Response(status_code=404)
        href = DAV + "/" + "/".join(quote(s) for s in segs)
        props = ""
        import re as _re
        for m in _re.finditer(r"<(?:\w+:)?(Win32\w+|getlastmodified|creationdate)\b", cuerpo):
            props += f"<Z:{m.group(1)}/>"
        return _multistatus([f"<D:response><D:href>{escape(href)}</D:href><D:propstat><D:prop>{props}</D:prop>"
                             "<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>"])

    if metodo in ("GET", "HEAD"):
        if tipo == "archivo":
            if metodo == "HEAD":
                return Response(status_code=200, headers={"Content-Length": str(obj.get("tamano") or 0),
                                                          "Content-Type": obj.get("tipo") or "application/octet-stream",
                                                          "Last-Modified": _http_fecha(obj.get("version_en") or obj.get("actualizado_en"))})
            if not ctx.puede_descargar(obj["carpeta_id"]):
                return Response(status_code=403, content="Documento solo de consulta: ábrelo en la web o en la app.")
            if obj["temporal"]:
                v = ddb.version(obj["id"])
                return StreamingResponse(leer_contenido(v) if v else iter([b""]), media_type="application/octet-stream")
            return await run_in_threadpool(_entregar, ctx, request, obj, None, False, "windows")
        if tipo in ("raiz", "carpeta"):
            return Response(content="Documentos SGC: conecta esta dirección como unidad de red en Windows.", media_type="text/plain")
        return Response(status_code=404)

    if metodo == "LOCK":
        await request.body()
        token = "opaquelocktoken:" + str(uuid.uuid4())
        _LOCKS["/".join(segs).lower()] = token
        if tipo is None and obj and obj[0] and ctx.nivel(obj[0]) >= 2:
            # LOCK de un archivo que todavía no existe: Windows lo crea vacío enseguida con PUT.
            pass
        cuerpo = ('<?xml version="1.0" encoding="utf-8"?><D:prop xmlns:D="DAV:"><D:lockdiscovery><D:activelock>'
                  "<D:locktype><D:write/></D:locktype><D:lockscope><D:exclusive/></D:lockscope><D:depth>0</D:depth>"
                  f"<D:owner>{escape(ctx.u.get('username') or '')}</D:owner><D:timeout>Second-3600</D:timeout>"
                  f"<D:locktoken><D:href>{token}</D:href></D:locktoken></D:activelock></D:lockdiscovery></D:prop>")
        return Response(content=cuerpo.encode(), status_code=200, media_type="application/xml; charset=utf-8",
                        headers={"Lock-Token": f"<{token}>"})

    if metodo == "UNLOCK":
        _LOCKS.pop("/".join(segs).lower(), None)
        return Response(status_code=204)

    if metodo == "MKCOL":
        await request.body()
        if tipo is not None:
            return Response(status_code=405)
        if not obj:
            return Response(status_code=409)
        padre, nombre = obj
        if not ctx.admin:
            return Response(status_code=403, content="Solo Mejora Continua crea carpetas.")
        try:
            nombre = _nombre_valido(nombre)
        except HTTPException:
            return Response(status_code=400)
        c = ddb.crear_carpeta(ctx.eid, padre, nombre, ctx.u["id"])
        ddb.registrar(ctx.eid, ctx.u, "crear_carpeta", carpeta_id=c["id"], ruta=_ruta_txt(ctx, padre, nombre), origen="windows", ip=ip)
        return Response(status_code=201)

    if metodo == "PUT":
        if tipo == "archivo":
            carpeta_id, nombre, existente = obj["carpeta_id"], obj["nombre"], obj
        elif tipo is None and obj and obj[0]:
            carpeta_id, nombre, existente = obj[0], obj[1], None
        else:
            return Response(status_code=409)
        if ctx.nivel(carpeta_id) < 2:
            await request.body()
            return Response(status_code=403, content="Solo tienes permiso de lectura en esta carpeta.")
        try:
            nombre = _nombre_valido(nombre)
        except HTTPException:
            return Response(status_code=400)
        try:
            tmp, tam = await _leer_cuerpo(request)
        except HTTPException as e:
            return Response(status_code=e.status_code, content=e.detail)
        temporal = ddb.es_temporal(nombre)
        if tam == 0 and existente and not existente["temporal"]:
            return Response(status_code=204)          # Windows manda primero un PUT vacío: no hace versión
        if tam == 0 and not existente:
            ddb.crear_archivo(ctx.eid, carpeta_id, nombre, ctx.u["id"], temporal=True)   # lugar reservado (oculto)
            return Response(status_code=201)
        key, datos, sha, tipo_mime = await run_in_threadpool(guardar_contenido, ctx.eid, nombre, tmp, tam)
        if not existente:
            existente = ddb.crear_archivo(ctx.eid, carpeta_id, nombre, ctx.u["id"], temporal=temporal)
            nuevo = True
        else:
            nuevo = existente["temporal"]
            if existente["temporal"] and not temporal:
                ddb.renombrar_archivo(existente["id"], existente["nombre"], temporal=False)
        v = ddb.agregar_version(existente["id"], tam, tipo_mime, sha, key, datos, ctx.u["id"], "windows", nombre=_quien(ctx.u))
        if not temporal:
            ddb.registrar(ctx.eid, ctx.u, "subir" if nuevo else "nueva_version", carpeta_id=carpeta_id, archivo_id=existente["id"],
                          version=v["version"], ruta=_ruta_txt(ctx, carpeta_id, nombre), origen="windows", ip=ip)
        return Response(status_code=201 if nuevo else 204)

    if metodo == "DELETE":
        if tipo == "archivo":
            if obj["temporal"]:
                if ctx.nivel(obj["carpeta_id"]) < 2:
                    return Response(status_code=403)
                ddb.borrar_temporal(obj["id"])
                return Response(status_code=204)
            if not ctx.admin:
                return Response(status_code=403, content="Solo Mejora Continua borra documentos.")
            ddb.eliminar_archivo(obj["id"], ctx.u["id"])
            ddb.registrar(ctx.eid, ctx.u, "eliminar", carpeta_id=obj["carpeta_id"], archivo_id=obj["id"],
                          ruta=_ruta_txt(ctx, obj["carpeta_id"], obj["nombre"]), origen="windows", ip=ip)
            return Response(status_code=204)
        if tipo == "carpeta":
            if not ctx.admin:
                return Response(status_code=403, content="Solo Mejora Continua borra carpetas.")
            ddb.eliminar_carpeta(obj["id"], ctx.u["id"])
            ddb.registrar(ctx.eid, ctx.u, "eliminar_carpeta", carpeta_id=obj["id"], ruta=ctx.ruta(obj["id"]), origen="windows", ip=ip)
            return Response(status_code=204)
        return Response(status_code=404)

    if metodo in ("MOVE", "COPY"):
        await request.body()
        if tipo not in ("archivo", "carpeta"):
            return Response(status_code=404)
        dtipo, dobj = await run_in_threadpool(_destino, ctx, request)
        sobrescribir = (request.headers.get("overwrite") or "T").upper() != "F"
        if dtipo is None and not dobj:
            return Response(status_code=409)
        if tipo == "carpeta":
            if not ctx.admin or metodo == "COPY":
                return Response(status_code=403)
            if dtipo is not None:
                return Response(status_code=412)
            padre, nombre = dobj
            if padre and obj["id"] in [x["id"] for x in ctx.cadena(padre)]:
                return Response(status_code=403)
            antes = ctx.ruta(obj["id"])
            if padre != obj["parent_id"]:
                ddb.mover_carpeta(obj["id"], padre)
            if nombre != obj["nombre"]:
                ddb.renombrar_carpeta(obj["id"], nombre)
            ddb.registrar(ctx.eid, ctx.u, "mover_carpeta" if padre != obj["parent_id"] else "renombrar_carpeta", carpeta_id=obj["id"],
                          ruta=antes, detalle="→ " + _ruta_txt(ctx, padre, nombre), origen="windows", ip=ip)
            return Response(status_code=201)
        return await run_in_threadpool(_mover_archivo, ctx, obj, dtipo, dobj, sobrescribir, metodo == "COPY", ip)

    return Response(status_code=405)


async def _leer_cuerpo(request):
    tmp = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    n = 0
    async for b in request.stream():
        n += len(b)
        if n > MAX_BYTES:
            raise HTTPException(status_code=413, detail="El archivo pasa de 100 MB.")
        tmp.write(b)
    tmp.seek(0)
    return tmp, n


def _mover_archivo(ctx, src, dtipo, dobj, sobrescribir, copiar, ip):
    """MOVE/COPY de un archivo. Cubre cómo guarda Office: renombra el original a un temporal, escribe el nuevo
    en otro temporal y lo renombra al nombre original. El resultado es UNA versión nueva del mismo documento."""
    src_temp = src["temporal"]
    if ctx.nivel(src["carpeta_id"]) < 1 or (copiar and not ctx.puede_descargar(src["carpeta_id"])):
        return Response(status_code=403)
    if dtipo == "carpeta" or dtipo == "raiz":
        return Response(status_code=409)
    if dtipo == "archivo":
        dst = dobj
        if not sobrescribir:
            return Response(status_code=412)
        if ctx.nivel(dst["carpeta_id"]) < 2:
            return Response(status_code=403)
        if dst["temporal"]:
            ddb.borrar_temporal(dst["id"])
            dtipo, dobj = None, (dst["carpeta_id"], dst["nombre"])
        else:
            if dst["id"] == src["id"]:
                return Response(status_code=204)
            if not src_temp and not copiar and not ctx.admin:
                return Response(status_code=403)
            v = ddb.copiar_version(src["id"], dst["id"], ctx.u["id"], "windows", nombre=_quien(ctx.u))
            if not v:
                return Response(status_code=409)
            ddb.registrar(ctx.eid, ctx.u, "nueva_version", carpeta_id=dst["carpeta_id"], archivo_id=dst["id"], version=v["version"],
                          ruta=_ruta_txt(ctx, dst["carpeta_id"], dst["nombre"]), origen="windows", ip=ip)
            if not copiar:
                if src_temp:
                    ddb.borrar_temporal(src["id"])
                else:
                    ddb.eliminar_archivo(src["id"], ctx.u["id"])
                    ddb.registrar(ctx.eid, ctx.u, "eliminar", carpeta_id=src["carpeta_id"], archivo_id=src["id"],
                                  ruta=_ruta_txt(ctx, src["carpeta_id"], src["nombre"]), detalle="al reemplazar otro documento",
                                  origen="windows", ip=ip)
            return Response(status_code=204)
    padre, nombre = dobj
    if not padre or ctx.nivel(padre) < 2:
        return Response(status_code=403)
    try:
        nombre = _nombre_valido(nombre)
    except HTTPException:
        return Response(status_code=400)
    dst_temp = ddb.es_temporal(nombre)
    if copiar or (not src_temp and dst_temp):
        # Copia (o el respaldo temporal que hace Office del original): el original se queda como está.
        nuevo = ddb.crear_archivo(ctx.eid, padre, nombre, ctx.u["id"], temporal=dst_temp)
        v = ddb.copiar_version(src["id"], nuevo["id"], ctx.u["id"], "windows", nombre=_quien(ctx.u))
        if not dst_temp:
            ddb.registrar(ctx.eid, ctx.u, "copiar", carpeta_id=padre, archivo_id=nuevo["id"], version=v and v["version"],
                          ruta=_ruta_txt(ctx, padre, nombre), detalle="de " + _ruta_txt(ctx, src["carpeta_id"], src["nombre"]),
                          origen="windows", ip=ip)
        return Response(status_code=201)
    if src_temp and not dst_temp:
        # Office terminó de guardar un documento nuevo: el temporal pasa a ser el documento.
        ddb.mover_archivo(src["id"], padre, nombre)
        ddb.renombrar_archivo(src["id"], nombre, temporal=False)
        v = ddb.version(src["id"])
        ddb.registrar(ctx.eid, ctx.u, "subir", carpeta_id=padre, archivo_id=src["id"], version=v and v["version"],
                      ruta=_ruta_txt(ctx, padre, nombre), origen="windows", ip=ip)
        return Response(status_code=201)
    if src_temp and dst_temp:
        ddb.mover_archivo(src["id"], padre, nombre)
        return Response(status_code=201)
    # documento real → nombre real: renombrar o mover (solo administradores)
    if not ctx.admin:
        return Response(status_code=403)
    antes = _ruta_txt(ctx, src["carpeta_id"], src["nombre"])
    ddb.mover_archivo(src["id"], padre, nombre)
    ddb.registrar(ctx.eid, ctx.u, "mover" if padre != src["carpeta_id"] else "renombrar", carpeta_id=padre, archivo_id=src["id"],
                  ruta=antes, detalle="→ " + _ruta_txt(ctx, padre, nombre), origen="windows", ip=ip)
    return Response(status_code=201)
