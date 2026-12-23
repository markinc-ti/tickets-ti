# -*- coding: utf-8 -*-
"""
Dirección (vista del CEO): un resumen de SOLO LECTURA de lo más importante de
la empresa, para la app (iPhone / Android) y para quien tenga el Dashboard.

Dos partes:
  1. resumen(...)  — RH del día (retardos, faltas, quién no ha checado, permisos
     con su motivo), reparaciones pendientes, proyectos y su avance, tickets,
     laboratorio y soporte. Cada bloque sale solo si la empresa tiene ese módulo.
  2. CONSULTAS     — consultas de Microsip ya armadas (ventas, corte, pedidos,
     inventario…). La app las dibuja SOLA a partir de lo que regresa cada una
     (resumen + tablas), así que para agregar una consulta nueva basta con
     sumarla a la lista CONSULTAS de abajo: aparece en la app sin actualizarla.
"""
from datetime import date, datetime, timedelta

import db
import microsip

# ---------------------------------------------------------------------------
# Textos para los estados (lo que ve el CEO, no las claves internas)
# ---------------------------------------------------------------------------
NOMBRES_REPARACION = {
    "nueva": "Nueva", "en_diagnostico": "En diagnóstico", "esperando_autorizacion": "Esperando autorización",
    "en_reparacion": "En reparación", "con_proveedor": "Con proveedor", "esperando_refaccion": "Esperando refacción",
    "terminado_taller": "Terminado en taller", "control_calidad": "Control de calidad",
    "envio_sucursal": "Envío a sucursal", "en_traslado": "En traslado", "listo_entrega": "Lista para entregar",
}
# Un color por estado de reparación (mismos en la web y en las apps), en el
# orden del flujo: así la barra de estatus se lee de izquierda a derecha.
COLORES_REPARACION = {
    "nueva": "#E11D48", "en_diagnostico": "#F59E0B", "esperando_autorizacion": "#EA580C",
    "en_reparacion": "#2563EB", "con_proveedor": "#0891B2", "esperando_refaccion": "#7C3AED",
    "terminado_taller": "#0D9488", "control_calidad": "#9333EA", "envio_sucursal": "#4F46E5",
    "en_traslado": "#DB2777", "listo_entrega": "#16A34A",
}
NOMBRES_PROYECTO = {"planificacion": "Planeación", "en_progreso": "En progreso", "pausado": "Pausado",
                    "completado": "Completado", "cancelado": "Cancelado"}
NOMBRES_TICKET = {"abierto": "Abierto", "en_progreso": "En progreso", "resuelto": "Resuelto", "cerrado": "Cerrado"}
NOMBRES_LAB = {
    "recibido": "Recibido", "en_laboratorio": "En laboratorio", "modelado": "Modelado", "aprobar_diseno": "Aprobar diseño",
    "maquila": "Maquila", "maquillado": "Maquillado", "control_calidad": "Control de calidad",
    "envio_sucursal": "Envío a sucursal", "listo_entrega": "Listo para entregar", "devolucion": "Devolución",
}
NOMBRES_SOPORTE = {"orden_pendiente_firma": "Falta firma del cliente", "diagnostico": "En diagnóstico",
                   "resolucion_enviada": "Resolución enviada", "enviado": "Enviado al cliente"}
NOMBRES_INCIDENCIA = {"permiso_horas": "Permiso por horas", "dia_libre_sin_goce": "Día libre sin goce", "enfermedad": "Enfermedad", "lesion": "Lesión",
                      "embarazo": "Embarazo", "accidente": "Accidente", "incapacidad": "Incapacidad", "otro": "Permiso"}
NOMBRES_ESTADO_INCIDENCIA = {"propuesta_empleado": "Por confirmar", "pendiente_encargado": "Con la encargada",
                             "pendiente": "Por aprobar", "aprobada": "Aprobada", "pagada": "Pagada"}

DIAS_REPARACION_ATRASADA = 15


def _texto(mapa, clave):
    return mapa.get(clave) or (clave or "").replace("_", " ").capitalize()


def _fecha(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.fromisoformat(str(v)[:19]).date()
    except ValueError:
        try:
            return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
        except ValueError:
            return None


def _iso(v):
    f = _fecha(v)
    return f.isoformat() if f else None


def _consulta(sql, params):
    conn = db.get_connection()
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]
    finally:
        cur.close(); conn.close()


# ---------------------------------------------------------------------------
# 1) RESUMEN
# ---------------------------------------------------------------------------

def _bloque_rh(empresa_id, dia: date, hoy: date, reporte_asistencia):
    """reporte_asistencia(empresa_id, desde, hasta) -> el mismo reporte de RH
    → Asistencia (checador biométrico + checador de la app + vacaciones)."""
    rep = reporte_asistencia(empresa_id, dia, dia)
    ahora = db.ahora()
    minutos_ahora = ahora.hour * 60 + ahora.minute

    # Permisos / incidencias que cubren ese día (con su motivo).
    incid = _consulta("""
        SELECT i.usuario_id, i.tipo, i.motivo, i.estado, i.fecha_inicio, i.fecha_fin, i.horas,
               COALESCE(u.nombre_completo, u.username) AS nombre
        FROM incidencias_rh i JOIN users u ON u.id = i.usuario_id
        WHERE i.empresa_id = %s AND i.estado NOT IN ('rechazada')
          AND i.fecha_inicio <= %s AND COALESCE(NULLIF(i.fecha_fin, ''), i.fecha_inicio) >= %s
        ORDER BY nombre
    """, (empresa_id, dia.isoformat(), dia.isoformat()))
    motivo_de = {}
    permisos = []
    for i in incid:
        texto = _texto(NOMBRES_INCIDENCIA, i["tipo"])
        motivo = f"{texto}: {i['motivo']}" if (i.get("motivo") or "").strip() else texto
        motivo_de.setdefault(i["usuario_id"], motivo)
        permisos.append({"nombre": i["nombre"], "tipo": texto, "motivo": (i.get("motivo") or "").strip() or None,
                         "estado": _texto(NOMBRES_ESTADO_INCIDENCIA, i["estado"]),
                         "desde": _iso(i["fecha_inicio"]), "hasta": _iso(i["fecha_fin"]) or _iso(i["fecha_inicio"]),
                         "horas": float(i["horas"]) if i.get("horas") else None})

    tot = {"plantilla": 0, "llegaron": 0, "puntuales": 0, "retardos": 0, "faltas": 0, "justificadas": 0, "sin_checar": 0,
           "sin_conexion": 0}
    retardos, faltas, justificadas, sin_checar, sin_conexion = [], [], [], [], []
    for e in rep.get("empleados", []):
        d = (e.get("dias") or [None])[0]
        if not d or not d.get("laborable") and not d.get("entrada"):
            continue
        tot["plantilla"] += 1
        h = e.get("horario") or {}
        base = {"nombre": e.get("nombre"), "sucursal": e.get("sucursal"), "hora_entrada": h.get("hora_entrada")}
        est = d.get("estatus")
        if d.get("entrada"):
            tot["llegaron"] += 1
        if est == "retardo":
            tot["retardos"] += 1
            retardos.append({**base, "entrada": d.get("entrada"), "minutos": d.get("minutos_retardo") or 0})
        elif est in ("puntual", "sin_salida", "dia_no_laboral"):
            tot["puntuales"] += 1 if est != "dia_no_laboral" else 0
        elif est == "justificada" or (est in ("falta", "pendiente") and e.get("usuario_id") in motivo_de):
            tot["justificadas"] += 1
            justificadas.append({**base, "motivo": d.get("motivo") or motivo_de.get(e.get("usuario_id"))})
        elif est == "sin_conexion":
            # El checador está fuera de línea: no se sabe si llegó, no es falta.
            tot["sin_conexion"] += 1
            sin_conexion.append({**base, "checadores": e.get("checadores_fuera") or []})
        elif est == "falta":
            tot["faltas"] += 1
            faltas.append(base)
        elif est == "pendiente":
            # Hoy, todavía dentro del horario: solo cuenta si ya pasó su hora de entrada + tolerancia.
            try:
                hh, mm = str(h.get("hora_entrada") or "00:00").split(":")[:2]
                limite = int(hh) * 60 + int(mm) + int(h.get("tolerancia_min") or 0)
            except ValueError:
                limite = 0
            if dia == hoy and minutos_ahora > limite:
                if e.get("sin_conexion_ahora"):
                    tot["sin_conexion"] += 1
                    sin_conexion.append({**base, "checadores": e.get("checadores_fuera") or []})
                else:
                    tot["sin_checar"] += 1
                    sin_checar.append(base)
    retardos.sort(key=lambda r: -(r["minutos"] or 0))
    return {
        "fecha": dia.isoformat(), "es_hoy": dia == hoy, "totales": tot,
        "retardos": retardos, "faltas": sorted(faltas, key=lambda r: r["nombre"] or ""),
        "justificadas": sorted(justificadas, key=lambda r: r["nombre"] or ""),
        "sin_checar": sorted(sin_checar, key=lambda r: r["nombre"] or ""),
        "sin_conexion": sorted(sin_conexion, key=lambda r: r["nombre"] or ""),
        # Estado de cada checador (verde en línea / rojo sin conexión).
        "checadores": [{"nombre": k["nombre"], "sucursal": k.get("sucursal"), "en_linea": k["en_linea"],
                        "minutos": k.get("minutos"), "ultima_conexion": k.get("ultima_conexion")}
                       for k in rep.get("conexion_checadores") or []],
        "permisos": permisos, "avisos": rep.get("avisos") or [],
    }


def bloque_asistencia(empresa_id, dia: date, reporte_asistencia) -> dict:
    """El bloque de asistencia del día solo (RH lo ve en su app)."""
    return _bloque_rh(empresa_id, dia, db.ahora().date(), reporte_asistencia)


def _paso_reparacion(estado):
    """Qué tan avanzada va (0 a 1) según el flujo: nueva → … → lista para entregar."""
    orden = list(NOMBRES_REPARACION)
    return round((orden.index(estado) + 1) / len(orden), 3) if estado in orden else 0


def _bloque_reparaciones(empresa_id, hoy: date):
    filas = _consulta("""
        SELECT r.folio, r.cliente_nombre, r.equipo, r.marca, r.modelo, r.estado, r.fecha_recepcion, r.creado_en,
               COALESCE(s.nombre, 'Sin sucursal') AS sucursal
        FROM reparaciones r LEFT JOIN sucursales_reparacion s ON s.id = r.sucursal_id
        WHERE r.empresa_id = %s AND r.estado NOT IN ('entregado', 'cancelado')
    """, (empresa_id,))
    por_estado, por_sucursal, lista = {}, {}, []
    for r in filas:
        por_estado[r["estado"]] = por_estado.get(r["estado"], 0) + 1
        por_sucursal[r["sucursal"]] = por_sucursal.get(r["sucursal"], 0) + 1
        inicio = _fecha(r.get("fecha_recepcion")) or _fecha(r.get("creado_en")) or hoy
        equipo = " ".join(x for x in [r.get("equipo"), r.get("marca"), r.get("modelo")] if (x or "").strip()) or None
        lista.append({"folio": r["folio"], "cliente": r.get("cliente_nombre"), "equipo": equipo,
                      "estado": _texto(NOMBRES_REPARACION, r["estado"]), "estado_clave": r["estado"],
                      "color": COLORES_REPARACION.get(r["estado"], "#6B7280"), "sucursal": r["sucursal"],
                      "paso": _paso_reparacion(r["estado"]), "dias": (hoy - inicio).days})
    lista.sort(key=lambda x: -x["dias"])
    orden = list(NOMBRES_REPARACION)
    return {
        "pendientes": len(filas),
        "listas_para_entregar": por_estado.get("listo_entrega", 0),
        "atrasadas": sum(1 for x in lista if x["dias"] > DIAS_REPARACION_ATRASADA),
        "dias_atraso": DIAS_REPARACION_ATRASADA,
        "por_estado": [{"etiqueta": _texto(NOMBRES_REPARACION, e), "valor": n, "clave": e,
                        "color": COLORES_REPARACION.get(e, "#6B7280")}
                       for e, n in sorted(por_estado.items(), key=lambda kv: orden.index(kv[0]) if kv[0] in orden else 99)],
        "por_sucursal": [{"etiqueta": s, "valor": n} for s, n in sorted(por_sucursal.items(), key=lambda kv: -kv[1])],
        "mas_antiguas": lista[:15],
    }


def _bloque_proyectos(empresa_id, hoy: date):
    proyectos = _consulta("""
        SELECT p.id, p.nombre, p.estado, p.fecha_inicio, p.fecha_estimada, p.fecha_completado,
               COALESCE(u.nombre_completo, u.username) AS responsable,
               (SELECT COUNT(*) FROM proyecto_tareas t WHERE t.proyecto_id = p.id) AS tareas,
               (SELECT COUNT(*) FROM proyecto_tareas t WHERE t.proyecto_id = p.id AND t.estado = 'completada') AS hechas,
               (SELECT COUNT(*) FROM proyecto_tareas t WHERE t.proyecto_id = p.id AND t.estado <> 'completada'
                    AND t.fecha_limite IS NOT NULL AND t.fecha_limite <> '' AND t.fecha_limite < %s) AS vencidas
        FROM proyectos p LEFT JOIN users u ON u.id = p.creado_por_id
        WHERE p.empresa_id = %s AND COALESCE(p.tipo, 'proyecto') <> 'sgc'
    """, (hoy.isoformat(), empresa_id))
    activos, completados_mes = [], 0
    for p in proyectos:
        if p["estado"] == "completado":
            fc = _fecha(p.get("fecha_completado"))
            if fc and fc.year == hoy.year and fc.month == hoy.month:
                completados_mes += 1
            continue
        if p["estado"] == "cancelado":
            continue
        tareas, hechas = int(p["tareas"] or 0), int(p["hechas"] or 0)
        fin = _fecha(p.get("fecha_estimada"))
        activos.append({
            "nombre": p["nombre"], "estado": _texto(NOMBRES_PROYECTO, p["estado"]), "estado_clave": p["estado"],
            "responsable": p.get("responsable"), "avance": round(hechas * 100 / tareas) if tareas else 0,
            "tareas": tareas, "hechas": hechas, "tareas_vencidas": int(p["vencidas"] or 0),
            "fecha_estimada": fin.isoformat() if fin else None, "vencido": bool(fin and fin < hoy),
        })
    orden = {"en_progreso": 0, "planificacion": 1, "pausado": 2}
    activos.sort(key=lambda x: (not x["vencido"], orden.get(x["estado_clave"], 9), x["fecha_estimada"] or "9999"))
    return {
        "activos": len(activos), "vencidos": sum(1 for x in activos if x["vencido"]),
        "completados_mes": completados_mes, "lista": activos,
    }


def _bloque_tickets(empresa_id, hoy: date):
    filas = _consulta("""
        SELECT folio, descripcion, prioridad, estado, departamento, creado_en
        FROM tickets WHERE empresa_id = %s AND estado IN ('abierto', 'en_progreso')
    """, (empresa_id,))
    urg = [f for f in filas if f.get("prioridad") in ("urgente", "alta")]
    lista = []
    for f in sorted(filas, key=lambda f: ({"urgente": 0, "alta": 1}.get(f.get("prioridad"), 2), str(f.get("creado_en") or ""))):
        ini = _fecha(f.get("creado_en")) or hoy
        lista.append({"folio": f["folio"], "descripcion": (f.get("descripcion") or "")[:140],
                      "prioridad": (f.get("prioridad") or "").capitalize(), "estado": _texto(NOMBRES_TICKET, f["estado"]),
                      "departamento": f.get("departamento"), "dias": (hoy - ini).days})
    return {"abiertos": sum(1 for f in filas if f["estado"] == "abierto"),
            "en_progreso": sum(1 for f in filas if f["estado"] == "en_progreso"),
            "urgentes": len(urg), "lista": lista[:10]}


def _bloque_laboratorio(empresa_id, hoy: date):
    """Trabajos del laboratorio: en curso, pasados de fecha, listos, por pagar,
    pagos por revisar, devoluciones, cuánto entró y lo cobrado en el mes."""
    filas = _consulta("""
        SELECT t.id, t.folio, t.estado, t.solicitante_nombre, t.universidad_clinica, t.paciente_nombre,
               t.fecha_recepcion, t.fecha_compromiso, t.pago_registrado_en, t.requiere_factura,
               t.microsip_docto_id, t.microsip_factura_pendiente, t.creado_en,
               COALESCE(s.nombre, 'Sin sucursal') AS sucursal,
               (SELECT COALESCE(SUM(p.costo), 0) FROM laboratorio_piezas p WHERE p.trabajo_id = t.id) AS importe,
               (SELECT COUNT(*) FROM laboratorio_pagos_reportados r WHERE r.trabajo_id = t.id AND r.estado = 'pendiente') AS pagos_por_revisar
        FROM trabajos_laboratorio t LEFT JOIN sucursales_reparacion s ON s.id = t.sucursal_id
        WHERE t.empresa_id = %s AND t.estado <> 'cancelado'
    """, (empresa_id,))
    semana = hoy - timedelta(days=hoy.weekday())
    activos, por_estado, por_sucursal, lista = [], {}, {}, []
    rec = {"hoy": 0, "semana": 0, "mes": 0}
    valor_mes = 0.0
    por_pagar = por_pagar_monto = pagos_revisar = devoluciones = facturas = 0
    for t in filas:
        ini = _fecha(t.get("fecha_recepcion")) or _fecha(t.get("creado_en"))
        if ini:
            if ini == hoy:
                rec["hoy"] += 1
            if ini >= semana:
                rec["semana"] += 1
            if ini.year == hoy.year and ini.month == hoy.month:
                rec["mes"] += 1
                valor_mes += float(t.get("importe") or 0)
        if t["estado"] == "entregado":
            continue
        activos.append(t)
        por_estado[t["estado"]] = por_estado.get(t["estado"], 0) + 1
        por_sucursal[t["sucursal"]] = por_sucursal.get(t["sucursal"], 0) + 1
        if not t.get("pago_registrado_en"):
            por_pagar += 1
            por_pagar_monto += float(t.get("importe") or 0)
        pagos_revisar += int(t.get("pagos_por_revisar") or 0)
        if t["estado"] == "devolucion":
            devoluciones += 1
        if t.get("microsip_factura_pendiente") or (t.get("requiere_factura") and not t.get("microsip_docto_id")):
            facturas += 1
        compromiso = _fecha(t.get("fecha_compromiso"))
        lista.append({"folio": t["folio"], "paciente": t.get("paciente_nombre"), "solicitante": t.get("solicitante_nombre"),
                      "clinica": t.get("universidad_clinica"), "estado": _texto(NOMBRES_LAB, t["estado"]), "sucursal": t["sucursal"],
                      "dias": (hoy - (ini or hoy)).days, "compromiso": compromiso.isoformat() if compromiso else None,
                      "vencido": bool(compromiso and compromiso < hoy), "pagado": bool(t.get("pago_registrado_en"))})
    cobrado = _consulta("""
        SELECT COALESCE(SUM(m.monto), 0) AS total
        FROM laboratorio_pago_metodos m JOIN trabajos_laboratorio t ON t.id = m.trabajo_id
        WHERE t.empresa_id = %s AND t.pago_registrado_en >= %s
    """, (empresa_id, hoy.replace(day=1).isoformat()))
    lista.sort(key=lambda x: (not x["vencido"], -x["dias"]))
    orden = list(NOMBRES_LAB)
    return {
        "activos": len(activos), "vencidos": sum(1 for x in lista if x["vencido"]),
        "listos_para_entregar": por_estado.get("listo_entrega", 0),
        "por_pagar": por_pagar, "por_pagar_monto": round(por_pagar_monto, 2), "pagos_por_revisar": pagos_revisar,
        "devoluciones": devoluciones, "facturas_pendientes": facturas,
        "recibidos": rec, "valor_mes": round(valor_mes, 2), "cobrado_mes": round(float(cobrado[0]["total"] or 0), 2),
        "por_estado": [{"etiqueta": _texto(NOMBRES_LAB, e), "valor": n}
                       for e, n in sorted(por_estado.items(), key=lambda kv: orden.index(kv[0]) if kv[0] in orden else 99)],
        "por_sucursal": [{"etiqueta": s, "valor": n} for s, n in sorted(por_sucursal.items(), key=lambda kv: -kv[1])],
        "lista": lista[:15],
    }


def _bloque_soporte(empresa_id, hoy: date):
    filas = _consulta("""
        SELECT folio, cliente_nombre, tipo_servicio, estado, creado_en FROM soporte_reportes
        WHERE empresa_id = %s AND estado NOT IN ('cerrado', 'cancelado')
    """, (empresa_id,))
    por_estado = {}
    lista = []
    for f in filas:
        por_estado[f["estado"]] = por_estado.get(f["estado"], 0) + 1
        ini = _fecha(f.get("creado_en")) or hoy
        lista.append({"folio": f["folio"], "cliente": f.get("cliente_nombre"),
                      "tipo": "Garantía" if f.get("tipo_servicio") == "garantia" else "Mantenimiento",
                      "estado": _texto(NOMBRES_SOPORTE, f["estado"]), "dias": (hoy - ini).days})
    lista.sort(key=lambda x: -x["dias"])
    return {"abiertos": len(filas),
            "por_estado": [{"etiqueta": _texto(NOMBRES_SOPORTE, e), "valor": n} for e, n in por_estado.items()],
            "lista": lista[:10]}


def resumen(empresa_id: int, modulos: dict, dia: date, reporte_asistencia) -> dict:
    """modulos: los de la empresa con llaves acceso_X (db.obtener_modulos_empresa).
    Un bloque que truena no tumba el resto: sale con 'error' y los demás siguen."""
    hoy = db.ahora().date()
    activo = lambda clave: modulos.get(clave, True) is not False
    bloques = {}

    def poner(nombre, fn):
        try:
            bloques[nombre] = fn()
        except Exception as e:  # noqa: BLE001 — se informa en la tarjeta, no se tumba la pantalla
            print(f"[direccion] bloque {nombre}: {e}")
            bloques[nombre] = {"error": "No se pudo cargar esta parte."}

    if activo("acceso_rh"):
        poner("rh", lambda: _bloque_rh(empresa_id, dia, hoy, reporte_asistencia))
    if activo("acceso_reparaciones"):
        poner("reparaciones", lambda: _bloque_reparaciones(empresa_id, hoy))
    poner("proyectos", lambda: _bloque_proyectos(empresa_id, hoy))
    poner("tickets", lambda: _bloque_tickets(empresa_id, hoy))
    if modulos.get("acceso_laboratorio") is True:
        poner("laboratorio", lambda: _bloque_laboratorio(empresa_id, hoy))
    if modulos.get("acceso_soporte") is True:
        poner("soporte", lambda: _bloque_soporte(empresa_id, hoy))
    # Las vacías no estorban: proyectos/tickets/soporte sin nada no se muestran.
    for nombre in ("proyectos", "tickets", "soporte", "laboratorio", "reparaciones"):
        b = bloques.get(nombre)
        if b and not b.get("error") and not any(b.get(k) for k in ("activos", "abiertos", "en_progreso", "pendientes", "completados_mes", "cobrado_mes", "valor_mes")):
            bloques.pop(nombre)
    return {"fecha": dia.isoformat(), "generado": db.ahora().strftime("%Y-%m-%d %H:%M"), "bloques": bloques}


# ---------------------------------------------------------------------------
# 2) CONSULTAS DE MICROSIP
# ---------------------------------------------------------------------------
# Cada consulta: clave, titulo, descripcion, icono (nombre corto que la app
# convierte en ícono), parametros y una función que regresa una "vista":
#   {"resumen": [{"etiqueta", "valor", "formato"}],
#    "tablas":  [{"titulo", "columnas": [{"clave","titulo","formato"}], "filas": [...]}]}
# formato: "dinero" | "numero" | "texto" | "porcentaje" | "fecha".
# Tipos de parámetro (la app sabe pedirlos):
#   periodo        → hoy / ayer / esta semana / este mes / mes pasado / un día
#   sucursal_venta → lista de sucursales de Microsip (Punto de Venta / Pedidos)
#   almacen        → lista de almacenes de Microsip

PERIODOS = [("hoy", "Hoy"), ("ayer", "Ayer"), ("semana", "Esta semana"), ("mes", "Este mes"), ("mes_anterior", "Mes pasado")]


def rango_periodo(valor: str | None, por_defecto: str = "hoy"):
    """'hoy' | 'ayer' | 'semana' | 'mes' | 'mes_anterior' | 'todo' | 'AAAA-MM-DD'
    | 'AAAA-MM-DD..AAAA-MM-DD' (rango, ambos días incluidos)
    → (inicio, fin_exclusivo, etiqueta). 'todo' → (None, None, 'Todo')."""
    hoy = db.ahora().date()
    v = (valor or por_defecto).strip()
    if v == "todo":
        return None, None, "Todo"
    if ".." in v:
        try:
            a, b = (datetime.strptime(x.strip(), "%Y-%m-%d").date() for x in v.split("..", 1))
            if b < a:
                a, b = b, a
            return a.isoformat(), (b + timedelta(days=1)).isoformat(), f"{a.strftime('%d/%m/%Y')} – {b.strftime('%d/%m/%Y')}"
        except ValueError:
            pass
    if v == "ayer":
        d = hoy - timedelta(days=1)
        return d.isoformat(), hoy.isoformat(), "Ayer"
    if v == "semana":
        ini = hoy - timedelta(days=hoy.weekday())
        return ini.isoformat(), (hoy + timedelta(days=1)).isoformat(), "Esta semana"
    if v == "mes":
        ini = hoy.replace(day=1)
        return ini.isoformat(), (hoy + timedelta(days=1)).isoformat(), "Este mes"
    if v == "mes_anterior":
        fin = hoy.replace(day=1)
        ini = (fin - timedelta(days=1)).replace(day=1)
        return ini.isoformat(), fin.isoformat(), "Mes pasado"
    if v != "hoy":
        try:
            d = datetime.strptime(v, "%Y-%m-%d").date()
            return d.isoformat(), (d + timedelta(days=1)).isoformat(), d.strftime("%d/%m/%Y")
        except ValueError:
            pass
    return hoy.isoformat(), (hoy + timedelta(days=1)).isoformat(), "Hoy"


def _col(clave, titulo, formato="texto"):
    return {"clave": clave, "titulo": titulo, "formato": formato}


def _c_ventas(cfg, p):
    ini, fin, et = rango_periodo(p.get("periodo"))
    r = microsip.obtener_ventas_pv_por_sucursal(cfg, ini, fin)
    suc = r.get("por_sucursal") or []
    formas = []
    for s in suc:
        for forma, imp in sorted((s.get("formas_cobro") or {}).items(), key=lambda kv: -kv[1]):
            formas.append({"sucursal": s["sucursal"], "forma": forma, "importe": round(imp, 2)})
    return {"subtitulo": et,
            "resumen": [{"etiqueta": "Vendido", "valor": round(r.get("total_general") or 0, 2), "formato": "dinero"},
                        {"etiqueta": "Anticipos (aparte)", "valor": round(r.get("total_anticipo") or 0, 2), "formato": "dinero"}],
            "tablas": [{"titulo": "Por sucursal", "columnas": [_col("sucursal", "Sucursal"), _col("total", "Vendido", "dinero"),
                                                                _col("anticipo", "Anticipos", "dinero")],
                        "filas": [{"sucursal": s["sucursal"], "total": round(s.get("total") or 0, 2),
                                   "anticipo": round(s.get("anticipo") or 0, 2)} for s in suc]},
                       {"titulo": "Por forma de cobro", "columnas": [_col("sucursal", "Sucursal"), _col("forma", "Forma de cobro"),
                                                                      _col("importe", "Importe", "dinero")], "filas": formas}]}


def _c_corte(cfg, p):
    ini, fin, et = rango_periodo(p.get("periodo"))
    r = microsip.obtener_corte_dia_sucursal(cfg, int(p["sucursal_venta"]), None, ini, fin)
    v, a, pe = r.get("ventas_pv") or {}, r.get("anticipos") or {}, r.get("pedidos") or {}
    cols = [_col("forma_cobro", "Forma de cobro"), _col("importe", "Importe", "dinero")]
    return {"subtitulo": et,
            "resumen": [{"etiqueta": "Ventas (Punto de Venta)", "valor": v.get("total") or 0, "formato": "dinero"},
                        {"etiqueta": "Anticipos", "valor": a.get("total") or 0, "formato": "dinero"},
                        {"etiqueta": "Pedidos", "valor": pe.get("num_pedidos") or 0, "formato": "numero"},
                        {"etiqueta": "Pedidos con IVA", "valor": pe.get("total_con_iva") or 0, "formato": "dinero"}],
            "tablas": [{"titulo": "Ventas por forma de cobro", "columnas": cols, "filas": v.get("por_forma_cobro") or []},
                       {"titulo": "Anticipos por forma de cobro", "columnas": cols, "filas": a.get("por_forma_cobro") or []}]}


def pedidos_pendientes(cfg, p):
    """Los pedidos pendientes de la sucursal y periodo (o rango de fechas) elegidos.
    Si vienen `ids` (docto_ve_id separados por coma) solo esos. Lo usan la consulta y sus PDFs."""
    if not str(p.get("sucursal_venta") or "").strip():
        raise ValueError("Falta elegir: Sucursal")
    ini, fin, et = rango_periodo(p.get("periodo"), "todo")
    r = microsip.obtener_pedidos_pendientes_por_sucursal(cfg, int(p["sucursal_venta"]), ini, fin, None)
    ids = {int(x) for x in str(p.get("ids") or "").split(",") if x.strip().isdigit()}
    if ids:
        r["pedidos"] = [x for x in r.get("pedidos") or [] if x.get("docto_ve_id") in ids]
    return r, et


def _c_pedidos(cfg, p):
    r, et = pedidos_pendientes(cfg, p)
    ped = r.get("pedidos") or []
    return {"subtitulo": et,
            # La app dibuja estos botones (PDF de todos los productos / de todos los pedidos); si el
            # usuario marcó pedidos en la tabla, manda sus docto_ve_id en `ids` y el PDF sale solo con esos.
            "descargas": [{"etiqueta": "PDF de productos", "icono": "productos", "ruta": "/api/direccion/pdf/pedidos/productos",
                           "archivo": "productos_pedidos_pendientes"},
                          {"etiqueta": "PDF de pedidos (uno por hoja)", "icono": "pedidos", "ruta": "/api/direccion/pdf/pedidos/pedidos",
                           "archivo": "pedidos_pendientes"}],
            "resumen": [{"etiqueta": "Pedidos pendientes", "valor": len(ped), "formato": "numero"},
                        {"etiqueta": "Piezas por surtir", "valor": round(sum(x.get("total_piezas_pendientes") or 0 for x in ped), 2), "formato": "numero"},
                        {"etiqueta": "Valor con IVA", "valor": round(sum(x.get("total_pedido_con_iva") or 0 for x in ped), 2), "formato": "dinero"}],
            "tablas": [{"titulo": "Pedidos", "columnas": [_col("folio", "Folio"), _col("fecha", "Fecha", "fecha"), _col("cliente_nombre", "Cliente"),
                                                           _col("total_piezas_pendientes", "Piezas", "numero"),
                                                           _col("total_pedido_con_iva", "Total con IVA", "dinero")],
                        # Se pueden marcar (para los PDF de arriba) y cada uno trae su botón de PDF.
                        "seleccion": {"id": "docto_ve_id", "texto": "pedido(s)"},
                        "pdf_fila": {"ruta": "/api/direccion/pdf/pedidos/pedido", "nombre": "folio"},
                        "filas": [{k: x.get(k) for k in ("docto_ve_id", "folio", "fecha", "cliente_nombre", "total_piezas_pendientes", "total_pedido_con_iva")}
                                  for x in ped]},
                       {"titulo": "Productos pedidos (todos)", "columnas": [_col("nombre", "Artículo"), _col("clave", "Clave"),
                                                                           _col("cantidad_pendiente", "Piezas", "numero"),
                                                                           _col("num_pedidos", "En pedidos", "numero"),
                                                                           _col("valor_total_con_iva", "Valor con IVA", "dinero")],
                        "filas": [{k: x.get(k) for k in ("nombre", "clave", "cantidad_pendiente", "num_pedidos", "valor_total_con_iva")}
                                  for x in (r.get("productos_resumen") or [])]}]}


def _c_cajas(cfg, p):
    ini, fin, et = rango_periodo(p.get("periodo"))
    r = microsip.obtener_ventas_pv_por_almacen(cfg, int(p["almacen"]), ini, fin)
    return {"subtitulo": et,
            "resumen": [{"etiqueta": "Vendido", "valor": round(r.get("total_general") or 0, 2), "formato": "dinero"},
                        {"etiqueta": "Anticipos (aparte)", "valor": round(r.get("total_anticipo") or 0, 2), "formato": "dinero"}],
            "tablas": [{"titulo": "Por caja", "columnas": [_col("caja", "Caja"), _col("total", "Vendido", "dinero"), _col("anticipo", "Anticipos", "dinero")],
                        "filas": [{"caja": c["caja"], "total": round(c.get("total") or 0, 2), "anticipo": round(c.get("anticipo") or 0, 2)}
                                  for c in r.get("por_caja") or []]}]}


def _c_descuentos(cfg, p):
    ini, fin, et = rango_periodo(p.get("periodo"))
    r = microsip.obtener_descuentos_pv(cfg, ini, fin)
    suc = r.get("por_sucursal") or []
    top = []
    for s in suc:
        for d in s.get("top_descuentos") or []:
            top.append({"sucursal": s.get("sucursal"), **{k: d.get(k) for k in ("cliente", "folio", "fecha", "descuento", "monto", "porcentaje")}})
    top.sort(key=lambda x: -(x.get("descuento") or 0))
    venta = sum(s.get("venta_total") or 0 for s in suc)
    return {"subtitulo": et,
            "resumen": [{"etiqueta": "Descuento otorgado", "valor": round(r.get("total_general") or 0, 2), "formato": "dinero"},
                        {"etiqueta": "% sobre la venta", "valor": round((r.get("total_general") or 0) * 100 / venta, 1) if venta else 0, "formato": "porcentaje"}],
            "tablas": [{"titulo": "Por sucursal", "columnas": [_col("sucursal", "Sucursal"), _col("descuento_total", "Descuento", "dinero"),
                                                                _col("venta_total", "Venta", "dinero")],
                        "filas": [{k: s.get(k) for k in ("sucursal", "descuento_total", "venta_total")} for s in suc]},
                       {"titulo": "Descuentos más altos", "columnas": [_col("sucursal", "Sucursal"), _col("cliente", "Cliente"), _col("folio", "Folio"),
                                                                      _col("fecha", "Fecha", "fecha"), _col("descuento", "Descuento", "dinero"),
                                                                      _col("porcentaje", "%", "porcentaje"), _col("monto", "Ticket", "dinero")],
                        "filas": top[:50]}]}


def _c_traspasos(cfg, p):
    ini, fin, et = rango_periodo(p.get("periodo"), "mes")
    r = microsip.obtener_traspasos_entre_sucursales(cfg, ini, fin)
    tr = r.get("traspasos") or []
    filas = [{"folio": t.get("folio_traspaso"), "origen": t.get("origen"), "destino": t.get("destino") or "En tránsito",
              "fecha": t.get("fecha_envio"), "estado": "Recibido" if t.get("estado") == "recibido" else "En tránsito",
              "piezas": round(sum(i.get("cantidad") or 0 for i in t.get("items") or []), 2)} for t in tr]
    return {"subtitulo": et,
            "resumen": [{"etiqueta": "Traspasos", "valor": len(tr), "formato": "numero"},
                        {"etiqueta": "En tránsito", "valor": sum(1 for t in tr if t.get("estado") != "recibido"), "formato": "numero"}],
            "tablas": [{"titulo": "Traspasos", "columnas": [_col("folio", "Folio"), _col("origen", "Sale de"), _col("destino", "Llega a"),
                                                             _col("fecha", "Envío", "fecha"), _col("estado", "Estado"), _col("piezas", "Piezas", "numero")],
                        "filas": filas},
                       {"titulo": "Productos más traspasados", "columnas": [_col("nombre", "Artículo"), _col("clave", "Clave"),
                                                                           _col("cantidad_total", "Piezas", "numero"), _col("num_traspasos", "Traspasos", "numero")],
                        "filas": [{k: x.get(k) for k in ("nombre", "clave", "cantidad_total", "num_traspasos")} for x in r.get("top_productos") or []]}]}


def _vista_inventario(r, etiqueta_valor, clave_precio, titulo_precio):
    suc = r.get("por_sucursal") or []
    top = []
    for s in suc:
        for a in (s.get("top_articulos") or [])[:10]:
            top.append({"sucursal": s.get("sucursal"), "nombre": a.get("nombre"), "cantidad": a.get("cantidad"),
                        "precio": a.get(clave_precio), "valor_total": a.get("valor_total")})
    top.sort(key=lambda x: -(x.get("valor_total") or 0))
    return {"resumen": [{"etiqueta": etiqueta_valor, "valor": round(r.get("total_general") or 0, 2), "formato": "dinero"},
                        {"etiqueta": "Piezas", "valor": round(sum(s.get("unidades_totales") or 0 for s in suc), 2), "formato": "numero"}],
            "tablas": [{"titulo": "Por sucursal", "columnas": [_col("sucursal", "Sucursal"), _col("valor_total", "Valor", "dinero"),
                                                                _col("unidades_totales", "Piezas", "numero")],
                        "filas": [{k: s.get(k) for k in ("sucursal", "valor_total", "unidades_totales")} for s in suc]},
                       {"titulo": "Artículos que más valen", "columnas": [_col("nombre", "Artículo"), _col("sucursal", "Sucursal"),
                                                                         _col("cantidad", "Piezas", "numero"), _col("precio", titulo_precio, "dinero"),
                                                                         _col("valor_total", "Valor", "dinero")],
                        "filas": top[:50]}]}


def _c_inventario_costo(cfg, p):
    return _vista_inventario(microsip.obtener_valor_inventario_por_almacen(cfg, None), "Valor a costo", "costo_unitario", "Costo")


def _c_inventario_venta(cfg, p):
    return _vista_inventario(microsip.obtener_valor_inventario_precio_venta_por_almacen(cfg, None), "Valor a precio de venta",
                             "precio_unitario", "Precio")


def _c_articulos_peso(cfg, p):
    r = microsip.listar_articulos_peso(cfg, None, False)
    arts = r["articulos"]
    con = [a for a in arts if a["peso"]]
    return {"subtitulo": "Peso unitario capturado en Microsip (kg)",
            "resumen": [{"etiqueta": "Artículos activos", "valor": len(arts), "formato": "numero"},
                        {"etiqueta": "Con peso", "valor": len(con), "formato": "numero"},
                        {"etiqueta": "Sin peso", "valor": len(arts) - len(con), "formato": "numero"}],
            "tablas": [{"titulo": "Artículos con peso", "columnas": [_col("clave", "Clave"), _col("nombre", "Artículo"), _col("peso", "Peso (kg)", "numero")],
                        "filas": con}]}


def _c_sin_movimiento(cfg, p):
    r = microsip.obtener_articulos_sin_movimiento_por_almacen(cfg, None, None, "con_stock", None, True)
    v = _vista_inventario(r, "Valor detenido (precio de venta)", "precio_unitario", "Precio")
    v["tablas"] = v["tablas"][1:]
    v["tablas"][0]["titulo"] = "Artículos con existencia que nunca se han vendido"
    return v


def _c_unidades(cfg, p):
    """Unidades dentales en pedidos sin cancelar (ver microsip_unidades.py)."""
    import microsip_unidades
    ini, fin, et = rango_periodo(p.get("periodo"), "todo")
    r = microsip_unidades.reporte(cfg, ini, fin)
    res = r["resumen"]
    mc = res.get("mejor_cliente")
    return {"subtitulo": et,
            "descargas": [{"etiqueta": "PDF con gráficas", "icono": "productos", "ruta": "/api/microsip/unidades-vendidas/pdf",
                           "archivo": "unidades_dentales_vendidas"}],
            "resumen": [{"etiqueta": "Unidades vendidas", "valor": res["unidades"], "formato": "numero"},
                        {"etiqueta": "Pedidos", "valor": res["pedidos"], "formato": "numero"},
                        {"etiqueta": "Importe (sin IVA)", "valor": res["importe"], "formato": "dinero"},
                        {"etiqueta": "Mejor comprador", "valor": (f"{mc['cliente']} ({mc['unidades']:g})" if mc else "—"), "formato": "texto"}],
            "tablas": [{"titulo": "Mejores compradores", "columnas": [_col("lugar", "#"), _col("cliente", "Cliente"), _col("unidades", "Unidades", "numero"),
                                                                       _col("pedidos", "Pedidos", "numero"), _col("importe", "Importe", "dinero")],
                        "filas": [{k: c[k] for k in ("lugar", "cliente", "unidades", "pedidos", "importe")} for c in r["clientes"][:20]]},
                       {"titulo": "Por modelo", "columnas": [_col("marca", "Marca"), _col("modelo", "Modelo"), _col("unidades", "Unidades", "numero"),
                                                              _col("importe", "Importe", "dinero")],
                        "filas": [{k: m[k] for k in ("marca", "modelo", "unidades", "importe")} for m in r["por_modelo"]]},
                       {"titulo": "Por sucursal", "columnas": [_col("sucursal", "Sucursal"), _col("unidades", "Unidades", "numero"),
                                                                _col("importe", "Importe", "dinero")],
                        "filas": [{k: m[k] for k in ("sucursal", "unidades", "importe")} for m in r["por_sucursal"]]},
                       {"titulo": "Por almacén", "columnas": [_col("almacen", "Almacén"), _col("unidades", "Unidades", "numero"),
                                                               _col("importe", "Importe", "dinero")],
                        "filas": [{k: m[k] for k in ("almacen", "unidades", "importe")} for m in r["por_almacen"]]},
                       {"titulo": "Por estado de destino", "columnas": [_col("estado", "Estado"), _col("unidades", "Unidades", "numero"),
                                                                         _col("importe", "Importe", "dinero")],
                        "filas": [{k: m[k] for k in ("estado", "unidades", "importe")} for m in r["por_estado"]]},
                       {"titulo": "Por mes", "columnas": [_col("etiqueta", "Mes"), _col("unidades", "Unidades", "numero"),
                                                           _col("importe", "Importe", "dinero")],
                        "filas": [{k: m[k] for k in ("etiqueta", "unidades", "importe")} for m in reversed(r["por_mes"])]}]}


def _c_pedidos_pagos(cfg, p):
    """Pedidos pendientes con lo pagado (anticipos del cliente en Punto de Venta) y su orden de compra."""
    import microsip_pedidos_pagos as mpp
    ini, fin, et = rango_periodo(p.get("periodo"), "todo")
    suc = str(p.get("sucursal_venta") or "").strip()
    todas = suc in ("", "todas")
    solo_pend = str(p.get("estado") or "pendientes").strip() != "todos"
    r = mpp.reporte(cfg, None if todas else int(suc), ini, fin, solo_pendientes=solo_pend, pospuestas=p.get("_pospuestas"))
    ped = r["pedidos"]
    total = round(sum(x["total"] for x in ped), 2)
    pagado = round(sum(x["pagado"] for x in ped), 2)
    nombres_suc = {}
    if todas:
        try:
            nombres_suc = {s["sucursal_id"]: s["nombre"] for s in microsip.listar_sucursales_venta(cfg)}
        except Exception:
            pass
    filas = [{"folio": x["folio"], "fecha": _iso(x["fecha"]), "cliente": x["cliente"], "vendedor": x.get("vendedor", ""), "total": x["total"], "pagado": x["pagado"],
              "porcentaje": x["porcentaje"], "saldo": x["saldo"], "oc": x["oc"], "oc_envio": x.get("oc_envio", ""), "oc_enviada": x.get("oc_enviada", False), "oc_solo_mueble": x.get("oc_solo_mueble", False), "oc_mueble": x.get("oc_mueble", ""),
              "unidades": x.get("unidades", 0), "muebles": x.get("muebles", 0), "tipo_pedido": x.get("tipo_pedido", ""), "facturacion": x["facturacion"],
              "semaforo": x["semaforo"], "prioridad": x["prioridad"], "entrega": x["entrega"], "fecha_entrega": _iso(x["fecha_entrega"]),
              "dias_habiles": x["dias_habiles"], "urgente_sin_oc": x["urgente_sin_oc"],
              "docto_ve_id": x["docto_ve_id"], "pospuesta": x["pospuesta"], "posposiciones": x["posposiciones"],
              "fecha_entrega_microsip": _iso(x["fecha_entrega_microsip"]),
              "estatus": x.get("estatus", ""), "sucursal": nombres_suc.get(x.get("sucursal_id"), ""), "sucursal_id": x.get("sucursal_id"),
              "surtido_parcial": x.get("surtido_parcial", False), "faltan_det": x.get("faltan_det", []), "entregado_det": x.get("entregado_det", []),
              "articulos_total": x.get("articulos_total", 0), "unidades_det": x.get("unidades_det", []), "muebles_det": x.get("muebles_det", []),
              "tapiceria": x.get("tapiceria", ""), "observaciones": x.get("observaciones", ""), "obs_entrega": x.get("obs_entrega", ""),
              "faltan": ", ".join(f"{l['falta']:g} × {l['nombre']}" for l in x.get("faltan_det", [])) if x.get("surtido_parcial") else "",
              "color_unidad": " · ".join(u["color"] for u in x.get("unidades_det", []) if u["color"]),
              "pago_factura": x.get("pago_factura", ""),
              "fac_nivel": "mal" if any(f.get("pago_nivel") == "mal" for f in x.get("facturas", [])) else "warn" if any(f.get("pago_nivel") == "warn" for f in x.get("facturas", [])) else "ok",
              "modelo_mueble": " · ".join(m["modelo"] or m["nombre"] for m in x.get("muebles_det", []))} for x in ped]
    et = et if solo_pend else f"{et} · incluye pedidos ya surtidos"
    # Lo más urgente arriba: urgentes sin OC, urgentes con OC, próximos… y por días hábiles que faltan.
    filas.sort(key=lambda f: (f["prioridad"], not f["urgente_sin_oc"], f["dias_habiles"] if f["dias_habiles"] is not None else 99999))
    sub = f"Todas las sucursales · {et}" if todas else et
    if "→ entrega" not in (r.get("campo_entrega") or "") and ped:
        sub += " · Aviso: no encontré la fecha de entrega en los datos particulares del pedido" + (
            f" ({r['campo_entrega']})" if r.get("campo_entrega") else "")
    if r.get("errores"):
        sub = f"{et} · Aviso: no se pudo leer " + ", ".join(r["errores"])
    return {"subtitulo": sub,
            "campo_entrega": r.get("campo_entrega", ""),
            "resumen": [{"etiqueta": "Pedidos", "valor": len(ped), "formato": "numero"},
                        {"etiqueta": "🔴 Urgentes (≤20 días háb. o inmediata)", "valor": sum(1 for x in ped if x["prioridad"] == 1), "formato": "numero"},
                        {"etiqueta": "🔴 Urgentes sin orden de compra", "valor": sum(1 for x in ped if x["urgente_sin_oc"]), "formato": "numero"},
                        {"etiqueta": "🟡 Próximos (21–30 días háb.)", "valor": sum(1 for x in ped if x["prioridad"] == 2), "formato": "numero"},
                        {"etiqueta": "Pagados al 100%", "valor": sum(1 for x in ped if x["porcentaje"] >= 100), "formato": "numero"},
                        {"etiqueta": "Con abono parcial", "valor": sum(1 for x in ped if 0 < x["porcentaje"] < 100), "formato": "numero"},
                        {"etiqueta": "Sin pago", "valor": sum(1 for x in ped if x["pagado"] <= 0), "formato": "numero"},
                        {"etiqueta": "Con orden de compra", "valor": sum(1 for x in ped if x["tiene_oc"]), "formato": "numero"},
                        {"etiqueta": "✉ OC enviada al proveedor por correo", "valor": sum(1 for x in ped if x.get("oc_enviada")), "formato": "numero"},
                        {"etiqueta": "⚠ Con OC pero sin enviar por correo", "valor": sum(1 for x in ped if x["tiene_oc"] and not x.get("oc_enviada") and not x.get("oc_solo_mueble")), "formato": "numero"},
                        {"etiqueta": "🦷 Pedidos con unidad dental", "valor": sum(1 for x in ped if x.get("unidades")), "formato": "numero"},
                        {"etiqueta": "🪑 Pedidos con mueble", "valor": sum(1 for x in ped if x.get("muebles")), "formato": "numero"},
                        {"etiqueta": "⚠ Surtido incompleto (falta entregar algo)", "valor": sum(1 for x in ped if x.get("surtido_parcial")), "formato": "numero"},
                        {"etiqueta": "Con factura", "valor": sum(1 for x in ped if x["tiene_factura"]), "formato": "numero"},
                        {"etiqueta": "Con remisión", "valor": sum(1 for x in ped if x["tiene_remision"]), "formato": "numero"},
                        {"etiqueta": "Total pedidos (con IVA)", "valor": total, "formato": "dinero"},
                        {"etiqueta": "Pagado", "valor": pagado, "formato": "dinero"},
                        {"etiqueta": "% pagado", "valor": round(pagado * 100 / total, 1) if total else 0, "formato": "porcentaje"}],
            "tablas": [{"titulo": "Pedidos", "columnas": [_col("semaforo", "Prioridad"), _col("folio", "Pedido"), _col("fecha", "Fecha", "fecha"),
                                                           _col("cliente", "Cliente"), _col("vendedor", "Vendedor"), _col("tipo_pedido", "Unidad / mueble"), _col("entrega", "Entrega al cliente"),
                                                           *([_col("sucursal", "Sucursal")] if todas else []),
                                                           _col("total", "Total con IVA", "dinero"), _col("pagado", "Pagado", "dinero"),
                                                           _col("porcentaje", "% pagado", "porcentaje"), _col("saldo", "Falta", "dinero"),
                                                           _col("oc", "Orden de compra"), _col("oc_envio", "¿Se pidió al proveedor?"),
                                                           _col("facturacion", "Factura / remisión"), _col("pago_factura", "Pago de la factura"),
                                                           _col("faltan", "Falta por surtir"), _col("color_unidad", "Color de la unidad"),
                                                           _col("modelo_mueble", "Modelo del mueble"), _col("obs_entrega", "Observaciones (entregas)"),
                                                           *([] if solo_pend else [_col("estatus", "Estatus")])],
                        "filas": filas},
                       {"titulo": "Pagos (anticipos en Punto de Venta y Cuentas por Cobrar)", "columnas": [_col("pedido", "Pedido"), _col("cliente", "Cliente"),
                                                                                      _col("origen", "Origen"),
                                                                                      _col("ticket", "Ticket / cobro"), _col("fecha", "Fecha", "fecha"),
                                                                                      _col("forma", "Forma de cobro / concepto"),
                                                                                      _col("aplicado", "Aplicado", "dinero")],
                        "filas": [{**x, "fecha": _iso(x["fecha"])} for x in r["pagos"]]},
                       {"titulo": "Órdenes de compra encontradas", "columnas": [_col("pedido", "Pedido"), _col("oc", "Orden de compra"),
                                                                               _col("fecha", "Fecha", "fecha"), _col("estatus", "Estatus"),
                                                                               _col("tipo", "Tipo de OC"), _col("proveedor", "Proveedor"), _col("creada_por", "Creada por"),
                                                                               _col("envio", "¿Se envió por correo al proveedor?"),
                                                                               _col("enviado_el", "Enviada el"), _col("correo", "Correo(s)")],
                        "filas": [{"pedido": x["folio"], "oc": o["folio"], "fecha": _iso(o["fecha"]), "estatus": o["estatus"], "proveedor": o["proveedor"],
                                   "creada_por": o.get("creada_por", ""), "enviado": bool(o.get("enviado")),
                                   "tipo": "🪑 Mueble" if o.get("es_mueble") else "Producto", "es_mueble": bool(o.get("es_mueble")),
                                   "envio": "No aplica: OC de mueble (no se envía por correo)" if o.get("es_mueble") and not o.get("enviado")
                                            else ("Sí, se pidió al proveedor" if o.get("enviado") else "No se ha enviado por correo"),
                                   "enviado_el": o.get("enviado_el") or "", "correo": o.get("correo", "")}
                                  for x in ped for o in x["ordenes_compra"]]},
                       {"titulo": "Facturas y remisiones", "columnas": [_col("pedido", "Pedido"), _col("tipo", "Tipo"), _col("folio", "Folio"),
                                                                        _col("fecha", "Fecha", "fecha"), _col("total", "Total", "dinero"),
                                                                        _col("metodo", "Método (PUE/PPD)"), _col("condicion", "Condición de pago"),
                                                                        _col("vence", "Vence", "fecha"), _col("cobrado", "Cobrado", "dinero"),
                                                                        _col("saldo", "Saldo", "dinero"), _col("pago_estado", "Estado de pago")],
                        "filas": [{"pedido": x["folio"], "tipo": f["tipo"], "folio": f["folio"], "fecha": _iso(f["fecha"]), "total": f["total"],
                                   "metodo": f.get("metodo", ""), "condicion": f.get("condicion", ""), "vence": _iso(f["vence"]) if f.get("vence") else None,
                                   "cobrado": f.get("cobrado"), "saldo": f.get("saldo"), "pago_estado": f.get("pago_estado", ""), "pago_nivel": f.get("pago_nivel", "")}
                                  for x in ped for f in x["facturas"]]}]}


def _c_ordenes_compra(cfg, p):
    """Órdenes de compra del periodo: quién y cuándo se crearon y con qué documento se relacionan."""
    import microsip_oc_traza as oct
    ini, fin, et = rango_periodo(p.get("periodo"), "mes")
    if not ini:
        hoy = db.ahora().date()
        ini, fin, et = hoy.replace(day=1).isoformat(), (hoy + timedelta(days=1)).isoformat(), "Este mes"
    r = oct.reporte(cfg, ini, fin)
    oc = r["ordenes"]
    vivas = [x for x in oc if x["estatus_c"] != "C"]
    dias = [x["dias_a_recibir"] for x in oc if x["dias_a_recibir"] is not None]
    sub = et + (" · Aviso: " + "; ".join(r["avisos"]) if r["avisos"] else "")
    f = lambda v: _iso(v) if v else None
    return {"subtitulo": sub,
            "resumen": [{"etiqueta": "Órdenes de compra", "valor": len(oc), "formato": "numero"},
                        {"etiqueta": "Importe (sin canceladas)", "valor": round(sum(x["importe"] for x in vivas), 2), "formato": "dinero"},
                        {"etiqueta": "Con recepción o compra", "valor": sum(1 for x in oc if x["primer_doc"]), "formato": "numero"},
                        {"etiqueta": "Sin documento relacionado", "valor": sum(1 for x in vivas if not x["primer_doc"]), "formato": "numero"},
                        {"etiqueta": "Canceladas", "valor": sum(1 for x in oc if x["estatus_c"] == "C"), "formato": "numero"},
                        {"etiqueta": "Días promedio OC → recepción", "valor": round(sum(dias) / len(dias), 1) if dias else 0, "formato": "numero"},
                        {"etiqueta": "Personas que crearon OC", "valor": len(r["usuarios"]), "formato": "numero"}],
            "tablas": [{"titulo": "Órdenes de compra",
                        "columnas": [_col("folio", "OC"), _col("fecha", "Fecha OC", "fecha"), _col("creado", "Creada el"),
                                     _col("usuario", "Creada por"), _col("proveedor", "Proveedor"), _col("importe", "Importe", "dinero"),
                                     _col("estatus", "Estatus"), _col("pedido", "Pedido relacionado"),
                                     _col("primer_doc", "Primer documento relacionado"), _col("primer_fecha", "Fecha", "fecha"),
                                     _col("primer_usuario", "Lo hizo"), _col("dias_a_recibir", "Días", "numero"),
                                     _col("relacionado", "Todos los documentos relacionados")],
                        "filas": [{**x, "fecha": f(x["fecha"]), "primer_fecha": f(x["primer_fecha"]), "ultimo_fecha": f(x["ultimo_fecha"]),
                                   "fecha_entrega": f(x["fecha_entrega"])} for x in oc]},
                       {"titulo": "Documentos relacionados",
                        "columnas": [_col("oc", "OC"), _col("oc_fecha", "Fecha OC", "fecha"), _col("oc_usuario", "OC creada por"),
                                     _col("tipo", "Documento"), _col("folio", "Folio"), _col("viene_de", "Viene de"),
                                     _col("fecha", "Fecha", "fecha"), _col("creado", "Creado el"), _col("usuario", "Creado por"),
                                     _col("estatus", "Estatus"), _col("importe", "Importe", "dinero"), _col("dias_desde_oc", "Días desde la OC", "numero")],
                        "filas": [{**x, "oc_fecha": f(x["oc_fecha"]), "fecha": f(x["fecha"])} for x in r["relacionados"]]},
                       {"titulo": "Por persona",
                        "columnas": [_col("usuario", "Usuario Microsip"), _col("ocs", "OC creadas", "numero"), _col("importe", "Importe", "dinero"),
                                     _col("recibidas", "Con recepción/compra", "numero"), _col("sin_doc", "Sin documento", "numero"),
                                     _col("canceladas", "Canceladas", "numero"), _col("dias_prom", "Días prom. a recibir", "numero"),
                                     _col("primera", "Primera OC"), _col("ultima", "Última OC")],
                        "filas": r["usuarios"]}]}


# Consultas que ve el CEO en la app (Dirección → Consultas)
CONSULTAS = [
    {"clave": "ventas", "titulo": "Ventas por sucursal", "icono": "ventas",
     "descripcion": "Lo vendido en Punto de Venta por sucursal y forma de cobro.",
     "parametros": [{"clave": "periodo", "tipo": "periodo", "etiqueta": "Periodo", "defecto": "hoy"}], "fn": _c_ventas},
    {"clave": "corte", "titulo": "Corte del día", "icono": "caja",
     "descripcion": "Ventas, anticipos y pedidos de una sucursal.",
     "parametros": [{"clave": "sucursal_venta", "tipo": "sucursal_venta", "etiqueta": "Sucursal", "requerido": True},
                    {"clave": "periodo", "tipo": "periodo", "etiqueta": "Periodo", "defecto": "hoy"}], "fn": _c_corte},
    {"clave": "cajas", "titulo": "Ventas por caja", "icono": "caja",
     "descripcion": "Lo vendido en cada caja de un almacén.",
     "parametros": [{"clave": "almacen", "tipo": "almacen", "etiqueta": "Almacén", "requerido": True},
                    {"clave": "periodo", "tipo": "periodo", "etiqueta": "Periodo", "defecto": "hoy"}], "fn": _c_cajas},
    {"clave": "pedidos", "titulo": "Pedidos pendientes", "icono": "pedidos",
     "descripcion": "Pedidos de una sucursal con piezas por surtir.",
     "parametros": [{"clave": "sucursal_venta", "tipo": "sucursal_venta", "etiqueta": "Sucursal", "requerido": True},
                    {"clave": "periodo", "tipo": "periodo", "etiqueta": "Periodo", "defecto": "todo", "permite_todo": True,
                     "permite_rango": True}], "fn": _c_pedidos},
    {"clave": "pedidos_pagos", "titulo": "Pedidos: % pagado, orden de compra, factura y entrega", "icono": "pedidos",
     "descripcion": "Cuánto lleva pagado cada pedido (anticipos en Punto de Venta y en Cuentas por Cobrar), si ya tiene orden de compra y factura o remisión, y semáforo por la fecha de entrega al cliente (urgente a 20 días hábiles o entrega inmediata; usa «Fecha estimada de entrega» y «Entrega al doctor» de los datos particulares).",
     "parametros": [{"clave": "sucursal_venta", "tipo": "sucursal_venta_todas", "etiqueta": "Sucursal", "requerido": True,
                     "defecto": "todas"},
                    {"clave": "estado", "tipo": "estado_pedido", "etiqueta": "Pedidos", "defecto": "pendientes"},
                    {"clave": "periodo", "tipo": "periodo", "etiqueta": "Periodo", "defecto": "todo", "permite_todo": True,
                     "permite_rango": True}], "fn": _c_pedidos_pagos},
    {"clave": "descuentos", "titulo": "Descuentos otorgados", "icono": "descuento",
     "descripcion": "Cuánto se descontó por sucursal y los descuentos más altos.",
     "parametros": [{"clave": "periodo", "tipo": "periodo", "etiqueta": "Periodo", "defecto": "mes"}], "fn": _c_descuentos},
    {"clave": "traspasos", "titulo": "Traspasos entre sucursales", "icono": "traspaso",
     "descripcion": "Mercancía que se movió entre sucursales y lo que sigue en tránsito.",
     "parametros": [{"clave": "periodo", "tipo": "periodo", "etiqueta": "Periodo", "defecto": "mes"}], "fn": _c_traspasos},
    {"clave": "articulos_peso", "titulo": "Peso de los artículos", "icono": "inventario",
     "descripcion": "El peso unitario de cada artículo capturado en Microsip.", "parametros": [], "fn": _c_articulos_peso},
    {"clave": "inventario_costo", "titulo": "Valor del inventario (costo)", "icono": "inventario",
     "descripcion": "Cuánto vale lo que hay en cada sucursal, a costo.", "parametros": [], "fn": _c_inventario_costo},
    {"clave": "inventario_venta", "titulo": "Valor del inventario (venta)", "icono": "inventario",
     "descripcion": "Cuánto vale lo que hay en cada sucursal, a precio de venta.", "parametros": [], "fn": _c_inventario_venta},
    {"clave": "sin_movimiento", "titulo": "Artículos sin movimiento", "icono": "alerta",
     "descripcion": "Lo que tiene existencia pero nunca se ha vendido (dinero detenido).", "parametros": [], "fn": _c_sin_movimiento},
    {"clave": "unidades_vendidas", "titulo": "Unidades dentales vendidas", "icono": "ventas",
     "descripcion": "Unidades en pedidos sin cancelar: por modelo, sucursal, estado y mejores clientes.",
     "parametros": [{"clave": "periodo", "tipo": "periodo", "etiqueta": "Periodo", "defecto": "todo", "permite_todo": True,
                     "permite_rango": True}], "fn": _c_unidades},
    {"clave": "ordenes_compra", "titulo": "Órdenes de compra: quién, cuándo y con qué documento", "icono": "pedidos",
     "descripcion": "Quién creó cada orden de compra y a qué hora, y la recepción o compra con que se relacionó (quién y cuándo).",
     "parametros": [{"clave": "periodo", "tipo": "periodo", "etiqueta": "Periodo", "defecto": "mes", "permite_rango": True}],
     "fn": _c_ordenes_compra},
]


def lista_consultas():
    return [{k: v for k, v in c.items() if k != "fn"} for c in CONSULTAS]


def ejecutar(clave: str, cfg: dict, parametros: dict) -> dict:
    c = next((x for x in CONSULTAS if x["clave"] == clave), None)
    if not c:
        raise KeyError(clave)
    for p in c["parametros"]:
        if p.get("requerido") and not str(parametros.get(p["clave"]) or "").strip():
            raise ValueError(f"Falta elegir: {p['etiqueta']}")
    vista = c["fn"](cfg, parametros)
    vista.setdefault("subtitulo", None)
    vista["titulo"] = c["titulo"]
    return vista


def opciones(tipo: str, cfg: dict) -> list:
    if tipo == "periodo":
        return [{"valor": v, "etiqueta": e} for v, e in PERIODOS]
    if tipo == "sucursal_venta":
        return [{"valor": str(s["sucursal_id"]), "etiqueta": s["nombre"]} for s in microsip.listar_sucursales_venta(cfg)]
    if tipo == "sucursal_venta_todas":
        return [{"valor": "todas", "etiqueta": "Todas las sucursales"}] + opciones("sucursal_venta", cfg)
    if tipo == "estado_pedido":
        return [{"valor": "pendientes", "etiqueta": "Solo pendientes"},
                {"valor": "todos", "etiqueta": "Todos (incluye ya facturados / remisionados)"}]
    if tipo == "almacen":
        return [{"valor": str(a["almacen_id"]), "etiqueta": a["nombre"]} for a in microsip.listar_almacenes(cfg)]
    raise KeyError(tipo)
