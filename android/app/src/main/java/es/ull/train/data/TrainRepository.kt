package es.ull.train.data

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.serialization.SerializationException
import retrofit2.HttpException
import java.io.IOException

/**
 * Punto único de acceso a la API para los ViewModel de un usuario. Convierte errores en textos
 * en español. Hay una instancia por usuario elegido (ver [UserSession]); guarda además el estado
 * del día que comparten Hoy y Registrar: el cuestionario, la última recomendación y el
 * entrenamiento en curso.
 */
class TrainRepository(
    private val api: TrainApi,
    val userId: Long,
    private val store: KeyValueStore = InMemoryStore(),
) {

    private var exercisesCache: List<Exercise>? = null
    private var muscleGroupsCache: List<MuscleGroup>? = null

    /** Cuestionario de hoy: se responde en Hoy o en Registrar y se envía con la sesión. */
    private val _questionnaire = MutableStateFlow(Questionnaire())
    val questionnaire: StateFlow<Questionnaire> = _questionnaire.asStateFlow()

    /** Última recomendación pedida (rellena las cargas al empezar a entrenar). */
    private val _lastRecommendation = MutableStateFlow<Recommendation?>(null)
    val lastRecommendation: StateFlow<Recommendation?> = _lastRecommendation.asStateFlow()

    /** Sube cada vez que se guarda o se borra una sesión: Hoy y Progreso se recargan. */
    private val _dataVersion = MutableStateFlow(0)
    val dataVersion: StateFlow<Int> = _dataVersion.asStateFlow()

    fun updateQuestionnaire(transform: (Questionnaire) -> Questionnaire) = _questionnaire.update(transform)

    suspend fun health() = apiCall { api.health() }

    suspend fun user() = apiCall { api.user(userId) }

    suspend fun program() = apiCall { api.program(userId) }

    suspend fun splits() = apiCall { api.splits() }

    /** T26: guarda la rutina editada como versión nueva; Hoy y Registrar se recargan. */
    suspend fun updateProgram(update: ProgramUpdate) =
        apiCall { api.updateProgram(userId, update) }.onSuccess { programChanged() }

    /** T26: genera una rutina nueva con la división y los días elegidos. */
    suspend fun generateProgram(daysPerWeek: Int, split: String?) =
        apiCall { api.generateProgram(userId, ProgramGenerate(daysPerWeek, split)) }.onSuccess { programChanged() }

    private fun programChanged() {
        _lastRecommendation.value = null
        _dataVersion.update { it + 1 }
    }

    suspend fun exercises(): Result<List<Exercise>> {
        exercisesCache?.let { return Result.success(it) }
        return apiCall { api.exercises() }.onSuccess { exercisesCache = it }
    }

    /** Para elegir la zona de dolor del cuestionario. */
    suspend fun muscleGroups(): Result<List<MuscleGroup>> {
        muscleGroupsCache?.let { return Result.success(it) }
        return apiCall { api.muscleGroups() }.onSuccess { muscleGroupsCache = it }
    }

    suspend fun recommendation(q: Questionnaire = questionnaire.value) = apiCall {
        api.recommendations(
            userId = userId,
            sleep = q.sleep,
            body = q.body,
            energy = q.energy,
            extraActivity = q.extraActivity,
            pain = q.pain,
            painZoneId = q.painZoneId,
        )
    }.onSuccess { _lastRecommendation.value = it }

    suspend fun progress(exerciseId: Int) = apiCall { api.progress(userId, exerciseId) }

    suspend fun nutrition() = apiCall { api.nutrition(userId) }

    suspend fun recentSessions(limit: Int = 10) = apiCall { api.sessions(userId, limit = limit) }

    suspend fun saveSession(session: SessionCreate) = apiCall { api.createSession(session) }.onSuccess {
        clearDraft()
        _lastRecommendation.value = null
        _dataVersion.update { it + 1 }
    }

    suspend fun deleteSession(sessionId: Long) = apiCall {
        val response = api.deleteSession(sessionId, userId)
        if (!response.isSuccessful) throw HttpException(response)
    }.onSuccess { _dataVersion.update { it + 1 } }

    suspend fun chat(message: String, history: List<ChatMessage>) = apiCall {
        api.chat(ChatRequest(userId = userId, message = message, history = history.takeLast(20)))
    }

    // --- Entrenamiento en curso (se guarda en el móvil por si se cierra la app) ---

    private val draftKey = "draft_$userId"

    fun loadDraft(): WorkoutDraft? = store.get(draftKey)?.let {
        runCatching { ApiClient.json.decodeFromString(WorkoutDraft.serializer(), it) }.getOrNull()
    }

    fun saveDraft(draft: WorkoutDraft) =
        store.put(draftKey, ApiClient.json.encodeToString(WorkoutDraft.serializer(), draft))

    fun clearDraft() = store.put(draftKey, null)
}

/** Llamadas que no dependen del usuario: elegir uno existente o darse de alta. */
class UsersRepository(private val api: TrainApi) {
    suspend fun users() = apiCall { api.users(limit = 500) }

    suspend fun splits() = apiCall { api.splits() }

    suspend fun createUser(user: UserCreate) = apiCall { api.createUser(user) }
}

/** Inicio de sesión (T25): cada llamada que entra guarda la sesión en [session]. */
class AuthRepository(private val api: TrainApi, private val session: UserSession) {
    suspend fun config() = apiCall { api.authConfig() }

    suspend fun login(email: String, password: String) =
        apiCall { api.login(LoginRequest(email.trim(), password)) }.onSuccess(session::signIn)

    /** Con [profile] crea un usuario nuevo; con [linkUserId], vincula un perfil ya creado. */
    suspend fun register(email: String, password: String, name: String?, profile: UserCreate?, linkUserId: Long? = null) =
        apiCall {
            api.register(RegisterRequest(email.trim(), password, name?.trim()?.ifBlank { null }, profile, linkUserId))
        }.onSuccess(session::signIn)

    /** Si la cuenta de Google es nueva y no se envía perfil, la respuesta es `needs_profile` (sin entrar). */
    suspend fun google(idToken: String, profile: UserCreate? = null, linkUserId: Long? = null) =
        apiCall { api.google(GoogleLoginRequest(idToken, profile, linkUserId)) }
            .onSuccess { if (!it.needsProfile) session.signIn(it) }

    /** Perfil de la versión anterior de la app que se puede vincular (null si no hay o es de demo). */
    suspend fun legacyUser(): User? {
        val id = session.legacyUserId ?: return null
        val user = apiCall { api.user(id) }.getOrNull() ?: return null
        if (user.synthetic) session.forgetLegacyUser()
        return user.takeIf { !it.synthetic }
    }

    suspend fun signOut() {
        if (session.token != null) apiCall { api.logout() }
        session.signOut()
    }
}

class ApiError(message: String) : Exception(message)

internal suspend fun <T> apiCall(block: suspend () -> T): Result<T> = try {
    Result.success(block())
} catch (e: HttpException) {
    Result.failure(ApiError(httpMessage(e)))
} catch (e: IOException) {
    Result.failure(ApiError("Can't reach the server. Check your connection."))
} catch (e: SerializationException) {
    Result.failure(ApiError("Unexpected response from the server."))
}

private fun httpMessage(e: HttpException): String {
    val body = e.response()?.errorBody()?.string()
    val detail = body?.let {
        runCatching { ApiClient.json.decodeFromString(ErrorResponse.serializer(), it).detail }.getOrNull()
    }
    return detail ?: when (e.code()) {
        401 -> "Please sign in again."
        404 -> "Not found."
        422 -> "Invalid data."
        503 -> "The server is not available right now."
        else -> "Server error (${e.code()})."
    }
}
