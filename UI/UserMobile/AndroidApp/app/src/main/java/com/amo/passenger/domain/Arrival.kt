package com.amo.passenger.domain

import java.time.Duration
import java.time.Instant

/** Customer-facing stops only. Depot and equipment movements never have a customer ETA. */
enum class ArrivalTarget { PICKUP, DESTINATION }

/** Estimated elapsed seconds from the matching position report, including demo time scaling. */
data class ArrivalEstimate(val target: ArrivalTarget, val seconds: Int)

/** A display estimate, never evidence of arrival. The app stops counting at report expiry. */
internal data class Arrival(val stop: Stop, val at: Instant, val secondsLeft: Int)

/** Reject an old leg, an invalid assignment or a clock that would extend a stale estimate. */
internal fun Ride.arrival(online: Boolean, now: Instant): Arrival? {
    val report = assignedPosition(online, now) ?: return null
    val estimate = arrivalEstimate ?: return null
    if (estimate.seconds <= 0) return null
    val stop = when (estimate.target) {
        ArrivalTarget.PICKUP -> {
            if (phase != RidePhase.ASSIGNED || servicePhase != ServicePhase.TO_PICKUP) return null
            pickup
        }
        ArrivalTarget.DESTINATION -> {
            val driving = if (serviceType == ServiceType.CARGO) {
                ServicePhase.IN_TRANSIT
            } else {
                ServicePhase.TO_DEST
            }
            if (phase != RidePhase.ON_TRIP || servicePhase != driving) return null
            if (serviceType == ServiceType.RENT &&
                (rentalReturnRequested || rentalRemainingS == 0)
            ) {
                return null
            }
            destination
        }
    } ?: return null
    val elapsed = Duration.between(report.reportedAt, now).seconds.coerceAtLeast(0)
    val remaining = (estimate.seconds - elapsed).coerceAtLeast(0).toInt()
    return Arrival(stop, report.reportedAt.plusSeconds(estimate.seconds.toLong()), remaining)
}
