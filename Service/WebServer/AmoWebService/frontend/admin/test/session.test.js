import test from "node:test";
import assert from "node:assert/strict";
import { api, clearSession, openSession, resume, signIn } from "../src/api.js";

test("a launch fragment is stripped and stays in this tab through reloads", () => {
  const store = new Map();
  const browser = {
    location: { hash: "#demo=sample", pathname: "/" },
    history: {
      replaceState(state, title, url) {
        assert.equal(url, "/");
        browser.location.hash = "";
      },
    },
    sessionStorage: {
      setItem: (key, value) => store.set(key, value),
      getItem: (key) => store.get(key),
    },
  };
  assert.equal(openSession(browser), "sample");
  assert.equal(browser.location.hash, "");
  assert.equal(openSession(browser), "sample");
  assert.equal(openSession({ ...browser, sessionStorage: null }), null);
});

function stored(token) {
  const browser = {
    location: { hash: "" },
    sessionStorage: {
      getItem: () => token,
      setItem: (_, value) => {
        token = value;
      },
      removeItem: () => {
        token = null;
      },
    },
  };
  return browser;
}

test("API calls never follow redirects, send cookies or put the key in a URL", async () => {
  const browser = stored("sample");
  assert.ok(resume(() => {}, browser));
  const result = await api("/operations", {}, async (url, options) => {
    assert.equal(url, "/api/operations");
    assert.equal(options.redirect, "error");
    assert.equal(options.credentials, "omit");
    assert.equal(options.cache, "no-store");
    assert.equal(options.headers.Authorization, "Bearer sample");
    return Response.json({ vehicles: [] });
  });
  assert.deepEqual(result, { vehicles: [] });
  for (const badPath of [
    "//other.example/",
    "/auth/../logout",
    "https://other.example",
  ]) {
    await assert.rejects(api(badPath), TypeError);
  }
  clearSession(browser);
});

test("only 401 expires a live session, and responses from earlier identities are ignored", async () => {
  const browser = stored("sample");
  let expired = 0;
  resume(() => expired++, browser);
  const send = (status) => () => new Response("{}", { status });
  await assert.rejects(api("/operations", {}, send(502)), { status: 502 });
  const stale = api("/operations", {}, send(401));
  const late = api("/operations", {}, send(200));
  signIn({ account: { role: "OPERATOR" }, token: "new" }, browser);
  await assert.rejects(stale, { status: 401 });
  await assert.rejects(late, { name: "AbortError" });
  assert.equal(expired, 0);
  await assert.rejects(api("/auth/me", {}, send(401)), { status: 401 });
  assert.equal(expired, 1);
  clearSession(browser);
  assert.equal(openSession(browser), null);
});

test("customer credentials cannot establish a staff session", async () => {
  const browser = stored(null);
  assert.throws(
    () =>
      signIn({ account: { role: "PASSENGER" }, token: "customer" }, browser),
    { status: 403 },
  );
  assert.equal(openSession(browser), null);
  await api(
    "/auth/login",
    { method: "POST", body: { email: "staff@example.invalid" } },
    async (path, options) => {
      assert.equal(path, "/api/auth/login");
      assert.equal(options.headers.Authorization, undefined);
      assert.equal(options.headers["Content-Type"], "application/json");
      assert.equal(JSON.parse(options.body).email, "staff@example.invalid");
      return new Response(null, { status: 204 });
    },
  );
});
