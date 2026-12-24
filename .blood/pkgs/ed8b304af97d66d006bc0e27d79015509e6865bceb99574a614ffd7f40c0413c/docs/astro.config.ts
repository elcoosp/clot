import { readFileSync } from "node:fs";
import cloudflare from "@astrojs/cloudflare";
import { defineConfig } from "astro/config";
import tailwindcss from "@tailwindcss/vite";
import nimbus, {
  defineConfig as defineNimbusConfig,
} from "@cloudflare/nimbus-docs";
import { tableScroll } from "@cloudflare/nimbus-docs/markdown";

const rawBloodGrammar = JSON.parse(
  readFileSync(new URL("./src/grammars/blood.tmLanguage.json", import.meta.url), "utf8"),
);
const bloodLanguage = {
  ...rawBloodGrammar,
  name: "blood",
  aliases: ["Blood"],
};

const nimbusConfig = defineNimbusConfig({
  site: "https://spatter.rvcas.dev",
  title: "Spatter",
  description: "Drizzle-like typed SQL query builder and schema toolkit for Blood.",
  locale: "en",
  homeLabel: "Docs",
  github: "https://github.com/rvcas/spatter",
  editPattern: "https://github.com/rvcas/spatter/edit/main/docs/{path}",
  socialImageAlt: "Spatter — typed SQL query builder for Blood",
  rendering: {
    default: "request",
  },
  agents: {
    mcp: true,
  },
  head: [
    { tag: "meta", attrs: { name: "theme-color", content: "#090909" } },
  ],
  sidebar: {
    items: [
      {
        label: "Get Started",
        items: [
          "getting-started/installation",
          "getting-started/connecting",
          "getting-started/quickstart",
        ],
      },
      {
        label: "Schema",
        items: [
          "schema/tables",
          "schema/ddl",
        ],
      },
      {
        label: "Queries",
        items: [
          "queries/select",
          "queries/projections",
          "queries/operators",
          "queries/insert",
          "queries/update",
          "queries/delete",
          "queries/execution",
        ],
      },
      {
        label: "Databases",
        items: [
          "databases/postgresql",
          "databases/mysql",
          "databases/sqlite",
          "databases/capabilities",
        ],
      },
    ],
  },
});

export default defineConfig({
  output: "server",
  adapter: cloudflare({
    prerenderEnvironment: "node",
    imageService: "compile",
  }),
  session: false,
  markdown: {
    shikiConfig: {
      langs: [bloodLanguage],
    },
  },
  vite: {
    plugins: [tailwindcss()],
  },
  prefetch: {
    prefetchAll: true,
    defaultStrategy: "hover",
  },
  integrations: [
    nimbus(nimbusConfig, {
      rules: {
        "nimbus/frontmatter-shape": "error",
        "nimbus/internal-link": "error",
      },
      markdown: {
        hastPlugins: [tableScroll()],
        features: { headingAttributes: true },
      },
    }),
  ],
});
