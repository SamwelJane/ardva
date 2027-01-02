// Builds the single-page app into dist/ with esbuild: one script, one style sheet, and the PDF reader and the code
// reader as files of their own that are fetched only when a PDF is opened or the camera is switched on. The names stay the same from one release to the next.
import * as esbuild from "esbuild";
import { copyFileSync, cpSync, mkdirSync, readFileSync } from "node:fs";

const watch = process.argv.includes("--watch");
mkdirSync("dist/assets", { recursive: true });
cpSync("src/brand", "dist/assets/brand", { recursive: true });  // the platform's logo and its round mark
copyFileSync("index.html", "dist/index.html");
const reader = "node_modules/pdfjs-dist";
copyFileSync(`${reader}/legacy/build/pdf.worker.min.mjs`, "dist/assets/pdf.worker.js");
// What the reader fetches when a file needs it: fonts that are not in the file, Asian character tables, scan formats.
for (const folder of ["cmaps", "standard_fonts"]) cpSync(`${reader}/${folder}`, `dist/assets/pdfjs/${folder}`, { recursive: true });
mkdirSync("dist/assets/pdfjs/wasm", { recursive: true });
for (const name of ["jbig2_nowasm_fallback.js", "openjpeg_nowasm_fallback.js", "LICENSE_JBIG2", "LICENSE_OPENJPEG", "LICENSE_PDFJS_JBIG2", "LICENSE_PDFJS_OPENJPEG"]) copyFileSync(`${reader}/wasm/${name}`, `dist/assets/pdfjs/wasm/${name}`);
const pdfVersion = JSON.parse(readFileSync("node_modules/pdfjs-dist/package.json", "utf8")).version;
const options = {
  entryPoints: { app: "src/main.tsx", pdf: "src/pdf.ts", scanner: "src/scanner.ts" },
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
