package es.ull.train.data

import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

/** Endpoints del contrato (docs/api.md §3). */
interface TrainApi {
    @GET("health")
    suspend fun health(): Health

    @GET("catalog/exercises")
    suspend fun exercises(): List<Exercise>

    @GET("catalog/muscle-groups")
    suspend fun muscleGroups(): List<MuscleGroup>

    @GET("users")
    suspend fun users(@Query("limit") limit: Int? = null, @Query("offset") offset: Int? = null): List<UserSummary>

    @POST("users")
    suspend fun createUser(@Body user: UserCreate): User

    @GET("users/{userId}")
    suspend fun user(@Path("userId") userId: Long): User

    @GET("users/{userId}/program")
    suspend fun program(@Path("userId") userId: Long): Program

    @POST("users/{userId}/program")
    suspend fun generateProgram(@Path("userId") userId: Long, @Body request: ProgramGenerate): Program

    @PUT("users/{userId}/program")
    suspend fun updateProgram(@Path("userId") userId: Long, @Body request: ProgramUpdate): Program

    @GET("catalog/splits")
    suspend fun splits(): List<SplitOption>

    @POST("sessions")
    suspend fun createSession(@Body session: SessionCreate): Session

    /** 204 sin cuerpo. */
    @DELETE("sessions/{sessionId}")
    suspend fun deleteSession(@Path("sessionId") sessionId: Long, @Query("user_id") userId: Long): Response<Unit>

    @GET("users/{userId}/sessions")
    suspend fun sessions(
        @Path("userId") userId: Long,
        @Query("from") from: String? = null,
        @Query("to") to: String? = null,
        @Query("limit") limit: Int? = null,
    ): List<Session>

    /** El cuestionario va como parámetros; los nulos no se envían. */
    @GET("users/{userId}/recommendations")
    suspend fun recommendations(
        @Path("userId") userId: Long,
        @Query("sleep") sleep: Int? = null,
        @Query("body") body: Int? = null,
        @Query("energy") energy: Int? = null,
        @Query("extra_activity") extraActivity: Int? = null,
        @Query("pain") pain: Boolean? = null,
        @Query("pain_zone_id") painZoneId: Int? = null,
    ): Recommendation

    @GET("users/{userId}/progress")
    suspend fun progress(
        @Path("userId") userId: Long,
        @Query("exercise_id") exerciseId: Int,
        @Query("from") from: String? = null,
        @Query("to") to: String? = null,
    ): Progress

    @GET("users/{userId}/nutrition")
    suspend fun nutrition(@Path("userId") userId: Long): Nutrition

    @POST("chat")
    suspend fun chat(@Body request: ChatRequest): ChatResponse

    // --- Inicio de sesión (T25) ---

    @GET("auth/config")
    suspend fun authConfig(): AuthConfig

    @POST("auth/register")
    suspend fun register(@Body request: RegisterRequest): AuthResponse

    @POST("auth/login")
    suspend fun login(@Body request: LoginRequest): AuthResponse

    @POST("auth/google")
    suspend fun google(@Body request: GoogleLoginRequest): AuthResponse

    @GET("auth/me")
    suspend fun me(): Account

    /** 204 sin cuerpo. */
    @POST("auth/logout")
    suspend fun logout(): Response<Unit>
}
