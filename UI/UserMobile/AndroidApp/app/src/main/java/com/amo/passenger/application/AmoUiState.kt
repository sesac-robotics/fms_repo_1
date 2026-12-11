package com.amo.passenger.application

import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.RideFares
import com.amo.passenger.domain.RideRequest
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Session
import com.amo.passenger.domain.Stop

internal enum class Screen {
    SIGN_IN,
    REGISTER,
    HOME,
    HISTORY,
    PROFILE,
    SETTINGS
}

internal enum class UiIssue {
    MISSING_FIELDS,
    INVALID_CREDENTIALS,
    EMAIL_IN_USE,
    INVALID_RIDE,
    EXPIRED,
    NOT_ALLOWED,
    NETWORK,
    SERVER,
    GOOGLE_UNAVAILABLE,
    GOOGLE_FAILED,
    GOOGLE_LINKED,
    GOOGLE_LINK_REQUIRED
}

internal data class AmoUiState(
    val screen: Screen = Screen.SIGN_IN,
    val session: Session? = null,
    val trips: List<Ride> = emptyList(),
    val fare: RideFares? = null,
    val selectedRideId: String? = null,
    val detailsFor: String? = null,
    val booking: Booking = Booking(),
    val busy: Boolean = false,
    val online: Boolean? = null,
    val issue: UiIssue? = null
) {
    fun allowedScreen(requested: Screen): Screen = when {
        session != null -> requested
        requested == Screen.REGISTER || requested == Screen.SETTINGS -> requested
        else -> Screen.SIGN_IN
    }

    val latestRide: Ride?
        get() = trips.firstOrNull { it.id == selectedRideId }
}

/** Incomplete input stays local. Submit only the fields required by the selected service. */
internal data class Booking(
    val service: ServiceType = ServiceType.ONE_WAY,
    val pickup: Stop? = null,
    val destination: Stop? = null,
    val rentalDurationS: Int = RideRequest.rentalDurations.first()
) {
    fun request(): RideRequest? = when {
        pickup == null -> null
        service == ServiceType.RENT -> RideRequest(pickup, null, service, rentalDurationS)
        destination == null || destination == pickup -> null
        else -> RideRequest(pickup, destination, service)
    }
}
