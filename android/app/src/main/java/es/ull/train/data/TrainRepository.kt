package es.ull.train.data

import kotlinx.serialization.SerializationException
import retrofit2.HttpException
import java.io.IOException

/** Punto único de acceso a la API para los ViewModel. Convierte errores en textos en español. */
class TrainRepository(private val api: TrainApi, val userId: Long) {

    private var exercisesCache: List<Exercise>? = null

    suspend fun health() = call { api.health() }

    suspend fun program() = call { api.program(userId) }

    suspend fun exercises(): Result<List<Exercise>> {
        exercisesCache?.let { return Result.success(it) }
        return call { api.exercises() }.onSuccess { exercisesCache = it }
    }

    suspend fun recommendation(q: Questionnaire) = call {
        api.recommendations(
            userId = userId,
            sleep = q.sleep,
            body = q.body,
            energy = q.energy,
            extraActivity = q.extraActivity,
            pain = q.pain,
            painZoneId = q.painZoneId,
        )
    }

    suspend fun progress(exerciseId: Int) = call { api.progress(userId, exerciseId) }

    suspend fun recentSessions(limit: Int = 10) = call { api.sessions(userId, limit = limit) }

    suspend fun chat(message: String, history: List<ChatMessage>) = call {
        api.chat(ChatRequest(userId = userId, message = message, history = history.takeLast(20)))
    }

    private suspend fun <T> call(block: suspend () -> T): Result<T> = try {
        Result.success(block())
    } catch (e: HttpException) {
        Result.failure(ApiError(httpMessage(e)))
    } catch (e: IOException) {
        Result.failure(ApiError("No se puede conectar con el servidor. Revisa la conexión."))
    } catch (e: SerializationException) {
        Result.failure(ApiError("Respuesta inesperada del servidor."))
    }

    private fun httpMessage(e: HttpException): String {
        val body = e.response()?.errorBody()?.string()
        val detail = body?.let {
            runCatching { ApiClient.json.decodeFromString(ErrorResponse.serializer(), it).detail }.getOrNull()
        }
        return detail ?: when (e.code()) {
            404 -> "No encontrado."
            422 -> "Datos no válidos."
            503 -> "El servidor no está disponible ahora."
            else -> "Error del servidor (${e.code()})."
        }
    }
}

class ApiError(message: String) : Exception(message)
