import { defineConfig } from "cf/config";

export default defineConfig({
  worker: {
    name: "spatter",
    compatibilityDate: "2026-12-23",
    compatibilityFlags: ["nodejs_compat"],
    assets: {
      notFoundHandling: "none",
    },
  },
});
