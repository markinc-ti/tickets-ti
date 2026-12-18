# -*- coding: utf-8 -*-
"""El Calendario SGC (ver, crear, editar, evidencias, acuerdos) queda solo para los administradores de Documentos SGC: sysdba y Mejora Continua. Los convocados siguen respondiendo y firmando desde la app."""
import os, sys

NOMBRE = 'Calendario SGC solo para sysdba y Mejora Continua'
CARPETA = 'tickets-ti'
MARCA = 'backend/docs_sgc.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "def requiere_gestor_proyectos(usuario: dict = Depends(requiere_ver_proyectos)) -> dict:\n    if not _es_gestor_proyectos(usuario):\n        raise HTTPException(status_code=403, detail=\"Solo el administrador de proyectos puede hacer esto\")\n    return usuario\n\n",
   "def requiere_gestor_proyectos(usuario: dict = Depends(requiere_ver_proyectos)) -> dict:\n    if not _es_gestor_proyectos(usuario):\n        raise HTTPException(status_code=403, detail=\"Solo el administrador de proyectos puede hacer esto\")\n    return usuario\n\n\ndef _es_gestor_sgc(usuario: dict) -> bool:\n    \"\"\"Quién organiza el Calendario SGC. Si la empresa tiene Documentos SGC, solo sus administradores\n    (sysdba y Mejora Continua). Si no, los mismos que administran Proyectos.\"\"\"\n    if docs_sgc.modulo_activo(usuario.get(\"empresa_id\")):\n        return docs_sgc.es_admin_de(usuario)\n    return _es_gestor_proyectos(usuario)\n\n\ndef requiere_gestor_sgc(usuario: dict = Depends(requiere_ver_proyectos)) -> dict:\n    if not _es_gestor_sgc(usuario):\n        raise HTTPException(status_code=403, detail=\"Solo los administradores del Calendario SGC (Sistemas y Mejora Continua)\")\n    return usuario\n\n"
  ],
  [
   "            \"rol_pedidos_dist\": _rol_pedidos_dist(usuario),\n            \"acceso_docs_sgc\": _acceso_docs_sgc(usuario),\n            \"modulo_docs_sgc\": docs_sgc.modulo_activo(usuario.get(\"empresa_id\")),\n            \"admin_soporte\": bool(usuario.get(\"admin_soporte\", False) or usuario[\"rol\"] == \"admin\"),\n            \"acceso_sistemas\": bool(usuario.get(\"acceso_sistemas\", False)),\n            \"acceso_asistencia_maquila\": bool(usuario.get(\"acceso_asistencia_maquila\", False)),",
   "            \"rol_pedidos_dist\": _rol_pedidos_dist(usuario),\n            \"acceso_docs_sgc\": _acceso_docs_sgc(usuario),\n            \"modulo_docs_sgc\": docs_sgc.modulo_activo(usuario.get(\"empresa_id\")),\n            \"calendario_sgc\": docs_sgc.puede_calendario(usuario),\n            \"admin_soporte\": bool(usuario.get(\"admin_soporte\", False) or usuario[\"rol\"] == \"admin\"),\n            \"acceso_sistemas\": bool(usuario.get(\"acceso_sistemas\", False)),\n            \"acceso_asistencia_maquila\": bool(usuario.get(\"acceso_asistencia_maquila\", False)),"
  ],
  [
   "    a = sgc.obtener(usuario[\"empresa_id\"], actividad_id)\n    if not a:\n        raise HTTPException(status_code=404, detail=\"La actividad no existe\")\n    if not _es_gestor_proyectos(usuario) and usuario[\"id\"] != a.get(\"creado_por_id\") \\\n            and not any(p[\"usuario_id\"] == usuario[\"id\"] for p in a[\"personas\"]):\n        raise HTTPException(status_code=403, detail=\"No estás convocado a esta actividad\")\n    return a",
   "    a = sgc.obtener(usuario[\"empresa_id\"], actividad_id)\n    if not a:\n        raise HTTPException(status_code=404, detail=\"La actividad no existe\")\n    if not _es_gestor_sgc(usuario) and usuario[\"id\"] != a.get(\"creado_por_id\") \\\n            and not any(p[\"usuario_id\"] == usuario[\"id\"] for p in a[\"personas\"]):\n        raise HTTPException(status_code=403, detail=\"No estás convocado a esta actividad\")\n    return a"
  ],
  [
   "\n@app.get(\"/api/sgc/catalogo\")\ndef api_sgc_catalogo(usuario: dict = Depends(requiere_ver_proyectos)):\n    return {**sgc.catalogo(usuario[\"empresa_id\"]), \"gestor\": _es_gestor_proyectos(usuario)}\n\n\n@app.get(\"/api/sgc/logo\")",
   "\n@app.get(\"/api/sgc/catalogo\")\ndef api_sgc_catalogo(usuario: dict = Depends(requiere_ver_proyectos)):\n    return {**sgc.catalogo(usuario[\"empresa_id\"]), \"gestor\": _es_gestor_sgc(usuario)}\n\n\n@app.get(\"/api/sgc/logo\")"
  ],
  [
   "\n\n@app.get(\"/api/sgc/personal\")\ndef api_sgc_personal(usuario: dict = Depends(requiere_gestor_proyectos)):\n    return sgc.personal(usuario[\"empresa_id\"])\n\n",
   "\n\n@app.get(\"/api/sgc/personal\")\ndef api_sgc_personal(usuario: dict = Depends(requiere_gestor_sgc)):\n    return sgc.personal(usuario[\"empresa_id\"])\n\n"
  ],
  [
   "\n\n@app.patch(\"/api/sgc/personal/{usuario_id}\")\ndef api_sgc_persona(usuario_id: int, payload: SgcPersonaIn, usuario: dict = Depends(requiere_gestor_proyectos)):\n    \"\"\"Área y puesto de una persona (los mismos de Administrar → Usuarios).\"\"\"\n    if usuario.get(\"rol\") != \"admin\":\n        raise HTTPException(status_code=403, detail=\"Solo el administrador cambia el área o el puesto\")",
   "\n\n@app.patch(\"/api/sgc/personal/{usuario_id}\")\ndef api_sgc_persona(usuario_id: int, payload: SgcPersonaIn, usuario: dict = Depends(requiere_gestor_sgc)):\n    \"\"\"Área y puesto de una persona (los mismos de Administrar → Usuarios).\"\"\"\n    if usuario.get(\"rol\") != \"admin\":\n        raise HTTPException(status_code=403, detail=\"Solo el administrador cambia el área o el puesto\")"
  ],
  [
   "\n@app.get(\"/api/sgc/actividades\")\ndef api_sgc_listar(usuario: dict = Depends(requiere_ver_proyectos)):\n    return sgc.listar(usuario[\"empresa_id\"], None if _es_gestor_proyectos(usuario) else usuario[\"id\"])\n\n\n@app.get(\"/api/sgc/actividades/{actividad_id}\")",
   "\n@app.get(\"/api/sgc/actividades\")\ndef api_sgc_listar(usuario: dict = Depends(requiere_ver_proyectos)):\n    return sgc.listar(usuario[\"empresa_id\"], None if _es_gestor_sgc(usuario) else usuario[\"id\"])\n\n\n@app.get(\"/api/sgc/actividades/{actividad_id}\")"
  ],
  [
   "\n\n@app.post(\"/api/sgc/actividades\")\nasync def api_sgc_crear(request: Request, usuario: dict = Depends(requiere_gestor_proyectos)):\n    datos = await request.json()\n    try:\n        aid, nuevos, _ = sgc.guardar(usuario[\"empresa_id\"], usuario[\"id\"], None, datos)",
   "\n\n@app.post(\"/api/sgc/actividades\")\nasync def api_sgc_crear(request: Request, usuario: dict = Depends(requiere_gestor_sgc)):\n    datos = await request.json()\n    try:\n        aid, nuevos, _ = sgc.guardar(usuario[\"empresa_id\"], usuario[\"id\"], None, datos)"
  ],
  [
   "\n\n@app.put(\"/api/sgc/actividades/{actividad_id}\")\nasync def api_sgc_editar(actividad_id: int, request: Request, usuario: dict = Depends(requiere_gestor_proyectos)):\n    datos = await request.json()\n    antes = sgc.obtener(usuario[\"empresa_id\"], actividad_id)\n    if not antes:",
   "\n\n@app.put(\"/api/sgc/actividades/{actividad_id}\")\nasync def api_sgc_editar(actividad_id: int, request: Request, usuario: dict = Depends(requiere_gestor_sgc)):\n    datos = await request.json()\n    antes = sgc.obtener(usuario[\"empresa_id\"], actividad_id)\n    if not antes:"
  ],
  [
   "\n\n@app.delete(\"/api/sgc/actividades/{actividad_id}\")\ndef api_sgc_eliminar(actividad_id: int, usuario: dict = Depends(requiere_gestor_proyectos)):\n    if not sgc.eliminar(usuario[\"empresa_id\"], actividad_id):\n        raise HTTPException(status_code=404, detail=\"La actividad no existe\")\n    return {\"ok\": True}\n\n\n@app.post(\"/api/sgc/importar\")\ndef api_sgc_importar(usuario: dict = Depends(requiere_gestor_proyectos)):\n    return sgc.importar(usuario[\"empresa_id\"], usuario[\"id\"])\n\n\n@app.post(\"/api/sgc/acuerdos/{tarea_id}/cerrar\")\ndef api_sgc_cerrar_acuerdo(tarea_id: int, usuario: dict = Depends(requiere_gestor_proyectos)):\n    if not sgc.cerrar_acuerdo(usuario[\"empresa_id\"], tarea_id):\n        raise HTTPException(status_code=404, detail=\"El acuerdo no existe\")\n    return {\"ok\": True}",
   "\n\n@app.delete(\"/api/sgc/actividades/{actividad_id}\")\ndef api_sgc_eliminar(actividad_id: int, usuario: dict = Depends(requiere_gestor_sgc)):\n    if not sgc.eliminar(usuario[\"empresa_id\"], actividad_id):\n        raise HTTPException(status_code=404, detail=\"La actividad no existe\")\n    return {\"ok\": True}\n\n\n@app.post(\"/api/sgc/importar\")\ndef api_sgc_importar(usuario: dict = Depends(requiere_gestor_sgc)):\n    return sgc.importar(usuario[\"empresa_id\"], usuario[\"id\"])\n\n\n@app.post(\"/api/sgc/acuerdos/{tarea_id}/cerrar\")\ndef api_sgc_cerrar_acuerdo(tarea_id: int, usuario: dict = Depends(requiere_gestor_sgc)):\n    if not sgc.cerrar_acuerdo(usuario[\"empresa_id\"], tarea_id):\n        raise HTTPException(status_code=404, detail=\"El acuerdo no existe\")\n    return {\"ok\": True}"
  ],
  [
   "\n\n@app.post(\"/api/sgc/actividades/{actividad_id}/evidencias\")\ndef api_sgc_evidencia(actividad_id: int, payload: SgcEvidenciaIn, usuario: dict = Depends(requiere_gestor_proyectos)):\n    _sgc_actividad_o_404(usuario, actividad_id)\n    try:\n        sgc.agregar_evidencia(actividad_id, usuario[\"id\"], payload.clave, payload.nombre, payload.archivo_base64, payload.tipo, payload.link)",
   "\n\n@app.post(\"/api/sgc/actividades/{actividad_id}/evidencias\")\ndef api_sgc_evidencia(actividad_id: int, payload: SgcEvidenciaIn, usuario: dict = Depends(requiere_gestor_sgc)):\n    _sgc_actividad_o_404(usuario, actividad_id)\n    try:\n        sgc.agregar_evidencia(actividad_id, usuario[\"id\"], payload.clave, payload.nombre, payload.archivo_base64, payload.tipo, payload.link)"
  ],
  [
   "\n\n@app.delete(\"/api/sgc/actividades/{actividad_id}/evidencias/{evidencia_id}\")\ndef api_sgc_quitar_evidencia(actividad_id: int, evidencia_id: int, usuario: dict = Depends(requiere_gestor_proyectos)):\n    _sgc_actividad_o_404(usuario, actividad_id)\n    sgc.quitar_evidencia(actividad_id, evidencia_id)\n    return sgc.obtener(usuario[\"empresa_id\"], actividad_id)",
   "\n\n@app.delete(\"/api/sgc/actividades/{actividad_id}/evidencias/{evidencia_id}\")\ndef api_sgc_quitar_evidencia(actividad_id: int, evidencia_id: int, usuario: dict = Depends(requiere_gestor_sgc)):\n    _sgc_actividad_o_404(usuario, actividad_id)\n    sgc.quitar_evidencia(actividad_id, evidencia_id)\n    return sgc.obtener(usuario[\"empresa_id\"], actividad_id)"
  ],
  [
   "    a = _sgc_actividad_o_404(usuario, actividad_id)\n    uid = usuario[\"id\"]\n    if payload.usuario_id and payload.usuario_id != usuario[\"id\"]:\n        if not _es_gestor_proyectos(usuario):\n            raise HTTPException(status_code=403, detail=\"Solo quien organiza puede tomar la firma de otra persona\")\n        uid = payload.usuario_id\n    if a[\"estatus\"] == \"Cancelada\":",
   "    a = _sgc_actividad_o_404(usuario, actividad_id)\n    uid = usuario[\"id\"]\n    if payload.usuario_id and payload.usuario_id != usuario[\"id\"]:\n        if not _es_gestor_sgc(usuario):\n            raise HTTPException(status_code=403, detail=\"Solo quien organiza puede tomar la firma de otra persona\")\n        uid = payload.usuario_id\n    if a[\"estatus\"] == \"Cancelada\":"
  ],
  [
   "\n\n@app.post(\"/api/sgc/actividades/{actividad_id}/minuta-ia\")\ndef api_sgc_minuta_ia(actividad_id: int, payload: SgcMinutaIaIn, usuario: dict = Depends(requiere_gestor_proyectos)):\n    a = _sgc_actividad_o_404(usuario, actividad_id)\n    try:\n        return sgc.minuta_ia(usuario[\"empresa_id\"], a, payload.desarrollo)",
   "\n\n@app.post(\"/api/sgc/actividades/{actividad_id}/minuta-ia\")\ndef api_sgc_minuta_ia(actividad_id: int, payload: SgcMinutaIaIn, usuario: dict = Depends(requiere_gestor_sgc)):\n    a = _sgc_actividad_o_404(usuario, actividad_id)\n    try:\n        return sgc.minuta_ia(usuario[\"empresa_id\"], a, payload.desarrollo)"
  ]
 ],
 "backend/docs_sgc.py": [
  [
   "    return out\n\n\ndef _puede_calendario(u):\n    try:\n        return bool(ver_calendario(u)) if ver_calendario else False\n    except Exception:\n        return False\n\n\n@router.get(\"/api/docs/arbol\")",
   "    return out\n\n\ndef es_admin_de(token_user):\n    \"\"\"¿Es administrador de Documentos SGC (sysdba o Mejora Continua)? Solo si la empresa tiene el módulo.\"\"\"\n    try:\n        eid = token_user.get(\"empresa_id\")\n        if not eid or token_user.get(\"rol\") in (\"superadmin\", \"master\") or not ddb.modulo_activo(eid):\n            return False\n        return es_admin(_datos_usuario(token_user))\n    except Exception:\n        return False\n\n\ndef _puede_calendario(u):\n    \"\"\"El Calendario SGC es solo para los administradores del módulo (y necesitan acceso a Proyectos).\"\"\"\n    try:\n        return es_admin_de(u) and (bool(ver_calendario(u)) if ver_calendario else True)\n    except Exception:\n        return False\n\n\ndef puede_calendario(u):\n    return _puede_calendario(u)\n\n\n@router.get(\"/api/docs/arbol\")"
  ]
 ],
 "frontend/index.html": [
  [
   "  document.getElementById('btnSoporte').style.display = (META.mis_permisos.acceso_soporte && !_soporteEnLogistica()) ? 'flex' : 'none';\n  document.getElementById('btnPedidosDist').style.display = META.mis_permisos.rol_pedidos_dist ? 'flex' : 'none';\n  document.getElementById('btnDocsSgc').style.display = META.mis_permisos.acceso_docs_sgc ? 'flex' : 'none';\n  document.getElementById('btnCalSgc').style.display = (META.mis_permisos.modulo_docs_sgc && META.mis_permisos.acceso_proyectos !== false) ? 'flex' : 'none';\n  // Personal de la maquila: la encargada del laboratorio (permiso «Asistencia maquila»). RH lo ve dentro de Asistencia.\n  document.getElementById('btnMaquila').style.display = META.mis_permisos.acceso_asistencia_maquila ? 'flex' : 'none';\n  // Dirección: firma los pendientes de Soporte (el número rojo es cuántos tiene).",
   "  document.getElementById('btnSoporte').style.display = (META.mis_permisos.acceso_soporte && !_soporteEnLogistica()) ? 'flex' : 'none';\n  document.getElementById('btnPedidosDist').style.display = META.mis_permisos.rol_pedidos_dist ? 'flex' : 'none';\n  document.getElementById('btnDocsSgc').style.display = META.mis_permisos.acceso_docs_sgc ? 'flex' : 'none';\n  document.getElementById('btnCalSgc').style.display = (META.mis_permisos.modulo_docs_sgc && META.mis_permisos.calendario_sgc) ? 'flex' : 'none';\n  // Personal de la maquila: la encargada del laboratorio (permiso «Asistencia maquila»). RH lo ve dentro de Asistencia.\n  document.getElementById('btnMaquila').style.display = META.mis_permisos.acceso_asistencia_maquila ? 'flex' : 'none';\n  // Dirección: firma los pendientes de Soporte (el número rojo es cuántos tiene)."
  ],
  [
   "      SESION = JSON.parse(guardada);\n      await iniciarApp();\n      const _vista = new URLSearchParams(location.search);\n      if (_vista.get('vista') === 'calendario-sgc') await abrirCalendarioSgcSolo(_vista.get('embed') === '1');\n    } catch (e) {\n      cerrarSesion();\n    }",
   "      SESION = JSON.parse(guardada);\n      await iniciarApp();\n      const _vista = new URLSearchParams(location.search);\n      if (_vista.get('vista') === 'calendario-sgc' && META.mis_permisos && META.mis_permisos.calendario_sgc) await abrirCalendarioSgcSolo(_vista.get('embed') === '1');\n    } catch (e) {\n      cerrarSesion();\n    }"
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
