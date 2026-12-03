package dev.amo.auth;

/** A rejected account or session operation, independent of transport status codes. */
public final class AuthFailure extends RuntimeException {
  /** Stable rejection codes returned to AMO clients. */
  public enum Reason {
    INVALID_CREDENTIALS,
    INVALID_GOOGLE_IDENTITY,
    DESKTOP_CODE_INVALID,
    SESSION_INACTIVE,
    STAFF_ACCOUNT_REQUIRED,
    PASSENGER_REQUIRED,
    ACCOUNT_PENDING,
    ACCOUNT_SUSPENDED,
    SIGN_IN_AND_LINK_GOOGLE,
    GOOGLE_EMAIL_MISMATCH,
    GOOGLE_ALREADY_LINKED,
    EMAIL_IN_USE,
    INVALID_NAME,
    INVALID_PASSWORD_LENGTH,
    INVALID_STAFF_ROLE_CHANGE,
    STAFF_NOT_FOUND,
    GOOGLE_PASSENGER_REQUIRED,
    ADMIN_REQUIRED,
    GOOGLE_LOGIN_NOT_CONFIGURED
  }

  private final Reason reason;

  AuthFailure(Reason reason) {
    super(reason.name());
    this.reason = reason;
  }

  /** Returns the reason for the operation's rejection. */
  public Reason reason() {
    return reason;
  }
}
