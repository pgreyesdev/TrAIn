package es.ull.train.ui.ai

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.automirrored.filled.MenuBook
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.Bolt
import androidx.compose.material.icons.filled.EditNote
import androidx.compose.material.icons.filled.FitnessCenter
import androidx.compose.material.icons.filled.HealthAndSafety
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Insights
import androidx.compose.material.icons.filled.Psychology
import androidx.compose.material.icons.filled.Shield
import androidx.compose.material.icons.filled.Today
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import es.ull.train.data.Health
import es.ull.train.data.TrainRepository
import es.ull.train.ui.common.AiBadge
import es.ull.train.ui.common.AiChip
import es.ull.train.ui.common.Disclaimer
import es.ull.train.ui.common.SectionLabel
import es.ull.train.ui.common.TrainCard
import es.ull.train.ui.theme.TrainColors

/**
 * "Inside the AI": qué hace cada modelo del Motor de IA, con qué datos y cuánto acierta, cómo
 * trabaja el agente (herramientas, base de conocimiento y reglas de seguridad) y el estado en vivo
 * del backend (`GET /health`). Las métricas son las de `docs/evaluacion_motor.md` (T12).
 */
@Composable
fun AiScreen(repository: TrainRepository, onBack: () -> Unit, onOpenChat: () -> Unit) {
    var health by remember { mutableStateOf<Health?>(null) }
    LaunchedEffect(Unit) { repository.health().onSuccess { health = it } }
    AiContent(health, onBack, onOpenChat)
}

/** Un modelo del Motor: qué predice, con qué y su métrica frente a la línea base. */
private data class ModelInfo(
    val icon: ImageVector,
    val title: String,
    val predicts: String,
    val inputs: List<String>,
    val metric: String,
    val model: Double,
    val baseline: Double,
    val baselineLabel: String,
    val higherIsBetter: Boolean,
    val format: (Double) -> String,
    val note: String,
)

private val MODELS = listOf(
    ModelInfo(
        Icons.Filled.FitnessCenter, "Load change",
        "How many kg to add or remove on each exercise next session",
        listOf("Last load, reps and RPE", "Target reps and RPE", "Movement pattern", "Recent trend"),
        "Mean error", 0.74, 1.82, "repeat last load", higherIsBetter = false,
        format = { "%.2f kg".format(it) },
        note = "59 % better than repeating the load. Rounded to the exercise's increment and limited by the safety rule.",
    ),
    ModelInfo(
        Icons.Filled.Today, "Day status",
        "Train, easy or rest today, with the probability of each",
        listOf("Today's check-in", "Accumulated fatigue", "Days in a row", "Sleep and energy trend"),
        "F1 macro", 0.79, 0.27, "always \"train\"", higherIsBetter = true,
        format = { "%.2f".format(it) },
        note = "0.72 over all days, 0.79 when you answer the check-in: your answers really change the prediction.",
    ),
    ModelInfo(
        Icons.Filled.Bolt, "Fatigue 0-100",
        "How tired your body is at the start of the day",
        listOf("Sets and RPE of past days", "Muscle groups trained", "Rest days", "Other sport"),
        "Mean error", 3.3, 10.1, "predict the average", higherIsBetter = false,
        format = { "%.1f pts".format(it) },
        note = "3 times more accurate than the baseline, on a 0-100 scale.",
    ),
)

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun AiContent(
    health: Health?,
    onBack: () -> Unit,
    onOpenChat: () -> Unit,
    listState: LazyListState = rememberLazyListState(),
) {
    LazyColumn(
        state = listState,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Row(Modifier.padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = onBack) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back")
                }
                Spacer(Modifier.weight(1f))
                AiBadge("Intelligent systems")
            }
            Text("INSIDE THE AI", style = MaterialTheme.typography.labelMedium, color = TrainColors.ai, modifier = Modifier.padding(top = 8.dp))
            Text("How TrAIn thinks", style = MaterialTheme.typography.headlineMedium, modifier = Modifier.padding(top = 4.dp))
            Text(
                "Three machine learning models plan your day and an AI coach explains it, always with your own data.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(top = 4.dp),
            )
        }
        item { Pipeline() }
        item { LiveStatus(health) }
        item { SectionLabel("AI Engine · 3 models") }
        MODELS.forEach { m -> item { ModelCard(m) } }
        item {
            Text(
                "HistGradientBoosting trained on 1,000 simulated users and tested on 200 users it had never seen.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        item { SectionLabel("AI Coach · language model agent") }
        item { CoachCard(onOpenChat) }
        item { SectionLabel("Safety rules") }
        item {
            TrainCard {
                SafetyRow(Icons.Filled.Shield, "Load cap", "A load never goes up more than 5 % per session (+2.5 kg upper body, +5 kg lower body), whatever the model says.")
                SafetyRow(Icons.Filled.HealthAndSafety, "Pain and injury", "If you mention pain, the coach always refers you to a professional.")
                SafetyRow(Icons.Filled.Psychology, "Emergencies", "Chest pain or self-harm get a fixed reply with the emergency number, without asking the language model.")
            }
        }
        item {
            Disclaimer(
                "The models learned from simulated data: the metrics show how well they learned the simulator's rules, not real-world accuracy. Guidance only, not medical advice.",
                Modifier.padding(top = 4.dp, bottom = 24.dp),
            )
        }
    }
}

/** Del dato a la recomendación: tus datos → Motor de IA → plan de hoy → entrenador. */
@Composable
private fun Pipeline() {
    TrainCard {
        Text("From your data to today's plan", style = MaterialTheme.typography.titleMedium)
        Spacer(Modifier.size(14.dp))
        val steps = listOf(
            Triple(Icons.Filled.EditNote, "Your data", "Sets, reps, RPE and the daily check-in"),
            Triple(Icons.Filled.Insights, "AI Engine", "3 models predict status, fatigue and loads"),
            Triple(Icons.Filled.Today, "Today's plan", "Explained in plain words, with safety limits"),
            Triple(Icons.Filled.AutoAwesome, "AI Coach", "Answers why, reading your data and a knowledge base"),
        )
        steps.forEachIndexed { i, (icon, title, text) ->
            Row(verticalAlignment = Alignment.Top) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    val ai = i == 1 || i == 3
                    Box(
                        Modifier
                            .size(36.dp)
                            .clip(CircleShape)
                            .background(if (ai) TrainColors.ai.copy(alpha = 0.18f) else TrainColors.surfaceHigh),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(icon, contentDescription = null, tint = if (ai) TrainColors.ai else TrainColors.textMuted, modifier = Modifier.size(20.dp))
                    }
                    if (i < steps.lastIndex) {
                        Box(Modifier.padding(vertical = 3.dp).width(2.dp).height(14.dp).background(TrainColors.outline))
                    }
                }
                Column(Modifier.padding(start = 12.dp, top = 2.dp)) {
                    Text(title, style = MaterialTheme.typography.titleSmall)
                    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

/** Estado en vivo del backend: modelos cargados y LLM configurado. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LiveStatus(health: Health?) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        StatusDot(
            when (health?.modelsLoaded) {
                true -> "Models loaded" + (health.modelVersion?.let { " · $it" } ?: "")
                false -> "Models not loaded"
                null -> "Checking models…"
            },
            when (health?.modelsLoaded) { true -> TrainColors.train; false -> TrainColors.rest; null -> TrainColors.textMuted },
        )
        StatusDot(
            when (health?.llmConfigured) {
                true -> "Coach online"
                false -> "Coach without API key"
                null -> "Checking coach…"
            },
            when (health?.llmConfigured) { true -> TrainColors.train; false -> TrainColors.light; null -> TrainColors.textMuted },
        )
    }
}

@Composable
private fun StatusDot(text: String, color: Color) {
    Row(
        Modifier.clip(CircleShape).background(TrainColors.surface).border(1.dp, TrainColors.outline.copy(alpha = 0.6f), CircleShape)
            .padding(horizontal = 12.dp, vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(8.dp).clip(CircleShape).background(color))
        Spacer(Modifier.size(8.dp))
        Text(text, style = MaterialTheme.typography.labelMedium)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ModelCard(m: ModelInfo) {
    TrainCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(40.dp).clip(RoundedCornerShape(12.dp)).background(TrainColors.ai.copy(alpha = 0.16f)), contentAlignment = Alignment.Center) {
                Icon(m.icon, contentDescription = null, tint = TrainColors.ai)
            }
            Column(Modifier.padding(start = 12.dp).weight(1f)) {
                Text(m.title, style = MaterialTheme.typography.titleMedium)
                Text(m.predicts, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Spacer(Modifier.size(12.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            m.inputs.forEach { Text(it, style = MaterialTheme.typography.labelSmall, color = TrainColors.text, modifier = Modifier.clip(CircleShape).background(TrainColors.surfaceHigh).padding(horizontal = 9.dp, vertical = 5.dp)) }
        }
        Spacer(Modifier.size(14.dp))
        Text(m.metric.uppercase(), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        val max = maxOf(m.model, m.baseline)
        MetricBar("TrAIn model", m.format(m.model), (m.model / max).toFloat(), TrainColors.ai)
        MetricBar("Baseline: ${m.baselineLabel}", m.format(m.baseline), (m.baseline / max).toFloat(), TrainColors.textMuted)
        Text(
            (if (m.higherIsBetter) "Higher is better. " else "Lower is better. ") + m.note,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 8.dp),
        )
    }
}

@Composable
private fun MetricBar(label: String, value: String, fraction: Float, color: Color) {
    Column(Modifier.padding(top = 8.dp)) {
        Row {
            Text(label, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
            Text(value, style = MaterialTheme.typography.labelLarge, color = color)
        }
        Box(Modifier.padding(top = 4.dp).fillMaxWidth().height(8.dp).clip(CircleShape).background(TrainColors.surfaceHighest)) {
            Box(Modifier.fillMaxWidth(fraction.coerceIn(0.02f, 1f)).height(8.dp).clip(CircleShape).background(color))
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CoachCard(onOpenChat: () -> Unit) {
    TrainCard {
        Text(
            "A large language model that answers your questions. It never guesses your numbers: it calls tools that read your data, and it gets the relevant pages of a knowledge base written by the team.",
            style = MaterialTheme.typography.bodyMedium,
        )
        Spacer(Modifier.size(12.dp))
        Text("TOOLS", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        FlowRow(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            AiChip(Icons.Filled.Insights, "get_recommendation")
            AiChip(Icons.Filled.History, "get_history")
            AiChip(Icons.Filled.FitnessCenter, "get_progress")
        }
        Spacer(Modifier.size(12.dp))
        Text("KNOWLEDGE BASE (RAG)", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        FlowRow(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            KNOWLEDGE_TITLES.values.forEach { AiChip(Icons.AutoMirrored.Filled.MenuBook, it, color = TrainColors.info) }
        }
        Button(onClick = onOpenChat, modifier = Modifier.fillMaxWidth().height(52.dp).padding(top = 12.dp)) {
            Icon(Icons.Filled.AutoAwesome, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.size(8.dp))
            Text("Ask the AI Coach")
            Spacer(Modifier.size(8.dp))
            Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null, modifier = Modifier.size(18.dp))
        }
    }
}

@Composable
private fun SafetyRow(icon: ImageVector, title: String, text: String) {
    Row(Modifier.padding(vertical = 6.dp), verticalAlignment = Alignment.Top) {
        Icon(icon, contentDescription = null, tint = TrainColors.train, modifier = Modifier.size(20.dp))
        Column(Modifier.padding(start = 12.dp)) {
            Text(title, style = MaterialTheme.typography.titleSmall)
            Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** Documentos de `backend/app/agent/knowledge/` con su nombre en la interfaz. */
val KNOWLEDGE_TITLES = linkedMapOf(
    "progresion" to "Load progression",
    "descanso" to "Rest and recovery",
    "tecnica" to "Technique",
    "hidratacion_nutricion" to "Hydration and nutrition",
    "dolor_lesiones" to "Pain and injuries",
    "como_funciona_train" to "How TrAIn works",
)

/** Nombre legible de una fuente `documento#sección`. */
fun knowledgeTitle(ref: String): String {
    val doc = ref.substringBefore('#')
    return KNOWLEDGE_TITLES[doc] ?: doc.replace('_', ' ').replaceFirstChar { it.uppercase() }
}
