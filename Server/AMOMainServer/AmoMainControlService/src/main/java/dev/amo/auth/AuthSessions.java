package dev.amo.auth;

import java.time.Instant;
import java.util.UUID;

/** Storage used to issue, exchange and revoke account sessions. */
interface AuthSessions {
  void create(UUID id, long accountId, Instant expiration);

  /** Locks a current session until the caller's transaction ends. */
  boolean lockActive(UUID sessionId, long accountId);

  void revoke(UUID sessionId, long accountId);

  /** Revokes all sessions for an account after its staff access changes. */
  void revokeAccount(long accountId);
}
