package es.ull.train.ui.routine

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.DeleteOutline
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material.icons.filled.SwapHoriz
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import es.ull.train.data.Exercise
import es.ull.train.data.Program
import es.ull.train.data.SplitOption
import es.ull.train.data.TrainRepository
import es.ull.train.ui.common.ConfirmDialog
import es.ull.train.ui.common.ErrorBox
import es.ull.train.ui.common.Labels
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.LoadingBox
import es.ull.train.ui.common.Pill
import es.ull.train.ui.common.PillSelector
import es.ull.train.ui.common.RpePicker
import es.ull.train.ui.common.ScreenHeader
import es.ull.train.ui.common.SectionLabel
import es.ull.train.ui.common.TrainCard
import es.ull.train.ui.common.factory
import es.ull.train.ui.common.formatDate
import es.ull.train.ui.theme.TrainColors

/** Editor de la rutina (T26): días, ejercicios, orden, series, reps y RPE objetivo. */
@Composable
fun RoutineScreen(repository: TrainRepository, onBack: () -> Unit) {
    val vm: RoutineViewModel = viewModel(factory = factory { RoutineViewModel(repository) })
    val state by vm.state.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(state.message) {
        state.message?.let {
            snackbar.showSnackbar(it)
            vm.messageShown()
        }
    }
    Box(Modifier.fillMaxSize()) {
        when (val p = state.program) {
            Loadable.Loading -> LoadingBox()
            is Loadable.Failed -> ErrorBox(p.message, onRetry = vm::load)
            is Loadable.Ready -> RoutineContent(
                program = p.data,
                state = state,
                actions = RoutineActions(
                    back = onBack,
                    selectDay = vm::selectDay,
                    addDay = vm::addDay,
                    removeDay = vm::removeDay,
                    addExercise = vm::addExercise,
                    replaceExercise = vm::replaceExercise,
                    removeExercise = vm::removeExercise,
                    moveExercise = vm::moveExercise,
                    update = vm::update,
                    save = vm::save,
                    discard = vm::discardChanges,
                    generate = vm::generate,
                ),
            )
        }
        SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter))
    }
}

data class RoutineActions(
    val back: () -> Unit = {},
    val selectDay: (Int) -> Unit = {},
    val addDay: () -> Unit = {},
    val removeDay: (Int) -> Unit = {},
    val addExercise: (Exercise) -> Unit = {},
    val replaceExercise: (Int, Exercise) -> Unit = { _, _ -> },
    val removeExercise: (Int) -> Unit = {},
    val moveExercise: (Int, Int) -> Unit = { _, _ -> },
    val update: (Int, (RoutineExercise) -> RoutineExercise) -> Unit = { _, _ -> },
    val save: () -> Unit = {},
    val discard: () -> Unit = {},
    val generate: (Int, String?) -> Unit = { _, _ -> },
)

/** Qué abre el selector de ejercicios: añadir uno o cambiar el de la posición [index]. */
private data class PickerTarget(val index: Int?)

@Composable
fun RoutineContent(program: Program, state: RoutineUiState, actions: RoutineActions = RoutineActions()) {
    val day = state.days.getOrNull(state.selectedDay).orEmpty()
    var picker by remember { mutableStateOf<PickerTarget?>(null) }
    var dayToDelete by remember { mutableStateOf<Int?>(null) }
    var generating by remember { mutableStateOf(false) }

    LazyColumn(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
                IconButton(onClick = actions.back) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back") }
            }
            ScreenHeader(
                eyebrow = "${Labels.split[program.split] ?: program.split} · version ${program.version}",
                title = "Your routine",
                subtitle = "Since ${formatDate(program.startDate)}. Changes apply from your next workout; " +
                    "past workouts keep the routine they used.",
            )
        }
        item { DayTabs(state.days, state.selectedDay, actions) }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                SectionLabel(
                    "Day ${state.selectedDay + 1} · ${day.size} exercises · ${day.sumOf { it.sets }} sets",
                    Modifier.weight(1f),
                )
                if (state.days.size > RoutineRules.MIN_DAYS) {
                    TextButton(onClick = { dayToDelete = state.selectedDay }) {
                        Text("Remove day", color = TrainColors.rest)
                    }
                }
            }
        }
        if (day.isEmpty()) {
            item {
                Text(
                    "This day has no exercises yet. Add at least one.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
        }
        itemsIndexed(day, key = { _, x -> "${state.selectedDay}-${x.exerciseId}" }) { i, x ->
            RoutineExerciseCard(
                index = i,
                exercise = x,
                isFirst = i == 0,
                isLast = i == day.lastIndex,
                actions = actions,
                onSwap = { picker = PickerTarget(i) },
            )
        }
        item {
            OutlinedButton(
                onClick = { picker = PickerTarget(null) },
                enabled = day.size < RoutineRules.MAX_EXERCISES,
                modifier = Modifier.fillMaxWidth().height(50.dp),
            ) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.size(8.dp))
                Text("Add exercise")
            }
        }
        items(state.problems) { Text("• $it", style = MaterialTheme.typography.bodySmall, color = TrainColors.rest) }
        item {
            Button(
                onClick = actions.save,
                enabled = state.dirty && !state.saving,
                modifier = Modifier.fillMaxWidth().height(56.dp).padding(top = 6.dp),
            ) {
                if (state.saving) {
                    CircularProgressIndicator(Modifier.size(22.dp), color = TrainColors.onLime, strokeWidth = 2.dp)
                } else {
                    Text(if (state.dirty) "Save routine" else "No changes", style = MaterialTheme.typography.titleMedium)
                }
            }
            if (state.dirty) {
                TextButton(onClick = actions.discard, modifier = Modifier.fillMaxWidth()) {
                    Text("Discard changes", color = TrainColors.textMuted)
                }
            }
        }
        item {
            TrainCard(color = TrainColors.surfaceHigh) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Filled.AutoAwesome, contentDescription = null, tint = TrainColors.lime)
                    Spacer(Modifier.size(10.dp))
                    Text("Start from a new routine", style = MaterialTheme.typography.titleMedium)
                }
                Text(
                    "Pick a split and the days you train and I'll build a new routine for your level and goal. " +
                        "Your history is kept: exercises you repeat keep their load suggestions.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 6.dp, bottom = 10.dp),
                )
                OutlinedButton(onClick = { generating = true }, enabled = !state.saving, modifier = Modifier.fillMaxWidth()) {
                    Text("Generate a new routine")
                }
            }
            Spacer(Modifier.size(24.dp))
        }
    }

    picker?.let { target ->
        val taken = day.map { it.exerciseId }.toSet()
        val current = target.index?.let { day.getOrNull(it)?.exerciseId }
        ExercisePickerSheet(
            catalog = state.catalog.filter { it.id !in taken || it.id == current },
            title = if (target.index == null) "Add exercise" else "Swap exercise",
            preferredGroup = target.index?.let { day.getOrNull(it)?.group },
            onPick = { e ->
                if (target.index == null) actions.addExercise(e) else actions.replaceExercise(target.index, e)
                picker = null
            },
            onDismiss = { picker = null },
        )
    }
    dayToDelete?.let { d ->
        ConfirmDialog(
            title = "Remove day ${d + 1}?",
            text = "Its exercises are removed from the routine and the following days move up one. " +
                "Nothing changes until you save.",
            confirm = "Remove",
            onConfirm = { actions.removeDay(d) },
            onDismiss = { dayToDelete = null },
        )
    }
    if (generating) {
        GenerateDialog(
            splits = state.splits,
            currentDays = state.days.size,
            onGenerate = { days, split ->
                generating = false
                actions.generate(days, split)
            },
            onDismiss = { generating = false },
        )
    }
}

@Composable
private fun DayTabs(days: List<List<RoutineExercise>>, selected: Int, actions: RoutineActions) {
    Row(
        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        days.forEachIndexed { i, d ->
            val on = i == selected
            Column(
                Modifier
                    .width(64.dp)
                    .height(56.dp)
                    .clip(RoundedCornerShape(14.dp))
                    .background(if (on) TrainColors.lime else TrainColors.surface)
                    .border(1.dp, if (on) TrainColors.lime else TrainColors.outline.copy(alpha = 0.5f), RoundedCornerShape(14.dp))
                    .clickable { actions.selectDay(i) },
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) {
                Text("D${i + 1}", style = MaterialTheme.typography.titleMedium, color = if (on) TrainColors.onLime else TrainColors.text)
                Text(
                    "${d.size} ex.",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (on) TrainColors.onLime else TrainColors.textMuted,
                )
            }
        }
        if (days.size < RoutineRules.MAX_DAYS) {
            Box(
                Modifier
                    .width(64.dp)
                    .height(56.dp)
                    .clip(RoundedCornerShape(14.dp))
                    .border(1.dp, TrainColors.lime.copy(alpha = 0.6f), RoundedCornerShape(14.dp))
                    .clickable(onClick = actions.addDay),
                contentAlignment = Alignment.Center,
            ) {
                Icon(Icons.Filled.Add, contentDescription = "Add day", tint = TrainColors.lime)
            }
        }
    }
}

@Composable
private fun RoutineExerciseCard(
    index: Int,
    exercise: RoutineExercise,
    isFirst: Boolean,
    isLast: Boolean,
    actions: RoutineActions,
    onSwap: () -> Unit,
) {
    TrainCard(padding = 14.dp) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                Modifier.size(34.dp).clip(RoundedCornerShape(10.dp)).background(TrainColors.surfaceHighest),
                contentAlignment = Alignment.Center,
            ) {
                Text("${index + 1}", style = MaterialTheme.typography.titleMedium, color = TrainColors.lime)
            }
            Spacer(Modifier.size(12.dp))
            Column(Modifier.weight(1f)) {
                Text(exercise.name, style = MaterialTheme.typography.titleMedium, maxLines = 2)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.padding(top = 4.dp)) {
                    exercise.group?.let { Pill(it, TrainColors.textMuted) }
                    if (!exercise.inLoadModel) Pill("No AI loads", TrainColors.light)
                }
            }
        }
        Row(
            Modifier.fillMaxWidth().padding(top = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Stepper(
                label = "Sets",
                value = exercise.sets,
                onChange = { v -> actions.update(index) { it.copy(sets = v) } },
                range = RoutineRules.SETS,
                modifier = Modifier.weight(1f),
            )
            Stepper(
                label = if (exercise.timed) "Seconds" else "Reps",
                value = exercise.reps ?: if (exercise.timed) 30 else 10,
                onChange = { v -> actions.update(index) { it.copy(reps = v) } },
                range = if (exercise.timed) RoutineRules.SECONDS else RoutineRules.REPS,
                step = if (exercise.timed) 5 else 1,
                modifier = Modifier.weight(1f),
            )
            Column(Modifier.weight(0.8f)) {
                Text("Target RPE", style = MaterialTheme.typography.labelSmall, color = TrainColors.textMuted)
                RpePicker(exercise.rpe, { v -> actions.update(index) { it.copy(rpe = v) } }, Modifier.padding(top = 4.dp))
            }
        }
        Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = { actions.moveExercise(index, -1) }, enabled = !isFirst) {
                Icon(Icons.Filled.KeyboardArrowUp, contentDescription = "Move up")
            }
            IconButton(onClick = { actions.moveExercise(index, 1) }, enabled = !isLast) {
                Icon(Icons.Filled.KeyboardArrowDown, contentDescription = "Move down")
            }
            Spacer(Modifier.weight(1f))
            TextButton(onClick = onSwap) {
                Icon(Icons.Filled.SwapHoriz, contentDescription = null, tint = TrainColors.lime, modifier = Modifier.size(18.dp))
                Spacer(Modifier.size(4.dp))
                Text("Swap", color = TrainColors.lime)
            }
            IconButton(onClick = { actions.removeExercise(index) }) {
                Icon(Icons.Filled.DeleteOutline, contentDescription = "Remove", tint = TrainColors.rest)
            }
        }
    }
}

@Composable
private fun Stepper(
    label: String,
    value: Int,
    onChange: (Int) -> Unit,
    range: IntRange,
    modifier: Modifier = Modifier,
    step: Int = 1,
) {
    val shape = RoundedCornerShape(12.dp)
    Column(modifier) {
        Text(label, style = MaterialTheme.typography.labelSmall, color = TrainColors.textMuted)
        Row(
            Modifier
                .padding(top = 4.dp)
                .fillMaxWidth()
                .height(44.dp)
                .clip(shape)
                .background(TrainColors.surfaceHigh)
                .border(1.dp, TrainColors.outline.copy(alpha = 0.6f), shape),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                Modifier.size(36.dp, 44.dp).clickable(enabled = value - step >= range.first) { onChange(value - step) },
                contentAlignment = Alignment.Center,
            ) {
                Icon(Icons.Filled.Remove, contentDescription = "Less $label", modifier = Modifier.size(16.dp))
            }
            Text(
                "$value",
                style = MaterialTheme.typography.titleMedium,
                textAlign = TextAlign.Center,
                modifier = Modifier.weight(1f),
            )
            Box(
                Modifier.size(36.dp, 44.dp).clickable(enabled = value + step <= range.last) { onChange(value + step) },
                contentAlignment = Alignment.Center,
            ) {
                Icon(Icons.Filled.Add, contentDescription = "More $label", modifier = Modifier.size(16.dp))
            }
        }
    }
}

/** Selector con búsqueda y filtro por grupo muscular. Al cambiar un ejercicio, empieza en su grupo. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ExercisePickerSheet(
    catalog: List<Exercise>,
    title: String,
    preferredGroup: String?,
    onPick: (Exercise) -> Unit,
    onDismiss: () -> Unit,
) {
    var query by remember { mutableStateOf("") }
    var group by remember { mutableStateOf(preferredGroup) }
    val groups = catalog.map { it.muscleGroup.name }.distinct()
    val filtered = catalog.filter {
        (group == null || it.muscleGroup.name == group) &&
            (query.isBlank() || it.displayName.contains(query.trim(), ignoreCase = true) ||
                it.name.contains(query.trim(), ignoreCase = true))
    }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = TrainColors.surface,
    ) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp).padding(bottom = 16.dp)) {
            Text(title, style = MaterialTheme.typography.titleLarge)
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { Text("Search") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth().padding(vertical = 10.dp),
            )
            Row(
                Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(bottom = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                FilterChipLike("All", group == null) { group = null }
                groups.forEach { g -> FilterChipLike(g, group == g) { group = if (group == g) null else g } }
            }
            LazyColumn(Modifier.fillMaxWidth().heightIn(max = 460.dp)) {
                if (filtered.isEmpty()) {
                    item { Text("No exercises match.", color = TrainColors.textMuted, modifier = Modifier.padding(8.dp)) }
                }
                items(filtered, key = { it.id }) { ex ->
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .clickable { onPick(ex) }
                            .padding(horizontal = 8.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(ex.displayName, style = MaterialTheme.typography.bodyLarge)
                            Text(
                                "${ex.muscleGroup.name} · ${ex.equipment.replace('_', ' ')}",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        if (!ex.inLoadModel) Pill("No AI loads", TrainColors.light)
                    }
                }
            }
        }
    }
}

@Composable
private fun FilterChipLike(text: String, on: Boolean, onClick: () -> Unit) {
    Text(
        text,
        style = MaterialTheme.typography.labelLarge,
        color = if (on) TrainColors.onLime else TrainColors.text,
        modifier = Modifier
            .clip(RoundedCornerShape(50))
            .background(if (on) TrainColors.lime else TrainColors.surfaceHigh)
            .clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 8.dp),
    )
}

/** Días por semana y división de la rutina nueva; solo se ofrecen las divisiones posibles. */
@Composable
private fun GenerateDialog(
    splits: List<SplitOption>,
    currentDays: Int,
    onGenerate: (Int, String?) -> Unit,
    onDismiss: () -> Unit,
) {
    var days by remember { mutableStateOf(currentDays.coerceIn(2, 6)) }
    val options = splits.filter { days in it.daysPerWeek }
    var split by remember(days) { mutableStateOf(options.firstOrNull { days in it.defaultFor }?.split) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = TrainColors.surfaceHigh,
        title = { Text("New routine") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Days per week", style = MaterialTheme.typography.labelLarge)
                PillSelector((2..6).map { it to "$it" }, days, { v -> if (v != null) days = v })
                Text("Split", style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = 4.dp))
                SplitChoice(options, split) { split = it }
                Text(
                    "Your current routine is kept in your history and this one becomes active.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
        confirmButton = {
            TextButton(onClick = { onGenerate(days, split) }) { Text("Create", color = TrainColors.lime) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel", color = TrainColors.text) } },
    )
}

/** Divisiones en filas de dos; vale para el alta y para generar una rutina nueva. */
@Composable
fun SplitChoice(options: List<SplitOption>, selected: String?, onSelect: (String?) -> Unit) {
    if (options.isEmpty()) {
        Text("Default split for these days.", style = MaterialTheme.typography.bodySmall, color = TrainColors.textMuted)
        return
    }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        options.chunked(2).forEach { row ->
            PillSelector(row.map { it.split to (Labels.split[it.split] ?: it.split) }, selected, onSelect)
        }
    }
}
