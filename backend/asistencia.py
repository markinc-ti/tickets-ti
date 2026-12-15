"""Asistencia (checador ZKTeco / BioTime Pro) para RH.

- Las checadas llegan de dos formas:
  1) El programa biotime_sync.ps1 que corre en la PC de BioTime (cada 5 min
     lee la API local de BioTime y las manda a /api/rh/checadas/sync).
  2) Importando el archivo que se exporta de BioTime (Excel o CSV).
- Con el horario de cada empleado se calculan entrada, salida, horas,
  retardos y faltas (las faltas con incidencia aprobada o vacaciones salen
  como justificadas).
"""
import csv
import io
import re
import unicodedata
from datetime import date, datetime, time, timedelta

HORARIO_DEFAULT = {"hora_entrada": "09:00", "hora_salida": "18:00", "dias": "1,2,3,4,5,6", "tolerancia_min": 5, "comida_min": 60}
NOMBRES_DIA = ["", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def horario_del_dia(h, dia_semana):
    """(hora_entrada, hora_salida, comida_min) que aplican ese día de la semana (1=lun … 7=dom).
    h["por_dia"] = {"5": {"hora_entrada": "08:00", "hora_salida": "14:00", "comida_min": 0}, …}
    cambia el horario solo esos días (ej. lunes a jueves uno, viernes otro, sábado otro)."""
    pd = ((h or {}).get("por_dia") or {}).get(str(dia_semana)) or {}
    comida = pd.get("comida_min")
    return (pd.get("hora_entrada") or h["hora_entrada"], pd.get("hora_salida") or h["hora_salida"],
            int(h.get("comida_min") or 0) if comida is None else int(comida))


def como_practicante(e):
    """Practicante: los días que no vino no son falta y no hay retardos; se queda el registro de cuándo vino."""
    e["practicante"] = True
    r = e["resumen"]
    for d in e["dias"]:
        if d["estatus"] in ("falta", "sin_conexion"):
            d["estatus"], d["motivo"] = "dia_no_laboral", "Practicante: no vino"
        elif d["estatus"] == "retardo":
            d["estatus"], d["minutos_retardo"] = "puntual", 0
    r["faltas"] = r["retardos"] = r["minutos_retardo"] = 0


def elegir_turno(turnos, primera_checada=None):
    """El turno cuya entrada está más cerca de la primera checada (A 8:30 / B 10:00 → antes de 9:15 es A).
    Sin checada: el que sale más tarde."""
    if primera_checada is None:
        return max(turnos, key=lambda t: a_minutos(t["hora_salida"]))
    m = primera_checada.hour * 60 + primera_checada.minute
    return min(turnos, key=lambda t: (abs(a_minutos(t["hora_entrada"]) - m), a_minutos(t["hora_entrada"])))


def unir_reportes(partes):
    """Une reportes de tramos de fechas seguidos (cada uno calculado con su juego de horarios)."""
    if len(partes) == 1:
        return partes[0]
    por_id, orden = {}, []
    for p in partes:
        for e in p["empleados"]:
            if e["usuario_id"] not in por_id:
                por_id[e["usuario_id"]] = {**e, "dias": list(e["dias"]), "resumen": dict(e["resumen"])}
                orden.append(e["usuario_id"])
            else:
                x = por_id[e["usuario_id"]]
                x["dias"] += e["dias"]
                for k, v in e["resumen"].items():
                    x["resumen"][k] = (x["resumen"].get(k) or 0) + (v or 0)
                # El horario que se muestra es el del tramo más reciente.
                x["horario"], x["origen_horario"], x["tiene_horario_propio"] = e["horario"], e["origen_horario"], e["tiene_horario_propio"]
    empleados = [por_id[i] for i in orden]
    empleados.sort(key=lambda r: (-(r["resumen"]["faltas"] + r["resumen"]["retardos"]), r["nombre"] or ""))
    sin = {}
    for p in partes:
        for c in p["codigos_sin_empleado"]:
            if c["codigo"] in sin:
                sin[c["codigo"]]["checadas"] += c["checadas"]
            else:
                sin[c["codigo"]] = dict(c)
    return {"empleados": empleados, "codigos_sin_empleado": sorted(sin.values(), key=lambda x: x["codigo"])}


def texto_horario(h):
    """'08:00-18:00 · Vie 08:00-15:00 · Sáb 08:00-13:00' para mostrar/exportar."""
    t = (" / ".join(f"Turno {x['nombre']} {x['hora_entrada']}-{x['hora_salida']}" for x in h["turnos"])
         if h.get("turnos") else f"{h['hora_entrada']}-{h['hora_salida']}")
    for k, v in sorted(((h or {}).get("por_dia") or {}).items()):
        if str(k).isdigit() and 1 <= int(k) <= 7 and v:
            t += f" · {NOMBRES_DIA[int(k)]} {v.get('hora_entrada') or h['hora_entrada']}-{v.get('hora_salida') or h['hora_salida']}"
    return t


def normalizar_codigo(codigo) -> str:
    """Número de empleado comparable: sin espacios ni ceros a la izquierda."""
    c = str(codigo or "").strip()
    if re.fullmatch(r"\d+(\.0+)?", c):
        c = c.split(".")[0].lstrip("0") or "0"
    return c.upper()


def _sin_acentos(t: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", str(t or "")) if unicodedata.category(ch) != "Mn").lower().strip()


# ---------- Fechas ----------

def a_datetime(valor, fecha_aparte=None):
    """Convierte lo que venga del archivo/API a datetime. Formatos de México
    (día/mes/año) cuando hay ambigüedad."""
    if isinstance(valor, datetime):
        return valor.replace(tzinfo=None, microsecond=0)
    if isinstance(valor, time) and fecha_aparte is not None:
        f = a_fecha(fecha_aparte)
        return datetime.combine(f, valor.replace(microsecond=0)) if f else None
    texto = str(valor or "").strip()
    if fecha_aparte is not None and texto:
        f = a_fecha(fecha_aparte)
        h = _a_hora(texto)
        return datetime.combine(f, h) if f and h else None
    if not texto:
        return None
    texto = texto.replace("T", " ").split("+")[0].split(".")[0].strip()
    texto = re.sub(r"\s*(a\.?\s?m\.?|p\.?\s?m\.?)$", lambda m: " " + ("PM" if "p" in m.group(1).lower() else "AM"), texto, flags=re.I)
    formatos = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M",
                "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M",
                "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M %p", "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p",
                "%d/%m/%y %H:%M", "%d/%m/%y %H:%M:%S"]
    for fmt in formatos:
        try:
            return datetime.strptime(texto, fmt)
        except ValueError:
            continue
    return None


def a_fecha(valor):
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or "").strip().split(" ")[0].split("T")[0]
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def _a_hora(valor):
    if isinstance(valor, time):
        return valor.replace(microsecond=0)
    texto = str(valor or "").strip().upper()
    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p"):
        try:
            return datetime.strptime(texto, fmt).time()
        except ValueError:
            continue
    return None


def a_minutos(hhmm: str) -> int:
    h, m = (hhmm or "00:00").split(":")[:2]
    return int(h) * 60 + int(m)


# ---------- Importar archivo de BioTime ----------

def _rol_columna(encabezado: str):
    e = _sin_acentos(encabezado)
    e = re.sub(r"\s+", " ", e)
    if not e:
        return None
    if e in ("punch time", "hora de marcaje", "fecha y hora", "fecha/hora", "fecha hora", "marcaje",
             "datetime", "date time", "hora de checada", "checada", "fecha de marcaje", "hora de registro") \
            or ("punch" in e and "time" in e) or ("marcaje" in e and "hora" in e):
        return "fecha_hora"
    if e in ("date", "fecha", "dia", "fecha de checada"):
        return "fecha"
    if e in ("time", "hora"):
        return "hora"
    if e in ("employee id", "emp code", "emp_code", "personnel id", "id de empleado", "id empleado",
             "no. empleado", "no empleado", "numero de empleado", "num. empleado", "codigo", "codigo de empleado",
             "id de personal", "id personal", "id", "no.", "ac-no.", "ac no", "user id", "id de usuario") \
            or ("empleado" in e and ("id" in e or "num" in e or "no" in e.split())) or ("personnel" in e and "id" in e):
        return "codigo"
    if e in ("first name", "nombre", "nombre(s)", "name", "nombre completo", "full name"):
        return "nombre"
    if e in ("last name", "apellido", "apellidos"):
        return "apellido"
    if e in ("punch state", "estado de marcaje", "estado", "state", "tipo de marcaje", "tipo", "estado de checada"):
        return "tipo"
    if e in ("device name", "terminal", "dispositivo", "nombre del dispositivo", "terminal alias", "device",
             "alias del dispositivo", "serial number", "numero de serie", "terminal sn"):
        return "dispositivo"
    if e in ("area", "area name", "nombre del area", "area alias", "sucursal"):
        return "area"
    return None


def _filas_de_archivo(datos: bytes, nombre: str):
    nombre = (nombre or "").lower()
    if datos[:2] == b"PK" or nombre.endswith((".xlsx", ".xlsm")):
        import openpyxl
        libro = openpyxl.load_workbook(io.BytesIO(datos), read_only=True, data_only=True)
        for hoja in libro.worksheets:
            filas = [list(r) for r in hoja.iter_rows(values_only=True)]
            if any(any(c not in (None, "") for c in f) for f in filas):
                yield filas
        return
    if datos[:4] == b"\xd0\xcf\x11\xe0" or nombre.endswith(".xls"):
        raise ValueError("Ese archivo es de Excel viejo (.xls). En BioTime expórtalo como Excel (.xlsx) o CSV.")
    texto = None
    for cod in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            texto = datos.decode(cod)
            if "\x00" not in texto:
                break
        except UnicodeDecodeError:
            continue
    muestra = texto[:4000]
    try:
        dialecto = csv.Sniffer().sniff(muestra, delimiters=",;\t|")
    except csv.Error:
        dialecto = csv.excel
    yield [list(r) for r in csv.reader(io.StringIO(texto), dialecto)]


def leer_archivo_biotime(datos: bytes, nombre: str) -> list:
    """Regresa [{codigo, nombre, fecha_hora (datetime), tipo, dispositivo, area}]."""
    checadas = []
    hubo_tabla = False
    for filas in _filas_de_archivo(datos, nombre):
        # El encabezado puede no estar en la primera fila (los reportes traen título)
        idx, roles = None, None
        for i, fila in enumerate(filas[:25]):
            r = [_rol_columna(str(c or "")) for c in fila]
            if "codigo" in r and ("fecha_hora" in r or ("fecha" in r and "hora" in r)):
                idx, roles = i, r
                break
        if idx is None:
            continue
        hubo_tabla = True
        col = {}
        for j, rol in enumerate(roles):
            if rol and rol not in col:
                col[rol] = j
        for fila in filas[idx + 1:]:
            get = lambda k: fila[col[k]] if k in col and col[k] < len(fila) else None
            codigo = normalizar_codigo(get("codigo"))
            if not codigo or codigo in ("0", "NONE"):
                continue
            if "fecha_hora" in col:
                fh = a_datetime(get("fecha_hora"))
            else:
                fh = a_datetime(get("hora"), fecha_aparte=get("fecha"))
            if not fh:
                continue
            nombre_c = " ".join(str(x).strip() for x in (get("nombre"), get("apellido")) if x not in (None, ""))
            checadas.append({
                "codigo": codigo, "nombre": nombre_c or None, "fecha_hora": fh,
                "tipo": (str(get("tipo")).strip() or None) if get("tipo") not in (None, "") else None,
                "dispositivo": (str(get("dispositivo")).strip() or None) if get("dispositivo") not in (None, "") else None,
                "area": (str(get("area")).strip() or None) if get("area") not in (None, "") else None,
            })
    if not hubo_tabla:
        raise ValueError("No encontré las columnas del reporte (se necesitan al menos el número de empleado y la fecha/hora de la checada). "
                         "En BioTime usa Asistencia → Transacciones → Exportar.")
    return checadas


# Estados del checador ZKTeco (columna 3 del ATTLOG del protocolo ADMS).
ESTADOS_ADMS = {"0": "Entrada", "1": "Salida", "2": "Salida descanso", "3": "Entrada descanso",
                "4": "Entrada T.E.", "5": "Salida T.E."}


def leer_attlog(texto: str, dispositivo=None, area=None):
    """Renglones ATTLOG que manda el checador por ADMS:
    PIN<TAB>AAAA-MM-DD HH:MM:SS<TAB>estado<TAB>verificación<TAB>...
    Regresa (checadas, renglones_malos)."""
    checadas, malos = [], 0
    for linea in (texto or "").replace("\r", "").split("\n"):
        if not linea.strip():
            continue
        partes = linea.split("\t")
        if len(partes) < 2:
            partes = linea.split()
            if len(partes) >= 3:
                partes = [partes[0], partes[1] + " " + partes[2]] + partes[3:]
        codigo = normalizar_codigo(partes[0]) if partes else ""
        try:
            fh = datetime.strptime(partes[1].strip()[:19], "%Y-%m-%d %H:%M:%S")
        except (ValueError, IndexError):
            fh = None
        if not codigo or not fh:
            malos += 1
            continue
        estado = partes[2].strip() if len(partes) > 2 else ""
        checadas.append({"codigo": codigo, "nombre": None, "fecha_hora": fh,
                         "tipo": ESTADOS_ADMS.get(estado, f"Estado {estado}" if estado else None),
                         "dispositivo": dispositivo, "area": area})
    return checadas, malos


def leer_personas_checador(texto: str):
    """Lo que manda el checador de su gente (USERINFO / OPERLOG / querydata / USERPIC / BIOPHOTO):
    renglones con PIN=... y opcionalmente Name=... o Content=<foto base64>.
    Regresa [{codigo, nombre, foto}] (sin repetir número; gana el último dato)."""
    personas = {}
    for linea in (texto or "").replace("\r", "").split("\n"):
        m = re.search(r"(?i)(?:^|[\s\t&])pin=([^\t&\s]+)", linea)
        if not m:
            continue
        codigo = normalizar_codigo(m.group(1))
        if not codigo:
            continue
        p = personas.setdefault(codigo, {"codigo": codigo, "nombre": None, "foto": None})
        n = re.search(r"(?i)(?:^|[\t&])name=([^\t&]*)", linea)
        if n and n.group(1).strip():
            p["nombre"] = n.group(1).strip()
        f = re.search(r"(?i)(?:^|[\t&])content=([A-Za-z0-9+/=]{200,})", linea)
        if f:
            p["foto"] = "data:image/jpeg;base64," + f.group(1)
    return list(personas.values())


# ---------- Red de checadores (copiar personas, huellas y caras entre checadores) ----------
_TABLAS_CHECADOR = {"USER": "USERINFO", "FP": "FINGERTMP", "FACE": "FACE", "BIODATA": "BIODATA"}


def _campos(texto):
    """'PIN=1\tName=Ana\tPri=0' -> [('PIN','1'), ('Name','Ana'), ('Pri','0')] (conserva el orden y las mayúsculas)."""
    salida = []
    for parte in texto.split("\t"):
        if "=" in parte:
            k, v = parte.split("=", 1)
            salida.append((k.strip(), v))
    return salida


def _valor(campos, nombre):
    for k, v in campos:
        if k.lower() == nombre.lower():
            return v
    return None


def leer_datos_checador(texto: str):
    """Lo que manda el checador al pedirle su gente: USER / FP / FACE / BIODATA / BIOPHOTO / USERPIC.
    Regresa (personas, plantillas):
      personas: [{codigo, nombre, foto, datos_usuario}]  (datos_usuario sin la contraseña)
      plantillas: [{codigo, tabla, indice, linea}]       (linea = campos tal cual, para volver a mandarlos)"""
    personas, plantillas = {}, []
    for linea in (texto or "").replace("\r", "").split("\n"):
        m = re.match(r"(?i)^\s*(USER|FP|FACE|BIODATA|BIOPHOTO|USERPIC)\s+(.*)$", linea)
        if not m:
            continue
        tipo, resto = m.group(1).upper(), m.group(2)
        campos = _campos(resto)
        codigo = normalizar_codigo(_valor(campos, "pin"))
        if not codigo:
            continue
        p = personas.setdefault(codigo, {"codigo": codigo, "nombre": None, "foto": None, "datos_usuario": None})
        if tipo == "USER":
            p["nombre"] = (_valor(campos, "name") or "").strip() or p["nombre"]
            p["datos_usuario"] = "\t".join(f"{k}={v}" for k, v in campos if k.lower() != "passwd")
        elif tipo in ("BIOPHOTO", "USERPIC"):
            c = _valor(campos, "content") or ""
            if len(c) > 200:
                p["foto"] = "data:image/jpeg;base64," + c.strip()
        else:
            if tipo == "BIODATA":
                indice = f"{_valor(campos, 'type') or ''}-{_valor(campos, 'no') or '0'}-{_valor(campos, 'index') or '0'}"
            else:
                indice = _valor(campos, "fid") or "0"
            plantillas.append({"codigo": codigo, "tabla": _TABLAS_CHECADOR[tipo], "indice": indice, "linea": resto.strip()})
    # Formatos sin prefijo (querydata): solo número y nombre.
    for x in leer_personas_checador(texto):
        if x["codigo"] not in personas:
            personas[x["codigo"]] = {**x, "datos_usuario": None}
        else:
            personas[x["codigo"]]["foto"] = personas[x["codigo"]]["foto"] or x["foto"]
            personas[x["codigo"]]["nombre"] = personas[x["codigo"]]["nombre"] or x["nombre"]
    return list(personas.values()), plantillas


def leer_foto_checada(cuerpo: bytes):
    """Foto que toma el checador al checar (table=ATTPHOTO): encabezado 'PIN=AAAAMMDDHHMMSS-<num>.jpg\nSN=..\nsize=..\nCMD=uploadphoto'
    seguido de un byte 0 y la imagen JPG. Regresa (numero, data_url) o None."""
    import base64 as _b64
    if not cuerpo:
        return None
    i = cuerpo.find(b"\x00")
    if i > 0:
        cabeza, imagen = cuerpo[:i].decode("latin-1", "replace"), cuerpo[i + 1:]
    else:
        j = cuerpo.find(b"\xff\xd8")
        if j <= 0:
            return None
        cabeza, imagen = cuerpo[:j].decode("latin-1", "replace"), cuerpo[j:]
    m = re.search(r"(?i)pin=([^\r\n]+)", cabeza)
    if not m or not imagen.startswith(b"\xff\xd8"):
        return None
    nombre = m.group(1).strip()
    num = nombre.rsplit("-", 1)[-1].split(".")[0] if "-" in nombre else nombre.split(".")[0]
    num = normalizar_codigo(num)
    if not num:
        return None
    return num, "data:image/jpeg;base64," + _b64.b64encode(imagen).decode()


def fecha_foto_checada(cuerpo: bytes):
    """Hora de la checada que viene en el nombre de la foto (PIN=AAAAMMDDHHMMSS-<num>.jpg), o None."""
    try:
        cabeza = cuerpo[:300].decode("latin-1", "replace")
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r"(?i)pin=(\d{14})", cabeza)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
    except ValueError:
        return None


def nombre_para_checador(nombre):
    """El checador acepta nombres cortos, sin tabuladores y sin acentos (si no, salen caracteres raros)."""
    t = "".join(ch for ch in unicodedata.normalize("NFD", str(nombre or "")) if unicodedata.category(ch) != "Mn")
    return " ".join(t.replace("\t", " ").split())[:24]


def comando_alta_usuario(datos_usuario, pin, nombre):
    """DATA UPDATE USERINFO con el número nuevo. Nunca copia la contraseña ni el privilegio de administrador."""
    campos = _campos(datos_usuario or "")
    if not campos:
        campos = [("PIN", pin), ("Name", ""), ("Pri", "0"), ("Passwd", ""), ("Card", ""), ("Grp", "1"), ("TZ", "0000000100000000"), ("Verify", "0")]
    salida = []
    for k, v in campos:
        kl = k.lower()
        if kl == "pin":
            v = pin
        elif kl == "name":
            v = nombre_para_checador(nombre) or v
        elif kl == "pri":
            v = "0"
        elif kl == "passwd":
            v = ""
        salida.append(f"{k}={v}")
    if not any(k.lower() == "passwd" for k, _ in campos):
        salida.append("Passwd=")
    return "DATA UPDATE USERINFO " + "\t".join(salida)


def comando_plantilla(tabla, linea, pin):
    """DATA UPDATE FINGERTMP/FACE/BIODATA con el número de la persona en el checador destino."""
    campos = [(k, pin if k.lower() == "pin" else v) for k, v in _campos(linea)]
    return f"DATA UPDATE {tabla} " + "\t".join(f"{k}={v}" for k, v in campos)


def checada_de_api(t: dict):
    """Una transacción de la API de BioTime (o la que manda el programa de la PC)."""
    codigo = normalizar_codigo(t.get("codigo") or t.get("emp_code"))
    fh = a_datetime(t.get("fecha_hora") or t.get("punch_time"))
    if not codigo or not fh:
        return None
    nombre = t.get("nombre") or " ".join(x for x in (t.get("first_name"), t.get("last_name")) if x) or None
    return {
        "codigo": codigo, "nombre": (str(nombre).strip() or None) if nombre else None, "fecha_hora": fh,
        "tipo": t.get("tipo") or t.get("punch_state_display") or t.get("punch_state"),
        "dispositivo": t.get("dispositivo") or t.get("terminal_alias") or t.get("terminal_sn"),
        "area": t.get("area") or t.get("area_alias"),
        "biotime_id": str(t.get("id")) if t.get("id") is not None else None,
    }


# ---------- Reporte ----------

def _rangos_justificados(lista):
    """[(desde, hasta, motivo)] → función fecha → motivo|None"""
    def buscar(d):
        for a, b, motivo in lista:
            if a and a <= d <= (b or a):
                return motivo
        return None
    return buscar


def calcular_reporte(empleados, checadas, horarios, horario_default, desde: date, hasta: date, hoy: date, justificaciones,
                     inicio_datos: date | None = None, horarios_sucursal=None, sucursal_por_equipo=None):
    """
    empleados: [{id, nombre, numero_empleado, sucursal, sucursal_id}]
    checadas: [{codigo, fecha_hora(datetime), dispositivo, equipo}]
    horarios: {usuario_id: {hora_entrada, hora_salida, dias, tolerancia_min, comida_min}}
    horarios_sucursal: {sucursal_id: {...}} — el de la persona manda; si no tiene, el de su sucursal; si no, el general.
    La comida: con 4 o más checadas se toma la real (2a y 3a checada); con menos,
    se descuenta el tiempo de comida del horario.
    justificaciones: {usuario_id: [(desde, hasta, motivo)]}
    inicio_datos: primer día con checadas en la empresa; antes de eso no se cuentan faltas
    sucursal_por_equipo: {sn_checador: (sucursal_id, nombre)} — ROTACIÓN (dic 2026): si alguien checa su entrada
        en el checador de otra sucursal que tiene horario propio, ese día se revisa con el horario de esa sucursal
        (ej. alguien de corporativo que mandan a 33 Pte entra 9:00 ese día). Si la persona tiene horario propio
        (caso especial), ese manda siempre. Sin checadas o con la app: el horario de su sucursal.
    """
    por_codigo = {}
    for c in checadas:
        por_codigo.setdefault(c["codigo"], []).append(c)
    codigos_empleados = {normalizar_codigo(e["numero_empleado"]): e for e in empleados if e.get("numero_empleado")}
    sin_empleado = {}
    for codigo, lista in por_codigo.items():
        if codigo not in codigos_empleados:
            sin_empleado[codigo] = {"codigo": codigo, "nombre": next((x.get("nombre") for x in lista if x.get("nombre")), None),
                                    "checadas": len(lista)}

    resultado = []
    for e in empleados:
        cod = normalizar_codigo(e.get("numero_empleado"))
        de_sucursal = (horarios_sucursal or {}).get(e.get("sucursal_id"))
        propio = horarios.get(e["id"])
        origen = "propio" if propio else ("sucursal" if de_sucursal else "general")
        h = {**horario_default, **{k: v for k, v in (de_sucursal or {}).items() if v is not None},
             **{k: v for k, v in (propio or {}).items() if v is not None}}
        # Los horarios distintos por día son del mismo nivel que dio el horario (persona, sucursal o general).
        h["por_dia"] = ((propio if propio else (de_sucursal if de_sucursal else horario_default)) or {}).get("por_dia") or {}
        dias_lab = {int(x) for x in str(h["dias"]).split(",") if x.strip().isdigit()}
        tol = int(h.get("tolerancia_min") or 0)
        comida = int(h.get("comida_min") or 0)
        ent_min, sal_min = a_minutos(h["hora_entrada"]), a_minutos(h["hora_salida"])
        justif = _rangos_justificados(justificaciones.get(e["id"], []))
        del_empleado = {}
        for c in por_codigo.get(cod, []) if cod else []:
            del_empleado.setdefault(c["fecha_hora"].date(), []).append(c)
        dias = []
        resumen = {"dias_trabajados": 0, "retardos": 0, "minutos_retardo": 0, "faltas": 0, "justificadas": 0,
                   "sin_salida": 0, "minutos_trabajados": 0, "comidas_excedidas": 0, "minutos_comida_excedida": 0}
        d = desde
        while d <= hasta:
            lista = sorted(del_empleado.get(d, []), key=lambda x: x["fecha_hora"])
            # Rotación: el checador de la primera checada del día decide el horario (si no tiene horario propio).
            h_dia, rotacion = h, None
            # Si ese día checó en algún checador de SU sucursal, no es rotación (ej. pasa a Matriz a las 7:55 y
            # luego llega a Dentigo): se queda con su horario.
            en_su_sucursal = any((sucursal_por_equipo or {}).get(c.get("equipo"), (None,))[0] == e.get("sucursal_id") for c in lista)
            if lista and not propio and sucursal_por_equipo and not en_su_sucursal:
                destino = sucursal_por_equipo.get(lista[0].get("equipo"))
                if destino and destino[0] != e.get("sucursal_id") and (horarios_sucursal or {}).get(destino[0]):
                    hs = horarios_sucursal[destino[0]]
                    h_dia = {**horario_default, **{k: v for k, v in hs.items() if v is not None}}
                    h_dia["por_dia"] = hs.get("por_dia") or {}
                    rotacion = destino[1]
            dias_lab_dia = dias_lab if h_dia is h else {int(x) for x in str(h_dia["dias"]).split(",") if x.strip().isdigit()}
            laborable = d.isoweekday() in dias_lab_dia
            tol = int(h_dia.get("tolerancia_min") or 0)
            # Horario de ESE día (puede cambiar viernes, sábado…).
            h_ent, h_sal, comida = horario_del_dia(h_dia, d.isoweekday())
            # Turnos (2027, sucursales): sin horario especial para ese día, el turno sale de la hora de entrada
            # (el más cercano a la primera checada; sin checadas se toma el que sale más tarde para no adelantar faltas).
            turno = None
            if h_dia.get("turnos") and str(d.isoweekday()) not in (h_dia.get("por_dia") or {}):
                turno = elegir_turno(h_dia["turnos"], lista[0]["fecha_hora"] if lista else None)
                h_ent, h_sal = turno["hora_entrada"], turno["hora_salida"]
                comida = int(turno.get("comida_min") if turno.get("comida_min") is not None else comida)
            ent_min, sal_min = a_minutos(h_ent), a_minutos(h_sal)
            dia = {"fecha": d.isoformat(), "dia": NOMBRES_DIA[d.isoweekday()], "laborable": laborable,
                   "checadas": [x["fecha_hora"].strftime("%H:%M") for x in lista],
                   # Cada checada con su hora exacta y en qué checador fue (reporte por empleado).
                   "detalle": [{"hora": x["fecha_hora"].strftime("%H:%M:%S"), "equipo": x.get("equipo"),
                                "dispositivo": x.get("dispositivo")} for x in lista],
                   "dispositivos": sorted({x.get("dispositivo") for x in lista if x.get("dispositivo")}),
                   "equipos": sorted({x.get("equipo") for x in lista if x.get("equipo")}),
                   "entrada": None, "salida": None, "minutos": 0, "estatus": None, "minutos_retardo": 0, "motivo": None,
                   "comida": None, "comida_excedida": 0, "horario_dia": f"{h_ent}-{h_sal}" if laborable else None,
                   "rotacion": rotacion, "turno": turno["nombre"] if turno else None}
            if lista:
                entrada = lista[0]["fecha_hora"]
                dia["entrada"] = entrada.strftime("%H:%M")
                resumen["dias_trabajados"] += 1
                if len(lista) > 1:
                    salida = lista[-1]["fecha_hora"]
                    dia["salida"] = salida.strftime("%H:%M")
                    total = int((salida - entrada).total_seconds() // 60)
                    if len(lista) >= 4:
                        # entrada, salida a comer, regreso, salida: la comida real
                        real = int((lista[2]["fecha_hora"] - lista[1]["fecha_hora"]).total_seconds() // 60)
                        dia["comida"] = real
                        if comida and real > comida + tol:
                            dia["comida_excedida"] = real - comida
                            resumen["comidas_excedidas"] += 1
                            resumen["minutos_comida_excedida"] += real - comida
                        total -= real
                    elif comida and total > comida + 240:
                        # sin checadas de comida: se descuenta la del horario (solo en jornadas largas)
                        dia["comida"] = comida
                        total -= comida
                    dia["minutos"] = max(0, total)
                    resumen["minutos_trabajados"] += dia["minutos"]
                minutos_entrada = entrada.hour * 60 + entrada.minute
                if laborable and minutos_entrada > ent_min + tol:
                    dia["estatus"] = "retardo"
                    dia["minutos_retardo"] = minutos_entrada - ent_min
                    resumen["retardos"] += 1
                    resumen["minutos_retardo"] += dia["minutos_retardo"]
                elif not laborable:
                    dia["estatus"] = "dia_no_laboral"
                else:
                    dia["estatus"] = "puntual"
                if len(lista) == 1 and d < hoy:
                    dia["estatus"] = dia["estatus"] if dia["estatus"] == "retardo" else "sin_salida"
                    resumen["sin_salida"] += 1
            elif inicio_datos and d < inicio_datos:
                dia["estatus"] = None
            elif laborable and d < hoy:
                motivo = justif(d)
                if motivo:
                    dia["estatus"], dia["motivo"] = "justificada", motivo
                    resumen["justificadas"] += 1
                else:
                    dia["estatus"] = "falta"
                    resumen["faltas"] += 1
            elif laborable and d == hoy:
                dia["estatus"] = "pendiente" if datetime.now().hour * 60 < sal_min else "falta"
                if dia["estatus"] == "falta":
                    motivo = justif(d)
                    if motivo:
                        dia["estatus"], dia["motivo"] = "justificada", motivo
                        resumen["justificadas"] += 1
                    else:
                        resumen["faltas"] += 1
            else:
                dia["estatus"] = "descanso" if not laborable else None
            dias.append(dia)
            d += timedelta(days=1)
        resultado.append({
            "usuario_id": e["id"], "nombre": e["nombre"], "numero_empleado": e.get("numero_empleado"),
            "sucursal": e.get("sucursal"), "sucursal_id": e.get("sucursal_id"),
            "horario": {**h, "tolerancia_min": tol, "comida_min": comida}, "tiene_horario_propio": e["id"] in horarios,
            "origen_horario": origen,
            "resumen": resumen, "dias": dias,
        })
    resultado.sort(key=lambda r: (-(r["resumen"]["faltas"] + r["resumen"]["retardos"]), r["nombre"] or ""))
    return {"empleados": resultado, "codigos_sin_empleado": sorted(sin_empleado.values(), key=lambda x: x["codigo"])}


NOMBRES_ESTATUS = {"puntual": "Puntual", "retardo": "Retardo", "falta": "Falta", "justificada": "Justificada",
                   "sin_salida": "Sin salida", "dia_no_laboral": "Día no laboral", "descanso": "Descanso", "pendiente": "Pendiente",
                   "sin_conexion": "Sin conexión del checador"}


def _sin_clave(t):
    return " ".join(str(t or "").strip().lower().split())


def marcar_sin_conexion(reporte, conexion, checadores_de_usuario):
    """Una "falta" de alguien cuyos checadores están TODOS fuera de línea (y no
    se han vuelto a conectar desde ese día) no es falta: el checador no ha
    mandado sus checadas. Se marca "sin_conexion" y no cuenta como falta.
    También marca e["sin_conexion_ahora"] para quien no ha checado hoy.
    conexion: db.estado_conexion_checadores; checadores_de_usuario: {usuario_id: {sn}}."""
    por_sn = {k["sn"]: k for k in conexion}
    por_sucursal = {}
    for k in conexion:
        if k.get("sucursal"):
            por_sucursal.setdefault(_sin_clave(k["sucursal"]), set()).add(k["sn"])
    pc = {"PC"} if "PC" in por_sn else set()
    for e in reporte.get("empleados", []):
        sns = set(checadores_de_usuario.get(e.get("usuario_id")) or ()) & set(por_sn)
        if not sns:
            sns = por_sucursal.get(_sin_clave(e.get("sucursal"))) or pc
        ks = [por_sn[s] for s in sns if s in por_sn]
        fuera = bool(ks) and all(not k["en_linea"] for k in ks)
        e["sin_conexion_ahora"] = fuera
        e["checadores_fuera"] = sorted(k["nombre"] for k in ks) if fuera else []
        if not fuera:
            continue
        ultima = max((k.get("ultima_conexion") or "") for k in ks)
        for d in e.get("dias", []):
            entrada = str((d.get("horario_dia") or (e.get("horario") or {}).get("hora_entrada") or "00:00"))[:5]
            if d.get("estatus") != "falta" or d.get("entrada"):
                continue
            # El checador manda todo lo guardado en cuanto se reconecta: si se conectó
            # después de su hora de entrada de ese día y no llegó nada, sí es falta.
            if not ultima or ultima[:16] < f"{d['fecha']}T{entrada}":
                d["estatus"] = "sin_conexion"
                d["motivo"] = "El checador está sin conexión: sus checadas no han llegado"
                e["resumen"]["faltas"] = max(0, e["resumen"]["faltas"] - 1)
                e["resumen"]["sin_conexion"] = e["resumen"].get("sin_conexion", 0) + 1
    return reporte


def _hhmm(minutos: int) -> str:
    return f"{minutos // 60}:{minutos % 60:02d}"


def excel_reporte(reporte: dict, desde: date, hasta: date, empresa: str) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    libro = openpyxl.Workbook()
    negrita = Font(bold=True, color="FFFFFF")
    relleno = PatternFill("solid", fgColor="D8192F")
    colores = {"retardo": "FFF2CC", "falta": "F8CBAD", "justificada": "DDEBF7", "sin_salida": "FCE4D6", "sin_conexion": "E2E2E2"}

    hoja = libro.active
    hoja.title = "Resumen"
    hoja.append([f"Asistencia {empresa} — del {desde.isoformat()} al {hasta.isoformat()}"])
    hoja["A1"].font = Font(bold=True, size=13)
    hoja.append([])
    enc = ["Empleado", "No. empleado", "Sucursal", "Horario", "Días trabajados", "Retardos", "Minutos de retardo",
           "Faltas", "Justificadas", "Sin salida", "Horas trabajadas", "Comidas excedidas"]
    hoja.append(enc)
    for c in hoja[3]:
        c.font, c.fill = negrita, relleno
    for e in reporte["empleados"]:
        r, h = e["resumen"], e["horario"]
        hoja.append([e["nombre"], e["numero_empleado"], e.get("sucursal") or "",
                     f"{texto_horario(h)} (tol. {h['tolerancia_min']} min, comida {h.get('comida_min', 0)} min)",
                     r["dias_trabajados"], r["retardos"], r["minutos_retardo"], r["faltas"], r["justificadas"],
                     r["sin_salida"], _hhmm(r["minutos_trabajados"]), r.get("comidas_excedidas", 0)])
    for col, ancho in zip("ABCDEFGHIJKL", (32, 13, 18, 34, 15, 10, 17, 8, 12, 11, 15, 16)):
        hoja.column_dimensions[col].width = ancho

    det = libro.create_sheet("Detalle")
    enc = ["Empleado", "No. empleado", "Fecha", "Día", "Entrada", "Salida", "Horas", "Estatus", "Min. retardo", "Motivo", "Todas las checadas", "Comida (min)", "Comida excedida (min)",
           "Horario del día", "Checó en otra sucursal"]
    det.append(enc)
    for c in det[1]:
        c.font, c.fill = negrita, relleno
    for e in reporte["empleados"]:
        for d in e["dias"]:
            if not d["estatus"] or d["estatus"] == "descanso":
                continue
            det.append([e["nombre"], e["numero_empleado"], d["fecha"], d["dia"], d["entrada"] or "", d["salida"] or "",
                        _hhmm(d["minutos"]) if d["minutos"] else "", NOMBRES_ESTATUS.get(d["estatus"], d["estatus"]),
                        d["minutos_retardo"] or "", d["motivo"] or "", ", ".join(d["checadas"]),
                        d.get("comida") or "", d.get("comida_excedida") or "", d.get("horario_dia") or "", d.get("rotacion") or ""])
            color = colores.get(d["estatus"])
            if color:
                for c in det[det.max_row]:
                    c.fill = PatternFill("solid", fgColor=color)
    for col, ancho in zip("ABCDEFGHIJK", (32, 13, 12, 6, 9, 9, 8, 14, 12, 30, 40)):
        det.column_dimensions[col].width = ancho
    for hoja_ in (hoja, det):
        hoja_.freeze_panes = "A4" if hoja_ is hoja else "A2"
        for fila in hoja_.iter_rows():
            for c in fila:
                c.alignment = Alignment(vertical="center")
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def excel_desglose(reporte: dict, desde: date, hasta: date, empresa: str, por: str = "semana") -> bytes:
    """Excel por SEMANA o por MES con la asistencia de todos desglosada día por día:
    una fila por persona y una columna por día (entrada-salida, retardo, falta,
    justificada, descanso…) con colores, más los totales del periodo. Por mes
    agrega la hoja "Por semana" (totales de cada semana lunes-domingo) y siempre
    la hoja "Detalle" (un renglón por persona y día, para filtrar)."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    libro = openpyxl.Workbook()
    blanco = Font(bold=True, color="FFFFFF")
    rojo = PatternFill("solid", fgColor="D8192F")
    gris_enc = PatternFill("solid", fgColor="3A3A3A")
    colores = {"puntual": "E2F0D9", "retardo": "FFF2CC", "falta": "F8CBAD", "justificada": "DDEBF7",
               "sin_salida": "FCE4D6", "sin_conexion": "E2E2E2", "descanso": "F2F2F2", "dia_no_laboral": "EDE7F6"}
    borde = Border(*(Side(style="thin", color="D9D9D9"),) * 4)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)
    dias_cortos = {1: "Lun", 2: "Mar", 3: "Mié", 4: "Jue", 5: "Vie", 6: "Sáb", 7: "Dom"}
    fechas = []
    d = desde
    while d <= hasta:
        fechas.append(d)
        d += timedelta(days=1)

    def celda(dia):
        if not dia or not dia.get("estatus"):
            return ""
        est = dia["estatus"]
        if est == "puntual":
            return f"{dia['entrada'] or ''}-{dia['salida'] or ''}".strip("-")
        if est == "retardo":
            return f"R {dia['entrada'] or ''} (+{dia['minutos_retardo']})" + (f"\n-{dia['salida']}" if dia.get("salida") else "")
        if est == "sin_salida":
            return f"{dia['entrada'] or ''} sin salida"
        if est == "falta":
            return "FALTA"
        if est == "justificada":
            return "J " + (dia.get("motivo") or "")[:18]
        if est == "descanso":
            return "Descanso"
        if est == "dia_no_laboral":
            return f"Extra {dia['entrada'] or ''}-{dia['salida'] or ''}".strip("-")
        if est == "sin_conexion":
            return "Sin conexión"
        return NOMBRES_ESTATUS.get(est, est)

    titulo = "semana" if por == "semana" else "mes"
    hoja = libro.active
    hoja.title = "Asistencia"
    hoja.append([f"Asistencia por {titulo} — {empresa} — del {desde.strftime('%d/%m/%Y')} al {hasta.strftime('%d/%m/%Y')}"])
    hoja["A1"].font = Font(bold=True, size=13)
    hoja.append(["R = retardo (minutos tarde)  ·  J = justificada  ·  FALTA  ·  Extra = trabajó en día no laboral  ·  Sin conexión = el checador no ha mandado checadas"])
    hoja["A2"].font = Font(italic=True, size=9, color="666666")
    fijos = ["Empleado", "No. empleado", "Sucursal"]
    totales = ["Asistencias", "Retardos", "Min. retardo", "Faltas", "Justificadas", "Sin salida", "Horas trabajadas"]
    hoja.append(fijos + [f"{dias_cortos[f.isoweekday()]} {f.strftime('%d/%m')}" for f in fechas] + totales)
    for i, c in enumerate(hoja[3], start=1):
        c.font = blanco
        c.fill = gris_enc if len(fijos) < i <= len(fijos) + len(fechas) else rojo
        c.alignment = centro
    for e in sorted(reporte["empleados"], key=lambda x: ((x.get("sucursal") or ""), x["nombre"] or "")):
        por_fecha = {x["fecha"]: x for x in e["dias"]}
        r = e["resumen"]
        fila = [e["nombre"], e["numero_empleado"], e.get("sucursal") or ""]
        fila += [celda(por_fecha.get(f.isoformat())) for f in fechas]
        fila += [r["dias_trabajados"], r["retardos"], r["minutos_retardo"], r["faltas"], r["justificadas"],
                 r["sin_salida"], _hhmm(r["minutos_trabajados"])]
        hoja.append(fila)
        n = hoja.max_row
        for j, f in enumerate(fechas):
            c = hoja.cell(row=n, column=len(fijos) + 1 + j)
            est = (por_fecha.get(f.isoformat()) or {}).get("estatus")
            if colores.get(est):
                c.fill = PatternFill("solid", fgColor=colores[est])
            if est == "falta":
                c.font = Font(bold=True, color="C00000")
        for c in hoja[n]:
            c.border = borde
            if c.column > 3:
                c.alignment = centro
    hoja.column_dimensions["A"].width = 32
    hoja.column_dimensions["B"].width = 12
    hoja.column_dimensions["C"].width = 18
    for j in range(len(fechas)):
        hoja.column_dimensions[get_column_letter(4 + j)].width = 14
    for j, ancho in enumerate((12, 10, 12, 8, 12, 10, 15)):
        hoja.column_dimensions[get_column_letter(4 + len(fechas) + j)].width = ancho
    hoja.freeze_panes = "D4"
    hoja.auto_filter.ref = f"A3:{get_column_letter(hoja.max_column)}{hoja.max_row}"

    if por == "mes":
        sem = libro.create_sheet("Por semana")
        semanas = []
        for f in fechas:
            ini = f - timedelta(days=f.weekday())
            if not semanas or semanas[-1][0] != ini:
                semanas.append((ini, []))
            semanas[-1][1].append(f.isoformat())
        enc = ["Empleado", "No. empleado", "Sucursal"]
        for ini, dias_sem in semanas:
            fin = ini + timedelta(days=6)
            et = f"{ini.strftime('%d/%m')}-{fin.strftime('%d/%m')}"
            enc += [f"{et} Asist.", f"{et} Ret.", f"{et} Faltas", f"{et} Horas"]
        sem.append(enc)
        for c in sem[1]:
            c.font, c.fill, c.alignment = blanco, rojo, centro
        for e in sorted(reporte["empleados"], key=lambda x: ((x.get("sucursal") or ""), x["nombre"] or "")):
            por_fecha = {x["fecha"]: x for x in e["dias"]}
            fila = [e["nombre"], e["numero_empleado"], e.get("sucursal") or ""]
            for _ini, dias_sem in semanas:
                ds = [por_fecha.get(x) or {} for x in dias_sem]
                fila += [sum(1 for x in ds if x.get("entrada")), sum(1 for x in ds if x.get("estatus") == "retardo"),
                         sum(1 for x in ds if x.get("estatus") == "falta"), _hhmm(sum(int(x.get("minutos") or 0) for x in ds))]
            sem.append(fila)
            for c in sem[sem.max_row]:
                c.border = borde
                if c.column > 3:
                    c.alignment = centro
        sem.column_dimensions["A"].width = 32
        sem.column_dimensions["B"].width = 12
        sem.column_dimensions["C"].width = 18
        for j in range(4, sem.max_column + 1):
            sem.column_dimensions[get_column_letter(j)].width = 12
        sem.freeze_panes = "D2"

    det = libro.create_sheet("Detalle")
    det.append(["Empleado", "No. empleado", "Sucursal", "Fecha", "Día", "Entrada", "Salida", "Horas", "Estatus", "Min. retardo", "Motivo", "Todas las checadas"])
    for c in det[1]:
        c.font, c.fill = blanco, rojo
    for e in reporte["empleados"]:
        for x in e["dias"]:
            if not x["estatus"]:
                continue
            det.append([e["nombre"], e["numero_empleado"], e.get("sucursal") or "", x["fecha"], x["dia"], x["entrada"] or "",
                        x["salida"] or "", _hhmm(x["minutos"]) if x["minutos"] else "", NOMBRES_ESTATUS.get(x["estatus"], x["estatus"]),
                        x["minutos_retardo"] or "", x["motivo"] or "", ", ".join(x["checadas"])])
            if colores.get(x["estatus"]) and x["estatus"] not in ("puntual", "descanso"):
                for c in det[det.max_row]:
                    c.fill = PatternFill("solid", fgColor=colores[x["estatus"]])
    for col, ancho in zip("ABCDEFGHIJKL", (32, 12, 18, 12, 6, 9, 9, 8, 16, 12, 30, 40)):
        det.column_dimensions[col].width = ancho
    det.freeze_panes = "A2"
    det.auto_filter.ref = f"A1:L{det.max_row}"
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


# ---------- Programa para la PC de BioTime ----------

PLANTILLA_AGENTE = r'''# biotime_sync.ps1 -- Manda las checadas de BioTime Pro a tickets-ti.
# Se instala en la PC donde esta BioTime. Corre cada 5 minutos con el
# Programador de tareas de Windows (ver "Instalar" abajo). No hay que
# abrir puertos del router: esta PC es la que se conecta a internet.
#
# Instalar (PowerShell como Administrador, en la carpeta de este archivo):
#   1) Escribe abajo el usuario y contrasena de BioTime (los de entrar al
#      BioTime por el navegador) y, si no es el puerto 80, la direccion.
#   2) Prueba:      powershell -ExecutionPolicy Bypass -File .\biotime_sync.ps1
#   3) Programalo:  schtasks /Create /F /SC MINUTE /MO 5 /RU SYSTEM /TN "BioTime a tickets-ti" /TR "powershell -NoProfile -ExecutionPolicy Bypass -File \"%RUTA%\""
#      (cambia %RUTA% por la ruta completa de este archivo, ej. C:\biotime_sync\biotime_sync.ps1)

# ---- Configuracion de esta PC ----
$BioTimeUrl      = "http://127.0.0.1:80"      # como entras a BioTime en el navegador de esta PC (ej. http://127.0.0.1:8081)
$BioTimeUsuario  = "admin"
$BioTimePassword = "CAMBIAR"
$Equipo          = $env:COMPUTERNAME           # nombre con el que se ve esta PC en tickets-ti

# ---- No cambiar (ya viene de tickets-ti) ----
$TicketsUrl   = "__TICKETS_URL__"
$TicketsToken = "__TOKEN__"
$DiasAtras    = 3      # la primera vez manda los ultimos 3 dias; despues lo nuevo (repasa 1 dia por si un checador subio tarde)
# -------------------------------------------

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Carpeta = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Carpeta) { $Carpeta = (Get-Location).Path }
$Estado  = Join-Path $Carpeta "biotime_sync_estado.txt"
$Bitacora = Join-Path $Carpeta "biotime_sync_bitacora.txt"

function Escribir($texto) {
    $linea = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "  " + $texto
    Write-Host $linea
    Add-Content -Path $Bitacora -Value $linea -Encoding UTF8
}

function Get-TokenBioTime {
    $cuerpo = @{ username = $BioTimeUsuario; password = $BioTimePassword } | ConvertTo-Json
    try {
        $r = Invoke-RestMethod -Method Post -Uri ($BioTimeUrl.TrimEnd("/") + "/jwt-api-token-auth/") -ContentType "application/json" -Body $cuerpo
        return "JWT " + $r.token
    } catch {
        $r = Invoke-RestMethod -Method Post -Uri ($BioTimeUrl.TrimEnd("/") + "/api-token-auth/") -ContentType "application/json" -Body $cuerpo
        return "Token " + $r.token
    }
}

try {
    if ($BioTimePassword -eq "CAMBIAR") { throw "Falta poner el usuario y contrasena de BioTime al inicio de este archivo." }
    $ahora = Get-Date
    $desde = $ahora.AddDays(-$DiasAtras)
    if (Test-Path $Estado) {
        $guardado = (Get-Content $Estado -Raw).Trim()
        if ($guardado) { $desde = [datetime]::ParseExact($guardado, "yyyy-MM-dd HH:mm:ss", $null).AddDays(-1) }
    }
    $auth = Get-TokenBioTime
    $inicio = [uri]::EscapeDataString($desde.ToString("yyyy-MM-dd HH:mm:ss"))
    $fin = [uri]::EscapeDataString($ahora.ToString("yyyy-MM-dd HH:mm:ss"))
    $url = $BioTimeUrl.TrimEnd("/") + "/iclock/api/transactions/?page_size=1000&start_time=$inicio&end_time=$fin"
    $checadas = New-Object System.Collections.ArrayList
    $paginas = 0
    while ($url -and $paginas -lt 200) {
        $r = Invoke-RestMethod -Method Get -Uri $url -Headers @{ Authorization = $auth }
        $lista = $r.data
        if ($null -eq $lista) { $lista = $r.results }
        foreach ($t in $lista) {
            [void]$checadas.Add(@{
                id = $t.id; codigo = [string]$t.emp_code
                nombre = (([string]$t.first_name + " " + [string]$t.last_name).Trim())
                fecha_hora = [string]$t.punch_time; tipo = [string]$t.punch_state_display
                dispositivo = [string]$(if ($t.terminal_alias) { $t.terminal_alias } else { $t.terminal_sn })
                area = [string]$t.area_alias
            })
        }
        $url = $r.next
        $paginas++
    }
    $enviadas = 0; $nuevas = 0
    for ($i = 0; $i -lt $checadas.Count; $i += 2000) {
        $fin_lote = [Math]::Min($i + 2000, $checadas.Count) - 1
        $lote = @($checadas[$i..$fin_lote])
        $json = @{ equipo = $Equipo; checadas = $lote } | ConvertTo-Json -Depth 4 -Compress
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
        $r = Invoke-RestMethod -Method Post -Uri ($TicketsUrl.TrimEnd("/") + "/api/rh/checadas/sync") -ContentType "application/json; charset=utf-8" -Headers @{ "X-Token-Checador" = $TicketsToken } -Body $bytes
        $enviadas += $lote.Count; $nuevas += [int]$r.nuevas
    }
    if ($checadas.Count -eq 0) {
        $json = @{ equipo = $Equipo; checadas = @() } | ConvertTo-Json -Compress
        $null = Invoke-RestMethod -Method Post -Uri ($TicketsUrl.TrimEnd("/") + "/api/rh/checadas/sync") -ContentType "application/json; charset=utf-8" -Headers @{ "X-Token-Checador" = $TicketsToken } -Body ([System.Text.Encoding]::UTF8.GetBytes($json))
    }
    Set-Content -Path $Estado -Value $ahora.ToString("yyyy-MM-dd HH:mm:ss") -Encoding ASCII
    Escribir ("OK: " + $enviadas + " checadas revisadas, " + $nuevas + " nuevas en tickets-ti.")
} catch {
    Escribir ("ERROR: " + $_.Exception.Message)
    exit 1
}
'''


def script_agente(url_tickets: str, token: str) -> str:
    return PLANTILLA_AGENTE.replace("__TICKETS_URL__", url_tickets).replace("__TOKEN__", token).replace("\n", "\r\n")


# ---- Reporte de checadas de UN empleado (dic 2026): por día, rango o mes, con todo ----

def etiquetas_checadas(n):
    """Qué fue cada checada del día según cuántas hay: 1 entrada; 2 entrada/salida;
    4+ entrada, salida a comer, regreso de comer, (extras) y salida."""
    if n <= 0:
        return []
    if n == 1:
        return ["Entrada"]
    if n == 2:
        return ["Entrada", "Salida"]
    if n == 3:
        return ["Entrada", "Checada intermedia", "Salida"]
    return ["Entrada", "Salida a comer", "Regreso de comer"] + ["Checada extra"] * (n - 4) + ["Salida"]


def preparar_reporte_empleado(emp: dict, nombres_checador: dict):
    """Agrega a cada día sus checadas con etiqueta y nombre del checador, y totales extra."""
    r = emp["resumen"]
    laborables = 0
    for d in emp["dias"]:
        det = d.get("detalle") or [{"hora": h, "equipo": None, "dispositivo": None} for h in d.get("checadas") or []]
        etq = etiquetas_checadas(len(det))
        d["checadas_det"] = [{"hora": x["hora"], "que": etq[i],
                              "checador": nombres_checador.get(x.get("equipo")) or x.get("dispositivo") or x.get("equipo") or ""}
                             for i, x in enumerate(det)]
        d["estatus_txt"] = NOMBRES_ESTATUS.get(d.get("estatus"), d.get("estatus") or "")
        if d.get("laborable") and d.get("estatus") not in (None, "pendiente"):
            laborables += 1
    r["dias_laborables"] = laborables
    r["horas_trabajadas"] = _hhmm(r.get("minutos_trabajados") or 0)
    r["sin_conexion"] = sum(1 for d in emp["dias"] if d.get("estatus") == "sin_conexion")
    trab = r.get("dias_trabajados") or 0
    r["promedio_diario"] = _hhmm((r.get("minutos_trabajados") or 0) // trab) if trab else "0:00"
    return emp


def excel_empleado(emp: dict, desde: date, hasta: date, empresa: str) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    libro = openpyxl.Workbook()
    blanco = Font(bold=True, color="FFFFFF")
    rojo = PatternFill("solid", fgColor="D8192F")
    colores = {"retardo": "FFF2CC", "falta": "F8CBAD", "justificada": "DDEBF7", "sin_salida": "FCE4D6", "sin_conexion": "E2E2E2"}
    r, h = emp["resumen"], emp["horario"]

    hoja = libro.active
    hoja.title = "Resumen"
    filas = [
        [f"Reporte de checadas — {empresa}"],
        [f"Del {desde.isoformat()} al {hasta.isoformat()}"],
        [],
        ["Empleado", emp.get("nombre") or ""],
        ["No. empleado", emp.get("numero_empleado") or ""],
        ["Sucursal", emp.get("sucursal") or ""],
        ["Horario", f"{texto_horario(h)} (tolerancia {h.get('tolerancia_min', 0)} min, comida {h.get('comida_min', 0)} min)"],
        ["Practicante", "Sí" if emp.get("practicante") else "No"],
        [],
        ["Días laborables", r.get("dias_laborables", 0)],
        ["Días que checó", r.get("dias_trabajados", 0)],
        ["Puntual", sum(1 for d in emp["dias"] if d.get("estatus") == "puntual")],
        ["Retardos", r.get("retardos", 0)],
        ["Minutos de retardo", r.get("minutos_retardo", 0)],
        ["Faltas", r.get("faltas", 0)],
        ["Justificadas", r.get("justificadas", 0)],
        ["Sin checada de salida", r.get("sin_salida", 0)],
        ["Checador sin conexión", r.get("sin_conexion", 0)],
        ["Comidas excedidas", r.get("comidas_excedidas", 0)],
        ["Minutos de comida excedida", r.get("minutos_comida_excedida", 0)],
        ["Horas trabajadas", r.get("horas_trabajadas", "0:00")],
        ["Promedio por día trabajado", r.get("promedio_diario", "0:00")],
    ]
    for f in filas:
        hoja.append(f)
    hoja["A1"].font = Font(bold=True, size=13)
    for fila in hoja.iter_rows(min_row=4):
        fila[0].font = Font(bold=True)
    hoja.column_dimensions["A"].width = 28
    hoja.column_dimensions["B"].width = 60

    det = libro.create_sheet("Día por día")
    enc = ["Fecha", "Día", "Horario del día", "Turno", "Entrada", "Salida a comer", "Regreso de comer", "Salida",
           "Comida (min)", "Comida excedida (min)", "Horas trabajadas", "Estatus", "Min. retardo", "Motivo / justificación",
           "Checó en otra sucursal", "Checadores", "Núm. de checadas"]
    det.append(enc)
    for c in det[1]:
        c.font, c.fill = blanco, rojo
    for d in emp["dias"]:
        cd = d.get("checadas_det") or []
        por = {x["que"]: x["hora"][:5] for x in cd}
        det.append([d["fecha"], d["dia"], d.get("horario_dia") or ("Descanso" if not d.get("laborable") else ""), d.get("turno") or "",
                    d.get("entrada") or "", por.get("Salida a comer", ""), por.get("Regreso de comer", ""), d.get("salida") or "",
                    d.get("comida") or "", d.get("comida_excedida") or "", _hhmm(d["minutos"]) if d.get("minutos") else "",
                    d.get("estatus_txt") or "", d.get("minutos_retardo") or "", d.get("motivo") or "", d.get("rotacion") or "",
                    ", ".join(sorted({x["checador"] for x in cd if x["checador"]})), len(cd) or ""])
        color = colores.get(d.get("estatus"))
        if color:
            for c in det[det.max_row]:
                c.fill = PatternFill("solid", fgColor=color)
    for col, ancho in zip("ABCDEFGHIJKLMNOPQ", (12, 6, 14, 7, 9, 13, 15, 9, 12, 14, 14, 16, 12, 40, 20, 34, 10)):
        det.column_dimensions[col].width = ancho
    det.freeze_panes = "C2"

    todas = libro.create_sheet("Todas las checadas")
    todas.append(["Fecha", "Día", "Hora", "Qué fue", "Checador"])
    for c in todas[1]:
        c.font, c.fill = blanco, rojo
    for d in emp["dias"]:
        for x in d.get("checadas_det") or []:
            todas.append([d["fecha"], d["dia"], x["hora"], x["que"], x["checador"]])
    for col, ancho in zip("ABCDE", (12, 6, 10, 20, 34)):
        todas.column_dimensions[col].width = ancho
    todas.freeze_panes = "A2"
    for hj in (hoja, det, todas):
        for fila in hj.iter_rows():
            for c in fila:
                c.alignment = Alignment(vertical="center", wrap_text=hj is det and c.column == 14)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
