package dev.amo.auth;

import dev.amo.auth.AuthFailure.Reason;
import dev.amo.auth.Identity.Access;
import dev.amo.auth.Identity.Account;
import dev.amo.auth.Identity.Member;
import dev.amo.auth.Identity.Role;
import dev.amo.auth.Identity.Status;
import dev.amo.auth.Identity.User;
import java.util.UUID;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Coordinates registration, verified provider identity, and local sessions. */
@Service
public class AuthService {
  private final AuthAccounts accounts;
  private final StaffIdentityLookup operators;
  private final AuthSessions sessions;
  private final AccessIssuer issuer;
  private final GoogleCredentials google;
  private final PasswordEncoder passwords;
  private final String absentHash;

  AuthService(
      AuthAccounts accounts,
      StaffIdentityLookup operators,
      AuthSessions sessions,
      AccessIssuer issuer,
      GoogleCredentials google,
      PasswordEncoder passwords) {
    this.accounts = accounts;
    this.operators = operators;
    this.sessions = sessions;
    this.issuer = issuer;
    this.google = google;
    this.passwords = passwords;
    absentHash = passwords.encode(java.util.UUID.randomUUID().toString());
  }

  /**
   * Verifies an email and password and creates a revocable session for the active account.
   *
   * @param email account email, normalized before lookup
   * @param password password in UTF-8, at most 72 bytes
   * @return signed access and its absolute expiration
   * @throws AuthFailure if the credentials are invalid or the account is inactive
   */
  @Transactional
  public Access login(String email, String password) {
    return activate(passwordAccount(email, password));
  }

  /** Validates a native staff login without issuing a passenger session. */
  @Transactional
  public Access loginStaff(String email, String password) {
    Account account = passwordAccount(email, password);
    if (account.member().role() == Role.PASSENGER) {
      throw new AuthFailure(Reason.STAFF_ACCOUNT_REQUIRED);
    }
    return activate(account);
  }

  private Account passwordAccount(String email, String password) {
    Account account = accounts.findByEmail(Registration.email(email)).orElse(null);
    String hash =
        account == null || account.passwordHash() == null ? absentHash : account.passwordHash();
    if (!Registration.validPasswordBytes(password)
        || !passwords.matches(password, hash)
        || account == null
        || account.passwordHash() == null) {
      throw new AuthFailure(Reason.INVALID_CREDENTIALS);
    }
    return account;
  }

  /**
   * Creates an active passenger account and profile, and issues a revocable session in the same
   * transaction.
   *
   * @param name nonblank display name, at most 120 UTF-16 code units after trimming
   * @param email a valid, nonblank email of at most 254 characters, validated by the caller and
   *     normalized before storage
   * @param password non-null password with at least 10 UTF-16 code units and at most 72 UTF-8 bytes
   * @return signed passenger access, including its absolute expiration and user profile
   * @throws AuthFailure for an invalid name or password length, or an email already in use
   */
  @Transactional
  public Access registerPassenger(String name, String email, String password) {
    String normalizedName = Registration.name(name);
    String normalizedEmail = Registration.email(email);
    String hash = hash(password);
    long profileId = accounts.createPassengerProfile(normalizedName, normalizedEmail);
    return activate(
        accounts.insert(
            normalizedEmail, normalizedName, hash, Role.PASSENGER, Status.ACTIVE, profileId));
  }

  @Transactional
  public Member registerStaff(String name, String email, String password) {
    return accounts
        .insert(
            Registration.email(email),
            Registration.name(name),
            hash(password),
            Role.ADMIN,
            Status.PENDING,
            null)
        .member();
  }

  @Transactional
  public Access loginGoogle(String credential) {
    var identity = google.verify(credential);
    Account prior = accounts.findGoogle(identity.subject()).orElse(null);
    if (prior != null) {
      return activate(prior);
    }
    String email = Registration.email(identity.email());
    if (accounts.findByEmail(email).isPresent()) {
      throw new AuthFailure(Reason.SIGN_IN_AND_LINK_GOOGLE);
    }
    String name = Registration.name(identity.name());
    long profileId = accounts.createPassengerProfile(name, email);
    Account account = accounts.insert(email, name, null, Role.PASSENGER, Status.ACTIVE, profileId);
    accounts.linkGoogle(account.member().id(), identity.subject());
    return activate(account);
  }

  /** Sign in with an existing staff provider link or an explicitly approved operator binding. */
  @Transactional
  public Access loginStaffGoogle(String credential) {
    var identity = google.verifyStaff(credential);
    var email = Registration.email(identity.email());
    var operator = operators.staffIdentity(identity.subject(), email);
    if (operator.isPresent()) {
      return activate(operator.get());
    }
    if (accounts.findByEmail(email).filter(a -> a.member().role() != Role.PASSENGER).isPresent()) {
      throw new AuthFailure(Reason.SIGN_IN_AND_LINK_GOOGLE);
    }
    throw new AuthFailure(Reason.STAFF_ACCOUNT_REQUIRED);
  }

  @Transactional
  public void linkGoogle(long accountId, String credential) {
    var identity = google.verify(credential);
    Account account = account(accountId);
    if (!account.member().email().equals(Registration.email(identity.email()))) {
      throw new AuthFailure(Reason.GOOGLE_EMAIL_MISMATCH);
    }
    if (accounts
        .findGoogle(identity.subject())
        .map(existing -> existing.member().id() == accountId)
        .orElse(false)) {
      return;
    }
    if (operators.isCompanion(accountId)) {
      if (operators
          .staffIdentity(identity.subject(), account.member().email())
          .map(a -> a.member().id() == accountId)
          .orElse(false)) {
        return;
      }
      throw new AuthFailure(Reason.GOOGLE_ALREADY_LINKED);
    }
    accounts.linkGoogle(accountId, identity.subject());
  }

  public String googleClientId() {
    return google.webClientId();
  }

  public User me(long accountId) {
    return account(accountId).user();
  }

  public long passengerId(long accountId) {
    Long profileUserId = account(accountId).profileUserId();
    if (profileUserId == null) {
      throw new AuthFailure(Reason.PASSENGER_REQUIRED);
    }
    return profileUserId;
  }

  /** Revokes the specified session for its authenticated account. */
  public void logout(UUID sessionId, long accountId) {
    sessions.revoke(sessionId, accountId);
  }

  private Account account(long id) {
    return accounts
        .findById(id)
        .filter(a -> a.member().status() == Status.ACTIVE)
        .orElseThrow(() -> new AuthFailure(Reason.SESSION_INACTIVE));
  }

  private Access activate(Account account) {
    if (account.member().status() != Status.ACTIVE) {
      throw new AuthFailure(
          account.member().status() == Status.PENDING
              ? Reason.ACCOUNT_PENDING
              : Reason.ACCOUNT_SUSPENDED);
    }
    return issuer.issue(account);
  }

  private String hash(String password) {
    if (password.length() < 10 || !Registration.validPasswordBytes(password)) {
      throw new AuthFailure(Reason.INVALID_PASSWORD_LENGTH);
    }
    return passwords.encode(password);
  }
}
