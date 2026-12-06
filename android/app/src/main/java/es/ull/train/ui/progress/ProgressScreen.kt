package es.ull.train.ui.progress

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Card
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.MenuAnchorType
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import es.ull.train.data.Exercise
import es.ull.train.data.Progress
import es.ull.train.data.TrainRepository
import es.ull.train.ui.common.ErrorBox
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.LoadingBox
import es.ull.train.ui.common.factory
import es.ull.train.ui.common.formatDate
import es.ull.train.ui.common.formatKg
import es.ull.train.ui.common.toLoadable
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class ProgressUiState(
    val exercises: Loadable<List<Exercise>> = Loadable.Loading,
    val selected: Exercise? = null,
    val progress: Loadable<Progress>? = null,
)

class ProgressViewModel(private val repository: TrainRepository) : ViewModel() {
    private val _state = MutableStateFlow(ProgressUiState())
    val state: StateFlow<ProgressUiState> = _state.asStateFlow()

    init { loadExercises() }

    /** Ejercicios de la rutina del usuario primero; si falla la rutina, todo el catálogo. */
    fun loadExercises() {
        _state.value = ProgressUiState()
        viewModelScope.launch {
            val catalog = repository.exercises()
            val inProgram = repository.program().getOrNull()
                ?.days?.flatMap { d -> d.exercises.map { it.exerciseId } }?.toSet().orEmpty()
            val list = catalog.map { all ->
                val mine = all.filter { it.id in inProgram }
                mine.ifEmpty { all }
            }.toLoadable()
            _state.value = ProgressUiState(exercises = list)
            (list as? Loadable.Ready)?.data?.firstOrNull()?.let(::select)
        }
    }

    fun select(exercise: Exercise) {
        _state.value = _state.value.copy(selected = exercise, progress = Loadable.Loading)
        viewModelScope.launch {
            val result = repository.progress(exercise.id).toLoadable()
            if (_state.value.selected?.id == exercise.id) {
                _state.value = _state.value.copy(progress = result)
            }
        }
    }
}

@Composable
fun ProgressScreen(repository: TrainRepository) {
    val vm: ProgressViewModel = viewModel(factory = factory { ProgressViewModel(repository) })
    val state by vm.state.collectAsStateWithLifecycle()

    when (val ex = state.exercises) {
        Loadable.Loading -> LoadingBox()
        is Loadable.Failed -> ErrorBox(ex.message, onRetry = vm::loadExercises)
        is Loadable.Ready -> Column(
            Modifier.fillMaxSize().padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Spacer(Modifier.size(4.dp))
            ExercisePicker(ex.data, state.selected, vm::select)
            when (val p = state.progress) {
                null -> Unit
                Loadable.Loading -> LoadingBox()
                is Loadable.Failed -> ErrorBox(p.message, onRetry = { state.selected?.let(vm::select) })
                is Loadable.Ready -> ProgressContent(p.data)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ExercisePicker(exercises: List<Exercise>, selected: Exercise?, onSelect: (Exercise) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    ExposedDropdownMenuBox(expanded = expanded, onExpandedChange = { expanded = it }) {
        OutlinedTextField(
            value = selected?.name ?: "",
            onValueChange = {},
            readOnly = true,
            label = { Text("Ejercicio") },
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded) },
            modifier = Modifier.fillMaxWidth().menuAnchor(MenuAnchorType.PrimaryNotEditable),
        )
        ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            exercises.forEach { e ->
                DropdownMenuItem(text = { Text(e.name) }, onClick = { onSelect(e); expanded = false })
            }
        }
    }
}

@Composable
private fun ProgressContent(progress: Progress) {
    // e1RM cuando existe; si no (p. ej. ejercicios por tiempo), la carga top.
    val useE1rm = progress.points.any { it.e1rm != null }
    val values = progress.points.mapNotNull { if (useE1rm) it.e1rm else it.topLoadKg }
    if (values.isEmpty()) {
        Text("Todavía no hay sesiones con este ejercicio.", style = MaterialTheme.typography.bodyMedium)
        return
    }
    Text(
        if (useE1rm) "1RM estimado (kg)" else "Carga top (kg)",
        style = MaterialTheme.typography.titleMedium,
    )
    Card(Modifier.fillMaxWidth()) {
        LineChart(values, Modifier.fillMaxWidth().height(180.dp).padding(16.dp))
    }
    val first = values.first()
    val last = values.last()
    Text(
        "De ${formatKg(first)} a ${formatKg(last)} kg en ${values.size} sesiones",
        style = MaterialTheme.typography.bodyMedium,
    )
    LazyColumn(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        items(progress.points.reversed(), key = { it.sessionId }) { pt ->
            Row(Modifier.fillMaxWidth().padding(vertical = 2.dp)) {
                Text(formatDate(pt.date), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                Text(
                    buildString {
                        pt.topLoadKg?.let { append("${formatKg(it)} kg") }
                        pt.topReps?.let { append(" × $it") }
                        pt.topRpe?.let { append(" @ ${formatKg(it)}") }
                    },
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
    }
}

/** Gráfica de línea mínima con Canvas; la definitiva (ejes, fechas) llega en la T18. */
@Composable
private fun LineChart(values: List<Double>, modifier: Modifier = Modifier) {
    val color = MaterialTheme.colorScheme.primary
    val grid = MaterialTheme.colorScheme.outlineVariant
    Canvas(modifier) {
        val min = values.min()
        val max = values.max()
        val span = (max - min).takeIf { it > 0 } ?: 1.0
        fun point(i: Int, v: Double) = Offset(
            x = if (values.size == 1) size.width / 2 else size.width * i / (values.size - 1),
            y = (size.height * (1 - (v - min) / span)).toFloat(),
        )
        drawLine(grid, Offset(0f, size.height), Offset(size.width, size.height), strokeWidth = 2f)
        drawLine(grid, Offset(0f, 0f), Offset(size.width, 0f), strokeWidth = 1f)
        val path = Path()
        values.forEachIndexed { i, v ->
            val p = point(i, v)
            if (i == 0) path.moveTo(p.x, p.y) else path.lineTo(p.x, p.y)
        }
        drawPath(path, color, style = Stroke(width = 5f))
        values.forEachIndexed { i, v -> drawCircle(color, radius = 6f, center = point(i, v)) }
    }
}
