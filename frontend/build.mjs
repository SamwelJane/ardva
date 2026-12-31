// Builds the single-page app into dist/ with esbuild: one script, one style sheet.
import * as esbuild from "esbuild";
import { copyFileSync, mkdirSync } from "node:fs";

const watch = process.argv.includes("--watch");
mkdirSync("dist/assets", { recursive: true });
copyFileSync("index.html", "dist/index.html");
const options = {
  entryPoints: { app: "src/main.tsx" },
  bundle: true,
  format: "esm",
  target: ["es2022"],
  outdir: "dist/assets",
  minify: !watch,
  sourcemap: true,
  jsx: "automatic",
  legalComments: "linked",
  define: { "process.env.NODE_ENV": watch ? '"development"' : '"production"' },
  logLevel: "info",
};
if (watch) {
  const ctx = await esbuild.context(options);
  await ctx.watch();
} else {
  await esbuild.build(options);
}
