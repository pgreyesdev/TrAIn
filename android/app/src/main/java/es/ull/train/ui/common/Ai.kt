package es.ull.train.ui.common

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import es.ull.train.ui.theme.TrainColors

/**
 * Insignia que marca lo que ha generado la IA (el Motor de IA o el agente). Siempre en
 * [TrainColors.ai], para que se reconozca en toda la app.
 */
@Composable
fun AiBadge(text: String = "AI", modifier: Modifier = Modifier, icon: ImageVector = Icons.Filled.AutoAwesome) {
    Row(
        modifier
            .clip(CircleShape)
            .background(TrainColors.ai.copy(alpha = 0.16f))
            .border(1.dp, TrainColors.ai.copy(alpha = 0.45f), CircleShape)
            .padding(start = 8.dp, end = 10.dp, top = 3.dp, bottom = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(icon, contentDescription = null, tint = TrainColors.ai, modifier = Modifier.size(13.dp))
        Spacer(Modifier.size(4.dp))
        Text(text, style = MaterialTheme.typography.labelMedium, color = TrainColors.ai)
    }
}

/** Etiqueta con icono: qué dato, documento o regla ha usado la IA. */
@Composable
fun AiChip(icon: ImageVector, text: String, modifier: Modifier = Modifier, color: Color = TrainColors.ai) {
    Row(
        modifier
            .clip(CircleShape)
            .background(color.copy(alpha = 0.10f))
            .padding(horizontal = 9.dp, vertical = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(14.dp))
        Spacer(Modifier.size(5.dp))
        Text(text, style = MaterialTheme.typography.labelSmall, color = TrainColors.text)
    }
}
