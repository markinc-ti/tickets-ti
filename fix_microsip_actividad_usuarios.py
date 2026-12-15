# -*- coding: utf-8 -*-
"""Consulta de solo lectura: qué tanto usa Microsip cada usuario (documentos creados, última vez, sucursal)."""
import os, sys

NOMBRE = 'fix_microsip_actividad_usuarios.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_usuarios.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "    return datos\n\n\n@app.get(\"/api/microsip/lote-serie-faltante\")\ndef api_lote_serie_faltante(usuario: dict = Depends(requiere_admin_completo)):\n    \"\"\"Artículos con seguimiento por lote/serie cuya existencia no tiene lote/serie asignado, por almacén.\"\"\"",
   "    return datos\n\n\n@app.get(\"/api/microsip/usuarios/actividad\")\ndef api_actividad_usuarios_microsip(dias: int = 90, usuario: dict = Depends(requiere_admin_completo)):\n    \"\"\"Qué tanto usa Microsip cada usuario (documentos que creó, última vez y en qué sucursal). Solo lectura.\"\"\"\n    cfg = _config_microsip_o_error(usuario)\n    try:\n        return microsip_usuarios.actividad_usuarios(cfg, max(7, min(int(dias), 730)))\n    except Exception as e:\n        raise HTTPException(status_code=400, detail=f\"Error consultando Microsip: {e}\")\n\n\n@app.get(\"/api/microsip/lote-serie-faltante\")\ndef api_lote_serie_faltante(usuario: dict = Depends(requiere_admin_completo)):\n    \"\"\"Artículos con seguimiento por lote/serie cuya existencia no tiene lote/serie asignado, por almacén.\"\"\""
  ]
 ],
 "backend/microsip_usuarios.py": [
  [
   "            pass  # Firebird 2.5 no tiene SEC$USERS\n        return {\"grants\": grants, \"roles\": roles, \"usuarios_servidor\": usuarios_servidor}\n    finally:\n        con.close()\n",
   "            pass  # Firebird 2.5 no tiene SEC$USERS\n        return {\"grants\": grants, \"roles\": roles, \"usuarios_servidor\": usuarios_servidor}\n    finally:\n        con.close()\n\n\n# ---------------------------------------------------------------------------------------------\n# Actividad real de cada usuario (en la base de la empresa)\n# ---------------------------------------------------------------------------------------------\ndef actividad_usuarios(cfg, dias=90):\n    \"\"\"Qué tanto usa Microsip cada usuario: documentos que CREÓ (USUARIO_CREADOR) en cada tabla de documentos\n    (Punto de venta, Ventas, Inventarios, Compras, CxC, CxP, Bancos, Contabilidad…), en los últimos `dias`\n    y la última vez que creó algo. También en qué sucursal / almacén hace sus documentos. Solo lectura.\"\"\"\n    from datetime import date, timedelta\n    con = microsip._conectar(cfg)\n    try:\n        cur = con.cursor()\n        cur.execute(\"\"\"SELECT TRIM(f.RDB$RELATION_NAME), LIST(TRIM(f.RDB$FIELD_NAME), ',')\n                       FROM RDB$RELATION_FIELDS f JOIN RDB$RELATIONS r ON r.RDB$RELATION_NAME = f.RDB$RELATION_NAME\n                       WHERE COALESCE(r.RDB$SYSTEM_FLAG, 0) = 0 AND r.RDB$VIEW_BLR IS NULL\n                       GROUP BY 1\"\"\")\n        tablas = {t: set(c.split(\",\")) for t, c in cur.fetchall()}\n        candidatas = sorted(t for t, c in tablas.items()\n                            if t.startswith(\"DOCTOS_\") and {\"USUARIO_CREADOR\", \"FECHA_HORA_CREACION\"} <= c\n                            and not re.search(r\"_(DET|LIGAS|IMPTOS|SIGNOS|CFDI|ENTREGAS|PAGOS)\", t))\n        desde = date.today() - timedelta(days=int(dias))\n        por_usuario, errores = {}, {}\n        for t in candidatas:\n            try:\n                cur.execute(f\"\"\"SELECT TRIM(UPPER(USUARIO_CREADOR)), COUNT(*), MAX(FECHA_HORA_CREACION),\n                                       SUM(CASE WHEN FECHA_HORA_CREACION >= ? THEN 1 ELSE 0 END)\n                                FROM {t} GROUP BY 1\"\"\", (desde,))\n                for u, n, ult, rec in cur.fetchall():\n                    if not u:\n                        continue\n                    x = por_usuario.setdefault(u, {\"total\": 0, \"recientes\": 0, \"ultima\": None, \"por_tabla\": {}})\n                    x[\"total\"] += int(n or 0)\n                    x[\"recientes\"] += int(rec or 0)\n                    ult = str(ult)[:19] if ult else None\n                    if ult and (not x[\"ultima\"] or ult > x[\"ultima\"]):\n                        x[\"ultima\"] = ult\n                    x[\"por_tabla\"][t] = {\"total\": int(n or 0), \"recientes\": int(rec or 0), \"ultima\": ult}\n            except Exception as e:\n                errores[t] = str(e)[-200:]\n        # Sucursal / almacén donde hace sus documentos (últimos `dias`)\n        sucs = {}\n        try:\n            cur.execute(\"SELECT SUCURSAL_ID, NOMBRE FROM SUCURSALES\")\n            sucs = {i: (n or \"\").strip() for i, n in cur.fetchall()}\n        except Exception:\n            pass\n        alms = {}\n        try:\n            cur.execute(\"SELECT ALMACEN_ID, NOMBRE FROM ALMACENES\")\n            alms = {i: (n or \"\").strip() for i, n in cur.fetchall()}\n        except Exception:\n            pass\n        for t in (\"DOCTOS_PV\", \"DOCTOS_VE\", \"DOCTOS_IN\", \"DOCTOS_CM\"):\n            c = tablas.get(t) or set()\n            for col, nombres in ((\"SUCURSAL_ID\", sucs), (\"ALMACEN_ID\", alms)):\n                if col not in c or \"USUARIO_CREADOR\" not in c:\n                    continue\n                try:\n                    cur.execute(f\"\"\"SELECT TRIM(UPPER(USUARIO_CREADOR)), {col}, COUNT(*) FROM {t}\n                                    WHERE FECHA_HORA_CREACION >= ? GROUP BY 1, 2\"\"\", (desde,))\n                    for u, i, n in cur.fetchall():\n                        if not u or i is None:\n                            continue\n                        x = por_usuario.setdefault(u, {\"total\": 0, \"recientes\": 0, \"ultima\": None, \"por_tabla\": {}})\n                        clave = \"sucursales\" if col == \"SUCURSAL_ID\" else \"almacenes\"\n                        d = x.setdefault(clave, {})\n                        nom = nombres.get(i, str(i))\n                        d[nom] = d.get(nom, 0) + int(n or 0)\n                except Exception as e:\n                    errores[f\"{t}.{col}\"] = str(e)[-200:]\n        return {\"dias\": int(dias), \"desde\": desde.isoformat(), \"tablas\": candidatas, \"usuarios\": por_usuario, \"errores\": errores}\n    finally:\n        con.close()\n"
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
