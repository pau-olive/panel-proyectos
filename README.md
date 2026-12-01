<p align="center"><img src="docs/cover.png" alt="Panel de proyectos" width="100%"></p>

# Panel de proyectos

Panel web autoalojado para quien lleva varios proyectos personales a la vez y quiere ver en una sola pantalla qué toca hacer, cuánto ha facturado cada uno y si el servidor donde viven sigue en pie.

![Licencia MIT](https://img.shields.io/badge/licencia-MIT-blue)
![Python](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)
![Sin dependencias](https://img.shields.io/badge/dependencias-ninguna-success)
![Estado](https://img.shields.io/badge/estado-funcional-brightgreen)

## Qué hace

- **Planning por fases**: cada proyecto tiene fases con tareas que se marcan con un clic; el avance se calcula solo y se guarda al momento en un fichero JSON.
- **Facturación sencilla por proyecto**: ingresos y gastos (único, mensual o anual), cobrado frente a pendiente y resultado, con un resumen global.
- **Estado del servidor**: carga, memoria, discos, contenedores Docker (y si de verdad escuchan en sus puertos) y webs publicadas en Nginx Proxy Manager con su código HTTP y latencia.
- **Avisos**: junta en un sitio las webs que no responden, los contenedores que están arriba pero no escuchan y los avisos que mande cada proyecto.
- **Métricas propias por proyecto**: un comando externo cualquiera (consulta SQL, script, API) devuelve JSON y el panel lo pinta como tarjetas en la ficha del proyecto.
- **Modo demo**: con `PANEL_DEMO=1` todo lo que depende del servidor se sustituye por datos inventados, para probarlo en cualquier máquina.

## Capturas

Resumen con el avance global, la facturación y los avisos:

![Resumen](docs/screenshots/resumen.png)

Ficha de un proyecto: métricas propias, planning por fases y facturación:

![Proyecto](docs/screenshots/proyecto.png)

| Servidor | Otras ideas | Móvil |
|---|---|---|
| ![Servidor](docs/screenshots/servidor.png) | ![Otras ideas](docs/screenshots/otras-ideas.png) | ![Móvil](docs/screenshots/movil.png) |

Todas las capturas son del panel arrancado en modo demo con `proyectos.ejemplo.json`.

## Arquitectura

```mermaid
flowchart LR
    N[Navegador<br/>panel.html] -- "GET /api/estado" --> S[app.py<br/>http.server]
    N -- "POST /api/proyectos" --> S
    S -- lee / escribe --> J[(proyectos.json)]
    S -- "docker ps" --> D[Docker]
    S -- "SQLite solo lectura" --> P[(Nginx Proxy Manager)]
    S -- "HTTP + TCP" --> W[Webs y backends]
    S -- "/proc, df" --> H[Sistema]
    S -- "PANEL_METRICAS_CMD" --> M[Script de métricas]
```

- **`app.py`**: servidor HTTP de la biblioteca estándar. Junta en paralelo (un hilo por web y por contenedor) el estado del servidor, lo guarda en caché `PANEL_TTL` segundos y sirve la página y la API.
- **`panel.html`**: una sola página con HTML, CSS y JavaScript sin frameworks. Pinta las pestañas desde el JSON y, al marcar una tarea o añadir un movimiento, manda el JSON entero de vuelta (con un pequeño retardo para agrupar cambios seguidos).
- **`proyectos.json`**: la única fuente de datos editables. Se crea a partir de `proyectos.ejemplo.json` la primera vez y está en `.gitignore`.

## Tecnologías

- Python 3.9+ (solo biblioteca estándar: `http.server`, `sqlite3`, `subprocess`, `threading`)
- HTML, CSS y JavaScript sin dependencias
- Docker y Nginx Proxy Manager como fuentes de estado (opcionales)
- `unittest` para las pruebas y Playwright para las capturas

## Puesta en marcha

Requisitos: Python 3.9 o superior. Docker y Nginx Proxy Manager son opcionales.

```bash
git clone https://github.com/pau-olive/panel-proyectos.git
cd panel-proyectos

# Probarlo con datos inventados
PANEL_DEMO=1 python3 app.py
# -> http://127.0.0.1:8900
```

Para usarlo de verdad, copia la configuración y ajústala:

```bash
cp .env.example .env
# edita .env: PANEL_NPM_DB, PANEL_DISCOS, PANEL_METRICAS_CMD...
python3 app.py
```

| Variable | Por defecto | Para qué sirve |
|---|---|---|
| `PANEL_DEMO` | `0` | `1` = datos de servidor inventados |
| `PANEL_HOST` / `PANEL_PORT` | `127.0.0.1` / `8900` | Dónde escucha |
| `PANEL_TTL` | `45` | Segundos de caché del estado del servidor |
| `PANEL_PROYECTOS` | `proyectos.json` | Fichero de proyectos (relativo a la carpeta del panel) |
| `PANEL_NPM_DB` | vacío | SQLite de Nginx Proxy Manager para listar las webs |
| `PANEL_BACKEND_HOST` | `127.0.0.1` | Host donde se comprueba el puerto de cada web |
| `PANEL_ENLACE_HOST` | `localhost` | Host de los enlaces a los puertos de los contenedores |
| `PANEL_DISCOS` | `/` | Puntos de montaje a mostrar, separados por espacios |
| `PANEL_METRICAS_CMD` | vacío | Comando que imprime las métricas de un proyecto |

Pruebas:

```bash
python3 -m unittest discover -s tests -v
```

Como servicio de systemd (ejemplo):

```ini
[Service]
WorkingDirectory=/opt/panel-proyectos
ExecStart=/usr/bin/python3 app.py
Restart=on-failure
```

## Uso

**Añadir un proyecto**: edita `proyectos.json` (el formato está en `proyectos.ejemplo.json`). Lo mínimo:

```json
{
  "id": "blog", "nombre": "Blog técnico", "sigla": "B", "color": "#0d7a8a",
  "estado": "En marcha", "orden": 4,
  "que": "Qué es en una frase.",
  "siguiente": "Lo próximo que toca.",
  "fases": [{"t": "Primera fase", "tareas": [{"t": "Elegir plantilla", "h": false}]}]
}
```

Campos opcionales: `enlaces` (`[{"t", "u"}]`), `ok` (criterio de éxito), `finanzas.movs` y `tablas` (`[{"titulo", "columnas", "filas", "nota"}]`) para tablas libres como tarifas o servicios. Los estados con color son `En marcha`, `Pendiente`, `Bloqueado`, `En espera`, `Sembrando`, `Hecho` y `Descartado`.

**Métricas propias**: `PANEL_METRICAS_CMD` se ejecuta en cada refresco y tiene que imprimir algo así:

```json
{"proyecto": "tienda", "titulo": "Estado de la base de datos",
 "tarjetas": [{"l": "Productos", "v": "18.240", "n": "6 proveedores", "nivel": "ok"}],
 "avisos": ["Código de barras al 48 %"]}
```

Hay un ejemplo que lee una base de datos SQLite en `ejemplos/metricas_ejemplo.py`:

```bash
PANEL_METRICAS_CMD="python3 ejemplos/metricas_ejemplo.py datos/tienda.sqlite" python3 app.py
```

**API**:

```bash
curl http://127.0.0.1:8900/api/estado          # estado (con caché)
curl http://127.0.0.1:8900/api/estado?force=1  # fuerza la recogida
curl http://127.0.0.1:8900/salud               # "ok"
```

## Estructura del repositorio

```
panel-proyectos/
├── app.py                    servidor HTTP, recogida de estado y modo demo
├── panel.html                interfaz (una sola página, sin frameworks)
├── proyectos.ejemplo.json    proyectos inventados de ejemplo
├── .env.example              configuración documentada
├── ejemplos/
│   └── metricas_ejemplo.py   comando de métricas de ejemplo (SQLite)
├── tests/
│   └── test_app.py           pruebas de humo del servidor y la API
└── docs/
    ├── cover.png
    └── screenshots/
```

## Decisiones técnicas

- **Cero dependencias**. El panel vive en el mismo servidor que los proyectos y no debe romperse cuando se actualiza otra cosa: sin `pip install`, sin entorno virtual, sin build. Un `python3 app.py` y listo.
- **Un JSON como base de datos**. Es un panel de una persona: un fichero legible que se puede editar a mano, versionar o copiar es más útil que una base de datos. Se escribe de forma atómica (fichero temporal y `os.replace`) para que un corte nunca deje un JSON a medias.
- **"En marcha" no basta**. Un contenedor puede estar `running` y no atender a nadie. Por eso además de `docker ps` se abre una conexión TCP a cada puerto publicado, y para cada web se mide la respuesta HTTP real y si el backend escucha. El aviso amarillo sale justo en ese caso.
- **Métricas por contrato, no por código**. En lugar de meter en el panel consultas a la base de datos de cada proyecto, cualquier comando que imprima un JSON con un formato fijo sirve. El panel no sabe nada de Postgres, de APIs ni de CSV.
- **Seguro por defecto**. El panel no tiene login y permite escribir el JSON, así que escucha solo en `127.0.0.1` salvo que se diga lo contrario, limita el tamaño del cuerpo y valida la estructura antes de guardar.

## Estado y siguientes pasos

Funcional: es el panel que uso a diario para mis proyectos, publicado aquí con datos de ejemplo.

Pendiente:

- Editar proyectos, fases y tareas desde la interfaz (ahora se añaden editando el JSON; desde la web se marcan tareas y se gestionan los movimientos).
- Login opcional para poder exponerlo fuera de la red local sin un proxy delante.
- Histórico de métricas para ver tendencias, no solo el valor del momento.

## Licencia

MIT. Ver [LICENSE](LICENSE).

## Autor

Pau Olivé - https://pau-olive.github.io - https://github.com/pau-olive
