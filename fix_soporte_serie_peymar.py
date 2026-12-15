# -*- coding: utf-8 -*-
"""Soporte: lectura de la serie en la etiqueta Peymar (prefijo PEY2024-CF + consecutivo del recuadro negro = PEY2024-CF2748) y la serie se busca igual con o sin guiones/espacios."""
import os, sys

NOMBRE = 'fix_soporte_serie_peymar'
CARPETA = 'tickets-ti'
MARCA = 'backend/ia.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    except RuntimeError as e:\n        raise HTTPException(status_code=400, detail=str(e))\n    serie = (r.get(\"numero_serie\") or \"\").strip().upper()\n    previos = db.listar_soporte(usuario[\"empresa_id\"], q=serie, limite=5) if serie else []\n    return {**r, \"numero_serie\": serie or None, \"reportes_previos\": _previos_serie(previos, serie)}\n\n\ndef _previos_serie(reportes, serie):\n    return [{\"id\": x[\"id\"], \"folio_txt\": soporte_pdf.folio_txt(x), \"cliente_nombre\": x[\"cliente_nombre\"], \"creado_en\": x[\"creado_en\"],\n             \"estado_nombre\": db.ESTADOS_SOPORTE.get(x[\"estado\"], x[\"estado\"])}\n            for x in reportes if (x.get(\"numero_serie\") or \"\").upper() == serie]\n\n\n@app.get(\"/api/soporte/por-serie\")",
   "    except RuntimeError as e:\n        raise HTTPException(status_code=400, detail=str(e))\n    serie = (r.get(\"numero_serie\") or \"\").strip().upper()\n    previos = db.listar_soporte(usuario[\"empresa_id\"], serie=serie, limite=5) if serie else []\n    return {**r, \"numero_serie\": serie or None, \"reportes_previos\": _previos_serie(previos, serie)}\n\n\ndef _previos_serie(reportes, serie):\n    return [{\"id\": x[\"id\"], \"folio_txt\": soporte_pdf.folio_txt(x), \"cliente_nombre\": x[\"cliente_nombre\"], \"creado_en\": x[\"creado_en\"],\n             \"estado_nombre\": db.ESTADOS_SOPORTE.get(x[\"estado\"], x[\"estado\"])}\n            for x in reportes if db.serie_normal(x.get(\"numero_serie\")) == db.serie_normal(serie)]\n\n\n@app.get(\"/api/soporte/por-serie\")"
  ],
  [
   "    serie = (serie or \"\").strip().upper()\n    if len(serie) < 3:\n        return {\"reportes_previos\": [], \"ultimo\": None}\n    previos = _previos_serie(db.listar_soporte(usuario[\"empresa_id\"], q=serie, limite=20), serie)\n    ultimo = None\n    if previos:\n        u = db.obtener_soporte(usuario[\"empresa_id\"], previos[0][\"id\"])",
   "    serie = (serie or \"\").strip().upper()\n    if len(serie) < 3:\n        return {\"reportes_previos\": [], \"ultimo\": None}\n    previos = _previos_serie(db.listar_soporte(usuario[\"empresa_id\"], serie=serie, limite=20), serie)\n    ultimo = None\n    if previos:\n        u = db.obtener_soporte(usuario[\"empresa_id\"], previos[0][\"id\"])"
  ]
 ],
 "backend/db.py": [
  [
   "    return r\n\n\ndef listar_soporte(empresa_id, estado=None, q=None, limite=500, con_importado=False, desde=None, hasta=None, tipo=None):\n    \"\"\"desde / hasta: 'AAAA-MM-DD' (incluidos) sobre la fecha de creación del reporte.\"\"\"\n    conn = get_connection()\n    cur = conn.cursor()",
   "    return r\n\n\ndef serie_normal(s):\n    \"\"\"Serie para comparar: solo letras y números (\"PEY2024-CF 2748\" = \"pey2024cf2748\").\"\"\"\n    return re.sub(r\"[^A-Z0-9]\", \"\", str(s or \"\").upper())\n\n\ndef listar_soporte(empresa_id, estado=None, q=None, limite=500, con_importado=False, desde=None, hasta=None, tipo=None, serie=None):\n    \"\"\"desde / hasta: 'AAAA-MM-DD' (incluidos) sobre la fecha de creación del reporte.\"\"\"\n    conn = get_connection()\n    cur = conn.cursor()"
  ],
  [
   "        filtros.append(\"SUBSTRING(r.creado_en, 1, 10) <= %s\"); valores.append(str(hasta)[:10])\n    if tipo:\n        filtros.append(\"r.tipo_servicio = %s\"); valores.append(tipo)\n    if q:\n        filtros.append(\"\"\"(r.cliente_nombre ILIKE %s OR r.numero_serie ILIKE %s OR r.cliente_telefono ILIKE %s\n                         OR r.tipo_unidad ILIKE %s OR CAST(r.folio AS TEXT) = %s)\"\"\")",
   "        filtros.append(\"SUBSTRING(r.creado_en, 1, 10) <= %s\"); valores.append(str(hasta)[:10])\n    if tipo:\n        filtros.append(\"r.tipo_servicio = %s\"); valores.append(tipo)\n    if serie:   # misma serie aunque se haya escrito con o sin guiones / espacios\n        filtros.append(\"REGEXP_REPLACE(UPPER(COALESCE(r.numero_serie, '')), '[^A-Z0-9]', '', 'g') = %s\"); valores.append(serie_normal(serie))\n    if q:\n        filtros.append(\"\"\"(r.cliente_nombre ILIKE %s OR r.numero_serie ILIKE %s OR r.cliente_telefono ILIKE %s\n                         OR r.tipo_unidad ILIKE %s OR CAST(r.folio AS TEXT) = %s)\"\"\")"
  ]
 ],
 "backend/ia.py": [
  [
   "\n\nPROMPT_LECTURA_SERIE = \"\"\"Esta es la foto de la etiqueta o placa de una unidad dental (o de un equipo dental). \\\nLee el NÚMERO DE SERIE tal cual aparece (suele venir junto a \"S/N\", \"SN\", \"No. de serie\", \"Serial\", \"Serie\" o en un código \\\nde barras con su texto). Si se ve, lee también el MODELO y la MARCA.\n\nReglas:\n- Copia la serie exactamente: letras, números y guiones, sin espacios extra. No inventes caracteres que no se lean.\n- Si hay varios números, la serie es la que está junto a S/N o Serie; no confundas con el modelo, el voltaje, la fecha o el lote.\n- Si de plano no se lee la serie, regresa null.\n\nResponde ÚNICAMENTE con JSON válido, con esta forma exacta:",
   "\n\nPROMPT_LECTURA_SERIE = \"\"\"Esta es la foto de la etiqueta o placa de una unidad dental (o de un equipo dental). \\\nLee el NÚMERO DE SERIE tal cual aparece (suele venir junto a \"S/N\", \"SN\", \"No. de serie\", \"Número de serie\", \"Serial\", \\\n\"Serie\" o en un código de barras con su texto). Si se ve, lee también el MODELO y la MARCA.\n\nEtiqueta de PEYMAR (la más común): tabla con las casillas EQUIPAMIENTO, MODELO y NÚMERO DE SERIE. En la casilla \\\nNÚMERO DE SERIE la serie viene en DOS partes: un prefijo impreso \"PEY<año>-<letras del modelo>\" (ej. \"PEY2024-CF\") y, \\\npegado a la derecha, el CONSECUTIVO en un recuadro negro con letras blancas (ej. \"2748\"). La serie completa es el prefijo \\\ny el consecutivo juntos, sin espacio: \"PEY2024-CF2748\". Nunca regreses solo el prefijo: si el consecutivo no se lee, \\\nregresa el prefijo y pon confianza \"baja\". Ahí mismo: MODELO = lo de la casilla MODELO (ej. \"LUXOR CF\") y MARCA = \"PEYMAR\".\n\nReglas:\n- Copia la serie exactamente: letras, números y guiones, sin espacios. No inventes caracteres que no se lean.\n- Si hay varios números, la serie es la que está junto a S/N o Número de serie; no confundas con el modelo, el voltaje, \\\nla presión, el consumo, el código postal, el teléfono, la fecha, el lote ni el registro de certificación (ej. \"Cert-11034\").\n- Si de plano no se lee la serie, regresa null.\n\nResponde ÚNICAMENTE con JSON válido, con esta forma exacta:"
  ],
  [
   "    if not isinstance(r, dict):\n        r = {}\n    limpio = lambda v: (\" \".join(str(v).split())[:120] or None) if v not in (None, \"\", \"null\") else None\n    return {\"numero_serie\": limpio(r.get(\"numero_serie\")), \"modelo\": limpio(r.get(\"modelo\")), \"marca\": limpio(r.get(\"marca\")),\n            \"confianza\": r.get(\"confianza\") if r.get(\"confianza\") in (\"alta\", \"media\", \"baja\") else \"media\"}\n\n",
   "    if not isinstance(r, dict):\n        r = {}\n    limpio = lambda v: (\" \".join(str(v).split())[:120] or None) if v not in (None, \"\", \"null\") else None\n    serie = limpio(r.get(\"numero_serie\"))\n    if serie:\n        serie = re.sub(r\"\\s+\", \"\", serie).upper()   # \"PEY2024-CF 2748\" → \"PEY2024-CF2748\"\n    return {\"numero_serie\": serie, \"modelo\": limpio(r.get(\"modelo\")), \"marca\": limpio(r.get(\"marca\")),\n            \"confianza\": r.get(\"confianza\") if r.get(\"confianza\") in (\"alta\", \"media\", \"baja\") else \"media\"}\n\n"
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
