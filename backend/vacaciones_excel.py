"""Lee el Excel "CONTROL DE VACACIONES DEL PERSONAL" que lleva RH (Mark Inc) para cargar los días de
vacaciones de cada empleado en la app (RH → Vacaciones → 📋 Días por empleado → 📥 Subir Excel).

Las columnas se reconocen por su encabezado (no por su posición), así que el mismo formato con columnas
movidas o con otras quincenas sigue funcionando. De cada renglón sale:
  - dias: "Días vacaciones REALES acumuladas" (lo que hoy tiene disponible; si no viene, las acumuladas).
  - detalle: todo lo demás. Una parte la ve el empleado (ver CAMPOS_EMPLEADO) y el resto solo RH.
"""
import datetime
import difflib
import io
import re
import unicodedata

# Lo que el empleado ve de su renglón; lo demás (días por ley, área, disfrutadas, quincenas, notas…) es dato de RH.
CAMPOS_EMPLEADO = ("corte", "fecha_ingreso", "antiguedad", "aniversario", "vence_actual",
                   "pendientes_anterior", "vence_anterior")

_VACIAS = {"DE", "DEL", "LA", "LAS", "LOS", "Y"}


def _sin_acentos(s):
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii")


def _clave(s):
    return re.sub(r"\s+", " ", _sin_acentos(s).lower()).strip()


def _tokens(s):
    s = re.sub(r"[^A-Z0-9 ]", " ", _sin_acentos(s).upper())
    return [t for t in s.split() if t not in _VACIAS]


def parecido(a, b):
    """0..1: qué tanto se parecen dos nombres (palabras en común, sin importar el orden ni acentos)."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    sa, sb = set(ta), set(tb)
    comun = len(sa & sb)
    ratio = difflib.SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    cubre = comun / min(len(sa), len(sb))
    jacc = comun / len(sa | sb)
    return round(max(ratio if ratio >= 0.85 else 0, jacc, cubre * 0.92 if comun >= 2 else 0), 3)


def _fecha(v):
    if isinstance(v, datetime.datetime):
        return v.date().isoformat()
    if isinstance(v, datetime.date):
        return v.isoformat()
    t = str(v or "").strip()
    m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})$", t)
    if m:
        d, mth, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y += 2000 if y < 100 else 0
        try:
            return datetime.date(y, mth, d).isoformat()
        except ValueError:
            return None
    return None


def _num(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        n = float(str(v).strip().replace(",", "."))
    except ValueError:
        return None
    return int(n) if n == int(n) else round(n, 2)


def _campo(enc):
    """Encabezado del Excel → nombre del dato (o None si no es una columna conocida)."""
    k = _clave(enc)
    if not k:
        return None
    if k.startswith("sucursal") or k == "area":
        return "area"
    if k == "nombre" or k.startswith("nombre "):
        return "nombre"
    if "ingreso" in k:
        return "fecha_ingreso"
    if "aniversario" in k:
        return "aniversario"
    if "antiguedad" in k:
        return "antiguedad"
    if "reales" in k:
        return "disponibles"
    if "lft" in k or ("dias de vacaciones" in k and "periodo actual" in k):
        return "dias_ley"
    if "disfrutadas" in k:
        return "disfrutadas"
    if "pendientes" in k and "anterior" in k:
        return "pendientes_anterior"
    if "acumuladas" in k:
        return "acumuladas"
    if ("limite" in k or "vencimiento" in k) and "anterior" in k:
        return "vence_anterior"
    if "para vencer" in k:
        return "dias_por_vencer_nuevo"
    if "limite" in k and "actual" in k:
        return "vence_actual"
    if k.startswith("total"):
        return "total_quincenas"
    if k.startswith("del "):
        return "quincena"
    return "otro"


FECHAS = {"fecha_ingreso", "aniversario", "vence_anterior", "vence_actual"}
NUMEROS = {"antiguedad", "dias_ley", "disfrutadas", "pendientes_anterior", "acumuladas", "dias_por_vencer_nuevo",
           "total_quincenas", "disponibles"}


def dias_lft(anios):
    """Días de vacaciones por ley (LFT, reforma 2023) según los años cumplidos."""
    if not anios or anios < 1:
        return 0
    if anios <= 5:
        return 10 + 2 * anios
    return 22 + 2 * ((anios - 6) // 5)


def _mas_anios(f, n):
    try:
        return f.replace(year=f.year + n)
    except ValueError:            # 29 de febrero
        return f.replace(year=f.year + n, day=28)


def _anios_entre(a, b):
    return b.year - a.year - ((b.month, b.day) < (a.month, a.day))


def conciliar(det):
    """Deja coherente el renglón con la fecha de ingreso y la fecha de corte (no toca los días disponibles):
    antigüedad, días por ley, aniversario vigente, vencimientos (periodo actual = aniversario + 1 año;
    periodo anterior = aniversario + 180 días), días del periodo anterior (se gastan primero los más viejos)
    y el total de quincenas. Lo que cambie queda anotado en det["conciliacion"] (solo RH)."""
    cambios = []

    def poner(campo, valor, etiqueta):
        antes = det.get(campo)
        if antes != valor and not (antes in (None, 0) and valor in (None, 0)):
            det[campo] = valor
            cambios.append(f"{etiqueta}: {antes if antes is not None else '—'} → {valor if valor is not None else '—'}")

    total = sum(q["dias"] for q in det.get("quincenas") or [])
    if det.get("total_quincenas") is not None or total:
        poner("total_quincenas", total, "Total de quincenas")
    try:
        ingreso = datetime.date.fromisoformat(det["fecha_ingreso"]) if det.get("fecha_ingreso") else None
        corte = datetime.date.fromisoformat(det["corte"]) if det.get("corte") else datetime.date.today()
    except ValueError:
        ingreso = None
    if ingreso:
        anios = max(_anios_entre(ingreso, corte), 0)
        poner("antiguedad", anios, "Antigüedad")
        poner("dias_ley", dias_lft(anios), "Días por ley")
        calc = _mas_anios(ingreso, anios if anios >= 1 else 1)
        try:
            dado = datetime.date.fromisoformat(det["aniversario"]) if det.get("aniversario") else None
        except ValueError:
            dado = None
        # Unos días de diferencia los respeta (RH sabe por qué); un año o un mes equivocado se corrige.
        aniv = dado if dado and abs((dado - calc).days) <= 31 else calc
        poner("aniversario", aniv.isoformat(), "Aniversario vigente")
        for campo, valor, etiqueta in (("vence_actual", _mas_anios(aniv, 1), "Vencen periodo actual"),
                                       ("vence_anterior", aniv + datetime.timedelta(days=180), "Vencen periodo anterior")):
            try:
                previo = datetime.date.fromisoformat(det[campo]) if det.get(campo) else None
            except ValueError:
                previo = None
            if not previo or abs((previo - valor).days) > 2:      # 1 o 2 días de diferencia (año bisiesto) se respetan
                poner(campo, valor.isoformat(), etiqueta)
        if anios >= 1 and det.get("disponibles") is not None:
            poner("pendientes_anterior", max(det["disponibles"] - det["dias_ley"], 0), "Pendientes del periodo anterior")
    if cambios:
        det["conciliacion"] = cambios
    return cambios


def leer(contenido):
    """Bytes del .xlsx → {"corte": "AAAA-MM-DD"|None, "titulo": str, "filas": [{fila, nombre, dias, detalle}]}."""
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(contenido), data_only=True, read_only=True)
    except Exception:
        raise ValueError("No se pudo abrir el archivo: súbelo como Excel (.xlsx).")
    ws = wb.worksheets[0]
    filas = list(ws.iter_rows(values_only=True))
    wb.close()
    # Renglón de encabezados: el primero que tenga una celda "Nombre".
    i_enc = next((i for i, f in enumerate(filas[:30]) if any(_clave(c) == "nombre" for c in f if c is not None)), None)
    if i_enc is None:
        raise ValueError('No encontré la columna "Nombre" en la primera hoja del Excel.')
    encabezados = list(filas[i_enc])
    campos = [_campo(e) for e in encabezados]
    if "disponibles" not in campos and "acumuladas" not in campos:
        raise ValueError('No encontré la columna de días disponibles ("Días vacaciones REALES acumuladas…").')
    titulo, corte = "", None
    for f in filas[:i_enc]:
        for c in f:
            if isinstance(c, str) and c.strip():
                titulo = titulo or c.strip()
                m = re.search(r"actualizado al:?\s*([\d/\-]+)", _clave(c))
                if m:
                    corte = _fecha(m.group(1))
    ultimo_con_encabezado = max(i for i, c in enumerate(campos) if c)
    salida = []
    for n, f in enumerate(filas[i_enc + 1:], start=i_enc + 2):
        f = list(f) + [None] * (len(campos) - len(f))
        nombre = next((str(v).strip() for c, v in zip(campos, f) if c == "nombre" and v), "")
        if not nombre:
            continue
        det = {"corte": corte, "quincenas": [], "notas": []}
        for j, v in enumerate(f):
            c = campos[j] if j < len(campos) else None
            if c in (None, "nombre", "otro") and (j > ultimo_con_encabezado or c == "otro"):
                if v not in (None, "") and str(v).strip():
                    det["notas"].append(str(_num(v) if _num(v) is not None and not isinstance(v, str) else v).strip())
                continue
            if c is None or c == "nombre":
                continue
            if c == "quincena":
                if _num(v):
                    det["quincenas"].append({"periodo": str(encabezados[j]).strip(), "dias": _num(v)})
            elif c in FECHAS:
                det[c] = _fecha(v)
            elif c in NUMEROS:
                det[c] = _num(v)
            elif c == "area":
                det["area"] = str(v).strip() if v not in (None, "") else None
        if det.get("disponibles") is None:
            det["disponibles"] = det.get("acumuladas")
        conciliar(det)
        dias = det.get("disponibles")
        salida.append({"fila": n, "nombre": nombre, "dias": dias if dias is not None else 0, "detalle": det})
    if not salida:
        raise ValueError("El Excel no trae ningún empleado debajo de los encabezados.")
    return {"corte": corte, "titulo": titulo, "filas": salida}


def emparejar(filas, personas):
    """A cada renglón le busca la persona de la app con el nombre más parecido.
    coincidencia: "exacta" (≥0.95), "probable" (≥0.6, sin empate) o "ninguna"."""
    usados = {}
    for r in filas:
        puntos = sorted(((parecido(r["nombre"], p["nombre_completo"]), p) for p in personas), key=lambda x: -x[0])
        mejor = puntos[0] if puntos else (0, None)
        empate = len(puntos) > 1 and puntos[1][0] == mejor[0]
        if mejor[1] and mejor[0] >= 0.6 and not empate:
            r["usuario_id"] = mejor[1]["id"]
            r["usuario_nombre"] = mejor[1]["nombre_completo"]
            r["coincidencia"] = "exacta" if mejor[0] >= 0.95 else "probable"
            r["puntos"] = mejor[0]
            usados.setdefault(mejor[1]["id"], []).append(r)
        else:
            r["usuario_id"], r["usuario_nombre"], r["coincidencia"], r["puntos"] = None, None, "ninguna", mejor[0]
    # Si dos renglones cayeron en la misma persona, se queda solo el más parecido.
    for lista in usados.values():
        if len(lista) > 1:
            lista.sort(key=lambda r: -r["puntos"])
            for r in lista[1:]:
                r["usuario_id"], r["usuario_nombre"], r["coincidencia"] = None, None, "ninguna"
    return filas


# Datos del control que RH puede editar a mano (RH → Días por empleado → 📄 Datos RH → ✏️ Editar).
CAMPOS_TEXTO = ("area",)
CAMPOS_FECHA = ("corte", "fecha_ingreso", "aniversario", "vence_actual", "vence_anterior")
CAMPOS_NUMERO = ("antiguedad", "dias_ley", "pendientes_anterior", "disfrutadas", "acumuladas", "dias_por_vencer_nuevo",
                 "total_quincenas")
CAMPOS_LISTA = ("quincenas", "notas")
CAMPOS_VISIBLES = CAMPOS_TEXTO + CAMPOS_FECHA + CAMPOS_NUMERO + CAMPOS_LISTA


def limpiar_edicion(nuevo, previo):
    """Valida lo que RH editó a mano y lo junta con lo que ya había (conserva la conciliación del Excel).
    nuevo["visibles"]: los campos que verá el empleado (si no viene, se queda lo de antes o lo de siempre)."""
    det = dict(previo or {})
    for k in CAMPOS_TEXTO:
        if k in nuevo:
            v = str(nuevo[k] or "").strip()[:150]
            det[k] = v or None
    for k in CAMPOS_FECHA:
        if k in nuevo:
            v = str(nuevo[k] or "").strip()
            if v:
                try:
                    datetime.date.fromisoformat(v)
                except ValueError:
                    raise ValueError(f"Fecha inválida en {k}: {v}")
            det[k] = v or None
    for k in CAMPOS_NUMERO:
        if k in nuevo:
            v = nuevo[k]
            if v in (None, ""):
                det[k] = None
                continue
            n = _num(v)
            if n is None or n < -400 or n > 400:
                raise ValueError(f"Número inválido en {k}: {v}")
            det[k] = n
    if "quincenas" in nuevo:
        qs = []
        for q in (nuevo["quincenas"] or [])[:30]:
            periodo = str((q or {}).get("periodo") or "").strip()[:80]
            dias = _num((q or {}).get("dias"))
            if periodo and dias:
                qs.append({"periodo": periodo, "dias": dias})
        det["quincenas"] = qs
    if "notas" in nuevo:
        det["notas"] = [str(n).strip()[:400] for n in (nuevo["notas"] or [])[:15] if str(n or "").strip()]
    if "visibles" in nuevo:
        det["visibles"] = [k for k in (nuevo["visibles"] or []) if k in CAMPOS_VISIBLES]
    return det


def para_empleado(detalle):
    """Solo la parte del renglón que ve el empleado: la que RH marcó con 👁️ (o la de siempre)."""
    if not detalle:
        return None
    visibles = detalle.get("visibles")
    if visibles is None:
        visibles = CAMPOS_EMPLEADO
    salida = {k: detalle.get(k) for k in visibles if k in CAMPOS_VISIBLES}
    salida["visibles"] = [k for k in visibles if k in CAMPOS_VISIBLES]
    return salida
