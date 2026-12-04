"""Colores de tapicería (u otras imágenes) que acompañan a la cotización.

El administrador sube las imágenes en Checador de precio → Cotizaciones →
Más opciones → ⚙️ Configuraciones. Al mandar la cotización por WhatsApp el
mensaje lleva una liga pública (/colores/<token>) con la galería.
"""
import base64
import html
import io
import secrets

import db

MAX_LADO = 1600


def _token(cur, empresa_id):
    cur.execute("SELECT colores_token FROM empresas WHERE id = %s", (empresa_id,))
    row = cur.fetchone()
    tok = row and row.get("colores_token")
    if not tok:
        tok = secrets.token_urlsafe(9)
        cur.execute("UPDATE empresas SET colores_token = %s WHERE id = %s", (tok, empresa_id))
    return tok


def configuracion(empresa_id):
    conn = db.get_connection()
    cur = conn.cursor()
    tok = _token(cur, empresa_id)
    cur.execute("SELECT colores_titulo FROM empresas WHERE id = %s", (empresa_id,))
    titulo = (cur.fetchone() or {}).get("colores_titulo") or "Colores de tapicería"
    cur.execute("SELECT id, titulo, orden FROM cotizacion_colores WHERE empresa_id = %s ORDER BY orden, id", (empresa_id,))
    imgs = [dict(r) for r in cur.fetchall()]
    conn.commit()
    cur.close(); conn.close()
    return {"titulo": titulo, "token": tok, "ruta": f"/colores/{tok}", "imagenes": imgs}


def _a_jpg(datos_base64):
    from PIL import Image, ImageOps
    crudo = base64.b64decode(datos_base64.split(",", 1)[-1])
    if len(crudo) > 15 * 1024 * 1024:
        raise ValueError("La imagen pesa más de 15 MB.")
    try:
        img = Image.open(io.BytesIO(crudo))
        img = ImageOps.exif_transpose(img)
    except Exception:
        raise ValueError("El archivo no es una imagen válida (usa JPG o PNG).")
    if img.mode in ("RGBA", "LA", "P"):
        fondo = Image.new("RGB", img.size, (255, 255, 255))
        img = img.convert("RGBA")
        fondo.paste(img, mask=img.split()[-1])
        img = fondo
    img = img.convert("RGB")
    img.thumbnail((MAX_LADO, MAX_LADO))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85, optimize=True)
    return base64.b64encode(out.getvalue()).decode()


def agregar(empresa_id, usuario_id, titulo, imagen_base64):
    jpg = _a_jpg(imagen_base64)
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(MAX(orden), 0) + 1 AS o FROM cotizacion_colores WHERE empresa_id = %s", (empresa_id,))
    orden = cur.fetchone()["o"]
    cur.execute("""INSERT INTO cotizacion_colores (empresa_id, titulo, imagen_base64, orden, creado_por_id, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, (titulo or "").strip()[:80], jpg, orden, usuario_id, db.ahora().isoformat(timespec="seconds")))
    nid = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return nid


def editar(empresa_id, imagen_id, titulo):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE cotizacion_colores SET titulo = %s WHERE id = %s AND empresa_id = %s", ((titulo or "").strip()[:80], imagen_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


def ordenar(empresa_id, ids):
    conn = db.get_connection()
    cur = conn.cursor()
    for i, iid in enumerate(ids, 1):
        cur.execute("UPDATE cotizacion_colores SET orden = %s WHERE id = %s AND empresa_id = %s", (i, int(iid), empresa_id))
    conn.commit()
    cur.close(); conn.close()


def quitar(empresa_id, imagen_id):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM cotizacion_colores WHERE id = %s AND empresa_id = %s", (imagen_id, empresa_id))
    n = cur.rowcount
    conn.commit()
    cur.close(); conn.close()
    return n > 0


def guardar_titulo(empresa_id, titulo):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE empresas SET colores_titulo = %s WHERE id = %s", ((titulo or "").strip()[:80] or None, empresa_id))
    conn.commit()
    cur.close(); conn.close()


# ---------------- Público (sin login) ----------------
def _empresa_por_token(cur, token):
    cur.execute("SELECT id, nombre, colores_titulo FROM empresas WHERE colores_token = %s", (token,))
    r = cur.fetchone()
    return dict(r) if r else None


def imagen_publica(token, imagen_id):
    conn = db.get_connection()
    cur = conn.cursor()
    emp = _empresa_por_token(cur, token)
    row = None
    if emp:
        cur.execute("SELECT imagen_base64 FROM cotizacion_colores WHERE id = %s AND empresa_id = %s", (imagen_id, emp["id"]))
        row = cur.fetchone()
    cur.close(); conn.close()
    return base64.b64decode(row["imagen_base64"]) if row else None


def pagina_publica(token, base=""):
    conn = db.get_connection()
    cur = conn.cursor()
    emp = _empresa_por_token(cur, token)
    imgs = []
    if emp:
        cur.execute("SELECT id, titulo FROM cotizacion_colores WHERE empresa_id = %s ORDER BY orden, id", (emp["id"],))
        imgs = [dict(r) for r in cur.fetchall()]
    cur.close(); conn.close()
    if not emp:
        return None
    e = html.escape
    titulo = emp.get("colores_titulo") or "Colores de tapicería"
    tarjetas = ""
    for i in imgs:
        src = f"/colores/{e(token)}/img/{i['id']}.jpg"
        pie = f"<figcaption>{e(i['titulo'])}</figcaption>" if i["titulo"] else ""
        tarjetas += f'<figure><a href="{src}" target="_blank"><img loading="lazy" src="{src}" alt="{e(i["titulo"] or titulo)}"></a>{pie}</figure>'
    tarjetas = tarjetas or '<p class="vacio">Por ahora no hay imágenes.</p>'
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)} · {e(emp['nombre'] or '')}</title>
<meta property="og:title" content="{e(titulo)}">
<meta property="og:description" content="{e(emp['nombre'] or '')} · {len(imgs)} opciones">
{f'<meta property="og:image" content="{e(base)}/colores/{e(token)}/img/{imgs[0]["id"]}.jpg">' if imgs else ''}
<style>
body{{margin:0;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;background:#f4f4f5;color:#222}}
header{{background:#fff;padding:18px 16px;border-bottom:3px solid #D8192F;text-align:center}}
header h1{{margin:0;font-size:22px}} header p{{margin:4px 0 0;color:#666;font-size:14px}}
main{{max-width:1100px;margin:0 auto;padding:16px;display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:14px}}
figure{{margin:0;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.12)}}
figure img{{width:100%;display:block}} figcaption{{padding:8px 10px;font-weight:600;text-align:center}}
.vacio{{grid-column:1/-1;text-align:center;color:#777}}
footer{{text-align:center;color:#888;font-size:12px;padding:16px}}
</style></head><body>
<header><h1>{e(titulo)}</h1><p>{e(emp['nombre'] or '')} · toca una imagen para verla completa</p></header>
<main>{tarjetas}</main>
<footer>{e(emp['nombre'] or '')}</footer>
</body></html>"""
