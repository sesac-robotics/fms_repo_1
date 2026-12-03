package dev.amo.control.adapters;

import java.util.Set;
import java.util.regex.Pattern;

/** Defines the exposed staff HTTP methods and paths for each Main Control transport. */
final class StaffRoutes {
  private static final String AUTH = "/api/auth/";
  private static final Set<String> BROWSER_AUTH_READS =
      Set.of(AUTH + "google/config", AUTH + "csrf");
  private static final Set<String> BROWSER_AUTH_WRITES =
      Set.of(
          AUTH + "login",
          AUTH + "google",
          AUTH + "google/link",
          AUTH + "register/admin",
          AUTH + "desktop/authorize");
  private static final Set<String> READS =
      Set.of(
          "/api/operations",
          "/api/operations/trip-history",
          "/api/operations/test-history",
          "/api/menu",
          "/api/admin/menu",
          "/api/admin/members",
          "/api/admin/members/page",
          AUTH + "me");
  private static final String SCENARIOS = "/api/admin/demo/scenarios";
  private static final String RUN = SCENARIOS + "/runs/[0-9a-fA-F-]{36}";
  private static final Pattern DETAIL = Pattern.compile("/api/operations/requests/[0-9]+/route");
  private static final Pattern REVIEW_READ = Pattern.compile(SCENARIOS + "(?:/history)?|" + RUN);
  private static final Pattern REVIEW_WRITE =
      Pattern.compile(SCENARIOS + "/(?:runs|history/reset)|" + RUN + "/(?:reset|steps/[A-Z_]+)");
  private static final Pattern EDIT =
      Pattern.compile(
          "/api/admin/(?:members/[0-9]+/(?:approval|google-operator)|menu/[a-zA-Z0-9_-]+)");
  private static final Pattern STATIC =
      Pattern.compile(
          "/assets/[A-Za-z0-9_.-]+|/amo-(?:logo|map)[A-Za-z0-9_.-]+|/amode-map-[A-Za-z0-9_.-]+");

  private StaffRoutes() {}

  static boolean nativeSignIn(String method, String path) {
    return method.equals("POST")
        && (path.equals(AUTH + "desktop/login") || path.equals(AUTH + "desktop/token"));
  }

  static boolean nativeApi(String method, String path) {
    return nativeSignIn(method, path) || management(method, path);
  }

  static boolean browser(String method, String path, boolean adminWeb) {
    if (method.equals("GET")
        && (path.equals("/desktop-sign-in")
            || BROWSER_AUTH_READS.contains(path)
            || STATIC.matcher(path).matches())) {
      return true;
    }
    if (method.equals("POST") && BROWSER_AUTH_WRITES.contains(path)) {
      return true;
    }
    if ((method.equals("GET") && path.equals(AUTH + "me"))
        || (method.equals("POST") && path.equals(AUTH + "logout"))) {
      return true;
    }
    return adminWeb && (method.equals("GET") && path.equals("/") || management(method, path));
  }

  private static boolean management(String method, String path) {
    return switch (method) {
      case "GET" ->
          READS.contains(path)
              || DETAIL.matcher(path).matches()
              || REVIEW_READ.matcher(path).matches();
      case "POST" -> path.equals(AUTH + "logout") || REVIEW_WRITE.matcher(path).matches();
      case "PUT" -> EDIT.matcher(path).matches();
      default -> false;
    };
  }
}
