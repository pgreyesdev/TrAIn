# App Android

Responsable: Pablo. Tareas T16 a T18 y T21 (T17, registro de entrenamientos y elección de usuario: 06/12/2026).

Kotlin + Jetpack Compose + Material 3, Retrofit + kotlinx.serialization y ViewModel + StateFlow. Consume el contrato de [`docs/api.md`](../docs/api.md).

## Estructura (T16)

```
android/
├── gradle/libs.versions.toml        # version catalog
├── gradle.properties                # trainApiUrl
└── app/src/main/java/es/ull/train/
    ├── MainActivity.kt, TrainApplication.kt
    ├── data/
    │   ├── ApiModels.kt             # modelos del contrato (@SerialName en snake_case)
    │   ├── TrainApi.kt              # endpoints Retrofit
    │   ├── ApiClient.kt             # Retrofit + OkHttp + Json(ignoreUnknownKeys)
    │   ├── TrainRepository.kt       # llamadas con Result y errores en español; estado del día por usuario
    │   ├── UserSession.kt           # sesión: token y user_id (T25)
    │   └── Workout.kt               # entrenamiento en curso → POST /sessions
    └── ui/
        ├── theme/                   # tema Material 3 (claro y oscuro)
        ├── navigation/TrainApp.kt   # barra inferior: Hoy, Registrar, Progreso, Chat
        ├── today/                   # cuestionario → estado del día, fatiga y cargas
        ├── auth/                    # T25: entrar, crear cuenta, Google y usuarios de demo
        ├── users/                   # lista de usuarios de demo y formulario del perfil
        ├── profile/                 # perfil y cerrar sesión
        ├── log/                     # Registrar: cuestionario, series, dureza, guardar y deshacer
        ├── routine/                 # T26: editor de la rutina (días, ejercicios, orden, series, reps, RPE) y generar otra
        ├── progress/                # T18: 1RM estimado, carga top o volumen por ejercicio, por periodo
        ├── chat/                    # chat con el agente (POST /chat): herramientas, fuentes y regla de seguridad bajo cada respuesta
        ├── ai/                      # "How TrAIn thinks": los 3 modelos, sus métricas, el agente y las reglas de seguridad
        └── common/                  # estados de carga, errores y formato
```

## Diseño

Tema oscuro propio (`ui/theme/Theme.kt`): fondo grafito, acento lima y verde, ámbar y rojo para entrenar, suave y descansar. Tipografías Outfit (títulos) e Inter (texto), incluidas en `res/font` con licencia SIL Open Font License 1.1. Los componentes comunes (cabecera, tarjetas, píldoras y selector) están en `ui/common/Components.kt`.

Capturas sin emulador (Robolectric + Roborazzi), con datos de ejemplo:

```bash
./gradlew testDebugUnitTest -Pscreenshots   # PNG en app/build/screenshots/
```

## Funciones inteligentes a la vista

Todo lo que genera la IA lleva el violeta `TrainColors.ai` y la insignia `AiBadge` (`ui/common/Ai.kt`):

- **Hoy:** el estado lleva *Predicted by AI* y la confianza del modelo; la tarjeta *Why this plan?* enseña la explicación, los datos que ha mirado el Motor y un botón *Ask the AI Coach why* que abre el chat con la pregunta ya enviada. Cada carga explica de dónde sale el cambio y, si la ha limitado `tope_seguridad`, lo dice. Tocar una carga también pregunta al agente.
- **How TrAIn thinks** (`ui/ai/`, desde Hoy, el chat y el perfil): del dato al plan, estado en vivo (`GET /health`), los tres modelos con sus entradas y su métrica frente a la línea base (`docs/evaluacion_motor.md`), el agente (herramientas y base de conocimiento) y las reglas de seguridad.
- **Chat (pestaña *AI Coach*):** bajo cada respuesta, las herramientas usadas (`tools_used`), los documentos de la base de conocimiento (`sources`) y, si se aplicó, la derivación a un profesional (`safety`).

## Backend al que apunta

Por defecto, el backend desplegado en Fly.io: `https://train-backend-marbled-glade-3627.fly.dev/` (`trainApiUrl` en `gradle.properties`). Para usar el backend local desde el emulador:

```bash
./gradlew assembleDebug -PtrainApiUrl=http://10.0.2.2:8000/
```

La app nunca llama al proveedor del LLM: el chat pasa siempre por el backend.

## Inicio de sesión (T25)

Al abrirla sin sesión, la app enseña la pantalla de entrar (`ui/auth/AuthScreen.kt`):

- **Correo y contraseña**: *Entrar* (`POST /auth/login`) o *Crear cuenta* (correo, contraseña de 8 caracteres o más y, después, el perfil para la rutina: `POST /auth/register`).
- **Continuar con Google**: Credential Manager pide la cuenta y da un ID token que se envía a `POST /auth/google`. La primera vez se pide el perfil. El botón solo aparece si el backend tiene `GOOGLE_CLIENT_ID` (`GET /auth/config`), así que no hace falta recompilar la app para activarlo.
- **Probar con un usuario de demo**: los usuarios sintéticos, sin cuenta, para la presentación.

La sesión (token, `user_id`, correo y nombre) se guarda en el móvil (`data/UserSession.kt`) y el token va en `Authorization: Bearer` en todas las peticiones (`ApiClient`). Si el backend responde 401 (token caducado o revocado), la app vuelve a la pantalla de entrar. *Cerrar sesión* está en el perfil (botón redondo de la esquina). Si el móvil tenía un perfil elegido con la versión anterior, al crear la cuenta se ofrece *Usar mi perfil N* para conservar su historial.

**Llave de depuración fija**: `app/debug.keystore` (contraseña `android`, no es secreta) firma las compilaciones de depuración en cualquier equipo, así que la huella registrada en Google Cloud vale para todos:

```
SHA-1: CB:07:F9:B4:25:18:6F:1C:D7:B0:DC:2C:E6:91:66:7A:36:B0:AB:BF
```

Una APK instalada antes con otra llave no se actualiza: hay que desinstalarla primero. Pasos para crear las credenciales de Google: [`docs/T25_inicio_sesion.md`](../docs/T25_inicio_sesion.md).

## Registrar (T17)

1. Cuestionario (el mismo que en Hoy: si ya se respondió allí, aparece respondido).
2. *Empezar entrenamiento*: los ejercicios del día de rutina con las series objetivo rellenas con la carga sugerida por el Motor de IA (o la última si no hay sugerencia). Por serie: carga (o lastre), repeticiones (o segundos) y RPE de 6 a 10; se marca al acabarla. Se pueden añadir o quitar series y ejercicios del catálogo, o hacer un entrenamiento libre.
3. El entrenamiento en curso se guarda en el móvil: si se cierra la app, sigue ahí.
4. *Terminar*: dureza (1-4) y notas → `POST /sessions` con las series marcadas. El backend recalcula la capa 3, así que Hoy (siguiente día de rutina) y Progreso se recargan solos.
5. La sesión recién guardada, o cualquiera de las últimas, se puede borrar (`DELETE /sessions/{id}`).

## Compilar y probar

Requiere JDK 17+ y el SDK de Android (plataforma 35). Android Studio lo instala solo; por línea de comandos, crea `local.properties` con `sdk.dir=/ruta/al/sdk`.

```bash
cd android
./gradlew testDebugUnitTest      # cliente de la API contra MockWebServer y render de las pantallas
./gradlew assembleDebug          # APK en app/build/outputs/apk/debug/app-debug.apk
```

Para instalarla en el móvil: copia el APK y ábrelo (hay que permitir instalar apps de origen desconocido) o usa `adb install -r app/build/outputs/apk/debug/app-debug.apk`.

## Progreso (T18) y Chat (T21)

- **Progreso:** por ejercicio, gráfica del 1RM estimado, la carga top o el volumen, con periodo de 1, 3 o 6 meses o todo (contado desde la última sesión) y la lista de sesiones. El botón (i) explica qué es cada medida.
- **Chat:** el límite diario de mensajes aparece arriba (en ámbar con 5 o menos y bloquea el envío al llegar a 0) y el aviso de respuestas orientativas está siempre visible.
- **Ayudas para principiantes:** explicación del RPE en Hoy y en Registrar, y zona de dolor en el cuestionario (`pain_zone_id`).
