"""Posponer la entrega de un pedido (consulta "Pedidos: % pagado…" del Dashboard).

La nueva fecha y el motivo se guardan en tickets-ti (no se escribe en Microsip).
La consulta usa la última posposición como fecha de entrega para el semáforo y
muestra el historial: quién la movió, de qué fecha a cuál y por qué.
"""
from datetime import date

import db


def _fecha(v):
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except Exception:
        return None


def guardar(empresa_id, usuario, docto_ve_id, folio, fecha_anterior, fecha_nueva, motivo):
    fn = _fecha(fecha_nueva)
    if not fn:
        raise ValueError("Escribe la nueva fecha de entrega.")
    motivo = (motivo or "").strip()
    if len(motivo) < 3:
        raise ValueError("Escribe el motivo de la posposición.")
    fa = _fecha(fecha_anterior)
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("""INSERT INTO pedido_entrega_posposiciones
                   (empresa_id, docto_ve_id, folio, fecha_anterior, fecha_nueva, motivo, usuario_id, usuario_nombre, creado_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (empresa_id, int(docto_ve_id), (folio or "").strip()[:30], fa.isoformat() if fa else None, fn.isoformat(),
                 motivo[:500], usuario.get("id"), (usuario.get("nombre") or usuario.get("username") or "")[:120], db.ahora()))
    nuevo = cur.fetchone()["id"]
    conn.commit()
    cur.close(); conn.close()
    return {"id": nuevo, "fecha_nueva": fn.isoformat()}


def por_pedido(empresa_id):
    """{docto_ve_id: [posposiciones de la más vieja a la más nueva]}"""
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT docto_ve_id, folio, fecha_anterior, fecha_nueva, motivo, usuario_nombre, creado_en
                   FROM pedido_entrega_posposiciones WHERE empresa_id = %s ORDER BY creado_en, id""", (empresa_id,))
    out = {}
    for r in cur.fetchall():
        out.setdefault(int(r["docto_ve_id"]), []).append({
            "fecha_anterior": r["fecha_anterior"], "fecha_nueva": r["fecha_nueva"], "motivo": r["motivo"],
            "usuario": r["usuario_nombre"] or "", "creado_en": r["creado_en"]})
    cur.close(); conn.close()
    return out
