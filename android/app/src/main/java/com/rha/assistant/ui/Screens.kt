package com.rha.assistant.ui

import android.content.Intent
import android.net.Uri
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
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Chat
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Storage
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.rha.assistant.data.Evidence
import com.rha.assistant.data.SseParser

private enum class Tab(val label: String) { Chat("Ask"), Commits("Commits"), Kb("Index"), Settings("Settings") }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AppRoot(vm: AppViewModel) {
    val state by vm.state.collectAsStateWithLifecycle()
    when (state.loggedIn) {
        null -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
        false -> LoginScreen(state, vm)
        true -> {
            var tab by rememberSaveable { mutableStateOf(Tab.Chat) }
            Scaffold(
                topBar = { TopAppBar(title = { Text("Repository History Assistant") }) },
                bottomBar = {
                    NavigationBar {
                        Tab.entries.forEach { t ->
                            NavigationBarItem(
                                selected = tab == t, onClick = { tab = t }, label = { Text(t.label) },
                                icon = {
                                    Icon(
                                        when (t) {
                                            Tab.Chat -> Icons.Filled.Chat; Tab.Commits -> Icons.Filled.History
                                            Tab.Kb -> Icons.Filled.Storage; Tab.Settings -> Icons.Filled.Settings
                                        }, contentDescription = t.label,
                                    )
                                },
                            )
                        }
                    }
                },
            ) { padding ->
                Box(Modifier.padding(padding).fillMaxSize()) {
                    when (tab) {
                        Tab.Chat -> ChatScreen(state, vm)
                        Tab.Commits -> CommitsScreen(state, vm)
                        Tab.Kb -> KbScreen(state, vm)
                        Tab.Settings -> SettingsScreen(state, vm, showLogout = true)
                    }
                }
            }
        }
    }
}

@Composable
fun LoginScreen(state: UiState, vm: AppViewModel) {
    var user by rememberSaveable { mutableStateOf("") }
    var pass by rememberSaveable { mutableStateOf("") }
    var showServer by rememberSaveable { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().padding(24.dp).imePadding(), verticalArrangement = Arrangement.Center) {
        Text("Repository History Assistant", style = MaterialTheme.typography.headlineSmall)
        Text("Evidence-based answers about code and its history", style = MaterialTheme.typography.bodyMedium)
        Spacer(Modifier.height(24.dp))
        OutlinedTextField(user, { user = it }, label = { Text("Username") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(
            pass, { pass = it }, label = { Text("Password") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
            visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
        )
        state.error?.let { Text(it, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(top = 8.dp)) }
        Row(Modifier.padding(top = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { vm.login(user, pass) }, enabled = !state.busy) { Text("Sign in") }
            OutlinedButton(onClick = { vm.register(user, pass) }, enabled = !state.busy) { Text("Create account") }
        }
        TextButton(onClick = { showServer = !showServer }) { Text("Server: ${state.baseUrl}") }
        if (showServer) SettingsScreen(state, vm, showLogout = false)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatScreen(state: UiState, vm: AppViewModel) {
    var input by rememberSaveable { mutableStateOf("") }
    var selected by remember { mutableStateOf<Evidence?>(null) }
    val listState = rememberLazyListState()
    LaunchedEffect(state.messages.size, state.messages.lastOrNull()?.text?.length) {
        if (state.messages.isNotEmpty()) listState.animateScrollToItem(state.messages.lastIndex)
    }
    Column(Modifier.fillMaxSize().imePadding()) {
        LazyColumn(Modifier.weight(1f).padding(horizontal = 12.dp), state = listState, verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (state.messages.isEmpty()) item {
                Text(
                    "Ask why code changed, what caused a bug, or how something works. Tap a citation like E1 to see its source.",
                    style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(top = 16.dp),
                )
            }
            items(state.messages) { msg -> MessageBubble(msg, onCite = { id -> selected = msg.evidence.firstOrNull { it.id == id } }, onFeedback = vm::feedback) }
        }
        Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(input, { input = it }, placeholder = { Text("Why was … changed?") }, modifier = Modifier.weight(1f), maxLines = 4)
            IconButton(onClick = { vm.ask(input.trim()); input = "" }, enabled = !state.busy && input.isNotBlank()) {
                Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Ask")
            }
        }
    }
    selected?.let { ev -> ModalBottomSheet(onDismissRequest = { selected = null }) { EvidenceDetail(ev) } }
}

@Composable
private fun MessageBubble(msg: ChatMessage, onCite: (String) -> Unit, onFeedback: (Int, Int) -> Unit) {
    val mine = msg.role == "user"
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start) {
        Card(
            colors = CardDefaults.cardColors(
                containerColor = if (mine) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.surfaceVariant,
            ),
            modifier = Modifier.widthIn(max = 340.dp),
        ) {
            Column(Modifier.padding(12.dp)) {
                msg.status?.let { Text(it, style = MaterialTheme.typography.labelMedium) }
                if (mine) Text(msg.text) else CitedText(msg.text, msg.error, onCite)
                if (!mine && msg.status == null && !msg.error) {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                        msg.intent?.let { AssistChip(onClick = {}, label = { Text(it) }) }
                        msg.citationsValid?.let { AssistChip(onClick = {}, label = { Text(if (it) "verified" else "check citations") }) }
                        if (msg.cacheHit) AssistChip(onClick = {}, label = { Text("cached") })
                    }
                    msg.totalMs?.let {
                        Text("first token ${msg.ttftMs?.toInt() ?: 0} ms · total ${it.toInt()} ms · ${msg.evidence.size} sources",
                            style = MaterialTheme.typography.labelSmall)
                    }
                    msg.queryId?.let { id ->
                        Row {
                            TextButton(onClick = { onFeedback(id, 1) }) { Text("👍") }
                            TextButton(onClick = { onFeedback(id, -1) }) { Text("👎") }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun CitedText(text: String, error: Boolean, onCite: (String) -> Unit) {
    val segments = SseParser.segments(text)
    Column {
        Text(
            buildAnnotatedString {
                segments.forEach { (isCite, value) ->
                    if (isCite) withStyle(SpanStyle(fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)) { append("[$value]") }
                    else append(value)
                }
            },
            color = if (error) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface,
        )
        val cites = segments.filter { it.first }.map { it.second }.distinct()
        if (cites.isNotEmpty()) Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            cites.forEach { id -> AssistChip(onClick = { onCite(id) }, label = { Text(id) }) }
        }
    }
}

@Composable
private fun EvidenceDetail(ev: Evidence) {
    val context = LocalContext.current
    Column(Modifier.padding(16.dp)) {
        Text("${ev.id} · ${ev.sourceType}", style = MaterialTheme.typography.titleMedium)
        Text(ev.label, style = MaterialTheme.typography.bodyMedium)
        listOfNotNull(ev.author, ev.date?.take(10)).takeIf { it.isNotEmpty() }?.let { Text(it.joinToString(" · ")) }
        ev.message?.let { Text(it, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(top = 4.dp)) }
        Text(ev.text.take(1500), fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(vertical = 8.dp))
        ev.url?.let { url ->
            Button(onClick = { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }) { Text("Open on GitHub") }
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
fun CommitsScreen(state: UiState, vm: AppViewModel) {
    var filter by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(Unit) { vm.loadCommits() }
    Column(Modifier.fillMaxSize().padding(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(filter, { filter = it }, label = { Text("Filter by file") }, singleLine = true, modifier = Modifier.weight(1f))
            TextButton(onClick = { vm.loadCommits(filter) }) { Text("Load") }
        }
        state.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        LazyColumn {
            items(state.commits) { c ->
                Column(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
                    Text(c.message ?: "", fontWeight = FontWeight.SemiBold)
                    Text("${c.shortSha} · ${c.author ?: ""} · ${c.date?.take(10) ?: ""}", style = MaterialTheme.typography.labelMedium)
                    if (c.files.isNotEmpty()) Text(c.files.take(3).joinToString(", "), style = MaterialTheme.typography.bodySmall)
                }
                HorizontalDivider()
            }
        }
    }
}

@Composable
fun KbScreen(state: UiState, vm: AppViewModel) {
    LaunchedEffect(Unit) { vm.loadKb() }
    val kb = state.kb
    Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(kb?.repository ?: "Knowledge base", style = MaterialTheme.typography.titleLarge)
        Text("Branch: ${kb?.branch ?: "–"} · cache: ${kb?.cacheBackend ?: "–"}")
        Text("Last indexed: ${kb?.state?.lastIndexedSha?.take(10) ?: "not indexed"}  ${kb?.state?.lastIndexedAt ?: ""}")
        Text("Chunks: ${kb?.state?.chunkCount ?: 0}")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = vm::reindex) { Text("Update now") }
            OutlinedButton(onClick = vm::loadKb) { Text("Refresh") }
        }
        Text("Recent jobs", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 8.dp))
        LazyColumn {
            items(kb?.jobs.orEmpty()) { j ->
                Text("#${j.id} ${j.kind} · ${j.trigger} · ${j.status}${j.error?.let { " · $it" } ?: ""}", modifier = Modifier.padding(vertical = 4.dp))
            }
        }
        state.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
    }
}

@Composable
fun SettingsScreen(state: UiState, vm: AppViewModel, showLogout: Boolean) {
    var url by rememberSaveable(state.baseUrl) { mutableStateOf(state.baseUrl) }
    Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedTextField(url, { url = it }, label = { Text("Server URL") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        Text("Emulator → your PC: http://10.0.2.2:8000/ · Live server: https://your-domain/", style = MaterialTheme.typography.bodySmall)
        Button(onClick = { vm.setBaseUrl(url) }) { Text("Save") }
        if (showLogout) OutlinedButton(onClick = vm::logout) { Text("Log out") }
    }
}
