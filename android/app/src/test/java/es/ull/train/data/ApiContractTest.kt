package es.ull.train.data

import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** Comprueba rutas, parámetros y JSON frente a los ejemplos de docs/api.md. */
class ApiContractTest {
    private lateinit var server: MockWebServer
    private lateinit var repo: TrainRepository

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
        repo = TrainRepository(ApiClient.create(server.url("/").toString()), userId = 1)
    }

    @After
    fun tearDown() = server.shutdown()

    private fun respond(body: String, code: Int = 200) =
        server.enqueue(MockResponse().setResponseCode(code).setBody(body).setHeader("Content-Type", "application/json"))

    @Test
    fun recommendationSendsQuestionnaireAndParses() = runTest {
        respond(
            """
            {"user_id":1,"date":"2026-11-17","program_day":1,"status":"entrenar",
             "status_probabilities":{"entrenar":0.71,"suave":0.22,"descansar":0.07},
             "fatigue":38.5,
             "loads":[{"exercise_id":1,"exercise_name":"Press banca con barra","load_type":"externa",
                       "target_sets":3,"target_reps":8,"target_rpe":8.0,"last_date":"2026-11-14",
                       "last_load_kg":80.0,"change_kg":2.5,"suggested_load_kg":82.5,"capped":false},
                      {"exercise_id":9,"exercise_name":"Plancha","load_type":"tiempo","target_sets":3,
                       "target_reps":45,"target_rpe":null,"last_date":null,"last_load_kg":null,
                       "change_kg":null,"suggested_load_kg":null,"capped":false}],
             "explanation":"Has dormido bien.","questionnaire_used":true,
             "model_version":"2026.12.01-xgb","generated_at":"2026-11-17T08:00:00Z","new_field":1}
            """,
        )
        val rec = repo.recommendation(Questionnaire(sleep = 3, body = 1, pain = false)).getOrThrow()
        val req = server.takeRequest()
        assertEquals("/users/1/recommendations?sleep=3&body=1&pain=false", req.path)
        assertEquals(DayStatus.TRAIN, rec.status)
        assertEquals(82.5, rec.loads[0].suggestedLoadKg!!, 0.0)
        assertNull(rec.loads[1].changeKg)
    }

    @Test
    fun programParsesAndFindsToday() = runTest {
        respond(
            """
            {"id":101,"user_id":1,"split":"torso_pierna","start_date":"2026-09-01","next_day":2,
             "days":[{"day":1,"exercises":[]},
                     {"day":2,"exercises":[{"order":1,"exercise_id":20,"exercise_name":"Sentadilla",
                       "load_type":"externa","target_sets":4,"target_reps":6,"target_rpe":8.0}]}]}
            """,
        )
        val program = repo.program().getOrThrow()
        assertEquals("/users/1/program", server.takeRequest().path)
        assertEquals("Sentadilla", program.today!!.exercises.single().exerciseName)
    }

    @Test
    fun updateProgramPutsTheEditedRoutine() = runTest {
        respond(
            """
            {"id":102,"user_id":1,"split":"otro","start_date":"2026-12-12","next_day":1,"version":2,
             "days":[{"day":1,"exercises":[{"order":1,"exercise_id":20,"exercise_name":"Back Squat",
                       "load_type":"externa","target_sets":5,"target_reps":5,"target_rpe":8.5}]}]}
            """,
        )
        val update = ProgramUpdate(
            days = listOf(
                ProgramDayIn(listOf(ProgramExerciseIn(20, 5, 5, 8.5))),
                ProgramDayIn(listOf(ProgramExerciseIn(9, 3, 45, null))),
            ),
        )
        val program = repo.updateProgram(update).getOrThrow()
        val req = server.takeRequest()
        assertEquals("PUT", req.method)
        assertEquals("/users/1/program", req.path)
        assertEquals(
            """{"days":[{"exercises":[{"exercise_id":20,"target_sets":5,"target_reps":5,"target_rpe":8.5}]},""" +
                """{"exercises":[{"exercise_id":9,"target_sets":3,"target_reps":45}]}]}""",
            req.body.readUtf8(),
        )
        assertEquals(2, program.version)
        assertEquals(1, repo.dataVersion.value)
    }

    @Test
    fun generateProgramAndSplits() = runTest {
        respond("""[{"split":"ppl","days_per_week":[3,6],"default_for":[6]}]""")
        assertEquals(listOf(3, 6), repo.splits().getOrThrow().single().daysPerWeek)
        assertEquals("/catalog/splits", server.takeRequest().path)
        respond(
            """{"id":103,"user_id":1,"split":"ppl","start_date":"2026-12-12","next_day":1,"days":[]}""",
            code = 201,
        )
        repo.generateProgram(3, "ppl").getOrThrow()
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("""{"days_per_week":3,"split":"ppl"}""", req.body.readUtf8())
    }

    @Test
    fun chatPostsSnakeCaseBody() = runTest {
        respond("""{"status":"no_api_key","reply":"El chat no está configurado.","tools_used":[],"messages_left_today":30}""")
        val history = listOf(ChatMessage(ChatRole.USER, "Hola"), ChatMessage(ChatRole.ASSISTANT, "¡Hola!"))
        val r = repo.chat("¿Por qué?", history).getOrThrow()
        val body = server.takeRequest().body.readUtf8()
        assertEquals(
            """{"user_id":1,"message":"¿Por qué?","history":[{"role":"user","content":"Hola"},{"role":"assistant","content":"¡Hola!"}]}""",
            body,
        )
        assertEquals(ChatStatus.NO_API_KEY, r.status)
    }

    @Test
    fun errorDetailIsShown() = runTest {
        respond("""{"detail":"Usuario 1 no encontrado"}""", code = 404)
        val result = repo.program()
        assertTrue(result.isFailure)
        assertEquals("Usuario 1 no encontrado", result.exceptionOrNull()!!.message)
    }

    @Test
    fun sessionOmitsNullsAndDefaults() {
        val session = SessionCreate(
            userId = 1, date = "2026-12-06",
            sets = listOf(SetIn(exerciseId = 1, exerciseOrder = 1, setNumber = 1, reps = 8, loadKg = 80.0, rpe = 8.0)),
        )
        val json = ApiClient.json.encodeToString(SessionCreate.serializer(), session)
        assertEquals(
            """{"user_id":1,"date":"2026-12-06","sets":[{"exercise_id":1,"exercise_order":1,"set_number":1,"reps":8,"load_kg":80.0,"rpe":8.0}]}""",
            json,
        )
        assertFalse(json.contains("null"))
    }

    @Test
    fun usersListAndCreate() = runTest {
        val users = UsersRepository(ApiClient.create(server.url("/").toString()))
        respond(
            """[{"id":1,"level":"intermedio","goal":"hipertrofia","days_per_week":4,"signup_date":"2025-12-01",
                "synthetic":true,"session_count":152,"last_session_date":"2026-11-30"}]""",
        )
        val list = users.users().getOrThrow()
        assertEquals("/users?limit=500", server.takeRequest().path)
        assertEquals(152, list.single().sessionCount)

        respond(
            """{"id":201,"sex":"M","birth_date":"1998-07-01","height_cm":165.0,"weight_kg":60.0,"level":"principiante",
                "goal":"fuerza","days_per_week":3,"signup_date":"2026-12-06","synthetic":false}""",
            code = 201,
        )
        val created = users.createUser(
            UserCreate(sex = "M", birthDate = "1998-07-01", heightCm = 165.0, weightKg = 60.0, level = "principiante", goal = "fuerza", daysPerWeek = 3),
        ).getOrThrow()
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals(
            """{"sex":"M","birth_date":"1998-07-01","height_cm":165.0,"weight_kg":60.0,"level":"principiante","goal":"fuerza","days_per_week":3}""",
            req.body.readUtf8(),
        )
        assertEquals(201L, created.id)
    }

    @Test
    fun saveAndDeleteSessionRefreshData() = runTest {
        repo.saveDraft(Workouts.start(1, null, null))
        respond(
            """{"id":10001,"user_id":1,"program_id":null,"program_day":null,"date":"2026-12-06","start_time":"18:30:00",
                "duration_min":60,"questionnaire":null,"session_hardness":3,"notes":null,
                "sets":[{"id":5,"exercise_id":1,"exercise_order":1,"set_number":1,"type":"efectiva","target_reps":8,"reps":8,
                         "load_kg":80.0,"added_kg":null,"assistance_kg":null,"duration_s":null,"distance_m":null,"rpe":8.0,"completed":true}]}""",
            code = 201,
        )
        val body = SessionCreate(userId = 1, date = "2026-12-06", sets = listOf(SetIn(1, 1, 1, reps = 8, loadKg = 80.0)))
        val saved = repo.saveSession(body).getOrThrow()
        assertEquals("/sessions", server.takeRequest().path)
        assertEquals(1, repo.dataVersion.value)
        assertNull(repo.loadDraft())

        server.enqueue(MockResponse().setResponseCode(204))
        assertTrue(repo.deleteSession(saved.id).isSuccess)
        val req = server.takeRequest()
        assertEquals("DELETE", req.method)
        assertEquals("/sessions/10001?user_id=1", req.path)
        assertEquals(2, repo.dataVersion.value)

        respond("""{"detail":"Session 10001 not found for user 1"}""", code = 404)
        assertEquals("Session 10001 not found for user 1", repo.deleteSession(saved.id).exceptionOrNull()!!.message)
        assertEquals(2, repo.dataVersion.value)
    }

    @Test
    fun userSessionIsRemembered() {
        val store = InMemoryStore()
        val session = LocalUserSession(store)
        assertNull(session.userId.value)
        session.signIn(42)
        assertEquals(42L, LocalUserSession(store).userId.value)
        session.signOut()
        assertNull(LocalUserSession(store).userId.value)
    }

    @Test
    fun nutritionParses() = runTest {
        respond(
            """{"user_id":1,"weight_kg":70.0,"goal":"fuerza","water_rest_l":2.5,"water_training_l":3.1,
                "water_pre_workout_ml":[350,500],"protein_g":119,"protein_per_meal_g":30,"energy_kcal":null,
                "fat_g":null,"carbs_g":null,"method":"solo_peso","notes":["a"],"disclaimer":"Pautas orientativas"}""",
        )
        val n = repo.nutrition().getOrThrow()
        assertEquals("/users/1/nutrition", server.takeRequest().path)
        assertEquals(119, n.proteinG)
        assertNull(n.energyKcal)
    }
}
