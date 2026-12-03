package com.amo.passenger.application

/** Failures a passenger operation may report across its service boundary. */
internal sealed class PassengerFailure(message: String, cause: Throwable? = null) :
    Exception(message, cause) {

    /** The service rejected the operation, optionally with a stable application error code. */
    class Rejected(val reason: Rejection, val code: String? = null) :
        PassengerFailure("The passenger service rejected the request.")

    class InvalidResponse(cause: Throwable? = null) :
        PassengerFailure("The passenger service response does not match its contract.", cause)

    class WrongRole : PassengerFailure("The session is not a passenger session.")

    class Connection(cause: Throwable) :
        PassengerFailure("The passenger service connection failed.", cause)
}

internal enum class Rejection {
    UNAUTHENTICATED,
    FORBIDDEN,
    NOT_FOUND,
    CONFLICT,
    INVALID_INPUT,
    UNAVAILABLE,
    OTHER
}
