package dev.amo.control.adapters;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class StaffRoutesTest {
  @Test
  void staffClientsUseSameManagementRoutesWithTransportSpecificSignIn() {
    String memberApproval = "/api/admin/members/7/approval";
    assertTrue(StaffRoutes.nativeApi("PUT", memberApproval));
    assertTrue(StaffRoutes.browser("PUT", memberApproval, true));
    assertFalse(StaffRoutes.browser("PUT", memberApproval, false));
    assertTrue(StaffRoutes.nativeApi("POST", "/api/auth/desktop/token"));
    assertFalse(StaffRoutes.browser("POST", "/api/auth/desktop/token", true));
    assertTrue(StaffRoutes.browser("POST", "/api/auth/desktop/authorize", false));
    assertTrue(StaffRoutes.browser("POST", "/api/auth/register/admin", false));
    assertTrue(StaffRoutes.browser("GET", "/desktop-sign-in", false));
    assertFalse(StaffRoutes.browser("GET", "/", false));
  }

  @Test
  void adminIngressRejectsPassengerAndMachineRoutes() {
    for (String path :
        new String[] {
          "/api/rides",
          "/api/signals/SIG-01/commands",
          "/internal/vision/observations",
          "/internal/signals/state",
          "/api/admin/menu/../../rides"
        }) {
      assertFalse(StaffRoutes.nativeApi("POST", path));
      assertFalse(StaffRoutes.browser("POST", path, true));
    }
  }
}
