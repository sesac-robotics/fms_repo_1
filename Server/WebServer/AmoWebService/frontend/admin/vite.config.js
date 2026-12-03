import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
import { fileURLToPath } from "node:url";

export default defineConfig({
  plugins: [
    vue(),
    {
      name: "staff-sign-in-page",
      configureServer(server) {
        server.middlewares.use((request, _response, next) => {
          if (request.url?.split("?")[0] === "/desktop-sign-in") {
            request.url = request.url.replace(
              "/desktop-sign-in",
              "/desktop-sign-in.html",
            );
          }
          next();
        });
      },
    },
  ],
  publicDir: fileURLToPath(new URL("../../../../../maps", import.meta.url)),
  build: {
    rollupOptions: {
      input: {
        admin: fileURLToPath(new URL("./index.html", import.meta.url)),
        staffSignIn: fileURLToPath(
          new URL("./desktop-sign-in.html", import.meta.url),
        ),
      },
    },
  },
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": process.env.AMO_STAFF_API_URL || "http://127.0.0.1:18090",
    },
  },
});
