package com.amo.passenger

import android.content.Intent
import android.util.Log
import android.widget.Button
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import com.amo.passenger.application.AmoUiState
import com.amo.passenger.application.AmoViewModel
import com.amo.passenger.application.Screen
import com.amo.passenger.data.AmoApi
import com.amo.passenger.data.AppSettings
import com.amo.passenger.data.MapPoint
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.RideRequest
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Stop
import com.amo.passenger.ui.AmoShell
import com.amo.passenger.ui.AmoWidgets
import java.time.Instant
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first

internal val liveBuild = BuildConfig.DEBUG && BuildConfig.APPLICATION_ID == "com.amo.passenger.demo"

/** Only the simulator package emits synthetic coordinates after the vehicle icon is drawn. */
internal fun reportDemoMarker(ride: Ride, point: MapPoint) {
    if (liveBuild) {
        Log.i("AMoDemo", "Map ${ride.id} · ${ride.vehicleNo} · ${point.x},${point.y} m")
    }
}

/** Only the isolated demo package can use the launcher's emulator loopback tunnel. */
internal fun passengerModel(intent: Intent): ViewModelProvider.Factory = viewModelFactory {
    initializer {
        val endpoint = if (liveBuild) {
            val port = intent.getIntExtra("demoPort", 0).takeIf { it in 1024..65535 } ?: 1
            "http://127.0.0.1:$port"
        } else {
            BuildConfig.API_BASE_URL
        }
        AmoViewModel(AmoApi(endpoint), Instant::now)
    }
}

/** Bind a visible auto-booking switch only in the separate demo installation. */
internal fun setupDemo(
    model: AmoViewModel,
    settings: AppSettings,
    shell: AmoShell,
    widgets: AmoWidgets
): LiveDemo? {
    if (!liveBuild) return null
    settings.tutorialEnabled = false
    shell.root.keepScreenOn = true
    val button = widgets.button(widgets.string(R.string.demo_auto), primary = true) {}
    val demo = LiveDemo(model, button)
    button.setOnClickListener { demo.setAutomatic(!demo.automatic) }
    shell.root.addView(button, 1)
    return demo
}

/** Uses the same sign-in, booking and trip feed as manual interaction. */
internal class LiveDemo(private val model: AmoViewModel, private val button: Button) {
    var automatic = true
        private set

    fun setAutomatic(enabled: Boolean) {
        automatic = enabled
        button.setText(if (automatic) R.string.demo_auto else R.string.demo_manual)
    }

    suspend fun play() {
        if (model.state.value.session == null) {
            model.signIn("passenger1@example.test", "integration test only")
        }
        var previous = ""
        while (true) {
            val state = model.state.first { !it.busy }
            val ride = state.latestRide
            if (ride != null) {
                val message = "Ride ${ride.id} · ${ride.serviceType} · ${ride.phase} · " +
                    "${ride.servicePhase ?: ride.phase} · ${ride.vehicleNo.orEmpty()}"
                if (message != previous) Log.i("AMoDemo", message)
                previous = message
            }
            val request = state.nextDemoRide(automatic)
            if (request != null) {
                if (ride != null) delay(5_000)
                if (automatic && model.state.value == state) {
                    model.requestRide(request)
                }
            }
            delay(500)
        }
    }
}

/** Rotate services only after confirmed completion. Never book while inspecting history. */
internal fun AmoUiState.nextDemoRide(automatic: Boolean): RideRequest? {
    if (!automatic || busy || session == null || issue != null || screen != Screen.HOME) return null
    if (detailsFor != null && detailsFor == selectedRideId) return null
    val latest = trips.firstOrNull()
    if (latest != null) {
        if (latest.phase != RidePhase.COMPLETE || trips.any { it.phase.isOpen }) return null
        if (selectedRideId != null && selectedRideId != latest.id) return null
    }
    return when (latest?.serviceType) {
        null, ServiceType.CARGO -> RideRequest(Stop.S1, Stop.S2)
        ServiceType.ONE_WAY -> RideRequest(Stop.S2, null, ServiceType.RENT, 60)
        ServiceType.RENT -> RideRequest(Stop.S1, Stop.S2, ServiceType.CARGO)
    }
}
