package com.amo.passenger.data

import com.amo.passenger.application.PassengerService
import com.amo.passenger.domain.Passenger
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.RideRequest
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Session
import com.amo.passenger.domain.Stop
import java.time.Instant
import org.json.JSONObject

/** Translates the passenger API to domain data. Authenticated calls require an AMO access token. */
internal class AmoApi(base: String) : PassengerService {
    private val http = JsonHttp(base)
    override val fares = PassengerFareApi(http)

    override suspend fun health() {
        http.send("/api/health")
    }

    override suspend fun signIn(email: String, password: String): Session =
        parseSession(http.send("/api/auth/login", body = credentials(email, password)))

    override suspend fun register(name: String, email: String, password: String): Session {
        val body = credentials(email, password).put("name", name)
        return parseSession(http.send("/api/auth/register", body = body))
    }

    override suspend fun googleClientId(): String =
        parseGoogleClientId(http.send("/api/auth/google/config"))

    override suspend fun signInGoogle(credential: String): Session = parseSession(
        http.send("/api/auth/google", body = JSONObject().put("credential", credential))
    )

    override suspend fun linkGoogle(token: String, credential: String) {
        http.send("/api/auth/google/link", token, JSONObject().put("credential", credential))
    }

    override suspend fun profile(token: String): Passenger =
        parsePassenger(http.send("/api/auth/me", token))

    override suspend fun signOut(token: String) {
        http.send("/api/auth/logout", token, post = true)
    }

    override suspend fun trips(token: String): List<Ride> =
        parseRides(http.send("/api/me/trips", token))

    override suspend fun requestRide(
        token: String,
        ride: RideRequest,
        key: String,
        calledAt: Instant
    ): Ride {
        val body = bookingBody(ride, key, calledAt)
        return parseRide(http.send("/api/rides", token, body))
    }

    override suspend fun updateRental(token: String, id: String, destination: Stop?): Ride {
        val action = if (destination == null) "return" else "destination"
        val body = rentalAction(id, destination)
        return parseRide(http.send("/api/rides/rental/$action", token, body))
    }

    private fun credentials(email: String, password: String): JSONObject =
        JSONObject().put("email", email).put("password", password)
}

/** Keep the original taxi request compatible with the classroom gateway. */
internal fun bookingBody(ride: RideRequest, key: String, calledAt: Instant): JSONObject =
    JSONObject().apply {
        put("pickup", ride.pickup.name)
        put("idempotencyKey", key)
        put("calledAt", calledAt.toString())
        ride.destination?.let { put("destination", it.name) }
        if (ride.serviceType != ServiceType.ONE_WAY) put("serviceType", ride.serviceType.name)
        ride.rentalDurationS?.let { put("rentalDurationS", it) }
    }

/** Only the server can confirm return or route acceptance for this assignment. */
internal fun rentalAction(id: String, destination: Stop?): JSONObject = JSONObject().apply {
    put("requestId", id)
    destination?.let { put("destination", it.name) }
}
