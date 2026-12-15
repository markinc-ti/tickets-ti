"""Alta de empleados de Mark Inc en Microsip Nómina (botón "📤 Subir a Microsip" de Sistemas).

Igual que las demás escrituras a Microsip (microsip_escritura):
- Todo en UNA transacción: si algo falla no queda nada a medias.
- Las columnas se leen del catálogo de Firebird. Lo que la app no captura (registro patronal,
  frecuencia de pago, régimen, tipo de contrato, zona, tabla de antigüedad, banderas…) se copia
  del último empleado activo, que es como Microsip lo tiene configurado para esta empresa.
- ID con el generador ID_CATALOGOS (el mismo de los demás catálogos).
- probar=True hace exactamente lo mismo y al final deshace todo: sirve para revisar antes de subir.
- Si el puesto no existe en Microsip (se creó con + en la app), se da de alta en PUESTOS_NO.
"""
import datetime
import re
import unicodedata

import fdb

import microsip_escritura as mse

# Se copian del último empleado activo: así queda configurado como los demás.
_COPIAR = ("REGIMEN", "FREPAG_ID", "REG_PATRONAL_ID", "FORMA_PAGO", "CONTRATO", "TURNO", "JORNADA", "REGIMEN_FISCAL",
           "CONTRATO_SAT", "JORNADA_SAT", "INGRESO_SAT", "ES_SINDICALIZADO", "ZONA_SALMIN", "TABLA_ANTIG_ID",
           "TIPO_SALARIO", "PCTJE_INTEG", "PTU", "IMSS", "CAS", "PENSIONADO", "DESHAB_IMPTOS", "CALC_ISR_ANUAL",
           "TIPO_CTABAN_PAGO_ELECT", "ES_JEFE", "ES_DIR_ADMR_GTE_GRAL", "PRESENTA_DECLARACION")


def _mayus(t):
    """Mayúsculas sin acentos (como captura Microsip), pero conservando la Ñ."""
    t = str(t or "").upper().replace("Ñ", "\x00")
    t = unicodedata.normalize("NFD", t).encode("ascii", "ignore").decode().replace("\x00", "Ñ")
    return re.sub(r"\s+", " ", t).strip()


def _txt(v):
    if v is None:
        return ""
    if isinstance(v, bytes):
        v = v.decode("latin-1", "replace")
    return str(v).replace("�", "Ñ").strip()


def catalogos(config):
    """Puestos, departamentos y el No. de empleado más alto de Microsip (solo lectura)."""
    con = mse._conectar(config)
    try:
        cur = con.cursor()
        cur.execute("SELECT PUESTO_NO_ID, NOMBRE FROM PUESTOS_NO ORDER BY NOMBRE")
        puestos = [{"id": r[0], "nombre": _txt(r[1])} for r in cur.fetchall()]
        cur.execute("SELECT DEPTO_NO_ID, NOMBRE FROM DEPTOS_NO ORDER BY NOMBRE")
        deptos = [{"id": r[0], "nombre": _txt(r[1])} for r in cur.fetchall()]
        cur.execute("SELECT MAX(NUMERO) FROM EMPLEADOS")
        r = cur.fetchone()
        return {"puestos": puestos, "deptos": deptos, "numero_maximo": int(r[0] or 0) if r else 0}
    finally:
        con.close()


def _rfc_microsip(rfc):
    """Microsip guarda el RFC con guiones (OOOA-911102-SP5) y aparte el estándar (OOOA911102SP5)."""
    r = re.sub(r"[^A-Z0-9Ñ&]", "", (rfc or "").upper())
    if len(r) == 13:
        return f"{r[:4]}-{r[4:10]}-{r[10:]}", r
    if len(r) == 12:
        return f"{r[:3]}-{r[3:9]}-{r[9:]}", r
    return r, r


def _de_curp(curp):
    """Fecha de nacimiento y sexo (M/F como en Microsip) a partir de la CURP."""
    c = (curp or "").strip().upper()
    if len(c) != 18:
        return None, None
    try:
        aa, mm, dd = int(c[4:6]), int(c[6:8]), int(c[8:10])
        siglo = 2000 if c[16].isalpha() else 1900
        nac = datetime.date(siglo + aa, mm, dd)
    except ValueError:
        nac = None
    sexo = {"H": "M", "M": "F"}.get(c[10])
    return nac, sexo


def revisar(datos):
    """Lo que falta para poder subirlo (antes de tocar Microsip)."""
    faltan = []
    if not datos.get("apellido_paterno") or not datos.get("nombres"):
        faltan.append("Nombre(s) y apellido paterno por separado")
    if not str(datos.get("numero_empleado") or "").strip().isdigit():
        faltan.append("No. de empleado (solo números)")
    if not datos.get("fecha_ingreso"):
        faltan.append("Fecha de ingreso")
    if not datos.get("puesto"):
        faltan.append("Puesto")
    if not datos.get("departamento"):
        faltan.append("Departamento")
    if len((datos.get("curp") or "").strip()) != 18:
        faltan.append("CURP (18 caracteres; de ahí salen su fecha de nacimiento y sexo)")
    if not (datos.get("salario_diario") or 0) > 0:
        faltan.append("Salario diario para Microsip")
    return faltan


def alta_empleado(config, datos, usuario=None, probar=False):
    """datos: numero_empleado, apellido_paterno, apellido_materno, nombres, fecha_ingreso (date/iso), puesto (nombre),
    departamento (nombre), salario_diario, rfc, curp, nss, estado_civil (S/C…).
    Regresa {empleado_id, numero, puesto_creado, puesto_id, depto_id, probado, base}."""
    faltan = revisar(datos)
    if faltan:
        raise mse.ErrorMicrosip("Faltan datos", ", ".join(faltan))
    con = mse._conectar(config)
    try:
        esq = mse._Esquema(con.cursor(), usuario)
        numero = int(str(datos["numero_empleado"]).strip())
        ya = esq.fila("SELECT FIRST 1 EMPLEADO_ID, NOMBRE_COMPLETO FROM EMPLEADOS WHERE NUMERO = ?", (numero,))
        if ya:
            raise mse.ErrorMicrosip("No. de empleado", f"el {numero} ya lo tiene {_txt(ya['NOMBRE_COMPLETO'])} en Microsip")

        # Puesto: el de Microsip con ese nombre o se crea.
        puesto = _mayus(datos["puesto"])
        fila = esq.fila("SELECT FIRST 1 PUESTO_NO_ID FROM PUESTOS_NO WHERE UPPER(TRIM(NOMBRE)) = ?", (puesto,))
        puesto_creado = False
        if fila:
            puesto_id = fila["PUESTO_NO_ID"]
        else:
            pl = esq.fila("SELECT FIRST 1 * FROM PUESTOS_NO ORDER BY PUESTO_NO_ID DESC") or {}
            try:
                puesto_id = mse._insertar(esq, "PUESTOS_NO", {
                    "NOMBRE": puesto, "SUELDO_DIARIO": 0, "SUELDO_DIARIO_MAX": 0, "ES_PREDET": "N",
                    "USUARIO_CREADOR": esq.usuario, "FECHA_HORA_CREACION": mse._ahora(),
                    "USUARIO_ULT_MODIF": esq.usuario, "FECHA_HORA_ULT_MODIF": mse._ahora(),
                }, pl, (), "PUESTO_NO_ID", "ID_CATALOGOS")
            except fdb.DatabaseError as e:
                raise mse.ErrorMicrosip("Alta del puesto (PUESTOS_NO)", mse._error_fb(e))
            puesto_creado = True

        depto = esq.fila("SELECT FIRST 1 DEPTO_NO_ID FROM DEPTOS_NO WHERE UPPER(TRIM(NOMBRE)) = ?", (_mayus(datos["departamento"]),))
        if not depto:
            raise mse.ErrorMicrosip("Departamento", f"«{datos['departamento']}» no existe en Microsip")

        plantilla = esq.fila("SELECT FIRST 1 * FROM EMPLEADOS WHERE ESTATUS = 'A' ORDER BY EMPLEADO_ID DESC") or {}
        if not plantilla:
            raise mse.ErrorMicrosip("Empleados", "no hay ningún empleado activo en Microsip para copiar su configuración")

        pat, mat, nom = _mayus(datos["apellido_paterno"]), _mayus(datos.get("apellido_materno")), _mayus(datos["nombres"])
        rfc, rfc_std = _rfc_microsip(datos.get("rfc"))
        nac, sexo = _de_curp(datos.get("curp"))
        ingreso = datos["fecha_ingreso"]
        if isinstance(ingreso, str):
            ingreso = datetime.date.fromisoformat(ingreso[:10])
        sd = round(float(datos["salario_diario"]), 2)
        jornada = plantilla.get("JORNADA") or 8
        factor = (plantilla.get("SALARIO_INTEG") / plantilla["SALARIO_DIARIO"]) if plantilla.get("SALARIO_DIARIO") else 1.0493
        valores = {
            "NUMERO": numero,
            "NOMBRE_COMPLETO": f"{pat}/{mat},{nom}" if mat else f"{pat},{nom}",
            "APELLIDO_PATERNO": pat, "APELLIDO_MATERNO": mat or None, "NOMBRES": nom,
            "PUESTO_NO_ID": puesto_id, "DEPTO_NO_ID": depto["DEPTO_NO_ID"],
            "FECHA_INGRESO": ingreso, "ESTATUS": "A",
            "SALARIO_DIARIO": sd, "SALARIO_HORA": round(sd / float(jornada), 2), "SALARIO_INTEG": round(sd * float(factor), 2),
            "RFC": rfc or None, "RFC_ESTANDAR": rfc_std or None, "CURP": (datos.get("curp") or "").strip().upper() or None,
            "REG_IMSS": re.sub(r"\D", "", datos.get("nss") or "") or None,
            "FECHA_NACIMIENTO": nac, "SEXO": sexo or None,
            "ESTADO_CIVIL": (datos.get("estado_civil") or "S")[:1].upper(), "NUM_HIJOS": 0,
            "USUARIO_CREADOR": esq.usuario, "FECHA_HORA_CREACION": mse._ahora(),
            "USUARIO_ULT_MODIF": esq.usuario, "FECHA_HORA_ULT_MODIF": mse._ahora(),
        }
        valores = {k: v for k, v in valores.items() if v is not None}
        try:
            empleado_id = mse._insertar(esq, "EMPLEADOS", valores, plantilla, _COPIAR, "EMPLEADO_ID", "ID_CATALOGOS")
        except fdb.DatabaseError as e:
            raise mse.ErrorMicrosip("Alta del empleado (EMPLEADOS)", mse._error_fb(e))
        if probar:
            con.rollback()
        else:
            con.commit()
        return {"empleado_id": empleado_id, "numero": numero, "puesto_id": puesto_id, "puesto_creado": puesto_creado,
                "depto_id": depto["DEPTO_NO_ID"], "probado": probar, "base": config.get("microsip_ruta_db") or ""}
    except fdb.DatabaseError as e:
        con.rollback()
        raise mse.ErrorMicrosip("Microsip", mse._error_fb(e))
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
