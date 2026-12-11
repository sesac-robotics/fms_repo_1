package com.amo.passenger.application

internal fun rejectionIssue(error: PassengerFailure.Rejected, state: AmoUiState): UiIssue =
    when (error.code) {
        "SIGN_IN_AND_LINK_GOOGLE" -> UiIssue.GOOGLE_LINK_REQUIRED
        "GOOGLE_EMAIL_MISMATCH", "GOOGLE_ALREADY_LINKED", "INVALID_GOOGLE_IDENTITY" ->
            UiIssue.GOOGLE_FAILED
        "GOOGLE_LOGIN_NOT_CONFIGURED" -> UiIssue.GOOGLE_UNAVAILABLE
        else -> reasonIssue(error.reason, state)
    }

private fun reasonIssue(reason: Rejection, state: AmoUiState): UiIssue = when (reason) {
    Rejection.UNAUTHENTICATED -> if (state.session !=
        null
    ) {
        UiIssue.EXPIRED
    } else {
        UiIssue.INVALID_CREDENTIALS
    }
    Rejection.FORBIDDEN -> UiIssue.NOT_ALLOWED
    Rejection.CONFLICT -> if (state.screen ==
        Screen.REGISTER
    ) {
        UiIssue.EMAIL_IN_USE
    } else {
        UiIssue.INVALID_RIDE
    }
    Rejection.INVALID_INPUT -> if (state.session !=
        null
    ) {
        UiIssue.INVALID_RIDE
    } else {
        UiIssue.MISSING_FIELDS
    }
    else -> UiIssue.SERVER
}
