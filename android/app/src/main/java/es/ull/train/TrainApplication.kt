package es.ull.train

import android.app.Application
import es.ull.train.data.ApiClient
import es.ull.train.data.AuthRepository
import es.ull.train.data.LocalUserSession
import es.ull.train.data.PreferencesStore
import es.ull.train.data.TrainApi
import es.ull.train.data.TrainRepository
import es.ull.train.data.UserSession
import es.ull.train.data.UsersRepository

class TrainApplication : Application() {
    private val api: TrainApi by lazy {
        ApiClient.create(
            BuildConfig.API_BASE_URL,
            debug = BuildConfig.DEBUG,
            token = { session.token },
            onUnauthorized = { session.signOut() },
        )
    }
    private val store by lazy { PreferencesStore(this) }

    val session: UserSession by lazy { LocalUserSession(store) }
    val users: UsersRepository by lazy { UsersRepository(api) }
    val auth: AuthRepository by lazy { AuthRepository(api, session) }

    private val repositories = mutableMapOf<Long, TrainRepository>()

    /** Un repositorio por usuario: al cambiar de usuario no se mezclan sus datos del día. */
    fun repositoryFor(userId: Long): TrainRepository =
        repositories.getOrPut(userId) { TrainRepository(api, userId, store) }
}
