package com.amo.passenger.application

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.amo.passenger.domain.RideRequest
import com.amo.passenger.domain.Session
import com.amo.passenger.domain.Stop
import java.time.Instant
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** Owns passenger UI state and coordinates use cases with the API. */
internal class AmoViewModel(private val api: PassengerService, private val now: () -> Instant) :
    ViewModel() {
    private val mutable = MutableStateFlow(AmoUiState())
    val state = mutable.asStateFlow()
    val fares = PassengerFareActions(api.fares, mutable, ::perform)
    private val tracking = TripFeed(mutable, api::trips, api.fares::load)
    private val pending = PendingRideRequests()

    init {
        viewModelScope.launch {
            try {
                api.health()
                mutable.update { it.copy(online = true) }
            } catch (_: PassengerFailure) {
                mutable.update { it.copy(online = false) }
            }
        }
    }

    fun navigate(screen: Screen) {
        val target = mutable.value.allowedScreen(screen)
        mutable.update { it.copy(screen = target, issue = null) }
        when (target) {
            Screen.HISTORY -> refreshTrips()
            Screen.PROFILE -> refreshProfile()
            else -> Unit
        }
    }

    fun editBooking(booking: Booking) {
        mutable.update { it.copy(booking = booking, issue = null) }
    }

    fun signIn(email: String, password: String) {
        if (email.isBlank() || password.isBlank()) return report(UiIssue.MISSING_FIELDS)
        perform { accept(api.signIn(email.trim(), password)) }
    }

    fun register(name: String, email: String, password: String) {
        if (name.isBlank() || email.isBlank() || password.isBlank()) {
            return report(UiIssue.MISSING_FIELDS)
        }
        perform { accept(api.register(name.trim(), email.trim(), password)) }
    }

    suspend fun googleClientId(): String = api.googleClientId()

    fun signInGoogle(credential: String) {
        perform { accept(api.signInGoogle(credential)) }
    }

    fun linkGoogle(credential: String) {
        val token = activeSession()?.token ?: return
        perform {
            api.linkGoogle(token, credential)
            report(UiIssue.GOOGLE_LINKED)
        }
    }

    suspend fun followServerUpdates(periodMs: Long) = tracking.follow(now, periodMs)

    fun report(issue: UiIssue) {
        mutable.update { it.copy(issue = issue) }
    }

    fun requestRide(request: RideRequest? = mutable.value.booking.request()) {
        val token = activeSession()?.token ?: return
        if (request == null) return report(UiIssue.INVALID_RIDE)
        val calledAt = now()
        perform {
            val submission = pending.submissionFor(request, calledAt)
            val ride = api.requestRide(token, request, submission.key, submission.calledAt)
            pending.forget(request)
            mutable.update { current ->
                current.copy(
                    selectedRideId = ride.id,
                    trips = listOf(ride) + current.trips.filterNot { it.id == ride.id }
                )
            }
            fares.refresh(token, ride.id, createQuote = true)
        }
    }

    fun updateRental(id: String, destination: Stop?) {
        val token = activeSession()?.token ?: return
        if (mutable.value.latestRide?.id != id) return
        perform {
            api.updateRental(token, id, destination)
            loadTrips(token)
        }
    }

    fun toggleRideDetails() {
        mutable.update { state ->
            state.copy(detailsFor = state.latestRide?.id?.takeUnless { it == state.detailsFor })
        }
    }

    fun prepareNewRide() {
        mutable.update {
            it.copy(selectedRideId = null, booking = Booking(), issue = null)
        }
    }

    fun refreshTrips() {
        val token = activeSession()?.token ?: return
        perform { loadTrips(token) }
    }

    fun refreshProfile() {
        val session = activeSession() ?: return
        perform {
            val profile = api.profile(session.token)
            mutable.update { it.copy(session = session.copy(passenger = profile)) }
        }
    }

    fun signOut() {
        val token = mutable.value.session?.token ?: return
        perform {
            try {
                api.signOut(token)
            } finally {
                pending.clear()
                fares.clear()
                mutable.value = AmoUiState(online = mutable.value.online)
            }
        }
    }

    private suspend fun accept(session: Session) {
        if (session.hasExpired(now())) return report(UiIssue.EXPIRED)
        mutable.update { it.copy(session = session, screen = Screen.HOME) }
        loadTrips(session.token)
    }

    private suspend fun loadTrips(token: String) {
        val trips = api.trips(token)
        mutable.update { it.withTrips(trips) }
        mutable.value.selectedRideId?.let { fares.refresh(token, it, createQuote = false) }
    }

    private fun activeSession(): Session? {
        val session = mutable.value.session ?: return null
        if (session.hasExpired(now())) {
            expire()
            return null
        }
        return session
    }

    private fun expire() {
        pending.clear()
        fares.clear()
        mutable.value = AmoUiState(online = mutable.value.online, issue = UiIssue.EXPIRED)
    }

    private fun perform(action: suspend () -> Unit) {
        if (mutable.value.busy) return
        mutable.update { it.copy(busy = true, issue = null) }
        viewModelScope.launch {
            try {
                action()
                mutable.update { it.copy(online = true) }
            } catch (error: CancellationException) {
                throw error
            } catch (error: PassengerFailure.Rejected) {
                val issue = rejectionIssue(error, mutable.value)
                if (issue == UiIssue.EXPIRED) expire() else report(issue)
            } catch (_: PassengerFailure.WrongRole) {
                report(UiIssue.NOT_ALLOWED)
            } catch (_: PassengerFailure.InvalidResponse) {
                report(UiIssue.SERVER)
            } catch (_: PassengerFailure.Connection) {
                mutable.update { it.copy(online = false, issue = UiIssue.NETWORK) }
            } finally {
                mutable.update { it.copy(busy = false) }
            }
        }
    }
}
