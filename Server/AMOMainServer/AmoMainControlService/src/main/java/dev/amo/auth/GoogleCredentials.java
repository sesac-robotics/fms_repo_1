package dev.amo.auth;

/** Verifies Google credentials against the configured passenger or staff audience. */
interface GoogleCredentials {
  /** Returns the configured Web client ID, or an empty string when sign-in is disabled. */
  String webClientId();

  /** Verifies the token and its verified email or throws an authentication failure. */
  VerifiedGoogle verify(String token);

  /** Requires the Web client as the authorized presenter for a staff session. */
  VerifiedGoogle verifyStaff(String token);

  record VerifiedGoogle(String subject, String email, String name) {}
}
