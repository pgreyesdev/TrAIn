package es.ull.train.data

import es.ull.train.ui.auth.loginProblems
import es.ull.train.ui.auth.registerProblems
import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** Inicio de sesión (T25): sesión guardada, token en las peticiones y respuestas de /auth. */
class AuthTest {
    private lateinit var server: MockWebServer
    private lateinit var store: InMemoryStore
    private lateinit var session: LocalUserSession
    private lateinit var api: TrainApi
    private var unauthorized = 0

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
        store = InMemoryStore()
        session = LocalUserSession(store)
        api = ApiClient.create(server.url("/").toString(), token = { session.token }, onUnauthorized = {
            unauthorized++
            session.signOut()
        })
    }

    @After
    fun tearDown() = server.shutdown()

    private fun respond(body: String, code: Int = 200) =
        server.enqueue(MockResponse().setResponseCode(code).setBody(body).setHeader("Content-Type", "application/json"))

    @Test
    fun loginSavesSessionAndSendsToken() = runTest {
        val auth = AuthRepository(api, session)
        respond("""{"status":"ok","token":"abc","user_id":201,"email":"ana@example.com","name":"Ana"}""")
        auth.login(" ana@example.com ", "clave-segura").getOrThrow()
        val login = server.takeRequest()
        assertEquals("/auth/login", login.path)
        assertEquals("""{"email":"ana@example.com","password":"clave-segura"}""", login.body.readUtf8())
        assertNull(login.getHeader("Authorization"))
        assertEquals(SignedInUser(201, "abc", "ana@example.com", "Ana"), LocalUserSession(store).current.value)

        respond("""{"user_id":201,"email":"ana@example.com","name":"Ana","has_password":true,"has_google":false}""")
        api.me()
        assertEquals("Bearer abc", server.takeRequest().getHeader("Authorization"))

        server.enqueue(MockResponse().setResponseCode(204))
        auth.signOut()
        assertEquals("/auth/logout", server.takeRequest().path)
        assertNull(session.current.value)
        assertNull(LocalUserSession(store).userId.value)
    }

    @Test
    fun wrongPasswordShowsBackendMessage() = runTest {
        respond("""{"detail":"Correo o contraseña incorrectos"}""", code = 401)
        val result = AuthRepository(api, session).login("ana@example.com", "mala")
        assertEquals("Correo o contraseña incorrectos", result.exceptionOrNull()?.message)
        assertNull(session.current.value)
        assertEquals(0, unauthorized)
    }

    @Test
    fun expiredTokenSignsOut() = runTest {
        session.signIn(AuthResponse("ok", "abc", 201, "ana@example.com", null))
        respond("""{"detail":"Inicia sesión para ver los datos de este usuario"}""", code = 401)
        val result = TrainRepository(api, 201).user()
        assertTrue(result.isFailure)
        assertEquals(1, unauthorized)
        assertNull(session.current.value)
    }

    @Test
    fun googleNeedsProfileDoesNotSignIn() = runTest {
        val auth = AuthRepository(api, session)
        respond("""{"status":"needs_profile","token":null,"user_id":null,"email":"ana@gmail.com","name":"Ana G."}""")
        val first = auth.google("id-token").getOrThrow()
        assertTrue(first.needsProfile)
        assertNull(session.current.value)
        assertEquals("""{"id_token":"id-token"}""", server.takeRequest().body.readUtf8())

        respond("""{"status":"ok","token":"t2","user_id":202,"email":"ana@gmail.com","name":"Ana G."}""")
        val profile = UserCreate(weightKg = 70.0, level = "principiante", goal = "hipertrofia", daysPerWeek = 3)
        auth.google("id-token", profile).getOrThrow()
        val body = server.takeRequest().body.readUtf8()
        assertTrue(body, body.contains("\"profile\":{") && body.contains("\"weight_kg\":70.0"))
        assertEquals(202L, session.userId.value)
        assertFalse(session.current.value!!.isDemo)
    }

    @Test
    fun registerLinksLegacyProfile() = runTest {
        store.put("user_id", "250") // versión anterior de la app, sin login
        session = LocalUserSession(store)
        assertNull(session.current.value)
        assertEquals(250L, session.legacyUserId)
        respond("""{"status":"ok","token":"t3","user_id":250,"email":"ana@example.com","name":null}""")
        AuthRepository(api, session).register("ana@example.com", "clave-segura", " ", null, linkUserId = 250).getOrThrow()
        assertEquals("""{"email":"ana@example.com","password":"clave-segura","user_id":250}""", server.takeRequest().body.readUtf8())
        assertNull(session.legacyUserId)
        assertNull(LocalUserSession(store).legacyUserId)
        assertEquals(250L, LocalUserSession(store).userId.value)
    }

    @Test
    fun demoUserHasNoToken() = runTest {
        session.signIn(7)
        val restored = LocalUserSession(store).current.value
        assertNotNull(restored)
        assertTrue(restored!!.isDemo)
        respond("""{"google_client_id":"web.apps.googleusercontent.com"}""")
        assertEquals("web.apps.googleusercontent.com", api.authConfig().googleClientId)
        assertNull(server.takeRequest().getHeader("Authorization"))
    }

    @Test
    fun formValidation() {
        assertEquals("Escribe un correo válido.", loginProblems("ana", "x"))
        assertNull(loginProblems("ana@example.com", "x"))
        assertEquals("La contraseña debe tener al menos 8 caracteres.", registerProblems("ana@example.com", "corta", "corta"))
        assertEquals("Las contraseñas no coinciden.", registerProblems("ana@example.com", "clave-segura", "otra-clave"))
        assertNull(registerProblems("ana@example.com", "clave-segura", "clave-segura"))
    }
}
