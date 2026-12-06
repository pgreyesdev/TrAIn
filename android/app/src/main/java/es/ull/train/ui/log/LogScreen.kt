package es.ull.train.ui.log

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import es.ull.train.data.ProgramExercise
import es.ull.train.ui.common.Pill
import es.ull.train.ui.common.ScreenHeader
import es.ull.train.ui.common.SectionLabel
import es.ull.train.ui.common.TrainCard
import es.ull.train.ui.theme.TrainColors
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
        is Loadable.Ready -> LogContent(s.data)
    }
}

@Composable
fun LogContent(program: Program) {
    val day = program.today
    val exercises = day?.exercises.orEmpty()
    LazyColumn(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            ScreenHeader(
                eyebrow = "${SPLIT_LABELS[program.split] ?: program.split} · ${program.days.size} días",
                title = "Día ${program.nextDay}",
                subtitle = "${exercises.size} ejercicios · ${exercises.sumOf { it.targetSets }} series en total",
            )
        }
        item { DayStrip(program) }
        item { SectionLabel("Ejercicios") }
        if (exercises.isEmpty()) {
            item { Text("No hay ejercicios para este día.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        items(exercises, key = { it.order }) { ex -> ExerciseRow(ex) }
        item {
            TrainCard(color = TrainColors.surfaceHigh, modifier = Modifier.padding(top = 6.dp, bottom = 24.dp)) {
                Text("Muy pronto", style = MaterialTheme.typography.labelMedium, color = TrainColors.lime)
                Text(
                    "Podrás anotar aquí la carga, las repeticiones y el RPE de cada serie, y la dureza de la sesión al terminar.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 4.dp),
                )
            }
        }
    }
}

/** Días de la rutina, con el que toca hoy resaltado. */
@Composable
private fun DayStrip(program: Program) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        program.days.sortedBy { it.day }.forEach { d ->
            val today = d.day == program.nextDay
            Box(
                Modifier
                    .weight(1f)
                    .height(48.dp)
                    .clip(RoundedCornerShape(14.dp))
                    .background(if (today) TrainColors.lime else TrainColors.surface)
                    .border(1.dp, if (today) TrainColors.lime else TrainColors.outline.copy(alpha = 0.5f), RoundedCornerShape(14.dp)),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    "D${d.day}",
                    style = MaterialTheme.typography.titleMedium,
                    color = if (today) TrainColors.onLime else TrainColors.textMuted,
                )
            }
        }
    }
}

@Composable
private fun ExerciseRow(ex: ProgramExercise) {
    TrainCard(padding = 14.dp) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                Modifier.size(40.dp).clip(RoundedCornerShape(12.dp)).background(TrainColors.surfaceHighest),
                contentAlignment = Alignment.Center,
            ) {
                Text("${ex.order}", style = MaterialTheme.typography.titleLarge, color = TrainColors.lime)
            }
            Spacer(Modifier.size(14.dp))
            Column(Modifier.weight(1f)) {
                Text(ex.exerciseName, style = MaterialTheme.typography.titleMedium)
                Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    val unit = if (ex.loadType == "tiempo") " s" else ""
                    Pill("${ex.targetSets} × ${ex.targetReps?.let { "$it$unit" } ?: "—"}", TrainColors.text)
                    ex.targetRpe?.let { Pill("RPE ${formatKg(it)}", TrainColors.info) }
                }
            }
        }
    }
}
