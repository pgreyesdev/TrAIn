package es.ull.train.ui.progress

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import es.ull.train.ui.common.Pill
import es.ull.train.ui.common.ScreenHeader
import es.ull.train.ui.common.SectionLabel
import es.ull.train.ui.common.TrainCard
import es.ull.train.ui.common.shortDate
import es.ull.train.ui.theme.TrainColors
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
import androidx.compose.runtime.saveable.rememberSaveable
import es.ull.train.data.ProgressPoint
import es.ull.train.ui.common.Help
import es.ull.train.ui.common.InfoButton
import es.ull.train.ui.common.PillSelector
import java.time.LocalDate
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.launch

data class ProgressUiState(
    val exercises: Loadable<List<Exercise>> = Loadable.Loading,
    val selected: Exercise? = null,
    val progress: Loadable<Progress>? = null,
)

class ProgressViewModel(private val repository: TrainRepository) : ViewModel() {
    private val _state = MutableStateFlow(ProgressUiState())
    val state: StateFlow<ProgressUiState> = _state.asStateFlow()

    init {
        loadExercises()
        // Una sesión nueva o borrada cambia la gráfica del ejercicio elegido.
        viewModelScope.launch {
            repository.dataVersion.drop(1).collect { _state.value.selected?.let(::select) }
        }
    }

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
        is Loadable.Ready -> ProgressContent(ex.data, state.selected, state.progress, vm::select)
    }
}

@Composable
fun ProgressContent(
    exercises: List<Exercise>,
    selected: Exercise?,
    progress: Loadable<Progress>?,
    onSelect: (Exercise) -> Unit,
) {
    var metric by rememberSaveable { mutableStateOf(Metric.E1RM) }
    var range by rememberSaveable { mutableStateOf(Range.ALL) }
    LazyColumn(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            ScreenHeader(
                eyebrow = "Tu evolución",
                title = "Progreso",
                subtitle = "Fuerza estimada por ejercicio en tus últimas sesiones.",
                modifier = Modifier.padding(horizontal = 20.dp),
            )
        }
        item {
            LazyRow(
                contentPadding = PaddingValues(horizontal = 20.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(exercises, key = { it.id }) { e ->
                    val on = e.id == selected?.id
                    Text(
                        e.name,
                        style = MaterialTheme.typography.labelLarge,
                        color = if (on) TrainColors.onLime else TrainColors.text,
                        modifier = Modifier
                            .clip(CircleShape)
                            .background(if (on) TrainColors.lime else TrainColors.surfaceHigh)
                            .clickable { onSelect(e) }
                            .padding(horizontal = 14.dp, vertical = 9.dp),
                    )
                }
            }
        }
        when (progress) {
            null -> Unit
            Loadable.Loading -> item { Box(Modifier.fillMaxWidth().height(240.dp)) { LoadingBox() } }
            is Loadable.Failed -> item {
                Box(Modifier.fillMaxWidth().height(240.dp)) {
                    ErrorBox(progress.message, onRetry = { selected?.let(onSelect) })
                }
            }
            is Loadable.Ready -> progressItems(progress.data, metric, { metric = it }, range, { range = it })
        }
        item { Spacer(Modifier.size(24.dp)) }
    }
}

/** Qué se dibuja (T18). */
enum class Metric(val label: String, val title: String, val unit: String, val helpTitle: String?, val help: String?) {
    E1RM("1RM estimado", "1RM ESTIMADO", "kg", Help.E1RM_TITLE, Help.E1RM),
    TOP("Carga top", "CARGA TOP", "kg", null, null),
    VOLUME("Volumen", "VOLUMEN", "kg", Help.VOLUME_TITLE, Help.VOLUME);

    fun of(p: ProgressPoint): Double? = when (this) {
        E1RM -> p.e1rm
        TOP -> p.topLoadKg
        VOLUME -> p.volumeKg?.takeIf { it > 0 }
    }
}

/** Ventana de tiempo, contada desde la última sesión (los usuarios de demo acaban en el pasado). */
enum class Range(val label: String, val days: Long?) {
    M1("1 mes", 31),
    M3("3 meses", 92),
    M6("6 meses", 183),
    ALL("Todo", null),
}

private fun LazyListScope.progressItems(
    progress: Progress,
    metric: Metric,
    onMetric: (Metric) -> Unit,
    range: Range,
    onRange: (Range) -> Unit,
) {
    // Si el ejercicio no tiene 1RM (p. ej. por tiempo o peso corporal), se usa la carga top.
    val available = Metric.entries.filter { m -> progress.points.any { m.of(it) != null } }
    val shownMetric = metric.takeIf { it in available } ?: available.firstOrNull()
    if (shownMetric == null) {
        item {
            Text(
                if (progress.points.isEmpty()) "Todavía no hay sesiones con este ejercicio. Regístralas en Registrar y aparecerán aquí."
                else "Este ejercicio no tiene cargas que dibujar (peso corporal o tiempo).",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 20.dp),
            )
        }
        if (progress.points.isEmpty()) return
    }
    val lastDate = progress.points.lastOrNull()?.date?.let { runCatching { LocalDate.parse(it.take(10)) }.getOrNull() }
    val inRange = progress.points.filter { p ->
        val days = range.days ?: return@filter true
        val d = runCatching { LocalDate.parse(p.date.take(10)) }.getOrNull() ?: return@filter true
        lastDate == null || !d.isBefore(lastDate.minusDays(days))
    }
    if (shownMetric != null) {
        item {
            Column(Modifier.padding(horizontal = 20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                PillSelector(available.map { it to it.label }, shownMetric, { it?.let(onMetric) })
                PillSelector(Range.entries.map { it to it.label }, range, { it?.let(onRange) })
            }
        }
        val points = inRange.filter { shownMetric.of(it) != null }
        val values = points.map { shownMetric.of(it)!! }
        item {
            TrainCard(modifier = Modifier.padding(horizontal = 20.dp), padding = 18.dp) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        shownMetric.title,
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.weight(1f),
                    )
                    if (shownMetric.help != null) InfoButton(shownMetric.helpTitle!!, shownMetric.help, label = "¿Qué es?")
                }
                if (values.isEmpty()) {
                    Text(
                        "No hay sesiones en este periodo.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 24.dp),
                    )
                } else {
                    val last = values.last()
                    val delta = last - values.first()
                    Row(verticalAlignment = Alignment.Bottom) {
                        Text(formatKg(if (shownMetric == Metric.VOLUME) Math.round(last).toDouble() else last), style = MaterialTheme.typography.displayMedium)
                        Text(
                            " ${shownMetric.unit}",
                            style = MaterialTheme.typography.titleLarge,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(bottom = 6.dp),
                        )
                        Spacer(Modifier.weight(1f))
                        if (values.size > 1) {
                            val color = if (delta >= 0) TrainColors.train else TrainColors.light
                            val pct = if (values.first() > 0) " (${"%+.0f".format(delta / values.first() * 100)} %)" else ""
                            Pill(
                                (if (delta >= 0) "▲ " else "▼ ") + formatKg(Math.round(kotlin.math.abs(delta) * 10) / 10.0) + " kg" + pct,
                                color,
                                Modifier.padding(bottom = 10.dp),
                            )
                        }
                    }
                    Text(
                        "Desde el ${shortDate(points.first().date)} · ${values.size} ${if (values.size == 1) "sesión" else "sesiones"}" +
                            " · máx. ${formatKg(Math.round(values.max() * 10) / 10.0)} kg",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(Modifier.size(16.dp))
                    LineChart(values, Modifier.fillMaxWidth().height(170.dp))
                    Row(Modifier.fillMaxWidth().padding(top = 6.dp)) {
                        Text(shortDate(points.first().date), style = MaterialTheme.typography.labelSmall, color = TrainColors.textMuted)
                        Spacer(Modifier.weight(1f))
                        Text(shortDate(points.last().date), style = MaterialTheme.typography.labelSmall, color = TrainColors.textMuted)
                    }
                }
            }
        }
    }
    item { SectionLabel("Sesiones", Modifier.padding(horizontal = 20.dp)) }
    items(inRange.reversed().take(12), key = { it.sessionId }) { pt ->
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(shortDate(pt.date), Modifier.width(64.dp), style = MaterialTheme.typography.bodyMedium, color = TrainColors.textMuted)
            Text(
                buildString {
                    pt.topLoadKg?.let { append("${formatKg(it)} kg") }
                    pt.topReps?.let { append(" × $it") }
                },
                style = MaterialTheme.typography.titleSmall,
                modifier = Modifier.weight(1f),
            )
            pt.topRpe?.let { Pill("RPE ${formatKg(it)}", TrainColors.info) }
        }
    }
}

/** Línea con relleno degradado y guías horizontales. */
@Composable
private fun LineChart(values: List<Double>, modifier: Modifier = Modifier) {
    val color = TrainColors.lime
    val grid = TrainColors.outline.copy(alpha = 0.6f)
    Canvas(modifier) {
        val min = values.min()
        val max = values.max()
        val pad = ((max - min) * 0.15).takeIf { it > 0 } ?: 1.0
        val lo = min - pad
        val span = (max + pad) - lo
        fun point(i: Int, v: Double) = Offset(
            x = if (values.size == 1) size.width / 2 else size.width * i / (values.size - 1),
            y = (size.height * (1 - (v - lo) / span)).toFloat(),
        )
        for (k in 0..3) {
            val y = size.height * k / 3
            drawLine(grid, Offset(0f, y), Offset(size.width, y), strokeWidth = 1.dp.toPx(),
                pathEffect = PathEffect.dashPathEffect(floatArrayOf(8f, 8f)))
        }
        val line = Path()
        values.forEachIndexed { i, v ->
            val p = point(i, v)
            if (i == 0) line.moveTo(p.x, p.y) else line.lineTo(p.x, p.y)
        }
        val area = Path().apply {
            addPath(line)
            lineTo(point(values.lastIndex, values.last()).x, size.height)
            lineTo(point(0, values.first()).x, size.height)
            close()
        }
        drawPath(area, Brush.verticalGradient(listOf(color.copy(alpha = 0.35f), Color.Transparent)))
        drawPath(line, color, style = Stroke(width = 3.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        val last = point(values.lastIndex, values.last())
        drawCircle(color.copy(alpha = 0.25f), radius = 10.dp.toPx(), center = last)
        drawCircle(color, radius = 5.dp.toPx(), center = last)
    }
}
