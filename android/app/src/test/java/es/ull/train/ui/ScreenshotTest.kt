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
import es.ull.train.ui.chat.ReplyInfo
import es.ull.train.ui.ai.AiContent
import es.ull.train.data.Health
import androidx.compose.foundation.lazy.rememberLazyListState
import es.ull.train.ui.common.Loadable
import es.ull.train.data.DraftSet
import es.ull.train.data.Session
import es.ull.train.data.SetOut
import es.ull.train.data.User
import es.ull.train.data.UserSummary
import es.ull.train.data.Workouts
import es.ull.train.ui.common.LocalProfileAction
import es.ull.train.ui.common.ProfileAction
import es.ull.train.ui.log.FinishContent
import es.ull.train.ui.log.SavedContent
import es.ull.train.ui.log.StartContent
import es.ull.train.ui.log.WorkoutContent
import es.ull.train.ui.profile.ProfileContent
import es.ull.train.ui.users.NewUserContent
import es.ull.train.ui.users.NewUserForm
import es.ull.train.ui.users.UsersContent
import es.ull.train.ui.auth.AuthStep
import es.ull.train.ui.auth.AuthUiState
import es.ull.train.ui.auth.LoginContent
import es.ull.train.ui.auth.RegisterContent
import es.ull.train.data.SignedInUser
import androidx.compose.runtime.CompositionLocalProvider
import es.ull.train.ui.progress.ProgressContent
import es.ull.train.ui.theme.TrainColors
import es.ull.train.ui.theme.TrainTheme
import es.ull.train.ui.today.QuestionnaireContent
import es.ull.train.ui.today.RecommendationContent
import es.ull.train.ui.today.NutritionCard
import es.ull.train.data.Nutrition
import androidx.compose.foundation.layout.padding
import androidx.compose.ui.unit.dp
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
                CompositionLocalProvider(LocalProfileAction provides ProfileAction(1) {}) {
                    Box(Modifier.fillMaxSize().background(TrainColors.background)) { content() }
                }
            }
        }
    }

    @Test
    fun questionnaire() = shot("1_hoy_cuestionario") {
        QuestionnaireContent(Questionnaire(sleep = 3, body = 2, energy = null, extraActivity = 0, pain = false), {}, {})
    }

    @Test
    fun questionnairePain() = shot("1b_hoy_dolor") {
        QuestionnaireContent(
            Questionnaire(sleep = 2, body = 3, energy = 1, extraActivity = 2, pain = true, painZoneId = 5), {}, {},
            listOf("Chest", "Back", "Quads", "Posterior chain", "Shoulders", "Arms", "Core and calves").mapIndexed { i, n -> MuscleGroup(i + 1, n) },
        )
    }

    @Test
    fun recommendation() = shot("2_hoy_recomendacion") { RecommendationContent(SAMPLE_REC, onEdit = {}) }

    @Test
    fun nutrition() = shot("2b_hoy_nutricion") {
        Box(Modifier.padding(horizontal = 20.dp, vertical = 24.dp)) {
            NutritionCard(
                Nutrition(
                    1, 80.0, "hipertrofia", 2.8, 3.4, listOf(400, 550), 144, 36, 3030, 72, 448, "mifflin_st_jeor",
                    listOf(
                        "Drink throughout the day and take sips during training; pale yellow urine means good hydration.",
                        "A meal with carbs and some protein 1-3 hours before training helps you perform better.",
                    ),
                    "General guidelines for healthy adults, not a diet. If you have a medical condition, see a dietitian or your doctor.",
                ),
                trainingDay = true,
            )
        }
    }

    @Test
    fun log() = shot("3_registrar") {
        StartContent(SAMPLE_PROGRAM, Questionnaire(sleep = 3, body = 2, energy = 2, extraActivity = 0, pain = false), SAMPLE_RECENT)
    }

    @Test
    fun workout() = shot("3b_registrar_series") { WorkoutContent(SAMPLE_DRAFT, emptyList()) }

    @Test
    fun finish() = shot("3c_registrar_terminar") {
        Box(Modifier.background(TrainColors.surface)) { FinishContent(SAMPLE_DRAFT, emptyList(), saving = false) }
    }

    @Test
    fun saved() = shot("3d_registrar_guardada") {
        SavedContent(SAMPLE_RECENT[0], SAMPLE_PROGRAM.days[1].exercises.associate { it.exerciseId to it.exerciseName })
    }

    @Test
    fun users() = shot("0a_elegir_usuario") {
        CompositionLocalProvider(LocalProfileAction provides null) { UsersContent(SAMPLE_USERS, "", {}, {}, {}) }
    }

    @Test
    fun login() = shot("00_entrar") {
        CompositionLocalProvider(LocalProfileAction provides null) {
            LoginContent(
                AuthUiState(email = "ana@example.com", password = "clave-segura", googleClientId = "web"),
                onEdit = {}, onLogin = {}, onGoogle = {}, onRegister = {}, onDemo = {},
            )
        }
    }

    @Test
    fun register() = shot("00b_crear_cuenta") {
        CompositionLocalProvider(LocalProfileAction provides null) {
            RegisterContent(
                AuthUiState(step = AuthStep.REGISTER, name = "Ana", email = "ana@example.com", password = "corta", password2 = "corta",
                    error = "The password must be at least 8 characters long.", googleClientId = "web"),
                onEdit = {}, onContinue = {}, onGoogle = {}, onBack = {},
            )
        }
    }

    @Test
    fun demoUsers() = shot("00c_usuarios_demo") {
        CompositionLocalProvider(LocalProfileAction provides null) { UsersContent(SAMPLE_USERS, "", {}, {}, null, demoOnly = true) }
    }

    @Test
    fun newUser() = shot("0b_nuevo_usuario") {
        CompositionLocalProvider(LocalProfileAction provides null) {
            NewUserContent(
                NewUserForm(sex = "M", weightKg = "62", heightCm = "168", birthYear = "1999", level = "principiante", goal = "hipertrofia", daysPerWeek = 3),
                emptyList(), saving = false, onChange = {}, onSubmit = {}, onBack = {},
            )
        }
    }

    @Test
    fun profile() = shot("7_perfil") {
        Box(Modifier.background(TrainColors.surface)) {
            ProfileContent(
                1,
                User(1, "H", "1996-03-02", 178.0, 79.5, "intermedio", "hipertrofia", 4, "2025-12-01", true),
                SAMPLE_PROGRAM,
                null,
                signedIn = SignedInUser(1, "token", "ana@example.com", "Ana"),
            )
        }
    }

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
                    ChatMessage(ChatRole.USER, "Why are you raising my bench press?"),
                    ChatMessage(
                        ChatRole.ASSISTANT,
                        "In your last two sessions you did 3 × 8 at 80 kg with RPE 7.5, below the target of 8. " +
                            "You had reps to spare, so the model suggests 82.5 kg. Keep the same reps and aim for RPE 8.",
                    ),
                ),
                info = mapOf(1 to ReplyInfo(listOf("get_recommendation", "get_history"), listOf("progresion#doble-progresion", "progresion#rpe"))),
                messagesLeft = 27,
            ),
            "", {}, {},
        )
    }

    @Test
    fun chatPain() = shot("6b_chat_dolor") {
        ChatContent(
            ChatUiState(
                messages = listOf(
                    ChatMessage(ChatRole.USER, "My knee hurts when I squat. Should I keep training legs?"),
                    ChatMessage(
                        ChatRole.ASSISTANT,
                        "I can't tell you what's causing it, but don't train through pain. Today you can swap squats for " +
                            "exercises that don't bother the knee, or lower the load and range.\n\n" +
                            "If the pain is sharp, doesn't go away in a few days or there is swelling, see a doctor or a physiotherapist.",
                    ),
                ),
                info = mapOf(1 to ReplyInfo(listOf("get_history"), listOf("dolor_lesiones#cuando-parar"), safety = "pain")),
                messagesLeft = 26,
            ),
            "", {}, {},
        )
    }

    @Test
    fun aiScreen() = shot("7_ia_como_funciona") { AiContent(SAMPLE_HEALTH, {}, {}) }

    @Test
    fun aiModels() = shot("7b_ia_modelos") {
        AiContent(SAMPLE_HEALTH, {}, {}, rememberLazyListState(initialFirstVisibleItemIndex = 4))
    }

    @Test
    fun aiCoach() = shot("7c_ia_agente") {
        AiContent(SAMPLE_HEALTH, {}, {}, rememberLazyListState(initialFirstVisibleItemIndex = 8))
    }

    @Test
    fun recommendationLoads() = shot("2c_hoy_cargas") {
        RecommendationContent(SAMPLE_REC, onEdit = {}, listState = rememberLazyListState(initialFirstVisibleItemIndex = 3))
    }

    private companion object {
        val SAMPLE_HEALTH = Health("ok", "1.0", database = true, modelsLoaded = true, modelVersion = "2026.12.10-hgb+hgb+hgb", llmConfigured = true)

        val SAMPLE_REC = Recommendation(
            userId = 1, date = "2026-12-06", programDay = 2, status = DayStatus.TRAIN,
            statusProbabilities = StatusProbabilities(0.71, 0.22, 0.07), fatigue = 38.0,
            loads = listOf(
                LoadRecommendation(1, "Barbell Bench Press", "externa", 3, 8, 8.0, "2026-12-03", 80.0, 2.5, 82.5, false),
                LoadRecommendation(20, "Barbell Back Squat", "externa", 3, 6, 8.0, "2026-12-03", 100.0, 5.0, 105.0, true),
                LoadRecommendation(5, "Barbell Row", "externa", 3, 10, 8.0, "2026-12-03", 60.0, 0.0, 60.0, false),
                LoadRecommendation(8, "Seated Dumbbell Shoulder Press", "externa", 3, 10, 8.5, "2026-12-03", 20.0, -2.0, 18.0, false),
                LoadRecommendation(12, "Pull-ups", "corporal_lastre", 3, 6, 8.0, "2026-12-03", 10.0, 0.0, 10.0, false),
            ),
            explanation = "You can train normally today. Your estimated fatigue is moderate (38/100). We take into account that you slept well and you have energy. Suggested loads (5 exercises): 2 up, 2 the same and 1 down.",
            questionnaireUsed = true, modelVersion = "2026.12.10-hgb+hgb+hgb", generatedAt = "2026-12-06T08:00:00Z",
        )

        val SAMPLE_PROGRAM = Program(
            id = 101, userId = 1, split = "torso_pierna", startDate = "2026-09-01", nextDay = 2,
            days = (1..4).map { d ->
                ProgramDay(
                    d,
                    if (d != 2) emptyList() else listOf(
                        ProgramExercise(1, 1, "Barbell Bench Press", "externa", 4, 6, 8.0),
                        ProgramExercise(2, 5, "Barbell Row", "externa", 3, 10, 8.0),
                        ProgramExercise(3, 8, "Seated Dumbbell Shoulder Press", "externa", 3, 10, 8.5),
                        ProgramExercise(4, 12, "Pull-ups", "corporal_lastre", 3, 6, 8.0),
                        ProgramExercise(5, 40, "Plank", "tiempo", 3, 45, null),
                    ),
                )
            },
        )

        val SAMPLE_RECENT = listOf(
            Session(
                id = 10002, userId = 1, programId = 101, programDay = 1, date = "2026-12-04", startTime = "18:30:00",
                durationMin = 62, sessionHardness = 3,
                sets = listOf(1, 5, 8).flatMapIndexed { order, ex ->
                    (1..3).map { n ->
                        SetOut(
                            id = order * 10L + n, exerciseId = ex, exerciseOrder = order + 1, setNumber = n, type = "efectiva",
                            reps = 8, loadKg = 80.0 - order * 20 + (if (n == 1) 0.0 else 2.5), rpe = 7.5 + n * 0.5, completed = true,
                        )
                    }
                },
            ),
            Session(id = 10001, userId = 1, programId = 101, programDay = 4, date = "2026-12-02", durationMin = 55, sessionHardness = 2, sets = emptyList()),
        )

        val SAMPLE_DRAFT = Workouts.start(1, SAMPLE_PROGRAM, SAMPLE_REC, now = System.currentTimeMillis() - 38 * 60_000L).let { d ->
            d.copy(
                startTime = "18:30:00",
                exercises = d.exercises.mapIndexed { i, e ->
                    when (i) {
                        0 -> e.copy(sets = e.sets.mapIndexed { n, s -> if (n < 2) s.copy(done = true, rpe = 7.5 + n) else s })
                        1 -> e.copy(sets = listOf(e.sets[0].copy(reps = "9", rpe = 8.0, done = true)) + e.sets.drop(1))
                        else -> e
                    }
                },
            )
        }

        val SAMPLE_USERS = listOf(
            UserSummary(201, "principiante", "hipertrofia", 3, "2026-12-06", false, 2, "2026-12-05"),
        ) + (1L..6L).map { id ->
            UserSummary(id, listOf("intermedio", "avanzado", "principiante")[id.toInt() % 3], listOf("fuerza", "hipertrofia", "perdida_grasa", "mantenimiento")[id.toInt() % 4], 3 + id.toInt() % 4, "2025-12-01", true, 120 + id.toInt() * 7, "2026-11-30")
        }

        val SAMPLE_EXERCISES = listOf("Barbell Bench Press", "Barbell Back Squat", "Barbell Deadlift", "Barbell Row")
            .mapIndexed { i, n ->
                Exercise(i + 1, n, null, MuscleGroup(1, "Chest"), "p", "compuesto", "barra", "externa", "bilateral", 2.5, 3, 10, false, true)
            }

        val SAMPLE_PROGRESS = Progress(
            userId = 1, exerciseId = 1, exerciseName = "Barbell Bench Press",
            points = listOf(88.0, 89.5, 89.0, 91.0, 92.5, 92.0, 94.0, 95.5, 96.0, 98.0).mapIndexed { i, e1rm ->
                ProgressPoint(
                    date = "2026-%02d-%02d".format(10 + i / 5, 3 + (i % 5) * 5), sessionId = 1000L + i, e1rm = e1rm,
                    topLoadKg = 70.0 + i, topReps = 8, topRpe = 8.0, volumeKg = 2000.0, workingSets = 3,
                )
            },
        )
    }
}
