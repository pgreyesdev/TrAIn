package es.ull.train.ui.today

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import es.ull.train.data.MuscleGroup
import es.ull.train.data.Nutrition
import es.ull.train.ui.common.Stat
import es.ull.train.ui.common.Disclaimer
import es.ull.train.ui.common.Help
import es.ull.train.ui.common.InfoButton
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.Tune
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.Bolt
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.automirrored.filled.HelpOutline
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Lightbulb
import androidx.compose.material.icons.filled.Psychology
import androidx.compose.material.icons.filled.Shield
import androidx.compose.material.icons.filled.Speed
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.material3.TextButton
import es.ull.train.ui.common.AiBadge
import es.ull.train.ui.common.AiChip
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import es.ull.train.data.DayStatus
import es.ull.train.data.LoadRecommendation
import es.ull.train.data.Questionnaire
import es.ull.train.data.Recommendation
import es.ull.train.data.TrainRepository
import es.ull.train.ui.common.ErrorBox
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.LoadingBox
import es.ull.train.ui.common.Pill
import es.ull.train.ui.common.PillSelector
import es.ull.train.ui.common.ScreenHeader
import es.ull.train.ui.common.SectionLabel
import es.ull.train.ui.common.TrainCard
import es.ull.train.ui.common.factory
import es.ull.train.ui.common.formatKg
import es.ull.train.ui.common.todayLabel
import es.ull.train.ui.theme.TrainColors

@Composable
fun TodayScreen(
    repository: TrainRepository,
    onStartWorkout: () -> Unit = {},
    onAskCoach: (String) -> Unit = {},
    onOpenAi: () -> Unit = {},
) {
    val vm: TodayViewModel = viewModel(factory = factory { TodayViewModel(repository) })
    val state by vm.state.collectAsStateWithLifecycle()
    val questionnaire by vm.questionnaire.collectAsStateWithLifecycle()
    val muscleGroups by vm.muscleGroups.collectAsStateWithLifecycle()
    val nutrition by vm.nutrition.collectAsStateWithLifecycle()

    when (val rec = state.recommendation) {
        null -> QuestionnaireContent(questionnaire, vm::updateQuestionnaire, vm::requestRecommendation, muscleGroups)
        Loadable.Loading -> LoadingBox()
        is Loadable.Failed -> ErrorBox(rec.message, onRetry = vm::requestRecommendation)
        is Loadable.Ready -> RecommendationContent(
            rec.data,
            onEdit = vm::editQuestionnaire,
            onStartWorkout = onStartWorkout,
            nutrition = nutrition,
            onAskCoach = onAskCoach,
            onOpenAi = onOpenAi,
        )
    }
}

// ---------------------------------------------------------------------------
// Cuestionario
// ---------------------------------------------------------------------------

@Composable
fun QuestionnaireContent(
    q: Questionnaire,
    onChange: ((Questionnaire) -> Questionnaire) -> Unit,
    onSubmit: () -> Unit,
    muscleGroups: List<MuscleGroup> = emptyList(),
) {
    val answered = q.answeredCount()
    LazyColumn(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            ScreenHeader(
                eyebrow = todayLabel(),
                title = "How are you feeling today?",
                subtitle = "Five quick questions. The AI Engine uses your answers to plan today. Skip any you like.",
            )
        }
        item { QuestionnaireQuestions(q, onChange, muscleGroups) }
        item {
            Button(
                onClick = onSubmit,
                modifier = Modifier.fillMaxWidth().height(56.dp).padding(top = 4.dp),
            ) {
                Text("See today's plan", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.size(8.dp))
                Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null)
            }
            Text(
                "$answered of 5 answered",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 24.dp),
            )
        }
    }
}

/** Las cinco preguntas del cuestionario; se usan en Hoy y en Registrar. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun QuestionnaireQuestions(
    q: Questionnaire,
    onChange: ((Questionnaire) -> Questionnaire) -> Unit,
    muscleGroups: List<MuscleGroup> = emptyList(),
) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        QuestionCard("Sleep", "How did you sleep?", listOf(1 to "Badly", 2 to "Normal", 3 to "Well"), q.sleep) { v ->
            onChange { it.copy(sleep = v) }
        }
        QuestionCard("Body", "How do your muscles feel?", listOf(1 to "Fresh", 2 to "Sore", 3 to "Very sore"), q.body) { v ->
            onChange { it.copy(body = v) }
        }
        QuestionCard("Energy", "How much energy do you have?", listOf(1 to "Low", 2 to "Normal", 3 to "High"), q.energy) { v ->
            onChange { it.copy(energy = v) }
        }
        QuestionCard("Other sport", "Did you do another activity yesterday?", listOf(0 to "No", 1 to "Light", 2 to "Intense"), q.extraActivity) { v ->
            onChange { it.copy(extraActivity = v) }
        }
        QuestionCard("Pain", "Does anything hurt?", listOf(false to "No", true to "Yes"), q.pain) { v ->
            onChange { it.copy(pain = v, painZoneId = if (v == true) it.painZoneId else null) }
        }
        if (q.pain == true && muscleGroups.isNotEmpty()) {
            TrainCard {
                Text("Where?", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.size(10.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    muscleGroups.forEach { g ->
                        val on = q.painZoneId == g.id
                        Text(
                            g.name,
                            style = MaterialTheme.typography.labelLarge,
                            color = if (on) TrainColors.onLime else TrainColors.text,
                            modifier = Modifier
                                .clip(CircleShape)
                                .background(if (on) TrainColors.lime else TrainColors.surfaceHigh)
                                .clickable { onChange { it.copy(painZoneId = if (on) null else g.id) } }
                                .padding(horizontal = 14.dp, vertical = 9.dp),
                        )
                    }
                }
            }
        }
        if (q.pain == true) {
            Text(
                "If the pain is strong or doesn't improve, see a healthcare professional.",
                style = MaterialTheme.typography.bodySmall,
                color = TrainColors.rest,
            )
        }
    }
}

fun Questionnaire.answeredCount(): Int = listOf(sleep, body, energy, extraActivity, pain).count { it != null }

@Composable
private fun <T> QuestionCard(
    tag: String,
    question: String,
    options: List<Pair<T, String>>,
    selected: T?,
    onSelect: (T?) -> Unit,
) {
    TrainCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(question, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            Text(tag, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Spacer(Modifier.size(12.dp))
        PillSelector(options, selected, onSelect)
    }
}

// ---------------------------------------------------------------------------
// Recomendación
// ---------------------------------------------------------------------------

private data class StatusLook(val label: String, val headline: String, val color: Color)

private fun DayStatus.look() = when (this) {
    DayStatus.TRAIN -> StatusLook("Train", "Time to give it your all", TrainColors.train)
    DayStatus.LIGHT -> StatusLook("Easy", "Train, but take it easy", TrainColors.light)
    DayStatus.REST -> StatusLook("Rest", "Today is for recovery", TrainColors.rest)
}

@Composable
fun RecommendationContent(
    rec: Recommendation,
    onEdit: () -> Unit,
    onStartWorkout: () -> Unit = {},
    nutrition: Nutrition? = null,
    onAskCoach: (String) -> Unit = {},
    onOpenAi: () -> Unit = {},
    listState: LazyListState = rememberLazyListState(),
) {
    LazyColumn(
        state = listState,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            ScreenHeader(
                eyebrow = todayLabel(),
                title = "Today's plan",
                subtitle = rec.programDay?.let { "Day $it of your routine" },
            )
        }
        item { StatusHero(rec) }
        item { WhyCard(rec, onAskCoach) }
        if (rec.loads.isNotEmpty()) {
            item {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    SectionLabel("Suggested loads", Modifier.padding(end = 8.dp))
                    AiBadge("AI", Modifier.padding(top = 8.dp))
                    Spacer(Modifier.weight(1f))
                    InfoButton(Help.RPE_TITLE, Help.RPE, Modifier.padding(top = 8.dp), label = "What is RPE?")
                }
            }
            items(rec.loads, key = { it.exerciseId }) { LoadRow(it, onAskCoach) }
        }
        item { HowItWorksCard(onOpenAi) }
        if (nutrition != null) {
            item { SectionLabel("Hydration and nutrition") }
            item { NutritionCard(nutrition, trainingDay = rec.status != DayStatus.REST) }
        }
        item {
            if (rec.loads.isNotEmpty()) {
                Button(
                    onClick = onStartWorkout,
                    modifier = Modifier.fillMaxWidth().height(56.dp).padding(top = 4.dp),
                ) {
                    Text("Start workout", style = MaterialTheme.typography.titleMedium)
                    Spacer(Modifier.size(8.dp))
                    Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null)
                }
            }
            OutlinedButton(
                onClick = onEdit,
                modifier = Modifier.fillMaxWidth().height(52.dp).padding(top = 4.dp),
            ) {
                Icon(Icons.Filled.Tune, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.size(8.dp))
                Text("Change answers")
            }
            Disclaimer(
                "Guidance from the AI Engine (${rec.modelVersion}), not medical advice. " +
                    "If something hurts, stop and see a professional.",
                Modifier.padding(top = 12.dp, bottom = 24.dp),
            )
        }
    }
}

@Composable
private fun StatusHero(rec: Recommendation) {
    val look = rec.status.look()
    Column(
        Modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.large)
            .background(
                Brush.verticalGradient(
                    listOf(look.color.copy(alpha = 0.30f), TrainColors.surface),
                ),
            )
            .padding(20.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(10.dp).clip(CircleShape).background(look.color))
            Spacer(Modifier.size(8.dp))
            Text(
                "TODAY'S STATUS",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.weight(1f),
            )
            AiBadge("Predicted by AI")
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(
                    look.label,
                    style = MaterialTheme.typography.displaySmall,
                    color = look.color,
                    modifier = Modifier.padding(top = 6.dp),
                )
                Text(look.headline, style = MaterialTheme.typography.bodyMedium)
            }
            FatigueGauge(rec.fatigue)
        }
        Spacer(Modifier.size(12.dp))
        val p = rec.statusProbabilities
        val confidence = maxOf(p.entrenar, p.suave, p.descansar)
        Text(
            "Model confidence ${(confidence * 100).toInt()} %",
            style = MaterialTheme.typography.labelMedium,
            color = TrainColors.ai,
        )
        Spacer(Modifier.size(8.dp))
        ProbabilityBar(rec)
    }
}

/** El porqué de la recomendación: la explicación, los datos que ha mirado el modelo y preguntar al agente. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun WhyCard(rec: Recommendation, onAskCoach: (String) -> Unit) {
    TrainCard(color = TrainColors.ai.copy(alpha = 0.07f)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Filled.Lightbulb, contentDescription = null, tint = TrainColors.ai, modifier = Modifier.size(20.dp))
            Spacer(Modifier.size(8.dp))
            Text("Why this plan?", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
        }
        Text(
            rec.explanation,
            style = MaterialTheme.typography.bodyMedium,
            color = TrainColors.text,
            modifier = Modifier.padding(top = 8.dp),
        )
        Text(
            "WHAT THE AI LOOKED AT",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 14.dp, bottom = 6.dp),
        )
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            AiChip(Icons.Filled.History, "Your last sessions")
            AiChip(Icons.Filled.Speed, "Loads, reps and RPE")
            AiChip(Icons.Filled.Bolt, "Accumulated fatigue")
            if (rec.questionnaireUsed) {
                AiChip(Icons.Filled.CheckCircle, "Today's check-in", color = TrainColors.train)
            } else {
                AiChip(Icons.AutoMirrored.Filled.HelpOutline, "No check-in today", color = TrainColors.textMuted)
            }
        }
        TextButton(
            onClick = { onAskCoach(askWhyQuestion(rec)) },
            modifier = Modifier.padding(top = 6.dp),
            contentPadding = PaddingValues(horizontal = 0.dp, vertical = 4.dp),
        ) {
            Icon(Icons.Filled.AutoAwesome, contentDescription = null, tint = TrainColors.ai, modifier = Modifier.size(18.dp))
            Spacer(Modifier.size(8.dp))
            Text("Ask the AI Coach why", color = TrainColors.ai, style = MaterialTheme.typography.labelLarge)
            Spacer(Modifier.size(4.dp))
            Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null, tint = TrainColors.ai, modifier = Modifier.size(16.dp))
        }
    }
}

internal fun askWhyQuestion(rec: Recommendation): String = when (rec.status) {
    DayStatus.TRAIN -> "Why do you recommend that I train normally today?"
    DayStatus.LIGHT -> "Why do you recommend an easy session today?"
    DayStatus.REST -> "Why do you recommend that I rest today?"
}

/** Acceso a la pantalla que explica el Motor de IA y el agente. */
@Composable
private fun HowItWorksCard(onOpenAi: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(MaterialTheme.shapes.medium)
            .background(
                Brush.horizontalGradient(listOf(TrainColors.ai.copy(alpha = 0.22f), TrainColors.surface)),
            )
            .clickable(onClick = onOpenAi)
            .padding(16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier.size(42.dp).clip(CircleShape).background(TrainColors.ai.copy(alpha = 0.25f)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(Icons.Filled.Psychology, contentDescription = null, tint = TrainColors.ai)
        }
        Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
            Text("How does the AI decide?", style = MaterialTheme.typography.titleMedium)
            Text(
                "3 models, their accuracy and the safety rules",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null, tint = TrainColors.ai)
    }
}

/** Arco de 240° con la fatiga 0-100 en el centro. */
@Composable
private fun FatigueGauge(fatigue: Double) {
    val value = (fatigue / 100.0).toFloat().coerceIn(0f, 1f)
    val color = when {
        fatigue < 40 -> TrainColors.train
        fatigue < 70 -> TrainColors.light
        else -> TrainColors.rest
    }
    Box(Modifier.size(104.dp), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(104.dp)) {
            val stroke = 10.dp.toPx()
            val inset = stroke / 2
            val arcSize = Size(size.width - stroke, size.height - stroke)
            drawArc(
                TrainColors.surfaceHighest, startAngle = 150f, sweepAngle = 240f, useCenter = false,
                topLeft = Offset(inset, inset), size = arcSize, style = Stroke(stroke, cap = StrokeCap.Round),
            )
            drawArc(
                color, startAngle = 150f, sweepAngle = 240f * value, useCenter = false,
                topLeft = Offset(inset, inset), size = arcSize, style = Stroke(stroke, cap = StrokeCap.Round),
            )
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text("${fatigue.toInt()}", style = MaterialTheme.typography.headlineMedium)
            Text("fatigue", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** Barra apilada con la probabilidad de cada clase según el modelo. */
@Composable
private fun ProbabilityBar(rec: Recommendation) {
    val p = rec.statusProbabilities
    val parts = listOf(
        Triple("Train", p.entrenar, TrainColors.train),
        Triple("Easy", p.suave, TrainColors.light),
        Triple("Rest", p.descansar, TrainColors.rest),
    )
    Row(Modifier.fillMaxWidth().height(8.dp).clip(CircleShape), horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        parts.filter { it.second > 0.005 }.forEach { (_, prob, color) ->
            Box(Modifier.weight(prob.toFloat()).height(8.dp).background(color))
        }
    }
    Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.SpaceBetween) {
        parts.forEach { (label, prob, color) ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(6.dp).clip(CircleShape).background(color))
                Spacer(Modifier.size(5.dp))
                Text(
                    "$label ${(prob * 100).toInt()} %",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun LoadRow(load: LoadRecommendation, onAskCoach: (String) -> Unit = {}) {
    TrainCard(padding = 14.dp, modifier = Modifier.clickable { onAskCoach("Why do you suggest ${load.suggestedLoadKg?.let { formatKg(it) + " kg" } ?: "that load"} for ${load.exerciseName} today?") }) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(load.exerciseName, style = MaterialTheme.typography.titleMedium)
                val target = buildString {
                    append("${load.targetSets} × ")
                    append(load.targetReps?.let { if (load.loadType == "tiempo") "$it s" else "$it" } ?: "—")
                    load.targetRpe?.let { append("  ·  RPE ${formatKg(it)}") }
                }
                Text(target, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Column(horizontalAlignment = Alignment.End) {
                val s = load.suggestedLoadKg
                Text(
                    when {
                        s == null -> "—"
                        load.loadType == "corporal_lastre" -> "+${formatKg(s)}"
                        else -> formatKg(s)
                    } + if (s != null) " kg" else "",
                    style = MaterialTheme.typography.titleLarge,
                )
                ChangePill(load)
            }
        }
        LoadReason(load)
    }
}

/** Por qué esa carga: de dónde parte el modelo y si la ha limitado la regla de seguridad. */
@Composable
private fun LoadReason(load: LoadRecommendation) {
    val last = load.lastLoadKg
    val change = load.changeKg
    val text = when {
        last == null -> "First time: no history yet, start light and log your RPE."
        change == null -> "Not enough recent data to adjust this load."
        change > 0 -> "Last ${formatKg(last)} kg felt easier than the target RPE, so the model adds ${formatKg(change)} kg."
        change < 0 -> "Last ${formatKg(last)} kg was harder than planned, so the model lowers it ${formatKg(-change)} kg."
        else -> "Last ${formatKg(last)} kg was on target: the model keeps it."
    }
    Row(Modifier.padding(top = 10.dp), verticalAlignment = Alignment.Top) {
        Icon(Icons.Filled.AutoAwesome, contentDescription = null, tint = TrainColors.ai, modifier = Modifier.size(14.dp).padding(top = 2.dp))
        Spacer(Modifier.size(6.dp))
        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (load.capped) {
        Row(
            Modifier
                .padding(top = 8.dp)
                .fillMaxWidth()
                .clip(MaterialTheme.shapes.small)
                .background(TrainColors.light.copy(alpha = 0.10f))
                .padding(horizontal = 10.dp, vertical = 8.dp),
            verticalAlignment = Alignment.Top,
        ) {
            Icon(Icons.Filled.Shield, contentDescription = null, tint = TrainColors.light, modifier = Modifier.size(16.dp))
            Spacer(Modifier.size(8.dp))
            Text(
                "Safety rule: the model wanted a bigger jump, limited to +5 % per session.",
                style = MaterialTheme.typography.bodySmall,
                color = TrainColors.text,
            )
        }
    }
}

@Composable
private fun ChangePill(load: LoadRecommendation) {
    val change = load.changeKg
    val (text, color) = when {
        change == null -> (if (load.lastLoadKg == null) "New" else "No data") to TrainColors.info
        change > 0 -> "▲ ${formatKg(change)} kg" to TrainColors.train
        change < 0 -> "▼ ${formatKg(-change)} kg" to TrainColors.light
        else -> "= keep" to TrainColors.textMuted
    }
    val label = if (load.loadType == "asistida" && change != null && change != 0.0) "$text assist." else text
    Pill(if (load.capped) "$label · capped" else label, color, Modifier.padding(top = 4.dp))
}

/** Pautas del módulo de reglas (T22): agua del día y macros. */
@Composable
fun NutritionCard(n: Nutrition, trainingDay: Boolean) {
    TrainCard {
        Row(verticalAlignment = Alignment.Bottom) {
            Text(formatKg(if (trainingDay) n.waterTrainingL else n.waterRestL), style = MaterialTheme.typography.displaySmall, color = TrainColors.info)
            Text(
                " liters of water today",
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(bottom = 6.dp),
            )
        }
        Text(
            buildString {
                append(if (trainingDay) "Training day (${formatKg(n.waterRestL)} l on rest days)" else "Rest day (${formatKg(n.waterTrainingL)} l if you train)")
                if (n.waterPreWorkoutMl.size == 2) append(" · before training, ${n.waterPreWorkoutMl[0]}-${n.waterPreWorkoutMl[1]} ml")
            },
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(Modifier.size(14.dp))
        Row(Modifier.fillMaxWidth()) {
            Stat("${n.proteinG} g", "protein", Modifier.weight(1f), color = TrainColors.lime)
            Stat(n.carbsG?.let { "$it g" } ?: "—", "carbs", Modifier.weight(1f))
            Stat(n.fatG?.let { "$it g" } ?: "—", "fat", Modifier.weight(1f))
            Stat(n.energyKcal?.let { "$it" } ?: "—", "kcal", Modifier.weight(1f))
        }
        Text(
            "About ${n.proteinPerMealG} g of protein in each of 4 meals.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 10.dp),
        )
        n.notes.forEach {
            Text("• $it", style = MaterialTheme.typography.bodySmall, color = TrainColors.text, modifier = Modifier.padding(top = 6.dp))
        }
        Text(
            n.disclaimer,
            style = MaterialTheme.typography.labelSmall,
            color = TrainColors.textMuted,
            modifier = Modifier.padding(top = 10.dp),
        )
    }
}
