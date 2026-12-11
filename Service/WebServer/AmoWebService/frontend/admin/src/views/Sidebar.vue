<script setup>
import { preferences } from "../preferences";
import { t } from "../i18n";
import light from "@maps/amo-logo-light.png";
import dark from "@maps/amo-logo-dark.png";
defineProps({
  user: { type: Object, required: true },
  menuItems: { type: Array, required: true },
  activeItem: { type: String, required: true },
});
defineEmits(["navigate", "logout"]);
</script>
<template>
  <aside class="sidebar">
    <span class="brand"
      ><img :src="preferences.theme === 'dark' ? dark : light" alt="AMO"
    /></span>
    <p class="muted">{{ t("admin") }}</p>
    <nav :aria-label="t('admin')">
      <button
        v-for="item in menuItems"
        :key="item.key"
        type="button"
        :aria-current="activeItem === item.key ? 'page' : undefined"
        @click="$emit('navigate', item.key)"
      >
        {{ item.label }}
      </button>
    </nav>
    <section class="account">
      <strong>{{ user.name }}</strong>
      <small>{{ t(user.role) }}</small>
      <button
        v-if="!user.demo"
        type="button"
        class="quiet"
        @click="$emit('logout')"
      >
        {{ t("logout") }}
      </button>
    </section>
  </aside>
</template>
