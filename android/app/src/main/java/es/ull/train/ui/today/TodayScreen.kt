package es.ull.train.ui.today

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.background
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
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
import es.ull.train.ui.common.factory
import es.ull.train.ui.common.formatKg
import es.ull.train.ui.theme.StatusColors

@Composable
fun TodayScreen(repository: TrainRepository) {
    val vm: TodayViewModel = viewModel(factory = factory { TodayViewModel(repository) })
    val state by vm.state.collectAsStateWithLifecycle()

    when (val rec = state.recommendation) {
        null -> QuestionnaireForm(
            q = state.questionnaire,
            onChange = vm::updateQuestionnaire,
            onSubmit = vm::requestRecommendation,
        )
        Loadable.Loading -> LoadingBox()
        is Loadable.Failed -> ErrorBox(rec.message, onRetry = vm::requestRecommendation)
        is Loadable.Ready -> RecommendationView(rec.data, onEdit = vm::editQuestionnaire)
    }
}

@Composable
private fun QuestionnaireForm(
    q: Questionnaire,
    onChange: ((Questionnaire) -> Questionnaire) -> Unit,
    onSubmit: () -> Unit,
) {
    LazyColumn(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        item {
            Spacer(Modifier.size(8.dp))
            Text("¿Cómo llegas hoy?", style = MaterialTheme.typography.headlineSmall)
            Text(
                "Responde antes de ver tu recomendación. Puedes dejar preguntas sin contestar.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        item {
            Question("¿Cómo has dormido?", listOf(1 to "Mal", 2 to "Normal", 3 to "Bien"), q.sleep) { v ->
                onChange { it.copy(sleep = v) }
            }
        }
        item {
            Question("¿Cómo notas el cuerpo?", listOf(1 to "Fresco", 2 to "Algo cargado", 3 to "Muy cargado"), q.body) { v ->
                onChange { it.copy(body = v) }
            }
        }
        item {
            Question("¿Qué energía tienes?", listOf(1 to "Baja", 2 to "Normal", 3 to "Alta"), q.energy) { v ->
                onChange { it.copy(energy = v) }
            }
        }
        item {
            Question("¿Hiciste otro deporte ayer?", listOf(0 to "No", 1 to "Suave", 2 to "Intenso"), q.extraActivity) { v ->
                onChange { it.copy(extraActivity = v) }
            }
        }
        item {
            val pain = q.pain?.let { if (it) 1 else 0 }
            Question("¿Tienes algún dolor?", listOf(0 to "No", 1 to "Sí"), pain) { v ->
                onChange { it.copy(pain = v?.let { x -> x == 1 }) }
            }
            if (q.pain == true) {
                Text(
                    "Si el dolor es fuerte o no mejora, consulta a un profesional sanitario.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(top = 4.dp),
                )
            }
        }
        item {
            Button(onClick = onSubmit, modifier = Modifier.fillMaxWidth()) { Text("Ver recomendación") }
            Spacer(Modifier.size(16.dp))
        }
    }
}

/** Pregunta de opción única; pulsar la opción marcada la desmarca (respuesta opcional). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Question(title: String, options: List<Pair<Int, String>>, selected: Int?, onSelect: (Int?) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium)
        SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
            options.forEachIndexed { index, (value, label) ->
                SegmentedButton(
                    selected = selected == value,
                    onClick = { onSelect(if (selected == value) null else value) },
                    shape = SegmentedButtonDefaults.itemShape(index, options.size),
                ) { Text(label, maxLines = 1) }
            }
        }
    }
}

@Composable
private fun RecommendationView(rec: Recommendation, onEdit: () -> Unit) {
    LazyColumn(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item { Spacer(Modifier.size(4.dp)) }
        item { StatusCard(rec) }
        if (rec.loads.isNotEmpty()) {
            item {
                Text(
                    "Cargas sugeridas" + (rec.programDay?.let { " · día $it" } ?: ""),
                    style = MaterialTheme.typography.titleMedium,
                )
            }
            items(rec.loads, key = { it.exerciseId }) { LoadRow(it) }
        }
        item {
            Text(
                "Recomendaciones orientativas · modelo ${rec.modelVersion}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.size(8.dp))
            OutlinedButton(onClick = onEdit, modifier = Modifier.fillMaxWidth()) { Text("Cambiar respuestas") }
            Spacer(Modifier.size(16.dp))
        }
    }
}

@Composable
private fun StatusCard(rec: Recommendation) {
    val (label, color) = when (rec.status) {
        DayStatus.TRAIN -> "Entrenar" to StatusColors.train
        DayStatus.LIGHT -> "Sesión suave" to StatusColors.light
        DayStatus.REST -> "Descansar" to StatusColors.rest
    }
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Spacer(Modifier.size(14.dp).background(color, CircleShape))
                Spacer(Modifier.size(10.dp))
                Text(label, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
            }
            Text("Fatiga: ${rec.fatigue.toInt()} / 100", style = MaterialTheme.typography.titleSmall)
            LinearProgressIndicator(
                progress = { (rec.fatigue / 100.0).toFloat().coerceIn(0f, 1f) },
                modifier = Modifier.fillMaxWidth(),
            )
            Text(rec.explanation, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
private fun LoadRow(load: LoadRecommendation) {
    Card(
        Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerLow),
    ) {
        Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(load.exerciseName, style = MaterialTheme.typography.titleSmall)
                val target = buildString {
                    append("${load.targetSets} series")
                    load.targetReps?.let { append(if (load.loadType == "tiempo") " × $it s" else " × $it") }
                    load.targetRpe?.let { append(" · RPE ${formatKg(it)}") }
                }
                Text(target, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Column(horizontalAlignment = Alignment.End) {
                val suggested = load.suggestedLoadKg
                Text(
                    when {
                        suggested == null -> "—"
                        load.loadType == "asistida" -> "${formatKg(suggested)} kg asist."
                        load.loadType == "corporal_lastre" -> "+${formatKg(suggested)} kg"
                        else -> "${formatKg(suggested)} kg"
                    },
                    style = MaterialTheme.typography.titleMedium,
                )
                load.changeKg?.let { change ->
                    val sign = if (change > 0) "+" else ""
                    Text(
                        "$sign${formatKg(change)} kg" + if (load.capped) " (tope)" else "",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}
