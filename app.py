#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Panel de proyectos: planning por fases, facturación sencilla y estado del servidor.

Sin dependencias: solo biblioteca estándar de Python 3.9+.
Configuración por variables de entorno (ver .env.example). Con PANEL_DEMO=1 todo lo que
depende del servidor (webs, contenedores, sistema, métricas) se sustituye por datos de ejemplo.
"""
import json
import os
import random
import shutil
import socket
import sqlite3
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))


def _cargar_env(ruta):
    """Lee un .env sencillo (CLAVE=valor) sin pisar variables ya definidas."""
    if not os.path.exists(ruta):
        return
    for ln in open(ruta, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_cargar_env(os.path.join(BASE, ".env"))

DEMO = os.environ.get("PANEL_DEMO", "0").lower() in ("1", "true", "si", "yes")
HOST = os.environ.get("PANEL_HOST", "127.0.0.1")
PORT = int(os.environ.get("PANEL_PORT", "8900"))
TTL = int(os.environ.get("PANEL_TTL", "45"))
PROY_F = os.path.join(BASE, os.environ.get("PANEL_PROYECTOS", "proyectos.json"))
EJEMPLO_F = os.path.join(BASE, "proyectos.ejemplo.json")
HTML_F = os.path.join(BASE, "panel.html")
NPM_DB = os.environ.get("PANEL_NPM_DB", "")
BACKEND_HOST = os.environ.get("PANEL_BACKEND_HOST", "127.0.0.1")
ENLACE_HOST = os.environ.get("PANEL_ENLACE_HOST", "localhost")
DISCOS = os.environ.get("PANEL_DISCOS", "/").split()
METRICAS_CMD = os.environ.get("PANEL_METRICAS_CMD", "")
MAX_CUERPO = 2 * 1024 * 1024

_cache = {"t": 0, "data": None}
_lock = threading.Lock()
_lock_fichero = threading.Lock()
# Las webs propias suelen ir con certificados internos: solo se mide si responden.
_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE


def sh(cmd, t=12):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=t).stdout
    except Exception:
        return ""


# ---------------------------------------------------------------- fuentes reales

def dominios():
    """Webs públicas leídas (solo lectura) de la base de datos de Nginx Proxy Manager."""
    if not NPM_DB:
        return []
    out = []
    try:
        con = sqlite3.connect(f"file:{NPM_DB}?mode=ro", uri=True, timeout=4)
        q = "select domain_names, forward_host, forward_port, enabled from proxy_host"
        vistos = set()
        for names, fh, fp, en in con.execute(q):
            for d in json.loads(names):
                if d in vistos:
                    continue
                vistos.add(d)
                out.append({"dominio": d, "destino": f"{fh}:{fp}", "puerto": fp,
                            "activo": bool(en)})
        con.close()
    except Exception as e:
        out.append({"dominio": f"(no se pudo leer NPM: {e})", "destino": "", "puerto": 0,
                    "activo": False})
    return sorted(out, key=lambda x: x["dominio"])


def contenedores():
    if not shutil.which("docker"):
        return []
    raw = sh("docker ps -a --format '{{.Names}}\t{{.State}}\t{{.Status}}\t{{.Ports}}\t{{.Image}}'")
    out = []
    for ln in raw.strip().splitlines():
        p = ln.split("\t")
        if len(p) < 5:
            continue
        puertos = []
        for seg in p[3].split(","):
            seg = seg.strip()
            if "->" in seg and ":" in seg:
                try:
                    puertos.append(int(seg.split("->")[0].rsplit(":", 1)[1]))
                except Exception:
                    pass
        out.append({"nombre": p[0], "estado": p[1], "detalle": p[2],
                    "puertos": sorted(set(puertos)), "imagen": p[4].split("@")[0]})
    return sorted(out, key=lambda c: (c["estado"] != "running", c["nombre"]))


def tcp_abierto(host, puerto, t=1.5):
    try:
        with socket.create_connection((host, int(puerto)), timeout=t):
            return True
    except Exception:
        return False


def http_estado(url, t=4):
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "panel-proyectos/1.0"})
    try:
        ini = time.time()
        with urllib.request.urlopen(req, timeout=t, context=_ctx) as r:
            return {"code": r.status, "ms": int((time.time() - ini) * 1000)}
    except urllib.error.HTTPError as e:
        return {"code": e.code, "ms": 0}
    except Exception:
        return {"code": 0, "ms": 0}


def sistema():
    try:
        la = os.getloadavg()
    except Exception:
        la = (0, 0, 0)
    mem = {}
    try:
        for ln in open("/proc/meminfo"):
            k, v = ln.split(":", 1)
            mem[k] = int(v.strip().split()[0])
        usada = mem["MemTotal"] - mem["MemAvailable"]
        pct = round(usada / mem["MemTotal"] * 100)
        memtxt = f"{usada // 1048576} / {mem['MemTotal'] // 1048576} GB ({pct} %)"
    except Exception:
        memtxt, pct = "-", 0
    discos = []
    for punto in DISCOS:
        try:
            u = shutil.disk_usage(punto)
            discos.append({"punto": punto, "uso": f"{round(u.used / u.total * 100)}%",
                           "libre": f"{u.free / 1024 ** 3:.0f}G"})
        except Exception:
            pass
    up = sh("uptime -p").strip() or "-"
    return {"carga": f"{la[0]:.2f}", "mem": memtxt, "mem_pct": pct,
            "discos": discos, "uptime": up, "cpus": os.cpu_count() or 0}


def metricas():
    """Métricas extra de un proyecto: un comando externo que imprime JSON.

    Formato: {"proyecto": "<id>", "titulo": "...", "tarjetas": [{"l","v","n","nivel"}],
              "avisos": ["..."]}   (nivel: ok | warn | bad | "")
    """
    if not METRICAS_CMD:
        return None
    try:
        return json.loads(sh(METRICAS_CMD, t=25))
    except Exception as e:
        return {"error": f"PANEL_METRICAS_CMD no devolvió JSON válido: {e}"[:160]}


# ---------------------------------------------------------------- modo demo

def demo_servidor():
    rnd = random.Random(int(time.time() // 60))
    doms = [
        {"dominio": "app.example.com", "destino": "web:3000", "puerto": 3000, "activo": True,
         "http": {"code": 200, "ms": rnd.randint(40, 120)}, "backend": True},
        {"dominio": "api.example.com", "destino": "api:8000", "puerto": 8000, "activo": True,
         "http": {"code": 200, "ms": rnd.randint(20, 90)}, "backend": True},
        {"dominio": "blog.example.com", "destino": "blog:2368", "puerto": 2368, "activo": True,
         "http": {"code": 200, "ms": rnd.randint(60, 200)}, "backend": True},
        {"dominio": "estado.example.com", "destino": "uptime:3001", "puerto": 3001, "activo": True,
         "http": {"code": 200, "ms": rnd.randint(30, 80)}, "backend": True},
        {"dominio": "beta.example.com", "destino": "beta:5173", "puerto": 5173, "activo": False,
         "http": {"code": 0, "ms": 0}, "backend": False},
    ]
    cons = [
        {"nombre": "api", "estado": "running", "detalle": "Up 6 days", "puertos": [8000],
         "imagen": "python:3.12-slim", "vivo": [8000]},
        {"nombre": "blog", "estado": "running", "detalle": "Up 6 days", "puertos": [2368],
         "imagen": "ghost:5", "vivo": [2368]},
        {"nombre": "nginx-proxy-manager", "estado": "running", "detalle": "Up 12 days",
         "puertos": [80, 81, 443], "imagen": "jc21/nginx-proxy-manager", "vivo": [80, 81, 443]},
        {"nombre": "postgres", "estado": "running", "detalle": "Up 12 days (healthy)",
         "puertos": [5432], "imagen": "postgres:16", "vivo": [5432]},
        {"nombre": "uptime-kuma", "estado": "running", "detalle": "Up 3 days", "puertos": [3001],
         "imagen": "louislam/uptime-kuma:1", "vivo": [3001]},
        {"nombre": "web", "estado": "running", "detalle": "Up 2 hours", "puertos": [3000],
         "imagen": "node:22-alpine", "vivo": [3000]},
        {"nombre": "worker-colas", "estado": "running", "detalle": "Up 2 hours", "puertos": [],
         "imagen": "python:3.12-slim", "vivo": []},
        {"nombre": "beta", "estado": "exited", "detalle": "Exited (0) 4 days ago",
         "puertos": [5173], "imagen": "node:22-alpine", "vivo": []},
    ]
    sis = {"carga": f"{rnd.uniform(0.4, 1.8):.2f}", "mem": "11 / 32 GB (34 %)", "mem_pct": 34,
           "discos": [{"punto": "/", "uso": "41%", "libre": "270G"},
                      {"punto": "/datos", "uso": "63%", "libre": "1.4T"}],
           "uptime": "up 12 days, 4 hours", "cpus": 12}
    met = {"proyecto": "tienda", "titulo": "Estado de la base de datos (demo)",
           "tarjetas": [
               {"l": "Productos", "v": "18.240", "n": "6 proveedores", "nivel": ""},
               {"l": "Último import", "v": "1d", "n": "sincroniza cada noche", "nivel": "ok"},
               {"l": "Con código de barras", "v": "48%", "n": "objetivo 60 %", "nivel": "bad"},
               {"l": "Precios válidos", "v": "97%", "n": "el resto se revisa", "nivel": "ok"}],
           "avisos": ["Código de barras al 48 %: por debajo del 60 % no se puede publicar "
                      "en el marketplace."]}
    return doms, cons, sis, met


# ---------------------------------------------------------------- datos

def proyectos():
    if not os.path.exists(PROY_F) and os.path.exists(EJEMPLO_F):
        shutil.copyfile(EJEMPLO_F, PROY_F)
    try:
        return json.load(open(PROY_F, encoding="utf-8"))
    except Exception:
        return {"principales": [], "otros": []}


def guardar_proyectos(cuerpo):
    datos_nuevos = json.loads(cuerpo)
    if not isinstance(datos_nuevos, dict) or not isinstance(datos_nuevos.get("principales"), list):
        raise ValueError("falta la lista 'principales'")
    tmp = PROY_F + ".tmp"
    with _lock_fichero:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(datos_nuevos, f, ensure_ascii=False, indent=2)
        os.replace(tmp, PROY_F)  # escritura atómica: nunca queda un JSON a medias


def recopilar():
    if DEMO:
        doms, cons, sis, met = demo_servidor()
    else:
        doms, cons = dominios(), contenedores()

        def chk_dom(d):
            d["http"] = http_estado(f"https://{d['dominio']}")
            if d["http"]["code"] == 0:
                d["http"] = http_estado(f"http://{d['dominio']}")
            d["backend"] = tcp_abierto(BACKEND_HOST, d["puerto"]) if d["puerto"] else False

        def chk_con(c):
            c["vivo"] = [p for p in c["puertos"] if tcp_abierto("127.0.0.1", p)]

        hilos = [threading.Thread(target=chk_dom, args=(d,), daemon=True) for d in doms]
        hilos += [threading.Thread(target=chk_con, args=(c,), daemon=True)
                  for c in cons if c["puertos"]]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(timeout=8)
        sis, met = sistema(), metricas()

    return {"ts": time.strftime("%d/%m/%Y %H:%M:%S"), "demo": DEMO, "dominios": doms,
            "contenedores": cons, "sistema": sis, "datos": proyectos(), "metricas": met,
            "enlace_host": ENLACE_HOST}


def datos(force=False):
    with _lock:
        if force or time.time() - _cache["t"] > TTL or _cache["data"] is None:
            _cache["data"] = recopilar()
            _cache["t"] = time.time()
        else:
            _cache["data"]["datos"] = proyectos()
        return _cache["data"]


# ---------------------------------------------------------------- HTTP

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, body, ctype, code=200):
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/estado"):
            self._send(json.dumps(datos("force" in self.path), ensure_ascii=False),
                       "application/json; charset=utf-8")
        elif self.path in ("/", "/index.html"):
            try:
                self._send(open(HTML_F, encoding="utf-8").read(), "text/html; charset=utf-8")
            except Exception as e:
                self._send(f"<h1>Falta panel.html</h1><p>{e}</p>", "text/html; charset=utf-8", 500)
        elif self.path == "/salud":
            self._send("ok", "text/plain")
        else:
            self._send("no encontrado", "text/plain", 404)

    def do_POST(self):
        if self.path != "/api/proyectos":
            self._send("no encontrado", "text/plain", 404)
            return
        n = int(self.headers.get("Content-Length", 0) or 0)
        if n <= 0 or n > MAX_CUERPO:
            self._send('{"ok":false,"error":"tamaño no válido"}', "application/json", 413)
            return
        try:
            guardar_proyectos(self.rfile.read(n).decode("utf-8"))
            self._send('{"ok":true}', "application/json")
        except Exception as e:
            self._send(json.dumps({"ok": False, "error": str(e)}), "application/json", 400)


def servidor(host=HOST, port=PORT):
    return ThreadingHTTPServer((host, port), H)


if __name__ == "__main__":
    threading.Thread(target=lambda: datos(True), daemon=True).start()
    print(f"Panel en http://{HOST}:{PORT}" + ("  (modo demo)" if DEMO else ""))
    servidor().serve_forever()
