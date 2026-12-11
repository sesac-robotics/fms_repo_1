<script setup>
import { useAdminWorkspace } from "./adminWorkspace";
import { t, timeOf } from "./i18n";
import { preferences } from "./preferences";
import Sidebar from "./views/Sidebar.vue";
import OperationsView from "./views/OperationsView.vue";
import SettingsView from "./views/SettingsView.vue";
import TripHistoryView from "./views/TripHistoryView.vue";
import MembersView from "./views/MembersView.vue";
import LogsView from "./views/LogsView.vue";
import LoginView from "./views/LoginView.vue";
import TutorialDialog from "./views/TutorialDialog.vue";
import MenuView from "./views/MenuView.vue";
import ManageAccounts from "./views/ManageAccounts.vue";
import ReferenceView from "./views/ReferenceView.vue";

const {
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
  menuError,
  loadMenus,
  tutorial,
  refreshKey,
  signed,
  signOut,
  restore,
} = useAdminWorkspace();

function finish() {
  tutorial.value = false;
  preferences.tutorialSeen = true;
}
</script>
<template>
  <main v-if="initial" class="sign-in" aria-busy="true">{{ t("busy") }}</main>
  <main v-else-if="!user && error" class="sign-in">
    <section class="sign-card">
      <p role="alert">{{ t(error) }}</p>
      <button @click="restore">{{ t("refresh") }}</button>
    </section>
  </main>
  <LoginView v-else-if="!user" @signed="signed" />
  <div v-else class="shell">
    <Sidebar
      :user="user"
      :menu-items="menuItems"
      :active-item="view"
      @navigate="view = $event"
      @logout="signOut"
    />
    <main class="workspace">
      <div class="topbar">
        <span
          >{{ t(user.demo ? "tenant" : "normalSite")
          }}<template v-if="user.demo"> · {{ t("demo") }}</template></span
        >
        <div class="actions">
          <span v-if="updated && !error" class="state"
            >{{ t("live") }} · {{ timeOf(updated) }}</span
          >
          <button
            type="button"
            @click="
              preferences.theme =
                preferences.theme === 'dark' ? 'light' : 'dark'
            "
          >
            {{ t(preferences.theme === "dark" ? "light" : "dark") }}
          </button>
          <button type="button" :disabled="busy" @click="refresh">
            {{ t("refresh") }}
          </button>
        </div>
      </div>
      <div class="content">
        <h1 v-if="view !== 'settings'">{{ t(view) }}</h1>
        <p v-if="error || menuError" class="panel" role="alert">
          {{ t(error || menuError) }}
        </p>
        <SettingsView
          v-if="view === 'settings'"
          :admin="admin"
          :account="user"
          @menus="view = 'menu'"
          @replay="tutorial = true"
          @linked="user = { ...user, googleLinked: true }"
        />
        <ManageAccounts
          v-else-if="admin && view === 'members'"
          :refresh-key="refreshKey"
        />
        <MenuView
          v-else-if="admin && view === 'menu'"
          :items="menus"
          @changed="loadMenus"
        />
        <ReferenceView v-else-if="view === 'codes'" />
        <p v-else-if="!data && !error" role="status">{{ t("busy") }}</p>
        <template v-else-if="data">
          <OperationsView v-if="view === 'overview'" :data="data" />
          <TripHistoryView
            v-else-if="
              view === 'trips' ||
              (view === 'scenarioReview' && admin && user.demo)
            "
            :key="'history-' + view"
            :data="data"
            :refresh-key="refreshKey"
            :review="view === 'scenarioReview'"
          />
          <MembersView
            v-else-if="view === 'customers'"
            :requests="data.requests"
          />
          <LogsView
            v-else-if="view === 'logs' || view === 'tests'"
            :key="'activity-' + view"
            :data="data"
            :admin="admin"
            :tests="view === 'tests'"
            :refresh-key="refreshKey"
          />
        </template>
      </div>
    </main>
    <TutorialDialog v-if="tutorial" @finish="finish" />
  </div>
</template>
