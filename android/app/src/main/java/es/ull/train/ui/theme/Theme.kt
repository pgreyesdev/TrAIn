package es.ull.train.ui.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import es.ull.train.R

/** Paleta de TrAIn: fondo grafito, acento lima y colores de estado. Siempre en oscuro. */
object TrainColors {
    val background = Color(0xFF0E1013)
    val surface = Color(0xFF171A1F)
    val surfaceHigh = Color(0xFF20242B)
    val surfaceHighest = Color(0xFF2A2F37)
    val outline = Color(0xFF353B45)
    val text = Color(0xFFF2F4F7)
    val textMuted = Color(0xFF9AA3AF)
    val lime = Color(0xFFD4FF3A)
    val onLime = Color(0xFF151A00)
    val train = Color(0xFF3DDC84)
    val light = Color(0xFFFFB547)
    val rest = Color(0xFFFF5D6C)
    val info = Color(0xFF6CB8FF)

    /** Todo lo que genera la IA (Motor y agente) lleva este violeta. */
    val ai = Color(0xFFB69CFF)
}

private val Outfit = FontFamily(
    Font(R.font.outfit_semibold, FontWeight.SemiBold),
    Font(R.font.outfit_bold, FontWeight.Bold),
)

private val Inter = FontFamily(
    Font(R.font.inter_regular, FontWeight.Normal),
    Font(R.font.inter_medium, FontWeight.Medium),
    Font(R.font.inter_semibold, FontWeight.SemiBold),
)

private fun display(size: Int, line: Int, weight: FontWeight = FontWeight.Bold) =
    TextStyle(fontFamily = Outfit, fontWeight = weight, fontSize = size.sp, lineHeight = line.sp)

private fun body(size: Int, line: Int, weight: FontWeight = FontWeight.Normal) =
    TextStyle(fontFamily = Inter, fontWeight = weight, fontSize = size.sp, lineHeight = line.sp)

private val TrainTypography = Typography(
    displayLarge = display(56, 60),
    displayMedium = display(44, 48),
    displaySmall = display(36, 40),
    headlineLarge = display(32, 38),
    headlineMedium = display(28, 34),
    headlineSmall = display(24, 30),
    titleLarge = display(20, 26, FontWeight.SemiBold),
    titleMedium = body(16, 22, FontWeight.SemiBold),
    titleSmall = body(14, 20, FontWeight.SemiBold),
    bodyLarge = body(16, 24),
    bodyMedium = body(14, 21),
    bodySmall = body(12, 17),
    labelLarge = body(14, 20, FontWeight.SemiBold),
    labelMedium = body(12, 16, FontWeight.Medium),
    labelSmall = body(11, 14, FontWeight.Medium),
)

private val TrainShapes = Shapes(
    extraSmall = RoundedCornerShape(8.dp),
    small = RoundedCornerShape(12.dp),
    medium = RoundedCornerShape(18.dp),
    large = RoundedCornerShape(24.dp),
    extraLarge = RoundedCornerShape(32.dp),
)

private val TrainScheme = darkColorScheme(
    primary = TrainColors.lime,
    onPrimary = TrainColors.onLime,
    primaryContainer = Color(0xFF3A4510),
    onPrimaryContainer = TrainColors.lime,
    secondary = TrainColors.info,
    onSecondary = Color(0xFF00213A),
    tertiary = TrainColors.light,
    background = TrainColors.background,
    onBackground = TrainColors.text,
    surface = TrainColors.background,
    onSurface = TrainColors.text,
    surfaceVariant = TrainColors.surfaceHigh,
    onSurfaceVariant = TrainColors.textMuted,
    surfaceContainerLowest = TrainColors.background,
    surfaceContainerLow = TrainColors.surface,
    surfaceContainer = TrainColors.surface,
    surfaceContainerHigh = TrainColors.surfaceHigh,
    surfaceContainerHighest = TrainColors.surfaceHighest,
    outline = TrainColors.outline,
    outlineVariant = Color(0xFF262B33),
    error = TrainColors.rest,
    onError = Color(0xFF2A0006),
)

@Composable
fun TrainTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = TrainScheme,
        typography = TrainTypography,
        shapes = TrainShapes,
    ) {
        // Texto claro por defecto también fuera de Surface/Scaffold.
        CompositionLocalProvider(LocalContentColor provides TrainColors.text, content = content)
    }
}
