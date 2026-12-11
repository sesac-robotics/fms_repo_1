<script setup>
import { t } from "../i18n";
import { overviewSites } from "../mapGeometry";

const sites = overviewSites(__AMODE_MAP__);

// The full location code is still available in the trip list and accessible name.
function name(id) {
  const full = t(id);
  return full.endsWith(" " + id) ? full.slice(0, -id.length - 1) : full;
}
</script>

<template>
  <g
    v-for="site in sites"
    :key="site.id"
    :data-place="site.id"
    :aria-label="t(site.id)"
    :transform="`translate(${site.x} ${site.y})`"
  >
    <g v-if="site.kind === 'stop'">
      <circle r="10" fill="#fff" stroke="#26786a" stroke-width="4" />
      <circle r="4" fill="#26786a" />
    </g>
    <text
      :y="site.labelY"
      text-anchor="middle"
      dominant-baseline="central"
      font-size="23"
      font-weight="680"
      :fill="site.kind === 'stop' ? '#253e4a' : '#346757'"
      stroke="#f9fdfb"
      paint-order="stroke"
      stroke-linejoin="round"
      stroke-width="7"
    >
      {{ name(site.id) }}
    </text>
  </g>
</template>

<style scoped>
@container (max-width: 435px) {
  text {
    font-size: 30px;
    stroke-width: 8px;
  }
}
</style>
