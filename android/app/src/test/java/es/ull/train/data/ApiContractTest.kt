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
}
