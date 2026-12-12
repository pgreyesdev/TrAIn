# Despliegue del backend en Fly.io (activo 24 h)

Guía para publicar el backend de TrAIn en [Fly.io](https://fly.io) con una base de datos PostgreSQL alojada. El despliegue lo hace Pablo con su cuenta; en el repositorio solo hay configuración, nunca claves.

## 1. Qué hay en el repositorio

| Fichero | Para qué |
| --- | --- |
| `fly.toml` (raíz) | App `train-backend` en Fráncfort (`fra`), 1 máquina `shared-cpu-1x` de 1 GB, siempre encendida (`auto_stop_machines = "off"`, `min_machines_running = 1`), HTTPS y comprobación de `/health` cada 60 s. Variables no secretas: `MODELS_DIR`, `LLM_PROVIDER`, `MAX_MESSAGES_PER_DAY`. |
| `backend/Dockerfile` | La imagen de siempre (etapa `base`, la que usa `docker compose`) y una etapa `fly` que además copia los tres modelos `ml/artifacts/*.joblib`. |
| `.dockerignore` | De `ml/artifacts/` solo deja pasar los `*.joblib` (no las variables, la evaluación ni los Parquet). `.env` nunca entra en la imagen. |
| `backend/app/db.py` | El pool comprueba cada conexión antes de usarla: si la BD alojada ha cerrado una conexión inactiva, se sustituye en lugar de responder 503. |

Base de datos: el backend usa **PostgreSQL** (psycopg 3) a través de `DATABASE_URL`, así que sirve cualquier PostgreSQL alojado. No hace falta volumen de Fly.

Secretos (solo con `fly secrets set`, nunca en `fly.toml` ni en el código):

| Secreto | Obligatorio |
| --- | --- |
| `DATABASE_URL` | Sí |
| `ANTHROPIC_API_KEY` | Si `LLM_PROVIDER = "anthropic"` (por defecto) |
| `OPENAI_API_KEY` | Si `LLM_PROVIDER = "openai"`, o para tener los dos a mano. Si falta la clave del proveedor elegido y está la del otro, el backend usa el otro |
| `GOOGLE_CLIENT_ID` | Para entrar con Google (T25): ID de cliente OAuth web, ver `docs/T25_inicio_sesion.md`. Sin él la app solo ofrece correo y contraseña |

Sin la clave del proveedor elegido la API funciona igual y `/chat` responde `no_api_key`.

## 2. Requisitos

- Cuenta de Fly.io con tarjeta (una máquina encendida 24 h no entra en ningún plan gratuito; con 1 GB son unos pocos dólares al mes, consulta el precio actual en <https://fly.io/docs/about/pricing/>).
- `flyctl`: <https://fly.io/docs/flyctl/install/>, y `fly auth login`.
- El entorno de Python del proyecto (README, «Puesta en marcha») para entrenar los modelos y cargar la BD.

## 3. Crear la base de datos

La BD de demo ocupa unos 170 MB (200 usuarios), así que cabe en el plan gratuito de las dos opciones.

### Opción recomendada: Supabase

En el plan gratuito la BD está siempre encendida y sin límite de horas de cómputo; solo se pausa si pasa una semana sin actividad, y la comprobación de `/health` de Fly hace `SELECT 1` cada minuto, lo que debería bastar como actividad (Supabase avisa por correo una semana antes de pausar).

1. En <https://supabase.com/dashboard> crea un proyecto en la región **Central EU (Frankfurt)** y guarda la contraseña de la BD.
2. Botón **Connect** → **Session pooler** (puerto 5432, funciona con IPv4). Copia la URI, con esta forma:
   `postgresql://postgres.<ref>:<contraseña>@aws-<n>-eu-central-1.pooler.supabase.com:5432/postgres`
   y añade `?sslmode=require` al final.
   No uses el *Transaction pooler* (puerto 6543): no admite las sentencias preparadas de psycopg.

### Alternativa: Neon

1. En <https://console.neon.tech> crea un proyecto en **AWS Europe Central 1 (Frankfurt)**.
2. **Connect** → desactiva **Connection pooling** y copia la URI directa (ya lleva `sslmode=require`).

Ojo: en el plan gratuito de Neon la BD se suspende tras 5 min sin actividad y hay 100 horas de cómputo al mes. Con un backend 24 h y la comprobación de `/health` cada 60 s, la BD no se suspende nunca y gastaría unas 180 h, así que a mitad de mes dejaría de responder. Para usar Neon gratis, cambia en `fly.toml` el `path` de la comprobación por `/openapi.json` (no toca la BD); la primera petición tras una pausa tardará algo más.

### Cargar el esquema y la BD de demo (las dos opciones)

Desde la raíz del repositorio, con el entorno de Python activado (`pip install -r train_datos/requirements.txt`):

```bash
bash scripts/crear_bd_demo.sh --sin-docker --dsn 'postgresql://...?sslmode=require'
```

Crea las 14 tablas, genera los 200 usuarios si no están en `train_datos/datos_demo` y los carga. Pide confirmación porque borra las tablas: compruébalo antes de responder. El script muestra el DSN completo (con la contraseña) en la terminal; no lo pegues en ningún sitio.

Como en local, los datos sintéticos se cargan **una sola vez y antes** de que la app inserte nada (ver `docs/T08_postgres_docker_bd_demo.md`, sección 5).

## 4. Entrenar los modelos

La imagen de Fly lleva dentro los modelos de `ml/artifacts/*.joblib` de tu equipo (no se suben a git; solo viajan en la imagen al registro privado de Fly). Si no existen, `fly deploy` falla en el paso `COPY ml/artifacts/*.joblib`.

```bash
pip install -U -r backend/requirements.txt -r ml/requirements.txt   # la misma scikit-learn que la imagen
python -m ml.train --datos train_datos/datos
ls ml/artifacts/*.joblib    # load_regressor, status_classifier, fatigue_regressor
```

Los modelos se cargan con la versión de scikit-learn con la que se entrenaron. La imagen instala la última versión que permite `backend/requirements.txt`; si al desplegar `/health` da `models_loaded: false`, mira `fly logs` y compara con `fly ssh console -C "pip show scikit-learn"`.

## 5. Primer despliegue

Desde la raíz del repositorio (ahí está `fly.toml`):

```bash
fly launch --no-deploy --copy-config --name train-backend --region fra
```

Responde que **no** a crear PostgreSQL, Redis o Tigris: la BD es la del paso 3. Si el nombre `train-backend` ya existe en Fly, elige otro; `fly launch` lo escribe en `fly.toml` (puedes subir ese cambio).

Secretos (con `--stage` se guardan sin reiniciar; se aplican en el `deploy`):

```bash
fly secrets set --stage DATABASE_URL='postgresql://...?sslmode=require'
fly secrets set --stage ANTHROPIC_API_KEY='sk-ant-...'
fly secrets set --stage OPENAI_API_KEY='sk-...'      # opcional
fly secrets list                                     # muestra los nombres, nunca los valores
```

Despliegue:

```bash
fly deploy --ha=false   # una sola máquina (por defecto el primer deploy crea dos)
```

## 6. Comprobar

```bash
fly status
curl https://train-backend.fly.dev/health
```

Debe responder `"database": true`, `"models_loaded": true` y `"llm_configured": true`. La documentación interactiva queda en `https://train-backend.fly.dev/docs`.

Para la app Android, la URL base pasa de `http://10.0.2.2:8000` a `https://train-backend.fly.dev`.

## 7. Operación

| Tarea | Orden |
| --- | --- |
| Ver registros | `fly logs` |
| Nuevo despliegue (código o modelos) | `fly deploy` |
| Cambiar una clave | `fly secrets set ANTHROPIC_API_KEY='...'` (reinicia la máquina) |
| Cambiar de proveedor | `LLM_PROVIDER` en `fly.toml` y `fly deploy` |
| Consola en la máquina | `fly ssh console` |
| Pararlo todo | `fly scale count 0` (vuelve con `fly scale count 1`) |

`MAX_MESSAGES_PER_DAY` se cuenta en memoria: se reinicia con cada despliegue o reinicio.

## 8. Seguridad

- La API no tiene login (MVP) y en Fly queda abierta a internet. Cualquiera con la URL puede leer los datos de demo y usar `/chat`, que gasta crédito del proveedor del LLM. El límite diario es por `user_id`, así que no frena a quien cambie de id. **Pon un límite de gasto mensual** en las consolas de Anthropic y OpenAI, y no difundas la URL fuera del equipo y el tribunal.
- Las claves solo están en los secretos de Fly. No las pongas en `fly.toml`, en `[env]` ni en la app.
- Si una clave se filtra, revócala en la consola del proveedor y cámbiala con `fly secrets set`.
