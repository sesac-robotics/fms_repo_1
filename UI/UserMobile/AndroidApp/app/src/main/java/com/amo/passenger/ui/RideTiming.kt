package com.amo.passenger.ui

import android.view.View
import android.widget.TextView
import androidx.core.view.doOnAttach
import androidx.core.view.doOnDetach
import com.amo.passenger.R
import com.amo.passenger.domain.Arrival
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.arrival
import com.amo.passenger.domain.assignedPosition
import com.amo.passenger.domain.destinationDistance
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Updates in place so the current map and the user's scroll position survive each tick. */
internal class RideTiming(
    private val widgets: AmoWidgets,
    private val headline: TextView,
    private val expanded: Boolean
) {
    val subtitle = widgets.text("", 14, widgets.palette.muted)
    private var next: Runnable? = null

    init {
        headline.doOnAttach { view -> view.doOnDetach { clearTimer() } }
    }

    private fun clearTimer() {
        next?.let { headline.removeCallbacks(it) }
        next = null
    }

    /** Expire the clock with its sample even when the next HTTP poll is delayed. */
    fun update(ride: Ride, online: Boolean): Unit = with(widgets) {
        clearTimer()
        val now = Instant.now()
        val report = ride.assignedPosition(online, now)
        val arrival = ride.arrival(online, now)
        val status = string(ride.statusLabel())
        headline.text = arrival?.let { arrivalText(it) } ?: status
        headline.textSize = if (arrival == null) 17f else 21f
        headline.accessibilityLiveRegion = if (arrival == null) {
            View.ACCESSIBILITY_LIVE_REGION_POLITE
        } else {
            View.ACCESSIBILITY_LIVE_REGION_NONE
        }
        headline.contentDescription = if (arrival == null) status else "$status · ${headline.text}"
        val details = mutableListOf<String>()
        if (arrival != null) {
            val pattern = if (arrival.secondsLeft < 60) "HH:mm:ss" else "HH:mm"
            val local = DateTimeFormatter.ofPattern(pattern).withZone(ZoneId.systemDefault())
            details.add(string(R.string.arrival_clock, local.format(arrival.at)))
        }
        if (online && ride.serviceType == ServiceType.RENT) {
            ride.rentalRemainingS?.let { details.add(string(R.string.rent_remaining, it)) }
        } else if (report != null && (expanded || arrival == null)) {
            ride.destinationDistance()?.let {
                details.add(
                    "${string(R.string.remaining_distance)} · ${string(R.string.distance_m, it)}"
                )
            }
        }
        subtitle.text = details.joinToString("   ·   ")
        subtitle.visibility = if (details.isEmpty()) View.GONE else View.VISIBLE
        if (report != null && (arrival != null || ride.destinationDistance() != null)) {
            val delay = minOf(1_000L, report.remainingMs(now))
            next = Runnable { update(ride, online) }.also { headline.postDelayed(it, delay) }
        }
    }

    private fun arrivalText(arrival: Arrival): String = with(widgets) {
        val seconds = arrival.secondsLeft
        val name = string(arrival.stop.label())
        when {
            seconds <= 2 -> string(R.string.arrival_soon, name)
            seconds < 60 -> string(R.string.arrival_seconds, name, seconds)
            else -> string(R.string.arrival_minutes, name, (seconds - 1) / 60 + 1)
        }
    }
}
