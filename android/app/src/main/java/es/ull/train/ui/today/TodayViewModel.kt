package es.ull.train.ui.today

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import es.ull.train.data.MuscleGroup
import es.ull.train.data.Nutrition
import es.ull.train.data.Questionnaire
import es.ull.train.data.Recommendation
import es.ull.train.data.TrainRepository
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.toLoadable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** Flujo del día: primero el cuestionario y después la recomendación. */
data class TodayUiState(
    /** null mientras se responde el cuestionario. */
    val recommendation: Loadable<Recommendation>? = null,
)

class TodayViewModel(private val repository: TrainRepository) : ViewModel() {
    private val _state = MutableStateFlow(TodayUiState())
    val state: StateFlow<TodayUiState> = _state.asStateFlow()

    /** Compartido con Registrar: se envía con la sesión. */
    val questionnaire: StateFlow<Questionnaire> = repository.questionnaire

    private val _muscleGroups = MutableStateFlow<List<MuscleGroup>>(emptyList())
    val muscleGroups: StateFlow<List<MuscleGroup>> = _muscleGroups.asStateFlow()

    /** Hidratación y macros (T22); null si el backend no lo tiene o falla: la tarjeta no se muestra. */
    private val _nutrition = MutableStateFlow<Nutrition?>(null)
    val nutrition: StateFlow<Nutrition?> = _nutrition.asStateFlow()

    init {
        viewModelScope.launch { repository.nutrition().onSuccess { _nutrition.value = it } }
        viewModelScope.launch { repository.muscleGroups().onSuccess { _muscleGroups.value = it } }
        // Tras guardar o borrar una sesión, la recomendación que se ve ya no vale: se pide otra.
        viewModelScope.launch {
            repository.dataVersion.drop(1).collect {
                if (_state.value.recommendation != null) requestRecommendation()
            }
        }
    }

    fun updateQuestionnaire(transform: (Questionnaire) -> Questionnaire) = repository.updateQuestionnaire(transform)

    fun requestRecommendation() {
        _state.update { it.copy(recommendation = Loadable.Loading) }
        viewModelScope.launch {
            val result = repository.recommendation(questionnaire.value).toLoadable()
            _state.update { it.copy(recommendation = result) }
        }
    }

    fun editQuestionnaire() {
        _state.update { it.copy(recommendation = null) }
    }
}
