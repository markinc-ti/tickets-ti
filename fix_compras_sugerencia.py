# -*- coding: utf-8 -*-
"""Compras: nueva pestana Sugerencia de compras (la misma consulta del Dashboard, con las ordenes por marca). La ve el administrador de Compras."""
import os, sys

NOMBRE = 'fix_compras_sugerencia.py'
CARPETA = 'tickets-ti'
MARCA = 'backend/microsip_surtido.py'

ARCHIVOS = {
 "frontend/index.html": [
  [
   "      <button class=\"admin-tab\" id=\"tabInventario\" onclick=\"cambiarComprasTab('inventario')\" style=\"display:none;\">Inventario</button>\n      <button class=\"admin-tab\" id=\"tabCiclos\" onclick=\"cambiarComprasTab('ciclos')\">Ciclos de compra</button>\n      <button class=\"admin-tab\" id=\"tabEspeciales\" onclick=\"cambiarComprasTab('especiales')\" style=\"display:none;\">⚡ Compra especial</button>\n    </div>\n    <div id=\"comprasContenido\" style=\"max-width:1100px; margin:0 auto;\"></div>\n  </main>",
   "      <button class=\"admin-tab\" id=\"tabInventario\" onclick=\"cambiarComprasTab('inventario')\" style=\"display:none;\">Inventario</button>\n      <button class=\"admin-tab\" id=\"tabCiclos\" onclick=\"cambiarComprasTab('ciclos')\">Ciclos de compra</button>\n      <button class=\"admin-tab\" id=\"tabEspeciales\" onclick=\"cambiarComprasTab('especiales')\" style=\"display:none;\">⚡ Compra especial</button>\n      <button class=\"admin-tab\" id=\"tabSurtidoCompras\" onclick=\"cambiarComprasTab('surtido')\" style=\"display:none;\">📈 Sugerencia de compras</button>\n    </div>\n    <div id=\"comprasContenido\" style=\"max-width:1100px; margin:0 auto;\"></div>\n  </main>"
  ],
  [
   "  ],\n  tabsCompras: [\n    { titulo: '📦 Catálogo e inventario', ids: ['tabCatalogo', 'tabInventario'] },\n    { titulo: '🛒 Compras', ids: ['tabCiclos', 'tabEspeciales'] },\n  ],\n  tabsCRM: [\n    { titulo: '🤝 Clientes', ids: ['tabCRMClientes', 'tabCRMPipeline'] },",
   "  ],\n  tabsCompras: [\n    { titulo: '📦 Catálogo e inventario', ids: ['tabCatalogo', 'tabInventario'] },\n    { titulo: '🛒 Compras', ids: ['tabCiclos', 'tabEspeciales', 'tabSurtidoCompras'] },\n  ],\n  tabsCRM: [\n    { titulo: '🤝 Clientes', ids: ['tabCRMClientes', 'tabCRMPipeline'] },"
  ],
  [
   "  ['parado', '💤 Parado', 'Tiene existencia y no se vendió en ninguna sucursal en el periodo: no comprar.'],\n  ['atipicas', '🧾 Ventas atípicas', 'Ventas que no se usaron para calcular: esporádicas (vendió en menos de 3 semanas del periodo, ej. una sola venta grande) o semanas que vendió mucho más de lo normal (se tomó solo el tope).'],\n];\nasync function abrirSurtido() {\n  document.getElementById('modalContent').innerHTML = `\n    <button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button>\n    <h2>🛒 Sugerencia de compras y traspasos</h2>\n    <p style=\"font-size:12px; color:var(--muted);\">Todo se mide en <b>días hábiles</b>: los días que cada sucursal abrió (tuvo ventas), así que domingos, festivos y vacaciones no cuentan.\n      Usa la <b>venta por día hábil de cada sucursal</b> (Punto de venta + facturas y remisiones), la <b>existencia de hoy</b> y los <b>traspasos que ha recibido</b>.",
   "  ['parado', '💤 Parado', 'Tiene existencia y no se vendió en ninguna sucursal en el periodo: no comprar.'],\n  ['atipicas', '🧾 Ventas atípicas', 'Ventas que no se usaron para calcular: esporádicas (vendió en menos de 3 semanas del periodo, ej. una sola venta grande) o semanas que vendió mucho más de lo normal (se tomó solo el tope).'],\n];\nasync function abrirSurtido(contenedor) {\n  // Se abre como ventana (Dashboard) o dentro de una pantalla (Compras → 📈 Sugerencia de compras).\n  const modal = document.getElementById('modalContent');\n  if (contenedor && modal.querySelector('#sur_cuerpo')) modal.innerHTML = '';\n  if (!contenedor) { const c = document.getElementById('comprasContenido'); if (c && c.querySelector('#sur_cuerpo')) c.innerHTML = ''; }\n  (contenedor ? document.getElementById(contenedor) : modal).innerHTML = `\n    ${contenedor ? '' : '<button class=\"close-btn\" onclick=\"cerrarModal()\">cerrar</button>'}\n    <h2>🛒 Sugerencia de compras y traspasos</h2>\n    <p style=\"font-size:12px; color:var(--muted);\">Todo se mide en <b>días hábiles</b>: los días que cada sucursal abrió (tuvo ventas), así que domingos, festivos y vacaciones no cuentan.\n      Usa la <b>venta por día hábil de cada sucursal</b> (Punto de venta + facturas y remisiones), la <b>existencia de hoy</b> y los <b>traspasos que ha recibido</b>."
  ],
  [
   "    </div>\n    <div style=\"margin-top:8px; font-size:12px;\"><b>Sucursales:</b> <span id=\"sur_tiendas\" style=\"color:var(--muted);\">cargando almacenes de Microsip…</span></div>\n    <div id=\"sur_cuerpo\" style=\"margin-top:14px;\"></div>`;\n  abrirModal('admin');\n  try {\n    if (!SUR.op) SUR.op = await api('/api/microsip/surtido/opciones');\n    const alms = SUR.op.almacenes || [];",
   "    </div>\n    <div style=\"margin-top:8px; font-size:12px;\"><b>Sucursales:</b> <span id=\"sur_tiendas\" style=\"color:var(--muted);\">cargando almacenes de Microsip…</span></div>\n    <div id=\"sur_cuerpo\" style=\"margin-top:14px;\"></div>`;\n  if (!contenedor) abrirModal('admin');\n  else if (SUR.r) pintarSurtido();\n  try {\n    if (!SUR.op) SUR.op = await api('/api/microsip/surtido/opciones');\n    const alms = SUR.op.almacenes || [];"
  ],
  [
   "  document.getElementById('tabCatalogo').style.display = esAdminCompras() ? 'inline-block' : 'none';\n  document.getElementById('tabInventario').style.display = esAdminCompras() ? 'inline-block' : 'none';\n  document.getElementById('tabEspeciales').style.display = SESION.usuario.rol !== 'usuario' ? 'inline-block' : 'none';\n  await cambiarComprasTab(esAdminCompras() ? 'catalogo' : 'ciclos');\n}\n",
   "  document.getElementById('tabCatalogo').style.display = esAdminCompras() ? 'inline-block' : 'none';\n  document.getElementById('tabInventario').style.display = esAdminCompras() ? 'inline-block' : 'none';\n  document.getElementById('tabEspeciales').style.display = SESION.usuario.rol !== 'usuario' ? 'inline-block' : 'none';\n  document.getElementById('tabSurtidoCompras').style.display = esAdminCompras() ? 'inline-block' : 'none';\n  await cambiarComprasTab(esAdminCompras() ? 'catalogo' : 'ciclos');\n}\n"
  ],
  [
   "  document.getElementById('tabInventario').classList.toggle('active', tab === 'inventario');\n  document.getElementById('tabCiclos').classList.toggle('active', tab === 'ciclos');\n  document.getElementById('tabEspeciales').classList.toggle('active', tab === 'especiales');\n  if (tab === 'catalogo') await renderCatalogoCompras();\n  else if (tab === 'inventario') await renderInventarioCompras();\n  else if (tab === 'especiales') await renderComprasEspeciales();\n  else await renderCiclosCompras();",
   "  document.getElementById('tabInventario').classList.toggle('active', tab === 'inventario');\n  document.getElementById('tabCiclos').classList.toggle('active', tab === 'ciclos');\n  document.getElementById('tabEspeciales').classList.toggle('active', tab === 'especiales');\n  document.getElementById('tabSurtidoCompras').classList.toggle('active', tab === 'surtido');\n  if (tab === 'surtido') await abrirSurtido('comprasContenido');\n  else if (tab === 'catalogo') await renderCatalogoCompras();\n  else if (tab === 'inventario') await renderInventarioCompras();\n  else if (tab === 'especiales') await renderComprasEspeciales();\n  else await renderCiclosCompras();"
  ]
 ],
 "backend/app.py": [
  [
   "        usuario = _con_permisos(usuario)\n        if not usuario.get(\"acceso_dashboard\", True):\n            raise HTTPException(status_code=403, detail=\"No tienes acceso al Dashboard\")\n    return usuario\n\n",
   "        usuario = _con_permisos(usuario)\n        if not usuario.get(\"acceso_dashboard\", True):\n            raise HTTPException(status_code=403, detail=\"No tienes acceso al Dashboard\")\n    return usuario\n\n\ndef requiere_surtido(usuario: dict = Depends(requiere_empresa_o_master)) -> dict:\n    \"\"\"Sugerencia de compras y traspasos: la ve quien tiene Dashboard o el administrador de Compras.\"\"\"\n    if usuario[\"rol\"] == \"master\":\n        return usuario\n    if usuario[\"rol\"] != \"admin\":\n        raise HTTPException(status_code=403, detail=\"No tienes acceso a la sugerencia de compras\")\n    usuario = _con_permisos(usuario)\n    if not (usuario.get(\"acceso_dashboard\", True) or usuario.get(\"acceso_compras\", True)):\n        raise HTTPException(status_code=403, detail=\"No tienes acceso a la sugerencia de compras\")\n    return usuario\n\n"
  ],
  [
   "\n\n@app.get(\"/api/microsip/surtido/opciones\")\ndef api_surtido_opciones(usuario: dict = Depends(requiere_dashboard)):\n    config = _config_microsip_o_error(usuario)\n    try:\n        return microsip_surtido.opciones(config)",
   "\n\n@app.get(\"/api/microsip/surtido/opciones\")\ndef api_surtido_opciones(usuario: dict = Depends(requiere_surtido)):\n    config = _config_microsip_o_error(usuario)\n    try:\n        return microsip_surtido.opciones(config)"
  ],
  [
   "@app.get(\"/api/microsip/surtido\")\ndef api_surtido(dias: int = 365, cobertura: Optional[int] = None, tiendas: Optional[str] = None, cedis: Optional[str] = None,\n                texto: Optional[str] = None, lineas: Optional[str] = None, diagnostico: bool = False,\n                atipicas: bool = True, semanas: Optional[float] = None, usuario: dict = Depends(requiere_dashboard)):\n    \"\"\"Qué comprar y qué traspasar: venta diaria por sucursal (últimos `dias`), existencia de hoy y traspasos recibidos.\n    tiendas = ALMACEN_ID de las sucursales (vacío = las que vendieron); cedis = ALMACEN_ID de CEDIS (vacío = Almacén general).\"\"\"\n    try:",
   "@app.get(\"/api/microsip/surtido\")\ndef api_surtido(dias: int = 365, cobertura: Optional[int] = None, tiendas: Optional[str] = None, cedis: Optional[str] = None,\n                texto: Optional[str] = None, lineas: Optional[str] = None, diagnostico: bool = False,\n                atipicas: bool = True, semanas: Optional[float] = None, usuario: dict = Depends(requiere_surtido)):\n    \"\"\"Qué comprar y qué traspasar: venta diaria por sucursal (últimos `dias`), existencia de hoy y traspasos recibidos.\n    tiendas = ALMACEN_ID de las sucursales (vacío = las que vendieron); cedis = ALMACEN_ID de CEDIS (vacío = Almacén general).\"\"\"\n    try:"
  ],
  [
   "@app.get(\"/api/microsip/surtido/{formato}\")\ndef api_surtido_archivo(formato: str, dias: int = 365, cobertura: Optional[int] = None, tiendas: Optional[str] = None,\n                        cedis: Optional[str] = None, texto: Optional[str] = None, lineas: Optional[str] = None, atipicas: bool = True,\n                        semanas: Optional[float] = None, marca: Optional[str] = None, usuario: dict = Depends(requiere_dashboard)):\n    if formato not in (\"excel\", \"pdf\", \"ordenes-pdf\", \"ordenes-excel\"):\n        raise HTTPException(status_code=404, detail=\"Formato desconocido\")\n    try:",
   "@app.get(\"/api/microsip/surtido/{formato}\")\ndef api_surtido_archivo(formato: str, dias: int = 365, cobertura: Optional[int] = None, tiendas: Optional[str] = None,\n                        cedis: Optional[str] = None, texto: Optional[str] = None, lineas: Optional[str] = None, atipicas: bool = True,\n                        semanas: Optional[float] = None, marca: Optional[str] = None, usuario: dict = Depends(requiere_surtido)):\n    if formato not in (\"excel\", \"pdf\", \"ordenes-pdf\", \"ordenes-excel\"):\n        raise HTTPException(status_code=404, detail=\"Formato desconocido\")\n    try:"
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
