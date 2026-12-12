package es.ull.train.data

import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.util.concurrent.TimeUnit

object ApiClient {
    /** Tolera campos nuevos del backend (docs/api.md §1). */
    val json = Json {
        ignoreUnknownKeys = true
        explicitNulls = false
        coerceInputValues = true
    }

    /**
     * [token] da el token de la sesión (null sin cuenta): va en `Authorization: Bearer`.
     * [onUnauthorized] se llama si el backend responde 401 a una petición con token fuera de
     * `/auth/` (sesión caducada o revocada): la app vuelve a la pantalla de entrar.
     */
    fun create(
        baseUrl: String,
        debug: Boolean = false,
        token: () -> String? = { null },
        onUnauthorized: () -> Unit = {},
    ): TrainApi {
        val client = OkHttpClient.Builder()
            .addInterceptor { chain ->
                val bearer = token()
                val request = chain.request().let { r ->
                    if (bearer == null) r else r.newBuilder().header("Authorization", "Bearer $bearer").build()
                }
                val response = chain.proceed(request)
                if (response.code == 401 && bearer != null && "/auth/" !in request.url.encodedPath) onUnauthorized()
                response
            }
            .connectTimeout(15, TimeUnit.SECONDS)
            // El chat espera al LLM: le damos margen.
            .readTimeout(60, TimeUnit.SECONDS)
            .apply {
                if (debug) {
                    addInterceptor(HttpLoggingInterceptor().setLevel(HttpLoggingInterceptor.Level.BASIC))
                }
            }
            .build()
        return Retrofit.Builder()
            .baseUrl(baseUrl)
            .client(client)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(TrainApi::class.java)
    }
}
