// Create a local, self-contained interactive review; no server or Steam at playback.
import { build } from "esbuild";
import { readFile, readdir, writeFile } from "node:fs/promises";
import { join, dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const [clipFile, packFolder, output] = process.argv.slice(2);
if (!output)
  throw new Error(
    "Usage: node frontend/export-tactical.mjs clip.json map-package-dir output.html",
  );
const clip = await readFile(clipFile);
const record = JSON.parse(clip);
if (
  !["esport-tactical-review.1", "esport-tactical-episode.1"].includes(
    record.format,
  )
)
  throw new Error("Несовместимая запись");
const entry = `
import React from "react";
import {createRoot} from "react-dom/client";
import Audit from "./src/tactical/Audit";
import { Assets } from "pixi.js";
const data = id => new Blob([Uint8Array.from(atob(document.getElementById(id).textContent), c=>c.charCodeAt(0))]);
async function open() {
  const initial = await new Response(data("clip").stream().pipeThrough(new DecompressionStream("gzip"))).json();
  const radars=Object.fromEntries([...document.querySelectorAll("[data-radar]")].map(e=>[e.dataset.radar,"data:image/png;base64,"+e.textContent]));
  for (const icon of document.querySelectorAll("[data-icon]")) Assets.add({alias:"/scorebot/"+icon.dataset.icon,src:"data:image/svg+xml;base64,"+icon.textContent});
  createRoot(document.getElementById("root")).render(<Audit radars={radars} initial={initial} packages={{normal:data("normal"),mobile:data("mobile")}}/>);
}
open().catch(()=>{document.getElementById("root").textContent="Не удалось открыть локальную запись.";});
`;
const root = dirname(fileURLToPath(import.meta.url));
const built = await build({
  stdin: { contents: entry, loader: "tsx", resolveDir: root },
  absWorkingDir: root,
  bundle: true,
  write: false,
  outdir: "review",
  minify: true,
  jsx: "automatic",
  target: "es2022",
  format: "iife",
  define: {
    "process.env.NODE_ENV": '"production"',
    "import.meta.env.VITE_SERVER_URL": "undefined",
  },
});
const script = built.outputFiles.find((f) => f.path.endsWith(".js")).text;
const style = built.outputFiles.find((f) => f.path.endsWith(".css")).text;
const data = {
  clip: gzipSync(clip),
  normal: await readFile(join(packFolder, "normal.mesh.gz")),
  mobile: await readFile(join(packFolder, "mobile.mesh.gz")),
};
let blocks = Object.entries(data)
  .map(
    ([id, b]) =>
      `<script type="application/octet-stream" id="${id}">${b.toString("base64")}</script>`,
  )
  .join("");
const maps = resolve(
  root,
  "../runtime-data/maps",
  String(record.build),
  record.map,
);
for (const layer of [
  "default",
  ...Object.keys(record.frames[0].world.map.layers ?? {}).filter(
    (k) => k !== "default",
  ),
]) {
  const png = await readFile(
    join(maps, record.map + (layer === "default" ? "" : "_" + layer) + ".png"),
  );
  blocks +=
    '<script type="application/octet-stream" data-radar="' +
    layer +
    '">' +
    png.toString("base64") +
    "</script>";
}
const iconRoot = join(root, "public/scorebot");
for (const file of (await readdir(iconRoot)).filter((name) =>
  name.endsWith(".svg"),
)) {
  blocks +=
    '<script type="application/octet-stream" data-icon="' +
    file +
    '">' +
    (await readFile(join(iconRoot, file))).toString("base64") +
    "</script>";
}
let fonts =
  "/* " +
  (await readFile(join(iconRoot, "NOTICE.txt"), "utf8")).replaceAll("*/", "") +
  " */";
for (const [family, file, license] of [
  ["Oswald", "Oswald-Variable.ttf", "Oswald-OFL.txt"],
  ["Manrope", "Manrope-Variable.ttf", "Manrope-OFL.txt"],
  ["IBM Plex Mono", "IBMPlexMono-Regular.ttf", "IBMPlexMono-OFL.txt"],
]) {
  const fontRoot = join(root, "public/interface/fonts");
  fonts +=
    "/* " +
    (await readFile(join(fontRoot, license), "utf8")).replaceAll("*/", "") +
    " */\n";
  fonts +=
    '@font-face{font-family:"' +
    family +
    '";src:url(data:font/ttf;base64,' +
    (await readFile(join(fontRoot, file))).toString("base64") +
    ");font-weight:100 900}";
}
await writeFile(
  resolve(output),
  `<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Разбор матча CS2</title><style>body{margin:0;background:#121518}*{box-sizing:border-box}${fonts}${style}</style><div id="root"></div>${blocks}<script>${script.replaceAll("</script", "<\\/script")}</script></html>`,
);
