# TrAIn

Entrenador personal de gimnasio con IA para Android. Proyecto de la Universidad de La Laguna, curso 2026/27.

- **Motor de IA:** recomienda el cambio de carga de cada ejercicio, el estado del día (`entrenar`, `suave` o `descansar`) y la fatiga de 0 a 100.
- **Agente conversacional:** LLM por API (Claude u OpenAI) con RAG y herramientas que consultan el historial y el Motor de IA para explicar las recomendaciones.

| Miembro | Rol |
| --- | --- |
| Pablo García de los Reyes | Coordinación, agente conversacional y app Android |
| Sergio Rosales Calzadilla | Datos, módulo de registro y backend |
| Adrián Hernández Herrera | Motor de IA y módulo de reglas |

## Arquitectura

```
App Android (Kotlin + Jetpack Compose)
        │  HTTP/JSON (Retrofit)
        ▼
Backend (Python + FastAPI)
   ├── PostgreSQL 16 en Docker (capas 1-3)
   ├── Motor de IA (modelos entrenados offline con Parquet)
   └── Agente (API de Claude u OpenAI, con herramientas y RAG)
```

La clave de la API del LLM solo vive en el backend (`backend/.env`, nunca en el repositorio ni en la app).

## Estructura

| Carpeta | Contenido | Responsable |
| --- | --- | --- |
| `train_datos/` | Simulador, datos sintéticos, esquema PostgreSQL, carga y validación | Sergio |
| `ml/` | Motor de IA: variables, entrenamiento y evaluación | Adrián |
| `backend/` | API en FastAPI, predicción y agente | Sergio (agente: Pablo) |
| `android/` | App en Kotlin con Jetpack Compose | Pablo |
| `docs/` | Planificación, acta de constitución y contexto del proyecto | Todos |
| `scripts/` | Utilidades de gestión del proyecto | Pablo |

`CLAUDE.md` recoge la especificación técnica del MVP y las decisiones fijadas.

## Puesta en marcha

Requisitos: Python 3.11 o superior, Docker y Android Studio.

```bash
git clone https://github.com/pgreyesdev/TrAIn.git
cd TrAIn
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r train_datos/requirements.txt
cp backend/.env.example backend/.env                # y rellena las claves
```

Generar datos y validar (detalles en [`train_datos/README.md`](train_datos/README.md)):

```bash
cd train_datos
python generar.py --usuarios 1000
python validar.py
pytest tests -q        # pruebas (antes: pip install -r requirements-dev.txt)
```

Motor de IA (T09–T12, detalles en [`ml/README.md`](ml/README.md)). Desde la raíz, con los datos generados en `train_datos/datos/`:

```bash
pip install -r ml/requirements.txt
python -m ml.train --datos train_datos/datos   # entrena cargas, estado y fatiga en ml/artifacts/
python -m ml.evaluate --datos train_datos/datos  # métricas frente a líneas base en usuarios no vistos (T12)
python -m pytest ml
```

Contrato de la API (T03, detalles en [`docs/api.md`](docs/api.md)). Servidor simulado para desarrollar la app antes del backend real, y pruebas del contrato:

```bash
cd backend
pip install -r requirements-dev.txt
uvicorn app.mock:app --reload --port 8000   # http://localhost:8000/docs
pytest
```

Base de datos (T08, detalles en [`docs/T08_postgres_docker_bd_demo.md`](docs/T08_postgres_docker_bd_demo.md)). Cada miembro levanta su propia BD local con Docker (en Windows, desde Git Bash o WSL):

```bash
docker compose up -d --wait db     # PostgreSQL 16 en localhost:5432, BD train (y train_test para pruebas)
bash scripts/crear_bd_demo.sh      # BD de demo: 200 usuarios (BORRA las tablas; pide confirmación)
```

DSN: `postgresql://train:train@localhost:5432/train`. Los datos sintéticos se cargan siempre de una vez, antes de que la app inserte nada.

Backend (T13, detalles en [`backend/README.md`](backend/README.md)). Con la BD de demo cargada:

```bash
cd backend
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000   # API real en http://localhost:8000/docs
TRAIN_TEST_DSN=postgresql://train:train@localhost:5432/train_test pytest
```

O con Docker, desde la raíz: `docker compose up -d --build --wait` (BD y API en `localhost:8000`).

Agente (T19–T20, detalles en [`docs/T20_agente_llm.md`](docs/T20_agente_llm.md)). Pon la clave en `backend/.env` (`ANTHROPIC_API_KEY` u `OPENAI_API_KEY`, según `LLM_PROVIDER`) y reinicia el backend; sin clave, el chat responde `no_api_key`:

```bash
cd backend
python -m app.agent.agent --user 1 "¿Por qué hoy me toca suave?"   # una pregunta al agente real (BD de demo)
```

Evaluación del agente (T24, detalles en [`docs/T24_evaluacion_agente.md`](docs/T24_evaluacion_agente.md)): 30 preguntas con cada proveedor, CSV para revisar a mano y tabla comparativa:

```bash
cd backend
python -m app.agent.evaluation run --provider anthropic --provider openai   # escribe evaluation/results/*.csv
python -m app.agent.evaluation summary evaluation/results/*.csv             # tras rellenar la columna correcta
```

Pruebas (T15). Todas, como en la integración continua (`.github/workflows/tests.yml`, en cada PR y en cada push a `main`):

```bash
docker compose up -d --wait db
pip install -r backend/requirements-dev.txt -r ml/requirements.txt
export TRAIN_TEST_DSN=postgresql://train:train@localhost:5432/train_test
(cd train_datos && pytest -q tests) && pytest -q ml/tests && (cd backend && pytest -q)
```

Despliegue en Fly.io (detalles en [`docs/despliegue_fly.md`](docs/despliegue_fly.md)): backend activo 24 h con la BD en Supabase o Neon. Con los modelos entrenados en `ml/artifacts/` y la BD cargada:

```bash
fly launch --no-deploy --copy-config      # una vez
fly secrets set --stage DATABASE_URL='...' ANTHROPIC_API_KEY='...'
fly deploy --ha=false
```

Cada fase añade aquí sus instrucciones (app en T16).

## Gestión del proyecto

- Tareas T01 a T27 como issues, con etiquetas de fase y responsable y los hitos H1 a H7.
- Tablero en GitHub Projects (vistas Roadmap y tablero). Se crea con [`scripts/crear_tablero.sh`](scripts/crear_tablero.sh).
- Planificación completa en [`docs/planificacion_TrAIn.pdf`](docs/planificacion_TrAIn.pdf).

| Hito | Fecha |
| --- | --- |
| H1 Planificación aprobada | 09/11/2026 |
| H2 Datos y BD compartida listos | 12/11/2026 |
| H3 App con registro y recomendaciones | 14/12/2026 |
| H4 Agente integrado | 17/12/2026 |
| H5 MVP congelado | 20/12/2026 |
| H6 Informe cerrado | 11/01/2027 |
| H7 Presentación | 13/01/2027 |

## Normas de trabajo

- Una rama por tarea (`t13-backend-base`) y pull request revisado por otro miembro antes de integrar en `main`.
- El mensaje del commit o del PR cita la tarea (`T13: ...`) y el PR la cierra con `Closes #<issue>`.
- Código nuevo en inglés; textos de la interfaz y del agente en español. `train_datos/` mantiene sus nombres en español.
- No se suben `.env`, datos generados, Parquet ni modelos entrenados.
