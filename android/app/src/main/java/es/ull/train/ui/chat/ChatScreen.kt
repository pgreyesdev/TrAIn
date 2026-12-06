package es.ull.train.ui.chat

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import es.ull.train.data.ChatMessage
import es.ull.train.data.ChatRole
import es.ull.train.data.ChatStatus
import es.ull.train.data.TrainRepository
import es.ull.train.ui.common.factory
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ChatUiState(
    val messages: List<ChatMessage> = emptyList(),
    val sending: Boolean = false,
    val notice: String? = null,
    val messagesLeft: Int? = null,
)

class ChatViewModel(private val repository: TrainRepository) : ViewModel() {
    private val _state = MutableStateFlow(ChatUiState())
    val state: StateFlow<ChatUiState> = _state.asStateFlow()

    fun send(text: String) {
        val message = text.trim().take(2000)
        if (message.isEmpty() || _state.value.sending) return
        // Solo se envían como historial los turnos que el agente respondió bien.
        val history = _state.value.messages
        _state.update {
            it.copy(messages = it.messages + ChatMessage(ChatRole.USER, message), sending = true, notice = null)
        }
        viewModelScope.launch {
            repository.chat(message, history)
                .onSuccess { r ->
                    _state.update {
                        if (r.status == ChatStatus.OK) {
                            it.copy(
                                messages = it.messages + ChatMessage(ChatRole.ASSISTANT, r.reply),
                                sending = false,
                                messagesLeft = r.messagesLeftToday,
                            )
                        } else {
                            // Sin clave, límite diario o error: el backend da un texto para mostrar.
                            it.copy(
                                messages = it.messages.dropLast(1),
                                sending = false,
                                notice = r.reply,
                                messagesLeft = r.messagesLeftToday,
                            )
                        }
                    }
                }
                .onFailure { e ->
                    _state.update {
                        it.copy(messages = it.messages.dropLast(1), sending = false, notice = e.message)
                    }
                }
        }
    }
}

@Composable
fun ChatScreen(repository: TrainRepository) {
    val vm: ChatViewModel = viewModel(factory = factory { ChatViewModel(repository) })
    val state by vm.state.collectAsStateWithLifecycle()
    var input by rememberSaveable { mutableStateOf("") }
    val listState = rememberLazyListState()

    LaunchedEffect(state.messages.size) {
        if (state.messages.isNotEmpty()) listState.animateScrollToItem(state.messages.lastIndex)
    }

    Column(Modifier.fillMaxSize().imePadding()) {
        LazyColumn(
            state = listState,
            modifier = Modifier.weight(1f).fillMaxWidth().padding(horizontal = 12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (state.messages.isEmpty()) {
                item {
                    Text(
                        "Pregúntame por tu entrenamiento o por qué te recomiendo una carga. " +
                            "Mis respuestas son orientativas y no sustituyen a un profesional.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 16.dp),
                    )
                }
            }
            items(state.messages) { Bubble(it) }
            if (state.sending) {
                item { CircularProgressIndicator(Modifier.padding(8.dp)) }
            }
        }
        state.notice?.let {
            Text(
                it,
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )
        }
        Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = input,
                onValueChange = { input = it },
                modifier = Modifier.weight(1f),
                placeholder = { Text("Escribe tu pregunta") },
                supportingText = state.messagesLeft?.let { left -> { Text("Te quedan $left mensajes hoy") } },
                maxLines = 4,
            )
            IconButton(
                onClick = { vm.send(input); input = "" },
                enabled = input.isNotBlank() && !state.sending,
            ) { Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Enviar") }
        }
    }
}

@Composable
private fun Bubble(message: ChatMessage) {
    val mine = message.role == ChatRole.USER
    Box(Modifier.fillMaxWidth(), contentAlignment = if (mine) Alignment.CenterEnd else Alignment.CenterStart) {
        Card(
            colors = CardDefaults.cardColors(
                containerColor = if (mine) MaterialTheme.colorScheme.primaryContainer
                else MaterialTheme.colorScheme.surfaceContainerHigh,
            ),
            modifier = Modifier.widthIn(max = 320.dp),
        ) {
            Text(message.content, Modifier.padding(12.dp), style = MaterialTheme.typography.bodyMedium)
        }
    }
}
