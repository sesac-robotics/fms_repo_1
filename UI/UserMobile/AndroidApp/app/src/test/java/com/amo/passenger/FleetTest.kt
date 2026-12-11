package com.amo.passenger

import com.amo.passenger.data.AmoApi
import com.amo.passenger.data.parseRides
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.RideRequest
import com.amo.passenger.domain.Stop
import java.time.Instant
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Test

/** The fleet runner supplies a loopback port and a temporary test account. */
class FleetTest {
    @Test
    fun completedRide() {
        val port = System.getenv("AMO_TEST_GATEWAY_PORT")?.toInt()
        if (port == null) {
            val history = parseRides("""{"trips":[{"id":"7","status":"COMPLETED"}]}""")
            assertEquals(RidePhase.COMPLETE, history.single().phase)
            return
        }
        require(port in 1024..65535)
        runBlocking {
            val api = AmoApi("http://127.0.0.1:$port")
            api.health()
            val email = "passenger1@example.test"
            val token = api.signIn(email, "integration test only").token
            try {
                assertEquals(email, api.profile(token).email)
                val trip = RideRequest(Stop.S1, Stop.S2)
                val time = Instant.now()
                val ride = api.requestRide(token, trip, "fleet-one", time)
                assertEquals(RidePhase.ASSIGNED, ride.phase)
                assertEquals(ride.id, api.requestRide(token, trip, "fleet-one", time).id)
                withTimeout(45_000) {
                    do {
                        delay(200)
                        val current = api.trips(token).single()
                        assertEquals(ride.id, current.id)
                    } while (current.phase != RidePhase.COMPLETE)
                }
            } finally {
                api.signOut(token)
            }
        }
    }
}
