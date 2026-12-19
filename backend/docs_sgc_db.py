"""Documentos SGC (dic 2026): base de datos.

Carpetas en la nube para la documentación del sistema de gestión (ISO 9001). Mejora Continua (los
administradores del módulo) crea las carpetas y da permiso de lectura o escritura por departamento o por
persona. Cada archivo guarda todas sus versiones y cada movimiento queda en la bitácora (quién vio, bajó,
subió, cambió o borró, desde la web o desde la unidad de red de Windows).

Las tablas se crean solas la primera vez (asegurar_tablas), para no tocar db.init_db.
El contenido de los archivos va en Cloudflare R2 si está configurado (clave privada, nunca una URL pública:
siempre se entrega a través del servidor para que quede en la bitácora); si no, en la base (BYTEA).
"""
import hashlib
import re
import threading
import unicodedata

from db import get_connection

_LISTO = False
_CANDADO = threading.Lock()

NIVELES = {"leer": 1, "escribir": 2}
# Archivos que Office y Windows crean de paso al guardar: no se muestran, no hacen versión ni bitácora.
# Word: ~WRD0001.tmp / ~WRL0001.tmp / ~$doc.docx · Excel: 8 letras hex sin extensión y XXXXXXXX.tmp · PowerPoint: ppt*.tmp
_TEMPORAL = re.compile(r"(^~\$)|(^~.*\.tmp$)|(\.tmp$)|(^\.~lock)|(^thumbs\.db$)|(^desktop\.ini$)|(^\._)|(^\.ds_store$)|(^~wrl)|(^[0-9a-f]{8}$)", re.I)   # el último: el temporal sin extensión de Excel


def es_temporal(nombre):
    return bool(_TEMPORAL.search((nombre or "").strip()))


def normal(t):
    """Texto para comparar (sin acentos ni mayúsculas): 'Almacén ' = 'ALMACEN'."""
    t = unicodedata.normalize("NFKD", (t or "").strip().upper())
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c)))


def asegurar_tablas():
    global _LISTO
    if _LISTO:
        return
    with _CANDADO:
        if _LISTO:
            return
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_docs_sgc BOOLEAN NOT NULL DEFAULT FALSE;
            CREATE TABLE IF NOT EXISTS docs_admins (
                empresa_id INTEGER NOT NULL,
                usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                PRIMARY KEY (empresa_id, usuario_id)
            );
            CREATE TABLE IF NOT EXISTS docs_carpetas (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                parent_id INTEGER REFERENCES docs_carpetas(id) ON DELETE CASCADE,
                nombre TEXT NOT NULL,
                descripcion TEXT,
                creado_por INTEGER,
                creado_en TIMESTAMP NOT NULL DEFAULT NOW(),
                eliminado_en TIMESTAMP,
                eliminado_por INTEGER
            );
            CREATE INDEX IF NOT EXISTS docs_carpetas_padre ON docs_carpetas (empresa_id, parent_id);
            CREATE TABLE IF NOT EXISTS docs_permisos (
                id SERIAL PRIMARY KEY,
                carpeta_id INTEGER NOT NULL REFERENCES docs_carpetas(id) ON DELETE CASCADE,
                tipo TEXT NOT NULL,              -- 'depto' | 'usuario'
                depto TEXT,                      -- nombre normalizado del departamento
                depto_nombre TEXT,
                usuario_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                nivel TEXT NOT NULL,             -- 'leer' | 'escribir'
                dado_por INTEGER,
                dado_en TIMESTAMP NOT NULL DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS docs_permisos_carpeta ON docs_permisos (carpeta_id);
            CREATE TABLE IF NOT EXISTS docs_archivos (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                carpeta_id INTEGER NOT NULL REFERENCES docs_carpetas(id) ON DELETE CASCADE,
                nombre TEXT NOT NULL,
                temporal BOOLEAN NOT NULL DEFAULT FALSE,
                creado_por INTEGER,
                creado_en TIMESTAMP NOT NULL DEFAULT NOW(),
                actualizado_en TIMESTAMP NOT NULL DEFAULT NOW(),
                eliminado_en TIMESTAMP,
                eliminado_por INTEGER
            );
            CREATE INDEX IF NOT EXISTS docs_archivos_carpeta ON docs_archivos (carpeta_id);
            CREATE TABLE IF NOT EXISTS docs_versiones (
                id SERIAL PRIMARY KEY,
                archivo_id INTEGER NOT NULL REFERENCES docs_archivos(id) ON DELETE CASCADE,
                version INTEGER NOT NULL,
                tamano BIGINT NOT NULL DEFAULT 0,
                tipo TEXT,
                sha256 TEXT,
                r2_key TEXT,
                contenido BYTEA,
                comentario TEXT,
                subido_por INTEGER,
                subido_en TIMESTAMP NOT NULL DEFAULT NOW(),
                origen TEXT
            );
            CREATE INDEX IF NOT EXISTS docs_versiones_archivo ON docs_versiones (archivo_id, version);
            CREATE TABLE IF NOT EXISTS docs_bitacora (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                usuario_id INTEGER,
                usuario_nombre TEXT,
                accion TEXT NOT NULL,
                carpeta_id INTEGER,
                archivo_id INTEGER,
                version INTEGER,
                ruta TEXT,
                detalle TEXT,
                origen TEXT,
                ip TEXT,
                en TIMESTAMP NOT NULL DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS docs_bitacora_emp ON docs_bitacora (empresa_id, en DESC);
            CREATE TABLE IF NOT EXISTS docs_claves (
                usuario_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                clave_hash TEXT NOT NULL,
                creada_en TIMESTAMP NOT NULL DEFAULT NOW(),
                ultimo_uso TIMESTAMP
            );
            -- Clave de unidad de un DEPARTAMENTO: la genera un administrador y Sistemas la instala en los equipos
            -- del área. Entra con el usuario "sgc-<depto>" y ve lo que tiene permitido ese departamento.
            CREATE TABLE IF NOT EXISTS docs_claves_depto (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                depto TEXT NOT NULL,
                depto_norm TEXT NOT NULL,
                usuario TEXT NOT NULL UNIQUE,
                clave_hash TEXT NOT NULL,
                creada_por INTEGER,
                creada_en TIMESTAMP NOT NULL DEFAULT NOW(),
                ultimo_uso TIMESTAMP,
                UNIQUE (empresa_id, depto_norm)
            );
            ALTER TABLE docs_versiones ADD COLUMN IF NOT EXISTS subido_por_nombre TEXT;
            -- FALSE = ese departamento/persona solo consulta (visor con marca de agua), no descarga.
            ALTER TABLE docs_permisos ADD COLUMN IF NOT EXISTS descarga BOOLEAN NOT NULL DEFAULT TRUE;
        """)
        conn.commit()
        cur.close(); conn.close()
        _LISTO = True


def _q(sql, vals=(), uno=False, todos=False, commit=False):
    asegurar_tablas()
    conn = get_connection()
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


def limpia(d):
    if d is None:
        return None
    d = dict(d)
    for k, v in list(d.items()):
        if hasattr(v, "isoformat"):
            d[k] = v.isoformat()
        elif isinstance(v, memoryview):
            d[k] = None
    return d


# ---------------------------------------------------------------- módulo, administradores, usuarios

def modulo_activo(empresa_id):
    r = _q("SELECT modulo_docs_sgc FROM empresas WHERE id = %s", (empresa_id,), uno=True)
    return bool(r and r["modulo_docs_sgc"])


def poner_modulo(empresa_id, activo):
    _q("UPDATE empresas SET modulo_docs_sgc = %s WHERE id = %s", (bool(activo), empresa_id), commit=True)


def es_admin_modulo(empresa_id, usuario_id):
    return bool(_q("SELECT 1 FROM docs_admins WHERE empresa_id = %s AND usuario_id = %s", (empresa_id, usuario_id), uno=True))


def hay_admin_modulo(empresa_id):
    return bool(_q("SELECT 1 FROM docs_admins WHERE empresa_id = %s LIMIT 1", (empresa_id,), uno=True))


def listar_admins(empresa_id):
    return _q("""SELECT u.id, u.nombre_completo, u.username FROM docs_admins a JOIN users u ON u.id = a.usuario_id
                 WHERE a.empresa_id = %s ORDER BY u.nombre_completo""", (empresa_id,), todos=True)


def poner_admin(empresa_id, usuario_id, si):
    if si:
        _q("INSERT INTO docs_admins (empresa_id, usuario_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (empresa_id, usuario_id), commit=True)
    else:
        _q("DELETE FROM docs_admins WHERE empresa_id = %s AND usuario_id = %s", (empresa_id, usuario_id), commit=True)


def usuario(usuario_id):
    return _q("""SELECT u.id, u.empresa_id, u.username, u.nombre_completo, u.rol, u.activo,
                        COALESCE(NULLIF(TRIM(u.departamento), ''), s.departamento) AS departamento
                 FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id WHERE u.id = %s""",
              (usuario_id,), uno=True)


def usuario_por_username(username):
    return _q("""SELECT u.id, u.empresa_id, u.username, u.nombre_completo, u.rol, u.activo,
                        COALESCE(NULLIF(TRIM(u.departamento), ''), s.departamento) AS departamento
                 FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                 WHERE LOWER(u.username) = LOWER(%s) AND u.activo ORDER BY u.id LIMIT 1""", (username.strip(),), uno=True)


def listar_usuarios(empresa_id):
    return _q("""SELECT u.id, u.nombre_completo, u.username, u.rol,
                        COALESCE(NULLIF(TRIM(u.departamento), ''), s.departamento) AS departamento
                 FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                 WHERE u.empresa_id = %s AND u.activo AND COALESCE(TRIM(u.username), '') <> ''
                   AND COALESCE(u.maquila, FALSE) = FALSE ORDER BY u.nombre_completo""", (empresa_id,), todos=True)


def listar_departamentos(empresa_id):
    """Departamentos del catálogo + los que traen los usuarios (sin repetir, comparados sin acentos)."""
    nombres = {}
    for r in _q("SELECT nombre FROM departamentos WHERE empresa_id = %s AND activo", (empresa_id,), todos=True):
        nombres.setdefault(normal(r["nombre"]), r["nombre"].strip())
    for u in listar_usuarios(empresa_id):
        if u.get("departamento"):
            nombres.setdefault(normal(u["departamento"]), u["departamento"].strip())
    return sorted(({"clave": k, "nombre": v} for k, v in nombres.items() if k), key=lambda x: x["nombre"])


# ---------------------------------------------------------------- clave de unidad (Windows)

def poner_clave(usuario_id, clave_hash):
    _q("""INSERT INTO docs_claves (usuario_id, clave_hash) VALUES (%s,%s)
          ON CONFLICT (usuario_id) DO UPDATE SET clave_hash = EXCLUDED.clave_hash, creada_en = NOW(), ultimo_uso = NULL""",
       (usuario_id, clave_hash), commit=True)


def clave_de(usuario_id):
    return _q("SELECT * FROM docs_claves WHERE usuario_id = %s", (usuario_id,), uno=True)


def quitar_clave(usuario_id):
    _q("DELETE FROM docs_claves WHERE usuario_id = %s", (usuario_id,), commit=True)


def clave_usada(usuario_id):
    _q("UPDATE docs_claves SET ultimo_uso = NOW() WHERE usuario_id = %s", (usuario_id,), commit=True)


def _slug(t):
    return re.sub(r"[^a-z0-9]+", "-", normal(t).lower()).strip("-")[:30] or "depto"


def claves_depto(empresa_id):
    return _q("""SELECT k.id, k.depto, k.usuario, k.creada_en, k.ultimo_uso, u.nombre_completo AS creada_por_nombre
                 FROM docs_claves_depto k LEFT JOIN users u ON u.id = k.creada_por
                 WHERE k.empresa_id = %s ORDER BY LOWER(k.depto)""", (empresa_id,), todos=True)


def poner_clave_depto(empresa_id, depto, clave_hash, creada_por):
    """Crea o renueva la clave del departamento. Regresa el usuario de Windows (sgc-<depto>)."""
    dn = normal(depto)
    ya = _q("SELECT usuario FROM docs_claves_depto WHERE empresa_id = %s AND depto_norm = %s", (empresa_id, dn), uno=True)
    if ya:
        _q("""UPDATE docs_claves_depto SET clave_hash = %s, creada_por = %s, creada_en = NOW(), ultimo_uso = NULL, depto = %s
              WHERE empresa_id = %s AND depto_norm = %s""", (clave_hash, creada_por, depto.strip(), empresa_id, dn), commit=True)
        return ya["usuario"]
    base = "sgc-" + _slug(depto)
    usuario, n = base, 1
    while _q("SELECT 1 FROM docs_claves_depto WHERE usuario = %s", (usuario,), uno=True) or \
            _q("SELECT 1 FROM users WHERE LOWER(username) = %s", (usuario,), uno=True):
        n += 1
        usuario = f"{base}-{n}"
    _q("""INSERT INTO docs_claves_depto (empresa_id, depto, depto_norm, usuario, clave_hash, creada_por)
          VALUES (%s,%s,%s,%s,%s,%s)""", (empresa_id, depto.strip(), dn, usuario, clave_hash, creada_por), commit=True)
    return usuario


def clave_depto_por_usuario(usuario):
    return _q("SELECT * FROM docs_claves_depto WHERE usuario = %s", ((usuario or "").strip().lower(),), uno=True)


def quitar_clave_depto(empresa_id, kid):
    return _q("DELETE FROM docs_claves_depto WHERE empresa_id = %s AND id = %s RETURNING depto, usuario", (empresa_id, kid),
              uno=True, commit=True)


def clave_depto_usada(kid):
    _q("UPDATE docs_claves_depto SET ultimo_uso = NOW() WHERE id = %s", (kid,), commit=True)


# ---------------------------------------------------------------- carpetas y permisos

def carpetas(empresa_id, incluir_eliminadas=False):
    w = "" if incluir_eliminadas else " AND eliminado_en IS NULL"
    return _q(f"SELECT * FROM docs_carpetas WHERE empresa_id = %s{w} ORDER BY LOWER(nombre)", (empresa_id,), todos=True)


def carpeta(empresa_id, carpeta_id):
    return _q("SELECT * FROM docs_carpetas WHERE empresa_id = %s AND id = %s", (empresa_id, carpeta_id), uno=True)


def crear_carpeta(empresa_id, parent_id, nombre, usuario_id, descripcion=None):
    return _q("""INSERT INTO docs_carpetas (empresa_id, parent_id, nombre, descripcion, creado_por) VALUES (%s,%s,%s,%s,%s)
                 RETURNING *""", (empresa_id, parent_id, nombre, descripcion, usuario_id), uno=True, commit=True)


def renombrar_carpeta(carpeta_id, nombre, descripcion=None, cambiar_descripcion=False):
    if cambiar_descripcion:
        _q("UPDATE docs_carpetas SET nombre = %s, descripcion = %s WHERE id = %s", (nombre, descripcion, carpeta_id), commit=True)
    else:
        _q("UPDATE docs_carpetas SET nombre = %s WHERE id = %s", (nombre, carpeta_id), commit=True)


def mover_carpeta(carpeta_id, parent_id):
    _q("UPDATE docs_carpetas SET parent_id = %s WHERE id = %s", (parent_id, carpeta_id), commit=True)


def eliminar_carpeta(carpeta_id, usuario_id):
    _q("UPDATE docs_carpetas SET eliminado_en = NOW(), eliminado_por = %s WHERE id = %s", (usuario_id, carpeta_id), commit=True)


def restaurar_carpeta(carpeta_id):
    _q("UPDATE docs_carpetas SET eliminado_en = NULL, eliminado_por = NULL WHERE id = %s", (carpeta_id,), commit=True)


def permisos(empresa_id):
    return _q("""SELECT p.*, u.nombre_completo AS usuario_nombre FROM docs_permisos p
                 JOIN docs_carpetas c ON c.id = p.carpeta_id LEFT JOIN users u ON u.id = p.usuario_id
                 WHERE c.empresa_id = %s ORDER BY p.id""", (empresa_id,), todos=True)


def guardar_permisos(carpeta_id, lista, dado_por):
    """Reemplaza los permisos de la carpeta. lista = [{tipo, depto|usuario_id, nivel}]."""
    asegurar_tablas()
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM docs_permisos WHERE carpeta_id = %s", (carpeta_id,))
        for p in lista:
            if p["tipo"] == "depto":
                cur.execute("""INSERT INTO docs_permisos (carpeta_id, tipo, depto, depto_nombre, nivel, dado_por, descarga)
                               VALUES (%s,'depto',%s,%s,%s,%s,%s)""",
                            (carpeta_id, normal(p["depto"]), p["depto"].strip(), p["nivel"], dado_por, p.get("descarga", True) is not False))
            else:
                cur.execute("""INSERT INTO docs_permisos (carpeta_id, tipo, usuario_id, nivel, dado_por, descarga)
                               VALUES (%s,'usuario',%s,%s,%s,%s)""", (carpeta_id, int(p["usuario_id"]), p["nivel"], dado_por, p.get("descarga", True) is not False))
        conn.commit()
    finally:
        cur.close(); conn.close()


# ---------------------------------------------------------------- archivos y versiones

_COLS_ARCH = """a.*, v.version, v.tamano, v.tipo, v.subido_en AS version_en, v.subido_por AS version_por,
                COALESCE(uv.nombre_completo, v.subido_por_nombre) AS version_por_nombre, uc.nombre_completo AS creado_por_nombre"""
_JOIN_ARCH = """FROM docs_archivos a
                LEFT JOIN LATERAL (SELECT * FROM docs_versiones x WHERE x.archivo_id = a.id ORDER BY x.version DESC LIMIT 1) v ON TRUE
                LEFT JOIN users uv ON uv.id = v.subido_por LEFT JOIN users uc ON uc.id = a.creado_por"""


def archivos_de(empresa_id, carpeta_id, incluir_temporales=False):
    w = "" if incluir_temporales else " AND NOT a.temporal"
    return _q(f"SELECT {_COLS_ARCH} {_JOIN_ARCH} WHERE a.empresa_id = %s AND a.carpeta_id = %s AND a.eliminado_en IS NULL{w} "
              "ORDER BY LOWER(a.nombre)", (empresa_id, carpeta_id), todos=True)


def archivo(empresa_id, archivo_id):
    return _q(f"SELECT {_COLS_ARCH} {_JOIN_ARCH} WHERE a.empresa_id = %s AND a.id = %s", (empresa_id, archivo_id), uno=True)


def archivo_por_nombre(empresa_id, carpeta_id, nombre):
    return _q(f"SELECT {_COLS_ARCH} {_JOIN_ARCH} WHERE a.empresa_id = %s AND a.carpeta_id = %s AND a.eliminado_en IS NULL "
              "AND LOWER(a.nombre) = LOWER(%s) ORDER BY a.id LIMIT 1", (empresa_id, carpeta_id, nombre), uno=True)


def buscar_archivos(empresa_id, texto):
    return _q(f"SELECT {_COLS_ARCH} {_JOIN_ARCH} WHERE a.empresa_id = %s AND a.eliminado_en IS NULL AND NOT a.temporal "
              "AND a.nombre ILIKE %s ORDER BY LOWER(a.nombre) LIMIT 200", (empresa_id, f"%{texto}%"), todos=True)


def crear_archivo(empresa_id, carpeta_id, nombre, usuario_id, temporal=False):
    return _q("""INSERT INTO docs_archivos (empresa_id, carpeta_id, nombre, temporal, creado_por) VALUES (%s,%s,%s,%s,%s)
                 RETURNING *""", (empresa_id, carpeta_id, nombre, temporal, usuario_id), uno=True, commit=True)


def agregar_version(archivo_id, tamano, tipo, sha, r2_key, contenido, usuario_id, origen, comentario=None, nombre=None):
    r = _q("""INSERT INTO docs_versiones (archivo_id, version, tamano, tipo, sha256, r2_key, contenido, subido_por, origen, comentario,
                                          subido_por_nombre)
              VALUES (%s, COALESCE((SELECT MAX(version) FROM docs_versiones WHERE archivo_id = %s), 0) + 1, %s,%s,%s,%s,%s,%s,%s,%s,%s)
              RETURNING id, version""",
           (archivo_id, archivo_id, tamano, tipo, sha, r2_key, contenido, usuario_id, origen, comentario, nombre), uno=True, commit=True)
    _q("UPDATE docs_archivos SET actualizado_en = NOW() WHERE id = %s", (archivo_id,), commit=True)
    return r


def versiones(archivo_id):
    return _q("""SELECT v.id, v.version, v.tamano, v.tipo, v.sha256, v.subido_en, v.origen, v.comentario,
                        COALESCE(u.nombre_completo, v.subido_por_nombre) AS subido_por_nombre
                 FROM docs_versiones v LEFT JOIN users u ON u.id = v.subido_por WHERE v.archivo_id = %s ORDER BY v.version DESC""",
              (archivo_id,), todos=True)


def version(archivo_id, num=None):
    if num:
        return _q("SELECT * FROM docs_versiones WHERE archivo_id = %s AND version = %s", (archivo_id, num), uno=True)
    return _q("SELECT * FROM docs_versiones WHERE archivo_id = %s ORDER BY version DESC LIMIT 1", (archivo_id,), uno=True)


def copiar_version(desde_archivo_id, a_archivo_id, usuario_id, origen, comentario=None, num=None, nombre=None):
    """Nueva versión de a_archivo con el contenido (la misma clave de R2 o los mismos bytes) de otra versión."""
    v = version(desde_archivo_id, num)
    if not v:
        return None
    return agregar_version(a_archivo_id, v["tamano"], v["tipo"], v["sha256"], v["r2_key"],
                           bytes(v["contenido"]) if v.get("contenido") is not None else None, usuario_id, origen, comentario, nombre)


def renombrar_archivo(archivo_id, nombre, temporal=None):
    if temporal is None:
        _q("UPDATE docs_archivos SET nombre = %s, actualizado_en = NOW() WHERE id = %s", (nombre, archivo_id), commit=True)
    else:
        _q("UPDATE docs_archivos SET nombre = %s, temporal = %s, actualizado_en = NOW() WHERE id = %s",
           (nombre, temporal, archivo_id), commit=True)


def mover_archivo(archivo_id, carpeta_id, nombre=None):
    if nombre:
        _q("UPDATE docs_archivos SET carpeta_id = %s, nombre = %s, actualizado_en = NOW() WHERE id = %s", (carpeta_id, nombre, archivo_id), commit=True)
    else:
        _q("UPDATE docs_archivos SET carpeta_id = %s, actualizado_en = NOW() WHERE id = %s", (carpeta_id, archivo_id), commit=True)


def eliminar_archivo(archivo_id, usuario_id):
    _q("UPDATE docs_archivos SET eliminado_en = NOW(), eliminado_por = %s WHERE id = %s", (usuario_id, archivo_id), commit=True)


def borrar_temporal(archivo_id):
    _q("DELETE FROM docs_archivos WHERE id = %s AND temporal", (archivo_id,), commit=True)


def restaurar_archivo(archivo_id):
    _q("UPDATE docs_archivos SET eliminado_en = NULL, eliminado_por = NULL WHERE id = %s", (archivo_id,), commit=True)


def papelera(empresa_id):
    arch = _q(f"""SELECT {_COLS_ARCH}, ue.nombre_completo AS eliminado_por_nombre {_JOIN_ARCH}
                  LEFT JOIN users ue ON ue.id = a.eliminado_por
                  WHERE a.empresa_id = %s AND a.eliminado_en IS NOT NULL AND NOT a.temporal ORDER BY a.eliminado_en DESC LIMIT 300""",
              (empresa_id,), todos=True)
    carp = _q("""SELECT c.*, ue.nombre_completo AS eliminado_por_nombre FROM docs_carpetas c LEFT JOIN users ue ON ue.id = c.eliminado_por
                 WHERE c.empresa_id = %s AND c.eliminado_en IS NOT NULL ORDER BY c.eliminado_en DESC LIMIT 100""", (empresa_id,), todos=True)
    return arch, carp


def limpiar_temporales(empresa_id, horas=24):
    _q("DELETE FROM docs_archivos WHERE empresa_id = %s AND temporal AND actualizado_en < NOW() - (%s || ' hours')::interval",
       (empresa_id, str(int(horas))), commit=True)


def uso(empresa_id):
    return _q("""SELECT COUNT(DISTINCT a.id) AS archivos, COALESCE(SUM(v.tamano), 0) AS bytes, COUNT(v.id) AS versiones
                 FROM docs_archivos a JOIN docs_versiones v ON v.archivo_id = a.id
                 WHERE a.empresa_id = %s AND NOT a.temporal""", (empresa_id,), uno=True)


# ---------------------------------------------------------------- bitácora

def registrar(empresa_id, u, accion, carpeta_id=None, archivo_id=None, version=None, ruta=None, detalle=None, origen="web", ip=None):
    try:
        _q("""INSERT INTO docs_bitacora (empresa_id, usuario_id, usuario_nombre, accion, carpeta_id, archivo_id, version, ruta,
                                          detalle, origen, ip) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
           (empresa_id, (u or {}).get("id"), (u or {}).get("nombre_completo") or (u or {}).get("nombre") or (u or {}).get("username"),
            accion, carpeta_id, archivo_id, version, ruta, detalle, origen, ip), commit=True)
    except Exception as e:  # la bitácora nunca tumba la operación
        print(f"[docs_sgc] bitácora: {e}")


def descarga_reciente(empresa_id, usuario_id, archivo_id, origen, minutos=10, nombre=None):
    quien, val = ("usuario_id = %s", usuario_id) if usuario_id else ("usuario_id IS NULL AND usuario_nombre = %s", nombre)
    return bool(_q(f"""SELECT 1 FROM docs_bitacora WHERE empresa_id = %s AND {quien} AND archivo_id = %s AND origen = %s
                      AND accion IN ('descargar', 'ver') AND en > NOW() - (%s || ' minutes')::interval LIMIT 1""",
                   (empresa_id, val, archivo_id, origen, str(int(minutos))), uno=True))


def bitacora(empresa_id, desde=None, hasta=None, usuario_id=None, accion=None, archivo_id=None, texto=None, limite=1000):
    w, v = ["empresa_id = %s"], [empresa_id]
    if desde:
        w.append("en >= %s"); v.append(desde)
    if hasta:
        w.append("en < (%s::date + 1)"); v.append(hasta)
    if usuario_id:
        w.append("usuario_id = %s"); v.append(usuario_id)
    if accion:
        w.append("accion = %s"); v.append(accion)
    if archivo_id:
        w.append("archivo_id = %s"); v.append(archivo_id)
    if texto:
        w.append("(ruta ILIKE %s OR usuario_nombre ILIKE %s OR detalle ILIKE %s)"); v += [f"%{texto}%"] * 3
    v.append(int(limite))
    return _q(f"SELECT * FROM docs_bitacora WHERE {' AND '.join(w)} ORDER BY en DESC, id DESC LIMIT %s", tuple(v), todos=True)


def sha256(datos):
    return hashlib.sha256(datos).hexdigest()
