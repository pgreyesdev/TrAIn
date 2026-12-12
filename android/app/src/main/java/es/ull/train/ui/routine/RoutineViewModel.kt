package es.ull.train.ui.routine

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import es.ull.train.data.Exercise
import es.ull.train.data.Program
import es.ull.train.data.ProgramDayIn
import es.ull.train.data.ProgramExerciseIn
import es.ull.train.data.ProgramUpdate
import es.ull.train.data.SplitOption
import es.ull.train.data.TrainRepository
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.toLoadable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** Un ejercicio de la rutina mientras se edita (T26). */
data class RoutineExercise(
    val exerciseId: Int,
    val name: String,
    val group: String? = null,
    val loadType: String = "externa",
    val sets: Int = 3,
    val reps: Int? = 10,
    val rpe: Double? = 8.0,
    /** El Motor de IA sugiere cargas para él. */
    val inLoadModel: Boolean = true,
) {
    val timed: Boolean get() = loadType == "tiempo"
}

data class RoutineUiState(
    val program: Loadable<Program> = Loadable.Loading,
    /** Días de la rutina en edición: el día N es `days[N-1]`. */
    val days: List<List<RoutineExercise>> = emptyList(),
    val selectedDay: Int = 0,
    val catalog: List<Exercise> = emptyList(),
    val splits: List<SplitOption> = emptyList(),
    val dirty: Boolean = false,
    val saving: Boolean = false,
    val problems: List<String> = emptyList(),
    val message: String? = null,
)

/** Reglas del editor (las mismas que valida el backend en `PUT /users/{id}/program`). */
object RoutineRules {
    const val MIN_DAYS = 2
    const val MAX_DAYS = 6
    const val MAX_EXERCISES = 12
    val SETS = 1..10
    val REPS = 1..50
    val SECONDS = 10..600

    fun problems(days: List<List<RoutineExercise>>): List<String> = buildList {
        if (days.size !in MIN_DAYS..MAX_DAYS) add("A routine has between $MIN_DAYS and $MAX_DAYS days.")
        days.forEachIndexed { i, d ->
            if (d.isEmpty()) add("Day ${i + 1} has no exercises.")
            if (d.size > MAX_EXERCISES) add("Day ${i + 1} has more than $MAX_EXERCISES exercises.")
            if (d.map { it.exerciseId }.toSet().size != d.size) add("Day ${i + 1} repeats an exercise.")
        }
    }

    /** Series, reps y RPE de partida para un ejercicio nuevo, como los de la rutina generada. */
    fun defaults(exercise: Exercise, goal: String?): RoutineExercise {
        val compound = exercise.mechanics == "compuesto"
        val (sets, reps, rpe) = when (goal) {
            "fuerza" -> if (compound) Triple(4, 5, 8.0) else Triple(3, 10, 8.0)
            "mantenimiento" -> if (compound) Triple(3, 8, 7.0) else Triple(3, 12, 7.5)
            "perdida_grasa" -> if (compound) Triple(3, 10, 7.5) else Triple(3, 12, 8.0)
            else -> if (compound) Triple(3, 8, 8.0) else Triple(3, 12, 8.5)
        }
        val fittedReps = when (exercise.loadType) {
            "tiempo" -> 30
            else -> reps.coerceIn(exercise.repsMin ?: 1, exercise.repsMax ?: 50)
        }
        return of(exercise).copy(sets = sets, reps = fittedReps, rpe = rpe)
    }

    fun of(exercise: Exercise) = RoutineExercise(
        exerciseId = exercise.id,
        name = exercise.displayName,
        group = exercise.muscleGroup.name,
        loadType = exercise.loadType,
        inLoadModel = exercise.inLoadModel,
    )

    fun toUpdate(days: List<List<RoutineExercise>>, split: String? = null) = ProgramUpdate(
        days = days.map { d ->
            ProgramDayIn(d.map { ProgramExerciseIn(it.exerciseId, it.sets, it.reps, it.rpe) })
        },
        split = split,
    )

    fun fromProgram(program: Program, catalog: Map<Int, Exercise>): List<List<RoutineExercise>> =
        program.days.sortedBy { it.day }.map { day ->
            day.exercises.sortedBy { it.order }.map { x ->
                val e = catalog[x.exerciseId]
                RoutineExercise(
                    exerciseId = x.exerciseId,
                    name = e?.displayName ?: x.exerciseName,
                    group = e?.muscleGroup?.name,
                    loadType = x.loadType,
                    sets = x.targetSets,
                    reps = x.targetReps,
                    rpe = x.targetRpe,
                    inLoadModel = e?.inLoadModel ?: true,
                )
            }
        }
}

class RoutineViewModel(private val repository: TrainRepository) : ViewModel() {
    private val _state = MutableStateFlow(RoutineUiState())
    val state: StateFlow<RoutineUiState> = _state.asStateFlow()
    private var goal: String? = null

    init { load() }

    fun load() {
        _state.update { it.copy(program = Loadable.Loading) }
        viewModelScope.launch {
            val catalog = repository.exercises().getOrNull().orEmpty()
            repository.user().onSuccess { goal = it.goal }
            val program = repository.program()
            _state.update { s ->
                s.copy(
                    program = program.toLoadable(),
                    catalog = catalog,
                    days = program.getOrNull()?.let { RoutineRules.fromProgram(it, catalog.associateBy { e -> e.id }) }.orEmpty(),
                    selectedDay = program.getOrNull()?.let { (it.nextDay - 1).coerceIn(0, it.days.size - 1) } ?: 0,
                    dirty = false,
                    problems = emptyList(),
                )
            }
        }
        viewModelScope.launch {
            repository.splits().onSuccess { list -> _state.update { it.copy(splits = list) } }
        }
    }

    fun selectDay(index: Int) = _state.update { it.copy(selectedDay = index.coerceIn(0, it.days.size - 1)) }

    fun addDay() = edit { s ->
        if (s.days.size >= RoutineRules.MAX_DAYS) s else s.copy(days = s.days + listOf(emptyList()), selectedDay = s.days.size)
    }

    fun removeDay(index: Int) = edit { s ->
        if (s.days.size <= RoutineRules.MIN_DAYS) s
        else s.copy(
            days = s.days.filterIndexed { i, _ -> i != index },
            selectedDay = s.selectedDay.coerceAtMost(s.days.size - 2),
        )
    }

    fun addExercise(exercise: Exercise) = editDay { d ->
        if (d.any { it.exerciseId == exercise.id } || d.size >= RoutineRules.MAX_EXERCISES) d
        else d + RoutineRules.defaults(exercise, goal)
    }

    /** Cambia un ejercicio por otro conservando series y RPE (las reps se ajustan si cambia el tipo). */
    fun replaceExercise(index: Int, exercise: Exercise) = editDay { d ->
        if (d.withIndex().any { (i, x) -> i != index && x.exerciseId == exercise.id }) return@editDay d
        d.mapIndexed { i, x ->
            if (i != index) x
            else {
                val fresh = RoutineRules.defaults(exercise, goal)
                fresh.copy(sets = x.sets, rpe = x.rpe, reps = if (x.timed == fresh.timed) x.reps else fresh.reps)
            }
        }
    }

    fun removeExercise(index: Int) = editDay { d -> d.filterIndexed { i, _ -> i != index } }

    fun moveExercise(index: Int, delta: Int) = editDay { d ->
        val to = index + delta
        if (to !in d.indices) d else d.toMutableList().apply { add(to, removeAt(index)) }
    }

    fun update(index: Int, transform: (RoutineExercise) -> RoutineExercise) = editDay { d ->
        d.mapIndexed { i, x -> if (i == index) transform(x) else x }
    }

    fun discardChanges() {
        val program = (_state.value.program as? Loadable.Ready)?.data ?: return
        val catalog = _state.value.catalog.associateBy { it.id }
        _state.update { it.copy(days = RoutineRules.fromProgram(program, catalog), dirty = false, problems = emptyList()) }
    }

    fun save() {
        val days = _state.value.days
        val problems = RoutineRules.problems(days)
        if (problems.isNotEmpty()) {
            _state.update { it.copy(problems = problems) }
            return
        }
        _state.update { it.copy(saving = true, problems = emptyList()) }
        viewModelScope.launch {
            repository.updateProgram(RoutineRules.toUpdate(days))
                .onSuccess { p -> loaded(p, "Routine saved. It applies from your next workout.") }
                .onFailure { e -> _state.update { it.copy(saving = false, problems = listOf(e.message ?: "Could not save.")) } }
        }
    }

    fun generate(daysPerWeek: Int, split: String?) {
        _state.update { it.copy(saving = true, problems = emptyList()) }
        viewModelScope.launch {
            repository.generateProgram(daysPerWeek, split)
                .onSuccess { p -> loaded(p, "New routine ready. You can still edit it.") }
                .onFailure { e -> _state.update { it.copy(saving = false, problems = listOf(e.message ?: "Could not create the routine.")) } }
        }
    }

    fun messageShown() = _state.update { it.copy(message = null) }

    private fun loaded(program: Program, message: String) {
        val catalog = _state.value.catalog.associateBy { it.id }
        _state.update {
            it.copy(
                program = Loadable.Ready(program),
                days = RoutineRules.fromProgram(program, catalog),
                selectedDay = it.selectedDay.coerceIn(0, program.days.size - 1),
                dirty = false,
                saving = false,
                message = message,
            )
        }
    }

    private fun edit(transform: (RoutineUiState) -> RoutineUiState) = _state.update { s ->
        val next = transform(s)
        if (next === s) s else next.copy(dirty = true, problems = emptyList())
    }

    private fun editDay(transform: (List<RoutineExercise>) -> List<RoutineExercise>) = edit { s ->
        val day = s.days.getOrNull(s.selectedDay) ?: return@edit s
        val next = transform(day)
        if (next == day) s else s.copy(days = s.days.mapIndexed { i, d -> if (i == s.selectedDay) next else d })
    }
}
