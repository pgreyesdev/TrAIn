package es.ull.train.ui.today

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import es.ull.train.data.Questionnaire
import es.ull.train.data.Recommendation
import es.ull.train.data.TrainRepository
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.toLoadable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** Flujo del día: primero el cuestionario y después la recomendación. */
data class TodayUiState(
    val questionnaire: Questionnaire = Questionnaire(),
    /** null mientras se responde el cuestionario. */
    val recommendation: Loadable<Recommendation>? = null,
)

class TodayViewModel(private val repository: TrainRepository) : ViewModel() {
    private val _state = MutableStateFlow(TodayUiState())
    val state: StateFlow<TodayUiState> = _state.asStateFlow()

    fun updateQuestionnaire(transform: (Questionnaire) -> Questionnaire) {
        _state.update { it.copy(questionnaire = transform(it.questionnaire)) }
    }

    fun requestRecommendation() {
        val q = _state.value.questionnaire
        _state.update { it.copy(recommendation = Loadable.Loading) }
        viewModelScope.launch {
            val result = repository.recommendation(q).toLoadable()
            _state.update { it.copy(recommendation = result) }
        }
    }

    fun editQuestionnaire() {
        _state.update { it.copy(recommendation = null) }
    }
}
