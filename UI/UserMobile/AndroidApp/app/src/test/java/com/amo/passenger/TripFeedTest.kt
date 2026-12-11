package com.amo.passenger

import com.amo.passenger.application.AmoUiState
import com.amo.passenger.application.PassengerFailure
import com.amo.passenger.application.Rejection
import com.amo.passenger.application.Screen
import com.amo.passenger.application.TripFeed
import com.amo.passenger.application.UiIssue
import com.amo.passenger.domain.Passenger
import com.amo.passenger.domain.Session
import java.io.IOException
import java.time.Instant
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class TripFeedTest {
    private val now = Instant.parse("2026-11-27T00:00:00Z")
    private val passenger = Passenger("1", "Fixture", "fixture@test.invalid")
    private val session = Session("fixture", now.plusSeconds(60), passenger)

    @Test
    fun discardsAResponseAfterSignOut() = runBlocking {
        val state = MutableStateFlow(AmoUiState(screen = Screen.HISTORY, session = session))
        val signedOut = AmoUiState()
        val feed = TripFeed(state, {
            state.value = signedOut
            emptyList()
        }, { _, _ -> null })

        feed.poll(now)

        assertEquals(signedOut, state.value)
    }

    @Test
    fun expiresTheCurrentSessionOnUnauthorizedResponse() = runBlocking {
        val state = MutableStateFlow(AmoUiState(screen = Screen.HISTORY, session = session))
        val feed =
            TripFeed(state, {
                throw PassengerFailure.Rejected(Rejection.UNAUTHENTICATED)
            }, { _, _ -> null })

        feed.poll(now)

        assertEquals(UiIssue.EXPIRED, state.value.issue)
        assertEquals(null, state.value.session)
    }

    @Test
    fun connectionFailureMarksFeedOfflineWithoutEndingSession() = runBlocking {
        val state =
            MutableStateFlow(AmoUiState(screen = Screen.HISTORY, session = session, online = true))
        val feed = TripFeed(state, {
            throw PassengerFailure.Connection(IOException("test connection closed"))
        }, { _, _ -> null })

        feed.poll(now)

        assertEquals(false, state.value.online)
        assertEquals(session, state.value.session)
        assertEquals(null, state.value.issue)
    }

    @Test
    fun cancellationPropagatesWithoutChangingFeedState() {
        val snapshot = AmoUiState(screen = Screen.HISTORY, session = session, online = true)
        val state = MutableStateFlow(snapshot)
        val feed =
            TripFeed(state, { throw CancellationException("test cancellation") }, { _, _ -> null })

        assertThrows(CancellationException::class.java) { runBlocking { feed.poll(now) } }

        assertEquals(snapshot, state.value)
    }
}
