package es.ull.train.ui.common

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip

import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import es.ull.train.ui.theme.TrainColors

/** Campo numérico compacto para anotar series (cabe en una fila con otros tres). */
@Composable
fun NumberField(
    value: String,
    onValueChange: (String) -> Unit,
    suffix: String?,
    modifier: Modifier = Modifier,
    decimal: Boolean = true,
    highlighted: Boolean = false,
    placeholder: String = "—",
) {
    val shape = RoundedCornerShape(12.dp)
    BasicTextField(
        value = value,
        onValueChange = { text -> onValueChange(text.filter { it.isDigit() || (decimal && (it == ',' || it == '.')) }.take(6)) },
        singleLine = true,
        textStyle = MaterialTheme.typography.titleMedium.copy(color = TrainColors.text, textAlign = TextAlign.End),
        cursorBrush = SolidColor(TrainColors.lime),
        keyboardOptions = KeyboardOptions(
            keyboardType = if (decimal) KeyboardType.Decimal else KeyboardType.Number,
            imeAction = ImeAction.Next,
        ),
        modifier = modifier
            .height(44.dp)
            .clip(shape)
            .background(if (highlighted) TrainColors.lime.copy(alpha = 0.10f) else TrainColors.surfaceHigh)
            .border(1.dp, if (highlighted) TrainColors.lime.copy(alpha = 0.5f) else TrainColors.outline.copy(alpha = 0.6f), shape),
        decorationBox = { inner ->
            Row(Modifier.padding(horizontal = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.weight(1f), contentAlignment = Alignment.CenterEnd) {
                    if (value.isEmpty()) {
                        Text(placeholder, style = MaterialTheme.typography.titleMedium, color = TrainColors.textMuted)
                    }
                    inner()
                }
                if (suffix != null) {
                    Text(
                        " $suffix",
                        style = MaterialTheme.typography.labelSmall,
                        color = TrainColors.textMuted,
                        maxLines = 1,
                    )
                }
            }
        },
    )
}

/** RPE de 6 a 10 en pasos de 0,5, o sin anotar. */
val RPE_VALUES: List<Double> = (12..20).map { it / 2.0 }

@Composable
fun RpePicker(value: Double?, onChange: (Double?) -> Unit, modifier: Modifier = Modifier, highlighted: Boolean = false) {
    var open by remember { mutableStateOf(false) }
    val shape = RoundedCornerShape(12.dp)
    Box(modifier) {
        Box(
            Modifier
                .fillMaxWidth()
                .height(44.dp)
                .clip(shape)
                .background(if (highlighted) TrainColors.lime.copy(alpha = 0.10f) else TrainColors.surfaceHigh)
                .border(1.dp, if (highlighted) TrainColors.lime.copy(alpha = 0.5f) else TrainColors.outline.copy(alpha = 0.6f), shape)
                .clickable { open = true }
                .padding(horizontal = 8.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                value?.let { formatKg(it) } ?: "RPE",
                style = if (value == null) MaterialTheme.typography.labelMedium else MaterialTheme.typography.titleMedium,
                color = if (value == null) TrainColors.textMuted else TrainColors.info,
                textAlign = TextAlign.Center,
            )
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            DropdownMenuItem(text = { Text("Not set") }, onClick = { onChange(null); open = false })
            RPE_VALUES.forEach { rpe ->
                DropdownMenuItem(
                    text = { Text("RPE ${formatKg(rpe)}  ·  ${rpeHint(rpe)}") },
                    onClick = { onChange(rpe); open = false },
                )
            }
        }
    }
}

/** Repeticiones en reserva aproximadas, para quien no esté acostumbrado al RPE. */
fun rpeHint(rpe: Double): String = when {
    rpe >= 10.0 -> "to failure"
    rpe >= 9.5 -> "maybe 1 more"
    else -> {
        val rir = 10 - rpe
        if (rir % 1.0 == 0.0) "${rir.toInt()} in reserve" else "${rir.toInt()}-${rir.toInt() + 1} in reserve"
    }
}

/** Círculo para marcar una serie como hecha. */
@Composable
fun DoneToggle(done: Boolean, onToggle: () -> Unit, modifier: Modifier = Modifier) {
    Box(
        modifier
            .size(40.dp)
            .clip(CircleShape)
            .background(if (done) TrainColors.lime else TrainColors.surfaceHigh)
            .border(1.dp, if (done) TrainColors.lime else TrainColors.outline, CircleShape)
            .clickable(onClick = onToggle),
        contentAlignment = Alignment.Center,
    ) {
        Text("✓", style = MaterialTheme.typography.titleMedium, color = if (done) TrainColors.onLime else TrainColors.textMuted)
    }
}

@Composable
fun ConfirmDialog(
    title: String,
    text: String,
    confirm: String,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
    destructive: Boolean = true,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = TrainColors.surfaceHigh,
        title = { Text(title) },
        text = { Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant) },
        confirmButton = {
            TextButton(onClick = { onConfirm(); onDismiss() }) {
                Text(confirm, color = if (destructive) TrainColors.rest else TrainColors.lime)
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel", color = TrainColors.text) } },
    )
}

/** Usuario activo y cómo abrir su perfil; lo usa [ScreenHeader] para el botón de la esquina. */
data class ProfileAction(val userId: Long, val open: () -> Unit)

val LocalProfileAction = compositionLocalOf<ProfileAction?> { null }

@Composable
fun ProfileButton(action: ProfileAction, modifier: Modifier = Modifier) {
    Box(
        modifier
            .size(40.dp)
            .clip(CircleShape)
            .background(TrainColors.surfaceHigh)
            .border(1.dp, TrainColors.lime.copy(alpha = 0.6f), CircleShape)
            .clickable(onClick = action.open),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            "${action.userId}",
            style = MaterialTheme.typography.labelLarge,
            color = TrainColors.lime,
            maxLines = 1,
        )
    }
}

/** Etiquetas de los valores enumerados del backend. */
object Labels {
    val level = mapOf("principiante" to "Beginner", "intermedio" to "Intermediate", "avanzado" to "Advanced")
    val goal = mapOf(
        "fuerza" to "Strength",
        "hipertrofia" to "Hypertrophy",
        "mantenimiento" to "Maintenance",
        "perdida_grasa" to "Fat loss",
    )
    val sex = mapOf("H" to "Male", "M" to "Female", "otro" to "Other")
    val split = mapOf(
        "full_body" to "Full body",
        "torso_pierna" to "Upper / lower",
        "ppl" to "Push / pull / legs",
        "weider" to "Bro split",
        "otro" to "Other",
    )
    val hardness = listOf(1 to "Easy", 2 to "Moderate", 3 to "Hard", 4 to "All-out")
}


/** Botón (i) que abre una explicación corta para quien empieza. */
@Composable
fun InfoButton(title: String, text: String, modifier: Modifier = Modifier, label: String? = null) {
    var open by remember { mutableStateOf(false) }
    Row(
        modifier.clip(CircleShape).clickable { open = true }.padding(horizontal = 4.dp, vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier.size(18.dp).clip(CircleShape).border(1.dp, TrainColors.info, CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            Text("i", style = MaterialTheme.typography.labelSmall, color = TrainColors.info)
        }
        if (label != null) {
            Text(" $label", style = MaterialTheme.typography.labelMedium, color = TrainColors.info)
        }
    }
    if (open) {
        AlertDialog(
            onDismissRequest = { open = false },
            containerColor = TrainColors.surfaceHigh,
            title = { Text(title) },
            text = { Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant) },
            confirmButton = { TextButton(onClick = { open = false }) { Text("Got it", color = TrainColors.lime) } },
        )
    }
}

/** Textos de ayuda para principiantes. */
object Help {
    const val RPE_TITLE = "What is RPE?"
    const val RPE = "RPE (rate of perceived exertion) measures how hard a set was, from 6 to 10:\n\n" +
        "• 10: you couldn't do a single rep more (failure).\n" +
        "• 9: you had 1 rep left.\n" +
        "• 8: you had 2 left.\n" +
        "• 7: you had 3 left.\n" +
        "• 6: you had 4 or more left.\n\n" +
        "Half points (8.5) are for when you are unsure between two. Logging it helps the AI Engine adjust your loads; if you don't know, leave it blank."
    const val E1RM_TITLE = "What is the estimated 1RM?"
    const val E1RM = "Your 1RM is the heaviest weight you could lift once. You don't need to test it: the app " +
        "estimates it from your best set of each session (load, reps and RPE) with the Epley formula.\n\n" +
        "It lets you compare sessions even if you change the load or the reps: if it goes up, you are getting stronger. " +
        "It is a rough estimate, not a weight to attempt."
    const val VOLUME_TITLE = "What is volume?"
    const val VOLUME = "Volume is the sum of load × reps over all working sets of the exercise in the session. " +
        "It shows how much total work you did."
}

/** Aviso visible de que las recomendaciones son orientativas. */
@Composable
fun Disclaimer(text: String, modifier: Modifier = Modifier) {
    Row(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(TrainColors.light.copy(alpha = 0.10f))
            .border(1.dp, TrainColors.light.copy(alpha = 0.35f), RoundedCornerShape(14.dp))
            .padding(12.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Text("⚠", style = MaterialTheme.typography.bodyMedium, color = TrainColors.light)
        Text(
            text,
            style = MaterialTheme.typography.bodySmall,
            color = TrainColors.text,
            modifier = Modifier.padding(start = 10.dp),
        )
    }
}
