package es.ull.train.ui.profile

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Logout
import androidx.compose.material.icons.filled.Tune
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.material.icons.filled.AutoAwesome
import es.ull.train.data.Program
import es.ull.train.data.SignedInUser
import es.ull.train.data.TrainRepository
import es.ull.train.data.User
import es.ull.train.ui.common.Labels
import es.ull.train.ui.common.Stat
import es.ull.train.ui.common.TrainCard
import es.ull.train.ui.common.formatDate
import es.ull.train.ui.common.formatKg
import es.ull.train.ui.theme.TrainColors

/** Perfil del usuario activo, la cuenta con la que se ha entrado y cerrar sesión (T25). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ProfileSheet(
    repository: TrainRepository,
    signedIn: SignedInUser?,
    onSwitchUser: () -> Unit,
    onDismiss: () -> Unit,
    onEditRoutine: () -> Unit = {},
    onOpenAi: () -> Unit = {},
) {
    var user by remember { mutableStateOf<User?>(null) }
    var program by remember { mutableStateOf<Program?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(repository.userId) {
        repository.user().onSuccess { user = it }.onFailure { error = it.message }
        repository.program().onSuccess { program = it }
    }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = TrainColors.surface,
    ) {
        ProfileContent(repository.userId, user, program, error, onSwitchUser, signedIn, onEditRoutine, onOpenAi)
    }
}

@Composable
fun ProfileContent(
    userId: Long,
    user: User?,
    program: Program?,
    error: String?,
    onSwitchUser: () -> Unit = {},
    signedIn: SignedInUser? = null,
    onEditRoutine: () -> Unit = {},
    onOpenAi: () -> Unit = {},
) {
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 20.dp).padding(bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("USER $userId", style = MaterialTheme.typography.labelMedium, color = TrainColors.lime)
        if (signedIn != null && !signedIn.isDemo) {
            Text(
                listOfNotNull(signedIn.name, signedIn.email).joinToString(" · ").ifBlank { "TrAIn account" },
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        when {
            user != null -> {
                Text(
                    "${Labels.level[user.level] ?: user.level} · ${Labels.goal[user.goal] ?: user.goal}",
                    style = MaterialTheme.typography.headlineSmall,
                )
                TrainCard {
                    Row(Modifier.fillMaxWidth()) {
                        Stat(user.weightKg?.let { "${formatKg(it)} kg" } ?: "—", "weight", Modifier.weight(1f))
                        Stat(user.heightCm?.let { "${formatKg(it)} cm" } ?: "—", "height", Modifier.weight(1f))
                        Stat(user.daysPerWeek?.let { "$it" } ?: "—", "days/week", Modifier.weight(1f))
                    }
                }
                Text(
                    buildString {
                        program?.let { append("${Labels.split[it.split] ?: it.split} routine since ${formatDate(it.startDate)}. ") }
                        append("Joined ${formatDate(user.signupDate)}")
                        if (user.synthetic) append(" · demo user (synthetic)")
                        append(".")
                    },
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            error != null -> Text(error, color = TrainColors.rest)
            else -> CircularProgressIndicator(Modifier.size(28.dp))
        }
        Spacer(Modifier.size(4.dp))
        Button(onClick = onEditRoutine, modifier = Modifier.fillMaxWidth().height(52.dp)) {
            Icon(Icons.Filled.Tune, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.size(8.dp))
            Text("Edit routine and exercises")
        }
        OutlinedButton(onClick = onOpenAi, modifier = Modifier.fillMaxWidth().height(52.dp)) {
            Icon(Icons.Filled.AutoAwesome, contentDescription = null, modifier = Modifier.size(18.dp), tint = TrainColors.ai)
            Spacer(Modifier.size(8.dp))
            Text("How TrAIn's AI works")
        }
        OutlinedButton(onClick = onSwitchUser, modifier = Modifier.fillMaxWidth().height(52.dp)) {
            Icon(Icons.AutoMirrored.Filled.Logout, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.size(8.dp))
            Text(
                when {
                    signedIn == null -> "Switch user"
                    signedIn.isDemo -> "Leave demo mode"
                    else -> "Sign out"
                }
            )
        }
    }
}
