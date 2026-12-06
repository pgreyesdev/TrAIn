package es.ull.train.ui.log

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Card
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import es.ull.train.data.Program
import es.ull.train.data.TrainRepository
import es.ull.train.ui.common.ErrorBox
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.LoadingBox
import es.ull.train.ui.common.factory
import es.ull.train.ui.common.formatKg
import es.ull.train.ui.common.toLoadable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class LogViewModel(private val repository: TrainRepository) : ViewModel() {
    private val _program = MutableStateFlow<Loadable<Program>>(Loadable.Loading)
    val program: StateFlow<Loadable<Program>> = _program.asStateFlow()

    init { load() }

    fun load() {
        _program.value = Loadable.Loading
        viewModelScope.launch { _program.value = repository.program().toLoadable() }
    }
}

private val SPLIT_LABELS = mapOf(
    "full_body" to "Full body",
    "torso_pierna" to "Torso / pierna",
    "ppl" to "Empuje / tirón / pierna",
    "weider" to "Weider",
)

/** Ejercicios del día de rutina. El registro de series por ejercicio llega en la T17. */
@Composable
fun LogScreen(repository: TrainRepository) {
    val vm: LogViewModel = viewModel(factory = factory { LogViewModel(repository) })
    val state by vm.program.collectAsStateWithLifecycle()

    when (val s = state) {
        Loadable.Loading -> LoadingBox()
        is Loadable.Failed -> ErrorBox(s.message, onRetry = vm::load)
        is Loadable.Ready -> {
            val program = s.data
            val day = program.today
            LazyColumn(
                Modifier.fillMaxWidth().padding(horizontal = 16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                item {
                    Spacer(Modifier.size(8.dp))
                    Text("Hoy toca: día ${program.nextDay}", style = MaterialTheme.typography.headlineSmall)
                    Text(
                        "Rutina ${SPLIT_LABELS[program.split] ?: program.split} · ${program.days.size} días",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                if (day == null) {
                    item { Text("No hay ejercicios para este día.") }
                } else {
                    items(day.exercises, key = { it.order }) { ex ->
                        Card(Modifier.fillMaxWidth()) {
                            ListItem(
                                headlineContent = { Text("${ex.order}. ${ex.exerciseName}") },
                                supportingContent = {
                                    val unit = if (ex.loadType == "tiempo") " s" else " reps"
                                    Text(
                                        buildString {
                                            append("${ex.targetSets} series")
                                            ex.targetReps?.let { append(" × $it$unit") }
                                            ex.targetRpe?.let { append(" · RPE ${formatKg(it)}") }
                                        },
                                    )
                                },
                            )
                        }
                    }
                }
                item {
                    Column(Modifier.padding(vertical = 12.dp)) {
                        Text(
                            "Pronto podrás anotar aquí carga, repeticiones y RPE de cada serie.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}
