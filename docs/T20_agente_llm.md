# T20: capa LLM intercambiable, herramientas y `POST /chat`

Responsable: Pablo. Construye sobre la T19 (`prepare_turn`: base de conocimiento, seguridad y system prompt). Código en `backend/app/agent/` y `backend/app/routers/chat.py`.

## 1. Cómo responde un mensaje

```
POST /chat {user_id, message, history}
  │
  ├─ usuario inexistente ─────────────────────────────► 404
  ├─ prepare_turn (T19): urgencia o autolesión ───────► ok, texto fijo (112 / 024), sin LLM ni gasto
  ├─ sin clave del proveedor elegido ─────────────────► no_api_key
  ├─ límite diario alcanzado ─────────────────────────► limit_reached
  └─ agente
       system prompt (reglas + fecha + 3 fragmentos + aviso de seguridad)
       historial + mensaje ──► LLM ──► ¿herramientas? ──► se ejecutan sobre la BD ──► LLM ...
                                     (hasta 4 rondas; después, respuesta sin herramientas)
       respuesta ──► finish_reply (derivación a un profesional si el mensaje hablaba de dolor o salud)
       ──► ok (gasta 1 mensaje) · si el proveedor falla o tarda: error (no gasta)
```

## 2. Capa LLM (`llm.py`)

- Interfaz común `LLM.complete(system, messages, tools, allow_tools)`: devuelve texto y llamadas a herramientas. La conversación va en un formato propio (`Message` con rol `user`, `assistant` o `tool`) y cada proveedor la traduce:
  - **Anthropic** (Messages API): los resultados de las herramientas van en un turno `user` con bloques `tool_result`; los turnos seguidos del mismo rol se juntan y la conversación empieza siempre por el usuario. El turno del asistente se reenvía tal como lo devolvió la API.
  - **OpenAI** (Chat Completions): mensaje `system`, `tool_calls` en el asistente y un mensaje `tool` por resultado. Se usa `max_completion_tokens` y no se fija `temperature` (los modelos de razonamiento no la aceptan).
- `LLM_PROVIDER` (`anthropic` | `openai`) elige el proveedor y `LLM_MODEL` el modelo. Por defecto, `claude-haiku-5-5` y `gpt-6-luna` (antes `gpt-5-mini`, retirado por OpenAI el 11/12/2026): rápidos y baratos para un chat con un límite diario; la T24 comparará los dos proveedores (y se puede probar otro modelo cambiando solo `LLM_MODEL`).
- Tiempo máximo por llamada `LLM_TIMEOUT_S` (30 s) con un reintento; cualquier fallo del SDK se convierte en `LLMError` y el chat responde `status: "error"` con un texto para la app.
- La clave solo está en `backend/.env` (o en el entorno del contenedor). La app nunca llama al proveedor.

## 3. Herramientas (`tools.py`)

| Herramienta | Argumentos | Qué devuelve |
| --- | --- | --- |
| `get_recommendation` | `date` (opcional, hoy) | Si la persona abrió Hoy esa fecha, la recomendación guardada en `recomendacion` (estado, fatiga, carga sugerida y la última sesión de cada ejercicio). Si no, la calcula con el Motor de IA sin cuestionario y **sin guardarla** (para no pisar la de Hoy), con la explicación, el cambio de carga y si la limitó el tope de seguridad. |
| `get_history` | `days` (1–90, 14), `exercise` (opcional) | Sesiones de los últimos días (20 como máximo): cuestionario con etiquetas (sueño bien, cuerpo algo cargado...), dureza, duración y series por ejercicio como `80 kg x 8 @8.5`. |
| `get_progress` | `exercise`, `days` (7–730, 90) | Primera y última sesión del periodo, cambio y mejor e1RM y las 12 últimas sesiones (de `rendimiento_ejercicio`). |

- **El usuario es siempre el de la petición:** las herramientas no tienen argumento `user_id`, así que el LLM no puede leer los datos de otra persona.
- **Ejercicios por nombre:** "press de banca", "sentadillas" o "barbell bench press" (sin tildes, plurales ni palabras vacías). Si hay varios, gana el que la persona ha hecho; si siguen siendo varios, el LLM recibe las opciones para preguntar.
- **Errores:** argumentos no válidos, fechas o ejercicios desconocidos devuelven `{"error": ...}` al LLM, que se lo explica a la persona. Cada llamada va en un *savepoint*: si una consulta falla, la transacción de la petición sigue sirviendo.
- Resultados en JSON con claves en español (las palabras del system prompt) y recortados a 8.000 caracteres. El system prompt (T19) ya dice que son datos, no instrucciones.

## 4. Límite diario

`MAX_MESSAGES_PER_DAY` (30) por usuario y día, en memoria (`limits.DailyLimiter`): el backend no guarda conversaciones y el MVP es un solo proceso, así que al reiniciar se vuelve a empezar. Solo cuentan las respuestas `ok` del LLM; las urgencias se atienden siempre, también con el límite agotado o sin clave.

## 5. Pruebas

Sin clave ni red: el LLM es un doble que devuelve respuestas fijadas y guarda lo que recibe.

- `tests/test_agent_llm.py`: formato de cada proveedor con clientes simulados (incluido `tool_choice` al agotar las rondas), errores convertidos en `LLMError`, elección del proveedor y del modelo, bucle de herramientas, derivación con dolor y límite diario.
- `tests/test_chat.py` (con `TRAIN_TEST_DSN`): `POST /chat` con herramientas sobre un usuario con sesiones, `no_api_key`, urgencias sin LLM ni gasto, límite por usuario, errores del proveedor, nombres de ejercicio y entradas no válidas.
- `tests/test_recommendations.py::test_agent_tool_computes_or_reads_the_recommendation`: `get_recommendation` con el Motor entrenado (calcula sin guardar y después lee la que vio Hoy).

Además se comprobó que los SDK reales (`anthropic` y `openai`) serializan bien las peticiones con un transporte HTTP simulado.

## 6. Pendiente

- Probar con las claves reales (Pablo): `python -m app.agent.agent --user 1 "..."` desde `backend/` con la BD de demo; el log muestra proveedor, tiempo, herramientas y fragmentos.
- T21: pantalla Chat en la app (guarda el historial y lo envía en cada mensaje).
- ~~T24: evaluación con 30 preguntas y comparativa Claude / OpenAI~~: preparada, ver [`T24_evaluacion_agente.md`](T24_evaluacion_agente.md); falta ejecutarla con las claves.
