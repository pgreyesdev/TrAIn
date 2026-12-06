package es.ull.train.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Quién usa la app. En el MVP no hay login: se elige un usuario de la lista (o se crea uno) y
 * se recuerda en el móvil. Un login futuro solo tiene que implementar esta interfaz (p. ej.
 * guardando el token y el `user_id` que devuelva el backend): el resto de la app solo lee
 * [userId] y llama a [signIn] / [signOut].
 */
interface UserSession {
    /** null si no hay nadie elegido: la app muestra la pantalla de elegir usuario. */
    val userId: StateFlow<Long?>

    fun signIn(userId: Long)

    fun signOut()
}

/** Elección de usuario guardada en el móvil, sin contraseña. */
class LocalUserSession(private val store: KeyValueStore) : UserSession {
    private val _userId = MutableStateFlow(store.get(KEY)?.toLongOrNull())
    override val userId: StateFlow<Long?> = _userId.asStateFlow()

    override fun signIn(userId: Long) {
        store.put(KEY, userId.toString())
        _userId.value = userId
    }

    override fun signOut() {
        store.put(KEY, null)
        _userId.value = null
    }

    private companion object {
        const val KEY = "user_id"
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
