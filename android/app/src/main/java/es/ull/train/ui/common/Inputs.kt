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
            DropdownMenuItem(text = { Text("Sin anotar") }, onClick = { onChange(null); open = false })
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
    rpe >= 10.0 -> "al fallo"
    rpe >= 9.5 -> "quizá 1 más"
    else -> {
        val rir = 10 - rpe
        if (rir % 1.0 == 0.0) "${rir.toInt()} en reserva" else "${rir.toInt()}-${rir.toInt() + 1} en reserva"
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
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancelar", color = TrainColors.text) } },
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
    val level = mapOf("principiante" to "Principiante", "intermedio" to "Intermedio", "avanzado" to "Avanzado")
    val goal = mapOf(
        "fuerza" to "Fuerza",
        "hipertrofia" to "Hipertrofia",
        "mantenimiento" to "Mantenimiento",
        "perdida_grasa" to "Pérdida de grasa",
    )
    val sex = mapOf("H" to "Hombre", "M" to "Mujer", "otro" to "Otro")
    val split = mapOf(
        "full_body" to "Full body",
        "torso_pierna" to "Torso / pierna",
        "ppl" to "Empuje / tirón / pierna",
        "weider" to "Weider",
        "otro" to "Otra",
    )
    val hardness = listOf(1 to "Fácil", 2 to "Moderada", 3 to "Dura", 4 to "Al límite")
}

