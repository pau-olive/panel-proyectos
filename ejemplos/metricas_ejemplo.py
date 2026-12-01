#!/usr/bin/env python3
"""Ejemplo de comando para PANEL_METRICAS_CMD.

El panel lo ejecuta en cada refresco y pinta el JSON que imprime en la ficha del proyecto
cuyo id coincide con "proyecto". Aquí se cuentan filas de una tabla SQLite; cambia la
consulta por la de tu base de datos (Postgres con psql, una API, un CSV...).

Uso:  PANEL_METRICAS_CMD="python3 ejemplos/metricas_ejemplo.py ruta/a/tienda.sqlite"
"""
import json
import sqlite3
import sys


def main():
    ruta = sys.argv[1] if len(sys.argv) > 1 else ""
    salida = {"proyecto": "tienda", "titulo": "Estado de la base de datos", "tarjetas": [], "avisos": []}
    try:
        con = sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
        total, con_ean = con.execute(
            "SELECT count(*), count(*) FILTER (WHERE ean IS NOT NULL AND ean <> '') FROM productos"
        ).fetchone()
        pct = round(con_ean / total * 100, 1) if total else 0
        salida["tarjetas"] = [
            {"l": "Productos", "v": f"{total:,}".replace(",", "."), "n": "", "nivel": ""},
            {"l": "Con código de barras", "v": f"{pct}%", "n": "objetivo 60 %",
             "nivel": "ok" if pct >= 60 else "bad"},
        ]
        if pct < 60:
            salida["avisos"].append(f"Código de barras al {pct} %: por debajo del objetivo.")
    except Exception as e:
        salida = {"proyecto": "tienda", "error": f"No se pudo leer la base de datos: {e}"}
    print(json.dumps(salida, ensure_ascii=False))


if __name__ == "__main__":
    main()
