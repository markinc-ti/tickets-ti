"""
Conexión de solo lectura a Microsip (Firebird), por empresa.

Usa el paquete 'fdb' con una librería cliente (fbclient.so) empaquetada
en backend/lib/, para no depender de que el sistema donde corre el
servidor (Render) tenga Firebird instalado — cosa que no se puede en
el plan gratis.

La configuración (host, puerto, ruta de la base, usuario, password) se
guarda por empresa en la tabla `empresas` (ver db.obtener_config_microsip).
Típicamente el host/puerto apuntan a un túnel de ngrok que expone el
puerto 3050 de Firebird desde la computadora donde vive Microsip.
"""
import os
import re
from datetime import date

import fdb

_LIB_DIR = os.path.join(os.path.dirname(__file__), "lib")
_FBCLIENT_PATH = os.path.join(_LIB_DIR, "libfbclient.so")

# fdb necesita que fbclient.so pueda resolver libtommath.so.1 — como no
# está instalado en el sistema, lo empaquetamos junto y lo agregamos al
# LD_LIBRARY_PATH del proceso antes de cargar la librería.
os.environ["LD_LIBRARY_PATH"] = _LIB_DIR + os.pathsep + os.environ.get("LD_LIBRARY_PATH", "")

_cargado = False


def _asegurar_cargado():
    global _cargado
    if not _cargado:
        fdb.load_api(_FBCLIENT_PATH)
        _cargado = True


def _dsn(config: dict) -> str:
    host = config["microsip_host"]
    puerto = config.get("microsip_puerto") or 3050
    ruta = config["microsip_ruta_db"]
    return f"{host}/{puerto}:{ruta}"



# ---------------------------------------------------------------- existencia real
# OJO: la EXISTENCIA de Microsip es la de SALDOS_IN (entradas − salidas por mes): es lo que Microsip muestra en
# pantalla. Las capas de costo (CAPAS_COSTOS) sirven para el COSTO, pero pueden estar descuadradas contra la
# existencia (dic 2026: TIRA DE TABLETA REVELADORA con capas 30 y existencia 0; CARTUCHO DE TURBOCAINA en nov) porque
# los costos no se han recalculado. Por eso la existencia SIEMPRE se toma de aquí y el valor = existencia × costo
# promedio de las capas.

def existencias_reales(cur, almacen_id=None, articulo_id=None, con_valor=True, incluir_ceros=False):
    """[(almacen_id, articulo_id, existencia, valor)] con existencia ≠ 0 (o todos con incluir_ceros).
    valor = existencia × costo promedio de capas no agotadas del mismo almacén (0 si no hay costo o la existencia ≤ 0)."""
    cond, params = [], []
    if almacen_id is not None:
        cond.append("ALMACEN_ID = ?"); params.append(almacen_id)
    if articulo_id is not None:
        cond.append("ARTICULO_ID = ?"); params.append(articulo_id)
    where = (" WHERE " + " AND ".join(cond)) if cond else ""
    cur.execute(f"""SELECT ALMACEN_ID, ARTICULO_ID, SUM(ENTRADAS_UNIDADES - SALIDAS_UNIDADES) FROM SALDOS_IN{where}
                    GROUP BY ALMACEN_ID, ARTICULO_ID""", tuple(params))
    ex = {(a, art): round(float(e or 0), 6) for a, art, e in cur.fetchall()}
    costo = {}
    if con_valor:
        wc = (" AND " + " AND ".join(cond)) if cond else ""
        cur.execute(f"""SELECT ALMACEN_ID, ARTICULO_ID, SUM(EXISTENCIA), SUM(VALOR_TOTAL) FROM CAPAS_COSTOS
                        WHERE CAPA_AGOTADA = 'N'{wc} GROUP BY ALMACEN_ID, ARTICULO_ID""", tuple(params))
        for a, art, e, v in cur.fetchall():
            e, v = float(e or 0), float(v or 0)
            if e > 0 and v > 0:
                costo[(a, art)] = v / e
    out = []
    for (a, art), e in ex.items():
        if not incluir_ceros and abs(e) <= 0.000001:
            continue
        out.append((a, art, e, round(e * costo.get((a, art), 0.0), 6) if e > 0 else 0.0))
    return out


def _conectar(config: dict):
    _asegurar_cargado()
    return fdb.connect(dsn=_dsn(config), user=config["microsip_usuario"], password=config["microsip_password"])


def probar_conexion(config: dict):
    try:
        con = _conectar(config)
        con.close()
        return True, "Conexión exitosa."
    except Exception as e:
        return False, str(e)


def listar_tablas(config: dict):
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("""
        SELECT TRIM(RDB$RELATION_NAME) FROM RDB$RELATIONS
        WHERE RDB$SYSTEM_FLAG = 0 AND RDB$VIEW_BLR IS NULL
        ORDER BY 1
    """)
    tablas = [r[0] for r in cur.fetchall()]
    con.close()
    return tablas


def listar_columnas(config: dict, tabla: str):
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("""
        SELECT TRIM(RF.RDB$FIELD_NAME), TRIM(F.RDB$FIELD_TYPE)
        FROM RDB$RELATION_FIELDS RF
        JOIN RDB$FIELDS F ON F.RDB$FIELD_NAME = RF.RDB$FIELD_SOURCE
        WHERE RF.RDB$RELATION_NAME = ?
        ORDER BY RF.RDB$FIELD_POSITION
    """, (tabla.upper(),))
    columnas = [{"nombre": r[0], "tipo": r[1]} for r in cur.fetchall()]
    con.close()
    return columnas


def consultar_muestra(config: dict, tabla: str, limite: int = 20, columna_filtro: str = None, valor_filtro: str = None,
                       mas_recientes: bool = False, columna_fecha: str = None, fecha_desde: str = None, fecha_hasta: str = None):
    con = _conectar(config)
    cur = con.cursor()
    # El nombre de tabla/columna no viene parametrizable en SQL — se limita a
    # identificadores válidos para evitar inyección.
    if not re.match(r"^[A-Za-z0-9_$]+$", tabla):
        raise ValueError("Nombre de tabla inválido")

    condiciones = []
    parametros = []
    if columna_filtro and valor_filtro:
        if not re.match(r"^[A-Za-z0-9_$]+$", columna_filtro):
            raise ValueError("Nombre de columna inválido")
        if re.match(r"^-?\d+$", valor_filtro.strip()):
            # Es un número entero (ej. un ID) — comparación exacta, porque
            # CONTAINING es un operador de texto y no funciona en columnas
            # numéricas.
            condiciones.append(f"{columna_filtro} = ?")
            parametros.append(int(valor_filtro.strip()))
        else:
            # CONTAINING busca la coincidencia sin importar mayúsculas/minúsculas
            # ni si el valor está en medio del texto — funciona tanto para
            # folios exactos como para nombres parciales.
            condiciones.append(f"{columna_filtro} CONTAINING ?")
            parametros.append(valor_filtro)
    if columna_fecha and (fecha_desde or fecha_hasta):
        if not re.match(r"^[A-Za-z0-9_$]+$", columna_fecha):
            raise ValueError("Nombre de columna de fecha inválido")
        if fecha_desde:
            condiciones.append(f"{columna_fecha} >= ?")
            parametros.append(fecha_desde)
        if fecha_hasta:
            condiciones.append(f"{columna_fecha} < ?")
            parametros.append(fecha_hasta)

    where = f" WHERE {' AND '.join(condiciones)}" if condiciones else ""
    # Ordenar por la primera columna (normalmente el ID autoincremental)
    # descendente es una forma genérica de traer "lo más reciente" sin
    # tener que adivinar si la tabla tiene una columna FECHA y cómo se
    # llama exactamente.
    orden = " ORDER BY 1 DESC" if mas_recientes else ""
    cur.execute(f"SELECT FIRST {int(limite)} * FROM {tabla}{where}{orden}", tuple(parametros))
    columnas = [d[0] for d in cur.description]
    filas = [dict(zip(columnas, row)) for row in cur.fetchall()]
    con.close()
    return filas


def buscar_pedido(config: dict, folio: str):
    """Busca un pedido de Microsip por folio y regresa cliente, dirección,
    teléfono y artículos — mismo criterio ya probado en importar_pedido.py:
    puede haber varios documentos con el mismo texto de folio (distinto
    TIPO_DOCTO); se prefiere el que sí tenga artículos capturados."""
    con = _conectar(config)
    cur = con.cursor()

    m = re.match(r"^([A-Za-z]*)0*(\d+)$", folio.strip())
    prefijo, numero = (m.group(1).upper(), m.group(2)) if m else ("", folio.strip())
    numero_norm = numero.lstrip("0") or "0"

    cur.execute("""
        SELECT FOLIO, DOCTO_VE_ID, CLIENTE_ID, TIPO_DOCTO, DESCRIPCION
        FROM DOCTOS_VE
        WHERE FOLIO STARTING WITH ?
    """, (prefijo,))

    coincidencias = []
    for folio_db, docto_id, cli_id, tipo, descripcion_docto in cur.fetchall():
        resto = folio_db[len(prefijo):].lstrip("0") or "0"
        if resto == numero_norm:
            coincidencias.append((folio_db, docto_id, cli_id, tipo, descripcion_docto))

    if not coincidencias:
        # Autodiagnóstico: en vez de solo decir "no encontrado", mostramos
        # qué SÍ hay con ese prefijo — así se ve de inmediato si el problema
        # es el prefijo, el número, o que de plano no existe ese folio.
        cur.execute("SELECT FIRST 8 FOLIO FROM DOCTOS_VE WHERE FOLIO STARTING WITH ?", (prefijo,))
        ejemplos = [r[0] for r in cur.fetchall()]
        con.close()
        if ejemplos:
            raise ValueError(
                f"No hay ningún folio '{prefijo}' que numéricamente coincida con '{numero}'. "
                f"Folios que sí existen con el prefijo '{prefijo}': {', '.join(ejemplos)}"
            )
        raise ValueError(f"No existe ningún folio en Microsip que empiece con '{prefijo}' (se interpretó tu búsqueda '{folio}' como prefijo='{prefijo}' + número='{numero}').")

    mejor = None
    mejor_num_items = -1
    for folio_db, docto_id, cli_id, tipo, descripcion_docto in coincidencias:
        cur.execute("SELECT COUNT(*) FROM DOCTOS_VE_DET WHERE DOCTO_VE_ID = ?", (docto_id,))
        num_items = cur.fetchone()[0]
        if num_items > mejor_num_items or (num_items == mejor_num_items and (mejor is None or docto_id > mejor[1])):
            mejor_num_items = num_items
            mejor = (folio_db, docto_id, cli_id, tipo, descripcion_docto)

    folio_db, docto_pv_id, cliente_id, tipo_docto, descripcion_docto = mejor

    cur.execute("SELECT NOMBRE FROM CLIENTES WHERE CLIENTE_ID = ?", (cliente_id,))
    cliente_row = cur.fetchone()
    cliente_nombre = cliente_row[0] if cliente_row else ""

    cur.execute("""
        SELECT NOMBRE_CALLE, NUM_EXTERIOR, NUM_INTERIOR, COLONIA, POBLACION, TELEFONO1
        FROM DIRS_CLIENTES
        WHERE CLIENTE_ID = ?
        ORDER BY ES_DIR_PPAL DESC
    """, (cliente_id,))
    dir_row = cur.fetchone()

    if dir_row:
        calle, num_ext, num_int, colonia, poblacion, telefono = dir_row
        partes = [
            f"{(calle or '').strip()} {(num_ext or '').strip()}".strip(),
            (f"Int. {num_int.strip()}" if num_int else None),
            (colonia or "").strip() or None,
            (poblacion or "").strip() or None,
        ]
        direccion = ", ".join(p for p in partes if p)
        telefono = (telefono or "").strip()
    else:
        direccion = ""
        telefono = ""

    cur.execute("""
        SELECT COALESCE(A.NOMBRE, P.CLAVE_ARTICULO, '(sin descripción)'),
               P.UNIDADES, P.UNIDADES_SURT_DEV, P.UNIDADES_A_SURTIR
        FROM DOCTOS_VE_DET P
        LEFT JOIN ARTICULOS A ON A.ARTICULO_ID = P.ARTICULO_ID
        WHERE P.DOCTO_VE_ID = ?
    """, (docto_pv_id,))
    partidas = cur.fetchall()
    con.close()

    piezas_descripcion = []
    checklist_items = []
    pendiente_de_surtir = False
    total_articulos = 0
    total_piezas_a_entregar = 0
    for i, (desc, unidades, surtido, por_surtir) in enumerate(partidas):
        unidades = unidades or 0
        surtido = surtido or 0
        por_surtir = por_surtir if por_surtir is not None else (unidades - surtido)
        nombre = (desc or "").strip()
        total_articulos += 1

        if por_surtir and por_surtir > 0:
            # Lo que realmente se va a entregar HOY es lo pendiente, no el
            # total del pedido — el checklist se arma con esa cantidad.
            texto_item = f"{por_surtir:g} x {nombre} (pendiente"
            if surtido > 0:
                texto_item += f" — ya se entregaron {surtido:g} de {unidades:g} antes"
            texto_item += ")"
            etiqueta = f"{por_surtir:g} x {nombre} (faltan {por_surtir:g} por surtir de {unidades:g})"
            pendiente_de_surtir = True
            total_piezas_a_entregar += por_surtir
        else:
            texto_item = f"{unidades:g} x {nombre} (completo)"
            etiqueta = f"{unidades:g} x {nombre}"
            total_piezas_a_entregar += unidades

        piezas_descripcion.append(etiqueta)
        checklist_items.append({"texto": texto_item, "orden": i, "obligatorio": True})

    resumen_cantidad = (
        f"{total_articulos:g} artículo{'s' if total_articulos != 1 else ''}, "
        f"{total_piezas_a_entregar:g} pieza{'s' if total_piezas_a_entregar != 1 else ''} en total a entregar. "
    )
    equipo_descripcion = resumen_cantidad + ("; ".join(piezas_descripcion) or "(sin partidas)")
    if pendiente_de_surtir:
        equipo_descripcion += "  ⚠️ Este pedido tiene artículos pendientes de surtir."

    return {
        "folio_encontrado": folio_db,
        "cliente_nombre": (cliente_nombre or "").strip(),
        "cliente_direccion": direccion,
        "cliente_telefono": telefono,
        "equipo_descripcion": equipo_descripcion,
        "checklist_items": checklist_items,
        "descripcion_pedido": (descripcion_docto or "").strip() or None,
    }


def buscar_clientes(config: dict, texto: str, campo: str = "nombre", limite: int = 60):
    """Busca clientes de Microsip por nombre (todas las palabras dadas, en
    cualquier orden — no como frase exacta) o por teléfono (búsqueda
    parcial), insensible a mayúsculas — usado por el buscador de clientes
    (F4 / botón) en Reparaciones, Entregas, Cotizador y CRM."""
    texto = (texto or "").strip()
    if not texto:
        return []
    con = _conectar(config)
    cur = con.cursor()

    if campo == "telefono":
        # Traemos varios de más y quitamos duplicados en Python (un
        # cliente puede tener más de una dirección/teléfono registrado).
        cur.execute(f"""
            SELECT FIRST {int(limite) * 3} D.CLIENTE_ID, C.NOMBRE
            FROM DIRS_CLIENTES D
            JOIN CLIENTES C ON C.CLIENTE_ID = D.CLIENTE_ID
            WHERE D.TELEFONO1 CONTAINING ?
            ORDER BY C.NOMBRE
        """, (texto,))
        vistos = set()
        filas = []
        for cliente_id, nombre in cur.fetchall():
            if cliente_id not in vistos:
                vistos.add(cliente_id)
                filas.append((cliente_id, nombre))
            if len(filas) >= limite:
                break
    else:
        palabras = texto.split()
        condiciones = " AND ".join("NOMBRE CONTAINING ?" for _ in palabras)
        cur.execute(
            f"SELECT FIRST {int(limite)} CLIENTE_ID, NOMBRE FROM CLIENTES WHERE {condiciones} ORDER BY NOMBRE",
            tuple(palabras),
        )
        filas = cur.fetchall()

    resultados = []
    for cliente_id, nombre in filas:
        cur.execute("""
            SELECT NOMBRE_CALLE, NUM_EXTERIOR, COLONIA, POBLACION, TELEFONO1
            FROM DIRS_CLIENTES
            WHERE CLIENTE_ID = ?
            ORDER BY ES_DIR_PPAL DESC
        """, (cliente_id,))
        dir_row = cur.fetchone()
        if dir_row:
            calle, num_ext, colonia, poblacion, telefono = dir_row
            partes = [
                f"{(calle or '').strip()} {(num_ext or '').strip()}".strip(),
                (colonia or "").strip() or None,
                (poblacion or "").strip() or None,
            ]
            direccion = ", ".join(p for p in partes if p)
            telefono = (telefono or "").strip()
        else:
            direccion, telefono = "", ""
        resultados.append({
            "cliente_id": cliente_id,
            "nombre": (nombre or "").strip(),
            "direccion": direccion,
            "telefono": telefono,
        })
    con.close()
    return resultados


# =============================================================================
# CHECADOR DE PRECIO (costo + existencia real por almacén, disponible vs
# comprometido) — usa CLAVES_ARTICULOS (clave/código de barras -> artículo),
# ARTICULOS (nombre), CAPAS_COSTOS (existencia y costo por almacén, método
# de capas de Microsip) y COMPROM_ARTICULOS (piezas comprometidas por almacén).
# =============================================================================

def tasas_iva_articulos(cur, articulo_ids):
    """% de IVA REAL de cada artículo según Microsip (IMPUESTOS_ARTICULOS + IMPUESTOS):
    ej. anestesias exentas o tasa 0 -> 0. Sin impuesto asignado (o si la tabla no
    existe) se usa 16%, como antes."""
    tasas = {}
    ids = sorted({int(a) for a in articulo_ids if a})
    if not ids:
        return tasas
    try:
        for i in range(0, len(ids), 400):
            lote = ids[i:i + 400]
            cur.execute(f"""SELECT ia.ARTICULO_ID, MAX(i.PCTJE_IMPUESTO)
                            FROM IMPUESTOS_ARTICULOS ia JOIN IMPUESTOS i ON i.IMPUESTO_ID = ia.IMPUESTO_ID
                            WHERE ia.ARTICULO_ID IN ({",".join("?" for _ in lote)})
                            GROUP BY ia.ARTICULO_ID""", tuple(lote))
            for aid, pct in cur.fetchall():
                if pct is not None:
                    tasas[aid] = float(pct)
    except Exception:
        pass
    return tasas


_COLUMNA_PESO = {}  # dsn → nombre de la columna de peso en ARTICULOS ('' si no tiene)


def _columna_peso(cur):
    """Columna del peso del artículo en ARTICULOS (en Microsip: Peso unitario).
    Se busca por nombre porque varía entre versiones; se recuerda por conexión."""
    if "col" in _COLUMNA_PESO:
        return _COLUMNA_PESO["col"]
    try:
        cur.execute("""SELECT TRIM(RDB$FIELD_NAME) FROM RDB$RELATION_FIELDS
                       WHERE RDB$RELATION_NAME = 'ARTICULOS' AND RDB$FIELD_NAME CONTAINING 'PESO'""")
        cols = [r[0].strip() for r in cur.fetchall()]
    except Exception:
        cols = []
    col = "PESO_UNITARIO" if "PESO_UNITARIO" in cols else (cols[0] if cols else "")
    _COLUMNA_PESO["col"] = col
    return col


def listar_articulos_peso(config: dict, texto: str | None = None, solo_con_peso: bool = False, limite: int = 20000):
    """Artículos activos con su peso (Peso unitario de Microsip), para la consulta
    del Dashboard. texto: palabras del nombre o la clave (todas, en cualquier orden)."""
    con = _conectar(config)
    cur = con.cursor()
    try:
        col = _columna_peso(cur)
        campo = f"a.{col}" if col else "CAST(NULL AS NUMERIC(15,4))"
        cond, par = ["a.ESTATUS = 'A'"], []
        for p in (texto or "").split():
            cond.append("(a.NOMBRE CONTAINING ? OR EXISTS (SELECT 1 FROM CLAVES_ARTICULOS c2 "
                        "WHERE c2.ARTICULO_ID = a.ARTICULO_ID AND c2.CLAVE_ARTICULO CONTAINING ?))")
            par += [p, p]
        if solo_con_peso and col:
            cond.append(f"a.{col} > 0")
        cur.execute(f"""SELECT FIRST {int(limite)} a.ARTICULO_ID, a.NOMBRE, {campo},
                               (SELECT FIRST 1 c.CLAVE_ARTICULO FROM CLAVES_ARTICULOS c
                                 WHERE c.ARTICULO_ID = a.ARTICULO_ID ORDER BY c.CLAVE_ARTICULO_ID)
                        FROM ARTICULOS a WHERE {' AND '.join(cond)} ORDER BY a.NOMBRE""", tuple(par))
        out = []
        for aid, nombre, peso, clave in cur.fetchall():
            try:
                peso = float(peso) if peso is not None and float(peso) > 0 else None
            except (TypeError, ValueError):
                peso = None
            out.append({"articulo_id": aid, "clave": (clave or "").strip(), "nombre": (nombre or "").strip(), "peso": peso})
        return {"articulos": out, "columna_peso": col or None}
    finally:
        con.close()


def _peso_seguro(cur, articulo_id):
    try:
        return pesos_articulos(cur, [articulo_id]).get(articulo_id)
    except Exception:
        return None


def pesos_articulos(cur, articulo_ids):
    """{articulo_id: peso (float) o None} — el peso tal como está capturado en Microsip."""
    ids = [int(x) for x in articulo_ids if x]
    col = _columna_peso(cur) if ids else ""
    if not col:
        return {}
    out = {}
    for i in range(0, len(ids), 500):
        lote = ids[i:i + 500]
        cur.execute(f"SELECT ARTICULO_ID, {col} FROM ARTICULOS WHERE ARTICULO_ID IN ({','.join('?' * len(lote))})", tuple(lote))
        for aid, peso in cur.fetchall():
            try:
                out[aid] = float(peso) if peso is not None and float(peso) > 0 else None
            except (TypeError, ValueError):
                out[aid] = None
    return out


def _consultar_producto_por_articulo_id(cur, articulo_id):
    cur.execute("SELECT NOMBRE FROM ARTICULOS WHERE ARTICULO_ID = ?", (articulo_id,))
    row = cur.fetchone()
    if not row:
        return None
    nombre = (row[0] or "").strip()

    cur.execute(
        "SELECT CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID = ? ORDER BY CLAVE_ARTICULO_ID",
        (articulo_id,),
    )
    claves = [r[0] for r in cur.fetchall() if r[0]]

    # Precio de lista (lo que se le cobra al cliente). PRECIOS_ARTICULOS
    # guarda el precio SIN impuesto — se le agrega el 16% de IVA estándar
    # para mostrar el precio final, igual que Microsip lo muestra en la
    # pantalla del artículo ("Precio con impuesto").
    cur.execute("SELECT FIRST 1 PRECIO FROM PRECIOS_ARTICULOS WHERE ARTICULO_ID = ?", (articulo_id,))
    fila_precio = cur.fetchone()
    precio_sin_impuesto = float(fila_precio[0]) if fila_precio and fila_precio[0] is not None else None
    # IVA REAL del artículo (exentos / tasa 0, como las anestesias, no llevan 16%).
    pct_iva = tasas_iva_articulos(cur, [articulo_id]).get(articulo_id, 16.0)
    precio_con_impuesto = round(precio_sin_impuesto * (1 + pct_iva / 100), 2) if precio_sin_impuesto is not None else None

    # Solo las capas de costo NO agotadas cuentan como existencia real.
    # Un artículo puede tener varias capas (compras en distintas fechas a
    # distinto precio) — para "el costo" usamos la MÁS RECIENTE (mayor
    # CAPA_ID), no el promedio de todas: promediar con capas viejas y
    # baratas que aún tienen unidades pendientes da un costo irreal, muy
    # por debajo del precio de reposición actual.
    cur.execute("""
        SELECT CAPA_ID, ALMACEN_ID, EXISTENCIA, VALOR_TOTAL
        FROM CAPAS_COSTOS
        WHERE ARTICULO_ID = ? AND CAPA_AGOTADA = 'N'
        ORDER BY CAPA_ID
    """, (articulo_id,))
    capas_por_almacen = {}
    capas_detalle = []  # para poder ver "las tripas" desde la app y detectar capas raras
    total_existencia = 0.0
    capa_id_mas_reciente = -1
    costo_mas_reciente = 0.0
    for capa_id, almacen_id, existencia, valor in cur.fetchall():
        existencia = float(existencia or 0)
        valor = float(valor or 0)
        acumulado = capas_por_almacen.setdefault(almacen_id, {"existencia": 0.0, "costo": 0.0, "capa_id": -1})
        acumulado["existencia"] += existencia
        total_existencia += existencia
        capas_detalle.append({
            "capa_id": capa_id, "almacen_id": almacen_id,
            "existencia": existencia, "valor_total": valor,
            "costo_unitario": (valor / existencia) if existencia > 0 else None,
        })
        # Nos quedamos con el costo unitario de la capa más reciente DE ESE
        # ALMACÉN (no se promedia, y no se mezcla el costo de un almacén con
        # el de otro).
        if existencia > 0 and capa_id > acumulado["capa_id"]:
            acumulado["capa_id"] = capa_id
            acumulado["costo"] = valor / existencia
        if existencia > 0 and capa_id > capa_id_mas_reciente:
            capa_id_mas_reciente = capa_id
            costo_mas_reciente = valor / existencia

    costo_promedio = costo_mas_reciente

    # La existencia por almacén es la de Microsip (SALDOS_IN), no la de las capas (pueden estar descuadradas).
    reales = {a: e for a, _art, e, _v in existencias_reales(cur, articulo_id=articulo_id, con_valor=False)}
    for almacen_id, acumulado in capas_por_almacen.items():
        acumulado["existencia"] = reales.get(almacen_id, 0.0)
    for almacen_id, e in reales.items():
        if almacen_id not in capas_por_almacen:
            capas_por_almacen[almacen_id] = {"existencia": e, "costo": 0.0, "capa_id": -1}
    total_existencia = sum(x["existencia"] for x in capas_por_almacen.values())

    cur.execute(
        "SELECT ALMACEN_ID, UNIDADES_COMPROM FROM COMPROM_ARTICULOS WHERE ARTICULO_ID = ?",
        (articulo_id,),
    )
    comprometido_por_almacen = {}
    for almacen_id, comprom in cur.fetchall():
        comprometido_por_almacen[almacen_id] = float(comprom or 0)

    almacen_ids = set(capas_por_almacen) | set(comprometido_por_almacen)
    nombres_almacen = {}
    if almacen_ids:
        placeholders = ",".join("?" for _ in almacen_ids)
        cur.execute(
            f"SELECT ALMACEN_ID, NOMBRE FROM ALMACENES WHERE ALMACEN_ID IN ({placeholders})",
            tuple(almacen_ids),
        )
        nombres_almacen = {r[0]: (r[1] or "").strip() for r in cur.fetchall()}

    # Fecha del último movimiento (última vez que se vendió este
    # artículo por Punto de Venta) POR ALMACÉN — DOCTOS_PV_DET no trae
    # ALMACEN_ID propio, pero el encabezado DOCTOS_PV sí lo tiene (cada
    # venta completa sale de un solo almacén). Sin importar el estatus
    # del documento.
    cur.execute("""
        SELECT p.ALMACEN_ID, MAX(p.FECHA)
        FROM DOCTOS_PV_DET d
        JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = d.DOCTO_PV_ID
        WHERE d.ARTICULO_ID = ?
        GROUP BY p.ALMACEN_ID
    """, (articulo_id,))
    ultimo_movimiento_por_almacen = {aid: str(fecha) for aid, fecha in cur.fetchall() if fecha}
    ultimo_movimiento = max(ultimo_movimiento_por_almacen.values()) if ultimo_movimiento_por_almacen else None

    almacenes = []
    for almacen_id in almacen_ids:
        existencia = capas_por_almacen.get(almacen_id, {}).get("existencia", 0.0)
        comprometido = comprometido_por_almacen.get(almacen_id, 0.0)
        # No mostramos almacenes donde no hay ni existencia ni comprometido
        # (evita llenar la lista con decenas de almacenes internos vacíos).
        if existencia == 0 and comprometido == 0:
            continue
        almacenes.append({
            "almacen_id": almacen_id,
            "almacen_nombre": nombres_almacen.get(almacen_id, f"Almacén {almacen_id}"),
            "existencia": existencia,
            "comprometido": comprometido,
            "disponible": existencia - comprometido,
            "ultimo_movimiento": ultimo_movimiento_por_almacen.get(almacen_id),
        })
    almacenes.sort(key=lambda a: a["almacen_nombre"])

    for capa in capas_detalle:
        capa["almacen_nombre"] = nombres_almacen.get(capa["almacen_id"], f"Almacén {capa['almacen_id']}")

    return {
        "articulo_id": articulo_id,
        "nombre": nombre,
        "claves": claves,
        "precio_sin_impuesto": precio_sin_impuesto,
        "precio_con_impuesto": precio_con_impuesto,
        "pct_iva": pct_iva,
        "existencia_total": total_existencia,
        "comprometido_total": sum(comprometido_por_almacen.values()),
        "disponible_total": total_existencia - sum(comprometido_por_almacen.values()),
        "ultimo_movimiento": ultimo_movimiento,
        "almacenes": almacenes,
        "capas_detalle": sorted(capas_detalle, key=lambda c: -c["capa_id"]),
        "peso": _peso_seguro(cur, articulo_id),
    }


def buscar_producto_por_clave(config: dict, clave: str):
    """Busca un producto por su clave/código de barras exacto (tabla
    CLAVES_ARTICULOS) y regresa costo + existencia real por almacén."""
    clave = (clave or "").strip()
    if not clave:
        return None
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("SELECT ARTICULO_ID FROM CLAVES_ARTICULOS WHERE CLAVE_ARTICULO = ?", (clave,))
    row = cur.fetchone()
    if not row:
        con.close()
        return None
    resultado = _consultar_producto_por_articulo_id(cur, row[0])
    con.close()
    return resultado


def buscar_producto_por_articulo_id(config: dict, articulo_id: int):
    """Igual que buscar_producto_por_clave, pero cuando ya se conoce el
    ARTICULO_ID (ej. tras elegirlo del buscador por nombre)."""
    con = _conectar(config)
    cur = con.cursor()
    resultado = _consultar_producto_por_articulo_id(cur, articulo_id)
    con.close()
    return resultado


def buscar_productos_por_nombre(config: dict, texto: str, limite: int = 60):
    """Busca artículos activos cuyo nombre contenga TODAS las palabras dadas
    (en cualquier orden, no como frase exacta) — así "JA MON 24" encuentra
    p.ej. "MONITOR 24 JAMEC" sin necesidad de escribir el nombre completo
    ni en el orden correcto. Antes solo aceptaba una sola palabra/frase."""
    texto = (texto or "").strip()
    if not texto:
        return []
    palabras = texto.split()
    con = _conectar(config)
    cur = con.cursor()
    condiciones = " AND ".join("NOMBRE CONTAINING ?" for _ in palabras)
    cur.execute(f"""
        SELECT FIRST {int(limite)} ARTICULO_ID, NOMBRE
        FROM ARTICULOS
        WHERE {condiciones} AND ESTATUS = 'A'
        ORDER BY NOMBRE
    """, tuple(palabras))
    filas = cur.fetchall()

    resultados = []
    for articulo_id, nombre in filas:
        cur.execute(
            "SELECT FIRST 1 CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID = ? ORDER BY CLAVE_ARTICULO_ID",
            (articulo_id,),
        )
        clave_row = cur.fetchone()
        resultados.append({
            "articulo_id": articulo_id,
            "nombre": (nombre or "").strip(),
            "clave": (clave_row[0] if clave_row else "") or "",
        })
    try:
        pesos = pesos_articulos(cur, [r["articulo_id"] for r in resultados])
    except Exception:
        pesos = {}
    for r in resultados:
        r["peso"] = pesos.get(r["articulo_id"])
    con.close()
    return resultados


def buscar_pedidos_por_cliente(config: dict, cliente_id: int, limite: int = 200):
    """Busca todos los pedidos/documentos de venta de un cliente en
    Microsip, con su sucursal, si ya está facturado, y si le quedan
    piezas pendientes de surtir — para importar una entrega eligiendo
    primero al cliente, en vez de tener que saber el folio de memoria."""
    con = _conectar(config)
    cur = con.cursor()

    cur.execute(f"""
        SELECT FIRST {int(limite)} DOCTO_VE_ID, FOLIO, TIPO_DOCTO, SUCURSAL_ID, FECHA, ESTATUS
        FROM DOCTOS_VE
        WHERE CLIENTE_ID = ?
        ORDER BY FECHA DESC
    """, (cliente_id,))
    filas = cur.fetchall()

    # Nombres de sucursal — se traen todos de una vez para no repetir consultas.
    sucursal_ids = {f[3] for f in filas if f[3] is not None}
    nombres_sucursal = {}
    if sucursal_ids:
        placeholders = ",".join("?" for _ in sucursal_ids)
        cur.execute(f"SELECT ALMACEN_ID, NOMBRE FROM ALMACENES WHERE ALMACEN_ID IN ({placeholders})", tuple(sucursal_ids))
        nombres_sucursal = {r[0]: (r[1] or "").strip() for r in cur.fetchall()}

    resultados = []
    for docto_id, folio, tipo_docto, sucursal_id, fecha, estatus in filas:
        cur.execute("""
            SELECT COALESCE(SUM(
                CASE WHEN UNIDADES_A_SURTIR IS NOT NULL THEN UNIDADES_A_SURTIR
                     ELSE (UNIDADES - COALESCE(UNIDADES_SURT_DEV, 0)) END
            ), 0)
            FROM DOCTOS_VE_DET
            WHERE DOCTO_VE_ID = ?
        """, (docto_id,))
        piezas_pendientes = float(cur.fetchone()[0] or 0)

        tipo_docto = (tipo_docto or "").strip().upper()
        resultados.append({
            "folio": folio,
            # Código real de Microsip, tal cual — cada empresa puede tener
            # sus propios códigos, así que se manda también el crudo para
            # poder ajustar la interpretación si hace falta.
            "tipo_docto": tipo_docto,
            "es_factura": tipo_docto == "F",
            "sucursal_nombre": nombres_sucursal.get(sucursal_id, f"Sucursal {sucursal_id}" if sucursal_id else "—"),
            "fecha": str(fecha) if fecha else None,
            "estatus": (estatus or "").strip(),
            "pendiente_de_surtir": piezas_pendientes > 0,
            "piezas_pendientes": piezas_pendientes,
        })

    con.close()
    return resultados


def buscar_pedidos_pendientes(config: dict, prefijo: str, limite: int = 30):
    """Busca pedidos de venta cuyo folio empiece con el prefijo dado
    (ej. 'AMI') y que todavía tengan piezas pendientes de surtir —
    para el botón 'ver pendientes' al importar una entrega desde folio."""
    prefijo = (prefijo or "").strip().upper()
    if not prefijo:
        return []
    con = _conectar(config)
    cur = con.cursor()
    cur.execute(f"""
        SELECT FIRST {int(limite) * 3} P.FOLIO, P.DOCTO_VE_ID, C.NOMBRE
        FROM DOCTOS_VE P
        LEFT JOIN CLIENTES C ON C.CLIENTE_ID = P.CLIENTE_ID
        WHERE P.FOLIO STARTING WITH ?
        ORDER BY P.FOLIO
    """, (prefijo,))
    filas = cur.fetchall()

    resultados = []
    for folio, docto_id, cliente_nombre in filas:
        cur.execute("""
            SELECT COALESCE(SUM(
                CASE WHEN UNIDADES_A_SURTIR IS NOT NULL THEN UNIDADES_A_SURTIR
                     ELSE (UNIDADES - COALESCE(UNIDADES_SURT_DEV, 0)) END
            ), 0)
            FROM DOCTOS_VE_DET
            WHERE DOCTO_VE_ID = ?
        """, (docto_id,))
        pendiente = cur.fetchone()[0] or 0
        if pendiente > 0:
            resultados.append({
                "folio": folio,
                "cliente_nombre": (cliente_nombre or "").strip(),
                "piezas_pendientes": float(pendiente),
            })
        if len(resultados) >= limite:
            break

    con.close()
    return resultados


# =============================================================================
# COTIZADOR: jala un documento de Microsip (cotización, pedido, o venta —
# igual que buscar_pedido, sin filtrar por tipo porque el código de
# TIPO_DOCTO varía por empresa) con precio de lista por artículo, para
# poder editarlo dentro de la app sin tocar Microsip.
# =============================================================================

def buscar_cotizacion_microsip(config: dict, folio: str):
    """Busca un documento en Microsip por folio (cotización, pedido, o
    venta — se acepta cualquiera, igual que buscar_pedido) y regresa
    cliente + artículos CON PRECIO DE LISTA (reutilizando la misma lógica
    ya probada del Checador de precio), para armar una cotización editable."""
    con = _conectar(config)
    cur = con.cursor()

    m = re.match(r"^([A-Za-z]*)0*(\d+)$", folio.strip())
    prefijo, numero = (m.group(1).upper(), m.group(2)) if m else ("", folio.strip())
    numero_norm = numero.lstrip("0") or "0"

    cur.execute("""
        SELECT FOLIO, DOCTO_VE_ID, CLIENTE_ID, TIPO_DOCTO
        FROM DOCTOS_VE
        WHERE FOLIO STARTING WITH ?
    """, (prefijo,))

    coincidencias = []
    for folio_db, docto_id, cli_id, tipo in cur.fetchall():
        resto = folio_db[len(prefijo):].lstrip("0") or "0"
        if resto == numero_norm:
            coincidencias.append((folio_db, docto_id, cli_id, tipo))

    if not coincidencias:
        cur.execute("SELECT FIRST 8 FOLIO FROM DOCTOS_VE WHERE FOLIO STARTING WITH ?", (prefijo,))
        ejemplos = [r[0] for r in cur.fetchall()]
        con.close()
        if ejemplos:
            raise ValueError(
                f"No hay ningún folio '{prefijo}' que numéricamente coincida con '{numero}'. "
                f"Folios que sí existen con el prefijo '{prefijo}': {', '.join(ejemplos)}"
            )
        raise ValueError(f"No existe ningún folio en Microsip que empiece con '{prefijo}'.")

    mejor = None
    mejor_num_items = -1
    for folio_db, docto_id, cli_id, tipo in coincidencias:
        cur.execute("SELECT COUNT(*) FROM DOCTOS_VE_DET WHERE DOCTO_VE_ID = ?", (docto_id,))
        num_items = cur.fetchone()[0]
        if num_items > mejor_num_items or (num_items == mejor_num_items and (mejor is None or docto_id > mejor[1])):
            mejor_num_items = num_items
            mejor = (folio_db, docto_id, cli_id, tipo)

    folio_db, docto_id, cliente_id, tipo_docto = mejor

    cur.execute("SELECT NOMBRE FROM CLIENTES WHERE CLIENTE_ID = ?", (cliente_id,))
    cliente_row = cur.fetchone()
    cliente_nombre = (cliente_row[0] if cliente_row else "") or ""

    cur.execute("""
        SELECT NOMBRE_CALLE, NUM_EXTERIOR, NUM_INTERIOR, COLONIA, POBLACION, TELEFONO1
        FROM DIRS_CLIENTES WHERE CLIENTE_ID = ? ORDER BY ES_DIR_PPAL DESC
    """, (cliente_id,))
    dir_row = cur.fetchone()
    if dir_row:
        calle, num_ext, num_int, colonia, poblacion, telefono = dir_row
        partes = [
            f"{(calle or '').strip()} {(num_ext or '').strip()}".strip(),
            (f"Int. {num_int.strip()}" if num_int else None),
            (colonia or "").strip() or None,
            (poblacion or "").strip() or None,
        ]
        direccion = ", ".join(p for p in partes if p)
        telefono = (telefono or "").strip()
    else:
        direccion, telefono = "", ""

    cur.execute("""
        SELECT ARTICULO_ID, UNIDADES
        FROM DOCTOS_VE_DET
        WHERE DOCTO_VE_ID = ?
    """, (docto_id,))
    partidas = cur.fetchall()

    items = []
    for articulo_id, unidades in partidas:
        cantidad = float(unidades or 0)
        if articulo_id:
            # Se usa la MISMA función ya probada del Checador de precio para
            # el precio de lista — no se inventa una columna nueva de precio,
            # se reutiliza lo que ya se confirmó correcto en producción.
            info = _consultar_producto_por_articulo_id(cur, articulo_id)
        else:
            info = None
        if info:
            items.append({
                "articulo_id": articulo_id,
                "clave": info["claves"][0] if info["claves"] else None,
                "nombre": info["nombre"],
                "cantidad": cantidad,
                "precio_unitario": info["precio_con_impuesto"] or 0,
            })
        else:
            items.append({
                "articulo_id": None,
                "clave": None,
                "nombre": "(artículo sin nombre en Microsip)",
                "cantidad": cantidad,
                "precio_unitario": 0,
            })

    con.close()
    return {
        "folio_encontrado": folio_db,
        "tipo_docto": (tipo_docto or "").strip(),
        "cliente_nombre": cliente_nombre.strip(),
        "cliente_direccion": direccion,
        "cliente_telefono": telefono,
        "items": items,
    }


# =============================================================================
# DASHBOARD: ventas del módulo de Punto de Venta (caja), por sucursal y
# desglosadas por forma de cobro (efectivo, tarjeta de crédito/débito,
# transferencia, etc.) — usa FORMAS_COBRO_DOCTOS (el desglose real de cómo
# se cobró cada ticket, puede ser mixto) en vez de DOCTOS_PV.TOTAL_DOCTO.
# =============================================================================

def obtener_ventas_pv_por_sucursal(config: dict, fecha_inicio: str, fecha_fin: str):
    """Ventas de Punto de Venta entre fecha_inicio (incluida) y fecha_fin
    (excluida), en formato 'YYYY-MM-DD', agrupadas por sucursal y forma de
    cobro. Un documento cuenta como válido si FECHA_HORA_CANCELACION está
    vacío (nunca se canceló) — el campo ESTATUS NO sirve para esto: se
    confirmó con datos reales que documentos normales y ya cobrados
    tienen ESTATUS 'N' o 'P', nunca 'S'.
    cobro. (Nota: se probó ampliar esto para juntar también Cuentas por
    Cobrar, como hace el "Reporte de cobros" nativo de Microsip, pero no se
    encontró la tabla real donde esa forma de cobro vive para CxC — se
    revirtió a solo Punto de Venta, que sí es exacto. Si en el futuro se
    encuentra esa conexión, se puede volver a ampliar.) El artículo
    "ANTICIPO" se descuenta del total de cada sucursal (y se reporta
    aparte como "anticipo"/"total_anticipo") porque es un cobro
    adelantado, no una venta real — se identifica por NOMBRE del
    artículo, no por ID fijo, para que siga funcionando si cambia de
    empresa/base. Se usa un cursor separado para esta segunda consulta
    (reusar el mismo cursor para dos SELECT seguidos dejaba vacía la
    primera consulta con este driver de Firebird), y va envuelta en
    try/except: si llegara a fallar, no tumba el desglose principal de
    ventas, simplemente no se descuenta ningún anticipo ese rato. Si los
    nombres de tabla/columna no coinciden con esta empresa, el error de
    Firebird de la consulta principal se deja tal cual para poder
    ajustarlo rápido."""
    con = _conectar(config)
    cur = con.cursor()
    # LEFT JOIN (no INNER) porque hay documentos reales de Punto de Venta
    # que NO tienen ninguna fila en FORMAS_COBRO_DOCTOS (confirmado con un
    # caso real de la sucursal EVENTOS) — con INNER JOIN esas ventas
    # desaparecían por completo del total, sin ningún aviso.
    cur.execute("""
        SELECT COALESCE(s.NOMBRE, 'Sin sucursal'), fc.NOMBRE, fcd.IMPORTE, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS
        FROM DOCTOS_PV p
        LEFT JOIN FORMAS_COBRO_DOCTOS fcd ON fcd.DOCTO_ID = p.DOCTO_PV_ID AND fcd.NOM_TABLA_DOCTOS = 'DOCTOS_PV'
        LEFT JOIN FORMAS_COBRO fc ON fc.FORMA_COBRO_ID = fcd.FORMA_COBRO_ID
        LEFT JOIN SUCURSALES s ON s.SUCURSAL_ID = p.SUCURSAL_ID
        WHERE p.FECHA >= ? AND p.FECHA < ? AND p.FECHA_HORA_CANCELACION IS NULL
    """, (fecha_inicio, fecha_fin))
    filas = cur.fetchall()
    cur.close()

    filas_anticipo = []
    try:
        cur2 = con.cursor()
        cur2.execute("""
            SELECT COALESCE(s.NOMBRE, 'Sin sucursal'), SUM(d.PRECIO_TOTAL_NETO)
            FROM DOCTOS_PV p
            JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
            JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
            LEFT JOIN SUCURSALES s ON s.SUCURSAL_ID = p.SUCURSAL_ID
            WHERE p.FECHA >= ? AND p.FECHA < ? AND p.FECHA_HORA_CANCELACION IS NULL AND a.NOMBRE = 'ANTICIPO'
            GROUP BY 1
        """, (fecha_inicio, fecha_fin))
        filas_anticipo = cur2.fetchall()
        cur2.close()
    except Exception:
        filas_anticipo = []
    con.close()

    anticipos_por_sucursal = {}
    for sucursal, importe in filas_anticipo:
        sucursal = (sucursal or "Sin sucursal").strip()
        anticipos_por_sucursal[sucursal] = anticipos_por_sucursal.get(sucursal, 0.0) + float(importe or 0)

    por_sucursal = {}
    total_general = 0.0
    for sucursal, forma_cobro, importe, importe_neto, total_impuestos in filas:
        sucursal = (sucursal or "Sin sucursal").strip()
        if importe is not None:
            monto = float(importe)
            forma_cobro = (forma_cobro or "Sin especificar").strip()
        else:
            # Documento sin ninguna fila en FORMAS_COBRO_DOCTOS — se usa su
            # importe real (IMPORTE_NETO + TOTAL_IMPUESTOS, confirmado a
            # mano que coincide con el total que muestra Microsip) en vez
            # de perder la venta por completo.
            monto = float(importe_neto or 0) + float(total_impuestos or 0)
            forma_cobro = "Sin forma de cobro registrada"
        entrada = por_sucursal.setdefault(sucursal, {"sucursal": sucursal, "formas_cobro": {}, "total": 0.0, "anticipo": 0.0})
        entrada["formas_cobro"][forma_cobro] = entrada["formas_cobro"].get(forma_cobro, 0.0) + monto
        entrada["total"] += monto
        total_general += monto

    total_anticipo_general = 0.0
    for sucursal, anticipo in anticipos_por_sucursal.items():
        entrada = por_sucursal.get(sucursal)
        if entrada is None:
            # No hay ventas cobradas (forma de cobro) en esta sucursal ese
            # periodo — no se fabrica una fila solo con el anticipo, para
            # no mostrar un total negativo sin ventas reales detrás.
            continue
        entrada["anticipo"] = anticipo
        entrada["total"] = max(0.0, entrada["total"] - anticipo)
        total_anticipo_general += anticipo

    total_general = sum(e["total"] for e in por_sucursal.values())

    resultado = sorted(por_sucursal.values(), key=lambda r: -r["total"])
    return {"por_sucursal": resultado, "total_general": total_general, "total_anticipo": total_anticipo_general}


def obtener_bitacora_ventas_pv(config: dict, fecha_inicio: str, fecha_fin: str):
    """Primeras y últimas 10 ventas del día (con su hora y sucursal), más el
    rango de 12:00pm a 2:00pm — para revisar la actividad de Punto de Venta
    a lo largo del día. fecha_inicio/fecha_fin en formato 'YYYY-MM-DD'
    (el rango de UN día se arma como [fecha, fecha + 1 día))."""
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("""
        SELECT p.FOLIO, p.HORA, COALESCE(s.NOMBRE, 'Sin sucursal'), p.IMPORTE_NETO
        FROM DOCTOS_PV p
        LEFT JOIN SUCURSALES s ON s.SUCURSAL_ID = p.SUCURSAL_ID
        WHERE p.FECHA >= ? AND p.FECHA < ? AND p.ESTATUS = 'S'
        ORDER BY p.HORA
    """, (fecha_inicio, fecha_fin))
    filas = cur.fetchall()
    con.close()

    ventas = []
    for folio, hora, sucursal, importe in filas:
        ventas.append({
            "folio": folio,
            # Se convierte a texto "HH:MM:SS" para comparar y mostrar sin
            # depender del tipo exacto que regrese el driver de Firebird.
            "hora": str(hora)[:8] if hora is not None else None,
            "sucursal": (sucursal or "Sin sucursal").strip(),
            "total": float(importe or 0),
        })

    rango_comida = [v for v in ventas if v["hora"] and "12:00:00" <= v["hora"] < "14:00:00"]

    return {
        "total_ventas": len(ventas),
        "primeras": ventas[:10],
        "ultimas": ventas[-10:],
        "rango_12_14": rango_comida,
    }


# =============================================================================
# DASHBOARD: valor del inventario por sucursal (almacén) — usa la misma
# lógica de capas de costo (CAPAS_COSTOS) ya probada en el Checador de
# precio, pero agregada por almacén completo en vez de artículo por
# artículo. VALOR_TOTAL de una capa no agotada es literalmente el dinero
# que sigue invertido en esas piezas — sumarlo da el valor real del
# inventario a costo de compra.
# =============================================================================

def listar_clasificadores_articulos(config: dict):
    """Clasificadores que aplican a artículos (TIPO_OBJETO='A' en
    CLASIFICADORES_CAT) — ej. MARCA, PROVEEDOR — para el selector del
    filtro de las tarjetas de inventario. Esquema confirmado a mano con
    el Explorador Microsip: CLASIFICADORES_CAT (catálogo de tipos) →
    CLASIFICADORES_CAT_VALORES (valores posibles de cada tipo) →
    ELEMENTOS_CAT_CLASIF.ELEMENTO_ID = ARTICULOS.ARTICULO_ID (liga)."""
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("SELECT CLASIFICADOR_ID, NOMBRE FROM CLASIFICADORES_CAT WHERE TIPO_OBJETO = 'A' ORDER BY NOMBRE")
    filas = cur.fetchall()
    con.close()
    return [{"clasificador_id": cid, "nombre": (nombre or "").strip()} for cid, nombre in filas]


def listar_valores_clasificador(config: dict, clasificador_id: int):
    """Valores posibles de un clasificador (ej. para MARCA: 3M, PANORAMA,
    etc.) — para el selector múltiple del filtro."""
    con = _conectar(config)
    cur = con.cursor()
    cur.execute(
        "SELECT VALOR_CLASIF_ID, VALOR FROM CLASIFICADORES_CAT_VALORES WHERE CLASIFICADOR_ID = ? ORDER BY POSICION, VALOR",
        (clasificador_id,),
    )
    filas = cur.fetchall()
    con.close()
    return [{"valor_clasif_id": vid, "valor": (valor or "").strip()} for vid, valor in filas]


def _articulos_con_clasificador(cur, valores_clasif_ids):
    """Regresa el set de ARTICULO_ID que tienen CUALQUIERA de esos valores
    de clasificador (ej. Marca=3M O Marca=Panorama), vía
    ELEMENTOS_CAT_CLASIF.ELEMENTO_ID (= ARTICULO_ID para clasificadores de
    artículos). None si no se pidió filtrar."""
    if not valores_clasif_ids:
        return None
    placeholders = ",".join("?" for _ in valores_clasif_ids)
    cur.execute(
        f"SELECT DISTINCT ELEMENTO_ID FROM ELEMENTOS_CAT_CLASIF WHERE VALOR_CLASIF_ID IN ({placeholders})",
        tuple(valores_clasif_ids),
    )
    return {fila[0] for fila in cur.fetchall()}


def _columnas_tabla(cur, tabla):
    cur.execute("SELECT TRIM(RDB$FIELD_NAME) FROM RDB$RELATION_FIELDS WHERE RDB$RELATION_NAME = ?", (tabla,))
    return {r[0] for r in cur.fetchall()}


def articulos_sin_clasificador(config: dict, palabras=("MARCA", "PROVEEDOR")):
    """Artículos a los que les falta alguno de los clasificadores cuyo
    nombre lleva MARCA o PROVEEDOR (ej. "MARCA", "PROVEEDOR" o uno solo
    "MARCA - PROVEEDOR"). Regresa los clasificadores revisados y, por
    artículo, el valor que tiene en cada uno ('' si no tiene), su clave,
    línea, estatus y existencia total."""
    con = _conectar(config)
    cur = con.cursor()
    try:
        cur.execute("SELECT CLASIFICADOR_ID, NOMBRE FROM CLASIFICADORES_CAT WHERE TIPO_OBJETO = 'A' ORDER BY NOMBRE")
        todos = [(cid, (nom or "").strip()) for cid, nom in cur.fetchall()]
        clasif = [(cid, nom) for cid, nom in todos if any(p in nom.upper() for p in palabras)]
        if not clasif:
            raise ValueError("No hay clasificadores de artículos con MARCA o PROVEEDOR en el nombre. Los que hay: "
                             + (", ".join(n for _, n in todos) or "ninguno"))
        ids = [cid for cid, _ in clasif]
        ph = ",".join("?" for _ in ids)
        # valor que tiene cada artículo en cada clasificador revisado
        cur.execute(f"""
            SELECT e.ELEMENTO_ID, v.CLASIFICADOR_ID, v.VALOR
            FROM ELEMENTOS_CAT_CLASIF e
            JOIN CLASIFICADORES_CAT_VALORES v ON v.VALOR_CLASIF_ID = e.VALOR_CLASIF_ID
            WHERE v.CLASIFICADOR_ID IN ({ph})
        """, tuple(ids))
        valores = {}
        for aid, cid, valor in cur.fetchall():
            valores.setdefault(aid, {})[cid] = (valor or "").strip()

        cols = _columnas_tabla(cur, "ARTICULOS")
        con_linea = "LINEA_ARTICULO_ID" in cols and _columnas_tabla(cur, "LINEAS_ARTICULOS")
        if con_linea:
            cur.execute("""SELECT a.ARTICULO_ID, a.NOMBRE, a.ESTATUS, l.NOMBRE FROM ARTICULOS a
                           LEFT JOIN LINEAS_ARTICULOS l ON l.LINEA_ARTICULO_ID = a.LINEA_ARTICULO_ID""")
            articulos = cur.fetchall()
        else:
            cur.execute("SELECT ARTICULO_ID, NOMBRE, ESTATUS FROM ARTICULOS")
            articulos = [tuple(r) + (None,) for r in cur.fetchall()]

        claves = {}
        cur.execute("SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS ORDER BY CLAVE_ARTICULO_ID")
        for aid, clave in cur.fetchall():
            if aid not in claves and clave:
                claves[aid] = clave.strip()

        existencias = {}
        if _columnas_tabla(cur, "CAPAS_COSTOS"):
            for _a, aid, ex, _v in existencias_reales(cur, con_valor=False):
                existencias[aid] = existencias.get(aid, 0.0) + ex
    finally:
        con.close()

    estatus_txt = {"A": "Activo", "B": "Baja", "S": "Suspendido", "C": "Cancelado"}
    resultado = []
    for aid, nombre, estatus, linea in articulos:
        tiene = valores.get(aid, {})
        faltan = [nom for cid, nom in clasif if not tiene.get(cid)]
        if not faltan:
            continue
        resultado.append({
            "articulo_id": aid,
            "clave": claves.get(aid, ""),
            "nombre": (nombre or "").strip(),
            "linea": (linea or "").strip(),
            "estatus": estatus_txt.get((estatus or "").strip(), (estatus or "").strip()),
            "existencia": existencias.get(aid, 0.0),
            "valores": {nom: tiene.get(cid, "") for cid, nom in clasif},
            "faltan": faltan,
        })
    resultado.sort(key=lambda r: (r["estatus"] != "Activo", r["nombre"]))
    return {"clasificadores": [nom for _, nom in clasif], "articulos": resultado}


def _columnas_ordenadas(cur, tabla):
    cur.execute("SELECT TRIM(RDB$FIELD_NAME) FROM RDB$RELATION_FIELDS WHERE RDB$RELATION_NAME = ? ORDER BY RDB$FIELD_POSITION", (tabla,))
    return [r[0] for r in cur.fetchall()]


def _valor_excel(v):
    """Valor de Firebird -> algo que se pueda mandar en JSON / Excel."""
    import datetime as _dt
    import decimal as _dec
    if v is None:
        return ""
    if isinstance(v, (_dt.datetime, _dt.date)):
        return v.strftime("%Y-%m-%d") if not isinstance(v, _dt.datetime) else v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, _dt.time):
        return v.strftime("%H:%M")
    if isinstance(v, _dec.Decimal):
        return float(v)
    if isinstance(v, (bytes, bytearray)):
        return ""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, (int, float)):
        return v
    try:
        return str(v.read() if hasattr(v, "read") else v).strip()
    except Exception:
        return ""


def _etiqueta(col):
    return col.replace("_", " ").capitalize()


def clientes_para_excel(config: dict):
    """TODOS los clientes de Microsip con todos sus datos (tabla CLIENTES
    completa + su dirección principal de DIRS_CLIENTES + clave), su última
    compra (Facturas/Remisiones de Ventas y Punto de Venta, sin cancelados)
    y el estado / municipio de donde es: primero por su dirección (estado,
    ciudad, código postal, población) y si no tiene, por la lada de su
    teléfono (ver ubicacion_mx.py)."""
    import datetime as _dt
    import ubicacion_mx

    con = _conectar(config)
    cur = con.cursor()
    try:
        def existe(tabla, *cols):
            c = set(_columnas_ordenadas(cur, tabla))
            return bool(c) and all(x in c for x in cols)

        def catalogo(tabla, id_col, nom_col="NOMBRE"):
            if not existe(tabla, id_col, nom_col):
                return {}
            cur.execute(f"SELECT {id_col}, {nom_col} FROM {tabla}")
            return {i: (n or "").strip() for i, n in cur.fetchall()}

        cols_cli = _columnas_ordenadas(cur, "CLIENTES")
        cur.execute("SELECT * FROM CLIENTES ORDER BY NOMBRE")
        clientes = [dict(zip(cols_cli, fila)) for fila in cur.fetchall()]

        # Columnas *_ID de CLIENTES que se pueden mostrar con su nombre.
        catalogos_cli = {
            "VENDEDOR_ID": ("Vendedor", catalogo("VENDEDORES", "VENDEDOR_ID")),
            "COBRADOR_ID": ("Cobrador", catalogo("COBRADORES", "COBRADOR_ID")),
            "ZONA_CLIENTE_ID": ("Zona", catalogo("ZONAS_CLIENTES", "ZONA_CLIENTE_ID")),
            "TIPO_CLIENTE_ID": ("Tipo de cliente", catalogo("TIPOS_CLIENTES", "TIPO_CLIENTE_ID")),
            "COND_PAGO_ID": ("Condición de pago", catalogo("CONDICIONES_PAGO", "COND_PAGO_ID")),
            "MONEDA_ID": ("Moneda", catalogo("MONEDAS", "MONEDA_ID")),
            "CUENTA_CXC_ID": ("Cuenta CxC", {}),
        }

        claves = {}
        if existe("CLAVES_CLIENTES", "CLIENTE_ID", "CLAVE_CLIENTE"):
            cur.execute("SELECT CLIENTE_ID, CLAVE_CLIENTE FROM CLAVES_CLIENTES")
            for cid, clave in cur.fetchall():
                if cid not in claves and clave:
                    claves[cid] = clave.strip()

        cols_dir = _columnas_ordenadas(cur, "DIRS_CLIENTES")
        dirs = {}
        if cols_dir:
            orden = " ORDER BY ES_DIR_PPAL" if "ES_DIR_PPAL" in cols_dir else ""
            cur.execute(f"SELECT * FROM DIRS_CLIENTES{orden}")
            for fila in cur.fetchall():
                d = dict(zip(cols_dir, fila))
                actual = dirs.get(d.get("CLIENTE_ID"))
                # la principal (ES_DIR_PPAL = 'S') gana; si no hay, la primera
                if actual is None or (str(d.get("ES_DIR_PPAL") or "").strip() == "S"):
                    dirs[d.get("CLIENTE_ID")] = d
        ciudades = catalogo("CIUDADES", "CIUDAD_ID")
        estados = catalogo("ESTADOS", "ESTADO_ID")
        paises = catalogo("PAISES", "PAIS_ID")

        # Última compra: Facturas y Remisiones (Ventas) y Punto de Venta.
        hace_un_anio = (_dt.date.today() - _dt.timedelta(days=365)).isoformat()
        compras = {}

        def juntar(sql, params, origen):
            try:
                cur.execute(sql, params)
            except Exception:
                return
            for cid, ultima, n, monto in cur.fetchall():
                if cid is None:
                    continue
                c = compras.setdefault(cid, {"ultima": None, "origen": "", "docs": 0, "monto": 0.0})
                c["docs"] += int(n or 0)
                c["monto"] += float(monto or 0)
                if ultima and (c["ultima"] is None or ultima > c["ultima"]):
                    c["ultima"], c["origen"] = ultima, origen

        if existe("DOCTOS_VE", "CLIENTE_ID", "FECHA", "TIPO_DOCTO"):
            cancel = " AND FECHA_HORA_CANCELACION IS NULL" if existe("DOCTOS_VE", "FECHA_HORA_CANCELACION") else " AND ESTATUS <> 'C'"
            monto = "IMPORTE_NETO" if existe("DOCTOS_VE", "IMPORTE_NETO") else "0"
            juntar(f"""SELECT CLIENTE_ID, MAX(FECHA), COUNT(*), SUM(CASE WHEN FECHA >= ? THEN {monto} ELSE 0 END)
                       FROM DOCTOS_VE WHERE TIPO_DOCTO IN ('F', 'R'){cancel} GROUP BY CLIENTE_ID""",
                   (hace_un_anio,), "Ventas (factura/remisión)")
        if existe("DOCTOS_PV", "CLIENTE_ID", "FECHA"):
            cancel = " AND FECHA_HORA_CANCELACION IS NULL" if existe("DOCTOS_PV", "FECHA_HORA_CANCELACION") else ""
            tipo = " AND TIPO_DOCTO <> 'D'" if existe("DOCTOS_PV", "TIPO_DOCTO") else ""
            monto = "IMPORTE_NETO" if existe("DOCTOS_PV", "IMPORTE_NETO") else "0"
            juntar(f"""SELECT CLIENTE_ID, MAX(FECHA), COUNT(*), SUM(CASE WHEN FECHA >= ? THEN {monto} ELSE 0 END)
                       FROM DOCTOS_PV WHERE 1 = 1{cancel}{tipo} GROUP BY CLIENTE_ID""",
                   (hace_un_anio,), "Punto de venta")
    finally:
        con.close()

    estatus_txt = {"A": "Activo", "B": "Baja", "S": "Suspendido", "V": "Vetado", "C": "Cancelado"}
    hoy = _dt.date.today()
    ya_mostradas = {"CLIENTE_ID", "NOMBRE", "ESTATUS", "CONTACTO1"}
    dir_principales = [
        ("Calle", "CALLE"), ("Nombre calle", "NOMBRE_CALLE"), ("Num. exterior", "NUM_EXTERIOR"),
        ("Num. interior", "NUM_INTERIOR"), ("Colonia", "COLONIA"), ("Población", "POBLACION"),
        ("Código postal", "CODIGO_POSTAL"), ("Referencia", "REFERENCIA"),
    ]
    resultado = []
    for c in clientes:
        cid = c.get("CLIENTE_ID")
        d = dirs.get(cid, {})
        tel1 = _valor_excel(d.get("TELEFONO1"))
        tel2 = _valor_excel(d.get("TELEFONO2"))
        ciudad = ciudades.get(d.get("CIUDAD_ID"), "")
        estado_ms = estados.get(d.get("ESTADO_ID"), "")
        cp = _valor_excel(d.get("CODIGO_POSTAL"))
        poblacion = _valor_excel(d.get("POBLACION"))
        est, mun, fuente = ubicacion_mx.ubicar(estado_ms, ciudad, cp, poblacion, [t for t in (tel1, tel2) if t])

        f = {
            "Clave": claves.get(cid, ""),
            "Cliente": _valor_excel(c.get("NOMBRE")),
            "Estatus": estatus_txt.get(str(c.get("ESTATUS") or "").strip(), _valor_excel(c.get("ESTATUS"))),
            "ESTADO": est,
            "MUNICIPIO": mun,
            "Ubicación tomada de": fuente,
        }
        co = compras.get(cid)
        ultima = co["ultima"] if co else None
        if isinstance(ultima, _dt.datetime):
            ultima = ultima.date()
        f["Última compra"] = ultima.isoformat() if ultima else ""
        f["Días sin comprar"] = (hoy - ultima).days if ultima else ""
        f["Última compra en"] = co["origen"] if co else ""
        f["Compras últimos 12 meses ($)"] = round(co["monto"], 2) if co else 0
        f["Documentos de venta (total)"] = co["docs"] if co else 0

        f["Contacto"] = _valor_excel(c.get("CONTACTO1")) or _valor_excel(d.get("CONTACTO"))
        f["Teléfono 1"] = tel1
        f["Teléfono 2"] = tel2
        f["Email"] = _valor_excel(d.get("EMAIL"))
        f["RFC"] = _valor_excel(d.get("RFC_CURP"))
        for etq, col in dir_principales:
            if col in cols_dir:
                f[etq] = _valor_excel(d.get(col))
        f["Ciudad (Microsip)"] = ciudad
        f["Estado (Microsip)"] = estado_ms
        f["País"] = paises.get(d.get("PAIS_ID"), "")

        # El resto de columnas de CLIENTES, tal cual (los *_ID con su nombre).
        for col in cols_cli:
            if col in ya_mostradas:
                continue
            if col in catalogos_cli:
                etq, cat = catalogos_cli[col]
                v = c.get(col)
                f[etq] = cat.get(v, "") if cat else _valor_excel(v)
                continue
            f[_etiqueta(col)] = _valor_excel(c.get(col))
        # ...y el resto de la dirección principal
        usadas_dir = {"CLIENTE_ID", "DIR_CLI_ID", "TELEFONO1", "TELEFONO2", "EMAIL", "RFC_CURP", "CIUDAD_ID",
                      "ESTADO_ID", "PAIS_ID", "CONTACTO"} | {col for _, col in dir_principales}
        for col in cols_dir:
            if col not in usadas_dir:
                f["Dir. " + _etiqueta(col).lower()] = _valor_excel(d.get(col))
        resultado.append(f)
    return resultado


def obtener_valor_inventario_por_almacen(config: dict, valores_clasif_ids: list = None):
    """Valor total del inventario (a costo de compra) por sucursal/almacén,
    y los 50 artículos que más valor representan en cada uno.
    valores_clasif_ids (opcional) filtra solo a los artículos que tengan
    CUALQUIERA de esos valores de clasificador (ej. Marca=3M o Marca=Panorama)."""
    con = _conectar(config)
    cur = con.cursor()

    articulos_permitidos = _articulos_con_clasificador(cur, valores_clasif_ids)

    filas_articulos = existencias_reales(cur)   # existencia de Microsip × costo promedio de capas
    if articulos_permitidos is not None:
        filas_articulos = [f for f in filas_articulos if f[1] in articulos_permitidos]

    totales = {}
    for almacen_id, articulo_id, existencia, valor in filas_articulos:
        t = totales.setdefault(almacen_id, {"almacen_id": almacen_id, "sucursal": None, "valor_total": 0.0, "unidades_totales": 0.0})
        t["valor_total"] += float(valor or 0)
        t["unidades_totales"] += max(float(existencia or 0), 0.0)   # un negativo no resta piezas

    if totales:
        placeholders_a = ",".join("?" for _ in totales)
        cur.execute(f"SELECT ALMACEN_ID, NOMBRE FROM ALMACENES WHERE ALMACEN_ID IN ({placeholders_a})", tuple(totales.keys()))
        nombres_almacen_totales = {aid: (nombre or "Sin nombre").strip() for aid, nombre in cur.fetchall()}
        for almacen_id, t in totales.items():
            t["sucursal"] = nombres_almacen_totales.get(almacen_id, "Sin nombre")

    articulo_ids = sorted({r[1] for r in filas_articulos})
    nombres, claves = {}, {}
    LOTE = 400
    for i in range(0, len(articulo_ids), LOTE):
        lote = articulo_ids[i:i + LOTE]
        placeholders = ",".join("?" for _ in lote)
        cur.execute(f"SELECT ARTICULO_ID, NOMBRE FROM ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, nombre in cur.fetchall():
            nombres[aid] = (nombre or "").strip()
        cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, clave in cur.fetchall():
            if aid not in claves and clave:
                claves[aid] = clave

    por_almacen_articulos = {}
    for almacen_id, articulo_id, existencia, valor in filas_articulos:
        existencia = float(existencia or 0)
        valor = float(valor or 0)
        if existencia <= 0:
            continue
        por_almacen_articulos.setdefault(almacen_id, []).append({
            "articulo_id": articulo_id,
            "nombre": nombres.get(articulo_id, "(sin nombre)"),
            "clave": claves.get(articulo_id),
            "cantidad": existencia,
            "costo_unitario": valor / existencia if existencia else 0,
            "valor_total": valor,
        })

    con.close()

    for almacen_id in por_almacen_articulos:
        por_almacen_articulos[almacen_id].sort(key=lambda a: -a["valor_total"])
        por_almacen_articulos[almacen_id] = por_almacen_articulos[almacen_id][:50]

    resultado = []
    for almacen_id, datos in sorted(totales.items(), key=lambda kv: -kv[1]["valor_total"]):
        datos = dict(datos)
        datos["top_articulos"] = por_almacen_articulos.get(almacen_id, [])
        resultado.append(datos)

    total_general = sum(d["valor_total"] for d in resultado)
    return {"por_sucursal": resultado, "total_general": total_general}


def obtener_articulos_sin_movimiento_por_almacen(config: dict, fecha_inicio: str = None, fecha_fin: str = None,
                                                  filtro_stock: str = "con_stock", valores_clasif_ids: list = None,
                                                  consolidado: bool = False):
    """Artículos que JAMÁS han tenido movimiento de venta, en ninguna
    sucursal, en todo el historial de Microsip — "movimiento" cuenta tanto
    lo vendido por Punto de Venta (DOCTOS_PV) como Facturas y Remisiones
    del módulo de Ventas (DOCTOS_VE, TIPO_DOCTO 'F'/'R' — confirmado a
    mano con folios reales), NO Pedidos ni Cotizaciones (esos no son una
    venta consumada todavía). filtro_stock decide cuáles:
    "con_stock" (default) = solo existencia > 0 (mercancía parada);
    "sin_stock" = solo los que ya están en 0 o negativo; "negativos" = solo
    los que están en negativo estricto (< 0, ni siquiera cuenta el 0);
    "todos" = todos, sin filtrar por existencia. valores_clasif_ids
    (opcional) filtra solo a los artículos que tengan CUALQUIERA de esos
    valores de clasificador. consolidado=True junta TODOS los almacenes en
    un solo grupo (sumando cantidad/valor por artículo entre almacenes) en
    vez de reportar cada almacén por separado — para ver un solo listado
    consolidado de la empresa completa. Con consolidado=True, filtro_stock
    se evalúa sobre la EXISTENCIA TOTAL sumada entre todos los almacenes,
    NO por almacén individual — así un artículo cae en una sola categoría
    (con_stock/sin_stock/negativos), nunca en dos a la vez. BUG real
    corregido: antes se filtraba por almacén y LUEGO se agrupaba, así que
    un artículo con existencia positiva en una sucursal y en 0 en otra
    aparecía completo en "con stock" Y completo en "en 0" al mismo tiempo
    (confirmado con datos reales: "con stock" + "en 0" sumaba 2,640
    artículos contra 1,617 de "todos" — un traslape de más de 1,000
    artículos contados doble). Valuados a PRECIO DE VENTA
    (PRECIOS_ARTICULOS x 1.16 IVA — mismo precio de lista que usa el
    Checador de precio), no a costo. Si se dan fecha_inicio/fecha_fin
    ('YYYY-MM-DD', fecha_fin excluida), solo se incluyen artículos que
    tuvieron una ENTRADA de inventario (DOCTOS_IN/DOCTOS_IN_DET, cruzado
    con CONCEPTOS_IN.NATURALEZA='E' — compras, recepción de mercancía,
    etc., nunca salidas) en ese rango; sin fechas se muestran todos, sin
    importar cuándo entraron. Se devuelven TODOS los artículos (no solo
    un top 50) — el frontend pagina de 50 en 50. Ordenados por precio
    unitario, de mayor a menor (el frontend permite reordenar)."""
    con = _conectar(config)
    cur = con.cursor()

    articulos_permitidos = _articulos_con_clasificador(cur, valores_clasif_ids)

    cur.execute("""
        SELECT DISTINCT d.ARTICULO_ID
        FROM DOCTOS_PV_DET d
        JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = d.DOCTO_PV_ID
        WHERE p.FECHA_HORA_CANCELACION IS NULL
    """)
    vendidos_alguna_vez = {fila[0] for fila in cur.fetchall()}

    # También cuentan como "movimiento" las Facturas (TIPO_DOCTO='F') y
    # Remisiones (TIPO_DOCTO='R') del módulo de Ventas — confirmado a mano
    # con folios reales (FVC000622 -> 'F', MKR000053 -> 'R') — no solo lo
    # vendido por Punto de Venta.
    cur.execute("""
        SELECT DISTINCT d.ARTICULO_ID
        FROM DOCTOS_VE_DET d
        JOIN DOCTOS_VE p ON p.DOCTO_VE_ID = d.DOCTO_VE_ID
        WHERE p.TIPO_DOCTO IN ('F', 'R') AND p.FECHA_HORA_CANCELACION IS NULL
    """)
    vendidos_alguna_vez.update(fila[0] for fila in cur.fetchall())

    entradas_permitidas = None
    if fecha_inicio and fecha_fin:
        cur.execute("""
            SELECT DISTINCT d.ALMACEN_ID, d.ARTICULO_ID
            FROM DOCTOS_IN_DET d
            JOIN DOCTOS_IN p ON p.DOCTO_IN_ID = d.DOCTO_IN_ID
            JOIN CONCEPTOS_IN c ON c.CONCEPTO_IN_ID = d.CONCEPTO_IN_ID
            WHERE c.NATURALEZA = 'E' AND p.CANCELADO = 'N' AND d.CANCELADO = 'N'
              AND p.FECHA >= ? AND p.FECHA < ?
        """, (fecha_inicio, fecha_fin))
        entradas_permitidas = {(almacen_id, articulo_id) for almacen_id, articulo_id in cur.fetchall()}

    # Existencia ACTIVA ahora mismo (mismo criterio de siempre para "con
    # stock" — CAPA_AGOTADA='N', rápido).
    existencia_activa = {}
    for almacen_id, articulo_id, existencia, _v in existencias_reales(cur, con_valor=False):
        existencia_activa[(almacen_id, articulo_id)] = existencia

    candidatos = set(existencia_activa.keys())
    if filtro_stock in ("sin_stock", "todos", "negativos"):
        # Microsip no deja un registro con existencia=0 en CAPAS_COSTOS
        # cuando un artículo se agota del todo (el lote agotado desaparece
        # de esta tabla, no se queda ahí con 0) — así que para detectar
        # "está en 0" hay que cruzar con DOCTOS_IN: cualquier artículo que
        # ALGUNA VEZ tuvo una entrada de mercancía a ese almacén, y que ya
        # no aparece con existencia activa arriba, está en 0 ahora mismo.
        cur.execute("""
            SELECT DISTINCT d.ALMACEN_ID, d.ARTICULO_ID
            FROM DOCTOS_IN_DET d
            JOIN DOCTOS_IN p ON p.DOCTO_IN_ID = d.DOCTO_IN_ID
            JOIN CONCEPTOS_IN c ON c.CONCEPTO_IN_ID = d.CONCEPTO_IN_ID
            WHERE c.NATURALEZA = 'E' AND p.CANCELADO = 'N' AND d.CANCELADO = 'N'
        """)
        candidatos.update((almacen_id, articulo_id) for almacen_id, articulo_id in cur.fetchall())

    filas_articulos = [
        (almacen_id, articulo_id, existencia_activa.get((almacen_id, articulo_id), 0.0))
        for almacen_id, articulo_id in candidatos
        if articulo_id not in vendidos_alguna_vez
        and (entradas_permitidas is None or (almacen_id, articulo_id) in entradas_permitidas)
        and (articulos_permitidos is None or articulo_id in articulos_permitidos)
    ]

    cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES")
    nombres_almacen = {aid: (nombre or "Sin nombre").strip() for aid, nombre in cur.fetchall()}

    articulo_ids = sorted({fila[1] for fila in filas_articulos})
    nombres, claves, precios = {}, {}, {}
    LOTE = 400
    for i in range(0, len(articulo_ids), LOTE):
        lote = articulo_ids[i:i + LOTE]
        placeholders = ",".join("?" for _ in lote)
        cur.execute(f"SELECT ARTICULO_ID, NOMBRE FROM ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, nombre in cur.fetchall():
            nombres[aid] = (nombre or "").strip()
        cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, clave in cur.fetchall():
            if aid not in claves and clave:
                claves[aid] = clave
        # Precio de lista: PRECIOS_ARTICULOS guarda el precio SIN
        # impuesto, igual que en el Checador de precio se le agrega 16%
        # de IVA.
        cur.execute(f"SELECT ARTICULO_ID, PRECIO FROM PRECIOS_ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, precio in cur.fetchall():
            if aid not in precios and precio is not None:
                precios[aid] = round(float(precio) * 1.16, 2)

    con.close()

    por_almacen = {}
    if consolidado:
        # Primero se suma la existencia TOTAL de cada artículo entre todos
        # los almacenes candidatos — el filtro de stock se aplica DESPUÉS,
        # sobre ese total, no por almacén (ver nota de BUG en el docstring).
        existencia_total_por_articulo = {}
        for almacen_id, articulo_id, existencia in filas_articulos:
            existencia_total_por_articulo[articulo_id] = existencia_total_por_articulo.get(articulo_id, 0.0) + float(existencia or 0)

        entrada = {
            "almacen_id": None,
            "sucursal": "Todos los almacenes (consolidado)",
            "valor_total": 0.0,
            "cantidad_articulos": 0,
            "articulos": [],
        }
        for articulo_id, existencia_total in existencia_total_por_articulo.items():
            if filtro_stock == "con_stock" and existencia_total <= 0:
                continue
            if filtro_stock == "sin_stock" and existencia_total > 0:
                continue
            if filtro_stock == "negativos" and existencia_total >= 0:
                continue
            # filtro_stock == "todos" -> no se filtra por existencia
            precio_unitario = precios.get(articulo_id)
            if precio_unitario is None:
                continue  # sin precio de lista capturado en Microsip, no se puede valuar
            valor = round(precio_unitario * existencia_total, 2)
            entrada["articulos"].append({
                "articulo_id": articulo_id,
                "nombre": nombres.get(articulo_id, "(sin nombre)"),
                "clave": claves.get(articulo_id),
                "cantidad": existencia_total,
                "precio_unitario": precio_unitario,
                "valor_total": valor,
            })
            entrada["cantidad_articulos"] += 1
            entrada["valor_total"] += valor
        if entrada["cantidad_articulos"]:
            por_almacen["__consolidado__"] = entrada
    else:
        for almacen_id, articulo_id, existencia in filas_articulos:
            existencia = float(existencia or 0)
            if filtro_stock == "con_stock" and existencia <= 0:
                continue
            if filtro_stock == "sin_stock" and existencia > 0:
                continue
            if filtro_stock == "negativos" and existencia >= 0:
                continue
            # filtro_stock == "todos" -> no se filtra por existencia
            precio_unitario = precios.get(articulo_id)
            if precio_unitario is None:
                continue  # sin precio de lista capturado en Microsip, no se puede valuar
            valor = precio_unitario * existencia
            entrada = por_almacen.setdefault(almacen_id, {
                "almacen_id": almacen_id,
                "sucursal": nombres_almacen.get(almacen_id, "Sin nombre"),
                "valor_total": 0.0,
                "cantidad_articulos": 0,
                "articulos": [],
            })
            entrada["valor_total"] += valor
            entrada["cantidad_articulos"] += 1
            entrada["articulos"].append({
                "articulo_id": articulo_id,
                "nombre": nombres.get(articulo_id, "(sin nombre)"),
                "clave": claves.get(articulo_id),
                "cantidad": existencia,
                "precio_unitario": precio_unitario,
                "valor_total": valor,
            })

    for datos in por_almacen.values():
        for a in datos["articulos"]:
            a["valor_total"] = round(a["valor_total"], 2)
        datos["valor_total"] = round(datos["valor_total"], 2)
        datos["articulos"].sort(key=lambda a: -a["precio_unitario"])

    resultado = sorted(por_almacen.values(), key=lambda d: -d["valor_total"])
    total_general = sum(d["valor_total"] for d in resultado)
    return {"por_sucursal": resultado, "total_general": total_general}


def obtener_valor_inventario_precio_venta_por_almacen(config: dict, valores_clasif_ids: list = None):
    """Igual que obtener_valor_inventario_por_almacen, pero valuando cada
    artículo a su PRECIO DE VENTA (PRECIOS_ARTICULOS x 1.16 IVA — mismo
    precio de lista que usa el Checador de precio) en vez del costo de
    compra. Sirve para saber cuánto valdría el inventario si se vendiera
    todo a precio de lista. valores_clasif_ids (opcional) filtra solo a
    los artículos que tengan CUALQUIERA de esos valores de clasificador."""
    con = _conectar(config)
    cur = con.cursor()

    articulos_permitidos = _articulos_con_clasificador(cur, valores_clasif_ids)

    filas_existencia = [(a, art, e) for a, art, e, _v in existencias_reales(cur, con_valor=False)]
    if articulos_permitidos is not None:
        filas_existencia = [f for f in filas_existencia if f[1] in articulos_permitidos]

    cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES")
    nombres_almacen = {aid: (nombre or "Sin nombre").strip() for aid, nombre in cur.fetchall()}

    articulo_ids = sorted({fila[1] for fila in filas_existencia})
    nombres, claves, precios = {}, {}, {}
    LOTE = 400
    for i in range(0, len(articulo_ids), LOTE):
        lote = articulo_ids[i:i + LOTE]
        placeholders = ",".join("?" for _ in lote)
        cur.execute(f"SELECT ARTICULO_ID, NOMBRE FROM ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, nombre in cur.fetchall():
            nombres[aid] = (nombre or "").strip()
        cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, clave in cur.fetchall():
            if aid not in claves and clave:
                claves[aid] = clave
        # Precio de lista: PRECIOS_ARTICULOS guarda el precio SIN
        # impuesto, igual que en el Checador de precio se le agrega 16% de
        # IVA. Si un artículo tuviera más de un precio capturado, se usa
        # el primero que aparezca (mismo criterio de "FIRST 1" que usa el
        # Checador).
        cur.execute(f"SELECT ARTICULO_ID, PRECIO FROM PRECIOS_ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, precio in cur.fetchall():
            if aid not in precios and precio is not None:
                precios[aid] = round(float(precio) * 1.16, 2)

    con.close()

    por_almacen_totales = {}
    por_almacen_articulos = {}
    for almacen_id, articulo_id, existencia in filas_existencia:
        existencia = float(existencia or 0)
        if existencia <= 0:
            continue
        precio_unitario = precios.get(articulo_id)
        if precio_unitario is None:
            continue  # sin precio de lista capturado en Microsip, no se puede valuar
        valor_total = precio_unitario * existencia

        totales = por_almacen_totales.setdefault(almacen_id, {
            "almacen_id": almacen_id,
            "sucursal": nombres_almacen.get(almacen_id, "Sin nombre"),
            "valor_total": 0.0,
            "unidades_totales": 0.0,
        })
        totales["valor_total"] += valor_total
        totales["unidades_totales"] += existencia

        por_almacen_articulos.setdefault(almacen_id, []).append({
            "articulo_id": articulo_id,
            "nombre": nombres.get(articulo_id, "(sin nombre)"),
            "clave": claves.get(articulo_id),
            "cantidad": existencia,
            "precio_unitario": precio_unitario,
            "valor_total": valor_total,
        })

    for almacen_id in por_almacen_articulos:
        por_almacen_articulos[almacen_id].sort(key=lambda a: -a["valor_total"])
        por_almacen_articulos[almacen_id] = por_almacen_articulos[almacen_id][:50]

    resultado = []
    for almacen_id, datos in sorted(por_almacen_totales.items(), key=lambda kv: -kv[1]["valor_total"]):
        datos = dict(datos)
        datos["top_articulos"] = por_almacen_articulos.get(almacen_id, [])
        resultado.append(datos)

    total_general = sum(d["valor_total"] for d in resultado)
    return {"por_sucursal": resultado, "total_general": total_general}


# =============================================================================
# DASHBOARD: descuentos otorgados en Punto de Venta — usa DOCTOS_PV_DET
# (DSCTO_ART + DSCTO_EXTRA, confirmados con datos reales como los campos que
# sí traen el descuento en PESOS; PCTJE_DSCTO se confirmó vacío/0 siempre en
# este Microsip) por sucursal y con el cliente de cada ticket.
# =============================================================================

def obtener_descuentos_pv(config: dict, fecha_inicio: str, fecha_fin: str):
    """Descuentos otorgados en Punto de Venta entre fecha_inicio (incluida) y fecha_fin (excluida).

    Cuenta solo las VENTAS de mostrador (DOCTOS_PV.TIPO_DOCTO = 'V') que no se cancelaron
    (FECHA_HORA_CANCELACION IS NULL). Antes se filtraba con ESTATUS = 'S', que en Microsip solo
    cumplen las órdenes (tipo 'O') de 13 Sur, Dentigo y 33 Pte: dejaba fuera Corporativo,
    Laboratorio, CEDIS y Eventos, y no eran las ventas. Las facturas de PV (tipo 'F') no se suman
    porque todas vienen de tickets que ya están contados (DOCTOS_PV_LIGAS).

    Regresa por sucursal: total vendido, descuento, top 50 descuentos y descuento por vendedor;
    y "detalle" con todas las líneas con descuento (para el Excel)."""
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("""
        SELECT p.SUCURSAL_ID, COALESCE(s.NOMBRE, 'Sin sucursal'), SUM(d.DSCTO_ART + d.DSCTO_EXTRA), SUM(d.PRECIO_TOTAL_NETO)
        FROM DOCTOS_PV_DET d
        JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = d.DOCTO_PV_ID
        LEFT JOIN SUCURSALES s ON s.SUCURSAL_ID = p.SUCURSAL_ID
        WHERE p.FECHA >= ? AND p.FECHA < ? AND p.TIPO_DOCTO = 'V' AND p.FECHA_HORA_CANCELACION IS NULL
        GROUP BY p.SUCURSAL_ID, s.NOMBRE
    """, (fecha_inicio, fecha_fin))
    totales = {}
    for sucursal_id, nombre, descuento, venta_total in cur.fetchall():
        totales[sucursal_id] = {
            "sucursal_id": sucursal_id,
            "sucursal": (nombre or "Sin sucursal").strip(),
            "descuento_total": float(descuento or 0),
            "venta_total": float(venta_total or 0),
        }
    cur.close()

    cur = con.cursor()
    cur.execute("""
        SELECT p.SUCURSAL_ID, COALESCE(c.NOMBRE, 'Público en general'),
               p.FOLIO, p.FECHA, p.HORA, (d.DSCTO_ART + d.DSCTO_EXTRA), d.PRECIO_TOTAL_NETO, p.DSCTO_PCTJE,
               COALESCE(v.NOMBRE, vp.NOMBRE, ''), p.USUARIO_CREADOR, a.NOMBRE, d.CLAVE_ARTICULO, d.UNIDADES, d.PRECIO_UNITARIO, d.PCTJE_DSCTO
        FROM DOCTOS_PV_DET d
        JOIN DOCTOS_PV p ON p.DOCTO_PV_ID = d.DOCTO_PV_ID
        LEFT JOIN CLIENTES c ON c.CLIENTE_ID = p.CLIENTE_ID
        LEFT JOIN VENDEDORES v ON v.VENDEDOR_ID = d.VENDEDOR_ID
        LEFT JOIN VENDEDORES vp ON vp.VENDEDOR_ID = p.VENDEDOR_ID
        LEFT JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
        WHERE p.FECHA >= ? AND p.FECHA < ? AND p.TIPO_DOCTO = 'V' AND p.FECHA_HORA_CANCELACION IS NULL
          AND (d.DSCTO_ART + d.DSCTO_EXTRA) > 0
        ORDER BY (d.DSCTO_ART + d.DSCTO_EXTRA) DESC
    """, (fecha_inicio, fecha_fin))
    filas = cur.fetchall()
    con.close()

    por_sucursal_desc, por_vendedor, detalle = {}, {}, []
    for (sucursal_id, cliente, folio, fecha, hora, descuento, monto, pctje_docto,
         vendedor, usuario, articulo, clave, unidades, precio_u, pctje_linea) in filas:
        vendedor = (vendedor or "").strip() or "Sin vendedor"
        fila = {
            "cliente": (cliente or "Público en general").strip(),
            "folio": folio,
            "fecha": str(fecha)[:10] if fecha else None,
            "hora": str(hora)[:8] if hora else None,
            "descuento": float(descuento or 0),
            "monto": float(monto or 0),
            # % del documento en Microsip (el mismo para todas las líneas del ticket).
            "porcentaje": float(pctje_docto or 0),
            "vendedor": vendedor,
            "capturo": (usuario or "").strip(),
        }
        lista = por_sucursal_desc.setdefault(sucursal_id, [])
        if len(lista) < 50:
            lista.append(fila)
        pv = por_vendedor.setdefault(sucursal_id, {}).setdefault(vendedor, {"vendedor": vendedor, "descuento": 0.0, "lineas": 0, "tickets": set()})
        pv["descuento"] += fila["descuento"]
        pv["lineas"] += 1
        pv["tickets"].add(folio)
        detalle.append({**fila, "sucursal": totales.get(sucursal_id, {}).get("sucursal", "Sin sucursal"),
                        "clave": (clave or "").strip(), "articulo": (articulo or "").strip(), "unidades": float(unidades or 0),
                        "precio_unitario": float(precio_u or 0), "pctje_linea": float(pctje_linea or 0)})

    resultado = []
    for sucursal_id, datos in sorted(totales.items(), key=lambda kv: -kv[1]["descuento_total"]):
        datos = dict(datos)
        datos["top_descuentos"] = por_sucursal_desc.get(sucursal_id, [])
        datos["por_vendedor"] = sorted(({"vendedor": x["vendedor"], "descuento": x["descuento"], "lineas": x["lineas"],
                                         "tickets": len(x["tickets"])} for x in por_vendedor.get(sucursal_id, {}).values()),
                                       key=lambda x: -x["descuento"])
        resultado.append(datos)

    total_general = sum(d["descuento_total"] for d in resultado)
    return {"por_sucursal": resultado, "total_general": total_general, "detalle": detalle[:20000]}


def obtener_empleado_por_numero(config: dict, numero):
    """Busca un empleado en Microsip por su NUMERO (el mismo que se
    guarda en users.numero_empleado de la app) y regresa sus datos
    generales. None si no se encuentra."""
    if numero is None or str(numero).strip() == "":
        return None
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("""
        SELECT FIRST 1 EMPLEADO_ID, NUMERO, NOMBRE_COMPLETO, APELLIDO_PATERNO, APELLIDO_MATERNO,
               NOMBRES, FECHA_INGRESO, ESTATUS, SALARIO_DIARIO, TELEFONO1, EMAIL
        FROM EMPLEADOS
        WHERE NUMERO = ?
    """, (str(numero).strip(),))
    row = cur.fetchone()
    con.close()
    if not row:
        return None
    return {
        "empleado_id": row[0],
        "numero": row[1],
        "nombre_completo": (row[2] or "").strip(),
        "apellido_paterno": (row[3] or "").strip(),
        "apellido_materno": (row[4] or "").strip(),
        "nombres": (row[5] or "").strip(),
        "fecha_ingreso": row[6].isoformat() if row[6] else None,
        "estatus": (row[7] or "").strip(),
        "salario_diario": float(row[8]) if row[8] is not None else None,
        "telefono": (row[9] or "").strip(),
        "email": (row[10] or "").strip(),
    }


def obtener_vacaciones_multiples_empleados(config: dict, numeros_empleado):
    """Vacaciones (fechas específicas solicitadas/tomadas, tabla
    VACACIONES) de VARIOS empleados a la vez, en una sola consulta —
    para la bitácora de ausencias de RH. numeros_empleado: lista de
    NUMERO (el mismo que se guarda en users.numero_empleado)."""
    # EMPLEADOS.NUMERO es numérico: un valor que no es número tumba toda la consulta.
    numeros = [str(n).strip() for n in (numeros_empleado or []) if str(n or "").strip().isdigit()]
    if not numeros:
        return []
    con = _conectar(config)
    cur = con.cursor()
    placeholders = ", ".join("?" for _ in numeros)
    cur.execute(f"""
        SELECT e.NUMERO, e.NOMBRE_COMPLETO, v.FECHA_INICIAL, v.DIAS, v.DESCRIPCION, v.ESTATUS
        FROM VACACIONES v
        JOIN EMPLEADOS e ON e.EMPLEADO_ID = v.EMPLEADO_ID
        WHERE e.NUMERO IN ({placeholders})
        ORDER BY v.FECHA_INICIAL DESC
    """, tuple(numeros))
    filas = cur.fetchall()
    con.close()
    resultado = []
    for numero, nombre, fecha_inicial, dias, descripcion, estatus in filas:
        dias = float(dias) if dias is not None else 0.0
        fecha_fin = None
        if fecha_inicial and dias:
            # Último día real: los domingos, festivos y asuetos no cuentan como vacaciones.
            try:
                import calendario_laboral
                fecha_fin = calendario_laboral.rango_laboral(fecha_inicial, int(round(dias)) or 1)[1].isoformat()
            except Exception:
                import datetime as _dt
                fecha_fin = (fecha_inicial + _dt.timedelta(days=max(int(dias) - 1, 0))).isoformat()
        resultado.append({
            "numero_empleado": numero,
            "nombre_completo": (nombre or "").strip(),
            "fecha_inicial": fecha_inicial.isoformat() if fecha_inicial else None,
            "fecha_fin": fecha_fin,
            "dias": dias,
            "descripcion": (descripcion or "").strip(),
            "estatus": (estatus or "").strip(),
        })
    return resultado


def asignar_consumo_vacaciones(periodos, vacaciones):
    """Cómo cuenta Microsip (confirmado con la base real, 2 dic 2026): PERIODOS_VAC.DIAS son los DÍAS OTORGADOS
    (DIAS_CALC lo calculado por ley); lo consumido NO se guarda en el periodo, sale de VACACIONES.
    Cada vacación (por fecha) se toma del periodo más viejo que todavía tenga días y no haya caducado en esa fecha.
    periodos: [{"fecha_inicial", "otorgados", "fecha_caducidad"}] (fechas date); vacaciones: [(fecha, dias)].
    Regresa la lista de periodos con "consumidos" y "disponibles"."""
    per = sorted(periodos, key=lambda p: p["fecha_inicial"] or date.min)
    for p in per:
        p["consumidos"] = 0.0
    for f, d in sorted(vacaciones, key=lambda x: x[0] or date.min):
        falta = float(d or 0)
        vivos = [p for p in per if not p.get("fecha_caducidad") or not f or p["fecha_caducidad"] >= f]
        for p in vivos:
            if falta <= 1e-9:
                break
            usar = min(falta, max(p["otorgados"] - p["consumidos"], 0))
            p["consumidos"] += usar
            falta -= usar
        if falta > 1e-9 and per:
            (vivos or per)[-1]["consumidos"] += falta   # pidió más de lo que tenía: queda en negativo
    for p in per:
        p["disponibles"] = round(p["otorgados"] - p["consumidos"], 4)
        p["consumidos"] = round(p["consumidos"], 4)
    return per


def vacaciones_existentes(config: dict, folios):
    """De esos folios de VACACIONES, cuáles siguen existiendo en esta base (para saber cuáles borraron en Microsip)."""
    ids = sorted({int(f) for f in folios if f})
    if not ids:
        return set()
    con = _conectar(config)
    try:
        cur = con.cursor()
        existen = set()
        for i in range(0, len(ids), 200):
            parte = ids[i:i + 200]
            cur.execute(f"SELECT VACACIONES_ID FROM VACACIONES WHERE VACACIONES_ID IN ({', '.join('?' * len(parte))})", parte)
            existen.update(int(r[0]) for r in cur.fetchall())
        return existen
    finally:
        con.close()


def obtener_periodos_vacacionales_empleado(config: dict, empleado_id):
    """Los periodos vacacionales REALES de Microsip: días otorgados (PERIODOS_VAC.DIAS), consumidos (las vacaciones
    registradas en VACACIONES, del periodo más viejo al más nuevo) y disponibles; más recientes primero.
    Ojo: la pantalla de Microsip solo cuenta como consumidas las vacaciones que ya entraron en una nómina calculada;
    aquí se restan todas las registradas (también las que todavía no llegan)."""
    if not empleado_id:
        return []
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("""
        SELECT FECHA_INICIAL, DIAS_CALC, DIAS, FECHA_CADUCIDAD, ESTATUS
        FROM PERIODOS_VAC
        WHERE EMPLEADO_ID = ?
        ORDER BY FECHA_INICIAL DESC
    """, (empleado_id,))
    filas = cur.fetchall()
    cur.execute("SELECT FECHA_INICIAL, DIAS FROM VACACIONES WHERE EMPLEADO_ID = ?", (empleado_id,))
    vacs = [(f, float(d or 0)) for f, d in cur.fetchall()]
    con.close()
    periodos = []
    for fecha_inicial, dias_calc, dias, fecha_caducidad, estatus in filas:
        otorgados = float(dias) if dias is not None else (float(dias_calc) if dias_calc is not None else 0.0)
        periodos.append({"fecha_inicial": fecha_inicial, "otorgados": otorgados, "fecha_caducidad": fecha_caducidad,
                         "estatus": (estatus or "").strip(), "por_ley": float(dias_calc) if dias_calc is not None else None})
    asignar_consumo_vacaciones(periodos, vacs)
    resultado = []
    for p in sorted(periodos, key=lambda p: p["fecha_inicial"] or date.min, reverse=True):
        resultado.append({
            "fecha_inicial": p["fecha_inicial"].isoformat() if p["fecha_inicial"] else None,
            "dias_otorgados": p["otorgados"],
            "dias_disponibles": p["disponibles"],
            "dias_consumidos": p["consumidos"],
            "fecha_caducidad": p["fecha_caducidad"].isoformat() if p["fecha_caducidad"] else None,
            "estatus": p["estatus"],
        })
    return resultado
    """Historial de vacaciones registradas en Microsip para ese
    EMPLEADO_ID (tabla VACACIONES) — más recientes primero."""
    if not empleado_id:
        return []
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("""
        SELECT FECHA_INICIAL, DIAS, DESCRIPCION, ESTATUS
        FROM VACACIONES
        WHERE EMPLEADO_ID = ?
        ORDER BY FECHA_INICIAL DESC
    """, (empleado_id,))
    filas = cur.fetchall()
    con.close()
    return [
        {
            "fecha_inicial": fecha.isoformat() if fecha else None,
            "dias": float(dias) if dias is not None else None,
            "descripcion": (descripcion or "").strip(),
            "estatus": (estatus or "").strip(),
        }
        for fecha, dias, descripcion, estatus in filas
    ]


# =============================================================================
# DASHBOARD: pedidos pendientes de surtir por sucursal, con desglose de
# productos sumado — misma fórmula de "piezas pendientes" ya probada en
# buscar_pedidos_pendientes (UNIDADES_A_SURTIR si existe, si no
# UNIDADES - UNIDADES_SURT_DEV). No filtra por TIPO_DOCTO (varía por
# empresa, mismo criterio que el resto del código) — un documento cuenta
# como "pedido pendiente" si tiene al menos una partida sin surtir del
# todo.
# =============================================================================

def listar_sucursales_venta(config: dict):
    """SUCURSALES (no ALMACENES) — la misma tabla que usa Punto de Venta
    y Pedidos (DOCTOS_VE.SUCURSAL_ID), para el selector del dashboard."""
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("SELECT SUCURSAL_ID, NOMBRE FROM SUCURSALES ORDER BY NOMBRE")
    filas = cur.fetchall()
    con.close()
    return [{"sucursal_id": sid, "nombre": (nombre or "Sin nombre").strip()} for sid, nombre in filas]


def listar_almacenes(config: dict):
    """ALMACENES (no SUCURSALES) — un almacén puede o no coincidir 1 a 1 con
    una sucursal; DOCTOS_VE.ALMACEN_ID es un filtro aparte de SUCURSAL_ID."""
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES ORDER BY NOMBRE")
    filas = cur.fetchall()
    con.close()
    return [{"almacen_id": aid, "nombre": (nombre or "Sin nombre").strip()} for aid, nombre in filas]


def listar_almacenes_con_pedidos_de_sucursal(config: dict, sucursal_id: int):
    """Solo los almacenes que REALMENTE tienen al menos un pedido (DOCTOS_VE)
    de esa sucursal — evita que se pueda elegir un almacén con el que la
    combinación sucursal+almacén nunca da resultados."""
    con = _conectar(config)
    cur = con.cursor()
    cur.execute("""
        SELECT DISTINCT p.ALMACEN_ID, a.NOMBRE
        FROM DOCTOS_VE p
        JOIN ALMACENES a ON a.ALMACEN_ID = p.ALMACEN_ID
        WHERE p.SUCURSAL_ID = ?
        ORDER BY a.NOMBRE
    """, (sucursal_id,))
    filas = cur.fetchall()
    con.close()
    return [{"almacen_id": aid, "nombre": (nombre or "Sin nombre").strip()} for aid, nombre in filas]


ESTATUS_PEDIDO_MICROSIP = {"P": "Pendiente", "S": "Surtido", "F": "Facturado", "R": "Remisionado",
                           "C": "Cancelado", "N": "Normal", "B": "Pendiente parcial"}


def obtener_pedidos_por_almacen(config: dict, almacen_id: int = None, fecha_inicio: str = None, fecha_fin: str = None,
                                estatus: str = "pendientes", limite: int = 400):
    """Pedidos de venta (DOCTOS_VE, TIPO_DOCTO='P') de un almacén (o de todos) con su CONTENIDO:
    cada partida con clave, artículo, unidades pedidas, surtidas y pendientes, precio e importe.
    estatus: 'pendientes' (ESTATUS='P', mismo criterio que Microsip), 'cancelados', 'surtidos'
    (todo lo que no es P ni C) o 'todos'. fecha_fin excluida."""
    con = _conectar(config)
    cur = con.cursor()
    cond, par = ["p.TIPO_DOCTO = 'P'"], []
    if almacen_id:
        cond.append("p.ALMACEN_ID = ?"); par.append(almacen_id)
    if fecha_inicio:
        cond.append("p.FECHA >= ?"); par.append(fecha_inicio)
    if fecha_fin:
        cond.append("p.FECHA < ?"); par.append(fecha_fin)
    if estatus == "pendientes":
        cond.append("p.ESTATUS = 'P'")
    elif estatus == "cancelados":
        cond.append("p.ESTATUS = 'C'")
    elif estatus == "surtidos":
        cond.append("p.ESTATUS NOT IN ('P', 'C')")
    cur.execute(f"""
        SELECT FIRST {int(limite)} p.DOCTO_VE_ID, p.FOLIO, p.FECHA, p.ESTATUS, p.CLIENTE_ID, c.NOMBRE, p.ALMACEN_ID, a.NOMBRE,
               p.IMPORTE_NETO, p.TOTAL_IMPUESTOS, p.DESCRIPCION, p.USUARIO_CREADOR
        FROM DOCTOS_VE p
        LEFT JOIN CLIENTES c ON c.CLIENTE_ID = p.CLIENTE_ID
        LEFT JOIN ALMACENES a ON a.ALMACEN_ID = p.ALMACEN_ID
        WHERE {' AND '.join(cond)}
        ORDER BY p.FECHA DESC, p.DOCTO_VE_ID DESC
    """, tuple(par))
    pedidos = {}
    for docto_id, folio, fecha, est, cliente_id, cliente, alm_id, alm, importe, impuestos, desc, creador in cur.fetchall():
        pedidos[docto_id] = {
            "docto_ve_id": docto_id, "folio": (folio or "").strip(), "fecha": fecha.isoformat() if fecha else None,
            "estatus": (est or "").strip(), "estatus_nombre": ESTATUS_PEDIDO_MICROSIP.get((est or "").strip(), est or "—"),
            "cliente": (cliente or "").strip(), "almacen_id": alm_id, "almacen": (alm or "").strip(),
            "importe_sin_iva": round(float(importe or 0), 2),
            "importe_con_iva": round(float(importe or 0) + float(impuestos or 0), 2),
            "descripcion": (desc or "").strip(), "capturado_por": (creador or "").strip(),
            "partidas": [], "piezas": 0.0, "piezas_pendientes": 0.0,
        }
    ids = list(pedidos)
    articulos = set()
    LOTE = 300
    for i in range(0, len(ids), LOTE):
        lote = ids[i:i + LOTE]
        cur.execute(f"""SELECT DOCTO_VE_ID, ARTICULO_ID, CLAVE_ARTICULO, UNIDADES, UNIDADES_SURT_DEV, PRECIO_UNITARIO,
                              PCTJE_DSCTO, PRECIO_TOTAL_NETO, NOTAS, POSICION
                       FROM DOCTOS_VE_DET WHERE DOCTO_VE_ID IN ({",".join("?" for _ in lote)})
                       ORDER BY DOCTO_VE_ID, POSICION""", tuple(lote))
        for docto_id, art_id, clave, unidades, surtidas, precio, dscto, total_neto, notas, _pos in cur.fetchall():
            u, s = float(unidades or 0), float(surtidas or 0)
            pedidos[docto_id]["partidas"].append({
                "articulo_id": art_id, "clave": (clave or "").strip(), "unidades": u, "surtidas": s,
                "pendientes": max(0.0, u - s), "precio": round(float(precio or 0), 2),
                "descuento_pct": round(float(dscto or 0), 2), "importe": round(float(total_neto or 0), 2),
                "notas": (notas or "").strip()})
            pedidos[docto_id]["piezas"] += u
            pedidos[docto_id]["piezas_pendientes"] += max(0.0, u - s)
            if art_id:
                articulos.add(art_id)
    nombres, claves = {}, {}
    arts = sorted(articulos)
    for i in range(0, len(arts), LOTE):
        lote = arts[i:i + LOTE]
        ph = ",".join("?" for _ in lote)
        cur.execute(f"SELECT ARTICULO_ID, NOMBRE FROM ARTICULOS WHERE ARTICULO_ID IN ({ph})", tuple(lote))
        nombres.update({a: (n or "").strip() for a, n in cur.fetchall()})
        cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({ph})", tuple(lote))
        for a, c in cur.fetchall():
            if a not in claves and c:
                claves[a] = c.strip()
    con.close()
    for p in pedidos.values():
        for d in p["partidas"]:
            d["articulo"] = nombres.get(d["articulo_id"], "(artículo sin nombre)") if d["articulo_id"] else "(sin artículo)"
            d["clave"] = claves.get(d["articulo_id"]) or d["clave"]
    return {"pedidos": list(pedidos.values()), "limite": int(limite), "hay_mas": len(pedidos) >= int(limite)}


def obtener_pedidos_pendientes_por_sucursal(config: dict, sucursal_id: int, fecha_inicio: str = None, fecha_fin: str = None,
                                             almacen_id: int = None):
    """fecha_inicio/fecha_fin ('YYYY-MM-DD', fecha_fin excluida) filtran por
    la fecha del PEDIDO (p.FECHA) — no por cuándo se surtió. almacen_id es un
    filtro opcional ADICIONAL (independiente de sucursal_id — un pedido tiene
    ambos campos por separado en Microsip).

    Un pedido cuenta como "pendiente" cuando DOCTOS_VE.ESTATUS = 'P' — mismo
    criterio que usa la propia pantalla de Microsip (confirmado a mano: un
    pedido con ESTATUS='P' apareció ahí bajo "Pendientes"). NO se usa
    UNIDADES_A_SURTIR para esto — se probó con un caso real donde ese campo
    venía en 0 (no NULL) aun cuando el pedido seguía pendiente de surtir por
    completo, lo que lo hacía desaparecer por error. Las piezas pendientes
    por línea se calculan simple: UNIDADES - UNIDADES_SURT_DEV.

    El precio/total de cada línea usa PRECIO_TOTAL_NETO de DOCTOS_VE_DET
    (el importe YA con cualquier descuento aplicado a esa línea en ese
    pedido específico) en vez del precio de lista.

    Se regresan las 2 cifras (sin IVA y con IVA) porque PRECIO_TOTAL_NETO
    viene SIN IVA. Para el con IVA se usa el mismo 16% fijo que el resto
    de la app (no IMPUESTO_POR_UNIDAD — se probó con datos reales que ese
    campo viene en 0 para TODOS los Pedidos, Microsip no calcula IVA a
    nivel de línea en este tipo de documento)."""
    con = _conectar(config)
    cur = con.cursor()

    condiciones = ["p.SUCURSAL_ID = ?", "p.ESTATUS = 'P'"]
    parametros = [sucursal_id]
    if almacen_id:
        condiciones.append("p.ALMACEN_ID = ?")
        parametros.append(almacen_id)
    if fecha_inicio:
        condiciones.append("p.FECHA >= ?")
        parametros.append(fecha_inicio)
    if fecha_fin:
        condiciones.append("p.FECHA < ?")
        parametros.append(fecha_fin)

    cur.execute(f"""
        SELECT d.DOCTO_VE_ID, p.FOLIO, p.CLIENTE_ID, p.FECHA, d.ARTICULO_ID,
               (d.UNIDADES - COALESCE(d.UNIDADES_SURT_DEV, 0)) AS PENDIENTE,
               p.USUARIO_CREADOR, d.UNIDADES, d.PRECIO_TOTAL_NETO, d.IMPUESTO_POR_UNIDAD
        FROM DOCTOS_VE_DET d
        JOIN DOCTOS_VE p ON p.DOCTO_VE_ID = d.DOCTO_VE_ID
        WHERE {' AND '.join(condiciones)}
    """, tuple(parametros))
    filas = [
        (docto_id, folio, cliente_id, fecha, articulo_id, float(pendiente or 0), (capturado_por or "").strip(),
         float(unidades or 0), float(precio_total_neto) if precio_total_neto is not None else None,
         float(impuesto_por_unidad or 0))
        for docto_id, folio, cliente_id, fecha, articulo_id, pendiente, capturado_por, unidades, precio_total_neto, impuesto_por_unidad in cur.fetchall()
        if (pendiente or 0) > 0
    ]

    if not filas:
        con.close()
        return {"pedidos": [], "productos_resumen": []}

    cliente_ids = sorted({f[2] for f in filas if f[2]})
    articulo_ids = sorted({f[4] for f in filas if f[4]})

    nombres_cliente = {}
    LOTE = 400
    for i in range(0, len(cliente_ids), LOTE):
        lote = cliente_ids[i:i + LOTE]
        placeholders = ",".join("?" for _ in lote)
        cur.execute(f"SELECT CLIENTE_ID, NOMBRE FROM CLIENTES WHERE CLIENTE_ID IN ({placeholders})", tuple(lote))
        for cid, nombre in cur.fetchall():
            nombres_cliente[cid] = (nombre or "").strip()

    nombres_articulo, claves_articulo = {}, {}
    precios_articulo_sin_iva, precios_articulo_con_iva = {}, {}
    for i in range(0, len(articulo_ids), LOTE):
        lote = articulo_ids[i:i + LOTE]
        placeholders = ",".join("?" for _ in lote)
        cur.execute(f"SELECT ARTICULO_ID, NOMBRE FROM ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, nombre in cur.fetchall():
            nombres_articulo[aid] = (nombre or "").strip()
        cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, clave in cur.fetchall():
            if aid not in claves_articulo and clave:
                claves_articulo[aid] = clave
        # Precio de lista SIN y CON IVA — mismo criterio que el resto de la
        # app para el CON IVA (PRECIOS_ARTICULOS x 1.16); se guardan los 2
        # por si hace falta el respaldo cuando no viene PRECIO_TOTAL_NETO.
        cur.execute(f"SELECT ARTICULO_ID, PRECIO FROM PRECIOS_ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, precio in cur.fetchall():
            if aid not in precios_articulo_sin_iva and precio is not None:
                precios_articulo_sin_iva[aid] = round(float(precio), 2)
                precios_articulo_con_iva[aid] = round(float(precio) * 1.16, 2)

    con.close()

    pedidos_por_docto = {}
    items_por_docto = {}  # docto_id -> {articulo_id: item} — para sumar líneas repetidas del mismo artículo en un mismo pedido
    productos_resumen = {}
    articulos_ya_contados_por_pedido = set()  # (docto_id, articulo_id) — para no contar "en cuántos pedidos" más de una vez por pedido
    for docto_id, folio, cliente_id, fecha, articulo_id, pendiente, capturado_por, unidades, precio_total_neto, impuesto_por_unidad in filas:
        pedido = pedidos_por_docto.setdefault(docto_id, {
            "docto_ve_id": docto_id,
            "folio": folio,
            "cliente_nombre": nombres_cliente.get(cliente_id, ""),
            "fecha": fecha.isoformat() if fecha else None,
            "capturado_por": capturado_por or None,
            "total_piezas_pendientes": 0.0,
            "total_pedido_sin_iva": 0.0,
            "total_pedido_con_iva": 0.0,
        })
        nombre = nombres_articulo.get(articulo_id, "(artículo sin nombre en Microsip)") if articulo_id else "(sin artículo)"
        clave = claves_articulo.get(articulo_id) if articulo_id else None
        # Precio REAL de esa línea (ya con el descuento que se le haya dado
        # en ese pedido) — PRECIO_TOTAL_NETO es el importe SIN IVA de TODA
        # la línea (las UNIDADES completas que se pidieron), así que se saca
        # el precio neto por unidad y se multiplica solo por lo pendiente.
        # BUG real encontrado y corregido: se intentó usar IMPUESTO_POR_UNIDAD
        # (el impuesto real que Microsip captura por línea) para el IVA, pero
        # ese campo viene en 0 para TODOS los Pedidos (confirmado con datos
        # reales — Microsip no calcula IVA a nivel de línea en este tipo de
        # documento), lo que hacía que "con IVA" saliera igual a "sin IVA".
        # Se usa el mismo 16% fijo que ya usa el resto de la app
        # (PRECIOS_ARTICULOS x 1.16) en su lugar. Si por lo que sea no viene
        # PRECIO_TOTAL_NETO, se usa el precio de lista como respaldo (mejor
        # un estimado que dejar el total en cero).
        if precio_total_neto is not None and unidades:
            precio_unitario_sin_iva = round(precio_total_neto / unidades, 4)
            precio_unitario_con_iva = round(precio_unitario_sin_iva * 1.16, 4)
        else:
            precio_unitario_sin_iva = precios_articulo_sin_iva.get(articulo_id) if articulo_id else None
            precio_unitario_con_iva = precios_articulo_con_iva.get(articulo_id) if articulo_id else None
        total_sin_iva = round(precio_unitario_sin_iva * pendiente, 2) if precio_unitario_sin_iva is not None else None
        total_con_iva = round(precio_unitario_con_iva * pendiente, 2) if precio_unitario_con_iva is not None else None
        # Un mismo artículo puede venir repartido en varias líneas dentro del
        # mismo pedido (ej. distinto lote/capa de costo en Microsip) — se
        # suman en una sola entrada por artículo, no se listan por separado.
        items_del_pedido = items_por_docto.setdefault(docto_id, {})
        clave_item = articulo_id if articulo_id else f"__sin_articulo_{len(items_del_pedido)}"
        item = items_del_pedido.setdefault(clave_item, {
            "articulo_id": articulo_id, "nombre": nombre, "clave": clave,
            "cantidad_pendiente": 0.0,
            "precio_unitario_sin_iva": precio_unitario_sin_iva, "precio_unitario_con_iva": precio_unitario_con_iva,
            "total_sin_iva": 0.0 if precio_unitario_sin_iva is not None else None,
            "total_con_iva": 0.0 if precio_unitario_con_iva is not None else None,
        })
        item["cantidad_pendiente"] += pendiente
        if item["total_sin_iva"] is not None and total_sin_iva is not None:
            item["total_sin_iva"] = round(item["total_sin_iva"] + total_sin_iva, 2)
        if item["total_con_iva"] is not None and total_con_iva is not None:
            item["total_con_iva"] = round(item["total_con_iva"] + total_con_iva, 2)
        pedido["total_piezas_pendientes"] += pendiente
        if total_sin_iva is not None:
            pedido["total_pedido_sin_iva"] += total_sin_iva
        if total_con_iva is not None:
            pedido["total_pedido_con_iva"] += total_con_iva

        if articulo_id:
            resumen = productos_resumen.setdefault(articulo_id, {
                "articulo_id": articulo_id, "nombre": nombre, "clave": clave,
                "cantidad_pendiente": 0.0, "num_pedidos": 0,
                "precio_unitario_sin_iva": precio_unitario_sin_iva, "precio_unitario_con_iva": precio_unitario_con_iva,
                "valor_total_sin_iva": 0.0, "valor_total_con_iva": 0.0,
            })
            resumen["cantidad_pendiente"] += pendiente
            clave_pedido_articulo = (docto_id, articulo_id)
            if clave_pedido_articulo not in articulos_ya_contados_por_pedido:
                articulos_ya_contados_por_pedido.add(clave_pedido_articulo)
                resumen["num_pedidos"] += 1
            if total_sin_iva is not None:
                resumen["valor_total_sin_iva"] += total_sin_iva
            if total_con_iva is not None:
                resumen["valor_total_con_iva"] += total_con_iva

    for docto_id, pedido in pedidos_por_docto.items():
        pedido["items"] = list(items_por_docto.get(docto_id, {}).values())

    pedidos = sorted(pedidos_por_docto.values(), key=lambda p: p["fecha"] or "", reverse=True)
    productos = sorted(productos_resumen.values(), key=lambda p: -p["cantidad_pendiente"])
    return {"pedidos": pedidos, "productos_resumen": productos}


# =============================================================================
# DASHBOARD: traspasos de mercancía ÚNICAMENTE entre Dentigo / 13 Sur / 33 Pte
# (a petición del usuario — no todas las sucursales). Esquema confirmado a
# mano con el Explorador Microsip (no es una suposición):
#   - Cada traspaso entre sucursales en realidad son 2 documentos en
#     DOCTOS_IN, ambos con CONCEPTO_IN_ID=36 ("TRASPASO (SALIDA)"):
#       1. "Envío": ALMACEN_ID = sucursal origen, ALMACEN_DESTINO_ID = 645
#          (el almacén "puente" de mercancía en tránsito)
#       2. "Recepción": ALMACEN_ID = 645, ALMACEN_DESTINO_ID = sucursal destino
#          — este documento solo existe una vez que la sucursal destino
#          confirma que ya le llegó (si no, el traspaso sigue "en tránsito")
#   - Los dos documentos se ligan por el folio de traspaso (ej. "CDS5587"),
#     que viene mencionado dentro de DESCRIPCION: "TRASPASO ENTRE
#     SUCURSALES (ENVÍO): CDS5587" / "...(RECEPCIÓN): CDS5587" — no hay
#     una columna de referencia directa entre ambos documentos.
# =============================================================================

ALMACEN_TRANSITO_ID = 645
ALMACENES_TRASPASO_PERMITIDOS = (70739, 70736, 70731)  # Dentigo, 13 Sur, 33 Pte


def _folio_de_traspaso(descripcion):
    """'TRASPASO ENTRE SUCURSALES (ENVÍO): CDS5587' -> 'CDS5587' — el folio
    de traspaso siempre viene al final, después de los dos puntos."""
    if not descripcion or ":" not in descripcion:
        return None
    folio = descripcion.rsplit(":", 1)[-1].strip().upper()
    return folio or None


def obtener_traspasos_entre_sucursales(config: dict, fecha_inicio: str = None, fecha_fin: str = None):
    """Traspasos de mercancía únicamente entre las 3 sucursales configuradas
    (ALMACENES_TRASPASO_PERMITIDOS), emparejando el documento de "envío" con
    el de "recepción" por el folio mencionado en DESCRIPCION. Si un envío no
    tiene todavía su recepción, se reporta como "en_transito" (con los
    artículos que se ve que salieron, aunque la sucursal destino todavía no
    lo confirme). fecha_inicio/fecha_fin ('YYYY-MM-DD', fecha_fin excluida)
    filtran por la fecha del documento de envío."""
    con = _conectar(config)
    cur = con.cursor()

    condiciones_fecha = ""
    parametros_fecha = []
    if fecha_inicio:
        condiciones_fecha += " AND FECHA >= ?"
        parametros_fecha.append(fecha_inicio)
    if fecha_fin:
        condiciones_fecha += " AND FECHA < ?"
        parametros_fecha.append(fecha_fin)

    placeholders = ",".join("?" for _ in ALMACENES_TRASPASO_PERMITIDOS)

    cur.execute(f"""
        SELECT DOCTO_IN_ID, ALMACEN_ID, FECHA, FOLIO, DESCRIPCION
        FROM DOCTOS_IN
        WHERE CONCEPTO_IN_ID = 36 AND CANCELADO = 'N'
          AND ALMACEN_ID IN ({placeholders}) AND ALMACEN_DESTINO_ID = ?
          {condiciones_fecha}
    """, tuple(ALMACENES_TRASPASO_PERMITIDOS) + (ALMACEN_TRANSITO_ID,) + tuple(parametros_fecha))
    envios = cur.fetchall()

    cur.execute(f"""
        SELECT DOCTO_IN_ID, ALMACEN_DESTINO_ID, FECHA, FOLIO, DESCRIPCION
        FROM DOCTOS_IN
        WHERE CONCEPTO_IN_ID = 36 AND CANCELADO = 'N'
          AND ALMACEN_ID = ? AND ALMACEN_DESTINO_ID IN ({placeholders})
    """, (ALMACEN_TRANSITO_ID,) + tuple(ALMACENES_TRASPASO_PERMITIDOS))
    recepciones = cur.fetchall()

    recepciones_por_folio = {}
    for docto_id, almacen_destino, fecha, folio_docto, descripcion in recepciones:
        clave = _folio_de_traspaso(descripcion)
        if clave:
            recepciones_por_folio[clave] = (docto_id, almacen_destino, fecha)

    cur.execute(f"SELECT ALMACEN_ID, NOMBRE FROM ALMACENES WHERE ALMACEN_ID IN ({placeholders})", tuple(ALMACENES_TRASPASO_PERMITIDOS))
    nombres_almacen = {aid: (nombre or "").strip() for aid, nombre in cur.fetchall()}

    traspasos = []
    docto_id_para_articulos = []
    for docto_id, almacen_origen, fecha, folio_docto, descripcion in envios:
        clave = _folio_de_traspaso(descripcion)
        match = recepciones_por_folio.get(clave) if clave else None
        traspaso = {
            "folio_traspaso": clave or folio_docto,
            "origen_almacen_id": almacen_origen,
            "origen": nombres_almacen.get(almacen_origen, str(almacen_origen)),
            "fecha_envio": fecha.isoformat() if fecha else None,
        }
        if match:
            docto_recepcion_id, almacen_destino, fecha_recepcion = match
            traspaso["estado"] = "recibido"
            traspaso["destino_almacen_id"] = almacen_destino
            traspaso["destino"] = nombres_almacen.get(almacen_destino, str(almacen_destino))
            traspaso["fecha_recepcion"] = fecha_recepcion.isoformat() if fecha_recepcion else None
            docto_id_para_articulos.append(docto_recepcion_id)
        else:
            traspaso["estado"] = "en_transito"
            traspaso["destino_almacen_id"] = None
            traspaso["destino"] = None
            traspaso["fecha_recepcion"] = None
            docto_id_para_articulos.append(docto_id)
        traspasos.append(traspaso)

    articulos_por_docto = {}
    if docto_id_para_articulos:
        placeholders_d = ",".join("?" for _ in docto_id_para_articulos)
        cur.execute(f"""
            SELECT DOCTO_IN_ID, ARTICULO_ID, UNIDADES
            FROM DOCTOS_IN_DET
            WHERE DOCTO_IN_ID IN ({placeholders_d})
        """, tuple(docto_id_para_articulos))
        filas_det = cur.fetchall()

        articulo_ids = sorted({a for _, a, _ in filas_det if a})
        nombres_articulo, claves_articulo = {}, {}
        LOTE = 400
        for i in range(0, len(articulo_ids), LOTE):
            lote = articulo_ids[i:i + LOTE]
            ph = ",".join("?" for _ in lote)
            cur.execute(f"SELECT ARTICULO_ID, NOMBRE FROM ARTICULOS WHERE ARTICULO_ID IN ({ph})", tuple(lote))
            for aid, nombre in cur.fetchall():
                nombres_articulo[aid] = (nombre or "").strip()
            cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({ph})", tuple(lote))
            for aid, clave in cur.fetchall():
                if aid not in claves_articulo and clave:
                    claves_articulo[aid] = clave

        # Un mismo artículo puede venir repartido en varias líneas dentro del
        # MISMO documento (ej. Microsip separa por capa de costo internamente)
        # — se suman en una sola entrada por artículo, igual que ya se hace
        # en el resumen general, para no mostrarlo dos veces con la cantidad
        # repetida en vez de sumada.
        articulos_agrupados_por_docto = {}
        for docto_id, articulo_id, unidades in filas_det:
            if not articulo_id:
                continue
            grupo = articulos_agrupados_por_docto.setdefault(docto_id, {})
            entrada = grupo.setdefault(articulo_id, {
                "articulo_id": articulo_id,
                "nombre": nombres_articulo.get(articulo_id, "(sin nombre)"),
                "clave": claves_articulo.get(articulo_id),
                "cantidad": 0.0,
            })
            entrada["cantidad"] += float(unidades or 0)
        for docto_id, grupo in articulos_agrupados_por_docto.items():
            articulos_por_docto[docto_id] = list(grupo.values())

    con.close()

    productos_resumen = {}
    for traspaso, docto_id in zip(traspasos, docto_id_para_articulos):
        items = articulos_por_docto.get(docto_id, [])
        traspaso["items"] = items
        for it in items:
            r = productos_resumen.setdefault(it["articulo_id"], {
                "articulo_id": it["articulo_id"], "nombre": it["nombre"], "clave": it["clave"],
                "cantidad_total": 0.0, "num_traspasos": 0,
            })
            r["cantidad_total"] += it["cantidad"]
            r["num_traspasos"] += 1

    traspasos.sort(key=lambda t: t["fecha_envio"] or "", reverse=True)
    top_productos = sorted(productos_resumen.values(), key=lambda p: -p["cantidad_total"])[:20]

    # Qué sucursal RECIBE más — solo cuenta traspasos ya recibidos (con
    # destino confirmado); uno "en tránsito" todavía no sabemos si de
    # verdad va a llegar completo, así que no se cuenta aquí.
    resumen_por_destino = {}
    for t in traspasos:
        if t["estado"] != "recibido":
            continue
        piezas = sum(it["cantidad"] for it in t["items"])
        r = resumen_por_destino.setdefault(t["destino_almacen_id"], {
            "almacen_id": t["destino_almacen_id"], "sucursal": t["destino"],
            "piezas_recibidas": 0.0, "num_traspasos": 0,
        })
        r["piezas_recibidas"] += piezas
        r["num_traspasos"] += 1
    resumen_por_destino = sorted(resumen_por_destino.values(), key=lambda r: -r["piezas_recibidas"])

    return {"traspasos": traspasos, "top_productos": top_productos, "resumen_por_destino": resumen_por_destino}


def obtener_ventas_pv_por_almacen(config: dict, almacen_id: int, fecha_inicio: str = None, fecha_fin: str = None):
    """Ventas de Punto de Venta de UN almacén específico, agrupadas por
    caja trabajada (tabla CAJAS, vía DOCTOS_PV.CAJA_ID — confirmada con
    Microsip real: Cajas → Nombre/Estatus/Almacén). Mismo criterio de
    validez y de descuento de ANTICIPO que obtener_ventas_pv_por_sucursal
    (documento válido = FECHA_HORA_CANCELACION vacío; el "ANTICIPO" se
    descuenta del total porque es cobro adelantado, no venta real)."""
    con = _conectar(config)
    cur = con.cursor()

    condiciones = ["p.ALMACEN_ID = ?", "p.FECHA_HORA_CANCELACION IS NULL"]
    parametros = [almacen_id]
    if fecha_inicio:
        condiciones.append("p.FECHA >= ?")
        parametros.append(fecha_inicio)
    if fecha_fin:
        condiciones.append("p.FECHA < ?")
        parametros.append(fecha_fin)
    condicion_sql = " AND ".join(condiciones)

    # LEFT JOIN (no INNER) porque hay documentos reales de Punto de Venta
    # que NO tienen ninguna fila en FORMAS_COBRO_DOCTOS (confirmado con un
    # caso real de la sucursal EVENTOS) — con INNER JOIN esas ventas
    # desaparecían por completo del total.
    cur.execute(f"""
        SELECT COALESCE(c.NOMBRE, 'Sin caja'), fc.NOMBRE, fcd.IMPORTE, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS
        FROM DOCTOS_PV p
        LEFT JOIN FORMAS_COBRO_DOCTOS fcd ON fcd.DOCTO_ID = p.DOCTO_PV_ID AND fcd.NOM_TABLA_DOCTOS = 'DOCTOS_PV'
        LEFT JOIN FORMAS_COBRO fc ON fc.FORMA_COBRO_ID = fcd.FORMA_COBRO_ID
        LEFT JOIN CAJAS c ON c.CAJA_ID = p.CAJA_ID
        WHERE {condicion_sql}
    """, tuple(parametros))
    filas = cur.fetchall()
    cur.close()

    filas_anticipo = []
    try:
        cur2 = con.cursor()
        cur2.execute(f"""
            SELECT COALESCE(c.NOMBRE, 'Sin caja'), SUM(d.PRECIO_TOTAL_NETO)
            FROM DOCTOS_PV p
            JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
            JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
            LEFT JOIN CAJAS c ON c.CAJA_ID = p.CAJA_ID
            WHERE {condicion_sql} AND a.NOMBRE = 'ANTICIPO'
            GROUP BY 1
        """, tuple(parametros))
        filas_anticipo = cur2.fetchall()
        cur2.close()
    except Exception:
        filas_anticipo = []
    con.close()

    anticipos_por_caja = {}
    for caja, importe in filas_anticipo:
        caja = (caja or "Sin caja").strip()
        anticipos_por_caja[caja] = anticipos_por_caja.get(caja, 0.0) + float(importe or 0)

    por_caja = {}
    for caja, forma_cobro, importe, importe_neto, total_impuestos in filas:
        caja = (caja or "Sin caja").strip()
        if importe is not None:
            monto = float(importe)
            forma_cobro = (forma_cobro or "Sin especificar").strip()
        else:
            monto = float(importe_neto or 0) + float(total_impuestos or 0)
            forma_cobro = "Sin forma de cobro registrada"
        entrada = por_caja.setdefault(caja, {"caja": caja, "formas_cobro": {}, "total": 0.0, "anticipo": 0.0})
        entrada["formas_cobro"][forma_cobro] = entrada["formas_cobro"].get(forma_cobro, 0.0) + monto
        entrada["total"] += monto

    for caja, anticipo in anticipos_por_caja.items():
        entrada = por_caja.get(caja)
        if entrada is None:
            continue
        entrada["anticipo"] = anticipo
        entrada["total"] = max(0.0, entrada["total"] - anticipo)

    resultado = sorted(por_caja.values(), key=lambda r: -r["total"])
    total_general = sum(e["total"] for e in resultado)
    total_anticipo = sum(e["anticipo"] for e in resultado)
    return {"por_caja": resultado, "total_general": total_general, "total_anticipo": total_anticipo}


def obtener_inventario_completo_todos_almacenes(config: dict):
    """TODOS los artículos con algún registro en CAPAS_COSTOS (activo o
    agotado, con o sin existencia) en CUALQUIER almacén, con nombre/clave/
    costo/precio de venta — es la foto completa que se guarda en el
    respaldo local (inventario_cache) para cuando se pierde la conexión
    con Microsip. A diferencia de las tarjetas del dashboard, aquí no se
    filtra por existencia>0 ni se limita a un top — es todo."""
    con = _conectar(config)
    cur = con.cursor()

    cur.execute("SELECT DISTINCT ALMACEN_ID, ARTICULO_ID FROM CAPAS_COSTOS")
    con_capa = {(a, art) for a, art in cur.fetchall()}
    reales = {(a, art): (e, v) for a, art, e, v in existencias_reales(cur, incluir_ceros=True)}
    filas_cc = [(a, art) + reales.get((a, art), (0.0, 0.0)) for a, art in con_capa | set(reales)]

    cur.execute("SELECT ALMACEN_ID, NOMBRE FROM ALMACENES")
    nombres_almacen = {aid: (nombre or "Sin nombre").strip() for aid, nombre in cur.fetchall()}

    articulo_ids = sorted({fila[1] for fila in filas_cc})
    nombres, claves, precios = {}, {}, {}
    LOTE = 400
    for i in range(0, len(articulo_ids), LOTE):
        lote = articulo_ids[i:i + LOTE]
        placeholders = ",".join("?" for _ in lote)
        cur.execute(f"SELECT ARTICULO_ID, NOMBRE FROM ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, nombre in cur.fetchall():
            nombres[aid] = (nombre or "").strip()
        cur.execute(f"SELECT ARTICULO_ID, CLAVE_ARTICULO FROM CLAVES_ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, clave in cur.fetchall():
            if aid not in claves and clave:
                claves[aid] = clave
        tasas = tasas_iva_articulos(cur, lote)
        cur.execute(f"SELECT ARTICULO_ID, PRECIO FROM PRECIOS_ARTICULOS WHERE ARTICULO_ID IN ({placeholders})", tuple(lote))
        for aid, precio in cur.fetchall():
            if aid not in precios and precio is not None:
                precios[aid] = round(float(precio) * (1 + tasas.get(aid, 16.0) / 100), 2)

    con.close()

    resultado = []
    for almacen_id, articulo_id, existencia, valor in filas_cc:
        existencia = float(existencia or 0)
        costo_unitario = (float(valor or 0) / existencia) if existencia else None
        resultado.append({
            "almacen_id": almacen_id,
            "almacen_nombre": nombres_almacen.get(almacen_id, "Sin nombre"),
            "articulo_id": articulo_id,
            "nombre": nombres.get(articulo_id, "(sin nombre)"),
            "clave": claves.get(articulo_id),
            "existencia": existencia,
            "costo_unitario": costo_unitario,
            "precio_venta": precios.get(articulo_id),
        })
    return resultado


def obtener_corte_dia_sucursal(config: dict, sucursal_id: int, almacen_id: int = None,
                                fecha_inicio: str = None, fecha_fin: str = None):
    """Corte del día especial (pensado originalmente para la sucursal
    EVENTOS, pero sirve para cualquiera): separa en 3 bloques —
    1) Ventas de Punto de Venta REALES (documentos que NO traen la línea
       "ANTICIPO"), con su desglose de forma de cobro.
    2) Anticipos (documentos que SÍ traen la línea "ANTICIPO"), con SU
       PROPIO desglose de forma de cobro — nunca se mezcla con el bloque 1,
       ni en el total ni en las formas de cobro, porque un anticipo es un
       cobro adelantado, no una venta consumada.
    3) Total generado en Pedidos ese mismo rango — reutiliza
       obtener_pedidos_pendientes_por_sucursal tal cual (mismo criterio
       recién corregido: ESTATUS='P', PRECIO_TOTAL_NETO real con descuento).

    La separación venta/anticipo se hace por DOCUMENTO completo (si el
    ticket de Punto de Venta trae la línea ANTICIPO, TODO su cobro —
    todas sus formas de pago — se cuenta como anticipo, no solo esa
    línea) — así nunca se mezclan las formas de cobro entre los 2 bloques."""
    con = _conectar(config)
    cur = con.cursor()

    condiciones = ["p.SUCURSAL_ID = ?", "p.FECHA_HORA_CANCELACION IS NULL"]
    parametros = [sucursal_id]
    if almacen_id:
        condiciones.append("p.ALMACEN_ID = ?")
        parametros.append(almacen_id)
    if fecha_inicio:
        condiciones.append("p.FECHA >= ?")
        parametros.append(fecha_inicio)
    if fecha_fin:
        condiciones.append("p.FECHA < ?")
        parametros.append(fecha_fin)
    condicion_sql = " AND ".join(condiciones)

    cur.execute(f"""
        SELECT DISTINCT p.DOCTO_PV_ID
        FROM DOCTOS_PV p
        JOIN DOCTOS_PV_DET d ON d.DOCTO_PV_ID = p.DOCTO_PV_ID
        JOIN ARTICULOS a ON a.ARTICULO_ID = d.ARTICULO_ID
        WHERE {condicion_sql} AND a.NOMBRE = 'ANTICIPO'
    """, tuple(parametros))
    doctos_anticipo = {fila[0] for fila in cur.fetchall()}

    cur.execute(f"""
        SELECT p.DOCTO_PV_ID, fc.NOMBRE, fcd.IMPORTE, p.IMPORTE_NETO, p.TOTAL_IMPUESTOS
        FROM DOCTOS_PV p
        LEFT JOIN FORMAS_COBRO_DOCTOS fcd ON fcd.DOCTO_ID = p.DOCTO_PV_ID AND fcd.NOM_TABLA_DOCTOS = 'DOCTOS_PV'
        LEFT JOIN FORMAS_COBRO fc ON fc.FORMA_COBRO_ID = fcd.FORMA_COBRO_ID
        WHERE {condicion_sql}
    """, tuple(parametros))
    filas_cobro = cur.fetchall()
    con.close()

    ventas_por_forma, anticipos_por_forma = {}, {}
    for docto_id, forma_cobro, importe, importe_neto, total_impuestos in filas_cobro:
        if importe is not None:
            monto = float(importe)
            forma_cobro = (forma_cobro or "Sin especificar").strip()
        else:
            # Este documento no tiene ninguna fila en FORMAS_COBRO_DOCTOS
            # (confirmado con un caso real: pasa con ventas de la sucursal
            # EVENTOS) — antes esto hacía que la venta completa
            # desapareciera del corte. Como respaldo se usa el importe real
            # del documento (IMPORTE_NETO + TOTAL_IMPUESTOS, confirmado a
            # mano que sí coincide con el total que muestra Microsip).
            monto = float(importe_neto or 0) + float(total_impuestos or 0)
            forma_cobro = "Sin forma de cobro registrada"
        destino = anticipos_por_forma if docto_id in doctos_anticipo else ventas_por_forma
        destino[forma_cobro] = destino.get(forma_cobro, 0.0) + monto

    def _a_lista(diccionario):
        return [
            {"forma_cobro": k, "importe": round(v, 2)}
            for k, v in sorted(diccionario.items(), key=lambda kv: -kv[1])
        ]

    # Pedidos generados en el mismo rango/sucursal/almacén — mismo criterio
    # ya corregido (ESTATUS='P', PRECIO_TOTAL_NETO con descuento real), con
    # las 2 cifras (sin/con IVA).
    datos_pedidos = obtener_pedidos_pendientes_por_sucursal(config, sucursal_id, fecha_inicio, fecha_fin, almacen_id)
    total_pedidos_sin_iva = round(sum(p["total_pedido_sin_iva"] for p in datos_pedidos["pedidos"]), 2)
    total_pedidos_con_iva = round(sum(p["total_pedido_con_iva"] for p in datos_pedidos["pedidos"]), 2)

    return {
        "ventas_pv": {"total": round(sum(ventas_por_forma.values()), 2), "por_forma_cobro": _a_lista(ventas_por_forma)},
        "anticipos": {"total": round(sum(anticipos_por_forma.values()), 2), "por_forma_cobro": _a_lista(anticipos_por_forma)},
        "pedidos": {"total_sin_iva": total_pedidos_sin_iva, "total_con_iva": total_pedidos_con_iva, "num_pedidos": len(datos_pedidos["pedidos"])},
    }
