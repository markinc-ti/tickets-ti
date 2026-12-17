"""Datos de nómina del propio empleado desde Microsip Nómina (solo lectura).

- EMPLEADOS: RFC, CURP y REG_IMSS (número de seguridad social).
- PAGOS_NOMINA (un renglón por recibo) + NOMINAS (periodo y fecha de pago).
- El CFDI timbrado de cada recibo está en REPOSITORIO_CFDI (CFDI_ID =
  PAGOS_NOMINA.CFDI_ASOCIADO_ID), con el XML completo. De ese XML se arma el
  recibo impreso (recibo_nomina_pdf.py), igual que Microsip arma el suyo.
- Si un recibo no tiene CFDI, se arma con PAGOS_NOMINA_DET + CONCEPTOS_NO.

Todo filtra por el EMPLEADO_ID que corresponde al número de empleado de la
persona en la app: nadie puede pedir un recibo de otro.
"""
import xml.etree.ElementTree as ET

import microsip

TIPOS_NOMINA = {"N": "Normal", "E": "Extraordinaria", "A": "Aguinaldo", "P": "PTU", "F": "Finiquito",
                "L": "Liquidación", "V": "Vacaciones"}


def _txt(v):
    return (v or "").strip() if isinstance(v, str) else v


def _fecha(v):
    return v.isoformat()[:10] if v else None


def _empleado(cur, numero):
    try:
        num = int(str(numero).strip())
    except (TypeError, ValueError):
        return None
    cur.execute("""SELECT FIRST 1 EMPLEADO_ID, NUMERO, NOMBRE_COMPLETO, NOMBRES, APELLIDO_PATERNO, APELLIDO_MATERNO,
                          RFC, CURP, REG_IMSS, FECHA_INGRESO, ESTATUS, SALARIO_DIARIO, SALARIO_INTEG
                   FROM EMPLEADOS WHERE NUMERO = ?""", (num,))
    r = cur.fetchone()
    if not r:
        return None
    nombre = " ".join(x for x in (_txt(r[3]), _txt(r[4]), _txt(r[5])) if x) or _txt(r[2])
    return {"empleado_id": r[0], "numero": r[1], "nombre": nombre, "rfc": _txt(r[6]) or None,
            "curp": _txt(r[7]) or None, "nss": _txt(r[8]) or None, "fecha_ingreso": _fecha(r[9]),
            "estatus": _txt(r[10]), "salario_diario": float(r[11]) if r[11] is not None else None,
            "salario_integrado": float(r[12]) if r[12] is not None else None}


def datos_empleado(config, numero):
    con = microsip._conectar(config)
    try:
        return _empleado(con.cursor(), numero)
    finally:
        con.close()


def listar_recibos(config, numero, limite=120):
    con = microsip._conectar(config)
    try:
        cur = con.cursor()
        emp = _empleado(cur, numero)
        if not emp:
            return None, []
        cur.execute(f"""
            SELECT FIRST {int(limite)} p.PAGO_NOMINA_ID, n.FECHA_PAGO, n.FECHA_INICIAL, n.FECHA_FINAL, p.TIPO_NOM,
                   p.TOTAL_PERCEP, p.TOTAL_RETEN, p.TOTAL_OTROS_PAGOS, p.CFDI_ASOCIADO_ID,
                   r.UUID, r.FECHA_CANCELACION, r.IMPORTE, p.FECHA, p.APLICADO
            FROM PAGOS_NOMINA p
            JOIN NOMINAS n ON n.NOMINA_ID = p.NOMINA_ID
            LEFT JOIN REPOSITORIO_CFDI r ON r.CFDI_ID = p.CFDI_ASOCIADO_ID
            WHERE p.EMPLEADO_ID = ?
            ORDER BY COALESCE(n.FECHA_PAGO, p.FECHA) DESC, p.PAGO_NOMINA_ID DESC""", (emp["empleado_id"],))
        recibos = []
        for (pid, fpago, fini, ffin, tipo, perc, ret, otros, cfdi_id, uuid, fcanc, importe, fecha, aplicado) in cur.fetchall():
            perc, ret, otros = float(perc or 0), float(ret or 0), float(otros or 0)
            recibos.append({
                "pago_id": pid,
                "fecha_pago": _fecha(fpago or fecha),
                "periodo_inicio": _fecha(fini), "periodo_fin": _fecha(ffin),
                "tipo": TIPOS_NOMINA.get(_txt(tipo), _txt(tipo) or ""),
                "percepciones": round(perc + otros, 2), "deducciones": round(ret, 2),
                "neto": round(float(importe) if importe is not None else perc + otros - ret, 2),
                "uuid": _txt(uuid) or None, "timbrado": bool(cfdi_id and uuid),
                "cancelado": bool(fcanc), "aplicado": _txt(aplicado) == "S",
            })
        return emp, recibos
    finally:
        con.close()


def _pago(cur, emp, pago_id):
    cur.execute("""SELECT p.PAGO_NOMINA_ID, p.CFDI_ASOCIADO_ID, n.FECHA_PAGO, n.FECHA_INICIAL, n.FECHA_FINAL, p.TIPO_NOM,
                          p.DIAS_TRAB, p.TOTAL_PERCEP, p.TOTAL_RETEN, p.TOTAL_OTROS_PAGOS, p.SALARIO_INTEG, p.FECHA,
                          pu.NOMBRE, de.NOMBRE
                   FROM PAGOS_NOMINA p JOIN NOMINAS n ON n.NOMINA_ID = p.NOMINA_ID
                   LEFT JOIN PUESTOS_NO pu ON pu.PUESTO_NO_ID = p.PUESTO_NO_ID
                   LEFT JOIN DEPTOS_NO de ON de.DEPTO_NO_ID = p.DEPTO_NO_ID
                   WHERE p.PAGO_NOMINA_ID = ? AND p.EMPLEADO_ID = ?""", (int(pago_id), emp["empleado_id"]))
    return cur.fetchone()


def obtener_recibo(config, numero, pago_id):
    """{'xml': str|None, 'nom_arch', 'datos': dict} del recibo, o None si no es de esa persona."""
    con = microsip._conectar(config)
    try:
        cur = con.cursor()
        emp = _empleado(cur, numero)
        if not emp:
            return None
        p = _pago(cur, emp, pago_id)
        if not p:
            return None
        xml, nom_arch, cancelado = None, None, False
        if p[1]:
            cur.execute("SELECT XML, NOM_ARCH, FECHA_CANCELACION FROM REPOSITORIO_CFDI WHERE CFDI_ID = ?", (p[1],))
            r = cur.fetchone()
            if r and r[0]:
                xml = r[0].read() if hasattr(r[0], "read") else r[0]
                if isinstance(xml, bytes):
                    xml = xml.decode("utf-8", "replace")
                nom_arch, cancelado = _txt(r[1]), bool(r[2])
        if xml:
            datos = datos_de_xml(xml)
        else:
            datos = _datos_sin_cfdi(cur, emp, p)
        # Puesto y departamento: los de Microsip para ese pago (catálogo de puestos/departamentos).
        # El XML timbrado a veces trae otro texto (ej. "Ventas Mostrador" cuando Microsip dice
        # "LIDER DE SISTEMAS"); el del XML se conserva aparte para consulta.
        if p[12] or p[13]:
            datos["puesto_cfdi"], datos["departamento_cfdi"] = datos.get("puesto"), datos.get("departamento")
            datos["puesto"] = _nombre(p[12]) or datos.get("puesto")
            datos["departamento"] = _nombre(p[13]) or datos.get("departamento")
        datos["cancelado"] = cancelado
        datos["numero_empleado"] = datos.get("numero_empleado") or str(emp["numero"])
        return {"xml": xml, "nom_arch": nom_arch, "datos": datos}
    finally:
        con.close()


def _datos_sin_cfdi(cur, emp, p):
    cur.execute("""SELECT c.CLAVE, c.NOMBRE, c.NATURALEZA, d.IMPORTE, d.IMPORTE_GRAVABLE, d.IMPORTE_EXENTO
                   FROM PAGOS_NOMINA_DET d JOIN CONCEPTOS_NO c ON c.CONCEPTO_NO_ID = d.CONCEPTO_NO_ID
                   WHERE d.PAGO_NOMINA_ID = ? AND d.IMPORTE <> 0 ORDER BY c.CLAVE""", (p[0],))
    perc, ded = [], []
    for clave, nombre, nat, imp, grav, exen in cur.fetchall():
        fila = {"clave": _txt(clave), "concepto": _txt(nombre), "importe": float(imp or 0),
                "gravado": float(grav or 0), "exento": float(exen or 0)}
        (ded if _txt(nat) == "D" else perc).append(fila)
    tp = round(sum(f["importe"] for f in perc), 2)
    td = round(sum(f["importe"] for f in ded), 2)
    return {"timbrado": False, "emisor_nombre": "", "emisor_rfc": "", "registro_patronal": "",
            "receptor_nombre": emp["nombre"], "rfc": emp["rfc"], "curp": emp["curp"], "nss": emp["nss"],
            "fecha_ingreso": emp["fecha_ingreso"], "puesto": "", "departamento": "",
            "fecha_pago": _fecha(p[2] or p[11]), "periodo_inicio": _fecha(p[3]), "periodo_fin": _fecha(p[4]),
            "tipo": TIPOS_NOMINA.get(_txt(p[5]), _txt(p[5]) or ""), "dias_pagados": float(p[6] or 0),
            "salario_diario": emp["salario_diario"], "sdi": float(p[10] or 0) or emp["salario_integrado"],
            "percepciones": perc, "deducciones": ded, "otros_pagos": [],
            "total_percepciones": tp, "total_deducciones": td, "total_otros": 0.0, "neto": round(tp - td, 2)}


PERIODICIDAD = {"01": "Diario", "02": "Semanal", "03": "Catorcenal", "04": "Quincenal", "05": "Mensual",
                "06": "Bimestral", "07": "Unidad obra", "08": "Comisión", "09": "Precio alzado", "10": "Decenal",
                "99": "Otra"}


def _local(tag):
    return tag.split("}")[-1]


def _hijo(el, nombre):
    if el is None:
        return None
    for h in el:
        if _local(h.tag) == nombre:
            return h
    return None


def _hijos(el, nombre):
    return [h for h in (el if el is not None else []) if _local(h.tag) == nombre]


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def datos_de_xml(xml):
    raiz = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    emisor, receptor = _hijo(raiz, "Emisor"), _hijo(raiz, "Receptor")
    comp = _hijo(raiz, "Complemento")
    nom = _hijo(comp, "Nomina")
    tfd = _hijo(comp, "TimbreFiscalDigital")
    n_em, n_re = _hijo(nom, "Emisor"), _hijo(nom, "Receptor")
    a = lambda el, k: (el.get(k) if el is not None else None) or ""

    percs = [{"clave": a(p, "Clave"), "tipo_sat": a(p, "TipoPercepcion"), "concepto": a(p, "Concepto"),
              "gravado": _f(a(p, "ImporteGravado")), "exento": _f(a(p, "ImporteExento")),
              "importe": round(_f(a(p, "ImporteGravado")) + _f(a(p, "ImporteExento")), 2)}
             for p in _hijos(_hijo(nom, "Percepciones"), "Percepcion")]
    deds = [{"clave": a(d, "Clave"), "tipo_sat": a(d, "TipoDeduccion"), "concepto": a(d, "Concepto"),
             "importe": _f(a(d, "Importe"))} for d in _hijos(_hijo(nom, "Deducciones"), "Deduccion")]
    otros = []
    for o in _hijos(_hijo(nom, "OtrosPagos"), "OtroPago"):
        sub = _hijo(o, "SubsidioAlEmpleo")
        otros.append({"clave": a(o, "Clave"), "tipo_sat": a(o, "TipoOtroPago"), "concepto": a(o, "Concepto"),
                      "importe": _f(a(o, "Importe")),
                      "subsidio_causado": _f(a(sub, "SubsidioCausado")) if sub is not None else None})
    antig = a(n_re, "Antigüedad") or a(n_re, "Antiguedad")
    return {
        "timbrado": tfd is not None,
        "version": a(raiz, "Version"), "serie": a(raiz, "Serie"), "folio": a(raiz, "Folio"),
        "fecha_emision": a(raiz, "Fecha"), "lugar_expedicion": a(raiz, "LugarExpedicion"),
        "no_certificado": a(raiz, "NoCertificado"), "sello": a(raiz, "Sello"),
        "metodo_pago": a(raiz, "MetodoPago"), "moneda": a(raiz, "Moneda"),
        "subtotal": _f(a(raiz, "SubTotal")), "descuento": _f(a(raiz, "Descuento")), "total": _f(a(raiz, "Total")),
        "emisor_nombre": a(emisor, "Nombre"), "emisor_rfc": a(emisor, "Rfc"), "regimen_emisor": a(emisor, "RegimenFiscal"),
        "registro_patronal": a(n_em, "RegistroPatronal"),
        "receptor_nombre": a(receptor, "Nombre"), "rfc": a(receptor, "Rfc"),
        "cp_receptor": a(receptor, "DomicilioFiscalReceptor"), "uso_cfdi": a(receptor, "UsoCFDI"),
        "curp": a(n_re, "Curp"), "nss": a(n_re, "NumSeguridadSocial"), "fecha_ingreso": a(n_re, "FechaInicioRelLaboral"),
        "antiguedad": antig, "numero_empleado": a(n_re, "NumEmpleado"), "departamento": a(n_re, "Departamento"),
        "puesto": a(n_re, "Puesto"), "tipo_contrato": a(n_re, "TipoContrato"), "tipo_jornada": a(n_re, "TipoJornada"),
        "tipo_regimen": a(n_re, "TipoRegimen"), "riesgo_puesto": a(n_re, "RiesgoPuesto"),
        "periodicidad": PERIODICIDAD.get(a(n_re, "PeriodicidadPago"), a(n_re, "PeriodicidadPago")),
        "sbc": _f(a(n_re, "SalarioBaseCotApor")), "sdi": _f(a(n_re, "SalarioDiarioIntegrado")),
        "entidad": a(n_re, "ClaveEntFed"), "cuenta_bancaria": a(n_re, "CuentaBancaria"),
        "tipo": {"O": "Ordinaria", "E": "Extraordinaria"}.get(a(nom, "TipoNomina"), a(nom, "TipoNomina")),
        "fecha_pago": a(nom, "FechaPago"), "periodo_inicio": a(nom, "FechaInicialPago"),
        "periodo_fin": a(nom, "FechaFinalPago"), "dias_pagados": _f(a(nom, "NumDiasPagados")),
        "percepciones": percs, "deducciones": deds, "otros_pagos": otros,
        "total_percepciones": _f(a(nom, "TotalPercepciones")), "total_deducciones": _f(a(nom, "TotalDeducciones")),
        "total_otros": _f(a(nom, "TotalOtrosPagos")),
        "neto": _f(a(raiz, "Total")),
        "uuid": a(tfd, "UUID"), "fecha_timbrado": a(tfd, "FechaTimbrado"), "rfc_prov_certif": a(tfd, "RfcProvCertif"),
        "sello_cfd": a(tfd, "SelloCFD"), "no_certificado_sat": a(tfd, "NoCertificadoSAT"), "sello_sat": a(tfd, "SelloSAT"),
        "version_tfd": a(tfd, "Version"),
    }


def _nombre(v):
    # La base no declara juego de caracteres: la Ñ llega como carácter de reemplazo.
    return " ".join(((v or "").replace("�", "Ñ")).split())


def listar_empleados(config):
    """Todos los empleados de Microsip Nómina con su puesto y departamento actuales (ficha del empleado)."""
    con = microsip._conectar(config)
    try:
        cur = con.cursor()
        cur.execute("""SELECT e.NUMERO, e.NOMBRES, e.APELLIDO_PATERNO, e.APELLIDO_MATERNO, e.NOMBRE_COMPLETO,
                              p.NOMBRE, d.NOMBRE, e.FECHA_INGRESO, e.ESTATUS
                       FROM EMPLEADOS e
                       LEFT JOIN PUESTOS_NO p ON p.PUESTO_NO_ID = e.PUESTO_NO_ID
                       LEFT JOIN DEPTOS_NO d ON d.DEPTO_NO_ID = e.DEPTO_NO_ID""")
        out = []
        for num, noms, ap, am, completo, puesto, depto, ingreso, estatus in cur.fetchall():
            nombre = _nombre(" ".join(x for x in (noms, ap, am) if x)) or _nombre(completo)
            out.append({"numero": num, "nombre": nombre, "puesto": _nombre(puesto), "departamento": _nombre(depto),
                        "fecha_ingreso": _fecha(ingreso), "activo": _txt(estatus) != "B"})
        out.sort(key=lambda e: (not e["activo"], e["departamento"], e["puesto"], e["nombre"]))
        return out
    finally:
        con.close()


def netos_quincena(config, inicio, fin):
    """{No. de empleado: neto depositado} de los recibos de nómina de ese periodo (sin cancelados).
    Para el recibo único de RH: nómina + efectivo − ahorro − préstamo."""
    con = microsip._conectar(config)
    try:
        cur = con.cursor()
        cur.execute("""SELECT e.NUMERO, p.TOTAL_PERCEP, p.TOTAL_RETEN, p.TOTAL_OTROS_PAGOS, r.IMPORTE, r.FECHA_CANCELACION
                       FROM PAGOS_NOMINA p
                       JOIN NOMINAS n ON n.NOMINA_ID = p.NOMINA_ID
                       JOIN EMPLEADOS e ON e.EMPLEADO_ID = p.EMPLEADO_ID
                       LEFT JOIN REPOSITORIO_CFDI r ON r.CFDI_ID = p.CFDI_ASOCIADO_ID
                       WHERE n.FECHA_INICIAL = ? AND n.FECHA_FINAL = ?""", (inicio, fin))
        out = {}
        for num, perc, ret, otros, importe, cancel in cur.fetchall():
            if cancel:
                continue
            neto = float(importe) if importe is not None else float(perc or 0) + float(otros or 0) - float(ret or 0)
            out[str(num)] = round(out.get(str(num), 0) + neto, 2)
        return out
    finally:
        con.close()


def puesto_empleado(config, numero):
    con = microsip._conectar(config)
    try:
        cur = con.cursor()
        cur.execute("""SELECT FIRST 1 p.NOMBRE FROM EMPLEADOS e LEFT JOIN PUESTOS_NO p ON p.PUESTO_NO_ID = e.PUESTO_NO_ID
                       WHERE e.NUMERO = ?""", (int(str(numero).strip()),))
        r = cur.fetchone()
        return _nombre(r[0]) if r and r[0] else ""
    finally:
        con.close()


def listar_empleados_completo(config):
    """Ficha completa de todos los empleados (solo lectura): para copiar una sola vez los datos de RH
    a la app cuando se deja de usar Microsip Nómina (dic 2026)."""
    con = microsip._conectar(config)
    try:
        cur = con.cursor()
        cur.execute("""SELECT e.NUMERO, e.NOMBRES, e.APELLIDO_PATERNO, e.APELLIDO_MATERNO, e.NOMBRE_COMPLETO,
                              e.RFC, e.CURP, e.REG_IMSS, e.FECHA_INGRESO, e.ESTATUS, e.SALARIO_DIARIO,
                              p.NOMBRE, d.NOMBRE
                       FROM EMPLEADOS e
                       LEFT JOIN PUESTOS_NO p ON p.PUESTO_NO_ID = e.PUESTO_NO_ID
                       LEFT JOIN DEPTOS_NO d ON d.DEPTO_NO_ID = e.DEPTO_NO_ID""")
        out = []
        for (num, noms, ap, am, completo, rfc, curp, imss, ingreso, estatus, sd, puesto, depto) in cur.fetchall():
            out.append({"numero": num, "nombres": _nombre(noms), "apellido_paterno": _nombre(ap), "apellido_materno": _nombre(am),
                        "nombre": _nombre(" ".join(x for x in (noms, ap, am) if x)) or _nombre(completo),
                        "rfc": (_txt(rfc) or "").upper() or None, "curp": (_txt(curp) or "").upper() or None,
                        "nss": _txt(imss) or None, "fecha_ingreso": _fecha(ingreso), "activo": _txt(estatus) != "B",
                        "salario_diario": float(sd) if sd is not None else None,
                        "puesto": _nombre(puesto), "departamento": _nombre(depto)})
        return out
    finally:
        con.close()
