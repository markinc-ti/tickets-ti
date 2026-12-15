# -*- coding: utf-8 -*-
"""Velocidad: las conexiones a la base (Neon) se reusan en un pool en vez de abrir una nueva por consulta (/api/meta pasaba de 8 s)."""
import os, sys

NOMBRE = 'fix_velocidad_pool_conexiones'
CARPETA = 'tickets-ti'
MARCA = 'backend/db.py'

ARCHIVOS = {
 "backend/db.py": [
  [
   "_CATEGORIAS_INICIALES = [\"hardware\", \"software\", \"red\", \"accesos\", \"otro\"]\n\n\ndef get_connection():\n    if not DATABASE_URL:\n        raise RuntimeError(\n            \"Falta la variable de entorno DATABASE_URL (la cadena de conexión de tu base \"\n            \"Postgres en Neon/Supabase). La app no puede guardar nada sin ella.\"\n        )\n    # connect_timeout: si la base de datos no responde (por ejemplo si Neon\n    # está despertando de estar suspendida y tarda de más, o hay un\n    # problema de red), esto falla con un error claro en unos segundos en\n    # vez de dejar la conexión colgada indefinidamente -- eso era lo que\n    # podía trabar TODO el arranque de la app (y el deploy en Render) sin\n    # ningún mensaje de error en el log.\n    return psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor, connect_timeout=20)\n\n\ndef init_db():",
   "_CATEGORIAS_INICIALES = [\"hardware\", \"software\", \"red\", \"accesos\", \"otro\"]\n\n\n# ---- Pool de conexiones (2 dic 2026) ----\n# Antes cada consulta abría una conexión NUEVA a Neon (SSL + login: 200-400 ms cada una) y /api/meta, que hace\n# ~25 consultas, tardaba 8 segundos. Ahora las conexiones se reusan: conn.close() la regresa al pool (con rollback\n# de lo que no se confirmó, igual que antes al cerrar). Si el pool está lleno, se abre una conexión normal.\n# DB_POOL=0 en Render lo apaga (vuelve a lo de antes); DB_POOL_MAX cambia el tamaño.\nimport threading as _threading\nimport time as _time\nfrom psycopg2.extensions import TRANSACTION_STATUS_IDLE as _TX_IDLE\n\n_POOL = None\n_POOL_LOCK = _threading.Lock()\n_POOL_MAX = int(os.getenv(\"DB_POOL_MAX\", \"15\") or 15)\n_POOL_REVISAR_SEG = 60          # si la conexión estuvo quieta más de esto, se prueba antes de usarla\n_ULTIMO_USO = {}\n\n\ndef _conectar_directo():\n    # connect_timeout: si la base de datos no responde (por ejemplo si Neon\n    # está despertando de estar suspendida y tarda de más, o hay un\n    # problema de red), esto falla con un error claro en unos segundos en\n    # vez de dejar la conexión colgada indefinidamente -- eso era lo que\n    # podía trabar TODO el arranque de la app (y el deploy en Render) sin\n    # ningún mensaje de error en el log.\n    return psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor, connect_timeout=20,\n                            keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3)\n\n\nclass _Pool:\n    \"\"\"Guarda hasta _POOL_MAX conexiones libres para reusarlas (el pool de psycopg2 cierra las que pasan del mínimo).\"\"\"\n    def __init__(self, maximo):\n        self.maximo = maximo\n        self.libres = []\n        self.prestadas = 0\n        self.lock = _threading.Lock()\n\n    def getconn(self):\n        with self.lock:\n            if self.libres:\n                self.prestadas += 1\n                return self.libres.pop()\n            if self.prestadas >= self.maximo:\n                return None        # lleno: el que llama abre una conexión normal\n            self.prestadas += 1\n        try:\n            return _conectar_directo()\n        except Exception:\n            with self.lock:\n                self.prestadas -= 1\n            raise\n\n    def putconn(self, c, close=False):\n        with self.lock:\n            self.prestadas = max(0, self.prestadas - 1)\n            if not close and not c.closed and len(self.libres) < self.maximo:\n                self.libres.append(c)\n                return\n        try:\n            c.close()\n        except Exception:\n            pass\n\n\ndef _el_pool():\n    global _POOL\n    if _POOL is None:\n        with _POOL_LOCK:\n            if _POOL is None:\n                _POOL = _Pool(_POOL_MAX)\n    return _POOL\n\n\nclass _ConexionDelPool:\n    \"\"\"Se usa igual que una conexión de psycopg2; close() la regresa al pool en vez de cerrarla.\"\"\"\n    __slots__ = (\"_c\", \"_p\", \"_cerrada\")\n\n    def __init__(self, c, p):\n        object.__setattr__(self, \"_c\", c)\n        object.__setattr__(self, \"_p\", p)\n        object.__setattr__(self, \"_cerrada\", False)\n\n    def __getattr__(self, nombre):\n        return getattr(self._c, nombre)\n\n    def __setattr__(self, nombre, valor):\n        setattr(self._c, nombre, valor)\n\n    def __enter__(self):\n        self._c.__enter__()\n        return self\n\n    def __exit__(self, *a):\n        return self._c.__exit__(*a)\n\n    def close(self):\n        if self._cerrada:\n            return\n        object.__setattr__(self, \"_cerrada\", True)\n        c, p = self._c, self._p\n        try:\n            if c.closed:\n                p.putconn(c, close=True)\n                return\n            if c.get_transaction_status() != _TX_IDLE:\n                c.rollback()      # lo que no se confirmó se pierde, igual que al cerrar\n            if c.autocommit:\n                c.autocommit = False\n            _ULTIMO_USO[id(c)] = _time.monotonic()\n            p.putconn(c)\n        except Exception:\n            try:\n                p.putconn(c, close=True)\n            except Exception:\n                pass\n\n    def __del__(self):\n        try:\n            self.close()   # si alguien olvidó cerrarla, regresa al pool\n        except Exception:\n            pass\n\n\ndef get_connection(directa=False):\n    if not DATABASE_URL:\n        raise RuntimeError(\n            \"Falta la variable de entorno DATABASE_URL (la cadena de conexión de tu base \"\n            \"Postgres en Neon/Supabase). La app no puede guardar nada sin ella.\"\n        )\n    if directa or os.getenv(\"DB_POOL\", \"1\") == \"0\":\n        return _conectar_directo()\n    p = _el_pool()\n    for _ in range(3):\n        c = p.getconn()\n        if c is None:\n            return _conectar_directo()   # pool lleno: conexión normal (se cierra al terminar)\n        if c.closed:\n            p.putconn(c, close=True)\n            continue\n        if _time.monotonic() - _ULTIMO_USO.get(id(c), 0) > _POOL_REVISAR_SEG:\n            # Neon puede cortar conexiones quietas: se prueba antes de usarla\n            try:\n                cur = c.cursor(); cur.execute(\"SELECT 1\"); cur.close(); c.rollback()\n            except Exception:\n                try:\n                    p.putconn(c, close=True)\n                except Exception:\n                    pass\n                continue\n        return _ConexionDelPool(c, p)\n    return _conectar_directo()\n\n\ndef init_db():"
  ],
  [
   "\ndef hist_candado():\n    \"\"\"Candado de Postgres para que, si hay varios procesos del servidor, solo uno revise Microsip a la vez.\n    Regresa la conexión que lo sostiene (cerrarla lo suelta) o None si otro proceso ya lo tiene.\"\"\"\n    conn = get_connection()\n    cur = conn.cursor()\n    cur.execute(\"SELECT pg_try_advisory_lock(7740021) AS ok\")\n    ok = cur.fetchone()[\"ok\"]",
   "\ndef hist_candado():\n    \"\"\"Candado de Postgres para que, si hay varios procesos del servidor, solo uno revise Microsip a la vez.\n    Regresa la conexión que lo sostiene (cerrarla lo suelta) o None si otro proceso ya lo tiene.\n    Conexión directa (fuera del pool): el candado vive mientras viva la conexión.\"\"\"\n    conn = get_connection(directa=True)\n    cur = conn.cursor()\n    cur.execute(\"SELECT pg_try_advisory_lock(7740021) AS ok\")\n    ok = cur.fetchone()[\"ok\"]"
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
