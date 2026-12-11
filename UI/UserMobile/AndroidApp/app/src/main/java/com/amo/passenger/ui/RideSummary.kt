package com.amo.passenger.ui

import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams
import android.widget.LinearLayout
import androidx.core.view.isNotEmpty
import com.amo.passenger.R
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.liveBuild
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.time.format.FormatStyle

/** The four visible milestones depend exclusively on the confirmed server phase. */
internal fun RidePhase.progressStep(): Int? = when (this) {
    RidePhase.RECEIVED, RidePhase.WAITING -> 0
    RidePhase.ASSIGNED, RidePhase.PICKUP_CONFIRMED, RidePhase.BOARDED -> 1
    RidePhase.ON_TRIP, RidePhase.STOPPED_WAIT, RidePhase.ARRIVAL_CONFIRMED -> 2
    RidePhase.COMPLETE -> 3
    RidePhase.FAILED, RidePhase.CANCELLED, RidePhase.UNKNOWN -> null
}

/** One compact entry in history or the selected ride with expandable server details. */
internal class RideSummary(private val widgets: AmoWidgets) {
    private var timing: RideTiming? = null

    fun updateTelemetry(ride: Ride, online: Boolean) {
        timing?.update(ride, online)
    }

    fun current(
        ride: Ride,
        map: View,
        expanded: Boolean,
        toggle: () -> Unit,
        refresh: () -> Unit,
        busy: Boolean
    ): LinearLayout = with(widgets) {
        summary(ride, expanded).apply {
            (map.layoutParams as LinearLayout.LayoutParams).topMargin = dp(12)
            addView(map)
            ride.phase.progressStep()?.let { add(progress(it, ride.serviceType), 15) }
            add(
                row().apply {
                    equal(metric(R.string.ride_id, ride.id))
                    equal(metric(R.string.vehicle, ride.vehicleNo ?: "—"))
                },
                14
            )
            if (expanded) add(details(ride), 10)
            val label = if (expanded) R.string.hide_details else R.string.trip_details
            add(
                row().apply {
                    equal(button(string(label), action = toggle))
                    equal(
                        button(string(R.string.refresh), action = refresh).apply {
                            isEnabled = !busy
                        }
                    )
                },
                14
            )
        }
    }

    fun history(ride: Ride, open: View): LinearLayout = with(widgets) {
        summary(ride).apply {
            val line = listOfNotNull("#${ride.id}", ride.vehicleNo, ride.calledAt?.let(::time))
            add(text(line.joinToString(" · "), 14, palette.muted), 8)
            add(open, 12)
        }
    }

    private fun summary(ride: Ride, expanded: Boolean? = null) = with(widgets) {
        card().apply {
            val pickup = string(ride.pickup.label())
            val destination = string(ride.destination.label())
            if (liveBuild || ride.serviceType != ServiceType.ONE_WAY) {
                val duration = ride.rentalDurationS?.let { string(R.string.rent_minutes, it / 60) }
                val title = listOfNotNull(string(ride.serviceType.label()), duration)
                add(text(title.joinToString(" · "), 14, palette.muted, true))
            }
            if (ride.serviceType == ServiceType.RENT && ride.destination == null) {
                add(text("${string(R.string.pickup)} · $pickup", 19, bold = true), 3)
            } else {
                add(text(string(R.string.ride_route, pickup, destination), 19, bold = true), 3)
            }
            val status = text(string(ride.statusLabel()), 17, palette.accent, true)
            status.accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            add(status, 6)
            if (expanded != null && ride.phase.isOpen) {
                val live = RideTiming(widgets, status, expanded)
                timing = live
                add(live.subtitle, 4)
            }
        }
    }

    private fun metric(label: Int, value: String) = with(widgets) {
        column().apply {
            background = rounded(palette.badge, 12)
            setPadding(dp(10), dp(10), dp(10), dp(10))
            add(text(string(label), 12, palette.muted))
            add(text(value, 17, bold = true), 3)
        }
    }

    private fun progress(active: Int, service: ServiceType) = with(widgets) {
        val stages = listOf(
            R.string.step_request,
            R.string.step_assigned,
            when (service) {
                ServiceType.ONE_WAY -> R.string.step_on_trip
                ServiceType.RENT -> R.string.step_rental
                ServiceType.CARGO -> R.string.step_cargo
            },
            R.string.step_done
        )
        row().apply {
            stages.forEachIndexed { index, label ->
                val color = if (index <= active) palette.accent else palette.outline
                equal(
                    column().apply {
                        val marker = View(context).apply { background = rounded(color, 3) }
                        val params = LinearLayout.LayoutParams(LayoutParams.MATCH_PARENT, dp(5))
                        addView(marker, params)
                        val ink = if (index == active) palette.accent else palette.muted
                        val title = text(string(label), 12, ink, index == active)
                        title.gravity = Gravity.CENTER
                        add(title, 5)
                    }
                )
            }
        }
    }

    private fun LinearLayout.equal(child: View) {
        val params = LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
        if (isNotEmpty()) params.marginStart = widgets.dp(6)
        addView(child, params)
    }

    private fun details(ride: Ride) = with(widgets) {
        column().apply {
            if (ride.phase == RidePhase.ASSIGNED) {
                ride.pickupEtaAt?.let { add(field(R.string.pickup_eta, time(it)), 6) }
            }
            ride.calledAt?.let { add(field(R.string.requested_at, time(it)), 6) }
            ride.receivedAt?.let { add(field(R.string.received_at, time(it)), 6) }
            add(text(string(R.string.send_status), 14, palette.muted), 8)
        }
    }

    private fun field(label: Int, value: String) = with(widgets) {
        text("${string(label)} · $value", 14, palette.muted)
    }

    private fun time(value: String): String {
        val locale = widgets.context.resources.configuration.locales[0]
        val formatter = DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT)
            .withLocale(locale)
            .withZone(ZoneId.systemDefault())
        return try {
            formatter.format(Instant.parse(value))
        } catch (_: DateTimeParseException) {
            value
        }
    }
}
