// Builds the single-page app into dist/ with esbuild: one script, one style sheet, and the PDF reader as files of its
// own that are fetched only when a PDF is opened. The names stay the same from one release to the next.
import * as esbuild from "esbuild";
import { copyFileSync, mkdirSync, readFileSync } from "node:fs";

const watch = process.argv.includes("--watch");
mkdirSync("dist/assets", { recursive: true });
copyFileSync("index.html", "dist/index.html");
copyFileSync("node_modules/pdfjs-dist/build/pdf.worker.min.mjs", "dist/assets/pdf.worker.js");
const pdfVersion = JSON.parse(readFileSync("node_modules/pdfjs-dist/package.json", "utf8")).version;
const options = {
  entryPoints: { app: "src/main.tsx", pdf: "src/pdf.ts" },
  bundle: true,
  format: "esm",
  target: ["es2022"],
  outdir: "dist/assets",
  minify: !watch,
  sourcemap: true,
  jsx: "automatic",
  legalComments: "linked",
  define: { "process.env.NODE_ENV": watch ? '"development"' : '"production"', __PDF_VERSION__: JSON.stringify(pdfVersion) },
  logLevel: "info",
};
if (watch) {
  const ctx = await esbuild.context(options);
  await ctx.watch();
} else {
  await esbuild.build(options);
}
