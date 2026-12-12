package es.ull.train.ui.log

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.DeleteOutline
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material.icons.filled.Tune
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
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import es.ull.train.data.DraftExercise
import es.ull.train.data.DraftSet
import es.ull.train.data.Exercise
import es.ull.train.data.MuscleGroup
import es.ull.train.ui.common.Help
import es.ull.train.ui.common.InfoButton
import es.ull.train.data.LoadField
import es.ull.train.data.Program
import es.ull.train.data.ProgramExercise
import es.ull.train.data.Questionnaire
import es.ull.train.data.Session
import es.ull.train.data.TrainRepository
import es.ull.train.data.WorkoutDraft
import es.ull.train.data.isTimed
import es.ull.train.ui.common.ConfirmDialog
import es.ull.train.ui.common.DoneToggle
import es.ull.train.ui.common.ErrorBox
import es.ull.train.ui.common.Labels
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.LoadingBox
import es.ull.train.ui.common.NumberField
import es.ull.train.ui.common.Pill
import es.ull.train.ui.common.PillSelector
import es.ull.train.ui.common.RpePicker
import es.ull.train.ui.common.ScreenHeader
import es.ull.train.ui.common.SectionLabel
import es.ull.train.ui.common.Stat
import es.ull.train.ui.common.TrainCard
import es.ull.train.ui.common.factory
import es.ull.train.ui.common.formatKg
import es.ull.train.ui.common.shortDate
import es.ull.train.ui.theme.TrainColors
import es.ull.train.ui.today.QuestionnaireQuestions
import es.ull.train.ui.today.answeredCount
import kotlin.math.roundToInt

/** Acciones sobre el entrenamiento en curso (todas opcionales para poder renderizarlo en pruebas). */
class WorkoutActions(
    val updateSet: (exercise: Int, set: Int, (DraftSet) -> DraftSet) -> Unit = { _, _, _ -> },
    val addSet: (exercise: Int) -> Unit = {},
    val removeSet: (exercise: Int, set: Int) -> Unit = { _, _ -> },
    val addExercise: (Exercise) -> Unit = {},
    val removeExercise: (exercise: Int) -> Unit = {},
    val finish: () -> Unit = {},
    val discard: () -> Unit = {},
)

/**
 * Registrar (T17): antes de empezar, el día de rutina con el cuestionario y las últimas sesiones;
 * durante el entrenamiento, carga, repeticiones y RPE de cada serie; al terminar, la dureza y el
 * `POST /sessions`, que actualiza las recomendaciones y el progreso.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LogScreen(repository: TrainRepository, onEditRoutine: () -> Unit = {}) {
    val vm: LogViewModel = viewModel(factory = factory { LogViewModel(repository) })
    val state by vm.state.collectAsStateWithLifecycle()
    val questionnaire by vm.questionnaire.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }

    LaunchedEffect(state.message) {
        state.message?.let {
            snackbar.showSnackbar(it)
            vm.messageShown()
        }
    }

    Box(Modifier.fillMaxSize()) {
        val draft = state.draft
        val saved = state.saved
        when {
            saved != null -> SavedContent(
                saved,
                names = state.catalog.associate { it.id to it.displayName },
                onUndo = { vm.deleteSession(saved.id) },
                onDone = vm::dismissSaved,
            )
            draft != null -> WorkoutContent(
                draft,
                state.catalog,
                WorkoutActions(
                    updateSet = vm::updateSet,
                    addSet = vm::addSet,
                    removeSet = vm::removeSet,
                    addExercise = vm::addExercise,
                    removeExercise = vm::removeExercise,
                    finish = vm::openFinish,
                    discard = vm::discard,
                ),
            )
            else -> when (val p = state.program) {
                Loadable.Loading -> LoadingBox()
                is Loadable.Failed -> ErrorBox(p.message, onRetry = vm::load)
                is Loadable.Ready -> StartContent(
                    p.data,
                    questionnaire,
                    state.recent,
                    starting = state.starting,
                    onQuestionnaireChange = vm::updateQuestionnaire,
                    onStart = vm::start,
                    onStartEmpty = vm::startEmpty,
                    onDeleteSession = vm::deleteSession,
                    muscleGroups = state.muscleGroups,
                    onEditRoutine = onEditRoutine,
                )
            }
        }
        SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter))
    }

    val draft = state.draft
    if (state.finishing && draft != null) {
        ModalBottomSheet(
            onDismissRequest = vm::closeFinish,
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = TrainColors.surface,
        ) {
            FinishContent(draft, state.problems, state.saving, onSave = vm::finish, onMarkAllDone = vm::markAllDone)
        }
    }
}

// ---------------------------------------------------------------------------
// Antes de empezar
// ---------------------------------------------------------------------------

@Composable
fun StartContent(
    program: Program,
    questionnaire: Questionnaire,
    recent: List<Session>,
    starting: Boolean = false,
    onQuestionnaireChange: ((Questionnaire) -> Questionnaire) -> Unit = {},
    onStart: () -> Unit = {},
    onStartEmpty: () -> Unit = {},
    onDeleteSession: (Long) -> Unit = {},
    muscleGroups: List<MuscleGroup> = emptyList(),
    onEditRoutine: () -> Unit = {},
) {
    val day = program.today
    val exercises = day?.exercises.orEmpty()
    var showQuestions by rememberSaveable { mutableStateOf(questionnaire.answeredCount() == 0) }
    var toDelete by remember { mutableStateOf<Session?>(null) }

    LazyColumn(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            ScreenHeader(
                eyebrow = "${Labels.split[program.split] ?: program.split} · ${program.days.size} days",
                title = "Day ${program.nextDay}",
                subtitle = "${exercises.size} exercises · ${exercises.sumOf { it.targetSets }} sets in total",
            )
        }
        item {
            DayStrip(program)
            TextButton(onClick = onEditRoutine, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Filled.Tune, contentDescription = null, tint = TrainColors.lime, modifier = Modifier.size(18.dp))
                Spacer(Modifier.size(6.dp))
                Text("Edit routine and exercises", color = TrainColors.lime)
            }
        }
        item {
            TrainCard(color = TrainColors.surfaceHigh) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Before you start", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "Questionnaire: ${questionnaire.answeredCount()} of 5 answered",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    TextButton(onClick = { showQuestions = !showQuestions }) {
                        Text(
                            when {
                                showQuestions -> "Hide"
                                questionnaire.answeredCount() > 0 -> "Edit"
                                else -> "Answer"
                            },
                            color = TrainColors.lime,
                        )
                    }
                }
                if (showQuestions) {
                    Spacer(Modifier.size(8.dp))
                    QuestionnaireQuestions(questionnaire, onQuestionnaireChange, muscleGroups)
                }
            }
        }
        item { SectionLabel("Exercises") }
        if (exercises.isEmpty()) {
            item { Text("No exercises for this day.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        items(exercises, key = { it.order }) { ex -> ExerciseRow(ex) }
        item {
            Button(
                onClick = onStart,
                enabled = !starting && exercises.isNotEmpty(),
                modifier = Modifier.fillMaxWidth().height(56.dp).padding(top = 6.dp),
            ) {
                if (starting) {
                    CircularProgressIndicator(Modifier.size(22.dp), color = TrainColors.onLime, strokeWidth = 2.dp)
                } else {
                    Text("Start workout", style = MaterialTheme.typography.titleMedium)
                    Spacer(Modifier.size(8.dp))
                    Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null)
                }
            }
            TextButton(onClick = onStartEmpty, modifier = Modifier.fillMaxWidth()) {
                Text("Or train something else (free workout)", color = TrainColors.textMuted)
            }
        }
        if (recent.isNotEmpty()) {
            item { SectionLabel("Recent workouts") }
            items(recent, key = { it.id }) { s -> RecentRow(s, onDelete = { toDelete = s }) }
        }
        item { Spacer(Modifier.size(24.dp)) }
    }

    toDelete?.let { s ->
        ConfirmDialog(
            title = "Delete the workout?",
            text = "The session of ${shortDate(s.date)} and its ${s.sets.size} sets will be deleted. " +
                "Recommendations and progress are recalculated without it.",
            confirm = "Delete",
            onConfirm = { onDeleteSession(s.id) },
            onDismiss = { toDelete = null },
        )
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
private fun OrderBadge(n: Int) {
    Box(
        Modifier.size(40.dp).clip(RoundedCornerShape(12.dp)).background(TrainColors.surfaceHighest),
        contentAlignment = Alignment.Center,
    ) {
        Text("$n", style = MaterialTheme.typography.titleLarge, color = TrainColors.lime)
    }
}

@Composable
private fun ExerciseRow(ex: ProgramExercise) {
    TrainCard(padding = 14.dp) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            OrderBadge(ex.order)
            Spacer(Modifier.size(14.dp))
            Column(Modifier.weight(1f)) {
                Text(ex.exerciseName, style = MaterialTheme.typography.titleMedium)
                Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Pill(targetText(ex.targetSets, ex.targetReps, ex.loadType), TrainColors.text)
                    ex.targetRpe?.let { Pill("RPE ${formatKg(it)}", TrainColors.info) }
                }
            }
        }
    }
}

private fun targetText(sets: Int, reps: Int?, loadType: String): String =
    "$sets × ${reps?.let { if (isTimed(loadType)) "$it s" else "$it" } ?: "—"}"

@Composable
private fun RecentRow(session: Session, onDelete: () -> Unit) {
    val working = session.sets.count { it.type != "calentamiento" }
    TrainCard(padding = 12.dp) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                shortDate(session.date),
                style = MaterialTheme.typography.titleSmall,
                color = TrainColors.lime,
                modifier = Modifier.width(64.dp),
            )
            Column(Modifier.weight(1f)) {
                Text(
                    buildString {
                        append(session.programDay?.let { "Day $it" } ?: "Free")
                        append(" · $working sets")
                        session.durationMin?.let { append(" · $it min") }
                    },
                    style = MaterialTheme.typography.bodyMedium,
                )
                session.sessionHardness?.let { h ->
                    Text(
                        "Effort: ${Labels.hardness.firstOrNull { it.first == h }?.second ?: h}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            IconButton(onClick = onDelete) {
                Icon(Icons.Filled.DeleteOutline, contentDescription = "Delete session", tint = TrainColors.textMuted)
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Entrenamiento en curso
// ---------------------------------------------------------------------------

@Composable
fun WorkoutContent(draft: WorkoutDraft, catalog: List<Exercise>, actions: WorkoutActions = WorkoutActions()) {
    var picking by remember { mutableStateOf(false) }
    var confirmDiscard by remember { mutableStateOf(false) }
    var toRemove by remember { mutableStateOf<Int?>(null) }

    Column(Modifier.fillMaxSize()) {
        LazyColumn(
            Modifier.weight(1f).fillMaxWidth().padding(horizontal = 20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                ScreenHeader(
                    eyebrow = "Training · since ${draft.startTime.take(5)}",
                    title = draft.programDay?.let { "Day $it" } ?: "Free workout",
                    subtitle = "Log each set and tick it when you finish it. It is kept on your phone until you finish.",
                )
            }
            if (draft.exercises.isEmpty()) {
                item {
                    Text(
                        "Add the exercises you are going to do.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            itemsIndexed(draft.exercises, key = { i, e -> "$i-${e.exerciseId}" }) { i, e ->
                ExerciseLogCard(i, e, actions, onRemove = { toRemove = i })
            }
            item {
                OutlinedButton(
                    onClick = { picking = true },
                    enabled = catalog.isNotEmpty(),
                    modifier = Modifier.fillMaxWidth().height(52.dp),
                ) {
                    Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.size(8.dp))
                    Text("Add exercise")
                }
                TextButton(onClick = { confirmDiscard = true }, modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp)) {
                    Text("Discard workout", color = TrainColors.rest)
                }
            }
        }
        Box(
            Modifier
                .fillMaxWidth()
                .background(TrainColors.surface)
                .padding(horizontal = 20.dp, vertical = 12.dp),
        ) {
            Button(onClick = actions.finish, modifier = Modifier.fillMaxWidth().height(56.dp)) {
                Icon(Icons.Filled.Check, contentDescription = null)
                Spacer(Modifier.size(8.dp))
                Text(
                    "Finish · ${draft.doneSets}/${draft.totalSets} sets",
                    style = MaterialTheme.typography.titleMedium,
                )
            }
        }
    }

    if (picking) {
        ExercisePickerDialog(catalog, onPick = { actions.addExercise(it); picking = false }, onDismiss = { picking = false })
    }
    if (confirmDiscard) {
        ConfirmDialog(
            title = "Discard the workout?",
            text = "The logged sets will be lost and nothing will be saved.",
            confirm = "Discard",
            onConfirm = actions.discard,
            onDismiss = { confirmDiscard = false },
        )
    }
    toRemove?.let { i ->
        ConfirmDialog(
            title = "Remove ${draft.exercises.getOrNull(i)?.name ?: "the exercise"}?",
            text = "Its sets in this workout are removed too.",
            confirm = "Remove",
            onConfirm = { actions.removeExercise(i) },
            onDismiss = { toRemove = null },
        )
    }
}

@Composable
private fun ExerciseLogCard(index: Int, e: DraftExercise, actions: WorkoutActions, onRemove: () -> Unit) {
    val field = LoadField.of(e.loadType)
    val timed = isTimed(e.loadType)
    TrainCard(padding = 14.dp) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            OrderBadge(index + 1)
            Spacer(Modifier.size(12.dp))
            Column(Modifier.weight(1f)) {
                Text(e.name, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(
                    buildString {
                        append("Target ${targetText(e.targetSets, e.targetReps, e.loadType)}")
                        e.targetRpe?.let { append(" · RPE ${formatKg(it)}") }
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            IconButton(onClick = onRemove) {
                Icon(Icons.Filled.Close, contentDescription = "Remove exercise", tint = TrainColors.textMuted)
            }
        }
        if (field != LoadField.NONE && (e.suggestedKg != null || e.lastKg != null)) {
            Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                e.suggestedKg?.let { Pill("✦ AI suggests ${kgText(it, field)}", TrainColors.ai) }
                e.lastKg?.let { Pill("Last time ${kgText(it, field)}", TrainColors.textMuted) }
            }
        }
        Spacer(Modifier.size(10.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ColumnLabel("#", Modifier.width(30.dp), TextAlign.Start)
            if (field != LoadField.NONE) ColumnLabel(field.label ?: "", Modifier.weight(1.2f))
            ColumnLabel(if (timed) "Seconds" else "Reps", Modifier.weight(1f))
            Row(Modifier.weight(0.9f), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
                ColumnLabel("RPE", Modifier, TextAlign.Center)
                InfoButton(Help.RPE_TITLE, Help.RPE)
            }
            Spacer(Modifier.width(40.dp))
        }
        e.sets.forEachIndexed { i, s ->
            Row(
                Modifier.fillMaxWidth().padding(top = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    "${i + 1}",
                    style = MaterialTheme.typography.titleMedium,
                    color = if (s.done) TrainColors.lime else TrainColors.textMuted,
                    modifier = Modifier.width(30.dp),
                )
                if (field != LoadField.NONE) {
                    NumberField(
                        s.load,
                        { v -> actions.updateSet(index, i) { it.copy(load = v) } },
                        suffix = null,
                        modifier = Modifier.weight(1.2f),
                        highlighted = s.done,
                    )
                }
                NumberField(
                    s.reps,
                    { v -> actions.updateSet(index, i) { it.copy(reps = v) } },
                    suffix = null,
                    decimal = false,
                    modifier = Modifier.weight(1f),
                    highlighted = s.done,
                )
                RpePicker(
                    s.rpe,
                    { v -> actions.updateSet(index, i) { it.copy(rpe = v) } },
                    modifier = Modifier.weight(0.9f),
                    highlighted = s.done,
                )
                DoneToggle(s.done, onToggle = { actions.updateSet(index, i) { it.copy(done = !it.done) } })
            }
        }
        Row(Modifier.fillMaxWidth().padding(top = 6.dp)) {
            TextButton(onClick = { actions.addSet(index) }) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp), tint = TrainColors.lime)
                Spacer(Modifier.size(4.dp))
                Text("Set", color = TrainColors.lime)
            }
            Spacer(Modifier.weight(1f))
            if (e.sets.size > 1) {
                TextButton(onClick = { actions.removeSet(index, e.sets.lastIndex) }) {
                    Icon(Icons.Filled.Remove, contentDescription = null, modifier = Modifier.size(18.dp), tint = TrainColors.textMuted)
                    Spacer(Modifier.size(4.dp))
                    Text("Remove last", color = TrainColors.textMuted)
                }
            }
        }
    }
}

private fun kgText(kg: Double, field: LoadField) = when (field) {
    LoadField.ADDED -> "+${formatKg(kg)} kg"
    LoadField.ASSISTANCE -> "${formatKg(kg)} kg assist."
    else -> "${formatKg(kg)} kg"
}

@Composable
private fun ColumnLabel(text: String, modifier: Modifier, align: TextAlign = TextAlign.End) {
    Text(
        text.uppercase(),
        style = MaterialTheme.typography.labelSmall,
        color = TrainColors.textMuted,
        textAlign = align,
        maxLines = 1,
        modifier = modifier,
    )
}

@Composable
private fun ExercisePickerDialog(catalog: List<Exercise>, onPick: (Exercise) -> Unit, onDismiss: () -> Unit) {
    var query by remember { mutableStateOf("") }
    val filtered = catalog.filter { query.isBlank() || it.displayName.contains(query.trim(), ignoreCase = true) }
    Dialog(onDismissRequest = onDismiss) {
        Column(
            Modifier
                .fillMaxWidth()
                .heightIn(max = 560.dp)
                .clip(MaterialTheme.shapes.large)
                .background(TrainColors.surfaceHigh)
                .padding(16.dp),
        ) {
            Text("Add exercise", style = MaterialTheme.typography.titleLarge)
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { Text("Search") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth().padding(vertical = 10.dp),
            )
            LazyColumn(Modifier.weight(1f, fill = false)) {
                items(filtered, key = { it.id }) { ex ->
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .clickable { onPick(ex) }
                            .padding(horizontal = 8.dp, vertical = 10.dp),
                    ) {
                        Text(ex.displayName, style = MaterialTheme.typography.bodyLarge)
                        Text(
                            ex.muscleGroup.name,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Terminar
// ---------------------------------------------------------------------------

@Composable
fun FinishContent(
    draft: WorkoutDraft,
    problems: List<String>,
    saving: Boolean,
    onSave: (hardness: Int?, notes: String?) -> Unit = { _, _ -> },
    onMarkAllDone: () -> Unit = {},
) {
    var hardness by rememberSaveable { mutableStateOf<Int?>(null) }
    var notes by rememberSaveable { mutableStateOf("") }
    val minutes = ((System.currentTimeMillis() - draft.startedAtMillis) / 60_000).coerceAtLeast(1)
    Column(
        Modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp)
            .padding(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Finish workout", style = MaterialTheme.typography.headlineSmall)
        Text(
            "${draft.doneSets} of ${draft.totalSets} sets done · ${if (minutes > 600) "over 10 h" else "$minutes min"}",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (draft.doneSets < draft.totalSets) {
            TrainCard(color = TrainColors.surfaceHigh, padding = 12.dp) {
                Text(
                    "Unticked sets are not saved.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                TextButton(onClick = onMarkAllDone) { Text("Mark all as done", color = TrainColors.lime) }
            }
        }
        Text("How did it go?", style = MaterialTheme.typography.titleMedium)
        PillSelector(Labels.hardness, hardness, { hardness = it })
        OutlinedTextField(
            value = notes,
            onValueChange = { notes = it.take(1000) },
            label = { Text("Notes (optional)") },
            minLines = 2,
            modifier = Modifier.fillMaxWidth(),
        )
        problems.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall, color = TrainColors.rest) }
        Button(
            onClick = { onSave(hardness, notes) },
            enabled = !saving,
            modifier = Modifier.fillMaxWidth().height(56.dp),
        ) {
            if (saving) {
                CircularProgressIndicator(Modifier.size(22.dp), color = TrainColors.onLime, strokeWidth = 2.dp)
            } else {
                Text("Save session", style = MaterialTheme.typography.titleMedium)
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Sesión guardada
// ---------------------------------------------------------------------------

@Composable
fun SavedContent(session: Session, names: Map<Int, String>, onUndo: () -> Unit = {}, onDone: () -> Unit = {}) {
    var confirmUndo by remember { mutableStateOf(false) }
    val volume = session.sets.sumOf { (it.loadKg ?: 0.0) * (it.reps ?: 0) }
    val byExercise = session.sets.groupBy { it.exerciseOrder }.toSortedMap()
    LazyColumn(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Column(Modifier.fillMaxWidth().padding(top = 28.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Box(
                    Modifier.size(72.dp).clip(CircleShape).background(TrainColors.lime),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(Icons.Filled.Check, contentDescription = null, tint = TrainColors.onLime, modifier = Modifier.size(40.dp))
                }
                Text("Session saved", style = MaterialTheme.typography.headlineMedium, modifier = Modifier.padding(top = 14.dp))
                Text(
                    "Your next recommendations and your progress already take it into account.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.padding(top = 4.dp),
                )
            }
        }
        item {
            TrainCard {
                Row(Modifier.fillMaxWidth()) {
                    Stat("${session.sets.size}", "sets", Modifier.weight(1f))
                    Stat(if (volume > 0) "${volume.roundToInt()} kg" else "—", "volume", Modifier.weight(1f))
                    Stat(session.durationMin?.let { "$it min" } ?: "—", "duration", Modifier.weight(1f))
                }
            }
        }
        items(byExercise.entries.toList(), key = { it.key }) { (_, sets) ->
            val top = sets.maxByOrNull { it.loadKg ?: it.addedKg ?: 0.0 }
            TrainCard(padding = 12.dp) {
                Text(names[sets.first().exerciseId] ?: "Exercise ${sets.first().exerciseId}", style = MaterialTheme.typography.titleSmall)
                Text(
                    buildString {
                        append("${sets.size} sets")
                        top?.let { t ->
                            when {
                                t.durationS != null -> append(" · ${sets.maxOf { it.durationS ?: 0 }} s")
                                t.loadKg != null -> append(" · top ${formatKg(t.loadKg)} kg × ${t.reps ?: "—"}")
                                t.addedKg != null -> append(" · top +${formatKg(t.addedKg)} kg × ${t.reps ?: "—"}")
                                else -> append(" · ${sets.joinToString(" / ") { "${it.reps ?: "—"}" }} reps")
                            }
                        }
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        item {
            Button(onClick = onDone, modifier = Modifier.fillMaxWidth().height(56.dp).padding(top = 4.dp)) {
                Text("Done", style = MaterialTheme.typography.titleMedium)
            }
            TextButton(onClick = { confirmUndo = true }, modifier = Modifier.fillMaxWidth().padding(bottom = 24.dp)) {
                Text("Undo: delete this session", color = TrainColors.rest)
            }
        }
    }
    if (confirmUndo) {
        ConfirmDialog(
            title = "Delete the session?",
            text = "The session you just saved will be deleted with all its sets.",
            confirm = "Delete",
            onConfirm = onUndo,
            onDismiss = { confirmUndo = false },
        )
    }
}
