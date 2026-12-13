package es.ull.train.ui.navigation

import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AutoAwesome
import es.ull.train.ui.ai.AiScreen
import androidx.compose.material.icons.filled.EditNote
import androidx.compose.material.icons.filled.ShowChart
import androidx.compose.material.icons.filled.Today
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.ui.unit.dp
import es.ull.train.ui.theme.TrainColors
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.navigation.NavDestination.Companion.hierarchy
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavHostController
import es.ull.train.data.TrainRepository
import es.ull.train.data.UserSession
import es.ull.train.data.UsersRepository
import es.ull.train.ui.common.LocalProfileAction
import es.ull.train.ui.common.ProfileAction
import es.ull.train.ui.profile.ProfileSheet
import es.ull.train.ui.auth.AuthScreen
import androidx.compose.runtime.rememberCoroutineScope
import es.ull.train.data.AuthRepository
import es.ull.train.data.SignedInUser
import kotlinx.coroutines.launch
import es.ull.train.ui.chat.ChatScreen
import es.ull.train.ui.log.LogScreen
import es.ull.train.ui.progress.ProgressScreen
import es.ull.train.ui.routine.RoutineScreen
import es.ull.train.ui.today.TodayScreen

/** Pestañas de la barra inferior (CLAUDE.md: Hoy, Registrar, Progreso, Chat). */
enum class Tab(val route: String, val label: String, val icon: ImageVector) {
    TODAY("hoy", "Today", Icons.Filled.Today),
    LOG("registrar", "Log", Icons.Filled.EditNote),
    PROGRESS("progreso", "Progress", Icons.Filled.ShowChart),
    CHAT("chat", "AI Coach", Icons.Filled.AutoAwesome),
}

/**
 * Raíz de la app: sin usuario elegido, la pantalla de elegir o crear usuario; con usuario, las
 * cuatro pestañas. Todo lo que cuelga de un usuario se crea de nuevo al cambiar de usuario.
 */
@Composable
fun TrainRoot(
    session: UserSession,
    auth: AuthRepository,
    users: UsersRepository,
    repositoryFor: (Long) -> TrainRepository,
) {
    val current by session.current.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()
    Box(Modifier.fillMaxSize().background(TrainColors.background)) {
        when (val user = current) {
            null -> AuthScreen(auth, users, onDemo = session::signIn)
            else -> key(user.userId) {
                TrainApp(repositoryFor(user.userId), user, onSwitchUser = { scope.launch { auth.signOut() } })
            }
        }
    }
}

@Composable
fun TrainApp(repository: TrainRepository, user: SignedInUser? = null, onSwitchUser: () -> Unit = {}) {
    var showProfile by rememberSaveable { mutableStateOf(false) }
    // Pregunta para el agente que llega desde Hoy (porqué del plan o de una carga).
    var pendingQuestion by rememberSaveable { mutableStateOf<String?>(null) }
    val navController = rememberNavController()
    val backStack by navController.currentBackStackEntryAsState()
    val current = backStack?.destination

    Scaffold(
        containerColor = TrainColors.background,
        bottomBar = {
            NavigationBar(containerColor = TrainColors.surface, tonalElevation = 0.dp) {
                Tab.entries.forEach { tab ->
                    NavigationBarItem(
                        selected = current?.hierarchy?.any { it.route == tab.route } == true,
                        onClick = { navController.goTo(tab) },
                        icon = { Icon(tab.icon, contentDescription = null) },
                        label = { Text(tab.label) },
                        colors = NavigationBarItemDefaults.colors(
                            selectedIconColor = TrainColors.onLime,
                            indicatorColor = TrainColors.lime,
                            selectedTextColor = TrainColors.text,
                            unselectedIconColor = TrainColors.textMuted,
                            unselectedTextColor = TrainColors.textMuted,
                        ),
                    )
                }
            }
        },
    ) { padding ->
        CompositionLocalProvider(LocalProfileAction provides ProfileAction(repository.userId) { showProfile = true }) {
            NavHost(
                navController = navController,
                startDestination = Tab.TODAY.route,
                modifier = Modifier.padding(padding),
            ) {
                composable(Tab.TODAY.route) {
                    TodayScreen(
                        repository,
                        onStartWorkout = { navController.goTo(Tab.LOG) },
                        onAskCoach = { q ->
                            pendingQuestion = q
                            navController.goTo(Tab.CHAT)
                        },
                        onOpenAi = { navController.navigate(AI_ROUTE) { launchSingleTop = true } },
                    )
                }
                composable(Tab.LOG.route) { LogScreen(repository, onEditRoutine = { navController.navigate(ROUTINE_ROUTE) }) }
                composable(Tab.PROGRESS.route) { ProgressScreen(repository) }
                composable(Tab.CHAT.route) {
                    ChatScreen(
                        repository,
                        pendingQuestion = pendingQuestion,
                        onPendingConsumed = { pendingQuestion = null },
                        onOpenAi = { navController.navigate(AI_ROUTE) { launchSingleTop = true } },
                    )
                }
                composable(AI_ROUTE) {
                    AiScreen(repository, onBack = { navController.popBackStack() }, onOpenChat = { navController.goTo(Tab.CHAT) })
                }
                composable(ROUTINE_ROUTE) { RoutineScreen(repository, onBack = { navController.popBackStack() }) }
            }
        }
    }
    if (showProfile) {
        ProfileSheet(
            repository,
            user,
            onSwitchUser = {
                showProfile = false
                onSwitchUser()
            },
            onDismiss = { showProfile = false },
            onEditRoutine = {
                showProfile = false
                navController.navigate(ROUTINE_ROUTE) { launchSingleTop = true }
            },
            onOpenAi = {
                showProfile = false
                navController.navigate(AI_ROUTE) { launchSingleTop = true }
            },
        )
    }
}

/** Editor de la rutina (T26): se abre desde Registrar o desde el perfil. */
const val ROUTINE_ROUTE = "rutina"

/** Cómo funciona la IA: se abre desde Hoy, el chat y el perfil. */
const val AI_ROUTE = "ia"

private fun NavHostController.goTo(tab: Tab) = navigate(tab.route) {
    popUpTo(graph.findStartDestination().id) { saveState = true }
    launchSingleTop = true
    restoreState = true
}
