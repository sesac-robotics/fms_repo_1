import { createApp } from "vue";
import App from "./App.vue";
import DesktopSignIn from "./views/DesktopSignIn.vue";
import "./theme.css";
import "./layout.css";
import "./components.css";
import "./dashboard.css";
const desktop = ["/desktop-sign-in", "/desktop-sign-in.html"].includes(
  location.pathname,
);
createApp(desktop ? DesktopSignIn : App).mount("#app");
