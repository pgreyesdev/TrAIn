package es.ull.train

import android.app.Application
import es.ull.train.data.ApiClient
import es.ull.train.data.TrainRepository

class TrainApplication : Application() {
    val repository: TrainRepository by lazy {
        TrainRepository(
            api = ApiClient.create(BuildConfig.API_BASE_URL, debug = BuildConfig.DEBUG),
            userId = BuildConfig.DEMO_USER_ID,
        )
    }
}
