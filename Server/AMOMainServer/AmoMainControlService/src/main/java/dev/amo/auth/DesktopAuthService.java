package dev.amo.auth;

import dev.amo.auth.AuthFailure.Reason;
import dev.amo.auth.DesktopCodes.Source;
import dev.amo.auth.Identity.Access;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.util.Base64;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Exchanges a short-lived, PKCE-bound browser authorization for a separate staff session. */
@Service
class DesktopAuthService {
  private static final Base64.Encoder BASE64_URL = Base64.getUrlEncoder().withoutPadding();

  private final DesktopCodes codes;
  private final AuthAccounts accounts;
  private final AuthSessions sessions;
  private final AccessIssuer issuer;
  private final SecureRandom random = new SecureRandom();

  DesktopAuthService(
      DesktopCodes codes, AuthAccounts accounts, AuthSessions sessions, AccessIssuer issuer) {
    this.codes = codes;
    this.accounts = accounts;
    this.sessions = sessions;
    this.issuer = issuer;
  }

  /** Issues a single-use code for a live staff session, loopback port and S256 challenge. */
  @Transactional
  public String authorize(Source source, int port, String challenge) {
    byte[] entropy = new byte[32];
    random.nextBytes(entropy);
    String code = BASE64_URL.encodeToString(entropy);
    codes.deleteExpired();
    if (!codes.create(digest(code), port, challenge, source)) {
      throw new AuthFailure(Reason.SESSION_INACTIVE);
    }
    return code;
  }

  /** Consumes the code and issues an independent native session for the same active account. */
  @Transactional
  public Access exchange(int port, String code, String verifier) {
    byte[] digest = digest(code);
    String challenge = challenge(verifier);
    var source = codes.find(digest, port, challenge).orElseThrow(DesktopAuthService::invalidCode);
    // Staff changes lock the account before revoking sessions. Keep the same order here.
    var account =
        accounts.lockActiveStaff(source.accountId()).orElseThrow(DesktopAuthService::invalidCode);
    if (!sessions.lockActive(source.sessionId(), source.accountId())
        || !codes.consume(digest, port, challenge)) {
      throw invalidCode();
    }
    return issuer.issue(account);
  }

  static String challenge(String verifier) {
    return BASE64_URL.encodeToString(digest(verifier));
  }

  private static byte[] digest(String value) {
    try {
      return MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.US_ASCII));
    } catch (NoSuchAlgorithmException failure) {
      throw new IllegalStateException("SHA-256 unavailable", failure);
    }
  }

  private static AuthFailure invalidCode() {
    return new AuthFailure(Reason.DESKTOP_CODE_INVALID);
  }
}
