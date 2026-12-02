import { expect, test } from "@playwright/test";
import { touchCamera } from "./touchCamera";
import { openLab, resetLab } from "./openLab";

test.afterEach(async ({ request, baseURL }, info) => {
  if (process.env.ESPORT_TACTICAL_QA && info.status !== "skipped")
    await resetLab(request, baseURL!);
});

test("Mirage · общий матч в 2D и 2.5D @tactical", async ({
  page,
  hasTouch,
}, info) => {
  test.skip(
    !process.env.ESPORT_TACTICAL_QA,
    "Требуется локально конвертированный Mirage",
  );
  test.setTimeout(120000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const state = async () => await (await page.request.get("/api/state")).json();
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await openLab(page);
  await expect(page.getByTestId("connection")).toContainText("На связи");
  if ((await state()).world.match) {
    await page.getByText("Новый сценарий", { exact: true }).click();
    await button("Стенд R0").click();
  }
  await page
    .getByRole("combobox", { name: "Карта", exact: true })
    .selectOption("de_mirage");
  await button("Открыть матч BO1").click();
  await button("8×").click();
  await button("Запустить").click();
  await expect
    .poll(async () => (await state()).world.tick)
    .toBeGreaterThan(110);
  await button("Пауза просмотра").click();
  await expect.poll(async () => (await state()).running).toBe(false);
  const before = await state();
  const view = page.getByLabel("Визуализация матча");
  await view.selectOption("tactical");
  const tactical = page.getByTestId("tactical-view");
  await expect(tactical).toHaveAttribute("data-ready", "true");
  await expect(page.getByTestId("radar")).toHaveCount(0);
  await tactical.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("mirage.png") });
  if (hasTouch) await touchCamera(page, "tactical-view");
  await button("Увеличить карту").click();
  await button("Настройки камеры").click();
  await button("Повернуть влево").click();
  await button("Закрыть").click();
  await tactical.screenshot({ path: info.outputPath("mirage-detail.png") });
  expect(
    await page.evaluate(
      () =>
        document.documentElement.scrollWidth -
        document.documentElement.clientWidth,
    ),
  ).toBeLessThanOrEqual(1);
  await view.selectOption("radar");
  await expect(page.getByTestId("radar")).toHaveAttribute("data-ready", "true");
  await expect(tactical).toHaveCount(0);
  const after = await state();
  expect(after.world).toEqual(before.world);
  expect(after.revision).toBe(before.revision);
  await page.route("**/*.mesh.gz", (route) => route.fulfill({ status: 404 }));
  await view.selectOption("tactical");
  await expect(view).toHaveValue("radar");
  await expect(
    page.getByRole("status").filter({ hasText: "2.5D недоступен" }),
  ).toBeVisible();
  await page.unroute("**/*.mesh.gz");
  await view.selectOption("tactical");
  await expect(tactical).toHaveAttribute("data-ready", "true");
  await tactical
    .locator("canvas")
    .first()
    .evaluate((canvas) => {
      const gl = (canvas as HTMLCanvasElement).getContext("webgl2");
      const loss = gl?.getExtension("WEBGL_lose_context");
      if (!loss)
        throw new Error("В тестовом Chromium недоступна проверка потери WebGL");
      loss.loseContext();
    });
  await expect(view).toHaveValue("radar");
  await expect(page.getByTestId("radar")).toHaveAttribute("data-ready", "true");
  await expect(
    page.getByRole("status").filter({ hasText: "Потерян контекст WebGL" }),
  ).toBeVisible();
  expect((await state()).revision).toBe(before.revision);
  expect(errors).toEqual([]);
});

if (process.env.ESPORT_TACTICAL_QA)
  test("запись, восстановление соединения и карта перерыва", async ({
    page,
  }, info) => {
    test.skip(info.project.name !== "desktop", "Общий серверный сценарий");
    test.setTimeout(150000);
    page.setDefaultTimeout(15000);
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    let connections = 0,
      disconnect: (() => void) | undefined;
    await page.routeWebSocket("**/api/stream**", (socket) => {
      const server = socket.connectToServer();
      connections++;
      disconnect = () => {
        server.close();
        socket.close({ code: 1001 });
      };
    });
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    const state = async () =>
      await (await page.request.get("/api/state")).json();
    await openLab(page);
    if ((await state()).world.match) {
      await page.getByText("Новый сценарий", { exact: true }).click();
      await button("Стенд R0").click();
    }
    await page
      .getByRole("combobox", { name: "Карта", exact: true })
      .selectOption("de_mirage");
    await button("Открыть матч BO1").click();
    const view = page.getByLabel("Визуализация матча");
    await view.selectOption("tactical");
    const ready = () =>
      expect(page.getByTestId("tactical-view")).toHaveAttribute(
        "data-ready",
        "true",
      );
    await ready();
    await button("Сохранить").click();
    const menu = page.locator(".mx-match-options");
    await menu.locator("summary").click();
    await button("Записать фрагмент · до 3 мин").click();
    await menu.locator("summary").click();
    await button("8×").click();
    await button("Запустить").click();
    await expect
      .poll(async () => (await state()).world.tick)
      .toBeGreaterThan(110);
    await button("Пауза просмотра").click();
    await expect.poll(async () => (await state()).running).toBe(false);
    const recordingConnection = connections;
    disconnect!();
    await expect.poll(() => connections).toBeGreaterThan(recordingConnection);
    await ready();
    await menu.locator("summary").click();
    await button("Завершить запись").click();
    await button("Посмотреть запись").click();
    const slider = page.getByLabel("Кадр записи");
    await expect(slider).toBeVisible();
    await button("Вперёд").click();
    expect(Number(await slider.inputValue())).toBe(1);
    await page.getByLabel("Скорость записи").selectOption("4");
    await button("Воспроизвести").click();
    await expect
      .poll(async () => Number(await slider.inputValue()))
      .toBeGreaterThan(1);
    const recorded = page.getByLabel("Визуализация записи");
    await recorded.selectOption("radar");
    await expect(page.getByTestId("radar")).toHaveAttribute(
      "data-ready",
      "true",
    );
    await recorded.selectOption("tactical");
    await ready();
    await expect(page.locator(".episode-audit")).toHaveCount(0);
    await button("Вернуться в матч").click();
    const before = await state(),
      count = connections;
    disconnect!();
    await expect.poll(() => connections).toBeGreaterThan(count);
    await ready();
    expect((await state()).world.tick).toBe(before.world.tick);
    await button("Загрузить").click();
    await expect.poll(async () => (await state()).world.tick).toBe(0);
    await ready();
    await button("Запросить тайм-аут").click();
    await expect(
      page.getByRole("region", { name: "Тактический перерыв" }),
    ).toBeVisible();
    await page.getByText("Карта тайм-аута", { exact: true }).click();
    await view.selectOption("radar");
    await expect(page.getByTestId("radar")).toHaveAttribute(
      "data-ready",
      "true",
    );
    await view.selectOption("tactical");
    await ready();
    expect((await state()).world.match.phase).toBe("timeout");
    expect(errors).toEqual([]);
  });

if (process.env.ESPORT_TACTICAL_QA)
  test("2.5D следует за картой серии BO3", async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "Общий сценарий серии");
    test.setTimeout(210000);
    page.setDefaultTimeout(15000);
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    const state = async () =>
      await (await page.request.get("/api/state")).json();
    await openLab(page);
    // A preceding scenario may leave the bench open. Use the same versioned command as the lab.
    await resetLab(page.request, page.url());
    await page.getByLabel("Формат матча").selectOption("3");
    await button("Начать вето BO3").click();
    await page.getByText("Делегировать оставшиеся ходы").click();
    await button("Капитану").click();
    await button("Перейти к подготовке").click();
    await page.getByLabel("Визуализация матча").selectOption("tactical");
    await expect(page.getByTestId("tactical-view")).toHaveAttribute(
      "data-ready",
      "true",
    );
    const first = (await state()).world.map.id;
    await button("Быстро").click();
    await button("Запустить").click();
    const next = page.getByRole("button", { name: /Подготовка к карте 2/ });
    await expect(next).toBeVisible({ timeout: 160000 });
    await next.click();
    await expect(page.getByTestId("tactical-view")).toHaveAttribute(
      "data-ready",
      "true",
    );
    expect((await state()).world.map.id).not.toBe(first);
    await expect(page.getByTestId("radar")).toHaveCount(0);
  });
