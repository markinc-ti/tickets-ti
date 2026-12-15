# -*- coding: utf-8 -*-
"""Asistencia: las vacaciones de Microsip vuelven a justificar las faltas (la consulta tronaba por los numeros 'U<id>')."""
import os, sys

NOMBRE = 'fix_asistencia_vacaciones_microsip.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    # Vacaciones aprobadas en Microsip (si la empresa lo tiene conectado)\n    try:\n        config = db.obtener_config_microsip(empresa_id)\n        numeros = [e[\"numero_empleado\"] for e in empleados]\n        if numeros and config and config.get(\"microsip_host\"):\n            por_numero = {asistencia.normalizar_codigo(e[\"numero_empleado\"]): e[\"id\"] for e in empleados}\n            # Máximo 8 segundos: si Microsip no contesta, el reporte sale igual (sin esas vacaciones).",
   "    # Vacaciones aprobadas en Microsip (si la empresa lo tiene conectado)\n    try:\n        config = db.obtener_config_microsip(empresa_id)\n        # Solo números reales de Microsip: los \"U<id>\" (gente sin No. de empleado ligada por el checador)\n        # tronaban la consulta y se perdían TODAS las vacaciones (salían como faltas).\n        numeros = [e[\"numero_empleado\"] for e in empleados\n                   if e[\"id\"] not in sin_numero_ids and str(e.get(\"numero_empleado\") or \"\").strip().isdigit()]\n        if numeros and config and config.get(\"microsip_host\"):\n            por_numero = {asistencia.normalizar_codigo(e[\"numero_empleado\"]): e[\"id\"] for e in empleados}\n            # Máximo 8 segundos: si Microsip no contesta, el reporte sale igual (sin esas vacaciones)."
  ]
 ],
 "backend/microsip.py": [
  [
   "    VACACIONES) de VARIOS empleados a la vez, en una sola consulta —\n    para la bitácora de ausencias de RH. numeros_empleado: lista de\n    NUMERO (el mismo que se guarda en users.numero_empleado).\"\"\"\n    numeros = [str(n).strip() for n in (numeros_empleado or []) if str(n or \"\").strip()]\n    if not numeros:\n        return []\n    con = _conectar(config)",
   "    VACACIONES) de VARIOS empleados a la vez, en una sola consulta —\n    para la bitácora de ausencias de RH. numeros_empleado: lista de\n    NUMERO (el mismo que se guarda en users.numero_empleado).\"\"\"\n    # EMPLEADOS.NUMERO es numérico: un valor que no es número tumba toda la consulta.\n    numeros = [str(n).strip() for n in (numeros_empleado or []) if str(n or \"\").strip().isdigit()]\n    if not numeros:\n        return []\n    con = _conectar(config)"
  ],
  [
   "        dias = float(dias) if dias is not None else 0.0\n        fecha_fin = None\n        if fecha_inicial and dias:\n            import datetime as _dt\n            fecha_fin = (fecha_inicial + _dt.timedelta(days=max(int(dias) - 1, 0))).isoformat()\n        resultado.append({\n            \"numero_empleado\": numero,\n            \"nombre_completo\": (nombre or \"\").strip(),",
   "        dias = float(dias) if dias is not None else 0.0\n        fecha_fin = None\n        if fecha_inicial and dias:\n            # Último día real: los domingos, festivos y asuetos no cuentan como vacaciones.\n            try:\n                import calendario_laboral\n                fecha_fin = calendario_laboral.rango_laboral(fecha_inicial, int(round(dias)) or 1)[1].isoformat()\n            except Exception:\n                import datetime as _dt\n                fecha_fin = (fecha_inicial + _dt.timedelta(days=max(int(dias) - 1, 0))).isoformat()\n        resultado.append({\n            \"numero_empleado\": numero,\n            \"nombre_completo\": (nombre or \"\").strip(),"
  ]
 ]
}

NUEVOS = {}


def leer(ruta):
    with open(ruta, "rb") as f:
        crudo = f.read().decode("utf-8")
    return crudo.replace("\r\n", "\n"), "\r\n" in crudo


def escribir(ruta, texto, crlf):
    if crlf:
        texto = texto.replace("\n", "\r\n")
    with open(ruta, "wb") as f:
        f.write(texto.encode("utf-8"))


def main():
    if sys.version_info < (3, 0):
        print("Este script necesita Python 3. Correlo con:  py -3 " + NOMBRE)
        sys.exit(1)
    if not os.path.exists(MARCA):
        print("Corre el script dentro de la carpeta " + CARPETA + " (no encontre " + MARCA + ").")
        sys.exit(1)
    cambios, errores = {}, []
    for ruta, pasos in ARCHIVOS.items():
        texto, crlf = leer(ruta)
        original = texto
        for i, (viejo, nuevo) in enumerate(pasos, 1):
            if nuevo in texto:
                continue
            n = texto.count(viejo)
            if n == 1:
                texto = texto.replace(viejo, nuevo)
            else:
                errores.append("{}: cambio #{} -- {}".format(ruta, i, "no encontre el texto donde va" if n == 0 else "el texto aparece varias veces"))
        if texto != original:
            cambios[ruta] = (texto, crlf)
    if errores:
        print("No se cambio nada. Problemas:")
        for e in errores:
            print("  - " + e)
        sys.exit(1)
    nuevos = 0
    for ruta, contenido in NUEVOS.items():
        if os.path.exists(ruta) and leer(ruta)[0] == contenido:
            continue
        os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
        escribir(ruta, contenido, False)
        print("Creado/actualizado:", ruta)
        nuevos += 1
    for ruta, (texto, crlf) in cambios.items():
        escribir(ruta, texto, crlf)
        print("Actualizado:", ruta)
    if not cambios and not nuevos:
        print("Todo ya estaba aplicado, no hubo cambios.")
    else:
        print("Listo. Ahora sube los cambios con git (add, commit, push).")


if __name__ == "__main__":
    main()
