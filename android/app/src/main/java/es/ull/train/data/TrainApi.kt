package es.ull.train.data

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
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

    @GET("users/{userId}")
    suspend fun user(@Path("userId") userId: Long): User

    @GET("users/{userId}/program")
    suspend fun program(@Path("userId") userId: Long): Program

    @POST("sessions")
    suspend fun createSession(@Body session: SessionCreate): Session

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

    @POST("chat")
    suspend fun chat(@Body request: ChatRequest): ChatResponse
}
