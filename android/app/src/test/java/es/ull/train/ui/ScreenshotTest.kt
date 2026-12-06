package es.ull.train.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import com.github.takahirom.roborazzi.captureRoboImage
import es.ull.train.data.ChatMessage
import es.ull.train.data.ChatRole
import es.ull.train.data.DayStatus
import es.ull.train.data.Exercise
import es.ull.train.data.LoadRecommendation
import es.ull.train.data.MuscleGroup
import es.ull.train.data.Program
import es.ull.train.data.ProgramDay
import es.ull.train.data.ProgramExercise
import es.ull.train.data.Progress
import es.ull.train.data.ProgressPoint
import es.ull.train.data.Questionnaire
import es.ull.train.data.Recommendation
import es.ull.train.data.StatusProbabilities
import es.ull.train.ui.chat.ChatContent
import es.ull.train.ui.chat.ChatUiState
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.log.LogContent
import es.ull.train.ui.progress.ProgressContent
import es.ull.train.ui.theme.TrainColors
import es.ull.train.ui.theme.TrainTheme
import es.ull.train.ui.today.QuestionnaireContent
import es.ull.train.ui.today.RecommendationContent
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Renderiza cada pantalla con datos de ejemplo. Sirve como prueba de humo de la interfaz y,
 * con -Pscreenshots, guarda PNG en app/build/screenshots para revisar el diseño sin emulador.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-xxhdpi")
class ScreenshotTest {

    private fun shot(name: String, content: @Composable () -> Unit) {
        val dir = System.getProperty("screenshots.dir") ?: "build/screenshots"
        captureRoboImage("$dir/$name.png") {
            TrainTheme {
                Box(Modifier.fillMaxSize().background(TrainColors.background)) { content() }
            }
        }
    }

    @Test
    fun questionnaire() = shot("1_hoy_cuestionario") {
        QuestionnaireContent(Questionnaire(sleep = 3, body = 2, energy = null, extraActivity = 0, pain = false), {}, {})
    }

    @Test
    fun recommendation() = shot("2_hoy_recomendacion") { RecommendationContent(SAMPLE_REC, onEdit = {}) }

    @Test
    fun log() = shot("3_registrar") { LogContent(SAMPLE_PROGRAM) }

    @Test
    fun progress() = shot("4_progreso") {
        ProgressContent(SAMPLE_EXERCISES, SAMPLE_EXERCISES[0], Loadable.Ready(SAMPLE_PROGRESS), onSelect = {})
    }

    @Test
    fun chatEmpty() = shot("5_chat_vacio") { ChatContent(ChatUiState(), "", {}, {}) }

    @Test
    fun chat() = shot("6_chat") {
        ChatContent(
            ChatUiState(
                messages = listOf(
                    ChatMessage(ChatRole.USER, "¿Por qué me subes el press banca?"),
                    ChatMessage(
                        ChatRole.ASSISTANT,
                        "En tus dos últimas sesiones hiciste 3 × 8 a 80 kg con RPE 7,5, por debajo del objetivo de 8. " +
                            "Te sobraban repeticiones, así que el modelo sugiere 82,5 kg.",
                    ),
                ),
                messagesLeft = 28,
            ),
            "", {}, {},
        )
    }

    private companion object {
        val SAMPLE_REC = Recommendation(
            userId = 1, date = "2026-12-06", programDay = 2, status = DayStatus.TRAIN,
            statusProbabilities = StatusProbabilities(0.71, 0.22, 0.07), fatigue = 38.0,
            loads = listOf(
                LoadRecommendation(1, "Press banca con barra", "externa", 3, 8, 8.0, "2026-12-03", 80.0, 2.5, 82.5, false),
                LoadRecommendation(5, "Remo con barra", "externa", 3, 10, 8.0, "2026-12-03", 60.0, 0.0, 60.0, false),
                LoadRecommendation(8, "Press militar con mancuernas", "externa", 3, 10, 8.5, "2026-12-03", 20.0, -2.0, 18.0, false),
                LoadRecommendation(12, "Dominadas lastradas", "corporal_lastre", 3, 6, 8.0, "2026-12-03", 10.0, 2.5, 12.5, true),
            ),
            explanation = "Has dormido bien y tu fatiga es moderada: puedes entrenar con normalidad y subir algo de carga en press banca.",
            questionnaireUsed = true, modelVersion = "2026.12.01-xgb", generatedAt = "2026-12-06T08:00:00Z",
        )

        val SAMPLE_PROGRAM = Program(
            id = 101, userId = 1, split = "torso_pierna", startDate = "2026-09-01", nextDay = 2,
            days = (1..4).map { d ->
                ProgramDay(
                    d,
                    if (d != 2) emptyList() else listOf(
                        ProgramExercise(1, 1, "Press banca con barra", "externa", 4, 6, 8.0),
                        ProgramExercise(2, 5, "Remo con barra", "externa", 3, 10, 8.0),
                        ProgramExercise(3, 8, "Press militar con mancuernas", "externa", 3, 10, 8.5),
                        ProgramExercise(4, 12, "Dominadas lastradas", "corporal_lastre", 3, 6, 8.0),
                        ProgramExercise(5, 40, "Plancha", "tiempo", 3, 45, null),
                    ),
                )
            },
        )

        val SAMPLE_EXERCISES = listOf("Press banca con barra", "Sentadilla trasera", "Peso muerto", "Remo con barra")
            .mapIndexed { i, n ->
                Exercise(i + 1, n, null, MuscleGroup(1, "Pecho"), "p", "compuesto", "barra", "externa", "bilateral", 2.5, 3, 10, false, true)
            }

        val SAMPLE_PROGRESS = Progress(
            userId = 1, exerciseId = 1, exerciseName = "Press banca con barra",
            points = listOf(88.0, 89.5, 89.0, 91.0, 92.5, 92.0, 94.0, 95.5, 96.0, 98.0).mapIndexed { i, e1rm ->
                ProgressPoint(
                    date = "2026-%02d-%02d".format(10 + i / 5, 3 + (i % 5) * 5), sessionId = 1000L + i, e1rm = e1rm,
                    topLoadKg = 70.0 + i, topReps = 8, topRpe = 8.0, volumeKg = 2000.0, workingSets = 3,
                )
            },
        )
    }
}
