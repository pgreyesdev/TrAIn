# Backend

Responsable: Sergio (endpoints del agente: Pablo). Tareas T03, T13 a T15 y T20.

API en FastAPI con PostgreSQL, Motor de IA y agente. Copia `.env.example` a `.env` antes de arrancar.

## Contrato (T03)

El contrato entre la app y el backend está en [`../docs/api.md`](../docs/api.md). Los modelos de petición y respuesta son `app/schemas.py`; el backend real (`app/main.py`) los importa y expone las mismas rutas que `app/mock.py` (lo comprueba `tests/test_api.py`).

```bash
pip install -r requirements-dev.txt
uvicorn app.mock:app --reload --port 8000        # servidor simulado, /docs
pytest                                           # pruebas (las de BD necesitan TRAIN_TEST_DSN)
ruff check . && ruff format --check .
python -m app.mock --export ../docs/openapi.json # tras cambiar el contrato
```

## Backend base (T13)

Usuarios, programa, registro de sesiones y series, historial y derivados (capa 3) sobre la BD de la T08.

```bash
docker compose up -d --wait db && bash scripts/crear_bd_demo.sh   # desde la raíz: BD de demo (T08)
cd backend && uvicorn app.main:app --reload --port 8000          # http://localhost:8000/docs
```

O todo con Docker, desde la raíz: `docker compose up -d --build --wait` levanta la BD y la API en `localhost:8000` (la BD de demo se carga igual, con el script). La API arranca aunque la BD no esté: `/health` dice `"database": false` y el resto responde 503.

| Ruta | Estado |
| --- | --- |
| `GET /health`, `GET /catalog/exercises`, `GET /catalog/muscle-groups` | Hecho |
| `POST /users`, `GET /users/{id}`, `GET /users/{id}/program` | Hecho |
| `POST /sessions`, `GET /users/{id}/sessions` | Hecho |
| `GET /users/{id}/progress` | Hecho (lee `rendimiento_ejercicio`) |
| `GET /users/{id}/recommendations` | T14: de momento 503 con un mensaje claro |
| `POST /chat` | Agente: de momento `status: "error"` con un texto para la app |

Cómo funciona:

- **Capa 3 con las funciones del simulador.** Tras `POST /sessions`, en la misma transacción, `app/derived.py` recalcula `rendimiento_ejercicio` de esa sesión y el `estado_diario` del usuario con `calcular_rendimiento` y `calcular_estado_diario` de `train_datos/simulador/derivados.py`. `tests/test_derived.py` simula un usuario, envía todas sus sesiones por la API y comprueba que las filas guardadas son las mismas que calcula `generar.py`.
- **`estado_diario`** se rehace entero para el usuario (las ventanas de 7 y 28 días y las rachas dependen de todos los días anteriores), desde el alta hasta el día siguiente a la última sesión: cada fila es el estado al empezar el día, así que una sesión del día D aparece en la fila de D + 1. Unos 0,1 s por sesión con un usuario de demo (un año de historial).
- **Alta de usuario:** guarda el peso en `medida_corporal` y crea la rutina con `simulador/programas.py` (semilla fija por usuario). Sin datos de fuerza, a los principiantes no se les asignan dominadas con lastre.
- **`next_day`:** el siguiente al día de rutina de la última sesión del programa activo, de forma cíclica.
- **Errores:** 404 si no existe el usuario, un ejercicio, el programa (o es de otro usuario) o la zona de dolor; 409 si ya hay una sesión del mismo usuario, fecha, día de rutina y hora de inicio (protege de reenvíos de la app); 503 si la BD no responde o no tiene el esquema. Si algo falla no se guarda nada.
- **Configuración:** `backend/.env` (`DATABASE_URL`, claves del LLM, `MAX_MESSAGES_PER_DAY`). Las variables del entorno ganan al `.env`.

Pruebas con PostgreSQL: usan una BD desechable cuyo nombre termina en `_test` (la `train_test` que crea Docker), recrean el esquema y la vacían antes de cada prueba:

```bash
TRAIN_TEST_DSN=postgresql://train:train@localhost:5432/train_test pytest
```
