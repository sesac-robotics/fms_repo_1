package com.amo.passenger

import com.amo.passenger.application.PassengerFailure
import com.amo.passenger.application.Rejection
import com.amo.passenger.data.JsonHttp
import com.sun.net.httpserver.HttpServer
import java.net.InetSocketAddress
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class JsonHttpFailureTest {
    @Test
    fun mapsHttpRejectionsAtTheTransportBoundary() {
        val expected = mapOf(
            400 to Rejection.INVALID_INPUT,
            401 to Rejection.UNAUTHENTICATED,
            403 to Rejection.FORBIDDEN,
            404 to Rejection.NOT_FOUND,
            409 to Rejection.CONFLICT,
            422 to Rejection.INVALID_INPUT,
            500 to Rejection.OTHER,
            503 to Rejection.UNAVAILABLE
        )
        val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        try {
            for (status in expected.keys) {
                server.createContext("/api/$status") {
                    it.sendResponseHeaders(status, -1)
                    it.close()
                }
            }
            server.start()
            val transport = JsonHttp("http://127.0.0.1:${server.address.port}")

            for ((status, reason) in expected) {
                val failure = assertThrows(PassengerFailure.Rejected::class.java) {
                    runBlocking { transport.send("/api/$status") }
                }

                assertEquals(reason, failure.reason)
            }
        } finally {
            server.stop(0)
        }
    }
}
