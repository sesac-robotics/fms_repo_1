package dev.amo.auth;

import dev.amo.auth.Identity.Account;
import dev.amo.auth.Identity.Role;
import dev.amo.auth.Identity.Status;
import java.util.Optional;

/** Account and provider-link operations used by sign-in and registration. */
interface AuthAccounts {
  Optional<Account> findByEmail(String email);

  Optional<Account> findById(long id);

  Optional<Account> findGoogle(String subject);

  /** Locks an active staff account until the caller's transaction ends. */
  Optional<Account> lockActiveStaff(long id);

  long createPassengerProfile(String name, String email);

  /** Adds an account or rejects an already registered email. */
  Account insert(String email, String name, String hash, Role role, Status status, Long userId);

  /** Links a Google subject or rejects a conflicting link. */
  void linkGoogle(long accountId, String subject);
}
