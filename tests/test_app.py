"""Pruebas de humo del servidor: python3 -m unittest discover -s tests"""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        for f in ("app.py", "panel.html", "proyectos.ejemplo.json"):
            shutil.copy(os.path.join(RAIZ, f), cls.tmp)
        os.environ.update({"PANEL_DEMO": "1", "PANEL_PROYECTOS": "proyectos.json"})
        sys.path.insert(0, cls.tmp)
        import app  # noqa: E402
        cls.app = app
        cls.srv = app.servidor("127.0.0.1", 0)
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        sys.path.remove(cls.tmp)
        shutil.rmtree(cls.tmp)

    def get(self, ruta):
        with urllib.request.urlopen(self.url + ruta, timeout=10) as r:
            return r.status, r.read().decode("utf-8")

    def post(self, cuerpo):
        req = urllib.request.Request(self.url + "/api/proyectos", data=cuerpo.encode("utf-8"),
                                     method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_salud_y_html(self):
        self.assertEqual(self.get("/salud"), (200, "ok"))
        code, html = self.get("/")
        self.assertEqual(code, 200)
        self.assertIn("Panel de proyectos", html)

    def test_estado_demo(self):
        code, cuerpo = self.get("/api/estado?force=1")
        d = json.loads(cuerpo)
        self.assertTrue(d["demo"])
        self.assertGreaterEqual(len(d["datos"]["principales"]), 1)
        self.assertGreaterEqual(len(d["contenedores"]), 1)
        self.assertEqual(d["metricas"]["proyecto"], "tienda")

    def test_guardar_y_leer(self):
        _, cuerpo = self.get("/api/estado")
        datos = json.loads(cuerpo)["datos"]
        datos["principales"][0]["fases"][0]["tareas"][0]["h"] = False
        self.assertEqual(self.post(json.dumps(datos))[0], 200)
        _, cuerpo = self.get("/api/estado")
        leido = json.loads(cuerpo)["datos"]
        self.assertFalse(leido["principales"][0]["fases"][0]["tareas"][0]["h"])

    def test_rechaza_json_malo(self):
        self.assertEqual(self.post("{no es json")[0], 400)
        self.assertEqual(self.post('{"otra": 1}')[0], 400)


if __name__ == "__main__":
    unittest.main()
