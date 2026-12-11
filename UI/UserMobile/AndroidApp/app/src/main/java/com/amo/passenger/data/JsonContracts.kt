package com.amo.passenger.data

import com.amo.passenger.application.PassengerFailure
import com.amo.passenger.application.Rejection
import com.amo.passenger.domain.ArrivalEstimate
import com.amo.passenger.domain.ArrivalTarget
import com.amo.passenger.domain.Passenger
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.ServicePhase
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Session
import com.amo.passenger.domain.Stop
import com.amo.passenger.domain.VehiclePosition
import java.time.Instant
import java.time.format.DateTimeParseException
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

internal fun parseSession(json: String): Session = decode {
    val obj = JSONObject(json)
    Session(
        obj.optText("token") ?: throw PassengerFailure.InvalidResponse(),
        expiry(obj),
        passenger(obj.getJSONObject("user"))
    )
}

internal fun parsePassenger(json: String): Passenger = decode {
    val obj = JSONObject(json)
    passenger(obj.optJSONObject("user") ?: obj)
}

internal fun parseGoogleClientId(json: String): String = decode {
    JSONObject(json).optText("clientId") ?: throw PassengerFailure.Rejected(Rejection.UNAVAILABLE)
}

internal fun parseRide(json: String): Ride = decode {
    val obj = JSONObject(json)
    ride(obj.optJSONObject("ride") ?: obj)
}

internal fun parseRides(json: String): List<Ride> = decode {
    val items = if (json.trimStart().startsWith("[")) {
        JSONArray(json)
    } else {
        val obj = JSONObject(json)
        obj.optJSONArray("trips") ?: obj.optJSONArray("items")
            ?: throw PassengerFailure.InvalidResponse()
    }
    List(items.length()) { ride(items.getJSONObject(it)) }
}

private fun ride(obj: JSONObject): Ride = Ride(
    obj.optText("id") ?: throw PassengerFailure.InvalidResponse(),
    obj.optText("pickup")?.let(Stop::parse),
    obj.optText("destination")?.let(Stop::parse),
    RidePhase.from(obj.getString("status"), obj.optText("tripStatus")),
    obj.optText("vehicleNo"),
    obj.optText("calledAt"),
    obj.optText("receivedAt") ?: obj.optText("requestedAt"),
    obj.optText("pickupEtaAt"),
    (obj.opt("remainingDistanceMeters") as? Number)?.toDouble()
        ?.takeIf { it.isFinite() && it >= 0 },
    obj.optJSONObject("vehiclePosition")?.let(::position),
    serviceType = obj.optText("serviceType")?.let { code ->
        ServiceType.entries.find { it.name == code } ?: throw PassengerFailure.InvalidResponse()
    } ?: ServiceType.ONE_WAY,
    servicePhase = obj.optText("servicePhase")?.let { code ->
        ServicePhase.entries.find { it.name == code }
    },
    rentalDurationS = obj.optInt("rentalDurationS", -1).takeIf { it > 0 },
    rentalRemainingS = obj.optInt("rentalRemainingS", -1).takeIf { it >= 0 },
    rentalReturnRequested = obj.optBoolean("rentalReturnRequested", false),
    arrivalEstimate = arrivalEstimate(obj)
)

/** Treat incomplete or malformed optional timing as unavailable, keeping the ride usable. */
private fun arrivalEstimate(obj: JSONObject): ArrivalEstimate? {
    val code = obj.optText("arrivalTarget")
    val target = ArrivalTarget.entries.firstOrNull { it.name == code } ?: return null
    val seconds = (obj.opt("arrivalEtaS") as? Number)?.toDouble() ?: return null
    if (seconds <= 0 || seconds != seconds.toInt().toDouble()) return null
    return ArrivalEstimate(target, seconds.toInt())
}

/** A missing or malformed optional position must not hide a valid trip. */
private fun position(obj: JSONObject): VehiclePosition? {
    val stamp = obj.optText("reportedAt") ?: return null
    val time = try {
        Instant.parse(stamp)
    } catch (_: DateTimeParseException) {
        return null
    }
    return VehiclePosition(
        obj.optText("mapId") ?: return null,
        obj.optText("mapVersion") ?: return null,
        (obj.opt("xM") as? Number)?.toFloat()?.takeIf { it.isFinite() } ?: return null,
        (obj.opt("yM") as? Number)?.toFloat()?.takeIf { it.isFinite() } ?: return null,
        time
    )
}

private fun passenger(obj: JSONObject): Passenger {
    if (obj.optText("role") != "PASSENGER") throw PassengerFailure.WrongRole()
    return Passenger(obj.optText("profileUserId"), obj.getString("name"), obj.getString("email"))
}

private fun expiry(obj: JSONObject): Instant {
    val value = obj.get("expiresAt")
    return if (value is Number) {
        Instant.ofEpochSecond(value.toLong())
    } else {
        Instant.parse(value.toString())
    }
}

private fun JSONObject.optText(field: String): String? =
    if (isNull(field)) null else optString(field).takeIf { it.isNotBlank() }

internal inline fun <T> decode(block: () -> T): T = try {
    block()
} catch (error: JSONException) {
    throw PassengerFailure.InvalidResponse(error)
} catch (error: DateTimeParseException) {
    throw PassengerFailure.InvalidResponse(error)
}
