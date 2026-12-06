package es.ull.train.ui.navigation

import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Chat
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
import es.ull.train.data.TrainRepository
import es.ull.train.ui.chat.ChatScreen
import es.ull.train.ui.log.LogScreen
import es.ull.train.ui.progress.ProgressScreen
import es.ull.train.ui.today.TodayScreen

/** Pestañas de la barra inferior (CLAUDE.md: Hoy, Registrar, Progreso, Chat). */
enum class Tab(val route: String, val label: String, val icon: ImageVector) {
    TODAY("hoy", "Hoy", Icons.Filled.Today),
    LOG("registrar", "Registrar", Icons.Filled.EditNote),
    PROGRESS("progreso", "Progreso", Icons.Filled.ShowChart),
    CHAT("chat", "Chat", Icons.AutoMirrored.Filled.Chat),
}

@Composable
fun TrainApp(repository: TrainRepository) {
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
                        onClick = {
                            navController.navigate(tab.route) {
                                popUpTo(navController.graph.findStartDestination().id) { saveState = true }
                                launchSingleTop = true
                                restoreState = true
                            }
                        },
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
        NavHost(
            navController = navController,
            startDestination = Tab.TODAY.route,
            modifier = Modifier.padding(padding),
        ) {
            composable(Tab.TODAY.route) { TodayScreen(repository) }
            composable(Tab.LOG.route) { LogScreen(repository) }
            composable(Tab.PROGRESS.route) { ProgressScreen(repository) }
            composable(Tab.CHAT.route) { ChatScreen(repository) }
        }
    }
}
