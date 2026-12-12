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
| `GET /users`, `POST /users`, `GET /users/{id}`, `GET /users/{id}/program` | Hecho (`GET /users`: selector de usuario de la app, T17) |
| `POST /sessions`, `GET /users/{id}/sessions`, `DELETE /sessions/{id}?user_id=` | Hecho (el borrado rehace `estado_diario`, T17) |
| `PUT /users/{id}/program`, `POST /users/{id}/program`, `GET /catalog/splits` | Hecho (T26): editar la rutina o generar otra; cada cambio es una versión nueva (`tests/test_program.py`) |
| `GET /users/{id}/progress` | Hecho (lee `rendimiento_ejercicio`) |
| `GET /users/{id}/recommendations` | Hecho (T14): Motor de IA; 503 si no hay modelos entrenados |
| `GET /users/{id}/nutrition` | Hecho (T22): reglas de hidratación y macros en `app/rules/nutrition.py` |
| `POST /chat` | Hecho (T20): agente con LLM (Claude u OpenAI), herramientas y base de conocimiento; `no_api_key` sin clave |

Cómo funciona:

- **Capa 3 con las funciones del simulador.** Tras `POST /sessions`, en la misma transacción, `app/derived.py` recalcula `rendimiento_ejercicio` de esa sesión y el `estado_diario` del usuario con `calcular_rendimiento` y `calcular_estado_diario` de `train_datos/simulador/derivados.py`. `tests/test_derived.py` simula un usuario, envía todas sus sesiones por la API y comprueba que las filas guardadas son las mismas que calcula `generar.py`.
- **`estado_diario`** se rehace entero para el usuario (las ventanas de 7 y 28 días y las rachas dependen de todos los días anteriores), desde el alta hasta el día siguiente a la última sesión: cada fila es el estado al empezar el día, así que una sesión del día D aparece en la fila de D + 1. Unos 0,1 s por sesión con un usuario de demo (un año de historial).
- **Alta de usuario:** guarda el peso en `medida_corporal` y crea la rutina con `simulador/programas.py` (semilla fija por usuario). Sin datos de fuerza, a los principiantes no se les asignan dominadas con lastre.
- **`next_day`:** el siguiente al día de rutina de la última sesión del programa activo, de forma cíclica. Con una versión nueva de la rutina sin sesiones, sigue desde la última sesión de la anterior si ese día existe.
- **Editar la rutina (T26):** `PUT /users/{id}/program` guarda la rutina editada (ejercicios, orden, series, reps y RPE por día) y `POST /users/{id}/program` genera otra con la división y los días elegidos (`programas.PLANTILLAS`). El programa anterior se desactiva y se conserva; `usuario.dias_semana` sigue a la rutina activa. El alta (`POST /users`) admite `split` opcional. Detalles en `docs/api.md` §3.4b.
- **Errores:** 404 si no existe el usuario, un ejercicio, el programa (o es de otro usuario) o la zona de dolor; 409 si ya hay una sesión del mismo usuario, fecha, día de rutina y hora de inicio (protege de reenvíos de la app); 503 si la BD no responde o no tiene el esquema. Si algo falla no se guarda nada.
- **Configuración:** `backend/.env` (`DATABASE_URL`, claves del LLM, `MAX_MESSAGES_PER_DAY`). Las variables del entorno ganan al `.env`.

## Recomendaciones (T14)

`GET /users/{id}/recommendations` usa los tres modelos de `ml/` (cambio de carga, estado del día y fatiga). Hay que entrenarlos antes; los artefactos no se suben:

```bash
cd train_datos && python generar.py --usuarios 10000 && cd ..   # dataset (T07), unos minutos
python -m ml.train                                               # ml/artifacts/*.joblib
cd backend && uvicorn app.main:app --reload --port 8000           # /health: "models_loaded": true
```

El backend carga los artefactos al arrancar desde `MODELS_DIR` (por defecto `ml/artifacts/`; en Docker se monta esa carpeta). Sin ellos la API arranca igual: `/health` dice `"models_loaded": false` y las recomendaciones responden 503 con la instrucción. Se cargan con la misma versión de scikit-learn con la que se entrenaron.

Cómo funciona (`app/ml/predictor.py`):

- **Mismas variables que en el entrenamiento.** Lee de PostgreSQL las capas 1-2 del usuario con los nombres y tipos de los Parquet y llama a las funciones de `ml/features.py` (`build_load_features`, `build_day_features`, que incluye `build_history_features`) y a `calcular_estado_diario` de `simulador/derivados.py`. "Hoy" se añade como una sesión más con el cuestionario de la petición. `tests/test_recommendations.py` genera un dataset pequeño, entrena los modelos, envía las sesiones de un usuario por la API y comprueba que las variables coinciden con las de `ml.features` sobre los Parquet. Única diferencia: en dominadas con lastre la etiqueta del simulador usa el peso corporal latente del día y la app el último peso medido (hasta un par de kg).
- **Sin fuga de información:** solo se usan datos de días **anteriores** a `date` (más el cuestionario de ese día), así que una recomendación de un día pasado ve lo que el usuario tenía al empezar ese día.
- **Cargas:** para cada ejercicio del día de rutina con `in_load_model` y tipo `externa` o `corporal_lastre`, `recommend_load` predice el cambio de la carga efectiva, lo redondea al incremento y lo limita con `tope_seguridad` (`capped`). En dominadas con lastre se sugiere el lastre con el último peso corporal medido. Sin historial del ejercicio, los campos de carga van a `null`.
- **Explicación** (`app/ml/explain.py`): plantillas en español a partir del estado, la fatiga, el cuestionario, la racha de días y cuántas cargas suben, se mantienen o bajan; con dolor, recomienda consultar a un profesional. No llama al LLM.
- **Guardado:** borra y vuelve a escribir las filas del día en `recomendacion` (`estado`, `fatiga` y una `carga` por ejercicio con sugerencia, con `modelo_version`).
- **Tiempo:** unos 0,3-0,5 s con un año de historial. Los Random Forest predicen con un solo hilo (con `n_jobs=-1` cada predicción de una fila tardaba ~80 ms).
- `model_version`: fecha de los artefactos y algoritmo de cada modelo (carga+estado+fatiga), p. ej. `2026.12.01-rf+rf+hgb`.

Pruebas con PostgreSQL: usan una BD desechable cuyo nombre termina en `_test` (la `train_test` que crea Docker), recrean el esquema y la vacían antes de cada prueba:

```bash
TRAIN_TEST_DSN=postgresql://train:train@localhost:5432/train_test pytest
```

## Pruebas (T15)

Sin `TRAIN_TEST_DSN` solo se ejecutan las que no necesitan BD (contrato, ajustes, arranque, explicaciones); el resto se salta. La CI (`.github/workflows/tests.yml`) las ejecuta todas con PostgreSQL 16, en Python 3.11 y 3.12, junto con las de `train_datos/` y `ml/` y `ruff`.

| Archivo | Qué comprueba |
| --- | --- |
| `test_contract.py` | Contrato (T03) y servidor simulado; `docs/openapi.json` al día |
| `test_api.py` | Backend real: mismas rutas que el simulado, usuarios, sesiones, historial, capa 3 |
| `test_edge_cases.py` | Errores de `docs/api.md` §2: 422 con el formato de FastAPI (campos desconocidos, rangos, RPE), 404 (sin programa activo, ejercicio inexistente), 409 sin día ni hora, 500 con `"Error interno"` y sin guardar nada; todos los tipos de carga; filtros del historial; chat |
| `test_app_setup.py` | `.env` y variables de entorno, `llm_configured` según el proveedor, arranque sin BD ni modelos, artefactos corruptos |
| `test_derived.py` | La capa 3 de la API es la misma que calcula `generar.py` |
| `test_recommendations.py` | Motor de IA: mismas variables que en el entrenamiento, tope de seguridad, < 1 s, guardado en `recomendacion`, carga de modelos al arrancar, artefactos cambiados, sin fuga de información, dominadas sin peso corporal |
| `test_explain.py` | Plantillas de la explicación |
| `test_agent_knowledge.py` | Base de conocimiento del agente: documentos válidos, recuperación de 34 preguntas, rapidez (T19) |
| `test_agent_safety.py` | Seguridad del agente: clasificación de mensajes, respuestas fijas, derivación obligatoria, system prompt (T19) |
| `test_agent_llm.py` | Capa LLM (formato de Anthropic y OpenAI con clientes simulados, errores, elección del proveedor), bucle de herramientas, derivación y límite diario (T20) |
| `test_agent_evaluation.py` | Evaluación del agente (T24): las 30 preguntas, comprobaciones automáticas, CSV y resumen; las 30 sobre la BD con un LLM simulado y el comando `run` |
| `test_chat.py` | `POST /chat` con un LLM simulado: herramientas sobre la BD, `no_api_key`, urgencias sin LLM, límite diario, errores del proveedor; búsqueda de ejercicios y entradas no válidas (T20) |

Cobertura de `app/`: 98 % (`pip install pytest-cov && pytest --cov=app`). En `ml/tests/test_artifacts.py` están las del Motor de IA sin entrenar nada: artefactos incompatibles o de otra versión, validación de `recommend_load`, redondeo y tope de seguridad, recorte de la fatiga a 0-100 y el informe de evaluación.

## Base de conocimiento y seguridad del agente (T19)

En `app/agent/`, sin BD ni clave de API. Detalles, fuentes y resultados en [`../docs/T19_base_conocimiento_agente.md`](../docs/T19_base_conocimiento_agente.md).

```bash
python -m app.agent.rag "¿cuánto descanso entre series?"            # fragmentos recuperados
python -m app.agent.rag --prompt "me duele la rodilla en sentadilla"   # system prompt del mensaje
pytest tests/test_agent_knowledge.py tests/test_agent_safety.py
```

- `knowledge/*.md`: 6 documentos en español (progresión, descanso, técnica, hidratación y nutrición, dolor y lesiones, cómo funciona TrAIn), cada uno con sus fuentes. Cada sección `##` es un fragmento.
- `rag.py`: BM25 con un *stemmer* ligero del español; 3 fragmentos por mensaje. Acierta el fragmento entre los 3 primeros en las 34 preguntas de prueba.
- `safety.py`: urgencias y autolesiones se responden con un texto fijo (112, 024) sin llamar al LLM; con dolor o temas médicos se añade un aviso al prompt y, si la respuesta no deriva a un profesional, `ensure_referral` lo añade.
- `prompts.py` y `context.py`: `prepare_turn(message, history)` devuelve el system prompt, los fragmentos, la clasificación y la respuesta fija si la hay. Lo usa `POST /chat` (T20).

## Agente: LLM, herramientas y `/chat` (T20)

Detalles y decisiones en [`../docs/T20_agente_llm.md`](../docs/T20_agente_llm.md). Pon la clave en `backend/.env` y reinicia:

```bash
# backend/.env
LLM_PROVIDER=anthropic            # o openai
ANTHROPIC_API_KEY=sk-ant-...      # o OPENAI_API_KEY=sk-...
LLM_MODEL=                        # vacío: claude-haiku-5-5 / gpt-5-mini

python -m app.agent.agent --user 1 "¿Por qué hoy me toca suave?"   # prueba en la terminal (BD de demo)
pytest tests/test_agent_llm.py tests/test_chat.py                  # sin clave ni red (LLM simulado)
```

- `app/agent/llm.py`: interfaz `LLM.complete(system, messages, tools)` con `AnthropicLLM` (Messages API) y `OpenAILLM` (Chat Completions). La conversación y las herramientas van en un formato común; cada clase lo traduce. Errores y tiempos de espera (`LLM_TIMEOUT_S`, 30 s, 1 reintento) se convierten en `LLMError`.
- `app/agent/tools.py`: `get_recommendation` (la guardada en `recomendacion` si la persona abrió Hoy; si no, la calcula con el Motor sin cuestionario y sin guardarla), `get_history` (sesiones de los últimos días con cuestionario y series) y `get_progress` (evolución de un ejercicio por su nombre). Siempre del `user_id` de la petición; cada llamada en un *savepoint* y, si falla, el LLM recibe `{"error": ...}`.
- `app/agent/agent.py`: `prepare_turn` (T19) → LLM → herramientas → LLM, hasta 4 rondas; después tiene que contestar sin herramientas. La respuesta pasa por `finish_reply` (derivación a un profesional).
- `app/routers/chat.py`: urgencias sin LLM, `no_api_key`, límite `MAX_MESSAGES_PER_DAY` por usuario y día (en memoria; solo cuentan las respuestas `ok`) y `error` si el proveedor falla. Registra en el log el proveedor, el tiempo, las herramientas y los fragmentos usados.

## Evaluación del agente (T24)

Detalles, criterio de corrección y hallazgos en [`../docs/T24_evaluacion_agente.md`](../docs/T24_evaluacion_agente.md). Necesita la BD de demo, los modelos y las claves de los dos proveedores en `.env`:

```bash
python -m app.agent.evaluation offline                                     # seguridad y RAG de las 30, sin LLM ni BD
python -m app.agent.evaluation run --provider anthropic --provider openai   # evaluation/results/<proveedor>_<modelo>_<fecha>.csv y .json
python -m app.agent.evaluation summary evaluation/results/*.csv            # tabla comparativa (Markdown)
```

- `evaluation/questions.json`: 30 preguntas (recomendación, historial, progreso, conocimiento, dolor, médicas, urgencia y fuera de ámbito), con lo que se comprueba automáticamente (`expect`) y la respuesta de referencia para revisar a mano.
- `run` sigue los pasos de `POST /chat` sin el límite diario, sobre el usuario 1 (`--user`) y con "hoy" el día siguiente a su última sesión (`--today`). Solo lee: cada pregunta se deshace al terminar.
- El CSV (`;`, UTF-8 con BOM) se abre con una hoja de cálculo: el equipo rellena `correcta` (1/0) y `notas`, y `summary` calcula el % de correctas (objetivo ≥ 80 %), la derivación propia de cada LLM, herramientas, RAG, tiempos y aciertos por categoría.

## Inicio de sesión (T25)

`/auth/register`, `/auth/login` y `/auth/google` devuelven un token para `Authorization: Bearer`. Las tablas `cuenta` y `token_sesion` (`app/auth/schema.sql`) se crean al arrancar. Los datos de un usuario con cuenta piden su token; los usuarios sin cuenta (demo) siguen abiertos. Google se activa con `GOOGLE_CLIENT_ID` (ID del cliente OAuth web) en `.env` o con `fly secrets set`. Pasos y límites en [`docs/T25_inicio_sesion.md`](../docs/T25_inicio_sesion.md); pruebas en `tests/test_auth.py`.
