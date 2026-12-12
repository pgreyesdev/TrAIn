package es.ull.train.ui.auth

import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.credentials.CredentialManager
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.NoCredentialException
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import es.ull.train.data.AuthRepository
import es.ull.train.data.User
import es.ull.train.data.UserSummary
import es.ull.train.data.UsersRepository
import es.ull.train.ui.common.ErrorBox
import es.ull.train.ui.common.Labels
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.LoadingBox
import es.ull.train.ui.common.ScreenHeader
import es.ull.train.ui.common.TrainCard
import es.ull.train.ui.common.factory
import es.ull.train.ui.common.toLoadable
import es.ull.train.ui.theme.TrainColors
import es.ull.train.ui.users.NewUserContent
import es.ull.train.ui.users.NewUserForm
import es.ull.train.ui.users.UsersContent
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

enum class AuthStep { LOGIN, REGISTER, PROFILE, DEMO }

/** Pantalla de entrar (T25): correo y contraseña, crear cuenta, Google o un usuario de demo. */
data class AuthUiState(
    val step: AuthStep = AuthStep.LOGIN,
    val email: String = "",
    val password: String = "",
    val password2: String = "",
    val name: String = "",
    val busy: Boolean = false,
    val error: String? = null,
    /** null: el servidor no tiene Google configurado (o aún no se sabe) y no se ofrece. */
    val googleClientId: String? = null,
    /** Token de Google de una cuenta nueva, a la espera del perfil. */
    val googleToken: String? = null,
    val legacyUser: User? = null,
    val form: NewUserForm = NewUserForm(),
    val formProblems: List<String> = emptyList(),
    val demoUsers: Loadable<List<UserSummary>> = Loadable.Loading,
    val demoQuery: String = "",
)

private val EMAIL = Regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$")

fun loginProblems(email: String, password: String): String? = when {
    !EMAIL.matches(email.trim()) -> "Escribe un correo válido."
    password.isEmpty() -> "Escribe tu contraseña."
    else -> null
}

fun registerProblems(email: String, password: String, password2: String): String? = when {
    !EMAIL.matches(email.trim()) -> "Escribe un correo válido."
    password.length < 8 -> "La contraseña debe tener al menos 8 caracteres."
    password.length > 128 -> "La contraseña es demasiado larga."
    password != password2 -> "Las contraseñas no coinciden."
    else -> null
}

class AuthViewModel(
    private val auth: AuthRepository,
    private val users: UsersRepository,
    private val onDemo: (Long) -> Unit,
) : ViewModel() {
    private val _state = MutableStateFlow(AuthUiState())
    val state: StateFlow<AuthUiState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            auth.config().onSuccess { c -> _state.update { it.copy(googleClientId = c.googleClientId?.ifBlank { null }) } }
        }
        viewModelScope.launch {
            val legacy = auth.legacyUser()
            _state.update { it.copy(legacyUser = legacy) }
        }
    }

    fun go(step: AuthStep) {
        _state.update { it.copy(step = step, error = null, formProblems = emptyList()) }
        if (step == AuthStep.DEMO && _state.value.demoUsers !is Loadable.Ready) loadDemo()
    }

    fun back() {
        val s = _state.value
        val target = if (s.step == AuthStep.PROFILE && s.googleToken == null) AuthStep.REGISTER else AuthStep.LOGIN
        if (target == AuthStep.LOGIN) _state.update { it.copy(googleToken = null) }
        go(target)
    }

    fun edit(transform: (AuthUiState) -> AuthUiState) = _state.update { transform(it).copy(error = null) }

    fun updateForm(transform: (NewUserForm) -> NewUserForm) = _state.update { it.copy(form = transform(it.form)) }

    fun setDemoQuery(q: String) = _state.update { it.copy(demoQuery = q.filter(Char::isDigit).take(9)) }

    fun loadDemo() {
        _state.update { it.copy(demoUsers = Loadable.Loading) }
        viewModelScope.launch {
            val result = users.users().toLoadable()
            _state.update { it.copy(demoUsers = result) }
        }
    }

    fun pickDemo(userId: Long) = onDemo(userId)

    fun login() {
        val s = _state.value
        loginProblems(s.email, s.password)?.let { msg -> return _state.update { it.copy(error = msg) } }
        run { auth.login(s.email, s.password) }
    }

    /** Correo y contraseña válidos: falta el perfil. */
    fun continueRegister() {
        val s = _state.value
        registerProblems(s.email, s.password, s.password2)?.let { msg -> return _state.update { it.copy(error = msg) } }
        go(AuthStep.PROFILE)
    }

    /** Crea la cuenta con un perfil nuevo ([linkUserId] null) o con el perfil anterior del móvil. */
    fun finishProfile(linkUserId: Long? = null) {
        val s = _state.value
        val profile = if (linkUserId == null) {
            val problems = s.form.problems()
            if (problems.isNotEmpty()) return _state.update { it.copy(formProblems = problems) }
            s.form.toRequest()
        } else {
            null
        }
        _state.update { it.copy(formProblems = emptyList()) }
        val google = s.googleToken
        run(onError = { msg -> _state.update { it.copy(formProblems = listOf(msg)) } }) {
            if (google != null) auth.google(google, profile, linkUserId)
            else auth.register(s.email, s.password, s.name, profile, linkUserId)
        }
    }

    fun googleToken(idToken: String) {
        run {
            auth.google(idToken).onSuccess { r ->
                if (r.needsProfile) {
                    _state.update {
                        it.copy(
                            googleToken = idToken,
                            step = AuthStep.PROFILE,
                            name = r.name.orEmpty(),
                            email = r.email.orEmpty(),
                        )
                    }
                }
            }
        }
    }

    fun showError(message: String) = _state.update { it.copy(error = message, busy = false) }

    fun setBusy(busy: Boolean) = _state.update { it.copy(busy = busy) }

    private fun run(
        onError: (String) -> Unit = { msg -> _state.update { it.copy(error = msg) } },
        call: suspend () -> Result<*>,
    ) {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            val result = call()
            _state.update { it.copy(busy = false) }
            result.onFailure { onError(it.message ?: "No se pudo entrar.") }
        }
    }
}

/** Pide a Google un ID token con Credential Manager (necesita el contexto de la Activity). */
suspend fun googleIdToken(context: Context, serverClientId: String): Result<String> = try {
    val option = GetSignInWithGoogleOption.Builder(serverClientId).build()
    val request = GetCredentialRequest.Builder().addCredentialOption(option).build()
    val credential = CredentialManager.create(context).getCredential(context, request).credential
    if (credential is CustomCredential && credential.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL) {
        Result.success(GoogleIdTokenCredential.createFrom(credential.data).idToken)
    } else {
        Result.failure(Exception("Google no ha devuelto una cuenta."))
    }
} catch (e: GetCredentialCancellationException) {
    Result.failure(CancellationByUser())
} catch (e: NoCredentialException) {
    Result.failure(Exception("No hay ninguna cuenta de Google en el móvil. Añade una en Ajustes."))
} catch (e: GetCredentialException) {
    val config = e.message.orEmpty().contains("28444") || e.message.orEmpty().contains("Developer console")
    Result.failure(
        Exception(
            if (config) "Google no reconoce esta app: falta registrar su huella SHA-1 en Google Cloud."
            else "No se pudo entrar con Google (${e.message ?: e.type})."
        )
    )
}

class CancellationByUser : Exception("Cancelado")

@Composable
fun AuthScreen(auth: AuthRepository, users: UsersRepository, onDemo: (Long) -> Unit) {
    val vm: AuthViewModel = viewModel(factory = factory { AuthViewModel(auth, users, onDemo) })
    val state by vm.state.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val onGoogle: () -> Unit = {
        state.googleClientId?.let { clientId ->
            vm.setBusy(true)
            scope.launch {
                googleIdToken(context, clientId)
                    .onSuccess { vm.setBusy(false); vm.googleToken(it) }
                    .onFailure { e -> if (e is CancellationByUser) vm.setBusy(false) else vm.showError(e.message ?: "Error") }
            }
        }
    }
    Column(Modifier.fillMaxSize().statusBarsPadding().imePadding()) {
        when (state.step) {
            AuthStep.LOGIN -> LoginContent(state, vm::edit, vm::login, onGoogle, { vm.go(AuthStep.REGISTER) }, { vm.go(AuthStep.DEMO) })
            AuthStep.REGISTER -> RegisterContent(state, vm::edit, vm::continueRegister, onGoogle, vm::back)
            AuthStep.PROFILE -> NewUserContent(
                form = state.form,
                problems = state.formProblems,
                saving = state.busy,
                onChange = vm::updateForm,
                onSubmit = { vm.finishProfile() },
                onBack = vm::back,
                backLabel = "Volver",
                submitLabel = "Crear cuenta y empezar",
                header = state.legacyUser?.let { legacy -> { LegacyCard(legacy, state.busy) { vm.finishProfile(legacy.id) } } },
            )
            AuthStep.DEMO -> Column {
                IconButton(onClick = vm::back, modifier = Modifier.padding(start = 8.dp, top = 8.dp)) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Volver")
                }
                when (val demo = state.demoUsers) {
                    Loadable.Loading -> LoadingBox()
                    is Loadable.Failed -> ErrorBox(demo.message, onRetry = vm::loadDemo)
                    is Loadable.Ready -> UsersContent(demo.data, state.demoQuery, vm::setDemoQuery, vm::pickDemo, onCreate = null, demoOnly = true)
                }
            }
        }
    }
}

@Composable
fun LoginContent(
    state: AuthUiState,
    onEdit: ((AuthUiState) -> AuthUiState) -> Unit,
    onLogin: () -> Unit,
    onGoogle: () -> Unit,
    onRegister: () -> Unit,
    onDemo: () -> Unit,
) {
    AuthColumn {
        ScreenHeader(
            eyebrow = "TrAIn",
            title = "Tu entrenador personal",
            subtitle = "Entra para ver tu recomendación de hoy, registrar entrenamientos y hablar con el entrenador.",
        )
        EmailField(state.email) { v -> onEdit { it.copy(email = v) } }
        PasswordField("Contraseña", state.password, ImeAction.Done, onDone = onLogin) { v -> onEdit { it.copy(password = v) } }
        ErrorText(state.error)
        PrimaryButton("Entrar", state.busy, onLogin)
        if (state.googleClientId != null) {
            OrDivider()
            GoogleButton(state.busy, onGoogle)
        }
        Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
            Text("¿No tienes cuenta?", color = MaterialTheme.colorScheme.onSurfaceVariant)
            TextButton(onClick = onRegister, enabled = !state.busy) { Text("Crear cuenta", color = TrainColors.lime) }
        }
        HorizontalDivider(color = TrainColors.outline, modifier = Modifier.padding(vertical = 4.dp))
        OutlinedButton(onClick = onDemo, enabled = !state.busy, modifier = Modifier.fillMaxWidth().height(52.dp)) {
            Text("Probar con un usuario de demo")
        }
        Text(
            "Los usuarios de demo traen meses de historial sintético y no necesitan cuenta.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

@Composable
fun RegisterContent(
    state: AuthUiState,
    onEdit: ((AuthUiState) -> AuthUiState) -> Unit,
    onContinue: () -> Unit,
    onGoogle: () -> Unit,
    onBack: () -> Unit,
) {
    AuthColumn {
        IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Volver") }
        ScreenHeader(
            eyebrow = "Nueva cuenta",
            title = "Crea tu cuenta",
            subtitle = "Después te pregunto lo básico para preparar tu rutina.",
        )
        OutlinedTextField(
            value = state.name,
            onValueChange = { v -> onEdit { it.copy(name = v.take(80)) } },
            label = { Text("Nombre (opcional)") },
            singleLine = true,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
            modifier = Modifier.fillMaxWidth(),
        )
        EmailField(state.email) { v -> onEdit { it.copy(email = v) } }
        PasswordField("Contraseña (mínimo 8 caracteres)", state.password, ImeAction.Next) { v -> onEdit { it.copy(password = v) } }
        PasswordField("Repite la contraseña", state.password2, ImeAction.Done, onDone = onContinue) { v -> onEdit { it.copy(password2 = v) } }
        ErrorText(state.error)
        PrimaryButton("Continuar", state.busy, onContinue)
        if (state.googleClientId != null) {
            OrDivider()
            GoogleButton(state.busy, onGoogle)
        }
    }
}

@Composable
private fun LegacyCard(user: User, busy: Boolean, onLink: () -> Unit) {
    TrainCard {
        Text("Ya tienes un perfil en este móvil", style = MaterialTheme.typography.titleMedium)
        Text(
            "Usuario ${user.id} · ${Labels.level[user.level] ?: user.level} · ${Labels.goal[user.goal] ?: user.goal}. " +
                "Úsalo con tu cuenta para conservar tu historial, o crea un perfil nuevo abajo.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 4.dp, bottom = 10.dp),
        )
        Button(onClick = onLink, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("Usar mi perfil ${user.id}") }
    }
}

@Composable
private fun AuthColumn(content: @Composable () -> Unit) {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) { content() }
}

@Composable
private fun EmailField(value: String, onChange: (String) -> Unit) {
    OutlinedTextField(
        value = value,
        onValueChange = { onChange(it.trim().take(254)) },
        label = { Text("Correo electrónico") },
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
        modifier = Modifier.fillMaxWidth(),
    )
}

@Composable
private fun PasswordField(label: String, value: String, ime: ImeAction, onDone: () -> Unit = {}, onChange: (String) -> Unit) {
    var visible by rememberSaveable { mutableStateOf(false) }
    OutlinedTextField(
        value = value,
        onValueChange = { onChange(it.take(128)) },
        label = { Text(label) },
        singleLine = true,
        visualTransformation = if (visible) VisualTransformation.None else PasswordVisualTransformation(),
        trailingIcon = {
            IconButton(onClick = { visible = !visible }) {
                Icon(
                    if (visible) Icons.Filled.VisibilityOff else Icons.Filled.Visibility,
                    contentDescription = if (visible) "Ocultar contraseña" else "Mostrar contraseña",
                )
            }
        },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ime),
        keyboardActions = KeyboardActions(onDone = { onDone() }),
        modifier = Modifier.fillMaxWidth(),
    )
}

@Composable
private fun ErrorText(error: String?) {
    if (error != null) Text(error, style = MaterialTheme.typography.bodyMedium, color = TrainColors.rest)
}

@Composable
private fun PrimaryButton(text: String, busy: Boolean, onClick: () -> Unit) {
    Button(onClick = onClick, enabled = !busy, modifier = Modifier.fillMaxWidth().height(56.dp)) {
        if (busy) CircularProgressIndicator(Modifier.size(22.dp), color = TrainColors.onLime, strokeWidth = 2.dp)
        else Text(text, style = MaterialTheme.typography.titleMedium)
    }
}

@Composable
private fun OrDivider() {
    Row(verticalAlignment = Alignment.CenterVertically) {
        HorizontalDivider(Modifier.weight(1f), color = TrainColors.outline)
        Text("o", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 12.dp))
        HorizontalDivider(Modifier.weight(1f), color = TrainColors.outline)
    }
}

@Composable
private fun GoogleButton(busy: Boolean, onClick: () -> Unit) {
    OutlinedButton(onClick = onClick, enabled = !busy, modifier = Modifier.fillMaxWidth().height(56.dp)) {
        Box(contentAlignment = Alignment.Center) {
            Text("G", fontWeight = FontWeight.Bold, color = TrainColors.info, style = MaterialTheme.typography.titleLarge)
        }
        Spacer(Modifier.size(10.dp))
        Text("Continuar con Google", style = MaterialTheme.typography.titleMedium, color = TrainColors.text)
    }
}
