package es.ull.train.ui.log

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import es.ull.train.data.DraftExercise
import es.ull.train.data.DraftSet
import es.ull.train.data.Exercise
import es.ull.train.data.MuscleGroup
import es.ull.train.data.Program
import es.ull.train.data.Questionnaire
import es.ull.train.data.Session
import es.ull.train.data.TrainRepository
import es.ull.train.data.WorkoutDraft
import es.ull.train.data.Workouts
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.toLoadable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class LogUiState(
    val program: Loadable<Program> = Loadable.Loading,
    /** Últimas sesiones guardadas (para revisarlas o borrar una por error). */
    val recent: List<Session> = emptyList(),
    /** Entrenamiento en curso; null antes de empezar. */
    val draft: WorkoutDraft? = null,
    val starting: Boolean = false,
    val finishing: Boolean = false,
    val saving: Boolean = false,
    /** Errores que impiden guardar o error del servidor, para la hoja de terminar. */
    val problems: List<String> = emptyList(),
    /** Sesión recién guardada: se muestra el resumen con la opción de deshacer. */
    val saved: Session? = null,
    val message: String? = null,
    val catalog: List<Exercise> = emptyList(),
    val muscleGroups: List<MuscleGroup> = emptyList(),
)

class LogViewModel(private val repository: TrainRepository) : ViewModel() {
    private val _state = MutableStateFlow(LogUiState(draft = repository.loadDraft()))
    val state: StateFlow<LogUiState> = _state.asStateFlow()

    val questionnaire: StateFlow<Questionnaire> = repository.questionnaire

    init {
        load()
        // T26: si se edita la rutina, el día que toca y sus ejercicios cambian.
        viewModelScope.launch { repository.dataVersion.drop(1).collect { refreshProgram() } }
    }

    fun load() {
        _state.update { it.copy(program = Loadable.Loading) }
        viewModelScope.launch {
            val program = repository.program().toLoadable()
            _state.update { it.copy(program = program) }
            loadRecent()
        }
        viewModelScope.launch {
            repository.exercises().onSuccess { list -> _state.update { it.copy(catalog = list) } }
            repository.muscleGroups().onSuccess { list -> _state.update { it.copy(muscleGroups = list) } }
        }
    }

    private suspend fun loadRecent() {
        repository.recentSessions(limit = 5).onSuccess { list -> _state.update { it.copy(recent = list) } }
    }

    fun updateQuestionnaire(transform: (Questionnaire) -> Questionnaire) = repository.updateQuestionnaire(transform)

    /** Empieza el día de rutina con las cargas de la recomendación (la pide si aún no está). */
    fun start() {
        val program = (_state.value.program as? Loadable.Ready)?.data
        _state.update { it.copy(starting = true, saved = null) }
        viewModelScope.launch {
            val rec = repository.lastRecommendation.value?.takeIf { it.programDay == program?.nextDay }
                ?: repository.recommendation().getOrNull()
            setDraft(Workouts.start(repository.userId, program, rec))
            _state.update { it.copy(starting = false) }
        }
    }

    /** Entrenamiento libre (sin rutina): se añaden los ejercicios a mano. */
    fun startEmpty() {
        setDraft(Workouts.start(repository.userId, null, null))
        _state.update { it.copy(saved = null) }
    }

    fun updateSet(exercise: Int, set: Int, transform: (DraftSet) -> DraftSet) = editExercise(exercise) { e ->
        e.copy(sets = e.sets.mapIndexed { i, s -> if (i == set) transform(s) else s })
    }

    fun addSet(exercise: Int) = editExercise(exercise, Workouts::addSet)

    fun removeSet(exercise: Int, set: Int) = editExercise(exercise) { e ->
        if (e.sets.size <= 1) e else e.copy(sets = e.sets.filterIndexed { i, _ -> i != set })
    }

    fun addExercise(exercise: Exercise) {
        val draft = _state.value.draft ?: return
        val timed = exercise.loadType == "tiempo"
        val reps = if (timed) 30 else exercise.repsMax ?: 10
        val new = Workouts.exercise(exercise.id, exercise.displayName, exercise.loadType, 3, reps, null)
        setDraft(draft.copy(exercises = draft.exercises + new))
    }

    fun removeExercise(index: Int) {
        val draft = _state.value.draft ?: return
        setDraft(draft.copy(exercises = draft.exercises.filterIndexed { i, _ -> i != index }))
    }

    fun discard() {
        repository.clearDraft()
        _state.update { it.copy(draft = null, finishing = false, problems = emptyList()) }
    }

    fun openFinish() = _state.update { s ->
        s.copy(finishing = true, problems = s.draft?.let(Workouts::problems).orEmpty())
    }

    fun closeFinish() = _state.update { it.copy(finishing = false, problems = emptyList()) }

    fun markAllDone() {
        val draft = _state.value.draft ?: return
        setDraft(draft.copy(exercises = draft.exercises.map { e -> e.copy(sets = e.sets.map { it.copy(done = true) }) }))
        _state.update { s -> s.copy(problems = s.draft?.let(Workouts::problems).orEmpty()) }
    }

    fun finish(hardness: Int?, notes: String?) {
        val draft = _state.value.draft ?: return
        val problems = Workouts.problems(draft)
        if (problems.isNotEmpty()) {
            _state.update { it.copy(problems = problems) }
            return
        }
        _state.update { it.copy(saving = true, problems = emptyList()) }
        viewModelScope.launch {
            val body = Workouts.toSession(draft, repository.questionnaire.value, hardness, notes)
            repository.saveSession(body)
                .onSuccess { session ->
                    _state.update { it.copy(draft = null, saving = false, finishing = false, saved = session) }
                    refreshProgram()
                }
                .onFailure { e -> _state.update { it.copy(saving = false, problems = listOf(e.message ?: "Could not save.")) } }
        }
    }

    /** Borra la sesión recién guardada (o una de las recientes). */
    fun deleteSession(sessionId: Long) {
        viewModelScope.launch {
            repository.deleteSession(sessionId)
                .onSuccess {
                    _state.update {
                        it.copy(
                            saved = it.saved?.takeIf { s -> s.id != sessionId },
                            message = "Session deleted.",
                        )
                    }
                    refreshProgram()
                }
                .onFailure { e -> _state.update { it.copy(message = e.message) } }
        }
    }

    fun dismissSaved() = _state.update { it.copy(saved = null) }

    fun messageShown() = _state.update { it.copy(message = null) }

    private suspend fun refreshProgram() {
        repository.program().onSuccess { p -> _state.update { it.copy(program = Loadable.Ready(p)) } }
        loadRecent()
    }

    private fun editExercise(index: Int, transform: (DraftExercise) -> DraftExercise) {
        val draft = _state.value.draft ?: return
        setDraft(draft.copy(exercises = draft.exercises.mapIndexed { i, e -> if (i == index) transform(e) else e }))
    }

    private fun setDraft(draft: WorkoutDraft) {
        repository.saveDraft(draft)
        _state.update { it.copy(draft = draft) }
    }
}
