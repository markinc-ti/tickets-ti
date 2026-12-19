"""Calendario del SGC (difusiones, capacitaciones y reuniones) dentro de Proyectos.

Cada actividad del SGC ES un proyecto (proyectos.tipo = 'sgc'):
  * Convocados  = participantes del proyecto (proyecto_participantes_usuarios),
                  con su asistencia (asistio) y, si firmó desde la app, su firma.
  * Dirigido a  = departamentos del proyecto (proyecto_participantes_departamentos).
  * Acuerdos    = tareas del proyecto con categoria = 'acuerdo' (responsable, fecha
                  compromiso; "cerrado" = tarea completada). Así salen en "Mis tareas".
  * Fecha/horas = inicio_plan / hora_inicio_plan / hora_entrega del proyecto.
  * Estatus     = Programada / Reprogramada → planificacion, Realizada → completado,
                  Cancelada → cancelado.
  * Lo demás (tipo de actividad, lugar, facilitador, temas, documentos, minuta,
    aviso, convocados sin usuario) va en proyectos.sgc_json.
  * Evidencias (lista, minuta, presentación, anexos) en proyecto_sgc_evidencias.

El catálogo de temas y documentos (MARK-…) es el del calendario MARK-EO-PLN-01;
cada empresa puede tener el suyo en empresas.sgc_catalogo_json.
"""
import base64
import io
import json
import re
import unicodedata
from datetime import date, datetime

import db

# ---------------------------------------------------------------------------
# Catálogo
# ---------------------------------------------------------------------------
_DPN = {'01': 'Gerente de CEDIS', '02': 'Líder de Compras', '10': 'Analista de Reportes y Garantías',
        '11': 'Técnico de Reparaciones', '12': 'Auxiliar Administrativo de Logística', '13': 'Chofer'}
_R14 = [f"{i:02d}" for i in range(1, 15)]

DOCS = {
    'MARK-DG-PLN-01': 'Filosofía organizacional', 'MARK-DG-PLN-01-A': 'Anexo confidencial de la filosofía organizacional',
    'MARK-DG-MAN-01': 'Declaración de alcance del SGC', 'MARK-DG-PR-01': 'Revisión por la dirección',
    'MARK-DG-PO-01': 'Valores institucionales', 'MARK-DG-PO-02': 'Política de calidad',
    'MARK-RH-ORG-01': 'Organigrama estructural', 'MARK-RH-ORG-02': 'Organigrama funcional general',
    'MARK-RH-ORG-03': 'Organigrama funcional · CEDIS', 'MARK-RH-MAN-03': 'Funciones, alcances y puestos · CEDIS',
    'MARK-RH-MAN-01': 'Manual corporativo de desarrollo y rutas de carrera', 'MARK-RH-PO-07': 'Evaluación de desempeño y 360°',
    'MARK-RH-FOR-01': 'Plan Individual de Desarrollo y Carrera (PIDC)', 'MARK-RH-FOR-02': 'Matriz de competencias',
    'MARK-RH-FOR-03': 'Promoción', 'MARK-RH-PO-01': 'Reglamento Interior de Trabajo', 'MARK-RH-PO-04': 'Código de ética y conducta',
    'MARK-RH-PO-05': 'Reglamento de asistencia, puntualidad, permisos y vacaciones',
    'MARK-RH-PO-06': 'Confidencialidad y manejo de información',
    'MARK-RH-PR-01': 'Protocolo de prevención y atención de discriminación, violencia, acoso y hostigamiento',
    'MARK-RH-FOR-11': 'Declaración de conflicto de interés', 'MARK-RH-FOR-04': 'Acta de Comisión Mixta',
    'MARK-RH-FOR-07': 'Practicantes', 'MARK-RH-PO-03': 'Política de medidas disciplinarias',
    'MARK-RH-FOR-08': 'Registro del proceso disciplinario', 'MARK-RH-FOR-09': 'Acta administrativa y constancia de hechos',
    'MARK-RH-MAN-02': 'Manual de imagen, vestimenta y presentación profesional',
    'MARK-RH-PO-02': 'Política de uso de celular corporativo', 'MARK-RH-FOR-05': 'Celular corporativo', 'MARK-RH-FOR-06': 'Uniforme y EPP',
    'MARK-EO-PR-01': 'Control de información documentada', 'MARK-EO-FOR-01': 'Solicitud de alta, cambio o baja de documentos',
    'MARK-EO-FOR-02': 'Minuta de reunión', 'MARK-EO-FOR-03': 'Lista de asistencia',
    'MARK-EO-CAT-01': 'Catálogo de codificación de documentos', 'MARK-EO-LST-01': 'Lista maestra de documentos',
    'MARK-EO-MAN-01': 'Manual de imagen gráfica de documentos', 'MARK-COM-MAN-01': 'Manual de Compras',
    'MARK-ALM-MAN-01': 'Manual de Almacén', 'MARK-LOG-MAN-01': 'Manual de Logística',
    'MARK-DG-PO-03': 'Lineamientos internos de seguridad y operación del CEDIS', 'MARK-DG-PR-02': 'Atención a emergencias del CEDIS',
    'MARK-DG-PR-03': 'Acceso de terceros al CEDIS', 'MARK-DG-FOR-01': 'Registro de recorrido',
    'MARK-DG-FOR-02': 'Registro de acceso de terceros', 'MARK-RH-MAT-01': 'Matriz de EPP por puesto · CEDIS',
    'MARK-ALM-DIAG-01': 'Layout del CEDIS', 'MARK-ALM-FOR-01': 'Lista de inspección previa al uso de equipo',
    'MARK-DG-MAT-01': 'Matriz de autorizaciones · CEDIS', 'MARK-EO-MAT-01': 'Matriz RACI',
    'MARK-EO-DIAG-01': 'Mapeo de procesos · Cadena de Abastecimiento', 'MARK-EO-MAT-02': 'Matriz de objetivos e indicadores',
    'MARK-COM-FOR-01': 'Solicitud de compra interna', 'MARK-COM-FOR-02': 'Vale de entrega de compras internas',
    'MARK-SIS-FOR-01': 'Solicitud de acceso a Microsip',
}
for _n in _R14:
    DOCS['MARK-RH-DP-' + _n] = 'Descripción de puesto · ' + _DPN.get(_n, 'CEDIS ' + _n)
    DOCS['MARK-RH-FOR-10-' + _n] = 'Cuestionario 360° · ' + _DPN.get(_n, 'DP-' + _n)

TEMAS = [
    {"id": "t1", "n": "1 · Rumbo de la empresa", "fase": 1,
     "docs": ['MARK-DG-PLN-01', 'MARK-DG-PLN-01-A', 'MARK-DG-MAN-01', 'MARK-DG-PR-01', 'MARK-DG-PO-01', 'MARK-DG-PO-02']},
    {"id": "t2", "n": "2 · Estructura y puestos", "fase": 1,
     "docs": ['MARK-RH-ORG-01', 'MARK-RH-ORG-02', 'MARK-RH-ORG-03', 'MARK-RH-MAN-03'] + ['MARK-RH-DP-' + n for n in _R14]},
    {"id": "t3", "n": "3 · Desarrollo de las personas", "fase": 1,
     "docs": ['MARK-RH-MAN-01', 'MARK-RH-PO-07', 'MARK-RH-FOR-01', 'MARK-RH-FOR-02', 'MARK-RH-FOR-03'] + ['MARK-RH-FOR-10-' + n for n in _R14]},
    {"id": "t4", "n": "4 · Reglas del trabajo", "fase": 1,
     "docs": ['MARK-RH-PO-01', 'MARK-RH-PO-05', 'MARK-RH-PO-04', 'MARK-RH-PO-06', 'MARK-RH-PR-01', 'MARK-RH-FOR-11', 'MARK-RH-FOR-04', 'MARK-RH-FOR-07']},
    {"id": "t5", "n": "5 · Conducta y medidas disciplinarias", "fase": 1, "docs": ['MARK-RH-PO-03', 'MARK-RH-FOR-08', 'MARK-RH-FOR-09']},
    {"id": "t6", "n": "6 · Imagen, equipo y herramientas", "fase": 1, "docs": ['MARK-RH-MAN-02', 'MARK-RH-FOR-06', 'MARK-RH-PO-02', 'MARK-RH-FOR-05']},
    {"id": "t7", "n": "7 · Control de documentos y reuniones", "fase": 1,
     "docs": ['MARK-EO-PR-01', 'MARK-EO-FOR-01', 'MARK-EO-FOR-02', 'MARK-EO-FOR-03', 'MARK-EO-CAT-01', 'MARK-EO-LST-01', 'MARK-EO-MAN-01']},
    {"id": "f1", "n": "Fase 2 · Manuales de área y levantamiento de procesos", "fase": 2,
     "docs": ['MARK-COM-MAN-01', 'MARK-ALM-MAN-01', 'MARK-LOG-MAN-01']},
    {"id": "f2", "n": "Fase 2 · Seguridad y operación del CEDIS", "fase": 2,
     "docs": ['MARK-DG-PO-03', 'MARK-DG-PR-02', 'MARK-DG-PR-03', 'MARK-DG-FOR-01', 'MARK-DG-FOR-02', 'MARK-RH-MAT-01', 'MARK-ALM-DIAG-01', 'MARK-ALM-FOR-01']},
    {"id": "f3", "n": "Fase 2 · Procesos, autorizaciones e indicadores", "fase": 2,
     "docs": ['MARK-DG-MAT-01', 'MARK-EO-MAT-01', 'MARK-EO-DIAG-01', 'MARK-EO-MAT-02', 'MARK-COM-FOR-01', 'MARK-COM-FOR-02', 'MARK-SIS-FOR-01']},
]

CATALOGO_MARK = {
    "folio": "MARK-EO-PLN-01",
    "titulo": "Calendario de difusiones, capacitaciones y reuniones del SGC",
    "norma": "ISO 9001:2026 · 7.2 Competencia · 7.3 Toma de conciencia · 7.4 Comunicación · 7.5 Información documentada · 9.3 Revisión por la dirección",
    "correo": "mejora_continua@markinc.com.mx",
    "tipos": {"dif": "Difusión", "cap": "Capacitación", "reu": "Reunión", "avi": "Aviso o comunicado"},
    "estatus": ["Programada", "Realizada", "Reprogramada", "Cancelada"],
    # Grupos que se pueden elegir en "Dirigido a" además de los departamentos.
    "grupos": {"Todo el CEDIS": ["Almacén", "Compras", "Logística", "Reportes y Garantías"],
               "Líderes del CEDIS": ["Almacén", "Compras", "Logística", "Reportes y Garantías"],
               "Toda la organización": []},
    # Áreas que se siguen en "Avance de temas por área".
    "areas_avance": ["Almacén", "Compras", "Logística"],
    "firman": ["Levy Iván Arredondo Macías", "María Luisa Lima Diego", "Marcelino Cuaya Flores", "Melissa Cuaya"],
    # Captura rápida (como la página de Mejora Continua, dic 2026)
    "lugares": ["Sala de Juntas Corporativo", "Sala de Juntas Centro de Distribución", "Sala de Conferencias"],
    "fac_extra": ["Melissa Cuaya Ocelotl", "Marcelino Cuaya Flores", "Jacqueline Cuaya Ocelotl", "Cristian Marcelino Cuaya Ocelotl"],
    "emite": ["Dirección General", "Gerencia Comercial", "Recursos Humanos", "Efectividad Organizacional", "Finanzas", "Sistemas", "Ventas",
              "Marketing", "Compras", "Almacén", "Logística", "Reportes y Garantías", "Depósitos dentales", "Laboratorio"],
    # Personas externas que se convocan seguido (no tienen usuario en tickets-ti)
    "externos": [{"nombre": "Dr. Walter Bermúdez", "area": "Consultoría", "puesto": "Consultor externo del SGC"}],
    # Orden de las áreas en "Avance de temas por área" (se muestran las que tienen personal)
    "areas_orden": ["Almacén", "Compras", "Logística", "Reportes y Garantías", "Recursos Humanos", "Dirección General",
                    "Efectividad Organizacional", "Sistemas", "Finanzas", "Ventas", "Depósitos dentales"],
    "area_de": {"Levy Iván Arredondo Macías": "Efectividad Organizacional", "María Luisa Lima Diego": "Recursos Humanos",
                "Marcelino Cuaya Flores": "Dirección General"},
    "evidencias": [{"k": "lista", "n": "Lista de asistencia", "code": "MARK-EO-FOR-03", "l": "L"},
                   {"k": "minuta", "n": "Minuta de reunión", "code": "MARK-EO-FOR-02", "l": "M"},
                   {"k": "pres", "n": "Presentación", "code": "", "l": "P"},
                   {"k": "aviso", "n": "Aviso o comunicado enviado", "code": "PDF o PNG", "l": "A"}],
    "temas": TEMAS,
    "docs": DOCS,
}

TIPOS_VALIDOS = ("dif", "cap", "reu", "avi")
CLAVES_EV = ("lista", "minuta", "pres", "aviso")
PLAZOS = ("", "fin", "desde")   # acuerdo: fecha | "Al terminar la <tipo>" | "A partir de esta <tipo>" (permanente)


def necesita(a, k):
    """¿La actividad pide esta evidencia? Aviso: solo el aviso enviado. Reunión: la presentación es opcional."""
    if k in (a.get("ev_na") or []):
        return False
    if a.get("tipo") == "avi":
        return k == "aviso"
    if k == "aviso":
        return False
    return not (k == "pres" and a.get("tipo") == "reu")


def faltantes(a):
    if a.get("estatus") != "Realizada":
        return []
    tiene = {e["clave"] for e in a.get("evidencias") or []}
    return [k for k in CLAVES_EV if necesita(a, k) and k not in tiene]


def cerrada(a):
    """Cancelada, o Realizada con toda su evidencia: ya no se modifica (solo se sube lo que falte)."""
    return bool(a) and (a.get("estatus") == "Cancelada" or (a.get("estatus") == "Realizada" and not faltantes(a)))


def cuenta_avance(a):
    """¿Cuenta como difusión de sus temas (avance por área y por persona)? Los avisos nunca; las reuniones solo si se marca."""
    if a.get("tipo") == "avi":
        return False
    v = a.get("cuentaAvance")
    return v if isinstance(v, bool) else a.get("tipo") != "reu"
ESTATUS_VALIDOS = ("Programada", "Realizada", "Reprogramada", "Cancelada")
ESTADO_PROYECTO = {"Programada": "planificacion", "Reprogramada": "planificacion", "Realizada": "completado", "Cancelada": "cancelado"}
MAX_EVIDENCIA = 15 * 1024 * 1024
MIME_OK = {"application/pdf", "image/png", "image/jpeg", "image/webp"}


def catalogo(empresa_id):
    """El de la empresa (si lo configuró) o el de Mark Inc."""
    try:
        conn = db.get_connection()
        cur = conn.cursor()
        cur.execute("SELECT sgc_catalogo_json FROM empresas WHERE id = %s", (empresa_id,))
        row = cur.fetchone()
        cur.close(); conn.close()
        if row and row.get("sgc_catalogo_json"):
            propio = json.loads(row["sgc_catalogo_json"])
            return {**CATALOGO_MARK, **propio}
    except Exception:
        pass
    return CATALOGO_MARK


def _norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _ahora():
    return db.ahora().isoformat(timespec="seconds")


def _json(v, defecto):
    try:
        return json.loads(v) if v else defecto
    except Exception:
        return defecto


# ---------------------------------------------------------------------------
# Personal (usuarios de tickets-ti, con o sin acceso a la app)
# ---------------------------------------------------------------------------
def personal(empresa_id):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT id, nombre_completo AS nombre, COALESCE(departamento, '') AS area, COALESCE(puesto, '') AS puesto,
                          COALESCE(acceso_app, TRUE) AS acceso_app, rol
                   FROM users WHERE empresa_id = %s AND activo = TRUE AND rol IS DISTINCT FROM 'estudiante'
                     AND rol IS DISTINCT FROM 'master' ORDER BY nombre_completo""", (empresa_id,))
    gente = [dict(r) for r in cur.fetchall()]
    cur.execute("SELECT nombre FROM departamentos WHERE empresa_id = %s AND activo = TRUE ORDER BY nombre", (empresa_id,))
    deptos = [r["nombre"] for r in cur.fetchall()]
    cur.close(); conn.close()
    areas = sorted(set(deptos) | {g["area"] for g in gente if g["area"]}, key=_norm)
    return {"personas": gente, "areas": areas}


def actualizar_persona(empresa_id, usuario_id, area=None, puesto=None):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE users SET departamento = COALESCE(%s, departamento), puesto = COALESCE(%s, puesto) WHERE id = %s AND empresa_id = %s",
                (area, puesto, usuario_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------
def _cargar(cur, proyectos):
    """Arma la actividad (lo que dibujan la web y la app) a partir de los proyectos tipo 'sgc'."""
    if not proyectos:
        return []
    ids = tuple(p["id"] for p in proyectos)
    cur.execute("""SELECT pu.proyecto_id, u.id AS usuario_id, u.nombre_completo, u.departamento, u.puesto, u.activo,
                          COALESCE(pu.asistio, TRUE) AS asistio, pu.asistencia_firmada_en,
                          (pu.asistencia_firma IS NOT NULL) AS firmado, pu.respuesta
                   FROM proyecto_participantes_usuarios pu JOIN users u ON u.id = pu.usuario_id
                   WHERE pu.proyecto_id IN %s ORDER BY u.departamento NULLS LAST, u.nombre_completo""", (ids,))
    personas = {}
    for r in cur.fetchall():
        personas.setdefault(r["proyecto_id"], []).append(
            {"usuario_id": r["usuario_id"], "nombre": r["nombre_completo"], "area": r["departamento"] or "",
             "puesto": r["puesto"] or "", "asistio": bool(r["asistio"]), "firmado": bool(r["firmado"]),
             "firmado_en": r["asistencia_firmada_en"], "respuesta": r["respuesta"]})
    cur.execute("SELECT proyecto_id, departamento FROM proyecto_participantes_departamentos WHERE proyecto_id IN %s ORDER BY id", (ids,))
    areas = {}
    for r in cur.fetchall():
        areas.setdefault(r["proyecto_id"], []).append(r["departamento"])
    cur.execute("""SELECT t.id, t.proyecto_id, t.descripcion, t.estado, t.fecha_limite, t.completada_en, t.responsable_texto,
                          t.plazo_sgc
                   FROM proyecto_tareas t WHERE t.proyecto_id IN %s AND t.categoria = 'acuerdo' ORDER BY t.id""", (ids,))
    acuerdos = {}
    tids = []
    for r in cur.fetchall():
        tids.append(r["id"])
        acuerdos.setdefault(r["proyecto_id"], []).append(
            {"tarea_id": r["id"], "acuerdo": r["descripcion"], "fecha": (r["fecha_limite"] or "")[:10],
             "cerrado": (r["completada_en"] or "")[:10] if r["estado"] == "completada" else "",
             "resp_texto": r["responsable_texto"] or "", "resp_ids": [], "resp_nombres": [], "plazo": r.get("plazo_sgc") or ""})
    if tids:
        cur.execute("""SELECT tu.tarea_id, u.id, u.nombre_completo FROM proyecto_tarea_usuarios tu
                       JOIN users u ON u.id = tu.usuario_id WHERE tu.tarea_id IN %s""", (tuple(tids),))
        por_t = {}
        for r in cur.fetchall():
            por_t.setdefault(r["tarea_id"], []).append(r)
        for lista in acuerdos.values():
            for a in lista:
                for r in por_t.get(a["tarea_id"], []):
                    a["resp_ids"].append(r["id"])
                    a["resp_nombres"].append(r["nombre_completo"])
    cur.execute("""SELECT id, proyecto_id, clave, nombre, tipo_mime, link, tamano, creado_en
                   FROM proyecto_sgc_evidencias WHERE proyecto_id IN %s ORDER BY id""", (ids,))
    evid = {}
    for r in cur.fetchall():
        evid.setdefault(r["proyecto_id"], []).append(
            {"id": r["id"], "clave": r["clave"], "nombre": r["nombre"], "tipo": r["tipo_mime"], "link": r["link"],
             "tamano": r["tamano"], "fecha": (r["creado_en"] or "")[:10]})
    out = []
    for p in proyectos:
        s = _json(p.get("sgc_json"), {})
        out.append({
            "id": p["id"], "titulo": p["nombre"], "estado_proyecto": p["estado"],
            "tipo": s.get("tipo") or "reu", "estatus": s.get("estatus") or "Programada",
            "fecha": p.get("inicio_plan") or "", "hi": p.get("hora_inicio_plan") or "", "hf": p.get("hora_entrega") or "",
            "lugar": s.get("lugar") or "", "fac": s.get("fac") or "",
            "areas": areas.get(p["id"], []), "personas": personas.get(p["id"], []),
            "externos": s.get("externos") or [], "conv": s.get("conv") or "", "asis": s.get("asis") or "",
            "temas": s.get("temas") or [], "docsSel": s.get("docsSel") or [], "docsExtra": s.get("docsExtra") or "",
            "notas": p.get("descripcion") or "", "minuta": s.get("minuta") or {}, "aviso": s.get("aviso"),
            "avisoEdit": bool(s.get("avisoEdit")), "ev_na": s.get("ev_na") or [],
            "acuerdos": acuerdos.get(p["id"], []), "evidencias": evid.get(p["id"], []),
            "creado_por_id": p.get("creado_por_id"), "creado_por_nombre": p.get("creado_por_nombre"),
            "creado": p.get("creado_en"), "actualizado": p.get("actualizado_en"), "origen": s.get("origen"),
            "cuentaAvance": s.get("cuentaAvance"), "emite": s.get("emite") or "",
        })
    for a in out:
        a["faltan"] = faltantes(a)
        a["cerrada"] = cerrada(a)
        a["cuenta"] = cuenta_avance(a)
    return out


def listar(empresa_id, usuario_id=None):
    """usuario_id: solo donde está convocado o que creó (para quien no administra proyectos)."""
    conn = db.get_connection()
    cur = conn.cursor()
    q = """SELECT p.*, c.nombre_completo AS creado_por_nombre FROM proyectos p JOIN users c ON c.id = p.creado_por_id
           WHERE p.empresa_id = %s AND p.tipo = 'sgc'"""
    par = [empresa_id]
    if usuario_id:
        q += " AND (p.creado_por_id = %s OR p.id IN (SELECT proyecto_id FROM proyecto_participantes_usuarios WHERE usuario_id = %s))"
        par += [usuario_id, usuario_id]
    cur.execute(q + " ORDER BY p.inicio_plan NULLS LAST, p.hora_inicio_plan", par)
    r = _cargar(cur, [dict(x) for x in cur.fetchall()])
    cur.close(); conn.close()
    return r


def obtener(empresa_id, actividad_id):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT p.*, c.nombre_completo AS creado_por_nombre FROM proyectos p JOIN users c ON c.id = p.creado_por_id
                   WHERE p.empresa_id = %s AND p.id = %s AND p.tipo = 'sgc'""", (empresa_id, actividad_id))
    row = cur.fetchone()
    r = _cargar(cur, [dict(row)]) if row else []
    cur.close(); conn.close()
    return r[0] if r else None


# ---------------------------------------------------------------------------
# Guardar
# ---------------------------------------------------------------------------
_RE_F = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_H = re.compile(r"^\d{2}:\d{2}$")


def _limpia(datos):
    d = dict(datos or {})
    tit = str(d.get("titulo") or "").strip()[:160]
    if not tit:
        raise ValueError("Escribe el nombre de la actividad.")
    tipo = d.get("tipo") if d.get("tipo") in TIPOS_VALIDOS else "reu"
    est = d.get("estatus") if d.get("estatus") in ESTATUS_VALIDOS else "Programada"
    fecha = str(d.get("fecha") or "").strip()
    if fecha and not _RE_F.match(fecha):
        raise ValueError("La fecha no es válida.")
    if not fecha and est != "Cancelada":
        raise ValueError("Indica la fecha de la actividad.")
    hi, hf = str(d.get("hi") or "").strip(), str(d.get("hf") or "").strip()
    for h in (hi, hf):
        if h and not _RE_H.match(h):
            raise ValueError("La hora no es válida.")
    if hi and hf and hf < hi:
        raise ValueError("La hora de término es anterior a la de inicio.")
    return d, tit, tipo, est, fecha, hi, hf


def guardar(empresa_id, usuario_id, actividad_id, datos, forzar=False):
    """Crea o actualiza. Regresa (id, convocados_nuevos, estatus_anterior)."""
    d, tit, tipo, est, fecha, hi, hf = _limpia(datos)
    if actividad_id and not forzar:
        actual = obtener(empresa_id, actividad_id)
        if actual and actual.get("cerrada"):
            raise ValueError("Esta actividad ya está cerrada (" + actual["estatus"].lower() + "): ya no se puede modificar. "
                             "Solo se puede subir la evidencia que falte.")
    if tipo == "avi":
        hi, hf = "", ""
        d["lugar"] = ""
    conn = db.get_connection()
    cur = conn.cursor()
    now = _ahora()
    try:
        anterior = None
        if actividad_id:
            cur.execute("SELECT * FROM proyectos WHERE id = %s AND empresa_id = %s AND tipo = 'sgc'", (actividad_id, empresa_id))
            row = cur.fetchone()
            if not row:
                raise LookupError("La actividad ya no existe.")
            anterior = _json(row["sgc_json"], {})
        s = dict(anterior or {})
        s.update({
            "tipo": tipo, "estatus": est, "lugar": str(d.get("lugar") or "").strip()[:120], "fac": str(d.get("fac") or "").strip()[:200],
            "temas": [str(x) for x in (d.get("temas") or [])][:20], "docsSel": [str(x) for x in (d.get("docsSel") or [])][:200],
            "docsExtra": str(d.get("docsExtra") or "").strip()[:2000],
            "externos": [{"nombre": str(x.get("nombre") or "").strip()[:120], "area": str(x.get("area") or "")[:80],
                          "puesto": str(x.get("puesto") or "")[:100], "asistio": bool(x.get("asistio", True))}
                         for x in (d.get("externos") or []) if str(x.get("nombre") or "").strip()][:200],
            "conv": str(d.get("conv") or ""), "asis": str(d.get("asis") or ""),
            "emite": str(d.get("emite") or "").strip()[:80] if tipo == "avi" else "",
            "minuta": d.get("minuta") if isinstance(d.get("minuta"), dict) else (s.get("minuta") or {}),
            "aviso": d.get("aviso") if isinstance(d.get("aviso"), dict) else s.get("aviso"),
            "avisoEdit": bool(d.get("avisoEdit")), "ev_na": [x for x in (d.get("ev_na") or []) if x in CLAVES_EV],
            "cuentaAvance": (False if tipo == "avi" else bool(d["cuentaAvance"])) if isinstance(d.get("cuentaAvance"), bool) else s.get("cuentaAvance"),
        })
        if d.get("origen"):
            s["origen"] = d["origen"]
        estado = ESTADO_PROYECTO[est]
        completado = (fecha + "T" + (hf or hi or "12:00") + ":00") if est == "Realizada" and fecha else None
        notas = str(d.get("notas") or "").strip()[:3000]
        sj = json.dumps(s, ensure_ascii=False)
        if actividad_id:
            cur.execute("""UPDATE proyectos SET nombre = %s, descripcion = %s, estado = %s, inicio_plan = %s, hora_inicio_plan = %s,
                                  hora_entrega = %s, fecha_estimada = %s, fecha_completado = %s, sgc_json = %s, actualizado_en = %s
                           WHERE id = %s""",
                        (tit, notas, estado, fecha or None, hi or None, hf or None, fecha or None, completado, sj, now, actividad_id))
            pid = actividad_id
        else:
            cur.execute("""INSERT INTO proyectos (empresa_id, nombre, descripcion, estado, fecha_estimada, creado_por_id, creado_en,
                                                  actualizado_en, inicio_plan, hora_inicio_plan, hora_entrega, fecha_completado, tipo, sgc_json)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'sgc',%s) RETURNING id""",
                        (empresa_id, tit, notas, estado, fecha or None, usuario_id, now, now, fecha or None, hi or None, hf or None,
                         completado, sj))
            pid = cur.fetchone()["id"]

        # Dirigido a (departamentos / grupos)
        areas = [str(a).strip()[:80] for a in (d.get("areas") or []) if str(a).strip()]
        cur.execute("DELETE FROM proyecto_participantes_departamentos WHERE proyecto_id = %s", (pid,))
        for a in dict.fromkeys(areas):
            cur.execute("INSERT INTO proyecto_participantes_departamentos (proyecto_id, departamento) VALUES (%s, %s) ON CONFLICT DO NOTHING", (pid, a))

        # Convocados y asistencia
        cur.execute("SELECT usuario_id FROM proyecto_participantes_usuarios WHERE proyecto_id = %s", (pid,))
        antes = {r["usuario_id"] for r in cur.fetchall()}
        cur.execute("SELECT id FROM users WHERE empresa_id = %s", (empresa_id,))
        validos = {r["id"] for r in cur.fetchall()}
        nuevos_map = {}
        for x in d.get("personas") or []:
            try:
                uid = int(x.get("usuario_id"))
            except (TypeError, ValueError):
                continue
            if uid in validos:
                nuevos_map[uid] = bool(x.get("asistio", True))
        quitar = antes - set(nuevos_map)
        if quitar:
            cur.execute("DELETE FROM proyecto_participantes_usuarios WHERE proyecto_id = %s AND usuario_id IN %s", (pid, tuple(quitar)))
        for uid, asis in nuevos_map.items():
            cur.execute("""INSERT INTO proyecto_participantes_usuarios (proyecto_id, usuario_id, asistio) VALUES (%s, %s, %s)
                           ON CONFLICT (proyecto_id, usuario_id) DO UPDATE SET asistio = EXCLUDED.asistio""", (pid, uid, asis))

        # Acuerdos = tareas 'acuerdo'
        if "acuerdos" in d:
            cur.execute("SELECT id FROM proyecto_tareas WHERE proyecto_id = %s AND categoria = 'acuerdo'", (pid,))
            existentes = {r["id"] for r in cur.fetchall()}
            vistos = set()
            for a in d.get("acuerdos") or []:
                texto = str(a.get("acuerdo") or "").strip()[:500]
                if not texto:
                    continue
                plazo = a.get("plazo") if a.get("plazo") in PLAZOS else ""
                f = str(a.get("fecha") or "")[:10]
                f = f if _RE_F.match(f) and not plazo else None
                cerr = str(a.get("cerrado") or "")[:10]
                cerr = cerr if _RE_F.match(cerr) and plazo != "desde" else None
                rids = []
                for v in a.get("resp_ids") or []:
                    try:
                        if int(v) in validos:
                            rids.append(int(v))
                    except (TypeError, ValueError):
                        pass
                rtxt = str(a.get("resp_texto") or "").strip()[:160]
                est_t = "completada" if cerr else "pendiente"
                tid = a.get("tarea_id")
                if tid in existentes:
                    cur.execute("""UPDATE proyecto_tareas SET descripcion = %s, fecha_limite = %s, responsable_texto = %s, estado = %s,
                                          completada_en = %s, usuario_id = %s, actualizado_en = %s, plazo_sgc = %s WHERE id = %s""",
                                (texto, f if plazo != "fin" else (fecha or None), rtxt or None, est_t, (cerr + "T12:00:00") if cerr else None,
                                 rids[0] if rids else None, now, plazo or None, tid))
                else:
                    cur.execute("""INSERT INTO proyecto_tareas (proyecto_id, usuario_id, descripcion, estado, fecha_limite, creado_en,
                                          actualizado_en, categoria, responsable_texto, completada_en, plazo_sgc)
                                   VALUES (%s,%s,%s,%s,%s,%s,%s,'acuerdo',%s,%s,%s) RETURNING id""",
                                (pid, rids[0] if rids else None, texto, est_t, f if plazo != "fin" else (fecha or None), now, now, rtxt or None,
                                 (cerr + "T12:00:00") if cerr else None, plazo or None))
                    tid = cur.fetchone()["id"]
                vistos.add(tid)
                cur.execute("DELETE FROM proyecto_tarea_usuarios WHERE tarea_id = %s", (tid,))
                for uid in dict.fromkeys(rids):
                    cur.execute("INSERT INTO proyecto_tarea_usuarios (tarea_id, usuario_id) VALUES (%s, %s) ON CONFLICT DO NOTHING", (tid, uid))
            sobran = existentes - vistos
            if sobran:
                cur.execute("DELETE FROM proyecto_tareas WHERE id IN %s", (tuple(sobran),))
        conn.commit()
    except Exception:
        conn.rollback()
        cur.close(); conn.close()
        raise
    cur.close(); conn.close()
    return pid, sorted(set(nuevos_map) - antes), (anterior or {}).get("estatus")


def eliminar(empresa_id, actividad_id):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM proyectos WHERE id = %s AND empresa_id = %s AND tipo = 'sgc'", (actividad_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


def cerrar_acuerdo(empresa_id, tarea_id, fecha=None):
    conn = db.get_connection()
    cur = conn.cursor()
    f = fecha or db.ahora().date().isoformat()
    cur.execute("""UPDATE proyecto_tareas t SET estado = 'completada', completada_en = %s, actualizado_en = %s
                   FROM proyectos p WHERE t.id = %s AND p.id = t.proyecto_id AND p.empresa_id = %s AND t.categoria = 'acuerdo'""",
                (f + "T12:00:00", _ahora(), tarea_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


# ---------------------------------------------------------------------------
# Asistencia firmada desde la app
# ---------------------------------------------------------------------------
def responder(actividad_id, usuario_id, respuesta):
    """El convocado dice si asistirá (antes de la actividad)."""
    if respuesta not in ("asistire", "no_asistire"):
        raise ValueError("Respuesta inválida.")
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE proyecto_participantes_usuarios SET respuesta = %s WHERE proyecto_id = %s AND usuario_id = %s",
                (respuesta, actividad_id, usuario_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


def firmar_asistencia(actividad_id, usuario_id, firma_base64, marcado_por=None):
    if not firma_base64 or len(firma_base64) > 700_000:
        raise ValueError("La firma no es válida.")
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("""UPDATE proyecto_participantes_usuarios SET asistio = TRUE, asistencia_firma = %s, asistencia_firmada_en = %s,
                          asistencia_marcada_por = %s WHERE proyecto_id = %s AND usuario_id = %s""",
                (firma_base64, _ahora(), marcado_por or usuario_id, actividad_id, usuario_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


def _firmas(cur, actividad_id):
    cur.execute("SELECT usuario_id, asistencia_firma FROM proyecto_participantes_usuarios WHERE proyecto_id = %s AND asistencia_firma IS NOT NULL",
                (actividad_id,))
    out = {}
    for r in cur.fetchall():
        try:
            out[r["usuario_id"]] = base64.b64decode(r["asistencia_firma"].split(",", 1)[-1])
        except Exception:
            pass
    return out


# ---------------------------------------------------------------------------
# Evidencias
# ---------------------------------------------------------------------------
def agregar_evidencia(actividad_id, usuario_id, clave, nombre, archivo_base64=None, tipo_mime=None, link=None):
    if clave not in CLAVES_EV + ("otros",):
        raise ValueError("Tipo de evidencia inválido.")
    datos, tam = None, None
    if link:
        link = str(link).strip()
        if not re.match(r"^https://\S+$", link, re.I):
            raise ValueError("El enlace debe empezar con https://")
        nombre = nombre or link.replace("https://", "")[:60]
    else:
        if not archivo_base64:
            raise ValueError("Falta el archivo.")
        crudo = archivo_base64.split(",", 1)[-1]
        try:
            bytes_ = base64.b64decode(crudo)
        except Exception:
            raise ValueError("El archivo no es válido.")
        if len(bytes_) > MAX_EVIDENCIA:
            raise ValueError("El archivo pasa de 15 MB.")
        tipo_mime = (tipo_mime or "").lower()
        if tipo_mime not in MIME_OK:
            raise ValueError("Formato no admitido: usa PDF o imagen (PNG, JPG, WEBP).")
        datos, tam = crudo, len(bytes_)
    conn = db.get_connection()
    cur = conn.cursor()
    if clave != "otros":
        cur.execute("DELETE FROM proyecto_sgc_evidencias WHERE proyecto_id = %s AND clave = %s", (actividad_id, clave))
    cur.execute("""INSERT INTO proyecto_sgc_evidencias (proyecto_id, clave, nombre, tipo_mime, archivo_base64, link, tamano, subido_por_id, creado_en)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (actividad_id, clave, (nombre or "archivo")[:160], tipo_mime, datos, link, tam, usuario_id, _ahora()))
    eid = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return eid


def quitar_evidencia(actividad_id, evidencia_id):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM proyecto_sgc_evidencias WHERE id = %s AND proyecto_id = %s", (evidencia_id, actividad_id))
    conn.commit()
    cur.close(); conn.close()


def obtener_evidencia(actividad_id, evidencia_id):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM proyecto_sgc_evidencias WHERE id = %s AND proyecto_id = %s", (evidencia_id, actividad_id))
    row = cur.fetchone()
    cur.close(); conn.close()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Minuta con IA
# ---------------------------------------------------------------------------
def minuta_ia(empresa_id, act, desarrollo):
    import ia
    cat = catalogo(empresa_id)
    tipo = cat["tipos"].get(act.get("tipo"), "Reunión")
    temas = [t["n"] for t in cat["temas"] if t["id"] in (act.get("temas") or [])]
    docs = [c + " " + cat["docs"].get(c, "") for c in act.get("docsSel") or []]
    conv = [p["nombre"] + " (" + (p.get("puesto") or p.get("area") or "") + ")" for p in act.get("personas") or []]
    conv += [x["nombre"] for x in act.get("externos") or []]
    prompt = f"""Eres el responsable del Sistema de Gestión de la Calidad (SGC). Redacta el contenido de la minuta (formato MARK-EO-FOR-02) de esta actividad, en español de México, breve, clara y con palabras sencillas.
Reglas: usa solo la información que se da aquí; no inventes datos, cifras ni fechas. Cita los documentos con su código y nombre. La primera vez que uses una sigla escribe su significado. Usa redacción neutra. Responsables de acuerdos: solo personas de las listas de facilitadores o convocados, o el puesto o área; si no está claro, deja "". Fecha compromiso solo si se menciona (AAAA-MM-DD); si no, "".
Datos:
- Tipo: {tipo}
- Actividad: {act.get('titulo')}
- Fecha: {act.get('fecha') or 'sin fecha'} · Lugar: {act.get('lugar')}
- Facilitadores: {act.get('fac')}
- Dirigido a: {', '.join(act.get('areas') or [])}
- Temas: {'; '.join(temas) or 'ninguno'}
- Documentos relacionados: {'; '.join(docs) or 'ninguno'}
- Documentos extras o no controlados: {act.get('docsExtra') or 'ninguno'}
- Convocados: {'; '.join(conv) or 'sin lista'}
Desarrollo escrito por quien organiza (entre marcas):
<<<
{str(desarrollo)[:7000]}
>>>
Devuelve solo un objeto JSON con esta forma:
{{"objetivo":"una o dos oraciones que empiecen con un verbo en infinitivo","orden":[{{"tema":"...","presenta":"nombre de quien expone"}}],"puntos":["desarrollo de cada tema del orden del día, en el mismo orden, 2 a 4 oraciones cada uno"],"acuerdos":[{{"acuerdo":"acción concreta","responsable":"...","fecha":""}}]}}"""
    r = ia._pedir_json_a_claude([{"type": "text", "text": prompt}], empresa_id=empresa_id, tipo_consumo="minuta_sgc")
    return {
        "objetivo": str(r.get("objetivo") or ""),
        "orden": [{"tema": str(o.get("tema") or ""), "presenta": str(o.get("presenta") or "")} for o in (r.get("orden") or []) if isinstance(o, dict)],
        "puntos": [str(p or "") for p in (r.get("puntos") or [])],
        "acuerdos": [{"acuerdo": str(a.get("acuerdo") or ""), "resp_texto": str(a.get("responsable") or ""),
                      "fecha": a.get("fecha") if _RE_F.match(str(a.get("fecha") or "")) else ""}
                     for a in (r.get("acuerdos") or []) if isinstance(a, dict)],
    }


# ---------------------------------------------------------------------------
# Word: lista de asistencia (MARK-EO-FOR-03) y minuta (MARK-EO-FOR-02)
# ---------------------------------------------------------------------------
def _fmt(f):
    if not f:
        return "___ / ___ / ___"
    try:
        return date.fromisoformat(str(f)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(f)


def _hora(a):
    return (a.get("hi") or "") + ((" – " + a["hf"]) if a.get("hf") else "")


def _doc_base(codigo, titulo, logo):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, Cm, RGBColor
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(1.8)
    sec.top_margin = sec.bottom_margin = Cm(1.5)
    st = doc.styles["Normal"]
    st.font.name = "Arial"
    st.font.size = Pt(10)
    t = doc.add_table(rows=1, cols=3)
    t.style = "Table Grid"
    c0, c1, c2 = t.rows[0].cells
    if logo:
        try:
            c0.paragraphs[0].add_run().add_picture(io.BytesIO(logo), width=Cm(4))
        except Exception:
            c0.text = "Mark Inc"
    else:
        c0.text = "Mark Inc"
    p = c1.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(titulo.upper())
    r.bold = True
    r.font.size = Pt(13)
    p2 = c2.paragraphs[0]
    p2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r2 = p2.add_run(codigo + "\nVersión 00")
    r2.bold = True
    r2.font.color.rgb = RGBColor(0xD8, 0x19, 0x2F)
    doc.add_paragraph()
    return doc


def _celda_titulo(celda, texto):
    from docx.shared import RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    celda.text = ""
    r = celda.paragraphs[0].add_run(texto)
    r.bold = True
    r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    tcPr = celda._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), "3A3F44")
    tcPr.append(shd)


def _tabla(doc, encabezados, filas, anchos=None):
    from docx.shared import Cm
    t = doc.add_table(rows=1, cols=len(encabezados))
    t.style = "Table Grid"
    for i, h in enumerate(encabezados):
        _celda_titulo(t.rows[0].cells[i], h)
    for f in filas:
        cs = t.add_row().cells
        for i, v in enumerate(f):
            cs[i].text = "" if v is None else str(v)
    _anchos(t, anchos)
    return t


def _anchos(t, anchos):
    from docx.shared import Cm
    if not anchos:
        return
    t.autofit = False
    for i, w in enumerate(anchos):
        t.columns[i].width = Cm(w)
    for row in t.rows:
        for i, w in enumerate(anchos):
            row.cells[i].width = Cm(w)


def _datos_generales(doc, a, cat, extra=None):
    tipo = cat["tipos"].get(a.get("tipo"), "Reunión")
    filas = [("Actividad", a.get("titulo") or ""), ("Tipo", tipo), ("Fecha", _fmt(a.get("fecha"))), ("Horario", _hora(a) or "—"),
             ("Lugar", a.get("lugar") or "—"), ("Facilitador(es)", a.get("fac") or "—"), ("Dirigido a", ", ".join(a.get("areas") or []) or "—")]
    for f in extra or []:
        filas.append(f)
    t = doc.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for k, v in filas:
        cs = t.add_row().cells
        _celda_titulo(cs[0], k)
        cs[1].text = v
    _anchos(t, [4.2, 13.5])
    doc.add_paragraph()


def docx_lista(empresa_id, a, logo=None):
    from docx.shared import Cm
    cat = catalogo(empresa_id)
    doc = _doc_base("MARK-EO-FOR-03", "Lista de asistencia", logo)
    _datos_generales(doc, a, cat)
    conn = db.get_connection()
    cur = conn.cursor()
    firmas = _firmas(cur, a["id"])
    cur.close(); conn.close()
    gente = sorted([{**p, "_uid": p["usuario_id"]} for p in a.get("personas") or []] +
                   [{**x, "_uid": None} for x in a.get("externos") or []],
                   key=lambda p: (p.get("area") or "", p.get("nombre") or ""))
    t = _tabla(doc, ["No.", "Nombre", "Puesto", "Área", "Firma"], [])
    for i, p in enumerate(gente, 1):
        cs = t.add_row().cells
        cs[0].text, cs[1].text = str(i), p.get("nombre") or ""
        cs[2].text, cs[3].text = (p.get("puesto") or "").split(" · ")[0], p.get("area") or ""
        f = firmas.get(p["_uid"]) if p["_uid"] else None
        if f:
            try:
                cs[4].paragraphs[0].add_run().add_picture(io.BytesIO(f), height=Cm(0.9))
            except Exception:
                cs[4].text = "Firmó en la app"
        elif a.get("estatus") == "Realizada" and not p.get("asistio", True):
            cs[4].text = "No asistió"
    for i in range(len(gente) + 1, max(12, len(gente) + 3) + 1):
        t.add_row().cells[0].text = str(i)
    _anchos(t, [1.1, 5.8, 3.6, 3.2, 4])
    doc.add_paragraph()
    doc.add_paragraph("Minuta relacionada: ☒ MARK-EO-FOR-02 Minuta de reunión    ☐ No aplica")
    m = a.get("minuta") or {}
    doc.add_paragraph(f"Convocó: {m.get('convoco') or (cat.get('firman') or [''])[0]}            Firma: ______________________")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def docx_minuta(empresa_id, a, logo=None):
    cat = catalogo(empresa_id)
    m = a.get("minuta") or {}
    doc = _doc_base("MARK-EO-FOR-02", "Minuta de reunión", logo)
    tipo = cat["tipos"].get(a.get("tipo"), "Reunión")
    _datos_generales(doc, a, cat, [("Tipo de reunión", "☐ Revisión por la dirección    ☒ Otra: " + tipo + " · " + (a.get("titulo") or "")),
                                   ("Convocó", m.get("convoco") or ""), ("Elaboró la minuta", m.get("elaboro") or "")])
    if m.get("objetivo"):
        doc.add_heading("Objetivo", level=2)
        doc.add_paragraph(m["objetivo"])
    doc.add_heading("Orden del día", level=2)
    _tabla(doc, ["No.", "Tema", "Presenta"], [(i, o.get("tema"), o.get("presenta")) for i, o in enumerate(m.get("orden") or [], 1)] or [("", "", "")],
           [1.2, 11, 5.5])
    doc.add_heading("Puntos tratados", level=2)
    _tabla(doc, ["No.", "Desarrollo"], [(i, p) for i, p in enumerate(m.get("puntos") or [], 1)] or [("", "")], [1.2, 16.5])
    doc.add_heading("Acuerdos", level=2)
    filas = []
    for i, x in enumerate(a.get("acuerdos") or [], 1):
        resp = ", ".join(x.get("resp_nombres") or []) or x.get("resp_texto") or ""
        if x.get("resp_texto") and x.get("resp_nombres"):
            resp += " · " + x["resp_texto"]
        filas.append((i, x.get("acuerdo"), resp, _fmt(x.get("fecha")) if x.get("fecha") else "", _fmt(x.get("cerrado")) if x.get("cerrado") else ""))
    px = m.get("prox") or {}
    if px.get("on"):
        filas.append(("", "Próxima reunión" + (": " + px["tema"] if px.get("tema") else "") + (" · " + px["lugar"] if px.get("lugar") else "")
                      + (" · " + px["hora"] + " h" if px.get("hora") else ""), m.get("convoco") or "", _fmt(px.get("fecha")), ""))
    _tabla(doc, ["No.", "Acuerdo", "Responsable", "Fecha compromiso", "Cerrado"], filas or [("", "", "", "", "")], [1.1, 7.5, 4, 2.6, 2.5])
    doc.add_paragraph()
    asis = [p["nombre"] for p in a.get("personas") or [] if p.get("asistio", True)] + [x["nombre"] for x in a.get("externos") or [] if x.get("asistio", True)]
    if asis:
        doc.add_paragraph("Asistentes (ver MARK-EO-FOR-03 Lista de asistencia): " + ", ".join(asis))
    doc.add_paragraph()
    t = doc.add_table(rows=2, cols=2)
    t.rows[0].cells[0].text = "\n\n______________________________\n" + (m.get("convoco") or "") + "\nConvocó"
    t.rows[0].cells[1].text = "\n\n______________________________\n" + (m.get("elaboro") or "") + "\nElaboró"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Importación del calendario anterior (artefacto MARK-EO-PLN-01)
# ---------------------------------------------------------------------------
IMPORTAR = [
    {"origen": "reu-logistica-fase2-20261130", "tipo": "reu", "estatus": "Programada",
     "titulo": "Trabajo con Logística - Manual de Logística y Levantamiento de Procesos", "fecha": "2026-11-30", "hi": "16:00", "hf": "18:30",
     "lugar": "Sala de Juntas CEDIS", "fac": "Levy Iván Arredondo Macías y María Luisa Lima Diego", "areas": ["Logística"],
     "personas": [("Stefany Yunuen Sierra Ramon", "Logística", "Líder Logística", False),
                  ("Jose Perfecto Coatl Galeote", "Logística", "Analista de Reportes y Garantías", False),
                  ("Jeovhani Tlatehui Chantes", "Logística", "Auxiliar Administrativo", False),
                  ("Edgar Peralta Angeles", "Logística", "Técnico en Reparaciones", False)],
     "temas": ["f1"], "docsSel": [], "docsExtra": "Excel Levantamiento de procesos de Logística (no controlado)", "notas": ""},
    {"origen": "dif-horarios-2027-20261204", "tipo": "dif", "estatus": "Programada",
     "titulo": "Difusión · Nuevo horario de trabajo y días de descanso 2027", "fecha": "2026-12-04", "hi": "09:00", "hf": "",
     "lugar": "Corporativo y CEDIS", "fac": "Levy Iván Arredondo Macías y María Luisa Lima Diego",
     "areas": ["Todo el CEDIS", "Recursos Humanos", "Efectividad Organizacional", "Finanzas", "Sistemas", "Ventas"],
     "personas": [(n, a, p, True) for n, a, p in [
         ("Levy Iván Arredondo Macías", "Efectividad Organizacional", "Líder de Mejora Continua"),
         ("Leonor Cuaya Flores", "Finanzas", "Aux Administrativo Laboratorio"), ("Luis Fernando Coyotl Coatl", "Finanzas", "Auxiliar CxP CxC"),
         ("Maria del Carmen Sanchez Hernandez", "Finanzas", "Auxiliar de Ingresos"), ("Mariana Juarez", "Finanzas", "Líder de Contabilidad"),
         ("Carlos Alberto Ocelotl Michua", "Recursos Humanos", "Vigilancia"), ("Vitaliano Popoca Flores", "Recursos Humanos", "Mantenimiento"),
         ("David Huerta Flores", "Sistemas", "Líder de TI"), ("Jennifer Flores Martinez", "Sistemas", "Auxiliar de TI"),
         ("Alejandro Montiel Palafox", "Ventas", "Líder de Marketing"), ("Claudia Liliana Rangel Diaz", "Ventas", "Líder de Ventas Corporativo"),
         ("Edgar Hernandez Castro", "Ventas", "Ventas General"), ("Jesus Sebastian Marchan Perdomo", "Ventas", "Ventas Menudeo"),
         ("Yasmin Moyotl Coyotl", "Ventas", "Ventas Instituciones"), ("Abner Osorio Osorio", "Almacén", "Auxiliar de Recepción"),
         ("Alma Clarita Toribio Tocatl", "Almacén", "Inspector de Entradas"), ("Carlos Javier Tepeyahuitl Michua", "Almacén", "Auxiliar de Salidas"),
         ("Eduardo Mora Camarillo", "Almacén", "Líder de Almacén"), ("Jesus Cuautle Renteria", "Almacén", "Auxiliar de Salidas"),
         ("Jose Angel Michua Xinto", "Almacén", "Auxiliar de Salidas"), ("Lilia Tocal Cuaya", "Almacén", "Inspector de Salidas"),
         ("Mariana Areli Simarron Tlachi", "Almacén", "Auxiliar de Salidas"), ("Araceli Mixcoatl Cuaya", "Compras", "Analista de Compras"),
         ("Camelia Ocelotl", "Compras", "Líder de Compras"), ("Erik Alejandro Rodriguez Villaseñor", "Compras", "Analista de Compras"),
         ("Carlos Cuaya Cuaya", "Logística", "Auxiliar Instalador"), ("Edgar Peralta Angeles", "Logística", "Técnico en Reparaciones"),
         ("Jeovhani Tlatehui Chantes", "Logística", "Auxiliar Administrativo"), ("Jose Perfecto Coatl Galeote", "Logística", "Analista de Reportes y Garantías"),
         ("Leonel Cuapa Juarez", "Logística", "Auxiliar Instalador"), ("Michel Ivan Cobos Romano", "Logística", "Chofer"),
         ("Miguel Angel Cuautle Popoca", "Logística", "Chofer"), ("Reyes Cuaya Zonotl", "Logística", "Chofer"),
         ("Stefany Yunuen Sierra Ramon", "Logística", "Líder Logística")]],
     "temas": ["t4"], "docsSel": ["MARK-RH-PO-01"],
     "docsExtra": "Comunicado interno de Recursos Humanos: Actualización de jornada laboral y días de descanso (03/12/2026)",
     "notas": "Corporativo a las 9:00 a. m. y CEDIS a las 11:00 a. m. Se visitarán ambos lugares para dar a conocer el horario. El nuevo esquema entra en vigor el 1 de enero de 2027.",
     "minuta": {"convoco": "María Luisa Lima Diego", "elaboro": "Levy Iván Arredondo Macías",
                "desarrollo": "Difusión en el Corporativo y en el CEDIS del comunicado interno de Recursos Humanos sobre la actualización de la jornada laboral y los días de descanso, vigente a partir del 1 de enero de 2027: lunes a viernes de 8:30 a. m. a 6:30 p. m.; comida de 50 minutos de lunes a jueves y de 40 minutos el viernes; sábado y domingo de descanso; 46 horas efectivas semanales. Los horarios de salida y de comida son inmodificables. Diciembre es periodo de organización y transición; cada área informa a clientes y proveedores; la empresa podrá pedir apoyo en temporadas altas y eventos comerciales, con aviso previo y procurando no exceder 46 horas semanales.",
                "objetivo": "Dar a conocer al personal del Corporativo y del Centro de Distribución (CEDIS) el nuevo horario de trabajo y los días de descanso que entran en vigor el 1 de enero de 2027, así como las acciones para organizar la transición durante diciembre.",
                "orden": [{"tema": "Bienvenida y objetivo de la difusión", "presenta": "Levy Iván Arredondo Macías"},
                          {"tema": "Nuevo horario laboral, periodo de comida y días de descanso", "presenta": "María Luisa Lima Diego"},
                          {"tema": "Horarios de salida y de comida inmodificables", "presenta": "María Luisa Lima Diego"},
                          {"tema": "Organización y transición durante diciembre; aviso a clientes y proveedores", "presenta": "Levy Iván Arredondo Macías"},
                          {"tema": "Apoyo en temporadas altas y eventos comerciales", "presenta": "María Luisa Lima Diego"},
                          {"tema": "Dudas y cierre", "presenta": "Levy Iván Arredondo Macías y María Luisa Lima Diego"}],
                "puntos": ["Se explicó el propósito de la visita: dar a conocer el comunicado de Recursos Humanos sobre la actualización de la jornada laboral para el personal del Corporativo y del CEDIS.",
                           "A partir del 1 de enero de 2027 el horario será de lunes a viernes, de 8:30 a. m. a 6:30 p. m., con 50 minutos de comida de lunes a jueves y 40 minutos el viernes. Sábado y domingo serán días de descanso. La jornada suma 46 horas efectivas semanales, conforme al MARK-RH-PO-01 Reglamento Interior de Trabajo.",
                           "Se aclaró que los horarios de salida y de comida son inmodificables: no podrán recorrerse, acortarse ni cambiarse para salir antes o después; solo la empresa podrá ajustarlos en temporadas altas o eventos comerciales.",
                           "Diciembre será un periodo de planeación y adaptación: cada área y cada colaborador organizará sus actividades y pendientes para concluirlos dentro de la semana laboral, manteniendo informado a su jefe inmediato. Cada área informará durante diciembre a sus clientes y proveedores sobre los nuevos días y horarios de atención.",
                           "Por necesidades de la operación, la empresa podrá pedir apoyo al personal en temporadas altas, depósitos y eventos comerciales, avisando con anticipación y procurando no exceder el límite de 46 horas semanales.",
                           "Dudas y comentarios del personal: ______________________________________________"],
                "prox": {"on": False}},
     "acuerdos": [{"acuerdo": "Informar a clientes y proveedores los nuevos días y horarios de atención", "resp_texto": "Líderes de área", "fecha": "2026-12-31"},
                  {"acuerdo": "Organizar actividades y pendientes para concluirlos dentro de la semana laboral de lunes a viernes", "resp_texto": "Todo el personal", "fecha": "2026-12-31"},
                  {"acuerdo": "Respetar los horarios de entrada, salida y comida, que son inmodificables", "resp_texto": "Todo el personal", "fecha": "2027-01-01"}],
     "aviso": {"ante": "DIFUSIÓN · RECURSOS HUMANOS", "titulo": "Nuevo horario de trabajo y días de descanso",
               "ctx": "Entra en vigor el 1 de enero de 2027. Visitaremos el Corporativo y el CEDIS para explicarlo y resolver sus dudas.",
               "dir": "Personal del Corporativo — Recursos Humanos, Efectividad Organizacional, Finanzas, Sistemas y Ventas\nPersonal del CEDIS — Almacén, Compras y Logística",
               "ver": "Cambio de horarios para CEDIS y Corporativo",
               "nota": "Pasaremos al Corporativo a las 9:00 a. m. y al CEDIS a las 11:00 a. m. La asistencia se registra en lista.",
               "conv": "Recursos Humanos y Efectividad Organizacional", "hora": "Corporativo: 9:00 a. m.\nCEDIS: 11:00 a. m."}},
    {"origen": "reu-almacen-avances-20261204", "tipo": "reu", "estatus": "Programada", "titulo": "Trabajo con Almacén - Avances de procesos",
     "fecha": "2026-12-04", "hi": "16:00", "hf": "17:30", "lugar": "Sala de Juntas CEDIS",
     "fac": "Levy Iván Arredondo Macías y María Luisa Lima Diego", "areas": ["Almacén", "Sistemas"],
     "personas": [(n, a, p, False) for n, a, p in [
         ("Eduardo Mora Camarillo", "Almacén", "Líder de Almacén"), ("Lilia Tocal Cuaya", "Almacén", "Inspector de Salidas"),
         ("Jesus Cuautle Renteria", "Almacén", "Auxiliar de Salidas"), ("Alma Clarita Toribio Tocatl", "Almacén", "Inspector de Entradas"),
         ("Abner Osorio Osorio", "Almacén", "Auxiliar de Recepción"), ("Mariana Areli Simarron Tlachi", "Almacén", "Auxiliar de Salidas"),
         ("Carlos Javier Tepeyahuitl Michua", "Almacén", "Auxiliar de Salidas"), ("Jose Angel Michua Xinto", "Almacén", "Auxiliar de Salidas"),
         ("David Huerta Flores", "Sistemas", "Líder de TI")]],
     "temas": ["f1"], "docsSel": [], "docsExtra": "Excel Levantamiento de procesos de Almacén (no controlado)",
     "notas": "Se convoca también al Líder de TI (Sistemas)."},
    {"origen": "reu-logistica-avances-20261207", "tipo": "reu", "estatus": "Programada",
     "titulo": "Trabajo con Logística - Avances del Manual y Excel de procesos", "fecha": "2026-12-07", "hi": "16:00", "hf": "18:30",
     "lugar": "Sala de Juntas Centro de Distribución", "fac": "Levy Iván Arredondo Macías", "areas": ["Logística"],
     "personas": [("Stefany Yunuén Sierra Ramón", "Logística", "Líder Logística", False),
                  ("José Perfecto Coatl Galeote", "Logística", "Analista de Reportes y Garantías", False),
                  ("Jehovani Tlatehui Chantes", "Logística", "Auxiliar Administrativo", False),
                  ("Edgar Peralta Ángeles", "Logística", "Técnico en Reparaciones", False),
                  ("Dr. Walter Bermúdez", "Consultoría", "Consultor externo del SGC", False)],
     "temas": ["f1"], "docsSel": ["MARK-LOG-MAN-01"], "docsExtra": "Excel Levantamiento de procesos de Logística (no controlado)",
     "notas": "Seguimiento de la reunión del 30/11/2026."},
    {"origen": "avi-presentacion-ejecutiva-20261210", "tipo": "avi", "estatus": "Realizada",
     "titulo": "Comunicado · Presentación ejecutiva para mejorar tu área", "fecha": "2026-12-10", "hi": "", "hf": "", "lugar": "",
     "fac": "Efectividad Organizacional · a petición de Gerencia Comercial", "areas": ["Toda la organización"], "personas": [],
     "temas": [], "docsSel": [], "docsExtra": "",
     "notas": "Dirigido a los líderes de área del CEDIS, del Corporativo y de los depósitos dentales. Fechas de presentación en junta: "
              "depósitos dentales 22/12/2026; CEDIS y Corporativo 23/12/2026. Archivo: Comunicado_Presentacion_Ejecutiva_Lideres_de_Area_2026-12-10 (PNG y PDF)."},
    {"origen": "avi-x1-cingol-jamec-20261217", "tipo": "avi", "estatus": "Realizada",
     "titulo": "Aviso · Unidades X1 Cingol y Jamec: accesorios incluidos y concepto de piecera", "fecha": "2026-12-17", "hi": "", "hf": "",
     "lugar": "", "fac": "Efectividad Organizacional · a petición de Gerencia Comercial", "areas": ["Ventas", "Depósitos dentales"],
     "personas": [], "temas": [], "docsSel": [], "docsExtra": "",
     "notas": "Para conocimiento de Compras, Almacén y Logística. La X1 Cingol sale de fábrica con clinera y portavasos: no se capturan en "
              "datos adicionales ni en otros campos del pedido. Si una X1 Cingol o una Jamec se vende con piecera, se registra con el concepto "
              "PIECERA P/UNIDAD VARIOS COLORES. Archivo: Aviso_Unidad_X1_Cingol_Clinera_y_Portavasos_2026-12-17 (PNG y PDF)."},
]


def _buscar_usuario(usuarios, nombre):
    """Por nombre: exacto sin acentos, o que todas las palabras del más corto estén en el otro."""
    n = _norm(nombre)
    for u in usuarios:
        if _norm(u["nombre_completo"]) == n:
            return u
    pal = set(n.split())
    mejor = None
    for u in usuarios:
        pu = set(_norm(u["nombre_completo"]).split())
        corto, largo = (pal, pu) if len(pal) <= len(pu) else (pu, pal)
        if len(corto) >= 2 and corto <= largo:
            if mejor:
                return None  # ambiguo
            mejor = u
    return mejor


def importar(empresa_id, usuario_id):
    """Crea las actividades del calendario anterior (una sola vez cada una).
    Los convocados se ligan con los usuarios de tickets-ti por nombre; los que no
    tienen usuario quedan como "convocados sin usuario"."""
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("SELECT sgc_json FROM proyectos WHERE empresa_id = %s AND tipo = 'sgc'", (empresa_id,))
    hechos = {_json(r["sgc_json"], {}).get("origen") for r in cur.fetchall()}
    cur.execute("SELECT id, nombre_completo FROM users WHERE empresa_id = %s AND activo = TRUE AND rol IS DISTINCT FROM 'estudiante'", (empresa_id,))
    usuarios = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    creadas, sin_usuario = 0, set()
    for it in IMPORTAR:
        if it["origen"] in hechos:
            continue
        personas, externos = [], []
        for nombre, area, puesto, asistio in it["personas"]:
            asistio = True if it["estatus"] != "Realizada" else asistio
            u = _buscar_usuario(usuarios, nombre)
            if u:
                personas.append({"usuario_id": u["id"], "asistio": asistio})
            else:
                externos.append({"nombre": nombre, "area": area, "puesto": puesto, "asistio": asistio})
                sin_usuario.add(nombre)
        datos = {k: v for k, v in it.items() if k not in ("personas",)}
        datos.update(personas=personas, externos=externos, avisoEdit=bool(it.get("aviso")))
        guardar(empresa_id, usuario_id, None, datos, forzar=True)
        creadas += 1
    return {"creadas": creadas, "sin_usuario": sorted(sin_usuario)}


def pendientes_importar(empresa_id):
    """Cuántas actividades del calendario anterior faltan por importar."""
    try:
        conn = db.get_connection()
        cur = conn.cursor()
        cur.execute("SELECT sgc_json FROM proyectos WHERE empresa_id = %s AND tipo = 'sgc'", (empresa_id,))
        hechos = {_json(r["sgc_json"], {}).get("origen") for r in cur.fetchall()}
        cur.close(); conn.close()
        return sum(1 for it in IMPORTAR if it["origen"] not in hechos)
    except Exception:
        return 0


# ---------------------------------------------------------------------------
# Importar el respaldo (JSON) de la página del calendario de Mejora Continua
# ---------------------------------------------------------------------------
def _eventos_de(respaldo):
    """Acepta varias formas: {"eventos": [...]} / {"eventos": {id: datos}} / [ ... ] / {"collections": {"eventos": ...}}."""
    r = respaldo
    if isinstance(r, dict):
        for k in ("collections", "colecciones", "data", "datos"):
            if isinstance(r.get(k), dict) and ("eventos" in r[k] or "events" in r[k]):
                r = r[k]
                break
        ev = r.get("eventos", r.get("events"))
    else:
        ev = r
    if isinstance(ev, dict):
        ev = [{"id": k, **(v if isinstance(v, dict) else {})} for k, v in ev.items()]
    out = []
    for x in ev or []:
        if not isinstance(x, dict):
            continue
        datos = x.get("data") if isinstance(x.get("data"), dict) else x
        idx = str(x.get("id") or datos.get("id") or "").strip()
        if idx and datos.get("titulo"):
            out.append((idx, datos))
    return out


def _archivo_de(v):
    """Si el respaldo trae el contenido del archivo: (base64, mime). Si no, (None, None)."""
    if not isinstance(v, dict):
        return None, None
    for k in ("dataUrl", "data_url", "base64", "data", "contenido", "archivo_base64"):
        val = v.get(k)
        if isinstance(val, str) and len(val) > 50:
            mime = v.get("type") or v.get("mime") or v.get("tipo")
            if val.startswith("data:"):
                mime = val[5:val.find(";")] if ";" in val else mime
            if not mime:
                n = (v.get("name") or "").lower()
                mime = "application/pdf" if n.endswith(".pdf") else "image/png" if n.endswith(".png") else "image/jpeg" if re.search(r"\.jpe?g$", n) \
                    else "image/webp" if n.endswith(".webp") else None
            return val, mime
    return None, None


def importar_respaldo(empresa_id, usuario_id, respaldo, actualizar=False):
    """Crea (o con actualizar=True, reemplaza) las actividades del respaldo. Liga a cada persona con su usuario por nombre."""
    eventos = _eventos_de(respaldo)
    if not eventos:
        raise ValueError("El archivo no trae actividades (no encontré la colección \"eventos\").")
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, sgc_json FROM proyectos WHERE empresa_id = %s AND tipo = 'sgc'", (empresa_id,))
    por_origen = {}
    for r in cur.fetchall():
        o = _json(r["sgc_json"], {}).get("origen")
        if o:
            por_origen[o] = r["id"]
    cur.execute("SELECT id, nombre_completo FROM users WHERE empresa_id = %s AND activo = TRUE AND rol IS DISTINCT FROM 'estudiante'", (empresa_id,))
    usuarios = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    res = {"creadas": 0, "actualizadas": 0, "ya_estaban": 0, "errores": [], "sin_usuario": set(), "evidencias": 0, "evidencias_sin_archivo": []}
    for origen, e in eventos:
        if origen in por_origen and not actualizar:
            res["ya_estaban"] += 1
            continue
        try:
            est = e.get("estatus") if e.get("estatus") in ESTATUS_VALIDOS else "Programada"
            personas, externos = [], []
            for p in e.get("personas") or []:
                nombre = str(p.get("nombre") or "").strip()
                if not nombre:
                    continue
                asistio = bool(p.get("asistio", True)) if est == "Realizada" else True
                u = _buscar_usuario(usuarios, nombre)
                if u:
                    personas.append({"usuario_id": u["id"], "asistio": asistio})
                else:
                    externos.append({"nombre": nombre, "area": p.get("area") or "", "puesto": p.get("puesto") or "", "asistio": asistio})
                    res["sin_usuario"].add(nombre)
            m = e.get("minuta") if isinstance(e.get("minuta"), dict) else {}
            acuerdos = []
            for x in m.get("acuerdos") or []:
                if not str(x.get("acuerdo") or "").strip():
                    continue
                resp = str(x.get("resp") or x.get("responsable") or "").strip()
                u = _buscar_usuario(usuarios, resp) if resp else None
                acuerdos.append({"acuerdo": x["acuerdo"], "resp_ids": [u["id"]] if u else [], "resp_texto": "" if u else resp,
                                 "fecha": x.get("fecha") or "", "plazo": x.get("plazo") or "", "cerrado": x.get("cerrado") or ""})
            prox = dict(m.get("prox") or {})
            prox.pop("eventId", None)
            ev = e.get("ev") if isinstance(e.get("ev"), dict) else {}
            datos = {"origen": origen, "tipo": e.get("tipo"), "estatus": est, "titulo": e.get("titulo"), "fecha": e.get("fecha") or "",
                     "hi": e.get("hi") or "", "hf": e.get("hf") or "", "lugar": e.get("lugar") or "", "fac": e.get("fac") or "",
                     "areas": [a for a in (e.get("areas") or str(e.get("area") or "").split(", ")) if a and a != "Otra"],
                     "personas": personas, "externos": externos, "conv": str(e.get("conv") or ""), "asis": str(e.get("asis") or ""),
                     "temas": e.get("temas") or [], "docsSel": e.get("docsSel") or [], "docsExtra": e.get("docsExtra") or "",
                     "notas": e.get("notas") or "", "aviso": e.get("aviso") if isinstance(e.get("aviso"), dict) else None,
                     "avisoEdit": bool(e.get("avisoEdit")), "ev_na": [k for k in CLAVES_EV if isinstance(ev.get(k), dict) and ev[k].get("na")],
                     "minuta": {k: m.get(k) for k in ("desarrollo", "objetivo", "convoco", "elaboro", "orden", "puntos") if m.get(k)} | {"prox": prox},
                     "acuerdos": acuerdos}
            if isinstance(e.get("cuentaAvance"), bool):
                datos["cuentaAvance"] = e["cuentaAvance"]
            if not datos["fecha"] and est != "Cancelada":
                datos["estatus"] = "Cancelada" if est == "Cancelada" else est
                if not datos["fecha"]:
                    datos["notas"] = ("(Sin fecha en el respaldo) " + datos["notas"]).strip()
                    datos["fecha"] = (e.get("creado") or "")[:10] or db.ahora().date().isoformat()
            pid = por_origen.get(origen)
            pid, _, _ = guardar(empresa_id, usuario_id, pid, datos, forzar=True)
            res["actualizadas" if origen in por_origen else "creadas"] += 1
            # Evidencias (si el respaldo trae los archivos o enlaces)
            for k, v in list(ev.items()):
                lista = v if k == "otros" and isinstance(v, list) else [v]
                for it in lista:
                    if not isinstance(it, dict) or it.get("na"):
                        continue
                    clave = k if k in CLAVES_EV + ("otros",) else "otros"
                    b64, mime = _archivo_de(it)
                    try:
                        if b64 and mime in MIME_OK:
                            agregar_evidencia(pid, usuario_id, clave, it.get("name") or clave, b64, mime)
                            res["evidencias"] += 1
                        elif str(it.get("link") or "").lower().startswith("https://"):
                            agregar_evidencia(pid, usuario_id, clave, it.get("name"), link=it["link"])
                            res["evidencias"] += 1
                        elif it.get("id") or it.get("name"):
                            res["evidencias_sin_archivo"].append(f"{e.get('titulo')}: {it.get('name') or clave}")
                    except ValueError as er:
                        res["evidencias_sin_archivo"].append(f"{e.get('titulo')}: {it.get('name') or clave} ({er})")
        except Exception as er:  # noqa: BLE001
            res["errores"].append(f"{e.get('titulo') or origen}: {er}")
    res["sin_usuario"] = sorted(res["sin_usuario"])
    return res


# ---------------------------------------------------------------------------
# Lista de asistencia y minuta en PDF (mismo contenido que el Word)
# ---------------------------------------------------------------------------
def _pdf_base(codigo, titulo, logo, a, cat, extra=None):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    rojo = colors.HexColor("#D8192F")
    st = {"b": ParagraphStyle("b", fontName="Helvetica", fontSize=9, leading=11.5),
          "bb": ParagraphStyle("bb", fontName="Helvetica-Bold", fontSize=9, leading=11.5),
          "h": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=13, leading=16),
          "s": ParagraphStyle("s", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=rojo, spaceBefore=8, spaceAfter=4),
          "w": ParagraphStyle("w", fontName="Helvetica-Bold", fontSize=8.5, leading=10.5, textColor=colors.white)}
    e = lambda t: escape(str(t if t is not None else ""))
    izq = Paragraph("<b>Mark·Inc</b>", st["h"])
    if logo:
        try:
            from reportlab.lib.utils import ImageReader
            ir = ImageReader(io.BytesIO(logo)); w, h = ir.getSize(); k = min(4 * cm / w, 1.4 * cm / h)
            izq = Image(io.BytesIO(logo), w * k, h * k)
        except Exception:
            pass
    enc = Table([[izq, Paragraph(e(titulo.upper()), st["h"]), Paragraph(f"Código: <b>{e(codigo)}</b><br/>Versión 00", st["b"])]],
                colWidths=[4.6 * cm, 9.4 * cm, 4 * cm])
    enc.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, 0), 1.5, rojo), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    tipo = cat["tipos"].get(a.get("tipo"), "Reunión")
    filas = [("Actividad", a.get("titulo")), ("Tipo", tipo), ("Fecha", _fmt(a.get("fecha"))), ("Horario", _hora(a) or "—"),
             ("Lugar", a.get("lugar") or "—"), ("Facilitador(es)", a.get("fac") or "—"), ("Dirigido a", ", ".join(a.get("areas") or []) or "—")] + list(extra or [])
    dg = Table([[Paragraph(e(k), st["bb"]), Paragraph(e(v), st["b"])] for k, v in filas], colWidths=[4 * cm, 14 * cm])
    dg.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#C9CCD1")), ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F2F2F3")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return [enc, Spacer(1, 8), dg, Spacer(1, 8)], st, e, rojo


def _pdf_tabla(enc, filas, anchos, st, e, rojo, imagenes=None):
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle
    datos = [[Paragraph(e(x), st["w"]) for x in enc]]
    for i, f in enumerate(filas):
        datos.append([(imagenes or {}).get((i, j)) or Paragraph(e(v).replace("\n", "<br/>"), st["b"]) for j, v in enumerate(f)])
    t = Table(datos, colWidths=anchos, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3A3F44")), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#C9CCD1")),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 1), (-1, -1), 4), ("BOTTOMPADDING", (0, 1), (-1, -1), 4)]))
    return t


def _pdf_doc(historia, titulo):
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate
    b = io.BytesIO()

    def pie(c, d):
        c.saveState(); c.setFont("Helvetica", 7); c.drawString(1.5 * cm, 1 * cm, "Documento controlado. Una copia impresa se considera no controlada.")
        c.drawRightString(letter[0] - 1.5 * cm, 1 * cm, f"Página {d.page}"); c.restoreState()
    SimpleDocTemplate(b, pagesize=letter, leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.3 * cm, bottomMargin=1.6 * cm,
                      title=titulo).build(historia, onFirstPage=pie, onLaterPages=pie)
    return b.getvalue()


def pdf_lista(empresa_id, a, logo=None):
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, Spacer
    cat = catalogo(empresa_id)
    h, st, e, rojo = _pdf_base("MARK-EO-FOR-03", "Lista de asistencia", logo, a, cat)
    conn = db.get_connection(); cur = conn.cursor()
    firmas = _firmas(cur, a["id"])
    cur.close(); conn.close()
    gente = sorted([{**p, "_uid": p.get("usuario_id")} for p in a.get("personas") or []] +
                   [{**x, "_uid": None} for x in a.get("externos") or []], key=lambda p: (p.get("area") or "", p.get("nombre") or ""))
    filas, imgs = [], {}
    for i, p in enumerate(gente):
        f = firmas.get(p["_uid"]) if p["_uid"] else None
        txt = "No asistió" if a.get("estatus") == "Realizada" and not p.get("asistio", True) and not f else ""
        if f:
            try:
                imgs[(i, 4)] = Image(io.BytesIO(f), 3 * cm, 0.9 * cm, kind="proportional")
            except Exception:
                txt = "Firmó en la app"
        filas.append((str(i + 1), p.get("nombre") or "", (p.get("puesto") or "").split(" · ")[0], p.get("area") or "", txt))
    for i in range(len(gente) + 1, max(12, len(gente) + 3) + 1):
        filas.append((str(i), "", "", "", ""))
    h.append(_pdf_tabla(["No.", "Nombre", "Puesto", "Área", "Firma"], filas, [1.1 * cm, 5.9 * cm, 3.8 * cm, 3.2 * cm, 4 * cm], st, e, rojo, imgs))
    m = a.get("minuta") or {}
    h += [Spacer(1, 10), Paragraph("Minuta relacionada: ☒ MARK-EO-FOR-02 Minuta de reunión    ☐ No aplica".replace("☒", "[X]").replace("☐", "[ ]"), st["b"]),
          Spacer(1, 18), Paragraph(f"Convocó: {e(m.get('convoco') or (cat.get('firman') or [''])[0])}      Firma: ______________________", st["b"])]
    return _pdf_doc(h, "Lista de asistencia")


def pdf_minuta(empresa_id, a, logo=None):
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, Spacer, Table
    cat = catalogo(empresa_id)
    m = a.get("minuta") or {}
    tipo = cat["tipos"].get(a.get("tipo"), "Reunión")
    h, st, e, rojo = _pdf_base("MARK-EO-FOR-02", "Minuta de reunión", logo, a, cat,
                               [("Tipo de reunión", "[ ] Revisión por la dirección    [X] Otra: " + tipo + " · " + (a.get("titulo") or "")),
                                ("Convocó", m.get("convoco") or ""), ("Elaboró la minuta", m.get("elaboro") or "")])
    if m.get("objetivo"):
        h += [Paragraph("Objetivo", st["s"]), Paragraph(e(m["objetivo"]), st["b"])]
    h += [Paragraph("Orden del día", st["s"]),
          _pdf_tabla(["No.", "Tema", "Presenta"], [(i, o.get("tema"), o.get("presenta")) for i, o in enumerate(m.get("orden") or [], 1)] or [("", "", "")],
                     [1.2 * cm, 11.3 * cm, 5.5 * cm], st, e, rojo),
          Paragraph("Puntos tratados", st["s"]),
          _pdf_tabla(["No.", "Desarrollo"], [(i, p) for i, p in enumerate(m.get("puntos") or [], 1)] or [("", "")], [1.2 * cm, 16.8 * cm], st, e, rojo)]
    w = {"dif": "difusión", "cap": "capacitación", "reu": "reunión"}.get(a.get("tipo"), "reunión")
    filas = []
    for i, x in enumerate(a.get("acuerdos") or [], 1):
        resp = ", ".join(x.get("resp_nombres") or []) or x.get("resp_texto") or ""
        comp = ("A partir de esta " + w) if x.get("plazo") == "desde" else ("Al terminar la " + w) if x.get("plazo") == "fin" else (_fmt(x.get("fecha")) if x.get("fecha") else "")
        cerr = _fmt(x.get("cerrado")) if x.get("cerrado") else ("Permanente" if x.get("plazo") == "desde" else "")
        filas.append((i, x.get("acuerdo"), resp, comp, cerr))
    px = m.get("prox") or {}
    if px.get("on"):
        filas.append(("", "Próxima reunión" + (": " + px["tema"] if px.get("tema") else "") + (" · " + px["lugar"] if px.get("lugar") else "")
                      + (" · " + px["hora"] + " h" if px.get("hora") else ""), m.get("convoco") or "", _fmt(px.get("fecha")), ""))
    h += [Paragraph("Acuerdos", st["s"]),
          _pdf_tabla(["No.", "Acuerdo", "Responsable", "Compromiso", "Cerrado"], filas or [("", "", "", "", "")],
                     [1.1 * cm, 7.6 * cm, 4 * cm, 2.9 * cm, 2.4 * cm], st, e, rojo)]
    asis = [p["nombre"] for p in (a.get("personas") or []) + (a.get("externos") or []) if p.get("asistio", True)]
    if asis:
        h += [Spacer(1, 8), Paragraph("Asistentes (ver MARK-EO-FOR-03 Lista de asistencia): " + e(", ".join(asis)), st["b"])]
    t = Table([[Paragraph("<br/><br/>______________________________<br/>" + e(m.get("convoco") or "") + "<br/>Convocó", st["b"]),
                Paragraph("<br/><br/>______________________________<br/>" + e(m.get("elaboro") or "") + "<br/>Elaboró", st["b"])]],
              colWidths=[9 * cm, 9 * cm])
    h += [Spacer(1, 14), t]
    return _pdf_doc(h, "Minuta de reunión")


def zip_evidencias(actividad_id):
    """Todas las evidencias con archivo de la actividad en un .zip. Regresa (bytes, cuántos)."""
    import zipfile
    conn = db.get_connection(); cur = conn.cursor()
    cur.execute("SELECT clave, nombre, archivo_base64 FROM proyecto_sgc_evidencias WHERE proyecto_id = %s AND archivo_base64 IS NOT NULL ORDER BY id",
                (actividad_id,))
    filas = cur.fetchall()
    cur.close(); conn.close()
    b = io.BytesIO(); usados = set()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for r in filas:
            n = re.sub(r'[\\/:*?"<>|]', "_", r["nombre"] or r["clave"])
            while n in usados:
                n = "_" + n
            usados.add(n)
            z.writestr(n, base64.b64decode(r["archivo_base64"]))
    return b.getvalue(), len(filas)
