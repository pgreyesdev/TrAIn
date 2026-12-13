package es.ull.train.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/*
 * Modelos del contrato de la API (docs/api.md, backend/app/schemas.py).
 * Campos en snake_case con @SerialName; valores enumerados en español.
 * Fechas como String ISO 8601 (YYYY-MM-DD) para no depender de librerías de fechas.
 */

@Serializable
enum class DayStatus {
    @SerialName("entrenar") TRAIN,
    @SerialName("suave") LIGHT,
    @SerialName("descansar") REST,
}

@Serializable
enum class ChatRole {
    @SerialName("user") USER,
    @SerialName("assistant") ASSISTANT,
}

@Serializable
enum class ChatStatus {
    @SerialName("ok") OK,
    @SerialName("no_api_key") NO_API_KEY,
    @SerialName("limit_reached") LIMIT_REACHED,
    @SerialName("error") ERROR,
}

@Serializable
data class Health(
    val status: String,
    @SerialName("api_version") val apiVersion: String,
    val database: Boolean,
    @SerialName("models_loaded") val modelsLoaded: Boolean,
    @SerialName("model_version") val modelVersion: String? = null,
    @SerialName("llm_configured") val llmConfigured: Boolean,
)

@Serializable
data class MuscleGroup(val id: Int, val name: String)

@Serializable
data class Exercise(
    val id: Int,
    val name: String,
    @SerialName("name_en") val nameEn: String? = null,
    @SerialName("muscle_group") val muscleGroup: MuscleGroup,
    val pattern: String,
    val mechanics: String,
    val equipment: String,
    @SerialName("load_type") val loadType: String,
    val laterality: String,
    @SerialName("increment_kg") val incrementKg: Double,
    @SerialName("reps_min") val repsMin: Int? = null,
    @SerialName("reps_max") val repsMax: Int? = null,
    @SerialName("lower_body") val lowerBody: Boolean,
    @SerialName("in_load_model") val inLoadModel: Boolean,
) {
    /** English name for the UI (the app is in English); Spanish if the backend has none. */
    val displayName: String get() = nameEn ?: name
}

@Serializable
data class User(
    val id: Long,
    val sex: String? = null,
    @SerialName("birth_date") val birthDate: String? = null,
    @SerialName("height_cm") val heightCm: Double? = null,
    @SerialName("weight_kg") val weightKg: Double? = null,
    val level: String,
    val goal: String,
    @SerialName("days_per_week") val daysPerWeek: Int? = null,
    @SerialName("signup_date") val signupDate: String,
    val synthetic: Boolean,
)

/** Fila de `GET /users`: lo justo para elegir usuario. */
@Serializable
data class UserSummary(
    val id: Long,
    val level: String,
    val goal: String,
    @SerialName("days_per_week") val daysPerWeek: Int? = null,
    @SerialName("signup_date") val signupDate: String,
    val synthetic: Boolean,
    @SerialName("session_count") val sessionCount: Int,
    @SerialName("last_session_date") val lastSessionDate: String? = null,
)

@Serializable
data class UserCreate(
    val sex: String? = null,
    @SerialName("birth_date") val birthDate: String? = null,
    @SerialName("height_cm") val heightCm: Double? = null,
    @SerialName("weight_kg") val weightKg: Double,
    val level: String,
    val goal: String,
    @SerialName("days_per_week") val daysPerWeek: Int,
    /** T26: null = la división por defecto para esos días. */
    val split: String? = null,
)

@Serializable
data class ProgramExercise(
    val order: Int,
    @SerialName("exercise_id") val exerciseId: Int,
    @SerialName("exercise_name") val exerciseName: String,
    @SerialName("load_type") val loadType: String,
    @SerialName("target_sets") val targetSets: Int,
    @SerialName("target_reps") val targetReps: Int? = null,
    @SerialName("target_rpe") val targetRpe: Double? = null,
)

@Serializable
data class ProgramDay(val day: Int, val exercises: List<ProgramExercise>)

@Serializable
data class Program(
    val id: Long,
    @SerialName("user_id") val userId: Long,
    val split: String,
    @SerialName("start_date") val startDate: String,
    val days: List<ProgramDay>,
    @SerialName("next_day") val nextDay: Int,
    val version: Int = 1,
) {
    val today: ProgramDay? get() = days.firstOrNull { it.day == nextDay }
}

/** Una fila de `GET /catalog/splits` (T26). */
@Serializable
data class SplitOption(
    val split: String,
    @SerialName("days_per_week") val daysPerWeek: List<Int>,
    @SerialName("default_for") val defaultFor: List<Int> = emptyList(),
)

/** `POST /users/{id}/program` (T26): rutina nueva generada automáticamente. */
@Serializable
data class ProgramGenerate(
    @SerialName("days_per_week") val daysPerWeek: Int,
    val split: String? = null,
)

@Serializable
data class ProgramExerciseIn(
    @SerialName("exercise_id") val exerciseId: Int,
    @SerialName("target_sets") val targetSets: Int,
    @SerialName("target_reps") val targetReps: Int? = null,
    @SerialName("target_rpe") val targetRpe: Double? = null,
)

@Serializable
data class ProgramDayIn(val exercises: List<ProgramExerciseIn>)

/** `PUT /users/{id}/program` (T26): la rutina editada; el día N es `days[N-1]`. */
@Serializable
data class ProgramUpdate(val days: List<ProgramDayIn>, val split: String? = null)

/** Cuestionario corto previo al entrenamiento. Todas las respuestas son opcionales. */
@Serializable
data class Questionnaire(
    val sleep: Int? = null,
    val body: Int? = null,
    val energy: Int? = null,
    @SerialName("extra_activity") val extraActivity: Int? = null,
    val pain: Boolean? = null,
    @SerialName("pain_zone_id") val painZoneId: Int? = null,
)

@Serializable
data class SetIn(
    @SerialName("exercise_id") val exerciseId: Int,
    @SerialName("exercise_order") val exerciseOrder: Int,
    @SerialName("set_number") val setNumber: Int,
    val type: String = "efectiva",
    @SerialName("target_reps") val targetReps: Int? = null,
    val reps: Int? = null,
    @SerialName("load_kg") val loadKg: Double? = null,
    @SerialName("added_kg") val addedKg: Double? = null,
    @SerialName("assistance_kg") val assistanceKg: Double? = null,
    @SerialName("duration_s") val durationS: Int? = null,
    @SerialName("distance_m") val distanceM: Double? = null,
    val rpe: Double? = null,
    val completed: Boolean = true,
)

@Serializable
data class SetOut(
    val id: Long,
    @SerialName("exercise_id") val exerciseId: Int,
    @SerialName("exercise_order") val exerciseOrder: Int,
    @SerialName("set_number") val setNumber: Int,
    val type: String,
    @SerialName("target_reps") val targetReps: Int? = null,
    val reps: Int? = null,
    @SerialName("load_kg") val loadKg: Double? = null,
    @SerialName("added_kg") val addedKg: Double? = null,
    @SerialName("assistance_kg") val assistanceKg: Double? = null,
    @SerialName("duration_s") val durationS: Int? = null,
    @SerialName("distance_m") val distanceM: Double? = null,
    val rpe: Double? = null,
    val completed: Boolean,
)

@Serializable
data class SessionCreate(
    @SerialName("user_id") val userId: Long,
    @SerialName("program_id") val programId: Long? = null,
    @SerialName("program_day") val programDay: Int? = null,
    val date: String,
    @SerialName("start_time") val startTime: String? = null,
    @SerialName("duration_min") val durationMin: Int? = null,
    val questionnaire: Questionnaire? = null,
    @SerialName("session_hardness") val sessionHardness: Int? = null,
    val notes: String? = null,
    val sets: List<SetIn>,
)

@Serializable
data class Session(
    val id: Long,
    @SerialName("user_id") val userId: Long,
    @SerialName("program_id") val programId: Long? = null,
    @SerialName("program_day") val programDay: Int? = null,
    val date: String,
    @SerialName("start_time") val startTime: String? = null,
    @SerialName("duration_min") val durationMin: Int? = null,
    val questionnaire: Questionnaire? = null,
    @SerialName("session_hardness") val sessionHardness: Int? = null,
    val notes: String? = null,
    val sets: List<SetOut>,
)

@Serializable
data class StatusProbabilities(val entrenar: Double, val suave: Double, val descansar: Double)

@Serializable
data class LoadRecommendation(
    @SerialName("exercise_id") val exerciseId: Int,
    @SerialName("exercise_name") val exerciseName: String,
    @SerialName("load_type") val loadType: String,
    @SerialName("target_sets") val targetSets: Int,
    @SerialName("target_reps") val targetReps: Int? = null,
    @SerialName("target_rpe") val targetRpe: Double? = null,
    @SerialName("last_date") val lastDate: String? = null,
    @SerialName("last_load_kg") val lastLoadKg: Double? = null,
    @SerialName("change_kg") val changeKg: Double? = null,
    @SerialName("suggested_load_kg") val suggestedLoadKg: Double? = null,
    val capped: Boolean,
)

@Serializable
data class Recommendation(
    @SerialName("user_id") val userId: Long,
    val date: String,
    @SerialName("program_day") val programDay: Int? = null,
    val status: DayStatus,
    @SerialName("status_probabilities") val statusProbabilities: StatusProbabilities,
    val fatigue: Double,
    val loads: List<LoadRecommendation>,
    val explanation: String,
    @SerialName("questionnaire_used") val questionnaireUsed: Boolean,
    @SerialName("model_version") val modelVersion: String,
    @SerialName("generated_at") val generatedAt: String,
)

@Serializable
data class ProgressPoint(
    val date: String,
    @SerialName("session_id") val sessionId: Long,
    val e1rm: Double? = null,
    @SerialName("top_load_kg") val topLoadKg: Double? = null,
    @SerialName("top_reps") val topReps: Int? = null,
    @SerialName("top_rpe") val topRpe: Double? = null,
    @SerialName("volume_kg") val volumeKg: Double? = null,
    @SerialName("working_sets") val workingSets: Int? = null,
)

@Serializable
data class Progress(
    @SerialName("user_id") val userId: Long,
    @SerialName("exercise_id") val exerciseId: Int,
    @SerialName("exercise_name") val exerciseName: String,
    val points: List<ProgressPoint>,
)

/** Pautas de hidratación y macros (T22, `GET /users/{id}/nutrition`). */
@Serializable
data class Nutrition(
    @SerialName("user_id") val userId: Long,
    @SerialName("weight_kg") val weightKg: Double,
    val goal: String,
    @SerialName("water_rest_l") val waterRestL: Double,
    @SerialName("water_training_l") val waterTrainingL: Double,
    @SerialName("water_pre_workout_ml") val waterPreWorkoutMl: List<Int>,
    @SerialName("protein_g") val proteinG: Int,
    @SerialName("protein_per_meal_g") val proteinPerMealG: Int,
    @SerialName("energy_kcal") val energyKcal: Int? = null,
    @SerialName("fat_g") val fatG: Int? = null,
    @SerialName("carbs_g") val carbsG: Int? = null,
    val method: String,
    val notes: List<String> = emptyList(),
    val disclaimer: String,
)

@Serializable
data class ChatMessage(val role: ChatRole, val content: String)

@Serializable
data class ChatRequest(
    @SerialName("user_id") val userId: Long,
    val message: String,
    val history: List<ChatMessage> = emptyList(),
)

@Serializable
data class ChatResponse(
    val status: ChatStatus,
    val reply: String,
    @SerialName("tools_used") val toolsUsed: List<String> = emptyList(),
    /** Fragmentos de la base de conocimiento (`documento#sección`) que recibió el agente. */
    val sources: List<String> = emptyList(),
    /** Regla de seguridad aplicada: none, medical, pain, emergency o self_harm. */
    val safety: String = "none",
    @SerialName("messages_left_today") val messagesLeftToday: Int,
)

/** Cuerpo de los errores 4xx/5xx (salvo 422, cuyo `detail` es una lista). */
@Serializable
data class ErrorResponse(val detail: String)

// --- Inicio de sesión (T25, docs/api.md §3.10) ---

@Serializable
data class AuthConfig(@SerialName("google_client_id") val googleClientId: String? = null)

@Serializable
data class RegisterRequest(
    val email: String,
    val password: String,
    val name: String? = null,
    val profile: UserCreate? = null,
    @SerialName("user_id") val userId: Long? = null,
)

@Serializable
data class LoginRequest(val email: String, val password: String)

@Serializable
data class GoogleLoginRequest(
    @SerialName("id_token") val idToken: String,
    val profile: UserCreate? = null,
    @SerialName("user_id") val userId: Long? = null,
)

@Serializable
data class AuthResponse(
    val status: String,
    val token: String? = null,
    @SerialName("user_id") val userId: Long? = null,
    val email: String? = null,
    val name: String? = null,
) {
    val needsProfile get() = status == "needs_profile"
}

@Serializable
data class Account(
    @SerialName("user_id") val userId: Long,
    val email: String? = null,
    val name: String? = null,
    @SerialName("has_password") val hasPassword: Boolean = false,
    @SerialName("has_google") val hasGoogle: Boolean = false,
)
