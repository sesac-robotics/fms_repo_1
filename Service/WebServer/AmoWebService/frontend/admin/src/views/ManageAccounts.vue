<script setup>
import { ref, watch, onBeforeUnmount } from "vue";
import { api } from "../api";
import { t } from "../i18n";
import AccountsView from "./AccountsView.vue";

const props = defineProps({ refreshKey: Number });
const rows = ref([]);
const page = ref({ q: "", offset: 0, newest: false, hasMore: false });
const error = ref("");
const loading = ref(false);
let pending;

async function browse(filters = {}) {
  pending?.abort();
  const request = new AbortController();
  pending = request;
  const { q, offset, newest } = { ...page.value, ...filters };
  const params = new URLSearchParams({ q, offset, newest, limit: 50 });
  error.value = "";
  loading.value = true;
  try {
    const result = await api("/admin/members/page?" + params, {
      signal: request.signal,
    });
    if (pending !== request) return;
    rows.value = result.items;
    page.value = { q, offset, newest, hasMore: result.hasMore };
  } catch (failure) {
    if (pending === request) {
      rows.value = [];
      error.value = failure.status === 403 ? "denied" : "error";
    }
  } finally {
    if (pending === request) loading.value = false;
  }
}
watch(
  () => props.refreshKey,
  () => browse(),
  { immediate: true },
);
onBeforeUnmount(() => pending?.abort());
</script>
<template>
  <p v-if="error" role="alert">{{ t(error) }}</p>
  <AccountsView
    :items="rows"
    :page="page"
    :loading="loading"
    @browse="browse"
    @changed="browse()"
  />
</template>
