package com.amo.passenger.ui

import android.widget.LinearLayout
import com.amo.passenger.R
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.ServicePhase
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Stop

/** RETURN_WAIT also describes an early arrival before the customer requests return. */
internal fun Ride.canManageRental(): Boolean =
    serviceType == ServiceType.RENT && phase == RidePhase.ON_TRIP &&
        rentalRemainingS != 0 && !rentalReturnRequested

/** IF-01 allows one destination, selected at the pickup after confirmed handover. */
internal fun Ride.canChooseRentalDestination(): Boolean =
    canManageRental() && destination == null && servicePhase == ServicePhase.WAIT_BOARDING &&
        (rentalRemainingS ?: 0) > 0

internal fun AmoWidgets.rentalControls(
    ride: Ride,
    busy: Boolean,
    submit: (String, Stop?) -> Unit
): LinearLayout = column().apply {
    if (ride.canChooseRentalDestination()) {
        val stops = Stop.entries.filterNot { it == ride.pickup }
        val choose = button(string(R.string.rent_choose), true) {
            dialog()
                .setTitle(R.string.rent_choose)
                .setItems(stops.map { string(it.label()) }.toTypedArray()) { _, index ->
                    submit(ride.id, stops[index])
                }
                .setNegativeButton(R.string.close, null)
                .show()
        }
        add(choose.apply { isEnabled = !busy })
    }
    val end = button(string(R.string.rent_return)) {
        dialog()
            .setMessage(R.string.rent_confirm)
            .setPositiveButton(R.string.rent_return) { _, _ -> submit(ride.id, null) }
            .setNegativeButton(R.string.close, null)
            .show()
    }
    add(end.apply { isEnabled = !busy }, 8)
}
