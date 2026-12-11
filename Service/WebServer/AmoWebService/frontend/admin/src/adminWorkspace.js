import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { api, clearSession, isStaff, resume } from "./api";
import { navigation } from "./navigation";
import { preferences } from "./preferences";
import { t } from "./i18n";

/** Bind one staff identity to its own menus, operations poll and server session. */
export function useAdminWorkspace() {
  const user = shallowRef(null);
  const initial = ref(true);
  const data = shallowRef(null);
  const view = ref("overview");
  const error = ref("");
  const busy = ref(false);
  const updated = ref(null);
  const menus = ref([]);
  const menuError = ref("");
  const refreshKey = ref(0);
  const tutorial = ref(false);
  const admin = computed(() => user.value?.role === "ADMIN");
  const menuItems = computed(() =>
    navigation(user.value, menus.value, preferences.locale, t),
  );
  let timer;
  let current;

  function reset() {
    clearTimeout(timer);
    current?.abort();
    current = null;
    clearSession();
    user.value = null;
    data.value = null;
    updated.value = null;
    menus.value = [];
    menuError.value = "";
    view.value = "overview";
    error.value = "";
    busy.value = false;
    tutorial.value = false;
  }

  async function signOut() {
    if (user.value?.demo) return;
    try {
      await api("/auth/logout", { method: "POST" });
      reset();
    } catch {
      if (user.value) error.value = "logoutError";
    }
  }

  async function loadMenus() {
    if (!user.value) return;
    const owner = user.value;
    menuError.value = "";
    try {
      const rows = await api(admin.value ? "/admin/menu" : "/menu");
      if (owner !== user.value) return;
      menus.value = rows;
      if (!menuItems.value.some(({ key }) => key === view.value))
        view.value = menuItems.value[0].key;
    } catch {
      if (user.value === owner) menuError.value = "error";
    }
  }

  async function poll() {
    if (!user.value || current) return;
    clearTimeout(timer);
    const controller = new AbortController();
    current = controller;
    busy.value = true;
    try {
      const snapshot = await api("/operations", { signal: controller.signal });
      if (controller !== current) return;
      data.value = snapshot;
      if (error.value !== "logoutError") error.value = "";
      updated.value = Date.now();
    } catch {
      if (controller !== current) return;
      data.value = null;
      error.value = "offline";
    } finally {
      if (controller === current) {
        busy.value = false;
        current = null;
        timer = setTimeout(poll, 1000);
      }
    }
  }

  function refresh() {
    refreshKey.value++;
    loadMenus();
    poll();
  }

  async function signed(account) {
    if (!isStaff(account)) return reset();
    user.value = account;
    tutorial.value =
      !account.demo && preferences.tutorialEnabled && !preferences.tutorialSeen;
    await Promise.all([loadMenus(), poll()]);
  }

  async function restore() {
    initial.value = true;
    error.value = "";
    try {
      if (resume(reset)) await signed(await api("/auth/me"));
    } catch (failure) {
      if ([401, 403].includes(failure.status)) reset();
      else error.value = "offline";
    } finally {
      initial.value = false;
    }
  }
  onMounted(restore);
  onBeforeUnmount(() => {
    clearTimeout(timer);
    current?.abort();
    current = null;
  });

  return {
    user,
    initial,
    admin,
    menuItems,
    data,
    view,
    busy,
    error,
    updated,
    refresh,
    menus,
    loadMenus,
    menuError,
    tutorial,
    refreshKey,
    signed,
    signOut,
    restore,
  };
}
