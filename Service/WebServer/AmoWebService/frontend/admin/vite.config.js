import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { readMap } from "./src/mapGeometry.js";

// Only the overview artwork and its metadata ship to the browser.
const cwd = fileURLToPath(new URL("../../../../../maps", import.meta.url));
function exportMap(option) {
  return execFileSync("python3", ["-B", "-m", "amode_map.city", option], {
    cwd,
  });
}
const board = readMap(JSON.parse(exportMap("--metadata")));
const image = exportMap("--overview");
export default defineConfig({
  plugins: [vue()],
  publicDir: false,
  resolve: { alias: { "@maps": cwd } },
  define: {
    __AMODE_MAP__: JSON.stringify(board),
    __AMODE_OVERVIEW__: JSON.stringify(
      "data:image/svg+xml;base64," + image.toString("base64"),
    ),
  },
});
