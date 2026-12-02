import { expect, test } from "@playwright/test";
import { writeFile, readFile, mkdir } from "node:fs/promises";
import { join } from "node:path";
import { performance } from "node:perf_hooks";
import { openLab, resetLab } from "./openLab";

test.afterEach(async ({ request, baseURL }, info) => {
  if (process.env.ESPORT_TACTICAL_MAPS && info.status !== "skipped")
    await resetLab(request, baseURL!);
});

test.use({
  trace: "off",
  deviceScaleFactor: async ({ hasTouch }, use) => use(hasTouch ? 2 : 1),
});
if (process.env.ESPORT_TACTICAL_MAPS)
  test("реальные матчи · кадры, этажи и профиль всех карт", async ({
    page,
    browser,
  }, info) => {
    test.setTimeout(600000);
    page.setDefaultTimeout(15000);
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => {
      if (m.type() === "error" && /THREE.WebGLProgram/.test(m.text()))
        errors.push(m.text());
    });
    let bytes = 0;
    page.on("websocket", (ws) =>
      ws.on("framereceived", ({ payload }) => {
        bytes += Buffer.byteLength(payload);
      }),
    );
    await page.addInitScript(() => {
      const w = window as unknown as { frames3d: number[] };
      w.frames3d = [];
      // The depth/color compositing quad submits an indexed draw even on an empty floor.
      const realRAF = window.requestAnimationFrame.bind(window);
      let at = 0;
      window.requestAnimationFrame = (cb) =>
        realRAF((t) => {
          at = t;
          cb(t);
        });
      const gl = WebGL2RenderingContext.prototype,
        draw = gl.drawElements;
      gl.drawElements = function (...args) {
        if (
          at &&
          w.frames3d.at(-1) !== at &&
          this.canvas instanceof HTMLCanvasElement &&
          this.canvas.closest(".tactical-surface")
        )
          w.frames3d.push(at);
        return draw.apply(this, args);
      };
    });
    const dir = process.env.TACTICAL_ARTIFACTS ?? info.outputDir;
    const output = join(dir, info.project.name);
    await mkdir(output, { recursive: true });
    const state = async () =>
      await (await page.request.get("/api/state")).json();
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    const browserCDP = await browser.newBrowserCDPSession();
    const sys = await browserCDP.send("SystemInfo.getInfo");
    const cpu = async () => {
      const { processInfo } = await browserCDP.send(
        "SystemInfo.getProcessInfo",
      );
      let rssMiB = 0;
      for (const p of processInfo) {
        try {
          rssMiB +=
            Number(
              (await readFile("/proc/" + p.id + "/status", "utf8")).match(
                /^VmRSS:\s+(\d+)/m,
              )?.[1] ?? 0,
            ) / 1024;
        } catch {
          /* Process exited. */
        }
      }
      return {
        cpu: processInfo.reduce((s, p) => s + p.cpuTime, 0),
        gpuProcessCpu: processInfo
          .filter((p) => p.type.toLowerCase() === "gpu")
          .reduce((s, p) => s + p.cpuTime, 0),
        rssMiB,
      };
    };
    const pageCDP = await page.context().newCDPSession(page);
    await openLab(page);
    const reports = [];
    const maps = (await (await page.request.get("/api/maps")).json()).filter(
      (m: { id: string }) => m.id !== "depo",
    );
    const filter = process.env.TACTICAL_MAP;
    const installed = maps.map((m: { id: string }) => m.id).sort();
    if (filter) expect(installed).toContain(filter);
    else
      expect(installed).toEqual([
        "de_ancient",
        "de_anubis",
        "de_cache",
        "de_dust2",
        "de_inferno",
        "de_mirage",
        "de_nuke",
        "de_train",
        "de_vertigo",
      ]);
    for (const map of maps.filter(
      (m: { id: string }) => !filter || m.id === filter,
    )) {
      await test.step(map.name, async () => {
        if ((await state()).world.match) {
          await page.getByText("Новый сценарий", { exact: true }).click();
          await button("Стенд R0").click();
        }
        await page
          .getByRole("combobox", { name: "Карта", exact: true })
          .selectOption(map.id);
        await button("Открыть матч BO1").click();
        const view = page.getByLabel("Визуализация матча");
        await view.selectOption("radar");
        await expect(page.getByTestId("radar")).toHaveAttribute(
          "data-ready",
          "true",
        );
        await button("8×").click();
        await button("Запустить").click();
        await expect
          .poll(async () => (await state()).world.tick)
          .toBeGreaterThan(150);
        await button("1×").click();
        await expect.poll(async () => (await state()).speed).toBe(1);
        const radarStart = await state(),
          radarBytes = bytes,
          radarTime = performance.now();
        await page.waitForTimeout(2500);
        const radarEnd = await state(),
          radarSeconds = (performance.now() - radarTime) / 1000;
        const radarTicksPerSec =
          (radarEnd.world.tick - radarStart.world.tick) / radarSeconds;
        const radarWsBytesPerSec = (bytes - radarBytes) / radarSeconds;
        await button("Пауза просмотра").click();
        await expect.poll(async () => (await state()).running).toBe(false);
        const paused = await state();
        const radar = page.getByTestId("radar");
        const viewport = page
          .locator(".mx-radar-viewport")
          .filter({ has: radar });
        const radarBox = await radar.boundingBox();
        const viewportBox = await viewport.boundingBox();
        expect(
          Math.abs(radarBox!.height - viewportBox!.height),
        ).toBeLessThanOrEqual(2);
        await radar.screenshot({ path: join(output, map.id + "-2d.png") });
        await page.evaluate(() => {
          performance.clearResourceTimings();
          (window as any).frames3d.length = 0;
        });
        const start = performance.now();
        await view.selectOption("tactical");
        const tactical = page.getByTestId("tactical-view");
        await expect(tactical).toHaveAttribute("data-ready", "true");
        await tactical.scrollIntoViewIfNeeded();
        await page.waitForFunction(() => (window as any).frames3d.length > 0);
        const loadMs = performance.now() - start;
        await tactical.screenshot({ path: join(output, map.id + ".png") });
        if (paused.world.map.layers?.lower) {
          await button("Настройки камеры").click();
          await page.getByLabel("Этаж", { exact: true }).selectOption("lower");
          await button("Закрыть").click();
          await tactical.screenshot({
            path: join(output, map.id + "-lower.png"),
          });
          await button("Настройки камеры").click();
          await page
            .getByLabel("Этаж", { exact: true })
            .selectOption("default");
          await button("Закрыть").click();
          await tactical.screenshot({
            path: join(output, map.id + "-upper.png"),
          });
          await button("Настройки камеры").click();
          await page.getByLabel("Этаж", { exact: true }).selectOption("auto");
          await button("Закрыть").click();
        }
        expect((await state()).world).toEqual(paused.world);
        await button("1×").click();
        await button("Запустить").click();
        await tactical.scrollIntoViewIfNeeded();
        await page.waitForTimeout(500);
        await page.evaluate(() => {
          (window as any).frames3d.length = 0;
        });
        const first = await state(),
          p0 = await cpu(),
          b0 = bytes,
          time = performance.now();
        await page.waitForTimeout(3500);
        const elapsedS = (performance.now() - time) / 1000,
          p1 = await cpu(),
          last = await state();
        const samples = await page.evaluate(
          () => (window as any).frames3d.slice() as number[],
        );
        expect(samples.length).toBeGreaterThan(2);
        const intervals = samples
          .slice(1)
          .map((v: number, i: number) => v - samples[i])
          .sort((a: number, b: number) => a - b);
        const heap = await pageCDP.send("Runtime.getHeapUsage");
        const resource = await page.evaluate(
          (id) =>
            performance
              .getEntriesByType("resource")
              .filter(
                (e) =>
                  e.name.includes("/" + id + "/tactical/") &&
                  e.name.endsWith(".mesh.gz"),
              )
              .at(-1)
              ?.toJSON(),
          map.id,
        );
        expect(resource?.encodedBodySize).toBeGreaterThan(0);
        reports.push({
          map: map.id,
          project: info.project.name,
          radarTicksPerSec,
          radarWsBytesPerSec,
          loadMs,
          fps: ((samples.length - 1) * 1000) / (samples.at(-1)! - samples[0]),
          p95Ms: intervals[Math.ceil(intervals.length * 0.95) - 1],
          browserCpuCores: (p1.cpu - p0.cpu) / elapsedS,
          gpuProcessCpuCores: (p1.gpuProcessCpu - p0.gpuProcessCpu) / elapsedS,
          browserSummedRssMiB: p1.rssMiB,
          jsHeapMiB: heap.usedSize / 1048576,
          wsBytesPerSec: (bytes - b0) / elapsedS,
          ticksPerSec: (last.world.tick - first.world.tick) / elapsedS,
          packageBytes: resource?.encodedBodySize,
          gpu: sys.gpu.auxAttributes?.glRenderer,
        });
        await writeFile(
          join(output, "metrics.json"),
          JSON.stringify(reports, null, 2),
        );
        if (
          info.project.name === "desktop" &&
          ["de_mirage", "de_inferno", "de_nuke"].includes(map.id)
        ) {
          const folder = join(output, map.id + "-frames");
          await mkdir(folder, { recursive: true });
          await button("4×").click();
          await tactical.scrollIntoViewIfNeeded();
          const stamps = [];
          for (let i = 0; i < 24; i++) {
            stamps.push(performance.now());
            await tactical.screenshot({
              path: join(folder, String(i).padStart(3, "0") + ".png"),
            });
          }
          await writeFile(join(folder, "times.json"), JSON.stringify(stamps));
        }
        await button("Пауза просмотра").click();
        await view.selectOption("radar");
      });
    }
    expect(errors).toEqual([]);
  });
