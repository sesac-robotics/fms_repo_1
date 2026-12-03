package dev.amo.auth;

import dev.amo.auth.Identity.Access;
import dev.amo.auth.Identity.Account;

/** Issues revocable access for an account whose eligibility the caller has already verified. */
interface AccessIssuer {
  Access issue(Account account);
}
