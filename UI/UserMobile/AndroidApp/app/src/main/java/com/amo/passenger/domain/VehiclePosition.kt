package com.amo.passenger.domain

import java.time.Duration
import java.time.Instant

/** A report in metres east and north of the named map's lower left corner at a UTC instant. */
data class VehiclePosition(
    val mapId: String,
    val mapVersion: String,
    val xM: Float,
    val yM: Float,
    val reportedAt: Instant
) {
    /**
     * Remaining lifetime in milliseconds. Allow at most one second of device clock lag,
     * without displaying a report for more than three seconds after receipt.
     */
    fun remainingMs(now: Instant): Long {
        val age = Duration.between(reportedAt, now)
        if (age < Duration.ofSeconds(-1) || age >= Duration.ofSeconds(3)) return 0
        return 3_000 - age.toMillis().coerceAtLeast(0)
    }
}

/** A new assignment and a live server report are both required to display a taxi. */
internal fun Ride.assignedPosition(online: Boolean, now: Instant): VehiclePosition? {
    if (!online || vehicleNo.isNullOrBlank() || !phase.isOpen) return null
    if (phase == RidePhase.RECEIVED || phase == RidePhase.WAITING) return null
    return vehiclePosition?.takeIf { it.remainingMs(now) > 0 }
}

/** Remaining route metres apply only to a confirmed drive to the customer destination. */
internal fun Ride.destinationDistance(): Double? {
    if (phase != RidePhase.ON_TRIP) return null
    val driving = when (serviceType) {
        ServiceType.ONE_WAY -> servicePhase == ServicePhase.TO_DEST
        ServiceType.CARGO -> servicePhase == ServicePhase.IN_TRANSIT
        ServiceType.RENT -> false
    }
    return remainingDistanceMeters?.takeIf { driving && it.isFinite() && it >= 0 }
}
