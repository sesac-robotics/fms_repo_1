package dev.amo.auth;

import dev.amo.auth.Identity.Member;
import java.util.Optional;

/** Provisions separate Google operator accounts for eligible passengers. */
interface GoogleOperatorProvisioning {
  /** Creates a companion account, or returns empty when one cannot be created. */
  Optional<Member> add(long passengerId);

  /** Reads the passenger's existing approved companion account, when present. */
  Optional<Member> companion(long passengerId);
}
