package com.amo.passenger

import com.amo.passenger.application.AmoUiState
import com.amo.passenger.application.Booking
import com.amo.passenger.application.PassengerFailure
import com.amo.passenger.application.PendingRideRequests
import com.amo.passenger.data.bookingBody
import com.amo.passenger.data.parseRide
import com.amo.passenger.data.parseRides
import com.amo.passenger.data.rentalAction
import com.amo.passenger.domain.RideRequest
import com.amo.passenger.domain.ServicePhase
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Stop
import com.amo.passenger.ui.canChooseRentalDestination
import com.amo.passenger.ui.canManageRental
import com.amo.passenger.ui.homeContent
import com.amo.passenger.ui.statusLabel
import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ServiceBookingTest {
    private val route = Booking(pickup = Stop.S1, destination = Stop.S2)
    private val rental = route.copy(service = ServiceType.RENT)
    private val cargo = route.copy(service = ServiceType.CARGO)

    @Test
    fun handoverAllowsDestinationAndReturnOnlyForAnOpenRental() {
        val ride = parseRide(
            """{"id":"51","status":"IN_PROGRESS","pickup":"S1","serviceType":"RENT"}"""
        )
        assertEquals(true, ride.canManageRental())
        assertEquals("S3", rentalAction("51", Stop.S3).getString("destination"))
        assertFalse(rentalAction("51", null).has("destination"))
        assertFalse(ride.copy(rentalRemainingS = 0).canManageRental())
        assertFalse(ride.copy(rentalReturnRequested = true).canManageRental())
        assertFalse(ride.copy(serviceType = ServiceType.CARGO).canManageRental())
    }

    @Test
    fun earlyArrivalAllowsReturnButNeverASecondDestination() {
        val arrived = parseRide(
            """{"id":"52","status":"IN_PROGRESS","serviceType":"RENT","pickup":"S1",
                 "destination":"S3","servicePhase":"RETURN_WAIT","rentalRemainingS":31}"""
        )
        for (phase in listOf(ServicePhase.RETURN_WAIT, ServicePhase.STOPPED_WAIT)) {
            val ride = arrived.copy(servicePhase = phase)
            assertEquals(true, ride.canManageRental())
            assertFalse(ride.canChooseRentalDestination())
            assertEquals(R.string.r_arrived, ride.statusLabel())
            val returning = ride.copy(rentalReturnRequested = true)
            assertFalse(returning.canManageRental())
            assertEquals(R.string.return_wait, returning.statusLabel())
        }
    }

    @Test
    fun expiryRefreshesRentalActionsWithoutRebuildingTheMapEverySecond() {
        val started = parseRide(
            """{"id":"53","status":"IN_PROGRESS","serviceType":"RENT","pickup":"S1",
                 "servicePhase":"WAIT_BOARDING","rentalRemainingS":60}"""
        )
        assertEquals(true, started.canChooseRentalDestination())
        assertEquals(R.string.rent_choose, started.statusLabel())
        val state = AmoUiState(trips = listOf(started), selectedRideId = started.id)
        val lastSecond = state.copy(trips = listOf(started.copy(rentalRemainingS = 1)))
        assertEquals(state.homeContent(), lastSecond.homeContent())
        val expired = started.copy(rentalRemainingS = 0)
        assertNotEquals(state.homeContent(), state.copy(trips = listOf(expired)).homeContent())
        assertFalse(expired.canManageRental())
        assertFalse(expired.canChooseRentalDestination())
        assertEquals(R.string.return_wait, expired.statusLabel())
    }

    @Test
    fun onlyRentalCanBeBookedWithoutADestination() {
        assertNull(Booking().request())
        assertNull(rental.copy(pickup = null).request())
        assertNull(cargo.copy(destination = null).request())
        assertNull(cargo.copy(destination = Stop.S1).request())
        assertNull(route.copy(destination = Stop.S1).request())
        for (seconds in listOf(60, 120, 180)) {
            val request = rental.copy(rentalDurationS = seconds).request()!!
            val json = bookingBody(request, "ticket", Instant.EPOCH)
            assertEquals("RENT", json.getString("serviceType"))
            assertEquals("S1", json.getString("pickup"))
            assertEquals(seconds, json.getInt("rentalDurationS"))
            assertFalse(json.has("destination"))
        }
    }

    @Test
    fun cargoCarriesTheRouteWhileTaxiRemainsBackwardCompatible() {
        val delivery = bookingBody(cargo.request()!!, "delivery", Instant.EPOCH)
        assertEquals("CARGO", delivery.getString("serviceType"))
        assertEquals("S2", delivery.getString("destination"))
        assertFalse(delivery.has("rentalDurationS"))
        val taxi = bookingBody(route.request()!!, "taxi", Instant.EPOCH)
        assertFalse(taxi.has("serviceType"))
        assertEquals("taxi", taxi.getString("idempotencyKey"))
        assertEquals(Instant.EPOCH.toString(), taxi.getString("calledAt"))
    }

    @Test
    fun bookingIdentityIncludesServiceAndDuration() {
        val pending = PendingRideRequests()
        val longer = rental.copy(rentalDurationS = 120)
        val keys = listOf(route, rental, cargo, longer).map {
            pending.submissionFor(it.request()!!, Instant.EPOCH).key
        }
        assertEquals(4, keys.distinct().size)
    }

    @Test
    fun historyPreservesDurationAndServiceEvents() {
        val trips = parseRides(
            """{"trips":[
                {"id":"3","status":"IN_PROGRESS","serviceType":"CARGO",
                 "servicePhase":"WAIT_HANDOFF"},
                {"id":"2","status":"COMPLETED","serviceType":"RENT",
                 "servicePhase":"RETURN_WAIT","rentalDurationS":120,"rentalRemainingS":0},
                {"id":"1","status":"COMPLETED"}
            ]}"""
        )
        assertEquals(ServiceType.CARGO, trips[0].serviceType)
        assertEquals(ServicePhase.WAIT_HANDOFF, trips[0].servicePhase)
        assertEquals(R.string.wait_handoff, trips[0].statusLabel())
        assertEquals(120, trips[1].rentalDurationS)
        assertEquals(0, trips[1].rentalRemainingS)
        assertEquals(R.string.rent_complete, trips[1].statusLabel())
        assertEquals(ServiceType.ONE_WAY, trips[2].serviceType)
        assertNull(trips[2].rentalRemainingS)
    }

    @Test
    fun rentalDestinationIsAnnouncedOnlyAfterHandover() {
        val assigned = parseRide(
            """{"id":"2","status":"ASSIGNED","serviceType":"RENT","pickup":"S2",
                 "destination":null,"servicePhase":"TO_PICKUP","rentalRemainingS":null}"""
        )
        assertNull(assigned.destination)
        assertNull(assigned.rentalRemainingS)
        assertEquals(R.string.to_pickup, assigned.statusLabel())
        val started = parseRide(
            """{"id":"2","status":"IN_PROGRESS","serviceType":"RENT","pickup":"S2",
                 "destination":"S3","servicePhase":"TO_DEST","rentalRemainingS":58}"""
        )
        assertEquals(Stop.S3, started.destination)
        assertEquals(58, started.rentalRemainingS)
        assertEquals(R.string.renting, started.statusLabel())
    }

    @Test
    fun serviceEventsDoNotOverrideTerminalEvidence() {
        val delivery = parseRide(
            """{"ride":{"id":"3","status":"COMPLETED","serviceType":"CARGO",
                 "servicePhase":"DECOUPLE_WAIT"}}"""
        )
        assertEquals(R.string.cargo_complete, delivery.statusLabel())
        assertNotEquals(R.string.decouple_wait, delivery.statusLabel())
    }

    @Test(expected = PassengerFailure.InvalidResponse::class)
    fun unknownServiceMustNotBeShownAsTaxi() {
        parseRide("""{"id":"3","status":"COMPLETED","serviceType":"UNRECOGNIZED"}""")
    }

    @Test(expected = IllegalArgumentException::class)
    fun outOfRangeRentalDurationCannotBeSubmitted() {
        RideRequest(Stop.S1, null, ServiceType.RENT, 1)
    }

    @Test(expected = IllegalArgumentException::class)
    fun cargoCannotUseARentalDuration() {
        RideRequest(Stop.S1, Stop.S2, ServiceType.CARGO, 60)
    }
}
