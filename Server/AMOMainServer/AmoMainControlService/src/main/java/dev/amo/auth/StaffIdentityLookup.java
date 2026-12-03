package dev.amo.auth;

import dev.amo.auth.Identity.Account;
import java.util.Optional;

/** Reads approved Google staff bindings for sign-in without changing account records. */
interface StaffIdentityLookup {
  /** Reports whether the account was provisioned as a separate Google operator. */
  boolean isCompanion(long accountId);

  /** Finds a staff account bound to the verified subject and normalized email. */
  Optional<Account> staffIdentity(String subject, String email);
}
