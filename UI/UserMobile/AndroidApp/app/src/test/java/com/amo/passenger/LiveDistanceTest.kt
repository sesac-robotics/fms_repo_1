package com.amo.passenger

import com.amo.passenger.application.AmoUiState
import com.amo.passenger.data.parseRide
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.ServicePhase
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.destinationDistance
import com.amo.passenger.ui.homeContent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Test

class LiveDistanceTest {
    private fun taxi(metres: String) = parseRide(
        """{"id":"4","status":"IN_PROGRESS","serviceType":"ONE_WAY","servicePhase":"TO_DEST",
          "pickup":"S1","destination":"S2","vehicleNo":"V04","remainingDistanceMeters":$metres}"""
    )

    @Test
    fun distanceCanChangeOrDisappearWithoutRecreatingTheMap() {
        val ride = taxi("1.25")
        val state = AmoUiState(trips = listOf(ride), selectedRideId = ride.id)
        for (metres in listOf("0.4", "0", "null")) {
            val next = state.copy(trips = listOf(taxi(metres)))
            assertEquals(state.homeContent(), next.homeContent())
        }
        val delivered = state.copy(trips = listOf(ride.copy(phase = RidePhase.COMPLETE)))
        assertNotEquals(state.homeContent(), delivered.homeContent())
        assertNotEquals(state.homeContent(), state.copy(detailsFor = ride.id).homeContent())
    }

    @Test
    fun onlyConfirmedTaxiAndCargoDestinationLegsShowDistance() {
        val ride = taxi("1.25")
        assertEquals(1.25, ride.destinationDistance())
        val cargo = ride.copy(
            serviceType = ServiceType.CARGO,
            servicePhase = ServicePhase.IN_TRANSIT
        )
        assertEquals(1.25, cargo.destinationDistance())
        assertNull(cargo.copy(servicePhase = ServicePhase.TO_DECOUPLE).destinationDistance())
        assertNull(ride.copy(serviceType = ServiceType.RENT).destinationDistance())
        assertNull(ride.copy(servicePhase = ServicePhase.TO_PICKUP).destinationDistance())
        assertNull(ride.copy(phase = RidePhase.COMPLETE).destinationDistance())
    }

    @Test
    fun missingOrInvalidDistanceDoesNotHideTheRestOfTheTrip() {
        for (metres in listOf("null", "true", "-1", "\"2.5\"")) {
            val ride = taxi(metres)
            assertNull(ride.destinationDistance())
            assertEquals("V04", ride.vehicleNo)
        }
    }
}
