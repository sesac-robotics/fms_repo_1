package com.amo.passenger.ui

import android.widget.LinearLayout
import com.amo.passenger.R
import com.amo.passenger.application.AmoUiState
import com.amo.passenger.application.Booking
import com.amo.passenger.application.FareAction
import com.amo.passenger.data.RoadMap
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.Stop
import com.amo.passenger.liveBuild

/** Renders the approved map, call inputs, history, and explicit server ride updates. */
internal class RidePanels(
    private val widgets: AmoWidgets,
    private val rental: (String, Stop?) -> Unit
) {
    private val roads by lazy {
        widgets.context.assets.open("roads.json").bufferedReader().use { RoadMap(it.readText()) }
    }
    private var displayed: AmoUiState? = null
    private var taxiMap: TaxiMap? = null
    private var rideSummary: RideSummary? = null

    /** Avoid rebuilding controls or disturbing focus when only telemetry has changed. */
    fun moveTaxi(state: AmoUiState): Boolean {
        val current = state.latestRide ?: return false
        val map = taxiMap ?: return false
        if (!map.isAttachedToWindow || displayed != state.homeContent()) return false
        map.update(current, state.online == true)
        rideSummary?.updateTelemetry(current.validatedPosition(), state.online == true)
        return true
    }

    private fun Ride.validatedPosition(): Ride =
        if (vehiclePosition != null && roads.locate(vehiclePosition) == null) {
            copy(vehiclePosition = null)
        } else {
            this
        }

    fun clear() {
        displayed = null
        taxiMap = null
        rideSummary = null
    }

    fun home(
        state: AmoUiState,
        edit: (Booking) -> Unit,
        request: () -> Unit,
        refresh: () -> Unit,
        prepare: () -> Unit,
        toggleDetails: () -> Unit,
        fareAction: (FareAction) -> Unit
    ): LinearLayout = with(widgets) {
        column().apply {
            val current = state.latestRide
            displayed = state.homeContent()
            taxiMap = null
            if (current == null) {
                rideSummary = null
                add(text(string(R.string.choose_service), 26, bold = true), 3)
                add(BookingForm(widgets).render(state, edit, request), 12)
                val map = TaxiMap(widgets, roads, null, state.booking)
                (map.layoutParams as LinearLayout.LayoutParams).topMargin = dp(14)
                addView(map)
            } else {
                val fare = state.fare?.takeIf { it.rideId == current.id }
                val destination = fare?.route?.effectiveDestination ?: current.destination
                val ride = current.copy(destination = destination)
                val expanded = state.detailsFor == current.id
                val summary = RideSummary(widgets)
                rideSummary = summary
                val map = TaxiMap(widgets, roads, ride)
                taxiMap = map
                map.update(ride, state.online == true)
                add(summary.current(ride, map, expanded, toggleDetails, refresh, state.busy))
                summary.updateTelemetry(ride.validatedPosition(), state.online == true)
                if (!liveBuild && current.canManageRental()) {
                    add(widgets.rentalControls(current, state.busy, rental), 10)
                }
                val canBook = state.trips.none { it.phase.isOpen }
                if (current.phase in terminalPhases && canBook) {
                    add(
                        button(string(R.string.request_another), true, prepare).apply {
                            isEnabled = !state.busy
                        },
                        10
                    )
                }
                fare?.let {
                    add(FarePanel(widgets).render(it, current, state.busy, fareAction), 12)
                }
            }
        }
    }

    fun history(state: AmoUiState, refresh: () -> Unit, open: (String) -> Unit): LinearLayout =
        with(widgets) {
            column().apply {
                add(text(string(R.string.history), 28, bold = true))
                add(refreshButton(state.busy, refresh), 12)
                if (state.trips.isEmpty() && !state.busy && state.issue == null) {
                    add(text(string(R.string.history_empty), 16, palette.muted), 18)
                }
                state.trips.forEach { ride ->
                    val view = button(string(R.string.open_ride)) { open(ride.id) }.apply {
                        isEnabled = !state.busy
                    }
                    add(RideSummary(widgets).history(ride, view), 12)
                }
            }
        }

    private fun refreshButton(busy: Boolean, refresh: () -> Unit) = with(widgets) {
        button(string(R.string.refresh), action = refresh).apply { isEnabled = !busy }
    }

    private companion object {
        val terminalPhases = setOf(RidePhase.COMPLETE, RidePhase.CANCELLED, RidePhase.FAILED)
    }
}

/** Changes to live measurements alone must preserve the active view, focus and map animation. */
internal fun AmoUiState.homeContent(): AmoUiState = copy(
    session = null,
    trips = listOfNotNull(
        latestRide?.run {
            copy(
                vehiclePosition = null,
                // Expiry changes the customer's actions. Normal countdown ticks do not.
                rentalRemainingS = rentalRemainingS?.coerceAtMost(1),
                remainingDistanceMeters = null,
                arrivalEstimate = null
            )
        }
    )
)
