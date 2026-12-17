"""Pedidos de distribuidor (Peymar, dic 2026): base de datos.

El distribuidor (o un cliente del público en general) pide unidades con su link fijo
(/pedido/{token}); Ventas lo revisa y lo convierte en cotización; el cliente la firma en
el mismo link; Ventas le pone a cada unidad su No. de serie y su NIP (código interno de
Peymar) y el pedido pasa por producción, fabricación, embalaje, listo para embarcar,
enviado (paquetería con guía, o transporte de la empresa) y entregado.

Las tablas se crean solas la primera vez que se usan (asegurar_tablas), para no tocar
db.init_db.
"""
import json
import secrets
import threading

from db import get_connection

_LISTO = False
_CANDADO = threading.Lock()

ESTADOS = [
    ("recibido", "Pedido recibido"),
    ("cotizacion", "Cotización enviada"),
    ("confirmado", "Confirmado"),
    ("produccion", "Entró a producción"),
    ("fabricacion", "En fabricación"),
    ("embalaje", "En embalaje"),
    ("listo", "Listo para embarcar"),
    ("enviado", "Enviado"),
    ("entregado", "Entregado"),
]
NOMBRE_ESTADO = dict(ESTADOS, cancelado="Cancelado")
ORDEN_ESTADO = {k: i for i, (k, _) in enumerate(ESTADOS)}
TIPOS_CATALOGO = ("color", "paqueteria", "lista")
ROLES = ("ventas", "produccion", "admin")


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
            ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_pedidos_dist BOOLEAN NOT NULL DEFAULT FALSE;
            CREATE TABLE IF NOT EXISTS pd_usuarios (
                empresa_id INTEGER NOT NULL,
                usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                rol TEXT NOT NULL,
                PRIMARY KEY (empresa_id, usuario_id)
            );
            CREATE TABLE IF NOT EXISTS pd_catalogo (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                tipo TEXT NOT NULL,
                nombre TEXT NOT NULL,
                detalle TEXT,
                activo BOOLEAN NOT NULL DEFAULT TRUE,
                orden INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS pd_articulos (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                nombre TEXT NOT NULL,
                clave TEXT,
                descripcion TEXT,
                es_unidad BOOLEAN NOT NULL DEFAULT TRUE,
                activo BOOLEAN NOT NULL DEFAULT TRUE,
                orden INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS pd_precios (
                articulo_id INTEGER NOT NULL REFERENCES pd_articulos(id) ON DELETE CASCADE,
                lista_id INTEGER NOT NULL REFERENCES pd_catalogo(id) ON DELETE CASCADE,
                precio NUMERIC(12,2) NOT NULL,
                PRIMARY KEY (articulo_id, lista_id)
            );
            CREATE TABLE IF NOT EXISTS pd_clientes (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                tipo TEXT NOT NULL DEFAULT 'distribuidor',
                nombre TEXT NOT NULL,
                contacto TEXT,
                telefono TEXT,
                correo TEXT,
                ciudad TEXT,
                direccion TEXT,
                rfc TEXT,
                lista_id INTEGER REFERENCES pd_catalogo(id) ON DELETE SET NULL,
                token TEXT UNIQUE NOT NULL,
                activo BOOLEAN NOT NULL DEFAULT TRUE,
                creado_en TIMESTAMP DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS pd_pedidos (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                folio INTEGER NOT NULL,
                cliente_id INTEGER NOT NULL REFERENCES pd_clientes(id),
                estado TEXT NOT NULL DEFAULT 'recibido',
                origen TEXT NOT NULL DEFAULT 'link',
                notas_cliente TEXT,
                contacto TEXT,
                telefono TEXT,
                direccion_entrega TEXT,
                notas_internas TEXT,
                iva_pct NUMERIC(5,2) NOT NULL DEFAULT 16,
                tiempo_entrega TEXT,
                vigencia TEXT,
                condiciones TEXT,
                cotizacion_enviada_en TIMESTAMP,
                firma_nombre TEXT,
                firma_base64 TEXT,
                firma_en TIMESTAMP,
                firma_ip TEXT,
                firma_origen TEXT,
                envio_tipo TEXT,
                paqueteria TEXT,
                guia TEXT,
                rastreo_url TEXT,
                envio_chofer TEXT,
                envio_fecha DATE,
                envio_notas TEXT,
                cancelado_motivo TEXT,
                creado_por INTEGER,
                creado_en TIMESTAMP DEFAULT NOW(),
                actualizado_en TIMESTAMP DEFAULT NOW(),
                UNIQUE (empresa_id, folio)
            );
            CREATE TABLE IF NOT EXISTS pd_partidas (
                id SERIAL PRIMARY KEY,
                pedido_id INTEGER NOT NULL REFERENCES pd_pedidos(id) ON DELETE CASCADE,
                articulo_id INTEGER REFERENCES pd_articulos(id) ON DELETE SET NULL,
                descripcion TEXT NOT NULL,
                color TEXT,
                cantidad INTEGER NOT NULL DEFAULT 1,
                precio_unit NUMERIC(12,2),
                descuento_pct NUMERIC(5,2) NOT NULL DEFAULT 0,
                es_unidad BOOLEAN NOT NULL DEFAULT TRUE,
                nota TEXT,
                orden INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS pd_unidades (
                id SERIAL PRIMARY KEY,
                empresa_id INTEGER NOT NULL,
                pedido_id INTEGER NOT NULL REFERENCES pd_pedidos(id) ON DELETE CASCADE,
                partida_id INTEGER NOT NULL REFERENCES pd_partidas(id) ON DELETE CASCADE,
                n INTEGER NOT NULL,
                serie TEXT,
                nip TEXT,
                UNIQUE (partida_id, n)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS ux_pd_serie ON pd_unidades(empresa_id, UPPER(serie)) WHERE serie IS NOT NULL;
            CREATE TABLE IF NOT EXISTS pd_historial (
                id SERIAL PRIMARY KEY,
                pedido_id INTEGER NOT NULL REFERENCES pd_pedidos(id) ON DELETE CASCADE,
                estado TEXT,
                nota TEXT,
                usuario_id INTEGER,
                quien TEXT,
                en TIMESTAMP DEFAULT NOW()
            );
            -- Kits (dic 2026): un artículo puede incluir otros de regalo (que también se venden por separado).
            CREATE TABLE IF NOT EXISTS pd_kit (
                articulo_id INTEGER NOT NULL REFERENCES pd_articulos(id) ON DELETE CASCADE,
                componente_id INTEGER NOT NULL REFERENCES pd_articulos(id) ON DELETE CASCADE,
                cantidad INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (articulo_id, componente_id)
            );
            ALTER TABLE pd_partidas ADD COLUMN IF NOT EXISTS regalo BOOLEAN NOT NULL DEFAULT FALSE;
            CREATE INDEX IF NOT EXISTS ix_pd_pedidos_cliente ON pd_pedidos(cliente_id);
            CREATE INDEX IF NOT EXISTS ix_pd_pedidos_estado ON pd_pedidos(empresa_id, estado);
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


def _limpia(d):
    if d is None:
        return None
    for k, v in list(d.items()):
        if hasattr(v, "isoformat"):
            d[k] = v.isoformat()
        elif v.__class__.__name__ == "Decimal":
            d[k] = float(v)
    return d


# ---------------------------------------------------------------- módulo y permisos

def modulo_activo(empresa_id):
    r = _q("SELECT modulo_pedidos_dist FROM empresas WHERE id = %s", (empresa_id,), uno=True)
    return bool(r and r["modulo_pedidos_dist"])


def poner_modulo(empresa_id, activo):
    _q("UPDATE empresas SET modulo_pedidos_dist = %s WHERE id = %s", (bool(activo), empresa_id), commit=True)


def rol_usuario(empresa_id, usuario_id):
    r = _q("SELECT rol FROM pd_usuarios WHERE empresa_id = %s AND usuario_id = %s", (empresa_id, usuario_id), uno=True)
    return r["rol"] if r else None


def listar_accesos(empresa_id):
    """Todos los usuarios activos con cuenta en la app; rol = su permiso en el módulo (None = no está en la lista)."""
    return _q("""SELECT u.id, u.nombre_completo, u.username, u.rol AS rol_app, p.rol
                 FROM users u LEFT JOIN pd_usuarios p ON p.usuario_id = u.id AND p.empresa_id = u.empresa_id
                 WHERE u.empresa_id = %s AND u.activo AND COALESCE(u.acceso_app, TRUE)
                   AND COALESCE(TRIM(u.username), '') <> '' AND COALESCE(u.maquila, FALSE) = FALSE
                 ORDER BY u.nombre_completo""", (empresa_id,), todos=True)


def poner_acceso(empresa_id, usuario_id, rol):
    if rol:
        _q("""INSERT INTO pd_usuarios (empresa_id, usuario_id, rol) VALUES (%s,%s,%s)
              ON CONFLICT (empresa_id, usuario_id) DO UPDATE SET rol = EXCLUDED.rol""", (empresa_id, usuario_id, rol), commit=True)
    else:
        _q("DELETE FROM pd_usuarios WHERE empresa_id = %s AND usuario_id = %s", (empresa_id, usuario_id), commit=True)


def hay_admin_modulo(empresa_id):
    return bool(_q("SELECT 1 FROM pd_usuarios WHERE empresa_id = %s AND rol = 'admin' LIMIT 1", (empresa_id,), uno=True))


def ids_con_rol(empresa_id, roles=ROLES):
    """Usuarios de la lista de Accesos con ese permiso. Mientras nadie sea Admin del módulo, los
    administradores de la empresa cuentan como Admin (para poder configurarlo la primera vez)."""
    r = _q("""SELECT usuario_id FROM pd_usuarios WHERE empresa_id = %s AND rol = ANY(%s)
              UNION SELECT id FROM users WHERE empresa_id = %s AND rol = 'admin' AND activo AND %s
                AND NOT EXISTS (SELECT 1 FROM pd_usuarios WHERE empresa_id = %s AND rol = 'admin')""",
           (empresa_id, list(roles), empresa_id, "admin" in roles, empresa_id), todos=True)
    return sorted({x["usuario_id"] for x in r})


# ---------------------------------------------------------------- catálogos

def listar_catalogo(empresa_id, tipo=None, solo_activos=False):
    w, v = ["empresa_id = %s"], [empresa_id]
    if tipo:
        w.append("tipo = %s"); v.append(tipo)
    if solo_activos:
        w.append("activo")
    return _q(f"SELECT * FROM pd_catalogo WHERE {' AND '.join(w)} ORDER BY tipo, orden, nombre", v, todos=True)


def crear_catalogo(empresa_id, tipo, nombre, detalle=None):
    return _q("""INSERT INTO pd_catalogo (empresa_id, tipo, nombre, detalle, orden)
                 VALUES (%s,%s,%s,%s,(SELECT COALESCE(MAX(orden),0)+1 FROM pd_catalogo WHERE empresa_id=%s AND tipo=%s))
                 RETURNING id""", (empresa_id, tipo, nombre, detalle, empresa_id, tipo), uno=True, commit=True)["id"]


def editar_catalogo(empresa_id, cid, nombre=None, detalle=None, activo=None):
    sets, v = [], []
    for k, val in (("nombre", nombre), ("detalle", detalle), ("activo", activo)):
        if val is not None:
            sets.append(f"{k} = %s"); v.append(val)
    if not sets:
        return True
    r = _q(f"UPDATE pd_catalogo SET {', '.join(sets)} WHERE empresa_id = %s AND id = %s RETURNING id", (*v, empresa_id, cid),
           uno=True, commit=True)
    return bool(r)


def borrar_catalogo(empresa_id, cid):
    """Si ya se usó (una lista con clientes) se desactiva en vez de borrarse."""
    try:
        r = _q("DELETE FROM pd_catalogo WHERE empresa_id = %s AND id = %s RETURNING id", (empresa_id, cid), uno=True, commit=True)
        return "borrado" if r else None
    except Exception:
        editar_catalogo(empresa_id, cid, activo=False)
        return "desactivado"


def listar_articulos(empresa_id, solo_activos=False):
    arts = _q(f"""SELECT * FROM pd_articulos WHERE empresa_id = %s {'AND activo' if solo_activos else ''}
                  ORDER BY orden, nombre""", (empresa_id,), todos=True)
    precios = _q("""SELECT p.articulo_id, p.lista_id, p.precio FROM pd_precios p JOIN pd_articulos a ON a.id = p.articulo_id
                    WHERE a.empresa_id = %s""", (empresa_id,), todos=True)
    por = {}
    for p in precios:
        por.setdefault(p["articulo_id"], {})[str(p["lista_id"])] = float(p["precio"])
    kits = _q("""SELECT k.articulo_id, k.componente_id, k.cantidad, c.nombre, c.es_unidad, c.activo
                 FROM pd_kit k JOIN pd_articulos a ON a.id = k.articulo_id JOIN pd_articulos c ON c.id = k.componente_id
                 WHERE a.empresa_id = %s ORDER BY c.nombre""", (empresa_id,), todos=True)
    kit = {}
    for k in kits:
        kit.setdefault(k["articulo_id"], []).append({"componente_id": k["componente_id"], "cantidad": k["cantidad"],
                                                     "nombre": k["nombre"], "es_unidad": k["es_unidad"]})
    for a in arts:
        a["precios"] = por.get(a["id"], {})
        a["kit"] = kit.get(a["id"], [])
    return arts


def obtener_articulo(empresa_id, aid):
    return _q("SELECT * FROM pd_articulos WHERE empresa_id = %s AND id = %s", (empresa_id, aid), uno=True)


def guardar_articulo(empresa_id, datos, aid=None):
    campos = ("nombre", "clave", "descripcion", "es_unidad", "activo")
    if aid:
        sets = [f"{k} = %s" for k in campos if k in datos]
        if sets:
            _q(f"UPDATE pd_articulos SET {', '.join(sets)} WHERE empresa_id = %s AND id = %s",
               (*[datos[k] for k in campos if k in datos], empresa_id, aid), commit=True)
    else:
        aid = _q("""INSERT INTO pd_articulos (empresa_id, nombre, clave, descripcion, es_unidad, activo, orden)
                    VALUES (%s,%s,%s,%s,%s,TRUE,(SELECT COALESCE(MAX(orden),0)+1 FROM pd_articulos WHERE empresa_id=%s)) RETURNING id""",
                 (empresa_id, datos["nombre"], datos.get("clave"), datos.get("descripcion"), datos.get("es_unidad", True), empresa_id),
                 uno=True, commit=True)["id"]
    if "kit" in datos:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM pd_kit WHERE articulo_id = %s", (aid,))
        for k in datos["kit"] or []:
            cur.execute("INSERT INTO pd_kit (articulo_id, componente_id, cantidad) VALUES (%s,%s,%s)",
                        (aid, int(k["componente_id"]), int(k["cantidad"])))
        conn.commit()
        cur.close(); conn.close()
    if "precios" in datos:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM pd_precios WHERE articulo_id = %s", (aid,))
        for lista_id, precio in (datos["precios"] or {}).items():
            if precio is not None and str(precio) != "":
                cur.execute("INSERT INTO pd_precios (articulo_id, lista_id, precio) VALUES (%s,%s,%s)", (aid, int(lista_id), float(precio)))
        conn.commit()
        cur.close(); conn.close()
    return aid


def borrar_articulo(empresa_id, aid):
    try:
        r = _q("DELETE FROM pd_articulos WHERE empresa_id = %s AND id = %s RETURNING id", (empresa_id, aid), uno=True, commit=True)
        return "borrado" if r else None
    except Exception:
        guardar_articulo(empresa_id, {"activo": False}, aid)
        return "desactivado"


def precio_de(articulo_id, lista_id):
    if not articulo_id or not lista_id:
        return None
    r = _q("SELECT precio FROM pd_precios WHERE articulo_id = %s AND lista_id = %s", (articulo_id, lista_id), uno=True)
    return float(r["precio"]) if r else None


# ---------------------------------------------------------------- clientes (distribuidores y público)

def listar_clientes(empresa_id, solo_activos=False):
    return [_limpia(c) for c in _q(f"""
        SELECT c.*, l.nombre AS lista_nombre,
               (SELECT COUNT(*) FROM pd_pedidos p WHERE p.cliente_id = c.id) AS pedidos,
               (SELECT COUNT(*) FROM pd_pedidos p WHERE p.cliente_id = c.id AND p.estado NOT IN ('entregado','cancelado')) AS abiertos
        FROM pd_clientes c LEFT JOIN pd_catalogo l ON l.id = c.lista_id
        WHERE c.empresa_id = %s {'AND c.activo' if solo_activos else ''} ORDER BY c.nombre""", (empresa_id,), todos=True)]


def obtener_cliente(empresa_id, cid):
    return _limpia(_q("SELECT * FROM pd_clientes WHERE empresa_id = %s AND id = %s", (empresa_id, cid), uno=True))


def cliente_por_token(token):
    return _limpia(_q("SELECT * FROM pd_clientes WHERE token = %s AND activo", (token,), uno=True))


_CAMPOS_CLIENTE = ("tipo", "nombre", "contacto", "telefono", "correo", "ciudad", "direccion", "rfc", "lista_id", "activo")


def guardar_cliente(empresa_id, datos, cid=None):
    datos = {k: v for k, v in datos.items() if k in _CAMPOS_CLIENTE}
    if cid:
        if datos:
            _q(f"UPDATE pd_clientes SET {', '.join(f'{k} = %s' for k in datos)} WHERE empresa_id = %s AND id = %s",
               (*datos.values(), empresa_id, cid), commit=True)
        return cid
    datos["token"] = secrets.token_urlsafe(12)
    return _q(f"""INSERT INTO pd_clientes (empresa_id, {', '.join(datos)}) VALUES (%s, {', '.join(['%s'] * len(datos))}) RETURNING id""",
              (empresa_id, *datos.values()), uno=True, commit=True)["id"]


def nuevo_token_cliente(empresa_id, cid):
    t = secrets.token_urlsafe(12)
    _q("UPDATE pd_clientes SET token = %s WHERE empresa_id = %s AND id = %s", (t, empresa_id, cid), commit=True)
    return t


# ---------------------------------------------------------------- pedidos

def crear_pedido(empresa_id, cliente_id, partidas, datos, origen, quien_id=None, quien_nombre=None):
    asegurar_tablas()
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (88000 + int(empresa_id),))
        cur.execute("SELECT COALESCE(MAX(folio), 0) + 1 AS f FROM pd_pedidos WHERE empresa_id = %s", (empresa_id,))
        folio = cur.fetchone()["f"]
        cur.execute("""INSERT INTO pd_pedidos (empresa_id, folio, cliente_id, origen, notas_cliente, contacto, telefono,
                           direccion_entrega, creado_por) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                    (empresa_id, folio, cliente_id, origen, datos.get("notas_cliente"), datos.get("contacto"),
                     datos.get("telefono"), datos.get("direccion_entrega"), quien_id))
        pid = cur.fetchone()["id"]
        _poner_partidas(cur, pid, partidas)
        cur.execute("INSERT INTO pd_historial (pedido_id, estado, nota, usuario_id, quien) VALUES (%s,'recibido',%s,%s,%s)",
                    (pid, "Pedido desde el link del cliente" if origen == "link" else "Pedido capturado por Peymar", quien_id,
                     quien_nombre))
        conn.commit()
        return pid, folio
    finally:
        cur.close(); conn.close()


def _poner_partidas(cur, pid, partidas):
    cur.execute("DELETE FROM pd_partidas WHERE pedido_id = %s", (pid,))
    for i, p in enumerate(partidas):
        cur.execute("""INSERT INTO pd_partidas (pedido_id, articulo_id, descripcion, color, cantidad, precio_unit, descuento_pct,
                           es_unidad, nota, orden, regalo) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (pid, p.get("articulo_id"), p["descripcion"], p.get("color"), int(p["cantidad"]), p.get("precio_unit"),
                     p.get("descuento_pct") or 0, p.get("es_unidad", True), p.get("nota"), i, bool(p.get("regalo"))))


def reemplazar_partidas(pedido_id, partidas):
    """Al cotizar: reemplaza las partidas (las unidades con serie se vuelven a armar al confirmar)."""
    conn = get_connection()
    cur = conn.cursor()
    try:
        _poner_partidas(cur, pedido_id, partidas)
        conn.commit()
    finally:
        cur.close(); conn.close()


_COLS_LISTA = """p.id, p.folio, p.estado, p.origen, p.creado_en, p.actualizado_en, p.cotizacion_enviada_en, p.firma_en,
       p.envio_tipo, p.paqueteria, p.guia, p.cliente_id, c.nombre AS cliente, c.tipo AS cliente_tipo, c.telefono AS cliente_telefono,
       c.ciudad AS cliente_ciudad,
       (SELECT COALESCE(SUM(cantidad),0) FROM pd_partidas x WHERE x.pedido_id = p.id AND x.es_unidad) AS unidades,
       (SELECT string_agg(x.cantidad || ' ' || x.descripcion, ', ' ORDER BY x.orden) FROM pd_partidas x WHERE x.pedido_id = p.id) AS resumen"""


def listar_pedidos(empresa_id, estado=None, q=None, cliente_id=None):
    w, v = ["p.empresa_id = %s"], [empresa_id]
    if estado == "abiertos":
        w.append("p.estado NOT IN ('entregado','cancelado')")
    elif estado:
        w.append("p.estado = %s"); v.append(estado)
    if cliente_id:
        w.append("p.cliente_id = %s"); v.append(cliente_id)
    if q:
        w.append("""(c.nombre ILIKE %s OR CAST(p.folio AS TEXT) = %s OR p.guia ILIKE %s OR EXISTS
                    (SELECT 1 FROM pd_unidades u WHERE u.pedido_id = p.id AND (u.serie ILIKE %s OR u.nip ILIKE %s)))""")
        v += [f"%{q}%", q.lstrip("PEDpedi-0") or q, f"%{q}%", f"%{q}%", f"%{q}%"]
    return [_limpia(x) for x in _q(f"""SELECT {_COLS_LISTA} FROM pd_pedidos p JOIN pd_clientes c ON c.id = p.cliente_id
                                       WHERE {' AND '.join(w)} ORDER BY p.creado_en DESC LIMIT 400""", v, todos=True)]


def contar_por_estado(empresa_id):
    r = _q("SELECT estado, COUNT(*) AS n FROM pd_pedidos WHERE empresa_id = %s GROUP BY estado", (empresa_id,), todos=True)
    return {x["estado"]: x["n"] for x in r}


def obtener_pedido(empresa_id, pid, con_firma=False):
    p = _q("""SELECT p.*, c.nombre AS cliente, c.tipo AS cliente_tipo, c.contacto AS cliente_contacto, c.telefono AS cliente_telefono,
                     c.correo AS cliente_correo, c.ciudad AS cliente_ciudad, c.direccion AS cliente_direccion, c.rfc AS cliente_rfc,
                     c.lista_id, c.token AS cliente_token
              FROM pd_pedidos p JOIN pd_clientes c ON c.id = p.cliente_id WHERE p.empresa_id = %s AND p.id = %s""",
           (empresa_id, pid), uno=True)
    if not p:
        return None
    p = _limpia(p)
    p["firmada"] = bool(p.get("firma_en"))
    if not con_firma:
        p.pop("firma_base64", None)
    p["partidas"] = [_limpia(x) for x in _q("SELECT * FROM pd_partidas WHERE pedido_id = %s ORDER BY orden, id", (pid,), todos=True)]
    p["unidades"] = [_limpia(x) for x in _q("""SELECT u.*, x.descripcion, x.color FROM pd_unidades u JOIN pd_partidas x ON x.id = u.partida_id
                                               WHERE u.pedido_id = %s ORDER BY x.orden, u.n""", (pid,), todos=True)]
    p["historial"] = [_limpia(x) for x in _q("SELECT * FROM pd_historial WHERE pedido_id = %s ORDER BY en, id", (pid,), todos=True)]
    sub = 0.0
    for x in p["partidas"]:
        pu = x.get("precio_unit")
        x["importe"] = round((pu or 0) * x["cantidad"] * (1 - (x.get("descuento_pct") or 0) / 100), 2) if pu is not None else None
        sub += x["importe"] or 0
    p["subtotal"] = round(sub, 2)
    p["iva"] = round(sub * float(p.get("iva_pct") or 0) / 100, 2)
    p["total"] = round(p["subtotal"] + p["iva"], 2)
    p["cotizada"] = bool(p["partidas"]) and all(x.get("precio_unit") is not None for x in p["partidas"])
    return p


_CAMPOS_PEDIDO = ("notas_internas", "iva_pct", "tiempo_entrega", "vigencia", "condiciones", "contacto", "telefono",
                  "direccion_entrega", "envio_tipo", "paqueteria", "guia", "rastreo_url", "envio_chofer", "envio_fecha",
                  "envio_notas", "cancelado_motivo", "cotizacion_enviada_en")


def actualizar_pedido(empresa_id, pid, cambios):
    cambios = {k: v for k, v in cambios.items() if k in _CAMPOS_PEDIDO}
    if not cambios:
        return
    _q(f"""UPDATE pd_pedidos SET {', '.join(f'{k} = %s' for k in cambios)}, actualizado_en = NOW()
           WHERE empresa_id = %s AND id = %s""", (*cambios.values(), empresa_id, pid), commit=True)


def cambiar_estado(empresa_id, pid, estado, nota, quien_id, quien_nombre):
    _q("UPDATE pd_pedidos SET estado = %s, actualizado_en = NOW() WHERE empresa_id = %s AND id = %s",
       (estado, empresa_id, pid), commit=True)
    historial(pid, estado, nota, quien_id, quien_nombre)


def historial(pid, estado, nota, quien_id=None, quien_nombre=None):
    _q("INSERT INTO pd_historial (pedido_id, estado, nota, usuario_id, quien) VALUES (%s,%s,%s,%s,%s)",
       (pid, estado, nota, quien_id, quien_nombre), commit=True)


def firmar(empresa_id, pid, nombre, firma_b64, ip, origen):
    r = _q("""UPDATE pd_pedidos SET firma_nombre = %s, firma_base64 = %s, firma_en = NOW(), firma_ip = %s, firma_origen = %s,
                  estado = 'confirmado', actualizado_en = NOW()
              WHERE empresa_id = %s AND id = %s AND estado = 'cotizacion' AND firma_en IS NULL RETURNING id""",
           (nombre, firma_b64, ip, origen, empresa_id, pid), uno=True, commit=True)
    return bool(r)


def armar_unidades(empresa_id, pid):
    """Un renglón por cada unidad (cantidad) de las partidas que son unidad; conserva lo ya capturado."""
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT id, cantidad FROM pd_partidas WHERE pedido_id = %s AND es_unidad", (pid,))
        partidas = cur.fetchall()
        ids = [x["id"] for x in partidas]
        cur.execute("DELETE FROM pd_unidades WHERE pedido_id = %s AND NOT (partida_id = ANY(%s))", (pid, ids or [0]))
        for x in partidas:
            cur.execute("DELETE FROM pd_unidades WHERE partida_id = %s AND n > %s", (x["id"], x["cantidad"]))
            for n in range(1, x["cantidad"] + 1):
                cur.execute("""INSERT INTO pd_unidades (empresa_id, pedido_id, partida_id, n) VALUES (%s,%s,%s,%s)
                               ON CONFLICT (partida_id, n) DO NOTHING""", (empresa_id, pid, x["id"], n))
        conn.commit()
    finally:
        cur.close(); conn.close()


def serie_en_otro(empresa_id, serie, unidad_id):
    return _q("""SELECT u.id, p.folio FROM pd_unidades u JOIN pd_pedidos p ON p.id = u.pedido_id
                 WHERE u.empresa_id = %s AND UPPER(u.serie) = UPPER(%s) AND u.id <> %s""", (empresa_id, serie, unidad_id), uno=True)


def guardar_unidades(empresa_id, pid, unidades):
    conn = get_connection()
    cur = conn.cursor()
    try:
        for u in unidades:
            cur.execute("UPDATE pd_unidades SET serie = %s, nip = %s WHERE empresa_id = %s AND pedido_id = %s AND id = %s",
                        (u.get("serie"), u.get("nip"), empresa_id, pid, u["id"]))
        conn.commit()
    finally:
        cur.close(); conn.close()


def buscar_serie(empresa_id, serie):
    return [_limpia(x) for x in _q("""SELECT u.serie, u.nip, p.id AS pedido_id, p.folio, p.estado, c.nombre AS cliente, x.descripcion
                                       FROM pd_unidades u JOIN pd_pedidos p ON p.id = u.pedido_id JOIN pd_clientes c ON c.id = p.cliente_id
                                       JOIN pd_partidas x ON x.id = u.partida_id
                                       WHERE u.empresa_id = %s AND u.serie ILIKE %s LIMIT 20""", (empresa_id, f"%{serie}%"), todos=True)]


def pedidos_de_cliente(cliente_id):
    return [_limpia(x) for x in _q(f"""SELECT {_COLS_LISTA}, p.empresa_id FROM pd_pedidos p JOIN pd_clientes c ON c.id = p.cliente_id
                                       WHERE p.cliente_id = %s ORDER BY p.creado_en DESC LIMIT 100""", (cliente_id,), todos=True)]


def datos_empresa(empresa_id):
    return _q("SELECT id, nombre, logo_base64, color_acento FROM empresas WHERE id = %s", (empresa_id,), uno=True) or {}
