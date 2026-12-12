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
    │   ├── UserSession.kt           # usuario elegido (aquí encajará el login)
    │   └── Workout.kt               # entrenamiento en curso → POST /sessions
    └── ui/
        ├── theme/                   # tema Material 3 (claro y oscuro)
        ├── navigation/TrainApp.kt   # barra inferior: Hoy, Registrar, Progreso, Chat
        ├── today/                   # cuestionario → estado del día, fatiga y cargas
        ├── users/                   # elegir usuario o crear perfil
        ├── profile/                 # perfil y "Cambiar de usuario"
        ├── log/                     # Registrar: cuestionario, series, dureza, guardar y deshacer
        ├── progress/                # T18: 1RM estimado, carga top o volumen por ejercicio, por periodo
        ├── chat/                    # chat con el agente (POST /chat)
        └── common/                  # estados de carga, errores y formato
```

## Diseño

Tema oscuro propio (`ui/theme/Theme.kt`): fondo grafito, acento lima y verde, ámbar y rojo para entrenar, suave y descansar. Tipografías Outfit (títulos) e Inter (texto), incluidas en `res/font` con licencia SIL Open Font License 1.1. Los componentes comunes (cabecera, tarjetas, píldoras y selector) están en `ui/common/Components.kt`.

Capturas sin emulador (Robolectric + Roborazzi), con datos de ejemplo:

```bash
./gradlew testDebugUnitTest -Pscreenshots   # PNG en app/build/screenshots/
```

## Backend al que apunta

Por defecto, el backend desplegado en Fly.io: `https://train-backend-marbled-glade-3627.fly.dev/` (`trainApiUrl` en `gradle.properties`). Para usar el backend local desde el emulador:

```bash
./gradlew assembleDebug -PtrainApiUrl=http://10.0.2.2:8000/
```

La app nunca llama al proveedor del LLM: el chat pasa siempre por el backend.

## Usuarios (sin login)

Al abrirla por primera vez, la app pide elegir un usuario (`GET /users`: los 200 de demo y los creados en la app) o crear un perfil (`POST /users`, con la rutina que genera el backend). El `user_id` se recuerda en el móvil; se cambia con el botón redondo de la esquina (perfil → *Cambiar de usuario*). Todo lo que depende del usuario lee `UserSession.userId`, así que un login futuro solo tiene que implementar `UserSession` (guardar el token y el `user_id` del backend).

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
