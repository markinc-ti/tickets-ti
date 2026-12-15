# -*- coding: utf-8 -*-
"""Recibos y datos de nomina de Microsip solo para Mark Inc: Peymar (RH sin Microsip) queda como estaba."""
import os, sys

NOMBRE = 'fix_rh_nomina_solo_markinc'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "# Cada quien ve SOLO lo suyo: todo se busca por el número de empleado de la persona en la app,\n# y un recibo solo se entrega si su EMPLEADO_ID es el de esa persona.\n\ndef _mi_nomina_contexto(usuario):\n    persona = db.obtener_usuario_por_id(usuario[\"empresa_id\"], usuario[\"id\"])\n    if not persona or not persona.get(\"numero_empleado\"):\n        return None, None, \"No tienes número de empleado capturado — pídele a RH que lo agregue en tu perfil.\"",
   "# Cada quien ve SOLO lo suyo: todo se busca por el número de empleado de la persona en la app,\n# y un recibo solo se entrega si su EMPLEADO_ID es el de esa persona.\n\ndef _nomina_microsip_aplica(empresa_id):\n    \"\"\"Recibos/datos de nómina de Microsip: solo empresas con RH en Microsip (Mark Inc). Peymar (\"RH sin\n    Microsip\") se queda como estaba: ni Mi cuenta ni RH muestran nada de esto.\"\"\"\n    return not db.config_rh_empresa(empresa_id)[\"rh_sin_microsip\"]\n\n\ndef _mi_nomina_contexto(usuario):\n    if not _nomina_microsip_aplica(usuario[\"empresa_id\"]):\n        return None, None, \"Tu empresa no tiene Microsip configurado.\"\n    persona = db.obtener_usuario_por_id(usuario[\"empresa_id\"], usuario[\"id\"])\n    if not persona or not persona.get(\"numero_empleado\"):\n        return None, None, \"No tienes número de empleado capturado — pídele a RH que lo agregue en tu perfil.\""
  ],
  [
   "    \"\"\"RFC, CURP, número de seguridad social y la lista de recibos de nómina de la persona.\"\"\"\n    persona, config, motivo = _mi_nomina_contexto(usuario)\n    if motivo:\n        return {\"disponible\": False, \"motivo\": motivo}\n    try:\n        emp, recibos = microsip_nomina.listar_recibos(config, persona[\"numero_empleado\"])\n    except Exception as e:",
   "    \"\"\"RFC, CURP, número de seguridad social y la lista de recibos de nómina de la persona.\"\"\"\n    persona, config, motivo = _mi_nomina_contexto(usuario)\n    if motivo:\n        return {\"disponible\": False, \"motivo\": motivo, \"oculto\": not _nomina_microsip_aplica(usuario[\"empresa_id\"])}\n    try:\n        emp, recibos = microsip_nomina.listar_recibos(config, persona[\"numero_empleado\"])\n    except Exception as e:"
  ],
  [
   "@app.get(\"/api/rh/empleados-microsip\")\ndef api_rh_empleados_microsip(usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"Empleados de Microsip Nómina con puesto y departamento de su ficha, cruzados con su usuario de la app.\"\"\"\n    _requiere_microsip_disponible()\n    config = db.obtener_config_microsip(usuario[\"empresa_id\"])\n    if not config or not config.get(\"microsip_host\"):",
   "@app.get(\"/api/rh/empleados-microsip\")\ndef api_rh_empleados_microsip(usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"Empleados de Microsip Nómina con puesto y departamento de su ficha, cruzados con su usuario de la app.\"\"\"\n    if not _nomina_microsip_aplica(usuario[\"empresa_id\"]):\n        raise HTTPException(status_code=400, detail=\"Esta empresa lleva RH sin Microsip.\")\n    _requiere_microsip_disponible()\n    config = db.obtener_config_microsip(usuario[\"empresa_id\"])\n    if not config or not config.get(\"microsip_host\"):"
  ],
  [
   "@app.put(\"/api/rh/nomina-impresion\")\ndef api_rh_nomina_impresion(payload: NominaImpresionIn, usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"RH habilita (o quita) a uno o varios empleados para imprimir sus recibos en Mi cuenta.\"\"\"\n    numeros = [str(n).strip() for n in payload.numeros if str(n).strip()]\n    if not numeros:\n        raise HTTPException(status_code=400, detail=\"No indicaste empleados.\")",
   "@app.put(\"/api/rh/nomina-impresion\")\ndef api_rh_nomina_impresion(payload: NominaImpresionIn, usuario: dict = Depends(requiere_datos_empleado_rh)):\n    \"\"\"RH habilita (o quita) a uno o varios empleados para imprimir sus recibos en Mi cuenta.\"\"\"\n    if not _nomina_microsip_aplica(usuario[\"empresa_id\"]):\n        raise HTTPException(status_code=400, detail=\"Esta empresa lleva RH sin Microsip.\")\n    numeros = [str(n).strip() for n in payload.numeros if str(n).strip()]\n    if not numeros:\n        raise HTTPException(status_code=400, detail=\"No indicaste empleados.\")"
  ],
  [
   "\n\ndef _config_nomina_rh(usuario):\n    _requiere_microsip_disponible()\n    config = db.obtener_config_microsip(usuario[\"empresa_id\"])\n    if not config or not config.get(\"microsip_host\"):",
   "\n\ndef _config_nomina_rh(usuario):\n    if not _nomina_microsip_aplica(usuario[\"empresa_id\"]):\n        raise HTTPException(status_code=400, detail=\"Esta empresa lleva RH sin Microsip.\")\n    _requiere_microsip_disponible()\n    config = db.obtener_config_microsip(usuario[\"empresa_id\"])\n    if not config or not config.get(\"microsip_host\"):"
  ]
 ],
 "frontend/index.html": [
  [
   "  } catch (e) { cont.innerHTML = ''; return; }\n  if (!MI_NOMINA.disponible) {\n    // Peymar u otra empresa sin Microsip: no mostramos nada para no confundir.\n    cont.innerHTML = /Microsip no está|no tiene Microsip/.test(MI_NOMINA.motivo || '') ? ''\n      : `<p style=\"font-size:12px; color:var(--muted);\">🧾 Nómina: ${escapeHtml(MI_NOMINA.motivo || '')}</p>`;\n    return;\n  }",
   "  } catch (e) { cont.innerHTML = ''; return; }\n  if (!MI_NOMINA.disponible) {\n    // Peymar u otra empresa sin Microsip: no mostramos nada para no confundir.\n    cont.innerHTML = MI_NOMINA.oculto || /Microsip no está|no tiene Microsip/.test(MI_NOMINA.motivo || '') ? ''\n      : `<p style=\"font-size:12px; color:var(--muted);\">🧾 Nómina: ${escapeHtml(MI_NOMINA.motivo || '')}</p>`;\n    return;\n  }"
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
