package com.amo.passenger

import com.amo.passenger.application.AmoUiState
import com.amo.passenger.data.parseRide
import com.amo.passenger.domain.ArrivalEstimate
import com.amo.passenger.domain.ArrivalTarget
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.ServicePhase
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Stop
import com.amo.passenger.domain.arrival
import com.amo.passenger.domain.assignedPosition
import com.amo.passenger.ui.homeContent
import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ArrivalTest {
    private val at = Instant.parse("2026-12-11T06:00:00Z")

    private fun ride(seconds: String, target: String = "PICKUP") = parseRide(
        """{"id":"7","status":"ASSIGNED","servicePhase":"TO_PICKUP","vehicleNo":"V1",
        "pickup":"S1","destination":"S2","arrivalEtaS":$seconds,"arrivalTarget":"$target",
        "vehiclePosition":{"mapId":"amode-f17","mapVersion":"0.3.0",
        "xM":0.8,"yM":1.02,"reportedAt":"$at"}}"""
    )

    @Test
    fun countFromTheSampleAndExpireEvenWhenTheServerRepeatsIt() {
        val trip = ride("75")
        val arrival = checkNotNull(trip.arrival(true, at.plusMillis(2_100)))
        assertEquals(73, arrival.secondsLeft)
        assertEquals(at.plusSeconds(75), arrival.at)
        assertEquals(Stop.S1, arrival.stop)
        assertNull(trip.arrival(true, at.plusSeconds(3)))
        assertNull(trip.arrival(false, at))
        assertNull(trip.copy(vehicleNo = null).arrival(true, at))
        assertNull(trip.copy(phase = RidePhase.COMPLETE).arrival(true, at))
        assertNull(trip.copy(servicePhase = ServicePhase.WAIT_BOARDING).arrival(true, at))
    }

    @Test
    fun missingOrUnexpectedTimingDoesNotInvalidateTheRide() {
        for (value in listOf("null", "false", "0", "-1", "3.5", "2147483648", "\"2\"")) {
            assertNull(ride(value).arrivalEstimate)
        }
        assertNull(ride("8", "DEPOT").arrivalEstimate)
        assertNull(ride("8", "DESTINATION").arrival(true, at))
        assertEquals(0, ride("1").arrival(true, at.plusSeconds(2))?.secondsLeft)
    }

    @Test
    fun etaFollowsTheConfirmedLegAndCannotReplaceTheRentalTimer() {
        for (service in ServiceType.entries) {
            val pickup = ride("9").copy(serviceType = service)
            assertEquals(Stop.S1, pickup.arrival(true, at)?.stop)
            val leg = if (service ==
                ServiceType.CARGO
            ) {
                ServicePhase.IN_TRANSIT
            } else {
                ServicePhase.TO_DEST
            }
            val trip = pickup.copy(phase = RidePhase.ON_TRIP, servicePhase = leg)
            assertNull(trip.arrival(true, at))
            val moving = trip.copy(arrivalEstimate = ArrivalEstimate(ArrivalTarget.DESTINATION, 13))
            assertEquals(Stop.S2, moving.arrival(true, at)?.stop)
            if (service == ServiceType.RENT) {
                assertNull(moving.copy(rentalRemainingS = 0).arrival(true, at))
                assertNull(moving.copy(rentalReturnRequested = true).arrival(true, at))
            }
        }
    }

    @Test
    fun keepTheMapAndFocusWhenOnlyArrivalChanges() {
        val trip = ride("10")
        val state = AmoUiState(trips = listOf(trip), selectedRideId = trip.id)
        for (sample in listOf("9", "null")) {
            assertEquals(
                state.homeContent(),
                state.copy(trips = listOf(ride(sample))).homeContent()
            )
        }
    }

    @Test
    fun returningCargoHasNoCustomerEtaButRetainsTheLiveVehicle() {
        val cargo = ride("12", "DESTINATION").copy(
            serviceType = ServiceType.CARGO,
            phase = RidePhase.ON_TRIP
        )
        for (phase in listOf(ServicePhase.TO_DECOUPLE, ServicePhase.DECOUPLE_WAIT)) {
            val returning = cargo.copy(servicePhase = phase)
            assertNull(returning.arrival(true, at))
            assertEquals(cargo.vehiclePosition, returning.assignedPosition(true, at))
        }
    }
}
