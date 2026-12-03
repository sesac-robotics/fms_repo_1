package dev.amo.auth;

import dev.amo.auth.Identity.Account;
import dev.amo.auth.Identity.Member;
import dev.amo.auth.Identity.Role;
import dev.amo.auth.Identity.Status;
import java.util.List;
import java.util.Optional;

/** Account operations required to query and change staff access. */
interface StaffAccounts {
  List<Member> members();

  /** Reads up to rows summaries starting at zero-based offset in the selected order. */
  List<Member> memberPage(String search, int offset, int rows, boolean newest);

  Optional<Account> findById(long accountId);

  /** Locks active administrators for the remainder of the authorization change. */
  void lockActiveAdmins();

  Optional<Member> changeStaff(long accountId, Role role, Status status);

  void audit(long actorId, long memberId, String action);
}
