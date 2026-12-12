package es.ull.train.ui.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import es.ull.train.ui.theme.TrainColors
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.material.icons.automirrored.filled.MenuBook
import androidx.compose.material.icons.filled.FitnessCenter
import androidx.compose.material.icons.filled.HealthAndSafety
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Insights
import androidx.compose.ui.graphics.vector.ImageVector
import es.ull.train.ui.ai.knowledgeTitle
import es.ull.train.ui.common.AiChip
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
import es.ull.train.ui.common.Disclaimer
import es.ull.train.ui.common.Pill
import androidx.compose.ui.text.style.TextAlign
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** Lo que ha usado el agente para una respuesta: herramientas, documentos y regla de seguridad. */
data class ReplyInfo(
    val tools: List<String> = emptyList(),
    val sources: List<String> = emptyList(),
    val safety: String = "none",
)

data class ChatUiState(
    val messages: List<ChatMessage> = emptyList(),
    /** Por índice de mensaje del asistente en [messages]. */
    val info: Map<Int, ReplyInfo> = emptyMap(),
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
                                info = it.info + (it.messages.size to ReplyInfo(r.toolsUsed, r.sources, r.safety)),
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

private val SUGGESTIONS = listOf(
    "Why do you recommend that load?",
    "Should I rest today?",
    "How is my squat going?",
    "How much water should I drink when training?",
)

@Composable
fun ChatScreen(
    repository: TrainRepository,
    pendingQuestion: String? = null,
    onPendingConsumed: () -> Unit = {},
    onOpenAi: () -> Unit = {},
) {
    val vm: ChatViewModel = viewModel(factory = factory { ChatViewModel(repository) })
    val state by vm.state.collectAsStateWithLifecycle()
    var input by rememberSaveable { mutableStateOf("") }
    // Pregunta que llega desde Hoy ("Ask the AI Coach why"): se envía una vez.
    LaunchedEffect(pendingQuestion) {
        if (pendingQuestion != null) {
            vm.send(pendingQuestion)
            onPendingConsumed()
        }
    }
    ChatContent(state, input, onInput = { input = it }, onSend = { text -> vm.send(text); input = "" }, onOpenAi = onOpenAi)
}

@Composable
fun ChatContent(
    state: ChatUiState,
    input: String,
    onInput: (String) -> Unit,
    onSend: (String) -> Unit,
    onOpenAi: () -> Unit = {},
) {
    val listState = rememberLazyListState()
    LaunchedEffect(state.messages.size, state.sending) {
        val count = listState.layoutInfo.totalItemsCount
        if (state.messages.isNotEmpty() && count > 0) listState.animateScrollToItem(count - 1)
    }

    Column(Modifier.fillMaxSize().imePadding()) {
        Row(
            Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 16.dp, bottom = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                Modifier.size(44.dp).clip(CircleShape).background(TrainColors.lime),
                contentAlignment = Alignment.Center,
            ) {
                Icon(Icons.Filled.AutoAwesome, contentDescription = null, tint = TrainColors.onLime)
            }
            Spacer(Modifier.size(12.dp))
            Column(Modifier.weight(1f)) {
                Text("AI Coach", style = MaterialTheme.typography.titleLarge)
                Text(
                    "Language model + your data + knowledge base",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Column(horizontalAlignment = Alignment.End) {
                LimitPill(state.messagesLeft)
                Text(
                    "How it works",
                    style = MaterialTheme.typography.labelMedium,
                    color = TrainColors.ai,
                    modifier = Modifier.padding(top = 6.dp).clip(CircleShape).clickable(onClick = onOpenAi).padding(horizontal = 6.dp, vertical = 2.dp),
                )
            }
        }
        LazyColumn(
            state = listState,
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (state.messages.isEmpty()) {
                item {
                    Column(Modifier.padding(top = 24.dp, start = 4.dp, end = 4.dp)) {
                        Text("How can I help?", style = MaterialTheme.typography.headlineSmall)
                        Text(
                            "Ask me about your training or why I recommend something. There is a limited number of messages per day.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(top = 6.dp, bottom = 12.dp),
                        )
                        Capabilities()
                        Disclaimer(
                            "My answers are general guidance: I don't diagnose or give medical advice. For pain or injury, see a professional.",
                            Modifier.padding(bottom = 16.dp),
                        )
                        Text(
                            "TRY ASKING",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(bottom = 8.dp),
                        )
                        SUGGESTIONS.forEach { s ->
                            Text(
                                s,
                                style = MaterialTheme.typography.bodyMedium,
                                modifier = Modifier
                                    .padding(bottom = 8.dp)
                                    .clip(RoundedCornerShape(14.dp))
                                    .background(TrainColors.surface)
                                    .border(1.dp, TrainColors.outline.copy(alpha = 0.6f), RoundedCornerShape(14.dp))
                                    .clickable(enabled = !state.sending && state.messagesLeft != 0) { onSend(s) }
                                    .padding(horizontal = 14.dp, vertical = 12.dp),
                            )
                        }
                    }
                }
            }
            itemsIndexed(state.messages) { i, m -> Bubble(m, state.info[i]) }
            if (state.sending) item { TypingBubble() }
        }
        state.notice?.let {
            Text(
                it,
                color = TrainColors.light,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = 20.dp, vertical = 4.dp),
            )
        }
        val blocked = state.messagesLeft == 0
        if (state.messages.isNotEmpty()) {
            Text(
                "General guidance · not a substitute for a professional",
                style = MaterialTheme.typography.labelSmall,
                color = TrainColors.textMuted,
                textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
            )
        }
        Row(
            Modifier.fillMaxWidth().padding(start = 16.dp, end = 12.dp, top = 6.dp, bottom = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextField(
                enabled = !blocked,
                value = input,
                onValueChange = onInput,
                modifier = Modifier.weight(1f),
                placeholder = { Text(if (blocked) "You have used today's messages. Come back tomorrow." else "Type your question…") },
                maxLines = 4,
                shape = RoundedCornerShape(26.dp),
                colors = TextFieldDefaults.colors(
                    focusedContainerColor = TrainColors.surfaceHigh,
                    unfocusedContainerColor = TrainColors.surfaceHigh,
                    disabledContainerColor = TrainColors.surface,
                    focusedIndicatorColor = Color.Transparent,
                    unfocusedIndicatorColor = Color.Transparent,
                    disabledIndicatorColor = Color.Transparent,
                ),
            )
            Spacer(Modifier.size(8.dp))
            val enabled = input.isNotBlank() && !state.sending && !blocked
            FilledIconButton(
                onClick = { onSend(input) },
                enabled = enabled,
                modifier = Modifier.size(52.dp),
                colors = IconButtonDefaults.filledIconButtonColors(
                    containerColor = TrainColors.lime,
                    contentColor = TrainColors.onLime,
                    disabledContainerColor = TrainColors.surfaceHigh,
                    disabledContentColor = TrainColors.textMuted,
                ),
            ) { Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Send") }
        }
    }
}

/** Mensajes que quedan hoy (MAX_MESSAGES_PER_DAY en el backend); se sabe tras el primer mensaje. */
@Composable
private fun LimitPill(left: Int?) {
    val (text, color) = when {
        left == null -> "Daily limit" to TrainColors.textMuted
        left == 0 -> "No messages left today" to TrainColors.rest
        left <= 5 -> "$left left today" to TrainColors.light
        else -> "$left left today" to TrainColors.train
    }
    Pill(text, color)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Bubble(message: ChatMessage, info: ReplyInfo? = null) {
    val mine = message.role == ChatRole.USER
    val shape = if (mine) RoundedCornerShape(20.dp, 20.dp, 6.dp, 20.dp) else RoundedCornerShape(20.dp, 20.dp, 20.dp, 6.dp)
    Column(Modifier.fillMaxWidth(), horizontalAlignment = if (mine) Alignment.End else Alignment.Start) {
        if (!mine) {
            Row(Modifier.padding(start = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.AutoAwesome, contentDescription = null, tint = TrainColors.ai, modifier = Modifier.size(13.dp))
                Spacer(Modifier.size(4.dp))
                Text("AI Coach", style = MaterialTheme.typography.labelMedium, color = TrainColors.ai)
            }
        }
        Text(
            message.content,
            style = MaterialTheme.typography.bodyMedium,
            color = if (mine) TrainColors.onLime else TrainColors.text,
            modifier = Modifier
                .widthIn(max = 300.dp)
                .clip(shape)
                .background(if (mine) TrainColors.lime else TrainColors.surfaceHigh)
                .then(if (mine) Modifier else Modifier.border(1.dp, TrainColors.ai.copy(alpha = 0.25f), shape))
                .padding(horizontal = 14.dp, vertical = 10.dp),
        )
        if (info != null) ReplyDetails(info)
    }
}

private fun toolLabel(name: String): Pair<ImageVector, String> = when (name) {
    "get_recommendation" -> Icons.Filled.Insights to "Checked today's recommendation"
    "get_history" -> Icons.Filled.History to "Read your workout history"
    "get_progress" -> Icons.Filled.FitnessCenter to "Looked at your progress"
    else -> Icons.Filled.AutoAwesome to name
}

/** Debajo de cada respuesta: qué datos consultó el agente, qué documentos y qué regla de seguridad. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ReplyDetails(info: ReplyInfo) {
    val docs = info.sources.map(::knowledgeTitle).distinct()
    val referral = info.safety in setOf("pain", "medical", "emergency", "self_harm")
    if (info.tools.isEmpty() && docs.isEmpty() && !referral) return
    FlowRow(
        Modifier.widthIn(max = 320.dp).padding(top = 6.dp, start = 2.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        if (referral) {
            AiChip(Icons.Filled.HealthAndSafety, "Safety rule: referred to a professional", color = TrainColors.rest)
        }
        info.tools.forEach { val (icon, label) = toolLabel(it); AiChip(icon, label) }
        docs.forEach { AiChip(Icons.AutoMirrored.Filled.MenuBook, it, color = TrainColors.info) }
    }
}

/** Qué sabe hacer el agente, en la pantalla vacía del chat. */
@Composable
private fun Capabilities() {
    Column(
        Modifier
            .fillMaxWidth()
            .padding(bottom = 12.dp)
            .clip(RoundedCornerShape(16.dp))
            .background(TrainColors.ai.copy(alpha = 0.07f))
            .border(1.dp, TrainColors.ai.copy(alpha = 0.25f), RoundedCornerShape(16.dp))
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Capability(Icons.Filled.Insights, "Reads your data", "Calls tools to check your recommendation, history and progress.")
        Capability(Icons.AutoMirrored.Filled.MenuBook, "Backed by a knowledge base", "Progression, rest, technique, hydration and injuries.")
        Capability(Icons.Filled.HealthAndSafety, "Safety first", "No diagnoses; for pain it refers you to a professional.")
    }
}

@Composable
private fun Capability(icon: ImageVector, title: String, text: String) {
    Row(verticalAlignment = Alignment.Top) {
        Icon(icon, contentDescription = null, tint = TrainColors.ai, modifier = Modifier.size(20.dp))
        Column(Modifier.padding(start = 12.dp)) {
            Text(title, style = MaterialTheme.typography.titleSmall)
            Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun TypingBubble() {
    Row(
        Modifier
            .clip(RoundedCornerShape(20.dp, 20.dp, 20.dp, 6.dp))
            .background(TrainColors.surfaceHigh)
            .padding(horizontal = 16.dp, vertical = 14.dp),
        horizontalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        repeat(3) { Box(Modifier.size(7.dp).clip(CircleShape).background(TrainColors.textMuted)) }
    }
}
