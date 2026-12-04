"""Incapacidades en Microsip Nómina (Movimientos → Incapacidades).

La pantalla de Microsip pide: Empleado, Fecha, Folio (IMSS), Días, Ramo de seguro,
Tipo de riesgo, Secuela, Control, Porcentaje y Descripción. Las opciones de cada lista
van en el mismo orden que los catálogos del IMSS (SUA/IDSE):

  Ramo de seguro: 1 Riesgo de trabajo · 2 Enfermedad general · 3 Maternidad
  Tipo de riesgo: 1 Accidente de trabajo · 2 Accidente en trayecto · 3 Enfermedad de trabajo
  Secuela:        0 Ninguna · 1 Incapacidad temporal · 2 Valuación inicial provisional · …
  Control:        1 Única · 2 Inicial · 3 Subsecuente · 4 Alta médica o ST-2

No tenemos la documentación de la base de Microsip, así que, igual que con vacaciones,
la tabla, sus columnas y los códigos que acepta cada lista se leen del catálogo de
Firebird (restricciones CHECK / dominios). Si una lista no trae códigos declarados se
usan los del IMSS. RH puede corregir cualquier código desde la configuración
(rh_incap_codigos_json) sin tocar el programa. El diagnóstico hace un alta de prueba
y la deshace.
"""
import json
import re
from datetime import date, timedelta

import microsip_escritura as mse

fdb = mse.fdb

# (clave en la app, nombre en Microsip) en el orden de las listas de Microsip.
RAMOS = [("riesgo_trabajo", "Riesgo de trabajo"), ("enfermedad_general", "Enfermedad general"), ("maternidad", "Maternidad")]
RIESGOS = [("accidente_trabajo", "Accidente de trabajo"), ("accidente_trayecto", "Accidente en trayecto"),
           ("enfermedad_trabajo", "Enfermedad de trabajo")]
SECUELAS = [("ninguna", "Ninguna"), ("incapacidad_temporal", "Incapacidad temporal"),
            ("valuacion_inicial_provisional", "Valuación inicial provisional"),
            ("valuacion_inicial_definitiva", "Valuación inicial definitiva"), ("defuncion", "Defunción"),
            ("recaida", "Recaída"), ("valuacion_post_alta", "Valuación post. a la fecha de alta"),
            ("revaluacion_provisional", "Revaluación provisional"), ("recaida_sin_alta", "Recaída sin alta médica"),
            ("revaluacion_definitiva", "Revaluación definitiva")]
CONTROLES = [("unica", "Única"), ("inicial", "Inicial"), ("subsecuente", "Subsecuente"), ("alta_medica", "Alta médica o ST-2")]

# Código IMSS de la primera opción de cada lista (las demás siguen en orden).
_BASE_IMSS = {"ramo": 1, "tipo_riesgo": 1, "secuela": 0, "control": 1}
LISTAS = {"ramo": RAMOS, "tipo_riesgo": RIESGOS, "secuela": SECUELAS, "control": CONTROLES}
OPCIONES = {campo: [k for k, _ in lista] for campo, lista in LISTAS.items()}
NOMBRES = {campo: dict(lista) for campo, lista in LISTAS.items()}

_TABLAS = ("INCAPACIDADES", "INCAPACIDADES_EMP", "INCAPACIDADES_NOM")
_TEXTO = (14, 37, 40)  # CHAR, VARCHAR, CSTRING


def _a_fecha(v):
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def fecha_final(fecha_inicio, dias):
    """Las incapacidades cuentan días naturales: del inicio, `dias` días seguidos."""
    return _a_fecha(fecha_inicio) + timedelta(days=max(int(dias), 1) - 1)


# ------------------------------------------------------- estructura de Microsip

def _tabla(esq):
    for t in _TABLAS:
        if esq.columnas(t):
            return t
    esq.cur.execute("""SELECT TRIM(RDB$RELATION_NAME) FROM RDB$RELATIONS
                       WHERE COALESCE(RDB$SYSTEM_FLAG, 0) = 0 AND RDB$VIEW_BLR IS NULL
                         AND RDB$RELATION_NAME STARTING WITH 'INCAP' ORDER BY 1""")
    fila = esq.cur.fetchone()
    return fila[0] if fila else None


def _llave(esq, tabla):
    esq.cur.execute("""SELECT TRIM(S.RDB$FIELD_NAME) FROM RDB$RELATION_CONSTRAINTS RC
                       JOIN RDB$INDEX_SEGMENTS S ON S.RDB$INDEX_NAME = RC.RDB$INDEX_NAME
                       WHERE RC.RDB$RELATION_NAME = ? AND RC.RDB$CONSTRAINT_TYPE = 'PRIMARY KEY'
                       ORDER BY S.RDB$FIELD_POSITION""", (tabla,))
    filas = [r[0] for r in esq.cur.fetchall()]
    if len(filas) == 1:
        return filas[0]
    cols = esq.columnas(tabla)
    return next((c for c in ("INCAPACIDAD_ID", "INCAPACIDADES_ID", "INCAP_ID") if c in cols), None)


def _columnas_roles(cols):
    """Qué columna de Microsip guarda cada dato (por nombre, sin depender del orden)."""
    nombres = list(cols)

    def una(*exactas, contiene=None, excluir=()):
        for e in exactas:
            if e in cols:
                return e
        if contiene:
            for c in nombres:
                if contiene in c and not any(x in c for x in excluir):
                    return c
        return None

    fecha = una("FECHA", "FECHA_INICIAL", "FECHA_INICIO", "FECHA_INI")
    if not fecha:
        fecha = next((c for c in nombres if c.startswith("FECHA") and cols[c]["tipo"] in (12, 35)
                      and not any(x in c for x in ("HORA", "CREAC", "MODIF", "FIN", "REG", "ALTA"))), None)
    return {
        "empleado": una("EMPLEADO_ID"),
        "fecha": fecha,
        "folio": una("FOLIO", contiene="FOLIO"),
        "dias": una("DIAS", "DIAS_INCAPACIDAD", contiene="DIAS", excluir=("FECHA",)),
        "ramo": una("RAMO_SEGURO", "RAMO", contiene="RAMO"),
        "tipo_riesgo": una("TIPO_RIESGO", contiene="RIESGO"),
        "secuela": una("SECUELA", contiene="SECUELA"),
        "control": una("CONTROL", "CONTROL_INCAPACIDAD", contiene="CONTROL"),
        "porcentaje": una("PORCENTAJE", "PORC_INCAPACIDAD", contiene="PORC"),
        "descripcion": una("DESCRIPCION", "NOTAS", "OBSERVACIONES", contiene="DESCRIP"),
    }


def _literales(texto):
    """Valores dentro de IN (...) o comparaciones = de una restricción CHECK, en su orden."""
    if not texto:
        return []
    m = re.search(r"\bIN\s*\(([^)]*)\)", texto, re.I)
    parte = m.group(1) if m else texto
    vals = re.findall(r"'([^']*)'|(?<![\w.])(-?\d+)(?![\w.])", parte)
    salida = []
    for s, n in vals:
        v = s if s != "" or n == "" else n
        if v not in salida:
            salida.append(v)
    return salida


def _checks(esq, tabla, cols):
    """{columna: [valores permitidos]} leído de restricciones CHECK de la tabla y de los dominios."""
    res = {}
    esq.cur.execute("""SELECT T.RDB$TRIGGER_SOURCE FROM RDB$RELATION_CONSTRAINTS RC
                       JOIN RDB$CHECK_CONSTRAINTS CC ON CC.RDB$CONSTRAINT_NAME = RC.RDB$CONSTRAINT_NAME
                       JOIN RDB$TRIGGERS T ON T.RDB$TRIGGER_NAME = CC.RDB$TRIGGER_NAME
                       WHERE RC.RDB$RELATION_NAME = ? AND RC.RDB$CONSTRAINT_TYPE = 'CHECK'""", (tabla,))
    fuentes = [str(r[0] or "") for r in esq.cur.fetchall()]
    for col in cols:
        for f in fuentes:
            if re.search(rf"\b{re.escape(col)}\b", f, re.I):
                # Solo el pedazo que habla de esta columna (una restricción puede cubrir varias).
                trozo = re.search(rf"\b{re.escape(col)}\b\s*IN\s*\([^)]*\)", f, re.I)
                vals = _literales(trozo.group(0) if trozo else f)
                if vals:
                    res[col] = vals
                    break
    esq.cur.execute("""SELECT TRIM(RF.RDB$FIELD_NAME), F.RDB$VALIDATION_SOURCE
                       FROM RDB$RELATION_FIELDS RF JOIN RDB$FIELDS F ON F.RDB$FIELD_NAME = RF.RDB$FIELD_SOURCE
                       WHERE RF.RDB$RELATION_NAME = ? AND F.RDB$VALIDATION_SOURCE IS NOT NULL""", (tabla,))
    for col, src in esq.cur.fetchall():
        if col not in res:
            vals = _literales(str(src or ""))
            if vals:
                res[col] = vals
    return res


def _convertir(valor, coldef):
    if coldef and coldef["tipo"] in _TEXTO:
        return str(valor)
    try:
        return int(valor)
    except (TypeError, ValueError):
        return valor


def _codigos(esq, tabla, roles, extra=None):
    """{campo: {opcion: código}} para ramo, tipo de riesgo, secuela y control, y de dónde salió."""
    cols = esq.columnas(tabla)
    checks = _checks(esq, tabla, cols)
    extra = extra or {}
    codigos, origen = {}, {}
    for campo, opciones in OPCIONES.items():
        col = roles.get(campo)
        if not col:
            continue
        coldef = cols.get(col)
        declarados = checks.get(col) or []
        if len(declarados) >= len(opciones) and campo != "secuela" or (campo == "secuela" and len(declarados) >= 2):
            mapa = {op: _convertir(declarados[i], coldef) for i, op in enumerate(opciones) if i < len(declarados)}
            origen[campo] = "restricción de Microsip"
        else:
            base = _BASE_IMSS[campo]
            mapa = {op: _convertir(base + i, coldef) for i, op in enumerate(opciones)}
            origen[campo] = "catálogo IMSS"
        for op, cod in (extra.get(campo) or {}).items():
            if op in opciones and cod not in (None, ""):
                mapa[op] = _convertir(cod, coldef)
                origen[campo] = "configuración de RH"
        codigos[campo] = mapa
    return codigos, origen, checks


def _extra(config):
    try:
        return json.loads(config.get("rh_incap_codigos_json") or "{}") or {}
    except Exception:
        return {}


def _empleado(esq, numero):
    return esq.fila("SELECT FIRST 1 EMPLEADO_ID, NUMERO, NOMBRE_COMPLETO FROM EMPLEADOS WHERE NUMERO = ?",
                    (str(numero).strip(),))


def normalizar(datos):
    """Completa y valida lo que se manda a Microsip. Regresa un dict limpio o lanza ValueError."""
    ramo = (datos.get("ramo") or "").strip()
    if ramo not in OPCIONES["ramo"]:
        raise ValueError("Elige el ramo de seguro: riesgo de trabajo, enfermedad general o maternidad.")
    tipo_riesgo = (datos.get("tipo_riesgo") or "").strip() or None
    if ramo == "riesgo_trabajo":
        if tipo_riesgo not in OPCIONES["tipo_riesgo"]:
            raise ValueError("En un riesgo de trabajo indica el tipo: accidente de trabajo, en trayecto o enfermedad de trabajo.")
    else:
        tipo_riesgo = None
    secuela = (datos.get("secuela") or "").strip() or ("incapacidad_temporal" if ramo == "riesgo_trabajo" else "ninguna")
    if secuela not in OPCIONES["secuela"]:
        raise ValueError("Secuela inválida.")
    control = (datos.get("control") or "").strip() or "unica"
    if control not in OPCIONES["control"]:
        raise ValueError("Control inválido (única, inicial, subsecuente o alta médica).")
    folio = re.sub(r"\s+", "", str(datos.get("folio") or "")).upper()
    if not re.fullmatch(r"[A-Z0-9-]{4,20}", folio):
        raise ValueError("Escribe el folio de la incapacidad del IMSS tal como viene en el papel (ej. YWT4457).")
    try:
        dias = int(datos.get("dias") or 0)
    except (TypeError, ValueError):
        dias = 0
    if dias < 1 or dias > 365:
        raise ValueError("Los días de incapacidad deben ser entre 1 y 365.")
    return {"ramo": ramo, "tipo_riesgo": tipo_riesgo, "secuela": secuela, "control": control,
            "folio": folio, "dias": dias}


# ------------------------------------------------------- alta / baja

def _registrar(esq, config, empleado_id, fecha, datos, descripcion):
    tabla = _tabla(esq)
    if not tabla:
        raise mse.ErrorMicrosip("Incapacidades", "no encontré la tabla de incapacidades en esta base de Microsip")
    cols = esq.columnas(tabla)
    roles = _columnas_roles(cols)
    faltan = [r for r in ("empleado", "fecha", "dias") if not roles.get(r)]
    if faltan:
        raise mse.ErrorMicrosip("Incapacidades", f"no encontré en {tabla} las columnas de {', '.join(faltan)}")
    codigos, _, _ = _codigos(esq, tabla, roles, _extra(config))
    id_col = _llave(esq, tabla)

    if roles.get("folio"):
        previa = esq.fila(f"SELECT FIRST 1 * FROM {tabla} WHERE {roles['folio']} = ?", (datos["folio"],))
        if previa:
            if previa.get(roles["empleado"]) == empleado_id and id_col:
                return {"incapacidad_id": previa[id_col], "ya_existia": True, "tabla": tabla}
            raise mse.ErrorMicrosip("Incapacidades", f"ya existe en Microsip otra incapacidad con el folio {datos['folio']}")

    plantilla = esq.fila(f"SELECT FIRST 1 * FROM {tabla} ORDER BY {roles['fecha']} DESC") or {}
    valores = {roles["empleado"]: empleado_id, roles["fecha"]: _a_fecha(fecha), roles["dias"]: int(datos["dias"])}
    if roles.get("folio"):
        valores[roles["folio"]] = datos["folio"]
    for campo in ("ramo", "secuela", "control", "tipo_riesgo"):
        col = roles.get(campo)
        if not col:
            continue
        op = datos.get(campo)
        if op is None:
            # Sin tipo de riesgo (enfermedad general / maternidad): vacío si Microsip lo permite.
            if cols[col]["obligatoria"] and not cols[col]["default"]:
                valores[col] = codigos[campo][OPCIONES[campo][0]]
            continue
        valores[col] = codigos[campo][op]
    if roles.get("porcentaje"):
        valores[roles["porcentaje"]] = 0
    if roles.get("descripcion"):
        valores[roles["descripcion"]] = mse._txt(descripcion, 200)
    for c, v in (("USUARIO_CREADOR", esq.usuario), ("USUARIO_ULT_MODIF", esq.usuario),
                 ("FECHA_HORA_CREACION", mse._ahora()), ("FECHA_HORA_ULT_MODIF", mse._ahora())):
        if c in cols:
            valores[c] = v
    for c in ("FECHA_FIN", "FECHA_FINAL", "FECHA_TERMINO"):
        if c in cols and c != roles["fecha"]:
            valores[c] = fecha_final(fecha, datos["dias"])
    try:
        nuevo = mse._insertar(esq, tabla, valores, plantilla, (), id_col, "ID_DOCTOS" if id_col else None)
    except fdb.DatabaseError as e:
        raise mse.ErrorMicrosip("Incapacidades (alta)", mse._error_fb(e))
    return {"incapacidad_id": nuevo, "ya_existia": False, "tabla": tabla,
            "valores": {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in valores.items()}}


def registrar_incapacidad(config, *, numero_empleado, fecha, datos, descripcion=None, usuario=None, probar=False):
    datos = normalizar(datos)
    con = mse._conectar(config)
    try:
        esq = mse._Esquema(con.cursor(), usuario)
        emp = _empleado(esq, numero_empleado)
        if not emp:
            raise mse.ErrorMicrosip("Empleado", f"no existe el empleado número {numero_empleado} en Microsip")
        r = _registrar(esq, config, emp["EMPLEADO_ID"], fecha, datos, descripcion)
        if probar:
            con.rollback()
        else:
            con.commit()
        r.update(empleado=(emp.get("NOMBRE_COMPLETO") or "").strip(), probado=probar)
        return r
    except fdb.DatabaseError as e:
        con.rollback()
        raise mse.ErrorMicrosip("Microsip", mse._error_fb(e))
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def cancelar_incapacidad(config, *, incapacidad_id, numero_empleado=None, usuario=None):
    """Borra de Microsip una incapacidad que se registró desde la app."""
    con = mse._conectar(config)
    try:
        esq = mse._Esquema(con.cursor(), usuario)
        tabla = _tabla(esq)
        id_col = _llave(esq, tabla) if tabla else None
        if not id_col:
            raise mse.ErrorMicrosip("Incapacidades", "no encontré la tabla de incapacidades o su folio interno")
        fila = esq.fila(f"SELECT FIRST 1 * FROM {tabla} WHERE {id_col} = ?", (incapacidad_id,))
        if not fila:
            raise mse.ErrorMicrosip("Incapacidades", f"la incapacidad {incapacidad_id} ya no existe en Microsip (¿la borraron allá?)")
        emp = _empleado(esq, numero_empleado) if numero_empleado else None
        if emp and fila.get("EMPLEADO_ID") not in (None, emp["EMPLEADO_ID"]):
            raise mse.ErrorMicrosip("Incapacidades", "esa incapacidad de Microsip es de otro empleado; no se tocó")
        try:
            esq.cur.execute(f"DELETE FROM {tabla} WHERE {id_col} = ?", (incapacidad_id,))
        except fdb.DatabaseError as e:
            raise mse.ErrorMicrosip("Incapacidades (borrar)", mse._error_fb(e))
        con.commit()
        return {"borrada": incapacidad_id}
    except fdb.DatabaseError as e:
        con.rollback()
        raise mse.ErrorMicrosip("Microsip", mse._error_fb(e))
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _legible(v):
    if v is None:
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v).strip()


def diagnostico(config, numero_empleado=None):
    """Cómo guarda Microsip las incapacidades: tabla, columnas, qué columna es cada dato,
    códigos de cada lista (y de dónde salieron) y los últimos registros. Con un número de
    empleado hace un alta de prueba (enfermedad general, 1 día) y la DESHACE."""
    r = {"pasos": [], "ok": False, "tabla": None, "columnas": [], "roles": {}, "codigos": {}, "origen_codigos": {},
         "restricciones": {}, "ultimos": []}

    def paso(nombre, ok, detalle=""):
        r["pasos"].append({"paso": nombre, "ok": ok, "detalle": detalle})
        return ok

    try:
        con = mse._conectar(config)
    except Exception as e:
        paso("Conectar con el usuario de escritura", False, mse._error_fb(e) if isinstance(e, fdb.DatabaseError) else str(e))
        return r
    paso("Conectar con el usuario de escritura", True, config.get("microsip_escritura_usuario") or config.get("microsip_usuario"))
    try:
        esq = mse._Esquema(con.cursor())
        tabla = _tabla(esq)
        if not paso("Tabla de incapacidades", bool(tabla), tabla or "No existe ninguna tabla INCAP*"):
            return r
        r["tabla"] = tabla
        cols = esq.columnas(tabla)
        r["columnas"] = [{"nombre": c, "tipo": d["tipo"], "largo": d["largo"],
                          "obligatoria": bool(d["obligatoria"] and not d["default"])} for c, d in cols.items()]
        roles = _columnas_roles(cols)
        r["roles"] = roles
        r["llave"] = _llave(esq, tabla)
        paso("Columnas", True, ", ".join(f"{k}={v}" for k, v in roles.items() if v) + f" · llave={r['llave']}")
        codigos, origen, checks = _codigos(esq, tabla, roles, _extra(config))
        r["codigos"] = {campo: {NOMBRES[campo][op]: cod for op, cod in mapa.items()} for campo, mapa in codigos.items()}
        r["origen_codigos"] = origen
        r["restricciones"] = checks
        paso("Códigos de las listas", True, "; ".join(f"{c}: {origen[c]}" for c in origen))
        esq.cur.execute(f"SELECT FIRST 5 * FROM {tabla} ORDER BY {roles['fecha'] or 1} DESC")
        nombres = [d[0].strip() for d in esq.cur.description]
        r["ultimos"] = [{k: _legible(v) for k, v in zip(nombres, fila)} for fila in esq.cur.fetchall()]
        # Cómo se leen los registros que ya existen con estos códigos (para comprobarlos a ojo).
        inverso = {campo: {str(cod): NOMBRES[campo][op] for op, cod in mapa.items()} for campo, mapa in codigos.items()}
        r["ultimos_leidos"] = [{campo: inverso[campo].get(str(f.get(roles[campo]) or "").strip(), f.get(roles[campo]))
                                for campo in inverso if roles.get(campo)} for f in r["ultimos"]]
        esq.cur.execute("""SELECT TRIM(RDB$TRIGGER_NAME), RDB$TRIGGER_TYPE FROM RDB$TRIGGERS
                           WHERE RDB$RELATION_NAME = ? AND COALESCE(RDB$TRIGGER_INACTIVE, 0) = 0
                             AND COALESCE(RDB$SYSTEM_FLAG, 0) = 0""", (tabla,))
        paso("Triggers", True, ", ".join(f"{n} ({t})" for n, t in esq.cur.fetchall()) or "Ninguno")
        if not numero_empleado:
            paso("Prueba de alta", True, "Escribe un número de empleado para probar el alta (se deshace).")
            r["ok"] = True
            return r
        emp = _empleado(esq, numero_empleado)
        if not paso("Empleado de prueba", bool(emp), (emp.get("NOMBRE_COMPLETO") or "").strip() if emp else f"No existe el número {numero_empleado}"):
            return r
        prueba = _registrar(esq, config, emp["EMPLEADO_ID"], date.today(),
                            normalizar({"ramo": "enfermedad_general", "folio": "PRUEBA01", "dias": 1}),
                            "PRUEBA TICKETS-TI (se deshace)")
        paso("Alta de prueba (deshecha)", True, json.dumps(prueba.get("valores"), ensure_ascii=False, default=str))
        r["ok"] = True
    except mse.ErrorMicrosip as e:
        paso(e.paso, False, e.detalle)
    except fdb.DatabaseError as e:
        paso("Microsip", False, mse._error_fb(e))
    except Exception as e:
        paso("Error", False, str(e))
    finally:
        try:
            con.rollback()
        except Exception:
            pass
        con.close()
    return r
