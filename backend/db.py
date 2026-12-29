"""
Capa de datos — multiempresa, sobre PostgreSQL (antes era SQLite).

Se cambió de SQLite a Postgres porque el disco local de Render (plan
gratis) es efímero: se borra cada vez que la app se duerme por
inactividad y vuelve a despertar. Postgres vive en un servidor aparte
(Neon/Supabase) y no depende del disco de Render, así que los datos
ya no se pierden.

Requiere la variable de entorno DATABASE_URL (cadena de conexión de
Postgres, la da Neon/Supabase al crear la base).
"""
import os
import secrets
import json
import contextvars
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg2
import psycopg2.extras
import psycopg2.sql

import auth
import geo

ZONA_MX = ZoneInfo("America/Mexico_City")  # Puebla y CDMX usan esta misma zona


def ahora():
    """Fecha y hora actual en Puebla/CDMX (UTC-6), como datetime "naive" para no
    romper el formato que ya se guarda en toda la base de datos (el servidor
    normalmente corre en UTC, así que no reemplazar esto volvería a guardar
    la hora equivocada en tickets, reparaciones, etc.)."""
    return datetime.now(ZONA_MX).replace(tzinfo=None)

DATABASE_URL = os.getenv("DATABASE_URL", "")

ESTADOS = ["abierto", "en_progreso", "resuelto", "cerrado"]
PRIORIDADES = ["baja", "media", "alta", "urgente"]
ROLES = ["superadmin", "admin", "tecnico", "usuario", "instalador"]

# Registro de "términos editables" — cada empresa puede sobreescribir el
# valor por default (ej. cambiar "Encargado de Sucursal" por "Encargado de
# Nave"). La CLAVE nunca cambia (así el resto del código y la base de datos
# no se rompen); solo cambia el TEXTO que se le muestra al usuario.
TERMINOS_EDITABLES = {
    # Nombres de roles
    "rol.admin": {"grupo": "Roles", "default": "Administrador"},
    "rol.tecnico": {"grupo": "Roles", "default": "Técnico"},
    "rol.usuario": {"grupo": "Roles", "default": "Empleado"},
    "rol.master": {"grupo": "Roles", "default": "Usuario Master"},
    "rol.almacen": {"grupo": "Roles", "default": "Encargado de Almacén"},
    "rol.encargado_sucursal": {"grupo": "Roles", "default": "Encargado de Sucursal"},
    "rol.instalador": {"grupo": "Roles", "default": "Instalador"},
    # Nombres de módulos (menú principal)
    "modulo.tickets": {"grupo": "Módulos", "default": "Tickets"},
    "modulo.reparaciones": {"grupo": "Módulos", "default": "Reparaciones"},
    "modulo.entregas": {"grupo": "Módulos", "default": "Entregas"},
    "modulo.checador_precio": {"grupo": "Módulos", "default": "Checador de precio"},
    "modulo.equipos": {"grupo": "Módulos", "default": "Equipos"},
    "modulo.proyectos": {"grupo": "Módulos", "default": "Proyectos"},
    "modulo.compras": {"grupo": "Módulos", "default": "Compras"},
    "modulo.crm": {"grupo": "Módulos", "default": "CRM de Ventas"},
    "modulo.rh": {"grupo": "Módulos", "default": "Recursos Humanos"},
    "modulo.laboratorio": {"grupo": "Módulos", "default": "Laboratorio"},
    # Campos comunes
    "campo.sucursal": {"grupo": "Campos", "default": "Sucursal"},
    # Estados de reparación
    "estado_reparacion.nueva": {"grupo": "Estados de reparación", "default": "Reparación nueva en camino"},
    "estado_reparacion.en_diagnostico": {"grupo": "Estados de reparación", "default": "Recibido en diagnóstico"},
    "estado_reparacion.esperando_autorizacion": {"grupo": "Estados de reparación", "default": "Esperando autorización"},
    "estado_reparacion.en_reparacion": {"grupo": "Estados de reparación", "default": "En reparación"},
    "estado_reparacion.con_proveedor": {"grupo": "Estados de reparación", "default": "Con proveedor"},
    "estado_reparacion.esperando_refaccion": {"grupo": "Estados de reparación", "default": "Esperando refacción"},
    "estado_reparacion.terminado_taller": {"grupo": "Estados de reparación", "default": "Terminado en taller (revisa Logística)"},
    "estado_reparacion.control_calidad": {"grupo": "Estados de reparación", "default": "Revisión por calidad"},
    "estado_reparacion.envio_sucursal": {"grupo": "Estados de reparación", "default": "Listo para envío"},
    "estado_reparacion.en_traslado": {"grupo": "Estados de reparación", "default": "En traslado"},
    "estado_reparacion.listo_entrega": {"grupo": "Estados de reparación", "default": "Entregar al cliente"},
    "estado_reparacion.entregado": {"grupo": "Estados de reparación", "default": "Entregado"},
    "estado_reparacion.cancelado": {"grupo": "Estados de reparación", "default": "Cancelado"},
    # Estados de laboratorio (fabricación de coronas, implantes, etc. para
    # doctores y estudiantes) — mismo mecanismo que Estados de reparación:
    # la CLAVE nunca cambia, cada empresa puede renombrar el texto.
    "estado_laboratorio.recibido": {"grupo": "Estados de laboratorio", "default": "Recibido en sucursal"},
    "estado_laboratorio.en_laboratorio": {"grupo": "Estados de laboratorio", "default": "Entró a laboratorio"},
    "estado_laboratorio.modelado": {"grupo": "Estados de laboratorio", "default": "Modelado / diseño"},
    "estado_laboratorio.maquila": {"grupo": "Estados de laboratorio", "default": "Maquila (fresado)"},
    "estado_laboratorio.maquillado": {"grupo": "Estados de laboratorio", "default": "Maquillado / acabado"},
    "estado_laboratorio.control_calidad": {"grupo": "Estados de laboratorio", "default": "Control de calidad"},
    "estado_laboratorio.envio_sucursal": {"grupo": "Estados de laboratorio", "default": "Envío a sucursal"},
    "estado_laboratorio.listo_entrega": {"grupo": "Estados de laboratorio", "default": "Listo para entrega"},
    "estado_laboratorio.entregado": {"grupo": "Estados de laboratorio", "default": "Entregado"},
    "estado_laboratorio.cancelado": {"grupo": "Estados de laboratorio", "default": "Cancelado"},
    "estado_laboratorio.devolucion": {"grupo": "Estados de laboratorio", "default": "Devolución (por revisar)"},
}


def obtener_terminos(empresa_id):
    """Regresa {clave: valor} solo con las claves que la empresa SÍ
    personalizó — el frontend combina esto con los valores por default."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT clave, valor FROM terminos_personalizados WHERE empresa_id = %s", (empresa_id,))
    terminos = {r["clave"]: r["valor"] for r in cur.fetchall()}
    cur.close(); conn.close()
    return terminos


def guardar_termino(empresa_id, clave, valor):
    if clave not in TERMINOS_EDITABLES:
        raise ValueError(f"'{clave}' no es un término editable reconocido")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO terminos_personalizados (empresa_id, clave, valor) VALUES (%s, %s, %s)
           ON CONFLICT (empresa_id, clave) DO UPDATE SET valor = EXCLUDED.valor""",
        (empresa_id, clave, valor),
    )
    conn.commit()
    cur.close(); conn.close()


def restaurar_termino(empresa_id, clave):
    """Borra la personalización — vuelve a usar el valor por default."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM terminos_personalizados WHERE empresa_id = %s AND clave = %s", (empresa_id, clave))
    conn.commit()
    cur.close(); conn.close()

TIPOS_EQUIPO = [
    "computadora", "laptop", "monitor", "impresora", "escaner", "servidor",
    "mouse", "mouse_inalambrico", "teclado", "teclado_inalambrico",
    "router", "switch", "modem", "punto_acceso",
    "dvr", "camara_seguridad", "no_break", "regulador",
    "telefono", "telefono_ip", "proyector", "bocinas", "microfono",
    "tablet", "lector_codigo_barras", "disco_duro_externo",
    "red", "otro",
]
ESTADOS_EQUIPO = ["nuevo", "buen_estado", "sugerencia_cambio", "en_proceso_cambio", "cambio_urgente", "baja"]
TIPOS_MANTENIMIENTO = ["preventivo", "correctivo"]
FRECUENCIAS_MANTENIMIENTO = ["unica", "mensual", "trimestral", "semestral", "anual"]
ESTADOS_PROYECTO = ["planificacion", "en_progreso", "pausado", "completado", "cancelado"]
ESTADOS_TAREA_PROYECTO = ["pendiente", "en_progreso", "completada"]
FRECUENCIAS_COMPRA = ["unica", "semanal", "quincenal", "mensual"]
ESTADOS_CICLO_COMPRA = ["pendiente", "abierto", "esperando_autorizacion", "cerrado"]

# --- CRM de ventas ---
# Pipeline de oportunidades: cada una avanza por estas etapas en orden
# (salvo que se pierda, que puede pasar en cualquier momento).
ETAPAS_OPORTUNIDAD_CRM = ["nuevo", "contactado", "propuesta", "negociacion", "ganado", "perdido"]
TIPOS_INTERACCION_CRM = ["llamada", "correo", "visita", "whatsapp", "nota"]
TIPOS_CLIENTE_CRM = ["prospecto", "cliente"]
GIROS_CLIENTE_CRM = [
    "clinica", "universidad", "universidad_publica", "universidad_privada", "consultorio", "escuela",
    "colegio", "comercializadora", "hospital", "estudiante", "estancia_gobierno", "otro",
]

# "embarazo" se quitó (David, 19 oct 2026): ya no se puede elegir en incidencias
# nuevas, pero las que ya existen lo conservan y se siguen mostrando.
# "permiso_horas" (David, 21 oct 2026) va primero: es el que sale elegido por defecto.
TIPOS_INCIDENCIA_RH = ["permiso_horas", "dia_libre_sin_goce", "enfermedad", "lesion", "accidente", "incapacidad", "otro"]
TIPOS_INCIDENCIA_RH_RETIRADOS = ["embarazo"]
ESTADOS_INCIDENCIA_RH = ["propuesta_empleado", "pendiente_encargado", "pendiente", "aprobada", "rechazada", "pagada"]
ESTADOS_VACACION_AJUSTE = ["pendiente", "aprobada", "rechazada"]
TIPOS_MOVIMIENTO_HORAS_RH = ["debe", "pago"]
ESTADOS_REPARACION = [
    "nueva", "en_diagnostico", "esperando_autorizacion", "en_reparacion", "con_proveedor",
    "esperando_refaccion", "terminado_taller", "control_calidad", "envio_sucursal", "en_traslado", "listo_entrega",
    "entregado", "cancelado",
]
ESTADOS_LABORATORIO = [
    "recibido", "en_laboratorio", "modelado", "aprobar_diseno", "maquila", "maquillado", "control_calidad",
    "envio_sucursal", "listo_entrega", "entregado", "cancelado", "devolucion",
]
TIPOS_SOLICITANTE_LABORATORIO = ["estudiante", "doctor"]
TIPOS_TRABAJO_LABORATORIO = ["corona", "implante", "puente", "carilla", "incrustacion", "otro"]
TIPOS_METODO_PAGO_LABORATORIO = ["efectivo", "tarjeta_debito", "tarjeta_credito", "transferencia", "otro"]
MATERIALES_LABORATORIO = ["zirconia", "disilicato"]
# Precios fijos (no editables) — SOLO cuando la universidad/clínica es la
# BUAP. Con cualquier otra universidad/clínica, o con otro tipo de trabajo,
# el costo se captura libre. Clave: (tipo_trabajo, material).
PRECIOS_FIJOS_LABORATORIO_BUAP = {
    ("corona", "zirconia"): 700,
    ("corona", "disilicato"): 900,
}


def precio_fijo_laboratorio(universidad_clinica, tipo_trabajo, material):
    """None si el precio es libre; si no, el precio fijo obligatorio."""
    if not universidad_clinica or "BUAP" not in universidad_clinica.upper():
        return None
    return PRECIOS_FIJOS_LABORATORIO_BUAP.get((tipo_trabajo, (material or "").lower()))

# Valor especial que se guarda en trabajos_laboratorio.firma_recepcion cuando
# el estudiante paga desde su propia cuenta en la app: eso YA cuenta como
# firma (lo hizo él mismo, autenticado), así que no se le vuelve a pedir que
# dibuje una firma aparte. No es un data-URI de imagen -- el frontend y el
# generador de PDF lo detectan y muestran un texto en vez de intentar
# dibujarlo como imagen.
FIRMA_AUTOMATICA_PAGO_APP = "AUTO_FIRMA_PAGO_APP"

TABLAS_BORRADO_MASIVO = {
    "tickets": {"tabla": "tickets", "campo_fecha": "creado_en", "etiqueta": "Tickets"},
    "reparaciones": {"tabla": "reparaciones", "campo_fecha": "creado_en", "etiqueta": "Reparaciones"},
    "trabajos_laboratorio": {"tabla": "trabajos_laboratorio", "campo_fecha": "creado_en", "etiqueta": "Laboratorio"},
    "proyectos": {"tabla": "proyectos", "campo_fecha": "creado_en", "etiqueta": "Proyectos"},
    "mantenimientos": {"tabla": "mantenimientos", "campo_fecha": "creado_en", "etiqueta": "Mantenimientos"},
    "ciclos_compra": {"tabla": "ciclos_compra", "campo_fecha": "creado_en", "etiqueta": "Ciclos de compra"},
    "articulos_compra": {"tabla": "articulos_compra", "campo_fecha": "creado_en", "etiqueta": "Catálogo de compras"},
    "incidencias_rh": {"tabla": "incidencias_rh", "campo_fecha": "creado_en", "etiqueta": "Incidencias de RH"},
    "horas_rh_movimientos": {"tabla": "horas_rh_movimientos", "campo_fecha": "creado_en", "etiqueta": "Movimientos de horas (RH)"},
}

_DEPARTAMENTOS_INICIALES = [
    "Ventas", "Producción", "Almacén", "Contabilidad",
    "Recursos Humanos", "Dirección", "Sistemas", "Otro",
]
_CATEGORIAS_INICIALES = ["hardware", "software", "red", "accesos", "otro"]


# ---- Pool de conexiones (2 dic 2026) ----
# Antes cada consulta abría una conexión NUEVA a Neon (SSL + login: 200-400 ms cada una) y /api/meta, que hace
# ~25 consultas, tardaba 8 segundos. Ahora las conexiones se reusan: conn.close() la regresa al pool (con rollback
# de lo que no se confirmó, igual que antes al cerrar). Si el pool está lleno, se abre una conexión normal.
# DB_POOL=0 en Render lo apaga (vuelve a lo de antes); DB_POOL_MAX cambia el tamaño.
import threading as _threading
import time as _time
from psycopg2.extensions import TRANSACTION_STATUS_IDLE as _TX_IDLE

_POOL = None
_POOL_LOCK = _threading.Lock()
_POOL_MAX = int(os.getenv("DB_POOL_MAX", "15") or 15)
_POOL_REVISAR_SEG = 60          # si la conexión estuvo quieta más de esto, se prueba antes de usarla
_ULTIMO_USO = {}


def _conectar_directo():
    # connect_timeout: si la base de datos no responde (por ejemplo si Neon
    # está despertando de estar suspendida y tarda de más, o hay un
    # problema de red), esto falla con un error claro en unos segundos en
    # vez de dejar la conexión colgada indefinidamente -- eso era lo que
    # podía trabar TODO el arranque de la app (y el deploy en Render) sin
    # ningún mensaje de error en el log.
    return psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor, connect_timeout=20,
                            keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3)


class _Pool:
    """Guarda hasta _POOL_MAX conexiones libres para reusarlas (el pool de psycopg2 cierra las que pasan del mínimo)."""
    def __init__(self, maximo):
        self.maximo = maximo
        self.libres = []
        self.prestadas = 0
        self.lock = _threading.Lock()

    def getconn(self):
        with self.lock:
            if self.libres:
                self.prestadas += 1
                return self.libres.pop()
            if self.prestadas >= self.maximo:
                return None        # lleno: el que llama abre una conexión normal
            self.prestadas += 1
        try:
            return _conectar_directo()
        except Exception:
            with self.lock:
                self.prestadas -= 1
            raise

    def putconn(self, c, close=False):
        with self.lock:
            self.prestadas = max(0, self.prestadas - 1)
            if not close and not c.closed and len(self.libres) < self.maximo:
                self.libres.append(c)
                return
        try:
            c.close()
        except Exception:
            pass


def _el_pool():
    global _POOL
    if _POOL is None:
        with _POOL_LOCK:
            if _POOL is None:
                _POOL = _Pool(_POOL_MAX)
    return _POOL


class _ConexionDelPool:
    """Se usa igual que una conexión de psycopg2; close() la regresa al pool en vez de cerrarla."""
    __slots__ = ("_c", "_p", "_cerrada")

    def __init__(self, c, p):
        object.__setattr__(self, "_c", c)
        object.__setattr__(self, "_p", p)
        object.__setattr__(self, "_cerrada", False)

    def __getattr__(self, nombre):
        return getattr(self._c, nombre)

    def __setattr__(self, nombre, valor):
        setattr(self._c, nombre, valor)

    def __enter__(self):
        self._c.__enter__()
        return self

    def __exit__(self, *a):
        return self._c.__exit__(*a)

    def close(self):
        if self._cerrada:
            return
        object.__setattr__(self, "_cerrada", True)
        c, p = self._c, self._p
        try:
            if c.closed:
                p.putconn(c, close=True)
                return
            if c.get_transaction_status() != _TX_IDLE:
                c.rollback()      # lo que no se confirmó se pierde, igual que al cerrar
            if c.autocommit:
                c.autocommit = False
            _ULTIMO_USO[id(c)] = _time.monotonic()
            p.putconn(c)
        except Exception:
            try:
                p.putconn(c, close=True)
            except Exception:
                pass

    def __del__(self):
        try:
            self.close()   # si alguien olvidó cerrarla, regresa al pool
        except Exception:
            pass


def get_connection(directa=False):
    if not DATABASE_URL:
        raise RuntimeError(
            "Falta la variable de entorno DATABASE_URL (la cadena de conexión de tu base "
            "Postgres en Neon/Supabase). La app no puede guardar nada sin ella."
        )
    if directa or os.getenv("DB_POOL", "1") == "0":
        return _conectar_directo()
    p = _el_pool()
    for _ in range(3):
        c = p.getconn()
        if c is None:
            return _conectar_directo()   # pool lleno: conexión normal (se cierra al terminar)
        if c.closed:
            p.putconn(c, close=True)
            continue
        if _time.monotonic() - _ULTIMO_USO.get(id(c), 0) > _POOL_REVISAR_SEG:
            # Neon puede cortar conexiones quietas: se prueba antes de usarla
            try:
                cur = c.cursor(); cur.execute("SELECT 1"); cur.close(); c.rollback()
            except Exception:
                try:
                    p.putconn(c, close=True)
                except Exception:
                    pass
                continue
        return _ConexionDelPool(c, p)
    return _conectar_directo()


def init_db():
    conn = get_connection()
    cur = conn.cursor()
    # Si alguna otra conexión (una instancia anterior que no terminó de
    # cerrar, una sesión abierta en el editor SQL de Neon, etc.) tiene una
    # de estas tablas bloqueada, esto hace que la migración falle con un
    # error claro después de 20 segundos en vez de colgarse para siempre
    # -- eso era lo que podía dejar un deploy "trabado" sin avanzar y sin
    # ningún mensaje en el log.
    cur.execute("SET lock_timeout = '20s'")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS empresas (
            id SERIAL PRIMARY KEY,
            nombre TEXT NOT NULL,
            logo_base64 TEXT,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER REFERENCES empresas(id),
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            nombre_completo TEXT NOT NULL,
            rol TEXT NOT NULL DEFAULT 'usuario',
            telefono_whatsapp TEXT,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS departamentos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            UNIQUE(empresa_id, nombre)
        );

        CREATE TABLE IF NOT EXISTS categorias (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            UNIQUE(empresa_id, nombre)
        );

        CREATE TABLE IF NOT EXISTS tickets (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            folio TEXT NOT NULL,
            departamento TEXT NOT NULL,
            descripcion TEXT NOT NULL,
            categoria TEXT NOT NULL DEFAULT 'otro',
            prioridad TEXT NOT NULL DEFAULT 'media',
            estado TEXT NOT NULL DEFAULT 'abierto',
            solicitante_id INTEGER NOT NULL REFERENCES users(id),
            asignado_a_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL,
            resuelto_en TEXT,
            firma TEXT,
            firmado_por TEXT,
            firmado_en TEXT,
            UNIQUE(empresa_id, folio)
        );

        CREATE TABLE IF NOT EXISTS comentarios (
            id SERIAL PRIMARY KEY,
            ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
            autor_id INTEGER NOT NULL REFERENCES users(id),
            texto TEXT NOT NULL,
            creado_en TEXT NOT NULL,
            archivo_base64 TEXT,
            archivo_nombre TEXT,
            archivo_tipo TEXT
        );

        CREATE TABLE IF NOT EXISTS equipos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            tipo TEXT NOT NULL DEFAULT 'computadora',
            nombre TEXT NOT NULL,
            marca TEXT,
            modelo TEXT,
            numero_serie TEXT,
            departamento TEXT,
            responsable TEXT,
            estado TEXT NOT NULL DEFAULT 'activo',
            fecha_adquisicion TEXT,
            notas TEXT,
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS mantenimientos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            equipo_id INTEGER NOT NULL REFERENCES equipos(id) ON DELETE CASCADE,
            tipo TEXT NOT NULL DEFAULT 'preventivo',
            descripcion TEXT NOT NULL,
            fecha_programada TEXT NOT NULL,
            frecuencia TEXT NOT NULL DEFAULT 'unica',
            estado TEXT NOT NULL DEFAULT 'pendiente',
            realizado_en TEXT,
            realizado_por TEXT,
            notas TEXT,
            creado_en TEXT NOT NULL,
            ticket_id INTEGER REFERENCES tickets(id),
            tecnico_asignado_id INTEGER REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS proyectos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            descripcion TEXT,
            estado TEXT NOT NULL DEFAULT 'planificacion',
            fecha_inicio TEXT,
            fecha_estimada TEXT,
            fecha_completado TEXT,
            creado_por_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS proyecto_participantes_usuarios (
            id SERIAL PRIMARY KEY,
            proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            UNIQUE(proyecto_id, usuario_id)
        );

        CREATE TABLE IF NOT EXISTS proyecto_participantes_departamentos (
            id SERIAL PRIMARY KEY,
            proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
            departamento TEXT NOT NULL,
            UNIQUE(proyecto_id, departamento)
        );

        CREATE TABLE IF NOT EXISTS proyecto_firmas (
            id SERIAL PRIMARY KEY,
            proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            estado TEXT NOT NULL,
            firma_base64 TEXT,
            motivo_no_conforme TEXT,
            actualizado_en TEXT NOT NULL,
            UNIQUE(proyecto_id, usuario_id)
        );

        CREATE TABLE IF NOT EXISTS proyecto_tareas (
            id SERIAL PRIMARY KEY,
            proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            descripcion TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            fecha_limite TEXT,
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );
        -- Campos para la vista de Gantt del proyecto (fecha_limite ya
        -- existente se reutiliza como la fecha de FIN de la tarea en el
        -- Gantt; fecha_inicio es nueva).
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS fecha_inicio TEXT;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS categoria TEXT;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS gantt_plan_inicio TEXT;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS gantt_plan_fin TEXT;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS gantt_ejec_inicio TEXT;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS gantt_ejec_fin TEXT;
        -- Avance del proyecto: cuándo se completó cada tarea (para saber si
        -- fue a tiempo) y el aviso de "Terminé" de quien la tiene asignada
        -- (solo el admin o quien creó el proyecto la marca completada).
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS completada_en TEXT;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS terminada_reportada_en TEXT;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS terminada_reportada_por INTEGER REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS terminada_nota TEXT;

        CREATE TABLE IF NOT EXISTS proyecto_tarea_dependencias (
            id SERIAL PRIMARY KEY,
            tarea_id INTEGER NOT NULL REFERENCES proyecto_tareas(id) ON DELETE CASCADE,
            depende_de_id INTEGER NOT NULL REFERENCES proyecto_tareas(id) ON DELETE CASCADE,
            UNIQUE(tarea_id, depende_de_id)
        );

        CREATE TABLE IF NOT EXISTS proyecto_actualizaciones (
            id SERIAL PRIMARY KEY,
            proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
            autor_id INTEGER NOT NULL REFERENCES users(id),
            texto TEXT NOT NULL,
            archivo_base64 TEXT,
            archivo_nombre TEXT,
            archivo_tipo TEXT,
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS articulos_compra (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            proveedor TEXT,
            marca TEXT,
            foto_base64 TEXT,
            notas TEXT,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ciclos_compra (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            frecuencia TEXT NOT NULL DEFAULT 'unica',
            fecha_programada TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            creado_por_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL,
            abierto_en TEXT,
            cerrado_en TEXT
        );

        CREATE TABLE IF NOT EXISTS pedidos_compra (
            id SERIAL PRIMARY KEY,
            ciclo_id INTEGER NOT NULL REFERENCES ciclos_compra(id) ON DELETE CASCADE,
            articulo_id INTEGER REFERENCES articulos_compra(id),
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            cantidad INTEGER NOT NULL DEFAULT 1,
            notas TEXT,
            creado_en TEXT NOT NULL
        );

        -- Compras especiales: para NO esperar a que Compras abra un ciclo —
        -- cualquiera menos un empleado raso ("usuario") puede pedir algo
        -- urgente directo, y el administrador de Compras lo aprueba/rechaza.
        CREATE TABLE IF NOT EXISTS compras_especiales (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            articulo_id INTEGER REFERENCES articulos_compra(id),
            articulo_libre TEXT,
            cantidad INTEGER NOT NULL DEFAULT 1,
            motivo TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            creado_en TEXT NOT NULL,
            resuelta_por_id INTEGER REFERENCES users(id),
            resuelta_en TEXT,
            respuesta TEXT
        );

        CREATE TABLE IF NOT EXISTS reparaciones (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            folio TEXT NOT NULL,
            folio_microsip TEXT,
            cliente_nombre TEXT NOT NULL,
            cliente_direccion TEXT,
            cliente_telefono TEXT,
            cliente_email TEXT,
            equipo TEXT,
            ticket_id INTEGER REFERENCES tickets(id),
            creado_por_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL,
            UNIQUE(empresa_id, folio)
        );

        CREATE TABLE IF NOT EXISTS sucursales_reparacion (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            prefijo TEXT NOT NULL,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            UNIQUE(empresa_id, prefijo)
        );

        CREATE TABLE IF NOT EXISTS reparacion_items_costo (
            id SERIAL PRIMARY KEY,
            reparacion_id INTEGER NOT NULL REFERENCES reparaciones(id) ON DELETE CASCADE,
            articulo TEXT NOT NULL,
            cantidad INTEGER NOT NULL DEFAULT 1,
            codigo TEXT,
            costo REAL NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS reparacion_evidencias (
            id SERIAL PRIMARY KEY,
            reparacion_id INTEGER NOT NULL REFERENCES reparaciones(id) ON DELETE CASCADE,
            etapa TEXT NOT NULL DEFAULT 'ingreso',
            archivo_base64 TEXT NOT NULL,
            archivo_nombre TEXT,
            subido_por_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS reparacion_actualizaciones (
            id SERIAL PRIMARY KEY,
            reparacion_id INTEGER NOT NULL REFERENCES reparaciones(id) ON DELETE CASCADE,
            autor_id INTEGER NOT NULL REFERENCES users(id),
            texto TEXT NOT NULL,
            creado_en TEXT NOT NULL
        );

        -- ---- Laboratorio (fabricación de coronas, implantes, etc. para
        -- doctores y estudiantes) — mismo patrón que Reparaciones, usa las
        -- MISMAS sucursales_reparacion (sucursal donde se recibe el trabajo
        -- y donde se entrega de vuelta). El doctor/estudiante NO tiene
        -- usuario en el sistema, se captura como dato de texto libre.
        CREATE TABLE IF NOT EXISTS trabajos_laboratorio (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            folio TEXT NOT NULL,
            sucursal_id INTEGER NOT NULL REFERENCES sucursales_reparacion(id),
            solicitante_tipo TEXT NOT NULL DEFAULT 'doctor',
            solicitante_nombre TEXT NOT NULL,
            universidad_clinica TEXT,
            telefono TEXT,
            paciente_nombre TEXT,
            estado TEXT NOT NULL DEFAULT 'recibido',
            fecha_recepcion TEXT NOT NULL,
            fecha_compromiso TEXT,
            notas TEXT,
            fecha_entrega TEXT,
            observaciones_entrega TEXT,
            firma_entrega TEXT,
            creado_por_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL,
            UNIQUE(empresa_id, folio)
        );
        -- Firma del doctor/estudiante al dejar el trabajo (como firma_recepcion
        -- en reparaciones) y toda la bitácora de quién movió cada paso del
        -- traslado sucursal <-> laboratorio.
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS firma_recepcion TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS entro_laboratorio_en TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS entro_laboratorio_por_id INTEGER REFERENCES users(id);
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS envio_sucursal_en TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS recibido_sucursal_en TEXT;
        -- 'sucursal' (alta en mostrador) o 'app' (el estudiante lo creó desde la app/portal):
        -- los de la app empiezan como "Registro pedido en app".
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS origen TEXT NOT NULL DEFAULT 'sucursal';
        -- Aviso automático al estudiante si a 1 día de pedir en la app no ha pagado (una sola vez).
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS aviso_sin_pago_en TEXT;
        -- Cancelación con motivo (a mano) o automática (pedido de más de 20 días sin pago).
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS cancelado_en TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS cancelado_por_id INTEGER REFERENCES users(id);
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS cancelado_motivo TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS cancelado_automatico BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS estado_antes_cancelar TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS recibido_sucursal_por_id INTEGER REFERENCES users(id);
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS entregado_por_id INTEGER REFERENCES users(id);
        -- Datos que ahora se piden obligatorios desde la recepción: folio de
        -- escaneo, si lleva factura, y el pago (que se registra en un paso
        -- aparte, ANTES de poder tocar el odontograma).
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS folio_escaneo TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS requiere_factura BOOLEAN;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS pago_registrado_en TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS pago_comprobante_base64 TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS pago_registrado_por_id INTEGER REFERENCES users(id);
        -- Si este trabajo se importó desde DS Core (por el código que da el
        -- maestro), aquí se guarda el nombre del pedido (ej. "orders/abc123")
        -- para no dejar importar el mismo pedido dos veces.
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS dscore_order_name TEXT;
        -- Para trabajos que no necesitan que el laboratorio suba un diseño
        -- para que el estudiante lo apruebe (ej. reparaciones simples) --
        -- deja que "Mover estado" avance el trabajo más allá de modelado
        -- sin pasar por Aprobar diseño.
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS omite_aprobacion_diseno BOOLEAN NOT NULL DEFAULT FALSE;

        -- El pago se puede dividir entre varios métodos (ej. mitad efectivo,
        -- mitad tarjeta) — una fila por método usado.
        CREATE TABLE IF NOT EXISTS laboratorio_pago_metodos (
            id SERIAL PRIMARY KEY,
            trabajo_id INTEGER NOT NULL REFERENCES trabajos_laboratorio(id) ON DELETE CASCADE,
            metodo TEXT NOT NULL,
            monto NUMERIC NOT NULL
        );

        -- Directorio de estudiantes/doctores que ya han pedido trabajos —
        -- se guarda solo la primera vez (por teléfono) y se reutiliza la
        -- siguiente, para no volver a capturar todo desde cero.
        CREATE TABLE IF NOT EXISTS laboratorio_solicitantes (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            telefono TEXT NOT NULL,
            solicitante_tipo TEXT NOT NULL DEFAULT 'doctor',
            nombre TEXT NOT NULL,
            universidad_clinica TEXT,
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL,
            UNIQUE(empresa_id, telefono)
        );

        -- Una fila por diente/pieza trabajada — esto ES el "odontograma": qué
        -- diente, qué tipo de trabajo, material y color/tono.
        CREATE TABLE IF NOT EXISTS laboratorio_piezas (
            id SERIAL PRIMARY KEY,
            trabajo_id INTEGER NOT NULL REFERENCES trabajos_laboratorio(id) ON DELETE CASCADE,
            diente TEXT NOT NULL,
            tipo_trabajo TEXT NOT NULL,
            material TEXT,
            color TEXT,
            notas TEXT,
            costo REAL NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS laboratorio_evidencias (
            id SERIAL PRIMARY KEY,
            trabajo_id INTEGER NOT NULL REFERENCES trabajos_laboratorio(id) ON DELETE CASCADE,
            archivo_base64 TEXT NOT NULL,
            archivo_nombre TEXT,
            descripcion TEXT,
            subido_por_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS laboratorio_actualizaciones (
            id SERIAL PRIMARY KEY,
            trabajo_id INTEGER NOT NULL REFERENCES trabajos_laboratorio(id) ON DELETE CASCADE,
            autor_id INTEGER NOT NULL REFERENCES users(id),
            texto TEXT NOT NULL,
            creado_en TEXT NOT NULL
        );

        -- Pago por transferencia reportado por un estudiante desde su portal
        -- (Fase 2, sin Mercado Pago todavía): la IA solo SUGIERE monto/fecha/
        -- referencia leyendo la foto -- el pago real (el que desbloquea el
        -- odontograma y la firma) solo lo da de alta el laboratorio al
        -- confirmar este reporte contra el banco, vía registrar_pago_laboratorio.
        CREATE TABLE IF NOT EXISTS laboratorio_pagos_reportados (
            id SERIAL PRIMARY KEY,
            trabajo_id INTEGER NOT NULL REFERENCES trabajos_laboratorio(id) ON DELETE CASCADE,
            reportado_por_id INTEGER NOT NULL REFERENCES users(id),
            comprobante_base64 TEXT NOT NULL,
            monto_detectado NUMERIC,
            fecha_detectada TEXT,
            referencia_detectada TEXT,
            banco_detectado TEXT,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            creado_en TEXT NOT NULL,
            revisado_por_id INTEGER REFERENCES users(id),
            revisado_en TEXT,
            motivo_rechazo TEXT
        );

        -- El archivo de diseño (STL) que sube el laboratorio para que el
        -- estudiante lo apruebe antes de mandarlo a fresar. Cada intento
        -- (incluidas las correcciones después de un rechazo) es una fila
        -- nueva -- así queda el historial completo de idas y vueltas; la
        -- más reciente es la que se le muestra al estudiante para revisar.
        CREATE TABLE IF NOT EXISTS laboratorio_disenos (
            id SERIAL PRIMARY KEY,
            trabajo_id INTEGER NOT NULL REFERENCES trabajos_laboratorio(id) ON DELETE CASCADE,
            archivo_base64 TEXT NOT NULL,
            archivo_nombre TEXT,
            subido_por_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            revisado_por_id INTEGER REFERENCES users(id),
            revisado_en TEXT,
            motivo_rechazo TEXT
        );
    """)
    conn.commit()

    # Migración no destructiva: agrega las columnas de adjunto si la tabla
    # comentarios ya existía de antes (Postgres soporta IF NOT EXISTS aquí).
    cur.execute("""
        ALTER TABLE comentarios ADD COLUMN IF NOT EXISTS archivo_base64 TEXT;
        ALTER TABLE comentarios ADD COLUMN IF NOT EXISTS archivo_nombre TEXT;
        ALTER TABLE comentarios ADD COLUMN IF NOT EXISTS archivo_tipo TEXT;
        ALTER TABLE mantenimientos ADD COLUMN IF NOT EXISTS ticket_id INTEGER REFERENCES tickets(id);
        ALTER TABLE mantenimientos ADD COLUMN IF NOT EXISTS tecnico_asignado_id INTEGER REFERENCES users(id);
        ALTER TABLE mantenimientos ADD COLUMN IF NOT EXISTS creado_por_id INTEGER REFERENCES users(id);
        ALTER TABLE users ADD COLUMN IF NOT EXISTS puesto TEXT;
        ALTER TABLE categorias ADD COLUMN IF NOT EXISTS tecnico_predeterminado_id INTEGER REFERENCES users(id);
        ALTER TABLE users ADD COLUMN IF NOT EXISTS restriccion_categoria TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_equipos BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_administracion BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE pedidos_compra ADD COLUMN IF NOT EXISTS departamento TEXT;
        ALTER TABLE pedidos_compra ADD COLUMN IF NOT EXISTS listo BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE pedidos_compra ADD COLUMN IF NOT EXISTS listo_en TEXT;
        ALTER TABLE articulos_compra ADD COLUMN IF NOT EXISTS categoria TEXT;
        ALTER TABLE ciclos_compra ADD COLUMN IF NOT EXISTS categoria TEXT;
        ALTER TABLE pedidos_compra ADD COLUMN IF NOT EXISTS sucursal_id INTEGER REFERENCES sucursales_reparacion(id);
        ALTER TABLE pedidos_compra ADD COLUMN IF NOT EXISTS articulo_libre TEXT;
        ALTER TABLE pedidos_compra ALTER COLUMN articulo_id DROP NOT NULL;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_compras BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE articulos_compra ADD COLUMN IF NOT EXISTS precio_unitario REAL;
        ALTER TABLE articulos_compra ADD COLUMN IF NOT EXISTS stock_actual INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE articulos_compra ADD COLUMN IF NOT EXISTS stock_minimo INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE ciclos_compra ADD COLUMN IF NOT EXISTS autorizado BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE ciclos_compra ADD COLUMN IF NOT EXISTS autorizado_por_id INTEGER REFERENCES users(id);
        ALTER TABLE ciclos_compra ADD COLUMN IF NOT EXISTS autorizado_en TEXT;
        ALTER TABLE ciclos_compra ADD COLUMN IF NOT EXISTS firma_autorizacion TEXT;
        -- Audiencia del ciclo (a quién se le pide que participe) — mismo
        -- patrón que capacitación: 'todos' (default) o 'segmentado' (OR
        -- entre departamento/sucursal/empleado puntual).
        ALTER TABLE ciclos_compra ADD COLUMN IF NOT EXISTS audiencia_tipo TEXT NOT NULL DEFAULT 'todos';
        CREATE TABLE IF NOT EXISTS ciclo_compra_departamentos (
            ciclo_id INTEGER NOT NULL REFERENCES ciclos_compra(id) ON DELETE CASCADE,
            departamento TEXT NOT NULL,
            PRIMARY KEY (ciclo_id, departamento)
        );
        CREATE TABLE IF NOT EXISTS ciclo_compra_sucursales (
            ciclo_id INTEGER NOT NULL REFERENCES ciclos_compra(id) ON DELETE CASCADE,
            sucursal_id INTEGER NOT NULL REFERENCES sucursales_reparacion(id) ON DELETE CASCADE,
            PRIMARY KEY (ciclo_id, sucursal_id)
        );
        CREATE TABLE IF NOT EXISTS ciclo_compra_usuarios (
            ciclo_id INTEGER NOT NULL REFERENCES ciclos_compra(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            PRIMARY KEY (ciclo_id, usuario_id)
        );
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_rh BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_tickets BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_reparaciones BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_laboratorio BOOLEAN NOT NULL DEFAULT TRUE;
        -- Privilegio APARTE de acceso_laboratorio: quién puede confirmar que un
        -- trabajo llegó de vuelta a su sucursal y quién puede entregarlo al
        -- doctor/estudiante. Por default nadie lo tiene (ni siquiera admin —
        -- admin lo puede hacer siempre por su rol, ver requiere_laboratorio_entrega
        -- en app.py) — el dueño se lo da a quien él decida, uno por uno.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_laboratorio_entrega BOOLEAN NOT NULL DEFAULT FALSE;
        -- Logística de reparaciones (revisión por calidad, listo para envío,
        -- entrega al chofer). Se da por persona en Administrar → Accesos, además
        -- de quien esté en una sucursal con departamento "Logística".
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_logistica_reparaciones BOOLEAN NOT NULL DEFAULT FALSE;
        -- Proyectos administrable por persona (Administrar → Accesos):
        -- acceso_proyectos = ve el módulo (como hasta hoy, todos); admin_proyectos =
        -- puede crear proyectos, ponerles fechas/horas, tareas y pedir firmas.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_proyectos BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS admin_proyectos BOOLEAN NOT NULL DEFAULT FALSE;
        -- Checador desde la app (RH): quién puede checar con su celular y la
        -- foto de su cara que RH registra para comparar.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_checador BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS foto_checador TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS foto_checador_en TEXT;
        CREATE TABLE IF NOT EXISTS checador_app (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            tipo TEXT NOT NULL,
            fecha_hora TIMESTAMP NOT NULL,
            lat DOUBLE PRECISION,
            lng DOUBLE PRECISION,
            precision_m REAL,
            foto_base64 TEXT,
            cara_detectada BOOLEAN,
            revision TEXT,
            revision_nota TEXT,
            revisado_por INTEGER REFERENCES users(id) ON DELETE SET NULL,
            revisado_en TEXT,
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_checador_app_fecha ON checador_app(empresa_id, fecha_hora);
        -- Fechas y horas planeadas (fecha_inicio sigue siendo el arranque REAL,
        -- cuando todos firmaron; fecha_estimada es el día de entrega).
        ALTER TABLE proyectos ADD COLUMN IF NOT EXISTS inicio_plan TEXT;
        ALTER TABLE proyectos ADD COLUMN IF NOT EXISTS hora_inicio_plan TEXT;
        ALTER TABLE proyectos ADD COLUMN IF NOT EXISTS hora_entrega TEXT;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS hora_limite TEXT;
        -- Firma en persona (en el teléfono del administrador): nombre que
        -- escribió quien firmó y quién le pidió la firma.
        ALTER TABLE proyecto_firmas ADD COLUMN IF NOT EXISTS firmado_nombre TEXT;
        ALTER TABLE proyecto_firmas ADD COLUMN IF NOT EXISTS firmado_presencial_por INTEGER REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS calendario_token TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_dashboard BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS numero_empleado TEXT;
        -- Corrección de antigüedad SOLO dentro de tickets-ti, para cuando
        -- Microsip tiene mal la fecha de ingreso (típico: alguien hizo 3
        -- meses de prueba y Microsip solo cuenta desde que se le dio de
        -- alta ya formal, no desde que empezó de verdad). NO se escribe
        -- de vuelta a Microsip — aquí se recalcula el saldo de vacaciones
        -- con la fecha correcta usando el mínimo de la LFT, nada más para
        -- que RH sepa cuánto le corresponde de verdad.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS fecha_ingreso_ajustada TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS notas_ajuste_antiguedad TEXT;
        -- Mientras alguien tiene fecha_ingreso_ajustada activa, sus
        -- vacaciones se piden y registran AQUÍ (no en Microsip, porque
        -- Microsip todavía tiene la fecha mal) — en cuanto RH corrija la
        -- fecha en Microsip y quite el ajuste, se vuelve a pedir vacaciones
        -- normal desde Microsip y esta tabla se queda solo como historial.
        CREATE TABLE IF NOT EXISTS vacaciones_ajuste_usuario (
            id SERIAL PRIMARY KEY,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            fecha_inicio TEXT NOT NULL,
            dias NUMERIC NOT NULL,
            descripcion TEXT,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        -- Aprobación de RH: cuando el propio empleado pide sus vacaciones
        -- desde la app (solicitar_vacacion_ajuste_usuario), nace 'pendiente'
        -- y no cuenta como consumida hasta que RH la aprueba. Los registros
        -- que ya existían (y los que RH captura directo a nombre de alguien)
        -- se guardan/quedan como 'aprobada', porque ya eran definitivos.
        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS estado TEXT NOT NULL DEFAULT 'aprobada';
        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS resuelto_por_id INTEGER REFERENCES users(id);
        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS resuelto_en TEXT;
        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS respuesta_admin TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_entregas BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_checador_precio BOOLEAN NOT NULL DEFAULT TRUE;
        -- Inventarios a puerta abierta (app): contar sin cerrar la sucursal.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_inventarios BOOLEAN NOT NULL DEFAULT FALSE;
        CREATE TABLE IF NOT EXISTS inventarios_fisicos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            almacen_id INTEGER NOT NULL,
            almacen_nombre TEXT,
            nombre TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'abierto',
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            cerrado_por_id INTEGER REFERENCES users(id),
            cerrado_en TEXT,
            resumen_json TEXT,
            notas TEXT
        );
        -- Cada conteo guarda la "foto" de lo que Microsip decía que había de ese
        -- lote EN ESE MOMENTO: así lo que se venda después no altera la diferencia.
        CREATE TABLE IF NOT EXISTS inventario_conteos (
            id SERIAL PRIMARY KEY,
            inventario_id INTEGER NOT NULL REFERENCES inventarios_fisicos(id) ON DELETE CASCADE,
            articulo_id INTEGER NOT NULL,
            clave TEXT,
            nombre TEXT,
            seguimiento TEXT,
            lote TEXT,
            caducidad TEXT,
            lote_nuevo BOOLEAN NOT NULL DEFAULT FALSE,
            cantidad NUMERIC NOT NULL,
            teorico_lote NUMERIC,
            teorico_articulo NUMERIC,
            ultima_venta TEXT,
            ubicacion TEXT,
            nota TEXT,
            contado_por_id INTEGER REFERENCES users(id),
            contado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_inventario_conteos_inv ON inventario_conteos (inventario_id, articulo_id);
        -- Foto del producto (se toma en el inventario si no tiene). Por empresa y
        -- ARTICULO_ID de Microsip; se guarda como Data URL.
        -- Fecha en que se subió cada imagen de artículo en Microsip (Microsip no la guarda): se registra la
        -- primera vez que tickets-ti ve la imagen y ya no cambia.
        CREATE TABLE IF NOT EXISTS microsip_imagenes_fechas (
            empresa_id INTEGER NOT NULL,
            imagen_id BIGINT NOT NULL,
            articulo_id INTEGER,
            fecha TEXT,
            usuario TEXT,
            registrado_en TEXT NOT NULL,
            PRIMARY KEY (empresa_id, imagen_id)
        );
        CREATE TABLE IF NOT EXISTS articulos_imagenes (
            empresa_id INTEGER NOT NULL,
            articulo_id INTEGER NOT NULL,
            imagen TEXT NOT NULL,
            subida_por_id INTEGER REFERENCES users(id),
            subida_en TEXT NOT NULL,
            PRIMARY KEY (empresa_id, articulo_id)
        );
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_crm BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_asistente_ia BOOLEAN NOT NULL DEFAULT FALSE;
        -- Ver la ficha de empleado (salario, datos personales, vacaciones de
        -- Microsip) es más sensible que el resto de RH — permiso aparte,
        -- cerrado por default incluso para administradores, para poder
        -- dárselo solo a la persona encargada de RH y a nadie más.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_datos_empleado_rh BOOLEAN NOT NULL DEFAULT FALSE;
        -- Ver la pestaña 🕵️ Monitoreo (bitácora de actividad de empleados)
        -- es igual de sensible que Datos RH — permiso aparte, cerrado por
        -- default incluso para administradores, para dárselo solo a quien
        -- deba verlo. Aplica a cualquier empresa (no es exclusivo de una).
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_monitoreo BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_shopify BOOLEAN NOT NULL DEFAULT TRUE;
        -- A diferencia de los demás módulos (que arrancan abiertos para
        -- todos salvo excepción puntual), el CRM de Ventas es al revés:
        -- arranca CERRADO para todos los usuarios NUEVOS de aquí en
        -- adelante, y el administrador se lo da a mano solo a quien deba
        -- tenerlo. Los usuarios que ya existían de antes de este cambio
        -- se quedan con lo que tuvieran — revísalos una vez a mano en
        -- Administrar → Accesos si hace falta quitárselo a alguien.
        ALTER TABLE users ALTER COLUMN acceso_crm SET DEFAULT FALSE;

        CREATE TABLE IF NOT EXISTS crm_clientes (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            tipo TEXT NOT NULL DEFAULT 'prospecto',
            telefono TEXT,
            email TEXT,
            direccion TEXT,
            notas TEXT,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS crm_contactos (
            id SERIAL PRIMARY KEY,
            cliente_id INTEGER NOT NULL REFERENCES crm_clientes(id) ON DELETE CASCADE,
            nombre TEXT NOT NULL,
            puesto TEXT,
            telefono TEXT,
            email TEXT,
            es_principal BOOLEAN NOT NULL DEFAULT FALSE,
            creado_en TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS crm_oportunidades (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            cliente_id INTEGER NOT NULL REFERENCES crm_clientes(id) ON DELETE CASCADE,
            titulo TEXT NOT NULL,
            etapa TEXT NOT NULL DEFAULT 'nuevo',
            valor_estimado REAL,
            responsable_id INTEGER REFERENCES users(id),
            fecha_cierre_estimada TEXT,
            notas TEXT,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS crm_tareas (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            cliente_id INTEGER NOT NULL REFERENCES crm_clientes(id) ON DELETE CASCADE,
            oportunidad_id INTEGER REFERENCES crm_oportunidades(id) ON DELETE SET NULL,
            titulo TEXT NOT NULL,
            descripcion TEXT,
            fecha_vencimiento TEXT,
            completada BOOLEAN NOT NULL DEFAULT FALSE,
            asignado_a_id INTEGER REFERENCES users(id),
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS crm_interacciones (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            cliente_id INTEGER NOT NULL REFERENCES crm_clientes(id) ON DELETE CASCADE,
            contacto_id INTEGER REFERENCES crm_contactos(id) ON DELETE SET NULL,
            tipo TEXT NOT NULL DEFAULT 'nota',
            descripcion TEXT NOT NULL,
            usuario_id INTEGER REFERENCES users(id),
            fecha TEXT NOT NULL,
            creado_en TEXT NOT NULL
        );
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS microsip_cliente_id INTEGER;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS giro TEXT;

        -- Importación desde Kommo (CRM externo) -- una sola vez, no es una
        -- sincronización continua. crm_kommo_map guarda la equivalencia
        -- kommo_id -> id interno para que si se vuelve a correr la
        -- importación no se dupliquen registros (upsert), y para poder ligar
        -- notas/tareas al cliente correcto.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS kommo_subdominio TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS kommo_token TEXT;
        CREATE TABLE IF NOT EXISTS crm_kommo_map (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            kommo_tipo TEXT NOT NULL,
            kommo_id INTEGER NOT NULL,
            tickets_tabla TEXT NOT NULL,
            tickets_id INTEGER NOT NULL,
            cliente_id INTEGER,
            creado_en TEXT NOT NULL,
            UNIQUE(empresa_id, kommo_tipo, kommo_id)
        );

        -- Difusiones masivas por WhatsApp a clientes del CRM
        CREATE TABLE IF NOT EXISTS crm_difusiones (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            mensaje TEXT NOT NULL,
            filtro_tipo TEXT,
            filtro_giro TEXT,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            enviado_en TEXT,
            total_destinatarios INTEGER NOT NULL DEFAULT 0,
            total_enviados INTEGER NOT NULL DEFAULT 0,
            total_fallidos INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS crm_difusion_envios (
            id SERIAL PRIMARY KEY,
            difusion_id INTEGER NOT NULL REFERENCES crm_difusiones(id) ON DELETE CASCADE,
            cliente_id INTEGER REFERENCES crm_clientes(id) ON DELETE SET NULL,
            cliente_nombre TEXT NOT NULL,
            telefono TEXT,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            error TEXT,
            enviado_en TEXT
        );

        CREATE TABLE IF NOT EXISTS vehiculos_entrega (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            UNIQUE(empresa_id, nombre)
        );

        ALTER TABLE entregas ADD COLUMN IF NOT EXISTS horario TEXT;
        ALTER TABLE entregas ADD COLUMN IF NOT EXISTS vehiculo_id INTEGER REFERENCES vehiculos_entrega(id);
        ALTER TABLE entregas ADD COLUMN IF NOT EXISTS liga_mapa TEXT;
        ALTER TABLE entregas ADD COLUMN IF NOT EXISTS comentarios TEXT;
        ALTER TABLE entregas ADD COLUMN IF NOT EXISTS estatus_pago TEXT;
        ALTER TABLE entregas ADD COLUMN IF NOT EXISTS confirmado BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE entregas ADD COLUMN IF NOT EXISTS destino_lat DOUBLE PRECISION;
        ALTER TABLE entregas ADD COLUMN IF NOT EXISTS destino_lng DOUBLE PRECISION;

        CREATE TABLE IF NOT EXISTS entrega_configuracion (
            empresa_id INTEGER PRIMARY KEY REFERENCES empresas(id),
            cedis_direccion TEXT,
            cedis_lat DOUBLE PRECISION,
            cedis_lng DOUBLE PRECISION
        );

        CREATE TABLE IF NOT EXISTS terminos_personalizados (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            clave TEXT NOT NULL,
            valor TEXT NOT NULL,
            UNIQUE(empresa_id, clave)
        );

        CREATE TABLE IF NOT EXISTS entregas (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            folio TEXT NOT NULL,
            folio_pedido_microsip TEXT,
            cliente_nombre TEXT NOT NULL,
            cliente_direccion TEXT,
            cliente_telefono TEXT,
            equipo_descripcion TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            fecha_programada TEXT,
            motivo_rechazo TEXT,
            motivo_reagenda TEXT,
            receptor_nombre TEXT,
            receptor_puesto TEXT,
            firma_base64 TEXT,
            firmado_en TEXT,
            latitud TEXT,
            longitud TEXT,
            creado_por_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL,
            UNIQUE(empresa_id, folio)
        );

        CREATE TABLE IF NOT EXISTS entrega_checklist_items (
            id SERIAL PRIMARY KEY,
            entrega_id INTEGER NOT NULL REFERENCES entregas(id) ON DELETE CASCADE,
            texto TEXT NOT NULL,
            orden INTEGER NOT NULL DEFAULT 0,
            obligatorio BOOLEAN NOT NULL DEFAULT TRUE,
            completado BOOLEAN NOT NULL DEFAULT FALSE,
            completado_por_id INTEGER REFERENCES users(id),
            completado_en TEXT,
            agregado_en_sitio BOOLEAN NOT NULL DEFAULT FALSE
        );

        CREATE TABLE IF NOT EXISTS entrega_instaladores (
            id SERIAL PRIMARY KEY,
            entrega_id INTEGER NOT NULL REFERENCES entregas(id) ON DELETE CASCADE,
            instalador_id INTEGER NOT NULL REFERENCES users(id),
            asignado_en TEXT NOT NULL,
            UNIQUE(entrega_id, instalador_id)
        );

        CREATE TABLE IF NOT EXISTS entrega_historial (
            id SERIAL PRIMARY KEY,
            entrega_id INTEGER NOT NULL REFERENCES entregas(id) ON DELETE CASCADE,
            estatus_anterior TEXT,
            estatus_nuevo TEXT NOT NULL,
            comentario TEXT,
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS entrega_actualizaciones (
            id SERIAL PRIMARY KEY,
            entrega_id INTEGER NOT NULL REFERENCES entregas(id) ON DELETE CASCADE,
            autor_id INTEGER NOT NULL REFERENCES users(id),
            texto TEXT NOT NULL,
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS entrega_checklist_plantilla (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            texto TEXT NOT NULL,
            automatico BOOLEAN NOT NULL DEFAULT FALSE,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            orden INTEGER NOT NULL DEFAULT 0,
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS incidencias_rh (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            tipo TEXT NOT NULL,
            fecha_inicio TEXT NOT NULL,
            fecha_fin TEXT,
            motivo TEXT,
            foto_base64 TEXT,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            respuesta_admin TEXT,
            resuelto_por_id INTEGER REFERENCES users(id),
            resuelto_en TEXT,
            creado_en TEXT NOT NULL
        );

        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS horas REAL;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS firma_encargado_base64 TEXT;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS firma_encargado_en TEXT;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS firma_encargado_por_id INTEGER REFERENCES users(id);
        -- Cuando RH o el encargado de sucursal capturan la incidencia
        -- directamente a nombre de otro empleado (retroactiva: se le
        -- olvidó, se le robó/descompuso el celular, etc.) — queda quién
        -- la metió, distinto de a quién le pertenece (usuario_id).
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS registrado_por_id INTEGER REFERENCES users(id);
        -- Incapacidad del IMSS (tipo 'incapacidad'): los datos que pide Microsip Nómina →
        -- Incapacidades, y en qué registro de Microsip quedó al aprobarla RH.
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS incap_folio TEXT;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS incap_dias INTEGER;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS incap_ramo TEXT;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS incap_tipo_riesgo TEXT;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS incap_secuela TEXT;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS incap_control TEXT;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS microsip_incap_id INTEGER;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS microsip_base TEXT;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS microsip_error TEXT;
        ALTER TABLE incidencias_rh ADD COLUMN IF NOT EXISTS encargado_autorizo_en TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS rh_incap_codigos_json TEXT;

        CREATE TABLE IF NOT EXISTS horas_rh_movimientos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            incidencia_id INTEGER REFERENCES incidencias_rh(id),
            tipo TEXT NOT NULL,
            horas REAL NOT NULL,
            notas TEXT,
            registrado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        ALTER TABLE horas_rh_movimientos ADD COLUMN IF NOT EXISTS estado TEXT NOT NULL DEFAULT 'aprobado';
        ALTER TABLE horas_rh_movimientos ADD COLUMN IF NOT EXISTS fecha TEXT;
        ALTER TABLE horas_rh_movimientos ADD COLUMN IF NOT EXISTS firma_aprobacion_base64 TEXT;
        ALTER TABLE horas_rh_movimientos ADD COLUMN IF NOT EXISTS aprobado_por_id INTEGER REFERENCES users(id);
        ALTER TABLE horas_rh_movimientos ADD COLUMN IF NOT EXISTS aprobado_en TEXT;
        ALTER TABLE horas_rh_movimientos ADD COLUMN IF NOT EXISTS motivo_rechazo TEXT;

        CREATE TABLE IF NOT EXISTS cursos_rh (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            descripcion TEXT,
            puesto_objetivo TEXT,
            creado_por_id INTEGER NOT NULL REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );
        ALTER TABLE cursos_rh ADD COLUMN IF NOT EXISTS dias_duracion INTEGER;
        ALTER TABLE cursos_rh ADD COLUMN IF NOT EXISTS fecha_limite TEXT;

        CREATE TABLE IF NOT EXISTS curso_bitacora (
            id SERIAL PRIMARY KEY,
            curso_id INTEGER NOT NULL REFERENCES cursos_rh(id) ON DELETE CASCADE,
            autor_id INTEGER REFERENCES users(id),
            texto TEXT NOT NULL,
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS curso_participantes (
            id SERIAL PRIMARY KEY,
            curso_id INTEGER NOT NULL REFERENCES cursos_rh(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            agregado_automaticamente BOOLEAN NOT NULL DEFAULT FALSE,
            agregado_en TEXT NOT NULL,
            UNIQUE(curso_id, usuario_id)
        );

        CREATE TABLE IF NOT EXISTS curso_firmas (
            id SERIAL PRIMARY KEY,
            curso_id INTEGER NOT NULL REFERENCES cursos_rh(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            firma_base64 TEXT NOT NULL,
            completado_en TEXT NOT NULL,
            UNIQUE(curso_id, usuario_id)
        );
        ALTER TABLE curso_firmas ADD COLUMN IF NOT EXISTS evidencia_base64 TEXT;
        ALTER TABLE curso_firmas ADD COLUMN IF NOT EXISTS evidencia_nombre TEXT;

        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS sucursal_id INTEGER REFERENCES sucursales_reparacion(id);
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS asesor_recibe TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS marca TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS modelo TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS numero_serie TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS fecha_folio_adquisicion TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS garantia BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS falla_reportada TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS estado_fisico TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS accesorios_entregados TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_recepcion TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS estado TEXT NOT NULL DEFAULT 'en_diagnostico';
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS fecha_recepcion TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS diagnostico TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS autorizacion_precio BOOLEAN;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS autorizacion_medio TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS fecha_autorizacion TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS folio_solicitud_traspaso TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS costo_paqueteria REAL NOT NULL DEFAULT 0;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS conclusion TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS recomendaciones TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS responsable_diagnostico_id INTEGER REFERENCES users(id);
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS fecha_envio_proveedor TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS fecha_entrega TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS observaciones_entrega TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_entrega TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_salida TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_salida_por_id INTEGER REFERENCES users(id);
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_salida_en TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_ingreso_sucursal TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_ingreso_por_id INTEGER REFERENCES users(id);
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_ingreso_en TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS fecha_adquisicion TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS folio_adquisicion TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS chofer_nombre TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_chofer TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_chofer_por_id INTEGER REFERENCES users(id);
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS firma_chofer_en TEXT;
        ALTER TABLE reparaciones ADD COLUMN IF NOT EXISTS diagnostico_bloqueado BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS politicas_texto TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS tema TEXT NOT NULL DEFAULT 'oscuro';
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS color_acento TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS fondo_color TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS fondo_base64 TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_host TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_puerto INTEGER DEFAULT 3050;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_ruta_db TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_usuario TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_password TEXT;
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS departamento TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS sucursal_id INTEGER REFERENCES sucursales_reparacion(id);
        ALTER TABLE equipos ADD COLUMN IF NOT EXISTS sucursal_id INTEGER REFERENCES sucursales_reparacion(id);
        ALTER TABLE equipos ADD COLUMN IF NOT EXISTS usuario_id INTEGER REFERENCES users(id);
        ALTER TABLE equipos ADD COLUMN IF NOT EXISTS usuario_microsip TEXT;
        ALTER TABLE equipos ADD COLUMN IF NOT EXISTS password_microsip TEXT;
        ALTER TABLE equipos ADD COLUMN IF NOT EXISTS firma_responsiva_base64 TEXT;
        ALTER TABLE equipos ADD COLUMN IF NOT EXISTS firma_responsiva_en TEXT;
        -- Kit: accesorios que van con el equipo (teclado, mouse, regulador…) en la misma ficha y responsiva.
        ALTER TABLE equipos ADD COLUMN IF NOT EXISTS accesorios JSONB;
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS telefonos TEXT;
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS notas TEXT;
        -- Marca cuál sucursal ES el laboratorio central (a diferencia de las
        -- demás, que solo reciben/entregan trabajos de ahí). Debe haber a lo
        -- más una por empresa, pero no se fuerza en base de datos para no
        -- complicar el ALTER — se valida al marcarla desde Administrar.
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS es_laboratorio BOOLEAN NOT NULL DEFAULT FALSE;

        -- Sucursal default donde un ESTUDIANTE recoge su trabajo terminado
        -- (no necesariamente la misma que el laboratorio donde se fabrica) --
        -- el estudiante puede cambiarla por cualquier otra sucursal activa al
        -- crear su trabajo. Igual que es_laboratorio, a lo más una por empresa.
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS es_recogida_default_estudiantes BOOLEAN NOT NULL DEFAULT FALSE;
        -- Almacén de Microsip de la sucursal (para 'Mi pedido' del encargado). Vacío = se busca por nombre.
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS microsip_almacen_id INTEGER;
        -- Sugerencia de compras: qué caja y qué pieza suelta son el mismo producto (ej. lidocaína C/50 y su cartucho).
        CREATE TABLE IF NOT EXISTS surtido_cajas_piezas (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            caja_id INTEGER NOT NULL,
            pieza_id INTEGER NOT NULL,
            piezas INTEGER NOT NULL DEFAULT 0,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            actualizado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            actualizado_en TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_surtido_cajas_piezas ON surtido_cajas_piezas (empresa_id, caja_id);

        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS numero_serie TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS marca TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS modelo TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS anio INTEGER;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS placa TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS kilometraje INTEGER;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS notas TEXT;

        CREATE TABLE IF NOT EXISTS mantenimientos_vehiculo (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            vehiculo_id INTEGER NOT NULL REFERENCES vehiculos_entrega(id) ON DELETE CASCADE,
            tipo TEXT NOT NULL DEFAULT 'preventivo',
            descripcion TEXT NOT NULL,
            fecha_programada TEXT NOT NULL,
            frecuencia TEXT NOT NULL DEFAULT 'unica',
            estado TEXT NOT NULL DEFAULT 'pendiente',
            realizado_en TEXT,
            realizado_por TEXT,
            notas TEXT,
            creado_en TEXT NOT NULL,
            ticket_id INTEGER REFERENCES tickets(id),
            responsable_id INTEGER REFERENCES users(id),
            creado_por_id INTEGER REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS proyecto_tarea_usuarios (
            tarea_id INTEGER NOT NULL REFERENCES proyecto_tareas(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            PRIMARY KEY (tarea_id, usuario_id)
        );

        ALTER TABLE proyecto_tareas ALTER COLUMN usuario_id DROP NOT NULL;

        -- Datos fiscales/documentales del vehículo (seguro, factura, tarjeta
        -- de circulación, verificación) — tomados del formato que ya llevaba
        -- la empresa en Excel para su flotilla.
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS razon_social TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS combustible TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS numero_factura TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS aseguradora TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS numero_poliza TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS vigencia_poliza TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS numero_tarjeta_circulacion TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS aplica_verificacion BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS periodo_verificacion_1 TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS periodo_verificacion_2 TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS chofer_habitual_id INTEGER REFERENCES users(id);

        -- Datos del chofer (persona) — se guardan en el propio usuario, para
        -- reutilizar el sistema de usuarios que ya existe (un instalador YA
        -- es un usuario) en vez de duplicar personas en otra tabla.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS rfc TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS curp TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS numero_licencia TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS tipo_licencia TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS vigencia_licencia TEXT;

        -- Kilometraje específico de cada servicio realizado, y a qué
        -- kilometraje toca el siguiente — para dar seguimiento real
        -- (ej. "cambio de aceite cada 10,000 km"), no solo por fecha.
        ALTER TABLE mantenimientos_vehiculo ADD COLUMN IF NOT EXISTS kilometraje_en_servicio INTEGER;
        ALTER TABLE mantenimientos_vehiculo ADD COLUMN IF NOT EXISTS kilometraje_proximo_servicio INTEGER;

        -- Rastreo GPS en vivo (Geotab / A&T): credenciales por empresa,
        -- qué dispositivo Geotab corresponde a cada vehículo, y la liga
        -- pública de seguimiento por entrega (como las apps de comida).
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS geotab_database TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS geotab_usuario TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS geotab_password TEXT;
        ALTER TABLE vehiculos_entrega ADD COLUMN IF NOT EXISTS geotab_device_id TEXT;
        ALTER TABLE entregas ADD COLUMN IF NOT EXISTS token_seguimiento TEXT UNIQUE;

        -- Geocodificación (dirección de texto -> lat/lng) con LocationIQ:
        -- llave propia por empresa, para no depender del Nominatim público
        -- compartido (que en Render se bloquea seguido por IP compartida).
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS locationiq_api_key TEXT;

        -- Asistente de IA flotante (nombre personalizable por empresa, ej. "Mouse")
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS nombre_asistente_ia TEXT NOT NULL DEFAULT 'Mouse';

        -- Módulos habilitados a nivel EMPRESA (independiente del permiso
        -- de cada usuario) — si la empresa no tiene el módulo, nadie de
        -- ahí lo ve, sin importar su permiso individual. Todas arrancan
        -- en TRUE para no romper nada de lo que ya funcionaba.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_equipos BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_compras BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_rh BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_dashboard BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_reparaciones BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_laboratorio BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_entregas BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_checador_precio BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_marketing BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_crm BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_asistente_ia BOOLEAN NOT NULL DEFAULT TRUE;
        -- Laboratorio: link publico de registro para que los estudiantes den
        -- de alta su propia cuenta (Fase 1 del portal de estudiantes) -- igual
        -- que codigo_turnos, un solo codigo secreto por empresa.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS codigo_estudiantes_laboratorio TEXT UNIQUE;

        -- Chatbot de WhatsApp para CLIENTES (distinto de Mouse, que es
        -- interno) — apagado por default, es una capacidad nueva de cara
        -- al público que hay que prender a propósito.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS chatbot_whatsapp_activo BOOLEAN NOT NULL DEFAULT FALSE;

        -- WhatsApp (Twilio) PROPIO por empresa — si una empresa no
        -- configura el suyo, se usan las variables de entorno globales
        -- de respaldo (así Mark·Inc, que ya usaba las globales, sigue
        -- funcionando igual sin tener que configurar nada de nuevo).
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS whatsapp_account_sid TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS whatsapp_auth_token TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS whatsapp_from TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS whatsapp_template_sid TEXT;

        -- Shopify (ventas de la tienda en línea), propio por empresa
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS shopify_shop_domain TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS shopify_access_token TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS shopify_client_id TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS shopify_client_secret TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS shopify_oauth_state TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_shopify BOOLEAN NOT NULL DEFAULT TRUE;

        -- DS Core (Dentsply Sirona) -- conexión ÚNICA por empresa, como
        -- cuenta de servicio del laboratorio (no un login por estudiante),
        -- para poder jalar pedidos por el código que da el maestro.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS dscore_base_host TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS dscore_client_id TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS dscore_client_secret TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS dscore_access_token TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS dscore_refresh_token TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS dscore_token_expira_en TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS dscore_oauth_state TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS dscore_oauth_code_verifier TEXT;

        -- Sincronización automática del respaldo de inventario (configurable
        -- desde la propia app, sin variables de entorno ni cron externo —
        -- corre dentro del proceso de la app vía APScheduler).
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS sync_inventario_activo BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS sync_inventario_hora INTEGER NOT NULL DEFAULT 3;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS sync_inventario_ultima_fecha TEXT;

        -- Consumo de IA/WhatsApp por empresa, para que el superadmin vea
        -- cuánto usa cada una (cuenta centralizada de IA, cobro interno).
        CREATE TABLE IF NOT EXISTS consumo_recursos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER REFERENCES empresas(id),
            tipo TEXT NOT NULL,
            cantidad NUMERIC NOT NULL DEFAULT 1,
            unidad TEXT NOT NULL DEFAULT 'llamada',
            costo_estimado_usd NUMERIC,
            detalle TEXT,
            creado_en TEXT NOT NULL
        );

        -- Empleados nuevos que todavía NO están en Microsip/IMSS (los
        -- primeros 3 meses de prueba). Mientras tanto, sus vacaciones se
        -- calculan por la Ley Federal del Trabajo y se registran aquí a
        -- mano — en cuanto RH los da de alta en Microsip/IMSS, ese ya
        -- empieza a llevar el control real y este registro se marca como
        -- "pasado a Microsip".
        CREATE TABLE IF NOT EXISTS empleados_prueba (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre_completo TEXT NOT NULL,
            puesto TEXT,
            telefono TEXT,
            email TEXT,
            fecha_ingreso TEXT NOT NULL,
            estatus TEXT NOT NULL DEFAULT 'prueba',  -- 'prueba' | 'alta_microsip' | 'baja'
            numero_empleado_microsip TEXT,
            fecha_alta_microsip TEXT,
            notas TEXT,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS empleado_prueba_vacaciones (
            id SERIAL PRIMARY KEY,
            empleado_prueba_id INTEGER NOT NULL REFERENCES empleados_prueba(id) ON DELETE CASCADE,
            fecha_inicio TEXT NOT NULL,
            dias NUMERIC NOT NULL,
            descripcion TEXT,
            registrado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );

        -- Cuando a un empleado en prueba se le crea su cuenta de usuario del
        -- sistema (Administrar → Accesos), queda vinculado aquí para no
        -- volver a ofrecerlo en el selector ni duplicar su registro.
        ALTER TABLE empleados_prueba ADD COLUMN IF NOT EXISTS usuario_id INTEGER REFERENCES users(id);
        -- Los 3 meses de prueba no son fijos: se pueden extender caso por
        -- caso, o dejar en NULL si esa persona simplemente nunca se va a
        -- dar de alta en Microsip/IMSS (prueba indefinida, sin fecha límite).
        ALTER TABLE empleados_prueba ADD COLUMN IF NOT EXISTS dias_prueba INTEGER DEFAULT 90;
        -- Por default los días que le corresponden se calculan solos con el
        -- mínimo de la LFT; si la empresa decide darle más (o menos) a mano,
        -- se captura aquí y ese valor manda en vez del cálculo automático.
        ALTER TABLE empleados_prueba ADD COLUMN IF NOT EXISTS dias_otorgados_manual NUMERIC;
        -- Empleados en prueba con usuario ligado: piden sus vacaciones desde la
        -- app (estado 'pendiente') y RH las aprueba. Lo que RH registra a mano
        -- y todo lo anterior queda como 'aprobada'.
        ALTER TABLE empleado_prueba_vacaciones ADD COLUMN IF NOT EXISTS estado TEXT NOT NULL DEFAULT 'aprobada';
        ALTER TABLE empleado_prueba_vacaciones ADD COLUMN IF NOT EXISTS solicitado_por_id INTEGER REFERENCES users(id);
        ALTER TABLE empleado_prueba_vacaciones ADD COLUMN IF NOT EXISTS resuelto_por_id INTEGER REFERENCES users(id);
        ALTER TABLE empleado_prueba_vacaciones ADD COLUMN IF NOT EXISTS resuelto_en TEXT;
        ALTER TABLE empleado_prueba_vacaciones ADD COLUMN IF NOT EXISTS respuesta_admin TEXT;

        -- Capacitación obligatoria (RH): materiales (PDF subido o video por
        -- link) que TODO usuario de la empresa debe ver/leer, con checklist
        -- de quién ya lo hizo. Se puede posponer para verlo después, pero
        -- no se puede descartar del todo hasta marcarlo como visto.
        CREATE TABLE IF NOT EXISTS capacitacion_materiales (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            titulo TEXT NOT NULL,
            descripcion TEXT,
            tipo TEXT NOT NULL,  -- 'pdf' | 'video'
            archivo_base64 TEXT,  -- si tipo='pdf'
            archivo_nombre TEXT,
            video_url TEXT,  -- si tipo='video' (YouTube/Drive/Vimeo)
            orden INTEGER NOT NULL DEFAULT 0,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            creado_por TEXT,
            creado_en TEXT NOT NULL
        );
        -- 'todos' (default, para cualquiera de la empresa) o 'segmentado'
        -- (solo para quien caiga en al menos uno de los 3 catálogos de
        -- abajo — departamento, sucursal o empleado puntual; es un OR
        -- entre los tres, no un AND).
        ALTER TABLE capacitacion_materiales ADD COLUMN IF NOT EXISTS audiencia_tipo TEXT NOT NULL DEFAULT 'todos';
        CREATE TABLE IF NOT EXISTS capacitacion_material_departamentos (
            material_id INTEGER NOT NULL REFERENCES capacitacion_materiales(id) ON DELETE CASCADE,
            departamento TEXT NOT NULL,
            PRIMARY KEY (material_id, departamento)
        );
        CREATE TABLE IF NOT EXISTS capacitacion_material_sucursales (
            material_id INTEGER NOT NULL REFERENCES capacitacion_materiales(id) ON DELETE CASCADE,
            sucursal_id INTEGER NOT NULL REFERENCES sucursales_reparacion(id) ON DELETE CASCADE,
            PRIMARY KEY (material_id, sucursal_id)
        );
        CREATE TABLE IF NOT EXISTS capacitacion_material_usuarios (
            material_id INTEGER NOT NULL REFERENCES capacitacion_materiales(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            PRIMARY KEY (material_id, usuario_id)
        );
        CREATE TABLE IF NOT EXISTS capacitacion_progreso (
            id SERIAL PRIMARY KEY,
            material_id INTEGER NOT NULL REFERENCES capacitacion_materiales(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            visto_en TEXT NOT NULL,
            UNIQUE(material_id, usuario_id)
        );
        -- Firma de enterado (Bienvenido): cada documento puede pedir que la
        -- persona firme que lo leyó/vio y lo entendió. Por default TODOS lo
        -- piden (la idea es que todos, sí o sí, firmen). Mientras falte la
        -- firma el material sigue contando como pendiente aunque ya se haya
        -- abierto. La firma queda guardada (imagen PNG, nombre que escribió,
        -- fecha, desde dónde) como evidencia para RH / auditoría.
        ALTER TABLE capacitacion_materiales ADD COLUMN IF NOT EXISTS requiere_firma BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE capacitacion_progreso ADD COLUMN IF NOT EXISTS firma_base64 TEXT;
        ALTER TABLE capacitacion_progreso ADD COLUMN IF NOT EXISTS firma_nombre TEXT;
        ALTER TABLE capacitacion_progreso ADD COLUMN IF NOT EXISTS firmado_en TEXT;
        ALTER TABLE capacitacion_progreso ADD COLUMN IF NOT EXISTS firma_origen TEXT;
        ALTER TABLE capacitacion_progreso ADD COLUMN IF NOT EXISTS firma_ip TEXT;


        -- Reportador: diseño personalizado de PDFs por empresa (Fase 1:
        -- solo "cotizacion" — bloques reordenables, mostrar/ocultar, tamaño
        -- de letra, y texto del pie de página). config_json guarda la
        -- estructura completa; sin fila aquí, se usa el diseño de fábrica.
        CREATE TABLE IF NOT EXISTS plantillas_pdf (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            tipo_documento TEXT NOT NULL,
            config_json TEXT NOT NULL,
            actualizado_por_id INTEGER REFERENCES users(id),
            actualizado_en TEXT NOT NULL,
            UNIQUE(empresa_id, tipo_documento)
        );

        -- Respaldo local de inventario (artículos + existencias) por si se
        -- pierde la conexión con Microsip — foto completa, se reemplaza
        -- entera en cada sincronización (no es incremental).
        CREATE TABLE IF NOT EXISTS inventario_cache (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            almacen_id INTEGER NOT NULL,
            almacen_nombre TEXT,
            articulo_id INTEGER NOT NULL,
            nombre TEXT,
            clave TEXT,
            existencia NUMERIC NOT NULL DEFAULT 0,
            costo_unitario NUMERIC,
            precio_venta NUMERIC
        );
        CREATE INDEX IF NOT EXISTS idx_inventario_cache_empresa_almacen ON inventario_cache(empresa_id, almacen_id);
        CREATE TABLE IF NOT EXISTS inventario_cache_meta (
            empresa_id INTEGER PRIMARY KEY REFERENCES empresas(id),
            actualizado_en TEXT NOT NULL,
            total_filas INTEGER,
            actualizado_por TEXT
        );

        -- Conocimiento que el administrador le "enseña" a mano al asistente
        -- (datos/reglas propias de la empresa que Claude no podría saber
        -- solo, ej. "el horario de atención es de 9am a 6pm").
        CREATE TABLE IF NOT EXISTS asistente_conocimiento (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            texto TEXT NOT NULL,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );

        -- Cotizador (dentro de Checador de precio): cotizaciones que se
        -- pueden jalar de Microsip y editar (agregar/quitar artículos, mezclar
        -- artículos de Microsip con artículos manuales), guardadas en la app
        -- (no se escriben de vuelta a Microsip).
        CREATE TABLE IF NOT EXISTS cotizaciones (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            folio TEXT NOT NULL,
            cliente_nombre TEXT NOT NULL,
            cliente_direccion TEXT,
            cliente_telefono TEXT,
            folio_microsip_origen TEXT,
            notas TEXT,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );

CREATE TABLE IF NOT EXISTS cotizacion_items (
            id SERIAL PRIMARY KEY,
            cotizacion_id INTEGER NOT NULL REFERENCES cotizaciones(id) ON DELETE CASCADE,
            articulo_id INTEGER,
            clave TEXT,
            nombre TEXT NOT NULL,
            cantidad NUMERIC NOT NULL DEFAULT 1,
            precio_unitario NUMERIC NOT NULL DEFAULT 0,
            orden INTEGER NOT NULL DEFAULT 0,
            descuento_pct NUMERIC NOT NULL DEFAULT 0,
            nota TEXT
        );

        CREATE TABLE IF NOT EXISTS promociones (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            descripcion TEXT,
            imagen_base64 TEXT,
            activa BOOLEAN NOT NULL DEFAULT TRUE,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS promocion_items (
            id SERIAL PRIMARY KEY,
            promocion_id INTEGER NOT NULL REFERENCES promociones(id) ON DELETE CASCADE,
            articulo_id INTEGER,
            clave TEXT,
            nombre TEXT NOT NULL,
            cantidad NUMERIC NOT NULL DEFAULT 1,
            precio_promocional NUMERIC NOT NULL DEFAULT 0,
            orden INTEGER NOT NULL DEFAULT 0
        );

        -- Token público para la impresión Bluetooth (Star PassPRNT): la app
        -- PassPRNT hace su propia petición HTTP para traer el recibo, sin
        -- mandar el token de sesión de la app — necesita una liga corta y
        -- pública (no adivinable) que apunte solo a ESA cotización.
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS token_impresion TEXT UNIQUE;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS tipo_cliente TEXT NOT NULL DEFAULT 'publico';
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS meses_msi INTEGER;

        -- Cotizador visual (dentro de Checador de precio): equipos armables
        -- (producto principal + accesorios, cada uno con su foto y su
        -- posición encima de la foto principal). config_json guarda todo el
        -- armado (incluidas las fotos ya reducidas, como texto base64).
        CREATE TABLE IF NOT EXISTS cotizador_visual_kits (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            miniatura TEXT,
            config_json TEXT NOT NULL,
            actualizado_por_id INTEGER REFERENCES users(id),
            actualizado_en TEXT NOT NULL
        );

        -- La imagen ya armada (equipo + accesorios elegidos) de una
        -- cotización hecha desde el Cotizador visual. Tabla aparte para que
        -- la lista de cotizaciones no cargue la imagen de cada una.
        CREATE TABLE IF NOT EXISTS cotizacion_imagen_visual (
            cotizacion_id INTEGER PRIMARY KEY REFERENCES cotizaciones(id) ON DELETE CASCADE,
            imagen_base64 TEXT NOT NULL,
            config_json TEXT
        );
        ALTER TABLE cotizacion_items ADD COLUMN IF NOT EXISTS descuento_pct NUMERIC NOT NULL DEFAULT 0;
        ALTER TABLE cotizacion_items ADD COLUMN IF NOT EXISTS nota TEXT;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS estatus TEXT NOT NULL DEFAULT 'creada';
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS fecha_seguimiento DATE;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS vigencia_hasta DATE;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS oportunidad_id INTEGER REFERENCES crm_oportunidades(id);
        -- Si se borra el cliente/oportunidad del CRM, la cotización NO se
        -- borra (es un documento de venta real) — solo se desliga.
        ALTER TABLE cotizaciones DROP CONSTRAINT IF EXISTS cotizaciones_oportunidad_id_fkey;
        ALTER TABLE cotizaciones ADD CONSTRAINT cotizaciones_oportunidad_id_fkey
            FOREIGN KEY (oportunidad_id) REFERENCES crm_oportunidades(id) ON DELETE SET NULL;
        -- Ventas (app de iPad / Checador): la cotización puede quedar ligada
        -- directo a un cliente del CRM (además de por oportunidad), y cada
        -- WhatsApp automático que se manda por la API de Meta queda aquí con
        -- su estatus (enviado / entregado / leído / falló).
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS cliente_crm_id INTEGER REFERENCES crm_clientes(id) ON DELETE SET NULL;
        CREATE TABLE IF NOT EXISTS whatsapp_envios (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            cliente_crm_id INTEGER REFERENCES crm_clientes(id) ON DELETE SET NULL,
            cotizacion_id INTEGER REFERENCES cotizaciones(id) ON DELETE SET NULL,
            telefono TEXT NOT NULL,
            tipo TEXT NOT NULL,
            wamid TEXT,
            estatus TEXT NOT NULL,
            error TEXT,
            usuario_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_whatsapp_envios_wamid ON whatsapp_envios(wamid);
        -- Asistencia: checadas del reloj checador (ZKTeco vía BioTime Pro)
        -- y horario de cada empleado para calcular retardos y faltas.
        CREATE TABLE IF NOT EXISTS rh_checadas (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            codigo_empleado TEXT NOT NULL,
            nombre_checador TEXT,
            fecha_hora TIMESTAMP NOT NULL,
            tipo TEXT,
            dispositivo TEXT,
            area TEXT,
            origen TEXT NOT NULL,
            equipo TEXT,
            creado_en TEXT NOT NULL,
            UNIQUE (empresa_id, codigo_empleado, fecha_hora)
        );
        CREATE INDEX IF NOT EXISTS idx_rh_checadas_fecha ON rh_checadas(empresa_id, fecha_hora);
        -- Checadores ZKTeco conectados directo por ADMS (sin PC en medio).
        -- empresa_id NULL = se conectó pero nadie lo ha vinculado.
        CREATE TABLE IF NOT EXISTS rh_checadores (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER REFERENCES empresas(id),
            sn TEXT NOT NULL UNIQUE,
            nombre TEXT,
            sucursal TEXT,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            ultima_conexion TEXT,
            ultima_ip TEXT,
            ultima_checada TEXT,
            total_checadas INTEGER NOT NULL DEFAULT 0,
            info TEXT,
            creado_en TEXT NOT NULL
        );
        ALTER TABLE rh_checadores ADD COLUMN IF NOT EXISTS usuarios_pedidos_en TEXT;
        -- Diagnóstico de fotos de checadas: cuántas llegaron, el último intento y si alguna no se pudo leer.
        ALTER TABLE rh_checadores ADD COLUMN IF NOT EXISTS fotos_recibidas INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE rh_checadores ADD COLUMN IF NOT EXISTS ultima_foto_intento TEXT;
        ALTER TABLE rh_checadores ADD COLUMN IF NOT EXISTS error_foto TEXT;
        ALTER TABLE rh_checadores ADD COLUMN IF NOT EXISTS tablas_recibidas TEXT;
        -- Número de la persona en el checador -> usuario (cuando no es igual a su número de empleado).
        CREATE TABLE IF NOT EXISTS rh_codigos_checador (
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            codigo TEXT NOT NULL,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            creado_en TEXT NOT NULL,
            PRIMARY KEY (empresa_id, codigo)
        );
        -- Personas de CADA checador: el mismo número puede ser otra persona en otro checador,
        -- por eso la llave es (checador, número). RH las liga a un usuario y puede corregir el nombre.
        CREATE TABLE IF NOT EXISTS rh_checador_gente (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            sn TEXT NOT NULL,
            codigo TEXT NOT NULL,
            nombre_checador TEXT,
            nombre TEXT,
            usuario_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            foto TEXT,
            foto_en TEXT,
            ligado_por INTEGER REFERENCES users(id) ON DELETE SET NULL,
            ligado_en TEXT,
            actualizado_en TEXT NOT NULL,
            UNIQUE (empresa_id, sn, codigo)
        );
        CREATE INDEX IF NOT EXISTS idx_rh_checador_gente_usuario ON rh_checador_gente(usuario_id);
        ALTER TABLE rh_checador_gente ADD COLUMN IF NOT EXISTS datos_usuario TEXT;
        ALTER TABLE rh_checador_gente ADD COLUMN IF NOT EXISTS en_checador BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE rh_checador_gente ADD COLUMN IF NOT EXISTS creado_por_red BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE rh_checador_gente ADD COLUMN IF NOT EXISTS baja_en TEXT;
        ALTER TABLE rh_checador_gente ADD COLUMN IF NOT EXISTS foto_origen TEXT;
        -- "Apartado" = RH tiene duda de quién es: se desliga, no cuenta checadas y el sistema no lo toca
        -- (no se liga solo, no se renumera, no se copia a la red) hasta que lo liberen.
        ALTER TABLE rh_checador_gente ADD COLUMN IF NOT EXISTS apartado_en TEXT;
        ALTER TABLE rh_checador_gente ADD COLUMN IF NOT EXISTS apartado_nota TEXT;
        ALTER TABLE rh_checador_gente ADD COLUMN IF NOT EXISTS apartado_usuario_id INTEGER;
        ALTER TABLE rh_checador_gente ADD COLUMN IF NOT EXISTS apartado_por INTEGER;
        -- Foto que toma el checador en CADA checada (ATTPHOTO), para revisar el día que checó quien debía.
        -- Se guardan DIAS_FOTOS_CHECADA días; las marcadas "no coincide" se conservan.
        CREATE TABLE IF NOT EXISTS rh_checada_fotos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            sn TEXT NOT NULL,
            codigo TEXT NOT NULL,
            fecha_hora TIMESTAMP NOT NULL,
            foto TEXT NOT NULL,
            revision TEXT,
            nota TEXT,
            revisado_por INTEGER,
            revisado_en TEXT,
            creado_en TEXT NOT NULL,
            UNIQUE (empresa_id, sn, codigo, fecha_hora)
        );
        CREATE INDEX IF NOT EXISTS idx_rh_checada_fotos_fecha ON rh_checada_fotos(empresa_id, fecha_hora);
        -- Huellas / caras de cada persona en cada checador (tal como las manda el checador),
        -- para copiarlas a los demás checadores ("red").
        CREATE TABLE IF NOT EXISTS rh_checador_plantillas (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            sn TEXT NOT NULL,
            codigo TEXT NOT NULL,
            tabla TEXT NOT NULL,
            indice TEXT NOT NULL,
            linea TEXT NOT NULL,
            actualizado_en TEXT NOT NULL,
            UNIQUE (empresa_id, sn, codigo, tabla, indice)
        );
        -- Comandos pendientes para mandar a un checador (se entregan en /iclock/getrequest).
        CREATE TABLE IF NOT EXISTS rh_checador_comandos (
            id SERIAL PRIMARY KEY,
            sn TEXT NOT NULL,
            comando TEXT NOT NULL,
            creado_en TEXT NOT NULL,
            enviado_en TEXT,
            resultado TEXT
        );
        -- Nombres que trae cada checador para cada número (los manda el propio checador).
        CREATE TABLE IF NOT EXISTS rh_checador_personas (
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            codigo TEXT NOT NULL,
            nombre TEXT,
            sn TEXT,
            actualizado_en TEXT NOT NULL,
            PRIMARY KEY (empresa_id, codigo)
        );
        CREATE TABLE IF NOT EXISTS rh_horarios (
            usuario_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            hora_entrada TEXT NOT NULL,
            hora_salida TEXT NOT NULL,
            dias TEXT NOT NULL,
            tolerancia_min INTEGER NOT NULL DEFAULT 10,
            actualizado_en TEXT
        );
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS checador_token TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS checador_ultima_sync TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS checador_ultimo_equipo TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS checador_horario_json TEXT;
        -- Horario por sucursal (no todas tienen el mismo): el de la persona manda,
        -- si no tiene, el de su sucursal, y si tampoco, el general.
        ALTER TABLE rh_horarios ADD COLUMN IF NOT EXISTS comida_min INTEGER;
        CREATE TABLE IF NOT EXISTS rh_horarios_sucursal (
            sucursal_id INTEGER PRIMARY KEY REFERENCES sucursales_reparacion(id) ON DELETE CASCADE,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            hora_entrada TEXT NOT NULL,
            hora_salida TEXT NOT NULL,
            dias TEXT NOT NULL,
            tolerancia_min INTEGER NOT NULL DEFAULT 5,
            comida_min INTEGER NOT NULL DEFAULT 60,
            actualizado_en TEXT
        );
        -- Días con horario distinto (ej. viernes y sábado): {"5": {hora_entrada, hora_salida, comida_min}}.
        ALTER TABLE rh_horarios ADD COLUMN IF NOT EXISTS por_dia_json TEXT;
        ALTER TABLE rh_horarios_sucursal ADD COLUMN IF NOT EXISTS por_dia_json TEXT;
        -- RH decide quién puede ver su propia asistencia en la app/web.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS ver_mi_asistencia BOOLEAN NOT NULL DEFAULT TRUE;
        -- La tolerancia de entrada pasa a 5 min (antes 10): se aplica una sola vez por empresa.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS tolerancia_5_aplicada BOOLEAN NOT NULL DEFAULT FALSE;
        UPDATE rh_horarios SET tolerancia_min = 5
         WHERE empresa_id IN (SELECT id FROM empresas WHERE tolerancia_5_aplicada = FALSE);
        UPDATE empresas SET checador_horario_json = regexp_replace(checador_horario_json, '"tolerancia_min": *[0-9]+', '"tolerancia_min": 5')
         WHERE tolerancia_5_aplicada = FALSE AND checador_horario_json IS NOT NULL;
        UPDATE empresas SET tolerancia_5_aplicada = TRUE WHERE tolerancia_5_aplicada = FALSE;
        ALTER TABLE empresas ALTER COLUMN tolerancia_5_aplicada SET DEFAULT TRUE;
        -- Aceptación de cotizaciones: datos fiscales del cliente (CRM),
        -- su Constancia de Situación Fiscal, y el flete de instalación
        -- (horas de manejo × precio por hora que pone el administrador).
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS rfc TEXT;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS razon_social TEXT;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS regimen_fiscal TEXT;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS uso_cfdi TEXT;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS codigo_postal TEXT;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS domicilio_fiscal TEXT;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS municipio TEXT;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS estado TEXT;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS correo_factura TEXT;
        ALTER TABLE crm_clientes ADD COLUMN IF NOT EXISTS requiere_factura BOOLEAN;
        CREATE TABLE IF NOT EXISTS crm_constancias_fiscales (
            cliente_id INTEGER PRIMARY KEY REFERENCES crm_clientes(id) ON DELETE CASCADE,
            nombre_archivo TEXT,
            archivo_base64 TEXT NOT NULL,
            subido_por_id INTEGER REFERENCES users(id),
            subido_en TEXT NOT NULL
        );
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS aceptada_en TEXT;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS requiere_factura BOOLEAN;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS flete_json TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS flete_precio_hora NUMERIC NOT NULL DEFAULT 0;
        -- Paquetería Estafeta (ver estafeta.py): margen sobre el costo,
        -- sucursales de donde salen los paquetes y guías generadas.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS estafeta_margen_pct NUMERIC NOT NULL DEFAULT 0;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS envio_json TEXT;
        CREATE TABLE IF NOT EXISTS estafeta_origenes (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            contacto TEXT,
            telefono TEXT,
            calle TEXT,
            numero TEXT,
            colonia TEXT,
            cp TEXT NOT NULL,
            ciudad TEXT,
            estado TEXT,
            referencia TEXT,
            activo BOOLEAN NOT NULL DEFAULT TRUE
        );
        CREATE TABLE IF NOT EXISTS estafeta_guias (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            cotizacion_id INTEGER REFERENCES cotizaciones(id) ON DELETE SET NULL,
            numero_guia TEXT NOT NULL,
            codigo_rastreo TEXT,
            servicio TEXT,
            pdf_base64 TEXT NOT NULL,
            origen_json TEXT,
            destino_json TEXT,
            paquete_json TEXT,
            simulada BOOLEAN NOT NULL DEFAULT FALSE,
            ultimo_estatus TEXT,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        -- Varias paqueterías (Estafeta, Paquetexpress, Castores — ver paqueterias.py)
        ALTER TABLE estafeta_guias ADD COLUMN IF NOT EXISTS paqueteria TEXT NOT NULL DEFAULT 'estafeta';
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS paqueteria_margenes_json TEXT;
        -- Al aceptar una cotización: alta/corrección del cliente en Microsip
        -- y su cotización ahí (ver microsip_escritura.py). Apagado hasta que
        -- el admin lo active en Administrar → Microsip.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_escritura_activa BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_escritura_usuario TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_escritura_password TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_articulo_flete_id INTEGER;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_articulo_flete_nombre TEXT;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS microsip_docto_id INTEGER;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS microsip_folio TEXT;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS microsip_enviada_en TEXT;
        ALTER TABLE cotizaciones ADD COLUMN IF NOT EXISTS microsip_error TEXT;

        CREATE TABLE IF NOT EXISTS cotizacion_bitacora (
            id SERIAL PRIMARY KEY,
            cotizacion_id INTEGER NOT NULL REFERENCES cotizaciones(id) ON DELETE CASCADE,
            usuario_id INTEGER REFERENCES users(id),
            accion TEXT NOT NULL,
            detalle TEXT,
            fecha TEXT NOT NULL
        );
        -- Segunda pieza opcional en laboratorio_disenos -- para subir 2
        -- archivos juntos (ej. arcada superior + inferior) que se ven
        -- juntos, alineados, en el mismo visor 3D.
        ALTER TABLE laboratorio_disenos ADD COLUMN IF NOT EXISTS archivo_base64_2 TEXT;
        ALTER TABLE laboratorio_disenos ADD COLUMN IF NOT EXISTS archivo_nombre_2 TEXT;
        -- Cuando el trabajo ya se entregó, se vacía el contenido de estos
        -- archivos (pueden pesar decenas de MB) para liberar espacio -- este
        -- campo marca que ya se hizo, para no reintentarlo ni mostrar un
        -- archivo vacío como si fuera válido.
        ALTER TABLE laboratorio_disenos ADD COLUMN IF NOT EXISTS archivo_liberado BOOLEAN NOT NULL DEFAULT FALSE;
        -- Estudiantes de laboratorio: correo, vigencia de uso por meses (con
        -- avisos antes de vencer), cliente de Microsip y dispositivo (push).
        ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS vigencia_hasta DATE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS vigencia_aviso_7 DATE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS vigencia_aviso_0 DATE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS microsip_cliente_id INTEGER;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS fcm_token TEXT;
        -- Notificaciones push (Firebase) de las apps Mark·Inc y Mark·Inc Lab:
        -- un renglón por celular/tablet (un usuario puede tener varios).
        CREATE TABLE IF NOT EXISTS dispositivos_push (
            id SERIAL PRIMARY KEY,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token TEXT NOT NULL UNIQUE,
            app TEXT,
            plataforma TEXT,
            actualizado_en TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_dispositivos_push_usuario ON dispositivos_push(usuario_id);
        -- Último estado del trabajo que ya se le avisó al estudiante (para
        -- avisar solo cuando de verdad cambió).
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS push_ultimo_aviso TEXT;
        -- Escaneo que sube el estudiante con su pedido manual (sin DS Core).
        -- Se guarda en binario y se vacía al entregar el trabajo.
        CREATE TABLE IF NOT EXISTS laboratorio_escaneos (
            id SERIAL PRIMARY KEY,
            trabajo_id INTEGER NOT NULL REFERENCES trabajos_laboratorio(id) ON DELETE CASCADE,
            nombre_archivo TEXT NOT NULL,
            contenido BYTEA,
            tamano_bytes INTEGER NOT NULL DEFAULT 0,
            subido_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            subido_en TEXT NOT NULL,
            liberado BOOLEAN NOT NULL DEFAULT FALSE
        );
        -- Pedidos de la app del laboratorio con factura: datos fiscales del
        -- pedido (y los últimos del estudiante, para prellenar la próxima vez,
        -- con su constancia) + la cotización que se crea en Microsip en el
        -- almacén/sucursal del laboratorio (ver microsip_escritura.py).
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS datos_factura_json TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS microsip_docto_id INTEGER;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS microsip_folio TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS microsip_enviada_en TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS microsip_error TEXT;
        -- Factura pedida DESPUÉS de crear el pedido: si la cotización ya
        -- estaba en Microsip, falta cambiarle el cliente al de la factura.
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS microsip_factura_pendiente BOOLEAN NOT NULL DEFAULT FALSE;
        -- A dónde se manda al salir del laboratorio: a una sucursal (la que
        -- se elija, no siempre la de origen) o a la escuela del estudiante.
        -- Incidencias atoradas: esperando "a la encargada" cuando la única
        -- encargada de esa sucursal es la misma persona -> pasan a RH.
        UPDATE incidencias_rh i SET estado = 'pendiente'
         WHERE i.estado = 'pendiente_encargado'
           AND NOT EXISTS (SELECT 1 FROM users e JOIN users u ON u.id = i.usuario_id
                            WHERE e.empresa_id = i.empresa_id AND e.rol = 'encargado_sucursal' AND e.activo = TRUE
                              AND e.sucursal_id = u.sucursal_id AND u.sucursal_id IS NOT NULL AND e.id <> u.id);
        -- Devolución: el estudiante regresa un trabajo que quedó mal.
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS devolucion_motivo TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS devolucion_en TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS devolucion_respuesta TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS devoluciones INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS destino_tipo TEXT;
        ALTER TABLE trabajos_laboratorio ADD COLUMN IF NOT EXISTS destino_sucursal_id INTEGER;
        -- Sucursales a donde el laboratorio puede mandar trabajos (Dentigo, 33,
        -- 13 y Corporativo). Si ninguna está marcada, se reconocen por nombre.
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS destino_laboratorio BOOLEAN;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS datos_fiscales_json TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS constancia_fiscal_base64 TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS constancia_fiscal_nombre TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS lab_microsip_activa BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS lab_microsip_sucursal_id INTEGER;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS lab_microsip_sucursal_nombre TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS lab_microsip_almacen_id INTEGER;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS lab_microsip_almacen_nombre TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS lab_microsip_usuario TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS lab_microsip_articulos_json TEXT;
        -- Vacaciones pedidas desde la app por empleados SIN ajuste de
        -- antigüedad: RH las aprueba y en ese momento se registran en Microsip
        -- Nómina (tabla VACACIONES, ver microsip_vacaciones.py).
        CREATE TABLE IF NOT EXISTS vacaciones_microsip_solicitudes (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            fecha_inicio DATE NOT NULL,
            dias NUMERIC NOT NULL,
            descripcion TEXT,
            estado TEXT NOT NULL DEFAULT 'pendiente',
            respuesta_admin TEXT,
            resuelto_por_id INTEGER REFERENCES users(id),
            resuelto_en TEXT,
            microsip_vacacion_id INTEGER,
            microsip_error TEXT,
            creado_en TEXT NOT NULL
        );
        -- RH puede cancelar vacaciones pendientes o ya aprobadas (con motivo).
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS cancelada_por_id INTEGER REFERENCES users(id);
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS cancelada_en TEXT;
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS motivo_cancelacion TEXT;
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS estado_antes_cancelar TEXT;
        -- En qué base de Microsip se registró al aprobarla ('real' | 'pruebas'); NULL = antes del 2 dic 2026.
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS microsip_base TEXT;
        -- Vacaciones manuales (9 dic 2026, Mark Inc): RH/el administrador le asigna a mano a cada empleado los días
        -- que tiene disponibles (ya no se consultan los periodos de Microsip). Cada asignación queda guardada;
        -- la vigente es la última. Lo que se apruebe después se descuenta de ahí y se sigue registrando en Microsip.
        CREATE TABLE IF NOT EXISTS vacaciones_asignaciones (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            dias NUMERIC NOT NULL,
            nota TEXT,
            asignado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_vac_asig_usuario ON vacaciones_asignaciones (empresa_id, usuario_id, id);
        -- Renglón del Excel "Control de vacaciones" de RH (fechas, antigüedad, quincenas, notas…), en JSON.
        ALTER TABLE vacaciones_asignaciones ADD COLUMN IF NOT EXISTS detalle TEXT;
        -- Permisos y vacaciones (dic 2026, Mark Inc) -----------------------------------------------
        -- Tipos de permiso que RH prende o apaga (+ / −); sin renglones = los de siempre.
        CREATE TABLE IF NOT EXISTS rh_tipos_incidencia (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            clave TEXT NOT NULL,
            nombre TEXT NOT NULL,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            propio BOOLEAN NOT NULL DEFAULT FALSE,
            orden INTEGER NOT NULL DEFAULT 0,
            creado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            creado_en TEXT,
            UNIQUE (empresa_id, clave)
        );
        -- Día sin goce: 1 cada 60 días. RH/admin le puede dar uno antes (no se le anuncia al empleado).
        CREATE TABLE IF NOT EXISTS rh_sin_goce_desbloqueos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            otorgado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            motivo TEXT,
            creado_en TEXT NOT NULL,
            usado_incidencia_id INTEGER,
            cancelado BOOLEAN NOT NULL DEFAULT FALSE
        );
        -- Firmas de la encargada (líder) al autorizar vacaciones: se comparan con las anteriores.
        CREATE TABLE IF NOT EXISTS rh_firmas_lider (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            firma TEXT NOT NULL,
            parecido NUMERIC,
            aceptada BOOLEAN NOT NULL DEFAULT TRUE,
            origen TEXT,
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_firmas_lider ON rh_firmas_lider (usuario_id, id);
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS dias_extra NUMERIC NOT NULL DEFAULT 0;
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS firma_lider_base64 TEXT;
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS firma_lider_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS firma_lider_en TEXT;
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS firma_lider_parecido NUMERIC;
        ALTER TABLE vacaciones_microsip_solicitudes ADD COLUMN IF NOT EXISTS origen TEXT;
        -- Días extra de vacaciones que regala la empresa (solo en la app, no en Microsip), con vigencia.
        CREATE TABLE IF NOT EXISTS vacaciones_extra_grupos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            nombre TEXT NOT NULL,
            motivo TEXT,
            dias NUMERIC NOT NULL,
            vence DATE NOT NULL,
            creado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            creado_en TEXT NOT NULL,
            cancelado BOOLEAN NOT NULL DEFAULT FALSE
        );
        CREATE TABLE IF NOT EXISTS vacaciones_extra (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            grupo_id INTEGER REFERENCES vacaciones_extra_grupos(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            dias NUMERIC NOT NULL,
            vence DATE NOT NULL,
            motivo TEXT,
            creado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            creado_en TEXT NOT NULL,
            cancelado BOOLEAN NOT NULL DEFAULT FALSE
        );
        CREATE INDEX IF NOT EXISTS idx_vac_extra_usuario ON vacaciones_extra (empresa_id, usuario_id);
        -- Avisos de vacaciones por caducar / renovaciones ya hechas (para no repetirlos).
        CREATE TABLE IF NOT EXISTS vacaciones_avisos (
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            clave TEXT NOT NULL,
            enviado_en TEXT NOT NULL,
            PRIMARY KEY (usuario_id, clave)
        );
        -- Descuentos de vacaciones que hace RH a varios (ej. la empresa acuerda no trabajar el 26 de diciembre).
        CREATE TABLE IF NOT EXISTS vacaciones_descuentos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            fechas TEXT NOT NULL,
            motivo TEXT,
            alcance TEXT,
            resultado TEXT,
            creado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            creado_en TEXT NOT NULL
        );
        -- Recibos de nómina (11 dic 2026): RH decide quién puede imprimir sus recibos en Mi cuenta.
        -- Por número de empleado de Microsip (no todos tienen usuario en la app). Sin renglón = no habilitado.
        CREATE TABLE IF NOT EXISTS nomina_impresion (
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            numero_empleado TEXT NOT NULL,
            permitido BOOLEAN NOT NULL DEFAULT FALSE,
            actualizado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            actualizado_en TEXT,
            PRIMARY KEY (empresa_id, numero_empleado)
        );
        -- Pago en efectivo y caja de ahorro (11 dic 2026, solo Mark Inc). Por No. de empleado de Microsip.
        -- efectivo_empleados: lo que se le da en efectivo cada quincena y lo que ahorra (se descuenta del efectivo).
        CREATE TABLE IF NOT EXISTS efectivo_empleados (
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            numero_empleado TEXT NOT NULL,
            nombre TEXT,
            efectivo_quincenal NUMERIC NOT NULL DEFAULT 0,
            ahorro_quincenal NUMERIC NOT NULL DEFAULT 0,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            nota TEXT,
            actualizado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            actualizado_en TEXT,
            PRIMARY KEY (empresa_id, numero_empleado)
        );
        -- Juegos de horarios con fecha de inicio (dic 2026): ej. "Horarios 2027" desde 2027-01-01.
        -- datos_json = {"general": horario, "sucursales": {"<id>": horario}, "rotacion": bool}; un horario puede traer
        -- "turnos": [{nombre, hora_entrada, hora_salida, comida_min}] (el turno sale de la hora de entrada).
        -- Antes de la fecha del juego activo más reciente mandan los horarios normales (rh_horarios_sucursal y general).
        CREATE TABLE IF NOT EXISTS rh_horario_juegos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            nombre TEXT NOT NULL,
            desde TEXT NOT NULL,
            activo BOOLEAN NOT NULL DEFAULT FALSE,
            datos_json TEXT NOT NULL,
            actualizado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            actualizado_en TEXT,
            activado_en TEXT,
            UNIQUE (empresa_id, desde)
        );
        -- Préstamos (uno activo por empleado): se abonan del efectivo cada quincena con el abono que acuerda RH.
        CREATE TABLE IF NOT EXISTS efectivo_prestamos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            numero_empleado TEXT NOT NULL,
            monto NUMERIC NOT NULL,
            abono_quincenal NUMERIC NOT NULL,
            fecha TEXT NOT NULL,
            motivo TEXT,
            estado TEXT NOT NULL DEFAULT 'activo',   -- activo | liquidado | cancelado
            creado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            creado_en TEXT,
            cerrado_en TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_efe_prest ON efectivo_prestamos (empresa_id, numero_empleado, estado);
        -- Quincenas de pago en efectivo. Mientras no se cierra, los renglones de efectivo_pagos son ajustes de RH
        -- (si no hay renglón se usa lo configurado); al cerrar se guarda la foto de todos.
        CREATE TABLE IF NOT EXISTS efectivo_quincenas (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            inicio TEXT NOT NULL,
            fin TEXT NOT NULL,
            cerrada BOOLEAN NOT NULL DEFAULT FALSE,
            cerrada_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            cerrada_en TEXT,
            UNIQUE (empresa_id, inicio)
        );
        CREATE TABLE IF NOT EXISTS efectivo_pagos (
            id SERIAL PRIMARY KEY,
            quincena_id INTEGER NOT NULL REFERENCES efectivo_quincenas(id) ON DELETE CASCADE,
            numero_empleado TEXT NOT NULL,
            nombre TEXT,
            puesto TEXT,
            efectivo NUMERIC NOT NULL DEFAULT 0,
            ahorro NUMERIC NOT NULL DEFAULT 0,
            abono NUMERIC NOT NULL DEFAULT 0,
            prestamo_id INTEGER REFERENCES efectivo_prestamos(id) ON DELETE SET NULL,
            nota TEXT,
            editado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            editado_en TEXT,
            UNIQUE (quincena_id, numero_empleado)
        );
        -- Comprobante detallado de la quincena (dic 2026): días, percepciones, deducciones y forma de pago que captura RH.
        ALTER TABLE efectivo_pagos ADD COLUMN IF NOT EXISTS detalle JSONB;
        -- Movimientos de la caja de ahorro fuera de la quincena: saldo inicial, retiro/devolución, ajuste.
        CREATE TABLE IF NOT EXISTS efectivo_ahorro_movs (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            numero_empleado TEXT NOT NULL,
            tipo TEXT NOT NULL,       -- saldo_inicial | retiro | ajuste
            monto NUMERIC NOT NULL,   -- con signo: retiro negativo
            fecha TEXT NOT NULL,
            nota TEXT,
            creado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            creado_en TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_efe_ahorro ON efectivo_ahorro_movs (empresa_id, numero_empleado);
        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS cancelada_por_id INTEGER REFERENCES users(id);
        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS cancelada_en TEXT;
        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS motivo_cancelacion TEXT;
        ALTER TABLE vacaciones_ajuste_usuario ADD COLUMN IF NOT EXISTS estado_antes_cancelar TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS rh_vac_microsip_activa BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS rh_vac_microsip_estatus TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS rh_vac_microsip_usuario TEXT;
        -- Base de PRUEBAS de Microsip (copia): ruta (y opcional host/usuario) y, por módulo,
        -- qué personas la usan. Todos los demás siguen en la base real.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS microsip_pruebas_json TEXT;
        -- Checador de precio: almacenes cuya existencia se muestra (NULL = todos).
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS checador_almacenes_json TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS checador_reservados_json TEXT;
        -- Folio de OC → datos particulares del pedido: activa, base (pruebas/real), última vuelta y bitácora.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS oc_pedido_json TEXT;
    """)
    conn.commit()

    # Normaliza diseños viejos subidos por la versión anterior del
    # formulario web: esa versión mandaba el archivo como Data URL
    # completo ("data:...;base64,XXXX") porque el navegador lo armaba con
    # FileReader.readAsDataURL. El visor 3D de la app de estudiantes
    # (Flutter) hace atob() directo sobre el valor guardado sin quitarle
    # ese prefijo -- un diseño viejo con el prefijo no cargaba ahí (el
    # visor de la web sí lo toleraba, porque recorta todo antes de la
    # primera coma). Se deja solo la parte de base64 puro. Después de la
    # primera vez este UPDATE ya no encuentra filas que cambiar, así que
    # es seguro dejarlo aquí para que corra en cada arranque.
    cur.execute("""
        UPDATE laboratorio_disenos SET archivo_base64 = split_part(archivo_base64, ',', 2)
        WHERE archivo_base64 LIKE 'data:%,%';
        UPDATE laboratorio_disenos SET archivo_base64_2 = split_part(archivo_base64_2, ',', 2)
        WHERE archivo_base64_2 LIKE 'data:%,%';
    """)
    conn.commit()

    # Migración no destructiva: las tareas de proyecto que ya existían solo
    # tenían UN asignado (columna usuario_id) — se copian a la tabla nueva de
    # muchos-a-muchos para no perder esas asignaciones ya hechas. Ya no se
    # vuelve a tocar después de la primera vez (ON CONFLICT DO NOTHING).
    cur.execute("""
        INSERT INTO proyecto_tarea_usuarios (tarea_id, usuario_id)
        SELECT id, usuario_id FROM proyecto_tareas WHERE usuario_id IS NOT NULL
        ON CONFLICT DO NOTHING;
    """)
    conn.commit()

    # ---- Módulo de Marketing: campañas, redes sociales, presupuesto y métricas ----
    cur.execute("""
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_marketing BOOLEAN NOT NULL DEFAULT TRUE;

        CREATE TABLE IF NOT EXISTS redes_sociales_marketing (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            plataforma TEXT NOT NULL,
            nombre_cuenta TEXT NOT NULL,
            url TEXT,
            activa BOOLEAN NOT NULL DEFAULT TRUE
        );

        CREATE TABLE IF NOT EXISTS campanas_marketing (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            descripcion TEXT,
            fecha_inicio TEXT,
            fecha_fin TEXT,
            estado TEXT NOT NULL DEFAULT 'planificacion',
            presupuesto_asignado REAL,
            responsable_id INTEGER REFERENCES users(id),
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS campana_redes_marketing (
            id SERIAL PRIMARY KEY,
            campana_id INTEGER NOT NULL REFERENCES campanas_marketing(id) ON DELETE CASCADE,
            red_social_id INTEGER NOT NULL REFERENCES redes_sociales_marketing(id),
            presupuesto_asignado REAL,
            UNIQUE(campana_id, red_social_id)
        );

        CREATE TABLE IF NOT EXISTS gastos_marketing (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            campana_id INTEGER REFERENCES campanas_marketing(id) ON DELETE CASCADE,
            red_social_id INTEGER REFERENCES redes_sociales_marketing(id),
            persona_id INTEGER REFERENCES users(id),
            concepto TEXT NOT NULL,
            monto REAL NOT NULL,
            fecha TEXT NOT NULL,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS metricas_marketing (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            red_social_id INTEGER NOT NULL REFERENCES redes_sociales_marketing(id),
            campana_id INTEGER REFERENCES campanas_marketing(id) ON DELETE CASCADE,
            fecha TEXT NOT NULL,
            nombre_metrica TEXT NOT NULL,
            valor REAL NOT NULL,
            registrado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
    """)
    conn.commit()

    # Migración no destructiva: los equipos que ya existían usaban los estados
    # viejos (activo/en_reparacion) — se traducen a los nuevos para que no se
    # queden con un valor que ya no aparece en el desplegable. "baja" se
    # conserva igual, ese concepto no cambió.
    cur.execute("""
        UPDATE equipos SET estado = 'buen_estado' WHERE estado = 'activo';
        UPDATE equipos SET estado = 'sugerencia_cambio' WHERE estado = 'en_reparacion';
    """)
    conn.commit()

    # ---- Monitoreo de empleados (Fase 1: consentimiento + activación) ----
    cur.execute("""
        ALTER TABLE users ADD COLUMN IF NOT EXISTS monitoreo_activo BOOLEAN NOT NULL DEFAULT FALSE;

        CREATE TABLE IF NOT EXISTS consentimientos_monitoreo (
            id SERIAL PRIMARY KEY,
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            fecha_aceptacion TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            ip_address TEXT
        );
    """)
    conn.commit()

    # ---- Monitoreo de empleados (Fase 2: token del agente + eventos) ----
    cur.execute("""
        ALTER TABLE users ADD COLUMN IF NOT EXISTS monitoreo_token TEXT;

        CREATE TABLE IF NOT EXISTS monitoreo_eventos (
            id SERIAL PRIMARY KEY,
            usuario_id INTEGER NOT NULL REFERENCES users(id),
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            computadora TEXT,
            tipo TEXT NOT NULL,
            detalle TEXT NOT NULL,
            fecha_hora TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_monitoreo_eventos_usuario ON monitoreo_eventos(usuario_id, fecha_hora);
    """)
    conn.commit()

    # ---- Cotizador interno de costos por empresa (Superadmin > Costos y renta) ----
    # Guarda, por empresa, qué módulos le tienes armados, cuánto le cobras
    # (implementación/renta) y qué te cuesta de verdad (infraestructura +
    # IA/WhatsApp/GPS) — mismo patrón que plantillas_pdf: todo el estado
    # del cotizador va en un solo JSON, así no hay que migrar la tabla
    # cada vez que se agregue un módulo o un campo nuevo.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS costos_empresa (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL UNIQUE REFERENCES empresas(id),
            config_json TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );
    """)
    conn.commit()

    # ---- Cotizador de costos INDEPENDIENTE de empresa (Superadmin > Cotizador) ----
    # A diferencia de costos_empresa (arriba — una sola cotización POR
    # empresa, ya dada de alta en el sistema), esta tabla no depende de
    # que exista una empresa: empresa_id es opcional (NULL = prospecto
    # que todavía no es cliente) y nombre_cliente siempre se puede
    # escribir a mano, esté o no ligada. Puede haber varias cotizaciones
    # para la misma empresa (ej. una por sistema/producto distinto).
    cur.execute("""
        CREATE TABLE IF NOT EXISTS cotizaciones_costos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER REFERENCES empresas(id) ON DELETE SET NULL,
            nombre_cliente TEXT,
            config_json TEXT NOT NULL,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL
        );
    """)
    conn.commit()
    # Migración de una sola vez (idempotente: se salta si esa empresa ya
    # tiene algo migrado) — copia lo que ya estaba guardado en el
    # cotizador viejo (atado a la empresa) para no perderlo.
    cur.execute("""
        INSERT INTO cotizaciones_costos (empresa_id, nombre_cliente, config_json, creado_en, actualizado_en)
        SELECT c.empresa_id, e.nombre, c.config_json, c.actualizado_en, c.actualizado_en
        FROM costos_empresa c
        JOIN empresas e ON e.id = c.empresa_id
        WHERE NOT EXISTS (SELECT 1 FROM cotizaciones_costos cc WHERE cc.empresa_id = c.empresa_id)
    """)
    conn.commit()
    # Consecutivos de folios del Cotizador (COT-SW, COT-DS, COT-OS, NV...):
    # el servidor los asigna al guardar, así nunca se repiten.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS folios_consecutivos (
            prefijo TEXT PRIMARY KEY,
            ultimo INTEGER NOT NULL DEFAULT 0
        );
    """)
    conn.commit()
    # Actas de entrega de inventario físico (PDF con folio automático AEI-0001 por empresa).
    cur.execute("""
        CREATE TABLE IF NOT EXISTS actas_inventario (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            folio TEXT NOT NULL,
            datos_json TEXT NOT NULL,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            UNIQUE (empresa_id, folio)
        );
    """)
    conn.commit()
    # Historial de cambios de Microsip (quién creó y quién modificó cada documento/artículo):
    # Microsip solo guarda al último que modificó; aquí se guarda cada cambio que se detecta.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS microsip_hist_cursor (
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            fuente TEXT NOT NULL,
            desde TIMESTAMP,
            revisado_en TIMESTAMPTZ,
            error TEXT,
            PRIMARY KEY (empresa_id, fuente)
        );
        CREATE TABLE IF NOT EXISTS microsip_hist_foto (
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            fuente TEXT NOT NULL,
            registro_id BIGINT NOT NULL,
            datos JSONB NOT NULL,
            PRIMARY KEY (empresa_id, fuente, registro_id)
        );
        CREATE TABLE IF NOT EXISTS microsip_hist_evento (
            id BIGSERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            fuente TEXT NOT NULL,
            registro_id BIGINT NOT NULL,
            folio TEXT,
            tipo TEXT,
            accion TEXT NOT NULL,
            usuario TEXT,
            fecha_hora TIMESTAMP,
            cambios JSONB,
            detectado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_mhist_evento_reg ON microsip_hist_evento (empresa_id, fuente, registro_id);
        CREATE INDEX IF NOT EXISTS idx_mhist_evento_fecha ON microsip_hist_evento (empresa_id, fecha_hora DESC);
    """)
    conn.commit()
    # Concursos internos (ej. ofrendas de Día de Muertos): cada equipo sube su video, votan los
    # empleados de la empresa (no por su propio equipo) y los jueces ven los resultados en vivo.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS concursos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            nombre TEXT NOT NULL,
            descripcion TEXT,
            inicia_en TEXT,
            termina_en TEXT,
            mostrar_resultados BOOLEAN NOT NULL DEFAULT FALSE,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS concurso_ofrendas (
            id SERIAL PRIMARY KEY,
            concurso_id INTEGER NOT NULL REFERENCES concursos(id) ON DELETE CASCADE,
            nombre TEXT NOT NULL,
            descripcion TEXT,
            video_url TEXT,
            orden INTEGER NOT NULL DEFAULT 0
        );
        ALTER TABLE concurso_ofrendas ADD COLUMN IF NOT EXISTS calaverita_url TEXT;
        CREATE TABLE IF NOT EXISTS concurso_integrantes (
            concurso_id INTEGER NOT NULL REFERENCES concursos(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            ofrenda_id INTEGER NOT NULL REFERENCES concurso_ofrendas(id) ON DELETE CASCADE,
            PRIMARY KEY (concurso_id, usuario_id)
        );
        CREATE TABLE IF NOT EXISTS concurso_jueces (
            concurso_id INTEGER NOT NULL REFERENCES concursos(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            PRIMARY KEY (concurso_id, usuario_id)
        );
        CREATE TABLE IF NOT EXISTS concurso_votos (
            concurso_id INTEGER NOT NULL REFERENCES concursos(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            ofrenda_id INTEGER NOT NULL REFERENCES concurso_ofrendas(id) ON DELETE CASCADE,
            votado_en TEXT NOT NULL,
            PRIMARY KEY (concurso_id, usuario_id)
        );
    """)
    conn.commit()

    # Datos de pago (banco, cuenta, CLABE...) del Cotizador de sistema TI
    # (frontend/cotizador_costos.html) -- es UNA sola fila global (no por
    # empresa ni por cotizacion): ese cotizador lo usa solo el superadmin
    # para armar propuestas a prospectos, y sus datos de pago deben salir
    # igual en todas sus cotizaciones sin repetirlos cada vez.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS cotizador_costos_configuracion (
            id INTEGER PRIMARY KEY,
            datos_pago TEXT
        );
    """)
    conn.commit()

    # ---- Turnos por sucursal (como en un banco): un cliente toma un turno,
    # el mostrador lo llama a su ventanilla fija, y una pantalla en sala de
    # espera muestra el número llamado + un video en loop. Reusa
    # sucursales_reparacion como catálogo de sucursales -- ya es el catálogo
    # general de la empresa (users.sucursal_id ya lo usa así), no exclusivo
    # de Reparaciones. La pantalla y el kiosko de "tomar turno" son páginas
    # públicas (sin login) protegidas por codigo_turnos, igual que el link
    # de seguimiento de entregas.
    cur.execute("""
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS codigo_turnos TEXT UNIQUE;
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS turnos_videos TEXT;
        -- Cómo se ve el video en la pantalla ('cover' = llena la pantalla,
        -- puede recortar bordes; 'contain' = se ve completo, puede dejar
        -- barras) y un logo opcional que reemplaza, solo en esa sucursal, el
        -- logo general de la empresa en la pantalla de Turnos.
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS turnos_video_ajuste TEXT NOT NULL DEFAULT 'cover';
        ALTER TABLE sucursales_reparacion ADD COLUMN IF NOT EXISTS turnos_logo_base64 TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_turnos BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS ventanilla_turnos TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_turnos BOOLEAN NOT NULL DEFAULT TRUE;
        -- Módulo "Bienvenido" de la app (antes Capacitación): se prende/apaga
        -- y se le cambia el nombre y el texto por empresa, desde Superadmin.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_bienvenida BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS bienvenida_nombre TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS bienvenida_texto TEXT;
        -- Empresas SIN Microsip (ej. Peymar): RH da de alta al personal aquí
        -- (No. de empleado = el de los biométricos, puesto, departamento,
        -- nave/sucursal, fecha de ingreso para vacaciones de ley, sueldo
        -- semanal) y lleva una nómina semanal con el checador. Apagado =
        -- todo como siempre (Mark Inc con Microsip).
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS rh_sin_microsip BOOLEAN NOT NULL DEFAULT FALSE;
        -- Bienvenido: si es FALSE, las firmas de enterado se pueden omitir.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS bienvenida_obligatoria BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS departamento TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS sueldo_semanal NUMERIC;
        -- FALSE = persona dada de alta por RH que todavía no tiene usuario
        -- para entrar a la app (el administrador se lo da después).
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_app BOOLEAN NOT NULL DEFAULT TRUE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS fecha_baja TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS motivo_baja TEXT;
        -- Días de vacaciones que ya había tomado antes de llevarlo en el sistema
        -- (RH pone cuántos días le quedan hoy y de ahí se calcula esto).
        ALTER TABLE users ADD COLUMN IF NOT EXISTS vacaciones_tomadas_previas NUMERIC;
        -- Datos del expediente (RH sin Microsip, importados de la base de Peymar, 21 oct 2026).
        ALTER TABLE users ADD COLUMN IF NOT EXISTS nss TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS numero_ine TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS fecha_nacimiento TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS estado_civil TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS bono_semanal NUMERIC;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS seguro_imss TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS fecha_alta_imss TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS razon_social TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS jefe_directo TEXT;
        -- Soporte técnico (Peymar): reportes de mantenimiento/garantía de unidades
        -- dentales. Apagado por default en todas las empresas; solo quien tenga
        -- acceso_soporte (el área de soporte) lo ve.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS modulo_soporte BOOLEAN NOT NULL DEFAULT FALSE;
        -- Concursos internos (ofrendas): módulo por empresa. Al crearse la columna
        -- queda prendido solo en Mark·Inc; las demás (ej. Peymar) apagado.
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                           WHERE table_name = 'empresas' AND column_name = 'modulo_concursos') THEN
                ALTER TABLE empresas ADD COLUMN modulo_concursos BOOLEAN NOT NULL DEFAULT FALSE;
                UPDATE empresas SET modulo_concursos = TRUE WHERE id = 1 OR nombre ILIKE '%%mark%%';
            END IF;
        END $$;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_soporte BOOLEAN NOT NULL DEFAULT FALSE;
        -- Admin. Soporte (dic 2026): agrega/quita opciones de las listas de Soporte (modelos, fallas,
        -- técnicos, tipos de cliente, depósitos, causas). Los demás del área solo llenan reportes.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS admin_soporte BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS maquila BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_asistencia_maquila BOOLEAN NOT NULL DEFAULT FALSE;
        -- Sistemas (dic 2026): liga las altas de personal a una cuenta y las sube a Microsip.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS acceso_sistemas BOOLEAN NOT NULL DEFAULT FALSE;
        -- Alta de empleados de Mark Inc desde la app (dic 2026).
        ALTER TABLE users ADD COLUMN IF NOT EXISTS sueldo_quincenal NUMERIC(12,2);
        ALTER TABLE users ADD COLUMN IF NOT EXISTS en_nomina BOOLEAN;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS nomina_desde DATE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS apellido_paterno TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS apellido_materno TEXT;
        -- Nómina por despacho (dic 2026, Mark Inc): ya no se usa Microsip Nómina; los datos del personal
        -- viven aquí (copiados una vez de Microsip) y RH sube los recibos timbrados que manda el despacho.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS nomina_despacho BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS salario_diario NUMERIC(12,2);
        ALTER TABLE users ADD COLUMN IF NOT EXISTS datos_microsip_en TIMESTAMP;
        CREATE TABLE IF NOT EXISTS nomina_recibos_despacho (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL,
            usuario_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            numero_empleado TEXT,
            rfc TEXT,
            nombre TEXT,
            uuid TEXT,
            tipo TEXT,
            periodo_inicio DATE,
            periodo_fin DATE,
            fecha_pago DATE,
            neto NUMERIC(12,2),
            xml TEXT,
            pdf BYTEA,
            nombre_archivo TEXT,
            nombre_pdf TEXT,
            origen TEXT NOT NULL DEFAULT 'xml',
            nota TEXT,
            subido_por INTEGER,
            subido_en TIMESTAMP DEFAULT NOW()
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_recibo_despacho_uuid ON nomina_recibos_despacho(empresa_id, uuid) WHERE uuid IS NOT NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS ux_recibo_despacho_manual ON nomina_recibos_despacho(empresa_id, numero_empleado, periodo_inicio)
            WHERE origen = 'manual';
        CREATE INDEX IF NOT EXISTS ix_recibo_despacho_periodo ON nomina_recibos_despacho(empresa_id, periodo_inicio);
        ALTER TABLE users ADD COLUMN IF NOT EXISTS nombres TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS alta_rh_en TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS alta_rh_por INTEGER;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS cuenta_ligada_en TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS cuenta_ligada_por INTEGER;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS microsip_subido_en TEXT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS microsip_subido_por INTEGER;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS microsip_empleado_id BIGINT;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS microsip_base TEXT;
        CREATE TABLE IF NOT EXISTS rh_puestos_locales (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL,
            nombre TEXT NOT NULL,
            microsip_id BIGINT,
            creado_por INTEGER,
            creado_en TEXT,
            UNIQUE (empresa_id, nombre)
        );
        CREATE TABLE IF NOT EXISTS soporte_reportes (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            folio INTEGER NOT NULL,
            tipo_servicio TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'orden_pendiente_firma',
            cliente_nombre TEXT NOT NULL,
            cliente_telefono TEXT,
            cliente_email TEXT,
            cliente_direccion TEXT,
            cliente_ciudad TEXT,
            tipo_unidad TEXT,
            modelo TEXT,
            numero_serie TEXT,
            problema TEXT NOT NULL,
            token TEXT UNIQUE NOT NULL,
            orden_enviada_en TEXT,
            firma_base64 TEXT,
            firma_nombre TEXT,
            firma_en TEXT,
            firma_origen TEXT,
            firma_ip TEXT,
            diagnostico TEXT,
            refacciones_json TEXT,
            resolucion TEXT,
            paqueteria TEXT,
            ocurre BOOLEAN,
            resolucion_enviada_en TEXT,
            interno_json TEXT,
            encuesta_json TEXT,
            encuesta_en TEXT,
            motivo_cancelacion TEXT,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            actualizado_en TEXT NOT NULL,
            UNIQUE (empresa_id, folio)
        );
        -- Datos del Excel histórico que no tienen campo propio (Importar Excel de Soporte técnico).
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS importado_json TEXT;
        -- Soporte: aprobación de Dirección (por link de WhatsApp o PDF firmado en papel),
        -- solicitud de material a almacén, atención (envío / visita), instalación y
        -- firma de conformidad del cliente (al firmar, el caso queda cerrado y bloqueado).
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS seguimiento_json TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_estado TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_token TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_enviada_en TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_en TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_nombre TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_via TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_comentario TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_marcado_por_id INTEGER REFERENCES users(id);
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS material_generado_en TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS conformidad_base64 TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS conformidad_nombre TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS conformidad_en TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS conformidad_origen TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS conformidad_ip TEXT;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_soporte_aprob_token ON soporte_reportes(aprob_token);
        -- Soporte (30 nov 2026): datos nuevos de la orden (tipo de cliente, técnico que instaló, depósito que vendió,
        -- último servicio y fallas), el veredicto de las pruebas y la firma de Dirección dentro de la app.
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS cliente_tipo TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS tecnico_instalo TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS deposito_venta TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS ultimo_servicio TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS fallas_json TEXT;
        -- "¿Cuál es el problema?" 2. Fallas específicas (las fallas_json son las generales). Dic 2026.
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS fallas_esp_json TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS veredicto TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS veredicto_en TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS veredicto_por_id INTEGER REFERENCES users(id);
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS aprob_firma_base64 TEXT;
        -- Soporte (5 dic 2026): fecha de instalación del equipo, estado y código postal del cliente.
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS fecha_instalacion TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS cliente_estado TEXT;
        ALTER TABLE soporte_reportes ADD COLUMN IF NOT EXISTS cliente_cp TEXT;
        -- Quién firma como Dirección los pendientes de Soporte (lo ve en "✍️ Firmas de Dirección").
        ALTER TABLE users ADD COLUMN IF NOT EXISTS firma_direccion_soporte BOOLEAN NOT NULL DEFAULT FALSE;
        -- RH: faltas del checador que RH quitó (no cuentan: se vuelven "justificadas" en todos lados)
        -- y personas que no checan (no salen en asistencia, calendario ni Excel de faltas).
        CREATE TABLE IF NOT EXISTS rh_faltas_quitadas (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            fecha_desde TEXT NOT NULL,
            fecha_hasta TEXT NOT NULL,
            motivo TEXT NOT NULL,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_rh_faltas_quitadas ON rh_faltas_quitadas (empresa_id, fecha_desde);
        ALTER TABLE users ADD COLUMN IF NOT EXISTS sin_asistencia BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS sin_asistencia_motivo TEXT;
        -- Justificar faltas desde RH (15 dic 2026): tipo (Incapacidad IMSS, Accidente…) y documento opcional.
        ALTER TABLE rh_faltas_quitadas ADD COLUMN IF NOT EXISTS tipo TEXT;
        ALTER TABLE rh_faltas_quitadas ADD COLUMN IF NOT EXISTS documento BYTEA;
        ALTER TABLE rh_faltas_quitadas ADD COLUMN IF NOT EXISTS documento_nombre TEXT;
        ALTER TABLE rh_faltas_quitadas ADD COLUMN IF NOT EXISTS documento_mime TEXT;
        -- Practicantes: checan cuando vienen, no se les paga; nunca les salen faltas ni retardos.
        ALTER TABLE users ADD COLUMN IF NOT EXISTS practicante BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS practicante_nota TEXT;
        -- Listas que el área de Soporte va armando con el botón +: tipos de cliente, técnicos que instalan,
        -- depósitos dentales y fallas.
        CREATE TABLE IF NOT EXISTS soporte_catalogos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            tipo TEXT NOT NULL,
            nombre TEXT NOT NULL,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_soporte_catalogos_u ON soporte_catalogos(empresa_id, tipo, LOWER(nombre));
        -- WhatsApp de Dirección para aprobar refacciones de Soporte.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS soporte_whatsapp_direccion TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS soporte_nombre_direccion TEXT;
        CREATE TABLE IF NOT EXISTS soporte_evidencias (
            id SERIAL PRIMARY KEY,
            reporte_id INTEGER NOT NULL REFERENCES soporte_reportes(id) ON DELETE CASCADE,
            etapa TEXT NOT NULL DEFAULT 'reporte',
            nombre TEXT,
            tipo TEXT,
            descripcion TEXT,
            archivo_base64 TEXT,
            url TEXT,
            tamano INTEGER,
            creado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_soporte_evidencias_reporte ON soporte_evidencias(reporte_id);
        CREATE TABLE IF NOT EXISTS soporte_historial (
            id SERIAL PRIMARY KEY,
            reporte_id INTEGER NOT NULL REFERENCES soporte_reportes(id) ON DELETE CASCADE,
            estado TEXT,
            texto TEXT NOT NULL,
            usuario_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        -- Naves/sucursales con los departamentos que hay dentro de cada una.
        CREATE TABLE IF NOT EXISTS sucursal_departamentos (
            sucursal_id INTEGER NOT NULL REFERENCES sucursales_reparacion(id) ON DELETE CASCADE,
            departamento TEXT NOT NULL,
            PRIMARY KEY (sucursal_id, departamento)
        );
        -- Nómina semanal (lunes a domingo) calculada con el checador.
        CREATE TABLE IF NOT EXISTS rh_nomina_semanal (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            semana_inicio TEXT NOT NULL,
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            sueldo_semanal NUMERIC,
            dias_laborables INTEGER,
            dias_trabajados INTEGER,
            faltas INTEGER,
            retardos INTEGER,
            justificadas INTEGER,
            monto_pagar NUMERIC,
            nota TEXT,
            cerrada BOOLEAN NOT NULL DEFAULT FALSE,
            actualizado_por_id INTEGER REFERENCES users(id),
            actualizado_en TEXT,
            UNIQUE (empresa_id, semana_inicio, usuario_id)
        );
        -- Anuncios de RH (llegan como notificación y se ven en Bienvenido).
        CREATE TABLE IF NOT EXISTS anuncios (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            titulo TEXT NOT NULL,
            texto TEXT,
            imagen_base64 TEXT,
            audiencia_tipo TEXT NOT NULL DEFAULT 'todos',
            sucursales_json TEXT,
            departamentos_json TEXT,
            vigente_hasta TEXT,
            enviados INTEGER NOT NULL DEFAULT 0,
            creado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            creado_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS turnos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            sucursal_id INTEGER NOT NULL REFERENCES sucursales_reparacion(id),
            numero INTEGER NOT NULL,
            fecha TEXT NOT NULL,
            estado TEXT NOT NULL DEFAULT 'esperando',
            ventanilla TEXT,
            llamado_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL,
            llamado_en TEXT,
            atendido_en TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_turnos_sucursal_fecha_estado ON turnos(sucursal_id, fecha, estado);

        -- Categorías del kiosko (botones grandes: "Compras", "Laboratorio",
        -- etc.), configurables por sucursal desde Administrador. Si una
        -- sucursal no tiene ninguna, el kiosko se queda con el botón
        -- sencillo de "Tomar turno" de siempre. Cada categoría lleva su
        -- propio folio con su prefijo (ej. "C-1", "L-1"), como en un banco
        -- -- por eso el turno guarda una COPIA del nombre/prefijo al
        -- tomarse (categoria_nombre/categoria_prefijo), para que el folio
        -- y los reportes no cambien si luego se edita o borra la categoría.
        CREATE TABLE IF NOT EXISTS turnos_categorias (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            sucursal_id INTEGER NOT NULL REFERENCES sucursales_reparacion(id) ON DELETE CASCADE,
            nombre TEXT NOT NULL,
            prefijo TEXT NOT NULL,
            orden INTEGER NOT NULL DEFAULT 0,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_turnos_categorias_sucursal ON turnos_categorias(sucursal_id);

        ALTER TABLE turnos ADD COLUMN IF NOT EXISTS categoria_id INTEGER REFERENCES turnos_categorias(id) ON DELETE SET NULL;
        ALTER TABLE turnos ADD COLUMN IF NOT EXISTS categoria_nombre TEXT;
        ALTER TABLE turnos ADD COLUMN IF NOT EXISTS categoria_prefijo TEXT;

        -- Videos subidos desde la app (Cloudflare R2) -- Turnos por ahora,
        -- Capacitación más adelante reusa lo mismo. Cada empresa tiene un
        -- límite de espacio (limite_almacenamiento_videos_mb, 2 GB por
        -- default) para que no se dispare el costo de guardado.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS limite_almacenamiento_videos_mb INTEGER NOT NULL DEFAULT 2048;

        -- Datos de pago (cuenta bancaria, CLABE, etc.) que el superadmin
        -- configura por empresa desde Administrar -> Empresas -> Datos de
        -- pago. Si se llenan, salen como una sección aparte en el PDF de
        -- cada cotización (justo después del total) para que el cliente
        -- sepa cómo pagar si la acepta.
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS datos_pago_cotizacion TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS app_movil TEXT;
        -- Cuentas bancarias de Mark·Inc en el PDF de las cotizaciones (solo si
        -- nunca se han capturado; después se editan en Administrar -> Empresas).
        UPDATE empresas SET datos_pago_cotizacion = 'BBVA Bancomer
No. de Cuenta 0189802797
CLABE 012650001898027975

Banamex
No. de Cuenta 2871449 · Sucursal 7000
CLABE 002650700028714495

Santander
No. de Cuenta 65504304515
CLABE 014650655043045156

A nombre de Productos Dentales Mark Inc S. de R.L. de C.V.'
        WHERE datos_pago_cotizacion IS NULL AND (nombre ILIKE '%%mark%%');

        -- Minutas de reunión con IA (Proyectos → Proyecto desde una reunión). Solo el
        -- resultado (texto); el audio nunca se guarda.
        CREATE TABLE IF NOT EXISTS proyecto_minutas (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            usuario_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            estado TEXT NOT NULL DEFAULT 'procesando',
            participantes_json TEXT,
            resultado_json TEXT,
            error TEXT,
            proyecto_id INTEGER,
            creado_en TEXT NOT NULL,
            terminado_en TEXT
        );

        -- Calendario del SGC dentro de Proyectos (ver sgc.py): cada difusión,
        -- capacitación o reunión del SGC es un proyecto con tipo = 'sgc'.
        ALTER TABLE proyectos ADD COLUMN IF NOT EXISTS tipo TEXT NOT NULL DEFAULT 'proyecto';
        ALTER TABLE proyectos ADD COLUMN IF NOT EXISTS sgc_json TEXT;
        CREATE INDEX IF NOT EXISTS idx_proyectos_tipo ON proyectos(empresa_id, tipo);
        ALTER TABLE proyecto_participantes_usuarios ADD COLUMN IF NOT EXISTS asistio BOOLEAN;
        ALTER TABLE proyecto_participantes_usuarios ADD COLUMN IF NOT EXISTS asistencia_firma TEXT;
        ALTER TABLE proyecto_participantes_usuarios ADD COLUMN IF NOT EXISTS asistencia_firmada_en TEXT;
        ALTER TABLE proyecto_participantes_usuarios ADD COLUMN IF NOT EXISTS asistencia_marcada_por INTEGER;
        ALTER TABLE proyecto_participantes_usuarios ADD COLUMN IF NOT EXISTS respuesta TEXT;
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS responsable_texto TEXT;
        -- Acuerdo del Calendario SGC: '' = fecha, 'fin' = al terminar la actividad, 'desde' = a partir de la actividad (permanente)
        ALTER TABLE proyecto_tareas ADD COLUMN IF NOT EXISTS plazo_sgc TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS sgc_catalogo_json TEXT;
        CREATE TABLE IF NOT EXISTS proyecto_sgc_evidencias (
            id SERIAL PRIMARY KEY,
            proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
            clave TEXT NOT NULL,
            nombre TEXT,
            tipo_mime TEXT,
            archivo_base64 TEXT,
            link TEXT,
            tamano INTEGER,
            subido_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sgc_evidencias_proyecto ON proyecto_sgc_evidencias(proyecto_id);

        -- Colores de tapicería que se mandan con la cotización (cotizacion_colores.py)
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS colores_token TEXT;
        ALTER TABLE empresas ADD COLUMN IF NOT EXISTS colores_titulo TEXT;
        CREATE TABLE IF NOT EXISTS cotizacion_colores (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            titulo TEXT,
            imagen_base64 TEXT NOT NULL,
            orden INTEGER NOT NULL DEFAULT 0,
            creado_por_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_cotizacion_colores_empresa ON cotizacion_colores(empresa_id, orden);

        -- Posponer entrega de pedidos (pedidos_posponer.py)
        CREATE TABLE IF NOT EXISTS pedido_entrega_posposiciones (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id) ON DELETE CASCADE,
            docto_ve_id INTEGER NOT NULL,
            folio TEXT,
            fecha_anterior TEXT,
            fecha_nueva TEXT NOT NULL,
            motivo TEXT NOT NULL,
            usuario_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            usuario_nombre TEXT,
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_pedido_posp_empresa ON pedido_entrega_posposiciones(empresa_id, docto_ve_id);

        CREATE TABLE IF NOT EXISTS videos_subidos (
            id SERIAL PRIMARY KEY,
            empresa_id INTEGER NOT NULL REFERENCES empresas(id),
            r2_key TEXT NOT NULL UNIQUE,
            nombre_archivo TEXT NOT NULL,
            tamano_bytes BIGINT NOT NULL,
            url_publica TEXT NOT NULL,
            subido_por_id INTEGER REFERENCES users(id),
            creado_en TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_videos_subidos_empresa ON videos_subidos(empresa_id);
    """)
    conn.commit()

    cur.execute("SELECT COUNT(*) AS n FROM users WHERE rol = 'superadmin'")
    if cur.fetchone()["n"] == 0:
        now = ahora().isoformat(timespec="seconds")
        cur.execute(
            "INSERT INTO users (empresa_id, username, password_hash, nombre_completo, rol, creado_en) VALUES (NULL, %s, %s, %s, 'superadmin', %s)",
            ("superadmin", auth.hash_password("cambiar123"), "Super Administrador", now),
        )
        conn.commit()
    cur.close()
    conn.close()
    try:
        anotar_horas_permisos_ya_aprobados()
    except Exception as e:
        print(f"[horas] no se pudieron anotar los permisos por horas anteriores: {e}")
    try:
        corregir_horas_negativas()
    except Exception as e:
        print(f"[horas] no se pudieron corregir negativos: {e}")


def anotar_horas_permisos_ya_aprobados():
    """UNA SOLA VEZ por empresa (marca empresas.horas_permisos_anotados): los
    permisos por horas que ya estaban aprobados antes del cambio y nunca
    generaron su adeudo (solo lo hacía el "día libre sin goce") se anotan
    ahora, para que la encargada vea lo que de verdad le debe su gente. No
    toca los que ya tienen un movimiento ligado ni las conversiones
    automáticas. Después ya no vuelve a correr (si RH borra uno a mano, no
    reaparece)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("ALTER TABLE empresas ADD COLUMN IF NOT EXISTS horas_permisos_anotados BOOLEAN NOT NULL DEFAULT FALSE")
    conn.commit()
    cur.execute("SELECT id FROM empresas WHERE horas_permisos_anotados = FALSE")
    empresas = [r["id"] for r in cur.fetchall()]
    total = 0
    for empresa_id in empresas:
        cur.execute("""
            SELECT i.id, i.usuario_id, i.horas, i.fecha_inicio, i.resuelto_por_id
            FROM incidencias_rh i
            WHERE i.empresa_id = %s AND i.estado = 'aprobada' AND COALESCE(i.horas, 0) > 0
              AND COALESCE(i.motivo, '') NOT LIKE 'Generado automáticamente%%'
              AND NOT EXISTS (SELECT 1 FROM horas_rh_movimientos m WHERE m.incidencia_id = i.id)
        """, (empresa_id,))
        pendientes = [dict(r) for r in cur.fetchall()]
        now = ahora().isoformat(timespec="seconds")
        for i in pendientes:
            cur.execute(
                """INSERT INTO horas_rh_movimientos (empresa_id, usuario_id, incidencia_id, tipo, horas, notas,
                                                       registrado_por_id, creado_en, estado, fecha)
                   VALUES (%s, %s, %s, 'debe', %s, %s, %s, %s, 'aprobado', %s)""",
                (empresa_id, i["usuario_id"], i["id"], i["horas"],
                 f"Permiso por horas #{i['id']} aprobado antes del cambio: se anota el adeudo que faltaba.",
                 i.get("resuelto_por_id"), now, (i.get("fecha_inicio") or now)[:10]),
            )
        total += len(pendientes)
        cur.execute("UPDATE empresas SET horas_permisos_anotados = TRUE WHERE id = %s", (empresa_id,))
        conn.commit()
    # Las empresas nuevas ya nacen con el comportamiento nuevo: no hay nada que anotar.
    cur.execute("ALTER TABLE empresas ALTER COLUMN horas_permisos_anotados SET DEFAULT TRUE")
    conn.commit()
    cur.close(); conn.close()
    if total:
        print(f"[horas] permisos por horas ya aprobados anotados como adeudo: {total}")


def corregir_horas_negativas():
    """RH nunca debe mostrar horas en negativo. Al arrancar:
    1) cualquier movimiento o incidencia con horas < 0 se deja en 0;
    2) quien tenga el saldo en negativo (le registraron más horas pagadas
       de las que debía, o se borró un adeudo después de pagarlo) se lleva
       a 0 con un movimiento de ajuste que queda en su historial.
    Se puede correr cuantas veces sea: si ya no hay negativos, no hace nada."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE horas_rh_movimientos SET horas = 0 WHERE horas < 0")
    movs = cur.rowcount
    cur.execute("UPDATE incidencias_rh SET horas = 0 WHERE horas < 0")
    incs = cur.rowcount
    cur.execute("""
        SELECT empresa_id, usuario_id,
               SUM(CASE WHEN tipo = 'debe' THEN horas ELSE 0 END) - SUM(CASE WHEN tipo = 'pago' THEN horas ELSE 0 END) AS saldo
        FROM horas_rh_movimientos WHERE estado = 'aprobado'
        GROUP BY empresa_id, usuario_id
        HAVING SUM(CASE WHEN tipo = 'debe' THEN horas ELSE 0 END) - SUM(CASE WHEN tipo = 'pago' THEN horas ELSE 0 END) < -0.001
    """)
    negativos = [dict(r) for r in cur.fetchall()]
    now = ahora().isoformat(timespec="seconds")
    for r in negativos:
        cur.execute(
            """INSERT INTO horas_rh_movimientos (empresa_id, usuario_id, tipo, horas, notas, creado_en, estado, fecha)
               VALUES (%s, %s, 'debe', %s, %s, %s, 'aprobado', %s)""",
            (r["empresa_id"], r["usuario_id"], round(-float(r["saldo"]), 2),
             "Ajuste automático: el saldo estaba en negativo (se habían registrado más horas pagadas de las que debía). Se dejó en 0.",
             now, now[:10]),
        )
    conn.commit()
    cur.close(); conn.close()
    if movs or incs or negativos:
        print(f"[horas] negativos corregidos: {movs} movimientos, {incs} incidencias, {len(negativos)} saldos llevados a 0")


# ---- Minutas de reunión con IA ----

def crear_minuta(empresa_id, usuario_id, participantes):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO proyecto_minutas (empresa_id, usuario_id, participantes_json, creado_en)
                   VALUES (%s, %s, %s, %s) RETURNING id""",
                (empresa_id, usuario_id, json.dumps(participantes, ensure_ascii=False), ahora().isoformat(timespec="seconds")))
    i = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return i


def terminar_minuta(minuta_id, resultado=None, error=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE proyecto_minutas SET estado = %s, resultado_json = %s, error = %s, terminado_en = %s WHERE id = %s""",
                ("error" if error else "listo", json.dumps(resultado, ensure_ascii=False) if resultado else None,
                 (error or "")[:1000] or None, ahora().isoformat(timespec="seconds"), minuta_id))
    conn.commit()
    cur.close(); conn.close()


def obtener_minuta(empresa_id, minuta_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM proyecto_minutas WHERE id = %s AND empresa_id = %s", (minuta_id, empresa_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    if not r:
        return None
    d = dict(r)
    d["resultado"] = json.loads(d.pop("resultado_json")) if d.get("resultado_json") else None
    d["participantes"] = json.loads(d.pop("participantes_json")) if d.get("participantes_json") else []
    return d


def marcar_minuta_proyecto(minuta_id, proyecto_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE proyecto_minutas SET proyecto_id = %s WHERE id = %s", (proyecto_id, minuta_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Empresas (superadmin) ----

def listar_empresas():
    conn = get_connection()
    cur = conn.cursor()
    columnas_modulos = ", ".join(MODULOS_EMPRESA.keys())
    cur.execute(f"""SELECT id, nombre, logo_base64, activo, creado_en, datos_pago_cotizacion, {columnas_modulos},
                           modulo_bienvenida, bienvenida_nombre, bienvenida_texto,
                           rh_sin_microsip, bienvenida_obligatoria, nomina_despacho, app_movil FROM empresas ORDER BY nombre""")
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    for r in rows:
        r["app_movil"] = app_movil_de(r)
    return rows


# ---- App móvil de cada empresa: los usuarios de Mark·Inc entran solo con la
# app Mark·Inc y los de Peymar solo con la app Peymar. Sin elegir (NULL), se
# deduce del nombre de la empresa. El superadmin entra con las dos.
APPS_MOVILES = {"markinc": "Mark·Inc", "peymar": "Peymar"}


def app_movil_de(empresa):
    if not empresa:
        return "markinc"
    elegida = (empresa.get("app_movil") or "").strip()
    if elegida in APPS_MOVILES:
        return elegida
    return "peymar" if "peymar" in (empresa.get("nombre") or "").lower() else "markinc"


def app_movil_empresa(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT nombre, app_movil FROM empresas WHERE id = %s", (empresa_id,))
    r = cur.fetchone()
    cur.close(); conn.close()
    return app_movil_de(dict(r) if r else None)


def guardar_app_movil_empresa(empresa_id, app):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET app_movil = %s WHERE id = %s", (app, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Base de PRUEBAS de Microsip por módulo y por persona ----
# Cada petición web/app deja aquí (middleware de app.py) quién la hace y de qué
# módulo es. Si esa persona marcó "usar pruebas" en ese módulo, la conexión a
# Microsip va a la copia; cualquier otra persona (y lo automático) va a la real.
MICROSIP_CTX = contextvars.ContextVar("microsip_ctx", default=None)  # (usuario_id, modulo) o None

MODULOS_MICROSIP_PRUEBAS = {
    "dashboard": "📊 Dashboard, consultas y reportes (inventario, ventas, clientes)",
    "inventarios": "📦 Inventarios a puerta abierta (app)",
    "rh": "👥 RH (vacaciones, asistencia, fichas)",
    "laboratorio": "🦷 Laboratorio (clientes, cotizaciones y facturas)",
    "ventas": "🧾 Checador de precio, cotizador y CRM",
    "entregas": "🚚 Entregas / Logística (pedidos de Microsip)",
}


def almacenes_visibles_checador(empresa_id):
    """Lista de ALMACEN_ID que se muestran en el checador de precio, o None = todos."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT checador_almacenes_json FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    try:
        v = json.loads((row or {}).get("checador_almacenes_json") or "null")
    except (TypeError, ValueError):
        v = None
    return [int(x) for x in v] if isinstance(v, list) else None


def guardar_almacenes_visibles_checador(empresa_id, ids):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET checador_almacenes_json = %s WHERE id = %s",
                (None if ids is None else json.dumps([int(x) for x in ids]), empresa_id))
    conn.commit()
    cur.close(); conn.close()


RESERVADOS_CHECADOR_VACIO = {"almacenes": [], "departamentos": [], "mensaje": "Hay disponible, consulta con CEDIS"}


def almacenes_reservados_checador(empresa_id):
    """Almacenes del checador de precio que NO muestran cantidad (ej. Almacén General / CEDIS):
    solo dicen si hay disponible. `departamentos` = los que sí ven la cantidad (ej. Abastecimiento)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT checador_reservados_json FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    try:
        v = json.loads((row or {}).get("checador_reservados_json") or "null")
    except (TypeError, ValueError):
        v = None
    r = dict(RESERVADOS_CHECADOR_VACIO)
    if isinstance(v, dict):
        r["almacenes"] = [int(x) for x in (v.get("almacenes") or [])]
        r["departamentos"] = [str(x) for x in (v.get("departamentos") or []) if str(x).strip()]
        r["mensaje"] = (v.get("mensaje") or "").strip() or r["mensaje"]
    return r


def guardar_almacenes_reservados_checador(empresa_id, almacenes, departamentos, mensaje):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET checador_reservados_json = %s WHERE id = %s",
                (json.dumps({"almacenes": [int(x) for x in almacenes], "departamentos": [str(x).strip() for x in departamentos if str(x).strip()],
                             "mensaje": (mensaje or "").strip()}, ensure_ascii=False), empresa_id))
    conn.commit()
    cur.close(); conn.close()


def obtener_microsip_pruebas(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT microsip_pruebas_json FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    try:
        d = json.loads((row or {}).get("microsip_pruebas_json") or "{}") or {}
    except (TypeError, ValueError):
        d = {}
    d.setdefault("modulos", {})
    return d


def guardar_microsip_pruebas(empresa_id, datos):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET microsip_pruebas_json = %s WHERE id = %s", (json.dumps(datos, ensure_ascii=False), empresa_id))
    conn.commit()
    cur.close(); conn.close()


def modulos_pruebas_de_usuario(empresa_id, usuario_id):
    """Módulos en los que esta persona está usando la base de pruebas (solo si hay ruta de pruebas)."""
    if not empresa_id or not usuario_id:
        return []
    d = obtener_microsip_pruebas(empresa_id)
    if not (d.get("ruta_db") or "").strip():
        return []
    return [m for m, ids in (d.get("modulos") or {}).items() if m in MODULOS_MICROSIP_PRUEBAS and int(usuario_id) in [int(x) for x in ids or []]]


def config_microsip_pruebas(empresa_id, cfg_real):
    """La config real con la conexión cambiada a la base de pruebas (lo vacío = igual que la real)."""
    d = obtener_microsip_pruebas(empresa_id)
    if not cfg_real or not (d.get("ruta_db") or "").strip():
        return None
    c = dict(cfg_real)
    c["microsip_ruta_db"] = d["ruta_db"].strip()
    if (d.get("host") or "").strip():
        c["microsip_host"] = d["host"].strip()
    if d.get("puerto"):
        c["microsip_puerto"] = int(d["puerto"])
    if (d.get("usuario") or "").strip():
        c["microsip_usuario"] = d["usuario"].strip()
        c["microsip_password"] = d.get("password") or ""
    c["_pruebas"] = True
    return c


TEXTO_MICROSIP_BLOQUEADO = ("Microsip está en pruebas: por ahora este módulo NO guarda nada en Microsip "
                            "(las consultas sí funcionan). Avisa a Sistemas.")


def _aplicar_microsip_pruebas(empresa_id, cfg):
    ctx = MICROSIP_CTX.get()
    if not ctx or not cfg:
        return cfg
    usuario_id, modulo = ctx
    if not modulo:
        return cfg
    if modulo in modulos_pruebas_de_usuario(empresa_id, usuario_id):
        return config_microsip_pruebas(empresa_id, cfg) or cfg
    # Quien NO está en pruebas: si ese módulo está bloqueado, puede consultar la real pero no guardar en ella.
    if modulo in (obtener_microsip_pruebas(empresa_id).get("bloquear") or []):
        cfg = dict(cfg)
        cfg["_escritura_bloqueada"] = TEXTO_MICROSIP_BLOQUEADO
    return cfg


def obtener_config_microsip(empresa_id, real=False):
    """Trae TODO, incluida la contraseña — solo para uso interno (conectar de
    verdad a Firebird). Nunca se manda esto tal cual al frontend.
    Si quien hace la petición marcó "usar pruebas" en ese módulo, regresa la base de
    pruebas (real=True siempre la real)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT microsip_host, microsip_puerto, microsip_ruta_db, microsip_usuario, microsip_password
           FROM empresas WHERE id = %s""",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    return dict(row) if real else _aplicar_microsip_pruebas(empresa_id, dict(row))


def obtener_config_microsip_publica(empresa_id):
    """Igual que obtener_config_microsip, pero SIN la contraseña — para
    mostrar en la pantalla de Administrar (solo dice si ya hay una guardada)."""
    config = obtener_config_microsip(empresa_id, real=True)
    if not config:
        return None
    return {
        "microsip_host": config["microsip_host"],
        "microsip_puerto": config["microsip_puerto"],
        "microsip_ruta_db": config["microsip_ruta_db"],
        "microsip_usuario": config["microsip_usuario"],
        "tiene_password": bool(config["microsip_password"]),
    }


def actualizar_config_microsip(empresa_id, host, puerto, ruta_db, usuario, password=None):
    """password=None -> no la toca (para no borrarla si el admin solo edita el
    host, por ejemplo); password='' explícito si algún día se quiere quitar."""
    conn = get_connection()
    cur = conn.cursor()
    campos = ["microsip_host = %s", "microsip_puerto = %s", "microsip_ruta_db = %s", "microsip_usuario = %s"]
    valores = [host, puerto, ruta_db, usuario]
    if password is not None:
        campos.append("microsip_password = %s"); valores.append(password)
    valores.append(empresa_id)
    cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", valores)
    conn.commit()
    cur.close(); conn.close()


# ---- Rastreo GPS en vivo (Geotab / A&T) ----

def obtener_config_geotab(empresa_id):
    """Trae TODO, incluida la contraseña — solo para uso interno (conectar de
    verdad a la API de Geotab). Nunca se manda esto tal cual al frontend."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT geotab_database, geotab_usuario, geotab_password FROM empresas WHERE id = %s",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def obtener_config_geotab_publica(empresa_id):
    """Igual que obtener_config_geotab, pero sin la contraseña — para la
    pantalla de Administrar (solo dice si ya hay una guardada)."""
    config = obtener_config_geotab(empresa_id)
    if not config:
        return None
    return {
        "geotab_database": config["geotab_database"],
        "geotab_usuario": config["geotab_usuario"],
        "tiene_password": bool(config["geotab_password"]),
    }


def actualizar_config_geotab(empresa_id, database, usuario, password=None):
    conn = get_connection()
    cur = conn.cursor()
    campos = ["geotab_database = %s", "geotab_usuario = %s"]
    valores = [database, usuario]
    if password is not None:
        campos.append("geotab_password = %s"); valores.append(password)
    valores.append(empresa_id)
    cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", valores)
    conn.commit()
    cur.close(); conn.close()


# ---- Geocodificación (LocationIQ) ----

def obtener_config_locationiq(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT locationiq_api_key FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return row["locationiq_api_key"] if row else None


def actualizar_config_locationiq(empresa_id, api_key):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET locationiq_api_key = %s WHERE id = %s", (api_key, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def generar_token_seguimiento_entrega(empresa_id, entrega_id):
    """Crea (o regresa el que ya existía) un token único e imposible de
    adivinar para la liga pública de seguimiento en vivo de esta entrega —
    quien tenga la liga puede ver dónde va el vehículo, sin necesitar cuenta
    ni contraseña, igual que el link de una app de comida a domicilio."""
    import secrets
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT token_seguimiento FROM entregas WHERE id = %s AND empresa_id = %s", (entrega_id, empresa_id))
    fila = cur.fetchone()
    if not fila:
        cur.close(); conn.close()
        return None
    if fila["token_seguimiento"]:
        cur.close(); conn.close()
        return fila["token_seguimiento"]
    token = secrets.token_urlsafe(24)
    cur.execute("UPDATE entregas SET token_seguimiento = %s WHERE id = %s", (token, entrega_id))
    conn.commit()
    cur.close(); conn.close()
    return token


def obtener_entrega_por_token_seguimiento(token):
    """Para la página pública de seguimiento — solo lo mínimo necesario para
    mostrarle al cliente su entrega y el vehículo asignado, SIN exponer
    nada sensible (ni empresa completa, ni otros datos internos)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT e.id, e.empresa_id, e.folio, e.cliente_nombre, e.equipo_descripcion, e.estado,
               e.destino_lat, e.destino_lng, v.id AS vehiculo_id, v.geotab_device_id, v.nombre AS vehiculo_nombre,
               emp.nombre AS empresa_nombre
        FROM entregas e
        LEFT JOIN vehiculos_entrega v ON v.id = e.vehiculo_id
        LEFT JOIN empresas emp ON emp.id = e.empresa_id
        WHERE e.token_seguimiento = %s
    """, (token,))
    fila = cur.fetchone()
    cur.close(); conn.close()
    return dict(fila) if fila else None


def obtener_empresa(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT id, nombre, logo_base64, activo, creado_en, politicas_texto,
                  tema, color_acento, fondo_color, fondo_base64,
                  limite_almacenamiento_videos_mb, datos_pago_cotizacion
           FROM empresas WHERE id = %s""",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def obtener_plantilla_pdf(empresa_id, tipo_documento):
    """Diseño personalizado guardado desde el Reportador — None si la
    empresa nunca lo ha tocado (el generador usa el diseño de fábrica)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT config_json FROM plantillas_pdf WHERE empresa_id = %s AND tipo_documento = %s",
        (empresa_id, tipo_documento),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    try:
        return json.loads(row["config_json"])
    except (ValueError, TypeError):
        return None


def guardar_plantilla_pdf(empresa_id, tipo_documento, config, actualizado_por_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO plantillas_pdf (empresa_id, tipo_documento, config_json, actualizado_por_id, actualizado_en)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (empresa_id, tipo_documento)
           DO UPDATE SET config_json = EXCLUDED.config_json, actualizado_por_id = EXCLUDED.actualizado_por_id,
                         actualizado_en = EXCLUDED.actualizado_en""",
        (empresa_id, tipo_documento, json.dumps(config), actualizado_por_id, now),
    )
    conn.commit()
    cur.close(); conn.close()


def guardar_inventario_cache(empresa_id, filas, actualizado_por):
    """Reemplaza TODO el respaldo local de esa empresa de un jalón (borra
    e inserta) — es una foto completa de Microsip en ese momento, no un
    incremental. filas: lista de dicts con almacen_id, almacen_nombre,
    articulo_id, nombre, clave, existencia, costo_unitario, precio_venta.

    BUG real corregido: antes se insertaba con cur.executemany(), que en
    psycopg2 manda una sentencia INSERT POR CADA FILA (un viaje de red
    distinto por artículo) — con inventarios de varios miles de artículos
    entre todos los almacenes, esto tardaba tanto que la petición se caía
    por timeout (500 "Error del servidor" sin detalle, tanto en el botón
    "Sincronizar ahora" como en el cron nocturno). Ahora se usa
    psycopg2.extras.execute_values, que manda todas las filas de un
    lote en un solo INSERT — de miles de viajes de red a unos cuantos."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("DELETE FROM inventario_cache WHERE empresa_id = %s", (empresa_id,))
    if filas:
        argumentos = [
            (empresa_id, f["almacen_id"], f.get("almacen_nombre"), f["articulo_id"], f.get("nombre"),
             f.get("clave"), f.get("existencia") or 0, f.get("costo_unitario"), f.get("precio_venta"))
            for f in filas
        ]
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO inventario_cache
                   (empresa_id, almacen_id, almacen_nombre, articulo_id, nombre, clave, existencia, costo_unitario, precio_venta)
               VALUES %s""",
            argumentos,
            page_size=1000,
        )
    cur.execute(
        """INSERT INTO inventario_cache_meta (empresa_id, actualizado_en, total_filas, actualizado_por)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (empresa_id) DO UPDATE SET
               actualizado_en = EXCLUDED.actualizado_en, total_filas = EXCLUDED.total_filas,
               actualizado_por = EXCLUDED.actualizado_por""",
        (empresa_id, now, len(filas), actualizado_por),
    )
    conn.commit()
    cur.close(); conn.close()


def obtener_meta_inventario_cache(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT actualizado_en, total_filas, actualizado_por FROM inventario_cache_meta WHERE empresa_id = %s",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def obtener_config_sync_inventario(empresa_id):
    """Configuración de sincronización automática del respaldo de
    inventario, editable desde la propia app (Administrar → Inventario
    completo), sin tocar variables de entorno ni un cron externo."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT sync_inventario_activo, sync_inventario_hora, sync_inventario_ultima_fecha FROM empresas WHERE id = %s",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return {"activo": False, "hora": 3, "ultima_fecha": None}
    return {
        "activo": bool(row["sync_inventario_activo"]),
        "hora": row["sync_inventario_hora"],
        "ultima_fecha": row["sync_inventario_ultima_fecha"],
    }


def guardar_config_sync_inventario(empresa_id, activo, hora):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE empresas SET sync_inventario_activo = %s, sync_inventario_hora = %s WHERE id = %s",
        (activo, hora, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def listar_empresas_con_sync_inventario_activo():
    """Para el scheduler interno: qué empresas tienen la sincronización
    automática activada, a qué hora, y cuándo corrió por última vez (para
    no correrla dos veces el mismo día)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, sync_inventario_hora, sync_inventario_ultima_fecha FROM empresas WHERE sync_inventario_activo = TRUE"
    )
    filas = cur.fetchall()
    cur.close(); conn.close()
    return [dict(f) for f in filas]


def marcar_sync_inventario_ejecutado(empresa_id, fecha):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET sync_inventario_ultima_fecha = %s WHERE id = %s", (fecha, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def listar_almacenes_inventario_cache(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT DISTINCT almacen_id, almacen_nombre FROM inventario_cache WHERE empresa_id = %s ORDER BY almacen_nombre",
        (empresa_id,),
    )
    filas = cur.fetchall()
    cur.close(); conn.close()
    return [{"almacen_id": r["almacen_id"], "nombre": r["almacen_nombre"] or "Sin nombre"} for r in filas]


def listar_inventario_cache(empresa_id, almacen_id=None, busqueda=None, limite=None):
    """limite=None (default) trae TODAS las filas que apliquen — antes
    tenía un tope fijo de 2000 que cortaba el inventario en empresas con
    más artículos; ahora solo se acota si se pasa un número explícito."""
    conn = get_connection()
    cur = conn.cursor()
    condiciones = ["empresa_id = %s"]
    parametros = [empresa_id]
    if almacen_id:
        condiciones.append("almacen_id = %s")
        parametros.append(almacen_id)
    if busqueda:
        condiciones.append("(nombre ILIKE %s OR clave ILIKE %s)")
        parametros += [f"%{busqueda}%", f"%{busqueda}%"]
    sql = f"SELECT * FROM inventario_cache WHERE {' AND '.join(condiciones)} ORDER BY nombre"
    if limite is not None:
        sql += " LIMIT %s"
        parametros.append(limite)
    cur.execute(sql, parametros)
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def _producto_cache_desde_filas(articulo_id, filas):
    """Arma la misma forma de respuesta que usa el Checador de precio en
    vivo (articulo_id/nombre/claves/precio_con_impuesto/existencia_total/
    almacenes[]) pero a partir de varias filas del respaldo local (una
    por almacén) — así el frontend no tiene que distinguir entre las 2
    fuentes para pintar la pantalla. El respaldo no guarda "comprometido"
    ni "último movimiento" (esos solo existen en vivo), así que esos
    campos van en null/igual a la existencia — el frontend ya los pinta
    como "—" cuando vienen vacíos."""
    if not filas:
        return None
    primera = filas[0]
    almacenes = [
        {
            "almacen_id": f["almacen_id"],
            "almacen_nombre": f["almacen_nombre"] or f"Almacén {f['almacen_id']}",
            "existencia": float(f["existencia"] or 0),
            "comprometido": None,
            "disponible": float(f["existencia"] or 0),
            "ultimo_movimiento": None,
        }
        for f in filas if float(f["existencia"] or 0) > 0
    ]
    almacenes.sort(key=lambda a: a["almacen_nombre"])
    existencia_total = sum(a["existencia"] for a in almacenes)
    return {
        "articulo_id": articulo_id,
        "nombre": primera["nombre"],
        "claves": [primera["clave"]] if primera["clave"] else [],
        "precio_con_impuesto": float(primera["precio_venta"]) if primera["precio_venta"] is not None else None,
        "existencia_total": existencia_total,
        "comprometido_total": None,
        "disponible_total": existencia_total,
        "ultimo_movimiento": None,
        "almacenes": almacenes,
    }


def buscar_producto_cache_por_clave(empresa_id, clave):
    """Igual que microsip.buscar_producto_por_clave, pero leyendo del
    respaldo local — para cuando se pierde la conexión con Microsip."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT articulo_id FROM inventario_cache WHERE empresa_id = %s AND clave ILIKE %s LIMIT 1",
        (empresa_id, clave),
    )
    fila = cur.fetchone()
    if not fila:
        cur.close(); conn.close()
        return None
    articulo_id = fila["articulo_id"]
    cur.execute(
        "SELECT * FROM inventario_cache WHERE empresa_id = %s AND articulo_id = %s",
        (empresa_id, articulo_id),
    )
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return _producto_cache_desde_filas(articulo_id, filas)


def buscar_producto_cache_por_articulo(empresa_id, articulo_id):
    """Igual que buscar_producto_cache_por_clave, pero ya con el
    ARTICULO_ID conocido (ej. tras elegirlo del buscador por nombre)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM inventario_cache WHERE empresa_id = %s AND articulo_id = %s",
        (empresa_id, articulo_id),
    )
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return _producto_cache_desde_filas(articulo_id, filas)


def buscar_productos_cache_por_nombre(empresa_id, texto, limite=60):
    """Igual que microsip.buscar_productos_por_nombre, pero leyendo del
    respaldo local — para el botón de lupa cuando Microsip no responde."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT DISTINCT ON (articulo_id) articulo_id, nombre, clave
           FROM inventario_cache
           WHERE empresa_id = %s AND nombre ILIKE %s
           ORDER BY articulo_id, nombre
           LIMIT %s""",
        (empresa_id, f"%{texto}%", limite),
    )
    filas = cur.fetchall()
    cur.close(); conn.close()
    return [{"articulo_id": f["articulo_id"], "nombre": f["nombre"], "clave": f["clave"]} for f in filas]


def actualizar_politicas_empresa(empresa_id, texto):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET politicas_texto = %s WHERE id = %s", (texto, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def actualizar_apariencia_empresa(empresa_id, tema=None, color_acento="__sin_cambio__",
                                   fondo_color="__sin_cambio__", fondo_base64="__sin_cambio__"):
    """Cada campo de color/fondo puede mandarse como None explícito para quitarlo
    (volver al valor por defecto) — por eso usan un centinela para distinguir
    'no lo toques' de 'ponlo en null'."""
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if tema is not None:
        campos.append("tema = %s"); valores.append(tema)
    if color_acento != "__sin_cambio__":
        campos.append("color_acento = %s"); valores.append(color_acento)
    if fondo_color != "__sin_cambio__":
        campos.append("fondo_color = %s"); valores.append(fondo_color)
    if fondo_base64 != "__sin_cambio__":
        campos.append("fondo_base64 = %s"); valores.append(fondo_base64)
    if campos:
        valores.append(empresa_id)
        cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def crear_empresa(nombre, admin_username, admin_password, admin_nombre):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    try:
        cur.execute("INSERT INTO empresas (nombre, creado_en) VALUES (%s, %s) RETURNING id", (nombre, now))
        empresa_id = cur.fetchone()["id"]

        cur.execute(
            "INSERT INTO users (empresa_id, username, password_hash, nombre_completo, rol, creado_en, acceso_asistente_ia) VALUES (%s, %s, %s, %s, 'admin', %s, TRUE)",
            (empresa_id, admin_username, auth.hash_password(admin_password), admin_nombre, now),
        )

        cur.executemany(
            "INSERT INTO departamentos (empresa_id, nombre) VALUES (%s, %s)",
            [(empresa_id, d) for d in _DEPARTAMENTOS_INICIALES],
        )
        cur.executemany(
            "INSERT INTO categorias (empresa_id, nombre) VALUES (%s, %s)",
            [(empresa_id, c) for c in _CATEGORIAS_INICIALES],
        )
        conn.commit()
    finally:
        cur.close(); conn.close()
    return empresa_id


def actualizar_empresa(empresa_id, nombre=None, activo=None, datos_pago_cotizacion=None):
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if nombre is not None:
        campos.append("nombre = %s"); valores.append(nombre)
    if activo is not None:
        campos.append("activo = %s"); valores.append(activo)
    if datos_pago_cotizacion is not None:
        campos.append("datos_pago_cotizacion = %s"); valores.append(datos_pago_cotizacion)
    if campos:
        valores.append(empresa_id)
        cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def actualizar_logo_empresa(empresa_id, logo_base64):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET logo_base64 = %s WHERE id = %s", (logo_base64, empresa_id))
    conn.commit()
    cur.close(); conn.close()


MODULOS_EMPRESA = {
    "modulo_equipos": "acceso_equipos", "modulo_compras": "acceso_compras", "modulo_rh": "acceso_rh",
    "modulo_dashboard": "acceso_dashboard", "modulo_reparaciones": "acceso_reparaciones",
    "modulo_laboratorio": "acceso_laboratorio",
    "modulo_entregas": "acceso_entregas", "modulo_checador_precio": "acceso_checador_precio",
    "modulo_marketing": "acceso_marketing", "modulo_crm": "acceso_crm", "modulo_asistente_ia": "acceso_asistente_ia",
    "modulo_shopify": "acceso_shopify",
    "modulo_turnos": "acceso_turnos",
    "modulo_soporte": "acceso_soporte",
    "modulo_concursos": "acceso_concursos",
}


def obtener_bienvenida_empresa(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT modulo_bienvenida, bienvenida_nombre, bienvenida_texto FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    row = dict(row) if row else {}
    return {"activa": row.get("modulo_bienvenida", True) is not False,
            "nombre": (row.get("bienvenida_nombre") or "").strip() or "Bienvenido",
            "texto": row.get("bienvenida_texto") or ""}


def guardar_bienvenida_empresa(empresa_id, activa, nombre, texto):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET modulo_bienvenida = %s, bienvenida_nombre = %s, bienvenida_texto = %s WHERE id = %s",
                (bool(activa), nombre, texto, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Anuncios de RH ----

def crear_anuncio(empresa_id, titulo, texto, imagen_base64, audiencia_tipo, sucursales, departamentos, vigente_hasta, creado_por_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO anuncios (empresa_id, titulo, texto, imagen_base64, audiencia_tipo, sucursales_json,
                                       departamentos_json, vigente_hasta, creado_por_id, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, titulo, texto, imagen_base64, audiencia_tipo, json.dumps(sucursales or []),
                 json.dumps(departamentos or [], ensure_ascii=False), vigente_hasta, creado_por_id,
                 ahora().isoformat(timespec="seconds")))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def marcar_anuncio_enviados(anuncio_id, n):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE anuncios SET enviados = %s WHERE id = %s", (n, anuncio_id))
    conn.commit()
    cur.close(); conn.close()


def _fila_anuncio(r, con_imagen=True):
    a = dict(r)
    for campo in ("sucursales_json", "departamentos_json"):
        try:
            a[campo.replace("_json", "")] = json.loads(a.pop(campo) or "[]")
        except (TypeError, ValueError):
            a[campo.replace("_json", "")] = []
    if not con_imagen:
        a["tiene_imagen"] = bool(a.pop("imagen_base64", None))
    return a


def listar_anuncios(empresa_id, limite=100):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT a.*, u.nombre_completo AS creado_por_nombre FROM anuncios a
                   LEFT JOIN users u ON u.id = a.creado_por_id
                   WHERE a.empresa_id = %s ORDER BY a.creado_en DESC LIMIT %s""", (empresa_id, limite))
    filas = [_fila_anuncio(r, con_imagen=False) for r in cur.fetchall()]
    cur.execute("SELECT id, nombre FROM sucursales_reparacion WHERE empresa_id = %s", (empresa_id,))
    nombres = {r["id"]: r["nombre"] for r in cur.fetchall()}
    cur.close(); conn.close()
    for f in filas:
        f["sucursales_nombres"] = [nombres.get(int(x), f"#{x}") for x in f.get("sucursales") or []]
    return filas


def obtener_anuncio(empresa_id, anuncio_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM anuncios WHERE empresa_id = %s AND id = %s", (empresa_id, anuncio_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return _fila_anuncio(r) if r else None


def borrar_anuncio(empresa_id, anuncio_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM anuncios WHERE empresa_id = %s AND id = %s", (empresa_id, anuncio_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def destinatarios_anuncio(empresa_id, audiencia_tipo, sucursales, departamentos):
    """ids de usuarios activos (sin estudiantes) a los que les toca."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id, u.sucursal_id, s.departamento FROM users u
                   LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.activo = TRUE AND u.rol IS DISTINCT FROM 'estudiante'
                     AND u.rol <> 'superadmin'""", (empresa_id,))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    if audiencia_tipo != "segmentado":
        return [f["id"] for f in filas]
    suc = {int(x) for x in sucursales or []}
    dep = {str(x) for x in departamentos or []}
    return [f["id"] for f in filas if f["sucursal_id"] in suc or (f["departamento"] and f["departamento"] in dep)]


def anuncios_para_usuario(empresa_id, usuario_id, limite=30):
    """Los anuncios que le tocan a esta persona (todos o de su sucursal /
    departamento), del más nuevo al más viejo, sin los ya vencidos."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.sucursal_id, s.departamento FROM users u
                   LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id WHERE u.id = %s""", (usuario_id,))
    yo = dict(cur.fetchone() or {})
    hoy = ahora().date().isoformat()
    cur.execute("""SELECT a.*, u.nombre_completo AS creado_por_nombre FROM anuncios a
                   LEFT JOIN users u ON u.id = a.creado_por_id
                   WHERE a.empresa_id = %s AND (a.vigente_hasta IS NULL OR a.vigente_hasta >= %s)
                   ORDER BY a.creado_en DESC LIMIT 200""", (empresa_id, hoy))
    filas = [_fila_anuncio(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    mios = []
    for a in filas:
        if a["audiencia_tipo"] == "segmentado":
            if yo.get("sucursal_id") not in {int(x) for x in a["sucursales"]} and \
                    not (yo.get("departamento") and yo["departamento"] in a["departamentos"]):
                continue
        mios.append(a)
        if len(mios) >= limite:
            break
    return mios


def dispositivos_push_de_usuario(usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT app, plataforma, actualizado_en, RIGHT(token, 8) AS token_final FROM dispositivos_push
                   WHERE usuario_id = %s ORDER BY actualizado_en DESC""", (usuario_id,))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def obtener_modulos_empresa(empresa_id):
    """Regresa los módulos habilitados para la empresa, ya con las
    llaves 'acceso_X' (para poder combinarlos directo con los permisos
    del usuario en _con_permisos, sin traducir nombres)."""
    conn = get_connection()
    cur = conn.cursor()
    columnas = ", ".join(MODULOS_EMPRESA.keys())
    cur.execute(f"SELECT {columnas} FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return {}
    row = dict(row)
    return {clave_acceso: row[clave_modulo] for clave_modulo, clave_acceso in MODULOS_EMPRESA.items()}


def actualizar_modulos_empresa(empresa_id, modulos: dict):
    """modulos: dict con llaves 'modulo_X' (las mismas de MODULOS_EMPRESA)
    y valores booleanos — solo actualiza las que vengan en el dict."""
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    for clave in MODULOS_EMPRESA:
        if clave in modulos:
            campos.append(f"{clave} = %s")
            valores.append(bool(modulos[clave]))
    if campos:
        valores.append(empresa_id)
        cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


# ---- Usuarios (dentro de una empresa) ----

def obtener_usuario_por_username(username):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = %s", (username,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def obtener_usuario_activo_por_numero_empleado(empresa_id, numero_empleado, excluir_id=None):
    """Para no permitir dos cuentas activas con el mismo número de
    empleado (la misma persona real dos veces) — se usa al crear o editar
    un usuario. Ignora usuarios desactivados (si alguien se fue y se
    reutiliza su número más adelante, eso sí es válido)."""
    if not numero_empleado:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, nombre_completo, username FROM users WHERE empresa_id = %s AND numero_empleado = %s AND activo = TRUE AND id != %s",
        (empresa_id, numero_empleado, excluir_id or 0),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def listar_usuarios(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT u.id, u.username, u.nombre_completo, u.rol, u.puesto, u.telefono_whatsapp, u.activo, u.creado_en,
                  u.restriccion_categoria, u.acceso_equipos, u.acceso_administracion, u.acceso_compras,
                  u.acceso_rh, u.acceso_dashboard, u.acceso_tickets, u.acceso_reparaciones, u.acceso_laboratorio, u.acceso_laboratorio_entrega, u.acceso_logistica_reparaciones, u.acceso_proyectos, u.admin_proyectos, u.acceso_checador, u.acceso_entregas,
                  u.acceso_checador_precio, u.acceso_marketing, u.acceso_crm, u.acceso_asistente_ia, u.acceso_datos_empleado_rh, u.acceso_monitoreo, u.acceso_shopify, u.monitoreo_activo,
                  u.acceso_turnos, u.ventanilla_turnos, u.acceso_soporte, u.admin_soporte, u.acceso_sistemas, u.acceso_inventarios, u.acceso_asistencia_maquila, u.maquila,
                  (SELECT MAX(fecha_aceptacion) FROM consentimientos_monitoreo c WHERE c.usuario_id = u.id) AS monitoreo_aceptado_en,
                  u.numero_empleado, u.sucursal_id, s.nombre AS sucursal_nombre,
                  u.rfc, u.curp, u.numero_licencia, u.tipo_licencia, u.vigencia_licencia,
                  u.acceso_app, u.departamento
           FROM users u
           LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
           WHERE u.empresa_id = %s AND u.rol IS DISTINCT FROM 'estudiante'
           ORDER BY u.nombre_completo""",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_usuario_por_id(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT u.id, u.username, u.nombre_completo, u.rol, u.puesto, u.numero_empleado, u.sucursal_id,
                  u.telefono_whatsapp,
                  u.fecha_ingreso_ajustada, u.notas_ajuste_antiguedad, u.vacaciones_tomadas_previas,
                  u.rfc, u.curp, u.nss, u.departamento, u.fecha_nacimiento, u.apellido_paterno, u.apellido_materno,
                  u.nombres, u.salario_diario::float AS salario_diario, u.sueldo_quincenal::float AS sueldo_quincenal
           FROM users u WHERE u.empresa_id = %s AND u.id = %s""",
        (empresa_id, usuario_id),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def guardar_ajuste_antiguedad_usuario(empresa_id, usuario_id, fecha_ingreso_ajustada, notas):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE users SET fecha_ingreso_ajustada = %s, notas_ajuste_antiguedad = %s WHERE empresa_id = %s AND id = %s",
        (fecha_ingreso_ajustada, notas, empresa_id, usuario_id),
    )
    conn.commit()
    cur.close(); conn.close()


def listar_usuarios_master(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, nombre_completo, telefono_whatsapp FROM users WHERE empresa_id = %s AND rol = 'master' AND activo = TRUE",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_permisos_usuario(usuario_id):
    """Permisos vigentes de un usuario, leídos frescos de la base (no del JWT, para que
    un cambio de permisos aplique de inmediato sin esperar a que vuelva a iniciar sesión)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT restriccion_categoria, acceso_equipos, acceso_administracion, acceso_compras, acceso_rh,
                  acceso_dashboard, acceso_tickets, acceso_reparaciones, acceso_laboratorio, acceso_laboratorio_entrega, acceso_logistica_reparaciones, acceso_proyectos, admin_proyectos, acceso_checador, acceso_entregas, acceso_checador_precio,
                  acceso_marketing, acceso_crm, acceso_asistente_ia, acceso_datos_empleado_rh, acceso_monitoreo, acceso_shopify, monitoreo_activo,
                  acceso_turnos, ventanilla_turnos, ver_mi_asistencia, acceso_soporte, admin_soporte, acceso_sistemas, acceso_inventarios,
                  acceso_asistencia_maquila
           FROM users WHERE id = %s""",
        (usuario_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else {}


def obtener_departamento_usuario(usuario_id):
    """El departamento del usuario: el suyo propio si RH se lo puso (empresas
    sin Microsip), si no, el heredado de su sucursal (si tiene una asignada
    y esa sucursal tiene un departamento vinculado). None si no aplica."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT COALESCE(NULLIF(TRIM(u.departamento), ''), s.departamento) AS departamento
        FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
        WHERE u.id = %s
    """, (usuario_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return row["departamento"] if row else None


def obtener_sucursal_id_usuario(usuario_id):
    """La sucursal directamente asignada al usuario (None si no tiene)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT sucursal_id FROM users WHERE id = %s", (usuario_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return row["sucursal_id"] if row else None


def listar_tecnicos_activos(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, nombre_completo, telefono_whatsapp FROM users WHERE empresa_id = %s AND rol IN ('tecnico','admin') AND activo = TRUE ORDER BY nombre_completo",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def listar_usuarios_activos(empresa_id):
    """Todos los usuarios activos de la empresa, cualquier rol — para elegir participantes de un proyecto."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, nombre_completo, rol, puesto, numero_empleado, sucursal_id FROM users "
        "WHERE empresa_id = %s AND activo = TRUE AND rol IS DISTINCT FROM 'estudiante' ORDER BY nombre_completo",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


# ==================== Capacitación obligatoria (RH) ====================

def crear_material_capacitacion(empresa_id, titulo, descripcion, tipo, archivo_base64, archivo_nombre,
                                 video_url, orden, creado_por, audiencia_tipo="todos",
                                 departamentos=None, sucursales=None, usuarios=None, requiere_firma=True):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO capacitacion_materiales
               (empresa_id, titulo, descripcion, tipo, archivo_base64, archivo_nombre, video_url, orden, creado_por, creado_en, audiencia_tipo, requiere_firma)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, titulo, descripcion, tipo, archivo_base64, archivo_nombre, video_url, orden,
         creado_por, ahora().isoformat(timespec="seconds"), audiencia_tipo, bool(requiere_firma)),
    )
    nuevo_id = cur.fetchone()["id"]
    _reemplazar_audiencia_material(cur, nuevo_id, departamentos, sucursales, usuarios)
    conn.commit()
    cur.close(); conn.close()
    return nuevo_id


def _reemplazar_audiencia_material(cur, material_id, departamentos, sucursales, usuarios):
    """Borra y vuelve a insertar los 3 catálogos de audiencia de un
    material — se usa tanto al crearlo como al editarlo. Recibe el cursor
    ya abierto (no abre/cierra conexión) para poder correr junto con el
    UPDATE/INSERT del material en la misma transacción."""
    cur.execute("DELETE FROM capacitacion_material_departamentos WHERE material_id = %s", (material_id,))
    cur.execute("DELETE FROM capacitacion_material_sucursales WHERE material_id = %s", (material_id,))
    cur.execute("DELETE FROM capacitacion_material_usuarios WHERE material_id = %s", (material_id,))
    for depto in (departamentos or []):
        cur.execute(
            "INSERT INTO capacitacion_material_departamentos (material_id, departamento) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (material_id, depto),
        )
    for sucursal_id in (sucursales or []):
        cur.execute(
            "INSERT INTO capacitacion_material_sucursales (material_id, sucursal_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (material_id, sucursal_id),
        )
    for usuario_id in (usuarios or []):
        cur.execute(
            "INSERT INTO capacitacion_material_usuarios (material_id, usuario_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (material_id, usuario_id),
        )


def guardar_audiencia_material_capacitacion(material_id, audiencia_tipo, departamentos, sucursales, usuarios):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE capacitacion_materiales SET audiencia_tipo = %s WHERE id = %s", (audiencia_tipo, material_id))
    _reemplazar_audiencia_material(cur, material_id, departamentos, sucursales, usuarios)
    conn.commit()
    cur.close(); conn.close()


def obtener_audiencia_material_capacitacion(material_id):
    """Para precargar el formulario de edición con lo que ya tenía elegido."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT departamento FROM capacitacion_material_departamentos WHERE material_id = %s", (material_id,))
    departamentos = [r["departamento"] for r in cur.fetchall()]
    cur.execute("SELECT sucursal_id FROM capacitacion_material_sucursales WHERE material_id = %s", (material_id,))
    sucursales = [r["sucursal_id"] for r in cur.fetchall()]
    cur.execute("SELECT usuario_id FROM capacitacion_material_usuarios WHERE material_id = %s", (material_id,))
    usuarios = [r["usuario_id"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return {"departamentos": departamentos, "sucursales": sucursales, "usuarios": usuarios}


def listar_materiales_capacitacion(empresa_id, solo_activos=False):
    conn = get_connection()
    cur = conn.cursor()
    condicion = "AND activo = TRUE" if solo_activos else ""
    cur.execute(
        f"""SELECT m.id, m.titulo, m.descripcion, m.tipo, m.archivo_nombre, m.video_url, m.orden, m.activo,
                   m.creado_por, m.creado_en, m.audiencia_tipo, m.requiere_firma,
                   (SELECT COUNT(*) FROM capacitacion_material_departamentos WHERE material_id = m.id)
                 + (SELECT COUNT(*) FROM capacitacion_material_sucursales WHERE material_id = m.id)
                 + (SELECT COUNT(*) FROM capacitacion_material_usuarios WHERE material_id = m.id) AS audiencia_conteo
            FROM capacitacion_materiales m WHERE empresa_id = %s {condicion}
            ORDER BY orden, creado_en""",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_material_capacitacion(empresa_id, material_id):
    """Incluye archivo_base64 completo — solo para cuando se va a mostrar/descargar ese material puntual."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM capacitacion_materiales WHERE empresa_id = %s AND id = %s",
        (empresa_id, material_id),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def actualizar_material_capacitacion(empresa_id, material_id, campos: dict):
    """campos: cualquier combinación de titulo/descripcion/orden/activo/
    video_url/archivo_base64/archivo_nombre — solo actualiza lo que venga.
    La audiencia (audiencia_tipo/departamentos/sucursales/usuarios) NO va
    aquí — usa guardar_audiencia_material_capacitacion, porque toca varias
    tablas aparte de esta."""
    if not campos:
        return
    conn = get_connection()
    cur = conn.cursor()
    set_sql = ", ".join(f"{k} = %s" for k in campos)
    cur.execute(
        f"UPDATE capacitacion_materiales SET {set_sql} WHERE empresa_id = %s AND id = %s",
        (*campos.values(), empresa_id, material_id),
    )
    conn.commit()
    cur.close(); conn.close()


def eliminar_material_capacitacion(empresa_id, material_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM capacitacion_materiales WHERE empresa_id = %s AND id = %s", (empresa_id, material_id))
    conn.commit()
    cur.close(); conn.close()


def _contexto_audiencia_usuario(usuario_id):
    """sucursal_id y departamento (heredado de su sucursal) de un usuario
    — lo que hace falta para saber si un material segmentado le aplica."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT u.sucursal_id, s.departamento
           FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
           WHERE u.id = %s""",
        (usuario_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return (row["sucursal_id"], row["departamento"]) if row else (None, None)


# Condición SQL compartida: un material aplica a un usuario si es 'todos',
# o si el usuario cae en AL MENOS UNO (OR, no AND) de los 3 catálogos de
# audiencia. %s se repiten aposta: usuario_id, sucursal_id, departamento.
_CONDICION_AUDIENCIA_APLICA = """
    (
        m.audiencia_tipo = 'todos'
        OR EXISTS (SELECT 1 FROM capacitacion_material_usuarios mu WHERE mu.material_id = m.id AND mu.usuario_id = %s)
        OR EXISTS (SELECT 1 FROM capacitacion_material_sucursales ms WHERE ms.material_id = m.id AND ms.sucursal_id = %s)
        OR EXISTS (SELECT 1 FROM capacitacion_material_departamentos md WHERE md.material_id = m.id AND md.departamento = %s)
    )
"""


def materiales_pendientes_usuario(empresa_id, usuario_id):
    """Materiales ACTIVOS de la empresa QUE LE APLICAN a este usuario
    (todos, o segmentados donde caiga por depto/sucursal/usuario) y que
    todavía NO ha marcado como vistos — no requiere una fila de progreso
    previa por usuario (si no existe fila, se considera pendiente)."""
    sucursal_id, departamento = _contexto_audiencia_usuario(usuario_id)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"""SELECT m.id, m.titulo, m.descripcion, m.tipo, m.archivo_nombre, m.video_url, m.requiere_firma
           FROM capacitacion_materiales m
           WHERE m.empresa_id = %s AND m.activo = TRUE
             AND {_CONDICION_AUDIENCIA_APLICA}
             AND NOT EXISTS (
                 SELECT 1 FROM capacitacion_progreso p
                 WHERE p.material_id = m.id AND p.usuario_id = %s
                   AND (m.requiere_firma = FALSE OR p.firmado_en IS NOT NULL)
             )
           ORDER BY m.orden, m.creado_en""",
        (empresa_id, usuario_id, sucursal_id, departamento, usuario_id),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def mis_materiales_capacitacion(empresa_id, usuario_id):
    """Todos los materiales activos QUE LE APLICAN a este usuario, con su
    estatus (visto/pendiente), para su checklist personal. Incluye el PDF
    completo (archivo_base64) desde aquí mismo — a propósito, para poder
    abrirlo con window.open() en el MISMO clic sin ningún await de por
    medio (si se pide en una llamada aparte al momento de abrir, el hueco
    entre el clic y el window.open() hace que el navegador lo bloquee
    como popup)."""
    sucursal_id, departamento = _contexto_audiencia_usuario(usuario_id)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"""SELECT m.id, m.titulo, m.descripcion, m.tipo, m.archivo_nombre, m.archivo_base64, m.video_url, p.visto_en,
                  m.requiere_firma, p.firmado_en, p.firma_nombre
           FROM capacitacion_materiales m
           LEFT JOIN capacitacion_progreso p ON p.material_id = m.id AND p.usuario_id = %s
           WHERE m.empresa_id = %s AND m.activo = TRUE
             AND {_CONDICION_AUDIENCIA_APLICA}
           ORDER BY m.orden, m.creado_en""",
        (usuario_id, empresa_id, usuario_id, sucursal_id, departamento),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def marcar_material_visto(material_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO capacitacion_progreso (material_id, usuario_id, visto_en)
           VALUES (%s, %s, %s)
           ON CONFLICT (material_id, usuario_id) DO NOTHING""",
        (material_id, usuario_id, ahora().isoformat(timespec="seconds")),
    )
    conn.commit()
    cur.close(); conn.close()


def firmar_material_capacitacion(material_id, usuario_id, firma_base64, firma_nombre, origen=None, ip=None):
    """Firma de enterado. Si ya había fila (lo había abierto), la completa;
    si no, la crea marcando también el visto. Una firma ya hecha NO se
    reemplaza (la primera es la que vale como evidencia)."""
    momento = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO capacitacion_progreso (material_id, usuario_id, visto_en, firma_base64, firma_nombre, firmado_en, firma_origen, firma_ip)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (material_id, usuario_id) DO UPDATE
              SET firma_base64 = EXCLUDED.firma_base64, firma_nombre = EXCLUDED.firma_nombre,
                  firmado_en = EXCLUDED.firmado_en, firma_origen = EXCLUDED.firma_origen, firma_ip = EXCLUDED.firma_ip
            WHERE capacitacion_progreso.firmado_en IS NULL
           RETURNING firmado_en""",
        (material_id, usuario_id, momento, firma_base64, firma_nombre, momento, origen, ip),
    )
    fila = cur.fetchone()
    conn.commit()
    cur.close(); conn.close()
    return bool(fila)


def estado_firmas_usuario(empresa_id, usuario_id):
    """Cuántos documentos de enterado le tocan a la persona y cuántos ya
    firmó — de aquí sale el color del módulo Bienvenido (rojo: ninguno,
    ámbar: le faltan, verde: todos)."""
    sucursal_id, departamento = _contexto_audiencia_usuario(usuario_id)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"""SELECT m.id, m.requiere_firma, p.visto_en, p.firmado_en
           FROM capacitacion_materiales m
           LEFT JOIN capacitacion_progreso p ON p.material_id = m.id AND p.usuario_id = %s
           WHERE m.empresa_id = %s AND m.activo = TRUE
             AND {_CONDICION_AUDIENCIA_APLICA}""",
        (usuario_id, empresa_id, usuario_id, sucursal_id, departamento),
    )
    filas = cur.fetchall()
    cur.close(); conn.close()
    con_firma = [r for r in filas if r["requiere_firma"]]
    firmados = sum(1 for r in con_firma if r["firmado_en"])
    sin_firma_pendientes = sum(1 for r in filas if not r["requiere_firma"] and not r["visto_en"])
    total = len(con_firma)
    if total == 0:
        estado = "sin_documentos"
    elif firmados == 0:
        estado = "sin_firma"
    elif firmados < total:
        estado = "parcial"
    else:
        estado = "completo"
    return {
        "total": total, "firmados": firmados, "por_firmar": total - firmados,
        "por_ver": sin_firma_pendientes, "estado": estado,
    }


def firmas_material_capacitacion(empresa_id, material_id):
    """Quién firmó un documento (con la imagen de la firma) — para que RH
    imprima la lista de enterados como evidencia."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT p.usuario_id, u.nombre_completo, p.firma_nombre, p.firma_base64, p.firmado_en, p.firma_origen, p.visto_en
           FROM capacitacion_progreso p
           JOIN capacitacion_materiales m ON m.id = p.material_id
           JOIN users u ON u.id = p.usuario_id
           WHERE m.empresa_id = %s AND p.material_id = %s AND p.firmado_en IS NOT NULL
           ORDER BY p.firmado_en""",
        (empresa_id, material_id),
    )
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def estatus_capacitacion_empresa(empresa_id):
    """Matriz completa para RH: cada usuario activo x cada material activo
    QUE LE APLIQUE (los segmentados que no le tocan salen como 'no
    aplica', no como pendiente), con fecha en que lo vio (o None si sigue
    pendiente) — para la pantalla de estatus en Administrar RH →
    Capacitación."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT u.id, u.nombre_completo, u.rol, u.sucursal_id, s.departamento
           FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
           WHERE u.empresa_id = %s AND u.activo = TRUE AND u.rol IS DISTINCT FROM 'estudiante'
           ORDER BY u.nombre_completo""",
        (empresa_id,),
    )
    usuarios = [dict(r) for r in cur.fetchall()]
    cur.execute(
        "SELECT id, titulo, tipo, audiencia_tipo, requiere_firma FROM capacitacion_materiales WHERE empresa_id = %s AND activo = TRUE ORDER BY orden, creado_en",
        (empresa_id,),
    )
    materiales = [dict(r) for r in cur.fetchall()]
    cur.execute(
        """SELECT p.usuario_id, p.material_id, p.visto_en, p.firmado_en
           FROM capacitacion_progreso p
           JOIN capacitacion_materiales m ON m.id = p.material_id
           WHERE m.empresa_id = %s""",
        (empresa_id,),
    )
    vistos, firmados = {}, {}
    for r in cur.fetchall():
        vistos[(r["usuario_id"], r["material_id"])] = r["visto_en"]
        if r["firmado_en"]:
            firmados[(r["usuario_id"], r["material_id"])] = r["firmado_en"]
    # Catálogos de audiencia de TODOS los materiales segmentados de un jalón
    # (más barato que consultar material por material dentro del doble for).
    cur.execute(
        """SELECT md.material_id, md.departamento FROM capacitacion_material_departamentos md
           JOIN capacitacion_materiales m ON m.id = md.material_id WHERE m.empresa_id = %s""",
        (empresa_id,),
    )
    deptos_por_material = {}
    for r in cur.fetchall():
        deptos_por_material.setdefault(r["material_id"], set()).add(r["departamento"])
    cur.execute(
        """SELECT ms.material_id, ms.sucursal_id FROM capacitacion_material_sucursales ms
           JOIN capacitacion_materiales m ON m.id = ms.material_id WHERE m.empresa_id = %s""",
        (empresa_id,),
    )
    sucursales_por_material = {}
    for r in cur.fetchall():
        sucursales_por_material.setdefault(r["material_id"], set()).add(r["sucursal_id"])
    cur.execute(
        """SELECT mu.material_id, mu.usuario_id FROM capacitacion_material_usuarios mu
           JOIN capacitacion_materiales m ON m.id = mu.material_id WHERE m.empresa_id = %s""",
        (empresa_id,),
    )
    usuarios_por_material = {}
    for r in cur.fetchall():
        usuarios_por_material.setdefault(r["material_id"], set()).add(r["usuario_id"])
    cur.close(); conn.close()
    return {
        "usuarios": usuarios, "materiales": materiales, "vistos": vistos, "firmados": firmados,
        "deptos_por_material": deptos_por_material,
        "sucursales_por_material": sucursales_por_material,
        "usuarios_por_material": usuarios_por_material,
    }


def listar_instaladores_activos(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, nombre_completo, telefono_whatsapp FROM users WHERE empresa_id = %s AND rol = 'instalador' AND activo = TRUE ORDER BY nombre_completo",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def crear_usuario(empresa_id, username, password, nombre_completo, rol, telefono_whatsapp=None, puesto=None,
                   sucursal_id=None, numero_empleado=None, password_hash=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO users (empresa_id, username, password_hash, nombre_completo, rol, telefono_whatsapp, puesto,
                               sucursal_id, numero_empleado, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, username, password_hash or auth.hash_password(password), nombre_completo, rol, telefono_whatsapp, puesto,
         sucursal_id, numero_empleado, now),
    )
    user_id = cur.fetchone()["id"]
    if rol == "admin":
        # Mouse (el asistente de IA) viene cerrado por default para todos,
        # EXCEPTO el administrador, que lo tiene activo de entrada.
        cur.execute("UPDATE users SET acceso_asistente_ia = TRUE WHERE id = %s", (user_id,))
    elif rol == "almacen":
        # Por default, un encargado de almacén nuevo arranca sin los demás
        # módulos — el administrador puede darle más después desde
        # Administrar → Accesos.
        cur.execute(
            """UPDATE users SET acceso_tickets = FALSE, acceso_equipos = FALSE,
                                 acceso_compras = FALSE, acceso_rh = FALSE WHERE id = %s""",
            (user_id,),
        )
    elif rol == "instalador":
        # Un instalador nuevo arranca solo con acceso a Entregas — el
        # administrador puede darle más después desde Administrar → Accesos.
        cur.execute(
            """UPDATE users SET acceso_tickets = FALSE, acceso_equipos = FALSE,
                                 acceso_compras = FALSE, acceso_rh = FALSE WHERE id = %s""",
            (user_id,),
        )
    elif rol == "encargado_sucursal":
        # El encargado de sucursal SÍ necesita ver RH por default — es
        # justo su función (aceptar incidencias de su gente) — pero no
        # necesita los demás módulos salvo que el administrador se los dé.
        cur.execute(
            """UPDATE users SET acceso_tickets = FALSE, acceso_equipos = FALSE,
                                 acceso_compras = FALSE WHERE id = %s""",
            (user_id,),
        )
    elif rol == "estudiante":
        # Una cuenta de estudiante (portal propio de Laboratorio, Fase 1) es
        # SOLO para eso -- nunca ve Tickets, Reparaciones, RH, ni nada más de
        # la app, sin importar lo que el administrador tenga configurado por
        # default para otros roles. acceso_laboratorio se queda en TRUE (el
        # default de la columna) -- es su único módulo.
        cur.execute(
            """UPDATE users SET acceso_equipos = FALSE, acceso_administracion = FALSE, acceso_compras = FALSE,
                                 acceso_rh = FALSE, acceso_tickets = FALSE, acceso_reparaciones = FALSE,
                                 acceso_dashboard = FALSE, acceso_entregas = FALSE, acceso_checador_precio = FALSE,
                                 acceso_crm = FALSE, acceso_shopify = FALSE, acceso_marketing = FALSE,
                                 acceso_turnos = FALSE
                             WHERE id = %s""",
            (user_id,),
        )
    conn.commit()
    cur.close(); conn.close()
    return user_id


def actualizar_usuario(usuario_id, nombre_completo=None, rol=None, telefono_whatsapp=None, activo=None, password=None,
                        puesto=None, restriccion_categoria="__sin_cambio__", acceso_equipos=None,
                        acceso_administracion=None, acceso_compras=None, acceso_rh=None, acceso_dashboard=None,
                        acceso_tickets=None, acceso_reparaciones=None, acceso_laboratorio=None, acceso_laboratorio_entrega=None, acceso_entregas=None,
                        acceso_logistica_reparaciones=None, acceso_proyectos=None, admin_proyectos=None, acceso_checador=None,
                        acceso_checador_precio=None, acceso_marketing=None, acceso_crm=None, acceso_asistente_ia=None, acceso_inventarios=None,
                        acceso_datos_empleado_rh=None, acceso_monitoreo=None, acceso_shopify=None, acceso_turnos=None,
                        acceso_soporte=None, admin_soporte=None, acceso_sistemas=None, acceso_asistencia_maquila=None,
                        monitoreo_activo=None,
                        sucursal_id="__sin_cambio__", numero_empleado="__sin_cambio__",
                        rfc="__sin_cambio__", curp="__sin_cambio__", numero_licencia="__sin_cambio__",
                        tipo_licencia="__sin_cambio__", vigencia_licencia="__sin_cambio__",
                        ventanilla_turnos="__sin_cambio__"):
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if nombre_completo is not None:
        campos.append("nombre_completo = %s"); valores.append(nombre_completo)
    if rol is not None:
        campos.append("rol = %s"); valores.append(rol)
    if telefono_whatsapp is not None:
        campos.append("telefono_whatsapp = %s"); valores.append(telefono_whatsapp)
    if puesto is not None:
        campos.append("puesto = %s"); valores.append(puesto)
    if activo is not None:
        campos.append("activo = %s"); valores.append(activo)
    if password:
        campos.append("password_hash = %s"); valores.append(auth.hash_password(password))
    if restriccion_categoria != "__sin_cambio__":  # permite mandar None explícito para quitar la restricción
        campos.append("restriccion_categoria = %s"); valores.append(restriccion_categoria)
    if acceso_equipos is not None:
        campos.append("acceso_equipos = %s"); valores.append(acceso_equipos)
    if acceso_administracion is not None:
        campos.append("acceso_administracion = %s"); valores.append(acceso_administracion)
    if acceso_compras is not None:
        campos.append("acceso_compras = %s"); valores.append(acceso_compras)
    if acceso_rh is not None:
        campos.append("acceso_rh = %s"); valores.append(acceso_rh)
    if acceso_dashboard is not None:
        campos.append("acceso_dashboard = %s"); valores.append(acceso_dashboard)
    if acceso_tickets is not None:
        campos.append("acceso_tickets = %s"); valores.append(acceso_tickets)
    if acceso_reparaciones is not None:
        campos.append("acceso_reparaciones = %s"); valores.append(acceso_reparaciones)
    if acceso_laboratorio is not None:
        campos.append("acceso_laboratorio = %s"); valores.append(acceso_laboratorio)
    if acceso_laboratorio_entrega is not None:
        campos.append("acceso_laboratorio_entrega = %s"); valores.append(acceso_laboratorio_entrega)
    if acceso_logistica_reparaciones is not None:
        campos.append("acceso_logistica_reparaciones = %s"); valores.append(acceso_logistica_reparaciones)
    if acceso_proyectos is not None:
        campos.append("acceso_proyectos = %s"); valores.append(acceso_proyectos)
    if admin_proyectos is not None:
        campos.append("admin_proyectos = %s"); valores.append(admin_proyectos)
    if acceso_checador is not None:
        campos.append("acceso_checador = %s"); valores.append(acceso_checador)
    if acceso_entregas is not None:
        campos.append("acceso_entregas = %s"); valores.append(acceso_entregas)
    if acceso_checador_precio is not None:
        campos.append("acceso_checador_precio = %s"); valores.append(acceso_checador_precio)
    if acceso_inventarios is not None:
        campos.append("acceso_inventarios = %s"); valores.append(acceso_inventarios)
    if acceso_marketing is not None:
        campos.append("acceso_marketing = %s"); valores.append(acceso_marketing)
    if acceso_crm is not None:
        campos.append("acceso_crm = %s"); valores.append(acceso_crm)
    if acceso_asistente_ia is not None:
        campos.append("acceso_asistente_ia = %s"); valores.append(acceso_asistente_ia)
    if acceso_datos_empleado_rh is not None:
        campos.append("acceso_datos_empleado_rh = %s"); valores.append(acceso_datos_empleado_rh)
    if acceso_monitoreo is not None:
        campos.append("acceso_monitoreo = %s"); valores.append(acceso_monitoreo)
    if acceso_shopify is not None:
        campos.append("acceso_shopify = %s"); valores.append(acceso_shopify)
    if acceso_turnos is not None:
        campos.append("acceso_turnos = %s"); valores.append(acceso_turnos)
    if acceso_soporte is not None:
        campos.append("acceso_soporte = %s"); valores.append(acceso_soporte)
    if admin_soporte is not None:
        campos.append("admin_soporte = %s"); valores.append(admin_soporte)
    if acceso_sistemas is not None:
        campos.append("acceso_sistemas = %s"); valores.append(acceso_sistemas)
    if acceso_asistencia_maquila is not None:
        campos.append("acceso_asistencia_maquila = %s"); valores.append(acceso_asistencia_maquila)
    if ventanilla_turnos != "__sin_cambio__":  # permite mandar None explícito para quitarla
        campos.append("ventanilla_turnos = %s"); valores.append(ventanilla_turnos)
    if monitoreo_activo is not None:
        campos.append("monitoreo_activo = %s"); valores.append(monitoreo_activo)
    if sucursal_id != "__sin_cambio__":  # permite mandar None explícito para quitar la sucursal
        campos.append("sucursal_id = %s"); valores.append(sucursal_id)
    if numero_empleado != "__sin_cambio__":  # permite mandar None explícito para quitarlo
        campos.append("numero_empleado = %s"); valores.append(numero_empleado)
    if rfc != "__sin_cambio__":
        campos.append("rfc = %s"); valores.append(rfc)
    if curp != "__sin_cambio__":
        campos.append("curp = %s"); valores.append(curp)
    if numero_licencia != "__sin_cambio__":
        campos.append("numero_licencia = %s"); valores.append(numero_licencia)
    if tipo_licencia != "__sin_cambio__":
        campos.append("tipo_licencia = %s"); valores.append(tipo_licencia)
    if vigencia_licencia != "__sin_cambio__":
        campos.append("vigencia_licencia = %s"); valores.append(vigencia_licencia)
    if campos:
        valores.append(usuario_id)
        cur.execute(f"UPDATE users SET {', '.join(campos)} WHERE id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


# ---- Monitoreo de empleados ----

def usuario_acepto_monitoreo(usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM consentimientos_monitoreo WHERE usuario_id = %s LIMIT 1", (usuario_id,))
    existe = cur.fetchone() is not None
    cur.close(); conn.close()
    return existe


def registrar_aceptacion_monitoreo(usuario_id, ip_address):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO consentimientos_monitoreo (usuario_id, ip_address) VALUES (%s, %s)",
        (usuario_id, ip_address),
    )
    conn.commit()
    cur.close(); conn.close()


def generar_token_monitoreo(usuario_id):
    """Genera (o reemplaza) el token del agente de Windows para este
    usuario. Se muestra UNA vez en el momento de generarlo -- la app no
    lo vuelve a mostrar después, hay que copiarlo entonces al agente."""
    import secrets
    token = secrets.token_urlsafe(32)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET monitoreo_token = %s WHERE id = %s", (token, usuario_id))
    conn.commit()
    cur.close(); conn.close()
    return token


def obtener_usuario_por_token_monitoreo(token):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, empresa_id, monitoreo_activo FROM users WHERE monitoreo_token = %s", (token,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def registrar_eventos_monitoreo(usuario_id, empresa_id, computadora, eventos):
    """eventos: lista de dicts con 'tipo', 'detalle', y opcionalmente
    'fecha_hora' (si no se manda, se usa el momento en que llega al
    servidor)."""
    conn = get_connection()
    cur = conn.cursor()
    for ev in eventos:
        cur.execute(
            """INSERT INTO monitoreo_eventos (usuario_id, empresa_id, computadora, tipo, detalle, fecha_hora)
               VALUES (%s, %s, %s, %s, %s, COALESCE(%s, NOW()))""",
            (usuario_id, empresa_id, computadora, ev.get("tipo"), ev.get("detalle"), ev.get("fecha_hora")),
        )
    conn.commit()
    cur.close(); conn.close()


def listar_eventos_monitoreo(empresa_id, usuario_id=None, computadora=None, tipo=None,
                              fecha_inicio=None, fecha_fin=None, limite=5000):
    """fecha_inicio/fecha_fin: 'YYYY-MM-DD', fecha_fin excluida. Se
    interpretan en hora de Ciudad de México, no UTC, para que "hoy"
    coincida con el día real de la persona que consulta."""
    conn = get_connection()
    cur = conn.cursor()
    query = """SELECT e.id, e.usuario_id, u.nombre_completo, e.computadora, e.tipo, e.detalle, e.fecha_hora
               FROM monitoreo_eventos e JOIN users u ON u.id = e.usuario_id
               WHERE e.empresa_id = %s"""
    params = [empresa_id]
    if usuario_id:
        query += " AND e.usuario_id = %s"; params.append(usuario_id)
    if computadora:
        query += " AND e.computadora = %s"; params.append(computadora)
    if tipo:
        query += " AND e.tipo = %s"; params.append(tipo)
    if fecha_inicio:
        query += " AND e.fecha_hora >= (%s::date AT TIME ZONE 'America/Mexico_City')"; params.append(fecha_inicio)
    if fecha_fin:
        query += " AND e.fecha_hora < (%s::date AT TIME ZONE 'America/Mexico_City')"; params.append(fecha_fin)
    query += " ORDER BY e.fecha_hora DESC LIMIT %s"; params.append(limite)
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def listar_estado_monitoreo(empresa_id):
    """Por cada persona monitoreada: su última actividad reportada y si
    cuenta como "en línea" (algo en los últimos 10 minutos). Se calcula
    todo en SQL para no mezclar la hora "naive" que usa el resto de la
    app con la hora real (con zona) que trae esta tabla."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT u.id, u.nombre_completo,
               MAX(e.fecha_hora) AS ultima_actividad,
               STRING_AGG(DISTINCT e.computadora, ', ') AS computadoras,
               (MAX(e.fecha_hora) > NOW() - INTERVAL '10 minutes') AS en_linea
        FROM users u
        LEFT JOIN monitoreo_eventos e ON e.usuario_id = u.id
        WHERE u.empresa_id = %s AND u.monitoreo_activo = TRUE
        GROUP BY u.id, u.nombre_completo
        ORDER BY u.nombre_completo
    """, (empresa_id,))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def listar_computadoras_monitoreo(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT DISTINCT computadora FROM monitoreo_eventos WHERE empresa_id = %s AND computadora IS NOT NULL ORDER BY 1",
        (empresa_id,),
    )
    nombres = [r["computadora"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return nombres


def eliminar_usuario(usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET activo = FALSE WHERE id = %s", (usuario_id,))
    conn.commit()
    cur.close(); conn.close()


def eliminar_usuario_permanente(usuario_id):
    """Borra el usuario de verdad (no solo lo desactiva). Solo puede
    funcionar si no tiene historial asociado (tickets creados, comentarios,
    incidencias, etc.) — la base de datos rechaza el borrado si lo tiene,
    para no perder ese historial, y aquí se convierte en un ValueError
    claro para que el endpoint se lo explique al administrador."""
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM users WHERE id = %s", (usuario_id,))
        conn.commit()
    except psycopg2.errors.ForeignKeyViolation:
        conn.rollback()
        raise ValueError(
            "Este usuario tiene historial asociado (tickets, incidencias, comentarios, etc.) "
            "y no se puede borrar sin perder esos datos — desactívalo en vez de borrarlo."
        )
    finally:
        cur.close(); conn.close()


# ---- Departamentos ----

def listar_departamentos(empresa_id, solo_activos=True):
    conn = get_connection()
    cur = conn.cursor()
    query = "SELECT * FROM departamentos WHERE empresa_id = %s"
    params = [empresa_id]
    if solo_activos:
        query += " AND activo = TRUE"
    query += " ORDER BY nombre"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def crear_departamento(empresa_id, nombre):
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO departamentos (empresa_id, nombre) VALUES (%s, %s)", (empresa_id, nombre))
        conn.commit()
    finally:
        cur.close(); conn.close()


def cambiar_estado_departamento(empresa_id, depto_id, activo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE departamentos SET activo = %s WHERE id = %s AND empresa_id = %s", (activo, depto_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Categorías ----

def listar_categorias(empresa_id, solo_activos=True):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT c.*, u.nombre_completo AS tecnico_predeterminado_nombre
        FROM categorias c
        LEFT JOIN users u ON u.id = c.tecnico_predeterminado_id
        WHERE c.empresa_id = %s
    """
    params = [empresa_id]
    if solo_activos:
        query += " AND c.activo = TRUE"
    query += " ORDER BY c.nombre"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def crear_categoria(empresa_id, nombre):
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO categorias (empresa_id, nombre) VALUES (%s, %s)", (empresa_id, nombre))
        conn.commit()
    finally:
        cur.close(); conn.close()


def cambiar_estado_categoria(empresa_id, cat_id, activo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE categorias SET activo = %s WHERE id = %s AND empresa_id = %s", (activo, cat_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def asignar_tecnico_categoria(empresa_id, cat_id, tecnico_id):
    """tecnico_id puede ser None para quitar la auto-asignación de esa categoría."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE categorias SET tecnico_predeterminado_id = %s WHERE id = %s AND empresa_id = %s",
                (tecnico_id, cat_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Tickets ----

def _ticket_query_base():
    return """
        SELECT t.*, s.nombre_completo AS solicitante_nombre,
               a.nombre_completo AS asignado_a_nombre
        FROM tickets t
        JOIN users s ON s.id = t.solicitante_id
        LEFT JOIN users a ON a.id = t.asignado_a_id
    """


def _next_folio(cur, empresa_id):
    """Usa el folio MÁS ALTO que ya existe (no un conteo) para que nunca se repita
    uno, aunque se hayan borrado tickets anteriores (con 'Borrar datos', por
    ejemplo) — contar cuántos quedan no sirve porque el número baja pero los
    folios ya usados siguen existiendo."""
    cur.execute("SELECT folio FROM tickets WHERE empresa_id = %s", (empresa_id,))
    maximo = 0
    for row in cur.fetchall():
        try:
            numero = int(row["folio"].split("-")[-1])
            maximo = max(maximo, numero)
        except (ValueError, AttributeError, IndexError, TypeError):
            continue
    return f"TI-{maximo + 1:04d}"


def listar_tickets(empresa_id, estado=None, prioridad=None, categoria=None, solicitante_id=None,
                    departamento=None, fecha_desde=None, fecha_hasta=None, asignado_a_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = _ticket_query_base() + " WHERE t.empresa_id = %s"
    params = [empresa_id]
    if estado:
        query += " AND t.estado = %s"; params.append(estado)
    if prioridad:
        query += " AND t.prioridad = %s"; params.append(prioridad)
    if categoria:
        query += " AND t.categoria = %s"; params.append(categoria)
    if solicitante_id:
        query += " AND t.solicitante_id = %s"; params.append(solicitante_id)
    if asignado_a_id:
        query += " AND t.asignado_a_id = %s"; params.append(asignado_a_id)
    if departamento:
        query += " AND t.departamento = %s"; params.append(departamento)
    if fecha_desde:
        query += " AND t.creado_en >= %s"; params.append(f"{fecha_desde}T00:00:00")
    if fecha_hasta:
        query += " AND t.creado_en <= %s"; params.append(f"{fecha_hasta}T23:59:59")
    query += " ORDER BY CASE t.prioridad WHEN 'urgente' THEN 0 WHEN 'alta' THEN 1 WHEN 'media' THEN 2 ELSE 3 END, t.creado_en DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_ticket(ticket_id, empresa_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = _ticket_query_base() + " WHERE t.id = %s"
    params = [ticket_id]
    if empresa_id is not None:
        query += " AND t.empresa_id = %s"; params.append(empresa_id)
    cur.execute(query, params)
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    ticket = dict(row)
    cur.execute("""
        SELECT c.id, c.texto, c.creado_en, u.nombre_completo AS autor_nombre,
               c.archivo_base64, c.archivo_nombre, c.archivo_tipo
        FROM comentarios c JOIN users u ON u.id = c.autor_id
        WHERE c.ticket_id = %s ORDER BY c.creado_en ASC
    """, (ticket_id,))
    ticket["comentarios"] = [dict(c) for c in cur.fetchall()]
    cur.close(); conn.close()
    return ticket


def crear_ticket(empresa_id, departamento, descripcion, categoria, prioridad, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    folio = _next_folio(cur, empresa_id)
    now = ahora().isoformat(timespec="seconds")

    cur.execute(
        "SELECT tecnico_predeterminado_id FROM categorias WHERE empresa_id = %s AND nombre = %s AND activo = TRUE",
        (empresa_id, categoria),
    )
    fila_categoria = cur.fetchone()
    tecnico_predeterminado_id = fila_categoria["tecnico_predeterminado_id"] if fila_categoria else None

    cur.execute(
        """INSERT INTO tickets
           (empresa_id, folio, departamento, descripcion, categoria, prioridad, estado, solicitante_id,
            asignado_a_id, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, 'abierto', %s, %s, %s, %s) RETURNING id""",
        (empresa_id, folio, departamento, descripcion, categoria, prioridad, usuario_id,
         tecnico_predeterminado_id, now, now),
    )
    ticket_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return obtener_ticket(ticket_id)


def actualizar_ticket(ticket_id, estado=None, prioridad=None, asignado_a_id=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM tickets WHERE id = %s", (ticket_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return None
    now = ahora().isoformat(timespec="seconds")
    campos, valores = [], []
    if estado is not None:
        campos.append("estado = %s"); valores.append(estado)
        campos.append("resuelto_en = %s")
        valores.append(now if estado in ("resuelto", "cerrado") else None)
    if prioridad is not None:
        campos.append("prioridad = %s"); valores.append(prioridad)
    if asignado_a_id is not None:
        campos.append("asignado_a_id = %s"); valores.append(asignado_a_id)
    campos.append("actualizado_en = %s"); valores.append(now)
    valores.append(ticket_id)
    cur.execute(f"UPDATE tickets SET {', '.join(campos)} WHERE id = %s", valores)
    conn.commit()
    cur.close(); conn.close()
    return obtener_ticket(ticket_id)


def agregar_comentario(ticket_id, usuario_id, texto, archivo_base64=None, archivo_nombre=None, archivo_tipo=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM tickets WHERE id = %s", (ticket_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return None
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO comentarios (ticket_id, autor_id, texto, creado_en, archivo_base64, archivo_nombre, archivo_tipo)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (ticket_id, usuario_id, texto, now, archivo_base64, archivo_nombre, archivo_tipo),
    )
    cur.execute("UPDATE tickets SET actualizado_en = %s WHERE id = %s", (now, ticket_id))
    conn.commit()
    cur.close(); conn.close()
    return obtener_ticket(ticket_id)


def firmar_ticket(ticket_id, firma_base64, firmado_por):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM tickets WHERE id = %s", (ticket_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return None
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE tickets
           SET estado = 'cerrado', resuelto_en = %s, actualizado_en = %s,
               firma = %s, firmado_por = %s, firmado_en = %s
           WHERE id = %s""",
        (now, now, firma_base64, firmado_por, now, ticket_id),
    )
    conn.commit()
    cur.close(); conn.close()
    return obtener_ticket(ticket_id)


def estadisticas_dashboard(empresa_id):
    """Resumen para la pantalla EN VIVO del Dashboard (más ligero que
    detalle_dashboard, que es para el PDF: ese trae además los desgloses por
    departamento/categoría/cliente/tipo/persona)."""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT estado, COUNT(*) AS n FROM tickets WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    tickets_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("SELECT estado, COUNT(*) AS n FROM reparaciones WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    reparaciones_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("SELECT estado, COUNT(*) AS n FROM proyectos WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    proyectos_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("SELECT estado, COUNT(*) AS n FROM equipos WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    equipos_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("SELECT estado, COUNT(*) AS n FROM ciclos_compra WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    ciclos_estado = {r["estado"]: r["n"] for r in cur.fetchall()}
    cur.execute("""
        SELECT COUNT(*) AS n FROM pedidos_compra p JOIN ciclos_compra c ON c.id = p.ciclo_id
        WHERE c.empresa_id = %s AND c.estado = 'abierto'
    """, (empresa_id,))
    pedidos_pendientes = cur.fetchone()["n"]

    cur.execute("""
        SELECT COALESCE(s.nombre, 'Sin sucursal') AS sucursal, COUNT(*) AS n_pedidos,
               COALESCE(SUM(p.cantidad * a.precio_unitario), 0) AS total
        FROM pedidos_compra p
        JOIN ciclos_compra c ON c.id = p.ciclo_id
        LEFT JOIN sucursales_reparacion s ON s.id = p.sucursal_id
        LEFT JOIN articulos_compra a ON a.id = p.articulo_id
        WHERE c.empresa_id = %s
        GROUP BY s.nombre ORDER BY total DESC
    """, (empresa_id,))
    compras_por_sucursal = [{"sucursal": r["sucursal"], "pedidos": r["n_pedidos"], "total": round(r["total"], 2)} for r in cur.fetchall()]
    precio_general_compras = round(sum(s["total"] for s in compras_por_sucursal), 2)

    cur.execute("SELECT estado, COUNT(*) AS n FROM incidencias_rh WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    rh_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.close(); conn.close()

    return {
        "tickets": {
            "por_estado": {e: tickets_estado.get(e, 0) for e in ESTADOS}, "total": sum(tickets_estado.values()),
        },
        "reparaciones": {
            "por_estado": {e: reparaciones_estado.get(e, 0) for e in ESTADOS_REPARACION}, "total": sum(reparaciones_estado.values()),
        },
        "proyectos": {
            "por_estado": {e: proyectos_estado.get(e, 0) for e in ESTADOS_PROYECTO}, "total": sum(proyectos_estado.values()),
        },
        "equipos": {
            "por_estado": {e: equipos_estado.get(e, 0) for e in ESTADOS_EQUIPO}, "total": sum(equipos_estado.values()),
        },
        "compras": {
            "ciclos_por_estado": {e: ciclos_estado.get(e, 0) for e in ESTADOS_CICLO_COMPRA}, "ciclos_total": sum(ciclos_estado.values()),
            "pedidos_pendientes": pedidos_pendientes,
            "por_sucursal": compras_por_sucursal, "precio_general": precio_general_compras,
        },
        "rh": {
            "por_estado": {e: rh_estado.get(e, 0) for e in ESTADOS_INCIDENCIA_RH}, "total": sum(rh_estado.values()),
        },
    }


def detalle_dashboard(empresa_id):
    """Igual que estadisticas_dashboard, pero con los desgloses adicionales que
    necesita el PDF del Dashboard: tickets por departamento/categoría, reparaciones
    por sucursal y por cliente (doctor), equipos por tipo."""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT estado, COUNT(*) AS n FROM tickets WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    tickets_estado = {r["estado"]: r["n"] for r in cur.fetchall()}
    cur.execute("SELECT departamento, COUNT(*) AS n FROM tickets WHERE empresa_id = %s GROUP BY departamento ORDER BY n DESC",
                (empresa_id,))
    tickets_departamento = [(r["departamento"], r["n"]) for r in cur.fetchall()]
    cur.execute("SELECT categoria, COUNT(*) AS n FROM tickets WHERE empresa_id = %s GROUP BY categoria ORDER BY n DESC",
                (empresa_id,))
    tickets_categoria = [(r["categoria"], r["n"]) for r in cur.fetchall()]

    cur.execute("SELECT estado, COUNT(*) AS n FROM reparaciones WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    reparaciones_estado = {r["estado"]: r["n"] for r in cur.fetchall()}
    cur.execute("""
        SELECT COALESCE(s.nombre, 'Sin sucursal') AS sucursal, COUNT(*) AS n
        FROM reparaciones r LEFT JOIN sucursales_reparacion s ON s.id = r.sucursal_id
        WHERE r.empresa_id = %s GROUP BY s.nombre ORDER BY n DESC
    """, (empresa_id,))
    reparaciones_sucursal = [(r["sucursal"], r["n"]) for r in cur.fetchall()]
    cur.execute("""
        SELECT cliente_nombre, COUNT(*) AS n FROM reparaciones
        WHERE empresa_id = %s GROUP BY cliente_nombre ORDER BY n DESC
    """, (empresa_id,))
    reparaciones_cliente = [(r["cliente_nombre"], r["n"]) for r in cur.fetchall()]

    cur.execute("SELECT estado, COUNT(*) AS n FROM proyectos WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    proyectos_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("SELECT estado, COUNT(*) AS n FROM equipos WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    equipos_estado = {r["estado"]: r["n"] for r in cur.fetchall()}
    cur.execute("SELECT tipo, COUNT(*) AS n FROM equipos WHERE empresa_id = %s GROUP BY tipo ORDER BY n DESC", (empresa_id,))
    equipos_tipo = [(r["tipo"], r["n"]) for r in cur.fetchall()]

    cur.execute("SELECT estado, COUNT(*) AS n FROM ciclos_compra WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    ciclos_estado = {r["estado"]: r["n"] for r in cur.fetchall()}
    cur.execute("""
        SELECT COUNT(*) AS n FROM pedidos_compra p JOIN ciclos_compra c ON c.id = p.ciclo_id
        WHERE c.empresa_id = %s
    """, (empresa_id,))
    pedidos_total = cur.fetchone()["n"]

    cur.execute("""
        SELECT COALESCE(s.nombre, 'Sin sucursal') AS sucursal, COUNT(*) AS n_pedidos,
               COALESCE(SUM(p.cantidad * a.precio_unitario), 0) AS total
        FROM pedidos_compra p
        JOIN ciclos_compra c ON c.id = p.ciclo_id
        LEFT JOIN sucursales_reparacion s ON s.id = p.sucursal_id
        LEFT JOIN articulos_compra a ON a.id = p.articulo_id
        WHERE c.empresa_id = %s
        GROUP BY s.nombre ORDER BY total DESC
    """, (empresa_id,))
    compras_por_sucursal = [{"sucursal": r["sucursal"], "pedidos": r["n_pedidos"], "total": round(r["total"], 2)} for r in cur.fetchall()]
    precio_general = round(sum(s["total"] for s in compras_por_sucursal), 2)

    cur.execute("SELECT estado, COUNT(*) AS n FROM incidencias_rh WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    rh_estado = {r["estado"]: r["n"] for r in cur.fetchall()}
    cur.execute("SELECT tipo, COUNT(*) AS n FROM incidencias_rh WHERE empresa_id = %s GROUP BY tipo ORDER BY n DESC", (empresa_id,))
    rh_tipo = [(r["tipo"], r["n"]) for r in cur.fetchall()]
    cur.execute("""
        SELECT u.nombre_completo AS persona, COUNT(*) AS n
        FROM incidencias_rh i JOIN users u ON u.id = i.usuario_id
        WHERE i.empresa_id = %s GROUP BY u.nombre_completo ORDER BY n DESC
    """, (empresa_id,))
    rh_persona = [(r["persona"], r["n"]) for r in cur.fetchall()]

    cur.close(); conn.close()

    return {
        "tickets": {
            "por_estado": {e: tickets_estado.get(e, 0) for e in ESTADOS}, "total": sum(tickets_estado.values()),
            "por_departamento": tickets_departamento, "por_categoria": tickets_categoria,
        },
        "reparaciones": {
            "por_estado": {e: reparaciones_estado.get(e, 0) for e in ESTADOS_REPARACION}, "total": sum(reparaciones_estado.values()),
            "por_sucursal": reparaciones_sucursal, "por_cliente": reparaciones_cliente,
        },
        "proyectos": {
            "por_estado": {e: proyectos_estado.get(e, 0) for e in ESTADOS_PROYECTO}, "total": sum(proyectos_estado.values()),
        },
        "equipos": {
            "por_estado": {e: equipos_estado.get(e, 0) for e in ESTADOS_EQUIPO}, "total": sum(equipos_estado.values()),
            "por_tipo": equipos_tipo,
        },
        "compras": {
            "ciclos_por_estado": {e: ciclos_estado.get(e, 0) for e in ESTADOS_CICLO_COMPRA}, "ciclos_total": sum(ciclos_estado.values()),
            "pedidos_total": pedidos_total,
            "por_sucursal": compras_por_sucursal, "precio_general": precio_general,
        },
        "rh": {
            "por_estado": {e: rh_estado.get(e, 0) for e in ESTADOS_INCIDENCIA_RH}, "total": sum(rh_estado.values()),
            "por_tipo": rh_tipo, "por_persona": rh_persona,
        },
    }


def obtener_notificaciones_usuario(empresa_id, usuario_id, rol):
    """Pendientes que le conviene saber a la persona apenas entra: tickets, tareas
    de proyecto, y ciclos de compra abiertos donde puede pedir. Se calcula al vuelo
    cada vez (no se guarda un historial ni un estado de 'ya lo vi')."""
    conn = get_connection()
    cur = conn.cursor()
    notificaciones = []

    if rol == "tecnico":
        cur.execute(
            "SELECT COUNT(*) AS n FROM tickets WHERE empresa_id = %s AND asignado_a_id = %s AND estado IN ('abierto','en_progreso')",
            (empresa_id, usuario_id),
        )
        n = cur.fetchone()["n"]
        if n > 0:
            notificaciones.append({
                "tipo": "ticket", "modulo": "tickets",
                "texto": f"Tienes {n} ticket(s) asignado(s) sin resolver" if n > 1 else "Tienes 1 ticket asignado sin resolver",
            })
    elif rol == "usuario":
        cur.execute(
            "SELECT COUNT(*) AS n FROM tickets WHERE empresa_id = %s AND solicitante_id = %s AND estado IN ('resuelto')",
            (empresa_id, usuario_id),
        )
        n = cur.fetchone()["n"]
        if n > 0:
            notificaciones.append({
                "tipo": "ticket", "modulo": "tickets",
                "texto": f"Tienes {n} ticket(s) resuelto(s) esperando que confirmes" if n > 1 else "Tienes 1 ticket resuelto esperando que confirmes",
            })

    cur.execute("""
        SELECT COUNT(*) AS n FROM proyecto_tareas t
        JOIN proyectos p ON p.id = t.proyecto_id
        JOIN proyecto_tarea_usuarios tu ON tu.tarea_id = t.id
        WHERE p.empresa_id = %s AND tu.usuario_id = %s AND t.estado != 'completada'
    """, (empresa_id, usuario_id))
    n = cur.fetchone()["n"]
    if n > 0:
        notificaciones.append({
            "tipo": "proyecto", "modulo": "proyectos",
            "texto": f"Tienes {n} tarea(s) de proyecto pendiente(s)" if n > 1 else "Tienes 1 tarea de proyecto pendiente",
        })

    cur.execute(
        "SELECT COUNT(*) AS n FROM ciclos_compra WHERE empresa_id = %s AND estado IN ('pendiente','abierto')",
        (empresa_id,),
    )
    n = cur.fetchone()["n"]
    if n > 0:
        notificaciones.append({
            "tipo": "compras", "modulo": "compras",
            "texto": f"Hay {n} ciclo(s) de compra abierto(s), puedes pedir del catálogo" if n > 1 else "Hay un ciclo de compra abierto, puedes pedir del catálogo",
        })

    if rol == "usuario":
        cur.execute(
            "SELECT COUNT(*) AS n FROM reparaciones WHERE empresa_id = %s AND creado_por_id = %s AND estado = 'listo_entrega'",
            (empresa_id, usuario_id),
        )
        n = cur.fetchone()["n"]
        if n > 0:
            notificaciones.append({
                "tipo": "reparacion", "modulo": "reparaciones",
                "texto": f"Tienes {n} reparación(es) lista(s) para entregar" if n > 1 else "Tienes 1 reparación lista para entregar",
            })

    cur.close(); conn.close()
    return notificaciones



    """Resumen de todos los módulos para el Dashboard general (usuario master / admin)."""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT estado, COUNT(*) AS n FROM tickets WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    tickets_por_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("SELECT estado, COUNT(*) AS n FROM reparaciones WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    reparaciones_por_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("SELECT estado, COUNT(*) AS n FROM proyectos WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    proyectos_por_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("SELECT estado, COUNT(*) AS n FROM equipos WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    equipos_por_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("SELECT estado, COUNT(*) AS n FROM ciclos_compra WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    ciclos_por_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute("""
        SELECT COUNT(*) AS n FROM pedidos_compra p JOIN ciclos_compra c ON c.id = p.ciclo_id
        WHERE c.empresa_id = %s AND c.estado = 'abierto'
    """, (empresa_id,))
    pedidos_pendientes = cur.fetchone()["n"]

    cur.execute("""
        SELECT COALESCE(s.nombre, 'Sin sucursal') AS sucursal, COUNT(*) AS n_pedidos,
               COALESCE(SUM(p.cantidad * a.precio_unitario), 0) AS total
        FROM pedidos_compra p
        JOIN ciclos_compra c ON c.id = p.ciclo_id
        LEFT JOIN sucursales_reparacion s ON s.id = p.sucursal_id
        LEFT JOIN articulos_compra a ON a.id = p.articulo_id
        WHERE c.empresa_id = %s
        GROUP BY s.nombre ORDER BY total DESC
    """, (empresa_id,))
    compras_por_sucursal = [{"sucursal": r["sucursal"], "pedidos": r["n_pedidos"], "total": round(r["total"], 2)} for r in cur.fetchall()]
    precio_general_compras = round(sum(s["total"] for s in compras_por_sucursal), 2)

    cur.execute("SELECT estado, COUNT(*) AS n FROM incidencias_rh WHERE empresa_id = %s GROUP BY estado", (empresa_id,))
    rh_por_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.close(); conn.close()

    return {
        "tickets": {
            "por_estado": {e: tickets_por_estado.get(e, 0) for e in ESTADOS},
            "total": sum(tickets_por_estado.values()),
        },
        "reparaciones": {
            "por_estado": {e: reparaciones_por_estado.get(e, 0) for e in ESTADOS_REPARACION},
            "total": sum(reparaciones_por_estado.values()),
        },
        "proyectos": {
            "por_estado": {e: proyectos_por_estado.get(e, 0) for e in ESTADOS_PROYECTO},
            "total": sum(proyectos_por_estado.values()),
        },
        "equipos": {
            "por_estado": {e: equipos_por_estado.get(e, 0) for e in ESTADOS_EQUIPO},
            "total": sum(equipos_por_estado.values()),
        },
        "compras": {
            "ciclos_por_estado": {e: ciclos_por_estado.get(e, 0) for e in ESTADOS_CICLO_COMPRA},
            "ciclos_total": sum(ciclos_por_estado.values()),
            "pedidos_pendientes": pedidos_pendientes,
            "por_sucursal": compras_por_sucursal, "precio_general": precio_general_compras,
        },
        "rh": {
            "por_estado": {e: rh_por_estado.get(e, 0) for e in ESTADOS_INCIDENCIA_RH},
            "total": sum(rh_por_estado.values()),
        },
    }


def obtener_notificaciones(empresa_id, usuario_id, rol, acceso_compras=True, acceso_rh=True, acceso_reparaciones=True, acceso_equipos=True):
    """Resumen EN VIVO de pendientes que le tocan a esta persona — no es un historial
    de eventos, así que no necesita marcarse como 'leído': en cuanto atienden el
    pendiente (cierran el ticket, firman el proyecto, etc.) deja de aparecer solo.
    Cada notificación es de UN elemento puntual (no un conteo agrupado), con su id,
    para que al hacer clic se pueda ir directo a ese elemento exacto."""
    conn = get_connection()
    cur = conn.cursor()
    notificaciones = []

    if rol == "tecnico":
        cur.execute(
            "SELECT id, folio, descripcion FROM tickets WHERE empresa_id = %s AND asignado_a_id = %s AND estado IN ('abierto','en_progreso') ORDER BY creado_en DESC LIMIT 20",
            (empresa_id, usuario_id),
        )
        for t in cur.fetchall():
            notificaciones.append({"tipo": "ticket", "icono": "🎫", "modulo": "tickets", "id": t["id"],
                                    "texto": f"Ticket {t['folio']} asignado a ti — {t['descripcion'][:60]}"})

    if rol == "usuario":
        cur.execute(
            "SELECT id, folio, descripcion FROM tickets WHERE empresa_id = %s AND solicitante_id = %s AND estado = 'resuelto' ORDER BY creado_en DESC LIMIT 20",
            (empresa_id, usuario_id),
        )
        for t in cur.fetchall():
            notificaciones.append({"tipo": "ticket", "icono": "🎫", "modulo": "tickets", "id": t["id"],
                                    "texto": f"Ticket {t['folio']} resuelto — revísalo: {t['descripcion'][:50]}"})

        cur.execute(
            "SELECT id, folio FROM reparaciones WHERE empresa_id = %s AND creado_por_id = %s AND estado = 'listo_entrega' ORDER BY creado_en DESC LIMIT 20",
            (empresa_id, usuario_id),
        )
        for r in cur.fetchall():
            notificaciones.append({"tipo": "reparacion", "icono": "🔧", "modulo": "reparaciones", "id": r["id"],
                                    "texto": f"Reparación {r['folio']} lista para entregar"})

    if rol in ("admin", "tecnico", "usuario"):
        cur.execute("""
            SELECT DISTINCT p.id, p.nombre
            FROM proyectos p
            JOIN proyecto_participantes_usuarios pu ON pu.proyecto_id = p.id
            LEFT JOIN proyecto_firmas pf ON pf.proyecto_id = p.id AND pf.usuario_id = %s
            WHERE p.empresa_id = %s AND pu.usuario_id = %s AND pf.estado IS NULL AND p.fecha_inicio IS NULL
            LIMIT 20
        """, (usuario_id, empresa_id, usuario_id))
        for p in cur.fetchall():
            notificaciones.append({"tipo": "proyecto", "icono": "📋", "modulo": "proyectos", "id": p["id"],
                                    "texto": f"Proyecto \"{p['nombre']}\" esperando tu firma de compromiso"})

    if acceso_equipos:
        cur.execute(
            "SELECT id, nombre FROM equipos WHERE empresa_id = %s AND usuario_id = %s AND firma_responsiva_base64 IS NULL AND estado != 'baja'",
            (empresa_id, usuario_id),
        )
        for e in cur.fetchall():
            notificaciones.append({"tipo": "equipo", "icono": "💻", "modulo": "equipos", "id": e["id"],
                                    "texto": f"Firma tu carta responsiva del equipo \"{e['nombre']}\""})

    if rol in ("admin", "tecnico", "usuario") and acceso_compras:
        cur.execute(
            "SELECT id, nombre FROM ciclos_compra WHERE empresa_id = %s AND estado IN ('pendiente','abierto') ORDER BY fecha_programada DESC LIMIT 20",
            (empresa_id,),
        )
        for c in cur.fetchall():
            notificaciones.append({"tipo": "compras", "icono": "🛒", "modulo": "compras", "id": c["id"],
                                    "texto": f"Ciclo de compra abierto: \"{c['nombre']}\" — puedes hacer tu pedido"})

    if rol == "admin" and acceso_rh:
        cur.execute(
            "SELECT id, usuario_id FROM incidencias_rh WHERE empresa_id = %s AND estado = 'pendiente' ORDER BY creado_en DESC LIMIT 20",
            (empresa_id,),
        )
        for i in cur.fetchall():
            notificaciones.append({"tipo": "rh", "icono": "🩺", "modulo": "rh", "id": i["id"],
                                    "texto": "Incidencia de RH pendiente de aprobar"})

    if rol == "almacen" or acceso_reparaciones:
        if rol == "almacen":
            cur.execute(
                "SELECT id, folio FROM reparaciones WHERE empresa_id = %s AND estado = 'en_traslado' AND sucursal_id = %s ORDER BY creado_en DESC LIMIT 20",
                (empresa_id, obtener_sucursal_id_usuario(usuario_id)),
            )
            for r in cur.fetchall():
                notificaciones.append({"tipo": "reparacion", "icono": "🔧", "modulo": "reparaciones", "id": r["id"],
                                        "texto": f"Reparación {r['folio']} en camino a tu sucursal"})

    if rol == "encargado_sucursal":
        mi_sucursal_id = obtener_sucursal_id_usuario(usuario_id)
        if mi_sucursal_id:
            cur.execute("""
                SELECT m.id, m.horas, u.nombre_completo AS usuario_nombre
                FROM horas_rh_movimientos m JOIN users u ON u.id = m.usuario_id
                WHERE m.empresa_id = %s AND m.estado = 'pendiente' AND m.tipo = 'pago' AND u.sucursal_id = %s
                ORDER BY m.creado_en ASC LIMIT 20
            """, (empresa_id, mi_sucursal_id))
            for h in cur.fetchall():
                notificaciones.append({"tipo": "horas", "icono": "🕒", "modulo": "rh", "id": h["id"],
                                        "texto": f"{h['usuario_nombre']} registró {h['horas']} hrs pagadas — falta tu autorización"})

    cur.execute("""
        SELECT id, horas FROM incidencias_rh
        WHERE empresa_id = %s AND usuario_id = %s AND tipo = 'dia_libre_sin_goce'
              AND motivo LIKE 'Generado automáticamente%%' AND estado = 'propuesta_empleado'
        ORDER BY creado_en DESC LIMIT 20
    """, (empresa_id, usuario_id))
    for c in cur.fetchall():
        notificaciones.append({"tipo": "rh", "icono": "⚠️", "modulo": "rh", "id": c["id"],
                                "texto": f"Ya acumulaste 8 horas a deber — responde si aceptas que se conviertan en un día sin goce de sueldo"})

    cur.close(); conn.close()
    return notificaciones


def estadisticas(empresa_id, asignado_a_id=None, categoria=None):
    conn = get_connection()
    cur = conn.cursor()
    filtro_extra = ""
    params_extra = []
    if asignado_a_id:
        filtro_extra += " AND asignado_a_id = %s"; params_extra.append(asignado_a_id)
    if categoria:
        filtro_extra += " AND categoria = %s"; params_extra.append(categoria)

    cur.execute(f"SELECT estado, COUNT(*) AS n FROM tickets WHERE empresa_id = %s{filtro_extra} GROUP BY estado",
                [empresa_id] + params_extra)
    por_estado = {r["estado"]: r["n"] for r in cur.fetchall()}

    cur.execute(
        f"SELECT COUNT(*) AS n FROM tickets WHERE empresa_id = %s AND prioridad = 'urgente' AND estado NOT IN ('resuelto','cerrado'){filtro_extra}",
        [empresa_id] + params_extra,
    )
    urgentes_abiertos = cur.fetchone()["n"]

    cur.execute(
        f"SELECT creado_en, resuelto_en FROM tickets WHERE empresa_id = %s AND resuelto_en IS NOT NULL{filtro_extra}",
        [empresa_id] + params_extra,
    )
    tiempos = cur.fetchall()
    cur.close(); conn.close()

    horas = []
    for t in tiempos:
        creado = datetime.fromisoformat(t["creado_en"])
        resuelto = datetime.fromisoformat(t["resuelto_en"])
        horas.append((resuelto - creado).total_seconds() / 3600)
    promedio_horas = round(sum(horas) / len(horas), 1) if horas else 0

    return {
        "por_estado": {e: por_estado.get(e, 0) for e in ESTADOS},
        "urgentes_abiertos": urgentes_abiertos,
        "tiempo_promedio_resolucion_horas": promedio_horas,
        "total": sum(por_estado.values()),
    }


# ---- Equipos (inventario de cómputo/impresoras) ----

def listar_equipos(empresa_id, tipo=None, estado=None):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT e.*, s.nombre AS sucursal_nombre, u.nombre_completo AS usuario_nombre
        FROM equipos e
        LEFT JOIN sucursales_reparacion s ON s.id = e.sucursal_id
        LEFT JOIN users u ON u.id = e.usuario_id
        WHERE e.empresa_id = %s
    """
    params = [empresa_id]
    if tipo:
        query += " AND e.tipo = %s"; params.append(tipo)
    if estado:
        query += " AND e.estado = %s"; params.append(estado)
    else:
        query += " AND e.estado != 'baja'"
    query += " ORDER BY e.nombre"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_equipo(empresa_id, equipo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT e.*, s.nombre AS sucursal_nombre, u.nombre_completo AS usuario_nombre
        FROM equipos e
        LEFT JOIN sucursales_reparacion s ON s.id = e.sucursal_id
        LEFT JOIN users u ON u.id = e.usuario_id
        WHERE e.id = %s AND e.empresa_id = %s
    """, (equipo_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def crear_equipo(empresa_id, tipo, nombre, marca=None, modelo=None, numero_serie=None,
                  departamento=None, responsable=None, fecha_adquisicion=None, notas=None, sucursal_id=None,
                  usuario_id=None, usuario_microsip=None, password_microsip=None, accesorios=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO equipos
           (empresa_id, tipo, nombre, marca, modelo, numero_serie, departamento, responsable,
            estado, fecha_adquisicion, notas, sucursal_id, usuario_id, usuario_microsip, password_microsip,
            accesorios, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'activo', %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, tipo, nombre, marca, modelo, numero_serie, departamento, responsable,
         fecha_adquisicion, notas, sucursal_id, usuario_id, usuario_microsip, password_microsip,
         psycopg2.extras.Json(accesorios) if accesorios else None, now, now),
    )
    equipo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return obtener_equipo(empresa_id, equipo_id)


def actualizar_equipo(empresa_id, equipo_id, **campos_nuevos):
    conn = get_connection()
    cur = conn.cursor()
    permitidos = ["tipo", "nombre", "marca", "modelo", "numero_serie", "departamento",
                  "responsable", "estado", "fecha_adquisicion", "notas", "sucursal_id",
                  "usuario_id", "usuario_microsip", "password_microsip", "accesorios"]
    if "accesorios" in campos_nuevos and campos_nuevos["accesorios"] is not None:
        campos_nuevos = dict(campos_nuevos, accesorios=psycopg2.extras.Json(campos_nuevos["accesorios"]))
    campos, valores = [], []
    if "usuario_id" in campos_nuevos and campos_nuevos["usuario_id"] is not None:
        # Si se reasigna a otra persona, la firma de responsiva anterior ya no
        # aplica — que la vuelva a firmar quien lo tenga ahora.
        actual = obtener_equipo(empresa_id, equipo_id)
        if actual and actual.get("usuario_id") != campos_nuevos["usuario_id"]:
            campos.append("firma_responsiva_base64 = NULL"); campos.append("firma_responsiva_en = NULL")
    for k in permitidos:
        if k in campos_nuevos and campos_nuevos[k] is not None:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        campos.append("actualizado_en = %s"); valores.append(ahora().isoformat(timespec="seconds"))
        valores += [equipo_id, empresa_id]
        cur.execute(f"UPDATE equipos SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()
    return obtener_equipo(empresa_id, equipo_id)


def firmar_responsiva_equipo(empresa_id, equipo_id, firma_base64):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "UPDATE equipos SET firma_responsiva_base64 = %s, firma_responsiva_en = %s WHERE id = %s AND empresa_id = %s",
        (firma_base64, now, equipo_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()
    return obtener_equipo(empresa_id, equipo_id)


def listar_equipos_pendientes_firma(empresa_id, usuario_id):
    """Equipos asignados a esta persona que todavía no tienen su firma de
    responsiva — para el apartado de 'Mis tareas'."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT id, nombre, tipo, marca, modelo FROM equipos
           WHERE empresa_id = %s AND usuario_id = %s AND firma_responsiva_base64 IS NULL AND estado != 'baja'""",
        (empresa_id, usuario_id),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def listar_proyectos_pendientes_firma_usuario(empresa_id, usuario_id):
    """Proyectos donde esta persona es participante y todavía no firmó su
    compromiso (ni tampoco marcó que no está conforme) — para 'Mis tareas'."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT DISTINCT p.id, p.nombre
        FROM proyectos p
        JOIN proyecto_participantes_usuarios pu ON pu.proyecto_id = p.id
        LEFT JOIN proyecto_firmas pf ON pf.proyecto_id = p.id AND pf.usuario_id = %s
        WHERE p.empresa_id = %s AND pu.usuario_id = %s AND pf.estado IS NULL AND p.fecha_inicio IS NULL
              AND COALESCE(p.tipo, 'proyecto') <> 'sgc'
    """, (usuario_id, empresa_id, usuario_id))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def listar_tareas_proyecto_usuario(empresa_id, usuario_id):
    """Tareas de proyecto asignadas a esta persona que todavía no ha
    terminado — para 'Mis tareas'."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT t.id, t.descripcion, t.estado, t.fecha_limite, t.hora_limite, t.proyecto_id, p.nombre AS proyecto_nombre,
               t.terminada_reportada_en, t.terminada_nota, t.completada_en, p.creado_por_id
        FROM proyecto_tareas t
        JOIN proyectos p ON p.id = t.proyecto_id
        JOIN proyecto_tarea_usuarios tu ON tu.tarea_id = t.id
        WHERE p.empresa_id = %s AND tu.usuario_id = %s AND t.estado != 'completada'
        ORDER BY t.fecha_limite IS NULL, t.fecha_limite ASC
    """, (empresa_id, usuario_id))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    calcular_avance_tareas(rows)  # deja "semaforo" en cada una
    return rows


def dar_de_baja_equipo(empresa_id, equipo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE equipos SET estado = 'baja', actualizado_en = %s WHERE id = %s AND empresa_id = %s",
                (ahora().isoformat(timespec="seconds"), equipo_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Mantenimientos programados ----

def _siguiente_fecha(fecha_str, frecuencia):
    fecha = datetime.fromisoformat(fecha_str)
    meses_por_frecuencia = {"mensual": 1, "trimestral": 3, "semestral": 6, "anual": 12}
    meses = meses_por_frecuencia.get(frecuencia)
    if not meses:
        return None
    mes_total = fecha.month - 1 + meses
    anio = fecha.year + mes_total // 12
    mes = mes_total % 12 + 1
    dia = min(fecha.day, 28)  # evita errores con meses cortos (simple y suficiente aquí)
    return fecha.replace(year=anio, month=mes, day=dia).isoformat()


def listar_mantenimientos(empresa_id, estado=None, equipo_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT m.*, e.nombre AS equipo_nombre, e.tipo AS equipo_tipo, e.departamento AS equipo_departamento,
               t.folio AS ticket_folio, t.estado AS ticket_estado,
               u.nombre_completo AS tecnico_nombre
        FROM mantenimientos m
        JOIN equipos e ON e.id = m.equipo_id
        LEFT JOIN tickets t ON t.id = m.ticket_id
        LEFT JOIN users u ON u.id = m.tecnico_asignado_id
        WHERE m.empresa_id = %s
    """
    params = [empresa_id]
    if estado:
        query += " AND m.estado = %s"; params.append(estado)
    if equipo_id:
        query += " AND m.equipo_id = %s"; params.append(equipo_id)
    query += " ORDER BY m.fecha_programada ASC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()

    hoy = ahora().date().isoformat()
    for r in rows:
        if r["estado"] == "pendiente" and r["fecha_programada"][:10] < hoy:
            r["estado"] = "vencido"
    return rows


_NOMBRES_TIPO_MANT = {"preventivo": "Preventivo", "correctivo": "Correctivo"}


def crear_mantenimiento(empresa_id, equipo_id, tipo, descripcion, fecha_programada, frecuencia="unica",
                         notas=None, tecnico_asignado_id=None, creado_por_id=None):
    equipo = obtener_equipo(empresa_id, equipo_id)
    if not equipo:
        return None

    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")

    ticket_id = None
    if creado_por_id:
        ticket = crear_ticket(
            empresa_id,
            departamento=equipo.get("departamento") or "Sistemas",
            descripcion=f"Mantenimiento {_NOMBRES_TIPO_MANT.get(tipo, tipo)} programado — Equipo: {equipo['nombre']}. {descripcion}",
            categoria="hardware",
            prioridad="media",
            usuario_id=creado_por_id,
        )
        ticket_id = ticket["id"]
        if tecnico_asignado_id:
            actualizar_ticket(ticket_id, asignado_a_id=tecnico_asignado_id)

    cur.execute(
        """INSERT INTO mantenimientos
           (empresa_id, equipo_id, tipo, descripcion, fecha_programada, frecuencia, estado, notas, creado_en,
            ticket_id, tecnico_asignado_id, creado_por_id)
           VALUES (%s, %s, %s, %s, %s, %s, 'pendiente', %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, equipo_id, tipo, descripcion, fecha_programada, frecuencia, notas, now,
         ticket_id, tecnico_asignado_id, creado_por_id),
    )
    mant_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return mant_id


def marcar_mantenimiento_realizado(empresa_id, mantenimiento_id, realizado_por, notas=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM mantenimientos WHERE id = %s AND empresa_id = %s", (mantenimiento_id, empresa_id))
    mant = cur.fetchone()
    if not mant:
        cur.close(); conn.close()
        return None
    mant = dict(mant)
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "UPDATE mantenimientos SET estado = 'realizado', realizado_en = %s, realizado_por = %s, notas = %s WHERE id = %s",
        (now, realizado_por, notas or mant.get("notas"), mantenimiento_id),
    )
    conn.commit()
    cur.close(); conn.close()

    # Si el mantenimiento tiene un ticket vinculado, se marca como resuelto también
    if mant.get("ticket_id"):
        actualizar_ticket(mant["ticket_id"], estado="resuelto")

    # Si es recurrente, se programa solo el siguiente (con su propio ticket y el mismo técnico)
    siguiente_id = None
    siguiente_fecha = _siguiente_fecha(mant["fecha_programada"], mant["frecuencia"])
    if siguiente_fecha:
        siguiente_id = crear_mantenimiento(
            empresa_id, mant["equipo_id"], mant["tipo"], mant["descripcion"], siguiente_fecha, mant["frecuencia"],
            tecnico_asignado_id=mant.get("tecnico_asignado_id"),
            creado_por_id=mant.get("creado_por_id"),
        )

    return {"realizado_id": mantenimiento_id, "siguiente_id": siguiente_id}


def reprogramar_mantenimiento(empresa_id, mantenimiento_id, fecha_programada=None, descripcion=None, frecuencia=None):
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if fecha_programada:
        campos.append("fecha_programada = %s"); valores.append(fecha_programada)
    if descripcion:
        campos.append("descripcion = %s"); valores.append(descripcion)
    if frecuencia:
        campos.append("frecuencia = %s"); valores.append(frecuencia)
    if campos:
        valores += [mantenimiento_id, empresa_id]
        cur.execute(f"UPDATE mantenimientos SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def eliminar_mantenimiento(empresa_id, mantenimiento_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM mantenimientos WHERE id = %s AND empresa_id = %s", (mantenimiento_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Respaldo y clonación de empresas (superadmin) ----

def exportar_empresa(empresa_id):
    """Exporta todos los datos de una empresa como respaldo descargable.
    No incluye password_hash de los usuarios por seguridad (este archivo
    es solo para respaldo/consulta, no para restaurar logins)."""
    empresa = obtener_empresa(empresa_id)
    if not empresa:
        return None

    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT id, username, nombre_completo, rol, telefono_whatsapp, activo, creado_en FROM users WHERE empresa_id = %s", (empresa_id,))
    usuarios = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT nombre, activo FROM departamentos WHERE empresa_id = %s", (empresa_id,))
    departamentos = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT nombre, activo FROM categorias WHERE empresa_id = %s", (empresa_id,))
    categorias = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT * FROM equipos WHERE empresa_id = %s", (empresa_id,))
    equipos = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT * FROM mantenimientos WHERE empresa_id = %s", (empresa_id,))
    mantenimientos = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT * FROM tickets WHERE empresa_id = %s", (empresa_id,))
    tickets = [dict(r) for r in cur.fetchall()]

    ticket_ids = [t["id"] for t in tickets]
    comentarios = []
    if ticket_ids:
        marcador = ",".join(["%s"] * len(ticket_ids))
        cur.execute(f"SELECT * FROM comentarios WHERE ticket_id IN ({marcador})", ticket_ids)
        comentarios = [dict(r) for r in cur.fetchall()]

    cur.close(); conn.close()

    return {
        "empresa": empresa,
        "usuarios": usuarios,
        "departamentos": departamentos,
        "categorias": categorias,
        "equipos": equipos,
        "mantenimientos": mantenimientos,
        "tickets": tickets,
        "comentarios": comentarios,
        "exportado_en": ahora().isoformat(timespec="seconds"),
    }


def _username_disponible(cur, username):
    cur.execute("SELECT id FROM users WHERE username = %s", (username,))
    return cur.fetchone() is None


def eliminar_empresa_completa(empresa_id):
    """Borra una empresa y TODOS sus datos, sin dejar nada huérfano —
    tickets, reparaciones, entregas, equipos, proyectos, compras, RH,
    sucursales, vehículos, términos personalizados y usuarios. No se
    puede deshacer. Las tablas 'hijas' (comentarios de ticket, checklist
    de entrega, items de costo de reparación, evidencias, historial,
    mantenimientos, etc.) ya tienen ON DELETE CASCADE en su llave foránea,
    así que se van solas al borrar la tabla 'padre' correspondiente."""
    conn = get_connection()
    cur = conn.cursor()
    try:
        # Tablas de dominio, en cualquier orden entre ellas — ninguna
        # depende de otra (solo dependen de empresas y de users, y a
        # users lo dejamos hasta el final).
        for tabla in [
            "tickets", "equipos", "proyectos", "articulos_compra", "ciclos_compra",
            "reparaciones", "entregas", "incidencias_rh", "horas_rh_movimientos",
            "cursos_rh", "sucursales_reparacion", "vehiculos_entrega",
            "terminos_personalizados", "departamentos", "categorias",
        ]:
            cur.execute(f"DELETE FROM {tabla} WHERE empresa_id = %s", (empresa_id,))
        # Los usuarios al final — muchas de las tablas de arriba los
        # referenciaban (creado_por_id, tecnico_id, etc.) y ya se fueron.
        cur.execute("DELETE FROM users WHERE empresa_id = %s", (empresa_id,))
        # La empresa misma, al final de todo.
        cur.execute("DELETE FROM empresas WHERE id = %s", (empresa_id,))
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise Exception(f"No se pudo borrar la empresa por completo: {e}") from e
    finally:
        cur.close(); conn.close()


def clonar_empresa(origen_empresa_id, nombre_nueva_empresa, sufijo_usuarios):
    """Copia una empresa completa (usuarios, departamentos, categorías,
    equipos, mantenimientos, tickets y comentarios) hacia una empresa nueva.
    Los usuarios se copian con el mismo password (mismo hash) pero un
    username distinto, ya que el username es único en todo el sistema.
    """
    origen = obtener_empresa(origen_empresa_id)
    if not origen:
        return None

    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")

    # 1. Nueva empresa (copia también el logo)
    cur.execute(
        "INSERT INTO empresas (nombre, logo_base64, creado_en) VALUES (%s, %s, %s) RETURNING id",
        (nombre_nueva_empresa, origen.get("logo_base64"), now),
    )
    nueva_empresa_id = cur.fetchone()["id"]
    conn.commit()

    # 2. Usuarios (mismo hash de contraseña, username con sufijo para no chocar)
    cur.execute("SELECT * FROM users WHERE empresa_id = %s", (origen_empresa_id,))
    usuarios_origen = [dict(r) for r in cur.fetchall()]
    mapa_usuarios = {}
    usuarios_nuevos = []
    for u in usuarios_origen:
        nuevo_username = f"{u['username']}_{sufijo_usuarios}"
        intento = 1
        base = nuevo_username
        while not _username_disponible(cur, nuevo_username):
            intento += 1
            nuevo_username = f"{base}{intento}"
        cur.execute(
            """INSERT INTO users (empresa_id, username, password_hash, nombre_completo, rol, telefono_whatsapp, activo, creado_en)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (nueva_empresa_id, nuevo_username, u["password_hash"], u["nombre_completo"], u["rol"],
             u["telefono_whatsapp"], u["activo"], now),
        )
        mapa_usuarios[u["id"]] = cur.fetchone()["id"]
        usuarios_nuevos.append({"original": u["username"], "nuevo": nuevo_username})
    conn.commit()

    # 3. Departamentos y categorías
    cur.execute("SELECT nombre, activo FROM departamentos WHERE empresa_id = %s", (origen_empresa_id,))
    for d in cur.fetchall():
        cur.execute("INSERT INTO departamentos (empresa_id, nombre, activo) VALUES (%s, %s, %s)",
                     (nueva_empresa_id, d["nombre"], d["activo"]))
    cur.execute("SELECT nombre, activo FROM categorias WHERE empresa_id = %s", (origen_empresa_id,))
    for c in cur.fetchall():
        cur.execute("INSERT INTO categorias (empresa_id, nombre, activo) VALUES (%s, %s, %s)",
                     (nueva_empresa_id, c["nombre"], c["activo"]))
    conn.commit()

    # 4. Equipos
    cur.execute("SELECT * FROM equipos WHERE empresa_id = %s", (origen_empresa_id,))
    equipos_origen = [dict(r) for r in cur.fetchall()]
    mapa_equipos = {}
    for e in equipos_origen:
        cur.execute(
            """INSERT INTO equipos (empresa_id, tipo, nombre, marca, modelo, numero_serie, departamento,
                                     responsable, estado, fecha_adquisicion, notas, creado_en, actualizado_en)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (nueva_empresa_id, e["tipo"], e["nombre"], e["marca"], e["modelo"], e["numero_serie"], e["departamento"],
             e["responsable"], e["estado"], e["fecha_adquisicion"], e["notas"], e["creado_en"], e["actualizado_en"]),
        )
        mapa_equipos[e["id"]] = cur.fetchone()["id"]
    conn.commit()

    # 5. Tickets (con folios repetidos, es válido: UNIQUE es por empresa)
    cur.execute("SELECT * FROM tickets WHERE empresa_id = %s", (origen_empresa_id,))
    tickets_origen = [dict(r) for r in cur.fetchall()]
    mapa_tickets = {}
    for t in tickets_origen:
        nuevo_solicitante = mapa_usuarios.get(t["solicitante_id"])
        nuevo_asignado = mapa_usuarios.get(t["asignado_a_id"]) if t["asignado_a_id"] else None
        cur.execute(
            """INSERT INTO tickets (empresa_id, folio, departamento, descripcion, categoria, prioridad, estado,
                                     solicitante_id, asignado_a_id, creado_en, actualizado_en, resuelto_en,
                                     firma, firmado_por, firmado_en)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (nueva_empresa_id, t["folio"], t["departamento"], t["descripcion"], t["categoria"], t["prioridad"],
             t["estado"], nuevo_solicitante, nuevo_asignado, t["creado_en"], t["actualizado_en"], t["resuelto_en"],
             t["firma"], t["firmado_por"], t["firmado_en"]),
        )
        mapa_tickets[t["id"]] = cur.fetchone()["id"]
    conn.commit()

    # 6. Comentarios (de todos los tickets copiados)
    if tickets_origen:
        ids_origen = [t["id"] for t in tickets_origen]
        marcador = ",".join(["%s"] * len(ids_origen))
        cur.execute(f"SELECT * FROM comentarios WHERE ticket_id IN ({marcador})", ids_origen)
        for c in cur.fetchall():
            c = dict(c)
            nuevo_ticket_id = mapa_tickets.get(c["ticket_id"])
            nuevo_autor_id = mapa_usuarios.get(c["autor_id"])
            if nuevo_ticket_id and nuevo_autor_id:
                cur.execute(
                    """INSERT INTO comentarios (ticket_id, autor_id, texto, creado_en, archivo_base64, archivo_nombre, archivo_tipo)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (nuevo_ticket_id, nuevo_autor_id, c["texto"], c["creado_en"],
                     c.get("archivo_base64"), c.get("archivo_nombre"), c.get("archivo_tipo")),
                )
        conn.commit()

    # 7. Mantenimientos (mapeando equipo, ticket vinculado, técnico y creador)
    cur.execute("SELECT * FROM mantenimientos WHERE empresa_id = %s", (origen_empresa_id,))
    for m in cur.fetchall():
        m = dict(m)
        nuevo_equipo_id = mapa_equipos.get(m["equipo_id"])
        if not nuevo_equipo_id:
            continue
        nuevo_ticket_id = mapa_tickets.get(m["ticket_id"]) if m.get("ticket_id") else None
        nuevo_tecnico_id = mapa_usuarios.get(m["tecnico_asignado_id"]) if m.get("tecnico_asignado_id") else None
        nuevo_creador_id = mapa_usuarios.get(m["creado_por_id"]) if m.get("creado_por_id") else None
        cur.execute(
            """INSERT INTO mantenimientos (empresa_id, equipo_id, tipo, descripcion, fecha_programada, frecuencia,
                                            estado, realizado_en, realizado_por, notas, creado_en,
                                            ticket_id, tecnico_asignado_id, creado_por_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (nueva_empresa_id, nuevo_equipo_id, m["tipo"], m["descripcion"], m["fecha_programada"], m["frecuencia"],
             m["estado"], m["realizado_en"], m["realizado_por"], m["notas"], m["creado_en"],
             nuevo_ticket_id, nuevo_tecnico_id, nuevo_creador_id),
        )
    conn.commit()

    cur.close(); conn.close()
    return {
        "empresa_id": nueva_empresa_id,
        "usuarios_copiados": len(mapa_usuarios),
        "tickets_copiados": len(mapa_tickets),
        "equipos_copiados": len(mapa_equipos),
        "usuarios_nuevos": usuarios_nuevos,
    }


# ---- Proyectos ----

def _proyecto_query_base():
    return """
        SELECT p.*, c.nombre_completo AS creado_por_nombre
        FROM proyectos p
        JOIN users c ON c.id = p.creado_por_id
    """


def _fecha_corta(v):
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def calcular_avance_tareas(tareas, hoy=None):
    """Barra de avance del proyecto: % = completadas / total, y el color
    según los tiempos de entrega:
      rojo     hay tareas vencidas sin terminar
      amarillo alguna vence en 2 días o menos, o se completó tarde
      verde    todo en tiempo
      gris     todavía no hay tareas
    A cada tarea le deja "semaforo": completada | tarde | vencida | por_vencer | en_tiempo | sin_fecha."""
    hoy = hoy or ahora().date()
    total = len(tareas)
    completadas = vencidas = por_vencer = tarde = por_revisar = 0
    for t in tareas:
        limite = _fecha_corta(t.get("fecha_limite"))
        if t.get("estado") == "completada":
            completadas += 1
            hecho = _fecha_corta(t.get("completada_en"))
            if limite and hecho and hecho > limite:
                tarde += 1
                t["semaforo"] = "tarde"
            else:
                t["semaforo"] = "completada"
            continue
        if t.get("terminada_reportada_en"):
            por_revisar += 1
        if not limite:
            t["semaforo"] = "sin_fecha"
        elif limite < hoy:
            vencidas += 1
            t["semaforo"] = "vencida"
            t["dias_vencida"] = (hoy - limite).days
        elif (limite - hoy).days <= 2:
            por_vencer += 1
            t["semaforo"] = "por_vencer"
        else:
            t["semaforo"] = "en_tiempo"
    if not total:
        color, texto = "gris", "Sin tareas todavía"
    elif vencidas:
        color, texto = "rojo", f"{vencidas} tarea(s) vencida(s)"
    elif por_vencer or tarde:
        partes = []
        if por_vencer:
            partes.append(f"{por_vencer} por vencer")
        if tarde:
            partes.append(f"{tarde} entregada(s) tarde")
        color, texto = "amarillo", ", ".join(partes)
    else:
        color, texto = "verde", "Todo en tiempo" if completadas < total else "Terminado en tiempo"
    return {"total": total, "completadas": completadas, "porcentaje": round(completadas * 100 / total) if total else 0,
            "vencidas": vencidas, "por_vencer": por_vencer, "tarde": tarde, "por_revisar": por_revisar,
            "color": color, "texto": texto}


def _enriquecer_proyecto(cur, proyecto):
    """Agrega participantes (personas y departamentos), su estado de firma, y calcula el tiempo transcurrido."""
    cur.execute("""
        SELECT u.id, u.nombre_completo,
               COALESCE(pf.estado, 'pendiente') AS firma_estado,
               pf.motivo_no_conforme, pf.actualizado_en AS firma_actualizado_en,
               pf.firmado_nombre, pf.firmado_presencial_por, pp.nombre_completo AS firmado_presencial_por_nombre
        FROM proyecto_participantes_usuarios pu
        JOIN users u ON u.id = pu.usuario_id
        LEFT JOIN proyecto_firmas pf ON pf.proyecto_id = pu.proyecto_id AND pf.usuario_id = pu.usuario_id
        LEFT JOIN users pp ON pp.id = pf.firmado_presencial_por
        WHERE pu.proyecto_id = %s ORDER BY u.nombre_completo
    """, (proyecto["id"],))
    proyecto["participantes_usuarios"] = [dict(r) for r in cur.fetchall()]
    proyecto["todos_resolvieron_firma"] = all(
        p["firma_estado"] != "pendiente" for p in proyecto["participantes_usuarios"]
    )

    cur.execute("""
        SELECT departamento FROM proyecto_participantes_departamentos
        WHERE proyecto_id = %s ORDER BY departamento
    """, (proyecto["id"],))
    proyecto["participantes_departamentos"] = [r["departamento"] for r in cur.fetchall()]

    cur.execute("""
        SELECT t.*
        FROM proyecto_tareas t
        WHERE t.proyecto_id = %s ORDER BY t.creado_en ASC
    """, (proyecto["id"],))
    tareas = [dict(r) for r in cur.fetchall()]
    if tareas:
        cur.execute("""
            SELECT tu.tarea_id, u.id, u.nombre_completo
            FROM proyecto_tarea_usuarios tu JOIN users u ON u.id = tu.usuario_id
            WHERE tu.tarea_id IN %s ORDER BY u.nombre_completo
        """, (tuple(t["id"] for t in tareas),))
        asignados_por_tarea = {}
        for fila in cur.fetchall():
            asignados_por_tarea.setdefault(fila["tarea_id"], []).append(
                {"id": fila["id"], "nombre_completo": fila["nombre_completo"]}
            )
        for t in tareas:
            t["usuarios"] = asignados_por_tarea.get(t["id"], [])
            # Se conserva "usuario_nombre" (el primer asignado) por si algo viejo del
            # frontend todavía lo usa — pero lo normal ya es leer la lista "usuarios".
            t["usuario_nombre"] = t["usuarios"][0]["nombre_completo"] if t["usuarios"] else None
    proyecto["tareas"] = tareas
    proyecto["avance"] = calcular_avance_tareas(tareas)

    if proyecto.get("fecha_inicio"):
        inicio = datetime.fromisoformat(proyecto["fecha_inicio"])
        fin = datetime.fromisoformat(proyecto["fecha_completado"]) if proyecto.get("fecha_completado") else ahora()
        proyecto["dias_transcurridos"] = round((fin - inicio).total_seconds() / 86400, 1)
    else:
        proyecto["dias_transcurridos"] = None

    return proyecto


def obtener_o_crear_token_calendario(usuario_id):
    """Cada persona tiene un enlace de calendario propio y secreto — se genera
    la primera vez que lo pide, y de ahí siempre es el mismo (para que no se
    le rompa la suscripción ya hecha en su celular)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT calendario_token FROM users WHERE id = %s", (usuario_id,))
    row = cur.fetchone()
    if row and row["calendario_token"]:
        cur.close(); conn.close()
        return row["calendario_token"]
    token = secrets.token_urlsafe(24)
    cur.execute("UPDATE users SET calendario_token = %s WHERE id = %s", (token, usuario_id))
    conn.commit()
    cur.close(); conn.close()
    return token


def regenerar_token_calendario(usuario_id):
    """Por si alguien quiere invalidar el enlace viejo (ej. lo compartió sin querer)."""
    token = secrets.token_urlsafe(24)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET calendario_token = %s WHERE id = %s", (token, usuario_id))
    conn.commit()
    cur.close(); conn.close()
    return token


def obtener_usuario_por_token_calendario(token):
    """El enlace .ics no pasa por el login normal — el propio token, imposible
    de adivinar, funciona como su credencial. Así es como Google Calendar,
    Notion, Trello, etc. hacen sus calendarios 'de suscripción' también."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, empresa_id, rol, nombre_completo FROM users WHERE calendario_token = %s AND activo = TRUE", (token,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def listar_eventos_calendario_usuario(empresa_id, usuario_id, rol):
    """Junta los proyectos y mantenimientos que le tocan a esta persona, con
    fecha, para armar su calendario de suscripción — cada quien ve lo suyo:
    proyectos donde participa, y mantenimientos si tiene que ver con Equipos."""
    conn = get_connection()
    cur = conn.cursor()
    eventos = []

    if rol == "admin":
        cur.execute("""
            SELECT id, nombre, descripcion, fecha_inicio, fecha_estimada
            FROM proyectos WHERE empresa_id = %s AND fecha_estimada IS NOT NULL AND estado NOT IN ('completado','cancelado')
        """, (empresa_id,))
    else:
        cur.execute("""
            SELECT DISTINCT p.id, p.nombre, p.descripcion, p.fecha_inicio, p.fecha_estimada
            FROM proyectos p
            JOIN proyecto_participantes_usuarios pu ON pu.proyecto_id = p.id
            WHERE p.empresa_id = %s AND pu.usuario_id = %s AND p.fecha_estimada IS NOT NULL
                  AND p.estado NOT IN ('completado', 'cancelado')
        """, (empresa_id, usuario_id))
    for p in cur.fetchall():
        eventos.append({
            "tipo": "proyecto", "id": p["id"], "titulo": f"Proyecto: {p['nombre']}",
            "descripcion": p.get("descripcion") or "", "fecha": p["fecha_estimada"],
        })

    if rol in ("admin", "tecnico"):
        cur.execute("""
            SELECT m.id, m.descripcion, m.fecha_programada, e.nombre AS equipo_nombre
            FROM mantenimientos m JOIN equipos e ON e.id = m.equipo_id
            WHERE m.empresa_id = %s AND m.estado = 'pendiente'
                  AND (%s = 'admin' OR m.tecnico_asignado_id = %s OR m.tecnico_asignado_id IS NULL)
        """, (empresa_id, rol, usuario_id))
        for m in cur.fetchall():
            eventos.append({
                "tipo": "mantenimiento", "id": m["id"], "titulo": f"Mantenimiento: {m['equipo_nombre']}",
                "descripcion": m.get("descripcion") or "", "fecha": m["fecha_programada"],
            })

    cur.close(); conn.close()
    return eventos


def listar_proyectos(empresa_id, participante_usuario_id=None, estado=None):
    conn = get_connection()
    cur = conn.cursor()
    query = _proyecto_query_base() + " WHERE p.empresa_id = %s"
    params = [empresa_id]
    if participante_usuario_id:
        # Cada quien ve los proyectos donde participa y los que él creó.
        query += " AND (p.creado_por_id = %s OR p.id IN (SELECT proyecto_id FROM proyecto_participantes_usuarios WHERE usuario_id = %s))"
        params += [participante_usuario_id, participante_usuario_id]
    if estado:
        query += " AND p.estado = %s"; params.append(estado)
    query += " ORDER BY p.creado_en DESC"
    cur.execute(query, params)
    proyectos = [dict(r) for r in cur.fetchall()]
    for p in proyectos:
        _enriquecer_proyecto(cur, p)
    cur.close(); conn.close()
    return proyectos


def obtener_proyecto(empresa_id, proyecto_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_proyecto_query_base() + " WHERE p.id = %s AND p.empresa_id = %s", (proyecto_id, empresa_id))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    proyecto = dict(row)
    _enriquecer_proyecto(cur, proyecto)

    cur.execute("""
        SELECT a.id, a.texto, a.creado_en, a.archivo_base64, a.archivo_nombre, a.archivo_tipo,
               u.nombre_completo AS autor_nombre
        FROM proyecto_actualizaciones a JOIN users u ON u.id = a.autor_id
        WHERE a.proyecto_id = %s ORDER BY a.creado_en ASC
    """, (proyecto_id,))
    proyecto["actualizaciones"] = [dict(r) for r in cur.fetchall()]

    cur.close(); conn.close()
    return proyecto


def es_participante_proyecto(proyecto_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM proyecto_participantes_usuarios WHERE proyecto_id = %s AND usuario_id = %s",
                (proyecto_id, usuario_id))
    resultado = cur.fetchone() is not None
    cur.close(); conn.close()
    return resultado


def crear_proyecto(empresa_id, nombre, descripcion, fecha_estimada, creado_por_id,
                    participantes_usuarios=None, participantes_departamentos=None, tareas=None,
                    inicio_plan=None, hora_inicio_plan=None, hora_entrega=None):
    """tareas: lista opcional de {"usuario_id": int, "descripcion": str, "fecha_limite": str|None} —
    cada persona agregada al proyecto puede traer ya su tarea específica asignada."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO proyectos (empresa_id, nombre, descripcion, estado, fecha_estimada, creado_por_id, creado_en, actualizado_en,
                                   inicio_plan, hora_inicio_plan, hora_entrega)
           VALUES (%s, %s, %s, 'planificacion', %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, nombre, descripcion, fecha_estimada, creado_por_id, now, now, inicio_plan, hora_inicio_plan, hora_entrega),
    )
    proyecto_id = cur.fetchone()["id"]

    for uid in (participantes_usuarios or []):
        cur.execute(
            "INSERT INTO proyecto_participantes_usuarios (proyecto_id, usuario_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (proyecto_id, uid),
        )
    for depto in (participantes_departamentos or []):
        cur.execute(
            "INSERT INTO proyecto_participantes_departamentos (proyecto_id, departamento) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (proyecto_id, depto),
        )
    for t in (tareas or []):
        uids = t.get("usuario_ids") or ([t["usuario_id"]] if t.get("usuario_id") else [])
        if uids and t.get("descripcion"):
            cur.execute(
                """INSERT INTO proyecto_tareas (proyecto_id, usuario_id, descripcion, estado, fecha_limite, hora_limite, creado_en, actualizado_en)
                   VALUES (%s, %s, %s, 'pendiente', %s, %s, %s, %s) RETURNING id""",
                (proyecto_id, uids[0], t["descripcion"].strip(), t.get("fecha_limite"), t.get("hora_limite"), now, now),
            )
            tarea_id = cur.fetchone()["id"]
            for uid in uids:
                cur.execute(
                    "INSERT INTO proyecto_tarea_usuarios (tarea_id, usuario_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (tarea_id, uid),
                )
    conn.commit()
    cur.close(); conn.close()
    return proyecto_id


def crear_tarea_proyecto(proyecto_id, usuario_ids, descripcion, fecha_limite=None, hora_limite=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    usuario_ids = [u for u in (usuario_ids or []) if u]
    cur.execute(
        """INSERT INTO proyecto_tareas (proyecto_id, usuario_id, descripcion, estado, fecha_limite, hora_limite, creado_en, actualizado_en)
           VALUES (%s, %s, %s, 'pendiente', %s, %s, %s, %s) RETURNING id""",
        # usuario_id se sigue llenando con el primero de la lista, nada más
        # por compatibilidad con datos/reportes viejos — la fuente real de
        # quién está asignado ya es proyecto_tarea_usuarios.
        (proyecto_id, usuario_ids[0] if usuario_ids else None, descripcion.strip(), fecha_limite, hora_limite, now, now),
    )
    tarea_id = cur.fetchone()["id"]
    for uid in usuario_ids:
        cur.execute(
            "INSERT INTO proyecto_tarea_usuarios (tarea_id, usuario_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (tarea_id, uid),
        )
    conn.commit()
    cur.close(); conn.close()
    return tarea_id


def asignar_usuarios_tarea_proyecto(tarea_id, usuario_ids):
    """Reemplaza por completo a quién está asignada la tarea."""
    conn = get_connection()
    cur = conn.cursor()
    usuario_ids = [u for u in (usuario_ids or []) if u]
    cur.execute("DELETE FROM proyecto_tarea_usuarios WHERE tarea_id = %s", (tarea_id,))
    for uid in usuario_ids:
        cur.execute(
            "INSERT INTO proyecto_tarea_usuarios (tarea_id, usuario_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (tarea_id, uid),
        )
    cur.execute("UPDATE proyecto_tareas SET usuario_id = %s WHERE id = %s",
                (usuario_ids[0] if usuario_ids else None, tarea_id))
    conn.commit()
    cur.close(); conn.close()


def cambiar_estado_tarea_proyecto(tarea_id, estado):
    """Al completarla se guarda cuándo (para saber si fue a tiempo). Si se
    regresa a pendiente/en progreso, se borra el "Terminé" (se le pidió más)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    if estado == "completada":
        cur.execute("""UPDATE proyecto_tareas SET estado = %s, actualizado_en = %s,
                              completada_en = COALESCE(completada_en, %s) WHERE id = %s""", (estado, now, now, tarea_id))
    else:
        cur.execute("""UPDATE proyecto_tareas SET estado = %s, actualizado_en = %s, completada_en = NULL,
                              terminada_reportada_en = NULL, terminada_reportada_por = NULL, terminada_nota = NULL
                       WHERE id = %s""", (estado, now, tarea_id))
    conn.commit()
    cur.close(); conn.close()


def reportar_tarea_terminada(tarea_id, usuario_id, nota=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""UPDATE proyecto_tareas SET terminada_reportada_en = %s, terminada_reportada_por = %s,
                          terminada_nota = %s, actualizado_en = %s WHERE id = %s""",
                (now, usuario_id, nota, now, tarea_id))
    conn.commit()
    cur.close(); conn.close()


def usuario_asignado_a_tarea(tarea_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 AS x FROM proyecto_tarea_usuarios WHERE tarea_id = %s AND usuario_id = %s", (tarea_id, usuario_id))
    ok = cur.fetchone() is not None
    cur.close(); conn.close()
    return ok


def eliminar_tarea_proyecto(tarea_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM proyecto_tareas WHERE id = %s", (tarea_id,))
    conn.commit()
    cur.close(); conn.close()


def actualizar_fecha_tarea_proyecto(tarea_id, fecha_limite=None, hora_limite=None, descripcion=None):
    """None = no se toca; "" = se borra."""
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if fecha_limite is not None:
        campos.append("fecha_limite = %s"); valores.append(fecha_limite or None)
    if hora_limite is not None:
        campos.append("hora_limite = %s"); valores.append(hora_limite or None)
    if descripcion:
        campos.append("descripcion = %s"); valores.append(descripcion.strip())
    if campos:
        campos.append("actualizado_en = %s"); valores.append(ahora().isoformat(timespec="seconds"))
        cur.execute(f"UPDATE proyecto_tareas SET {', '.join(campos)} WHERE id = %s", valores + [tarea_id])
        conn.commit()
    cur.close(); conn.close()


def firma_participante_proyecto(proyecto_id, usuario_id):
    """La imagen de la firma de un participante (o None)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT firma_base64, firmado_nombre FROM proyecto_firmas WHERE proyecto_id = %s AND usuario_id = %s",
                (proyecto_id, usuario_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def obtener_tarea_proyecto(tarea_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM proyecto_tareas WHERE id = %s", (tarea_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def actualizar_proyecto(empresa_id, proyecto_id, nombre=None, descripcion=None, fecha_estimada=None,
                        inicio_plan=None, hora_inicio_plan=None, hora_entrega=None):
    """Las fechas/horas vacías ("") se borran; None = no se tocan."""
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    for campo, valor in (("inicio_plan", inicio_plan), ("hora_inicio_plan", hora_inicio_plan), ("hora_entrega", hora_entrega)):
        if valor is not None:
            campos.append(f"{campo} = %s"); valores.append(valor or None)
    if nombre is not None:
        campos.append("nombre = %s"); valores.append(nombre)
    if descripcion is not None:
        campos.append("descripcion = %s"); valores.append(descripcion)
    if fecha_estimada is not None:
        campos.append("fecha_estimada = %s"); valores.append(fecha_estimada or None)
    if campos:
        campos.append("actualizado_en = %s"); valores.append(ahora().isoformat(timespec="seconds"))
        valores += [proyecto_id, empresa_id]
        cur.execute(f"UPDATE proyectos SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def firmar_participante_proyecto(proyecto_id, usuario_id, firma_base64, nombre=None, presencial_por=None):
    """El participante firma su compromiso con el proyecto — desbloquea el inicio
    si con esto ya no queda nadie pendiente. Si antes había dicho que no estaba
    conforme, esto lo reemplaza (ya cambió de opinión y sí firmó)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""
        INSERT INTO proyecto_firmas (proyecto_id, usuario_id, estado, firma_base64, motivo_no_conforme, actualizado_en,
                                     firmado_nombre, firmado_presencial_por)
        VALUES (%s, %s, 'firmado', %s, NULL, %s, %s, %s)
        ON CONFLICT (proyecto_id, usuario_id) DO UPDATE SET
            estado = 'firmado', firma_base64 = %s, motivo_no_conforme = NULL, actualizado_en = %s,
            firmado_nombre = %s, firmado_presencial_por = %s
    """, (proyecto_id, usuario_id, firma_base64, now, nombre, presencial_por, firma_base64, now, nombre, presencial_por))
    conn.commit()
    cur.close(); conn.close()


def marcar_no_conforme_proyecto(proyecto_id, usuario_id, motivo):
    """El participante no está de acuerdo, pero deja por escrito el motivo — esto
    SÍ cuenta como 'resuelto' para poder iniciar el proyecto (no bloquea), a
    diferencia de quedarse sin responder nada."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""
        INSERT INTO proyecto_firmas (proyecto_id, usuario_id, estado, firma_base64, motivo_no_conforme, actualizado_en)
        VALUES (%s, %s, 'no_conforme', NULL, %s, %s)
        ON CONFLICT (proyecto_id, usuario_id) DO UPDATE SET
            estado = 'no_conforme', motivo_no_conforme = %s, actualizado_en = %s
    """, (proyecto_id, usuario_id, motivo, now, motivo, now))
    conn.commit()
    cur.close(); conn.close()


def participantes_pendientes_de_firma(proyecto_id):
    """Participantes que todavía no firmaron NI dijeron por qué no están conformes."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT u.id, u.nombre_completo
        FROM proyecto_participantes_usuarios pu
        JOIN users u ON u.id = pu.usuario_id
        LEFT JOIN proyecto_firmas pf ON pf.proyecto_id = pu.proyecto_id AND pf.usuario_id = pu.usuario_id
        WHERE pu.proyecto_id = %s AND pf.estado IS NULL
        ORDER BY u.nombre_completo
    """, (proyecto_id,))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def iniciar_proyecto(empresa_id, proyecto_id):
    """Marca el inicio real del proyecto: arranca el conteo de tiempo transcurrido.
    Solo si NINGÚN participante quedó sin responder (deben haber firmado, o al
    menos dicho por qué no están conformes)."""
    pendientes = participantes_pendientes_de_firma(proyecto_id)
    if pendientes:
        return {"ok": False, "pendientes": pendientes}

    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "UPDATE proyectos SET estado = 'en_progreso', fecha_inicio = %s, actualizado_en = %s WHERE id = %s AND empresa_id = %s AND fecha_inicio IS NULL",
        (now, now, proyecto_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()
    return {"ok": True, "pendientes": []}


def cambiar_estado_proyecto(empresa_id, proyecto_id, estado):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    campos = ["estado = %s", "actualizado_en = %s"]
    valores = [estado, now]
    if estado == "completado":
        campos.append("fecha_completado = %s"); valores.append(now)
    valores += [proyecto_id, empresa_id]
    cur.execute(f"UPDATE proyectos SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
    conn.commit()
    cur.close(); conn.close()


def agregar_participante_usuario(proyecto_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO proyecto_participantes_usuarios (proyecto_id, usuario_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (proyecto_id, usuario_id),
    )
    conn.commit()
    cur.close(); conn.close()


def quitar_participante_usuario(proyecto_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM proyecto_participantes_usuarios WHERE proyecto_id = %s AND usuario_id = %s",
                (proyecto_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def agregar_participante_departamento(proyecto_id, departamento):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO proyecto_participantes_departamentos (proyecto_id, departamento) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (proyecto_id, departamento),
    )
    conn.commit()
    cur.close(); conn.close()


def quitar_participante_departamento(proyecto_id, departamento):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM proyecto_participantes_departamentos WHERE proyecto_id = %s AND departamento = %s",
                (proyecto_id, departamento))
    conn.commit()
    cur.close(); conn.close()


def agregar_actualizacion_proyecto(proyecto_id, autor_id, texto, archivo_base64=None, archivo_nombre=None, archivo_tipo=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM proyectos WHERE id = %s", (proyecto_id,))
    if not cur.fetchone():
        cur.close(); conn.close()
        return None
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO proyecto_actualizaciones (proyecto_id, autor_id, texto, archivo_base64, archivo_nombre, archivo_tipo, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (proyecto_id, autor_id, texto, archivo_base64, archivo_nombre, archivo_tipo, now),
    )
    cur.execute("UPDATE proyectos SET actualizado_en = %s WHERE id = %s", (now, proyecto_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Compras: catálogo de artículos ----

def listar_articulos_compra(empresa_id, solo_activos=True):
    conn = get_connection()
    cur = conn.cursor()
    query = "SELECT * FROM articulos_compra WHERE empresa_id = %s"
    params = [empresa_id]
    if solo_activos:
        query += " AND activo = TRUE"
    query += " ORDER BY nombre"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_articulo_compra(empresa_id, articulo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM articulos_compra WHERE id = %s AND empresa_id = %s", (articulo_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def crear_articulo_compra(empresa_id, nombre, proveedor=None, marca=None, foto_base64=None, notas=None, categoria=None,
                           precio_unitario=None, stock_actual=0, stock_minimo=0):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO articulos_compra (empresa_id, nombre, proveedor, marca, foto_base64, notas, categoria,
                                          precio_unitario, stock_actual, stock_minimo, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, nombre, proveedor, marca, foto_base64, notas, categoria,
         precio_unitario, stock_actual or 0, stock_minimo or 0, now),
    )
    articulo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return articulo_id


def _icono_categoria_compra(color, emoji):
    """Genera un ícono simple (SVG propio, sin derechos de autor de terceros) para
    representar visualmente cada categoría del catálogo, ya que no se pueden usar
    fotos reales de productos de tiendas por temas de derechos de autor."""
    import base64 as _b64
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300">'
        f'<rect width="300" height="300" fill="{color}"/>'
        f'<text x="150" y="200" font-size="150" text-anchor="middle" font-family="sans-serif">{emoji}</text>'
        f'</svg>'
    )
    return "data:image/svg+xml;base64," + _b64.b64encode(svg.encode("utf-8")).decode("ascii")


_ICONOS_CATEGORIA_COMPRA = {
    "Papelería": _icono_categoria_compra("#5B9BD5", "📎"),
    "Limpieza": _icono_categoria_compra("#70AD47", "🧴"),
    "Ferretería": _icono_categoria_compra("#E8823D", "🔧"),
    "Equipo de cómputo": _icono_categoria_compra("#9B59B6", "💻"),
    "Cafetería": _icono_categoria_compra("#8B5A2B", "☕"),
    "Equipo de oficina": _icono_categoria_compra("#D8192F", "🗄️"),
}


CATALOGO_INICIAL_COMPRAS = [
    # ---- Papelería ---- (precios de referencia, ajústalos según tu proveedor real)
    {"nombre": "Papel bond carta (paquete 500 hojas)", "categoria": "Papelería", "precio_unitario": 135.00},
    {"nombre": "Papel bond oficio (paquete 500 hojas)", "categoria": "Papelería", "precio_unitario": 150.00},
    {"nombre": "Bolígrafos punto mediano negro (caja 12)", "categoria": "Papelería", "precio_unitario": 60.00},
    {"nombre": "Bolígrafos punto mediano azul (caja 12)", "categoria": "Papelería", "precio_unitario": 60.00},
    {"nombre": "Lápices del núm. 2 (caja 12)", "categoria": "Papelería", "precio_unitario": 35.00},
    {"nombre": "Marcadores permanentes (paquete 4)", "categoria": "Papelería", "precio_unitario": 85.00},
    {"nombre": "Resaltadores / marcatextos (paquete 4)", "categoria": "Papelería", "precio_unitario": 70.00},
    {"nombre": "Corrector líquido", "categoria": "Papelería", "precio_unitario": 25.00},
    {"nombre": "Clips estándar (caja 100)", "categoria": "Papelería", "precio_unitario": 20.00},
    {"nombre": "Grapas estándar (caja 5000)", "categoria": "Papelería", "precio_unitario": 35.00},
    {"nombre": "Engrapadora", "categoria": "Papelería", "precio_unitario": 95.00},
    {"nombre": "Perforadora de 2 orificios", "categoria": "Papelería", "precio_unitario": 150.00},
    {"nombre": "Cinta adhesiva transparente", "categoria": "Papelería", "precio_unitario": 18.00},
    {"nombre": "Notas adhesivas Post-it (paquete)", "categoria": "Papelería", "precio_unitario": 55.00},
    {"nombre": "Folders tamaño carta (paquete 100)", "categoria": "Papelería", "precio_unitario": 180.00},
    {"nombre": "Sobres carta (paquete 50)", "categoria": "Papelería", "precio_unitario": 90.00},
    {"nombre": "Libretas profesionales (paquete 3)", "categoria": "Papelería", "precio_unitario": 120.00},
    {"nombre": "Tijeras de oficina", "categoria": "Papelería", "precio_unitario": 45.00},
    {"nombre": "Cutter / cortador", "categoria": "Papelería", "precio_unitario": 30.00},
    {"nombre": "Tóner genérico para impresora láser", "categoria": "Papelería", "precio_unitario": 450.00},

    # ---- Limpieza ----
    {"nombre": "Cloro (garrafa 3.8L)", "categoria": "Limpieza", "precio_unitario": 45.00},
    {"nombre": "Jabón líquido para manos (galón)", "categoria": "Limpieza", "precio_unitario": 110.00},
    {"nombre": "Papel higiénico industrial (paquete 12 rollos)", "categoria": "Limpieza", "precio_unitario": 180.00},
    {"nombre": "Toallas de papel / secamanos (paquete)", "categoria": "Limpieza", "precio_unitario": 150.00},
    {"nombre": "Franela multiusos (paquete)", "categoria": "Limpieza", "precio_unitario": 60.00},
    {"nombre": "Fibra para trastes (paquete 10)", "categoria": "Limpieza", "precio_unitario": 35.00},
    {"nombre": "Bolsas de basura grandes (paquete 20)", "categoria": "Limpieza", "precio_unitario": 65.00},
    {"nombre": "Escoba", "categoria": "Limpieza", "precio_unitario": 80.00},
    {"nombre": "Trapeador", "categoria": "Limpieza", "precio_unitario": 95.00},
    {"nombre": "Cubeta", "categoria": "Limpieza", "precio_unitario": 70.00},
    {"nombre": "Desinfectante multiusos (litro)", "categoria": "Limpieza", "precio_unitario": 55.00},
    {"nombre": "Limpiador de vidrios (litro)", "categoria": "Limpieza", "precio_unitario": 50.00},
    {"nombre": "Guantes de látex (caja 100)", "categoria": "Limpieza", "precio_unitario": 95.00},
    {"nombre": "Aromatizante ambiental", "categoria": "Limpieza", "precio_unitario": 60.00},
    {"nombre": "Detergente en polvo (kg)", "categoria": "Limpieza", "precio_unitario": 50.00},

    # ---- Ferretería ----
    {"nombre": "Cinta métrica 5m", "categoria": "Ferretería", "precio_unitario": 75.00},
    {"nombre": "Desarmador plano", "categoria": "Ferretería", "precio_unitario": 45.00},
    {"nombre": "Desarmador de cruz", "categoria": "Ferretería", "precio_unitario": 45.00},
    {"nombre": "Juego de desarmadores", "categoria": "Ferretería", "precio_unitario": 250.00},
    {"nombre": "Pinzas de electricista", "categoria": "Ferretería", "precio_unitario": 110.00},
    {"nombre": "Martillo", "categoria": "Ferretería", "precio_unitario": 150.00},
    {"nombre": "Taladro / rotomartillo básico", "categoria": "Ferretería", "precio_unitario": 850.00},
    {"nombre": "Extensión eléctrica 5m", "categoria": "Ferretería", "precio_unitario": 180.00},
    {"nombre": "Multicontacto / regleta eléctrica", "categoria": "Ferretería", "precio_unitario": 120.00},
    {"nombre": "Cinta aislante", "categoria": "Ferretería", "precio_unitario": 25.00},
    {"nombre": "Pistola de silicón", "categoria": "Ferretería", "precio_unitario": 130.00},
    {"nombre": "Tornillos surtidos (caja)", "categoria": "Ferretería", "precio_unitario": 60.00},
    {"nombre": "Focos LED (paquete 4)", "categoria": "Ferretería", "precio_unitario": 150.00},
    {"nombre": "Candado", "categoria": "Ferretería", "precio_unitario": 95.00},
    {"nombre": "Cable eléctrico (metro)", "categoria": "Ferretería", "precio_unitario": 12.00},

    # ---- Equipo de cómputo ----
    {"nombre": "Mouse óptico USB", "categoria": "Equipo de cómputo", "precio_unitario": 180.00},
    {"nombre": "Teclado USB estándar", "categoria": "Equipo de cómputo", "precio_unitario": 220.00},
    {"nombre": "Mouse pad", "categoria": "Equipo de cómputo", "precio_unitario": 60.00},
    {"nombre": "Cable HDMI 1.5m", "categoria": "Equipo de cómputo", "precio_unitario": 120.00},
    {"nombre": "Cable USB", "categoria": "Equipo de cómputo", "precio_unitario": 80.00},
    {"nombre": "Memoria USB 32GB", "categoria": "Equipo de cómputo", "precio_unitario": 150.00},
    {"nombre": "Disco duro externo 1TB", "categoria": "Equipo de cómputo", "precio_unitario": 950.00},
    {"nombre": "Audífonos con micrófono", "categoria": "Equipo de cómputo", "precio_unitario": 250.00},
    {"nombre": "Webcam USB", "categoria": "Equipo de cómputo", "precio_unitario": 450.00},
    {"nombre": "No-break / regulador de voltaje", "categoria": "Equipo de cómputo", "precio_unitario": 600.00},
    {"nombre": "Base para laptop", "categoria": "Equipo de cómputo", "precio_unitario": 280.00},

    # ---- Cafetería / Consumibles ----
    {"nombre": "Café soluble (frasco 200g)", "categoria": "Cafetería", "precio_unitario": 95.00},
    {"nombre": "Azúcar (kg)", "categoria": "Cafetería", "precio_unitario": 28.00},
    {"nombre": "Vasos desechables (paquete 50)", "categoria": "Cafetería", "precio_unitario": 45.00},
    {"nombre": "Servilletas (paquete)", "categoria": "Cafetería", "precio_unitario": 30.00},
    {"nombre": "Agua embotellada (garrafón 20L)", "categoria": "Cafetería", "precio_unitario": 45.00},
    {"nombre": "Té (caja 25 sobres)", "categoria": "Cafetería", "precio_unitario": 40.00},
    {"nombre": "Cucharas desechables (paquete 50)", "categoria": "Cafetería", "precio_unitario": 35.00},
    {"nombre": "Filtros de café (paquete)", "categoria": "Cafetería", "precio_unitario": 25.00},

    # ---- Equipo de oficina ----
    {"nombre": "Calculadora básica", "categoria": "Equipo de oficina", "precio_unitario": 120.00},
    {"nombre": "Organizador de escritorio", "categoria": "Equipo de oficina", "precio_unitario": 150.00},
    {"nombre": "Charola de documentos", "categoria": "Equipo de oficina", "precio_unitario": 90.00},
    {"nombre": "Pizarrón blanco pequeño", "categoria": "Equipo de oficina", "precio_unitario": 350.00},
    {"nombre": "Plumones para pizarrón (paquete 4)", "categoria": "Equipo de oficina", "precio_unitario": 90.00},
    {"nombre": "Extintor pequeño", "categoria": "Equipo de oficina", "precio_unitario": 450.00},
]

for _item in CATALOGO_INICIAL_COMPRAS:
    _item["foto_base64"] = _ICONOS_CATEGORIA_COMPRA[_item["categoria"]]


def sembrar_catalogo_compras(empresa_id):
    """Carga el catálogo inicial de productos comunes (papelería, limpieza,
    ferretería, equipo de cómputo, etc.) con precios de referencia y un ícono
    por categoría. No duplica artículos que ya existan (comparando por nombre,
    sin importar mayúsculas)."""
    existentes = {a["nombre"].strip().lower() for a in listar_articulos_compra(empresa_id, solo_activos=False)}
    agregados = 0
    for item in CATALOGO_INICIAL_COMPRAS:
        if item["nombre"].strip().lower() in existentes:
            continue
        crear_articulo_compra(empresa_id, item["nombre"], categoria=item["categoria"],
                               precio_unitario=item["precio_unitario"], foto_base64=item["foto_base64"])
        agregados += 1
    return agregados


def listar_categorias_compra(empresa_id):
    """Categorías ya usadas en el catálogo (para armar el selector al crear un ciclo)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT DISTINCT categoria FROM articulos_compra WHERE empresa_id = %s AND categoria IS NOT NULL AND categoria != '' ORDER BY categoria",
        (empresa_id,),
    )
    rows = [r["categoria"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def actualizar_articulo_compra(empresa_id, articulo_id, **campos_nuevos):
    conn = get_connection()
    cur = conn.cursor()
    permitidos = ["nombre", "proveedor", "marca", "foto_base64", "notas", "activo", "categoria",
                  "precio_unitario", "stock_actual", "stock_minimo"]
    campos, valores = [], []
    for k in permitidos:
        if k in campos_nuevos and campos_nuevos[k] is not None:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        valores += [articulo_id, empresa_id]
        cur.execute(f"UPDATE articulos_compra SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def ajustar_stock_articulo(empresa_id, articulo_id, delta):
    """Suma (o resta, si delta es negativo) al stock actual del artículo — nunca
    lo deja bajar de cero. Devuelve el stock resultante, o None si no existe."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT stock_actual FROM articulos_compra WHERE id = %s AND empresa_id = %s", (articulo_id, empresa_id))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    nuevo = max(row["stock_actual"] + delta, 0)
    cur.execute("UPDATE articulos_compra SET stock_actual = %s WHERE id = %s AND empresa_id = %s",
                (nuevo, articulo_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def dar_de_baja_articulo_compra(empresa_id, articulo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE articulos_compra SET activo = FALSE WHERE id = %s AND empresa_id = %s", (articulo_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Compras: ciclos y pedidos ----

def _siguiente_fecha_compra(fecha_str, frecuencia):
    fecha = datetime.fromisoformat(fecha_str)
    if frecuencia == "semanal":
        return (fecha + timedelta(days=7)).isoformat()
    if frecuencia == "quincenal":
        return (fecha + timedelta(days=15)).isoformat()
    if frecuencia == "mensual":
        mes_total = fecha.month - 1 + 1
        anio = fecha.year + mes_total // 12
        mes = mes_total % 12 + 1
        dia = min(fecha.day, 28)
        return fecha.replace(year=anio, month=mes, day=dia).isoformat()
    return None  # 'unica' no se repite


def listar_ciclos_compra(empresa_id, estado=None, usuario_id=None):
    """usuario_id: si se manda, solo regresa ciclos que le apliquen a ese
    usuario (todos, o segmentados donde caiga por depto/sucursal/usuario
    puntual) — para el empleado normal. Si se omite (staff/admin), regresa
    todos, sin filtrar por audiencia, porque necesitan verlos para
    administrarlos aunque no sean el público al que van dirigidos."""
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT c.*, u.nombre_completo AS creado_por_nombre
        FROM ciclos_compra c JOIN users u ON u.id = c.creado_por_id
        WHERE c.empresa_id = %s
    """
    params = [empresa_id]
    if estado:
        query += " AND c.estado = %s"; params.append(estado)
    if usuario_id is not None:
        sucursal_id, departamento = _contexto_audiencia_usuario(usuario_id)
        query += f" AND {_CONDICION_AUDIENCIA_APLICA_CICLO}"
        params += [usuario_id, sucursal_id, departamento]
    query += " ORDER BY c.fecha_programada DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


# Igual que _CONDICION_AUDIENCIA_APLICA de capacitación, pero contra las
# tablas de audiencia de ciclos de compra — se usa tanto para filtrar el
# listado de un empleado como (potencialmente) para validar un pedido.
_CONDICION_AUDIENCIA_APLICA_CICLO = """
    (
        c.audiencia_tipo = 'todos'
        OR EXISTS (SELECT 1 FROM ciclo_compra_usuarios cu WHERE cu.ciclo_id = c.id AND cu.usuario_id = %s)
        OR EXISTS (SELECT 1 FROM ciclo_compra_sucursales cs WHERE cs.ciclo_id = c.id AND cs.sucursal_id = %s)
        OR EXISTS (SELECT 1 FROM ciclo_compra_departamentos cd WHERE cd.ciclo_id = c.id AND cd.departamento = %s)
    )
"""


def listar_pedidos_compra_todos(empresa_id):
    """Todos los pedidos de todos los ciclos de la empresa, con su info completa —
    para el reporte de Compras (uno por línea de pedido)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT p.cantidad, p.notas, p.creado_en,
               c.nombre AS ciclo_nombre, c.estado AS ciclo_estado, c.fecha_programada, c.categoria,
               COALESCE(a.nombre, p.articulo_libre) AS articulo_nombre, a.proveedor, a.marca,
               u.nombre_completo AS usuario_nombre, s.nombre AS sucursal_nombre
        FROM pedidos_compra p
        JOIN ciclos_compra c ON c.id = p.ciclo_id
        LEFT JOIN articulos_compra a ON a.id = p.articulo_id
        LEFT JOIN sucursales_reparacion s ON s.id = p.sucursal_id
        JOIN users u ON u.id = p.usuario_id
        WHERE c.empresa_id = %s
        ORDER BY c.fecha_programada DESC, p.creado_en ASC
    """, (empresa_id,))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_ciclo_compra(empresa_id, ciclo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT c.*, u.nombre_completo AS creado_por_nombre, au.nombre_completo AS autorizado_por_nombre
        FROM ciclos_compra c
        JOIN users u ON u.id = c.creado_por_id
        LEFT JOIN users au ON au.id = c.autorizado_por_id
        WHERE c.id = %s AND c.empresa_id = %s
    """, (ciclo_id, empresa_id))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    ciclo = dict(row)
    cur.execute("""
        SELECT p.*,
               COALESCE(a.nombre, p.articulo_libre) AS articulo_nombre,
               a.proveedor, a.marca, a.foto_base64, a.precio_unitario,
               u.nombre_completo AS usuario_nombre, u.telefono_whatsapp AS usuario_telefono,
               s.id AS sucursal_id, s.nombre AS sucursal_nombre
        FROM pedidos_compra p
        LEFT JOIN articulos_compra a ON a.id = p.articulo_id
        LEFT JOIN sucursales_reparacion s ON s.id = p.sucursal_id
        JOIN users u ON u.id = p.usuario_id
        WHERE p.ciclo_id = %s ORDER BY p.creado_en ASC
    """, (ciclo_id,))
    pedidos = [dict(r) for r in cur.fetchall()]
    for p in pedidos:
        precio = p.get("precio_unitario")
        p["subtotal"] = round(precio * p["cantidad"], 2) if precio is not None else None
    ciclo["pedidos"] = pedidos

    # Desglose por sucursal: cuántos pedidos y cuánto suman, para el Dashboard y la autorización.
    por_sucursal = {}
    total_general = 0.0
    hay_precio_faltante = False
    for p in pedidos:
        clave = p.get("sucursal_nombre") or "Sin sucursal"
        if clave not in por_sucursal:
            por_sucursal[clave] = {"sucursal": clave, "pedidos": 0, "total": 0.0}
        por_sucursal[clave]["pedidos"] += 1
        if p["subtotal"] is not None:
            por_sucursal[clave]["total"] += p["subtotal"]
            total_general += p["subtotal"]
        else:
            hay_precio_faltante = True
    ciclo["desglose_sucursales"] = list(por_sucursal.values())
    ciclo["total_general"] = round(total_general, 2)
    ciclo["hay_precio_faltante"] = hay_precio_faltante

    cur.close(); conn.close()
    return ciclo


def crear_ciclo_compra(empresa_id, nombre, frecuencia, fecha_programada, creado_por_id, categoria=None,
                        audiencia_tipo="todos", departamentos=None, sucursales=None, usuarios=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO ciclos_compra (empresa_id, nombre, frecuencia, fecha_programada, estado, creado_por_id, creado_en, categoria, audiencia_tipo)
           VALUES (%s, %s, %s, %s, 'pendiente', %s, %s, %s, %s) RETURNING id""",
        (empresa_id, nombre, frecuencia, fecha_programada, creado_por_id, now, categoria, audiencia_tipo),
    )
    ciclo_id = cur.fetchone()["id"]
    _reemplazar_audiencia_ciclo_compra(cur, ciclo_id, departamentos, sucursales, usuarios)
    conn.commit()
    cur.close(); conn.close()
    return ciclo_id


def _reemplazar_audiencia_ciclo_compra(cur, ciclo_id, departamentos, sucursales, usuarios):
    """Mismo patrón que _reemplazar_audiencia_material (capacitación) —
    borra y vuelve a insertar los 3 catálogos de audiencia de un ciclo."""
    cur.execute("DELETE FROM ciclo_compra_departamentos WHERE ciclo_id = %s", (ciclo_id,))
    cur.execute("DELETE FROM ciclo_compra_sucursales WHERE ciclo_id = %s", (ciclo_id,))
    cur.execute("DELETE FROM ciclo_compra_usuarios WHERE ciclo_id = %s", (ciclo_id,))
    for depto in (departamentos or []):
        cur.execute(
            "INSERT INTO ciclo_compra_departamentos (ciclo_id, departamento) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (ciclo_id, depto),
        )
    for sucursal_id in (sucursales or []):
        cur.execute(
            "INSERT INTO ciclo_compra_sucursales (ciclo_id, sucursal_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (ciclo_id, sucursal_id),
        )
    for usuario_id in (usuarios or []):
        cur.execute(
            "INSERT INTO ciclo_compra_usuarios (ciclo_id, usuario_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (ciclo_id, usuario_id),
        )


def guardar_audiencia_ciclo_compra(ciclo_id, audiencia_tipo, departamentos, sucursales, usuarios):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE ciclos_compra SET audiencia_tipo = %s WHERE id = %s", (audiencia_tipo, ciclo_id))
    _reemplazar_audiencia_ciclo_compra(cur, ciclo_id, departamentos, sucursales, usuarios)
    conn.commit()
    cur.close(); conn.close()


def obtener_audiencia_ciclo_compra(ciclo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT departamento FROM ciclo_compra_departamentos WHERE ciclo_id = %s", (ciclo_id,))
    departamentos = [r["departamento"] for r in cur.fetchall()]
    cur.execute("SELECT sucursal_id FROM ciclo_compra_sucursales WHERE ciclo_id = %s", (ciclo_id,))
    sucursales = [r["sucursal_id"] for r in cur.fetchall()]
    cur.execute("SELECT usuario_id FROM ciclo_compra_usuarios WHERE ciclo_id = %s", (ciclo_id,))
    usuarios = [r["usuario_id"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return {"departamentos": departamentos, "sucursales": sucursales, "usuarios": usuarios}


# ==================== Compras especiales (fuera de ciclo) ====================

ESTADOS_COMPRA_ESPECIAL = ["pendiente", "aprobada", "rechazada", "comprada"]


def crear_compra_especial(empresa_id, usuario_id, articulo_id, articulo_libre, cantidad, motivo):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO compras_especiales (empresa_id, usuario_id, articulo_id, articulo_libre, cantidad, motivo, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, usuario_id, articulo_id, articulo_libre, cantidad, motivo, now),
    )
    nuevo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo_id


def listar_compras_especiales(empresa_id, usuario_id=None, estado=None):
    """usuario_id: si se manda, solo las de esa persona (\"mis solicitudes\").
    Si se omite, todas de la empresa (para el administrador de Compras)."""
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT ce.*, COALESCE(a.nombre, ce.articulo_libre) AS articulo_nombre,
               u.nombre_completo AS usuario_nombre, r.nombre_completo AS resuelta_por_nombre
        FROM compras_especiales ce
        LEFT JOIN articulos_compra a ON a.id = ce.articulo_id
        JOIN users u ON u.id = ce.usuario_id
        LEFT JOIN users r ON r.id = ce.resuelta_por_id
        WHERE ce.empresa_id = %s
    """
    params = [empresa_id]
    if usuario_id is not None:
        query += " AND ce.usuario_id = %s"; params.append(usuario_id)
    if estado:
        query += " AND ce.estado = %s"; params.append(estado)
    query += " ORDER BY ce.creado_en DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_compra_especial(empresa_id, compra_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT ce.*, COALESCE(a.nombre, ce.articulo_libre) AS articulo_nombre, u.nombre_completo AS usuario_nombre
           FROM compras_especiales ce
           LEFT JOIN articulos_compra a ON a.id = ce.articulo_id
           JOIN users u ON u.id = ce.usuario_id
           WHERE ce.id = %s AND ce.empresa_id = %s""",
        (compra_id, empresa_id),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def resolver_compra_especial(compra_id, estado, resuelta_por_id, respuesta=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE compras_especiales SET estado = %s, resuelta_por_id = %s, resuelta_en = %s, respuesta = %s
           WHERE id = %s""",
        (estado, resuelta_por_id, now, respuesta, compra_id),
    )
    conn.commit()
    cur.close(); conn.close()


def abrir_ciclo_compra(empresa_id, ciclo_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("UPDATE ciclos_compra SET estado = 'abierto', abierto_en = %s WHERE id = %s AND empresa_id = %s",
                (now, ciclo_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def cerrar_ciclo_compra(empresa_id, ciclo_id):
    """Marca el ciclo como surtido (comprado) y, si es recurrente, programa el
    siguiente. OJO: esto todavía NO lo deja en 'cerrado' — pasa a
    'esperando_autorizacion' y solo llega a 'cerrado' cuando el usuario master
    lo autoriza con su firma."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM ciclos_compra WHERE id = %s AND empresa_id = %s", (ciclo_id, empresa_id))
    ciclo = cur.fetchone()
    if not ciclo:
        cur.close(); conn.close()
        return None
    ciclo = dict(ciclo)
    now = ahora().isoformat(timespec="seconds")
    cur.execute("UPDATE ciclos_compra SET estado = 'esperando_autorizacion', cerrado_en = %s WHERE id = %s",
                (now, ciclo_id))
    conn.commit()
    cur.close(); conn.close()

    siguiente_id = None
    siguiente_fecha = _siguiente_fecha_compra(ciclo["fecha_programada"], ciclo["frecuencia"])
    if siguiente_fecha:
        siguiente_id = crear_ciclo_compra(empresa_id, ciclo["nombre"], ciclo["frecuencia"], siguiente_fecha,
                                           ciclo["creado_por_id"], ciclo.get("categoria"))
    return {"cerrado_id": ciclo_id, "siguiente_id": siguiente_id}


def listar_ciclos_pendientes_autorizacion(empresa_id):
    """Ciclos ya marcados como surtidos pero que el usuario master todavía no
    autoriza con su firma — con el total a pagar ya calculado."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT id FROM ciclos_compra
        WHERE empresa_id = %s AND estado = 'esperando_autorizacion'
        ORDER BY cerrado_en ASC
    """, (empresa_id,))
    ids = [r["id"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return [obtener_ciclo_compra(empresa_id, cid) for cid in ids]


def autorizar_ciclo_compra(empresa_id, ciclo_id, usuario_id, firma_base64):
    """La firma del master es lo que finalmente deja el ciclo en 'cerrado'."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""
        UPDATE ciclos_compra
        SET estado = 'cerrado', autorizado = TRUE, autorizado_por_id = %s, autorizado_en = %s, firma_autorizacion = %s
        WHERE id = %s AND empresa_id = %s AND estado = 'esperando_autorizacion'
    """, (usuario_id, now, firma_base64, ciclo_id, empresa_id))
    filas = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return filas > 0


def agregar_pedido_compra(ciclo_id, articulo_id, usuario_id, cantidad, sucursal_id, notas=None, articulo_libre=None):
    """Si el mismo usuario ya había pedido este mismo producto en este ciclo, se
    suma la cantidad al pedido existente en vez de crear una línea duplicada."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")

    if articulo_id:
        cur.execute(
            "SELECT id, cantidad FROM pedidos_compra WHERE ciclo_id = %s AND usuario_id = %s AND articulo_id = %s",
            (ciclo_id, usuario_id, articulo_id),
        )
    else:
        cur.execute(
            "SELECT id, cantidad FROM pedidos_compra WHERE ciclo_id = %s AND usuario_id = %s AND articulo_libre = %s",
            (ciclo_id, usuario_id, articulo_libre),
        )
    existente = cur.fetchone()

    if existente:
        cur.execute("UPDATE pedidos_compra SET cantidad = %s WHERE id = %s",
                     (existente["cantidad"] + cantidad, existente["id"]))
    else:
        cur.execute(
            """INSERT INTO pedidos_compra (ciclo_id, articulo_id, usuario_id, cantidad, sucursal_id, notas, articulo_libre, creado_en)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (ciclo_id, articulo_id, usuario_id, cantidad, sucursal_id, notas, articulo_libre, now),
        )
    conn.commit()
    cur.close(); conn.close()


def eliminar_pedido_compra(pedido_id, usuario_id, es_staff):
    """Un empleado solo puede borrar su propio pedido; staff puede borrar cualquiera."""
    conn = get_connection()
    cur = conn.cursor()
    if es_staff:
        cur.execute("DELETE FROM pedidos_compra WHERE id = %s", (pedido_id,))
    else:
        cur.execute("DELETE FROM pedidos_compra WHERE id = %s AND usuario_id = %s", (pedido_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def obtener_pedido_compra(empresa_id, pedido_id):
    """Un pedido individual, con los datos necesarios para poder avisarle a quien lo pidió."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT p.*, a.nombre AS articulo_nombre, c.empresa_id,
               u.nombre_completo AS usuario_nombre, u.telefono_whatsapp AS usuario_telefono
        FROM pedidos_compra p
        JOIN articulos_compra a ON a.id = p.articulo_id
        JOIN ciclos_compra c ON c.id = p.ciclo_id
        JOIN users u ON u.id = p.usuario_id
        WHERE p.id = %s AND c.empresa_id = %s
    """, (pedido_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def marcar_pedido_listo(pedido_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("UPDATE pedidos_compra SET listo = TRUE, listo_en = %s WHERE id = %s", (now, pedido_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Sucursales de reparación (definen el prefijo de folio, ej. SPD, PPD, DSG, CPM) ----

def listar_sucursales_reparacion(empresa_id, solo_activas=True):
    conn = get_connection()
    cur = conn.cursor()
    query = "SELECT * FROM sucursales_reparacion WHERE empresa_id = %s"
    params = [empresa_id]
    if solo_activas:
        query += " AND activo = TRUE"
    query += " ORDER BY nombre"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_sucursal_reparacion(empresa_id, sucursal_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM sucursales_reparacion WHERE id = %s AND empresa_id = %s", (sucursal_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def crear_sucursal_reparacion(empresa_id, nombre, prefijo, departamento=None, telefonos=None, notas=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO sucursales_reparacion (empresa_id, nombre, prefijo, departamento, telefonos, notas) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (empresa_id, nombre, prefijo.upper(), departamento, telefonos, notas),
    )
    sucursal_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return sucursal_id


def cambiar_estado_sucursal_reparacion(empresa_id, sucursal_id, activo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE sucursales_reparacion SET activo = %s WHERE id = %s AND empresa_id = %s",
                (activo, sucursal_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def listar_cajas_piezas(empresa_id):
    """Parejas caja / pieza que el admin confirmó (activo) o quitó (no activo) para la Sugerencia de compras."""
    if not empresa_id:
        return []
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT caja_id, pieza_id, piezas, activo FROM surtido_cajas_piezas WHERE empresa_id = %s", (empresa_id,))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def guardar_caja_pieza(empresa_id, caja_id, pieza_id, piezas, activo, usuario_id=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO surtido_cajas_piezas (empresa_id, caja_id, pieza_id, piezas, activo, actualizado_por_id, actualizado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, NOW())
                   ON CONFLICT (empresa_id, caja_id) DO UPDATE SET pieza_id = EXCLUDED.pieza_id, piezas = EXCLUDED.piezas,
                       activo = EXCLUDED.activo, actualizado_por_id = EXCLUDED.actualizado_por_id, actualizado_en = NOW()""",
                (empresa_id, caja_id, pieza_id, piezas, activo, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def borrar_caja_pieza(empresa_id, caja_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM surtido_cajas_piezas WHERE empresa_id = %s AND caja_id = %s", (empresa_id, caja_id))
    conn.commit()
    cur.close(); conn.close()


def guardar_almacen_microsip_sucursal(empresa_id, sucursal_id, almacen_id):
    """Liga una sucursal con su almacén de Microsip (None = buscarlo por nombre)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE sucursales_reparacion SET microsip_almacen_id = %s WHERE id = %s AND empresa_id = %s",
                (almacen_id, sucursal_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def obtener_sucursal_laboratorio(empresa_id):
    """La sucursal marcada como 'es_laboratorio' de esta empresa (None si
    todavía no han marcado ninguna) — el laboratorio central al que todo
    trabajo debe llegar antes de empezar a fabricarse."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM sucursales_reparacion WHERE empresa_id = %s AND es_laboratorio = TRUE LIMIT 1", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def obtener_sucursal_recogida_default_estudiantes(empresa_id):
    """La sucursal marcada como 'es_recogida_default_estudiantes' -- la que
    se preselecciona cuando un estudiante da de alta su trabajo (puede
    cambiarla por cualquier otra sucursal activa). None si nadie la ha
    marcado todavía."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM sucursales_reparacion WHERE empresa_id = %s AND es_recogida_default_estudiantes = TRUE LIMIT 1", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def actualizar_sucursal_reparacion(empresa_id, sucursal_id, **campos_nuevos):
    conn = get_connection()
    cur = conn.cursor()
    permitidos = ["nombre", "prefijo", "departamento", "activo", "telefonos", "notas", "es_laboratorio", "es_recogida_default_estudiantes"]
    campos, valores = [], []
    for k in permitidos:
        if k in campos_nuevos and campos_nuevos[k] is not None:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        valores += [sucursal_id, empresa_id]
        cur.execute(f"UPDATE sucursales_reparacion SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        if campos_nuevos.get("es_laboratorio") is True:
            # Solo puede haber UNA sucursal marcada como laboratorio — al marcar
            # esta, se desmarca cualquier otra que ya lo tuviera.
            cur.execute(
                "UPDATE sucursales_reparacion SET es_laboratorio = FALSE WHERE empresa_id = %s AND id != %s",
                (empresa_id, sucursal_id),
            )
        if campos_nuevos.get("es_recogida_default_estudiantes") is True:
            # Misma regla: solo una sucursal default de recogida por empresa.
            cur.execute(
                "UPDATE sucursales_reparacion SET es_recogida_default_estudiantes = FALSE WHERE empresa_id = %s AND id != %s",
                (empresa_id, sucursal_id),
            )
        conn.commit()
    cur.close(); conn.close()
    return obtener_sucursal_reparacion(empresa_id, sucursal_id)


# ---- Turnos por sucursal ----

def obtener_o_crear_codigo_turnos(sucursal_id):
    """Igual que el token de calendario: cada sucursal tiene su propio link
    secreto de Pantalla/Kiosko, se genera la primera vez que se pide y de
    ahí siempre es el mismo (para no romper el que ya esté pegado en una
    tablet o una smart TV de la sucursal)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT codigo_turnos FROM sucursales_reparacion WHERE id = %s", (sucursal_id,))
    row = cur.fetchone()
    if row and row["codigo_turnos"]:
        cur.close(); conn.close()
        return row["codigo_turnos"]
    codigo = secrets.token_urlsafe(16)
    cur.execute("UPDATE sucursales_reparacion SET codigo_turnos = %s WHERE id = %s", (codigo, sucursal_id))
    conn.commit()
    cur.close(); conn.close()
    return codigo


def regenerar_codigo_turnos(sucursal_id):
    """Por si el link se compartió sin querer -- invalida el viejo (la
    pantalla/kiosko que ya lo tenían pegado dejan de funcionar hasta que
    se les ponga el nuevo)."""
    codigo = secrets.token_urlsafe(16)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE sucursales_reparacion SET codigo_turnos = %s WHERE id = %s", (codigo, sucursal_id))
    conn.commit()
    cur.close(); conn.close()
    return codigo


def obtener_sucursal_por_codigo_turnos(codigo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM sucursales_reparacion WHERE codigo_turnos = %s AND activo = TRUE", (codigo,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def actualizar_videos_turnos_sucursal(empresa_id, sucursal_id, videos):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE sucursales_reparacion SET turnos_videos = %s WHERE id = %s AND empresa_id = %s",
                (json.dumps(videos), sucursal_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def agregar_video_turnos_sucursal(empresa_id, sucursal_id, url):
    """Agrega UN video a la lista de la sucursal sin pisar los que ya
    tenía -- para que Marketing pueda ir sumando videos sin necesitar ver
    (ni pisar sin querer) la configuración completa de esa sucursal."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT turnos_videos FROM sucursales_reparacion WHERE id = %s AND empresa_id = %s", (sucursal_id, empresa_id))
    row = cur.fetchone()
    if row is None:
        cur.close(); conn.close()
        return None
    videos = json.loads(row["turnos_videos"]) if row["turnos_videos"] else []
    if url not in videos:
        videos.append(url)
    cur.execute("UPDATE sucursales_reparacion SET turnos_videos = %s WHERE id = %s AND empresa_id = %s",
                (json.dumps(videos), sucursal_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    return videos


def quitar_video_turnos_sucursal(empresa_id, sucursal_id, url):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT turnos_videos FROM sucursales_reparacion WHERE id = %s AND empresa_id = %s", (sucursal_id, empresa_id))
    row = cur.fetchone()
    if row is None:
        cur.close(); conn.close()
        return None
    videos = [v for v in (json.loads(row["turnos_videos"]) if row["turnos_videos"] else []) if v != url]
    cur.execute("UPDATE sucursales_reparacion SET turnos_videos = %s WHERE id = %s AND empresa_id = %s",
                (json.dumps(videos), sucursal_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    return videos


def actualizar_config_pantalla_turnos_sucursal(empresa_id, sucursal_id, video_ajuste=None, logo_base64=None):
    """video_ajuste=None y logo_base64=None significan 'no tocar ese campo'.
    Para BORRAR el logo (volver a usar el de la empresa) se manda
    logo_base64='' -- una cadena vacía, no None."""
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if video_ajuste is not None:
        campos.append("turnos_video_ajuste = %s"); valores.append(video_ajuste)
    if logo_base64 is not None:
        campos.append("turnos_logo_base64 = %s"); valores.append(logo_base64 or None)
    if campos:
        valores += [sucursal_id, empresa_id]
        cur.execute(f"UPDATE sucursales_reparacion SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


# ---- Videos subidos (Cloudflare R2) ----

def crear_video_subido(empresa_id, r2_key, nombre_archivo, tamano_bytes, url_publica, subido_por_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO videos_subidos (empresa_id, r2_key, nombre_archivo, tamano_bytes, url_publica, subido_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
        (empresa_id, r2_key, nombre_archivo, tamano_bytes, url_publica, subido_por_id, ahora().isoformat()),
    )
    row = cur.fetchone()
    conn.commit()
    cur.close(); conn.close()
    return dict(row)


def listar_videos_subidos(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM videos_subidos WHERE empresa_id = %s ORDER BY creado_en DESC", (empresa_id,))
    filas = cur.fetchall()
    cur.close(); conn.close()
    return [dict(r) for r in filas]


def obtener_video_subido(video_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM videos_subidos WHERE id = %s", (video_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def eliminar_video_subido(video_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM videos_subidos WHERE id = %s", (video_id,))
    conn.commit()
    cur.close(); conn.close()


def sumar_almacenamiento_videos_empresa(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(SUM(tamano_bytes), 0) AS total FROM videos_subidos WHERE empresa_id = %s", (empresa_id,))
    total = cur.fetchone()["total"] or 0
    cur.close(); conn.close()
    return total


def actualizar_limite_videos_empresa(empresa_id, limite_mb):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET limite_almacenamiento_videos_mb = %s WHERE id = %s", (limite_mb, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def resumen_almacenamiento_videos_por_empresa():
    """Para el panel de Superadmin: cuánto espacio de Cloudflare R2 lleva
    usado cada empresa en videos subidos desde la app, contra el límite
    que tenga configurado."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT e.id AS empresa_id, e.nombre AS empresa_nombre,
               e.limite_almacenamiento_videos_mb AS limite_mb,
               COALESCE(SUM(v.tamano_bytes), 0) AS usado_bytes,
               COUNT(v.id) AS total_videos
        FROM empresas e
        LEFT JOIN videos_subidos v ON v.empresa_id = e.id
        GROUP BY e.id, e.nombre, e.limite_almacenamiento_videos_mb
        ORDER BY e.nombre
    """)
    filas = cur.fetchall()
    cur.close(); conn.close()
    resultado = []
    for r in filas:
        usado_mb = round((r["usado_bytes"] or 0) / (1024 * 1024), 1)
        limite_mb = r["limite_mb"] or 0
        porcentaje = round((usado_mb / limite_mb) * 100, 1) if limite_mb else 0.0
        resultado.append({
            "empresa_id": r["empresa_id"],
            "empresa_nombre": r["empresa_nombre"],
            "usado_mb": usado_mb,
            "limite_mb": limite_mb,
            "porcentaje": porcentaje,
            "total_videos": r["total_videos"],
        })
    return resultado


def _fecha_hoy_turnos():
    return ahora().strftime("%Y-%m-%d")


def _folio_turno(numero, categoria_prefijo):
    return f"{categoria_prefijo}-{numero}" if categoria_prefijo else str(numero)


# ---- Categorías de Turnos (botones grandes del kiosko, por sucursal) ----

def listar_categorias_turnos(empresa_id, sucursal_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM turnos_categorias WHERE empresa_id = %s AND sucursal_id = %s ORDER BY orden, id",
                (empresa_id, sucursal_id))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def categorias_turnos_activas_por_codigo(codigo):
    """Para el kiosko público (sin login) -- solo las categorías activas,
    en el orden en que deben aparecer los botones."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT tc.id, tc.nombre, tc.prefijo FROM turnos_categorias tc
           JOIN sucursales_reparacion s ON s.id = tc.sucursal_id
           WHERE s.codigo_turnos = %s AND tc.activo = TRUE
           ORDER BY tc.orden, tc.id""",
        (codigo,),
    )
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def crear_categoria_turnos(empresa_id, sucursal_id, nombre, prefijo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(MAX(orden), -1) AS maximo FROM turnos_categorias WHERE sucursal_id = %s", (sucursal_id,))
    orden = cur.fetchone()["maximo"] + 1
    cur.execute(
        """INSERT INTO turnos_categorias (empresa_id, sucursal_id, nombre, prefijo, orden, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, sucursal_id, nombre, prefijo, orden, ahora().isoformat()),
    )
    categoria_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return categoria_id


def actualizar_categoria_turnos(empresa_id, sucursal_id, categoria_id, **campos_nuevos):
    conn = get_connection()
    cur = conn.cursor()
    permitidos = ["nombre", "prefijo", "activo", "orden"]
    campos, valores = [], []
    for k in permitidos:
        if k in campos_nuevos and campos_nuevos[k] is not None:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        valores += [categoria_id, sucursal_id, empresa_id]
        cur.execute(
            f"UPDATE turnos_categorias SET {', '.join(campos)} WHERE id = %s AND sucursal_id = %s AND empresa_id = %s",
            valores,
        )
        conn.commit()
    cur.close(); conn.close()


def eliminar_categoria_turnos(empresa_id, sucursal_id, categoria_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM turnos_categorias WHERE id = %s AND sucursal_id = %s AND empresa_id = %s",
                (categoria_id, sucursal_id, empresa_id))
    borrado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return borrado


def tomar_turno(empresa_id, sucursal_id, categoria_id=None):
    """El número más alto YA USADO ese día en esa sucursal (y en esa
    categoría, si aplica) + 1 -- mismo criterio que _next_folio_reparacion
    (no un conteo, para que no se repita si algún turno se cancela). Si la
    sucursal tiene categorías configuradas, cada una lleva su propio
    conteo con su propio prefijo (ej. "C-1", "L-1"), como en un banco --
    por eso se copian nombre/prefijo AL turno, para que su folio no
    cambie si luego se edita o borra la categoría."""
    conn = get_connection()
    cur = conn.cursor()
    fecha = _fecha_hoy_turnos()
    categoria_nombre = categoria_prefijo = None
    if categoria_id:
        cur.execute("SELECT nombre, prefijo FROM turnos_categorias WHERE id = %s AND sucursal_id = %s AND activo = TRUE",
                     (categoria_id, sucursal_id))
        cat = cur.fetchone()
        if cat:
            categoria_nombre, categoria_prefijo = cat["nombre"], cat["prefijo"]
        else:
            categoria_id = None
    cur.execute(
        "SELECT COALESCE(MAX(numero), 0) AS maximo FROM turnos WHERE sucursal_id = %s AND fecha = %s AND categoria_id IS NOT DISTINCT FROM %s",
        (sucursal_id, fecha, categoria_id),
    )
    numero = cur.fetchone()["maximo"] + 1
    cur.execute(
        """INSERT INTO turnos (empresa_id, sucursal_id, numero, fecha, estado, creado_en, categoria_id, categoria_nombre, categoria_prefijo)
           VALUES (%s, %s, %s, %s, 'esperando', %s, %s, %s, %s) RETURNING id""",
        (empresa_id, sucursal_id, numero, fecha, ahora().isoformat(), categoria_id, categoria_nombre, categoria_prefijo),
    )
    turno_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return {"id": turno_id, "numero": numero, "folio": _folio_turno(numero, categoria_prefijo), "categoria_nombre": categoria_nombre}


def listar_turnos_esperando(sucursal_id):
    """Orden cronológico (no por número) -- con categorías, cada una lleva
    su propio número, así que hay que llamar por quién llegó primero, sin
    importar la categoría que haya elegido."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM turnos WHERE sucursal_id = %s AND fecha = %s AND estado = 'esperando' ORDER BY creado_en ASC",
        (sucursal_id, _fecha_hoy_turnos()),
    )
    filas = []
    for r in cur.fetchall():
        fila = dict(r)
        fila["folio"] = _folio_turno(fila["numero"], fila.get("categoria_prefijo"))
        filas.append(fila)
    cur.close(); conn.close()
    return filas


def obtener_turno(turno_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM turnos WHERE id = %s", (turno_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    turno = dict(row)
    turno["folio"] = _folio_turno(turno["numero"], turno.get("categoria_prefijo"))
    return turno


def llamar_turno(turno_id, ventanilla, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE turnos SET estado = 'llamado', ventanilla = %s, llamado_por_id = %s, llamado_en = %s WHERE id = %s",
        (ventanilla, usuario_id, ahora().isoformat(), turno_id),
    )
    conn.commit()
    cur.close(); conn.close()


def atender_turno(turno_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE turnos SET estado = 'atendido', atendido_en = %s WHERE id = %s", (ahora().isoformat(), turno_id))
    conn.commit()
    cur.close(); conn.close()


def cancelar_turno(turno_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE turnos SET estado = 'cancelado' WHERE id = %s", (turno_id,))
    conn.commit()
    cur.close(); conn.close()


def estado_pantalla_turnos(sucursal_id):
    """Para la pantalla pública: los últimos turnos llamados (para que se
    sigan viendo un rato aunque ya se hayan atendido) y cuántos quedan
    esperando -- nada más, no se expone la fila completa."""
    conn = get_connection()
    cur = conn.cursor()
    fecha = _fecha_hoy_turnos()
    cur.execute(
        """SELECT numero, categoria_nombre, categoria_prefijo, ventanilla, estado, llamado_en
           FROM turnos WHERE sucursal_id = %s AND fecha = %s AND estado IN ('llamado', 'atendido')
           ORDER BY llamado_en DESC LIMIT 6""",
        (sucursal_id, fecha),
    )
    llamados = []
    for r in cur.fetchall():
        fila = dict(r)
        fila["folio"] = _folio_turno(fila["numero"], fila.get("categoria_prefijo"))
        llamados.append(fila)
    cur.execute("SELECT COUNT(*) AS n FROM turnos WHERE sucursal_id = %s AND fecha = %s AND estado = 'esperando'",
                (sucursal_id, fecha))
    esperando = cur.fetchone()["n"]
    cur.close(); conn.close()
    return {"llamados": llamados, "esperando": esperando}


def reporte_turnos_marketing(empresa_id, desde, hasta, sucursal_id=None):
    """Turnos tomados por día, agrupados por sucursal y categoría -- para
    el reporte de Marketing (tabla con desglose + gráfica que compara
    sucursales). Cuenta TODOS los turnos tomados en el rango, sin importar
    si luego se atendieron o cancelaron -- lo que se mide es cuánta gente
    llegó a pedir turno, no cuántos se resolvieron."""
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT t.fecha, t.sucursal_id, s.nombre AS sucursal_nombre,
               COALESCE(t.categoria_nombre, 'Sin categoría') AS categoria,
               COUNT(*) AS total
        FROM turnos t
        JOIN sucursales_reparacion s ON s.id = t.sucursal_id
        WHERE t.empresa_id = %s AND t.fecha >= %s AND t.fecha <= %s
    """
    params = [empresa_id, desde, hasta]
    if sucursal_id:
        query += " AND t.sucursal_id = %s"
        params.append(sucursal_id)
    query += " GROUP BY t.fecha, t.sucursal_id, s.nombre, categoria ORDER BY t.fecha DESC, s.nombre, categoria"
    cur.execute(query, params)
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


# ---- Reparaciones ----

def _next_folio_reparacion(cur, empresa_id, sucursal):
    """Igual que _next_folio: usa el número MÁS ALTO ya usado en esa sucursal,
    no un conteo — para que no se repita un folio si se borró alguna reparación."""
    prefijo = sucursal["prefijo"]
    cur.execute("SELECT folio FROM reparaciones WHERE empresa_id = %s AND sucursal_id = %s",
                (empresa_id, sucursal["id"]))
    maximo = 0
    for row in cur.fetchall():
        folio = row["folio"] or ""
        if folio.startswith(prefijo):
            try:
                maximo = max(maximo, int(folio[len(prefijo):]))
            except (ValueError, TypeError):
                continue
    return f"{prefijo}{maximo + 1}"


def _reparacion_query_base():
    return """
        SELECT r.*, t.estado AS ticket_estado, t.prioridad AS ticket_prioridad,
               t.asignado_a_id, ua.nombre_completo AS tecnico_nombre,
               uc.nombre_completo AS creado_por_nombre,
               s.nombre AS sucursal_nombre, s.prefijo AS sucursal_prefijo,
               ur.nombre_completo AS responsable_diagnostico_nombre, ur.puesto AS responsable_diagnostico_puesto,
               usal.nombre_completo AS firma_salida_por_nombre, uing.nombre_completo AS firma_ingreso_por_nombre,
               ucho.nombre_completo AS firma_chofer_por_nombre
        FROM reparaciones r
        LEFT JOIN tickets t ON t.id = r.ticket_id
        LEFT JOIN users ua ON ua.id = t.asignado_a_id
        LEFT JOIN sucursales_reparacion s ON s.id = r.sucursal_id
        LEFT JOIN users ur ON ur.id = r.responsable_diagnostico_id
        LEFT JOIN users usal ON usal.id = r.firma_salida_por_id
        LEFT JOIN users uing ON uing.id = r.firma_ingreso_por_id
        LEFT JOIN users ucho ON ucho.id = r.firma_chofer_por_id
        JOIN users uc ON uc.id = r.creado_por_id
    """


def _enriquecer_reparacion(cur, rep):
    cur.execute("SELECT * FROM reparacion_items_costo WHERE reparacion_id = %s ORDER BY id", (rep["id"],))
    items = [dict(r) for r in cur.fetchall()]
    rep["items_costo"] = items
    rep["costo_refacciones_servicio"] = sum(i["cantidad"] * i["costo"] for i in items)
    rep["costo_total"] = round(rep["costo_refacciones_servicio"] + (rep.get("costo_paqueteria") or 0), 2)

    if rep.get("fecha_recepcion") and rep["estado"] not in ("entregado", "cancelado"):
        try:
            dias = (ahora() - datetime.fromisoformat(rep["fecha_recepcion"])).days
            rep["dias_transcurridos"] = dias
        except (ValueError, TypeError):
            # Una fecha mal formada (ej. de una importación vieja desde Excel)
            # no debe tronar el listado COMPLETO de reparaciones — solo se
            # omite el cálculo de días para esta fila en particular.
            rep["dias_transcurridos"] = None
    else:
        rep["dias_transcurridos"] = None

    try:
        rep["alerta_reparacion_interna"] = (
            rep["estado"] in ("en_reparacion", "control_calidad")
            and rep.get("fecha_autorizacion") is not None
            and (ahora() - datetime.fromisoformat(rep["fecha_autorizacion"])).days > 7
        )
    except (ValueError, TypeError):
        rep["alerta_reparacion_interna"] = False
    try:
        rep["alerta_proveedor"] = (
            rep["estado"] == "con_proveedor"
            and rep.get("fecha_envio_proveedor") is not None
            and (ahora() - datetime.fromisoformat(rep["fecha_envio_proveedor"])).days > 20
        )
    except (ValueError, TypeError):
        rep["alerta_proveedor"] = False
    return rep


def listar_reparaciones(empresa_id, estado=None, sucursal_id=None, creado_por_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = _reparacion_query_base() + " WHERE r.empresa_id = %s"
    params = [empresa_id]
    if estado:
        query += " AND r.estado = %s"; params.append(estado)
    if sucursal_id:
        query += " AND r.sucursal_id = %s"; params.append(sucursal_id)
    if creado_por_id:
        query += " AND r.creado_por_id = %s"; params.append(creado_por_id)
    query += " ORDER BY r.creado_en DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        _enriquecer_reparacion(cur, r)
    cur.close(); conn.close()
    return rows


def obtener_reparacion(empresa_id, reparacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_reparacion_query_base() + " WHERE r.id = %s AND r.empresa_id = %s", (reparacion_id, empresa_id))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    rep = dict(row)
    _enriquecer_reparacion(cur, rep)

    cur.execute("""
        SELECT e.*, u.nombre_completo AS subido_por_nombre
        FROM reparacion_evidencias e JOIN users u ON u.id = e.subido_por_id
        WHERE e.reparacion_id = %s ORDER BY e.creado_en ASC
    """, (reparacion_id,))
    rep["evidencias"] = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT a.*, u.nombre_completo AS autor_nombre
        FROM reparacion_actualizaciones a JOIN users u ON u.id = a.autor_id
        WHERE a.reparacion_id = %s ORDER BY a.creado_en ASC
    """, (reparacion_id,))
    rep["actualizaciones"] = [dict(r) for r in cur.fetchall()]

    cur.close(); conn.close()
    return rep


def crear_reparacion(empresa_id, sucursal_id, cliente_nombre, cliente_telefono, asesor_recibe,
                      equipo, marca, modelo, numero_serie, fecha_adquisicion, folio_adquisicion, garantia,
                      falla_reportada, estado_fisico, accesorios_entregados, firma_recepcion,
                      departamento, categoria, creado_por_id, foto_estado_base64=None,
                      foto_estado_nombre=None, prioridad="media"):
    """Crea la Orden de Servicio (reparación) Y su ticket vinculado en el tablero principal."""
    sucursal = obtener_sucursal_reparacion(empresa_id, sucursal_id)
    if not sucursal:
        return None

    descripcion_ticket = f"[Reparación {sucursal['prefijo']}] {equipo or 'Equipo'} — {cliente_nombre}. Falla: {falla_reportada or 'sin especificar'}"
    ticket = crear_ticket(empresa_id, departamento, descripcion_ticket, categoria, prioridad or "media", creado_por_id)

    conn = get_connection()
    cur = conn.cursor()
    folio = _next_folio_reparacion(cur, empresa_id, sucursal)
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO reparaciones
           (empresa_id, folio, sucursal_id, cliente_nombre, cliente_telefono, asesor_recibe,
            equipo, marca, modelo, numero_serie, fecha_adquisicion, folio_adquisicion, garantia,
            falla_reportada, estado_fisico, accesorios_entregados, firma_recepcion,
            estado, fecha_recepcion, ticket_id, creado_por_id, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                   'nueva', %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, folio, sucursal_id, cliente_nombre, cliente_telefono, asesor_recibe,
         equipo, marca, modelo, numero_serie, fecha_adquisicion, folio_adquisicion, garantia,
         falla_reportada, estado_fisico, accesorios_entregados, firma_recepcion,
         now, ticket["id"], creado_por_id, now, now),
    )
    reparacion_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()

    if foto_estado_base64:
        agregar_evidencia_reparacion(reparacion_id, "ingreso", foto_estado_base64, foto_estado_nombre, creado_por_id)

    return obtener_reparacion(empresa_id, reparacion_id)


_CAMPOS_RECEPCION_REPARACION = [
    # Datos que la sucursal captura al crear la orden — el técnico NO puede tocarlos,
    # solo el administrador (ej. si hubo un error de captura real).
    "folio_microsip", "cliente_nombre", "cliente_telefono", "asesor_recibe", "equipo", "marca", "modelo",
    "numero_serie", "fecha_adquisicion", "folio_adquisicion", "garantia", "falla_reportada", "estado_fisico",
    "accesorios_entregados",
]
_CAMPOS_TECNICO_REPARACION = [
    # Todo lo relacionado con el trabajo de reparación en sí — esto sí lo llena el técnico.
    "diagnostico", "autorizacion_precio", "autorizacion_medio", "fecha_autorizacion",
    "folio_solicitud_traspaso", "costo_paqueteria", "conclusion", "recomendaciones",
    "responsable_diagnostico_id", "fecha_envio_proveedor", "fecha_entrega", "observaciones_entrega",
    "firma_entrega",
]
_CAMPOS_EDITABLES_REPARACION = _CAMPOS_RECEPCION_REPARACION + _CAMPOS_TECNICO_REPARACION


def actualizar_reparacion(empresa_id, reparacion_id, campos_permitidos=None, **campos_nuevos):
    conn = get_connection()
    cur = conn.cursor()
    permitidos = campos_permitidos if campos_permitidos is not None else _CAMPOS_EDITABLES_REPARACION
    campos, valores = [], []
    for k in permitidos:
        if k in campos_nuevos and campos_nuevos[k] is not None:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        campos.append("actualizado_en = %s"); valores.append(ahora().isoformat(timespec="seconds"))
        valores += [reparacion_id, empresa_id]
        cur.execute(f"UPDATE reparaciones SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def cambiar_estado_reparacion(empresa_id, reparacion_id, estado):
    """Cambia el estado de la reparación y, si corresponde, sincroniza el ticket vinculado."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    campos = ["estado = %s", "actualizado_en = %s"]
    valores = [estado, now]
    if estado == "con_proveedor":
        campos.append("fecha_envio_proveedor = %s"); valores.append(now)
    if estado == "entregado":
        campos.append("fecha_entrega = %s"); valores.append(now)
    valores += [reparacion_id, empresa_id]
    cur.execute(f"UPDATE reparaciones SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
    cur.execute("SELECT ticket_id FROM reparaciones WHERE id = %s", (reparacion_id,))
    fila = cur.fetchone()
    conn.commit()
    cur.close(); conn.close()

    if fila and fila["ticket_id"]:
        mapa_ticket = {
            "en_diagnostico": "abierto", "esperando_autorizacion": "abierto",
            "en_reparacion": "en_progreso", "con_proveedor": "en_progreso", "esperando_refaccion": "en_progreso",
            "terminado_taller": "en_progreso",
            "control_calidad": "en_progreso", "envio_sucursal": "en_progreso", "listo_entrega": "resuelto",
            "entregado": "cerrado", "cancelado": "cerrado",
        }
        if estado in mapa_ticket:
            actualizar_ticket(fila["ticket_id"], estado=mapa_ticket[estado])


def firmar_salida_reparacion(empresa_id, reparacion_id, usuario_id, firma_base64):
    """Firma de quien envía el equipo de vuelta a la sucursal (el técnico o quien
    cierra el trabajo) — deja constancia y avanza el estado a 'terminado_taller' (pasa a Logística)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""
        UPDATE reparaciones
        SET firma_salida = %s, firma_salida_por_id = %s, firma_salida_en = %s
        WHERE id = %s AND empresa_id = %s
    """, (firma_base64, usuario_id, now, reparacion_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    cambiar_estado_reparacion(empresa_id, reparacion_id, "terminado_taller")


def firmar_chofer_reparacion(empresa_id, reparacion_id, usuario_id, chofer_nombre, firma_base64):
    """Firma del CHOFER que recoge el equipo para llevarlo a la sucursal — deja
    constancia de quién se lo llevó y avanza el estado a 'en_traslado'. Solo
    aplica después de la firma de salida (el equipo ya tiene que estar listo
    para que alguien pase por él)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""
        UPDATE reparaciones
        SET chofer_nombre = %s, firma_chofer = %s, firma_chofer_por_id = %s, firma_chofer_en = %s
        WHERE id = %s AND empresa_id = %s
    """, (chofer_nombre, firma_base64, usuario_id, now, reparacion_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    cambiar_estado_reparacion(empresa_id, reparacion_id, "en_traslado")


def firmar_ingreso_reparacion(empresa_id, reparacion_id, usuario_id, firma_base64):
    """Firma del encargado de almacén que RECIBE el equipo en su sucursal — avanza el
    estado a 'listo_entrega'. La validación de que el usuario pertenezca a la sucursal
    correcta (mismo folio), y de que ya esté 'en_traslado', se hace en la capa de la
    API, antes de llamar esta función."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""
        UPDATE reparaciones
        SET firma_ingreso_sucursal = %s, firma_ingreso_por_id = %s, firma_ingreso_en = %s
        WHERE id = %s AND empresa_id = %s
    """, (firma_base64, usuario_id, now, reparacion_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    cambiar_estado_reparacion(empresa_id, reparacion_id, "listo_entrega")


def agregar_item_costo(reparacion_id, articulo, cantidad, codigo, costo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO reparacion_items_costo (reparacion_id, articulo, cantidad, codigo, costo) VALUES (%s, %s, %s, %s, %s)",
        (reparacion_id, articulo, cantidad, codigo, costo),
    )
    conn.commit()
    cur.close(); conn.close()


def obtener_reparacion_id_de_item_costo(item_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT reparacion_id FROM reparacion_items_costo WHERE id = %s", (item_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return row["reparacion_id"] if row else None


def eliminar_item_costo(item_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM reparacion_items_costo WHERE id = %s", (item_id,))
    conn.commit()
    cur.close(); conn.close()


def folios_reparacion_existentes(empresa_id):
    """Set de todos los folios ya usados en esta empresa — para detectar
    duplicados antes de importar un lote desde Excel."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT folio FROM reparaciones WHERE empresa_id = %s", (empresa_id,))
    folios = {r["folio"] for r in cur.fetchall()}
    cur.close(); conn.close()
    return folios


def importar_reparaciones_lote(empresa_id, filas, creado_por_id):
    """Inserta un lote de reparaciones históricas (ej. desde un Excel viejo)
    directo a la tabla, SIN crear ticket ni pedir firma — a diferencia de
    crear_reparacion(), pensada para reparaciones nuevas del día a día.
    Cada fila en `filas` es un dict con: folio, sucursal_id, cliente_nombre,
    cliente_telefono, equipo, marca, modelo, numero_serie, garantia,
    falla_reportada, diagnostico, folio_solicitud_traspaso, costo_paqueteria,
    autorizacion_precio, estado, fecha_recepcion, fecha_entrega,
    items_costo (lista de {articulo, costo}).
    Regresa (importadas, omitidas_duplicadas) — folios ya existentes se
    omiten en vez de tronar toda la importación."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    importadas = 0
    omitidas = []

    try:
        for fila in filas:
            cur.execute(
                "SELECT 1 FROM reparaciones WHERE empresa_id = %s AND folio = %s",
                (empresa_id, fila["folio"]),
            )
            if cur.fetchone():
                omitidas.append(fila["folio"])
                continue

            cur.execute(
                """INSERT INTO reparaciones
                   (empresa_id, folio, sucursal_id, cliente_nombre, cliente_telefono, equipo,
                    marca, modelo, numero_serie, garantia, falla_reportada, diagnostico,
                    folio_solicitud_traspaso, costo_paqueteria, autorizacion_precio,
                    estado, fecha_recepcion, fecha_entrega, creado_por_id, creado_en, actualizado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   RETURNING id""",
                (empresa_id, fila["folio"], fila.get("sucursal_id"), fila["cliente_nombre"],
                 fila.get("cliente_telefono"), fila.get("equipo"), fila.get("marca"), fila.get("modelo"),
                 fila.get("numero_serie"), bool(fila.get("garantia")), fila.get("falla_reportada"),
                 fila.get("diagnostico"), fila.get("folio_solicitud_traspaso"),
                 fila.get("costo_paqueteria", 0), fila.get("autorizacion_precio"),
                 fila.get("estado", "entregado"), fila.get("fecha_recepcion"), fila.get("fecha_entrega"),
                 creado_por_id, fila.get("fecha_recepcion") or now, now),
            )
            reparacion_id = cur.fetchone()["id"]

            for item in fila.get("items_costo", []):
                if item.get("costo"):
                    cur.execute(
                        "INSERT INTO reparacion_items_costo (reparacion_id, articulo, cantidad, costo) VALUES (%s, %s, 1, %s)",
                        (reparacion_id, item["articulo"], item["costo"]),
                    )
            importadas += 1

        conn.commit()
        return importadas, omitidas
    except Exception as e:
        conn.rollback()
        raise Exception(f"falló en el folio '{fila.get('folio', '?')}': {e}") from e
    finally:
        cur.close(); conn.close()


def agregar_evidencia_reparacion(reparacion_id, etapa, archivo_base64, archivo_nombre, subido_por_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "INSERT INTO reparacion_evidencias (reparacion_id, etapa, archivo_base64, archivo_nombre, subido_por_id, creado_en) VALUES (%s, %s, %s, %s, %s, %s)",
        (reparacion_id, etapa, archivo_base64, archivo_nombre, subido_por_id, now),
    )
    conn.commit()
    cur.close(); conn.close()


def agregar_actualizacion_reparacion(reparacion_id, autor_id, texto):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "INSERT INTO reparacion_actualizaciones (reparacion_id, autor_id, texto, creado_en) VALUES (%s, %s, %s, %s)",
        (reparacion_id, autor_id, texto, now),
    )
    cur.execute("UPDATE reparaciones SET actualizado_en = %s WHERE id = %s", (now, reparacion_id))
    conn.commit()
    cur.close(); conn.close()


def agregar_actualizacion_entrega(entrega_id, autor_id, texto):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "INSERT INTO entrega_actualizaciones (entrega_id, autor_id, texto, creado_en) VALUES (%s, %s, %s, %s)",
        (entrega_id, autor_id, texto, now),
    )
    cur.execute("UPDATE entregas SET actualizado_en = %s WHERE id = %s", (now, entrega_id))
    conn.commit()
    cur.close(); conn.close()



# ---- Borrado masivo (Administrar → Borrar datos) ----

def contar_registros_borrado_masivo(empresa_id, tabla_key, fecha_desde, fecha_hasta):
    info = TABLAS_BORRADO_MASIVO[tabla_key]
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"SELECT COUNT(*) AS n FROM {info['tabla']} WHERE empresa_id = %s AND {info['campo_fecha']} >= %s AND {info['campo_fecha']} <= %s",
        (empresa_id, f"{fecha_desde}T00:00:00", f"{fecha_hasta}T23:59:59"),
    )
    n = cur.fetchone()["n"]
    cur.close(); conn.close()
    return n


# ==================== RECURSOS HUMANOS (incidencias) ====================

def crear_incidencia_rh(empresa_id, usuario_id, tipo, fecha_inicio, fecha_fin=None, motivo=None, foto_base64=None, horas=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    # Si la persona tiene una sucursal asignada Y esa sucursal tiene a alguien
    # con el rol "encargado_sucursal", la incidencia primero espera SU firma de
    # aceptación. Si no hay nadie así (sucursal sin encargado, o la persona no
    # tiene sucursal), pasa directo a RH como antes — para que nunca se quede
    # atorada sin nadie que la pueda mover.
    cur.execute("SELECT sucursal_id FROM users WHERE id = %s", (usuario_id,))
    row = cur.fetchone()
    mi_sucursal_id = row["sucursal_id"] if row else None
    estado_inicial = "pendiente"
    if mi_sucursal_id:
        cur.execute(
            # Otra encargada, no la misma persona: lo de una encargada va a RH.
            "SELECT 1 AS x FROM users WHERE empresa_id = %s AND rol = 'encargado_sucursal' AND sucursal_id = %s AND activo = TRUE AND id <> %s LIMIT 1",
            (empresa_id, mi_sucursal_id, usuario_id),
        )
        if cur.fetchone():
            estado_inicial = "pendiente_encargado"
    cur.execute(
        """INSERT INTO incidencias_rh (empresa_id, usuario_id, tipo, fecha_inicio, fecha_fin, motivo, foto_base64,
                                        horas, estado, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, usuario_id, tipo, fecha_inicio, fecha_fin, motivo, foto_base64, horas, estado_inicial, now),
    )
    incidencia_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return incidencia_id


def crear_incidencia_rh_directa(empresa_id, usuario_objetivo_id, tipo, fecha_inicio, fecha_fin, motivo, horas, registrado_por_id):
    """Incidencia retroactiva que RH o el encargado de sucursal capturan
    directamente a nombre de un empleado (se le olvidó, se le robó o le
    falló el celular, etc.) — se salta el paso de que la persona la
    levante ella misma. Siempre nace 'pendiente'; quien llama a esta
    función decide después si la aprueba de inmediato (RH) o la deja
    esperando aprobación (encargado de sucursal)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO incidencias_rh (empresa_id, usuario_id, tipo, fecha_inicio, fecha_fin, motivo, horas,
                                        estado, creado_en, registrado_por_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, 'pendiente', %s, %s) RETURNING id""",
        (empresa_id, usuario_objetivo_id, tipo, fecha_inicio, fecha_fin, motivo, horas, now, registrado_por_id),
    )
    incidencia_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return incidencia_id


def aceptar_incidencia_encargado(empresa_id, incidencia_id, encargado_id, firma_base64):
    """La encargada de sucursal firma para ACEPTAR la incidencia de alguien de
    su sucursal -- esta es la decisión FINAL (ya no pasa por RH para que la
    apruebe de nuevo; RH solo la ve informativamente después). Regresa False
    si no estaba en el estado correcto (ya se adelantaron, o ya se resolvió)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    # Una incapacidad del IMSS NO se decide aquí: la encargada la autoriza y pasa a RH,
    # que es quien la aprueba y la registra en Microsip Nómina.
    cur.execute(
        """UPDATE incidencias_rh SET
               estado = CASE WHEN tipo = 'incapacidad' THEN 'pendiente' ELSE 'aprobada' END,
               firma_encargado_base64 = %s, firma_encargado_en = %s, firma_encargado_por_id = %s,
               encargado_autorizo_en = %s,
               resuelto_por_id = CASE WHEN tipo = 'incapacidad' THEN NULL ELSE %s END,
               resuelto_en = CASE WHEN tipo = 'incapacidad' THEN NULL ELSE %s END
           WHERE id = %s AND empresa_id = %s AND estado = 'pendiente_encargado'
           RETURNING estado""",
        (firma_base64, now, encargado_id, now, encargado_id, now, incidencia_id, empresa_id),
    )
    fila = cur.fetchone()
    conn.commit()
    cur.close(); conn.close()
    if fila and fila["estado"] == "aprobada":
        _aplicar_efectos_incidencia_aprobada(empresa_id, incidencia_id, encargado_id)
    return bool(fila)


def rechazar_incidencia_encargado(empresa_id, incidencia_id, encargado_id, motivo):
    """La encargada de sucursal RECHAZA la incidencia de alguien de su
    sucursal, con el motivo -- también es decisión FINAL, no pasa por RH.
    A diferencia de aceptar, no pide firma."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE incidencias_rh SET estado = 'rechazada', respuesta_admin = %s,
                                      resuelto_por_id = %s, resuelto_en = %s
           WHERE id = %s AND empresa_id = %s AND estado = 'pendiente_encargado'""",
        (motivo, encargado_id, now, incidencia_id, empresa_id),
    )
    filas = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return filas > 0


def listar_incidencias_pendientes_encargado(empresa_id, sucursal_id):
    """Incidencias de la sucursal de este encargado, esperando su firma."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT i.*, u.nombre_completo AS usuario_nombre, u.puesto AS usuario_puesto
        FROM incidencias_rh i
        JOIN users u ON u.id = i.usuario_id
        WHERE i.empresa_id = %s AND i.estado = 'pendiente_encargado' AND u.sucursal_id = %s
        ORDER BY i.creado_en ASC
    """, (empresa_id, sucursal_id))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def listar_incidencias_rh(empresa_id, usuario_id=None, estado=None):
    """usuario_id=None -> las ve todas (vista de administrador); si se manda, solo las de esa persona."""
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT i.*, u.nombre_completo AS usuario_nombre, u.puesto AS usuario_puesto,
               r.nombre_completo AS resuelto_por_nombre, g.nombre_completo AS registrado_por_nombre
        FROM incidencias_rh i
        JOIN users u ON u.id = i.usuario_id
        LEFT JOIN users r ON r.id = i.resuelto_por_id
        LEFT JOIN users g ON g.id = i.registrado_por_id
        WHERE i.empresa_id = %s
    """
    params = [empresa_id]
    if usuario_id:
        query += " AND i.usuario_id = %s"; params.append(usuario_id)
    if estado:
        query += " AND i.estado = %s"; params.append(estado)
    query += " ORDER BY i.creado_en DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_incidencia_rh(empresa_id, incidencia_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT i.*, u.nombre_completo AS usuario_nombre, u.puesto AS usuario_puesto, u.telefono_whatsapp AS usuario_telefono,
               r.nombre_completo AS resuelto_por_nombre, g.nombre_completo AS registrado_por_nombre
        FROM incidencias_rh i
        JOIN users u ON u.id = i.usuario_id
        LEFT JOIN users r ON r.id = i.resuelto_por_id
        LEFT JOIN users g ON g.id = i.registrado_por_id
        WHERE i.id = %s AND i.empresa_id = %s
    """, (incidencia_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def _aplicar_efectos_incidencia_aprobada(empresa_id, incidencia_id, resuelto_por_id):
    """Efectos que ya existían al APROBAR una incidencia tipo
    dia_libre_sin_goce (mueve horas) -- factorizado aparte para poder
    llamarlo tanto desde resolver_incidencia_rh (RH, cuando la persona no
    tiene encargada de sucursal asignada) como desde
    aceptar_incidencia_encargado (la encargada, que ahora decide directo
    sin pasar por RH)."""
    incidencia = obtener_incidencia_rh(empresa_id, incidencia_id)
    es_conversion_automatica = incidencia and incidencia.get("motivo") and incidencia["motivo"].startswith("Generado automáticamente")
    # Cualquier permiso POR HORAS aprobado (no solo el día sin goce) genera el
    # adeudo de esas horas -- David lo pidió así (19 oct 2026): antes un
    # permiso "Otro" por horas se aprobaba sin anotar nada y la encargada no
    # veía cuánto le debía su gente. Si la empresa cubre esas horas, RH lo
    # marca como "pagada" (ese estado no pasa por aquí).
    if incidencia and incidencia.get("horas") and float(incidencia["horas"]) > 0:
        if es_conversion_automatica:
            # Este NO es un permiso pedido de más — es la conversión de horas
            # que YA debía, que el propio empleado aceptó. Aquí se registra
            # como PAGO (para que baje su adeudo), nunca como un adeudo
            # nuevo — si no, se le duplicaría la deuda.
            registrar_movimiento_horas_rh(
                empresa_id, incidencia["usuario_id"], "pago", incidencia["horas"],
                notas=f"Día sin goce de sueldo #{incidencia_id} — aceptado por el empleado y autorizado.",
                incidencia_id=incidencia_id, registrado_por_id=resuelto_por_id,
            )
        else:
            # Un permiso SIN GOCE DE SUELDO normal, pedido por la persona — si
            # se pidió por horas, genera el adeudo correspondiente.
            registrar_movimiento_horas_rh(
                empresa_id, incidencia["usuario_id"], "debe", incidencia["horas"],
                notas=f"Generado automáticamente al aprobar la incidencia #{incidencia_id}",
                incidencia_id=incidencia_id, registrado_por_id=resuelto_por_id,
            )


def resolver_incidencia_rh(empresa_id, incidencia_id, admin_id, estado, respuesta_admin=None):
    """Esto lo usa RH -- con el cambio de que ahora decide la encargada de
    sucursal, en la práctica esto solo aplica de verdad cuando la persona NO
    tiene una encargada asignada (ahí la incidencia nace directo en
    'pendiente'). Si ya la decidió una encargada, esta incidencia nunca
    llega a 'pendiente', así que este UPDATE no encuentra nada que
    actualizar (filas = 0) y no pasa nada -- no hace falta bloquear nada
    aparte."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""
        UPDATE incidencias_rh
        SET estado = %s, respuesta_admin = %s, resuelto_por_id = %s, resuelto_en = %s
        WHERE id = %s AND empresa_id = %s AND estado IN ('pendiente', 'pendiente_encargado')
    """, (estado, respuesta_admin, admin_id, now, incidencia_id, empresa_id))
    filas = cur.rowcount
    conn.commit()
    cur.close(); conn.close()

    if filas > 0 and estado == "aprobada":
        _aplicar_efectos_incidencia_aprobada(empresa_id, incidencia_id, admin_id)
    return filas > 0


def registrar_movimiento_horas_rh(empresa_id, usuario_id, tipo, horas, notas=None, incidencia_id=None,
                                   registrado_por_id=None, estado="aprobado", fecha=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO horas_rh_movimientos (empresa_id, usuario_id, incidencia_id, tipo, horas, notas,
                                               registrado_por_id, creado_en, estado, fecha)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, usuario_id, incidencia_id, tipo, horas, notas, registrado_por_id, now, estado,
         fecha or now[:10]),
    )
    movimiento_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    # Antes, cada vez que se juntaban 8+ horas a deber sin pagar, se le
    # OFRECÍA al empleado convertirlas en un día sin goce de sueldo. David
    # pidió quitar esa oferta automática -- las horas ahora solo se
    # acumulan, sin generar ninguna propuesta.
    return movimiento_id


def _ofrecer_conversion_dia_sin_goce(empresa_id, usuario_id):
    """Si el saldo de horas a deber de esta persona llega a 8 o más, se le
    OFRECE convertirlo en un día sin goce de sueldo — queda en estado
    'propuesta_empleado' hasta que la persona responda que sí o que no.
    Si ya tiene una propuesta sin resolver, no se le manda otra encima."""
    saldo = saldo_horas_usuario(empresa_id, usuario_id)
    if saldo["saldo"] < 8:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT 1 AS x FROM incidencias_rh
        WHERE empresa_id = %s AND usuario_id = %s AND tipo = 'dia_libre_sin_goce'
              AND motivo LIKE 'Generado automáticamente%%'
              AND estado IN ('propuesta_empleado', 'pendiente_encargado', 'pendiente')
        LIMIT 1
    """, (empresa_id, usuario_id))
    ya_tiene_propuesta = cur.fetchone() is not None
    if ya_tiene_propuesta:
        cur.close(); conn.close()
        return
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO incidencias_rh (empresa_id, usuario_id, tipo, fecha_inicio, motivo, horas, estado, creado_en)
           VALUES (%s, %s, 'dia_libre_sin_goce', %s, %s, 8, 'propuesta_empleado', %s)""",
        (empresa_id, usuario_id, now[:10],
         "Generado automáticamente: se acumularon 8 horas a deber sin pagar.", now),
    )
    conn.commit()
    cur.close(); conn.close()


def responder_propuesta_dia_sin_goce(empresa_id, incidencia_id, usuario_id, acepta):
    """El empleado responde si acepta o no que sus 8 horas acumuladas se
    conviertan en un día sin goce de sueldo. Si acepta, pasa a que la
    encargada de su sucursal lo autorice (o directo a RH si no tiene
    encargada asignada) — si no acepta, queda rechazada y su deuda sigue
    tal cual, sin convertirse en nada."""
    incidencia = obtener_incidencia_rh(empresa_id, incidencia_id)
    if not incidencia or incidencia["usuario_id"] != usuario_id or incidencia["estado"] != "propuesta_empleado":
        return False
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    if not acepta:
        cur.execute(
            "UPDATE incidencias_rh SET estado = 'rechazada', respuesta_admin = %s, resuelto_en = %s WHERE id = %s",
            ("El empleado no aceptó convertir sus horas acumuladas en un día sin goce.", now, incidencia_id),
        )
        conn.commit()
        cur.close(); conn.close()
        return True
    cur.execute("SELECT sucursal_id FROM users WHERE id = %s", (usuario_id,))
    row = cur.fetchone()
    mi_sucursal_id = row["sucursal_id"] if row else None
    tiene_encargado = False
    if mi_sucursal_id:
        cur.execute(
            # Otra encargada, no la misma persona: lo de una encargada va a RH.
            "SELECT 1 AS x FROM users WHERE empresa_id = %s AND rol = 'encargado_sucursal' AND sucursal_id = %s AND activo = TRUE AND id <> %s LIMIT 1",
            (empresa_id, mi_sucursal_id, usuario_id),
        )
        tiene_encargado = cur.fetchone() is not None
    nuevo_estado = "pendiente_encargado" if tiene_encargado else "pendiente"
    cur.execute("UPDATE incidencias_rh SET estado = %s WHERE id = %s", (nuevo_estado, incidencia_id))
    conn.commit()
    cur.close(); conn.close()
    return True


def listar_propuestas_dia_sin_goce_pendientes(empresa_id, usuario_id):
    """Propuestas de conversión de horas que le tocan responder a esta
    persona (sí/no) — para mostrárselo en 'Mis incidencias' o 'Mis tareas'."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, horas, motivo, creado_en FROM incidencias_rh
        WHERE empresa_id = %s AND usuario_id = %s AND tipo = 'dia_libre_sin_goce'
              AND estado = 'propuesta_empleado'
        ORDER BY creado_en DESC
    """, (empresa_id, usuario_id))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def solicitar_pago_horas_empleado(empresa_id, usuario_id, fecha, horas, motivo):
    """El empleado registra que 'pagó' horas (ej. se quedó tiempo extra, o
    trabajó parte de su comida) — queda PENDIENTE hasta que el encargado de
    su sucursal lo autorice; no cuenta en su saldo todavía."""
    return registrar_movimiento_horas_rh(empresa_id, usuario_id, "pago", horas, notas=motivo,
                                          estado="pendiente", fecha=fecha)


def listar_pagos_horas_pendientes_encargado(empresa_id, sucursal_id):
    """Pagos de horas de la gente de esta sucursal, esperando la firma del
    encargado antes de que cuenten en el saldo de nadie."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT m.*, u.nombre_completo AS usuario_nombre, u.puesto AS usuario_puesto
        FROM horas_rh_movimientos m
        JOIN users u ON u.id = m.usuario_id
        WHERE m.empresa_id = %s AND m.estado = 'pendiente' AND m.tipo = 'pago' AND u.sucursal_id = %s
        ORDER BY m.creado_en ASC
    """, (empresa_id, sucursal_id))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def listar_pagos_horas_pendientes_todos(empresa_id):
    """Para RH / el administrador: todos los pagos de horas esperando autorización
    (también los de las propias encargadas y de quien no tiene encargada)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT m.*, u.nombre_completo AS usuario_nombre, u.puesto AS usuario_puesto, s.nombre AS sucursal_nombre
        FROM horas_rh_movimientos m
        JOIN users u ON u.id = m.usuario_id
        LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
        WHERE m.empresa_id = %s AND m.estado = 'pendiente' AND m.tipo = 'pago'
        ORDER BY m.creado_en ASC
    """, (empresa_id,))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def aprobar_pago_horas(empresa_id, movimiento_id, encargado_id, firma_base64):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE horas_rh_movimientos SET estado = 'aprobado', firma_aprobacion_base64 = %s,
                                             aprobado_por_id = %s, aprobado_en = %s
           WHERE id = %s AND empresa_id = %s AND estado = 'pendiente'""",
        (firma_base64, encargado_id, now, movimiento_id, empresa_id),
    )
    filas = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return filas > 0


def rechazar_pago_horas(empresa_id, movimiento_id, encargado_id, motivo=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE horas_rh_movimientos SET estado = 'rechazado', motivo_rechazo = %s,
                                             aprobado_por_id = %s, aprobado_en = %s
           WHERE id = %s AND empresa_id = %s AND estado = 'pendiente'""",
        (motivo, encargado_id, now, movimiento_id, empresa_id),
    )
    filas = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return filas > 0


def listar_movimientos_horas_rh(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT m.*, r.nombre_completo AS registrado_por_nombre, a.nombre_completo AS aprobado_por_nombre
        FROM horas_rh_movimientos m
        LEFT JOIN users r ON r.id = m.registrado_por_id
        LEFT JOIN users a ON a.id = m.aprobado_por_id
        WHERE m.empresa_id = %s AND m.usuario_id = %s
        ORDER BY m.creado_en DESC
    """, (empresa_id, usuario_id))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def eliminar_movimiento_horas_rh(empresa_id, movimiento_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM horas_rh_movimientos WHERE id = %s AND empresa_id = %s", (movimiento_id, empresa_id))
    filas = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return filas > 0


def obtener_movimiento_horas_rh(empresa_id, movimiento_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM horas_rh_movimientos WHERE id = %s AND empresa_id = %s", (movimiento_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def listar_saldos_horas_sucursal(empresa_id, sucursal_id):
    """Igual que listar_saldos_horas_todos, pero solo de la gente de una
    sucursal — para que el encargado sepa quién le debe horas."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT u.id AS usuario_id, u.nombre_completo, u.puesto,
               COALESCE(SUM(CASE WHEN m.tipo = 'debe' AND m.estado = 'aprobado' THEN m.horas ELSE 0 END), 0) AS debe_total,
               COALESCE(SUM(CASE WHEN m.tipo = 'pago' AND m.estado = 'aprobado' THEN m.horas ELSE 0 END), 0) AS pagado_total
        FROM users u
        LEFT JOIN horas_rh_movimientos m ON m.usuario_id = u.id
        -- El de almacén SÍ cuenta (sus permisos también los firma la encargada).
        WHERE u.empresa_id = %s AND u.sucursal_id = %s AND u.activo = TRUE AND u.rol NOT IN ('encargado_sucursal', 'master', 'estudiante')
        GROUP BY u.id, u.nombre_completo, u.puesto
        ORDER BY u.nombre_completo
    """, (empresa_id, sucursal_id))
    rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        r["saldo"] = max(0, round(r["debe_total"] - r["pagado_total"], 2))
    cur.close(); conn.close()
    return rows


def saldo_horas_usuario(empresa_id, usuario_id):
    """Cuántas horas debe (o ya pagó) un empleado en total — solo cuenta lo
    ya APROBADO; lo que sigue pendiente de firma del encargado no cuenta
    todavía en el saldo."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT COALESCE(SUM(horas), 0) AS total FROM horas_rh_movimientos WHERE empresa_id = %s AND usuario_id = %s AND tipo = 'debe' AND estado = 'aprobado'",
        (empresa_id, usuario_id),
    )
    debe_total = cur.fetchone()["total"]
    cur.execute(
        "SELECT COALESCE(SUM(horas), 0) AS total FROM horas_rh_movimientos WHERE empresa_id = %s AND usuario_id = %s AND tipo = 'pago' AND estado = 'aprobado'",
        (empresa_id, usuario_id),
    )
    pagado_total = cur.fetchone()["total"]
    cur.close(); conn.close()
    return {"debe_total": debe_total, "pagado_total": pagado_total, "saldo": max(0, round(debe_total - pagado_total, 2))}


def listar_saldos_horas_todos(empresa_id):
    """Resumen del saldo de horas de todos los empleados que tengan al menos un
    movimiento APROBADO — para la vista general del administrador."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT u.id AS usuario_id, u.nombre_completo, u.puesto, s.nombre AS sucursal_nombre,
               COALESCE(SUM(CASE WHEN m.tipo = 'debe' AND m.estado = 'aprobado' THEN m.horas ELSE 0 END), 0) AS debe_total,
               COALESCE(SUM(CASE WHEN m.tipo = 'pago' AND m.estado = 'aprobado' THEN m.horas ELSE 0 END), 0) AS pagado_total
        FROM users u
        JOIN horas_rh_movimientos m ON m.usuario_id = u.id
        LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
        WHERE u.empresa_id = %s
        GROUP BY u.id, u.nombre_completo, u.puesto, s.nombre
        ORDER BY u.nombre_completo
    """, (empresa_id,))
    rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        r["saldo"] = max(0, round(r["debe_total"] - r["pagado_total"], 2))
    cur.close(); conn.close()
    return rows


def eliminar_incidencia_rh(empresa_id, incidencia_id, usuario_id, es_admin, es_encargado_de_esa_persona=False):
    """Un empleado solo puede borrar su propia incidencia mientras siga
    pendiente; el admin puede borrar cualquiera; y la encargada de sucursal
    puede borrar (por si se equivocaron) cualquiera de su gente MIENTRAS
    siga esperando su firma — una vez que ya pasó a RH, ya no es su decisión."""
    conn = get_connection()
    cur = conn.cursor()
    if es_admin:
        cur.execute("DELETE FROM incidencias_rh WHERE id = %s AND empresa_id = %s", (incidencia_id, empresa_id))
    elif es_encargado_de_esa_persona:
        cur.execute(
            "DELETE FROM incidencias_rh WHERE id = %s AND empresa_id = %s AND estado = 'pendiente_encargado'",
            (incidencia_id, empresa_id),
        )
    else:
        cur.execute(
            "DELETE FROM incidencias_rh WHERE id = %s AND empresa_id = %s AND usuario_id = %s AND estado = 'pendiente'",
            (incidencia_id, empresa_id, usuario_id),
        )
    filas = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return filas > 0


def guardar_datos_incapacidad_rh(empresa_id, incidencia_id, datos):
    """Folio, días, ramo, tipo de riesgo, secuela y control de una incapacidad del IMSS."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE incidencias_rh SET incap_folio = %s, incap_dias = %s, incap_ramo = %s,
                          incap_tipo_riesgo = %s, incap_secuela = %s, incap_control = %s
                   WHERE id = %s AND empresa_id = %s""",
                (datos.get("folio"), datos.get("dias"), datos.get("ramo"), datos.get("tipo_riesgo"),
                 datos.get("secuela"), datos.get("control"), incidencia_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def guardar_foto_incidencia_rh(empresa_id, incidencia_id, foto_base64):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE incidencias_rh SET foto_base64 = %s WHERE id = %s AND empresa_id = %s",
                (foto_base64, incidencia_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def marcar_incapacidad_microsip(empresa_id, incidencia_id, microsip_id, base, error=None):
    """Guarda en qué registro de Microsip quedó la incapacidad (o el error para reintentar)."""
    conn = get_connection()
    cur = conn.cursor()
    if error:
        cur.execute("UPDATE incidencias_rh SET microsip_error = %s WHERE id = %s AND empresa_id = %s",
                    (str(error)[:500], incidencia_id, empresa_id))
    else:
        cur.execute("""UPDATE incidencias_rh SET microsip_incap_id = %s, microsip_base = %s, microsip_error = NULL
                       WHERE id = %s AND empresa_id = %s""", (microsip_id, base, incidencia_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def guardar_config_incapacidades_microsip(empresa_id, codigos):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET rh_incap_codigos_json = %s WHERE id = %s",
                (json.dumps(codigos or {}, ensure_ascii=False) if codigos else None, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def editar_incidencia_rh(empresa_id, incidencia_id, tipo=None, fecha_inicio=None, fecha_fin=None, motivo=None, horas=None):
    """Para que la encargada (o el administrador) puedan corregir una
    incidencia que se capturó mal — solo mientras siga esperando su firma
    (o, para el admin, en cualquier momento). El endpoint de arriba decide
    quién tiene permiso; esta función solo aplica el cambio."""
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if tipo is not None:
        campos.append("tipo = %s"); valores.append(tipo)
    if fecha_inicio is not None:
        campos.append("fecha_inicio = %s"); valores.append(fecha_inicio)
    if fecha_fin is not None:
        campos.append("fecha_fin = %s"); valores.append(fecha_fin if fecha_fin else None)
    if motivo is not None:
        campos.append("motivo = %s"); valores.append(motivo)
    if horas is not None:
        campos.append("horas = %s"); valores.append(horas if horas > 0 else None)
    if not campos:
        cur.close(); conn.close()
        return obtener_incidencia_rh(empresa_id, incidencia_id)
    valores += [incidencia_id, empresa_id]
    cur.execute(f"UPDATE incidencias_rh SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
    conn.commit()
    cur.close(); conn.close()
    return obtener_incidencia_rh(empresa_id, incidencia_id)


def agregar_actualizacion_curso(curso_id, autor_id, texto):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "INSERT INTO curso_bitacora (curso_id, autor_id, texto, creado_en) VALUES (%s, %s, %s, %s)",
        (curso_id, autor_id, texto, now),
    )
    conn.commit()
    cur.close(); conn.close()


def crear_curso_rh(empresa_id, nombre, descripcion, puesto_objetivo, dias_duracion, fecha_limite, creado_por_id):
    """Crea el curso y, si se indicó un puesto_objetivo, agrega automáticamente
    como participantes a todas las personas ACTIVAS que ya tengan ese mismo
    puesto capturado en su perfil (Administrar → Usuarios)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    puesto_limpio = (puesto_objetivo or "").strip() or None
    cur.execute(
        """INSERT INTO cursos_rh (empresa_id, nombre, descripcion, puesto_objetivo, dias_duracion, fecha_limite,
                                   creado_por_id, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, nombre.strip(), (descripcion or "").strip() or None, puesto_limpio, dias_duracion,
         fecha_limite, creado_por_id, now, now),
    )
    curso_id = cur.fetchone()["id"]

    cur.execute(
        "INSERT INTO curso_bitacora (curso_id, autor_id, texto, creado_en) VALUES (%s, %s, %s, %s)",
        (curso_id, creado_por_id, "Se creó el curso.", now),
    )

    if puesto_limpio:
        cur.execute(
            "SELECT id, nombre_completo FROM users WHERE empresa_id = %s AND activo = TRUE AND TRIM(LOWER(puesto)) = TRIM(LOWER(%s))",
            (empresa_id, puesto_limpio),
        )
        agregados = cur.fetchall()
        for row in agregados:
            cur.execute(
                """INSERT INTO curso_participantes (curso_id, usuario_id, agregado_automaticamente, agregado_en)
                   VALUES (%s, %s, TRUE, %s) ON CONFLICT DO NOTHING""",
                (curso_id, row["id"], now),
            )
        if agregados:
            nombres = ", ".join(r["nombre_completo"] for r in agregados)
            cur.execute(
                "INSERT INTO curso_bitacora (curso_id, autor_id, texto, creado_en) VALUES (%s, %s, %s, %s)",
                (curso_id, creado_por_id, f"Se asignó automáticamente por el puesto '{puesto_limpio}' a: {nombres}.", now),
            )
    conn.commit()
    cur.close(); conn.close()
    return curso_id


def listar_cursos_rh(empresa_id):
    """Para el administrador: todos los cursos de la empresa, con el conteo
    de participantes y cuántos ya lo completaron."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT c.id, c.nombre, c.descripcion, c.puesto_objetivo, c.dias_duracion, c.fecha_limite, c.creado_en,
               uc.nombre_completo AS creado_por_nombre,
               COUNT(DISTINCT cp.usuario_id) AS total_participantes,
               COUNT(DISTINCT cf.usuario_id) AS total_completados
        FROM cursos_rh c
        JOIN users uc ON uc.id = c.creado_por_id
        LEFT JOIN curso_participantes cp ON cp.curso_id = c.id
        LEFT JOIN curso_firmas cf ON cf.curso_id = c.id AND cf.usuario_id = cp.usuario_id
        WHERE c.empresa_id = %s
        GROUP BY c.id, uc.nombre_completo
        ORDER BY c.creado_en DESC
    """, (empresa_id,))
    return [dict(r) for r in cur.fetchall()]


def obtener_curso_rh(empresa_id, curso_id):
    """Detalle completo de un curso: datos generales + la lista de
    participantes con su estatus de firma (completado o pendiente) + su
    bitácora completa de movimientos."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT c.*, uc.nombre_completo AS creado_por_nombre
        FROM cursos_rh c JOIN users uc ON uc.id = c.creado_por_id
        WHERE c.id = %s AND c.empresa_id = %s
    """, (curso_id, empresa_id))
    curso = cur.fetchone()
    if not curso:
        cur.close(); conn.close()
        return None
    curso = dict(curso)

    cur.execute("""
        SELECT u.id AS usuario_id, u.nombre_completo, u.puesto, cp.agregado_automaticamente, cp.agregado_en,
               cf.completado_en, cf.firma_base64, cf.evidencia_base64, cf.evidencia_nombre
        FROM curso_participantes cp
        JOIN users u ON u.id = cp.usuario_id
        LEFT JOIN curso_firmas cf ON cf.curso_id = cp.curso_id AND cf.usuario_id = cp.usuario_id
        WHERE cp.curso_id = %s
        ORDER BY u.nombre_completo
    """, (curso_id,))
    curso["participantes"] = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT cb.texto, cb.creado_en, ua.nombre_completo AS autor_nombre
        FROM curso_bitacora cb
        LEFT JOIN users ua ON ua.id = cb.autor_id
        WHERE cb.curso_id = %s
        ORDER BY cb.creado_en ASC
    """, (curso_id,))
    curso["bitacora"] = [dict(r) for r in cur.fetchall()]

    cur.close(); conn.close()
    return curso


def agregar_participante_curso(curso_id, usuario_id, autor_id=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO curso_participantes (curso_id, usuario_id, agregado_automaticamente, agregado_en)
           VALUES (%s, %s, FALSE, %s) ON CONFLICT DO NOTHING""",
        (curso_id, usuario_id, now),
    )
    cur.execute("SELECT nombre_completo FROM users WHERE id = %s", (usuario_id,))
    persona = cur.fetchone()
    nombre_persona = persona["nombre_completo"] if persona else "alguien"
    cur.execute(
        "INSERT INTO curso_bitacora (curso_id, autor_id, texto, creado_en) VALUES (%s, %s, %s, %s)",
        (curso_id, autor_id, f"Se agregó a {nombre_persona} al curso.", now),
    )
    conn.commit()
    cur.close(); conn.close()


def quitar_participante_curso(curso_id, usuario_id, autor_id=None):
    """No deja quitar a alguien que YA completó el curso — eso es historial,
    no se borra. Regresa False en ese caso para que la API avise por qué."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 AS x FROM curso_firmas WHERE curso_id = %s AND usuario_id = %s", (curso_id, usuario_id))
    if cur.fetchone():
        cur.close(); conn.close()
        return False
    cur.execute("SELECT nombre_completo FROM users WHERE id = %s", (usuario_id,))
    persona = cur.fetchone()
    nombre_persona = persona["nombre_completo"] if persona else "alguien"
    cur.execute("DELETE FROM curso_participantes WHERE curso_id = %s AND usuario_id = %s", (curso_id, usuario_id))
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "INSERT INTO curso_bitacora (curso_id, autor_id, texto, creado_en) VALUES (%s, %s, %s, %s)",
        (curso_id, autor_id, f"Se quitó a {nombre_persona} del curso.", now),
    )
    conn.commit()
    cur.close(); conn.close()
    return True


def firmar_curso_rh(curso_id, usuario_id, firma_base64, evidencia_base64, evidencia_nombre):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("SELECT 1 AS x FROM curso_firmas WHERE curso_id = %s AND usuario_id = %s", (curso_id, usuario_id))
    ya_existia = bool(cur.fetchone())
    cur.execute(
        """INSERT INTO curso_firmas (curso_id, usuario_id, firma_base64, completado_en, evidencia_base64, evidencia_nombre)
           VALUES (%s, %s, %s, %s, %s, %s)
           ON CONFLICT (curso_id, usuario_id) DO UPDATE
           SET firma_base64 = %s, completado_en = %s, evidencia_base64 = %s, evidencia_nombre = %s""",
        (curso_id, usuario_id, firma_base64, now, evidencia_base64, evidencia_nombre,
         firma_base64, now, evidencia_base64, evidencia_nombre),
    )
    cur.execute("SELECT nombre_completo FROM users WHERE id = %s", (usuario_id,))
    persona = cur.fetchone()
    nombre_persona = persona["nombre_completo"] if persona else "alguien"
    texto = f"{nombre_persona} corrigió su firma/evidencia del curso." if ya_existia else f"{nombre_persona} completó el curso y adjuntó su evidencia."
    cur.execute(
        "INSERT INTO curso_bitacora (curso_id, autor_id, texto, creado_en) VALUES (%s, %s, %s, %s)",
        (curso_id, usuario_id, texto, now),
    )
    conn.commit()
    cur.close(); conn.close()


def es_participante_curso(curso_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 AS x FROM curso_participantes WHERE curso_id = %s AND usuario_id = %s", (curso_id, usuario_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return bool(row)


def listar_cursos_usuario(empresa_id, usuario_id):
    """Para 'Mis cursos': los cursos asignados a esta persona, con su propio
    estatus (completado o pendiente) — es lo mismo que se usa para el
    historial que revisa RH, nada más que aquí se filtra a un solo usuario."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT c.id AS curso_id, c.nombre, c.descripcion, c.puesto_objetivo, c.creado_en,
               cf.completado_en, cf.firma_base64
        FROM curso_participantes cp
        JOIN cursos_rh c ON c.id = cp.curso_id
        LEFT JOIN curso_firmas cf ON cf.curso_id = cp.curso_id AND cf.usuario_id = cp.usuario_id
        WHERE c.empresa_id = %s AND cp.usuario_id = %s
        ORDER BY (cf.completado_en IS NOT NULL), c.creado_en DESC
    """, (empresa_id, usuario_id))
    return [dict(r) for r in cur.fetchall()]


def eliminar_curso_rh(empresa_id, curso_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM cursos_rh WHERE id = %s AND empresa_id = %s", (curso_id, empresa_id))
    filas = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return filas > 0


def borrar_masivo(empresa_id, tabla_key, fecha_desde, fecha_hasta):
    """Borra por lote los registros de una tabla dentro de un rango de fechas.
    Antes de borrar tickets, desvincula (no borra) las reparaciones/mantenimientos
    que apuntaban a ellos, para no dejar nada roto. Al borrar reparaciones o
    mantenimientos, sí borra su ticket vinculado (se creó solo para eso)."""
    info = TABLAS_BORRADO_MASIVO[tabla_key]
    desde, hasta = f"{fecha_desde}T00:00:00", f"{fecha_hasta}T23:59:59"

    conn = get_connection()
    cur = conn.cursor()

    eliminados = None

    if tabla_key == "tickets":
        cur.execute(
            """UPDATE reparaciones SET ticket_id = NULL WHERE empresa_id = %s AND ticket_id IN
               (SELECT id FROM tickets WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s)""",
            (empresa_id, empresa_id, desde, hasta),
        )
        cur.execute(
            """UPDATE mantenimientos SET ticket_id = NULL WHERE empresa_id = %s AND ticket_id IN
               (SELECT id FROM tickets WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s)""",
            (empresa_id, empresa_id, desde, hasta),
        )
        cur.execute("DELETE FROM tickets WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s", (empresa_id, desde, hasta))
        eliminados = cur.rowcount
    elif tabla_key == "reparaciones":
        # Hay que capturar los ticket_id ANTES de borrar las reparaciones (si no, ya no
        # se podrían consultar), y borrar esos tickets DESPUÉS de borrar las reparaciones
        # que los referencian — si no, la base rechaza el borrado por integridad referencial.
        cur.execute(
            "SELECT ticket_id FROM reparaciones WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s AND ticket_id IS NOT NULL",
            (empresa_id, desde, hasta),
        )
        ticket_ids = [r["ticket_id"] for r in cur.fetchall()]
        cur.execute("DELETE FROM reparaciones WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s", (empresa_id, desde, hasta))
        eliminados = cur.rowcount  # se guarda ANTES de borrar los tickets, para reportar reparaciones, no tickets
        if ticket_ids:
            marcador = ",".join(["%s"] * len(ticket_ids))
            cur.execute(f"DELETE FROM tickets WHERE empresa_id = %s AND id IN ({marcador})", [empresa_id] + ticket_ids)
    elif tabla_key == "mantenimientos":
        cur.execute(
            "SELECT ticket_id FROM mantenimientos WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s AND ticket_id IS NOT NULL",
            (empresa_id, desde, hasta),
        )
        ticket_ids = [r["ticket_id"] for r in cur.fetchall()]
        cur.execute("DELETE FROM mantenimientos WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s", (empresa_id, desde, hasta))
        eliminados = cur.rowcount
        if ticket_ids:
            marcador = ",".join(["%s"] * len(ticket_ids))
            cur.execute(f"DELETE FROM tickets WHERE empresa_id = %s AND id IN ({marcador})", [empresa_id] + ticket_ids)
    elif tabla_key == "articulos_compra":
        # Los pedidos históricos que apuntaban a estos artículos se quedan (no se
        # borran), solo se desvinculan — si no, la base rechazaría el borrado por
        # integridad referencial. El pedido conserva su cantidad/notas, solo pierde
        # el nombre del artículo (ya no se puede reconstruir si el catálogo se borró).
        cur.execute(
            """UPDATE pedidos_compra SET articulo_id = NULL WHERE articulo_id IN
               (SELECT id FROM articulos_compra WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s)""",
            (empresa_id, desde, hasta),
        )
        cur.execute("DELETE FROM articulos_compra WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s", (empresa_id, desde, hasta))
        eliminados = cur.rowcount
    elif tabla_key == "incidencias_rh":
        # Las incidencias que ya se aprobaron pueden tener un movimiento en el
        # libro de horas apuntando a ellas (ej. un día libre sin goce ya
        # autorizado) — hay que desvincular ese movimiento primero (sin
        # borrarlo, es el registro de horas de la persona) o la base rechaza
        # el borrado por integridad referencial.
        cur.execute(
            """UPDATE horas_rh_movimientos SET incidencia_id = NULL WHERE incidencia_id IN
               (SELECT id FROM incidencias_rh WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s)""",
            (empresa_id, desde, hasta),
        )
        cur.execute("DELETE FROM incidencias_rh WHERE empresa_id = %s AND creado_en >= %s AND creado_en <= %s", (empresa_id, desde, hasta))
        eliminados = cur.rowcount
    else:
        cur.execute(
            f"DELETE FROM {info['tabla']} WHERE empresa_id = %s AND {info['campo_fecha']} >= %s AND {info['campo_fecha']} <= %s",
            (empresa_id, desde, hasta),
        )
        eliminados = cur.rowcount

    conn.commit()
    cur.close(); conn.close()
    if tabla_key == "horas_rh_movimientos":
        corregir_horas_negativas()  # borrar adeudos viejos no debe dejar saldos negativos
    return eliminados


# ---- Eliminar un ticket o una reparación individual (por error al crearlos) ----

def eliminar_ticket(empresa_id, ticket_id):
    conn = get_connection()
    cur = conn.cursor()
    # Antes de borrar, desvincular (no borrar) cualquier reparación/mantenimiento
    # que lo tuviera como su ticket vinculado.
    cur.execute("UPDATE reparaciones SET ticket_id = NULL WHERE empresa_id = %s AND ticket_id = %s", (empresa_id, ticket_id))
    cur.execute("UPDATE mantenimientos SET ticket_id = NULL WHERE empresa_id = %s AND ticket_id = %s", (empresa_id, ticket_id))
    cur.execute("DELETE FROM tickets WHERE id = %s AND empresa_id = %s", (ticket_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


def eliminar_reparacion(empresa_id, reparacion_id):
    """Borra la reparación y, si tenía uno, también su ticket vinculado (se creó solo para eso)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT ticket_id FROM reparaciones WHERE id = %s AND empresa_id = %s", (reparacion_id, empresa_id))
    fila = cur.fetchone()
    if not fila:
        cur.close(); conn.close()
        return False
    ticket_id = fila["ticket_id"]
    cur.execute("DELETE FROM reparaciones WHERE id = %s AND empresa_id = %s", (reparacion_id, empresa_id))
    if ticket_id:
        cur.execute("DELETE FROM tickets WHERE id = %s AND empresa_id = %s", (ticket_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    return True


# =============================================================================
# LABORATORIO (fabricación de coronas, implantes, etc. para doctores y
# estudiantes — mismo patrón que Reparaciones, comparte sus sucursales)
# =============================================================================

def _next_folio_laboratorio(cur, empresa_id, sucursal):
    """Igual que _next_folio_reparacion, pero con su propio consecutivo —
    para que un folio de laboratorio nunca se confunda con uno de
    reparación aunque sean de la misma sucursal (ej. 'SUC1-LAB-7')."""
    prefijo = f"{sucursal['prefijo']}-LAB-"
    cur.execute("SELECT folio FROM trabajos_laboratorio WHERE empresa_id = %s AND sucursal_id = %s",
                (empresa_id, sucursal["id"]))
    maximo = 0
    for row in cur.fetchall():
        folio = row["folio"] or ""
        if folio.startswith(prefijo):
            try:
                maximo = max(maximo, int(folio[len(prefijo):]))
            except (ValueError, TypeError):
                continue
    return f"{prefijo}{maximo + 1}"


def _trabajo_laboratorio_query_base():
    return """
        SELECT l.*, s.nombre AS sucursal_nombre, s.prefijo AS sucursal_prefijo,
               uc.nombre_completo AS creado_por_nombre, uc.username AS matricula, uc.rol AS creado_por_rol,
               uc.telefono_whatsapp AS creado_por_telefono,
               ucan.nombre_completo AS cancelado_por_nombre,
               uel.nombre_completo AS entro_laboratorio_por_nombre,
               urs.nombre_completo AS recibido_sucursal_por_nombre,
               uent.nombre_completo AS entregado_por_nombre,
               sd.nombre AS destino_sucursal_nombre
        FROM trabajos_laboratorio l
        LEFT JOIN sucursales_reparacion s ON s.id = l.sucursal_id
        LEFT JOIN sucursales_reparacion sd ON sd.id = l.destino_sucursal_id
        LEFT JOIN users uel ON uel.id = l.entro_laboratorio_por_id
        LEFT JOIN users urs ON urs.id = l.recibido_sucursal_por_id
        LEFT JOIN users uent ON uent.id = l.entregado_por_id
        LEFT JOIN users ucan ON ucan.id = l.cancelado_por_id
        JOIN users uc ON uc.id = l.creado_por_id
    """


def _enriquecer_trabajo_laboratorio(cur, trabajo):
    cur.execute("SELECT * FROM laboratorio_piezas WHERE trabajo_id = %s ORDER BY id", (trabajo["id"],))
    piezas = [dict(r) for r in cur.fetchall()]
    trabajo["piezas"] = piezas
    trabajo["costo_total"] = round(sum(p["costo"] for p in piezas), 2)

    cur.execute("SELECT * FROM laboratorio_pago_metodos WHERE trabajo_id = %s ORDER BY id", (trabajo["id"],))
    metodos_pago = [dict(r) for r in cur.fetchall()]
    trabajo["pago_metodos"] = metodos_pago
    trabajo["pago_monto_total"] = round(sum(float(m["monto"]) for m in metodos_pago), 2)

    cur.execute("SELECT * FROM laboratorio_pagos_reportados WHERE trabajo_id = %s ORDER BY id DESC", (trabajo["id"],))
    trabajo["pagos_reportados"] = [dict(r) for r in cur.fetchall()]

    cur.execute("""SELECT id, nombre_archivo, tamano_bytes, subido_en, liberado FROM laboratorio_escaneos
                   WHERE trabajo_id = %s ORDER BY id""", (trabajo["id"],))
    trabajo["escaneos"] = [dict(r) for r in cur.fetchall()]

    # Dónde se entrega: escuela, la sucursal elegida al enviarlo, o (si
    # nunca se eligió) la sucursal donde se dio de alta.
    if trabajo.get("destino_tipo") == "escuela":
        trabajo["entrega_sucursal_id"] = None
        trabajo["destino_texto"] = "la escuela"
    else:
        trabajo["entrega_sucursal_id"] = trabajo.get("destino_sucursal_id") or trabajo.get("sucursal_id")
        nombre = trabajo.get("destino_sucursal_nombre") if trabajo.get("destino_sucursal_id") else trabajo.get("sucursal_nombre")
        trabajo["destino_texto"] = f"sucursal {nombre}" if nombre else "la sucursal"

    if trabajo.get("fecha_recepcion") and trabajo["estado"] not in ("entregado", "cancelado"):
        try:
            trabajo["dias_transcurridos"] = (ahora() - datetime.fromisoformat(trabajo["fecha_recepcion"])).days
        except (ValueError, TypeError):
            trabajo["dias_transcurridos"] = None
    else:
        trabajo["dias_transcurridos"] = None
    return trabajo


def obtener_o_crear_codigo_estudiantes_laboratorio(empresa_id):
    """Igual que el código de Turnos -- el link de registro de estudiantes de
    cada empresa se genera la primera vez que se pide y de ahí siempre es el
    mismo (para no invalidar el que ya esté compartido con la escuela)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT codigo_estudiantes_laboratorio FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    if row and row["codigo_estudiantes_laboratorio"]:
        cur.close(); conn.close()
        return row["codigo_estudiantes_laboratorio"]
    codigo = secrets.token_urlsafe(16)
    cur.execute("UPDATE empresas SET codigo_estudiantes_laboratorio = %s WHERE id = %s", (codigo, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    return codigo


def regenerar_codigo_estudiantes_laboratorio(empresa_id):
    """Por si el link se compartió sin querer -- invalida el viejo."""
    codigo = secrets.token_urlsafe(16)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET codigo_estudiantes_laboratorio = %s WHERE id = %s", (codigo, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    return codigo


def obtener_empresa_por_codigo_estudiantes_laboratorio(codigo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM empresas WHERE codigo_estudiantes_laboratorio = %s AND activo = TRUE", (codigo,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def registrar_estudiante_laboratorio(empresa_id, matricula, password, nombre_completo, telefono, email=None):
    """Alta pública (sin admin de por medio) de un estudiante -- su usuario
    de login ES su matrícula, para que la cuenta quede ligada a una
    identificación real de la escuela."""
    nuevo_id = crear_usuario(empresa_id, matricula, password, nombre_completo, "estudiante", telefono_whatsapp=telefono)
    if email:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("UPDATE users SET email = %s WHERE username = %s AND empresa_id = %s", (email, matricula, empresa_id))
        conn.commit()
        cur.close(); conn.close()
    return nuevo_id


def eliminar_cuenta_estudiante_laboratorio(empresa_id, usuario_id):
    """El estudiante borra su propia cuenta desde la app (lo exigen Apple y
    Google). Se borran su acceso y sus datos personales -- nombre, correo,
    teléfono, token de notificaciones y las fotos de comprobantes que subió --
    y se libera su matrícula. Se conservan los trabajos, pagos y facturas
    (sin datos de contacto) porque la ley fiscal pide guardarlos 5 años.
    Ver frontend/eliminar_cuenta.html."""
    conn = get_connection()
    cur = conn.cursor()
    sello = ahora().strftime("%Y%m%d%H%M%S")
    cur.execute(
        """UPDATE users SET activo = FALSE, username = %s, password_hash = %s,
                            nombre_completo = 'Estudiante (cuenta eliminada)', telefono_whatsapp = NULL,
                            email = NULL, fcm_token = NULL
           WHERE id = %s AND empresa_id = %s AND rol = 'estudiante'""",
        (f"eliminado-{usuario_id}-{sello}", auth.hash_password(secrets.token_urlsafe(32)), usuario_id, empresa_id),
    )
    n = cur.rowcount
    if n:
        cur.execute("UPDATE laboratorio_pagos_reportados SET comprobante_base64 = '' WHERE reportado_por_id = %s", (usuario_id,))
    conn.commit()
    cur.close(); conn.close()
    return n > 0


# ---- Base de estudiantes (Administrar → Portal de estudiantes) ----

_COLUMNAS_ESTUDIANTE = """u.id, u.username AS matricula, u.nombre_completo, u.telefono_whatsapp AS telefono, u.email,
                          u.activo, u.vigencia_hasta, u.microsip_cliente_id, u.creado_en,
                          (u.fcm_token IS NOT NULL) AS tiene_app"""


def _estado_vigencia(vigencia_hasta):
    """('sin_vigencia'|'vigente'|'por_vencer'|'vencida', días restantes)."""
    if not vigencia_hasta:
        return "sin_vigencia", None
    hoy = ahora().date()
    dias = (vigencia_hasta - hoy).days
    if dias < 0:
        return "vencida", dias
    if dias <= 7:
        return "por_vencer", dias
    return "vigente", dias


def _fila_estudiante(row):
    e = dict(row)
    e["vigencia_estado"], e["vigencia_dias"] = _estado_vigencia(e.get("vigencia_hasta"))
    e["vigencia_hasta"] = e["vigencia_hasta"].isoformat() if e.get("vigencia_hasta") else None
    return e


def listar_estudiantes_laboratorio(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"""SELECT {_COLUMNAS_ESTUDIANTE},
                           (SELECT COUNT(*) FROM trabajos_laboratorio t WHERE t.creado_por_id = u.id) AS trabajos
                    FROM users u WHERE u.empresa_id = %s AND u.rol = 'estudiante'
                    ORDER BY u.creado_en DESC NULLS LAST, u.id DESC""", (empresa_id,))
    filas = [_fila_estudiante(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def obtener_estudiante_laboratorio(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"""SELECT {_COLUMNAS_ESTUDIANTE},
                           (SELECT COUNT(*) FROM trabajos_laboratorio t WHERE t.creado_por_id = u.id) AS trabajos
                    FROM users u WHERE u.empresa_id = %s AND u.id = %s AND u.rol = 'estudiante'""",
                (empresa_id, usuario_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return _fila_estudiante(row) if row else None


def actualizar_estudiante_laboratorio(empresa_id, usuario_id, cambios):
    """cambios: matricula, nombre_completo, telefono, email, password, activo,
    vigencia_hasta (date o None), microsip_cliente_id."""
    mapa = {"matricula": "username", "nombre_completo": "nombre_completo", "telefono": "telefono_whatsapp",
            "email": "email", "activo": "activo", "vigencia_hasta": "vigencia_hasta",
            "microsip_cliente_id": "microsip_cliente_id"}
    campos, valores = [], []
    for k, col in mapa.items():
        if k in cambios:
            campos.append(f"{col} = %s"); valores.append(cambios[k])
    if cambios.get("password"):
        campos.append("password_hash = %s"); valores.append(auth.hash_password(cambios["password"]))
    if "vigencia_hasta" in cambios:
        # Vigencia nueva: los avisos se vuelven a mandar para la nueva fecha.
        campos += ["vigencia_aviso_7 = NULL", "vigencia_aviso_0 = NULL"]
    if not campos:
        return obtener_estudiante_laboratorio(empresa_id, usuario_id)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"UPDATE users SET {', '.join(campos)} WHERE empresa_id = %s AND id = %s AND rol = 'estudiante'",
                valores + [empresa_id, usuario_id])
    conn.commit()
    cur.close(); conn.close()
    return obtener_estudiante_laboratorio(empresa_id, usuario_id)


def borrar_estudiante_laboratorio(empresa_id, usuario_id):
    """False si tiene trabajos (esos se conservan; mejor bloquearlo)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) AS n FROM trabajos_laboratorio WHERE creado_por_id = %s", (usuario_id,))
    if cur.fetchone()["n"]:
        cur.close(); conn.close()
        return False
    cur.execute("DELETE FROM users WHERE empresa_id = %s AND id = %s AND rol = 'estudiante'", (empresa_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()
    return True


# ---- Limpiar laboratorio (Administrar → Portal de estudiantes) ----
# Para arrancar en limpio: borra los pedidos/trabajos de laboratorio de la
# empresa (con piezas, fotos, avances, pagos, diseños y escaneos, que se van
# en cascada) y/o a todos los estudiantes. NO toca precios, catálogos,
# solicitantes, el enlace de registro ni la configuración de Microsip.

_TABLAS_HIJAS_LAB = ["laboratorio_piezas", "laboratorio_evidencias", "laboratorio_actualizaciones",
                     "laboratorio_pagos_reportados", "laboratorio_disenos", "laboratorio_escaneos",
                     "laboratorio_pago_metodos"]


def resumen_limpieza_laboratorio(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) AS n FROM trabajos_laboratorio WHERE empresa_id = %s", (empresa_id,))
    datos = {"trabajos": cur.fetchone()["n"]}
    for t in _TABLAS_HIJAS_LAB:
        cur.execute(f"""SELECT COUNT(*) AS n FROM {t} x JOIN trabajos_laboratorio l ON l.id = x.trabajo_id
                        WHERE l.empresa_id = %s""", (empresa_id,))
        datos[t.replace("laboratorio_", "")] = cur.fetchone()["n"]
    cur.execute("SELECT COUNT(*) AS n FROM users WHERE empresa_id = %s AND rol = 'estudiante'", (empresa_id,))
    datos["estudiantes"] = cur.fetchone()["n"]
    cur.execute("""SELECT COUNT(*) AS n FROM trabajos_laboratorio
                   WHERE empresa_id = %s AND microsip_docto_id IS NOT NULL""", (empresa_id,))
    datos["cotizaciones_microsip"] = cur.fetchone()["n"]
    cur.close(); conn.close()
    return datos


def _referencias_a_users(cur):
    """(tabla, columna, acepta_null, accion_al_borrar) de cada llave foránea
    que apunta a users.id — para soltar o borrar lo del estudiante antes de
    borrarlo, sin tener que listar las tablas a mano."""
    cur.execute("""
        SELECT c.conrelid::regclass::text AS tabla, a.attname AS columna,
               NOT a.attnotnull AS acepta_null, c.confdeltype AS accion
        FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
        WHERE c.contype = 'f' AND c.confrelid = 'users'::regclass AND array_length(c.conkey, 1) = 1
    """)
    return [dict(r) for r in cur.fetchall()]


def limpiar_laboratorio(empresa_id, movimientos=True, estudiantes=True):
    """Todo en una sola transacción: si algo falla no se borra nada."""
    conn = get_connection()
    cur = conn.cursor()
    hecho = {"trabajos": 0, "estudiantes": 0}
    try:
        if movimientos:
            cur.execute("DELETE FROM trabajos_laboratorio WHERE empresa_id = %s", (empresa_id,))
            hecho["trabajos"] = cur.rowcount
        if estudiantes:
            cur.execute("SELECT id FROM users WHERE empresa_id = %s AND rol = 'estudiante'", (empresa_id,))
            ids = [r["id"] for r in cur.fetchall()]
            if ids:
                # Sus pedidos primero (si no se borraron arriba) para que se
                # lleven en cascada sus piezas, fotos, pagos, etc.
                cur.execute("DELETE FROM trabajos_laboratorio WHERE empresa_id = %s AND creado_por_id = ANY(%s)",
                            (empresa_id, ids))
                hecho["trabajos"] += cur.rowcount
                for ref in _referencias_a_users(cur):
                    if ref["tabla"] == "users" or ref["accion"] in ("c", "n"):
                        continue   # ON DELETE CASCADE / SET NULL: Postgres lo hace solo
                    tabla, col = ref["tabla"], ref["columna"]
                    if ref["acepta_null"]:
                        cur.execute(f'UPDATE {tabla} SET "{col}" = NULL WHERE "{col}" = ANY(%s)', (ids,))
                    else:
                        cur.execute(f'DELETE FROM {tabla} WHERE "{col}" = ANY(%s)', (ids,))
                cur.execute("DELETE FROM users WHERE empresa_id = %s AND rol = 'estudiante' AND id = ANY(%s)",
                            (empresa_id, ids))
                hecho["estudiantes"] = cur.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close(); conn.close()
    return hecho


def cuenta_estudiante_laboratorio(empresa_id, usuario_id):
    """Para el propio estudiante: si está activo y su vigencia."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, username AS matricula, nombre_completo, email, telefono_whatsapp AS telefono, activo, vigencia_hasta
                   FROM users WHERE empresa_id = %s AND id = %s""", (empresa_id, usuario_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    c = dict(row)
    c["vigencia_estado"], c["vigencia_dias"] = _estado_vigencia(c.get("vigencia_hasta"))
    c["vigencia_hasta"] = c["vigencia_hasta"].isoformat() if c.get("vigencia_hasta") else None
    c["puede_pedir"] = bool(c["activo"]) and c["vigencia_estado"] != "vencida"
    return c


# ---- Notificaciones push (ver avisos.py) ----

def guardar_token_push(usuario_id, token, app=None, plataforma=None):
    """Si el mismo celular inicia sesión con otra cuenta, el token pasa a esa."""
    token = (token or "").strip()
    if not token:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO dispositivos_push (usuario_id, token, app, plataforma, actualizado_en)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (token) DO UPDATE SET usuario_id = EXCLUDED.usuario_id, app = EXCLUDED.app,
                       plataforma = EXCLUDED.plataforma, actualizado_en = EXCLUDED.actualizado_en""",
                (usuario_id, token, (app or "")[:40] or None, (plataforma or "")[:20] or None,
                 ahora().isoformat(timespec="seconds")))
    cur.execute("UPDATE users SET fcm_token = NULL WHERE fcm_token = %s AND id <> %s", (token, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def quitar_token_push(token):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM dispositivos_push WHERE token = %s", (token,))
    cur.execute("UPDATE users SET fcm_token = NULL WHERE fcm_token = %s", (token,))
    conn.commit()
    cur.close(); conn.close()


def tokens_push_de_usuarios(usuario_ids):
    """Tokens de los celulares de esos usuarios (activos)."""
    ids = [int(i) for i in usuario_ids if i]
    if not ids:
        return []
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT DISTINCT token FROM (
                       SELECT d.token FROM dispositivos_push d JOIN users u ON u.id = d.usuario_id
                       WHERE d.usuario_id = ANY(%s) AND u.activo = TRUE
                       UNION
                       SELECT fcm_token FROM users WHERE id = ANY(%s) AND activo = TRUE AND fcm_token IS NOT NULL
                   ) t""", (ids, ids))
    tokens = [r["token"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return tokens


_PERMISOS_AVISO = {"acceso_datos_empleado_rh", "acceso_rh", "acceso_laboratorio", "acceso_compras", "acceso_tickets",
                   "acceso_reparaciones", "acceso_administracion"}


def ids_usuarios_con_permiso(empresa_id, permiso, incluir_admin=True):
    """Usuarios activos de la empresa con ese permiso (y los admin)."""
    if permiso not in _PERMISOS_AVISO:
        raise ValueError(permiso)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"""SELECT id FROM users WHERE empresa_id = %s AND activo = TRUE AND rol IS DISTINCT FROM 'estudiante'
                    AND ({permiso} = TRUE {"OR rol = 'admin'" if incluir_admin else ""})""", (empresa_id,))
    ids = [r["id"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return ids


def ids_usuarios_laboratorio(empresa_id):
    """La gente del laboratorio: usuarios de la sucursal marcada como laboratorio."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id FROM users u JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.activo = TRUE AND s.es_laboratorio = TRUE
                     AND u.rol IS DISTINCT FROM 'estudiante'""", (empresa_id,))
    ids = [r["id"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return ids


def ids_encargados_de_usuario(empresa_id, usuario_id):
    """Encargado(s) de la sucursal de esa persona (quien firma sus incidencias y horas)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT e.id FROM users e JOIN users u ON u.sucursal_id = e.sucursal_id
                   WHERE u.id = %s AND e.empresa_id = %s AND e.rol = 'encargado_sucursal' AND e.activo = TRUE
                     AND e.id <> u.id""", (usuario_id, empresa_id))
    ids = [r["id"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return ids


def fijar_destino_laboratorio(empresa_id, trabajo_id, destino_tipo, destino_sucursal_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE trabajos_laboratorio SET destino_tipo = %s, destino_sucursal_id = %s, actualizado_en = %s
                   WHERE id = %s AND empresa_id = %s""",
                (destino_tipo, destino_sucursal_id if destino_tipo == "sucursal" else None,
                 ahora().isoformat(timespec="seconds"), trabajo_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def registrar_devolucion_laboratorio(empresa_id, trabajo_id, motivo):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""UPDATE trabajos_laboratorio SET estado = 'devolucion', devolucion_motivo = %s, devolucion_en = %s,
                          devolucion_respuesta = NULL, devoluciones = devoluciones + 1, actualizado_en = %s
                   WHERE id = %s AND empresa_id = %s""", (motivo, now, now, trabajo_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def resolver_devolucion_laboratorio(empresa_id, trabajo_id, acepta, respuesta, usuario_id):
    """Acepta → vuelve a 'en_laboratorio' para rehacerlo (diseño otra vez).
    Rechaza → regresa a 'entregado' con la respuesta del laboratorio."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    if acepta:
        cur.execute("""UPDATE trabajos_laboratorio SET estado = 'en_laboratorio', devolucion_respuesta = %s,
                              omite_aprobacion_diseno = FALSE, entro_laboratorio_en = %s, entro_laboratorio_por_id = %s,
                              actualizado_en = %s
                       WHERE id = %s AND empresa_id = %s AND estado = 'devolucion'""",
                    (respuesta, now, usuario_id, now, trabajo_id, empresa_id))
    else:
        cur.execute("""UPDATE trabajos_laboratorio SET estado = 'entregado', devolucion_respuesta = %s, actualizado_en = %s
                       WHERE id = %s AND empresa_id = %s AND estado = 'devolucion'""",
                    (respuesta, now, trabajo_id, empresa_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def ids_personal_reparacion_sucursal(empresa_id, sucursal_id):
    """Encargadas de sucursal y de almacén (reparaciones) de esa sucursal."""
    if not sucursal_id:
        return []
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id FROM users WHERE empresa_id = %s AND sucursal_id = %s AND activo = TRUE
                   AND rol IN ('encargado_sucursal', 'almacen')""", (empresa_id, sucursal_id))
    ids = [r["id"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return ids


def ids_usuarios_logistica(empresa_id):
    """Usuarios activos cuyo departamento (heredado de su sucursal) es Logística."""
    import unicodedata as _u
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id, s.departamento, u.acceso_logistica_reparaciones FROM users u
                   LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.activo = TRUE AND u.rol IS DISTINCT FROM 'estudiante'""", (empresa_id,))
    filas = cur.fetchall()
    cur.close(); conn.close()
    def norm(t):
        return _u.normalize("NFKD", t or "").encode("ascii", "ignore").decode().strip().lower()
    return [f["id"] for f in filas if f["acceso_logistica_reparaciones"] or norm(f["departamento"]) == "logistica"]


def es_logistica_reparaciones(usuario_id):
    """True si la persona hace Logística de reparaciones: tiene el acceso
    "Logística Rep." (Administrar → Accesos) o su sucursal tiene departamento
    Logística (sin importar mayúsculas ni acentos)."""
    import unicodedata as _u
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.acceso_logistica_reparaciones, s.departamento FROM users u
                   LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.id = %s""", (usuario_id,))
    f = cur.fetchone()
    cur.close(); conn.close()
    if not f:
        return False
    depto = _u.normalize("NFKD", f["departamento"] or "").encode("ascii", "ignore").decode().strip().lower()
    return bool(f["acceso_logistica_reparaciones"]) or depto == "logistica"


def ids_encargados_sucursal(empresa_id, sucursal_id):
    """Quién recibe y entrega en esa sucursal: sus encargados y quien tenga
    el privilegio de entrega de laboratorio ahí. Si no hay nadie así, todo el
    personal activo de la sucursal (para que el aviso no se pierda)."""
    if not sucursal_id:
        return []
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, rol, acceso_laboratorio_entrega FROM users
                   WHERE empresa_id = %s AND sucursal_id = %s AND activo = TRUE
                     AND rol IS DISTINCT FROM 'estudiante'""", (empresa_id, sucursal_id))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    elegidos = [f["id"] for f in filas if f["rol"] == "encargado_sucursal" or f["acceso_laboratorio_entrega"]]
    return elegidos or [f["id"] for f in filas]


def listar_entregas_laboratorio(empresa_id, sucursal_id=None, incluir_escuela=False, todas=False):
    """Trabajos que ya salieron del laboratorio (en camino o listos para
    entregar) que le tocan a una sucursal; con incluir_escuela, también los
    que se llevan a la escuela. todas=True (admin) trae todo."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_trabajo_laboratorio_query_base() +
                " WHERE l.empresa_id = %s AND l.estado IN ('envio_sucursal', 'listo_entrega')"
                " ORDER BY l.envio_sucursal_en DESC NULLS LAST, l.id DESC", (empresa_id,))
    filas = [dict(r) for r in cur.fetchall()]
    res = []
    for r in filas:
        es_escuela = r.get("destino_tipo") == "escuela"
        entrega_sucursal = r.get("destino_sucursal_id") or r.get("sucursal_id")
        if todas or (es_escuela and incluir_escuela) or (not es_escuela and sucursal_id and entrega_sucursal == sucursal_id):
            _enriquecer_trabajo_laboratorio(cur, r)
            res.append(r)
    cur.close(); conn.close()
    return res


_DESTINOS_LAB_POR_NOMBRE = [
    (r"dentigo", "Sucursal Dentigo"),
    (r"(^|\D)33(\D|$)", "Sucursal 33"),
    (r"(^|\D)13(\D|$)", "Sucursal 13"),
    (r"corporativo", "Sucursal Corporativo"),
]


def sucursales_destino_laboratorio(empresa_id):
    """Las únicas sucursales a donde se manda un trabajo de laboratorio, en
    orden: Dentigo, 33, 13 y Corporativo (más "Se llevará a la escuela", que
    no es sucursal). Si alguna sucursal está marcada con destino_laboratorio,
    se usan las marcadas; si no, se reconocen por su nombre."""
    import re as _re
    suc = listar_sucursales_reparacion(empresa_id, solo_activas=True)
    marcadas = [s for s in suc if s.get("destino_laboratorio")]
    if marcadas:
        return [{"id": s["id"], "nombre": s["nombre"], "etiqueta": f"Sucursal {s['nombre']}"} for s in marcadas]
    res, usadas = [], set()
    for patron, etiqueta in _DESTINOS_LAB_POR_NOMBRE:
        for s in suc:
            if s["id"] not in usadas and _re.search(patron, (s.get("nombre") or "").lower()):
                res.append({"id": s["id"], "nombre": s["nombre"], "etiqueta": etiqueta})
                usadas.add(s["id"])
                break
    return res


def listar_trabajos_para_entregas(empresa_id, dias_entregados=30):
    """Para quien entrega: TODOS los trabajos vivos (de cualquier sucursal),
    más los entregados de los últimos días, para buscar de quién es, dónde
    está, qué pedido y cuánto."""
    desde = (ahora() - timedelta(days=dias_entregados)).isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_trabajo_laboratorio_query_base() +
                " WHERE l.empresa_id = %s AND l.estado <> 'cancelado'"
                " AND (l.estado <> 'entregado' OR l.fecha_entrega >= %s)"
                " ORDER BY l.id DESC LIMIT 600", (empresa_id, desde))
    filas = [dict(r) for r in cur.fetchall()]
    for r in filas:
        _enriquecer_trabajo_laboratorio(cur, r)
    cur.close(); conn.close()
    return filas


def es_estudiante(usuario_id):
    if not usuario_id:
        return False
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT rol FROM users WHERE id = %s", (usuario_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return bool(row) and row["rol"] == "estudiante"


def marcar_push_trabajo_laboratorio(trabajo_id, firma):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE trabajos_laboratorio SET push_ultimo_aviso = %s WHERE id = %s", (firma, trabajo_id))
    conn.commit()
    cur.close(); conn.close()


def guardar_fcm_token_usuario(usuario_id, token):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET fcm_token = %s WHERE id = %s", (token or None, usuario_id))
    conn.commit()
    cur.close(); conn.close()
    if token:
        guardar_token_push(usuario_id, token, "lab")


def estudiantes_para_aviso_vigencia():
    """Estudiantes activos cuya vigencia vence en 7 días o hoy y que todavía
    no recibieron ese aviso para esa fecha. Regresa (fila, tipo) con tipo 7/0."""
    hoy = ahora().date()
    en7 = hoy + timedelta(days=7)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, empresa_id, nombre_completo, username, email, fcm_token, vigencia_hasta,
                          vigencia_aviso_7, vigencia_aviso_0
                   FROM users WHERE rol = 'estudiante' AND activo = TRUE AND vigencia_hasta IN (%s, %s)""", (hoy, en7))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    resultado = []
    for f in filas:
        if f["vigencia_hasta"] == en7 and f.get("vigencia_aviso_7") != en7:
            resultado.append((f, 7))
        elif f["vigencia_hasta"] == hoy and f.get("vigencia_aviso_0") != hoy:
            resultado.append((f, 0))
    return resultado


def cancelar_trabajo_laboratorio(empresa_id, trabajo_id, motivo, usuario_id=None, automatico=False):
    """Cancela el trabajo guardando quién, cuándo, el motivo y en qué estado estaba."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""UPDATE trabajos_laboratorio SET estado_antes_cancelar = estado, estado = 'cancelado', actualizado_en = %s,
                          cancelado_en = %s, cancelado_por_id = %s, cancelado_motivo = %s, cancelado_automatico = %s
                   WHERE id = %s AND empresa_id = %s AND estado NOT IN ('entregado', 'cancelado')""",
                (now, now, usuario_id, motivo, bool(automatico), trabajo_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n


def pedidos_lab_para_cancelar_automatico():
    """Trabajos que siguen en recepción (sin pago registrado ni transferencia por confirmar):
    el llamador decide por antigüedad (creado_en)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT l.id, l.empresa_id, l.folio, l.creado_en, l.creado_por_id, l.paciente_nombre, u.rol AS creado_por_rol,
                          u.nombre_completo, u.email
                   FROM trabajos_laboratorio l JOIN users u ON u.id = l.creado_por_id
                   WHERE l.estado = 'recibido' AND l.pago_registrado_en IS NULL
                     AND NOT EXISTS (SELECT 1 FROM laboratorio_pagos_reportados r
                                     WHERE r.trabajo_id = l.id AND r.estado = 'pendiente')
                   ORDER BY l.id""")
    filas = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def usuario_sistema_empresa(empresa_id):
    """Un administrador de la empresa, para firmar lo que hace el sistema solo (bitácora)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE empresa_id = %s AND rol = 'admin' AND activo ORDER BY id LIMIT 1", (empresa_id,))
    r = cur.fetchone()
    cur.close(); conn.close()
    return r["id"] if r else None


def pedidos_lab_sin_pago_para_aviso():
    """Pedidos hechos por estudiantes en la app que siguen sin pago (ni registrado
    ni transferencia reportada) y a los que todavía no se les avisó."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT l.id, l.empresa_id, l.folio, l.creado_en, l.creado_por_id, l.paciente_nombre,
                          u.nombre_completo, u.email
                   FROM trabajos_laboratorio l JOIN users u ON u.id = l.creado_por_id
                   WHERE l.origen = 'app' AND l.estado = 'recibido' AND l.pago_registrado_en IS NULL
                     AND l.aviso_sin_pago_en IS NULL AND u.rol = 'estudiante' AND u.activo
                     AND NOT EXISTS (SELECT 1 FROM laboratorio_pagos_reportados r WHERE r.trabajo_id = l.id)
                   ORDER BY l.id""")
    filas = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def marcar_aviso_sin_pago_lab(trabajo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE trabajos_laboratorio SET aviso_sin_pago_en = %s WHERE id = %s",
                (ahora().isoformat(timespec="seconds"), trabajo_id))
    conn.commit()
    cur.close(); conn.close()


def marcar_aviso_vigencia(usuario_id, tipo, fecha):
    conn = get_connection()
    cur = conn.cursor()
    col = "vigencia_aviso_7" if tipo == 7 else "vigencia_aviso_0"
    cur.execute(f"UPDATE users SET {col} = %s WHERE id = %s", (fecha, usuario_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Escaneo que sube el estudiante (pedido manual) ----

def guardar_escaneo_laboratorio(trabajo_id, nombre_archivo, contenido, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO laboratorio_escaneos (trabajo_id, nombre_archivo, contenido, tamano_bytes, subido_por_id, subido_en)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                (trabajo_id, nombre_archivo, psycopg2.Binary(contenido), len(contenido), usuario_id,
                 ahora().isoformat(timespec="seconds")))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def obtener_escaneo_laboratorio(trabajo_id, escaneo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, nombre_archivo, contenido, liberado FROM laboratorio_escaneos WHERE id = %s AND trabajo_id = %s",
                (escaneo_id, trabajo_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def marcar_origen_app_laboratorio(trabajo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE trabajos_laboratorio SET origen = 'app' WHERE id = %s", (trabajo_id,))
    conn.commit()
    cur.close(); conn.close()


def reportar_pago_transferencia_laboratorio(trabajo_id, reportado_por_id, comprobante_base64, monto_detectado, fecha_detectada, referencia_detectada, banco_detectado):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO laboratorio_pagos_reportados
               (trabajo_id, reportado_por_id, comprobante_base64, monto_detectado, fecha_detectada,
                referencia_detectada, banco_detectado, estado, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, 'pendiente', %s) RETURNING *""",
        (trabajo_id, reportado_por_id, comprobante_base64, monto_detectado, fecha_detectada,
         referencia_detectada, banco_detectado, now),
    )
    row = cur.fetchone()
    conn.commit()
    cur.close(); conn.close()
    return dict(row)


def obtener_pago_reportado_laboratorio(empresa_id, reporte_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT r.* FROM laboratorio_pagos_reportados r
           JOIN trabajos_laboratorio t ON t.id = r.trabajo_id
           WHERE r.id = %s AND t.empresa_id = %s""",
        (reporte_id, empresa_id),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def listar_pagos_reportados_laboratorio(empresa_id, estado=None, sucursal_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT r.*, t.folio, t.solicitante_nombre, t.sucursal_id,
               u.nombre_completo AS reportado_por_nombre
        FROM laboratorio_pagos_reportados r
        JOIN trabajos_laboratorio t ON t.id = r.trabajo_id
        JOIN users u ON u.id = r.reportado_por_id
        WHERE t.empresa_id = %s
    """
    params = [empresa_id]
    if estado:
        query += " AND r.estado = %s"; params.append(estado)
    if sucursal_id:
        query += " AND t.sucursal_id = %s"; params.append(sucursal_id)
    query += " ORDER BY r.creado_en DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def confirmar_pago_reportado_laboratorio(empresa_id, reporte_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE laboratorio_pagos_reportados r SET estado = 'confirmado', revisado_por_id = %s, revisado_en = %s
           FROM trabajos_laboratorio t WHERE r.trabajo_id = t.id AND r.id = %s AND t.empresa_id = %s""",
        (usuario_id, now, reporte_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def rechazar_pago_reportado_laboratorio(empresa_id, reporte_id, usuario_id, motivo):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE laboratorio_pagos_reportados r SET estado = 'rechazado', revisado_por_id = %s, revisado_en = %s, motivo_rechazo = %s
           FROM trabajos_laboratorio t WHERE r.trabajo_id = t.id AND r.id = %s AND t.empresa_id = %s""",
        (usuario_id, now, motivo, reporte_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def buscar_trabajos_laboratorio_para_entrega(empresa_id, texto_busqueda):
    """Para la ventanilla de CUALQUIER sucursal: busca por matrícula
    (usuario del estudiante), por el nombre de quien pide, o por el número
    de pedido (folio) -- sin importar a qué sucursal esté asignado el
    trabajo -- así el personal sabe si existe, si ya está pagado, y en qué
    sucursal está en realidad (por si el estudiante llegó a la sucursal
    equivocada a recogerlo)."""
    conn = get_connection()
    cur = conn.cursor()
    como_texto = f"%{texto_busqueda.strip()}%"
    cur.execute(
        _trabajo_laboratorio_query_base() + """
            WHERE l.empresa_id = %s
              AND (uc.username ILIKE %s OR l.solicitante_nombre ILIKE %s OR l.folio ILIKE %s)
            ORDER BY l.creado_en DESC
            LIMIT 20
        """,
        (empresa_id, como_texto, como_texto, como_texto),
    )
    rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        _enriquecer_trabajo_laboratorio(cur, r)
    cur.close(); conn.close()
    return rows


def listar_trabajos_laboratorio_de_usuario(empresa_id, creado_por_id):
    """Lo que ve un estudiante en su propio portal -- SOLO lo que él mismo
    dio de alta, nunca lo de otros estudiantes ni lo que el mostrador
    capturó por teléfono/en persona."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        _trabajo_laboratorio_query_base() + " WHERE l.empresa_id = %s AND l.creado_por_id = %s ORDER BY l.creado_en DESC",
        (empresa_id, creado_por_id),
    )
    rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        _enriquecer_trabajo_laboratorio(cur, r)
    cur.close(); conn.close()
    return rows


def listar_trabajos_laboratorio(empresa_id, estado=None, sucursal_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = _trabajo_laboratorio_query_base() + " WHERE l.empresa_id = %s"
    params = [empresa_id]
    if estado:
        query += " AND l.estado = %s"; params.append(estado)
    if sucursal_id:
        query += " AND l.sucursal_id = %s"; params.append(sucursal_id)
    query += " ORDER BY l.creado_en DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        _enriquecer_trabajo_laboratorio(cur, r)
    cur.close(); conn.close()
    return rows


def obtener_trabajo_laboratorio(empresa_id, trabajo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_trabajo_laboratorio_query_base() + " WHERE l.id = %s AND l.empresa_id = %s", (trabajo_id, empresa_id))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    trabajo = dict(row)
    _enriquecer_trabajo_laboratorio(cur, trabajo)

    cur.execute("""
        SELECT e.*, u.nombre_completo AS subido_por_nombre
        FROM laboratorio_evidencias e JOIN users u ON u.id = e.subido_por_id
        WHERE e.trabajo_id = %s ORDER BY e.creado_en ASC
    """, (trabajo_id,))
    trabajo["evidencias"] = [dict(r) for r in cur.fetchall()]

    # A propósito NO se traen aquí archivo_base64/archivo_base64_2 (el
    # contenido real, que puede pesar hasta ~90MB por archivo) -- eso
    # hacía que solo ABRIR el detalle de un trabajo con un diseño grande
    # tardara muchísimo o tronara con timeout en la app. El contenido se
    # pide aparte, solo cuando hace falta, con
    # GET /api/laboratorio/{trabajo_id}/disenos/{diseno_id}/archivo.
    cur.execute("""
        SELECT d.id, d.trabajo_id, d.archivo_nombre, d.subido_por_id, d.creado_en, d.estado,
               d.revisado_por_id, d.revisado_en, d.motivo_rechazo, d.archivo_nombre_2, d.archivo_liberado,
               u.nombre_completo AS subido_por_nombre
        FROM laboratorio_disenos d JOIN users u ON u.id = d.subido_por_id
        WHERE d.trabajo_id = %s ORDER BY d.creado_en ASC
    """, (trabajo_id,))
    trabajo["disenos"] = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT a.*, u.nombre_completo AS autor_nombre
        FROM laboratorio_actualizaciones a JOIN users u ON u.id = a.autor_id
        WHERE a.trabajo_id = %s ORDER BY a.creado_en ASC
    """, (trabajo_id,))
    trabajo["actualizaciones"] = [dict(r) for r in cur.fetchall()]

    cur.close(); conn.close()
    return trabajo


def crear_trabajo_laboratorio(empresa_id, sucursal_id, solicitante_tipo, solicitante_nombre, universidad_clinica,
                               telefono, paciente_nombre, fecha_compromiso, notas, firma_recepcion, creado_por_id,
                               folio_escaneo, requiere_factura, piezas=None):
    sucursal = obtener_sucursal_reparacion(empresa_id, sucursal_id)
    if not sucursal:
        return None
    conn = get_connection()
    cur = conn.cursor()
    folio = _next_folio_laboratorio(cur, empresa_id, sucursal)
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO trabajos_laboratorio
               (empresa_id, folio, sucursal_id, solicitante_tipo, solicitante_nombre, universidad_clinica,
                telefono, paciente_nombre, estado, fecha_recepcion, fecha_compromiso, notas, firma_recepcion,
                folio_escaneo, requiere_factura, creado_por_id, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'recibido', %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, folio, sucursal_id, solicitante_tipo, solicitante_nombre, universidad_clinica,
         telefono, paciente_nombre, now, fecha_compromiso, notas, firma_recepcion,
         folio_escaneo, requiere_factura, creado_por_id, now, now),
    )
    trabajo_id = cur.fetchone()["id"]
    for pieza in (piezas or []):
        cur.execute(
            """INSERT INTO laboratorio_piezas (trabajo_id, diente, tipo_trabajo, material, color, notas, costo)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (trabajo_id, pieza["diente"], pieza["tipo_trabajo"], pieza.get("material"), pieza.get("color"),
             pieza.get("notas"), pieza.get("costo") or 0),
        )
    cur.execute(
        """INSERT INTO laboratorio_solicitantes (empresa_id, telefono, solicitante_tipo, nombre, universidad_clinica, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (empresa_id, telefono) DO UPDATE
               SET solicitante_tipo = EXCLUDED.solicitante_tipo, nombre = EXCLUDED.nombre,
                   universidad_clinica = EXCLUDED.universidad_clinica, actualizado_en = EXCLUDED.actualizado_en""",
        (empresa_id, telefono, solicitante_tipo, solicitante_nombre, universidad_clinica, now, now),
    )
    conn.commit()
    cur.close(); conn.close()
    return obtener_trabajo_laboratorio(empresa_id, trabajo_id)


def buscar_solicitante_laboratorio(empresa_id, telefono):
    """Si este teléfono ya pidió un trabajo antes, regresa sus datos
    (nombre, tipo, universidad/clínica) para cargarlos solos."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM laboratorio_solicitantes WHERE empresa_id = %s AND telefono = %s",
        (empresa_id, telefono),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def firmar_recepcion_laboratorio(empresa_id, trabajo_id, firma_recepcion):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "UPDATE trabajos_laboratorio SET firma_recepcion = %s, actualizado_en = %s WHERE id = %s AND empresa_id = %s",
        (firma_recepcion, now, trabajo_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def subir_diseno_laboratorio(trabajo_id, archivo_base64, archivo_nombre, subido_por_id, archivo_base64_2=None, archivo_nombre_2=None):
    """Cada subida (la primera o una corrección después de un rechazo) es
    una fila nueva en laboratorio_disenos -- la más reciente es la que se le
    muestra al estudiante para revisar. archivo_base64_2/archivo_nombre_2
    son opcionales -- para subir 2 piezas juntas (ej. arcada superior +
    inferior) que se ven juntas, alineadas, en el mismo visor 3D."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO laboratorio_disenos
               (trabajo_id, archivo_base64, archivo_nombre, subido_por_id, creado_en, estado, archivo_base64_2, archivo_nombre_2)
           VALUES (%s, %s, %s, %s, %s, 'pendiente', %s, %s) RETURNING id""",
        (trabajo_id, archivo_base64, archivo_nombre, subido_por_id, now, archivo_base64_2, archivo_nombre_2),
    )
    diseno_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return diseno_id


def obtener_diseno_laboratorio(diseno_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM laboratorio_disenos WHERE id = %s", (diseno_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def aprobar_diseno_laboratorio(diseno_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "UPDATE laboratorio_disenos SET estado = 'aprobado', revisado_por_id = %s, revisado_en = %s WHERE id = %s",
        (usuario_id, now, diseno_id),
    )
    conn.commit()
    cur.close(); conn.close()


def rechazar_diseno_laboratorio(diseno_id, usuario_id, motivo):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "UPDATE laboratorio_disenos SET estado = 'rechazado', revisado_por_id = %s, revisado_en = %s, motivo_rechazo = %s WHERE id = %s",
        (usuario_id, now, motivo, diseno_id),
    )
    conn.commit()
    cur.close(); conn.close()


def marcar_dscore_order_en_trabajo(empresa_id, trabajo_id, order_name):
    """Guarda a qué pedido de DS Core corresponde este trabajo, una vez
    importado por el código que dio el maestro."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE trabajos_laboratorio SET dscore_order_name = %s WHERE id = %s AND empresa_id = %s",
        (order_name, trabajo_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def obtener_trabajo_laboratorio_por_dscore_order(empresa_id, order_name):
    """Si ese pedido de DS Core ya se importó antes, regresa el trabajo
    (folio) que se creó con él -- para no dejar importarlo dos veces."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, folio FROM trabajos_laboratorio WHERE empresa_id = %s AND dscore_order_name = %s",
        (empresa_id, order_name),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


_CAMPOS_EDITABLES_LABORATORIO = [
    "solicitante_tipo", "solicitante_nombre", "universidad_clinica", "telefono", "paciente_nombre",
    "fecha_compromiso", "notas", "folio_escaneo", "requiere_factura",
]


def actualizar_trabajo_laboratorio(empresa_id, trabajo_id, **campos_nuevos):
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    for k in _CAMPOS_EDITABLES_LABORATORIO:
        if k in campos_nuevos and campos_nuevos[k] is not None:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        campos.append("actualizado_en = %s"); valores.append(ahora().isoformat(timespec="seconds"))
        valores += [trabajo_id, empresa_id]
        cur.execute(f"UPDATE trabajos_laboratorio SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def cambiar_estado_laboratorio(empresa_id, trabajo_id, estado):
    """Cambia el estado con las transiciones LIBRES (las que se mueven solas
    dentro del laboratorio: modelado, maquila, maquillado, control_calidad,
    envío a sucursal, cancelado). 'en_laboratorio' y 'listo_entrega' NO pasan
    por aquí — tienen su propia función porque además dejan constancia de
    quién y cuándo (marcar_entrada_laboratorio / marcar_recibido_sucursal)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    campos = ["estado = %s", "actualizado_en = %s"]
    valores = [estado, now]
    if estado == "envio_sucursal":
        campos.append("envio_sucursal_en = %s"); valores.append(now)
    valores += [trabajo_id, empresa_id]
    cur.execute(f"UPDATE trabajos_laboratorio SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
    conn.commit()
    cur.close(); conn.close()


def marcar_entrada_laboratorio(empresa_id, trabajo_id, usuario_id):
    """El laboratorio confirma que el trabajo llegó físicamente — a partir de
    aquí ya se le pueden mover los estados de fabricación."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE trabajos_laboratorio
           SET estado = 'en_laboratorio', entro_laboratorio_en = %s, entro_laboratorio_por_id = %s, actualizado_en = %s
           WHERE id = %s AND empresa_id = %s""",
        (now, usuario_id, now, trabajo_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def marcar_recibido_sucursal(empresa_id, trabajo_id, usuario_id):
    """La sucursal (o quien tenga el privilegio de recibir/entregar) confirma
    que el trabajo ya volvió del laboratorio — pasa directo a 'listo para
    entrega', sin pasos intermedios."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE trabajos_laboratorio
           SET estado = 'listo_entrega', recibido_sucursal_en = %s, recibido_sucursal_por_id = %s, actualizado_en = %s
           WHERE id = %s AND empresa_id = %s""",
        (now, usuario_id, now, trabajo_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def agregar_pieza_laboratorio(trabajo_id, diente, tipo_trabajo, material, color, notas, costo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO laboratorio_piezas (trabajo_id, diente, tipo_trabajo, material, color, notas, costo)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (trabajo_id, diente, tipo_trabajo, material, color, notas, costo or 0),
    )
    nuevo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo_id


def actualizar_pieza_laboratorio(pieza_id, tipo_trabajo, material, color, notas, costo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """UPDATE laboratorio_piezas SET tipo_trabajo = %s, material = %s, color = %s, notas = %s, costo = %s
           WHERE id = %s""",
        (tipo_trabajo, material, color, notas, costo or 0, pieza_id),
    )
    conn.commit()
    cur.close(); conn.close()


def obtener_trabajo_id_de_pieza(pieza_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT trabajo_id FROM laboratorio_piezas WHERE id = %s", (pieza_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return row["trabajo_id"] if row else None


def eliminar_pieza_laboratorio(pieza_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM laboratorio_piezas WHERE id = %s", (pieza_id,))
    conn.commit()
    cur.close(); conn.close()


def registrar_pago_laboratorio(empresa_id, trabajo_id, usuario_id, metodos, comprobante_base64):
    """El primer pago es obligatorio ANTES de poder tocar el odontograma — se
    puede dividir entre varios métodos (ej. mitad efectivo, mitad tarjeta).
    Si después de armar el odontograma falta cubrir el total, esta misma
    función se puede volver a llamar como abono (no pisa la fecha del
    primer pago, solo se guarda la foto del comprobante más reciente)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE trabajos_laboratorio
           SET pago_registrado_en = COALESCE(pago_registrado_en, %s), pago_comprobante_base64 = %s,
               pago_registrado_por_id = %s, actualizado_en = %s
           WHERE id = %s AND empresa_id = %s""",
        (now, comprobante_base64, usuario_id, now, trabajo_id, empresa_id),
    )
    for m in metodos:
        cur.execute(
            "INSERT INTO laboratorio_pago_metodos (trabajo_id, metodo, monto) VALUES (%s, %s, %s)",
            (trabajo_id, m["metodo"], m["monto"]),
        )
    conn.commit()
    cur.close(); conn.close()


def agregar_evidencia_laboratorio(trabajo_id, archivo_base64, archivo_nombre, descripcion, subido_por_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO laboratorio_evidencias (trabajo_id, archivo_base64, archivo_nombre, descripcion, subido_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (trabajo_id, archivo_base64, archivo_nombre, descripcion, subido_por_id, ahora().isoformat(timespec="seconds")),
    )
    conn.commit()
    cur.close(); conn.close()


def agregar_actualizacion_laboratorio(trabajo_id, autor_id, texto):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO laboratorio_actualizaciones (trabajo_id, autor_id, texto, creado_en) VALUES (%s, %s, %s, %s)",
        (trabajo_id, autor_id, texto, ahora().isoformat(timespec="seconds")),
    )
    conn.commit()
    cur.close(); conn.close()


def registrar_entrega_laboratorio(empresa_id, trabajo_id, usuario_id, observaciones_entrega, firma_entrega):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE trabajos_laboratorio
           SET estado = 'entregado', fecha_entrega = %s, entregado_por_id = %s,
               observaciones_entrega = %s, firma_entrega = %s, actualizado_en = %s
           WHERE id = %s AND empresa_id = %s""",
        (now, usuario_id, observaciones_entrega, firma_entrega, now, trabajo_id, empresa_id),
    )
    # El trabajo ya se entregó -- los archivos de diseño (STL) ya cumplieron
    # su función (el estudiante ya los revisó/aprobó) y pueden pesar decenas
    # de MB cada uno. Se libera ese espacio vaciando el contenido, pero se
    # deja el nombre del archivo y el historial de aprobación intactos.
    cur.execute(
        """UPDATE laboratorio_disenos
               SET archivo_base64 = '', archivo_base64_2 = NULL, archivo_liberado = TRUE
           WHERE trabajo_id = %s AND archivo_liberado = FALSE""",
        (trabajo_id,),
    )
    cur.execute("UPDATE laboratorio_escaneos SET contenido = NULL, liberado = TRUE WHERE trabajo_id = %s AND liberado = FALSE",
                (trabajo_id,))
    conn.commit()
    cur.close(); conn.close()


def marcar_omite_diseno_laboratorio(empresa_id, trabajo_id):
    """Para trabajos que no necesitan que el laboratorio suba un diseño para
    que el estudiante lo apruebe -- deja que 'Mover estado' avance el
    trabajo más allá de modelado sin pasar por Aprobar diseño."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "UPDATE trabajos_laboratorio SET omite_aprobacion_diseno = TRUE, actualizado_en = %s WHERE id = %s AND empresa_id = %s",
        (now, trabajo_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def eliminar_trabajo_laboratorio(empresa_id, trabajo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM trabajos_laboratorio WHERE id = %s AND empresa_id = %s", (trabajo_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# =============================================================================
# ENTREGAS (módulo de Logística fusionado — entrega de equipos e instalaciones)
# =============================================================================

TRANSICIONES_VALIDAS_ENTREGA = {
    "pendiente": {"asignada", "cancelada"},
    "asignada": {"en_camino", "reagendada", "cancelada"},
    "en_camino": {"en_proceso", "rechazada", "reagendada"},
    "en_proceso": {"entregada", "rechazada", "reagendada"},
    "rechazada": {"reagendada", "cancelada"},
    "reagendada": {"asignada", "en_camino"},
    "entregada": set(),
    "cancelada": set(),
}


def _next_folio_entrega(cur, empresa_id):
    cur.execute("SELECT folio FROM entregas WHERE empresa_id = %s", (empresa_id,))
    maximo = 0
    for row in cur.fetchall():
        try:
            numero = int(row["folio"].split("-")[-1])
            maximo = max(maximo, numero)
        except (ValueError, AttributeError, IndexError, TypeError):
            continue
    return f"ENT-{maximo + 1:04d}"


def _entrega_query_base():
    return """
        SELECT e.*, c.nombre_completo AS creado_por_nombre, v.nombre AS vehiculo_nombre
        FROM entregas e
        JOIN users c ON c.id = e.creado_por_id
        LEFT JOIN vehiculos_entrega v ON v.id = e.vehiculo_id
    """


def _enriquecer_entrega(cur, entrega):
    cur.execute(
        "SELECT * FROM entrega_checklist_items WHERE entrega_id = %s ORDER BY orden",
        (entrega["id"],),
    )
    entrega["checklist_items"] = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT ei.instalador_id, u.nombre_completo, u.telefono_whatsapp
        FROM entrega_instaladores ei JOIN users u ON u.id = ei.instalador_id
        WHERE ei.entrega_id = %s
    """, (entrega["id"],))
    entrega["instaladores"] = [dict(r) for r in cur.fetchall()]


def listar_entregas(empresa_id, estado=None, instalador_id=None, fecha_desde=None, fecha_hasta=None):
    conn = get_connection()
    cur = conn.cursor()
    query = _entrega_query_base() + " WHERE e.empresa_id = %s"
    params = [empresa_id]
    if estado:
        query += " AND e.estado = %s"; params.append(estado)
    if instalador_id:
        query += " AND EXISTS (SELECT 1 FROM entrega_instaladores ei WHERE ei.entrega_id = e.id AND ei.instalador_id = %s)"
        params.append(instalador_id)
    if fecha_desde:
        query += " AND e.fecha_programada >= %s"; params.append(fecha_desde)
    if fecha_hasta:
        query += " AND e.fecha_programada <= %s"; params.append(fecha_hasta)
    query += " ORDER BY e.fecha_programada NULLS LAST, e.horario NULLS LAST, e.creado_en DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        _enriquecer_entrega(cur, r)
    cur.close(); conn.close()
    return rows


def obtener_entrega(empresa_id, entrega_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(_entrega_query_base() + " WHERE e.id = %s AND e.empresa_id = %s", (entrega_id, empresa_id))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    entrega = dict(row)
    _enriquecer_entrega(cur, entrega)

    cur.execute("""
        SELECT h.*, u.nombre_completo AS usuario_nombre
        FROM entrega_historial h JOIN users u ON u.id = h.usuario_id
        WHERE h.entrega_id = %s ORDER BY h.creado_en ASC
    """, (entrega_id,))
    entrega["historial"] = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT a.*, u.nombre_completo AS autor_nombre
        FROM entrega_actualizaciones a JOIN users u ON u.id = a.autor_id
        WHERE a.entrega_id = %s ORDER BY a.creado_en ASC
    """, (entrega_id,))
    entrega["bitacora"] = [dict(r) for r in cur.fetchall()]

    cur.close(); conn.close()
    return entrega


def crear_entrega(empresa_id, cliente_nombre, cliente_direccion, cliente_telefono, equipo_descripcion,
                   creado_por_id, checklist_items=None, folio_pedido_microsip=None, fecha_programada=None,
                   horario=None, vehiculo_id=None, liga_mapa=None, comentarios=None, estatus_pago=None,
                   destino_lat=None, destino_lng=None):
    conn = get_connection()
    cur = conn.cursor()
    folio = _next_folio_entrega(cur, empresa_id)
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO entregas
           (empresa_id, folio, folio_pedido_microsip, cliente_nombre, cliente_direccion, cliente_telefono,
            equipo_descripcion, estado, fecha_programada, horario, vehiculo_id, liga_mapa, comentarios,
            estatus_pago, destino_lat, destino_lng, creado_por_id, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, 'pendiente', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, folio, folio_pedido_microsip, cliente_nombre, cliente_direccion, cliente_telefono,
         equipo_descripcion, fecha_programada, horario, vehiculo_id, liga_mapa, comentarios, estatus_pago,
         destino_lat, destino_lng, creado_por_id, now, now),
    )
    entrega_id = cur.fetchone()["id"]

    for i, item in enumerate(checklist_items or []):
        cur.execute(
            """INSERT INTO entrega_checklist_items (entrega_id, texto, orden, obligatorio)
               VALUES (%s, %s, %s, %s)""",
            (entrega_id, item["texto"], item.get("orden", i), item.get("obligatorio", True)),
        )

    # Puntos que el administrador marcó como "automático" en la plantilla de
    # checklist (Administrar → Checklist entregas) — se agregan solos a toda
    # entrega nueva, además de los artículos del pedido.
    orden_base = len(checklist_items or [])
    cur.execute(
        "SELECT texto FROM entrega_checklist_plantilla WHERE empresa_id = %s AND automatico = TRUE AND activo = TRUE ORDER BY orden, id",
        (empresa_id,),
    )
    for j, fila in enumerate(cur.fetchall()):
        cur.execute(
            """INSERT INTO entrega_checklist_items (entrega_id, texto, orden, obligatorio)
               VALUES (%s, %s, %s, %s)""",
            (entrega_id, fila["texto"], orden_base + j, True),
        )

    cur.execute(
        """INSERT INTO entrega_historial (entrega_id, estatus_anterior, estatus_nuevo, usuario_id, creado_en)
           VALUES (%s, NULL, 'pendiente', %s, %s)""",
        (entrega_id, creado_por_id, now),
    )
    conn.commit()
    cur.close(); conn.close()
    return obtener_entrega(empresa_id, entrega_id)


def actualizar_entrega(empresa_id, entrega_id, **campos_nuevos):
    permitidos = ["cliente_nombre", "cliente_direccion", "cliente_telefono", "equipo_descripcion", "fecha_programada",
                  "horario", "vehiculo_id", "liga_mapa", "comentarios", "estatus_pago", "confirmado",
                  "destino_lat", "destino_lng"]
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    for k in permitidos:
        if k in campos_nuevos and campos_nuevos[k] is not None:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        campos.append("actualizado_en = %s"); valores.append(ahora().isoformat(timespec="seconds"))
        valores += [entrega_id, empresa_id]
        cur.execute(f"UPDATE entregas SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


# ---- Vehículos de entrega (para la agenda) ----

def listar_vehiculos_entrega(empresa_id, solo_activos=True):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT v.*, u.nombre_completo AS chofer_habitual_nombre
        FROM vehiculos_entrega v
        LEFT JOIN users u ON u.id = v.chofer_habitual_id
        WHERE v.empresa_id = %s
    """
    params = [empresa_id]
    if solo_activos:
        query += " AND v.activo = TRUE"
    query += " ORDER BY v.nombre"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()

    # La vigencia de la póliza solo sirve de algo si alguien se entera ANTES
    # de que venza — se marca aquí para que el frontend pueda resaltarla,
    # en vez de que el dato quede enterrado hasta que ya sea demasiado tarde.
    hoy = ahora().date()
    for v in rows:
        v["poliza_vencida"] = False
        v["poliza_por_vencer"] = False
        if v.get("vigencia_poliza"):
            try:
                dias = (datetime.fromisoformat(v["vigencia_poliza"][:10]).date() - hoy).days
                v["poliza_vencida"] = dias < 0
                v["poliza_por_vencer"] = 0 <= dias <= 30
            except ValueError:
                pass
    return rows


_CAMPOS_VEHICULO = [
    "nombre", "numero_serie", "marca", "modelo", "anio", "placa", "kilometraje", "notas",
    "razon_social", "combustible", "numero_factura", "aseguradora", "numero_poliza", "vigencia_poliza",
    "numero_tarjeta_circulacion", "aplica_verificacion", "periodo_verificacion_1", "periodo_verificacion_2",
    "chofer_habitual_id", "geotab_device_id",
]


def crear_vehiculo_entrega(empresa_id, nombre, **campos_nuevos):
    conn = get_connection()
    cur = conn.cursor()
    columnas, marcadores, valores = ["empresa_id", "nombre"], ["%s", "%s"], [empresa_id, nombre]
    for k in _CAMPOS_VEHICULO:
        if k == "nombre":
            continue
        if k in campos_nuevos and campos_nuevos[k] is not None:
            columnas.append(k); marcadores.append("%s"); valores.append(campos_nuevos[k])
    cur.execute(
        f"INSERT INTO vehiculos_entrega ({', '.join(columnas)}) VALUES ({', '.join(marcadores)}) RETURNING id",
        valores,
    )
    vehiculo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return vehiculo_id


def actualizar_vehiculo_entrega(empresa_id, vehiculo_id, **campos_nuevos):
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    for k in _CAMPOS_VEHICULO:
        if k in campos_nuevos and campos_nuevos[k] is not None:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        valores += [vehiculo_id, empresa_id]
        cur.execute(f"UPDATE vehiculos_entrega SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def cambiar_estado_vehiculo_entrega(empresa_id, vehiculo_id, activo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE vehiculos_entrega SET activo = %s WHERE id = %s AND empresa_id = %s",
                (activo, vehiculo_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Mantenimientos de vehículo (verificación, servicio, reparaciones) ----

_NOMBRES_TIPO_MANT_VEH = {"preventivo": "Preventivo", "correctivo": "Correctivo", "verificacion": "Verificación"}


def listar_mantenimientos_vehiculo(empresa_id, estado=None, vehiculo_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT m.*, v.nombre AS vehiculo_nombre, v.placa AS vehiculo_placa,
               t.folio AS ticket_folio, t.estado AS ticket_estado,
               u.nombre_completo AS responsable_nombre
        FROM mantenimientos_vehiculo m
        JOIN vehiculos_entrega v ON v.id = m.vehiculo_id
        LEFT JOIN tickets t ON t.id = m.ticket_id
        LEFT JOIN users u ON u.id = m.responsable_id
        WHERE m.empresa_id = %s
    """
    params = [empresa_id]
    if estado:
        query += " AND m.estado = %s"; params.append(estado)
    if vehiculo_id:
        query += " AND m.vehiculo_id = %s"; params.append(vehiculo_id)
    query += " ORDER BY m.fecha_programada ASC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()

    hoy = ahora().date().isoformat()
    for r in rows:
        if r["estado"] == "pendiente" and r["fecha_programada"][:10] < hoy:
            r["estado"] = "vencido"
    return rows


def crear_mantenimiento_vehiculo(empresa_id, vehiculo_id, tipo, descripcion, fecha_programada, frecuencia="unica",
                                  notas=None, responsable_id=None, creado_por_id=None,
                                  kilometraje_en_servicio=None, kilometraje_proximo_servicio=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT nombre FROM vehiculos_entrega WHERE id = %s AND empresa_id = %s", (vehiculo_id, empresa_id))
    fila_vehiculo = cur.fetchone()
    if not fila_vehiculo:
        cur.close(); conn.close()
        return None
    nombre_vehiculo = fila_vehiculo["nombre"]
    now = ahora().isoformat(timespec="seconds")

    # Igual que con los mantenimientos de equipos: se crea un ticket vinculado
    # y asignado al responsable, así le llega notificación por WhatsApp (si
    # tiene teléfono configurado) y lo ve en el tablero de Tickets, además de
    # aparecer en "Mis tareas".
    ticket_id = None
    if creado_por_id:
        ticket = crear_ticket(
            empresa_id,
            departamento="Almacén",
            descripcion=f"Mantenimiento {_NOMBRES_TIPO_MANT_VEH.get(tipo, tipo)} programado — Vehículo: {nombre_vehiculo}. {descripcion}",
            categoria="vehiculo",
            prioridad="media",
            usuario_id=creado_por_id,
        )
        ticket_id = ticket["id"]
        if responsable_id:
            actualizar_ticket(ticket_id, asignado_a_id=responsable_id)

    cur.execute(
        """INSERT INTO mantenimientos_vehiculo
           (empresa_id, vehiculo_id, tipo, descripcion, fecha_programada, frecuencia, estado, notas, creado_en,
            ticket_id, responsable_id, creado_por_id, kilometraje_en_servicio, kilometraje_proximo_servicio)
           VALUES (%s, %s, %s, %s, %s, %s, 'pendiente', %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, vehiculo_id, tipo, descripcion, fecha_programada, frecuencia, notas, now,
         ticket_id, responsable_id, creado_por_id, kilometraje_en_servicio, kilometraje_proximo_servicio),
    )
    mant_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return mant_id


def marcar_mantenimiento_vehiculo_realizado(empresa_id, mantenimiento_id, realizado_por, notas=None,
                                             kilometraje_en_servicio=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM mantenimientos_vehiculo WHERE id = %s AND empresa_id = %s", (mantenimiento_id, empresa_id))
    mant = cur.fetchone()
    if not mant:
        cur.close(); conn.close()
        return None
    mant = dict(mant)
    now = ahora().isoformat(timespec="seconds")
    km_final = kilometraje_en_servicio if kilometraje_en_servicio is not None else mant.get("kilometraje_en_servicio")
    cur.execute(
        """UPDATE mantenimientos_vehiculo
           SET estado = 'realizado', realizado_en = %s, realizado_por = %s, notas = %s, kilometraje_en_servicio = %s
           WHERE id = %s""",
        (now, realizado_por, notas or mant.get("notas"), km_final, mantenimiento_id),
    )
    # El kilometraje capturado al cerrar el servicio se refleja también como
    # el kilometraje ACTUAL del vehículo — así el odómetro registrado en el
    # vehículo no se queda desactualizado con cada servicio.
    if km_final is not None:
        cur.execute("UPDATE vehiculos_entrega SET kilometraje = %s WHERE id = %s AND empresa_id = %s",
                    (km_final, mant["vehiculo_id"], empresa_id))
    conn.commit()

    # Si es recurrente, se programa el siguiente automáticamente — mismo
    # comportamiento que ya existe para mantenimientos de equipos.
    siguiente_id = None
    siguiente_fecha = _siguiente_fecha(mant["fecha_programada"], mant["frecuencia"])
    if siguiente_fecha:
        cur.execute(
            """INSERT INTO mantenimientos_vehiculo
               (empresa_id, vehiculo_id, tipo, descripcion, fecha_programada, frecuencia, estado, notas, creado_en,
                responsable_id, creado_por_id, kilometraje_proximo_servicio)
               VALUES (%s, %s, %s, %s, %s, %s, 'pendiente', %s, %s, %s, %s, %s) RETURNING id""",
            (empresa_id, mant["vehiculo_id"], mant["tipo"], mant["descripcion"], siguiente_fecha, mant["frecuencia"],
             mant.get("notas"), now, mant.get("responsable_id"), mant.get("creado_por_id"),
             mant.get("kilometraje_proximo_servicio")),
        )
        siguiente_id = cur.fetchone()["id"]
        conn.commit()

    cur.close(); conn.close()
    return {"mantenimiento_id": mantenimiento_id, "siguiente_id": siguiente_id}


def listar_mantenimientos_vehiculo_pendientes_usuario(empresa_id, usuario_id):
    """Mantenimientos de vehículo asignados a esta persona y todavía sin
    realizar — para 'Mis tareas'."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT m.id, m.tipo, m.descripcion, m.fecha_programada, m.vehiculo_id,
               v.nombre AS vehiculo_nombre
        FROM mantenimientos_vehiculo m
        JOIN vehiculos_entrega v ON v.id = m.vehiculo_id
        WHERE m.empresa_id = %s AND m.responsable_id = %s AND m.estado = 'pendiente'
        ORDER BY m.fecha_programada ASC
    """, (empresa_id, usuario_id))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def cambiar_estado_entrega(empresa_id, entrega_id, estado_nuevo, usuario_id, comentario=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT estado FROM entregas WHERE id = %s AND empresa_id = %s", (entrega_id, empresa_id))
    fila = cur.fetchone()
    if not fila:
        cur.close(); conn.close()
        return False, "Entrega no encontrada"
    estado_actual = fila["estado"]
    if estado_nuevo not in TRANSICIONES_VALIDAS_ENTREGA.get(estado_actual, set()):
        cur.close(); conn.close()
        return False, f"No se puede pasar de '{estado_actual}' a '{estado_nuevo}'"

    now = ahora().isoformat(timespec="seconds")
    campos = ["estado = %s", "actualizado_en = %s"]
    valores = [estado_nuevo, now]
    if estado_nuevo == "rechazada" and comentario:
        campos.append("motivo_rechazo = %s"); valores.append(comentario)
    if estado_nuevo == "reagendada" and comentario:
        campos.append("motivo_reagenda = %s"); valores.append(comentario)
    valores += [entrega_id, empresa_id]
    cur.execute(f"UPDATE entregas SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)

    cur.execute(
        """INSERT INTO entrega_historial (entrega_id, estatus_anterior, estatus_nuevo, comentario, usuario_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (entrega_id, estado_actual, estado_nuevo, comentario, usuario_id, now),
    )
    conn.commit()
    cur.close(); conn.close()
    return True, None


def asignar_instaladores_entrega(empresa_id, entrega_id, instalador_ids):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM entregas WHERE id = %s AND empresa_id = %s", (entrega_id, empresa_id))
    if not cur.fetchone():
        cur.close(); conn.close()
        return False
    now = ahora().isoformat(timespec="seconds")
    cur.execute("DELETE FROM entrega_instaladores WHERE entrega_id = %s", (entrega_id,))
    for instalador_id in instalador_ids:
        cur.execute(
            "INSERT INTO entrega_instaladores (entrega_id, instalador_id, asignado_en) VALUES (%s, %s, %s)",
            (entrega_id, instalador_id, now),
        )
    conn.commit()
    cur.close(); conn.close()
    return True


# ---- Plantilla de checklist de entregas (puntos que arma el administrador) ----

def listar_plantilla_checklist_entrega(empresa_id, solo_activos=False):
    conn = get_connection()
    cur = conn.cursor()
    query = "SELECT * FROM entrega_checklist_plantilla WHERE empresa_id = %s"
    params = [empresa_id]
    if solo_activos:
        query += " AND activo = TRUE"
    query += " ORDER BY orden, id"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def crear_item_plantilla_checklist_entrega(empresa_id, texto, automatico=False):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(MAX(orden), -1) + 1 AS siguiente FROM entrega_checklist_plantilla WHERE empresa_id = %s", (empresa_id,))
    orden = cur.fetchone()["siguiente"]
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO entrega_checklist_plantilla (empresa_id, texto, automatico, orden, creado_en)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, texto, automatico, orden, now),
    )
    item_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return item_id


def actualizar_item_plantilla_checklist_entrega(empresa_id, item_id, **campos_nuevos):
    permitidos = ["texto", "automatico", "activo"]
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    for k in permitidos:
        if k in campos_nuevos and campos_nuevos[k] is not None:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        valores += [item_id, empresa_id]
        cur.execute(f"UPDATE entrega_checklist_plantilla SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def eliminar_item_plantilla_checklist_entrega(empresa_id, item_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM entrega_checklist_plantilla WHERE id = %s AND empresa_id = %s", (item_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# ---- Ubicación del CEDIS y estimados de viaje (sin API de pago) ----

def obtener_config_cedis(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM entrega_configuracion WHERE empresa_id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def guardar_config_cedis(empresa_id, cedis_direccion, cedis_lat, cedis_lng):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO entrega_configuracion (empresa_id, cedis_direccion, cedis_lat, cedis_lng)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (empresa_id) DO UPDATE SET
               cedis_direccion = EXCLUDED.cedis_direccion,
               cedis_lat = EXCLUDED.cedis_lat,
               cedis_lng = EXCLUDED.cedis_lng""",
        (empresa_id, cedis_direccion, cedis_lat, cedis_lng),
    )
    conn.commit()
    cur.close(); conn.close()


def listar_entregas_cercanas(empresa_id, entrega_id, fecha_programada, lat, lng, radio_km=5):
    """Otras entregas programadas para el MISMO día, dentro de un radio (en
    línea recta) de la ubicación dada — para sugerir asignar el mismo
    instalador y ahorrar viajes."""
    if lat is None or lng is None or not fecha_programada:
        return []
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT id, folio, cliente_nombre, destino_lat, destino_lng
           FROM entregas
           WHERE empresa_id = %s AND id != %s AND fecha_programada = %s
                 AND destino_lat IS NOT NULL AND destino_lng IS NOT NULL
                 AND estado NOT IN ('entregada', 'cancelada')""",
        (empresa_id, entrega_id, fecha_programada),
    )
    candidatas = [dict(r) for r in cur.fetchall()]
    resultado = []
    for c in candidatas:
        distancia = geo.haversine_km(lat, lng, c["destino_lat"], c["destino_lng"])
        if distancia <= radio_km:
            cur.execute(
                """SELECT ei.instalador_id, u.nombre_completo
                   FROM entrega_instaladores ei JOIN users u ON u.id = ei.instalador_id
                   WHERE ei.entrega_id = %s""",
                (c["id"],),
            )
            resultado.append({
                "id": c["id"], "folio": c["folio"], "cliente_nombre": c["cliente_nombre"],
                "distancia_km": round(distancia, 1),
                "instaladores": [dict(r) for r in cur.fetchall()],
            })
    cur.close(); conn.close()
    resultado.sort(key=lambda x: x["distancia_km"])
    return resultado


def agregar_item_checklist_entrega(entrega_id, texto, obligatorio=True, agregado_en_sitio=True):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(MAX(orden), -1) + 1 AS siguiente FROM entrega_checklist_items WHERE entrega_id = %s", (entrega_id,))
    orden = cur.fetchone()["siguiente"]
    cur.execute(
        """INSERT INTO entrega_checklist_items (entrega_id, texto, orden, obligatorio, agregado_en_sitio)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (entrega_id, texto, orden, obligatorio, agregado_en_sitio),
    )
    item_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return item_id


def marcar_item_checklist_entrega(item_id, usuario_id, completado):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    if completado:
        cur.execute(
            "UPDATE entrega_checklist_items SET completado = TRUE, completado_por_id = %s, completado_en = %s WHERE id = %s",
            (usuario_id, now, item_id),
        )
    else:
        cur.execute(
            "UPDATE entrega_checklist_items SET completado = FALSE, completado_por_id = NULL, completado_en = NULL WHERE id = %s",
            (item_id,),
        )
    conn.commit()
    cur.close(); conn.close()


def eliminar_item_checklist_entrega(item_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM entrega_checklist_items WHERE id = %s", (item_id,))
    conn.commit()
    cur.close(); conn.close()


def firmar_entrega(empresa_id, entrega_id, receptor_nombre, receptor_puesto, firma_base64, usuario_id,
                    latitud=None, longitud=None):
    """Guarda la firma de conformidad del receptor y avanza la entrega a 'entregada'."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE entregas
           SET receptor_nombre = %s, receptor_puesto = %s, firma_base64 = %s, firmado_en = %s,
               latitud = %s, longitud = %s, actualizado_en = %s
           WHERE id = %s AND empresa_id = %s""",
        (receptor_nombre, receptor_puesto, firma_base64, now, latitud, longitud, now, entrega_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()
    return cambiar_estado_entrega(empresa_id, entrega_id, "entregada", usuario_id, comentario="Firmado de conformidad")


def eliminar_entrega(empresa_id, entrega_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM entregas WHERE id = %s AND empresa_id = %s", (entrega_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# ================== MARKETING ==================
# Campañas, redes sociales, presupuesto (por campaña / red / persona) y
# métricas — cada red social puede tener sus propias métricas (texto libre
# en nombre_metrica) en vez de una lista fija, porque cada plataforma mide
# cosas distintas y eso cambia con el tiempo.

_NOMBRES_PLATAFORMA = {
    "facebook": "Facebook", "instagram": "Instagram", "tiktok": "TikTok",
    "youtube": "YouTube", "linkedin": "LinkedIn", "x": "X (Twitter)",
    "google_ads": "Google Ads", "otro": "Otra",
}


# ---- Redes sociales (catálogo de cuentas) ----

def listar_redes_sociales_marketing(empresa_id, solo_activas=True):
    conn = get_connection()
    cur = conn.cursor()
    query = "SELECT * FROM redes_sociales_marketing WHERE empresa_id = %s"
    params = [empresa_id]
    if solo_activas:
        query += " AND activa = TRUE"
    query += " ORDER BY plataforma, nombre_cuenta"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def crear_red_social_marketing(empresa_id, plataforma, nombre_cuenta, url=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO redes_sociales_marketing (empresa_id, plataforma, nombre_cuenta, url) VALUES (%s, %s, %s, %s) RETURNING id",
        (empresa_id, plataforma, nombre_cuenta.strip(), url),
    )
    red_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return red_id


def actualizar_red_social_marketing(empresa_id, red_id, **campos_nuevos):
    permitidos = ["plataforma", "nombre_cuenta", "url", "activa"]
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    for k in permitidos:
        if k in campos_nuevos:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        valores += [red_id, empresa_id]
        cur.execute(f"UPDATE redes_sociales_marketing SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


# ---- Campañas ----

def listar_campanas_marketing(empresa_id, estado=None):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT c.*, u.nombre_completo AS responsable_nombre,
               COALESCE((SELECT SUM(g.monto) FROM gastos_marketing g WHERE g.campana_id = c.id), 0) AS gastado
        FROM campanas_marketing c
        LEFT JOIN users u ON u.id = c.responsable_id
        WHERE c.empresa_id = %s
    """
    params = [empresa_id]
    if estado:
        query += " AND c.estado = %s"; params.append(estado)
    query += " ORDER BY c.fecha_inicio IS NULL, c.fecha_inicio DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_campana_marketing(empresa_id, campana_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT c.*, u.nombre_completo AS responsable_nombre
        FROM campanas_marketing c
        LEFT JOIN users u ON u.id = c.responsable_id
        WHERE c.id = %s AND c.empresa_id = %s
    """, (campana_id, empresa_id))
    fila = cur.fetchone()
    if not fila:
        cur.close(); conn.close()
        return None
    campana = dict(fila)

    cur.execute("""
        SELECT cr.id, cr.red_social_id, cr.presupuesto_asignado, r.plataforma, r.nombre_cuenta
        FROM campana_redes_marketing cr JOIN redes_sociales_marketing r ON r.id = cr.red_social_id
        WHERE cr.campana_id = %s
    """, (campana_id,))
    campana["redes"] = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT g.*, r.nombre_cuenta AS red_social_nombre, u.nombre_completo AS persona_nombre
        FROM gastos_marketing g
        LEFT JOIN redes_sociales_marketing r ON r.id = g.red_social_id
        LEFT JOIN users u ON u.id = g.persona_id
        WHERE g.campana_id = %s ORDER BY g.fecha DESC
    """, (campana_id,))
    campana["gastos"] = [dict(r) for r in cur.fetchall()]
    campana["gastado"] = sum(g["monto"] for g in campana["gastos"])

    cur.close(); conn.close()
    return campana


def crear_campana_marketing(empresa_id, nombre, descripcion, fecha_inicio, fecha_fin, presupuesto_asignado,
                             responsable_id, creado_por_id, redes=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO campanas_marketing
           (empresa_id, nombre, descripcion, fecha_inicio, fecha_fin, estado, presupuesto_asignado,
            responsable_id, creado_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, 'planificacion', %s, %s, %s, %s) RETURNING id""",
        (empresa_id, nombre.strip(), descripcion, fecha_inicio, fecha_fin, presupuesto_asignado,
         responsable_id, creado_por_id, now),
    )
    campana_id = cur.fetchone()["id"]
    for r in (redes or []):
        if r.get("red_social_id"):
            cur.execute(
                "INSERT INTO campana_redes_marketing (campana_id, red_social_id, presupuesto_asignado) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (campana_id, r["red_social_id"], r.get("presupuesto_asignado")),
            )
    conn.commit()
    cur.close(); conn.close()
    return campana_id


def actualizar_campana_marketing(empresa_id, campana_id, **campos_nuevos):
    permitidos = ["nombre", "descripcion", "fecha_inicio", "fecha_fin", "estado", "presupuesto_asignado", "responsable_id"]
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    for k in permitidos:
        if k in campos_nuevos:
            campos.append(f"{k} = %s"); valores.append(campos_nuevos[k])
    if campos:
        valores += [campana_id, empresa_id]
        cur.execute(f"UPDATE campanas_marketing SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def asignar_redes_campana_marketing(campana_id, redes):
    """Reemplaza por completo qué redes están asignadas a la campaña y con
    qué presupuesto cada una."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM campana_redes_marketing WHERE campana_id = %s", (campana_id,))
    for r in (redes or []):
        if r.get("red_social_id"):
            cur.execute(
                "INSERT INTO campana_redes_marketing (campana_id, red_social_id, presupuesto_asignado) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (campana_id, r["red_social_id"], r.get("presupuesto_asignado")),
            )
    conn.commit()
    cur.close(); conn.close()


def eliminar_campana_marketing(empresa_id, campana_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM campanas_marketing WHERE id = %s AND empresa_id = %s", (campana_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# ---- Gastos / presupuesto ejecutado ----

def crear_gasto_marketing(empresa_id, concepto, monto, fecha, campana_id=None, red_social_id=None,
                           persona_id=None, creado_por_id=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO gastos_marketing
           (empresa_id, campana_id, red_social_id, persona_id, concepto, monto, fecha, creado_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, campana_id, red_social_id, persona_id, concepto.strip(), monto, fecha, creado_por_id, now),
    )
    gasto_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return gasto_id


def listar_gastos_marketing(empresa_id, campana_id=None, red_social_id=None, persona_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT g.*, c.nombre AS campana_nombre, r.nombre_cuenta AS red_social_nombre, u.nombre_completo AS persona_nombre
        FROM gastos_marketing g
        LEFT JOIN campanas_marketing c ON c.id = g.campana_id
        LEFT JOIN redes_sociales_marketing r ON r.id = g.red_social_id
        LEFT JOIN users u ON u.id = g.persona_id
        WHERE g.empresa_id = %s
    """
    params = [empresa_id]
    if campana_id:
        query += " AND g.campana_id = %s"; params.append(campana_id)
    if red_social_id:
        query += " AND g.red_social_id = %s"; params.append(red_social_id)
    if persona_id:
        query += " AND g.persona_id = %s"; params.append(persona_id)
    query += " ORDER BY g.fecha DESC, g.id DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def eliminar_gasto_marketing(empresa_id, gasto_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM gastos_marketing WHERE id = %s AND empresa_id = %s", (gasto_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


def resumen_presupuesto_marketing(empresa_id):
    """Total gastado agrupado 3 formas — por campaña, por red social y por
    persona — para la vista de presupuesto."""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT c.id, c.nombre, c.presupuesto_asignado, COALESCE(SUM(g.monto), 0) AS gastado
        FROM campanas_marketing c LEFT JOIN gastos_marketing g ON g.campana_id = c.id
        WHERE c.empresa_id = %s GROUP BY c.id, c.nombre, c.presupuesto_asignado ORDER BY gastado DESC
    """, (empresa_id,))
    por_campana = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT r.id, r.plataforma, r.nombre_cuenta, COALESCE(SUM(g.monto), 0) AS gastado
        FROM redes_sociales_marketing r LEFT JOIN gastos_marketing g ON g.red_social_id = r.id
        WHERE r.empresa_id = %s GROUP BY r.id, r.plataforma, r.nombre_cuenta ORDER BY gastado DESC
    """, (empresa_id,))
    por_red = [dict(r) for r in cur.fetchall()]

    cur.execute("""
        SELECT u.id, u.nombre_completo, COALESCE(SUM(g.monto), 0) AS gastado
        FROM gastos_marketing g JOIN users u ON u.id = g.persona_id
        WHERE g.empresa_id = %s GROUP BY u.id, u.nombre_completo ORDER BY gastado DESC
    """, (empresa_id,))
    por_persona = [dict(r) for r in cur.fetchall()]

    cur.close(); conn.close()
    return {"por_campana": por_campana, "por_red": por_red, "por_persona": por_persona}


# ---- Métricas por red social ----

def crear_metrica_marketing(empresa_id, red_social_id, fecha, nombre_metrica, valor, campana_id=None,
                             registrado_por_id=None):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO metricas_marketing
           (empresa_id, red_social_id, campana_id, fecha, nombre_metrica, valor, registrado_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, red_social_id, campana_id, fecha, nombre_metrica.strip(), valor, registrado_por_id, now),
    )
    metrica_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return metrica_id


def listar_metricas_marketing(empresa_id, red_social_id=None, campana_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT m.*, r.plataforma, r.nombre_cuenta AS red_social_nombre, c.nombre AS campana_nombre
        FROM metricas_marketing m
        JOIN redes_sociales_marketing r ON r.id = m.red_social_id
        LEFT JOIN campanas_marketing c ON c.id = m.campana_id
        WHERE m.empresa_id = %s
    """
    params = [empresa_id]
    if red_social_id:
        query += " AND m.red_social_id = %s"; params.append(red_social_id)
    if campana_id:
        query += " AND m.campana_id = %s"; params.append(campana_id)
    query += " ORDER BY m.fecha DESC, m.id DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def eliminar_metrica_marketing(empresa_id, metrica_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM metricas_marketing WHERE id = %s AND empresa_id = %s", (metrica_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# =============================================================================
# COTIZADOR (dentro de Checador de precio): cotizaciones jaladas de Microsip
# o creadas desde cero, editables (agregar/quitar artículos de Microsip o
# manuales), guardadas en la app.
# =============================================================================

NOMBRES_ESTATUS_COTIZACION = {
    "creada": "Creada",
    "viva": "Cotización viva",
    "posible_venta": "Posible venta",
    "vendida": "Vendida",
    "perdida": "Perdida",
    "vencida": "Vencida",
}


def _calcular_vigencia_habil(fecha_inicio, dias_habiles=5):
    """Cuenta días hábiles (lunes a viernes, sin calendario de
    festivos) a partir de fecha_inicio (date) y regresa la fecha límite."""
    fecha = fecha_inicio
    contados = 0
    while contados < dias_habiles:
        fecha += timedelta(days=1)
        if fecha.weekday() < 5:
            contados += 1
    return fecha


def _registrar_bitacora_cotizacion(cur, cotizacion_id, usuario_id, accion, detalle=None):
    cur.execute(
        "INSERT INTO cotizacion_bitacora (cotizacion_id, usuario_id, accion, detalle, fecha) VALUES (%s, %s, %s, %s, %s)",
        (cotizacion_id, usuario_id, accion, detalle, ahora().isoformat(timespec="seconds")),
    )


def listar_bitacora_cotizacion(empresa_id, cotizacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM cotizaciones WHERE id = %s AND empresa_id = %s", (cotizacion_id, empresa_id))
    if not cur.fetchone():
        cur.close(); conn.close()
        return None
    cur.execute("""
        SELECT b.id, b.accion, b.detalle, b.fecha, u.nombre_completo AS usuario_nombre
        FROM cotizacion_bitacora b
        LEFT JOIN users u ON u.id = b.usuario_id
        WHERE b.cotizacion_id = %s
        ORDER BY b.id DESC
    """, (cotizacion_id,))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def cambiar_estatus_cotizacion(empresa_id, cotizacion_id, usuario_id, estatus):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT estatus FROM cotizaciones WHERE id = %s AND empresa_id = %s", (cotizacion_id, empresa_id))
    fila = cur.fetchone()
    if not fila:
        cur.close(); conn.close()
        return None
    cur.execute("UPDATE cotizaciones SET estatus = %s, actualizado_en = %s WHERE id = %s",
                (estatus, ahora().isoformat(timespec="seconds"), cotizacion_id))
    nombre_anterior = NOMBRES_ESTATUS_COTIZACION.get(fila["estatus"], fila["estatus"])
    nombre_nuevo = NOMBRES_ESTATUS_COTIZACION.get(estatus, estatus)
    _registrar_bitacora_cotizacion(cur, cotizacion_id, usuario_id, "estatus", f"{nombre_anterior} → {nombre_nuevo}")
    conn.commit()
    resultado = obtener_cotizacion(empresa_id, cotizacion_id, _conn_cur=(conn, cur))
    cur.close(); conn.close()
    return resultado


def programar_seguimiento_cotizacion(empresa_id, cotizacion_id, usuario_id, fecha_seguimiento):
    """fecha_seguimiento: 'YYYY-MM-DD' o None para quitar el seguimiento."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM cotizaciones WHERE id = %s AND empresa_id = %s", (cotizacion_id, empresa_id))
    if not cur.fetchone():
        cur.close(); conn.close()
        return None
    cur.execute("UPDATE cotizaciones SET fecha_seguimiento = %s, actualizado_en = %s WHERE id = %s",
                (fecha_seguimiento, ahora().isoformat(timespec="seconds"), cotizacion_id))
    detalle = f"Programado para {fecha_seguimiento}" if fecha_seguimiento else "Seguimiento quitado"
    _registrar_bitacora_cotizacion(cur, cotizacion_id, usuario_id, "seguimiento", detalle)
    conn.commit()
    resultado = obtener_cotizacion(empresa_id, cotizacion_id, _conn_cur=(conn, cur))
    cur.close(); conn.close()
    return resultado


def _iniciales_usuario(cur, usuario_id):
    """Iniciales para el folio: una letra por cada palabra del nombre
    completo (ej. 'David Huerta' -> 'DH'); si el nombre es una sola
    palabra, toma sus primeras 2 letras. Si no hay usuario o nombre,
    usa 'CT' como respaldo genérico."""
    if usuario_id:
        cur.execute("SELECT nombre_completo FROM users WHERE id = %s", (usuario_id,))
        row = cur.fetchone()
        nombre = (row["nombre_completo"] if row else "") or ""
    else:
        nombre = ""
    palabras = [p for p in nombre.strip().split() if p]
    if len(palabras) >= 2:
        iniciales = "".join(p[0] for p in palabras).upper()
    elif len(palabras) == 1:
        iniciales = palabras[0][:2].upper()
    else:
        iniciales = "CT"
    return iniciales


def _next_folio_cotizacion(cur, empresa_id, iniciales):
    # El consecutivo es POR INICIALES (cada persona tiene su propia
    # numeración: DH-0001, DH-0002... JM-0001...), no un folio único
    # compartido por toda la empresa.
    cur.execute(
        "SELECT folio FROM cotizaciones WHERE empresa_id = %s AND folio LIKE %s",
        (empresa_id, f"{iniciales}-%"),
    )
    maximo = 0
    for row in cur.fetchall():
        try:
            numero = int(row["folio"].split("-")[-1])
            maximo = max(maximo, numero)
        except (ValueError, AttributeError, IndexError, TypeError):
            continue
    return f"{iniciales}-{maximo + 1:04d}"


def _guardar_items_cotizacion(cur, cotizacion_id, items):
    cur.execute("DELETE FROM cotizacion_items WHERE cotizacion_id = %s", (cotizacion_id,))
    for i, item in enumerate(items):
        cur.execute("""
            INSERT INTO cotizacion_items (cotizacion_id, articulo_id, clave, nombre, cantidad, precio_unitario, orden, descuento_pct, nota)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (cotizacion_id, item.get("articulo_id"), item.get("clave"), item["nombre"],
              item["cantidad"], item["precio_unitario"], i, item.get("descuento_pct") or 0, item.get("nota") or None))


def _subtotal_item(item):
    """Cantidad x precio unitario, con el descuento por artículo (%) ya aplicado."""
    bruto = float(item["cantidad"]) * float(item["precio_unitario"])
    descuento_pct = float(item.get("descuento_pct") or 0)
    return bruto * (1 - descuento_pct / 100)


def cotizacion_lleva_unidad_peymar(items):
    """¿La cotización trae una unidad dental (sillón) Peymar? Solo a esas se les
    ofrece mandar la galería de colores de tapicería por WhatsApp."""
    import unicodedata
    for i in items or []:
        n = unicodedata.normalize("NFD", str(i.get("nombre") or "")).encode("ascii", "ignore").decode().upper()
        if "PEYMAR" in n and ("UNIDAD" in n or "SILLON" in n):
            return True
    return False


def _enriquecer_cotizacion(cur, cotizacion):
    cur.execute("""
        SELECT id, articulo_id, clave, nombre, cantidad, precio_unitario, descuento_pct, nota
        FROM cotizacion_items WHERE cotizacion_id = %s ORDER BY orden
    """, (cotizacion["id"],))
    cotizacion["items"] = [dict(r) for r in cur.fetchall()]
    cotizacion["total"] = sum(_subtotal_item(i) for i in cotizacion["items"])
    cotizacion["lleva_unidad_peymar"] = cotizacion_lleva_unidad_peymar(cotizacion["items"])
    cur.execute("SELECT 1 FROM cotizacion_imagen_visual WHERE cotizacion_id = %s", (cotizacion["id"],))
    cotizacion["tiene_imagen_visual"] = cur.fetchone() is not None
    cur.execute("SELECT numero_guia, paqueteria FROM estafeta_guias WHERE cotizacion_id = %s ORDER BY id DESC LIMIT 1", (cotizacion["id"],))
    g = cur.fetchone()
    cotizacion["guia_estafeta"] = g["numero_guia"] if g else None
    cotizacion["guia_paqueteria"] = g["paqueteria"] if g else None
    # Para el pie del PDF: el/los teléfono(s) del usuario que la creó, y los
    # de la sucursal (interna de la app, sucursales_reparacion — no la de
    # Microsip) donde está dado de alta ese usuario.
    cotizacion["creador_sucursal_nombre"] = None
    cotizacion["creador_sucursal_telefonos"] = None
    if cotizacion.get("creador_sucursal_id"):
        cur.execute("SELECT nombre, telefonos FROM sucursales_reparacion WHERE id = %s", (cotizacion["creador_sucursal_id"],))
        suc = cur.fetchone()
        if suc:
            cotizacion["creador_sucursal_nombre"] = suc["nombre"]
            cotizacion["creador_sucursal_telefonos"] = suc["telefonos"]
    return cotizacion


def crear_cotizacion(empresa_id, creado_por_id, cliente_nombre, cliente_direccion, cliente_telefono,
                      folio_microsip_origen, notas, items, tipo_cliente="publico", meses_msi=None,
                      oportunidad_id=None):
    conn = get_connection()
    cur = conn.cursor()
    ahora_iso = ahora().isoformat(timespec="seconds")
    iniciales = _iniciales_usuario(cur, creado_por_id)
    folio = _next_folio_cotizacion(cur, empresa_id, iniciales)
    vigencia_hasta = _calcular_vigencia_habil(ahora().date())
    cur.execute("""
        INSERT INTO cotizaciones (empresa_id, folio, cliente_nombre, cliente_direccion, cliente_telefono,
                                   folio_microsip_origen, notas, creado_por_id, creado_en, actualizado_en, tipo_cliente, meses_msi,
                                   vigencia_hasta, oportunidad_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """, (empresa_id, folio, cliente_nombre, cliente_direccion, cliente_telefono,
          folio_microsip_origen, notas, creado_por_id, ahora_iso, ahora_iso, tipo_cliente, meses_msi,
          vigencia_hasta, oportunidad_id))
    cotizacion_id = cur.fetchone()["id"]
    _guardar_items_cotizacion(cur, cotizacion_id, items)
    _registrar_bitacora_cotizacion(cur, cotizacion_id, creado_por_id, "creada", f"Folio {folio}")
    conn.commit()
    resultado = obtener_cotizacion(empresa_id, cotizacion_id, _conn_cur=(conn, cur))
    cur.close(); conn.close()
    return resultado


def listar_cotizaciones(empresa_id, creado_por_id=None, oportunidad_id=None):
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT c.*, u.nombre_completo AS creado_por_nombre,
               u.telefono_whatsapp AS creador_telefono, u.sucursal_id AS creador_sucursal_id,
               o.titulo AS crm_oportunidad_titulo, cl.nombre AS crm_cliente_nombre, cl.id AS crm_cliente_id
        FROM cotizaciones c
        LEFT JOIN users u ON u.id = c.creado_por_id
        LEFT JOIN crm_oportunidades o ON o.id = c.oportunidad_id
        LEFT JOIN crm_clientes cl ON cl.id = o.cliente_id
        WHERE c.empresa_id = %s
    """
    params = [empresa_id]
    if creado_por_id:
        query += " AND c.creado_por_id = %s"
        params.append(creado_por_id)
    if oportunidad_id:
        query += " AND c.oportunidad_id = %s"
        params.append(oportunidad_id)
    query += " ORDER BY c.id DESC"
    cur.execute(query, params)
    cotizaciones = [dict(r) for r in cur.fetchall()]
    for c in cotizaciones:
        _enriquecer_cotizacion(cur, c)
    cur.close(); conn.close()
    return cotizaciones


def obtener_cotizacion(empresa_id, cotizacion_id, _conn_cur=None):
    conn, cur = _conn_cur if _conn_cur else (get_connection(), None)
    if cur is None:
        cur = conn.cursor()
    cur.execute("""
        SELECT c.*, u.nombre_completo AS creado_por_nombre,
               u.telefono_whatsapp AS creador_telefono, u.sucursal_id AS creador_sucursal_id,
               o.titulo AS crm_oportunidad_titulo, cl.nombre AS crm_cliente_nombre, cl.id AS crm_cliente_id
        FROM cotizaciones c
        LEFT JOIN users u ON u.id = c.creado_por_id
        LEFT JOIN crm_oportunidades o ON o.id = c.oportunidad_id
        LEFT JOIN crm_clientes cl ON cl.id = o.cliente_id
        WHERE c.id = %s AND c.empresa_id = %s
    """, (cotizacion_id, empresa_id))
    row = cur.fetchone()
    resultado = _enriquecer_cotizacion(cur, dict(row)) if row else None
    if not _conn_cur:
        cur.close(); conn.close()
    return resultado


def actualizar_cotizacion(empresa_id, cotizacion_id, cliente_nombre, cliente_direccion, cliente_telefono, notas, items, tipo_cliente="publico", meses_msi=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM cotizaciones WHERE id = %s AND empresa_id = %s", (cotizacion_id, empresa_id))
    if not cur.fetchone():
        cur.close(); conn.close()
        return None
    cur.execute("""
        UPDATE cotizaciones SET cliente_nombre = %s, cliente_direccion = %s, cliente_telefono = %s,
                                 notas = %s, actualizado_en = %s, tipo_cliente = %s, meses_msi = %s
        WHERE id = %s
    """, (cliente_nombre, cliente_direccion, cliente_telefono, notas,
          ahora().isoformat(timespec="seconds"), tipo_cliente, meses_msi, cotizacion_id))
    _guardar_items_cotizacion(cur, cotizacion_id, items)
    conn.commit()
    resultado = obtener_cotizacion(empresa_id, cotizacion_id, _conn_cur=(conn, cur))
    cur.close(); conn.close()
    return resultado


def eliminar_cotizacion(empresa_id, cotizacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM cotizaciones WHERE id = %s AND empresa_id = %s", (cotizacion_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# ---- Cotizador visual: equipos armables + imagen armada por cotización ----

def listar_kits_visual(empresa_id, incluir_inactivos=False):
    """Lista SIN el config (que trae todas las fotos) — solo lo necesario
    para mostrar las tarjetas de elegir equipo."""
    conn = get_connection()
    cur = conn.cursor()
    query = """SELECT id, nombre, activo, miniatura, actualizado_en
               FROM cotizador_visual_kits WHERE empresa_id = %s"""
    if not incluir_inactivos:
        query += " AND activo = TRUE"
    query += " ORDER BY nombre"
    cur.execute(query, (empresa_id,))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def obtener_kit_visual(empresa_id, kit_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, nombre, activo, config_json, actualizado_en
                   FROM cotizador_visual_kits WHERE id = %s AND empresa_id = %s""", (kit_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    kit = dict(row)
    try:
        kit["config"] = json.loads(kit.pop("config_json") or "{}")
    except (ValueError, TypeError):
        kit["config"] = {}
    return kit


def guardar_kit_visual(empresa_id, kit_id, nombre, activo, miniatura, config, usuario_id):
    """Crea (kit_id None) o actualiza un equipo. Regresa el id, o None si
    kit_id no existe en esa empresa."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    if kit_id:
        cur.execute("""UPDATE cotizador_visual_kits
                       SET nombre = %s, activo = %s, miniatura = %s, config_json = %s,
                           actualizado_por_id = %s, actualizado_en = %s
                       WHERE id = %s AND empresa_id = %s RETURNING id""",
                    (nombre, activo, miniatura, json.dumps(config), usuario_id, now, kit_id, empresa_id))
    else:
        cur.execute("""INSERT INTO cotizador_visual_kits
                       (empresa_id, nombre, activo, miniatura, config_json, actualizado_por_id, actualizado_en)
                       VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                    (empresa_id, nombre, activo, miniatura, json.dumps(config), usuario_id, now))
    row = cur.fetchone()
    conn.commit()
    cur.close(); conn.close()
    return row["id"] if row else None


def eliminar_kit_visual(empresa_id, kit_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM cotizador_visual_kits WHERE id = %s AND empresa_id = %s", (kit_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


def guardar_imagen_visual_cotizacion(cotizacion_id, imagen_base64, config=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO cotizacion_imagen_visual (cotizacion_id, imagen_base64, config_json)
                   VALUES (%s, %s, %s)
                   ON CONFLICT (cotizacion_id) DO UPDATE
                   SET imagen_base64 = EXCLUDED.imagen_base64, config_json = EXCLUDED.config_json""",
                (cotizacion_id, imagen_base64, json.dumps(config) if config is not None else None))
    conn.commit()
    cur.close(); conn.close()


def obtener_imagen_visual_cotizacion(cotizacion_id):
    """Regresa la imagen armada (texto base64, puede venir como Data URL)
    o None si la cotización no se hizo desde el Cotizador visual."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT imagen_base64 FROM cotizacion_imagen_visual WHERE cotizacion_id = %s", (cotizacion_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return row["imagen_base64"] if row else None


def generar_token_impresion_cotizacion(empresa_id, cotizacion_id):
    """Token público para la liga corta que la app Star PassPRNT usa para
    ir a buscar el recibo por su cuenta (ver generar_token_seguimiento_entrega,
    mismo patrón). Se genera uno nuevo cada vez que se pide imprimir, para no
    dejar ligas viejas de cotizaciones ya editadas circulando indefinidamente."""
    import secrets
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM cotizaciones WHERE id = %s AND empresa_id = %s", (cotizacion_id, empresa_id))
    if not cur.fetchone():
        cur.close(); conn.close()
        return None
    token = secrets.token_urlsafe(24)
    cur.execute("UPDATE cotizaciones SET token_impresion = %s WHERE id = %s", (token, cotizacion_id))
    conn.commit()
    cur.close(); conn.close()
    return token


def obtener_cotizacion_por_token_impresion(token):
    """Para la ruta pública que consulta la app Star PassPRNT (sin login)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, empresa_id FROM cotizaciones WHERE token_impresion = %s", (token,))
    fila = cur.fetchone()
    if not fila:
        cur.close(); conn.close()
        return None
    resultado = obtener_cotizacion(fila["empresa_id"], fila["id"], _conn_cur=(conn, cur))
    cur.close(); conn.close()
    return resultado


# ---- Promociones ----

def _guardar_items_promocion(cur, promocion_id, items):
    cur.execute("DELETE FROM promocion_items WHERE promocion_id = %s", (promocion_id,))
    for i, item in enumerate(items):
        cur.execute("""
            INSERT INTO promocion_items (promocion_id, articulo_id, clave, nombre, cantidad, precio_promocional, orden)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (promocion_id, item.get("articulo_id"), item.get("clave"), item["nombre"],
              item["cantidad"], item["precio_promocional"], i))


def _enriquecer_promocion(cur, promocion):
    cur.execute("""
        SELECT id, articulo_id, clave, nombre, cantidad, precio_promocional
        FROM promocion_items WHERE promocion_id = %s ORDER BY orden
    """, (promocion["id"],))
    promocion["items"] = [dict(r) for r in cur.fetchall()]
    return promocion


def crear_promocion(empresa_id, creado_por_id, nombre, descripcion, imagen_base64, items):
    conn = get_connection()
    cur = conn.cursor()
    ahora_iso = ahora().isoformat(timespec="seconds")
    cur.execute("""
        INSERT INTO promociones (empresa_id, nombre, descripcion, imagen_base64, creado_por_id, creado_en, actualizado_en)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """, (empresa_id, nombre, descripcion, imagen_base64, creado_por_id, ahora_iso, ahora_iso))
    promocion_id = cur.fetchone()["id"]
    _guardar_items_promocion(cur, promocion_id, items)
    conn.commit()
    resultado = obtener_promocion(empresa_id, promocion_id, _conn_cur=(conn, cur))
    cur.close(); conn.close()
    return resultado


def listar_promociones(empresa_id, solo_activas=False):
    conn = get_connection()
    cur = conn.cursor()
    query = "SELECT * FROM promociones WHERE empresa_id = %s"
    params = [empresa_id]
    if solo_activas:
        query += " AND activa = TRUE"
    query += " ORDER BY id DESC"
    cur.execute(query, params)
    promociones = [dict(r) for r in cur.fetchall()]
    for p in promociones:
        _enriquecer_promocion(cur, p)
    cur.close(); conn.close()
    return promociones


def obtener_promocion(empresa_id, promocion_id, _conn_cur=None):
    conn, cur = _conn_cur if _conn_cur else (get_connection(), None)
    if cur is None:
        cur = conn.cursor()
    cur.execute("SELECT * FROM promociones WHERE id = %s AND empresa_id = %s", (promocion_id, empresa_id))
    row = cur.fetchone()
    resultado = _enriquecer_promocion(cur, dict(row)) if row else None
    if not _conn_cur:
        cur.close(); conn.close()
    return resultado


def actualizar_promocion(empresa_id, promocion_id, nombre, descripcion, imagen_base64, items, activa=True):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM promociones WHERE id = %s AND empresa_id = %s", (promocion_id, empresa_id))
    if not cur.fetchone():
        cur.close(); conn.close()
        return None
    cur.execute("""
        UPDATE promociones SET nombre = %s, descripcion = %s, imagen_base64 = %s, activa = %s, actualizado_en = %s
        WHERE id = %s
    """, (nombre, descripcion, imagen_base64, activa, ahora().isoformat(timespec="seconds"), promocion_id))
    _guardar_items_promocion(cur, promocion_id, items)
    conn.commit()
    resultado = obtener_promocion(empresa_id, promocion_id, _conn_cur=(conn, cur))
    cur.close(); conn.close()
    return resultado


def eliminar_promocion(empresa_id, promocion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM promociones WHERE id = %s AND empresa_id = %s", (promocion_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# ---- Ventas: clientes desde la app de iPad + WhatsApp automático (Meta) ----

def _solo_digitos_sql(columna):
    return f"right(regexp_replace(coalesce({columna}, ''), '[^0-9]', '', 'g'), 10)"


def buscar_cliente_crm_por_ultimos10(empresa_id, ultimos10):
    """Busca un cliente del CRM por los últimos 10 dígitos del teléfono (sin
    importar si se guardó con espacios, guiones o con +52)."""
    if not ultimos10 or len(ultimos10) < 10:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"SELECT * FROM crm_clientes WHERE empresa_id = %s AND {_solo_digitos_sql('telefono')} = %s ORDER BY id LIMIT 1",
        (empresa_id, ultimos10),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def listar_clientes_ventas(empresa_id, buscar=None, solo_creados_por=None, limite=60):
    conn = get_connection()
    cur = conn.cursor()
    condiciones = ["c.empresa_id = %s"]
    valores = [empresa_id]
    if solo_creados_por:
        condiciones.append("c.creado_por_id = %s"); valores.append(solo_creados_por)
    for palabra in (buscar or "").split():
        condiciones.append("(c.nombre ILIKE %s OR c.telefono ILIKE %s OR c.email ILIKE %s)")
        comodin = f"%{palabra}%"
        valores += [comodin, comodin, comodin]
    valores.append(limite)
    cur.execute(
        f"""SELECT c.id, c.nombre, c.tipo, c.telefono, c.email, c.giro, c.notas, c.creado_en,
                   u.nombre_completo AS creado_por_nombre,
                   (SELECT w.estatus FROM whatsapp_envios w WHERE w.cliente_crm_id = c.id ORDER BY w.id DESC LIMIT 1) AS whatsapp_estatus,
                   (SELECT w.creado_en FROM whatsapp_envios w WHERE w.cliente_crm_id = c.id ORDER BY w.id DESC LIMIT 1) AS whatsapp_fecha,
                   (SELECT COUNT(*) FROM cotizaciones q WHERE q.cliente_crm_id = c.id) AS cotizaciones
            FROM crm_clientes c
            LEFT JOIN users u ON u.id = c.creado_por_id
            WHERE {' AND '.join(condiciones)}
            ORDER BY c.id DESC
            LIMIT %s""",
        valores,
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def vincular_cotizacion_cliente_crm(empresa_id, cotizacion_id, cliente_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """UPDATE cotizaciones SET cliente_crm_id = %s
           WHERE id = %s AND empresa_id = %s
             AND EXISTS (SELECT 1 FROM crm_clientes WHERE id = %s AND empresa_id = %s)""",
        (cliente_id, cotizacion_id, empresa_id, cliente_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def registrar_envio_whatsapp(empresa_id, tipo, telefono, estatus, usuario_id=None, cliente_crm_id=None,
                             cotizacion_id=None, wamid=None, error=None):
    conn = get_connection()
    cur = conn.cursor()
    ts = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO whatsapp_envios (empresa_id, cliente_crm_id, cotizacion_id, telefono, tipo, wamid,
                                        estatus, error, usuario_id, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, cliente_crm_id, cotizacion_id, telefono, tipo, wamid, estatus, error, usuario_id, ts, ts),
    )
    envio_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return envio_id


_ORDEN_ESTATUS_WHATSAPP = {"enviando": 0, "error": 0, "sent": 1, "delivered": 2, "read": 3, "failed": 4}


def actualizar_envio_whatsapp_por_wamid(wamid, estatus, error=None):
    """Aviso del webhook de Meta. No regresa un estatus para atrás (a veces
    'delivered' llega después de 'read')."""
    if not wamid or not estatus:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, estatus, empresa_id, cliente_crm_id, cotizacion_id FROM whatsapp_envios WHERE wamid = %s", (wamid,))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    actual = _ORDEN_ESTATUS_WHATSAPP.get(row["estatus"], 0)
    nuevo = _ORDEN_ESTATUS_WHATSAPP.get(estatus, 0)
    if nuevo >= actual:
        cur.execute("UPDATE whatsapp_envios SET estatus = %s, error = COALESCE(%s, error), actualizado_en = %s WHERE id = %s",
                    (estatus, error, ahora().isoformat(timespec="seconds"), row["id"]))
        conn.commit()
    resultado = dict(row)
    cur.close(); conn.close()
    return resultado


def empresa_de_ultimo_envio_whatsapp(ultimos10):
    """Para mensajes que el cliente nos contesta: a qué empresa/cliente le
    escribimos por última vez a ese número."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"SELECT empresa_id, cliente_crm_id FROM whatsapp_envios WHERE {_solo_digitos_sql('telefono')} = %s ORDER BY id DESC LIMIT 1",
        (ultimos10,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def ultimo_envio_whatsapp_cotizacion(cotizacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT estatus, error, creado_en FROM whatsapp_envios WHERE cotizacion_id = %s ORDER BY id DESC LIMIT 1",
                (cotizacion_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


# ---- Aceptación de cotizaciones: datos fiscales y flete de instalación ----

CAMPOS_FISCALES_CLIENTE = ("rfc", "razon_social", "regimen_fiscal", "uso_cfdi", "codigo_postal",
                           "domicilio_fiscal", "municipio", "estado", "correo_factura", "requiere_factura")


def asegurar_cliente_de_cotizacion(empresa_id, cotizacion, usuario_id):
    """Regresa el id del cliente del CRM de la cotización. Si no tiene, lo
    busca por teléfono o lo da de alta (prospecto), y lo liga."""
    if cotizacion.get("cliente_crm_id"):
        return cotizacion["cliente_crm_id"]
    ult10 = "".join(ch for ch in (cotizacion.get("cliente_telefono") or "") if ch.isdigit())[-10:]
    cliente = buscar_cliente_crm_por_ultimos10(empresa_id, ult10) if len(ult10) == 10 else None
    cliente_id = cliente["id"] if cliente else crear_cliente_crm(
        empresa_id, cotizacion["cliente_nombre"], "prospecto", cotizacion.get("cliente_telefono"),
        None, cotizacion.get("cliente_direccion"), None, usuario_id)
    vincular_cotizacion_cliente_crm(empresa_id, cotizacion["id"], cliente_id)
    cotizacion["cliente_crm_id"] = cliente_id
    return cliente_id


def guardar_datos_fiscales_cliente(empresa_id, cliente_id, datos):
    """datos: solo las llaves que se quieren cambiar (de CAMPOS_FISCALES_CLIENTE)."""
    campos = [(k, datos[k]) for k in CAMPOS_FISCALES_CLIENTE if k in datos]
    if not campos:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"UPDATE crm_clientes SET {', '.join(f'{k} = %s' for k, _ in campos)}, actualizado_en = %s "
        "WHERE id = %s AND empresa_id = %s",
        [v for _, v in campos] + [ahora().isoformat(timespec="seconds"), cliente_id, empresa_id],
    )
    conn.commit()
    cur.close(); conn.close()


def guardar_constancia_fiscal(cliente_id, nombre_archivo, archivo_base64, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO crm_constancias_fiscales (cliente_id, nombre_archivo, archivo_base64, subido_por_id, subido_en)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (cliente_id) DO UPDATE SET nombre_archivo = EXCLUDED.nombre_archivo,
               archivo_base64 = EXCLUDED.archivo_base64, subido_por_id = EXCLUDED.subido_por_id,
               subido_en = EXCLUDED.subido_en""",
        (cliente_id, nombre_archivo, archivo_base64, usuario_id, ahora().isoformat(timespec="seconds")),
    )
    conn.commit()
    cur.close(); conn.close()


def obtener_constancia_fiscal(empresa_id, cliente_id, con_archivo=False):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"""SELECT k.nombre_archivo, k.subido_en{', k.archivo_base64' if con_archivo else ''}
            FROM crm_constancias_fiscales k JOIN crm_clientes c ON c.id = k.cliente_id
            WHERE k.cliente_id = %s AND c.empresa_id = %s""",
        (cliente_id, empresa_id),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def marcar_cotizacion_aceptada(empresa_id, cotizacion_id, usuario_id, requiere_factura, marcar_vendida=True):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT estatus, aceptada_en FROM cotizaciones WHERE id = %s AND empresa_id = %s",
                (cotizacion_id, empresa_id))
    fila = cur.fetchone()
    if not fila:
        cur.close(); conn.close()
        return None
    ts = ahora().isoformat(timespec="seconds")
    cur.execute("UPDATE cotizaciones SET aceptada_en = COALESCE(aceptada_en, %s), requiere_factura = %s, actualizado_en = %s WHERE id = %s",
                (ts, bool(requiere_factura), ts, cotizacion_id))
    detalle = "Con factura" if requiere_factura else "Sin factura"
    if marcar_vendida and fila["estatus"] != "vendida":
        cur.execute("UPDATE cotizaciones SET estatus = 'vendida' WHERE id = %s", (cotizacion_id,))
        detalle += f" · {NOMBRES_ESTATUS_COTIZACION.get(fila['estatus'], fila['estatus'])} → Vendida"
    _registrar_bitacora_cotizacion(cur, cotizacion_id, usuario_id,
                                   "aceptada" if not fila["aceptada_en"] else "datos de facturación", detalle)
    conn.commit()
    resultado = obtener_cotizacion(empresa_id, cotizacion_id, _conn_cur=(conn, cur))
    cur.close(); conn.close()
    return resultado


def poner_item_flete_cotizacion(empresa_id, cotizacion_id, usuario_id, nombre_item, horas, precio_hora, nota, info):
    """Agrega (o reemplaza, si ya había) el renglón del flete al final."""
    conn = get_connection()
    cur = conn.cursor()
    cotizacion = obtener_cotizacion(empresa_id, cotizacion_id, _conn_cur=(conn, cur))
    if not cotizacion:
        cur.close(); conn.close()
        return None
    items = [dict(i) for i in cotizacion["items"] if (i.get("nombre") or "").strip() != nombre_item]
    items.append({"articulo_id": None, "clave": "FLETE", "nombre": nombre_item, "cantidad": horas,
                  "precio_unitario": precio_hora, "descuento_pct": 0, "nota": nota})
    _guardar_items_cotizacion(cur, cotizacion_id, items)
    cur.execute("UPDATE cotizaciones SET flete_json = %s, actualizado_en = %s WHERE id = %s",
                (json.dumps(info, ensure_ascii=False), ahora().isoformat(timespec="seconds"), cotizacion_id))
    _registrar_bitacora_cotizacion(cur, cotizacion_id, usuario_id, "flete", f"{horas} h × ${float(precio_hora):,.2f} — {nota}")
    conn.commit()
    resultado = obtener_cotizacion(empresa_id, cotizacion_id, _conn_cur=(conn, cur))
    cur.close(); conn.close()
    return resultado


def obtener_flete_precio_hora(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT flete_precio_hora FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return float(row["flete_precio_hora"] or 0) if row else 0.0


def guardar_flete_json_cotizacion(empresa_id, cotizacion_id, info):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE cotizaciones SET flete_json = %s WHERE id = %s AND empresa_id = %s",
                (json.dumps(info, ensure_ascii=False), cotizacion_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def guardar_flete_precio_hora(empresa_id, precio):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET flete_precio_hora = %s WHERE id = %s", (precio, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Paquetería Estafeta ----

CAMPOS_ORIGEN_ESTAFETA = ("nombre", "contacto", "telefono", "calle", "numero", "colonia", "cp", "ciudad", "estado", "referencia", "activo")


def obtener_estafeta_margen(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT estafeta_margen_pct FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return float(row["estafeta_margen_pct"] or 0) if row else 0.0


def guardar_estafeta_margen(empresa_id, margen):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET estafeta_margen_pct = %s WHERE id = %s", (margen, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def listar_origenes_estafeta(empresa_id, solo_activos=False):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM estafeta_origenes WHERE empresa_id = %s" + (" AND activo" if solo_activos else "")
                + " ORDER BY nombre", (empresa_id,))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def obtener_origen_estafeta(empresa_id, origen_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM estafeta_origenes WHERE id = %s AND empresa_id = %s", (origen_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def guardar_origen_estafeta(empresa_id, datos, origen_id=None):
    valores = [datos.get(c) for c in CAMPOS_ORIGEN_ESTAFETA]
    conn = get_connection()
    cur = conn.cursor()
    if origen_id:
        cur.execute("UPDATE estafeta_origenes SET " + ", ".join(f"{c} = %s" for c in CAMPOS_ORIGEN_ESTAFETA)
                    + " WHERE id = %s AND empresa_id = %s RETURNING *", valores + [origen_id, empresa_id])
    else:
        cur.execute("INSERT INTO estafeta_origenes (empresa_id, " + ", ".join(CAMPOS_ORIGEN_ESTAFETA) + ") VALUES (%s, "
                    + ", ".join(["%s"] * len(CAMPOS_ORIGEN_ESTAFETA)) + ") RETURNING *", [empresa_id] + valores)
    row = cur.fetchone()
    conn.commit()
    cur.close(); conn.close()
    return dict(row) if row else None


def eliminar_origen_estafeta(empresa_id, origen_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM estafeta_origenes WHERE id = %s AND empresa_id = %s", (origen_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def guardar_envio_json_cotizacion(empresa_id, cotizacion_id, info):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE cotizaciones SET envio_json = %s WHERE id = %s AND empresa_id = %s",
                (json.dumps(info, ensure_ascii=False), cotizacion_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def obtener_margenes_paqueteria(empresa_id):
    """{clave_paqueteria: % de margen}. Estafeta toma el margen viejo si no tiene uno propio."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT estafeta_margen_pct, paqueteria_margenes_json FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return {}
    try:
        m = json.loads(row["paqueteria_margenes_json"]) if row["paqueteria_margenes_json"] else {}
    except ValueError:
        m = {}
    m = {k: float(v or 0) for k, v in m.items()}
    m.setdefault("estafeta", float(row["estafeta_margen_pct"] or 0))
    return m


def guardar_margenes_paqueteria(empresa_id, margenes):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET paqueteria_margenes_json = %s, estafeta_margen_pct = %s WHERE id = %s",
                (json.dumps(margenes), float(margenes.get("estafeta", 0)), empresa_id))
    conn.commit()
    cur.close(); conn.close()


def guardar_guia_estafeta(empresa_id, cotizacion_id, usuario_id, g, servicio, origen, destino, paquete,
                          paqueteria="estafeta", nombre_paqueteria="Estafeta"):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO estafeta_guias (empresa_id, cotizacion_id, numero_guia, codigo_rastreo, servicio, pdf_base64,
                       origen_json, destino_json, paquete_json, simulada, creado_por_id, creado_en, paqueteria)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, cotizacion_id, g["guia"], g.get("codigo_rastreo"), servicio, g["pdf_base64"],
                 json.dumps(origen, ensure_ascii=False), json.dumps(destino, ensure_ascii=False),
                 json.dumps(paquete), bool(g.get("simulada")), usuario_id, ahora().isoformat(timespec="seconds"), paqueteria))
    nuevo = cur.fetchone()["id"]
    if cotizacion_id:
        _registrar_bitacora_cotizacion(cur, cotizacion_id, usuario_id, f"guía {nombre_paqueteria}",
                                       f"{g['guia']}{' (SIMULADA)' if g.get('simulada') else ''} — {servicio or ''}")
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def listar_guias_estafeta(empresa_id, cotizacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, cotizacion_id, numero_guia, codigo_rastreo, servicio, simulada, ultimo_estatus,
                          destino_json, paquete_json, creado_en, paqueteria
                   FROM estafeta_guias WHERE empresa_id = %s AND cotizacion_id = %s ORDER BY id DESC""",
                (empresa_id, cotizacion_id))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def obtener_guia_estafeta(empresa_id, guia_id, con_pdf=False):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT *" + ("" if con_pdf else ", NULL AS pdf_base64") + " FROM estafeta_guias WHERE id = %s AND empresa_id = %s",
                (guia_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def guardar_estatus_guia_estafeta(guia_id, estatus):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE estafeta_guias SET ultimo_estatus = %s WHERE id = %s", (estatus, guia_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Escritura a Microsip al aceptar cotizaciones ----

def obtener_config_microsip_escritura(empresa_id):
    """Config de conexión + usuario de escritura (con contraseñas: uso interno)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT microsip_host, microsip_puerto, microsip_ruta_db, microsip_usuario, microsip_password,
                          microsip_escritura_activa, microsip_escritura_usuario, microsip_escritura_password,
                          microsip_articulo_flete_id, microsip_articulo_flete_nombre,
                          lab_microsip_activa, lab_microsip_sucursal_id, lab_microsip_sucursal_nombre,
                          lab_microsip_almacen_id, lab_microsip_almacen_nombre, lab_microsip_usuario,
                          lab_microsip_articulos_json,
                          rh_vac_microsip_activa, rh_vac_microsip_estatus, rh_vac_microsip_usuario,
                          rh_incap_codigos_json
                   FROM empresas WHERE id = %s""", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return _aplicar_microsip_pruebas(empresa_id, dict(row)) if row else None


def guardar_config_microsip_escritura(empresa_id, activa, usuario, password=None,
                                      articulo_flete_id=None, articulo_flete_nombre=None):
    """password=None -> no la toca; '' -> la borra."""
    conn = get_connection()
    cur = conn.cursor()
    campos = ["microsip_escritura_activa = %s", "microsip_escritura_usuario = %s",
              "microsip_articulo_flete_id = %s", "microsip_articulo_flete_nombre = %s"]
    valores = [bool(activa), usuario or None, articulo_flete_id, articulo_flete_nombre]
    if password is not None:
        campos.append("microsip_escritura_password = %s"); valores.append(password or None)
    cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", valores + [empresa_id])
    conn.commit()
    cur.close(); conn.close()


def guardar_config_microsip_laboratorio(empresa_id, activa, sucursal_id, sucursal_nombre, almacen_id, almacen_nombre,
                                        usuario, articulos):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE empresas SET lab_microsip_activa = %s, lab_microsip_sucursal_id = %s, lab_microsip_sucursal_nombre = %s,
                          lab_microsip_almacen_id = %s, lab_microsip_almacen_nombre = %s, lab_microsip_usuario = %s,
                          lab_microsip_articulos_json = %s WHERE id = %s""",
                (bool(activa), sucursal_id, sucursal_nombre, almacen_id, almacen_nombre, usuario,
                 json.dumps(articulos or {}, ensure_ascii=False), empresa_id))
    conn.commit()
    cur.close(); conn.close()


def guardar_config_vacaciones_microsip(empresa_id, activa, estatus, usuario):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE empresas SET rh_vac_microsip_activa = %s, rh_vac_microsip_estatus = %s, rh_vac_microsip_usuario = %s
                   WHERE id = %s""", (bool(activa), estatus, usuario, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def crear_solicitud_vacaciones_microsip(empresa_id, usuario_id, fecha_inicio, dias, descripcion=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO vacaciones_microsip_solicitudes (empresa_id, usuario_id, fecha_inicio, dias, descripcion, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, usuario_id, fecha_inicio, dias, descripcion, ahora().isoformat(timespec="seconds")))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def _filas_vac_ms(cur):
    filas = []
    for r in cur.fetchall():
        d = dict(r)
        d["fecha_inicio"] = d["fecha_inicio"].isoformat() if d.get("fecha_inicio") else None
        d["dias"] = float(d["dias"]) if d.get("dias") is not None else None
        d["dias_extra"] = float(d.get("dias_extra") or 0)
        # La firma de la encargada no viaja en las listas (pesa): solo si ya firmó.
        d["firmada_lider"] = bool(d.pop("firma_lider_base64", None))
        if d.get("firma_lider_parecido") is not None:
            d["firma_lider_parecido"] = float(d["firma_lider_parecido"])
        filas.append(d)
    return filas


def listar_solicitudes_vacaciones_microsip(empresa_id, usuario_id=None, estado=None):
    conn = get_connection()
    cur = conn.cursor()
    query = """SELECT v.*, u.nombre_completo AS usuario_nombre, u.puesto AS usuario_puesto, u.numero_empleado,
                      r.nombre_completo AS resuelto_por_nombre, c.nombre_completo AS cancelada_por_nombre
               FROM vacaciones_microsip_solicitudes v
               JOIN users u ON u.id = v.usuario_id
               LEFT JOIN users r ON r.id = v.resuelto_por_id
               LEFT JOIN users c ON c.id = v.cancelada_por_id
               WHERE v.empresa_id = %s"""
    params = [empresa_id]
    if usuario_id:
        query += " AND v.usuario_id = %s"; params.append(usuario_id)
    if estado:
        query += " AND v.estado = %s"; params.append(estado)
    query += " ORDER BY v.fecha_inicio DESC, v.id DESC"
    cur.execute(query, params)
    filas = _filas_vac_ms(cur)
    cur.close(); conn.close()
    return filas


def obtener_solicitud_vacaciones_microsip(empresa_id, solicitud_id):
    filas = [f for f in listar_solicitudes_vacaciones_microsip(empresa_id) if f["id"] == solicitud_id]
    return filas[0] if filas else None


def resolver_solicitud_vacaciones_microsip(solicitud_id, admin_id, estado, respuesta_admin=None, microsip_vacacion_id=None,
                                           microsip_base=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE vacaciones_microsip_solicitudes SET estado = %s, respuesta_admin = %s, resuelto_por_id = %s,
                          resuelto_en = %s, microsip_vacacion_id = %s, microsip_base = %s, microsip_error = NULL
                   WHERE id = %s AND estado = 'pendiente'""",
                (estado, respuesta_admin, admin_id, ahora().isoformat(timespec="seconds"), microsip_vacacion_id,
                 microsip_base, solicitud_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def asignar_vacaciones_manual(empresa_id, usuario_id, dias, nota, asignado_por_id, detalle=None):
    """RH le pone a mano los días disponibles a un empleado (desde hoy cuenta lo que se apruebe después).
    detalle: el renglón del Excel de control de vacaciones (dict), si se cargó desde ahí."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO vacaciones_asignaciones (empresa_id, usuario_id, dias, nota, asignado_por_id, creado_en, detalle)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, usuario_id, dias, nota, asignado_por_id, ahora().isoformat(timespec="seconds"),
                 json.dumps(detalle, ensure_ascii=False) if detalle else None))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def actualizar_detalle_asignacion(asignacion_id, detalle):
    """Cambia los datos del control (lo que RH editó a mano) sin crear otra asignación: los días tomados se siguen
    contando desde la misma fecha."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE vacaciones_asignaciones SET detalle = %s WHERE id = %s",
                (json.dumps(detalle, ensure_ascii=False) if detalle else None, asignacion_id))
    conn.commit()
    cur.close(); conn.close()


def asignaciones_vacaciones(empresa_id, usuario_id=None):
    """Historial de asignaciones (la más nueva primero)."""
    conn = get_connection()
    cur = conn.cursor()
    q = """SELECT a.*, u.nombre_completo AS asignado_por_nombre FROM vacaciones_asignaciones a
           LEFT JOIN users u ON u.id = a.asignado_por_id WHERE a.empresa_id = %s"""
    params = [empresa_id]
    if usuario_id:
        q += " AND a.usuario_id = %s"; params.append(usuario_id)
    cur.execute(q + " ORDER BY a.id DESC", params)
    filas = [dict(f) for f in cur.fetchall()]
    cur.close(); conn.close()
    for f in filas:
        f["dias"] = float(f["dias"])
        try:
            f["detalle"] = json.loads(f["detalle"]) if f.get("detalle") else None
        except ValueError:
            f["detalle"] = None
    return filas


def _saldo_manual(asignacion, solicitudes):
    """Disponibles = días asignados − aprobadas DESPUÉS de asignarlos. Las pendientes se apartan (no se pueden volver
    a pedir) pero no se dan por tomadas hasta que RH las apruebe."""
    if not asignacion:
        return {"asignados": None, "asignado_en": None, "nota": None, "asignado_por_nombre": None, "detalle": None,
                "tomados": 0.0, "pendientes": round(sum(s["dias"] or 0 for s in solicitudes if s["estado"] == "pendiente"), 2),
                "disponibles": 0.0, "para_pedir": 0.0}
    desde = asignacion["creado_en"]
    # Los días extra que regaló la empresa (dias_extra) no salen de lo asignado.
    tomados = sum((s["dias"] or 0) - (s.get("dias_extra") or 0) for s in solicitudes
                  if s["estado"] == "aprobada" and (s.get("resuelto_en") or "") >= desde)
    pendientes = sum(s["dias"] or 0 for s in solicitudes if s["estado"] == "pendiente")
    disp = asignacion["dias"] - tomados
    return {"asignados": asignacion["dias"], "asignado_en": desde, "nota": asignacion.get("nota"),
            "asignado_por_nombre": asignacion.get("asignado_por_nombre"), "detalle": asignacion.get("detalle"),
            "tomados": round(tomados, 2), "pendientes": round(pendientes, 2),
            "disponibles": round(disp, 2), "para_pedir": round(max(disp - pendientes, 0), 2)}


def saldo_vacaciones_manual(empresa_id, usuario_id):
    asig = asignaciones_vacaciones(empresa_id, usuario_id)
    return _saldo_manual(asig[0] if asig else None, listar_solicitudes_vacaciones_microsip(empresa_id, usuario_id))


def saldos_vacaciones_manual(empresa_id):
    """Para RH → Vacaciones → Días por empleado: todas las personas activas con su saldo."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, nombre_completo, puesto, numero_empleado FROM users
                   WHERE empresa_id = %s AND activo AND rol <> 'master' ORDER BY nombre_completo""", (empresa_id,))
    personas = [dict(f) for f in cur.fetchall()]
    cur.close(); conn.close()
    ultima = {}
    for a in asignaciones_vacaciones(empresa_id):
        ultima.setdefault(a["usuario_id"], a)
    sols = {}
    for s in listar_solicitudes_vacaciones_microsip(empresa_id):
        sols.setdefault(s["usuario_id"], []).append(s)
    for p in personas:
        p.update(_saldo_manual(ultima.get(p["id"]), sols.get(p["id"], [])))
    return personas


def marcar_error_solicitud_vacaciones_microsip(solicitud_id, error):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE vacaciones_microsip_solicitudes SET microsip_error = %s WHERE id = %s", ((error or "")[:2000], solicitud_id))
    conn.commit()
    cur.close(); conn.close()


def cancelar_vacacion_por_rh(tabla, registro_id, admin_id, motivo):
    """RH cancela una vacación pendiente o aprobada. tabla: 'microsip' | 'ajuste'."""
    nombre = "vacaciones_microsip_solicitudes" if tabla == "microsip" else "vacaciones_ajuste_usuario"
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"""UPDATE {nombre} SET estado_antes_cancelar = estado, estado = 'cancelada', cancelada_por_id = %s,
                           cancelada_en = %s, motivo_cancelacion = %s, respuesta_admin = %s
                    WHERE id = %s AND estado IN ('pendiente', 'aprobada')""",
                (admin_id, ahora().isoformat(timespec="seconds"), motivo, f"Cancelada por RH: {motivo}", registro_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


TEXTO_VAC_BORRADA_MICROSIP = "Se borró directamente en Microsip"


def cancelar_vacacion_borrada_en_microsip(solicitud_id):
    """Una vacación aprobada cuyo folio ya no existe en Microsip (la borraron allá): queda cancelada aquí también."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE vacaciones_microsip_solicitudes SET estado_antes_cancelar = estado, estado = 'cancelada',
                          cancelada_por_id = NULL, cancelada_en = %s, motivo_cancelacion = %s,
                          respuesta_admin = 'Cancelada en Microsip'
                   WHERE id = %s AND estado = 'aprobada'""",
                (ahora().isoformat(timespec="seconds"), TEXTO_VAC_BORRADA_MICROSIP, solicitud_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def cancelar_vacacion_por_persona(tabla, registro_id, usuario_id, motivo, estados=("pendiente",)):
    """La persona cancela SUS vacaciones. tabla: 'microsip' | 'ajuste'. Queda quién y por qué,
    igual que cuando cancela RH (estado_antes_cancelar, cancelada_por_id, motivo_cancelacion)."""
    nombre = "vacaciones_microsip_solicitudes" if tabla == "microsip" else "vacaciones_ajuste_usuario"
    texto = f"Cancelada por la persona{': ' + motivo if motivo else ''}"
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"""UPDATE {nombre} SET estado_antes_cancelar = estado, estado = 'cancelada', cancelada_por_id = %s,
                           cancelada_en = %s, motivo_cancelacion = %s, respuesta_admin = %s
                    WHERE id = %s AND usuario_id = %s AND estado IN ({','.join(['%s'] * len(estados))})""",
                (usuario_id, ahora().isoformat(timespec="seconds"), motivo or "Cancelada por la persona", texto,
                 registro_id, usuario_id, *estados))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def cancelar_solicitud_vacaciones_microsip(solicitud_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE vacaciones_microsip_solicitudes SET estado = 'cancelada', resuelto_en = %s
                   WHERE id = %s AND usuario_id = %s AND estado = 'pendiente'""",
                (ahora().isoformat(timespec="seconds"), solicitud_id, usuario_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def guardar_datos_factura_trabajo_laboratorio(trabajo_id, datos):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE trabajos_laboratorio SET datos_factura_json = %s WHERE id = %s",
                (json.dumps(datos, ensure_ascii=False) if datos else None, trabajo_id))
    conn.commit()
    cur.close(); conn.close()


def marcar_factura_trabajo_laboratorio(trabajo_id, datos, microsip_pendiente):
    """El estudiante pidió factura después de crear el pedido."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE trabajos_laboratorio SET requiere_factura = TRUE, datos_factura_json = %s,
                          microsip_factura_pendiente = %s WHERE id = %s""",
                (json.dumps(datos, ensure_ascii=False), bool(microsip_pendiente), trabajo_id))
    conn.commit()
    cur.close(); conn.close()


def marcar_factura_microsip_lista(trabajo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE trabajos_laboratorio SET microsip_factura_pendiente = FALSE, microsip_error = NULL WHERE id = %s",
                (trabajo_id,))
    conn.commit()
    cur.close(); conn.close()


def reemplazar_piezas_laboratorio(trabajo_id, piezas):
    """Borra las piezas del trabajo y pone las nuevas (el estudiante editó su pedido antes de pagar)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM laboratorio_piezas WHERE trabajo_id = %s", (trabajo_id,))
    for p in piezas:
        cur.execute("""INSERT INTO laboratorio_piezas (trabajo_id, diente, tipo_trabajo, material, color, notas, costo)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (trabajo_id, p.get("diente"), p.get("tipo_trabajo"), p.get("material"), p.get("color"), p.get("notas"), p.get("costo") or 0))
    cur.execute("UPDATE trabajos_laboratorio SET actualizado_en = %s WHERE id = %s", (ahora().isoformat(timespec="seconds"), trabajo_id))
    conn.commit()
    cur.close(); conn.close()


def olvidar_microsip_trabajo_laboratorio(trabajo_id):
    """Quita la liga con la cotización de Microsip (para volver a mandar el pedido editado)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE trabajos_laboratorio SET microsip_docto_id = NULL, microsip_folio = NULL, microsip_enviada_en = NULL,
                          microsip_error = NULL WHERE id = %s""", (trabajo_id,))
    conn.commit()
    cur.close(); conn.close()


def marcar_trabajo_laboratorio_microsip(trabajo_id, docto_id=None, folio=None, error=None):
    conn = get_connection()
    cur = conn.cursor()
    if folio:
        cur.execute("""UPDATE trabajos_laboratorio SET microsip_docto_id = %s, microsip_folio = %s, microsip_enviada_en = %s,
                              microsip_error = NULL WHERE id = %s""",
                    (docto_id, folio, ahora().isoformat(timespec="seconds"), trabajo_id))
    else:
        cur.execute("UPDATE trabajos_laboratorio SET microsip_error = %s WHERE id = %s", ((error or "")[:2000] or None, trabajo_id))
    conn.commit()
    cur.close(); conn.close()


def obtener_datos_fiscales_usuario(usuario_id):
    """Últimos datos fiscales que usó (para prellenar) + si tiene constancia."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT datos_fiscales_json, constancia_fiscal_nombre, microsip_cliente_id, nombre_completo, email,
                          telefono_whatsapp FROM users WHERE id = %s""", (usuario_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    r = dict(row)
    try:
        r["datos"] = json.loads(r.pop("datos_fiscales_json") or "null") or {}
    except (TypeError, ValueError):
        r["datos"] = {}
    return r


def guardar_datos_fiscales_usuario(usuario_id, datos, constancia_base64=None, constancia_nombre=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET datos_fiscales_json = %s WHERE id = %s", (json.dumps(datos, ensure_ascii=False), usuario_id))
    if constancia_base64:
        cur.execute("UPDATE users SET constancia_fiscal_base64 = %s, constancia_fiscal_nombre = %s WHERE id = %s",
                    (constancia_base64, constancia_nombre or "constancia.pdf", usuario_id))
    conn.commit()
    cur.close(); conn.close()


def obtener_constancia_fiscal_usuario(usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT constancia_fiscal_base64, constancia_fiscal_nombre FROM users WHERE id = %s", (usuario_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row and row["constancia_fiscal_base64"] else None


def ligar_usuario_microsip(usuario_id, microsip_cliente_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET microsip_cliente_id = %s WHERE id = %s", (microsip_cliente_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def marcar_cotizacion_microsip(empresa_id, cotizacion_id, usuario_id, docto_id=None, folio=None, error=None,
                               cliente_crm_id=None, microsip_cliente_id=None, detalle=None):
    """Guarda el resultado del envío a Microsip (folio o error) y liga el
    cliente del CRM con su cliente de Microsip."""
    conn = get_connection()
    cur = conn.cursor()
    ts = ahora().isoformat(timespec="seconds")
    if folio:
        cur.execute("""UPDATE cotizaciones SET microsip_docto_id = %s, microsip_folio = %s, microsip_enviada_en = %s,
                              microsip_error = NULL WHERE id = %s AND empresa_id = %s""",
                    (docto_id, folio, ts, cotizacion_id, empresa_id))
        _registrar_bitacora_cotizacion(cur, cotizacion_id, usuario_id, "microsip", detalle or f"Cotización {folio} creada en Microsip")
    else:
        cur.execute("UPDATE cotizaciones SET microsip_error = %s WHERE id = %s AND empresa_id = %s",
                    ((error or "")[:2000], cotizacion_id, empresa_id))
    if cliente_crm_id and microsip_cliente_id:
        cur.execute("UPDATE crm_clientes SET microsip_cliente_id = %s, actualizado_en = %s WHERE id = %s AND empresa_id = %s",
                    (microsip_cliente_id, ts, cliente_crm_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Asistencia (reloj checador / BioTime) ----

from datetime import date as _date_asis

def empresa_por_token_checador(token):
    if not token or len(token) < 20:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, nombre FROM empresas WHERE checador_token = %s", (token,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def config_checador(empresa_id, crear_token=False):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT checador_token, checador_ultima_sync, checador_ultimo_equipo, checador_horario_json FROM empresas WHERE id = %s",
                (empresa_id,))
    row = dict(cur.fetchone() or {})
    if crear_token and not row.get("checador_token"):
        row["checador_token"] = secrets.token_urlsafe(32)
        cur.execute("UPDATE empresas SET checador_token = %s WHERE id = %s", (row["checador_token"], empresa_id))
        conn.commit()
    cur.close(); conn.close()
    try:
        row["horario"] = json.loads(row.get("checador_horario_json") or "null")
    except ValueError:
        row["horario"] = None
    return row


def regenerar_token_checador(empresa_id):
    token = secrets.token_urlsafe(32)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET checador_token = %s WHERE id = %s", (token, empresa_id))
    conn.commit()
    cur.close(); conn.close()
    return token


def guardar_horario_default_checador(empresa_id, horario):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET checador_horario_json = %s WHERE id = %s", (json.dumps(horario), empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Checador desde la app (selfie + ubicación) ----

def checadas_app_dia(usuario_id, dia):
    """dia: date. Checadas de la app de esa persona ese día (sin foto)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, tipo, fecha_hora, lat, lng, precision_m, cara_detectada, revision
                   FROM checador_app WHERE usuario_id = %s AND fecha_hora >= %s AND fecha_hora < %s ORDER BY fecha_hora""",
                (usuario_id, dia, dia + timedelta(days=1)))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def registrar_checada_app(empresa_id, usuario_id, tipo, etiqueta, lat, lng, precision_m, foto_base64, cara_detectada):
    """Guarda la checada y, si la persona tiene número de empleado, la suma a
    rh_checadas (origen 'app') para que salga en Asistencia como las del reloj."""
    conn = get_connection()
    cur = conn.cursor()
    ahora_dt = ahora().replace(microsecond=0)
    if ahora_dt.tzinfo is not None:
        ahora_dt = ahora_dt.replace(tzinfo=None)
    ts = ahora_dt.isoformat(timespec="seconds")
    cur.execute("""INSERT INTO checador_app (empresa_id, usuario_id, tipo, fecha_hora, lat, lng, precision_m, foto_base64, cara_detectada, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, usuario_id, tipo, ahora_dt, lat, lng, precision_m, foto_base64, cara_detectada, ts))
    nuevo = cur.fetchone()["id"]
    cur.execute("SELECT numero_empleado, nombre_completo FROM users WHERE id = %s", (usuario_id,))
    u = cur.fetchone()
    if u and (u["numero_empleado"] or "").strip():
        cur.execute(
            """INSERT INTO rh_checadas (empresa_id, codigo_empleado, nombre_checador, fecha_hora, tipo, dispositivo, area, origen, equipo, creado_en)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'app', %s, %s)
               ON CONFLICT (empresa_id, codigo_empleado, fecha_hora) DO NOTHING""",
            (empresa_id, u["numero_empleado"].strip(), u["nombre_completo"], ahora_dt, etiqueta[:40], "App Mark·Inc",
             (f"{lat:.5f},{lng:.5f}" if lat is not None and lng is not None else None), "app", ts))
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def listar_checadas_app(empresa_id, desde, hasta, usuario_id=None):
    """desde/hasta: date incluyentes. Sin la foto (pesa)."""
    conn = get_connection()
    cur = conn.cursor()
    q = """SELECT c.id, c.usuario_id, u.nombre_completo, u.numero_empleado, s.nombre AS sucursal, c.tipo, c.fecha_hora,
                  c.lat, c.lng, c.precision_m, c.cara_detectada, c.revision, c.revision_nota, r.nombre_completo AS revisado_por_nombre
           FROM checador_app c JOIN users u ON u.id = c.usuario_id
           LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
           LEFT JOIN users r ON r.id = c.revisado_por
           WHERE c.empresa_id = %s AND c.fecha_hora >= %s AND c.fecha_hora < %s"""
    params = [empresa_id, desde, hasta + timedelta(days=1)]
    if usuario_id:
        q += " AND c.usuario_id = %s"; params.append(usuario_id)
    cur.execute(q + " ORDER BY c.fecha_hora DESC", params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def hay_checadas_app(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 AS x FROM checador_app WHERE empresa_id = %s LIMIT 1", (empresa_id,))
    r = cur.fetchone() is not None
    cur.close(); conn.close()
    return r


def obtener_checada_app(empresa_id, checada_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT c.*, u.nombre_completo, u.foto_checador FROM checador_app c JOIN users u ON u.id = c.usuario_id
                   WHERE c.id = %s AND c.empresa_id = %s""", (checada_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def revisar_checada_app(empresa_id, checada_id, revision, nota, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE checador_app SET revision = %s, revision_nota = %s, revisado_por = %s, revisado_en = %s
                   WHERE id = %s AND empresa_id = %s""",
                (revision, nota, usuario_id, ahora().isoformat(timespec="seconds"), checada_id, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def usuarios_checador(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id, u.nombre_completo, u.numero_empleado, s.nombre AS sucursal,
                          (u.foto_checador IS NOT NULL AND u.foto_checador <> '') AS tiene_foto, u.foto_checador_en
                   FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.activo = TRUE AND u.acceso_checador = TRUE ORDER BY u.nombre_completo""",
                (empresa_id,))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def guardar_foto_checador(empresa_id, usuario_id, foto_base64):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET foto_checador = %s, foto_checador_en = %s WHERE id = %s AND empresa_id = %s",
                (foto_base64, ahora().isoformat(timespec="seconds"), usuario_id, empresa_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def foto_checador_usuario(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT foto_checador, acceso_checador FROM users WHERE id = %s AND empresa_id = %s", (usuario_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def guardar_checadas(empresa_id, checadas, origen, equipo=None):
    """checadas: [{codigo, nombre, fecha_hora(datetime), tipo, dispositivo, area}]. Regresa cuántas eran nuevas."""
    if not checadas:
        return 0
    conn = get_connection()
    cur = conn.cursor()
    ts = ahora().isoformat(timespec="seconds")
    nuevas = 0
    for c in checadas:
        cur.execute(
            """INSERT INTO rh_checadas (empresa_id, codigo_empleado, nombre_checador, fecha_hora, tipo, dispositivo, area, origen, equipo, creado_en)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (empresa_id, codigo_empleado, fecha_hora) DO NOTHING""",
            (empresa_id, c["codigo"], (c.get("nombre") or None), c["fecha_hora"], (str(c.get("tipo"))[:40] if c.get("tipo") else None),
             (str(c.get("dispositivo"))[:80] if c.get("dispositivo") else None), (str(c.get("area"))[:80] if c.get("area") else None),
             origen, equipo, ts),
        )
        nuevas += cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return nuevas


def checador_adms(sn):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM rh_checadores WHERE sn = %s", ((sn or "").strip().upper(),))
    r = cur.fetchone()
    cur.close(); conn.close()
    return dict(r) if r else None


def conexion_checador_adms(sn, ip, info=None):
    """Registra que el checador se conectó (lo crea sin empresa si es nuevo)."""
    sn = (sn or "").strip().upper()[:40]
    if not sn:
        return None
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO rh_checadores (sn, ultima_conexion, ultima_ip, info, creado_en) VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (sn) DO UPDATE SET ultima_conexion = EXCLUDED.ultima_conexion, ultima_ip = EXCLUDED.ultima_ip,
             info = COALESCE(EXCLUDED.info, rh_checadores.info)
           RETURNING *""",
        (sn, ts, (ip or "")[:60] or None, (info or "")[:500] or None, ts))
    r = dict(cur.fetchone())
    conn.commit()
    cur.close(); conn.close()
    return r


def sumar_checadas_adms(sn, nuevas, ultima):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checadores SET total_checadas = total_checadas + %s,
                   ultima_checada = GREATEST(COALESCE(ultima_checada, ''), %s) WHERE sn = %s""",
                (nuevas, ultima or "", sn))
    conn.commit()
    cur.close(); conn.close()


def listar_checadores_adms(empresa_id):
    """Los de la empresa y los que se conectaron sin vincular (últimos 30 días)."""
    limite = (ahora() - timedelta(days=30)).isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, empresa_id, sn, nombre, sucursal, activo, ultima_conexion, ultima_ip, ultima_checada, total_checadas, creado_en
                   FROM rh_checadores WHERE empresa_id = %s OR (empresa_id IS NULL AND ultima_conexion >= %s)
                   ORDER BY empresa_id NULLS FIRST, sucursal, sn""", (empresa_id, limite))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def guardar_checador_adms(empresa_id, sn, nombre, sucursal, activo=True):
    """Alta o vinculación de un checador a la empresa. Error si ya es de otra."""
    sn = (sn or "").strip().upper()[:40]
    actual = checador_adms(sn)
    if actual and actual.get("empresa_id") not in (None, empresa_id):
        raise ValueError("Ese número de serie ya está dado de alta en otra empresa.")
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO rh_checadores (empresa_id, sn, nombre, sucursal, activo, creado_en) VALUES (%s, %s, %s, %s, %s, %s)
           ON CONFLICT (sn) DO UPDATE SET empresa_id = EXCLUDED.empresa_id, nombre = EXCLUDED.nombre,
             sucursal = EXCLUDED.sucursal, activo = EXCLUDED.activo
           RETURNING *""",
        (empresa_id, sn, nombre, sucursal, activo, ts))
    r = dict(cur.fetchone())
    conn.commit()
    cur.close(); conn.close()
    return r


def asegurar_gente_checador(empresa_id, sn, codigos):
    """Da de alta (checador, número) de las personas que van checando."""
    if not codigos:
        return
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    for c in set(codigos):
        cur.execute("""INSERT INTO rh_checador_gente (empresa_id, sn, codigo, actualizado_en) VALUES (%s, %s, %s, %s)
                       ON CONFLICT (empresa_id, sn, codigo) DO NOTHING""", (empresa_id, sn, c[:40], ts))
    conn.commit()
    cur.close(); conn.close()


def guardar_info_gente_checador(empresa_id, sn, personas, plantillas=None):
    """personas: [{codigo, nombre?, foto?, datos_usuario?}]; plantillas: [{codigo, tabla, indice, linea}] — lo que manda el checador."""
    if not personas and not plantillas:
        return 0
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    for p in personas:
        cur.execute("""INSERT INTO rh_checador_gente (empresa_id, sn, codigo, nombre_checador, foto, foto_en, datos_usuario, en_checador, actualizado_en)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (empresa_id, sn, codigo) DO UPDATE SET
                         nombre_checador = COALESCE(EXCLUDED.nombre_checador, rh_checador_gente.nombre_checador),
                         foto = COALESCE(EXCLUDED.foto, rh_checador_gente.foto),
                         foto_en = COALESCE(EXCLUDED.foto_en, rh_checador_gente.foto_en),
                         datos_usuario = COALESCE(EXCLUDED.datos_usuario, rh_checador_gente.datos_usuario),
                         en_checador = rh_checador_gente.en_checador OR EXCLUDED.en_checador,
                         actualizado_en = EXCLUDED.actualizado_en""",
                    (empresa_id, sn, str(p["codigo"])[:40], (p.get("nombre") or "")[:120] or None,
                     p.get("foto"), ts if p.get("foto") else None, p.get("datos_usuario"), bool(p.get("datos_usuario")), ts))
    for t in plantillas or []:
        cur.execute("""INSERT INTO rh_checador_plantillas (empresa_id, sn, codigo, tabla, indice, linea, actualizado_en)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (empresa_id, sn, codigo, tabla, indice) DO UPDATE SET linea = EXCLUDED.linea, actualizado_en = EXCLUDED.actualizado_en""",
                    (empresa_id, sn, t["codigo"][:40], t["tabla"], t["indice"][:40], t["linea"], ts))
    conn.commit()
    cur.close(); conn.close()
    return len(personas)


def _clave_nave(t):
    """'NAVE 4 – 5', 'nave 4-5', 'Nave  4/5' -> 'nave 4-5' (sin mayúsculas, espacios ni tipos de guion)."""
    t = str(t or "").strip().lower()
    t = re.sub(r"\s*[-–—/·,y]\s*(?=\d)", "-", t)   # 4 – 5 / 4/5 / 4 y 5 -> 4-5
    return " ".join(t.split())


def _naves_en_texto(texto, sucursales):
    """'Nave 4-5' cuando existen 'Nave 4' y 'Nave 5' -> esas dos (checador compartido)."""
    m = re.match(r"^(.*?)(\d+(?:-\d+)+)$", _clave_nave(texto))
    if not m:
        return []
    base = m.group(1).strip()
    por_nombre = {_clave_nave(x["nombre"]): x for x in sucursales}
    halladas = [por_nombre.get(f"{base} {n}".strip()) for n in m.group(2).split("-")]
    return [x for x in halladas if x] if all(halladas) else []


def naves_de_checadores(empresa_id):
    """Sucursales (naves) de la empresa y, por checador, a qué sucursal
    corresponde según el texto "Sucursal" del checador (sin importar
    mayúsculas ni espacios)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, nombre FROM sucursales_reparacion WHERE empresa_id = %s AND activo ORDER BY nombre", (empresa_id,))
    sucursales = [dict(x) for x in cur.fetchall()]
    cur.execute("SELECT sn, nombre, sucursal FROM rh_checadores WHERE empresa_id = %s AND activo ORDER BY sn", (empresa_id,))
    checadores = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    por_nombre = {_clave_nave(x["nombre"]): x for x in sucursales}
    for k in checadores:
        suc = por_nombre.get(_clave_nave(k.get("sucursal")))
        k["sucursal_id"] = suc["id"] if suc else None
        k["sucursal_nombre"] = suc["nombre"] if suc else None
        # Checador compartido por varias naves (ej. "Nave 4-5"): no cambia la nave de su gente.
        k["naves_compartidas"] = [x["nombre"] for x in _naves_en_texto(k.get("sucursal"), sucursales)] if not suc else []
    return {"sucursales": sucursales, "checadores": checadores}


def asignar_naves_por_checador(empresa_id, usuario_ids=None, sns=None, aplicar=True, solo_sin_sucursal=False):
    """A cada persona ligada a un checador le pone como sucursal (nave) la
    del checador donde está. Si está en varios checadores (ej. después de
    "Red de checadores" todos quedan en todos), su nave principal es donde
    tiene más checadas (últimos 90 días, luego histórico). Si todavía no
    tiene checadas: la de su checador original (no la copia de la red); si
    tiene varias y su nave actual es una de ellas, se respeta la actual.
    usuario_ids / sns: limitar a esas personas o a la gente de esos checadores.
    solo_sin_sucursal: lo automático (lo que manda el checador, ligar solo) solo
    llena a quien NO tiene sucursal; nunca cambia la que RH ya puso a mano.
    Regresa {"cambios": [...], "sin_cambio": n, "checadores_sin_nave": [...]}."""
    naves = naves_de_checadores(empresa_id)
    nave_de_sn = {k["sn"]: k["sucursal_id"] for k in naves["checadores"] if k["sucursal_id"]}
    nombre_suc = {x["id"]: x["nombre"] for x in naves["sucursales"]}
    sin_nave = [{"sn": k["sn"], "nombre": k.get("nombre") or k["sn"], "sucursal": k.get("sucursal") or ""}
                for k in naves["checadores"] if not k["sucursal_id"]]
    resultado = {"cambios": [], "sin_cambio": 0, "checadores_sin_nave": sin_nave}
    if not nave_de_sn:
        return resultado
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("""SELECT g.id, g.usuario_id, g.sn, g.codigo, g.creado_por_red
                       FROM rh_checador_gente g
                       WHERE g.empresa_id = %s AND g.usuario_id IS NOT NULL AND g.baja_en IS NULL AND g.sn = ANY(%s)""",
                    (empresa_id, list(nave_de_sn)))
        filas = [dict(x) for x in cur.fetchall()]
        if sns:
            sns = {str(x).strip().upper() for x in sns}
            quienes = {f["usuario_id"] for f in filas if f["sn"] in sns}
            filas = [f for f in filas if f["usuario_id"] in quienes]
        if usuario_ids is not None:
            ids = {int(x) for x in usuario_ids}
            filas = [f for f in filas if f["usuario_id"] in ids]
        if not filas:
            return resultado
        cur.execute("""SELECT equipo, codigo_empleado, COUNT(*) AS total,
                              COUNT(*) FILTER (WHERE fecha_hora >= NOW() - INTERVAL '90 days') AS recientes
                       FROM rh_checadas WHERE empresa_id = %s AND equipo = ANY(%s)
                       GROUP BY equipo, codigo_empleado""", (empresa_id, list({f["sn"] for f in filas})))
        checadas = {(x["equipo"], x["codigo_empleado"]): (x["recientes"], x["total"]) for x in cur.fetchall()}
        cur.execute("SELECT id, nombre_completo, sucursal_id FROM users WHERE empresa_id = %s AND id = ANY(%s)",
                    (empresa_id, list({f["usuario_id"] for f in filas})))
        usuarios = {x["id"]: dict(x) for x in cur.fetchall()}

        por_usuario = {}
        for f in filas:
            por_usuario.setdefault(f["usuario_id"], []).append(f)
        for uid, gente in por_usuario.items():
            u = usuarios.get(uid)
            if not u:
                continue
            puntos = {}  # nave -> [recientes, total, es_original, primer_id]
            for g in gente:
                nave = nave_de_sn[g["sn"]]
                rec, tot = checadas.get((g["sn"], g["codigo"]), (0, 0))
                p = puntos.setdefault(nave, [0, 0, False, g["id"]])
                p[0] += rec; p[1] += tot
                p[2] = p[2] or not g["creado_por_red"]
                p[3] = min(p[3], g["id"])
            actual = u["sucursal_id"]
            if solo_sin_sucursal and actual:
                resultado["sin_cambio"] += 1
                continue
            con_checadas = {n: p for n, p in puntos.items() if p[1] > 0}
            if con_checadas:
                elegida = max(con_checadas, key=lambda n: (con_checadas[n][0], con_checadas[n][1], n == actual))
                p = con_checadas[elegida]
                motivo = f"{p[0] or p[1]} checada(s) en {nombre_suc.get(elegida)}" + (" (la que más tiene)" if len(puntos) > 1 else "")
            else:
                originales = [n for n, p in puntos.items() if p[2]] or list(puntos)
                if actual in originales:
                    elegida = actual
                else:
                    elegida = min(originales, key=lambda n: puntos[n][3])
                motivo = ("está en el checador de " + nombre_suc.get(elegida, "")) if len(puntos) == 1 else \
                         "en varios checadores y aún sin checadas: su checador original"
            if elegida == actual:
                resultado["sin_cambio"] += 1
                continue
            resultado["cambios"].append({"usuario_id": uid, "nombre": u["nombre_completo"],
                                         "de": nombre_suc.get(actual) or ("—" if not actual else "otra sucursal"),
                                         "a": nombre_suc.get(elegida), "a_id": elegida, "motivo": motivo,
                                         "checadores": len(gente)})
            if aplicar:
                cur.execute("UPDATE users SET sucursal_id = %s WHERE id = %s AND empresa_id = %s", (elegida, uid, empresa_id))
        if aplicar:
            conn.commit()
    finally:
        cur.close(); conn.close()
    return resultado


def completar_gente_checador(empresa_id):
    """Da de alta (checador, número) de checadas directas que llegaron antes de existir esta tabla."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_checador_gente (empresa_id, sn, codigo, actualizado_en)
                   SELECT DISTINCT empresa_id, equipo, codigo_empleado, %s FROM rh_checadas
                   WHERE empresa_id = %s AND origen = 'adms' AND equipo IS NOT NULL
                   ON CONFLICT (empresa_id, sn, codigo) DO NOTHING""", (ahora().isoformat(timespec="seconds"), empresa_id))
    conn.commit()
    cur.close(); conn.close()


def listar_gente_checador(empresa_id, con_bajas=False):
    """Todas las personas de todos los checadores de la empresa, con a quién están ligadas
    y cuántas checadas tienen (sin la foto, que pesa)."""
    completar_gente_checador(empresa_id)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT g.id, g.sn, g.codigo, g.nombre_checador, g.nombre, g.usuario_id, g.foto IS NOT NULL AS tiene_foto, g.ligado_en,
               u.nombre_completo AS usuario_nombre, u.numero_empleado AS usuario_numero, su.nombre AS usuario_sucursal,
               k.nombre AS checador_nombre, k.sucursal AS checador_sucursal,
               (SELECT COUNT(*) FROM rh_checadas c WHERE c.empresa_id = g.empresa_id AND c.equipo = g.sn AND c.codigo_empleado = g.codigo) AS checadas,
               (SELECT COUNT(*) FROM rh_checador_plantillas t WHERE t.empresa_id = g.empresa_id AND t.sn = g.sn AND t.codigo = g.codigo AND t.tabla = 'FINGERTMP') AS huellas,
               (SELECT COUNT(*) FROM rh_checador_plantillas t WHERE t.empresa_id = g.empresa_id AND t.sn = g.sn AND t.codigo = g.codigo AND t.tabla <> 'FINGERTMP') AS caras,
               g.en_checador, g.creado_por_red, g.baja_en, g.foto_origen,
               g.apartado_en, g.apartado_nota, g.apartado_usuario_id, ua.nombre_completo AS apartado_usuario_nombre,
               (SELECT MAX(c.fecha_hora) FROM rh_checadas c WHERE c.empresa_id = g.empresa_id AND c.equipo = g.sn AND c.codigo_empleado = g.codigo) AS ultima
        FROM rh_checador_gente g
        LEFT JOIN users u ON u.id = g.usuario_id
        LEFT JOIN users ua ON ua.id = g.apartado_usuario_id
        LEFT JOIN sucursales_reparacion su ON su.id = u.sucursal_id
        LEFT JOIN rh_checadores k ON k.sn = g.sn
        WHERE g.empresa_id = %s AND (%s OR g.baja_en IS NULL)
        ORDER BY k.sucursal, g.sn, LENGTH(g.codigo), g.codigo""", (empresa_id, con_bajas))
    filas = []
    for r in cur.fetchall():
        d = dict(r)
        d["ultima"] = d["ultima"].isoformat(timespec="minutes") if d.get("ultima") else None
        filas.append(d)
    cur.close(); conn.close()
    return filas


def foto_gente_checador(empresa_id, gente_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT foto FROM rh_checador_gente WHERE id = %s AND empresa_id = %s", (gente_id, empresa_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return r["foto"] if r else None


def obtener_gente_checador(empresa_id, gente_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, sn, codigo, nombre_checador, nombre, usuario_id, apartado_en FROM rh_checador_gente WHERE id = %s AND empresa_id = %s",
                (gente_id, empresa_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return dict(r) if r else None


def apartar_gente_checador(empresa_id, gente_id, nota, quien_id):
    """RH tiene duda de quién es este número: se desliga (se recuerda a quién estaba ligado),
    sus checadas dejan de contarle a nadie y el sistema no lo vuelve a ligar ni a tocar."""
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checador_gente SET apartado_en = %s, apartado_nota = %s, apartado_por = %s,
                     apartado_usuario_id = COALESCE(usuario_id, apartado_usuario_id), usuario_id = NULL, actualizado_en = %s
                   WHERE id = %s AND empresa_id = %s AND baja_en IS NULL RETURNING apartado_usuario_id""",
                (ts, (nota or "").strip()[:300] or None, quien_id, ts, gente_id, empresa_id))
    r = cur.fetchone()
    conn.commit()
    cur.close(); conn.close()
    return (True, r["apartado_usuario_id"]) if r else (False, None)


def liberar_gente_checador(empresa_id, gente_id, usuario_id=None, quien_id=None):
    """Quita el apartado; si se dice de quién es, lo liga de una vez."""
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checador_gente SET apartado_en = NULL, apartado_nota = NULL, apartado_por = NULL,
                     apartado_usuario_id = NULL, usuario_id = %s,
                     ligado_por = CASE WHEN %s IS NULL THEN ligado_por ELSE %s END,
                     ligado_en = CASE WHEN %s IS NULL THEN ligado_en ELSE %s END, actualizado_en = %s
                   WHERE id = %s AND empresa_id = %s AND apartado_en IS NOT NULL""",
                (usuario_id, usuario_id, quien_id, usuario_id, ts, ts, gente_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n


def actualizar_gente_checador(empresa_id, gente_id, usuario_id, nombre, quien_id):
    """usuario_id None = desligar. nombre = nombre corregido por RH (None = el del checador)."""
    if usuario_id:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM users WHERE id = %s AND empresa_id = %s", (usuario_id, empresa_id))
        ok = cur.fetchone()
        cur.close(); conn.close()
        if not ok:
            raise ValueError("Usuario no encontrado")
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checador_gente SET usuario_id = %s, nombre = %s, ligado_por = %s,
                     ligado_en = CASE WHEN %s IS NULL THEN NULL ELSE %s END, actualizado_en = %s
                   WHERE id = %s AND empresa_id = %s""",
                (usuario_id, nombre, quien_id, usuario_id, ts, ts, gente_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n


# Checador fuera de línea: el checador directo (ADMS) avisa cada 10 s
# (Delay=10); si pasan más de estos minutos sin señal, se considera sin
# conexión. La PC con BioTime sube cada pocos minutos: margen más amplio.
MINUTOS_CHECADOR_SIN_CONEXION = 5
MINUTOS_PC_SIN_CONEXION = 60


def _minutos_desde(iso):
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(str(iso)[:19])
    except ValueError:
        return None
    return max(0, int((ahora() - t).total_seconds() // 60))


def estado_conexion_checadores(empresa_id):
    """[{sn, nombre, sucursal, tipo, ultima_conexion, minutos, en_linea}] de los
    checadores de la empresa (los conectados directo) y, si la empresa sube
    checadas desde una PC con BioTime en la última semana, esa PC también
    (sn = 'PC')."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT sn, nombre, sucursal, ultima_conexion FROM rh_checadores
                   WHERE empresa_id = %s AND activo ORDER BY sucursal NULLS LAST, nombre, sn""", (empresa_id,))
    filas = [dict(x) for x in cur.fetchall()]
    cur.execute("SELECT checador_ultima_sync, checador_ultimo_equipo FROM empresas WHERE id = %s", (empresa_id,))
    emp = cur.fetchone() or {}
    cur.close(); conn.close()
    salida = []
    for k in filas:
        m = _minutos_desde(k["ultima_conexion"])
        salida.append({"sn": k["sn"], "nombre": k.get("nombre") or k["sn"], "sucursal": k.get("sucursal"), "tipo": "directo",
                       "ultima_conexion": k["ultima_conexion"], "minutos": m,
                       "en_linea": m is not None and m <= MINUTOS_CHECADOR_SIN_CONEXION})
    m = _minutos_desde(emp.get("checador_ultima_sync"))
    # Los checadores directos también marcan esa hora (equipo "… (directo)"): esos ya van arriba.
    es_pc = not str(emp.get("checador_ultimo_equipo") or "").endswith("(directo)")
    if es_pc and m is not None and m <= 7 * 24 * 60:
        salida.append({"sn": "PC", "nombre": f"BioTime ({emp.get('checador_ultimo_equipo') or 'PC'})", "sucursal": None,
                       "tipo": "pc", "ultima_conexion": emp.get("checador_ultima_sync"), "minutos": m,
                       "en_linea": m <= MINUTOS_PC_SIN_CONEXION})
    return salida


def mapa_gente_checador(empresa_id):
    """{(sn, codigo): {usuario_id, nombre}} de todas las personas de los checadores."""
    completar_gente_checador(empresa_id)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, sn, codigo, usuario_id, COALESCE(nombre, nombre_checador) AS nombre, apartado_en
                   FROM rh_checador_gente WHERE empresa_id = %s""", (empresa_id,))
    r = {(x["sn"], x["codigo"]): {"id": x["id"], "usuario_id": x["usuario_id"], "nombre": x["nombre"],
                                  "apartado": bool(x["apartado_en"])} for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def usuarios_por_ids(empresa_id, ids):
    if not ids:
        return []
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id, u.nombre_completo AS nombre, u.numero_empleado, s.nombre AS sucursal
                   FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.activo = TRUE AND u.id = ANY(%s)""", (empresa_id, list(ids)))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def encolar_comando_checador(sn, comando):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO rh_checador_comandos (sn, comando, creado_en) VALUES (%s, %s, %s) RETURNING id",
                (sn, comando, ahora().isoformat(timespec="seconds")))
    i = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return i


def comandos_pendientes_checador(sn, maximo=25):
    """Regresa [(id, comando)] sin enviar y los marca como enviados."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checador_comandos SET enviado_en = %s
                   WHERE id IN (SELECT id FROM rh_checador_comandos WHERE sn = %s AND enviado_en IS NULL ORDER BY id LIMIT %s)
                   RETURNING id, comando""", (ahora().isoformat(timespec="seconds"), sn, maximo))
    r = sorted((x["id"], x["comando"]) for x in cur.fetchall())
    conn.commit()
    cur.close(); conn.close()
    return r


def reinicios_checadores(empresa_id):
    """{sn: {id, creado_en, enviado_en, resultado}}: el último REBOOT pedido a cada checador de la empresa."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT DISTINCT ON (c.sn) c.sn, c.id, c.creado_en, c.enviado_en, c.resultado FROM rh_checador_comandos c
                   JOIN rh_checadores k ON k.sn = c.sn WHERE k.empresa_id = %s AND c.comando = 'REBOOT'
                   ORDER BY c.sn, c.id DESC""", (empresa_id,))
    r = {x["sn"]: dict(x) for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def resumen_comandos_checadores(empresa_id):
    """{sn: {pendientes, enviados, ok, error, ultimo_error}} de los checadores de la empresa (últimos 7 días)."""
    limite = (ahora() - timedelta(days=7)).isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT c.sn, c.enviado_en, c.resultado, c.comando FROM rh_checador_comandos c
                   JOIN rh_checadores k ON k.sn = c.sn WHERE k.empresa_id = %s AND c.creado_en >= %s ORDER BY c.id""",
                (empresa_id, limite))
    r = {}
    for x in cur.fetchall():
        d = r.setdefault(x["sn"], {"pendientes": 0, "enviados": 0, "ok": 0, "error": 0, "no_soportado": 0, "ultimo_error": None})
        if not x["enviado_en"]:
            d["pendientes"] += 1
        elif not x["resultado"]:
            d["enviados"] += 1
        elif x["resultado"].startswith("Return=0"):
            d["ok"] += 1
        elif x["comando"].startswith("DATA QUERY"):
            # Consultas que el modelo no maneja (fotos, huellas en un equipo solo de cara…): no es error.
            d["no_soportado"] += 1
        else:
            d["error"] += 1
            d["ultimo_error"] = f"{x['resultado']} · {x['comando'][:40]}"
    cur.close(); conn.close()
    return r


def datos_red_checadores(empresa_id):
    """Todo lo necesario para planear la red: checadores activos, gente (con datos de usuario) y plantillas."""
    completar_gente_checador(empresa_id)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT sn, nombre, sucursal FROM rh_checadores WHERE empresa_id = %s AND activo ORDER BY sucursal, sn", (empresa_id,))
    checadores = [dict(x) for x in cur.fetchall()]
    cur.execute("""SELECT g.id, g.sn, g.codigo, g.usuario_id, g.nombre, g.nombre_checador, g.datos_usuario, g.en_checador, g.baja_en, g.apartado_en,
                          u.nombre_completo AS usuario_nombre, u.numero_empleado, u.activo AS usuario_activo
                   FROM rh_checador_gente g LEFT JOIN users u ON u.id = g.usuario_id WHERE g.empresa_id = %s""", (empresa_id,))
    gente = [dict(x) for x in cur.fetchall()]
    cur.execute("SELECT sn, codigo, tabla, indice, linea FROM rh_checador_plantillas WHERE empresa_id = %s", (empresa_id,))
    plantillas = {}
    for x in cur.fetchall():
        plantillas.setdefault((x["sn"], x["codigo"]), []).append(dict(x))
    cur.close(); conn.close()
    return checadores, gente, plantillas


def foto_checada_gente(empresa_id, sn, codigo, foto):
    """Foto que toma el checador al checar: si la persona aún no tiene foto, esta queda como su foto
    (de referencia). Ya no se reemplaza en cada checada, para poder comparar contra ella."""
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_checador_gente (empresa_id, sn, codigo, foto, foto_en, foto_origen, actualizado_en)
                   VALUES (%s, %s, %s, %s, %s, 'checada', %s)
                   ON CONFLICT (empresa_id, sn, codigo) DO UPDATE SET foto = EXCLUDED.foto, foto_en = EXCLUDED.foto_en, foto_origen = 'checada'
                   WHERE rh_checador_gente.foto IS NULL""", (empresa_id, sn, codigo, foto, ts, ts))
    conn.commit()
    cur.close(); conn.close()


DIAS_FOTOS_CHECADA = 15


def guardar_foto_checada(empresa_id, sn, codigo, fecha_hora, foto):
    """Guarda la foto de UNA checada (para revisarla ese día) y borra las de hace más de
    DIAS_FOTOS_CHECADA días (menos las marcadas "no coincide")."""
    ts = ahora().isoformat(timespec="seconds")
    fecha_hora = fecha_hora or ahora().replace(tzinfo=None, microsecond=0)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_checada_fotos (empresa_id, sn, codigo, fecha_hora, foto, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (empresa_id, sn, codigo, fecha_hora) DO NOTHING""",
                (empresa_id, sn, codigo, fecha_hora, foto, ts))
    cur.execute("""DELETE FROM rh_checada_fotos WHERE empresa_id = %s AND fecha_hora < %s
                   AND revision IS DISTINCT FROM 'no_coincide'""",
                (empresa_id, ahora().replace(tzinfo=None) - timedelta(days=DIAS_FOTOS_CHECADA)))
    conn.commit()
    cur.close(); conn.close()


def listar_fotos_checadas(empresa_id, dia, sn=None):
    """Checadas con foto de un día (sin la imagen): quién es, a qué hora, en qué checador,
    si hay foto de referencia para comparar y cómo la revisó RH."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT f.id, f.sn, f.codigo, f.fecha_hora, f.revision, f.nota, f.revisado_en,
               k.nombre AS checador, k.sucursal AS checador_sucursal,
               g.id AS gente_id, g.usuario_id, g.apartado_en, COALESCE(g.nombre, g.nombre_checador) AS nombre_checador,
               u.nombre_completo AS usuario_nombre, u.numero_empleado,
               (u.foto_checador IS NOT NULL OR g.foto IS NOT NULL) AS tiene_referencia,
               rv.nombre_completo AS revisado_por
        FROM rh_checada_fotos f
        LEFT JOIN rh_checadores k ON k.sn = f.sn
        LEFT JOIN rh_checador_gente g ON g.empresa_id = f.empresa_id AND g.sn = f.sn AND g.codigo = f.codigo
        LEFT JOIN users u ON u.id = g.usuario_id
        LEFT JOIN users rv ON rv.id = f.revisado_por
        WHERE f.empresa_id = %s AND f.fecha_hora >= %s AND f.fecha_hora < %s AND (%s::text IS NULL OR f.sn = %s)
        ORDER BY f.fecha_hora DESC""", (empresa_id, dia, dia + timedelta(days=1), sn, sn))
    filas = []
    for r in cur.fetchall():
        d = dict(r)
        d["fecha_hora"] = d["fecha_hora"].isoformat(timespec="minutes")
        filas.append(d)
    cur.close(); conn.close()
    return filas


def checadas_sin_foto(empresa_id, dia, sn=None):
    """Checadas de checador directo de ese día que NO trajeron foto (para que se vean igual)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT c.equipo AS sn, c.codigo_empleado AS codigo, c.fecha_hora, k.nombre AS checador,
               COALESCE(g.nombre, g.nombre_checador, c.nombre_checador) AS nombre_checador, u.nombre_completo AS usuario_nombre,
               u.numero_empleado
        FROM rh_checadas c
        LEFT JOIN rh_checadores k ON k.sn = c.equipo
        LEFT JOIN rh_checador_gente g ON g.empresa_id = c.empresa_id AND g.sn = c.equipo AND g.codigo = c.codigo_empleado
        LEFT JOIN users u ON u.id = g.usuario_id
        WHERE c.empresa_id = %s AND c.origen = 'adms' AND c.fecha_hora >= %s AND c.fecha_hora < %s
          AND (%s::text IS NULL OR c.equipo = %s)
          AND NOT EXISTS (SELECT 1 FROM rh_checada_fotos f WHERE f.empresa_id = c.empresa_id AND f.sn = c.equipo
                          AND f.codigo = c.codigo_empleado AND f.fecha_hora = c.fecha_hora)
        ORDER BY c.fecha_hora DESC""", (empresa_id, dia, dia + timedelta(days=1), sn, sn))
    filas = []
    for r in cur.fetchall():
        d = dict(r)
        d["fecha_hora"] = d["fecha_hora"].isoformat(timespec="minutes")
        filas.append(d)
    cur.close(); conn.close()
    return filas


def registrar_envio_checador(sn, tabla, foto_ok=None, error=None):
    """Lleva la cuenta de qué tipo de datos manda cada checador (ATTLOG, ATTPHOTO, USERINFO...) y,
    para las fotos, cuántas llegaron bien y el último error. Sirve para saber por qué no hay fotos."""
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT tablas_recibidas FROM rh_checadores WHERE sn = %s", (sn,))
    r = cur.fetchone()
    if r is not None:
        vistas = [t for t in (r["tablas_recibidas"] or "").split(",") if t]
        tabla = (tabla or "?").upper()[:20]
        if tabla not in vistas:
            vistas = (vistas + [tabla])[-15:]
        if foto_ok is None:
            cur.execute("UPDATE rh_checadores SET tablas_recibidas = %s WHERE sn = %s", (",".join(vistas), sn))
        else:
            cur.execute("""UPDATE rh_checadores SET tablas_recibidas = %s, ultima_foto_intento = %s,
                             fotos_recibidas = fotos_recibidas + %s, error_foto = CASE WHEN %s THEN error_foto ELSE %s END
                           WHERE sn = %s""", (",".join(vistas), ts, 1 if foto_ok else 0, bool(foto_ok), (error or "")[:300], sn))
        conn.commit()
    cur.close(); conn.close()


def diagnostico_fotos_checadores(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT sn, nombre, sucursal, fotos_recibidas, ultima_foto_intento, error_foto, tablas_recibidas, ultima_conexion
                   FROM rh_checadores WHERE empresa_id = %s AND activo ORDER BY sucursal, sn""", (empresa_id,))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def ultimas_fotos_por_checador(empresa_id):
    """{sn: fecha de la última foto de checada recibida} — para saber si el checador sí manda fotos."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT sn, MAX(creado_en) AS ultima FROM rh_checada_fotos WHERE empresa_id = %s GROUP BY sn""", (empresa_id,))
    r = {x["sn"]: x["ultima"] for x in cur.fetchall()}
    cur.execute("""SELECT sn, MAX(foto_en) AS ultima FROM rh_checador_gente
                   WHERE empresa_id = %s AND foto_origen = 'checada' GROUP BY sn""", (empresa_id,))
    for x in cur.fetchall():
        if x["ultima"] and (not r.get(x["sn"]) or x["ultima"] > r[x["sn"]]):
            r[x["sn"]] = x["ultima"]
    cur.close(); conn.close()
    return r


def foto_de_checada(empresa_id, foto_id, referencia=False):
    """La foto de la checada, o (referencia=True) la foto con la que se compara: la que se le
    registró en la app y, si no tiene, la de su ficha en el checador."""
    conn = get_connection()
    cur = conn.cursor()
    if referencia:
        cur.execute("""SELECT COALESCE(u.foto_checador, g.foto) AS foto
                       FROM rh_checada_fotos f
                       LEFT JOIN rh_checador_gente g ON g.empresa_id = f.empresa_id AND g.sn = f.sn AND g.codigo = f.codigo
                       LEFT JOIN users u ON u.id = g.usuario_id
                       WHERE f.id = %s AND f.empresa_id = %s""", (foto_id, empresa_id))
    else:
        cur.execute("SELECT foto FROM rh_checada_fotos WHERE id = %s AND empresa_id = %s", (foto_id, empresa_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return r["foto"] if r else None


def revisar_foto_checada(empresa_id, foto_id, revision, nota, quien_id):
    """revision: 'ok' | 'no_coincide' | None (quitar la revisión)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checada_fotos SET revision = %s, nota = %s, revisado_por = %s, revisado_en = %s
                   WHERE id = %s AND empresa_id = %s""",
                (revision, (nota or "").strip()[:300] or None, quien_id if revision else None,
                 ahora().isoformat(timespec="seconds") if revision else None, foto_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n


def checadas_no_coinciden(empresa_id, desde, hasta):
    """{(sn, codigo, fecha_hora)} de las checadas que RH marcó "no es la persona" por su foto:
    no cuentan en la asistencia. desde/hasta: date (incluyentes)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT sn, codigo, fecha_hora FROM rh_checada_fotos
                   WHERE empresa_id = %s AND revision = 'no_coincide' AND fecha_hora >= %s AND fecha_hora < %s""",
                (empresa_id, desde, hasta + timedelta(days=1)))
    r = {(x["sn"], x["codigo"], x["fecha_hora"].replace(microsecond=0)) for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def baja_gente_checador(empresa_id, gente_id):
    """Marca la baja y regresa (sn, codigo) para mandarle al checador que la borre."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checador_gente SET baja_en = %s, en_checador = FALSE WHERE id = %s AND empresa_id = %s AND baja_en IS NULL
                   RETURNING sn, codigo""", (ahora().isoformat(timespec="seconds"), gente_id, empresa_id))
    r = cur.fetchone()
    conn.commit()
    cur.close(); conn.close()
    return dict(r) if r else None


def editar_gente_checador(empresa_id, gente_ids, nombre=None, foto=None):
    """RH corrige el nombre y/o la foto de una persona en uno o varios checadores (lo que se manda al aparato
    lo encola app.py). None = no se toca."""
    if not gente_ids:
        return 0
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checador_gente SET nombre = COALESCE(%s, nombre),
                     foto = COALESCE(%s, foto),
                     foto_en = CASE WHEN %s IS NULL THEN foto_en ELSE %s END,
                     foto_origen = CASE WHEN %s IS NULL THEN foto_origen ELSE 'app' END,
                     actualizado_en = %s
                   WHERE empresa_id = %s AND id = ANY(%s) AND baja_en IS NULL""",
                (nombre, foto, foto, ts, foto, ts, empresa_id, list(gente_ids)))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n


def gente_de_usuario(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, sn, codigo FROM rh_checador_gente WHERE empresa_id = %s AND usuario_id = %s AND baja_en IS NULL",
                (empresa_id, usuario_id))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def alta_gente_desde_app(empresa_id, sn, codigo, usuario_id, nombre, foto, quien_id):
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_checador_gente (empresa_id, sn, codigo, nombre, usuario_id, foto, foto_en, foto_origen, ligado_por, ligado_en,
                                                  en_checador, actualizado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, 'app', %s, %s, TRUE, %s)
                   ON CONFLICT (empresa_id, sn, codigo) DO UPDATE SET nombre = EXCLUDED.nombre, usuario_id = EXCLUDED.usuario_id,
                     foto = EXCLUDED.foto, foto_en = EXCLUDED.foto_en, foto_origen = 'app', ligado_por = EXCLUDED.ligado_por,
                     ligado_en = EXCLUDED.ligado_en, en_checador = TRUE, baja_en = NULL, actualizado_en = EXCLUDED.actualizado_en""",
                (empresa_id, sn, codigo, nombre, usuario_id, foto, ts, quien_id, ts, ts))
    conn.commit()
    cur.close(); conn.close()


def alta_gente_sin_foto(empresa_id, sn, codigo, usuario_id, nombre, quien_id):
    """Como alta_gente_desde_app pero sin foto: la persona se registra la cara o la
    huella en el propio checador, ya con su número y su nombre."""
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_checador_gente (empresa_id, sn, codigo, nombre, usuario_id, ligado_por, ligado_en, en_checador, actualizado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, %s)
                   ON CONFLICT (empresa_id, sn, codigo) DO UPDATE SET nombre = EXCLUDED.nombre, usuario_id = EXCLUDED.usuario_id,
                     ligado_por = EXCLUDED.ligado_por, ligado_en = EXCLUDED.ligado_en, en_checador = TRUE, baja_en = NULL,
                     actualizado_en = EXCLUDED.actualizado_en""",
                (empresa_id, sn, codigo, nombre, usuario_id, quien_id, ts, ts))
    conn.commit()
    cur.close(); conn.close()


def ligar_gente_a_usuario(empresa_id, sn, codigo, usuario_id, nombre, quien_id):
    """Liga a la persona que YA está en el checador (con ese número) con su usuario,
    sin tocar su cara ni huellas. Solo si todavía no estaba ligada a nadie."""
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checador_gente SET usuario_id = %s, nombre = %s, ligado_por = %s, ligado_en = %s, actualizado_en = %s
                   WHERE empresa_id = %s AND sn = %s AND codigo = %s AND usuario_id IS NULL AND baja_en IS NULL AND apartado_en IS NULL""",
                (usuario_id, nombre, quien_id, ts, ts, empresa_id, sn, codigo))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


def renumerar_gente_checador(empresa_id, sn, cambios):
    """cambios: [(gente_id, numero_actual, numero_nuevo)] en un checador. Le cambia el número a cada
    persona (con su foto, huellas/caras y TODAS sus checadas anteriores, para que su historial siga
    siendo suyo). Todo en una sola transacción y pasando por un número temporal, para que dos
    personas puedan intercambiar números sin mezclarse."""
    if not cambios:
        return 0
    conn = get_connection()
    cur = conn.cursor()
    try:
        nuevos = [n for _, _, n in cambios]
        # Filas viejas (dadas de baja o sin ligar y vacías) que estorben en el número nuevo: fuera.
        cur.execute("""DELETE FROM rh_checador_plantillas WHERE empresa_id = %s AND sn = %s AND codigo = ANY(%s)
                       AND codigo NOT IN (SELECT codigo FROM rh_checador_gente WHERE empresa_id = %s AND sn = %s AND baja_en IS NULL)""",
                    (empresa_id, sn, nuevos, empresa_id, sn))
        cur.execute("""DELETE FROM rh_checador_gente WHERE empresa_id = %s AND sn = %s AND codigo = ANY(%s) AND baja_en IS NOT NULL""",
                    (empresa_id, sn, nuevos))
        for paso in (0, 1):
            for gid, actual, nuevo in cambios:
                tmp = f"~{gid}"
                de, a = (actual, tmp) if paso == 0 else (tmp, nuevo)
                cur.execute("UPDATE rh_checador_gente SET codigo = %s, actualizado_en = %s WHERE id = %s AND empresa_id = %s AND sn = %s",
                            (a, ahora().isoformat(timespec="seconds"), gid, empresa_id, sn))
                cur.execute("UPDATE rh_checador_plantillas SET codigo = %s WHERE empresa_id = %s AND sn = %s AND codigo = %s", (a, empresa_id, sn, de))
                cur.execute("""UPDATE rh_checadas SET codigo_empleado = %s
                               WHERE empresa_id = %s AND equipo = %s AND origen = 'adms' AND codigo_empleado = %s""", (a, empresa_id, sn, de))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close(); conn.close()
    return len(cambios)


def alta_gente_por_red(empresa_id, sn, codigo, usuario_id, nombre, quien_id):
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_checador_gente (empresa_id, sn, codigo, nombre, usuario_id, ligado_por, ligado_en, en_checador, creado_por_red, actualizado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, TRUE, %s)
                   ON CONFLICT (empresa_id, sn, codigo) DO UPDATE SET usuario_id = EXCLUDED.usuario_id, nombre = COALESCE(rh_checador_gente.nombre, EXCLUDED.nombre),
                     ligado_por = EXCLUDED.ligado_por, ligado_en = EXCLUDED.ligado_en, en_checador = TRUE, creado_por_red = TRUE, actualizado_en = EXCLUDED.actualizado_en""",
                (empresa_id, sn, codigo, nombre, usuario_id, quien_id, ts, ts))
    conn.commit()
    cur.close(); conn.close()


def resultado_comando_checador(sn, comando_id, resultado):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE rh_checador_comandos SET resultado = %s WHERE id = %s AND sn = %s", ((resultado or "")[:300], comando_id, sn))
    conn.commit()
    cur.close(); conn.close()


def pedir_usuarios_checador(sn, horas=12):
    """True si toca pedirle al checador su lista de personas (y lo marca)."""
    limite = (ahora() - timedelta(hours=horas)).isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_checadores SET usuarios_pedidos_en = %s
                   WHERE sn = %s AND empresa_id IS NOT NULL AND activo
                     AND (usuarios_pedidos_en IS NULL OR usuarios_pedidos_en < %s)""",
                (ahora().isoformat(timespec="seconds"), sn, limite))
    toca = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return toca


def guardar_personas_checador(empresa_id, sn, personas):
    """personas: [(codigo, nombre)]"""
    if not personas:
        return 0
    ts = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    for codigo, nombre in personas:
        cur.execute("""INSERT INTO rh_checador_personas (empresa_id, codigo, nombre, sn, actualizado_en) VALUES (%s, %s, %s, %s, %s)
                       ON CONFLICT (empresa_id, codigo) DO UPDATE SET nombre = COALESCE(EXCLUDED.nombre, rh_checador_personas.nombre),
                         sn = EXCLUDED.sn, actualizado_en = EXCLUDED.actualizado_en""",
                    (empresa_id, codigo[:40], (nombre or "")[:120] or None, sn, ts))
    conn.commit()
    cur.close(); conn.close()
    return len(personas)


def nombres_checador(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT codigo, nombre FROM rh_checador_personas WHERE empresa_id = %s AND nombre IS NOT NULL", (empresa_id,))
    r = {x["codigo"]: x["nombre"] for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def codigos_checador(empresa_id):
    """[{codigo, usuario_id, nombre, numero_empleado}] — equivalencias número del checador -> usuario."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT c.codigo, c.usuario_id, u.nombre_completo AS nombre, u.numero_empleado
                   FROM rh_codigos_checador c JOIN users u ON u.id = c.usuario_id
                   WHERE c.empresa_id = %s ORDER BY c.codigo""", (empresa_id,))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def ligar_codigo_checador(empresa_id, codigo, usuario_id):
    """Si el usuario no tiene número de empleado, se le pone el del checador; si ya tiene, se guarda la equivalencia."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, numero_empleado FROM users WHERE id = %s AND empresa_id = %s", (usuario_id, empresa_id))
    u = cur.fetchone()
    if not u:
        cur.close(); conn.close()
        raise ValueError("Usuario no encontrado")
    if not (u["numero_empleado"] or "").strip():
        cur.execute("UPDATE users SET numero_empleado = %s WHERE id = %s", (codigo, usuario_id))
        cur.execute("DELETE FROM rh_codigos_checador WHERE empresa_id = %s AND codigo = %s", (empresa_id, codigo))
        modo = "numero_empleado"
    else:
        cur.execute("""INSERT INTO rh_codigos_checador (empresa_id, codigo, usuario_id, creado_en) VALUES (%s, %s, %s, %s)
                       ON CONFLICT (empresa_id, codigo) DO UPDATE SET usuario_id = EXCLUDED.usuario_id""",
                    (empresa_id, codigo, usuario_id, ahora().isoformat(timespec="seconds")))
        modo = "equivalencia"
    conn.commit()
    cur.close(); conn.close()
    return modo


def desligar_codigo_checador(empresa_id, codigo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM rh_codigos_checador WHERE empresa_id = %s AND codigo = %s", (empresa_id, codigo))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n


def usuarios_ligables_checador(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id, u.nombre_completo AS nombre, u.numero_empleado, s.nombre AS sucursal
                   FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.activo = TRUE AND u.rol <> 'estudiante'
                   ORDER BY u.nombre_completo""", (empresa_id,))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def quitar_checador_adms(empresa_id, checador_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE rh_checadores SET empresa_id = NULL, activo = TRUE WHERE id = %s AND empresa_id = %s", (checador_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n


def marcar_sync_checador(empresa_id, equipo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET checador_ultima_sync = %s, checador_ultimo_equipo = %s WHERE id = %s",
                (ahora().isoformat(timespec="seconds"), (equipo or "")[:80] or None, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def listar_checadas(empresa_id, desde, hasta):
    """desde/hasta: date (incluyentes)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT codigo_empleado AS codigo, nombre_checador AS nombre, fecha_hora, dispositivo, equipo, origen
           FROM rh_checadas WHERE empresa_id = %s AND fecha_hora >= %s AND fecha_hora < %s ORDER BY fecha_hora""",
        (empresa_id, desde, hasta + timedelta(days=1)),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def primera_checada(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT MIN(fecha_hora) AS f FROM rh_checadas WHERE empresa_id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return row["f"].date() if row and row["f"] else None


def empleados_asistencia(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT u.id, u.nombre_completo AS nombre, u.numero_empleado, s.nombre AS sucursal, u.sucursal_id
           FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
           WHERE u.empresa_id = %s AND u.activo = TRUE AND COALESCE(TRIM(u.numero_empleado), '') <> ''
           ORDER BY u.nombre_completo""",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def _json_o_nada(t):
    try:
        return json.loads(t) if t else None
    except (ValueError, TypeError):
        return None


def horarios_asistencia(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT usuario_id, hora_entrada, hora_salida, dias, tolerancia_min, comida_min, por_dia_json FROM rh_horarios WHERE empresa_id = %s",
                (empresa_id,))
    rows = {r["usuario_id"]: {**{k: r[k] for k in ("hora_entrada", "hora_salida", "dias", "tolerancia_min", "comida_min")},
                              "por_dia": _json_o_nada(r["por_dia_json"])} for r in cur.fetchall()}
    cur.close(); conn.close()
    return rows


def guardar_horario_usuario(empresa_id, usuario_id, horario):
    conn = get_connection()
    cur = conn.cursor()
    if horario is None:
        cur.execute("DELETE FROM rh_horarios WHERE usuario_id = %s AND empresa_id = %s", (usuario_id, empresa_id))
    else:
        cur.execute(
            """INSERT INTO rh_horarios (usuario_id, empresa_id, hora_entrada, hora_salida, dias, tolerancia_min, comida_min, actualizado_en, por_dia_json)
               SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s WHERE EXISTS (SELECT 1 FROM users WHERE id = %s AND empresa_id = %s)
               ON CONFLICT (usuario_id) DO UPDATE SET hora_entrada = EXCLUDED.hora_entrada, hora_salida = EXCLUDED.hora_salida,
                   dias = EXCLUDED.dias, tolerancia_min = EXCLUDED.tolerancia_min, comida_min = EXCLUDED.comida_min,
                   actualizado_en = EXCLUDED.actualizado_en, por_dia_json = EXCLUDED.por_dia_json""",
            (usuario_id, empresa_id, horario["hora_entrada"], horario["hora_salida"], horario["dias"],
             horario["tolerancia_min"], horario.get("comida_min"), ahora().isoformat(timespec="seconds"),
             json.dumps(horario["por_dia"]) if horario.get("por_dia") else None, usuario_id, empresa_id),
        )
    conn.commit()
    cur.close(); conn.close()


def horarios_sucursal_asistencia(empresa_id):
    """{sucursal_id: {hora_entrada, hora_salida, dias, tolerancia_min, comida_min}}"""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT sucursal_id, hora_entrada, hora_salida, dias, tolerancia_min, comida_min, por_dia_json
                   FROM rh_horarios_sucursal WHERE empresa_id = %s""", (empresa_id,))
    rows = {r["sucursal_id"]: {**{k: r[k] for k in ("hora_entrada", "hora_salida", "dias", "tolerancia_min", "comida_min")},
                               "por_dia": _json_o_nada(r["por_dia_json"])}
            for r in cur.fetchall()}
    cur.close(); conn.close()
    return rows


def guardar_horario_sucursal(empresa_id, sucursal_id, horario):
    """horario=None: la sucursal vuelve a usar el horario general."""
    conn = get_connection()
    cur = conn.cursor()
    if horario is None:
        cur.execute("DELETE FROM rh_horarios_sucursal WHERE sucursal_id = %s AND empresa_id = %s", (sucursal_id, empresa_id))
    else:
        cur.execute(
            """INSERT INTO rh_horarios_sucursal (sucursal_id, empresa_id, hora_entrada, hora_salida, dias, tolerancia_min, comida_min, actualizado_en, por_dia_json)
               SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s WHERE EXISTS (SELECT 1 FROM sucursales_reparacion WHERE id = %s AND empresa_id = %s)
               ON CONFLICT (sucursal_id) DO UPDATE SET hora_entrada = EXCLUDED.hora_entrada, hora_salida = EXCLUDED.hora_salida,
                   dias = EXCLUDED.dias, tolerancia_min = EXCLUDED.tolerancia_min, comida_min = EXCLUDED.comida_min,
                   actualizado_en = EXCLUDED.actualizado_en, por_dia_json = EXCLUDED.por_dia_json""",
            (sucursal_id, empresa_id, horario["hora_entrada"], horario["hora_salida"], horario["dias"],
             horario["tolerancia_min"], horario.get("comida_min") or 0, ahora().isoformat(timespec="seconds"),
             json.dumps(horario["por_dia"]) if horario.get("por_dia") else None, sucursal_id, empresa_id),
        )
    conn.commit()
    cur.close(); conn.close()


def permisos_mi_asistencia(empresa_id):
    """Quién puede ver su propia asistencia (lo decide RH)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT u.id, u.nombre_completo AS nombre, u.numero_empleado, s.nombre AS sucursal, u.ver_mi_asistencia AS ver
           FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
           WHERE u.empresa_id = %s AND u.activo = TRUE AND u.rol NOT IN ('estudiante', 'master', 'superadmin')
           ORDER BY u.nombre_completo""",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def cambiar_permiso_mi_asistencia(empresa_id, usuario_ids, ver):
    """usuario_ids=None: a todos los de la empresa."""
    conn = get_connection()
    cur = conn.cursor()
    if usuario_ids is None:
        cur.execute("UPDATE users SET ver_mi_asistencia = %s WHERE empresa_id = %s", (ver, empresa_id))
    else:
        cur.execute("UPDATE users SET ver_mi_asistencia = %s WHERE empresa_id = %s AND id = ANY(%s)", (ver, empresa_id, list(usuario_ids)))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n


def puede_ver_mi_asistencia(usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT ver_mi_asistencia FROM users WHERE id = %s", (usuario_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return bool(row and row["ver_mi_asistencia"])


def incidencias_justifican_asistencia(empresa_id, desde, hasta):
    """{usuario_id: [(desde, hasta, motivo)]} de incidencias aprobadas/pagadas y vacaciones por ajuste."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT usuario_id, tipo, fecha_inicio, fecha_fin FROM incidencias_rh
           WHERE empresa_id = %s AND estado IN ('aprobada', 'pagada')
             AND LEFT(fecha_inicio, 10) <= %s AND LEFT(COALESCE(fecha_fin, fecha_inicio), 10) >= %s""",
        (empresa_id, hasta.isoformat(), desde.isoformat()),
    )
    r = {}
    for row in cur.fetchall():
        try:
            a = _date_asis.fromisoformat(str(row["fecha_inicio"])[:10])
            b = _date_asis.fromisoformat(str(row["fecha_fin"] or row["fecha_inicio"])[:10])
        except ValueError:
            continue
        r.setdefault(row["usuario_id"], []).append((a, b, f"Incidencia: {row['tipo']}"))
    cur.close(); conn.close()
    try:
        for v in listar_vacaciones_ajuste_empresa(empresa_id):
            if v.get("estado") not in ("aprobada", "aprobado"):
                continue
            a = _date_asis.fromisoformat(str(v["fecha_inicio"])[:10])
            b = a + timedelta(days=max(int(float(v["dias"])) - 1, 0))
            r.setdefault(v["usuario_id"], []).append((a, b, "Vacaciones"))
    except Exception:
        pass
    # Vacaciones aprobadas desde la app (incluye días extra que no se registran en Microsip).
    try:
        import calendario_laboral as _cal
        for v in listar_solicitudes_vacaciones_microsip(empresa_id, None, "aprobada"):
            a = _date_asis.fromisoformat(str(v["fecha_inicio"])[:10])
            if a > hasta:
                continue
            b = _cal.rango_laboral(a, max(int(round(v["dias"] or 1)), 1))[1]
            if b < desde:
                continue
            r.setdefault(v["usuario_id"], []).append((a, b, "Vacaciones"))
    except Exception:
        pass
    # Faltas que RH quitó a mano: cuentan como justificadas.
    for q in listar_faltas_quitadas(empresa_id, desde, hasta):
        try:
            a = _date_asis.fromisoformat(q["fecha_desde"][:10])
            b = _date_asis.fromisoformat(q["fecha_hasta"][:10])
        except ValueError:
            continue
        r.setdefault(q["usuario_id"], []).append(
            (a, b, f"Justificada por RH · {q['tipo']}: {q['motivo']}" if q.get("tipo") else f"No cuenta (RH): {q['motivo']}"))
    return r


def listar_faltas_quitadas(empresa_id, desde=None, hasta=None):
    conn = get_connection()
    cur = conn.cursor()
    filtro, params = "", [empresa_id]
    if desde and hasta:
        filtro = " AND q.fecha_desde <= %s AND q.fecha_hasta >= %s"
        params += [hasta.isoformat() if hasattr(hasta, "isoformat") else str(hasta),
                   desde.isoformat() if hasattr(desde, "isoformat") else str(desde)]
    cur.execute(f"""SELECT q.id, q.empresa_id, q.usuario_id, q.fecha_desde, q.fecha_hasta, q.motivo, q.tipo,
                            q.creado_por_id, q.creado_en, q.documento_nombre, (q.documento IS NOT NULL) AS tiene_documento,
                            u.nombre_completo AS usuario_nombre, u.numero_empleado, c.nombre_completo AS creado_por_nombre
                     FROM rh_faltas_quitadas q
                     JOIN users u ON u.id = q.usuario_id
                     LEFT JOIN users c ON c.id = q.creado_por_id
                     WHERE q.empresa_id = %s{filtro}
                     ORDER BY q.fecha_desde DESC, q.id DESC""", params)
    rows = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def quitar_falta(empresa_id, usuario_id, desde, hasta, motivo, por_id, tipo=None, documento=None,
                 documento_nombre=None, documento_mime=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_faltas_quitadas (empresa_id, usuario_id, fecha_desde, fecha_hasta, motivo, creado_por_id, creado_en,
                                                   tipo, documento, documento_nombre, documento_mime)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, usuario_id, desde, hasta, motivo, por_id, ahora().isoformat(timespec="seconds"),
                 tipo, psycopg2.Binary(documento) if documento else None, documento_nombre, documento_mime))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def borrar_falta_quitada(empresa_id, registro_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM rh_faltas_quitadas WHERE id = %s AND empresa_id = %s", (registro_id, empresa_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def ids_sin_asistencia(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE empresa_id = %s AND sin_asistencia = TRUE", (empresa_id,))
    r = {x["id"] for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def listar_sin_asistencia(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, nombre_completo, numero_empleado, sin_asistencia_motivo FROM users
                   WHERE empresa_id = %s AND sin_asistencia = TRUE ORDER BY nombre_completo""", (empresa_id,))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def poner_sin_asistencia(empresa_id, usuario_id, sin, motivo=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET sin_asistencia = %s, sin_asistencia_motivo = %s WHERE id = %s AND empresa_id = %s",
                (bool(sin), motivo if sin else None, usuario_id, empresa_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


# ---- CRM de ventas: clientes/prospectos ----

def crear_cliente_crm(empresa_id, nombre, tipo, telefono, email, direccion, notas, creado_por_id,
                       microsip_cliente_id=None, giro=None):
    conn = get_connection()
    cur = conn.cursor()
    ts = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO crm_clientes (empresa_id, nombre, tipo, telefono, email, direccion, notas,
                                      creado_por_id, creado_en, actualizado_en, microsip_cliente_id, giro)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, nombre, tipo, telefono, email, direccion, notas, creado_por_id, ts, ts,
         microsip_cliente_id, giro),
    )
    cliente_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return cliente_id


def listar_clientes_crm(empresa_id, tipo=None, buscar=None, giro=None):
    conn = get_connection()
    cur = conn.cursor()
    condiciones = ["c.empresa_id = %s"]
    valores = [empresa_id]
    if tipo:
        condiciones.append("c.tipo = %s"); valores.append(tipo)
    if giro:
        condiciones.append("c.giro = %s"); valores.append(giro)
    if buscar:
        condiciones.append("(c.nombre ILIKE %s OR c.telefono ILIKE %s OR c.email ILIKE %s)")
        comodin = f"%{buscar}%"
        valores += [comodin, comodin, comodin]
    cur.execute(
        f"""SELECT c.*,
                   (SELECT COUNT(*) FROM crm_oportunidades o WHERE o.cliente_id = c.id AND o.etapa NOT IN ('ganado', 'perdido')) AS oportunidades_abiertas,
                   (SELECT COUNT(*) FROM crm_tareas t WHERE t.cliente_id = c.id AND t.completada = FALSE) AS tareas_pendientes
            FROM crm_clientes c
            WHERE {' AND '.join(condiciones)}
            ORDER BY c.nombre""",
        valores,
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_cliente_crm(empresa_id, cliente_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM crm_clientes WHERE id = %s AND empresa_id = %s", (cliente_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def actualizar_cliente_crm(empresa_id, cliente_id, nombre=None, tipo=None, telefono=None, email=None,
                            direccion=None, notas=None, giro=None):
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if nombre is not None:
        campos.append("nombre = %s"); valores.append(nombre)
    if tipo is not None:
        campos.append("tipo = %s"); valores.append(tipo)
    if telefono is not None:
        campos.append("telefono = %s"); valores.append(telefono)
    if email is not None:
        campos.append("email = %s"); valores.append(email)
    if direccion is not None:
        campos.append("direccion = %s"); valores.append(direccion)
    if notas is not None:
        campos.append("notas = %s"); valores.append(notas)
    if giro is not None:
        campos.append("giro = %s"); valores.append(giro)
    if not campos:
        cur.close(); conn.close()
        return obtener_cliente_crm(empresa_id, cliente_id)
    campos.append("actualizado_en = %s"); valores.append(ahora().isoformat(timespec="seconds"))
    valores += [cliente_id, empresa_id]
    cur.execute(f"UPDATE crm_clientes SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
    conn.commit()
    cur.close(); conn.close()
    return obtener_cliente_crm(empresa_id, cliente_id)


def eliminar_cliente_crm(empresa_id, cliente_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM crm_clientes WHERE id = %s AND empresa_id = %s", (cliente_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# ---- CRM de ventas: contactos ----

def crear_contacto_crm(cliente_id, nombre, puesto, telefono, email, es_principal):
    conn = get_connection()
    cur = conn.cursor()
    if es_principal:
        cur.execute("UPDATE crm_contactos SET es_principal = FALSE WHERE cliente_id = %s", (cliente_id,))
    cur.execute(
        """INSERT INTO crm_contactos (cliente_id, nombre, puesto, telefono, email, es_principal, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (cliente_id, nombre, puesto, telefono, email, es_principal, ahora().isoformat(timespec="seconds")),
    )
    contacto_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return contacto_id


def listar_contactos_crm(cliente_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM crm_contactos WHERE cliente_id = %s ORDER BY es_principal DESC, nombre",
        (cliente_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def actualizar_contacto_crm(contacto_id, nombre=None, puesto=None, telefono=None, email=None, es_principal=None):
    conn = get_connection()
    cur = conn.cursor()
    if es_principal:
        cur.execute(
            """UPDATE crm_contactos SET es_principal = FALSE
               WHERE cliente_id = (SELECT cliente_id FROM crm_contactos WHERE id = %s)""",
            (contacto_id,),
        )
    campos, valores = [], []
    if nombre is not None:
        campos.append("nombre = %s"); valores.append(nombre)
    if puesto is not None:
        campos.append("puesto = %s"); valores.append(puesto)
    if telefono is not None:
        campos.append("telefono = %s"); valores.append(telefono)
    if email is not None:
        campos.append("email = %s"); valores.append(email)
    if es_principal is not None:
        campos.append("es_principal = %s"); valores.append(es_principal)
    if campos:
        valores.append(contacto_id)
        cur.execute(f"UPDATE crm_contactos SET {', '.join(campos)} WHERE id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def eliminar_contacto_crm(contacto_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM crm_contactos WHERE id = %s", (contacto_id,))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# ---- CRM de ventas: pipeline de oportunidades ----

def crear_oportunidad_crm(empresa_id, cliente_id, titulo, valor_estimado, responsable_id,
                           fecha_cierre_estimada, notas, creado_por_id):
    conn = get_connection()
    cur = conn.cursor()
    ts = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO crm_oportunidades (empresa_id, cliente_id, titulo, etapa, valor_estimado, responsable_id,
                                           fecha_cierre_estimada, notas, creado_por_id, creado_en, actualizado_en)
           VALUES (%s, %s, %s, 'nuevo', %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, cliente_id, titulo, valor_estimado, responsable_id, fecha_cierre_estimada, notas,
         creado_por_id, ts, ts),
    )
    oportunidad_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return oportunidad_id


def listar_oportunidades_crm(empresa_id, cliente_id=None, etapa=None):
    conn = get_connection()
    cur = conn.cursor()
    condiciones = ["o.empresa_id = %s"]
    valores = [empresa_id]
    if cliente_id:
        condiciones.append("o.cliente_id = %s"); valores.append(cliente_id)
    if etapa:
        condiciones.append("o.etapa = %s"); valores.append(etapa)
    cur.execute(
        f"""SELECT o.*, c.nombre AS cliente_nombre, u.nombre_completo AS responsable_nombre
            FROM crm_oportunidades o
            JOIN crm_clientes c ON c.id = o.cliente_id
            LEFT JOIN users u ON u.id = o.responsable_id
            WHERE {' AND '.join(condiciones)}
            ORDER BY o.actualizado_en DESC""",
        valores,
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def actualizar_oportunidad_crm(empresa_id, oportunidad_id, titulo=None, etapa=None, valor_estimado=None,
                                responsable_id=None, fecha_cierre_estimada=None, notas=None):
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if titulo is not None:
        campos.append("titulo = %s"); valores.append(titulo)
    if etapa is not None:
        campos.append("etapa = %s"); valores.append(etapa)
    if valor_estimado is not None:
        campos.append("valor_estimado = %s"); valores.append(valor_estimado)
    if responsable_id is not None:
        campos.append("responsable_id = %s"); valores.append(responsable_id)
    if fecha_cierre_estimada is not None:
        campos.append("fecha_cierre_estimada = %s"); valores.append(fecha_cierre_estimada)
    if notas is not None:
        campos.append("notas = %s"); valores.append(notas)
    if not campos:
        cur.close(); conn.close()
        return
    campos.append("actualizado_en = %s"); valores.append(ahora().isoformat(timespec="seconds"))
    valores += [oportunidad_id, empresa_id]
    cur.execute(f"UPDATE crm_oportunidades SET {', '.join(campos)} WHERE id = %s AND empresa_id = %s", valores)
    conn.commit()
    cur.close(); conn.close()


def eliminar_oportunidad_crm(empresa_id, oportunidad_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM crm_oportunidades WHERE id = %s AND empresa_id = %s", (oportunidad_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


def obtener_oportunidad_crm(empresa_id, oportunidad_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM crm_oportunidades WHERE id = %s AND empresa_id = %s",
        (oportunidad_id, empresa_id),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


# ---- CRM de ventas: tareas/recordatorios de seguimiento ----

def crear_tarea_crm(empresa_id, cliente_id, oportunidad_id, titulo, descripcion, fecha_vencimiento,
                     asignado_a_id, creado_por_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO crm_tareas (empresa_id, cliente_id, oportunidad_id, titulo, descripcion, fecha_vencimiento,
                                    asignado_a_id, creado_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, cliente_id, oportunidad_id, titulo, descripcion, fecha_vencimiento, asignado_a_id,
         creado_por_id, ahora().isoformat(timespec="seconds")),
    )
    tarea_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return tarea_id


def listar_tareas_crm(empresa_id, cliente_id=None, solo_pendientes=False, asignado_a_id=None):
    conn = get_connection()
    cur = conn.cursor()
    condiciones = ["t.empresa_id = %s"]
    valores = [empresa_id]
    if cliente_id:
        condiciones.append("t.cliente_id = %s"); valores.append(cliente_id)
    if solo_pendientes:
        condiciones.append("t.completada = FALSE")
    if asignado_a_id:
        condiciones.append("t.asignado_a_id = %s"); valores.append(asignado_a_id)
    cur.execute(
        f"""SELECT t.*, c.nombre AS cliente_nombre, u.nombre_completo AS asignado_a_nombre
            FROM crm_tareas t
            JOIN crm_clientes c ON c.id = t.cliente_id
            LEFT JOIN users u ON u.id = t.asignado_a_id
            WHERE {' AND '.join(condiciones)}
            ORDER BY t.completada, t.fecha_vencimiento NULLS LAST""",
        valores,
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def marcar_tarea_crm(empresa_id, tarea_id, completada):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE crm_tareas SET completada = %s WHERE id = %s AND empresa_id = %s",
        (completada, tarea_id, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def eliminar_tarea_crm(empresa_id, tarea_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM crm_tareas WHERE id = %s AND empresa_id = %s", (tarea_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# ---- CRM de ventas: historial de interacciones ----

def crear_interaccion_crm(empresa_id, cliente_id, contacto_id, tipo, descripcion, usuario_id, fecha=None):
    conn = get_connection()
    cur = conn.cursor()
    fecha = fecha or ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO crm_interacciones (empresa_id, cliente_id, contacto_id, tipo, descripcion, usuario_id,
                                           fecha, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, cliente_id, contacto_id, tipo, descripcion, usuario_id, fecha,
         ahora().isoformat(timespec="seconds")),
    )
    interaccion_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return interaccion_id


def listar_interacciones_crm(empresa_id, cliente_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT i.*, u.nombre_completo AS usuario_nombre, ct.nombre AS contacto_nombre
           FROM crm_interacciones i
           LEFT JOIN users u ON u.id = i.usuario_id
           LEFT JOIN crm_contactos ct ON ct.id = i.contacto_id
           WHERE i.empresa_id = %s AND i.cliente_id = %s
           ORDER BY i.fecha DESC""",
        (empresa_id, cliente_id),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def eliminar_interaccion_crm(empresa_id, interaccion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM crm_interacciones WHERE id = %s AND empresa_id = %s", (interaccion_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


# ---- Asistente de IA flotante ----

def obtener_nombre_asistente_ia(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT nombre_asistente_ia FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return (row["nombre_asistente_ia"] if row else None) or "Mouse"


def actualizar_nombre_asistente_ia(empresa_id, nombre):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET nombre_asistente_ia = %s WHERE id = %s", (nombre.strip() or "Mouse", empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Chatbot de WhatsApp para clientes ----

def chatbot_whatsapp_activo(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT chatbot_whatsapp_activo FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return bool(row and row["chatbot_whatsapp_activo"])


def actualizar_chatbot_whatsapp_activo(empresa_id, activo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET chatbot_whatsapp_activo = %s WHERE id = %s", (bool(activo), empresa_id))
    conn.commit()
    cur.close(); conn.close()


def buscar_o_crear_cliente_crm_por_telefono(empresa_id, telefono, nombre_sugerido=None):
    """Para el chatbot de WhatsApp: si ya existe un cliente del CRM con
    ese teléfono, lo regresa; si no, crea uno nuevo (tipo prospecto) con
    el nombre de perfil de WhatsApp si se tiene, o un nombre genérico."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM crm_clientes WHERE empresa_id = %s AND telefono = %s LIMIT 1",
        (empresa_id, telefono),
    )
    row = cur.fetchone()
    if row:
        cur.close(); conn.close()
        return dict(row), False

    nombre = (nombre_sugerido or "").strip() or f"Cliente WhatsApp {telefono}"
    ts = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO crm_clientes (empresa_id, nombre, tipo, telefono, creado_en, actualizado_en)
           VALUES (%s, %s, 'prospecto', %s, %s, %s) RETURNING *""",
        (empresa_id, nombre, telefono, ts, ts),
    )
    nuevo = dict(cur.fetchone())
    conn.commit()
    cur.close(); conn.close()
    return nuevo, True


def crear_conocimiento_asistente(empresa_id, texto, creado_por_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO asistente_conocimiento (empresa_id, texto, creado_por_id, creado_en) VALUES (%s, %s, %s, %s) RETURNING id",
        (empresa_id, texto.strip(), creado_por_id, ahora().isoformat(timespec="seconds")),
    )
    nuevo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo_id


def listar_conocimiento_asistente(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT k.*, u.nombre_completo AS creado_por_nombre FROM asistente_conocimiento k
           LEFT JOIN users u ON u.id = k.creado_por_id
           WHERE k.empresa_id = %s ORDER BY k.id DESC""",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def eliminar_conocimiento_asistente(empresa_id, conocimiento_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM asistente_conocimiento WHERE id = %s AND empresa_id = %s", (conocimiento_id, empresa_id))
    eliminado = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return eliminado


def resumen_pendientes_usuario(empresa_id, usuario_id):
    """Para el saludo proactivo de Mouse al iniciar sesión: tareas de
    proyecto sin terminar asignadas a esta persona, y sus propias
    cotizaciones con seguimiento programado para hoy."""
    tareas_proyecto = listar_tareas_proyecto_usuario(empresa_id, usuario_id)
    hoy = ahora().date().isoformat()
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT folio, cliente_nombre FROM cotizaciones
           WHERE empresa_id = %s AND creado_por_id = %s AND fecha_seguimiento = %s""",
        (empresa_id, usuario_id, hoy),
    )
    cotizaciones_hoy = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return {
        "tareas_proyecto_pendientes": [
            {"descripcion": t["descripcion"], "proyecto": t["proyecto_nombre"], "fecha_limite": t["fecha_limite"]}
            for t in tareas_proyecto
        ],
        "cotizaciones_seguimiento_hoy": cotizaciones_hoy,
    }


# ---- CRM de ventas: difusiones masivas por WhatsApp ----

def previsualizar_destinatarios_difusion(empresa_id, tipo=None, giro=None):
    """Clientes que coinciden con el filtro, separados en los que sí
    tienen teléfono (a quienes de verdad se les mandaría el mensaje) y
    los que no (para avisar que se van a quedar fuera)."""
    conn = get_connection()
    cur = conn.cursor()
    condiciones = ["empresa_id = %s"]
    valores = [empresa_id]
    if tipo:
        condiciones.append("tipo = %s"); valores.append(tipo)
    if giro:
        condiciones.append("giro = %s"); valores.append(giro)
    cur.execute(f"SELECT id, nombre, telefono FROM crm_clientes WHERE {' AND '.join(condiciones)} ORDER BY nombre", valores)
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    con_telefono = [f for f in filas if (f.get("telefono") or "").strip()]
    sin_telefono = [f for f in filas if not (f.get("telefono") or "").strip()]
    return {"con_telefono": con_telefono, "sin_telefono": sin_telefono}


def crear_difusion(empresa_id, nombre, mensaje, tipo, giro, creado_por_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO crm_difusiones (empresa_id, nombre, mensaje, filtro_tipo, filtro_giro, creado_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, nombre, mensaje, tipo, giro, creado_por_id, ahora().isoformat(timespec="seconds")),
    )
    difusion_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return difusion_id


def registrar_envio_difusion(difusion_id, cliente_id, cliente_nombre, telefono, estado, error=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO crm_difusion_envios (difusion_id, cliente_id, cliente_nombre, telefono, estado, error, enviado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (difusion_id, cliente_id, cliente_nombre, telefono, estado, error, ahora().isoformat(timespec="seconds")),
    )
    conn.commit()
    cur.close(); conn.close()


def cerrar_difusion(difusion_id, total_destinatarios, total_enviados, total_fallidos):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """UPDATE crm_difusiones SET enviado_en = %s, total_destinatarios = %s, total_enviados = %s, total_fallidos = %s
           WHERE id = %s""",
        (ahora().isoformat(timespec="seconds"), total_destinatarios, total_enviados, total_fallidos, difusion_id),
    )
    conn.commit()
    cur.close(); conn.close()


def listar_difusiones(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT d.*, u.nombre_completo AS creado_por_nombre FROM crm_difusiones d
           LEFT JOIN users u ON u.id = d.creado_por_id
           WHERE d.empresa_id = %s ORDER BY d.id DESC""",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_difusion(empresa_id, difusion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM crm_difusiones WHERE id = %s AND empresa_id = %s", (difusion_id, empresa_id))
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    difusion = dict(row)
    cur.execute("SELECT * FROM crm_difusion_envios WHERE difusion_id = %s ORDER BY id", (difusion_id,))
    difusion["envios"] = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return difusion


# ---- CRM de ventas: importación desde Kommo (una sola vez) ----

def obtener_config_kommo(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT kommo_subdominio, kommo_token FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    return {"subdominio": row["kommo_subdominio"], "tiene_token": bool(row["kommo_token"])}


def obtener_credenciales_kommo(empresa_id):
    """Lectura interna (incluye el token) -- nunca se manda al frontend."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT kommo_subdominio, kommo_token FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row or not row["kommo_subdominio"] or not row["kommo_token"]:
        return None
    return {"subdominio": row["kommo_subdominio"], "token": row["kommo_token"]}


def guardar_config_kommo(empresa_id, subdominio, token=None):
    conn = get_connection()
    cur = conn.cursor()
    if token is not None:
        cur.execute(
            "UPDATE empresas SET kommo_subdominio = %s, kommo_token = %s WHERE id = %s",
            (subdominio, token, empresa_id),
        )
    else:
        cur.execute("UPDATE empresas SET kommo_subdominio = %s WHERE id = %s", (subdominio, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def kommo_map_obtener(empresa_id, kommo_tipo, kommo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM crm_kommo_map WHERE empresa_id = %s AND kommo_tipo = %s AND kommo_id = %s",
        (empresa_id, kommo_tipo, kommo_id),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def kommo_map_guardar(empresa_id, kommo_tipo, kommo_id, tickets_tabla, tickets_id, cliente_id=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO crm_kommo_map (empresa_id, kommo_tipo, kommo_id, tickets_tabla, tickets_id, cliente_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (empresa_id, kommo_tipo, kommo_id)
           DO UPDATE SET tickets_tabla = EXCLUDED.tickets_tabla, tickets_id = EXCLUDED.tickets_id, cliente_id = EXCLUDED.cliente_id""",
        (empresa_id, kommo_tipo, kommo_id, tickets_tabla, tickets_id, cliente_id, ahora().isoformat(timespec="seconds")),
    )
    conn.commit()
    cur.close(); conn.close()


def kommo_map_cargar_todo(empresa_id, kommo_tipo):
    """Trae TODO el mapa de un tipo de entidad de una sola consulta (para
    no hacer una consulta por cada lead/nota/tarea al importar)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT kommo_id, tickets_tabla, tickets_id, cliente_id FROM crm_kommo_map WHERE empresa_id = %s AND kommo_tipo = %s",
        (empresa_id, kommo_tipo),
    )
    filas = {r["kommo_id"]: dict(r) for r in cur.fetchall()}
    cur.close(); conn.close()
    return filas


def kommo_upsert_cliente(empresa_id, kommo_tipo, kommo_id, nombre, telefono, email, creado_por_id):
    """Crea el cliente en crm_clientes si no existía todavía (según el mapa
    de Kommo); si ya existe, lo actualiza por si cambió en Kommo desde la
    última importación. Regresa el id."""
    existente = kommo_map_obtener(empresa_id, kommo_tipo, kommo_id)
    conn = get_connection()
    cur = conn.cursor()
    ahora_iso = ahora().isoformat(timespec="seconds")
    if existente and existente["tickets_tabla"] == "crm_clientes":
        cur.execute(
            "UPDATE crm_clientes SET nombre = %s, telefono = COALESCE(%s, telefono), email = COALESCE(%s, email), actualizado_en = %s WHERE id = %s",
            (nombre, telefono, email, ahora_iso, existente["tickets_id"]),
        )
        cliente_id = existente["tickets_id"]
    else:
        cur.execute(
            """INSERT INTO crm_clientes (empresa_id, nombre, tipo, telefono, email, notas, creado_por_id, creado_en, actualizado_en)
               VALUES (%s, %s, 'prospecto', %s, %s, %s, %s, %s, %s) RETURNING id""",
            (empresa_id, nombre, telefono, email, "Importado de Kommo", creado_por_id, ahora_iso, ahora_iso),
        )
        cliente_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    kommo_map_guardar(empresa_id, kommo_tipo, kommo_id, "crm_clientes", cliente_id, cliente_id)
    return cliente_id


def kommo_upsert_contacto(empresa_id, cliente_id, kommo_id, nombre, puesto, telefono, email, es_principal):
    existente = kommo_map_obtener(empresa_id, "contact", kommo_id)
    conn = get_connection()
    cur = conn.cursor()
    if existente and existente["tickets_tabla"] == "crm_contactos":
        cur.execute(
            "UPDATE crm_contactos SET nombre = %s, puesto = COALESCE(%s, puesto), telefono = COALESCE(%s, telefono), email = COALESCE(%s, email) WHERE id = %s",
            (nombre, puesto, telefono, email, existente["tickets_id"]),
        )
        contacto_id = existente["tickets_id"]
    else:
        cur.execute(
            """INSERT INTO crm_contactos (cliente_id, nombre, puesto, telefono, email, es_principal, creado_en)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (cliente_id, nombre, puesto, telefono, email, es_principal, ahora().isoformat(timespec="seconds")),
        )
        contacto_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    kommo_map_guardar(empresa_id, "contact", kommo_id, "crm_contactos", contacto_id, cliente_id)
    return contacto_id


def kommo_upsert_oportunidad(empresa_id, cliente_id, kommo_id, titulo, etapa, valor_estimado, creado_por_id, es_ganado):
    existente = kommo_map_obtener(empresa_id, "lead", kommo_id)
    conn = get_connection()
    cur = conn.cursor()
    ahora_iso = ahora().isoformat(timespec="seconds")
    notas = f"Importado de Kommo (lead #{kommo_id})"
    if existente and existente["tickets_tabla"] == "crm_oportunidades":
        cur.execute(
            "UPDATE crm_oportunidades SET titulo = %s, etapa = %s, valor_estimado = %s, actualizado_en = %s WHERE id = %s",
            (titulo, etapa, valor_estimado, ahora_iso, existente["tickets_id"]),
        )
        oportunidad_id = existente["tickets_id"]
    else:
        cur.execute(
            """INSERT INTO crm_oportunidades (empresa_id, cliente_id, titulo, etapa, valor_estimado, notas, creado_por_id, creado_en, actualizado_en)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (empresa_id, cliente_id, titulo, etapa, valor_estimado, notas, creado_por_id, ahora_iso, ahora_iso),
        )
        oportunidad_id = cur.fetchone()["id"]
    if es_ganado:
        cur.execute("UPDATE crm_clientes SET tipo = 'cliente' WHERE id = %s AND tipo <> 'cliente'", (cliente_id,))
    conn.commit()
    cur.close(); conn.close()
    kommo_map_guardar(empresa_id, "lead", kommo_id, "crm_oportunidades", oportunidad_id, cliente_id)
    return oportunidad_id


def kommo_insertar_interaccion_si_no_existe(empresa_id, cliente_id, kommo_nota_id, descripcion, fecha):
    existente = kommo_map_obtener(empresa_id, "note", kommo_nota_id)
    if existente:
        return existente["tickets_id"], False
    conn = get_connection()
    cur = conn.cursor()
    ahora_iso = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO crm_interacciones (empresa_id, cliente_id, tipo, descripcion, fecha, creado_en)
           VALUES (%s, %s, 'nota', %s, %s, %s) RETURNING id""",
        (empresa_id, cliente_id, descripcion, fecha, ahora_iso),
    )
    interaccion_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    kommo_map_guardar(empresa_id, "note", kommo_nota_id, "crm_interacciones", interaccion_id, cliente_id)
    return interaccion_id, True


def kommo_insertar_tarea_si_no_existe(empresa_id, cliente_id, kommo_tarea_id, titulo, fecha_vencimiento, completada, creado_por_id):
    existente = kommo_map_obtener(empresa_id, "task", kommo_tarea_id)
    if existente:
        return existente["tickets_id"], False
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO crm_tareas (empresa_id, cliente_id, titulo, fecha_vencimiento, completada, creado_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, cliente_id, titulo, fecha_vencimiento, completada, creado_por_id, ahora().isoformat(timespec="seconds")),
    )
    tarea_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    kommo_map_guardar(empresa_id, "task", kommo_tarea_id, "crm_tareas", tarea_id, cliente_id)
    return tarea_id, True


# ---- WhatsApp (Twilio) por empresa ----

def obtener_config_whatsapp(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT whatsapp_account_sid, whatsapp_auth_token, whatsapp_from, whatsapp_template_sid FROM empresas WHERE id = %s",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    return {
        "account_sid": row["whatsapp_account_sid"],
        "auth_token": row["whatsapp_auth_token"],
        "whatsapp_from": row["whatsapp_from"],
        "template_sid": row["whatsapp_template_sid"],
    }


def actualizar_config_whatsapp(empresa_id, account_sid=None, auth_token=None, whatsapp_from=None, template_sid=None):
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if account_sid is not None:
        campos.append("whatsapp_account_sid = %s"); valores.append(account_sid or None)
    if auth_token is not None:
        campos.append("whatsapp_auth_token = %s"); valores.append(auth_token or None)
    if whatsapp_from is not None:
        campos.append("whatsapp_from = %s"); valores.append(whatsapp_from or None)
    if template_sid is not None:
        campos.append("whatsapp_template_sid = %s"); valores.append(template_sid or None)
    if campos:
        valores.append(empresa_id)
        cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


# ---- Consumo de recursos (IA / WhatsApp) por empresa ----

def registrar_consumo(empresa_id, tipo, cantidad=1, unidad="llamada", costo_estimado_usd=None, detalle=None):
    """Nunca debe tronar la operación real por esto — si falla el
    registro de consumo, se ignora en silencio (ver except en cada
    lugar donde se llama)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO consumo_recursos (empresa_id, tipo, cantidad, unidad, costo_estimado_usd, detalle, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (empresa_id, tipo, cantidad, unidad, costo_estimado_usd, detalle, ahora().isoformat(timespec="seconds")),
    )
    conn.commit()
    cur.close(); conn.close()


def resumen_consumo_por_empresa(fecha_desde=None, fecha_hasta=None):
    """Para el panel de Superadmin: por cada empresa, desglose de
    consumo por tipo (cantidad + costo estimado sumado), y el total
    general de cada una."""
    conn = get_connection()
    cur = conn.cursor()
    condiciones = ["1=1"]
    valores = []
    if fecha_desde:
        condiciones.append("creado_en >= %s"); valores.append(fecha_desde)
    if fecha_hasta:
        condiciones.append("creado_en <= %s"); valores.append(fecha_hasta + "T23:59:59")
    cur.execute(f"""
        SELECT e.id AS empresa_id, e.nombre AS empresa_nombre, c.tipo,
               SUM(c.cantidad) AS cantidad_total, SUM(COALESCE(c.costo_estimado_usd, 0)) AS costo_total
        FROM consumo_recursos c
        JOIN empresas e ON e.id = c.empresa_id
        WHERE {' AND '.join(condiciones)}
        GROUP BY e.id, e.nombre, c.tipo
        ORDER BY e.nombre, c.tipo
    """, valores)
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()

    por_empresa = {}
    for f in filas:
        emp = por_empresa.setdefault(f["empresa_id"], {"empresa_id": f["empresa_id"], "empresa_nombre": f["empresa_nombre"], "desglose": [], "costo_total": 0})
        emp["desglose"].append({"tipo": f["tipo"], "cantidad": float(f["cantidad_total"]), "costo_estimado_usd": float(f["costo_total"])})
        emp["costo_total"] += float(f["costo_total"])
    return list(por_empresa.values())


# ---- Uso de la base de datos por empresa (estimado, Superadmin) ----

def resumen_uso_db_por_empresa():
    """Para el panel de Superadmin: cuántos registros tiene cada empresa
    y qué tanto pesa (ESTIMADO) dentro de la base de datos compartida.

    No es un número exacto -- Neon (o cualquier Postgres) no separa el
    consumo por empresa, todas viven en la misma base. Lo que hacemos:
    por cada tabla que tenga una columna empresa_id, repartimos el
    tamaño real de esa tabla (pg_total_relation_size, ya incluye
    índices) proporcional a cuántas filas le tocan a cada empresa, y
    sumamos todas las tablas. Es un estimado razonable para comparar
    quién pesa más, no una factura exacta -- para eso hay que ver la
    consola de Neon."""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT id, nombre FROM empresas ORDER BY nombre")
    empresas = {
        r["id"]: {
            "empresa_id": r["id"],
            "empresa_nombre": r["nombre"],
            "total_registros": 0,
            "espacio_estimado_bytes": 0,
            "detalle_por_tabla": {},
        }
        for r in cur.fetchall()
    }

    cur.execute("""
        SELECT DISTINCT c.table_name
        FROM information_schema.columns c
        JOIN information_schema.tables t
          ON t.table_name = c.table_name AND t.table_schema = c.table_schema
        WHERE c.table_schema = 'public' AND c.column_name = 'empresa_id'
          AND t.table_type = 'BASE TABLE'
        ORDER BY c.table_name
    """)
    tablas = [r["table_name"] for r in cur.fetchall()]

    cur.execute("SELECT pg_database_size(current_database()) AS total")
    total_bd_bytes = cur.fetchone()["total"] or 0

    for tabla in tablas:
        cur.execute(
            psycopg2.sql.SQL(
                "SELECT empresa_id, COUNT(*) AS n FROM {} WHERE empresa_id IS NOT NULL GROUP BY empresa_id"
            ).format(psycopg2.sql.Identifier(tabla))
        )
        conteos = {r["empresa_id"]: r["n"] for r in cur.fetchall()}
        if not conteos:
            continue
        total_tabla_filas = sum(conteos.values())
        cur.execute("SELECT pg_total_relation_size(%s) AS bytes", (tabla,))
        tabla_bytes = cur.fetchone()["bytes"] or 0
        for empresa_id, n in conteos.items():
            if empresa_id not in empresas:
                continue  # empresa ya no existe -- no la mostramos
            empresas[empresa_id]["total_registros"] += n
            empresas[empresa_id]["espacio_estimado_bytes"] += tabla_bytes * (n / total_tabla_filas)
            empresas[empresa_id]["detalle_por_tabla"][tabla] = n

    cur.close(); conn.close()

    resultado = []
    for emp in empresas.values():
        emp["espacio_estimado_mb"] = round(emp["espacio_estimado_bytes"] / (1024 * 1024), 2)
        emp["porcentaje_bd"] = round((emp["espacio_estimado_bytes"] / total_bd_bytes * 100), 2) if total_bd_bytes else 0
        del emp["espacio_estimado_bytes"]
        resultado.append(emp)
    resultado.sort(key=lambda e: e["total_registros"], reverse=True)

    return {"total_bd_mb": round(total_bd_bytes / (1024 * 1024), 2), "empresas": resultado}


# ---- Cotizador interno de costos por empresa (Superadmin > Costos y renta) ----

def obtener_costos_empresa(empresa_id):
    """Configuración guardada del cotizador para esta empresa (qué módulos
    tiene, precios, infraestructura) — None si nunca se ha guardado nada."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT config_json, actualizado_en FROM costos_empresa WHERE empresa_id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    try:
        config = json.loads(row["config_json"])
    except (ValueError, TypeError):
        config = {}
    config["actualizado_en"] = row["actualizado_en"]
    return config


def guardar_costos_empresa(empresa_id, config: dict):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO costos_empresa (empresa_id, config_json, actualizado_en)
           VALUES (%s, %s, %s)
           ON CONFLICT (empresa_id)
           DO UPDATE SET config_json = EXCLUDED.config_json, actualizado_en = EXCLUDED.actualizado_en""",
        (empresa_id, json.dumps(config), now),
    )
    conn.commit()
    cur.close(); conn.close()


def resumen_costos_empresas():
    """Para el panel de Superadmin: por cada empresa que ya tiene su
    cotización configurada, cuánto se le cobra de renta mensual, cuánto
    cuesta de verdad (infraestructura + recursos de IA/WhatsApp/GPS de
    los módulos activos) y el margen — para verlo de un vistazo sin
    entrar a cada una."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT e.id AS empresa_id, e.nombre AS empresa_nombre, c.config_json, c.actualizado_en
        FROM costos_empresa c
        JOIN empresas e ON e.id = c.empresa_id
        ORDER BY e.nombre
    """)
    filas = cur.fetchall()
    cur.close(); conn.close()

    resultado = []
    for f in filas:
        try:
            config = json.loads(f["config_json"])
        except (ValueError, TypeError):
            config = {}
        modulos = [m for m in config.get("modulos", []) if m.get("on")]
        infra = [i for i in config.get("infra", []) if i.get("on")]
        renta_total = sum(float(m.get("rent", 0) or 0) for m in modulos)
        setup_total = sum(float(m.get("setup", 0) or 0) for m in modulos)
        costo_infra = sum(float(i.get("cost", 0) or 0) for i in infra)
        costo_recursos = sum(
            float(r.get("cost", 0) or 0)
            for m in modulos for r in m.get("resources", []) if r.get("on")
        )
        costo_total = costo_infra + costo_recursos
        margen = round(((renta_total - costo_total) / renta_total) * 100) if renta_total else 0
        resultado.append({
            "empresa_id": f["empresa_id"],
            "empresa_nombre": f["empresa_nombre"],
            "producto": config.get("producto", "ti"),
            "renta_mensual": renta_total,
            "setup_total": setup_total,
            "costo_mensual": costo_total,
            "margen_pct": margen,
            "actualizado_en": f["actualizado_en"],
        })
    return resultado


# ---- Cotizador de costos INDEPENDIENTE de empresa (Superadmin > Cotizador) ----

def crear_cotizacion_costos(nombre_cliente, empresa_id, creado_por_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO cotizaciones_costos (empresa_id, nombre_cliente, config_json, creado_por_id, creado_en, actualizado_en)
           VALUES (%s, %s, '{}', %s, %s, %s) RETURNING id""",
        (empresa_id, nombre_cliente, creado_por_id, now, now),
    )
    nuevo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo_id


def obtener_cotizacion_costos(cotizacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT c.*, e.nombre AS empresa_nombre
        FROM cotizaciones_costos c
        LEFT JOIN empresas e ON e.id = c.empresa_id
        WHERE c.id = %s
    """, (cotizacion_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    cotizacion = dict(row)
    try:
        cotizacion["config"] = json.loads(cotizacion.pop("config_json"))
    except (ValueError, TypeError):
        cotizacion["config"] = {}
        cotizacion.pop("config_json", None)
    return cotizacion


def obtener_cotizacion_por_empresa(empresa_id):
    """La cotización más reciente ya ligada a esta empresa (si tiene
    alguna) — para que el botón "🧾 Cotización" de su tarjeta reutilice
    la misma en vez de crear una nueva cada vez que le dan clic."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT id FROM cotizaciones_costos WHERE empresa_id = %s ORDER BY actualizado_en DESC LIMIT 1",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def actualizar_cotizacion_costos(cotizacion_id, nombre_cliente, empresa_id, config):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE cotizaciones_costos
           SET nombre_cliente = %s, empresa_id = %s, config_json = %s, actualizado_en = %s
           WHERE id = %s""",
        (nombre_cliente, empresa_id, json.dumps(config), now, cotizacion_id),
    )
    conn.commit()
    cur.close(); conn.close()


PREFIJOS_FOLIO_COTIZADOR = {"ti": "COT-SW", "dental": "COT-DS", "otros": "COT-OS"}
PREFIJO_NOTA_VENTA = "NV"


def _folios_en_uso(cur, excluir_id=None):
    """{folio: cotizacion_id} de todas las cotizaciones (folio de la
    cotización y folio de su nota de venta)."""
    cur.execute("SELECT id, config_json FROM cotizaciones_costos")
    usados = {}
    for f in cur.fetchall():
        if excluir_id and f["id"] == excluir_id:
            continue
        try:
            cfg = json.loads(f["config_json"] or "{}")
        except (ValueError, TypeError):
            continue
        for fol in ((cfg.get("cliente") or {}).get("folio"), (cfg.get("nota") or {}).get("folio")):
            if fol:
                usados[str(fol).strip().upper()] = f["id"]
    return usados


def _siguiente_folio(cur, prefijo, usados):
    """Siguiente consecutivo atómico del prefijo. La primera vez arranca
    del folio más alto que ya exista guardado (para no repetir los que se
    escribieron a mano antes de este cambio)."""
    patron = re.compile(r"^" + re.escape(prefijo) + r"-(\d+)$")
    maximo = max([int(m.group(1)) for m in (patron.match(f) for f in usados) if m] or [0])
    cur.execute(
        """INSERT INTO folios_consecutivos (prefijo, ultimo) VALUES (%s, %s)
           ON CONFLICT (prefijo) DO UPDATE SET ultimo = GREATEST(folios_consecutivos.ultimo, EXCLUDED.ultimo - 1) + 1
           RETURNING ultimo""",
        (prefijo, maximo + 1),
    )
    return f"{prefijo}-{cur.fetchone()['ultimo']:04d}"


def asignar_folios_cotizacion(cotizacion_id, config):
    """Pone (si hace falta) el folio automático de la cotización y, si
    tiene nota de venta, el de la nota. Respeta el que ya tenga si es del
    prefijo correcto y no lo usa otra cotización (ej. al duplicar se
    copia el folio de la original: aquí se le da uno nuevo)."""
    config = dict(config or {})
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("LOCK TABLE folios_consecutivos IN SHARE ROW EXCLUSIVE MODE")
        usados = _folios_en_uso(cur, excluir_id=cotizacion_id)
        prefijo = PREFIJOS_FOLIO_COTIZADOR.get(config.get("producto") or "ti", "COT-SW")
        cliente = dict(config.get("cliente") or {})
        folio = str(cliente.get("folio") or "").strip().upper()
        if not re.match(r"^" + re.escape(prefijo) + r"-\d+$", folio) or folio in usados:
            folio = _siguiente_folio(cur, prefijo, usados)
        cliente["folio"] = folio
        config["cliente"] = cliente
        usados[folio] = cotizacion_id

        nota = config.get("nota")
        if isinstance(nota, dict) and nota.get("activa"):
            nota = dict(nota)
            nf = str(nota.get("folio") or "").strip().upper()
            if not re.match(r"^" + PREFIJO_NOTA_VENTA + r"-\d+$", nf) or nf in usados:
                nf = _siguiente_folio(cur, PREFIJO_NOTA_VENTA, usados)
            nota["folio"] = nf
            config["nota"] = nota
        conn.commit()
    finally:
        cur.close(); conn.close()
    return config


PREFIJO_ACTA_INVENTARIO = "AEI"


def crear_acta_inventario(empresa_id, datos, creado_por_id):
    """Guarda un acta de entrega de inventario con su folio automático (AEI-0001...,
    consecutivo por empresa) y la regresa."""
    conn = get_connection()
    cur = conn.cursor()
    try:
        clave = f"{PREFIJO_ACTA_INVENTARIO}-E{int(empresa_id)}"
        cur.execute("SELECT COALESCE(MAX(CAST(SPLIT_PART(folio, '-', 2) AS INTEGER)), 0) AS m FROM actas_inventario WHERE empresa_id = %s",
                    (empresa_id,))
        maximo = cur.fetchone()["m"]
        cur.execute("""INSERT INTO folios_consecutivos (prefijo, ultimo) VALUES (%s, %s)
                       ON CONFLICT (prefijo) DO UPDATE SET ultimo = GREATEST(folios_consecutivos.ultimo, EXCLUDED.ultimo - 1) + 1
                       RETURNING ultimo""", (clave, maximo + 1))
        folio = f"{PREFIJO_ACTA_INVENTARIO}-{cur.fetchone()['ultimo']:04d}"
        datos = dict(datos or {}, folio=folio)
        now = ahora().isoformat(timespec="seconds")
        cur.execute("""INSERT INTO actas_inventario (empresa_id, folio, datos_json, creado_por_id, creado_en)
                       VALUES (%s, %s, %s, %s, %s) RETURNING id""", (empresa_id, folio, json.dumps(datos), creado_por_id, now))
        nuevo_id = cur.fetchone()["id"]
        conn.commit()
    finally:
        cur.close(); conn.close()
    return {"id": nuevo_id, "folio": folio, "datos": datos, "creado_en": now}


def listar_actas_inventario(empresa_id, limite=30):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT a.id, a.folio, a.datos_json, a.creado_en, u.nombre_completo AS creado_por
                   FROM actas_inventario a LEFT JOIN users u ON u.id = a.creado_por_id
                   WHERE a.empresa_id = %s ORDER BY a.id DESC LIMIT %s""", (empresa_id, limite))
    filas = []
    for r in cur.fetchall():
        d = dict(r)
        try:
            d["datos"] = json.loads(d.pop("datos_json") or "{}")
        except ValueError:
            d["datos"] = {}
        filas.append(d)
    cur.close(); conn.close()
    return filas


def obtener_acta_inventario(empresa_id, acta_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, folio, datos_json, creado_en FROM actas_inventario WHERE id = %s AND empresa_id = %s",
                (acta_id, empresa_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    if not r:
        return None
    d = dict(r)
    d["datos"] = json.loads(d.pop("datos_json") or "{}")
    return d


def eliminar_cotizacion_costos(cotizacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM cotizaciones_costos WHERE id = %s", (cotizacion_id,))
    conn.commit()
    cur.close(); conn.close()


def listar_cotizaciones_costos():
    """Todas las cotizaciones — ligadas a una empresa ya dada de alta o
    no (prospectos) — con su renta/costo/margen, para el panel de
    Superadmin. Mismo cálculo que resumen_costos_empresas, generalizado."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT c.id, c.empresa_id, e.nombre AS empresa_nombre, c.nombre_cliente, c.config_json, c.actualizado_en
        FROM cotizaciones_costos c
        LEFT JOIN empresas e ON e.id = c.empresa_id
        ORDER BY c.actualizado_en DESC
    """)
    filas = cur.fetchall()
    cur.close(); conn.close()

    resultado = []
    for f in filas:
        try:
            config = json.loads(f["config_json"])
        except (ValueError, TypeError):
            config = {}
        modulos = [m for m in config.get("modulos", []) if m.get("on")]
        infra = [i for i in config.get("infra", []) if i.get("on")]
        renta_total = sum(float(m.get("rent", 0) or 0) for m in modulos)
        setup_total = sum(float(m.get("setup", 0) or 0) for m in modulos)
        costo_infra = sum(float(i.get("cost", 0) or 0) for i in infra)
        costo_recursos = sum(
            float(r.get("cost", 0) or 0)
            for m in modulos for r in m.get("resources", []) if r.get("on")
        )
        costo_total = costo_infra + costo_recursos
        margen = round(((renta_total - costo_total) / renta_total) * 100) if renta_total else 0
        resultado.append({
            "id": f["id"],
            "empresa_id": f["empresa_id"],
            "empresa_nombre": f["empresa_nombre"],
            "nombre_cliente": f["nombre_cliente"] or f["empresa_nombre"] or "—",
            "producto": config.get("producto", "ti"),
            "folio": (config.get("cliente") or {}).get("folio"),
            # Qué se cotizó (para buscar): los conceptos incluidos, con su cantidad.
            "descripcion": [((f"{int(m.get('cantidad') or 1)} × " if int(m.get("cantidad") or 1) > 1 else "") + str(m.get("name") or "").strip())
                            for m in modulos if str(m.get("name") or "").strip()],
            "contacto": (config.get("cliente") or {}).get("contacto"),
            "nota_folio": (config.get("nota") or {}).get("folio") if (config.get("nota") or {}).get("activa") else None,
            "renta_mensual": renta_total,
            "setup_total": setup_total,
            "costo_mensual": costo_total,
            "margen_pct": margen,
            "actualizado_en": f["actualizado_en"],
        })
    return resultado


def obtener_datos_pago_cotizador_costos():
    """Dato global (no por empresa ni por cotizacion) del Cotizador de
    sistema TI -- ver comentario en la creación de la tabla."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT datos_pago FROM cotizador_costos_configuracion WHERE id = 1")
    row = cur.fetchone()
    cur.close(); conn.close()
    return row["datos_pago"] if row else None


def guardar_datos_pago_cotizador_costos(datos_pago):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO cotizador_costos_configuracion (id, datos_pago) VALUES (1, %s)
           ON CONFLICT (id) DO UPDATE SET datos_pago = EXCLUDED.datos_pago""",
        (datos_pago,),
    )
    conn.commit()
    cur.close(); conn.close()


# ---------------------------------------------------------------- historial de cambios de Microsip

def hist_cursor(empresa_id, fuente):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT desde FROM microsip_hist_cursor WHERE empresa_id = %s AND fuente = %s", (empresa_id, fuente))
    r = cur.fetchone()
    cur.close(); conn.close()
    return r["desde"] if r else None


def hist_fotos(empresa_id, fuente, ids):
    if not ids:
        return {}
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT registro_id, datos FROM microsip_hist_foto
                   WHERE empresa_id = %s AND fuente = %s AND registro_id = ANY(%s)""", (empresa_id, fuente, list(ids)))
    r = {x["registro_id"]: x["datos"] for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def hist_guardar(empresa_id, fuente, eventos, fotos, desde, error=None):
    """Guarda en una sola transacción los cambios detectados, las fotos nuevas y hasta dónde se revisó."""
    conn = get_connection()
    cur = conn.cursor()
    try:
        if eventos:
            psycopg2.extras.execute_values(cur, """INSERT INTO microsip_hist_evento
                (empresa_id, fuente, registro_id, folio, tipo, accion, usuario, fecha_hora, cambios) VALUES %s""",
                [(empresa_id, fuente, e["registro_id"], e.get("folio"), e.get("tipo"), e["accion"], e.get("usuario"),
                  e.get("fecha_hora"), json.dumps(e.get("cambios"), ensure_ascii=False) if e.get("cambios") is not None else None)
                 for e in eventos])
        if fotos:
            psycopg2.extras.execute_values(cur, """INSERT INTO microsip_hist_foto (empresa_id, fuente, registro_id, datos)
                VALUES %s ON CONFLICT (empresa_id, fuente, registro_id) DO UPDATE SET datos = EXCLUDED.datos""",
                [(empresa_id, fuente, rid, json.dumps(d, ensure_ascii=False)) for rid, d in fotos.items()])
        cur.execute("""INSERT INTO microsip_hist_cursor (empresa_id, fuente, desde, revisado_en, error)
                       VALUES (%s, %s, %s, NOW(), %s)
                       ON CONFLICT (empresa_id, fuente) DO UPDATE SET
                           desde = COALESCE(EXCLUDED.desde, microsip_hist_cursor.desde),
                           revisado_en = NOW(), error = EXCLUDED.error""", (empresa_id, fuente, desde, error))
        conn.commit()
    finally:
        cur.close(); conn.close()


def hist_eventos(empresa_id, fuente, registro_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, accion, usuario, fecha_hora, cambios, detectado_en, folio, tipo FROM microsip_hist_evento
                   WHERE empresa_id = %s AND fuente = %s AND registro_id = %s ORDER BY fecha_hora, id""",
                (empresa_id, fuente, registro_id))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def hist_recientes(empresa_id, fuente=None, usuario=None, desde=None, hasta=None, limite=300):
    conn = get_connection()
    cur = conn.cursor()
    cond, params = ["empresa_id = %s"], [empresa_id]
    if fuente:
        cond.append("fuente = %s"); params.append(fuente)
    if usuario:
        cond.append("usuario ILIKE %s"); params.append(f"%{usuario}%")
    if desde:
        cond.append("fecha_hora >= %s"); params.append(desde)
    if hasta:
        cond.append("fecha_hora < %s"); params.append(hasta)
    cur.execute(f"""SELECT id, fuente, registro_id, folio, tipo, accion, usuario, fecha_hora, cambios FROM microsip_hist_evento
                    WHERE {' AND '.join(cond)} ORDER BY fecha_hora DESC, id DESC LIMIT %s""", params + [int(limite)])
    r = [dict(x) for x in cur.fetchall()]
    cur.execute("SELECT DISTINCT usuario FROM microsip_hist_evento WHERE empresa_id = %s AND usuario IS NOT NULL ORDER BY 1", (empresa_id,))
    usuarios = [x["usuario"] for x in cur.fetchall()]
    cur.close(); conn.close()
    return r, usuarios


def hist_estado(empresa_id):
    """Desde cuándo se registra y cuándo fue la última revisión (para mostrarlo en pantalla)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT MIN(detectado_en) AS desde, COUNT(*) AS eventos FROM microsip_hist_evento WHERE empresa_id = %s", (empresa_id,))
    a = dict(cur.fetchone())
    cur.execute("""SELECT fuente, revisado_en, error FROM microsip_hist_cursor WHERE empresa_id = %s""", (empresa_id,))
    a["fuentes"] = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return a


def hist_candado():
    """Candado de Postgres para que, si hay varios procesos del servidor, solo uno revise Microsip a la vez.
    Regresa la conexión que lo sostiene (cerrarla lo suelta) o None si otro proceso ya lo tiene.
    Conexión directa (fuera del pool): el candado vive mientras viva la conexión."""
    conn = get_connection(directa=True)
    cur = conn.cursor()
    cur.execute("SELECT pg_try_advisory_lock(7740021) AS ok")
    ok = cur.fetchone()["ok"]
    cur.close()
    if not ok:
        conn.close()
        return None
    return conn


# ---- Folio de OC → datos particulares del pedido (configuración y bitácora) ----
def obtener_oc_pedido(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT oc_pedido_json FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    try:
        return json.loads((row or {}).get("oc_pedido_json") or "{}") or {}
    except (TypeError, ValueError):
        return {}


def guardar_oc_pedido(empresa_id, datos):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET oc_pedido_json = %s WHERE id = %s", (json.dumps(datos, ensure_ascii=False, default=str), empresa_id))
    conn.commit()
    cur.close(); conn.close()


def oc_pedido_candado():
    """Candado de Postgres: solo un proceso del servidor llena folios de OC a la vez (None si otro lo tiene)."""
    conn = get_connection(directa=True)
    cur = conn.cursor()
    cur.execute("SELECT pg_try_advisory_lock(7740022) AS ok")
    ok = cur.fetchone()["ok"]
    cur.close()
    if not ok:
        conn.close()
        return None
    return conn


# ---- Shopify (ventas de la tienda en línea) ----

def obtener_config_shopify(empresa_id):
    """Trae TODO, incluido el access token — solo para uso interno
    (consultar la API real). Nunca se manda esto tal cual al frontend."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT shopify_shop_domain, shopify_access_token FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row or not row["shopify_shop_domain"] or not row["shopify_access_token"]:
        return None
    return {"shop_domain": row["shopify_shop_domain"], "access_token": row["shopify_access_token"]}


def obtener_config_shopify_publica(empresa_id):
    """Igual que obtener_config_shopify, pero SIN el access token/secret —
    para mostrar en la pantalla de Administrar (solo dice si ya hay uno
    guardado, y si ya se conectó por OAuth)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT shopify_shop_domain, shopify_access_token, shopify_client_id, shopify_client_secret FROM empresas WHERE id = %s",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    return {
        "shop_domain": row["shopify_shop_domain"],
        "client_id": row["shopify_client_id"],
        "tiene_client_secret": bool(row["shopify_client_secret"]),
        "conectado": bool(row["shopify_access_token"]),
    }


def obtener_credenciales_oauth_shopify(empresa_id):
    """Client ID/Secret guardados, para armar la URL de autorización y
    canjear el código — uso interno, nunca se manda al frontend."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT shopify_shop_domain, shopify_client_id, shopify_client_secret FROM empresas WHERE id = %s",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row or not row["shopify_client_id"] or not row["shopify_client_secret"] or not row["shopify_shop_domain"]:
        return None
    return {"shop_domain": row["shopify_shop_domain"], "client_id": row["shopify_client_id"], "client_secret": row["shopify_client_secret"]}


def actualizar_config_shopify(empresa_id, shop_domain, client_id=None, client_secret=None):
    """access_token se guarda aparte, cuando se completa el OAuth (ver
    guardar_access_token_shopify) — aquí solo se guardan los datos que
    el admin captura a mano (dominio, client id, client secret)."""
    conn = get_connection()
    cur = conn.cursor()
    campos = ["shopify_shop_domain = %s"]
    valores = [shop_domain]
    if client_id is not None:
        campos.append("shopify_client_id = %s"); valores.append(client_id or None)
    if client_secret is not None:
        campos.append("shopify_client_secret = %s"); valores.append(client_secret or None)
    valores.append(empresa_id)
    cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", valores)
    conn.commit()
    cur.close(); conn.close()


def guardar_estado_oauth_shopify(empresa_id, state):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET shopify_oauth_state = %s WHERE id = %s", (state, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def verificar_y_limpiar_estado_oauth_shopify(empresa_id, state):
    """True si el 'state' coincide con el que se guardó al iniciar el
    OAuth (protección básica contra CSRF) — y lo borra para que no se
    pueda reusar."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT shopify_oauth_state FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    coincide = bool(row and row["shopify_oauth_state"] and row["shopify_oauth_state"] == state)
    cur.execute("UPDATE empresas SET shopify_oauth_state = NULL WHERE id = %s", (empresa_id,))
    conn.commit()
    cur.close(); conn.close()
    return coincide


def guardar_access_token_shopify(empresa_id, access_token):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET shopify_access_token = %s WHERE id = %s", (access_token, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def obtener_empresa_id_por_shopify_domain(shop_domain):
    """Respaldo para cuando el OAuth de Shopify llega SIN el 'state' que
    nosotros generamos (ej. si el admin usó el botón "Instalar app" del
    propio Dev Dashboard de Shopify en vez del link de nuestra app) —
    busca a qué empresa le pertenece ese dominio."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM empresas WHERE shopify_shop_domain = %s", (shop_domain,))
    filas = cur.fetchall()
    cur.close(); conn.close()
    if len(filas) == 1:
        return filas[0]["id"]
    return None


# ---- DS Core (Dentsply Sirona) -- conexión de laboratorio para que el
# estudiante importe su pedido con el código que le da el maestro,
# mismo patrón que la config/OAuth de Shopify de arriba. ----

def obtener_config_dscore_publica(empresa_id):
    """Igual que obtener_config_shopify_publica -- SIN tokens/secret, para
    mostrar en Administrar → Laboratorio → DS Core."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT dscore_base_host, dscore_client_id, dscore_client_secret, dscore_access_token FROM empresas WHERE id = %s",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        return None
    return {
        "base_host": row["dscore_base_host"],
        "client_id": row["dscore_client_id"],
        "tiene_client_secret": bool(row["dscore_client_secret"]),
        "conectado": bool(row["dscore_access_token"]),
    }


def obtener_credenciales_oauth_dscore(empresa_id):
    """Client ID/Secret/host guardados, para armar la URL de login y
    canjear el código -- uso interno, nunca se manda al frontend."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT dscore_base_host, dscore_client_id, dscore_client_secret FROM empresas WHERE id = %s",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row or not row["dscore_client_id"] or not row["dscore_base_host"]:
        return None
    return {"base_host": row["dscore_base_host"], "client_id": row["dscore_client_id"], "client_secret": row["dscore_client_secret"]}


def actualizar_config_dscore(empresa_id, base_host, client_id=None, client_secret=None):
    conn = get_connection()
    cur = conn.cursor()
    campos = ["dscore_base_host = %s"]
    valores = [base_host]
    if client_id is not None:
        campos.append("dscore_client_id = %s"); valores.append(client_id or None)
    if client_secret is not None:
        campos.append("dscore_client_secret = %s"); valores.append(client_secret or None)
    valores.append(empresa_id)
    cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", valores)
    conn.commit()
    cur.close(); conn.close()


def guardar_estado_oauth_dscore(empresa_id, state, code_verifier):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE empresas SET dscore_oauth_state = %s, dscore_oauth_code_verifier = %s WHERE id = %s",
        (state, code_verifier, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def verificar_y_limpiar_estado_oauth_dscore(empresa_id, state):
    """Si el 'state' coincide con el que se guardó al iniciar el OAuth
    (protección básica contra CSRF), regresa el code_verifier guardado
    (para el intercambio con PKCE) -- o None si no coincidió. Siempre lo
    borra para que no se pueda reusar."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT dscore_oauth_state, dscore_oauth_code_verifier FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    coincide = bool(row and row["dscore_oauth_state"] and row["dscore_oauth_state"] == state)
    code_verifier = row["dscore_oauth_code_verifier"] if coincide else None
    cur.execute("UPDATE empresas SET dscore_oauth_state = NULL, dscore_oauth_code_verifier = NULL WHERE id = %s", (empresa_id,))
    conn.commit()
    cur.close(); conn.close()
    return code_verifier


def guardar_tokens_dscore(empresa_id, access_token, refresh_token, expira_en):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE empresas SET dscore_access_token = %s, dscore_refresh_token = %s, dscore_token_expira_en = %s WHERE id = %s",
        (access_token, refresh_token, expira_en, empresa_id),
    )
    conn.commit()
    cur.close(); conn.close()


def obtener_tokens_dscore(empresa_id):
    """Trae TODO, incluidos los tokens -- solo para uso interno (consultar
    la API real). Nunca se manda esto tal cual al frontend."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT dscore_base_host, dscore_access_token, dscore_refresh_token, dscore_token_expira_en FROM empresas WHERE id = %s",
        (empresa_id,),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row or not row["dscore_base_host"] or not row["dscore_access_token"]:
        return None
    return {
        "base_host": row["dscore_base_host"],
        "access_token": row["dscore_access_token"],
        "refresh_token": row["dscore_refresh_token"],
        "expira_en": row["dscore_token_expira_en"],
    }


def desconectar_dscore(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE empresas SET dscore_access_token = NULL, dscore_refresh_token = NULL, dscore_token_expira_en = NULL WHERE id = %s",
        (empresa_id,),
    )
    conn.commit()
    cur.close(); conn.close()


# ---- Gantt de proyectos ----

def obtener_tareas_gantt(proyecto_id):
    """Regresa las tareas del proyecto en la forma exacta que espera el
    componente de Gantt: {id, name, category, start, end, dependsOn:[],
    subtasks:{planning:{start,end}, execution:{start,end}, completed}}."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT id, descripcion, categoria, fecha_inicio, fecha_limite,
                  gantt_plan_inicio, gantt_plan_fin, gantt_ejec_inicio, gantt_ejec_fin, estado
           FROM proyecto_tareas WHERE proyecto_id = %s ORDER BY id""",
        (proyecto_id,),
    )
    filas = [dict(r) for r in cur.fetchall()]
    cur.execute(
        """SELECT d.tarea_id, d.depende_de_id FROM proyecto_tarea_dependencias d
           JOIN proyecto_tareas t ON t.id = d.tarea_id WHERE t.proyecto_id = %s""",
        (proyecto_id,),
    )
    deps_por_tarea = {}
    for d in cur.fetchall():
        deps_por_tarea.setdefault(d["tarea_id"], []).append(str(d["depende_de_id"]))
    cur.close(); conn.close()

    resultado = []
    for f in filas:
        inicio = f["fecha_inicio"] or f["fecha_limite"]
        fin = f["fecha_limite"] or f["fecha_inicio"]
        resultado.append({
            "id": str(f["id"]),
            "name": f["descripcion"],
            "category": f["categoria"] or "general",
            "start": inicio,
            "end": fin,
            "dependsOn": deps_por_tarea.get(f["id"], []),
            "subtasks": {
                "planning": {"start": f["gantt_plan_inicio"] or inicio, "end": f["gantt_plan_fin"] or inicio},
                "execution": {"start": f["gantt_ejec_inicio"] or inicio, "end": f["gantt_ejec_fin"] or fin},
                "completed": f["estado"] == "completada",
            },
        })
    return resultado


def _reemplazar_dependencias_tarea(cur, tarea_id, depende_de_ids):
    cur.execute("DELETE FROM proyecto_tarea_dependencias WHERE tarea_id = %s", (tarea_id,))
    for dep_id in (depende_de_ids or []):
        try:
            dep_id_int = int(dep_id)
        except (TypeError, ValueError):
            continue
        if dep_id_int == tarea_id:
            continue  # una tarea no puede depender de sí misma
        cur.execute(
            "INSERT INTO proyecto_tarea_dependencias (tarea_id, depende_de_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (tarea_id, dep_id_int),
        )


def crear_tarea_gantt(proyecto_id, creado_por_id, datos):
    """datos: {name, category, start, end, dependsOn:[], subtasks:{planning:{start,end}, execution:{start,end}, completed}}"""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    sub = datos.get("subtasks") or {}
    cur.execute(
        """INSERT INTO proyecto_tareas
               (proyecto_id, usuario_id, descripcion, estado, fecha_inicio, fecha_limite, categoria,
                gantt_plan_inicio, gantt_plan_fin, gantt_ejec_inicio, gantt_ejec_fin, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (
            proyecto_id, creado_por_id, datos["name"].strip(),
            "completada" if sub.get("completed") else "pendiente",
            datos.get("start"), datos.get("end"), (datos.get("category") or "").strip() or None,
            (sub.get("planning") or {}).get("start"), (sub.get("planning") or {}).get("end"),
            (sub.get("execution") or {}).get("start"), (sub.get("execution") or {}).get("end"),
            now, now,
        ),
    )
    tarea_id = cur.fetchone()["id"]
    _reemplazar_dependencias_tarea(cur, tarea_id, datos.get("dependsOn"))
    conn.commit()
    cur.close(); conn.close()
    return tarea_id


def actualizar_tarea_gantt(tarea_id, datos):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    sub = datos.get("subtasks") or {}
    cur.execute(
        """UPDATE proyecto_tareas SET
               descripcion = %s, estado = %s, fecha_inicio = %s, fecha_limite = %s, categoria = %s,
               gantt_plan_inicio = %s, gantt_plan_fin = %s, gantt_ejec_inicio = %s, gantt_ejec_fin = %s,
               actualizado_en = %s
           WHERE id = %s""",
        (
            datos["name"].strip(),
            "completada" if sub.get("completed") else "pendiente",
            datos.get("start"), datos.get("end"), (datos.get("category") or "").strip() or None,
            (sub.get("planning") or {}).get("start"), (sub.get("planning") or {}).get("end"),
            (sub.get("execution") or {}).get("start"), (sub.get("execution") or {}).get("end"),
            now, tarea_id,
        ),
    )
    _reemplazar_dependencias_tarea(cur, tarea_id, datos.get("dependsOn"))
    conn.commit()
    cur.close(); conn.close()


def actualizar_completado_tarea_gantt(tarea_id, completado):
    cambiar_estado_tarea_proyecto(tarea_id, "completada" if completado else "pendiente")


def eliminar_tarea_gantt(tarea_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM proyecto_tareas WHERE id = %s", (tarea_id,))
    conn.commit()
    cur.close(); conn.close()


# ---- Empleados en prueba (aún no en Microsip/IMSS) ----

def dias_vacaciones_lft(anios_de_servicio: int) -> int:
    """Días de vacaciones MÍNIMOS según la Ley Federal del Trabajo
    (reforma "vacaciones dignas", vigente desde 2023): 12 días el primer
    año, +2 por cada año hasta el quinto (20 días), y de ahí +2 días
    cada 5 años. Se usa SOLO para empleados que aún no están en Microsip
    (una vez dados de alta ahí, Microsip lleva el control real, que
    puede ser más generoso que este mínimo)."""
    n = int(anios_de_servicio)
    if n < 1:
        return 0
    if n <= 5:
        return 12 + (n - 1) * 2
    bloques_extra = -(-(n - 5) // 5)  # división hacia arriba (ceil)
    return 20 + 2 * bloques_extra


def dias_correspondientes_lft_acumulado(fecha_ingreso_iso: str) -> int:
    """Total de días de vacaciones acumulados según el mínimo de LFT,
    desde una fecha de ingreso dada hasta hoy — para el ajuste manual de
    antigüedad de alguien ya en Microsip (ver
    guardar_ajuste_antiguedad_usuario). Mismo criterio que usa
    _con_saldo_lft en app.py para 'en prueba', reutilizado aquí."""
    from datetime import date as _date
    ingreso = _date.fromisoformat(fecha_ingreso_iso)
    hoy = ahora().date()
    dias_transcurridos = max(0, (hoy - ingreso).days)
    anios_cumplidos = dias_transcurridos // 365
    return sum(dias_vacaciones_lft(k) for k in range(1, anios_cumplidos + 1))


def registrar_vacacion_ajuste_usuario(usuario_id, creado_por_id, fecha_inicio, dias, descripcion=None):
    """RH captura la vacación directamente a nombre del empleado (ya la
    tomó, o no la pidió desde la app) — nace ya 'aprobada' porque quien
    la está registrando es la propia RH, no hace falta que se apruebe a
    sí misma."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO vacaciones_ajuste_usuario
               (usuario_id, fecha_inicio, dias, descripcion, creado_por_id, creado_en,
                estado, resuelto_por_id, resuelto_en)
           VALUES (%s, %s, %s, %s, %s, %s, 'aprobada', %s, %s) RETURNING id""",
        (usuario_id, fecha_inicio, dias, descripcion, creado_por_id, now, creado_por_id, now),
    )
    nuevo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo_id


def solicitar_vacacion_ajuste_usuario(usuario_id, fecha_inicio, dias, descripcion=None):
    """El propio empleado pide sus vacaciones desde la app — nace
    'pendiente' y no cuenta como consumida (ver _saldo_vacaciones_ajustado
    en app.py) hasta que RH la apruebe."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO vacaciones_ajuste_usuario (usuario_id, fecha_inicio, dias, descripcion, creado_por_id, creado_en, estado)
           VALUES (%s, %s, %s, %s, %s, %s, 'pendiente') RETURNING id""",
        (usuario_id, fecha_inicio, dias, descripcion, usuario_id, ahora().isoformat(timespec="seconds")),
    )
    nuevo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo_id


def listar_vacaciones_ajuste_usuario(usuario_id, estado=None):
    conn = get_connection()
    cur = conn.cursor()
    query = "SELECT * FROM vacaciones_ajuste_usuario WHERE usuario_id = %s"
    params = [usuario_id]
    if estado:
        query += " AND estado = %s"; params.append(estado)
    query += " ORDER BY fecha_inicio DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def listar_vacaciones_ajuste_empresa(empresa_id, estado=None):
    """Todas las solicitudes de vacaciones (de ajuste de antigüedad) de la
    empresa, con el nombre del empleado — para el menú de RH donde se ve
    quién tiene vacaciones aprobadas o pendientes de aprobar."""
    conn = get_connection()
    cur = conn.cursor()
    query = """
        SELECT v.*, u.nombre_completo AS usuario_nombre, u.puesto AS usuario_puesto,
               r.nombre_completo AS resuelto_por_nombre, c.nombre_completo AS cancelada_por_nombre
        FROM vacaciones_ajuste_usuario v
        JOIN users u ON u.id = v.usuario_id
        LEFT JOIN users r ON r.id = v.resuelto_por_id
        LEFT JOIN users c ON c.id = v.cancelada_por_id
        WHERE u.empresa_id = %s
    """
    params = [empresa_id]
    if estado:
        query += " AND v.estado = %s"; params.append(estado)
    query += " ORDER BY v.fecha_inicio DESC"
    cur.execute(query, params)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_vacacion_ajuste_usuario(vacacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM vacaciones_ajuste_usuario WHERE id = %s", (vacacion_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def resolver_vacacion_ajuste_usuario(vacacion_id, admin_id, estado, respuesta_admin=None):
    """RH aprueba o rechaza una solicitud pendiente. Regresa False si ya no
    estaba pendiente (ya se adelantaron, o ya la resolvió alguien más)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE vacaciones_ajuste_usuario
           SET estado = %s, respuesta_admin = %s, resuelto_por_id = %s, resuelto_en = %s
           WHERE id = %s AND estado = 'pendiente'""",
        (estado, respuesta_admin, admin_id, now, vacacion_id),
    )
    filas = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return filas > 0


def eliminar_vacacion_ajuste_usuario(vacacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM vacaciones_ajuste_usuario WHERE id = %s", (vacacion_id,))
    conn.commit()
    cur.close(); conn.close()


def buscar_empleado_prueba_duplicado(empresa_id, nombre_completo, numero_empleado_microsip=None, excluir_id=None):
    """Antes de crear un registro nuevo en 'En prueba' (a mano o vinculando
    un usuario existente), revisa si ya hay uno para la MISMA persona real
    — por número de empleado si ya lo tiene, y si no, por nombre completo
    (que es la única pista disponible para alguien recién contratado que
    todavía no tiene número de Microsip)."""
    conn = get_connection()
    cur = conn.cursor()
    if numero_empleado_microsip:
        cur.execute(
            "SELECT id, nombre_completo FROM empleados_prueba WHERE empresa_id = %s AND numero_empleado_microsip = %s AND id != %s",
            (empresa_id, numero_empleado_microsip, excluir_id or 0),
        )
        row = cur.fetchone()
        if row:
            cur.close(); conn.close()
            return dict(row)
    cur.execute(
        "SELECT id, nombre_completo FROM empleados_prueba WHERE empresa_id = %s AND lower(trim(nombre_completo)) = lower(trim(%s)) AND id != %s",
        (empresa_id, nombre_completo, excluir_id or 0),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def crear_empleado_prueba(empresa_id, creado_por_id, nombre_completo, puesto, telefono, email, fecha_ingreso, notas,
                           dias_prueba=90):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO empleados_prueba
               (empresa_id, nombre_completo, puesto, telefono, email, fecha_ingreso, notas, dias_prueba, creado_por_id, creado_en, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (empresa_id, nombre_completo.strip(), puesto, telefono, email, fecha_ingreso, notas, dias_prueba, creado_por_id, now, now),
    )
    empleado_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return empleado_id


def listar_empleados_prueba(empresa_id, estatus=None, sin_usuario=False):
    conn = get_connection()
    cur = conn.cursor()
    condiciones = ["empresa_id = %s"]
    valores = [empresa_id]
    if estatus:
        condiciones.append("estatus = %s"); valores.append(estatus)
    if sin_usuario:
        condiciones.append("usuario_id IS NULL")
    cur.execute(
        f"SELECT * FROM empleados_prueba WHERE {' AND '.join(condiciones)} ORDER BY fecha_ingreso DESC",
        valores,
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_empleado_prueba(empresa_id, empleado_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT ep.*, u.nombre_completo AS usuario_nombre, u.username AS usuario_username
           FROM empleados_prueba ep
           LEFT JOIN users u ON u.id = ep.usuario_id
           WHERE ep.id = %s AND ep.empresa_id = %s""",
        (empleado_id, empresa_id),
    )
    row = cur.fetchone()
    if not row:
        cur.close(); conn.close()
        return None
    empleado = dict(row)
    cur.execute(
        "SELECT * FROM empleado_prueba_vacaciones WHERE empleado_prueba_id = %s ORDER BY fecha_inicio DESC",
        (empleado_id,),
    )
    empleado["vacaciones"] = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return empleado


def actualizar_empleado_prueba(empleado_id, nombre_completo=None, puesto=None, telefono=None, email=None,
                                fecha_ingreso=None, notas=None, dias_prueba="__sin_cambio__",
                                dias_otorgados_manual="__sin_cambio__"):
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if nombre_completo is not None:
        campos.append("nombre_completo = %s"); valores.append(nombre_completo.strip())
    if puesto is not None:
        campos.append("puesto = %s"); valores.append(puesto)
    if telefono is not None:
        campos.append("telefono = %s"); valores.append(telefono)
    if email is not None:
        campos.append("email = %s"); valores.append(email)
    if fecha_ingreso is not None:
        campos.append("fecha_ingreso = %s"); valores.append(fecha_ingreso)
    if notas is not None:
        campos.append("notas = %s"); valores.append(notas)
    if dias_prueba != "__sin_cambio__":  # permite mandar None explícito = prueba indefinida, sin fecha límite
        campos.append("dias_prueba = %s"); valores.append(dias_prueba)
    if dias_otorgados_manual != "__sin_cambio__":  # permite mandar None explícito = volver al cálculo automático por LFT
        campos.append("dias_otorgados_manual = %s"); valores.append(dias_otorgados_manual)
    if campos:
        campos.append("actualizado_en = %s"); valores.append(ahora().isoformat(timespec="seconds"))
        valores.append(empleado_id)
        cur.execute(f"UPDATE empleados_prueba SET {', '.join(campos)} WHERE id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def vincular_usuario_empleado_prueba(empleado_id, usuario_id):
    """Marca este empleado en prueba como "ya tiene cuenta de usuario" para
    que no se vuelva a ofrecer en el selector de 'Nuevo usuario' (evita
    crear una cuenta duplicada para la misma persona)."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "UPDATE empleados_prueba SET usuario_id = %s, actualizado_en = %s WHERE id = %s",
        (usuario_id, now, empleado_id),
    )
    conn.commit()
    cur.close(); conn.close()


def desvincular_usuario_empleado_prueba(empleado_id):
    """Quita el vínculo con la cuenta de usuario (por si se ligó por
    error) — el registro de "en prueba" sigue existiendo tal cual."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        "UPDATE empleados_prueba SET usuario_id = NULL, actualizado_en = %s WHERE id = %s",
        (now, empleado_id),
    )
    conn.commit()
    cur.close(); conn.close()


def obtener_empleado_prueba_por_usuario(empresa_id, usuario_id):
    """Si este usuario del sistema ya está ligado a algún registro de
    "empleado en prueba" (en cualquier estatus), lo regresa — para no
    dejar ligar al mismo usuario a dos registros distintos."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM empleados_prueba WHERE empresa_id = %s AND usuario_id = %s",
        (empresa_id, usuario_id),
    )
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def marcar_alta_microsip_empleado_prueba(empleado_id, numero_empleado_microsip):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE empleados_prueba SET estatus = 'alta_microsip', numero_empleado_microsip = %s,
               fecha_alta_microsip = %s, actualizado_en = %s WHERE id = %s""",
        (numero_empleado_microsip, now, now, empleado_id),
    )
    conn.commit()
    cur.close(); conn.close()


def marcar_baja_empleado_prueba(empleado_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("UPDATE empleados_prueba SET estatus = 'baja', actualizado_en = %s WHERE id = %s", (now, empleado_id))
    conn.commit()
    cur.close(); conn.close()


def revertir_a_prueba_empleado_prueba(empleado_id):
    """Por si se marcó 'Ya está en Microsip/IMSS' o 'Baja' por error — lo
    regresa a estatus 'prueba' (y limpia el número/fecha de alta si tenía)
    para que vuelva a aparecer en la pestaña "En prueba"."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """UPDATE empleados_prueba SET estatus = 'prueba', numero_empleado_microsip = NULL,
               fecha_alta_microsip = NULL, actualizado_en = %s WHERE id = %s""",
        (now, empleado_id),
    )
    conn.commit()
    cur.close(); conn.close()


def eliminar_empleado_prueba(empleado_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM empleados_prueba WHERE id = %s", (empleado_id,))
    conn.commit()
    cur.close(); conn.close()


def registrar_vacacion_empleado_prueba(empleado_prueba_id, registrado_por_id, fecha_inicio, dias, descripcion):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO empleado_prueba_vacaciones (empleado_prueba_id, fecha_inicio, dias, descripcion, registrado_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (empleado_prueba_id, fecha_inicio, dias, descripcion, registrado_por_id, now),
    )
    vac_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return vac_id


# ---- Empleados en prueba: vacaciones pedidas por la propia persona desde la app ----

def empleado_prueba_activo_de_usuario(empresa_id, usuario_id):
    """El registro "en prueba" (estatus 'prueba') ligado a este usuario, o None.
    Solo ellos piden sus vacaciones por esta vía."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM empleados_prueba WHERE empresa_id = %s AND usuario_id = %s AND estatus = 'prueba' ORDER BY id DESC LIMIT 1",
                (empresa_id, usuario_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def solicitar_vacacion_empleado_prueba(empleado_prueba_id, usuario_id, fecha_inicio, dias, descripcion):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO empleado_prueba_vacaciones (empleado_prueba_id, fecha_inicio, dias, descripcion, registrado_por_id,
                                                   solicitado_por_id, estado, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, 'pendiente', %s) RETURNING id""",
        (empleado_prueba_id, str(fecha_inicio)[:10], dias, descripcion, usuario_id, usuario_id, ahora().isoformat(timespec="seconds")),
    )
    vac_id = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return vac_id


_SELECT_VAC_PRUEBA = """
    SELECT v.*, ep.nombre_completo AS usuario_nombre, ep.puesto AS usuario_puesto, ep.usuario_id, ep.empresa_id,
           ep.id AS empleado_prueba_id, r.nombre_completo AS resuelto_por_nombre
    FROM empleado_prueba_vacaciones v
    JOIN empleados_prueba ep ON ep.id = v.empleado_prueba_id
    LEFT JOIN users r ON r.id = v.resuelto_por_id"""


def listar_vacaciones_prueba_empresa(empresa_id, estado=None, solo_solicitadas=True):
    """Vacaciones de empleados en prueba. Por defecto solo las que pidió la propia
    persona desde la app (las que RH capturó a mano ya están en su ficha)."""
    conn = get_connection()
    cur = conn.cursor()
    cond, vals = ["ep.empresa_id = %s"], [empresa_id]
    if solo_solicitadas:
        cond.append("v.solicitado_por_id IS NOT NULL")
    if estado:
        cond.append("v.estado = %s"); vals.append(estado)
    cur.execute(f"{_SELECT_VAC_PRUEBA} WHERE {' AND '.join(cond)} ORDER BY v.fecha_inicio DESC, v.id DESC", vals)
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_vacacion_prueba(empresa_id, vacacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"{_SELECT_VAC_PRUEBA} WHERE v.id = %s AND ep.empresa_id = %s", (vacacion_id, empresa_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


def resolver_vacacion_prueba(vacacion_id, resuelto_por_id, estado, respuesta=None, estados_desde=("pendiente",)):
    """Cambia el estado (aprobada / rechazada / cancelada). Regresa False si ya no
    estaba en alguno de estados_desde (alguien más la resolvió)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"""UPDATE empleado_prueba_vacaciones SET estado = %s, resuelto_por_id = %s, resuelto_en = %s, respuesta_admin = %s
            WHERE id = %s AND estado IN ({','.join(['%s'] * len(estados_desde))})""",
        (estado, resuelto_por_id, ahora().isoformat(timespec="seconds"), respuesta, vacacion_id, *estados_desde),
    )
    ok = cur.rowcount == 1
    conn.commit()
    cur.close(); conn.close()
    return ok


def cancelar_vacacion_prueba_usuario(vacacion_id, usuario_id):
    """La persona cancela su propia solicitud mientras siga pendiente."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE empleado_prueba_vacaciones SET estado = 'cancelada', resuelto_en = %s
                   WHERE id = %s AND solicitado_por_id = %s AND estado = 'pendiente'""",
                (ahora().isoformat(timespec="seconds"), vacacion_id, usuario_id))
    ok = cur.rowcount == 1
    conn.commit()
    cur.close(); conn.close()
    return ok


def datos_formato_usuario(empresa_id, usuario_id):
    """Nombre, puesto, departamento, sucursal, número de empleado y jefe directo para el formato PDF."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id, u.nombre_completo, u.puesto, u.departamento, u.numero_empleado, u.jefe_directo,
                          s.nombre AS sucursal_nombre
                   FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.id = %s""", (empresa_id, usuario_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else {}


def actualizar_vacacion_empleado_prueba(vacacion_id, fecha_inicio=None, dias=None, descripcion="__sin_cambio__"):
    """Corrige un registro de vacaciones ya capturado (fecha y/o número de
    días mal puestos) sin tener que borrarlo y volver a crearlo."""
    conn = get_connection()
    cur = conn.cursor()
    campos, valores = [], []
    if fecha_inicio is not None:
        campos.append("fecha_inicio = %s"); valores.append(fecha_inicio)
    if dias is not None:
        campos.append("dias = %s"); valores.append(dias)
    if descripcion != "__sin_cambio__":  # permite mandar None explícito para quitar la descripción
        campos.append("descripcion = %s"); valores.append(descripcion)
    if campos:
        valores.append(vacacion_id)
        cur.execute(f"UPDATE empleado_prueba_vacaciones SET {', '.join(campos)} WHERE id = %s", valores)
        conn.commit()
    cur.close(); conn.close()


def eliminar_vacacion_empleado_prueba(vacacion_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM empleado_prueba_vacaciones WHERE id = %s", (vacacion_id,))
    conn.commit()
    cur.close(); conn.close()


# ==================== RH sin Microsip (ej. Peymar) ====================
# Todo esto solo se usa cuando empresas.rh_sin_microsip = TRUE. Cada
# trabajador es un renglón de users (así el checador, la asistencia, las
# incidencias y las vacaciones funcionan igual que en Mark Inc); si RH lo da
# de alta y todavía no tiene usuario para la app, queda con acceso_app=FALSE.

def config_rh_empresa(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT rh_sin_microsip, bienvenida_obligatoria, nomina_despacho FROM empresas WHERE id = %s", (empresa_id,))
    r = cur.fetchone()
    cur.close(); conn.close()
    r = dict(r) if r else {}
    return {"rh_sin_microsip": bool(r.get("rh_sin_microsip")),
            "bienvenida_obligatoria": r.get("bienvenida_obligatoria") is not False,
            "nomina_despacho": bool(r.get("nomina_despacho")) and not r.get("rh_sin_microsip")}


def guardar_config_rh_empresa(empresa_id, rh_sin_microsip=None, bienvenida_obligatoria=None, nomina_despacho=None):
    campos, valores = [], []
    if nomina_despacho is not None:
        campos.append("nomina_despacho = %s"); valores.append(bool(nomina_despacho))
    if rh_sin_microsip is not None:
        campos.append("rh_sin_microsip = %s"); valores.append(bool(rh_sin_microsip))
    if bienvenida_obligatoria is not None:
        campos.append("bienvenida_obligatoria = %s"); valores.append(bool(bienvenida_obligatoria))
    if not campos:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"UPDATE empresas SET {', '.join(campos)} WHERE id = %s", (*valores, empresa_id))
    conn.commit()
    cur.close(); conn.close()


_COLUMNAS_PERSONAL = """u.id, u.nombre_completo, u.numero_empleado, u.puesto, u.departamento, u.sucursal_id,
       s.nombre AS sucursal_nombre, u.fecha_ingreso_ajustada AS fecha_ingreso, u.sueldo_semanal,
       u.acceso_app, u.username, u.activo, u.telefono_whatsapp, u.fecha_baja, u.motivo_baja, u.rol,
       u.rfc, u.curp, u.creado_en, u.vacaciones_tomadas_previas, u.email, u.nss, u.numero_ine, u.fecha_nacimiento,
       u.estado_civil, u.bono_semanal, u.seguro_imss, u.fecha_alta_imss, u.razon_social, u.jefe_directo"""


def listar_personal_rh(empresa_id, incluir_bajas=False):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"""SELECT {_COLUMNAS_PERSONAL}
            FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
            WHERE u.empresa_id = %s AND u.rol NOT IN ('estudiante', 'master') {'' if incluir_bajas else 'AND u.activo = TRUE'}
            ORDER BY u.activo DESC, u.nombre_completo""",
        (empresa_id,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    for r in rows:
        for k in ("sueldo_semanal", "vacaciones_tomadas_previas", "bono_semanal"):
            if r.get(k) is not None:
                r[k] = float(r[k])
    return rows


def obtener_personal_rh(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        f"""SELECT {_COLUMNAS_PERSONAL}
            FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
            WHERE u.empresa_id = %s AND u.id = %s""",
        (empresa_id, usuario_id),
    )
    r = cur.fetchone()
    cur.close(); conn.close()
    if not r:
        return None
    r = dict(r)
    for k in ("sueldo_semanal", "vacaciones_tomadas_previas", "bono_semanal"):
        if r.get(k) is not None:
            r[k] = float(r[k])
    return r


def numero_empleado_ocupado(empresa_id, numero, excluir_id=None):
    """Otra persona ACTIVA con el mismo número (comparando sin ceros a la izquierda)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT id, nombre_completo FROM users
           WHERE empresa_id = %s AND activo = TRUE AND id != %s
             AND COALESCE(NULLIF(LTRIM(TRIM(numero_empleado), '0'), ''), '0') = COALESCE(NULLIF(LTRIM(%s, '0'), ''), '0')
             AND COALESCE(TRIM(numero_empleado), '') <> ''""",
        (empresa_id, excluir_id or 0, str(numero).strip()),
    )
    r = cur.fetchone()
    cur.close(); conn.close()
    return dict(r) if r else None


def siguiente_numero_empleado(empresa_id):
    """El siguiente No. de empleado libre (consecutivo): uno más que el mayor que ya
    se usó en la empresa -- activos, bajas (para no repetir el de alguien que se fue
    y mezclar su historial) y los números que ya traen los checadores."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT COALESCE(MAX(CAST(LTRIM(TRIM(numero_empleado), '0') AS BIGINT)), 0) AS m FROM users
                   WHERE empresa_id = %s AND TRIM(numero_empleado) ~ '^[0-9]{1,9}$' AND LTRIM(TRIM(numero_empleado), '0') <> ''
                     AND maquila = FALSE
                     AND (CASE WHEN TRIM(numero_empleado) ~ '^[0-9]{1,9}$' THEN CAST(TRIM(numero_empleado) AS BIGINT) END) NOT BETWEEN 9000 AND 9999""",
                (empresa_id,))
    mayor = int(cur.fetchone()["m"] or 0)
    cur.execute("""SELECT COALESCE(MAX(CAST(LTRIM(codigo, '0') AS BIGINT)), 0) AS m FROM rh_checador_gente
                   WHERE empresa_id = %s AND codigo ~ '^[0-9]{1,9}$' AND LTRIM(codigo, '0') <> ''
                     AND (CASE WHEN codigo ~ '^[0-9]{1,9}$' THEN CAST(codigo AS BIGINT) END) NOT BETWEEN 9000 AND 9999""", (empresa_id,))
    mayor = max(mayor, int(cur.fetchone()["m"] or 0))
    cur.close(); conn.close()
    return str(mayor + 1)


def crear_personal_rh(empresa_id, datos: dict, password_hash=None):
    """datos: nombre_completo, numero_empleado, puesto, departamento, sucursal_id,
    fecha_ingreso, sueldo_semanal, telefono_whatsapp. Sin usuario de app todavía:
    se le pone un usuario interno y una contraseña al azar que nadie conoce."""
    base = f"emp{empresa_id}-{datos['numero_empleado']}"
    username = base
    k = 1
    while obtener_usuario_por_username(username):
        k += 1
        username = f"{base}-{k}"
    uid = crear_usuario(empresa_id, username, secrets.token_urlsafe(24), datos["nombre_completo"], "usuario",
                        datos.get("telefono_whatsapp"), datos.get("puesto"), datos.get("sucursal_id"),
                        datos["numero_empleado"], password_hash=password_hash)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """UPDATE users SET acceso_app = FALSE, departamento = %s, fecha_ingreso_ajustada = %s, sueldo_semanal = %s,
                            vacaciones_tomadas_previas = %s, rfc = %s, curp = %s
           WHERE id = %s""",
        (datos.get("departamento"), datos.get("fecha_ingreso"), datos.get("sueldo_semanal"),
         datos.get("vacaciones_tomadas_previas"), datos.get("rfc"), datos.get("curp"), uid),
    )
    conn.commit()
    cur.close(); conn.close()
    extra = {k: datos[k] for k in CAMPOS_EXPEDIENTE if datos.get(k) not in (None, "")}
    if extra:
        actualizar_personal_rh(empresa_id, uid, extra)
    return uid


# Datos del expediente que se capturan en RH → Personal (y se importan del Excel).
CAMPOS_EXPEDIENTE = ("email", "nss", "numero_ine", "fecha_nacimiento", "estado_civil", "bono_semanal", "seguro_imss",
                     "fecha_alta_imss", "razon_social", "jefe_directo")


_CAMPOS_PERSONAL_EDITABLES = {
    "nombre_completo": "nombre_completo", "numero_empleado": "numero_empleado", "puesto": "puesto",
    "departamento": "departamento", "sucursal_id": "sucursal_id", "fecha_ingreso": "fecha_ingreso_ajustada",
    "sueldo_semanal": "sueldo_semanal", "telefono_whatsapp": "telefono_whatsapp", "rfc": "rfc", "curp": "curp",
    "vacaciones_tomadas_previas": "vacaciones_tomadas_previas",
    "email": "email", "nss": "nss", "numero_ine": "numero_ine", "fecha_nacimiento": "fecha_nacimiento",
    "estado_civil": "estado_civil", "bono_semanal": "bono_semanal", "seguro_imss": "seguro_imss",
    "fecha_alta_imss": "fecha_alta_imss", "razon_social": "razon_social", "jefe_directo": "jefe_directo",
}


def actualizar_personal_rh(empresa_id, usuario_id, cambios: dict):
    sets, valores = [], []
    for k, v in cambios.items():
        col = _CAMPOS_PERSONAL_EDITABLES.get(k)
        if col:
            sets.append(f"{col} = %s"); valores.append(v)
    if not sets:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"UPDATE users SET {', '.join(sets)} WHERE empresa_id = %s AND id = %s", (*valores, empresa_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def baja_personal_rh(empresa_id, usuario_id, fecha, motivo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET activo = FALSE, fecha_baja = %s, motivo_baja = %s WHERE empresa_id = %s AND id = %s",
                (fecha, motivo, empresa_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def reactivar_personal_rh(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET activo = TRUE, fecha_baja = NULL, motivo_baja = NULL WHERE empresa_id = %s AND id = %s",
                (empresa_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def dar_acceso_app(empresa_id, usuario_id, username, password):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET username = %s, password_hash = %s, acceso_app = TRUE WHERE empresa_id = %s AND id = %s",
                (username, auth.hash_password(password), empresa_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def departamentos_por_sucursal(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT sd.sucursal_id, sd.departamento FROM sucursal_departamentos sd
           JOIN sucursales_reparacion s ON s.id = sd.sucursal_id
           WHERE s.empresa_id = %s ORDER BY sd.departamento""",
        (empresa_id,),
    )
    salida = {}
    for r in cur.fetchall():
        salida.setdefault(r["sucursal_id"], []).append(r["departamento"])
    cur.close(); conn.close()
    return salida


def guardar_departamentos_sucursal(empresa_id, sucursal_id, departamentos):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM sucursales_reparacion WHERE id = %s AND empresa_id = %s", (sucursal_id, empresa_id))
    if not cur.fetchone():
        cur.close(); conn.close()
        raise ValueError("No existe esa nave/sucursal")
    cur.execute("DELETE FROM sucursal_departamentos WHERE sucursal_id = %s", (sucursal_id,))
    for d in dict.fromkeys(x.strip() for x in departamentos if x and x.strip()):
        cur.execute("INSERT INTO sucursal_departamentos (sucursal_id, departamento) VALUES (%s, %s)", (sucursal_id, d))
    conn.commit()
    cur.close(); conn.close()


def nomina_semana(empresa_id, semana_inicio):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """SELECT n.*, a.nombre_completo AS actualizado_por_nombre FROM rh_nomina_semanal n
           LEFT JOIN users a ON a.id = n.actualizado_por_id
           WHERE n.empresa_id = %s AND n.semana_inicio = %s""",
        (empresa_id, semana_inicio),
    )
    salida = {}
    for r in cur.fetchall():
        r = dict(r)
        for k in ("sueldo_semanal", "monto_pagar"):
            if r.get(k) is not None:
                r[k] = float(r[k])
        salida[r["usuario_id"]] = r
    cur.close(); conn.close()
    return salida


def guardar_nomina_fila(empresa_id, semana_inicio, usuario_id, datos: dict, actualizado_por_id, cerrar=None):
    """datos: sueldo_semanal, dias_laborables, dias_trabajados, faltas, retardos, justificadas,
    monto_pagar, nota. cerrar: True/False para cerrar/reabrir, None = no tocar."""
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute(
        """INSERT INTO rh_nomina_semanal (empresa_id, semana_inicio, usuario_id, sueldo_semanal, dias_laborables,
                                          dias_trabajados, faltas, retardos, justificadas, monto_pagar, nota,
                                          cerrada, actualizado_por_id, actualizado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s, FALSE), %s, %s)
           ON CONFLICT (empresa_id, semana_inicio, usuario_id) DO UPDATE SET
               sueldo_semanal = EXCLUDED.sueldo_semanal, dias_laborables = EXCLUDED.dias_laborables,
               dias_trabajados = EXCLUDED.dias_trabajados, faltas = EXCLUDED.faltas, retardos = EXCLUDED.retardos,
               justificadas = EXCLUDED.justificadas, monto_pagar = EXCLUDED.monto_pagar, nota = EXCLUDED.nota,
               cerrada = COALESCE(%s, rh_nomina_semanal.cerrada),
               actualizado_por_id = EXCLUDED.actualizado_por_id, actualizado_en = EXCLUDED.actualizado_en""",
        (empresa_id, semana_inicio, usuario_id, datos.get("sueldo_semanal"), datos.get("dias_laborables"),
         datos.get("dias_trabajados"), datos.get("faltas"), datos.get("retardos"), datos.get("justificadas"),
         datos.get("monto_pagar"), datos.get("nota"), cerrar, actualizado_por_id, now, cerrar),
    )
    conn.commit()
    cur.close(); conn.close()


# ==================== Soporte técnico (Peymar) ====================
# Reporte → orden de servicio (el cliente la firma desde un link) →
# diagnóstico (sin costos; refacciones y evidencia) + apartado interno →
# resolución enviada (con encuesta) → enviado → cerrado.

ESTADOS_SOPORTE = {
    "orden_pendiente_firma": "Orden creada — falta firma del cliente",
    "diagnostico": "En diagnóstico",
    "resolucion_enviada": "Resolución enviada al cliente",
    "enviado": "Enviado / visita en curso",
    "instalado": "Instalado — falta firma de conformidad",
    "cerrado": "Cerrado",
    "cancelado": "Cancelado",
}
TIPOS_SERVICIO_SOPORTE = {"mantenimiento": "Mantenimiento", "garantia": "Garantía", "asesoria": "Asesoría", "otro": "Otro"}

_COLS_SOPORTE_LISTA = """r.id, r.folio, r.tipo_servicio, r.estado, r.cliente_nombre, r.cliente_telefono, r.cliente_ciudad,
    r.tipo_unidad, r.modelo, r.numero_serie, r.problema, r.firma_en, r.resolucion_enviada_en, r.encuesta_en,
    r.creado_en, r.actualizado_en, u.nombre_completo AS creado_por_nombre, r.aprob_estado, r.conformidad_en,
    r.veredicto, r.cliente_tipo, r.deposito_venta, r.tecnico_instalo, r.fallas_json, r.fallas_esp_json, r.aprob_enviada_en,
    (SELECT COUNT(*) FROM soporte_evidencias e WHERE e.reporte_id = r.id) AS evidencias"""


def _soporte_fila(r):
    r = dict(r)
    for k, d in (("refacciones_json", []), ("interno_json", {}), ("encuesta_json", None), ("importado_json", None),
                 ("seguimiento_json", {}), ("fallas_json", []), ("fallas_esp_json", [])):
        if k in r:
            v = r.pop(k)
            r[k.replace("_json", "")] = json.loads(v) if v else d
    return r


def serie_normal(s):
    """Serie para comparar: solo letras y números ("PEY2024-CF 2748" = "pey2024cf2748")."""
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def listar_soporte(empresa_id, estado=None, q=None, limite=500, con_importado=False, desde=None, hasta=None, tipo=None, serie=None):
    """desde / hasta: 'AAAA-MM-DD' (incluidos) sobre la fecha de creación del reporte."""
    conn = get_connection()
    cur = conn.cursor()
    filtros, valores = ["r.empresa_id = %s"], [empresa_id]
    if estado == "abiertos":
        filtros.append("r.estado NOT IN ('cerrado', 'cancelado')")
    elif estado == "por_aprobar":
        filtros.append("r.aprob_estado = 'pendiente'")
    elif estado:
        filtros.append("r.estado = %s"); valores.append(estado)
    if desde:
        filtros.append("SUBSTRING(r.creado_en, 1, 10) >= %s"); valores.append(str(desde)[:10])
    if hasta:
        filtros.append("SUBSTRING(r.creado_en, 1, 10) <= %s"); valores.append(str(hasta)[:10])
    if tipo:
        filtros.append("r.tipo_servicio = %s"); valores.append(tipo)
    if serie:   # misma serie aunque se haya escrito con o sin guiones / espacios
        filtros.append("REGEXP_REPLACE(UPPER(COALESCE(r.numero_serie, '')), '[^A-Z0-9]', '', 'g') = %s"); valores.append(serie_normal(serie))
    if q:
        filtros.append("""(r.cliente_nombre ILIKE %s OR r.numero_serie ILIKE %s OR r.cliente_telefono ILIKE %s
                         OR r.tipo_unidad ILIKE %s OR CAST(r.folio AS TEXT) = %s)""")
        like = f"%{q}%"
        valores += [like, like, like, like, q.lstrip("SOPsop-0") or q]
    extra = ", r.refacciones_json, r.importado_json" if con_importado else ""
    cur.execute(f"""SELECT {_COLS_SOPORTE_LISTA}, r.interno_json{extra} FROM soporte_reportes r
                    LEFT JOIN users u ON u.id = r.creado_por_id
                    WHERE {' AND '.join(filtros)} ORDER BY r.folio DESC{f' LIMIT {int(limite)}' if limite else ''}""", valores)
    rows = [_soporte_fila(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_soporte(empresa_id, reporte_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT r.*, u.nombre_completo AS creado_por_nombre FROM soporte_reportes r
                   LEFT JOIN users u ON u.id = r.creado_por_id WHERE r.empresa_id = %s AND r.id = %s""",
                (empresa_id, reporte_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return _soporte_fila(r) if r else None


def obtener_soporte_por_aprob_token(token):
    """El link que se le manda a Dirección para aprobar las refacciones."""
    if not token:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT r.*, u.nombre_completo AS creado_por_nombre FROM soporte_reportes r
                   LEFT JOIN users u ON u.id = r.creado_por_id WHERE r.aprob_token = %s""", (token,))
    r = cur.fetchone()
    cur.close(); conn.close()
    return _soporte_fila(r) if r else None


def config_soporte(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT soporte_whatsapp_direccion, soporte_nombre_direccion FROM empresas WHERE id = %s", (empresa_id,))
    r = cur.fetchone() or {}
    cur.close(); conn.close()
    return {"whatsapp_direccion": r.get("soporte_whatsapp_direccion"), "nombre_direccion": r.get("soporte_nombre_direccion")}


def guardar_config_soporte(empresa_id, whatsapp_direccion, nombre_direccion):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET soporte_whatsapp_direccion = %s, soporte_nombre_direccion = %s WHERE id = %s",
                (whatsapp_direccion, nombre_direccion, empresa_id))
    conn.commit()
    cur.close(); conn.close()


def ids_usuarios_soporte(empresa_id):
    """Quienes tienen acceso a Soporte técnico (para avisarles por push)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE empresa_id = %s AND acceso_soporte = TRUE AND activo = TRUE", (empresa_id,))
    ids = [r["id"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return ids


def obtener_soporte_por_token(token):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT r.*, u.nombre_completo AS creado_por_nombre FROM soporte_reportes r
                   LEFT JOIN users u ON u.id = r.creado_por_id WHERE r.token = %s""", (token,))
    r = cur.fetchone()
    cur.close(); conn.close()
    return _soporte_fila(r) if r else None


def crear_soporte(empresa_id, datos, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (880000 + int(empresa_id),))
    cur.execute("SELECT COALESCE(MAX(folio), 0) + 1 AS f FROM soporte_reportes WHERE empresa_id = %s", (empresa_id,))
    folio = cur.fetchone()["f"]
    cur.execute(
        """INSERT INTO soporte_reportes (empresa_id, folio, tipo_servicio, estado, cliente_nombre, cliente_telefono,
               cliente_email, cliente_direccion, cliente_ciudad, tipo_unidad, modelo, numero_serie, problema, token,
               creado_por_id, creado_en, actualizado_en, cliente_tipo, tecnico_instalo, deposito_venta, ultimo_servicio,
               fallas_json, interno_json, fecha_instalacion, cliente_estado, cliente_cp, fallas_esp_json)
           VALUES (%s, %s, %s, 'orden_pendiente_firma', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                   %s, %s, %s, %s)
           RETURNING id""",
        (empresa_id, folio, datos["tipo_servicio"], datos["cliente_nombre"], datos.get("cliente_telefono"),
         datos.get("cliente_email"), datos.get("cliente_direccion"), datos.get("cliente_ciudad"), datos.get("tipo_unidad"),
         datos.get("modelo"), datos.get("numero_serie"), datos["problema"], secrets.token_urlsafe(18), usuario_id, now, now,
         datos.get("cliente_tipo"), datos.get("tecnico_instalo"), datos.get("deposito_venta"), datos.get("ultimo_servicio"),
         json.dumps(datos.get("fallas") or [], ensure_ascii=False),
         # El depósito que le vendió es el distribuidor del apartado interno (análisis por distribuidor).
         json.dumps({"distribuidor": datos["deposito_venta"]}, ensure_ascii=False) if datos.get("deposito_venta") else None,
         datos.get("fecha_instalacion"), datos.get("cliente_estado"), datos.get("cliente_cp"),
         json.dumps(datos.get("fallas_esp") or [], ensure_ascii=False)),
    )
    rid = cur.fetchone()["id"]
    cur.execute("INSERT INTO soporte_historial (reporte_id, estado, texto, usuario_id, creado_en) VALUES (%s, %s, %s, %s, %s)",
                (rid, "orden_pendiente_firma", "Se creó el reporte y la orden de servicio.", usuario_id, now))
    conn.commit()
    cur.close(); conn.close()
    return rid


def importar_soporte(empresa_id, filas, usuario_id, solo_revisar=False):
    """Guarda los reportes del Excel histórico. Se salta los folios que ya se importaron antes
    (se puede volver a subir el mismo Excel sin duplicar). Si el folio ya lo usa un reporte
    hecho en el sistema, o viene vacío/repetido, le da un folio nuevo al final."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (880000 + int(empresa_id),))
    cur.execute("SELECT folio, importado_json IS NOT NULL AS imp FROM soporte_reportes WHERE empresa_id = %s", (empresa_id,))
    existentes = {r["folio"]: r["imp"] for r in cur.fetchall()}
    nuevos, ya, renumerar = [], 0, []
    for f in filas:
        if f["folio"] is not None and existentes.get(f["folio"]) is True:
            ya += 1
        elif f["folio"] is None or f["folio"] in existentes:
            renumerar.append(f)
        else:
            nuevos.append(f)
    # Los de folio vacío/repetido: ¿ya se importaron en una subida anterior? (misma clave: folio original + cliente + fecha)
    if renumerar:
        cur.execute("SELECT importado_json FROM soporte_reportes WHERE empresa_id = %s AND importado_json IS NOT NULL", (empresa_id,))
        previos = set()
        for r in cur.fetchall():
            try:
                previos.add(json.loads(r["importado_json"]).get("clave"))
            except Exception:
                pass
        quedan = [f for f in renumerar if f["importado"].get("clave") not in previos]
        ya += len(renumerar) - len(quedan)
        renumerar = quedan
    resumen = {"nuevos": len(nuevos) + len(renumerar), "ya_importados": ya, "con_folio_nuevo": len(renumerar)}
    if solo_revisar:
        conn.rollback(); cur.close(); conn.close()
        return resumen
    siguiente = max([0, *existentes.keys(), *(f["folio"] for f in nuevos)]) + 1
    for f in renumerar:
        f["folio"] = siguiente
        siguiente += 1
    now = ahora().isoformat(timespec="seconds")
    for f in nuevos + renumerar:
        creado = f["creado_en"] or now
        cerrado = f.get("cerrado_en")
        fin = f"{cerrado}T00:00:00" if cerrado and f["estado"] in ("enviado", "cerrado") else None
        cur.execute(
            """INSERT INTO soporte_reportes (empresa_id, folio, tipo_servicio, estado, cliente_nombre, cliente_telefono,
                   cliente_direccion, tipo_unidad, modelo, numero_serie, problema, token, firma_nombre, firma_en, firma_origen,
                   diagnostico, refacciones_json, resolucion, paqueteria, resolucion_enviada_en, interno_json, importado_json,
                   creado_por_id, creado_en, actualizado_en)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               RETURNING id""",
            (empresa_id, f["folio"], f["tipo_servicio"], f["estado"], f["cliente_nombre"], f["cliente_telefono"],
             f["cliente_direccion"], f["tipo_unidad"], f["modelo"], f["numero_serie"], f["problema"], secrets.token_urlsafe(18),
             "Histórico (Excel)", creado, "importado", f["diagnostico"], json.dumps(f["refacciones"], ensure_ascii=False),
             f["resolucion"], f["paqueteria"], fin, json.dumps(f["interno"], ensure_ascii=False),
             json.dumps(f["importado"], ensure_ascii=False), usuario_id, creado, fin or creado),
        )
        rid = cur.fetchone()["id"]
        orig = f["importado"].get("folio_original")
        texto = "Importado del Excel histórico" + (f" (folio original {orig})" if orig and str(orig) != str(f["folio"]) else "") + \
            (f". Estatus en el Excel: {f['importado'].get('estatus_original')}" if f["importado"].get("estatus_original") else "") + "."
        cur.execute("INSERT INTO soporte_historial (reporte_id, estado, texto, usuario_id, creado_en) VALUES (%s, %s, %s, %s, %s)",
                    (rid, f["estado"], texto, usuario_id, now))
    conn.commit()
    cur.close(); conn.close()
    return resumen


_CAMPOS_SOPORTE = {"tipo_servicio", "cliente_nombre", "cliente_telefono", "cliente_email", "cliente_direccion",
                   "cliente_ciudad", "tipo_unidad", "modelo", "numero_serie", "problema", "diagnostico",
                   "resolucion", "paqueteria", "ocurre", "orden_enviada_en", "resolucion_enviada_en",
                   "motivo_cancelacion", "estado", "aprob_estado", "aprob_token", "aprob_enviada_en", "aprob_en",
                   "aprob_nombre", "aprob_via", "aprob_comentario", "aprob_marcado_por_id", "material_generado_en",
                   "conformidad_base64", "conformidad_nombre", "conformidad_en", "conformidad_origen", "conformidad_ip",
                   "cliente_tipo", "tecnico_instalo", "deposito_venta", "ultimo_servicio", "veredicto", "veredicto_en",
                   "veredicto_por_id", "aprob_firma_base64", "fecha_instalacion", "cliente_estado", "cliente_cp"}


def actualizar_soporte(empresa_id, reporte_id, cambios: dict, usuario_id=None, historial=None):
    sets, valores = [], []
    for k, v in cambios.items():
        if k in _CAMPOS_SOPORTE:
            sets.append(f"{k} = %s"); valores.append(v)
        elif k in ("refacciones", "interno", "encuesta", "seguimiento", "fallas", "fallas_esp"):
            sets.append(f"{k}_json = %s"); valores.append(json.dumps(v, ensure_ascii=False) if v is not None else None)
    now = ahora().isoformat(timespec="seconds")
    sets.append("actualizado_en = %s"); valores.append(now)
    if cambios.get("encuesta") is not None:
        sets.append("encuesta_en = %s"); valores.append(now)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"UPDATE soporte_reportes SET {', '.join(sets)} WHERE empresa_id = %s AND id = %s", (*valores, empresa_id, reporte_id))
    if historial:
        cur.execute("INSERT INTO soporte_historial (reporte_id, estado, texto, usuario_id, creado_en) VALUES (%s, %s, %s, %s, %s)",
                    (reporte_id, cambios.get("estado"), historial, usuario_id, now))
    conn.commit()
    cur.close(); conn.close()


def firmar_soporte(reporte_id, firma_base64, nombre, origen, ip, usuario_id=None):
    """Guarda la firma del cliente y pasa el reporte a diagnóstico (solo si seguía esperando firma)."""
    now = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """UPDATE soporte_reportes SET firma_base64 = %s, firma_nombre = %s, firma_en = %s, firma_origen = %s, firma_ip = %s,
               estado = CASE WHEN estado = 'orden_pendiente_firma' THEN 'diagnostico' ELSE estado END, actualizado_en = %s
           WHERE id = %s AND firma_en IS NULL""",
        (firma_base64, nombre, now, origen, ip, now, reporte_id),
    )
    ok = cur.rowcount == 1
    if ok:
        cur.execute("INSERT INTO soporte_historial (reporte_id, estado, texto, usuario_id, creado_en) VALUES (%s, %s, %s, %s, %s)",
                    (reporte_id, "diagnostico",
                     f"{nombre} firmó la orden de servicio ({'en persona' if origen == 'presencial' else 'desde el link'}). Pasa a diagnóstico.",
                     usuario_id, now))
    conn.commit()
    cur.close(); conn.close()
    return ok


def historial_soporte(reporte_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT h.estado, h.texto, h.creado_en, u.nombre_completo AS usuario_nombre FROM soporte_historial h
                   LEFT JOIN users u ON u.id = h.usuario_id WHERE h.reporte_id = %s ORDER BY h.id""", (reporte_id,))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def agregar_evidencia_soporte(reporte_id, etapa, nombre, tipo, descripcion, archivo_base64, url, tamano, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO soporte_evidencias (reporte_id, etapa, nombre, tipo, descripcion, archivo_base64, url, tamano, creado_por_id, creado_en)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (reporte_id, etapa, nombre, tipo, descripcion, archivo_base64, url, tamano, usuario_id, ahora().isoformat(timespec="seconds")),
    )
    eid = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return eid


def listar_evidencias_soporte(reporte_id, con_archivo=False, etapa=None):
    conn = get_connection()
    cur = conn.cursor()
    extra = ", e.archivo_base64" if con_archivo else ""
    cur.execute(f"""SELECT e.id, e.etapa, e.nombre, e.tipo, e.descripcion, e.url, e.tamano, e.creado_en{extra},
                           u.nombre_completo AS creado_por_nombre
                    FROM soporte_evidencias e LEFT JOIN users u ON u.id = e.creado_por_id
                    WHERE e.reporte_id = %s {'AND e.etapa = %s' if etapa else ''} ORDER BY e.id""",
                (reporte_id, etapa) if etapa else (reporte_id,))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def obtener_evidencia_soporte(reporte_id, evidencia_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM soporte_evidencias WHERE reporte_id = %s AND id = %s", (reporte_id, evidencia_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return dict(r) if r else None


def borrar_evidencia_soporte(reporte_id, evidencia_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM soporte_evidencias WHERE reporte_id = %s AND id = %s", (reporte_id, evidencia_id))
    ok = cur.rowcount == 1
    conn.commit()
    cur.close(); conn.close()
    return ok


# Listas de Soporte que se arman con el botón +. Las de base salen aunque nadie haya agregado nada.
CATALOGOS_SOPORTE = {"tipo_cliente": "Tipo de cliente", "tecnico": "Técnico que instaló", "deposito": "Depósito dental",
                     "falla": "Falla general", "falla_especifica": "Falla específica", "modelo": "Modelo",
                     # Tipos de servicio extra (además de Mantenimiento y Garantía, que son fijos): 15 dic 2026.
                     "servicio": "Tipo de servicio"}
# Tipos de cliente de siempre: se guardan una vez como opciones normales para que el administrador también las pueda quitar.
TIPOS_CLIENTE_SOPORTE_INICIALES = ["Doctor / consultorio", "Clínica", "Escuela / universidad", "Hospital / gobierno", "Depósito dental"]
CATALOGOS_SOPORTE_BASE = {
    "tipo_cliente": [], "falla_especifica": [], "servicio": [],
    "tecnico": [], "deposito": [],
    # Fallas: empiezan en cero (pedido de Soporte, 9 dic 2026) y se van creando con el botón +.
    "falla": [],
    # Modelos: los agrega o quita el administrador.
    "modelo": [],
}


def _preparar_catalogos_soporte(cur, empresa_id):
    """Una sola vez por empresa: borra las fallas que había (para empezar de cero) y llena los modelos con los que ya
    se usaron en reportes. Deja una marca para no repetirlo."""
    cur.execute("""SELECT tipo FROM soporte_catalogos WHERE empresa_id = %s
                   AND tipo IN ('falla_reinicio', 'modelo_inicial', 'modelo_reinicio', 'tipo_cliente_inicial')""", (empresa_id,))
    hechas = {f["tipo"] for f in cur.fetchall()}
    now = ahora().isoformat(timespec="seconds")
    cambio = False
    marca = lambda t: cur.execute("INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_en) VALUES (%s, %s, '(hecho)', %s) ON CONFLICT DO NOTHING",
                                  (empresa_id, t, now))
    if "modelo_reinicio" not in hechas:
        # 10 dic 2026: Soporte pidió borrar todos los modelos y empezar la lista de nuevo (con el +).
        cur.execute("DELETE FROM soporte_catalogos WHERE empresa_id = %s AND tipo = 'modelo'", (empresa_id,))
        marca("modelo_reinicio")
        if "modelo_inicial" not in hechas:
            marca("modelo_inicial")
            hechas.add("modelo_inicial")
        cambio = True
    if "tipo_cliente_inicial" not in hechas:
        for n in TIPOS_CLIENTE_SOPORTE_INICIALES:
            cur.execute("INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_en) VALUES (%s, 'tipo_cliente', %s, %s) ON CONFLICT DO NOTHING",
                        (empresa_id, n, now))
        marca("tipo_cliente_inicial")
        cambio = True
    if "falla_reinicio" not in hechas:
        cur.execute("DELETE FROM soporte_catalogos WHERE empresa_id = %s AND tipo = 'falla'", (empresa_id,))
        cur.execute("INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_en) VALUES (%s, 'falla_reinicio', '(hecho)', %s) ON CONFLICT DO NOTHING",
                    (empresa_id, now))
        cambio = True
    if "modelo_inicial" not in hechas:
        cur.execute("""SELECT DISTINCT UPPER(TRIM(modelo)) AS m FROM soporte_reportes
                       WHERE empresa_id = %s AND COALESCE(TRIM(modelo), '') <> '' AND modelo NOT LIKE '%%,%%'""", (empresa_id,))
        for f in cur.fetchall():
            cur.execute("INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_en) VALUES (%s, 'modelo', %s, %s) ON CONFLICT DO NOTHING",
                        (empresa_id, f["m"][:150], now))
        cur.execute("INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_en) VALUES (%s, 'modelo_inicial', '(hecho)', %s) ON CONFLICT DO NOTHING",
                    (empresa_id, now))
        cambio = True
    return cambio


def quitar_catalogo_soporte(empresa_id, tipo, nombre):
    """Lo saca de la lista para elegir; los reportes que ya lo tenían lo conservan."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM soporte_catalogos WHERE empresa_id = %s AND tipo = %s AND LOWER(nombre) = LOWER(%s)", (empresa_id, tipo, nombre))
    conn.commit()
    cur.close(); conn.close()
    return listar_catalogos_soporte(empresa_id)


def listar_catalogos_soporte(empresa_id):
    """{tipo: [nombres]} con las de base + las que agregó la empresa (sin repetir, sin importar mayúsculas)."""
    conn = get_connection()
    cur = conn.cursor()
    if _preparar_catalogos_soporte(cur, empresa_id):
        conn.commit()
    cur.execute("SELECT tipo, nombre FROM soporte_catalogos WHERE empresa_id = %s AND tipo = ANY(%s) ORDER BY nombre",
                (empresa_id, list(CATALOGOS_SOPORTE)))
    filas = cur.fetchall()
    cur.close(); conn.close()
    out = {t: list(v) for t, v in CATALOGOS_SOPORTE_BASE.items()}
    for f in filas:
        lst = out.setdefault(f["tipo"], [])
        if f["nombre"].lower() not in {x.lower() for x in lst}:
            lst.append(f["nombre"])
    for t in out:
        base = CATALOGOS_SOPORTE_BASE.get(t, [])
        out[t] = base + sorted((x for x in out[t] if x not in base), key=lambda x: x.lower())
    return out


def agregar_catalogo_soporte(empresa_id, tipo, nombre, usuario_id):
    """Agrega una opción (si ya existe con otras mayúsculas, regresa la que ya estaba)."""
    nombre = " ".join(str(nombre or "").split())[:150]
    for x in listar_catalogos_soporte(empresa_id).get(tipo, []):
        if x.lower() == nombre.lower():
            return x
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_por_id, creado_en) VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT DO NOTHING""", (empresa_id, tipo, nombre, usuario_id, ahora().isoformat(timespec="seconds")))
    conn.commit()
    cur.close(); conn.close()
    return nombre


CAUSAS_SOPORTE_BASE = ["Mala calidad del material", "Baja calidad", "Equipo o piezas defectuosas", "Métodos de envío", "Otro"]


def causas_soporte(empresa_id):
    """'El problema fue por' (apartado interno): lista de la empresa, que el administrador edita.
    La primera vez se llena con las de siempre (y queda la marca 'causa_inicial' para no volverlas a poner)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, tipo, nombre FROM soporte_catalogos WHERE empresa_id = %s AND tipo IN ('causa', 'causa_inicial') ORDER BY id",
                (empresa_id,))
    filas = cur.fetchall()
    if not any(f["tipo"] == "causa_inicial" for f in filas):
        now = ahora().isoformat(timespec="seconds")
        for n in ["(lista inicial)"]:
            cur.execute("""INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_en) VALUES (%s, 'causa_inicial', %s, %s)
                           ON CONFLICT DO NOTHING""", (empresa_id, n, now))
        for n in CAUSAS_SOPORTE_BASE:
            cur.execute("""INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_en) VALUES (%s, 'causa', %s, %s)
                           ON CONFLICT DO NOTHING""", (empresa_id, n, now))
        conn.commit()
        cur.execute("SELECT id, tipo, nombre FROM soporte_catalogos WHERE empresa_id = %s AND tipo = 'causa' ORDER BY id", (empresa_id,))
        filas = cur.fetchall()
    cur.close(); conn.close()
    return [f["nombre"] for f in filas if f["tipo"] == "causa"]


def agregar_causa_soporte(empresa_id, nombre, usuario_id):
    nombre = " ".join(str(nombre or "").split())[:150]
    for x in causas_soporte(empresa_id):
        if x.lower() == nombre.lower():
            return causas_soporte(empresa_id)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_por_id, creado_en) VALUES (%s, 'causa', %s, %s, %s)
                   ON CONFLICT DO NOTHING""", (empresa_id, nombre, usuario_id, ahora().isoformat(timespec="seconds")))
    conn.commit()
    cur.close(); conn.close()
    return causas_soporte(empresa_id)


def resumen_borrado_soporte(empresa_id):
    """Lo que se borraría con "Borrar toda la información de soporte"."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT nombre FROM empresas WHERE id = %s", (empresa_id,))
    e = cur.fetchone()
    cur.execute("SELECT COUNT(*) AS n FROM soporte_reportes WHERE empresa_id = %s", (empresa_id,))
    reportes = cur.fetchone()["n"]
    cur.execute("""SELECT COUNT(*) AS n FROM soporte_evidencias v JOIN soporte_reportes r ON r.id = v.reporte_id
                   WHERE r.empresa_id = %s""", (empresa_id,))
    evidencias = cur.fetchone()["n"]
    cur.execute("SELECT tipo, COUNT(*) AS n FROM soporte_catalogos WHERE empresa_id = %s AND tipo IN ('falla', 'causa') GROUP BY tipo",
                (empresa_id,))
    cat = {f["tipo"]: f["n"] for f in cur.fetchall()}
    cur.close(); conn.close()
    return {"empresa": (e or {}).get("nombre") or "", "reportes": reportes, "evidencias": evidencias,
            "fallas": cat.get("falla", 0), "causas": cat.get("causa", 0)}


def borrar_todo_soporte(empresa_id):
    """Deja Soporte en cero para UNA empresa: borra todos sus reportes (con fotos, videos, guías, firmas e historial,
    que se van en cascada), así el siguiente folio vuelve a ser 1, y vacía las listas de fallas y de "El problema fue por".
    No toca modelos, tipos de cliente, técnicos, depósitos, WhatsApp de Dirección ni a las demás empresas."""
    antes = resumen_borrado_soporte(empresa_id)
    now = ahora().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM soporte_reportes WHERE empresa_id = %s", (empresa_id,))
        cur.execute("DELETE FROM soporte_catalogos WHERE empresa_id = %s AND tipo IN ('falla', 'causa')", (empresa_id,))
        # Las marcas evitan que se vuelvan a llenar solas (fallas de antes / causas de siempre).
        for marca, nombre in (("falla_reinicio", "(hecho)"), ("causa_inicial", "(lista inicial)")):
            cur.execute("SELECT 1 FROM soporte_catalogos WHERE empresa_id = %s AND tipo = %s", (empresa_id, marca))
            if not cur.fetchone():
                cur.execute("INSERT INTO soporte_catalogos (empresa_id, tipo, nombre, creado_en) VALUES (%s, %s, %s, %s)",
                            (empresa_id, marca, nombre, now))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close(); conn.close()
    return antes


def quitar_causa_soporte(empresa_id, nombre):
    """Ya no sale para elegir; los reportes que la tenían la conservan."""
    causas_soporte(empresa_id)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM soporte_catalogos WHERE empresa_id = %s AND tipo = 'causa' AND LOWER(nombre) = LOWER(%s)", (empresa_id, nombre))
    conn.commit()
    cur.close(); conn.close()
    return causas_soporte(empresa_id)


def es_firma_direccion_soporte(usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT firma_direccion_soporte FROM users WHERE id = %s AND activo = TRUE", (usuario_id,))
    r = cur.fetchone()
    cur.close(); conn.close()
    return bool(r and r["firma_direccion_soporte"])


def usuarios_firma_direccion_soporte(empresa_id):
    """Usuarios activos de la empresa y si firman como Dirección en Soporte."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, nombre_completo, username, puesto, firma_direccion_soporte FROM users
                   WHERE empresa_id = %s AND activo = TRUE ORDER BY nombre_completo""", (empresa_id,))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def guardar_firma_direccion_soporte(empresa_id, ids):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET firma_direccion_soporte = (id = ANY(%s)) WHERE empresa_id = %s", (list(ids or []), empresa_id))
    conn.commit()
    cur.close(); conn.close()


def ids_firma_direccion_soporte(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE empresa_id = %s AND firma_direccion_soporte = TRUE AND activo = TRUE", (empresa_id,))
    ids = [r["id"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return ids


def sugerencias_soporte(empresa_id):
    """Valores ya usados, para autocompletar (tipos de unidad, modelos, paqueterías, distribuidores)."""
    conn = get_connection()
    cur = conn.cursor()
    salida = {}
    for campo in ("tipo_unidad", "modelo", "paqueteria", "cliente_ciudad"):
        cur.execute(f"""SELECT DISTINCT TRIM({campo}) AS v FROM soporte_reportes
                        WHERE empresa_id = %s AND COALESCE(TRIM({campo}), '') <> '' ORDER BY 1 LIMIT 200""", (empresa_id,))
        salida[campo] = [r["v"] for r in cur.fetchall()]
    cur.execute("SELECT interno_json FROM soporte_reportes WHERE empresa_id = %s AND interno_json IS NOT NULL", (empresa_id,))
    dist, paq = set(), set()
    for r in cur.fetchall():
        try:
            i = json.loads(r["interno_json"])
        except Exception:
            continue
        if (i.get("distribuidor") or "").strip():
            dist.add(i["distribuidor"].strip())
        if (i.get("paqueteria_nombre") or "").strip():
            paq.add(i["paqueteria_nombre"].strip())
    salida["distribuidor"] = sorted(dist)
    salida["paqueteria_nombre"] = sorted(paq)
    cur.close(); conn.close()
    return salida


# ==================== INVENTARIOS A PUERTA ABIERTA ====================

def crear_inventario_fisico(empresa_id, almacen_id, almacen_nombre, nombre, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO inventarios_fisicos (empresa_id, almacen_id, almacen_nombre, nombre, creado_por_id, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, almacen_id, almacen_nombre, nombre, usuario_id, ahora().isoformat(timespec="seconds")))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def listar_inventarios_fisicos(empresa_id, limite=60):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT i.id, i.almacen_id, i.almacen_nombre, i.nombre, i.estado, i.creado_en, i.cerrado_en,
                          u.nombre_completo AS creado_por,
                          (SELECT COUNT(DISTINCT c.articulo_id) FROM inventario_conteos c WHERE c.inventario_id = i.id) AS productos,
                          (SELECT COALESCE(SUM(c.cantidad), 0) FROM inventario_conteos c WHERE c.inventario_id = i.id) AS piezas
                   FROM inventarios_fisicos i LEFT JOIN users u ON u.id = i.creado_por_id
                   WHERE i.empresa_id = %s ORDER BY (i.estado = 'abierto') DESC, i.id DESC LIMIT %s""", (empresa_id, limite))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    for f in filas:
        f["piezas"] = float(f["piezas"] or 0)
    return filas


def obtener_inventario_fisico(empresa_id, inventario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT i.*, u.nombre_completo AS creado_por, c.nombre_completo AS cerrado_por
                   FROM inventarios_fisicos i LEFT JOIN users u ON u.id = i.creado_por_id
                   LEFT JOIN users c ON c.id = i.cerrado_por_id
                   WHERE i.empresa_id = %s AND i.id = %s""", (empresa_id, inventario_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return dict(r) if r else None


def agregar_conteo_inventario(inventario_id, datos, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO inventario_conteos (inventario_id, articulo_id, clave, nombre, seguimiento, lote, caducidad,
                       lote_nuevo, cantidad, teorico_lote, teorico_articulo, ultima_venta, ubicacion, nota, contado_por_id, contado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (inventario_id, datos["articulo_id"], datos.get("clave"), datos.get("nombre"), datos.get("seguimiento"),
                 datos.get("lote"), datos.get("caducidad"), bool(datos.get("lote_nuevo")), datos["cantidad"],
                 datos.get("teorico_lote"), datos.get("teorico_articulo"), datos.get("ultima_venta"),
                 datos.get("ubicacion"), datos.get("nota"), usuario_id, ahora().isoformat(timespec="seconds")))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def listar_conteos_inventario(inventario_id, articulo_id=None):
    conn = get_connection()
    cur = conn.cursor()
    extra, params = "", [inventario_id]
    if articulo_id is not None:
        extra, params = " AND c.articulo_id = %s", [inventario_id, articulo_id]
    cur.execute(f"""SELECT c.*, u.nombre_completo AS contado_por FROM inventario_conteos c
                    LEFT JOIN users u ON u.id = c.contado_por_id
                    WHERE c.inventario_id = %s{extra} ORDER BY c.id""", params)
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    for f in filas:
        for k in ("cantidad", "teorico_lote", "teorico_articulo"):
            if f.get(k) is not None:
                f[k] = float(f[k])
    return filas


def obtener_conteo_inventario(conteo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM inventario_conteos WHERE id = %s", (conteo_id,))
    r = cur.fetchone()
    cur.close(); conn.close()
    return dict(r) if r else None


def eliminar_conteo_inventario(conteo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM inventario_conteos WHERE id = %s", (conteo_id,))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


def obtener_imagen_articulo(empresa_id, articulo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT a.imagen, a.subida_en, u.nombre_completo AS subida_por FROM articulos_imagenes a
                   LEFT JOIN users u ON u.id = a.subida_por_id WHERE a.empresa_id = %s AND a.articulo_id = %s""",
                (empresa_id, articulo_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return dict(r) if r else None


def guardar_imagen_articulo(empresa_id, articulo_id, imagen, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO articulos_imagenes (empresa_id, articulo_id, imagen, subida_por_id, subida_en)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (empresa_id, articulo_id) DO UPDATE
                   SET imagen = EXCLUDED.imagen, subida_por_id = EXCLUDED.subida_por_id, subida_en = EXCLUDED.subida_en""",
                (empresa_id, articulo_id, imagen, usuario_id, ahora().isoformat(timespec="seconds")))
    conn.commit()
    cur.close(); conn.close()


def fechas_imagenes_microsip(empresa_id):
    """{imagen_id: {"fecha", "usuario"}} ya registradas."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT imagen_id, fecha, usuario FROM microsip_imagenes_fechas WHERE empresa_id = %s", (empresa_id,))
    r = {int(x["imagen_id"]): {"fecha": x["fecha"], "usuario": x["usuario"]} for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def registrar_fechas_imagenes_microsip(empresa_id, filas):
    """filas = [(imagen_id, articulo_id, fecha, usuario)]; las que ya estaban no se tocan."""
    if not filas:
        return 0
    conn = get_connection()
    cur = conn.cursor()
    ahora_txt = ahora().isoformat(timespec="seconds")
    for imagen_id, articulo_id, fecha, usuario in filas:
        cur.execute("""INSERT INTO microsip_imagenes_fechas (empresa_id, imagen_id, articulo_id, fecha, usuario, registrado_en)
                       VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (empresa_id, imagen_id) DO NOTHING""",
                    (empresa_id, imagen_id, articulo_id, fecha, usuario, ahora_txt))
    conn.commit()
    cur.close(); conn.close()
    return len(filas)


def listar_imagenes_articulos(empresa_id):
    """Fotos de productos tomadas en la app (Inventarios), sin la imagen: articulo_id, cuándo y quién."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT a.articulo_id, a.subida_en, u.nombre_completo AS subida_por FROM articulos_imagenes a
                   LEFT JOIN users u ON u.id = a.subida_por_id WHERE a.empresa_id = %s""", (empresa_id,))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def imagenes_articulos(empresa_id, articulo_ids):
    """{articulo_id: data URI} de las fotos de la app de esos artículos."""
    ids = list({int(a) for a in articulo_ids or []})
    if not ids:
        return {}
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT articulo_id, imagen FROM articulos_imagenes WHERE empresa_id = %s AND articulo_id = ANY(%s)", (empresa_id, ids))
    r = {x["articulo_id"]: x["imagen"] for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def articulos_con_imagen(empresa_id, articulo_ids):
    ids = list({int(a) for a in articulo_ids or []})
    if not ids:
        return set()
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT articulo_id FROM articulos_imagenes WHERE empresa_id = %s AND articulo_id = ANY(%s)", (empresa_id, ids))
    r = {x["articulo_id"] for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def cambiar_estado_inventario(empresa_id, inventario_id, estado, usuario_id, resumen_json=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE inventarios_fisicos SET estado = %s, cerrado_por_id = %s, cerrado_en = %s,
                          resumen_json = COALESCE(%s, resumen_json)
                   WHERE empresa_id = %s AND id = %s""",
                (estado, usuario_id, ahora().isoformat(timespec="seconds") if estado != "abierto" else None,
                 resumen_json, empresa_id, inventario_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


# ---------- Recibos de nómina: quién puede imprimirlos en Mi cuenta (dic 2026) ----------

def nomina_impresion_permisos(empresa_id):
    """{numero_empleado: True/False} de los que RH ya decidió."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT numero_empleado, permitido FROM nomina_impresion WHERE empresa_id = %s", (empresa_id,))
    out = {r["numero_empleado"]: bool(r["permitido"]) for r in cur.fetchall()}
    cur.close(); conn.close()
    return out


def nomina_impresion_permitida(empresa_id, numero_empleado):
    return nomina_impresion_permisos(empresa_id).get(str(numero_empleado).strip(), False)


def poner_nomina_impresion(empresa_id, numeros, permitido, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    momento = ahora().isoformat(timespec="seconds")
    for n in numeros:
        cur.execute("""INSERT INTO nomina_impresion (empresa_id, numero_empleado, permitido, actualizado_por_id, actualizado_en)
                       VALUES (%s, %s, %s, %s, %s)
                       ON CONFLICT (empresa_id, numero_empleado)
                       DO UPDATE SET permitido = EXCLUDED.permitido, actualizado_por_id = EXCLUDED.actualizado_por_id,
                                     actualizado_en = EXCLUDED.actualizado_en""",
                    (empresa_id, str(n).strip(), bool(permitido), usuario_id, momento))
    conn.commit()
    cur.close(); conn.close()


# ---------- Juegos de horarios con fecha de inicio (dic 2026) ----------

def juegos_horario(empresa_id, solo_activos=False):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"""SELECT id, nombre, desde, activo, datos_json, actualizado_en, activado_en FROM rh_horario_juegos
                    WHERE empresa_id = %s {'AND activo' if solo_activos else ''} ORDER BY desde""", (empresa_id,))
    out = []
    for r in cur.fetchall():
        d = dict(r)
        d["datos"] = _json_o_nada(d.pop("datos_json")) or {}
        out.append(d)
    cur.close(); conn.close()
    return out


def guardar_juego_horario(empresa_id, nombre, desde, datos, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_horario_juegos (empresa_id, nombre, desde, datos_json, actualizado_por_id, actualizado_en)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (empresa_id, desde) DO UPDATE SET nombre = EXCLUDED.nombre, datos_json = EXCLUDED.datos_json,
                       actualizado_por_id = EXCLUDED.actualizado_por_id, actualizado_en = EXCLUDED.actualizado_en
                   RETURNING id""",
                (empresa_id, nombre, desde, json.dumps(datos), usuario_id, ahora().isoformat(timespec="seconds")))
    jid = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return jid


def activar_juego_horario(empresa_id, juego_id, activo, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_horario_juegos SET activo = %s, activado_en = %s, actualizado_por_id = %s
                   WHERE id = %s AND empresa_id = %s""",
                (bool(activo), ahora().isoformat(timespec="seconds") if activo else None, usuario_id, juego_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


# ---- Justificar faltas con documento y practicantes (15 dic 2026) ----

def documento_falta_quitada(empresa_id, registro_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT documento, documento_nombre, documento_mime FROM rh_faltas_quitadas
                   WHERE id = %s AND empresa_id = %s AND documento IS NOT NULL""", (registro_id, empresa_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return (bytes(r["documento"]), r["documento_nombre"], r["documento_mime"]) if r else None


def ids_practicantes(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE empresa_id = %s AND practicante = TRUE", (empresa_id,))
    r = {x["id"] for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def listar_practicantes(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, nombre_completo, numero_empleado, practicante_nota FROM users
                   WHERE empresa_id = %s AND practicante = TRUE ORDER BY nombre_completo""", (empresa_id,))
    r = [dict(x) for x in cur.fetchall()]
    cur.close(); conn.close()
    return r


def poner_practicante(empresa_id, usuario_id, si, nota=None):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET practicante = %s, practicante_nota = %s WHERE id = %s AND empresa_id = %s",
                (bool(si), nota if si else None, usuario_id, empresa_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok



# ---------------- Altas de personal de Mark Inc desde la app (dic 2026) ----------------
# RH da de alta (datos, puesto, sueldo quincenal, biométrico); Sistemas le da acceso a la
# app y lo sube a Microsip. Cada persona es un renglón de users (como en Peymar).

_COLUMNAS_ALTA = _COLUMNAS_PERSONAL + """, u.sueldo_quincenal, u.en_nomina, u.nomina_desde, u.apellido_paterno,
       u.apellido_materno, u.nombres, u.alta_rh_en, u.alta_rh_por, u.cuenta_ligada_en, u.cuenta_ligada_por,
       u.microsip_subido_en, u.microsip_subido_por, u.microsip_empleado_id, u.microsip_base,
       (SELECT nombre_completo FROM users x WHERE x.id = u.alta_rh_por) AS alta_rh_por_nombre,
       (SELECT COUNT(*) FROM rh_checador_gente g WHERE g.usuario_id = u.id AND g.baja_en IS NULL) AS en_checadores,
       (SELECT e.nomina_despacho FROM empresas e WHERE e.id = u.empresa_id) AS _despacho"""


def _alta_limpia(r):
    r = dict(r)
    for k in ("sueldo_semanal", "vacaciones_tomadas_previas", "bono_semanal", "sueldo_quincenal"):
        if r.get(k) is not None:
            r[k] = float(r[k])
    for k in ("nomina_desde", "fecha_ingreso", "fecha_nacimiento", "fecha_alta_imss", "fecha_baja"):
        if r.get(k) is not None and not isinstance(r[k], str):
            r[k] = r[k].isoformat()
    return r


def listar_altas_rh(empresa_id, solo_pendientes=False, dias=120):
    """Personas dadas de alta desde la app (RH → Personal). Pendientes = les falta cuenta o Microsip."""
    conn = get_connection()
    cur = conn.cursor()
    filtro = "AND (u.cuenta_ligada_en IS NULL OR u.microsip_subido_en IS NULL)" if solo_pendientes else ""
    cur.execute(
        f"""SELECT {_COLUMNAS_ALTA}
            FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
            WHERE u.empresa_id = %s AND u.alta_rh_en IS NOT NULL AND u.activo = TRUE AND u.maquila = FALSE {filtro}
              AND (u.alta_rh_en >= %s OR u.cuenta_ligada_en IS NULL OR u.microsip_subido_en IS NULL OR u.en_nomina = FALSE)
            ORDER BY u.alta_rh_en DESC""",
        (empresa_id, (ahora() - timedelta(days=dias)).strftime("%Y-%m-%d")),
    )
    filas = [_alta_limpia(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def obtener_alta_rh(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"""SELECT {_COLUMNAS_ALTA} FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                    WHERE u.empresa_id = %s AND u.id = %s""", (empresa_id, usuario_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return _alta_limpia(r) if r else None


_CAMPOS_ALTA = ("sueldo_quincenal", "en_nomina", "nomina_desde", "apellido_paterno", "apellido_materno", "nombres",
                "alta_rh_en", "alta_rh_por", "cuenta_ligada_en", "cuenta_ligada_por", "microsip_subido_en",
                "microsip_subido_por", "microsip_empleado_id", "microsip_base")


def actualizar_alta_rh(empresa_id, usuario_id, cambios: dict):
    cambios = {k: v for k, v in cambios.items() if k in _CAMPOS_ALTA}
    if not cambios:
        return
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"UPDATE users SET {', '.join(f'{k} = %s' for k in cambios)} WHERE empresa_id = %s AND id = %s",
                (*cambios.values(), empresa_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def numeros_sin_nomina(empresa_id):
    """{No. de empleado: nomina_desde|None} de quienes RH dio de alta y todavía no entran a la nómina
    (o entraron después de cierta fecha). Para el recibo único: "Sueldo de la quincena"."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT numero_empleado, en_nomina, nomina_desde FROM users
                   WHERE empresa_id = %s AND alta_rh_en IS NOT NULL AND COALESCE(TRIM(numero_empleado), '') <> ''
                     AND (en_nomina = FALSE OR nomina_desde IS NOT NULL)""", (empresa_id,))
    out = {}
    for r in cur.fetchall():
        out[str(r["numero_empleado"]).strip()] = None if r["en_nomina"] is False else (
            r["nomina_desde"].isoformat() if r["nomina_desde"] and not isinstance(r["nomina_desde"], str) else r["nomina_desde"])
    cur.close(); conn.close()
    return out


def puestos_locales(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM rh_puestos_locales WHERE empresa_id = %s ORDER BY nombre", (empresa_id,))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def crear_puesto_local(empresa_id, nombre, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_puestos_locales (empresa_id, nombre, creado_por, creado_en) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (empresa_id, nombre) DO NOTHING""",
                (empresa_id, nombre, usuario_id, ahora().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    cur.close(); conn.close()


def puesto_local_en_microsip(empresa_id, nombre, microsip_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE rh_puestos_locales SET microsip_id = %s WHERE empresa_id = %s AND nombre = %s",
                (microsip_id, empresa_id, nombre))
    conn.commit()
    cur.close(); conn.close()


def usuario_por_numero_empleado(empresa_id, numero):
    """La persona activa con ese No. de empleado (para el comprobante de pago)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id, u.nombre_completo, u.puesto, u.sueldo_quincenal, s.nombre AS sucursal_nombre
                   FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.activo = TRUE AND TRIM(COALESCE(u.numero_empleado, '')) = %s
                   ORDER BY u.id LIMIT 1""", (empresa_id, str(numero).strip()))
    r = cur.fetchone()
    cur.close(); conn.close()
    if not r:
        return None
    r = dict(r)
    if r.get("sueldo_quincenal") is not None:
        r["sueldo_quincenal"] = float(r["sueldo_quincenal"])
    return r


def sucursales_por_numero_empleado(empresa_id):
    """{No. de empleado: nombre de su sucursal}."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT TRIM(u.numero_empleado) AS num, s.nombre FROM users u JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.activo = TRUE AND COALESCE(TRIM(u.numero_empleado), '') <> ''""", (empresa_id,))
    out = {r["num"]: r["nombre"] for r in cur.fetchall()}
    cur.close(); conn.close()
    return out



# ---- Personal de la maquila (dic 2026) ----
# Gente de la maquila (coronas de zirconia) que está en el edificio y que el laboratorio paga aparte:
# solo checan (horario del corporativo). Sin nómina, sin efectivo, sin Microsip. Su No. es de la serie
# 9001, 9002… Sus checadas no salen en la asistencia general de RH: salen en su propio apartado, que ven
# RH y quien tenga el permiso «Asistencia maquila» (la encargada del laboratorio).

def ids_maquila(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE empresa_id = %s AND maquila = TRUE", (empresa_id,))
    r = {x["id"] for x in cur.fetchall()}
    cur.close(); conn.close()
    return r


def siguiente_numero_maquila(empresa_id):
    """Serie propia 9001, 9002…: uno más que el mayor de la serie (personas y números de los checadores)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT COALESCE(MAX(CASE WHEN TRIM(numero_empleado) ~ '^[0-9]{1,9}$' THEN CAST(TRIM(numero_empleado) AS BIGINT) END), 0) AS m FROM users
                   WHERE empresa_id = %s AND TRIM(numero_empleado) ~ '^[0-9]{1,9}$'
                     AND (CASE WHEN TRIM(numero_empleado) ~ '^[0-9]{1,9}$' THEN CAST(TRIM(numero_empleado) AS BIGINT) END) BETWEEN 9001 AND 9999""", (empresa_id,))
    mayor = int(cur.fetchone()["m"] or 0)
    cur.execute("""SELECT COALESCE(MAX(CASE WHEN codigo ~ '^[0-9]{1,9}$' THEN CAST(codigo AS BIGINT) END), 0) AS m FROM rh_checador_gente
                   WHERE empresa_id = %s AND (CASE WHEN codigo ~ '^[0-9]{1,9}$' THEN CAST(codigo AS BIGINT) END) BETWEEN 9001 AND 9999""",
                (empresa_id,))
    mayor = max(mayor, int(cur.fetchone()["m"] or 0))
    cur.close(); conn.close()
    return str(max(9001, mayor + 1))


def marcar_maquila(empresa_id, usuario_id, valor=True):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET maquila = %s, en_nomina = CASE WHEN %s THEN FALSE ELSE en_nomina END WHERE empresa_id = %s AND id = %s",
                (valor, valor, empresa_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()


def listar_maquila(empresa_id, con_bajas=False):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"""
        SELECT u.id, u.numero_empleado, u.nombre_completo, u.nombres, u.apellido_paterno, u.apellido_materno, u.puesto,
               u.telefono_whatsapp, u.fecha_ingreso_ajustada AS fecha_ingreso, u.sucursal_id, s.nombre AS sucursal_nombre,
               u.activo, u.fecha_baja, u.motivo_baja, u.creado_en,
               EXISTS (SELECT 1 FROM rh_checador_gente g WHERE g.empresa_id = u.empresa_id AND g.usuario_id = u.id
                       AND g.baja_en IS NULL) AS en_checadores,
               EXISTS (SELECT 1 FROM rh_checador_gente g WHERE g.empresa_id = u.empresa_id AND g.usuario_id = u.id
                       AND g.baja_en IS NULL AND g.foto IS NOT NULL) AS tiene_foto
        FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
        WHERE u.empresa_id = %s AND u.maquila = TRUE {'' if con_bajas else 'AND u.activo = TRUE'}
        ORDER BY u.activo DESC, CASE WHEN TRIM(u.numero_empleado) ~ '^[0-9]{{1,9}}$' THEN CAST(TRIM(u.numero_empleado) AS BIGINT) END,
                 u.nombre_completo""", (empresa_id,))
    out = []
    for r in cur.fetchall():
        d = dict(r)
        for k in ("fecha_ingreso", "fecha_baja", "creado_en"):
            if d.get(k) is not None and not isinstance(d[k], str):
                d[k] = d[k].isoformat()
        out.append(d)
    cur.close(); conn.close()
    return out


def foto_checador_de_usuario(empresa_id, usuario_id):
    """La foto más reciente de la persona en los checadores (data URL) o None."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT foto FROM rh_checador_gente WHERE empresa_id = %s AND usuario_id = %s AND baja_en IS NULL
                   AND foto IS NOT NULL ORDER BY foto_en DESC NULLS LAST, id DESC LIMIT 1""", (empresa_id, usuario_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return r["foto"] if r else None


def es_maquila(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT maquila FROM users WHERE empresa_id = %s AND id = %s", (empresa_id, usuario_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return bool(r and r["maquila"])



# ======================= Permisos y vacaciones (dic 2026, Mark Inc) =======================

NOMBRES_TIPO_INCIDENCIA = {
    "permiso_horas": "Permiso por horas", "dia_libre_sin_goce": "Día libre sin goce de sueldo",
    "enfermedad": "Falta por enfermedad", "lesion": "Lesión", "embarazo": "Embarazo", "accidente": "Accidente",
    "incapacidad": "Incapacidad del IMSS", "otro": "Otro",
}


def tipos_incidencia_empresa(empresa_id, apagados_al_iniciar=()):
    """Catálogo de tipos de permiso de la empresa. La primera vez se llena con los de siempre
    (los de apagados_al_iniciar quedan apagados)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) AS n FROM rh_tipos_incidencia WHERE empresa_id = %s", (empresa_id,))
    if not cur.fetchone()["n"]:
        for i, clave in enumerate(TIPOS_INCIDENCIA_RH):
            cur.execute("""INSERT INTO rh_tipos_incidencia (empresa_id, clave, nombre, activo, propio, orden, creado_en)
                           VALUES (%s, %s, %s, %s, FALSE, %s, %s) ON CONFLICT DO NOTHING""",
                        (empresa_id, clave, NOMBRES_TIPO_INCIDENCIA[clave], clave not in apagados_al_iniciar, i,
                         ahora().isoformat(timespec="seconds")))
        conn.commit()
    cur.execute("""SELECT clave, nombre, activo, propio, orden FROM rh_tipos_incidencia WHERE empresa_id = %s
                   ORDER BY orden, id""", (empresa_id,))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def crear_tipo_incidencia(empresa_id, nombre, creado_por_id):
    import re as _re
    import unicodedata as _ud
    base = _ud.normalize("NFD", nombre).encode("ascii", "ignore").decode().lower()
    base = _re.sub(r"[^a-z0-9]+", "_", base).strip("_")[:30] or "tipo"
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT clave FROM rh_tipos_incidencia WHERE empresa_id = %s", (empresa_id,))
    usadas = {r["clave"] for r in cur.fetchall()}
    clave, n = f"propio_{base}", 2
    while clave in usadas:
        clave = f"propio_{base}_{n}"; n += 1
    cur.execute("SELECT COALESCE(MAX(orden), 0) + 1 AS o FROM rh_tipos_incidencia WHERE empresa_id = %s", (empresa_id,))
    orden = cur.fetchone()["o"]
    cur.execute("""INSERT INTO rh_tipos_incidencia (empresa_id, clave, nombre, activo, propio, orden, creado_por_id, creado_en)
                   VALUES (%s, %s, %s, TRUE, TRUE, %s, %s, %s)""",
                (empresa_id, clave, nombre, orden, creado_por_id, ahora().isoformat(timespec="seconds")))
    conn.commit()
    cur.close(); conn.close()
    return clave


def activar_tipo_incidencia(empresa_id, clave, activo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE rh_tipos_incidencia SET activo = %s WHERE empresa_id = %s AND clave = %s", (activo, empresa_id, clave))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def dias_sin_goce_usuario(empresa_id, usuario_id):
    """Días sin goce de la persona que cuentan para el límite: aprobados/pagados y los que están en trámite."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, fecha_inicio, fecha_fin, estado, creado_en FROM incidencias_rh
                   WHERE empresa_id = %s AND usuario_id = %s AND tipo = 'dia_libre_sin_goce'
                     AND estado NOT IN ('rechazada', 'cancelada')
                     AND COALESCE(motivo, '') NOT LIKE 'Generado automáticamente%%'
                   ORDER BY LEFT(COALESCE(fecha_fin, fecha_inicio), 10) DESC, id DESC""", (empresa_id, usuario_id))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas


def desbloqueo_sin_goce_vigente(empresa_id, usuario_id):
    """El desbloqueo que RH dio y que todavía no se usa (o cuyo permiso se rechazó)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT d.*, o.nombre_completo AS otorgado_por_nombre FROM rh_sin_goce_desbloqueos d
                   LEFT JOIN users o ON o.id = d.otorgado_por_id
                   LEFT JOIN incidencias_rh i ON i.id = d.usado_incidencia_id
                   WHERE d.empresa_id = %s AND d.usuario_id = %s AND NOT d.cancelado
                     AND (d.usado_incidencia_id IS NULL OR i.id IS NULL OR i.estado IN ('rechazada', 'cancelada'))
                   ORDER BY d.id DESC LIMIT 1""", (empresa_id, usuario_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    return dict(r) if r else None


def crear_desbloqueo_sin_goce(empresa_id, usuario_id, otorgado_por_id, motivo):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_sin_goce_desbloqueos (empresa_id, usuario_id, otorgado_por_id, motivo, creado_en)
                   VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, usuario_id, otorgado_por_id, motivo, ahora().isoformat(timespec="seconds")))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def cancelar_desbloqueos_sin_goce(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE rh_sin_goce_desbloqueos SET cancelado = TRUE
                   WHERE empresa_id = %s AND usuario_id = %s AND NOT cancelado AND usado_incidencia_id IS NULL""",
                (empresa_id, usuario_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n


def usar_desbloqueo_sin_goce(desbloqueo_id, incidencia_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE rh_sin_goce_desbloqueos SET usado_incidencia_id = %s WHERE id = %s", (incidencia_id, desbloqueo_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Firma de la líder (encargada) ----

def firmas_lider_anteriores(empresa_id, usuario_id, limite=8):
    """Las últimas firmas de esa persona: las que hizo al autorizar vacaciones y las de permisos que aceptó."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT firma FROM rh_firmas_lider WHERE empresa_id = %s AND usuario_id = %s AND aceptada
                   ORDER BY id DESC LIMIT %s""", (empresa_id, usuario_id, limite))
    firmas = [r["firma"] for r in cur.fetchall()]
    if len(firmas) < limite:
        cur.execute("""SELECT firma_encargado_base64 AS firma FROM incidencias_rh
                       WHERE empresa_id = %s AND firma_encargado_por_id = %s AND firma_encargado_base64 IS NOT NULL
                       ORDER BY id DESC LIMIT %s""", (empresa_id, usuario_id, limite - len(firmas)))
        firmas += [r["firma"] for r in cur.fetchall()]
    cur.close(); conn.close()
    return firmas


def guardar_firma_lider(empresa_id, usuario_id, firma, parecido, aceptada, origen):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO rh_firmas_lider (empresa_id, usuario_id, firma, parecido, aceptada, origen, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (empresa_id, usuario_id, firma, parecido, aceptada, origen, ahora().isoformat(timespec="seconds")))
    conn.commit()
    cur.close(); conn.close()


def poner_firma_lider_vacacion(solicitud_id, lider_id, firma, parecido):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE vacaciones_microsip_solicitudes SET firma_lider_base64 = %s, firma_lider_por_id = %s,
                          firma_lider_en = %s, firma_lider_parecido = %s WHERE id = %s""",
                (firma, lider_id, ahora().isoformat(timespec="seconds"), parecido, solicitud_id))
    conn.commit()
    cur.close(); conn.close()


def firma_lider_vacacion(solicitud_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT v.firma_lider_base64, v.firma_lider_por_id, u.nombre_completo AS nombre
                   FROM vacaciones_microsip_solicitudes v LEFT JOIN users u ON u.id = v.firma_lider_por_id WHERE v.id = %s""",
                (solicitud_id,))
    r = cur.fetchone()
    cur.close(); conn.close()
    return dict(r) if r else {}


def poner_dias_extra_vacacion(solicitud_id, dias_extra):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE vacaciones_microsip_solicitudes SET dias_extra = %s WHERE id = %s", (dias_extra, solicitud_id))
    conn.commit()
    cur.close(); conn.close()


def marcar_origen_vacacion(solicitud_id, origen):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE vacaciones_microsip_solicitudes SET origen = %s WHERE id = %s", (origen, solicitud_id))
    conn.commit()
    cur.close(); conn.close()


# ---- Días extra (regalo de la empresa, solo en la app) ----

def crear_grupo_vacaciones_extra(empresa_id, nombre, motivo, dias, vence, usuario_ids, creado_por_id):
    conn = get_connection()
    cur = conn.cursor()
    now = ahora().isoformat(timespec="seconds")
    cur.execute("""INSERT INTO vacaciones_extra_grupos (empresa_id, nombre, motivo, dias, vence, creado_por_id, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""", (empresa_id, nombre, motivo, dias, vence, creado_por_id, now))
    gid = cur.fetchone()["id"]
    for uid in usuario_ids:
        cur.execute("""INSERT INTO vacaciones_extra (empresa_id, grupo_id, usuario_id, dias, vence, motivo, creado_por_id, creado_en)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""", (empresa_id, gid, uid, dias, vence, motivo or nombre, creado_por_id, now))
    conn.commit()
    cur.close(); conn.close()
    return gid


def listar_grupos_vacaciones_extra(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT g.*, c.nombre_completo AS creado_por_nombre,
                          (SELECT COUNT(*) FROM vacaciones_extra e WHERE e.grupo_id = g.id AND NOT e.cancelado) AS personas
                   FROM vacaciones_extra_grupos g LEFT JOIN users c ON c.id = g.creado_por_id
                   WHERE g.empresa_id = %s ORDER BY g.id DESC""", (empresa_id,))
    filas = []
    for r in cur.fetchall():
        d = dict(r)
        d["dias"] = float(d["dias"]); d["vence"] = d["vence"].isoformat()
        filas.append(d)
    cur.execute("""SELECT e.grupo_id, e.usuario_id, u.nombre_completo FROM vacaciones_extra e JOIN users u ON u.id = e.usuario_id
                   WHERE e.empresa_id = %s AND NOT e.cancelado AND e.grupo_id IS NOT NULL ORDER BY u.nombre_completo""", (empresa_id,))
    gente = {}
    for r in cur.fetchall():
        gente.setdefault(r["grupo_id"], []).append({"usuario_id": r["usuario_id"], "nombre": r["nombre_completo"]})
    for g in filas:
        g["gente"] = gente.get(g["id"], [])
    cur.close(); conn.close()
    return filas


def cancelar_grupo_vacaciones_extra(empresa_id, grupo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE vacaciones_extra_grupos SET cancelado = TRUE WHERE empresa_id = %s AND id = %s", (empresa_id, grupo_id))
    cur.execute("UPDATE vacaciones_extra SET cancelado = TRUE WHERE empresa_id = %s AND grupo_id = %s", (empresa_id, grupo_id))
    conn.commit()
    cur.close(); conn.close()


def dias_extra_usuario(empresa_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, dias, vence, motivo, creado_en FROM vacaciones_extra
                   WHERE empresa_id = %s AND usuario_id = %s AND NOT cancelado ORDER BY vence, id""", (empresa_id, usuario_id))
    filas = []
    for r in cur.fetchall():
        d = dict(r)
        d["dias"] = float(d["dias"]); d["vence"] = d["vence"].isoformat()
        filas.append(d)
    cur.close(); conn.close()
    return filas


def saldo_dias_extra(empresa_id, usuario_id, solicitudes=None, a_la_fecha=None):
    """Reparte lo ya usado (dias_extra de las vacaciones aprobadas, en orden de fecha) entre los regalos (los que
    vencen primero) y regresa lo que queda vigente a la fecha: {"vigentes", "detalle": [{dias, restan, vence, motivo}]}."""
    regalos = dias_extra_usuario(empresa_id, usuario_id)
    if not regalos:
        return {"vigentes": 0.0, "detalle": []}
    if solicitudes is None:
        solicitudes = listar_solicitudes_vacaciones_microsip(empresa_id, usuario_id)
    for g in regalos:
        g["restan"] = g["dias"]
    usos = sorted([s for s in solicitudes if s["estado"] == "aprobada" and (s.get("dias_extra") or 0) > 0],
                  key=lambda s: (s["fecha_inicio"] or "", s["id"]))
    for s in usos:
        falta = s["dias_extra"]
        for g in regalos:
            if falta <= 0:
                break
            if g["restan"] > 0 and g["vence"] >= (s["fecha_inicio"] or "")[:10]:
                t = min(g["restan"], falta)
                g["restan"] -= t; falta -= t
    hoy = (a_la_fecha or ahora().date()).isoformat()
    vivos = [g for g in regalos if g["restan"] > 0 and g["vence"] >= hoy]
    return {"vigentes": round(sum(g["restan"] for g in vivos), 2),
            "detalle": [{"dias": g["dias"], "restan": round(g["restan"], 2), "vence": g["vence"], "motivo": g["motivo"]} for g in regalos]}


# ---- Avisos y renovaciones (para no repetir) ----

def aviso_vacaciones_hecho(usuario_id, clave):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 AS x FROM vacaciones_avisos WHERE usuario_id = %s AND clave = %s", (usuario_id, clave))
    r = cur.fetchone()
    cur.close(); conn.close()
    return bool(r)


def marcar_aviso_vacaciones(empresa_id, usuario_id, clave):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO vacaciones_avisos (empresa_id, usuario_id, clave, enviado_en) VALUES (%s, %s, %s, %s)
                   ON CONFLICT DO NOTHING""", (empresa_id, usuario_id, clave, ahora().isoformat(timespec="seconds")))
    nuevo = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def registrar_descuento_vacaciones(empresa_id, fechas, motivo, alcance, resultado, creado_por_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO vacaciones_descuentos (empresa_id, fechas, motivo, alcance, resultado, creado_por_id, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, ",".join(fechas), motivo, alcance, json.dumps(resultado, ensure_ascii=False), creado_por_id,
                 ahora().isoformat(timespec="seconds")))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nuevo


def listar_descuentos_vacaciones(empresa_id, limite=30):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT d.*, c.nombre_completo AS creado_por_nombre FROM vacaciones_descuentos d
                   LEFT JOIN users c ON c.id = d.creado_por_id WHERE d.empresa_id = %s ORDER BY d.id DESC LIMIT %s""",
                (empresa_id, limite))
    filas = []
    for r in cur.fetchall():
        d = dict(r)
        try:
            d["resultado"] = json.loads(d["resultado"] or "{}")
        except ValueError:
            d["resultado"] = {}
        filas.append(d)
    cur.close(); conn.close()
    return filas


def personas_para_vacaciones(empresa_id):
    """Personas activas con lo necesario para filtrar por área (departamento) o sucursal."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id, u.nombre_completo, u.numero_empleado, u.puesto, u.departamento, u.sucursal_id,
                          s.nombre AS sucursal_nombre, u.fecha_ingreso_ajustada
                   FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND u.activo AND u.rol <> 'master' AND COALESCE(u.maquila, FALSE) = FALSE
                   ORDER BY u.nombre_completo""", (empresa_id,))
    filas = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return filas



# ---------------- Nómina por despacho (dic 2026, Mark Inc) ----------------
# Se quitó el módulo de nómina de Microsip: el despacho contable timbra la nómina y RH sube aquí los
# recibos (XML + PDF). Cada recibo se liga a la persona por RFC (o No. de empleado). RH también puede
# capturar a mano el neto depositado de una quincena (origen 'manual'): ese manda sobre el del XML.

_COLS_RECIBO_DESP = """r.id, r.usuario_id, r.numero_empleado, r.rfc, r.nombre, r.uuid, r.tipo, r.periodo_inicio, r.periodo_fin,
       r.fecha_pago, r.neto, r.nombre_archivo, r.nombre_pdf, r.origen, r.nota, r.subido_en,
       (r.pdf IS NOT NULL) AS tiene_pdf, (r.xml IS NOT NULL) AS tiene_xml,
       u.nombre_completo AS persona, u.numero_empleado AS persona_numero"""


def _recibo_desp(r):
    d = dict(r)
    for k in ("periodo_inicio", "periodo_fin", "fecha_pago", "subido_en"):
        if d.get(k) is not None and not isinstance(d[k], str):
            d[k] = d[k].isoformat()[:19 if k == "subido_en" else 10]
    if d.get("neto") is not None:
        d["neto"] = float(d["neto"])
    return d


def personas_para_recibos(empresa_id):
    """Personas de la empresa (sin maquila) con su RFC y No. de empleado, para ligar recibos."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, nombre_completo, numero_empleado, UPPER(TRIM(COALESCE(rfc, ''))) AS rfc, activo
                   FROM users WHERE empresa_id = %s AND COALESCE(maquila, FALSE) = FALSE""", (empresa_id,))
    rows = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def guardar_recibo_despacho(empresa_id, d, quien_id):
    """Guarda un recibo timbrado. Regresa (id, nuevo). Si el UUID ya estaba, no lo duplica (pero sí lo
    vuelve a ligar a la persona por si antes no se encontró)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO nomina_recibos_despacho (empresa_id, usuario_id, numero_empleado, rfc, nombre, uuid, tipo,
                       periodo_inicio, periodo_fin, fecha_pago, neto, xml, nombre_archivo, origen, subido_por)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'xml',%s)
                   ON CONFLICT (empresa_id, uuid) WHERE uuid IS NOT NULL DO NOTHING RETURNING id""",
                (empresa_id, d.get("usuario_id"), d.get("numero_empleado"), d.get("rfc"), d.get("nombre"), d.get("uuid") or None,
                 d.get("tipo"), d.get("periodo_inicio") or None, d.get("periodo_fin") or None, d.get("fecha_pago") or None,
                 d.get("neto"), d.get("xml"), d.get("nombre_archivo"), quien_id))
    r = cur.fetchone()
    nuevo = bool(r)
    if r:
        rid = r["id"]
    else:
        cur.execute("SELECT id FROM nomina_recibos_despacho WHERE empresa_id = %s AND uuid = %s", (empresa_id, d.get("uuid")))
        rid = cur.fetchone()["id"]
        if d.get("usuario_id"):
            cur.execute("UPDATE nomina_recibos_despacho SET usuario_id = %s WHERE id = %s AND usuario_id IS NULL", (d["usuario_id"], rid))
    conn.commit()
    cur.close(); conn.close()
    return rid, nuevo


def poner_pdf_recibo_despacho(empresa_id, recibo_id, pdf, nombre):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE nomina_recibos_despacho SET pdf = %s, nombre_pdf = %s WHERE empresa_id = %s AND id = %s",
                (pdf, nombre, empresa_id, recibo_id))
    conn.commit()
    cur.close(); conn.close()


def listar_recibos_despacho(empresa_id, usuario_id=None, rfc=None, numero=None, inicio=None, fin=None, sin_persona=False):
    """Recibos (sin el XML/PDF). Con usuario_id: los ligados a esa persona y los que no se ligaron pero
    traen su RFC o su No. de empleado (si RH le corrigió el RFC después, ya le salen)."""
    where, vals = ["r.empresa_id = %s"], [empresa_id]
    if usuario_id is not None:
        cond, cv = ["r.usuario_id = %s"], [usuario_id]
        if rfc:
            cond.append("(r.usuario_id IS NULL AND UPPER(r.rfc) = %s)"); cv.append(str(rfc).strip().upper())
        if numero:
            cond.append("(r.usuario_id IS NULL AND r.numero_empleado = %s)"); cv.append(str(numero).strip())
        where.append("(" + " OR ".join(cond) + ")"); vals += cv
    if inicio:
        where.append("r.periodo_inicio >= %s"); vals.append(inicio)
    if fin:
        where.append("r.periodo_fin <= %s"); vals.append(fin)
    if sin_persona:
        where.append("r.usuario_id IS NULL")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"""SELECT {_COLS_RECIBO_DESP} FROM nomina_recibos_despacho r LEFT JOIN users u ON u.id = r.usuario_id
                    WHERE {' AND '.join(where)} ORDER BY r.periodo_inicio DESC NULLS LAST, r.nombre""", vals)
    rows = [_recibo_desp(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def periodos_recibos_despacho(empresa_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT periodo_inicio, periodo_fin, tipo, COUNT(*) AS recibos,
                          COUNT(*) FILTER (WHERE usuario_id IS NULL) AS sin_persona,
                          COUNT(*) FILTER (WHERE pdf IS NULL AND origen = 'xml') AS sin_pdf,
                          COUNT(*) FILTER (WHERE origen = 'manual') AS manuales, SUM(neto) AS total
                   FROM nomina_recibos_despacho WHERE empresa_id = %s
                   GROUP BY periodo_inicio, periodo_fin, tipo ORDER BY periodo_inicio DESC NULLS LAST LIMIT 60""", (empresa_id,))
    rows = []
    for r in cur.fetchall():
        d = _recibo_desp(r)
        d["total"] = float(r["total"] or 0)
        rows.append(d)
    cur.close(); conn.close()
    return rows


def obtener_recibo_despacho(empresa_id, recibo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM nomina_recibos_despacho WHERE empresa_id = %s AND id = %s", (empresa_id, recibo_id))
    r = cur.fetchone()
    cur.close(); conn.close()
    if not r:
        return None
    d = _recibo_desp(r)
    if d.get("pdf") is not None:
        d["pdf"] = bytes(d["pdf"])
    return d


def eliminar_recibo_despacho(empresa_id, recibo_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM nomina_recibos_despacho WHERE empresa_id = %s AND id = %s", (empresa_id, recibo_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def ligar_recibo_despacho(empresa_id, recibo_id, usuario_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE nomina_recibos_despacho SET usuario_id = %s WHERE empresa_id = %s AND id = %s",
                (usuario_id, empresa_id, recibo_id))
    ok = cur.rowcount > 0
    conn.commit()
    cur.close(); conn.close()
    return ok


def poner_neto_manual_despacho(empresa_id, numero, inicio, fin, neto, quien_id, usuario_id=None, nota=None):
    """Neto de nómina capturado a mano por RH para una quincena. neto=None lo quita."""
    numero = str(numero).strip()
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM nomina_recibos_despacho WHERE empresa_id = %s AND numero_empleado = %s AND periodo_inicio = %s AND origen = 'manual'",
                (empresa_id, numero, inicio))
    if neto is not None:
        cur.execute("""INSERT INTO nomina_recibos_despacho (empresa_id, usuario_id, numero_empleado, tipo, periodo_inicio, periodo_fin,
                           fecha_pago, neto, origen, nota, subido_por)
                       VALUES (%s,%s,%s,'Ordinaria',%s,%s,%s,%s,'manual',%s,%s)""",
                    (empresa_id, usuario_id, numero, inicio, fin, fin, round(float(neto), 2), nota, quien_id))
    conn.commit()
    cur.close(); conn.close()


def netos_despacho(empresa_id, inicio, fin):
    """{No. de empleado: neto depositado} de la quincena: recibos ordinarios del despacho dentro del periodo;
    si RH capturó el neto a mano, ese manda."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT COALESCE(NULLIF(TRIM(u.numero_empleado), ''), r.numero_empleado) AS numero, r.neto, r.origen
                   FROM nomina_recibos_despacho r LEFT JOIN users u ON u.id = r.usuario_id
                   WHERE r.empresa_id = %s AND r.periodo_inicio >= %s AND r.periodo_fin <= %s
                     AND COALESCE(r.tipo, 'Ordinaria') <> 'Extraordinaria'""", (empresa_id, inicio, fin))
    xml, manual = {}, {}
    for r in cur.fetchall():
        num = str(r["numero"] or "").strip().lstrip("0") or str(r["numero"] or "").strip()
        if not num:
            continue
        dest = manual if r["origen"] == "manual" else xml
        dest[num] = round(dest.get(num, 0) + float(r["neto"] or 0), 2)
    cur.close(); conn.close()
    xml.update(manual)
    return xml, set(manual)


def personal_despacho(empresa_id):
    """Personal de la empresa con los datos de RH que ahora viven en la app (sin maquila)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT u.id, u.nombre_completo, u.username, u.numero_empleado, u.puesto, u.departamento, u.rfc, u.curp, u.nss,
                          u.fecha_ingreso_ajustada AS fecha_ingreso, u.fecha_nacimiento, u.salario_diario, u.sueldo_quincenal,
                          u.activo, u.acceso_app, u.fecha_baja, u.datos_microsip_en, s.nombre AS sucursal_nombre
                   FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id
                   WHERE u.empresa_id = %s AND COALESCE(u.maquila, FALSE) = FALSE AND COALESCE(TRIM(u.numero_empleado), '') <> ''
                   ORDER BY u.nombre_completo""", (empresa_id,))
    rows = []
    for r in cur.fetchall():
        d = dict(r)
        for k in ("salario_diario", "sueldo_quincenal"):
            if d.get(k) is not None:
                d[k] = float(d[k])
        if d.get("datos_microsip_en") is not None and not isinstance(d["datos_microsip_en"], str):
            d["datos_microsip_en"] = d["datos_microsip_en"].isoformat()[:16]
        rows.append(d)
    cur.close(); conn.close()
    return rows


_CAMPOS_DATOS_RH = ("rfc", "curp", "nss", "puesto", "departamento", "fecha_ingreso_ajustada", "fecha_nacimiento",
                    "salario_diario", "sueldo_quincenal", "apellido_paterno", "apellido_materno", "nombres")


def actualizar_datos_rh(empresa_id, usuario_id, cambios: dict, de_microsip=False):
    cambios = {k: v for k, v in cambios.items() if k in _CAMPOS_DATOS_RH}
    if not cambios and not de_microsip:
        return
    sets = [f"{k} = %s" for k in cambios]
    if de_microsip:
        sets.append("datos_microsip_en = NOW()")
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(f"UPDATE users SET {', '.join(sets)} WHERE empresa_id = %s AND id = %s", (*cambios.values(), empresa_id, usuario_id))
    conn.commit()
    cur.close(); conn.close()
