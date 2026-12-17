# -*- coding: utf-8 -*-
"""Checadores: cambiar la foto de la cara de alguien que ya esta dado de alta (17 dic 2026).

- Mandar foto a alguien que ya esta en el checador ahora REEMPLAZA su foto (antes decia "ya estaba" y no hacia nada).
  Sirve para Personal de la maquila y para RH -> Altas.
- Personal de la maquila: GET /api/maquila/{id}/foto para ver la foto actual, y "tiene_foto" en la lista.
Correr en la carpeta tickets-ti:  py -3 fix_checador_cambiar_foto.py
"""
import os, sys

NOMBRE = 'fix_checador_cambiar_foto.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/app.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "                                                 foto_base64=payload.foto_base64, checadores=payload.checadores), usuario)\n\n\nclass BajaMaquilaIn(BaseModel):\n    motivo: str = Field(default=\"Ya no trabaja en la maquila\", max_length=200)\n    quitar_de_checadores: bool = True",
   "                                                 foto_base64=payload.foto_base64, checadores=payload.checadores), usuario)\n\n\n@app.get(\"/api/maquila/{usuario_id}/foto\")\ndef api_ver_foto_maquila(usuario_id: int, usuario: dict = Depends(requiere_maquila)):\n    \"\"\"La foto de la cara que tiene en los checadores (para revisar si salió bien).\"\"\"\n    eid = usuario[\"empresa_id\"]\n    _de_maquila_o_404(eid, usuario_id)\n    return {\"foto\": db.foto_checador_de_usuario(eid, usuario_id)}\n\n\nclass BajaMaquilaIn(BaseModel):\n    motivo: str = Field(default=\"Ya no trabaja en la maquila\", max_length=200)\n    quitar_de_checadores: bool = True"
  ],
  [
   "    nombre = _limpio(payload.nombre) or persona[\"nombre\"]\n    foto = payload.foto_base64 if payload.foto_base64.startswith(\"data:\") else \"data:image/jpeg;base64,\" + payload.foto_base64\n    b64 = foto.split(\",\", 1)[1]\n    hechos = []\n    for k in elegidos:\n        if any(g[\"sn\"] == k[\"sn\"] and g.get(\"usuario_id\") == payload.usuario_id and not g.get(\"baja_en\") for g in gente):\n            continue   # ya está en ese checador\n        ocupados = {g[\"codigo\"]: g for g in gente if g[\"sn\"] == k[\"sn\"]}\n        pin = asistencia.normalizar_codigo(persona.get(\"numero_empleado\"))\n        if not pin.isdigit():",
   "    nombre = _limpio(payload.nombre) or persona[\"nombre\"]\n    foto = payload.foto_base64 if payload.foto_base64.startswith(\"data:\") else \"data:image/jpeg;base64,\" + payload.foto_base64\n    b64 = foto.split(\",\", 1)[1]\n    hechos, actualizadas, ids_act = [], [], []\n    for k in elegidos:\n        ya = [g for g in gente if g[\"sn\"] == k[\"sn\"] and g.get(\"usuario_id\") == payload.usuario_id and not g.get(\"baja_en\")]\n        if ya:\n            # Ya está en ese checador: se le cambia la foto (por si salió mal o se subió la equivocada).\n            for g in ya:\n                _comandos_foto_checador(k[\"sn\"], g[\"codigo\"], foto)\n                ids_act.append(g[\"id\"])\n            actualizadas.append({\"checador\": k.get(\"nombre\") or k[\"sn\"], \"numero\": ya[0][\"codigo\"]})\n            continue\n        ocupados = {g[\"codigo\"]: g for g in gente if g[\"sn\"] == k[\"sn\"]}\n        pin = asistencia.normalizar_codigo(persona.get(\"numero_empleado\"))\n        if not pin.isdigit():"
  ],
  [
   "        db.encolar_comando_checador(k[\"sn\"], f\"DATA UPDATE USERPIC PIN={pin}\\tSize={tam}\\tContent={b64}\")\n        db.alta_gente_desde_app(usuario[\"empresa_id\"], k[\"sn\"], pin, payload.usuario_id, nombre, foto, usuario[\"id\"])\n        hechos.append({\"checador\": k.get(\"nombre\") or k[\"sn\"], \"numero\": pin})\n    return {\"ok\": True, \"altas\": hechos}\n\n\ndef _comandos_foto_checador(sn, pin, foto):",
   "        db.encolar_comando_checador(k[\"sn\"], f\"DATA UPDATE USERPIC PIN={pin}\\tSize={tam}\\tContent={b64}\")\n        db.alta_gente_desde_app(usuario[\"empresa_id\"], k[\"sn\"], pin, payload.usuario_id, nombre, foto, usuario[\"id\"])\n        hechos.append({\"checador\": k.get(\"nombre\") or k[\"sn\"], \"numero\": pin})\n    if ids_act:\n        db.editar_gente_checador(usuario[\"empresa_id\"], ids_act, None, foto)\n    return {\"ok\": True, \"altas\": hechos, \"actualizadas\": actualizadas}\n\n\ndef _comandos_foto_checador(sn, pin, foto):"
  ]
 ],
 "backend/db.py": [
  [
   "               u.telefono_whatsapp, u.fecha_ingreso_ajustada AS fecha_ingreso, u.sucursal_id, s.nombre AS sucursal_nombre,\n               u.activo, u.fecha_baja, u.motivo_baja, u.creado_en,\n               EXISTS (SELECT 1 FROM rh_checador_gente g WHERE g.empresa_id = u.empresa_id AND g.usuario_id = u.id\n                       AND g.baja_en IS NULL) AS en_checadores\n        FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id\n        WHERE u.empresa_id = %s AND u.maquila = TRUE {'' if con_bajas else 'AND u.activo = TRUE'}\n        ORDER BY u.activo DESC, CASE WHEN TRIM(u.numero_empleado) ~ '^[0-9]{{1,9}}$' THEN CAST(TRIM(u.numero_empleado) AS BIGINT) END,",
   "               u.telefono_whatsapp, u.fecha_ingreso_ajustada AS fecha_ingreso, u.sucursal_id, s.nombre AS sucursal_nombre,\n               u.activo, u.fecha_baja, u.motivo_baja, u.creado_en,\n               EXISTS (SELECT 1 FROM rh_checador_gente g WHERE g.empresa_id = u.empresa_id AND g.usuario_id = u.id\n                       AND g.baja_en IS NULL) AS en_checadores,\n               EXISTS (SELECT 1 FROM rh_checador_gente g WHERE g.empresa_id = u.empresa_id AND g.usuario_id = u.id\n                       AND g.baja_en IS NULL AND g.foto IS NOT NULL) AS tiene_foto\n        FROM users u LEFT JOIN sucursales_reparacion s ON s.id = u.sucursal_id\n        WHERE u.empresa_id = %s AND u.maquila = TRUE {'' if con_bajas else 'AND u.activo = TRUE'}\n        ORDER BY u.activo DESC, CASE WHEN TRIM(u.numero_empleado) ~ '^[0-9]{{1,9}}$' THEN CAST(TRIM(u.numero_empleado) AS BIGINT) END,"
  ],
  [
   "        out.append(d)\n    cur.close(); conn.close()\n    return out\n\n\ndef es_maquila(empresa_id, usuario_id):",
   "        out.append(d)\n    cur.close(); conn.close()\n    return out\n\n\ndef foto_checador_de_usuario(empresa_id, usuario_id):\n    \"\"\"La foto más reciente de la persona en los checadores (data URL) o None.\"\"\"\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"\"\"SELECT foto FROM rh_checador_gente WHERE empresa_id = %s AND usuario_id = %s AND baja_en IS NULL\n                   AND foto IS NOT NULL ORDER BY foto_en DESC NULLS LAST, id DESC LIMIT 1\"\"\", (empresa_id, usuario_id))\n    r = cur.fetchone()\n    cur.close(); conn.close()\n    return r[\"foto\"] if r else None\n\n\ndef es_maquila(empresa_id, usuario_id):"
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
