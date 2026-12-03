// build.mjs: bundles each interop file (one per JavaScript widget) into SwissArmyBench.Web/wwwroot/js/.
//
//   node interop/build.mjs [node_modules folder]
//
// The widgets are the npm packages blazor/package.json pins: AG Grid, Monaco, Plotly, Vega and Mermaid. They are
// read from blazor/node_modules (run `npm ci` in blazor/ first), or the folder given.
import * as path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import { existsSync } from "node:fs";

const here = path.dirname(fileURLToPath(import.meta.url));
const modules = path.resolve(process.argv[2] ?? path.join(here, "..", "node_modules"));
const esbuild = createRequire(path.join(modules, "noop.js"))("esbuild");
const out = path.join(here, "..", "SwissArmyBench.Web", "wwwroot", "js");

const entries = {
  shell: "shell.js",
  // The beta log's page events (errors, .NET's, reloads, navigation, click timings), loaded before Blazor.
  pageLog: "pageLog.js",
  agGrid: "agGrid.js",
  codeEditor: "codeEditor.js",
  plotly: "plotly.js",
  vega: "vega.js",
  mermaid: "mermaid.js",
  picture: "picture.js",
  // The agent's app_snapshot: the page draws the area asked for and sends the PNG.
  snapshot: "snapshot.js",
  // What this window shows, read for the agent's app_screen (Layout/ScreenReporter).
  screen: "screen.js",
  // A pane dock's pointer capture and pane boxes (Components/PaneDock).
  paneDock: "paneDock.js",
  // A file saved from an answer's bytes (Export to Power BI's zip).
  files: "files.js",
  // The Excel canvas's built sheet: its charts placed over their anchor cells (Pages/Accounting).
  workbook: "workbook.js",
  workbench: "workbench.js",
  board: "board.js",
  textBoxes: "textBoxes.js",
  tour: "tour.js",
  appKeys: "appKeys.js",
  // The Collaboration panel: its place, Ctrl+Shift+M, the composer's keys and pictures, code blocks coloured.
  collaboration: "collaboration.js",
  // A text document's tab: the Markdown reader, the walled-off preview frame, source beside preview.
  documents: "documents.js",
  // Settings' section list: the jump to a box and the mark on the one in view.
  settings: "settings.js",
  // Monaco's own worker (the editor's tokens and folding off the page's thread), beside codeEditor.js.
  "editor.worker": path.join(modules, "monaco-editor", "esm", "vs", "editor", "editor.worker.js"),
  // TypeScript's language service (a code app's files, a data notebook's TypeScript cells), beside it.
  "ts.worker": path.join(modules, "monaco-editor", "esm", "vs", "language", "typescript", "ts.worker.js"),
};

const started = Date.now();
await esbuild.build({
  // A widget's file not written yet is left out (the pages that need it say so).
  entryPoints: Object.fromEntries(
    Object.entries(entries)
      .map(([name, file]) => [name, path.isAbsolute(file) ? file : path.join(here, file)])
      .filter(([, file]) => existsSync(file)),
  ),
  bundle: true,
  format: "esm",
  target: "es2022",
  outdir: out,
  nodePaths: [modules],
  loader: { ".ttf": "file" },
  minify: true,
  logLevel: "warning",
});
console.log(`Built blazor interop into ${out} in ${Date.now() - started} ms.`);
