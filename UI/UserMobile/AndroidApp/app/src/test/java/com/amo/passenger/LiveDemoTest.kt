package com.amo.passenger

import com.amo.passenger.application.AmoUiState
import com.amo.passenger.application.Screen
import com.amo.passenger.domain.Passenger
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.RideRequest
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Session
import com.amo.passenger.domain.Stop
import com.amo.passenger.ui.progressStep
import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class LiveDemoTest {
    private val home = AmoUiState(
        screen = Screen.HOME,
        session = Session("test", Instant.MAX, Passenger("1", "Demo", "rider@example.test"))
    )
    private val ride = Ride(
        "5", Stop.S3, Stop.S4, RidePhase.COMPLETE, null, null, null, null, null
    )

    @Test
    fun rotatesTaxiRentalCargoAndStartsAgain() {
        val taxi = RideRequest(Stop.S1, Stop.S2)
        val rent = RideRequest(Stop.S2, null, ServiceType.RENT, 60)
        val cargo = RideRequest(Stop.S1, Stop.S2, ServiceType.CARGO)
        assertEquals(taxi, home.nextDemoRide(true))
        val arrived = home.copy(trips = listOf(ride), selectedRideId = ride.id)
        assertEquals(rent, arrived.nextDemoRide(true))
        val returned = arrived.copy(trips = listOf(ride.copy(serviceType = ServiceType.RENT)))
        assertEquals(cargo, returned.nextDemoRide(true))
        val delivered = arrived.copy(trips = listOf(ride.copy(serviceType = ServiceType.CARGO)))
        assertEquals(taxi, delivered.nextDemoRide(true))
    }

    @Test
    fun waitsForConfirmedCompletionAndNeverBooksOverAnotherRide() {
        for (phase in RidePhase.entries.filter { it != RidePhase.COMPLETE }) {
            val pending = ride.copy(phase = phase)
            assertNull(home.copy(trips = listOf(pending)).nextDemoRide(true))
        }
        val active = ride.copy(id = "6", phase = RidePhase.ASSIGNED)
        assertNull(home.copy(trips = listOf(ride, active)).nextDemoRide(true))
    }

    @Test
    fun milestonesRequireConfirmationAndDoNotPredictCompletion() {
        assertEquals(0, RidePhase.WAITING.progressStep())
        assertEquals(1, RidePhase.ASSIGNED.progressStep())
        assertEquals(1, RidePhase.BOARDED.progressStep())
        assertEquals(2, RidePhase.ON_TRIP.progressStep())
        assertEquals(2, RidePhase.ARRIVAL_CONFIRMED.progressStep())
        assertEquals(3, RidePhase.COMPLETE.progressStep())
        assertNull(RidePhase.UNKNOWN.progressStep())
        assertNull(RidePhase.CANCELLED.progressStep())
        assertNull(RidePhase.FAILED.progressStep())
    }

    @Test
    fun detailsKeepTheCurrentRideOnScreenUntilClosed() {
        val shown = home.copy(trips = listOf(ride), selectedRideId = ride.id, detailsFor = ride.id)
        assertNull(shown.nextDemoRide(true))
        val closed = shown.copy(detailsFor = null)
        assertEquals(RideRequest(Stop.S2, null, ServiceType.RENT, 60), closed.nextDemoRide(true))
    }

    @Test
    fun pauseAndHistoryDoNotStartRequests() {
        assertNull(home.nextDemoRide(false))
        assertNull(home.copy(screen = Screen.HISTORY).nextDemoRide(true))
        assertNull(home.copy(session = null).nextDemoRide(true))
        assertNull(home.copy(trips = listOf(ride), selectedRideId = "4").nextDemoRide(true))
    }
}
