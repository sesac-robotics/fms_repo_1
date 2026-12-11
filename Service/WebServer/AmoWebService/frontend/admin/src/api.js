const storageKey = "amo.staff.session";
let token = null;
let expired = () => {};

export class RequestError extends Error {
  constructor(status) {
    super("Staff API unavailable");
    this.status = status;
  }
}

/** Remove the single-use demo fragment before any third-party login scripts load. */
export function openSession(browser) {
  const { location, history } = browser;
  const code = new URLSearchParams(location.hash.slice(1)).get("demo");
  if (code !== null)
    history.replaceState(null, "", location.pathname + (location.search || ""));
  try {
    if (code !== null) browser.sessionStorage.setItem(storageKey, code);
    return browser.sessionStorage.getItem(storageKey);
  } catch {
    return code;
  }
}

/** Start the session in this tab and register the workspace's expiry handler. */
export function resume(onExpired, browser = window) {
  token = openSession(browser);
  expired = onExpired;
  return Boolean(token);
}

export function isStaff(account) {
  return ["ADMIN", "OPERATOR"].includes(account?.role);
}

/** Save bearer credentials only for a staff response, without persistent storage. */
export function signIn(result, browser = window) {
  if (
    !isStaff(result?.account) ||
    typeof result.token !== "string" ||
    !result.token
  )
    throw new RequestError(403);
  token = result.token;
  try {
    browser.sessionStorage.setItem(storageKey, token);
  } catch {
    // The current tab remains signed in until a refresh.
  }
  return result.account;
}

/** Clear the in-memory token even if session storage has been disabled. */
export function clearSession(browser = window) {
  token = null;
  try {
    browser.sessionStorage.removeItem(storageKey);
  } catch {
    // No other tabs or cookies are involved.
  }
}

async function send(path, { method = "GET", body, signal }, bearer, request) {
  if (
    !/^\/[a-z]/.test(path) ||
    path.includes("\\") ||
    path.split("?")[0].includes("..")
  ) {
    throw new TypeError("Expected a relative staff API path.");
  }
  const deadline = AbortSignal.timeout(12000);
  const headers = { Accept: "application/json" };
  if (bearer) headers.Authorization = "Bearer " + bearer;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await request("/api" + path, {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
    headers,
  });
  if (!response.ok) throw new RequestError(response.status);
  if (response.status === 204) return undefined;
  const value = await response.text();
  return value ? JSON.parse(value) : undefined;
}

/** Send one staff request and reject any late response from an earlier session. */
export async function api(path, options = {}, request = fetch) {
  const owner = token;
  try {
    const value = await send(path, options, owner, request);
    if (owner !== token)
      throw new DOMException("Session changed", "AbortError");
    return value;
  } catch (error) {
    if (owner && owner === token && error.status === 401) expired();
    throw error;
  }
}
