# -*- coding: utf-8 -*-
"""RH asistencia: rotacion de horarios (el checador donde checa decide el horario del dia; horario propio manda). Muestra "checo en otra sucursal" en reportes y Excel."""
import os, sys

NOMBRE = 'fix_rh_horarios_rotacion'
CARPETA = 'tickets-ti'
MARCA = 'backend/asistencia.py'

ARCHIVOS = {
 "backend/app.py": [
  [
   "            ev = {**base, \"categoria\": est, \"fecha_inicio\": dia[\"fecha\"], \"fecha_fin\": dia[\"fecha\"],\n                  \"estado\": \"sin_justificar\" if est == \"falta\" else None,\n                  \"tipo\": {\"falta\": \"Falta (no checó)\", \"retardo\": \"Retardo\", \"sin_salida\": \"Sin checada de salida\"}[est],\n                  \"horario\": dia.get(\"horario_dia\"), \"entrada\": dia.get(\"entrada\"), \"salida\": dia.get(\"salida\")}\n            if est == \"retardo\":\n                ev[\"minutos\"] = dia.get(\"minutos_retardo\") or 0\n                ev[\"detalle\"] = f\"Entró {dia.get('entrada') or '—'} (+{ev['minutos']} min) · horario {dia.get('horario_dia') or '—'}\"\n            elif est == \"sin_salida\":\n                ev[\"detalle\"] = f\"Solo checó la entrada a las {dia.get('entrada') or '—'}\"\n            else:",
   "            ev = {**base, \"categoria\": est, \"fecha_inicio\": dia[\"fecha\"], \"fecha_fin\": dia[\"fecha\"],\n                  \"estado\": \"sin_justificar\" if est == \"falta\" else None,\n                  \"tipo\": {\"falta\": \"Falta (no checó)\", \"retardo\": \"Retardo\", \"sin_salida\": \"Sin checada de salida\"}[est],\n                  \"horario\": dia.get(\"horario_dia\"), \"entrada\": dia.get(\"entrada\"), \"salida\": dia.get(\"salida\"),\n                  \"rotacion\": dia.get(\"rotacion\")}\n            if est == \"retardo\":\n                ev[\"minutos\"] = dia.get(\"minutos_retardo\") or 0\n                ev[\"detalle\"] = (f\"Entró {dia.get('entrada') or '—'} (+{ev['minutos']} min) · horario {dia.get('horario_dia') or '—'}\"\n                                 + (f\" (checó en {dia['rotacion']})\" if dia.get(\"rotacion\") else \"\"))\n            elif est == \"sin_salida\":\n                ev[\"detalle\"] = f\"Solo checó la entrada a las {dia.get('entrada') or '—'}\"\n            else:"
  ],
  [
   "    return d, h\n\n\ndef _horario_default(empresa_id):\n    cfg = db.config_checador(empresa_id)\n    return {**asistencia.HORARIO_DEFAULT, **(cfg.get(\"horario\") or {})}",
   "    return d, h\n\n\ndef _sucursal_por_checador(empresa_id):\n    \"\"\"{sn: (sucursal_id, nombre)} según la sucursal de cada checador (para la rotación de horarios).\"\"\"\n    clave = lambda t: \" \".join(str(t or \"\").strip().lower().split())\n    try:\n        sucursales = {clave(s[\"nombre\"]): (s[\"id\"], s[\"nombre\"]) for s in db.listar_sucursales_reparacion(empresa_id)}\n    except Exception:\n        return {}\n    return {k[\"sn\"]: sucursales[clave(k.get(\"sucursal\"))] for k in db.listar_checadores_adms(empresa_id)\n            if k.get(\"empresa_id\") == empresa_id and clave(k.get(\"sucursal\")) in sucursales}\n\n\ndef _horario_default(empresa_id):\n    cfg = db.config_checador(empresa_id)\n    return {**asistencia.HORARIO_DEFAULT, **(cfg.get(\"horario\") or {})}"
  ],
  [
   "        avisos.append(\"No se pudieron consultar las vacaciones de Microsip.\")\n    reporte = asistencia.calcular_reporte(empleados, checadas, db.horarios_asistencia(empresa_id),\n                                       _horario_default(empresa_id), desde, hasta, db.ahora().date(), justificaciones,\n                                       db.primera_checada(empresa_id), db.horarios_sucursal_asistencia(empresa_id))\n    reporte[\"avisos\"] = avisos\n    reporte[\"codigos_ligados\"] = ligados\n    checadores = {k[\"sn\"]: k for k in db.listar_checadores_adms(empresa_id)}",
   "        avisos.append(\"No se pudieron consultar las vacaciones de Microsip.\")\n    reporte = asistencia.calcular_reporte(empleados, checadas, db.horarios_asistencia(empresa_id),\n                                       _horario_default(empresa_id), desde, hasta, db.ahora().date(), justificaciones,\n                                       db.primera_checada(empresa_id), db.horarios_sucursal_asistencia(empresa_id),\n                                       _sucursal_por_checador(empresa_id))\n    reporte[\"avisos\"] = avisos\n    reporte[\"codigos_ligados\"] = ligados\n    checadores = {k[\"sn\"]: k for k in db.listar_checadores_adms(empresa_id)}"
  ]
 ],
 "frontend/index.html": [
  [
   "                  <td>${x.entrada || '—'}</td><td>${x.salida || '—'}</td>\n                  <td>${x.comida ? `${x.comida} min` : '—'}${x.comida_excedida ? ` <span style=\"font-size:11px; color:#e8a33d; font-weight:700;\">+${x.comida_excedida}</span>` : ''}</td>\n                  <td>${x.minutos ? asis_hhmm(x.minutos) : '—'}</td>\n                  <td>${asis_badge(x.estatus)}${x.minutos_retardo ? ` <span style=\"font-size:11px;\">+${x.minutos_retardo} min</span>` : ''}${x.motivo ? ` <span style=\"font-size:11px; color:var(--muted);\">${escapeHtml(x.motivo)}</span>` : ''}</td>\n                  <td style=\"font-size:11px; color:var(--muted);\">${x.checadas.join(', ') || '—'}${(x.dispositivos || []).length ? `<div style=\"font-size:10px;\">${x.dispositivos.map(escapeHtml).join(' · ')}</div>` : ''}</td>\n                </tr>`).join('')}</tbody>\n            </table></td></tr>` : ''}`;",
   "                  <td>${x.entrada || '—'}</td><td>${x.salida || '—'}</td>\n                  <td>${x.comida ? `${x.comida} min` : '—'}${x.comida_excedida ? ` <span style=\"font-size:11px; color:#e8a33d; font-weight:700;\">+${x.comida_excedida}</span>` : ''}</td>\n                  <td>${x.minutos ? asis_hhmm(x.minutos) : '—'}</td>\n                  <td>${asis_badge(x.estatus)}${x.minutos_retardo ? ` <span style=\"font-size:11px;\">+${x.minutos_retardo} min</span>` : ''}${x.motivo ? ` <span style=\"font-size:11px; color:var(--muted);\">${escapeHtml(x.motivo)}</span>` : ''}${x.rotacion ? ` <span style=\"font-size:11px; color:#2f7fd6;\" title=\"Ese día checó en otra sucursal: se revisó con su horario\">🔁 ${escapeHtml(x.rotacion)}${x.horario_dia ? ' ' + escapeHtml(x.horario_dia) : ''}</span>` : ''}</td>\n                  <td style=\"font-size:11px; color:var(--muted);\">${x.checadas.join(', ') || '—'}${(x.dispositivos || []).length ? `<div style=\"font-size:10px;\">${x.dispositivos.map(escapeHtml).join(' · ')}</div>` : ''}</td>\n                </tr>`).join('')}</tbody>\n            </table></td></tr>` : ''}`;"
  ],
  [
   "          <td>${escapeHtml(e.nombre)}</td><td>${escapeHtml(e.numero_empleado || '—')}</td>\n          <td>${dia.entrada || '—'}</td><td>${dia.salida || '—'}</td><td>${dia.minutos ? asis_hhmm(dia.minutos) : '—'}</td>\n          <td>${asis_badge(dia.estatus) || (dia.entrada ? '' : '<span style=\"color:var(--muted);\">sin checar</span>')}${dia.motivo ? ` <span style=\"font-size:10px;\">${escapeHtml(dia.motivo)}</span>` : ''}</td>\n          <td>${dia.minutos_retardo ? dia.minutos_retardo + ' min' : ''}</td><td style=\"font-size:11px;\">${escapeHtml((dia.dispositivos || []).join(', '))}</td></tr>`).join('')}</tbody></table>\n      </div>`;\n    }).join('') || '<p style=\"font-size:13px; color:var(--muted);\">— nadie con esos filtros —</p>'}`;\n}",
   "          <td>${escapeHtml(e.nombre)}</td><td>${escapeHtml(e.numero_empleado || '—')}</td>\n          <td>${dia.entrada || '—'}</td><td>${dia.salida || '—'}</td><td>${dia.minutos ? asis_hhmm(dia.minutos) : '—'}</td>\n          <td>${asis_badge(dia.estatus) || (dia.entrada ? '' : '<span style=\"color:var(--muted);\">sin checar</span>')}${dia.motivo ? ` <span style=\"font-size:10px;\">${escapeHtml(dia.motivo)}</span>` : ''}</td>\n          <td>${dia.minutos_retardo ? dia.minutos_retardo + ' min' : ''}${dia.rotacion ? ` <span style=\"font-size:11px; color:#2f7fd6;\" title=\"Ese día checó en otra sucursal: se revisó con su horario\">🔁 ${escapeHtml(dia.rotacion)}${dia.horario_dia ? ' ' + escapeHtml(dia.horario_dia) : ''}</span>` : ''}</td><td style=\"font-size:11px;\">${escapeHtml((dia.dispositivos || []).join(', '))}</td></tr>`).join('')}</tbody></table>\n      </div>`;\n    }).join('') || '<p style=\"font-size:13px; color:var(--muted);\">— nadie con esos filtros —</p>'}`;\n}"
  ],
  [
   "    { header: 'Horas', valor: x => x.dia.minutos ? asis_hhmm(x.dia.minutos) : '' },\n    { header: 'Estatus', valor: x => nombres[x.dia.estatus] || (x.dia.entrada ? '' : 'Sin checar') },\n    { header: 'Minutos de retardo', valor: x => x.dia.minutos_retardo || 0 },\n    { header: 'Checador', valor: x => (x.dia.dispositivos || []).join(', ') },\n  ], 'Asistencia del dia', `asistencia_${ASIS_DIA.fecha}`);\n}",
   "    { header: 'Horas', valor: x => x.dia.minutos ? asis_hhmm(x.dia.minutos) : '' },\n    { header: 'Estatus', valor: x => nombres[x.dia.estatus] || (x.dia.entrada ? '' : 'Sin checar') },\n    { header: 'Minutos de retardo', valor: x => x.dia.minutos_retardo || 0 },\n    { header: 'Checó en otra sucursal (horario usado)', valor: x => x.dia.rotacion ? `${x.dia.rotacion} ${x.dia.horario_dia || ''}` : '' },\n    { header: 'Checador', valor: x => (x.dia.dispositivos || []).join(', ') },\n  ], 'Asistencia del dia', `asistencia_${ASIS_DIA.fecha}`);\n}"
  ],
  [
   "      <table class=\"users\" style=\"font-size:13px;\"><thead><tr><th>Día</th><th>Entrada</th><th>Salida</th><th>Horas</th><th>Estatus</th></tr></thead>\n      <tbody>${e.dias.slice().reverse().map(d => `<tr><td>${escapeHtml(d.dia)} ${d.fecha.slice(8, 10)}/${d.fecha.slice(5, 7)}</td>\n        <td>${d.entrada || '—'}</td><td>${d.salida || '—'}</td><td>${d.minutos ? asis_hhmm(d.minutos) : '—'}</td>\n        <td>${asis_badge(d.estatus)}${d.minutos_retardo ? ` <span style=\"font-size:11px;\">+${d.minutos_retardo} min</span>` : ''}${d.motivo ? ` <span style=\"font-size:11px;\">${escapeHtml(d.motivo)}</span>` : ''}</td></tr>`).join('')}</tbody></table>`}`;\n}\n\n// ---- Checadores conectados directo (ADMS), sin PC ----",
   "      <table class=\"users\" style=\"font-size:13px;\"><thead><tr><th>Día</th><th>Entrada</th><th>Salida</th><th>Horas</th><th>Estatus</th></tr></thead>\n      <tbody>${e.dias.slice().reverse().map(d => `<tr><td>${escapeHtml(d.dia)} ${d.fecha.slice(8, 10)}/${d.fecha.slice(5, 7)}</td>\n        <td>${d.entrada || '—'}</td><td>${d.salida || '—'}</td><td>${d.minutos ? asis_hhmm(d.minutos) : '—'}</td>\n        <td>${asis_badge(d.estatus)}${d.minutos_retardo ? ` <span style=\"font-size:11px;\">+${d.minutos_retardo} min</span>` : ''}${d.motivo ? ` <span style=\"font-size:11px;\">${escapeHtml(d.motivo)}</span>` : ''}${d.rotacion ? ` <span style=\"font-size:11px; color:#2f7fd6;\" title=\"Ese día checó en otra sucursal: se revisó con su horario\">🔁 ${escapeHtml(d.rotacion)}${d.horario_dia ? ' ' + escapeHtml(d.horario_dia) : ''}</span>` : ''}</td></tr>`).join('')}</tbody></table>`}`;\n}\n\n// ---- Checadores conectados directo (ADMS), sin PC ----"
  ]
 ],
 "backend/asistencia.py": [
  [
   "\n\ndef calcular_reporte(empleados, checadas, horarios, horario_default, desde: date, hasta: date, hoy: date, justificaciones,\n                     inicio_datos: date | None = None, horarios_sucursal=None):\n    \"\"\"\n    empleados: [{id, nombre, numero_empleado, sucursal, sucursal_id}]\n    checadas: [{codigo, fecha_hora(datetime), dispositivo, equipo}]",
   "\n\ndef calcular_reporte(empleados, checadas, horarios, horario_default, desde: date, hasta: date, hoy: date, justificaciones,\n                     inicio_datos: date | None = None, horarios_sucursal=None, sucursal_por_equipo=None):\n    \"\"\"\n    empleados: [{id, nombre, numero_empleado, sucursal, sucursal_id}]\n    checadas: [{codigo, fecha_hora(datetime), dispositivo, equipo}]"
  ],
  [
   "    se descuenta el tiempo de comida del horario.\n    justificaciones: {usuario_id: [(desde, hasta, motivo)]}\n    inicio_datos: primer día con checadas en la empresa; antes de eso no se cuentan faltas\n    \"\"\"\n    por_codigo = {}\n    for c in checadas:",
   "    se descuenta el tiempo de comida del horario.\n    justificaciones: {usuario_id: [(desde, hasta, motivo)]}\n    inicio_datos: primer día con checadas en la empresa; antes de eso no se cuentan faltas\n    sucursal_por_equipo: {sn_checador: (sucursal_id, nombre)} — ROTACIÓN (dic 2026): si alguien checa su entrada\n        en el checador de otra sucursal que tiene horario propio, ese día se revisa con el horario de esa sucursal\n        (ej. alguien de corporativo que mandan a 33 Pte entra 9:00 ese día). Si la persona tiene horario propio\n        (caso especial), ese manda siempre. Sin checadas o con la app: el horario de su sucursal.\n    \"\"\"\n    por_codigo = {}\n    for c in checadas:"
  ],
  [
   "        d = desde\n        while d <= hasta:\n            lista = sorted(del_empleado.get(d, []), key=lambda x: x[\"fecha_hora\"])\n            laborable = d.isoweekday() in dias_lab\n            # Horario de ESE día (puede cambiar viernes, sábado…).\n            h_ent, h_sal, comida = horario_del_dia(h, d.isoweekday())\n            ent_min, sal_min = a_minutos(h_ent), a_minutos(h_sal)\n            dia = {\"fecha\": d.isoformat(), \"dia\": NOMBRES_DIA[d.isoweekday()], \"laborable\": laborable,\n                   \"checadas\": [x[\"fecha_hora\"].strftime(\"%H:%M\") for x in lista],\n                   \"dispositivos\": sorted({x.get(\"dispositivo\") for x in lista if x.get(\"dispositivo\")}),\n                   \"equipos\": sorted({x.get(\"equipo\") for x in lista if x.get(\"equipo\")}),\n                   \"entrada\": None, \"salida\": None, \"minutos\": 0, \"estatus\": None, \"minutos_retardo\": 0, \"motivo\": None,\n                   \"comida\": None, \"comida_excedida\": 0, \"horario_dia\": f\"{h_ent}-{h_sal}\" if laborable else None}\n            if lista:\n                entrada = lista[0][\"fecha_hora\"]\n                dia[\"entrada\"] = entrada.strftime(\"%H:%M\")",
   "        d = desde\n        while d <= hasta:\n            lista = sorted(del_empleado.get(d, []), key=lambda x: x[\"fecha_hora\"])\n            # Rotación: el checador de la primera checada del día decide el horario (si no tiene horario propio).\n            h_dia, rotacion = h, None\n            if lista and not propio and sucursal_por_equipo:\n                destino = sucursal_por_equipo.get(lista[0].get(\"equipo\"))\n                if destino and destino[0] != e.get(\"sucursal_id\") and (horarios_sucursal or {}).get(destino[0]):\n                    hs = horarios_sucursal[destino[0]]\n                    h_dia = {**horario_default, **{k: v for k, v in hs.items() if v is not None}}\n                    h_dia[\"por_dia\"] = hs.get(\"por_dia\") or {}\n                    rotacion = destino[1]\n            dias_lab_dia = dias_lab if h_dia is h else {int(x) for x in str(h_dia[\"dias\"]).split(\",\") if x.strip().isdigit()}\n            laborable = d.isoweekday() in dias_lab_dia\n            tol = int(h_dia.get(\"tolerancia_min\") or 0)\n            # Horario de ESE día (puede cambiar viernes, sábado…).\n            h_ent, h_sal, comida = horario_del_dia(h_dia, d.isoweekday())\n            ent_min, sal_min = a_minutos(h_ent), a_minutos(h_sal)\n            dia = {\"fecha\": d.isoformat(), \"dia\": NOMBRES_DIA[d.isoweekday()], \"laborable\": laborable,\n                   \"checadas\": [x[\"fecha_hora\"].strftime(\"%H:%M\") for x in lista],\n                   \"dispositivos\": sorted({x.get(\"dispositivo\") for x in lista if x.get(\"dispositivo\")}),\n                   \"equipos\": sorted({x.get(\"equipo\") for x in lista if x.get(\"equipo\")}),\n                   \"entrada\": None, \"salida\": None, \"minutos\": 0, \"estatus\": None, \"minutos_retardo\": 0, \"motivo\": None,\n                   \"comida\": None, \"comida_excedida\": 0, \"horario_dia\": f\"{h_ent}-{h_sal}\" if laborable else None,\n                   \"rotacion\": rotacion}\n            if lista:\n                entrada = lista[0][\"fecha_hora\"]\n                dia[\"entrada\"] = entrada.strftime(\"%H:%M\")"
  ],
  [
   "        hoja.column_dimensions[col].width = ancho\n\n    det = libro.create_sheet(\"Detalle\")\n    enc = [\"Empleado\", \"No. empleado\", \"Fecha\", \"Día\", \"Entrada\", \"Salida\", \"Horas\", \"Estatus\", \"Min. retardo\", \"Motivo\", \"Todas las checadas\", \"Comida (min)\", \"Comida excedida (min)\"]\n    det.append(enc)\n    for c in det[1]:\n        c.font, c.fill = negrita, relleno",
   "        hoja.column_dimensions[col].width = ancho\n\n    det = libro.create_sheet(\"Detalle\")\n    enc = [\"Empleado\", \"No. empleado\", \"Fecha\", \"Día\", \"Entrada\", \"Salida\", \"Horas\", \"Estatus\", \"Min. retardo\", \"Motivo\", \"Todas las checadas\", \"Comida (min)\", \"Comida excedida (min)\",\n           \"Horario del día\", \"Checó en otra sucursal\"]\n    det.append(enc)\n    for c in det[1]:\n        c.font, c.fill = negrita, relleno"
  ],
  [
   "            det.append([e[\"nombre\"], e[\"numero_empleado\"], d[\"fecha\"], d[\"dia\"], d[\"entrada\"] or \"\", d[\"salida\"] or \"\",\n                        _hhmm(d[\"minutos\"]) if d[\"minutos\"] else \"\", NOMBRES_ESTATUS.get(d[\"estatus\"], d[\"estatus\"]),\n                        d[\"minutos_retardo\"] or \"\", d[\"motivo\"] or \"\", \", \".join(d[\"checadas\"]),\n                        d.get(\"comida\") or \"\", d.get(\"comida_excedida\") or \"\"])\n            color = colores.get(d[\"estatus\"])\n            if color:\n                for c in det[det.max_row]:",
   "            det.append([e[\"nombre\"], e[\"numero_empleado\"], d[\"fecha\"], d[\"dia\"], d[\"entrada\"] or \"\", d[\"salida\"] or \"\",\n                        _hhmm(d[\"minutos\"]) if d[\"minutos\"] else \"\", NOMBRES_ESTATUS.get(d[\"estatus\"], d[\"estatus\"]),\n                        d[\"minutos_retardo\"] or \"\", d[\"motivo\"] or \"\", \", \".join(d[\"checadas\"]),\n                        d.get(\"comida\") or \"\", d.get(\"comida_excedida\") or \"\", d.get(\"horario_dia\") or \"\", d.get(\"rotacion\") or \"\"])\n            color = colores.get(d[\"estatus\"])\n            if color:\n                for c in det[det.max_row]:"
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
