package es.ull.train.data

import kotlinx.serialization.Serializable
import java.time.LocalDate
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import kotlin.math.roundToInt

/*
 * Entrenamiento en curso en la pantalla Registrar. Se guarda en el móvil (JSON) mientras se
 * entrena y, al terminar, se convierte en el `POST /sessions` del contrato (docs/api.md §3.5).
 * Los valores se guardan como texto para editarlos tal cual se escriben ("82,5").
 */

@Serializable
data class WorkoutDraft(
    val userId: Long,
    val date: String,
    /** HH:mm:ss; junto con la fecha y el día de rutina evita guardar dos veces la misma sesión. */
    val startTime: String,
    val startedAtMillis: Long,
    val programId: Long? = null,
    val programDay: Int? = null,
    val exercises: List<DraftExercise>,
) {
    val doneSets: Int get() = exercises.sumOf { e -> e.sets.count { it.done } }
    val totalSets: Int get() = exercises.sumOf { it.sets.size }
}

@Serializable
data class DraftExercise(
    val exerciseId: Int,
    val name: String,
    val loadType: String,
    val targetSets: Int,
    val targetReps: Int? = null,
    val targetRpe: Double? = null,
    /** Carga sugerida por el Motor de IA (en el campo que se registra). */
    val suggestedKg: Double? = null,
    val lastKg: Double? = null,
    val sets: List<DraftSet>,
)

@Serializable
data class DraftSet(
    /** kg: carga, lastre o asistencia según el tipo; vacío en los de peso corporal o tiempo. */
    val load: String = "",
    /** Repeticiones, o segundos si el ejercicio es por tiempo. */
    val reps: String = "",
    val rpe: Double? = null,
    val done: Boolean = false,
)

/** Qué se anota en cada tipo de carga (docs/api.md §3.2). */
enum class LoadField(val label: String?) {
    LOAD("kg"),
    ADDED("+kg"),
    ASSISTANCE("asist. kg"),
    NONE(null);

    companion object {
        fun of(loadType: String) = when (loadType) {
            "corporal" , "tiempo" -> NONE
            "corporal_lastre" -> ADDED
            "asistida" -> ASSISTANCE
            else -> LOAD
        }
    }
}

fun isTimed(loadType: String) = loadType == "tiempo"

/** "82,5" o "82.5" -> 82.5; vacío o no numérico -> null. */
fun parseNumber(text: String): Double? = text.trim().replace(',', '.').toDoubleOrNull()

/** 82.5 -> "82,5"; 80.0 -> "80". */
fun numberText(value: Double?): String = when {
    value == null -> ""
    value % 1.0 == 0.0 -> value.toLong().toString()
    else -> value.toString().replace('.', ',')
}

object Workouts {
    private val TIME = DateTimeFormatter.ofPattern("HH:mm:ss")

    /** Entrenamiento del día de rutina, con las series objetivo rellenas con la carga sugerida. */
    fun start(
        userId: Long,
        program: Program?,
        recommendation: Recommendation?,
        now: Long = System.currentTimeMillis(),
        date: LocalDate = LocalDate.now(),
        time: LocalTime = LocalTime.now(),
    ): WorkoutDraft {
        val loads = recommendation?.loads.orEmpty().associateBy { it.exerciseId }
        val day = program?.today
        return WorkoutDraft(
            userId = userId,
            date = date.toString(),
            startTime = time.withNano(0).format(TIME),
            startedAtMillis = now,
            programId = program?.id,
            programDay = day?.day,
            exercises = day?.exercises.orEmpty().sortedBy { it.order }.map { pe ->
                val rec = loads[pe.exerciseId]
                exercise(pe.exerciseId, pe.exerciseName, pe.loadType, pe.targetSets, pe.targetReps, pe.targetRpe, rec)
            },
        )
    }

    fun exercise(
        id: Int,
        name: String,
        loadType: String,
        targetSets: Int,
        targetReps: Int?,
        targetRpe: Double?,
        rec: LoadRecommendation? = null,
    ): DraftExercise {
        val suggested = rec?.suggestedLoadKg ?: rec?.lastLoadKg
        val load = if (LoadField.of(loadType) == LoadField.NONE) "" else numberText(suggested)
        return DraftExercise(
            exerciseId = id,
            name = name,
            loadType = loadType,
            targetSets = targetSets,
            targetReps = targetReps,
            targetRpe = targetRpe,
            suggestedKg = rec?.suggestedLoadKg,
            lastKg = rec?.lastLoadKg,
            sets = List(targetSets.coerceAtLeast(1)) { DraftSet(load = load, reps = targetReps?.toString() ?: "") },
        )
    }

    /** Nueva serie con los valores de la anterior (lo habitual en el gimnasio). */
    fun addSet(exercise: DraftExercise): DraftExercise {
        val last = exercise.sets.lastOrNull()
        return exercise.copy(sets = exercise.sets + DraftSet(load = last?.load ?: "", reps = last?.reps ?: "", rpe = last?.rpe))
    }

    /** Errores que impiden guardar, en español. Vacío si se puede enviar. */
    fun problems(draft: WorkoutDraft): List<String> {
        val out = mutableListOf<String>()
        if (draft.doneSets == 0) out += "Marca como hecha al menos una serie."
        draft.exercises.forEach { e ->
            val field = LoadField.of(e.loadType)
            e.sets.withIndex().filter { it.value.done }.forEach { (i, s) ->
                val where = "${e.name}, serie ${i + 1}"
                val reps = parseNumber(s.reps)
                val load = parseNumber(s.load)
                when {
                    reps == null || reps < 0 || reps % 1.0 != 0.0 ->
                        out += "$where: faltan ${if (isTimed(e.loadType)) "los segundos" else "las repeticiones"}."
                    !isTimed(e.loadType) && reps > 100 -> out += "$where: como mucho 100 repeticiones."
                    field == LoadField.LOAD && load == null -> out += "$where: falta la carga."
                    load != null && (load < 0 || load > 1000) -> out += "$where: la carga debe estar entre 0 y 1000 kg."
                    field != LoadField.NONE && s.load.isNotBlank() && load == null -> out += "$where: la carga no es un número."
                }
            }
        }
        return out
    }

    /** `POST /sessions` con las series marcadas como hechas. Llamar solo si [problems] está vacío. */
    fun toSession(
        draft: WorkoutDraft,
        questionnaire: Questionnaire?,
        hardness: Int?,
        notes: String?,
        now: Long = System.currentTimeMillis(),
    ): SessionCreate {
        val sets = mutableListOf<SetIn>()
        draft.exercises.forEachIndexed { index, e ->
            val field = LoadField.of(e.loadType)
            e.sets.filter { it.done }.forEachIndexed { n, s ->
                val load = parseNumber(s.load)
                val value = parseNumber(s.reps)?.roundToInt()
                sets += SetIn(
                    exerciseId = e.exerciseId,
                    exerciseOrder = index + 1,
                    setNumber = n + 1,
                    targetReps = if (isTimed(e.loadType)) null else e.targetReps,
                    reps = if (isTimed(e.loadType)) null else value,
                    durationS = if (isTimed(e.loadType)) value else null,
                    loadKg = if (field == LoadField.LOAD) load else null,
                    addedKg = if (field == LoadField.ADDED) load ?: 0.0 else null,
                    assistanceKg = if (field == LoadField.ASSISTANCE) load ?: 0.0 else null,
                    rpe = s.rpe,
                )
            }
        }
        val minutes = ((now - draft.startedAtMillis) / 60_000).toInt().coerceIn(1, 600)
        val answered = questionnaire?.takeIf {
            listOf(it.sleep, it.body, it.energy, it.extraActivity, it.pain).any { v -> v != null }
        }
        return SessionCreate(
            userId = draft.userId,
            programId = draft.programId,
            programDay = draft.programDay,
            date = draft.date,
            startTime = draft.startTime,
            durationMin = minutes,
            questionnaire = answered,
            sessionHardness = hardness,
            notes = notes?.trim()?.takeIf { it.isNotEmpty() }?.take(1000),
            sets = sets,
        )
    }
}
