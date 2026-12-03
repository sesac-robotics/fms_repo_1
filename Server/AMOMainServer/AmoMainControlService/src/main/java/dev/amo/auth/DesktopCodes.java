package dev.amo.auth;

import java.util.Optional;
import java.util.UUID;

/** Stores the digest and browser session bound to each short-lived desktop code. */
interface DesktopCodes {
  /** Identifies the authenticated browser session that approved the desktop request. */
  record Source(UUID sessionId, long accountId) {}

  void deleteExpired();

  /** Creates a code only while its authorizing staff session remains valid. */
  boolean create(byte[] digest, int port, String challenge, Source source);

  Optional<Source> find(byte[] digest, int port, String challenge);

  /** Atomically removes a matching live code and reports whether this caller consumed it. */
  boolean consume(byte[] digest, int port, String challenge);
}
