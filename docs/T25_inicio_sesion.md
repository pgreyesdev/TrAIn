# T25 · Inicio de sesión con correo o Google

12/12/2026 · Pablo.

## Qué hay

- **Backend** (`backend/app/auth/`, `backend/app/routers/auth.py`): tablas `cuenta` y `token_sesion` (`app/auth/schema.sql`, la API las crea al arrancar con `IF NOT EXISTS`, también sobre la BD ya desplegada), contraseñas con scrypt, tokens opacos de 90 días (solo se guarda su SHA-256) y verificación del ID token de Google con sus claves públicas (PyJWT). Rutas en `docs/api.md` §3.10.
- **Regla de acceso**: los datos de un usuario con cuenta piden el token de esa cuenta (401 si no). Los usuarios sin cuenta, como los 200 de demo, siguen abiertos.
- **App** (`android/.../ui/auth/`): entrar, crear cuenta, Google con Credential Manager y usuarios de demo. Ver `android/README.md`.
- **Pruebas**: `backend/tests/test_auth.py` (19) y `android/.../AuthTest.kt` (7), con Google simulado.

## Activar Google (lo hace Pablo, unos 10 minutos)

No hace falta Firebase. Todo en <https://console.cloud.google.com/> con tu cuenta de Google:

1. **Proyecto**: arriba, selector de proyectos → *Proyecto nuevo* → nombre `TrAIn` → *Crear*.
2. **Pantalla de consentimiento** (*APIs y servicios* → *Pantalla de consentimiento de OAuth*, o *Google Auth Platform*): *Empezar* → nombre de la app `TrAIn`, tu correo de asistencia → público **Externo** → tu correo de contacto → *Crear*. En *Público*, mientras esté en modo *Prueba*, añade como **usuarios de prueba** las cuentas de Google con las que vais a entrar (la tuya, la de Sergio y la de Adrián, y la del móvil de la presentación).
3. **Cliente Android** (*Clientes* → *Crear cliente*): tipo **Android**, nombre `TrAIn Android`, nombre del paquete `es.ull.train`, huella SHA-1:
   ```
   CB:07:F9:B4:25:18:6F:1C:D7:B0:DC:2C:E6:91:66:7A:36:B0:AB:BF
   ```
   (la de `android/app/debug.keystore`; compruébala con `keytool -list -v -keystore android/app/debug.keystore -storepass android`). Este cliente no se copia en ningún sitio: solo autoriza a la app firmada con esa llave.
4. **Cliente web** (*Crear cliente* otra vez): tipo **Aplicación web**, nombre `TrAIn backend`, sin orígenes ni URIs. Copia su **ID de cliente** (`….apps.googleusercontent.com`). No necesitas el secreto.
5. **Backend**: guarda el ID del cliente web como secreto en Fly (no es una clave secreta, pero así no se toca `fly.toml`):
   ```bash
   fly secrets set GOOGLE_CLIENT_ID='XXXX.apps.googleusercontent.com'
   ```
   En local, la misma línea en `backend/.env`.

Al reiniciar el backend, `GET /auth/config` devuelve ese ID y la app enseña *Continuar con Google* sin recompilar.

Si al pulsar el botón sale "Google no reconoce esta app", la SHA-1 o el paquete del cliente Android no coinciden con la APK instalada. Si sale "No hay ninguna cuenta de Google en el móvil", añade una en Ajustes (en el emulador, una imagen con Google Play).

## Desplegar

```bash
fly deploy --ha=false
```

La tabla `cuenta` se crea sola al arrancar. Sin `GOOGLE_CLIENT_ID` todo funciona salvo el botón de Google.

## Límites (MVP)

- No se verifica el correo ni hay "he olvidado mi contraseña".
- `GET /users` sigue listando todos los usuarios (la app solo enseña los de demo); los datos de un usuario con cuenta están protegidos.
- `POST /users` sigue abierto por compatibilidad con el contrato; la app ya no lo usa.
