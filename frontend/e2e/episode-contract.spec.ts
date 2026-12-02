import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { expect, test } from "@playwright/test";
import { parseEpisode } from "../src/tactical/parseEpisode";

const legacy = gunzipSync(
  readFileSync(
    new URL("./fixtures/mirage-episode-v1.json.gz", import.meta.url),
  ),
).toString();
const read = () => JSON.parse(legacy);

test("формат v1, стабильный наблюдатель и целостность кадров @motion-contract", () => {
  const clip = read();
  for (const frame of clip.frames)
    for (const a of frame.world.agents) {
      delete a.poseV1;
      a.futurePresentationField = "extension";
    }
  expect(parseEpisode(JSON.stringify(clip)).frames).toHaveLength(2);
  const changes = [
    (c: typeof clip) => {
      c.format = "esport-tactical-episode.2";
    },
    (c: typeof clip) => {
      delete c.frames[1].world.events;
    },
    (c: typeof clip) => {
      c.frames[1].world.tick = c.frames[0].world.tick;
    },
    (c: typeof clip) => {
      c.frames[0].world.match.clubs = [];
    },
    (c: typeof clip) => {
      c.frames[0].world.match.effects = [{}];
    },
    (c: typeof clip) => {
      c.frames[0].world.motion = { startTick: 0, tracks: { T1: [null] } };
    },
    (c: typeof clip) => {
      c.frames[0].world.agents[0].motionV1 = {
        mode: "crouch", speed: -1, equipped: "Knife", scoped: false,
      };
    },
    (c: typeof clip) => {
      const w = c.frames[1].world;
      w.motion = { startTick: w.tick - 1, tracks: {}, statesV1: {
        hidden: [{ mode: "run", speed: 250, equipped: "Knife", scoped: false }],
      } };
    },
    (c: typeof clip) => {
      c.frames[0].world.map.version++;
    },
    (c: typeof clip) => {
      c.frames[0].world.map.id = "de_train";
    },
    (c: typeof clip) => {
      c.frames[0].world.match.rules += "-other";
    },
    (c: typeof clip) => {
      c.frames[1].world.view = "CT";
    },
    (c: typeof clip) => {
      c.frames[0].audit = {};
    },
  ];
  for (const change of changes) {
    const broken = read();
    change(broken);
    expect(() => parseEpisode(JSON.stringify(broken))).toThrow();
  }
});

test("неудачный импорт сохраняет эпизод, отсутствующая сборка сохраняет шкалу", async ({
  page,
}) => {
  const errors: string[] = [],
    urls: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => {
    if (r.url().includes("/api/maps/")) urls.push(new URL(r.url()).pathname);
  });
  await page.goto("/?screen=tactical-audit");
  const input = page.locator('input[type="file"]');
  const upload = (c: unknown) =>
    input.setInputFiles({
      name: "match.json",
      mimeType: "application/json",
      buffer: Buffer.from(JSON.stringify(c)),
    });
  const clip = read();
  clip.build--;
  for (const f of clip.frames) f.world.map.version = clip.build;
  await upload(clip);
  const clock = page.getByLabel("Кадр записи");
  await expect(page.getByRole("status")).toContainText(String(clip.build));
  await expect(page.getByTestId("radar")).toHaveCount(0);
  await page.getByRole("button", { name: "Вперёд", exact: true }).click();
  await expect(clock).toHaveValue("1");
  expect(urls).toContain(`/api/maps/de_mirage/${clip.build}/radar.png`);
  expect(urls).not.toContain("/api/maps/de_mirage/radar.png");
  delete clip.frames[1].world.events;
  await upload(clip);
  await expect(page.getByRole("alert")).toContainText("кадра 2");
  await expect(clock).toHaveValue("1");
  await page.getByRole("button", { name: "Назад", exact: true }).click();
  await expect(clock).toHaveValue("0");
  expect(errors).toEqual([]);
});

test("отписка камеры при удержанном Ctrl и удалении сцены", async ({
  page,
}, info) => {
  test.skip(
    !process.env.ESPORT_TACTICAL_QA || info.project.name !== "desktop",
    "Нужен WebGL и пакет Mirage",
  );
  await page.goto("/?screen=tactical-audit");
  const session = await page.context().newCDPSession(page);
  async function listeners() {
    const { result } = await session.send("Runtime.evaluate", {
      expression: "document",
    });
    const { listeners } = await session.send("DOMDebugger.getEventListeners", {
      objectId: result.objectId!,
    });
    await session.send("Runtime.releaseObject", { objectId: result.objectId! });
    return listeners.filter(
      (e) => e.useCapture && (e.type === "keydown" || e.type === "keyup"),
    ).length;
  }
  const baseline = await listeners();
  await page
    .locator('input[type="file"]')
    .setInputFiles({
      name: "v1.json",
      mimeType: "application/json",
      buffer: Buffer.from(legacy),
    });
  const view = page.getByLabel("Визуализация записи");
  for (let n = 0; n < 5; n++) {
    await view.selectOption("tactical");
    await expect(page.getByTestId("tactical-view")).toHaveAttribute(
      "data-ready",
      "true",
    );
    await page.keyboard.down("Control");
    await view.selectOption("radar");
    await expect(page.getByTestId("radar")).toHaveAttribute(
      "data-ready",
      "true",
    );
    expect(await listeners()).toBe(baseline);
    await page.keyboard.up("Control");
  }
});
