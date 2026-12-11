package com.amo.passenger.domain

/** Passenger stop keys shared by the app and the F-17 taxi profile. */
enum class Stop {
    S1,
    S2,
    S3,
    S4
    ;

    companion object {
        fun parse(code: String): Stop? = entries.firstOrNull { it.name == code }
    }
}

/** IF-01 service codes. Older endpoints accept one-way rides only. */
enum class ServiceType { ONE_WAY, RENT, CARGO }

/** Optional service milestones reported by Main Control, independent of the ride lifecycle. */
enum class ServicePhase {
    TO_PICKUP,
    WAIT_BOARDING,
    TO_DEST,
    STOPPED_WAIT,
    RETURN_WAIT,
    TO_CARGO_DEPOT,
    COUPLE_WAIT,
    WAIT_HANDOFF,
    IN_TRANSIT,
    DELIVERING,
    TO_DECOUPLE,
    DECOUPLE_WAIT
}

/** Rental requests use a pickup and a duration in seconds. Other services require two stops. */
data class RideRequest(
    val pickup: Stop,
    val destination: Stop?,
    val serviceType: ServiceType = ServiceType.ONE_WAY,
    val rentalDurationS: Int? = null
) {
    init {
        if (serviceType == ServiceType.RENT) {
            require(destination == null && rentalDurationS in rentalDurations)
        } else {
            require(destination != null && pickup != destination && rentalDurationS == null)
        }
    }

    companion object {
        /** Simulated rental choices in seconds, as accepted by the demo gateway. */
        val rentalDurations = listOf(60, 120, 180)
    }
}

enum class RidePhase {
    RECEIVED,
    WAITING,
    ASSIGNED,
    PICKUP_CONFIRMED,
    BOARDED,
    ON_TRIP,
    STOPPED_WAIT,
    ARRIVAL_CONFIRMED,
    COMPLETE,
    CANCELLED,
    FAILED,
    UNKNOWN
    ;

    val isOpen: Boolean
        get() = this !in setOf(COMPLETE, CANCELLED, FAILED, UNKNOWN)

    companion object {
        /** Maps explicit server reports. A vehicle assignment alone never confirms motion. */
        fun from(requestStatus: String, tripStatus: String?): RidePhase {
            val request = fromCode(requestStatus)
            if (request == COMPLETE || request == CANCELLED || request == FAILED) return request
            val trip = tripStatus?.let(::fromCode)
            return trip?.takeIf { it != UNKNOWN } ?: request
        }

        private fun fromCode(value: String): RidePhase = when (value) {
            "RECEIVED", "REQUESTED" -> RECEIVED
            "WAITING_DISPATCH", "PENDING_DISPATCH", "WAITING" -> WAITING
            "ASSIGNED" -> ASSIGNED
            "PICKUP_CONFIRMED", "PICKUP_STOP_CONFIRMED" -> PICKUP_CONFIRMED
            "BOARDING_CONFIRMED", "BOARDED" -> BOARDED
            "DEPARTURE_CONFIRMED", "IN_PROGRESS", "ON_TRIP" -> ON_TRIP
            "STOPPED_WAIT" -> STOPPED_WAIT
            "ARRIVAL_CONFIRMED", "ARRIVED" -> ARRIVAL_CONFIRMED
            "COMPLETED" -> COMPLETE
            "CANCELLED" -> CANCELLED
            "FAILED" -> FAILED
            else -> UNKNOWN
        }
    }
}

/**
 * A request or trip owned by the signed-in passenger. The source call and the server receipt
 * timestamps are ISO-8601 instants. Distance is measured in meters.
 */
data class Ride(
    val id: String,
    val pickup: Stop?,
    val destination: Stop?,
    val phase: RidePhase,
    val vehicleNo: String?,
    val calledAt: String?,
    val receivedAt: String?,
    val pickupEtaAt: String?,
    val remainingDistanceMeters: Double?,
    val vehiclePosition: VehiclePosition? = null,
    val serviceType: ServiceType = ServiceType.ONE_WAY,
    val servicePhase: ServicePhase? = null,
    val rentalDurationS: Int? = null,
    val rentalRemainingS: Int? = null,
    val rentalReturnRequested: Boolean = false,
    val arrivalEstimate: ArrivalEstimate? = null
)
