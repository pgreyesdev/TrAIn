package es.ull.train.ui.users

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.PersonAdd
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import es.ull.train.data.UserCreate
import es.ull.train.data.UserSummary
import es.ull.train.data.UsersRepository
import es.ull.train.data.parseNumber
import es.ull.train.ui.common.ErrorBox
import es.ull.train.ui.common.Labels
import es.ull.train.ui.common.Loadable
import es.ull.train.ui.common.LoadingBox
import es.ull.train.ui.common.PillSelector
import es.ull.train.ui.common.ScreenHeader
import es.ull.train.ui.common.SectionLabel
import es.ull.train.ui.common.TrainCard
import es.ull.train.ui.common.factory
import es.ull.train.ui.common.formatDate
import es.ull.train.ui.common.shortDate
import es.ull.train.ui.common.toLoadable
import es.ull.train.ui.theme.TrainColors
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.time.LocalDate

/** Datos del alta, como texto mientras se escriben. */
data class NewUserForm(
    val sex: String? = null,
    val birthYear: String = "",
    val heightCm: String = "",
    val weightKg: String = "",
    val level: String? = null,
    val goal: String? = null,
    val daysPerWeek: Int? = null,
) {
    /** Errores en español; vacío si se puede enviar. */
    fun problems(thisYear: Int = LocalDate.now().year): List<String> = buildList {
        val weight = parseNumber(weightKg)
        if (weight == null || weight < 30 || weight > 300) add("Indica tu peso (entre 30 y 300 kg).")
        val height = parseNumber(heightCm)
        if (heightCm.isNotBlank() && (height == null || height < 100 || height > 250)) add("La altura debe estar entre 100 y 250 cm.")
        val year = birthYear.toIntOrNull()
        if (birthYear.isNotBlank() && (year == null || year < 1920 || year > thisYear - 12)) add("Revisa el año de nacimiento.")
        if (level == null) add("Elige tu nivel.")
        if (goal == null) add("Elige tu objetivo.")
        if (daysPerWeek == null) add("Elige cuántos días por semana entrenas.")
    }

    fun toRequest() = UserCreate(
        sex = sex,
        // Solo se pregunta el año: se guarda el 1 de julio, que basta para la edad.
        birthDate = birthYear.toIntOrNull()?.let { "%04d-07-01".format(it) },
        heightCm = parseNumber(heightCm),
        weightKg = parseNumber(weightKg) ?: 0.0,
        level = level.orEmpty(),
        goal = goal.orEmpty(),
        daysPerWeek = daysPerWeek ?: 0,
    )
}

data class UsersUiState(
    val users: Loadable<List<UserSummary>> = Loadable.Loading,
    val query: String = "",
    val creating: Boolean = false,
    val form: NewUserForm = NewUserForm(),
    val formProblems: List<String> = emptyList(),
    val saving: Boolean = false,
)

class UsersViewModel(private val repository: UsersRepository, private val onSignIn: (Long) -> Unit) : ViewModel() {
    private val _state = MutableStateFlow(UsersUiState())
    val state: StateFlow<UsersUiState> = _state.asStateFlow()

    init { load() }

    fun load() {
        _state.update { it.copy(users = Loadable.Loading) }
        viewModelScope.launch {
            val result = repository.users().toLoadable()
            _state.update { it.copy(users = result) }
        }
    }

    fun setQuery(q: String) = _state.update { it.copy(query = q.filter(Char::isDigit).take(9)) }

    fun showCreate(show: Boolean) = _state.update { it.copy(creating = show, formProblems = emptyList()) }

    fun updateForm(transform: (NewUserForm) -> NewUserForm) = _state.update { it.copy(form = transform(it.form)) }

    fun create() {
        val form = _state.value.form
        val problems = form.problems()
        if (problems.isNotEmpty()) {
            _state.update { it.copy(formProblems = problems) }
            return
        }
        _state.update { it.copy(saving = true, formProblems = emptyList()) }
        viewModelScope.launch {
            repository.createUser(form.toRequest())
                .onSuccess { user -> onSignIn(user.id) }
                .onFailure { e -> _state.update { it.copy(saving = false, formProblems = listOf(e.message ?: "No se pudo crear.")) } }
        }
    }
}

/** Elegir usuario (sin login en el MVP) o darse de alta. */
@Composable
fun UsersScreen(repository: UsersRepository, onSignIn: (Long) -> Unit) {
    val vm: UsersViewModel = viewModel(factory = factory { UsersViewModel(repository, onSignIn) })
    val state by vm.state.collectAsStateWithLifecycle()
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        if (state.creating) {
            NewUserContent(state.form, state.formProblems, state.saving, vm::updateForm, vm::create, onBack = { vm.showCreate(false) })
        } else {
            when (val users = state.users) {
                Loadable.Loading -> LoadingBox()
                is Loadable.Failed -> ErrorBox(users.message, onRetry = vm::load)
                is Loadable.Ready -> UsersContent(users.data, state.query, vm::setQuery, onSignIn, onCreate = { vm.showCreate(true) })
            }
        }
    }
}

@Composable
fun UsersContent(
    users: List<UserSummary>,
    query: String,
    onQuery: (String) -> Unit,
    onPick: (Long) -> Unit,
    onCreate: (() -> Unit)?,
    demoOnly: Boolean = false,
) {
    val shown = users.filter { (query.isBlank() || it.id.toString().startsWith(query)) && (!demoOnly || it.synthetic) }
    val mine = shown.filter { !it.synthetic }
    val demo = shown.filter { it.synthetic }
    LazyColumn(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            if (demoOnly) {
                ScreenHeader(
                    eyebrow = "Modo demo",
                    title = "Usuarios de demo",
                    subtitle = "Usuarios sintéticos con meses de historial, sin cuenta. Lo que registres en ellos lo ve cualquiera.",
                )
            } else {
                ScreenHeader(
                    eyebrow = "TrAIn",
                    title = "¿Quién entrena?",
                    subtitle = "Crea tu perfil o elige uno de los usuarios de demo, que ya traen meses de historial.",
                )
            }
        }
        if (onCreate != null) {
            item {
                Button(onClick = onCreate, modifier = Modifier.fillMaxWidth().height(56.dp)) {
                    Icon(Icons.Filled.PersonAdd, contentDescription = null)
                    Spacer(Modifier.size(8.dp))
                    Text("Crear mi perfil", style = MaterialTheme.typography.titleMedium)
                }
            }
        }
        item {
            OutlinedTextField(
                value = query,
                onValueChange = onQuery,
                placeholder = { Text("Buscar por número de usuario") },
                leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth(),
            )
        }
        if (mine.isNotEmpty()) {
            item { SectionLabel("Perfiles creados en la app") }
            items(mine, key = { it.id }) { UserRow(it, onPick) }
        }
        if (demo.isNotEmpty()) {
            item { SectionLabel("Usuarios de demo (sintéticos)") }
            items(demo, key = { it.id }) { UserRow(it, onPick) }
        }
        if (shown.isEmpty()) {
            item { Text("No hay ningún usuario con ese número.", color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        item { Spacer(Modifier.size(24.dp)) }
    }
}

@Composable
private fun UserRow(user: UserSummary, onPick: (Long) -> Unit) {
    TrainCard(padding = 14.dp, modifier = Modifier.clickable { onPick(user.id) }) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                "${user.id}",
                style = MaterialTheme.typography.titleLarge,
                color = TrainColors.lime,
                maxLines = 1,
                modifier = Modifier.width(60.dp),
            )
            Column(Modifier.weight(1f)) {
                Text(
                    "${Labels.level[user.level] ?: user.level} · ${Labels.goal[user.goal] ?: user.goal}",
                    style = MaterialTheme.typography.titleSmall,
                )
                Text(
                    buildString {
                        user.daysPerWeek?.let { append("$it días/semana · ") }
                        append(if (user.sessionCount == 1) "1 sesión" else "${user.sessionCount} sesiones")
                        user.lastSessionDate?.let {
                            val sameYear = it.take(4) == LocalDate.now().year.toString()
                            append(" · última ${if (sameYear) shortDate(it) else formatDate(it)}")
                        }
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
fun NewUserContent(
    form: NewUserForm,
    problems: List<String>,
    saving: Boolean,
    onChange: ((NewUserForm) -> NewUserForm) -> Unit,
    onSubmit: () -> Unit,
    onBack: () -> Unit,
    backLabel: String = "Elegir un usuario existente",
    submitLabel: String = "Crear perfil y empezar",
    header: (@Composable () -> Unit)? = null,
) {
    LazyColumn(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
                IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Volver") }
            }
            ScreenHeader(
                eyebrow = "Nuevo perfil",
                title = "Cuéntame de ti",
                subtitle = "Con esto preparo tu rutina. Las recomendaciones de carga mejoran a medida que registras sesiones.",
            )
        }
        if (header != null) item { header() }
        item {
            FormCard("¿Cuántos días por semana entrenas?") {
                PillSelector((2..6).map { it to "$it" }, form.daysPerWeek, { v -> onChange { it.copy(daysPerWeek = v) } })
            }
        }
        item {
            FormCard("Nivel") {
                PillSelector(Labels.level.toList(), form.level, { v -> onChange { it.copy(level = v) } })
            }
        }
        item {
            FormCard("Objetivo") {
                PillSelector(Labels.goal.toList().take(2), form.goal, { v -> onChange { it.copy(goal = v) } })
                Spacer(Modifier.size(8.dp))
                PillSelector(Labels.goal.toList().drop(2), form.goal, { v -> onChange { it.copy(goal = v) } })
            }
        }
        item {
            FormCard("Sobre ti") {
                PillSelector(Labels.sex.toList(), form.sex, { v -> onChange { it.copy(sex = v) } })
                Row(Modifier.padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    NumberInput("Peso (kg)", form.weightKg, { v -> onChange { it.copy(weightKg = v) } }, Modifier.weight(1f))
                    NumberInput("Altura (cm)", form.heightCm, { v -> onChange { it.copy(heightCm = v) } }, Modifier.weight(1f))
                    NumberInput("Año nac.", form.birthYear, { v -> onChange { it.copy(birthYear = v.take(4)) } }, Modifier.weight(1f), decimal = false)
                }
                Text(
                    "Solo el peso es obligatorio.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 6.dp),
                )
            }
        }
        items(problems) { Text("• $it", style = MaterialTheme.typography.bodySmall, color = TrainColors.rest) }
        item {
            Button(onClick = onSubmit, enabled = !saving, modifier = Modifier.fillMaxWidth().height(56.dp)) {
                if (saving) {
                    CircularProgressIndicator(Modifier.size(22.dp), color = TrainColors.onLime, strokeWidth = 2.dp)
                } else {
                    Text(submitLabel, style = MaterialTheme.typography.titleMedium)
                }
            }
            OutlinedButton(onClick = onBack, modifier = Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 24.dp)) {
                Text(backLabel)
            }
        }
    }
}

@Composable
private fun FormCard(title: String, content: @Composable () -> Unit) {
    TrainCard {
        Text(title, style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(bottom = 10.dp))
        content()
    }
}

@Composable
private fun NumberInput(label: String, value: String, onChange: (String) -> Unit, modifier: Modifier, decimal: Boolean = true) {
    OutlinedTextField(
        value = value,
        onValueChange = { v -> onChange(v.filter { it.isDigit() || (decimal && (it == ',' || it == '.')) }.take(6)) },
        label = { Text(label, maxLines = 1) },
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = if (decimal) KeyboardType.Decimal else KeyboardType.Number),
        modifier = modifier,
    )
}
