package com.amo.passenger.application

import com.amo.passenger.domain.InitialFare
import com.amo.passenger.domain.Passenger
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.RideFares
import com.amo.passenger.domain.RideRequest
import com.amo.passenger.domain.RouteFare
import com.amo.passenger.domain.Session
import com.amo.passenger.domain.Stop
import java.time.Instant

/** Passenger operations that propagate cancellation and report service failures as [PassengerFailure]. */
internal interface PassengerService {
    val fares: Fares
    suspend fun health()
    suspend fun signIn(email: String, password: String): Session
    suspend fun register(name: String, email: String, password: String): Session
    suspend fun googleClientId(): String
    suspend fun signInGoogle(credential: String): Session
    suspend fun linkGoogle(token: String, credential: String)
    suspend fun profile(token: String): Passenger
    suspend fun signOut(token: String)
    suspend fun trips(token: String): List<Ride>

    /** Submits an intent under a reusable request key and its original UTC call time. */
    suspend fun requestRide(token: String, ride: RideRequest, key: String, calledAt: Instant): Ride

    /** Set the current rental's destination or request its return with a null stop. */
    suspend fun updateRental(token: String, id: String, destination: Stop?): Ride

    /** Fare evidence and passenger actions for a previously recorded request. */
    interface Fares {
        suspend fun load(token: String, rideId: String): RideFares?
        suspend fun quote(token: String, rideId: String): InitialFare?
        suspend fun prepay(token: String, rideId: String, quoteId: Long, key: String): InitialFare
        suspend fun accept(token: String, rideId: String, quoteId: Long, key: String): RouteFare
        suspend fun propose(token: String, rideId: String, stop: Stop): RouteFare
    }
}
