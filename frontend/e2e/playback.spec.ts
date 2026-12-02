import type { Container } from "pixi.js";
import { expect, test } from "@playwright/test";
import { EpisodeClock } from "../src/tactical/episode";
import { Players } from "../src/tactical/players";
import { InstancedMesh, Matrix4 } from "three";
import type { MatchView } from "../src/MatchCenter";
import { RadarPlayback } from "../src/playback";
import type { Frame } from "../src/session";

// A screencast adds per-frame encoding work to the measurement.
test.use({
  trace: "off",
  deviceScaleFactor: async ({ hasTouch }, use) => {
    await use(hasTouch ? 2 : 1);
  },
});

const point = (x: number, y = 15, heading = 0) => ({
  id: "T1",
  name: "Sable",
  team: "T" as const,
  x,
  y,
  heading,
  status: "",
  visible: [],
  knowledge: [],
});
function frame(
  tick: number,
  agent = point(15),
  options: Partial<Frame> = {},
): Frame {
  return {
    context: "home",
    running: true,
    speed: 1,
    revision: 0,
    sequence: tick,
    hasSave: false,
    ...options,
    world: {
      map: {
        id: "test",
        version: 1,
        name: "",
        author: "",
        width: 100,
        height: 100,
        walls: [{ x: 20, y: 20, w: 10, h: 10 }],
        zones: [],
        spawns: [],
      },
      seed: 42,
      view: "full",
      agents: [agent],
      tick,
      time: tick / 10,
      events: [],
    },
  };
}

test("интерполяция поз, безопасные повороты и границы подтверждённых данных", () => {
  const p = new RadarPlayback();
  p.push(frame(0, point(15, 15, 3.1)), true, 0);
  const one = frame(1, point(17, 15, -3.1));
  p.push(one, true, 100);
  expect(p.sample("T1", 250).x).toBeCloseTo(16);
  expect(Math.abs(p.sample("T1", 250).heading)).toBeCloseTo(Math.PI);
  p.push(one, true, 255); // repeated heartbeat
  expect(p.sample("T1", 275).x).toBeCloseTo(16.5);
  expect(p.sample("T1", 690).x).toBe(17);
  p.push(frame(3, point(25)), true, 710); // missing snapshots and stall
  expect(p.sample("T1", 710).x).toBe(25);
  const across = frame(4, point(25, 35));
  p.push(across, true, 810);
  expect(p.sample("T1", 880).y).toBe(15);
  expect(p.sample("T1", 1015).y).toBe(35);

  const fast = frame(4, point(15, 15), { speed: 4, context: "corners" });
  p.push(fast, true, 1020);
  const turn = frame(8, point(35, 35), { speed: 4, context: "corners" });
  turn.world.motion = {
    startTick: 4,
    tracks: {
      T1: [
        [15, 15, 0],
        [25, 15, 0],
        [35, 15, 0],
        [35, 25, 1.57],
      ],
    },
  };
  p.push(turn, true, 1120);
  expect(p.sample("T1", 1270)).toMatchObject({ x: 35, y: 15 });
  expect(p.sample("T1", 1307.5)).toMatchObject({ x: 35, y: 30 });
  p.push({ ...turn, running: false }, true, 1310);
  expect(p.sample("T1", 1310)).toMatchObject({ x: 35, y: 35 });
  for (const context of ["reset", "loaded"]) {
    p.push(frame(0, point(15), { context }), true, 1320);
    expect(p.sample("T1", 1320).x).toBe(15);
  }
  const fresh = frame(1, point(17), { context: "loaded" });
  p.push(fresh, true, 1400);
  p.push(fresh, false, 1410);
  expect(p.sample("T1", 1410).x).toBe(17);
  p.push(frame(2, point(19), { context: "loaded" }), true, 1500);
  expect(p.sample("T1", 1500).x).toBe(19);
});

test("подтверждённая поза и оружие совпадают в прямом эфире и записи 4× @motion-contract", () => {
  const start = frame(4, point(15), { speed: 4 });
  const end = frame(8, point(19), { speed: 4 });
  const run = { mode: "run", speed: 250, equipped: "Knife", scoped: false } as const;
  const walk = { mode: "walk", speed: 104, equipped: "AWP", scoped: false } as const;
  const crouch = { mode: "crouch", speed: 34, equipped: "AWP", scoped: true } as const;
  const idle = { ...walk, mode: "idle", speed: 0 } as const;
  start.world.agents[0].motionV1 = idle;
  end.world.agents[0].motionV1 = walk;
  end.world.motion = {
    startTick: 4,
    tracks: { T1: [[15, 15, 0], [16, 15, 0], [17, 15, 0], [18, 15, 0]] },
    statesV1: { T1: [idle, run, crouch, idle] },
  };
  const live = new RadarPlayback();
  live.push(start, true, 0);
  live.push(end, true, 100);
  const clip = new EpisodeClock();
  clip.set(start.world, end.world, 4, 0);
  for (const [i, state] of [idle, run, crouch, idle, walk].entries()) {
    expect(live.sample("T1", 200 + 25 * i).motionV1).toEqual(state);
    expect(clip.sample("T1", 25 * i).motionV1).toEqual(state);
  }

  // Inspect the instance matrices submitted to WebGL at those confirmed ticks.
  const players = new Players();
  const match = { effects: [] } as unknown as MatchView;
  const part = (index: number) => {
    const matrix = new Matrix4();
    (players.root.children[index] as InstancedMesh).getMatrixAt(0, matrix);
    return matrix;
  };
  const model = (at: number) => {
    const pose = clip.sample("T1", at);
    players.begin();
    players.add(start.world.agents[0], { ...pose, z: 0 }, clip.displayTick(at), match, true, 1);
    return { head: part(4).elements[13], weaponWidth: part(6).elements[10] };
  };
  const knife = model(25), scoped = model(50), standing = model(100);
  expect(knife.weaponWidth).toBeLessThan(standing.weaponWidth);
  expect(scoped.head).toBeLessThan(standing.head);
  players.dispose();
});

test("радар показывает промежуточные положения между сетевыми снимками", async ({
  page,
  hasTouch,
}, info) => {
  await page.addInitScript(() => {
    const probe = {
      frames: [] as { at: number; cost: number; x: number; y: number }[],
      screen: null as { x: number; y: number } | null,
    };
    Object.assign(window, {
      radarProbe: probe,
      __PIXI_APP_INIT__: (app: any) => {
        const render = app.render.bind(app);
        app.render = () => {
          const before = performance.now();
          render();
          const m = app.stage.getChildByLabel("CT1", true);
          if (!m) return;
          probe.frames.push({
            at: before,
            cost: performance.now() - before,
            x: m.x,
            y: m.y,
          });
          const rect = app.canvas.getBoundingClientRect(),
            pos = m.getGlobalPosition();
          probe.screen = { x: rect.x + pos.x, y: rect.y + pos.y };
        };
      },
    });
  });
  await page.goto("/?screen=lab");
  const radar = page.getByTestId("radar");
  await expect(radar).toHaveAttribute("data-ready", "true");
  const control = (name: string) =>
    page.getByRole("button", { name, exact: true });
  if (await control("Пауза").count()) await control("Пауза").click();
  await page.getByLabel("Seed", {exact:true}).fill("42");
  await control("Сбросить").click();
  await expect(page.getByTestId("tick")).toHaveText("0");
  await control("1×").click();
  await control("Запустить").click();
  await radar.scrollIntoViewIfNeeded();
  await page.waitForFunction(
    () => (window as any).radarProbe.frames.length > 12,
  );
  const report = await page.evaluate(async () => {
    const probe = (window as any).radarProbe;
    probe.frames.length = 0;
    await new Promise((r) => setTimeout(r, 3000));
    const f = probe.frames as {
      at: number;
      cost: number;
      x: number;
      y: number;
    }[];
    const intervals = f
      .slice(1)
      .map((row, i) => row.at - f[i].at)
      .sort((a, b) => a - b);
    const costs = f.map((row) => row.cost).sort((a, b) => a - b);
    const quantile = (v: number[], q: number) =>
      Number(v[Math.floor((v.length - 1) * q)].toFixed(2));
    return {
      pixelRatio: devicePixelRatio,
      frames: f.length,
      fps: ((f.length - 1) * 1000) / (f.at(-1)!.at - f[0].at),
      intervalMedianMs: quantile(intervals, 0.5),
      intervalP95Ms: quantile(intervals, 0.95),
      renderP95Ms: quantile(costs, 0.95),
      intermediate: f.filter(
        (p) => !Number.isInteger(p.x) || !Number.isInteger(p.y),
      ).length,
    };
  });
  console.log("RADAR", info.project.name, JSON.stringify(report));
  await info.attach("Время кадров радара", {
    body: JSON.stringify(report, null, 2),
    contentType: "application/json",
  });
  expect(report.intermediate).toBeGreaterThan(8);
  expect(report.fps).toBeGreaterThan(38);
  expect(report.renderP95Ms).toBeLessThan(16.7);
  // Select using the Pixi marker's actual screen coordinates, while the clock runs.
  const pos = await page.evaluate(() => (window as any).radarProbe.screen);
  if (hasTouch) await page.touchscreen.tap(pos.x, pos.y);
  else await page.mouse.click(pos.x, pos.y);
  await expect(page.getByRole("button", { name: /Atlas/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await control("Пауза").click();
});

test("нажатие выбирает отображаемого игрока при расхождении с последним снимком", async ({
  page,
  hasTouch,
}) => {
  let stream: import("@playwright/test").WebSocketRoute | undefined;
  const first = frame(0, point(51), { speed: 8 });
  first.world.agents.push({
    ...point(35),
    id: "CT1",
    team: "CT",
    name: "Atlas",
  });
  await page.addInitScript(() => {
    Object.assign(window, {
      __PIXI_APP_INIT__: (app: unknown) =>
        Object.assign(window, { testPixi: app }),
    });
  });
  await page.routeWebSocket("**/api/stream**", (route) => {
    stream = route;
    route.send(JSON.stringify({ ...first, context: "warmup", world: { ...first.world, tick: 1 } }));
  });
  // Hold presentation time while delivering two authoritative batches.
  await page.clock.install({ time: new Date("2026-01-01T12:00:00Z") });
  await page.goto("/?screen=lab");
  await expect.poll(() => Boolean(stream)).toBe(true);
  const radar = page.getByTestId("radar");
  await radar.scrollIntoViewIfNeeded();
  await expect.poll(() => page.evaluate(() => Boolean((window as any).testPixi?.stage.getChildByLabel("CT1", true)))).toBe(true);
  // Freeze only after the lazy route and the first Pixi frame have mounted.
  await page.clock.pauseAt(await page.evaluate(() => new Date(Date.now() + 1000).toISOString()));
  stream!.send(JSON.stringify(first));
  await expect(page.getByTestId("tick")).toHaveText("0");
  await page.clock.runFor(100);
  const last = frame(8, point(35), { speed: 8 });
  last.world.agents.push({
    ...point(51),
    id: "CT1",
    team: "CT",
    name: "Atlas",
  });
  last.world.motion = {
    startTick: 0,
    tracks: {
      T1: Array.from({ length: 8 }, (_, i) => [51 - 2 * i, 15, Math.PI]),
      CT1: Array.from({ length: 8 }, (_, i) => [35 + 2 * i, 15, 0]),
    },
  };
  stream!.send(JSON.stringify(last));
  await expect(page.getByTestId("tick")).toHaveText("8");
  await page.clock.runFor(16);
  const hit = await page.evaluate(() => {
    const app = (window as any).testPixi;
    const marker = app.stage.getChildByLabel("CT1", true);
    const rect = app.canvas.getBoundingClientRect(),
      at = marker.getGlobalPosition();
    return { x: at.x + rect.x, y: at.y + rect.y, worldX: marker.x };
  });
  // Latest packet has T1 here. The drawn CT1 is still crossing from the left.
  expect(hit.worldX).toBeLessThan(42);
  if (hasTouch) await page.touchscreen.tap(hit.x, hit.y);
  else await page.mouse.click(hit.x, hit.y);
  await expect(page.getByRole("button", { name: /Atlas/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("пачка пакетов сохраняет каждый поворот и непрерывность смены скорости", () => {
  const p = new RadarPlayback();
  p.push(frame(0, point(10)), true, 0);
  // Model runs along the top of the wall, then down its right-hand side.
  const poses = Array.from({ length: 51 }, (_, i) =>
    i <= 12 ? point(10 + 2 * i) : point(34, 15 + (i - 12) * 2, Math.PI / 2),
  );
  let tick = 0,
    last = p.sample("T1", 0),
    x = last.x,
    y = last.y;
  let held = 0,
    moving = 0;
  for (let ms = 5; ms <= 4800; ms += 5) {
    // Delay three consecutive updates and then deliver them at once.
    const head = Math.min(50, Math.floor(ms / 100));
    if (head % 12 < 5 || head % 12 > 7) {
      while (tick < head) {
        tick++;
        p.push(frame(tick, poses[tick]), true, ms);
      }
    }
    last = p.sample("T1", ms);
    const stride = Math.hypot(last.x - x, last.y - y);
    expect(stride).toBeLessThan(0.106);
    expect(last.x >= 30 || last.y <= 20).toBeTruthy();
    if (ms > 2000) {
      if (stride === 0) held++;
      else moving++;
    }
    x = last.x;
    y = last.y;
  }
  expect(held).toBeLessThan(4);
  expect(moving).toBeGreaterThan(500);
  p.push(frame(tick, poses[tick], { speed: 8 }), true, 4800);
  expect(p.sample("T1", 4800)).toMatchObject({ x, y });
});

test("поворот проходит через серверный узел с непрерывным направлением и безопасным запасом до стены", () => {
  const corners = (wall: boolean) => {
    const p = new RadarPlayback();
    const f = (tick: number, x: number, y: number) => {
      const next = frame(tick, point(x, y), { speed: 4 });
      if (wall) next.world.map.walls = [{ x: 29, y: 14, w: 0.4, h: 0.9 }];
      return next;
    };
    p.push(f(0, 25, 15), true, 0);
    const end = f(4, 29, 19);
    end.world.motion = {
      startTick: 0,
      tracks: {
        T1: [
          [25, 15, 0],
          [27, 15, 0],
          [29, 15, 0],
          [29, 17, Math.PI / 2],
        ],
      },
    };
    p.push(end, true, 100);
    const sample = (ms: number) => ({ ...p.sample("T1", ms) });
    return [sample(249.9), sample(250), sample(250.1)];
  };
  const [left, node, right] = corners(false);
  expect(node).toMatchObject({ x: 29, y: 15 });
  const incoming = Math.atan2(node.y - left.y, node.x - left.x);
  const outgoing = Math.atan2(right.y - node.y, right.x - node.x);
  expect(Math.abs(incoming - outgoing)).toBeLessThan(0.05);
  const [approach, onWall, after] = corners(true);
  expect(left.y).toBeLessThan(15);
  expect(approach.y).toBe(15);
  expect(onWall.x).toBe(29);
  expect(after.y).toBeGreaterThan(15);
});

test("готовые серверные позы отображаются на каждом сигнале экрана 144 Гц", async ({
  page,
}, info) => {
  test.skip(info.project.name !== "desktop");
  await page.addInitScript(() => {
    const nativeRAF = window.requestAnimationFrame.bind(window);
    const clock = {
      enabled: false,
      callbacks: [] as FrameRequestCallback[],
      app: null as any,
    };
    Object.assign(window, {
      testDisplay: clock,
      __PIXI_APP_INIT__: (app: any) => (clock.app = app),
    });
    window.requestAnimationFrame = (cb) => {
      if (!clock.enabled) return nativeRAF(cb);
      clock.callbacks.push(cb);
      return clock.callbacks.length;
    };
  });
  await page.goto("/?screen=lab");
  await expect(page.getByTestId("radar")).toHaveAttribute("data-ready", "true");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  if (await button("Пауза").count()) await button("Пауза").click();
  await button("1×").click();
  await button("Запустить").click();
  await expect
    .poll(async () => Number(await page.getByTestId("tick").innerText()))
    .toBeGreaterThan(5);
  await page.waitForTimeout(500);
  const changed = await page.evaluate(async () => {
    const d = (window as any).testDisplay;
    const tick = document.querySelector('[data-testid="tick"]')!;
    await new Promise<void>((resolve) => {
      const observer = new MutationObserver(() => {
        observer.disconnect();
        resolve();
      });
      observer.observe(tick, {
        childList: true,
        characterData: true,
        subtree: true,
      });
    });
    // Deliver display signals at a known cadence independently of the physical CI display.
    const start = await new Promise<number>((r) =>
      requestAnimationFrame((at) => {
        d.enabled = true;
        r(at);
      }),
    );
    await new Promise((r) => setTimeout(r, 35));
    let n = 0,
      previous = "";
    for (let i = 1; i <= 14; i++) {
      const list = d.callbacks.splice(0);
      for (const cb of list) cb(start + 35 + (i * 1000) / 144);
      const coords = d.app.stage
        .getChildByLabel("players", true)
        .children.map((m: Container) => [m.x, m.y]);
      const fingerprint = JSON.stringify(coords);
      if (i > 1 && fingerprint !== previous) n++;
      previous = fingerprint;
    }
    d.enabled = false;
    for (const cb of d.callbacks.splice(0)) requestAnimationFrame(cb);
    return n;
  });
  await button("Пауза").click();
  expect(changed).toBe(13);
});

test("подтверждённый буфер переживает задержку источника 392 мс без остановки и экстраполяции", () => {
  const playback = new RadarPlayback();
  let tick = 0;
  let previous = 0;
  let smallest = Infinity;
  for (let ms = 0; ms < 4200; ms += 5) {
    while (tick * 100 + (tick >= 15 ? 292 : 0) <= ms) {
      const state = frame(tick, point(15 + tick * 2));
      state.world.map.walls = [];
      playback.push(state, true, ms);
      tick++;
    }
    const x = playback.sample("T1", ms).x;
    if (ms >= 1300 && ms < 1900) smallest = Math.min(smallest, x - previous);
    expect(x).toBeLessThanOrEqual(15 + (tick - 1) * 2);
    previous = x;
  }
  // Nominal movement is 0.1 units per 5 ms. A held pose would be zero.
  expect(smallest).toBeGreaterThan(0.02);
  expect(playback.sample("T1", 8000).x).toBe(15 + (tick - 1) * 2);
});

test("смена скорости сохраняет уже показанный момент полёта гранаты", () => {
  const playback = new RadarPlayback();
  for (let tick = 0; tick <= 8; tick++)
    playback.push(frame(tick, point(tick, 15)), true, tick * 100);
  const before = playback.displayTick(810);
  playback.push(frame(8, point(8, 15), { speed: 8 }), true, 810);
  expect(playback.displayTick(810)).toBeCloseTo(before, 8);
  const accelerated = frame(16, point(16, 15), { speed: 8 });
  accelerated.world.motion = {
    startTick: 8,
    tracks: { T1: Array.from({ length: 8 }, (_, i) => [8 + i, 15, 0]) },
  };
  playback.push(accelerated, true, 900);
  for (const now of [900, 930, 960, 990, 1020]) {
    const tick = playback.displayTick(now);
    expect(tick).toBeGreaterThanOrEqual(before);
    expect(tick).toBeCloseTo(playback.sample("T1", now).x, 7);
  }
});
