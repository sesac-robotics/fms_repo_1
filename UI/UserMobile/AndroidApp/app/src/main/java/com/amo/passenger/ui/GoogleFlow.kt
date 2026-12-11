package com.amo.passenger.ui

import android.app.Activity
import androidx.credentials.exceptions.ClearCredentialException
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.NoCredentialException
import com.amo.passenger.application.AmoViewModel
import com.amo.passenger.application.PassengerFailure
import com.amo.passenger.application.Rejection
import com.amo.passenger.application.UiIssue
import com.amo.passenger.data.GoogleLogin

/** Connects the Android account chooser to the passenger sign-in use case. */
internal class GoogleFlow(activity: Activity, private val model: AmoViewModel) {
    private val login = GoogleLogin(activity)

    suspend fun choose(onToken: (String) -> Unit) {
        try {
            val clientId = model.googleClientId()
            onToken(login.request(clientId))
        } catch (_: GetCredentialCancellationException) {
            return
        } catch (_: NoCredentialException) {
            model.report(UiIssue.GOOGLE_FAILED)
        } catch (_: GetCredentialException) {
            model.report(UiIssue.GOOGLE_FAILED)
        } catch (_: PassengerFailure.InvalidResponse) {
            model.report(UiIssue.GOOGLE_UNAVAILABLE)
        } catch (error: PassengerFailure.Rejected) {
            model.report(
                if (error.reason in
                    disabledResponses
                ) {
                    UiIssue.GOOGLE_UNAVAILABLE
                } else {
                    UiIssue.SERVER
                }
            )
        } catch (_: PassengerFailure.Connection) {
            model.report(UiIssue.NETWORK)
        } catch (_: IllegalArgumentException) {
            model.report(UiIssue.GOOGLE_FAILED)
        }
    }

    suspend fun clear() {
        try {
            login.clear()
        } catch (_: ClearCredentialException) {
            // The app session is cleared independently of the provider state.
        }
    }

    private companion object {
        val disabledResponses =
            setOf(Rejection.FORBIDDEN, Rejection.NOT_FOUND, Rejection.UNAVAILABLE)
    }
}
