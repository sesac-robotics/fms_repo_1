package dev.amo.auth;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.inOrder;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import dev.amo.auth.AuthFailure.Reason;
import dev.amo.auth.Identity.Account;
import dev.amo.auth.Identity.Member;
import dev.amo.auth.Identity.Role;
import dev.amo.auth.Identity.Status;
import java.util.Optional;
import org.junit.jupiter.api.Test;

class StaffAdministrationTest {
  private final StaffAccounts accounts = mock(StaffAccounts.class);
  private final AuthSessions sessions = mock(AuthSessions.class);
  private final GoogleOperatorProvisioning operators = mock(GoogleOperatorProvisioning.class);
  private final StaffAdministration administration =
      new StaffAdministration(accounts, sessions, operators);

  @Test
  void rejectsAStaffChangeWithoutAnActiveAdministrator() {
    var failure = assertThrows(AuthFailure.class, () -> administration.approve(1, 2, true, null));

    assertEquals(Reason.ADMIN_REQUIRED, failure.reason());
    verifyNoInteractions(sessions, operators);
  }

  @Test
  void revokesPreviousSessionsAfterChangingStaffAccess() {
    var admin = new Member(1, "Admin", "admin@example.test", Role.ADMIN, Status.ACTIVE);
    var operator = new Member(2, "Operator", "operator@example.test", Role.OPERATOR, Status.ACTIVE);
    var suspended =
        new Member(2, "Operator", "operator@example.test", Role.OPERATOR, Status.SUSPENDED);
    when(accounts.findById(1)).thenReturn(Optional.of(new Account(admin, null, null)));
    when(accounts.findById(2)).thenReturn(Optional.of(new Account(operator, null, null)));
    when(accounts.changeStaff(2, Role.OPERATOR, Status.SUSPENDED))
        .thenReturn(Optional.of(suspended));

    assertEquals(suspended, administration.approve(1, 2, false, null));

    var order = inOrder(accounts, sessions);
    order.verify(accounts).lockActiveAdmins();
    order.verify(accounts).changeStaff(2, Role.OPERATOR, Status.SUSPENDED);
    order.verify(sessions).revokeAccount(2);
    order.verify(accounts).audit(1, 2, "SUSPEND_STAFF");
  }
}
