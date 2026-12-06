# App Android

Responsable: Pablo. Tareas T16 a T18 y T21.

Kotlin + Jetpack Compose + Material 3, Retrofit + kotlinx.serialization y ViewModel + StateFlow. Consume el contrato de [`docs/api.md`](../docs/api.md).

## Estructura (T16)

```
android/
├── gradle/libs.versions.toml        # version catalog
├── gradle.properties                # trainApiUrl y trainDemoUserId
└── app/src/main/java/es/ull/train/
    ├── MainActivity.kt, TrainApplication.kt
    ├── data/
    │   ├── ApiModels.kt             # modelos del contrato (@SerialName en snake_case)
    │   ├── TrainApi.kt              # endpoints Retrofit
    │   ├── ApiClient.kt             # Retrofit + OkHttp + Json(ignoreUnknownKeys)
    │   └── TrainRepository.kt       # llamadas con Result y errores en español
    └── ui/
        ├── theme/                   # tema Material 3 (claro y oscuro)
        ├── navigation/TrainApp.kt   # barra inferior: Hoy, Registrar, Progreso, Chat
        ├── today/                   # cuestionario → estado del día, fatiga y cargas
        ├── log/                     # rutina del día (el registro de series llega en T17)
        ├── progress/                # e1RM por ejercicio con una gráfica sencilla (T18 la completa)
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

El usuario de demo es el 1 (`-PtrainDemoUserId=...` para otro de los 200 de la BD de demo). La app nunca llama al proveedor del LLM: el chat pasa siempre por el backend.

## Compilar y probar

Requiere JDK 17+ y el SDK de Android (plataforma 35). Android Studio lo instala solo; por línea de comandos, crea `local.properties` con `sdk.dir=/ruta/al/sdk`.

```bash
cd android
./gradlew testDebugUnitTest      # cliente de la API contra MockWebServer y render de las pantallas
./gradlew assembleDebug          # APK en app/build/outputs/apk/debug/app-debug.apk
```

Para instalarla en el móvil: copia el APK y ábrelo (hay que permitir instalar apps de origen desconocido) o usa `adb install -r app/build/outputs/apk/debug/app-debug.apk`.
