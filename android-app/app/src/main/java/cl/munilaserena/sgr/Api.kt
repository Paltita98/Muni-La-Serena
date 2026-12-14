package cl.munilaserena.sgr

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import okhttp3.Authenticator
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response as OkHttpResponse
import org.json.JSONObject
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Query
import retrofit2.http.Multipart
import retrofit2.http.PATCH
import retrofit2.http.Part
import retrofit2.http.Path
import java.util.concurrent.TimeUnit

const val DELEGATE_ROLE = "delegado"

class SessionStore(context: Context) {
    private val preferences = EncryptedSharedPreferences.create(
        context,
        "sgr-session",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )

    @Synchronized fun accessToken(): String? = preferences.getString("access", null)
    @Synchronized fun refreshToken(): String? = preferences.getString("refresh", null)
    @Synchronized fun save(access: String, refresh: String) {
        preferences.edit().putString("access", access).putString("refresh", refresh).apply()
    }
    @Synchronized fun clear() { preferences.edit().clear().apply() }
    fun hasSession(): Boolean = accessToken() != null && refreshToken() != null
}

data class Credentials(val username: String, val password: String)
data class Tokens(val access: String, val refresh: String)
data class UserProfile(
    val id: Int = 0,
    val identificador_inst: String = "",
    val nombres: String = "",
    val apellidos: String = "",
    val nombre_completo: String = "",
    val email: String = "",
    val roles: List<String> = emptyList(),
    val rol_principal: String = "",
    val delegacion_id: Int? = null,
    val delegacion_nombre: String = "",
)
data class PeriodInfo(
    val id: Int = 0,
    val fecha_inicio: String = "",
    val fecha_termino: String = "",
    val estado: String = "",
)
data class PeriodResponse(val periodo: PeriodInfo? = null)
data class ActivityRecord(
    val id: Int = 0,
    val codigo_evidencia: String = "",
    val periodo: Int? = null,
    val fecha_actividad: String = "",
    val descripcion: String = "",
    val accion: String = "",
    val estado: String = "pendiente",
    val item: Int? = null,
)
data class Commitment(
    val id: Int = 0,
    val folio: String = "",
    val delegacion: Int? = null,
    val periodo: Int? = null,
    val fecha_registro: String = "",
    val solicitante_nombre: String = "",
    val solicitante: String = "",
    val territorio: String? = null,
    val fecha_comprometida: String = "",
    val estado: String = "ingresado",
    val estado_label: String = "",
    val observacion: String? = null,
)
data class DelegationInfo(
    val id: Int = 0,
    val nombre: String = "",
    val codigo: String? = null,
    val comuna: String = "",
    val estado: String = "",
)
data class TubeCounts(
    val ingresado: Int = 0,
    val pendiente: Int = 0,
    val en_proceso: Int = 0,
    val realizado: Int = 0,
)
data class TubeSummary(
    val delegacion: DelegationInfo? = null,
    val periodo: PeriodInfo? = null,
    val conteos: TubeCounts = TubeCounts(),
    val total: Int = 0,
)
data class EvidenceReview(
    val id: Int = 0,
    val archivo_url: String = "",
    val fecha_carga: String = "",
    val actividad_id: Int = 0,
    val codigo_actividad: String = "",
    val descripcion: String = "",
    val accion: String = "",
    val item: String = "",
    val funcionario: String = "",
)
data class CommitmentCreate(
    val delegacion: Int,
    val solicitante: String,
    val fecha_comprometida: String,
    val territorio: String,
    val observacion: String,
    val persona: Int? = null,
    val nuevo_rut: String? = null,
    val nuevo_nombre: String? = null,
    val nuevo_telefono: String? = null,
)
data class PersonSearchResult(
    val id: Int = 0,
    val nombre: String = "",
    val rut: String = "",
    val referencia: String = "",
)
data class EvidenceDecision(val decision: String, val observacion: String = "")
data class ReviewResult(val id: Int, val decision: String, val estado_evidencia: String, val estado_actividad: String)
data class SgrNotification(
    val id: Int = 0,
    val tipo: String = "",
    val mensaje: String = "",
    val url: String = "",
    val creada: String = "",
    val hora: String = "",
    val leida_bool: Boolean = false,
)
data class NotificationsReadResult(val actualizadas: Int = 0)

interface SgrApi {
    @POST("api/token/") suspend fun login(@Body credentials: Credentials): Tokens
    @POST("api/token/refresh/") suspend fun refresh(@Body token: Map<String, String>): Tokens
    @GET("api/me/") suspend fun profile(): UserProfile
    @GET("api/notificaciones/") suspend fun notifications(): List<SgrNotification>
    @POST("api/notificaciones/marcar-leidas/") suspend fun markNotificationsRead(): NotificationsReadResult
    @GET("api/periodo-actual/") suspend fun currentPeriod(): PeriodResponse
    @GET("api/actividades/") suspend fun activities(): List<ActivityRecord>
    @Multipart
    @PATCH("api/actividades/{id}/")
    suspend fun uploadActivityEvidence(
        @Path("id") activityId: Int,
        @Part evidence: MultipartBody.Part,
    ): ActivityRecord
    @GET("api/compromisos/") suspend fun commitments(@Query("periodo") periodId: Int): List<Commitment>
    @GET("api/movil/personas/") suspend fun searchPeople(@Query("q") query: String): List<PersonSearchResult>
    @POST("api/compromisos/") suspend fun createCommitment(@Body commitment: CommitmentCreate): Commitment
    @GET("api/movil/tubo/") suspend fun tubeSummary(): TubeSummary
    @GET("api/movil/verificaciones/") suspend fun pendingReviews(): List<EvidenceReview>
    @POST("api/movil/verificaciones/{id}/") suspend fun decideEvidence(
        @Path("id") evidenceId: Int,
        @Body decision: EvidenceDecision,
    ): ReviewResult
}

private class JwtAuthenticator(
    private val store: SessionStore,
    private val baseUrl: String,
) : Authenticator {
    private val lock = Any()

    override fun authenticate(route: okhttp3.Route?, response: OkHttpResponse): Request? {
        if (responseCount(response) >= 2) return null
        synchronized(lock) {
            val currentAccess = store.accessToken() ?: return null
            val refresh = store.refreshToken() ?: return null
            val requestBody = JSONObject().put("refresh", refresh)
                .toString().toRequestBody("application/json".toMediaType())
            val refreshRequest = Request.Builder()
                .url(baseUrl.trimEnd('/') + "/api/token/refresh/")
                .post(requestBody)
                .build()
            val refreshResponse = OkHttpClient.Builder().callTimeout(15, TimeUnit.SECONDS)
                .build().newCall(refreshRequest).execute()
            refreshResponse.use { result ->
                if (!result.isSuccessful) {
                    store.clear()
                    return null
                }
                val json = JSONObject(result.body?.string().orEmpty())
                val newAccess = json.optString("access")
                val newRefresh = json.optString("refresh", refresh)
                if (newAccess.isBlank()) return null
                store.save(newAccess, newRefresh)
                if (newAccess == currentAccess) return null
                return response.request.newBuilder()
                    .header("Authorization", "Bearer $newAccess")
                    .build()
            }
        }
    }

    private fun responseCount(response: OkHttpResponse): Int {
        var count = 1
        var prior = response.priorResponse
        while (prior != null) {
            count++
            prior = prior.priorResponse
        }
        return count
    }
}

object ApiClient {
    fun create(store: SessionStore, baseUrl: String = BuildConfig.API_BASE_URL): SgrApi {
        val authHeader = Interceptor { chain ->
            val request = chain.request().newBuilder().apply {
                store.accessToken()?.let { header("Authorization", "Bearer $it") }
            }.build()
            chain.proceed(request)
        }
        val http = OkHttpClient.Builder()
            .addInterceptor(authHeader)
            .authenticator(JwtAuthenticator(store, baseUrl))
            .connectTimeout(20, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .build()
        return Retrofit.Builder()
            .baseUrl(baseUrl)
            .client(http)
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(SgrApi::class.java)
    }
}
