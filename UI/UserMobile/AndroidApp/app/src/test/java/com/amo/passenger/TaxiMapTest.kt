package com.amo.passenger

import com.amo.passenger.data.MapPoint
import com.amo.passenger.data.RoadMap
import com.amo.passenger.data.parseRide
import com.amo.passenger.data.parseRides
import com.amo.passenger.domain.RidePhase
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Stop
import com.amo.passenger.domain.assignedPosition
import com.amo.passenger.ui.MapViewport
import java.io.File
import java.time.Instant
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TaxiMapTest {
    private val now = Instant.parse("2026-12-11T04:30:00Z")
    private val position = """
        {"mapId":"amode-f17","mapVersion":"0.3.0","xM":0.8,"yM":1.0225,
         "yawRad":null,"reportedAt":"$now"}
    """.trimIndent()
    private fun bodyFor(value: String) =
        """{"id":"3","vehicleNo":"V-3","status":"ASSIGNED","vehiclePosition":$value}"""

    private val body = bodyFor(position)
    private val ride = parseRide(body)
    private val report = checkNotNull(ride.vehiclePosition)
    private val metadata by lazy { File(System.getProperty("amoRoads")!!).readText() }
    private val map by lazy { RoadMap(metadata) }

    @Test
    fun bookingAndHistoryDecodeTheSameTaxiWithoutASecondFeed() {
        val booking = parseRide("""{"ride":$body}""")
        val history = parseRides("""{"trips":[$body]}""").single()
        assertEquals(booking, history)
        assertEquals(report, history.assignedPosition(true, now))
        assertEquals(now, report.reportedAt)
        assertEquals(map.stops[Stop.S1], map.locate(report))
        assertEquals(Stop.entries.toSet(), map.stops.keys)
    }

    @Test
    fun allServicesUseTheSameCompactPassengerMap() {
        val keys = JSONObject(metadata).keys().asSequence().toSet()
        assertEquals(setOf("map_id", "version", "frame", "places"), keys)
        assertEquals(Stop.entries.toSet(), map.stops.keys)
        for (service in ServiceType.entries) {
            val current = ride.copy(serviceType = service)
            val point = current.assignedPosition(true, now)?.let(map::locate)
            assertEquals(map.stops[Stop.S1], point)
        }
    }

    @Test
    fun projectionCentersAnUndistortedBoardAndFlipsNorth() {
        val view = MapViewport(map, 300f, 222.5f)
        val origin = view.point(MapPoint(0f, 0f))
        val northEast = view.point(MapPoint(2.44f, 2.225f))
        assertEquals(28f, origin.x, 0.001f)
        assertEquals(222.5f, origin.y, 0.001f)
        assertEquals(272f, northEast.x, 0.001f)
        assertEquals(0f, northEast.y, 0.001f)
        val moved = report.copy(xM = 1.0f)
        val start = view.point(checkNotNull(map.locate(report)))
        val end = view.point(checkNotNull(map.locate(moved)))
        assertEquals(20f, end.x - start.x, 0.001f)
        assertEquals(start.y, end.y)
    }

    @Test
    fun ignoresMissingAndMalformedPositionsWithoutLosingTheRide() {
        val old = parseRide("""{"id":"3","status":"ASSIGNED"}""")
        assertNull(old.vehiclePosition)
        for (invalid in listOf(
            "null",
            "{}",
            position.replace("0.8", "true"),
            position.replace("$now", "bad")
        )) {
            val decoded = parseRide(bodyFor(invalid))
            assertNull(decoded.vehiclePosition)
            assertEquals(RidePhase.ASSIGNED, decoded.phase)
        }
    }

    @Test
    fun hidesOfflineStaleAndUnassignedReports() {
        assertNull(ride.assignedPosition(false, now))
        assertNull(ride.copy(vehicleNo = null).assignedPosition(true, now))
        assertNull(ride.assignedPosition(true, now.minusMillis(1_001)))
        assertNull(ride.assignedPosition(true, now.plusSeconds(3)))
        assertEquals(1L, report.remainingMs(now.plusMillis(2_999)))
        for (phase in RidePhase.entries) {
            val visible = ride.copy(phase = phase).assignedPosition(true, now)
            if (!phase.isOpen || phase in setOf(RidePhase.RECEIVED, RidePhase.WAITING)) {
                assertNull(visible)
            } else {
                assertEquals(report, visible)
            }
        }
    }

    @Test
    fun toleratesSmallDeviceClockLagButNeverExtendsTheMarkerLifetime() {
        val deviceTime = now.minusMillis(160)
        assertEquals(report, ride.assignedPosition(true, deviceTime))
        assertEquals(3_000L, report.remainingMs(deviceTime))
        assertEquals(3_000L, report.remainingMs(now.minusSeconds(1)))
        assertEquals(0L, report.remainingMs(now.minusMillis(1_001)))
    }

    @Test
    fun rejectsDifferentMapsAndPositionsOutsideTheBoard() {
        assertNull(map.locate(report.copy(mapId = "other")))
        assertNull(map.locate(report.copy(mapVersion = "0.2.0")))
        assertNull(map.locate(report.copy(xM = 2.45f)))
        assertNull(map.locate(report.copy(yM = -0.01f)))
        assertNull(map.locate(report.copy(yM = Float.NaN)))
    }
}
