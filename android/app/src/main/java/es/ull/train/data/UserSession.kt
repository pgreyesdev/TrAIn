package es.ull.train.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Quién ha entrado: con cuenta ([token] no nulo) o con un usuario de demo, sin cuenta. */
data class SignedInUser(
    val userId: Long,
    val token: String? = null,
    val email: String? = null,
    val name: String? = null,
) {
    val isDemo: Boolean get() = token == null
}

/**
 * Sesión de la app (T25). Se entra con una cuenta (correo y contraseña o Google: el backend da
 * un token y el `user_id`) o con un usuario de demo, sin cuenta. Se guarda en el móvil. El resto
 * de la app solo lee [userId] / [current]; el token lo añade el cliente HTTP ([token]).
 */
interface UserSession {
    /** null si no ha entrado nadie: la app muestra la pantalla de entrar. */
    val userId: StateFlow<Long?>
    val current: StateFlow<SignedInUser?>

    /** Token para `Authorization: Bearer` (null con un usuario de demo o sin sesión). */
    val token: String? get() = current.value?.token

    /**
     * Perfil elegido en una versión anterior de la app (sin login), para ofrecer vincularlo a una
     * cuenta nueva y no perder su historial.
     */
    val legacyUserId: Long?

    /** Entrar con un usuario de demo (sin cuenta). */
    fun signIn(userId: Long)

    /** Entrar con la respuesta de `/auth/register`, `/auth/login` o `/auth/google`. */
    fun signIn(auth: AuthResponse)

    fun signOut()

    fun forgetLegacyUser()
}

/** Sesión guardada en el móvil (SharedPreferences en la app, memoria en las pruebas). */
class LocalUserSession(private val store: KeyValueStore) : UserSession {
    private val _current = MutableStateFlow(load())
    override val current: StateFlow<SignedInUser?> = _current.asStateFlow()
    private val _userId = MutableStateFlow(_current.value?.userId)
    override val userId: StateFlow<Long?> = _userId.asStateFlow()

    override var legacyUserId: Long? = store.get(LEGACY)?.toLongOrNull()
        private set

    private fun load(): SignedInUser? {
        val id = store.get(USER_ID)?.toLongOrNull() ?: return null
        val token = store.get(TOKEN)
        if (token == null && store.get(DEMO) == null) {
            // Versión anterior sin login: no se entra sin cuenta, pero se recuerda el perfil.
            store.put(LEGACY, id.toString())
            store.put(USER_ID, null)
            return null
        }
        return SignedInUser(id, token, store.get(EMAIL), store.get(NAME))
    }

    private fun set(user: SignedInUser?) {
        store.put(USER_ID, user?.userId?.toString())
        store.put(TOKEN, user?.token)
        store.put(EMAIL, user?.email)
        store.put(NAME, user?.name)
        store.put(DEMO, if (user != null && user.isDemo) "1" else null)
        _current.value = user
        _userId.value = user?.userId
    }

    override fun signIn(userId: Long) = set(SignedInUser(userId))

    override fun signIn(auth: AuthResponse) {
        val token = requireNotNull(auth.token) { "Response without token" }
        val userId = requireNotNull(auth.userId) { "Response without user" }
        if (userId == legacyUserId) forgetLegacyUser()
        set(SignedInUser(userId, token, auth.email, auth.name))
    }

    override fun signOut() = set(null)

    override fun forgetLegacyUser() {
        store.put(LEGACY, null)
        legacyUserId = null
    }

    private companion object {
        const val USER_ID = "user_id"
        const val TOKEN = "auth_token"
        const val EMAIL = "auth_email"
        const val NAME = "auth_name"
        const val DEMO = "demo_user"
        const val LEGACY = "legacy_user_id"
    }
}

/** Almacén clave-valor mínimo (SharedPreferences en la app, memoria en las pruebas). */
interface KeyValueStore {
    fun get(key: String): String?

    /** null borra la clave. */
    fun put(key: String, value: String?)
}

class InMemoryStore : KeyValueStore {
    private val map = mutableMapOf<String, String>()
    override fun get(key: String) = map[key]
    override fun put(key: String, value: String?) {
        if (value == null) map.remove(key) else map[key] = value
    }
}

class PreferencesStore(context: Context) : KeyValueStore {
    private val prefs = context.getSharedPreferences("train", Context.MODE_PRIVATE)
    override fun get(key: String): String? = prefs.getString(key, null)
    override fun put(key: String, value: String?) {
        prefs.edit().apply { if (value == null) remove(key) else putString(key, value) }.apply()
    }
}
