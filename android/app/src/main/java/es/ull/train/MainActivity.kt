package es.ull.train

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import es.ull.train.ui.navigation.TrainApp
import es.ull.train.ui.theme.TrainTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val repository = (application as TrainApplication).repository
        setContent {
            TrainTheme {
                TrainApp(repository)
            }
        }
    }
}
