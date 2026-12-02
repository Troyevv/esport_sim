import { test, expect } from "@playwright/test";

test("Карьера от выбора базы до общей сохранённой встречи", async ({
  page,
  browser,
}, info) => {
  await page.goto("/");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const press = async (name: string) => {
    const drawer = button("Открыть навигацию");
    if ((await drawer.isVisible()) && await page.locator("aside.sidebar button[aria-label]").evaluateAll((items,label)=>items.some(b=>b.getAttribute("aria-label")===label),name) && !(await button(name).isVisible()))
      await drawer.click();
    if (info.project.use.hasTouch) await button(name).tap();
    else await button(name).click();
  };
  const capture = async (name: string) => {
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      animations: "disabled",
      path: info.outputPath(name + ".png"),
      fullPage: true,
    });
  };
  await expect(
    page.getByRole("heading", { name: "Главное меню" }),
  ).toBeVisible();
  await capture("menu");
  await press("Новая карьера");
  await page.getByLabel("Редакция базы").selectOption("austin-registration/1");
  await page.getByRole("button",{name:"Настроить карьеру",exact:true}).click();
  await page.getByLabel("Имя персонажа").fill("Алексей");
  await page
    .getByLabel("Команда", { exact: true })
    .selectOption({ label: "Vitality" });
  await page.getByLabel("Должность").selectOption("owner");
  await capture("creation");
  await press("Создать карьеру");
  await expect(
    page.getByRole("heading", { name: /^(Кабинет команды|День матча)$/ }),
  ).toBeVisible();
  await capture("career");
  const searchTrigger = button("Глобальный поиск");
  await searchTrigger.focus();
  await page.keyboard.press("Control+k");
  const search = page.getByRole("dialog", {name:"Глобальный поиск"});
  await search.getByRole("textbox").fill("ZywOo");
  await expect(search.locator(".search-result").first()).toBeVisible();
  for (const key of ["Tab","Tab","Shift+Tab"]) {
    await page.keyboard.press(key);
    expect(await search.evaluate(el=>el.contains(document.activeElement))).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(searchTrigger).toBeFocused();
  await press("Состав");
  const carrier = page.getByLabel("Предпочтительный носитель C4");
  const scope = page.getByLabel("Область назначения");
  await carrier.selectOption({label: "ZywOo"});
  await scope.selectOption("depo");
  await expect(carrier.locator("option:checked")).toHaveText("Общее назначение · ZywOo");
  const assigned = await carrier.locator("option").nth(2).getAttribute("value");
  await carrier.selectOption(assigned!);
  await expect(carrier).toHaveValue(assigned!);
  await expect(carrier).toBeEnabled();
  await press("Кабинет");
  await press("Состав");
  await scope.selectOption("depo");
  await expect(carrier).toHaveValue(assigned!);
  await carrier.selectOption("");
  await expect(carrier.locator("option:checked")).toHaveText("Общее назначение · ZywOo");
  const selectRole = page.getByRole("combobox", {name: "Игровая роль", exact: true});
  const side = page.getByRole("combobox", {name: "Сторона", exact: true});
  await side.selectOption("CT");
  await selectRole.selectOption("anchor");
  await expect(selectRole).toHaveValue("anchor");
  await scope.selectOption("default");
  await expect(selectRole).toHaveValue("");
  const teammate = page.getByRole("button", {pressed: false}).and(page.locator(".roster-role-list button")).first();
  const teammateName = await teammate.locator("strong").innerText();
  if (info.project.use.hasTouch) await teammate.tap();
  else await teammate.click();
  await expect(page.locator(".roster-role-list button[aria-pressed=true] strong")).toHaveText(teammateName);
  const secondary = page.getByRole("combobox", {name: "Дополнительная специализация", exact: true});
  const alternate = await secondary.locator("option:not(:checked)").first().getAttribute("value");
  await secondary.selectOption(alternate!);
  await expect(secondary).toHaveValue(alternate!);
  const closer = page.getByRole("combobox", {name: "Closer", exact: true});
  await closer.selectOption({label: teammateName});
  await expect(closer.locator("option:checked")).toHaveText(teammateName);
  const original = page.locator(".roster-role-list button").first();
  if (info.project.use.hasTouch) await original.tap();
  else await original.click();
  const primary = page.getByRole("combobox", {name: "Основная специализация", exact: true});
  await primary.selectOption("rotator");
  await expect(primary).toHaveValue("rotator");
  await scope.selectOption("depo");
  await expect(selectRole).toHaveValue("anchor");
  const management = page.getByLabel("Управление составом");
  await management.selectOption({index: 1});
  await expect(selectRole).toBeDisabled();
  await expect(management).toBeEnabled();
  await management.selectOption("");
  await expect(selectRole).toBeEnabled();
  await expect(selectRole).toHaveValue("anchor");
  await side.selectOption("T");
  await carrier.scrollIntoViewIfNeeded();
  await capture("roster");
  await press("Действия · ZywOo");
  await press("Открыть профиль");
  await expect(page.locator(".club-profile-copy h1")).toHaveText("ZywOo");
  await capture("profile");
  await press("Сравнить игроков");
  const comparison = page.getByRole("dialog", {name: "Сравнить с"});
  await expect(comparison.getByRole("searchbox")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(comparison).toBeHidden();
  await expect(page.getByRole("heading", {name: "История выступлений"})).toBeVisible();
  await press("Характеристики · 58");
  await expect(page.locator(".club-skill-grid .club-meter-row")).toHaveCount(58);
  await capture("skills");
  await press("Глобальный поиск");
  await page
    .getByRole("textbox", {name: "Поиск по карьере"})
    .fill("ZywOo");
  await page.locator(".search-result").filter({ hasText: "ZywOo" }).click();
  await press("Кабинет");
  await press("Открыть письмо");
  await capture("inbox");
  await press("Организация");
  await capture("organization");
  await press("База сцены");
  await capture("scene");
  await press("Настройки");
  await capture("preferences");
  await press("Сохранения");
  await press("Сохранить карьеру");
  await capture("saves");
  await expect(
    page.locator(".cr-save").filter({ hasText: "Слот 1" }),
  ).toBeVisible();
  const peer = await browser.newPage({ baseURL: "http://127.0.0.1:8766" });
  try {
    await peer.goto("/");
    await peer.getByRole("button", { name: "Продолжить карьеру" }).click();
    await press("Продолжить");
    await expect(
      peer.getByRole("button", { name: "В матч-центр" }),
    ).toBeVisible();
    await press("Календарь");
    await page.getByLabel("Показать").selectOption("all");
    await capture("calendar");
    await page
      .getByRole("button", { name: /Протокол/ })
      .first()
      .click();
    await page.getByRole("dialog").getByRole("button", {name:"Статистика", exact:true}).click();
    await expect(page.getByRole("table").locator("tbody tr")).toHaveCount(10);
    await capture("report");
    await press("Закрыть протокол");
    await press("В матч-центр");
    await expect(page.locator(".veto-center, canvas").first()).toBeVisible();
    if (await page.locator(".veto-center").isVisible()) {
      if (await page.getByText("Делегировать оставшиеся ходы", {exact:true}).isVisible()) {
        await page.getByText("Делегировать оставшиеся ходы", {exact:true}).click();
        await press("Капитану");
      }
      await press("Перейти к подготовке");
    }
    await expect(page.locator("canvas").first()).toBeVisible();
    await capture("match");
    const session = (await (await page.request.get("/api/state")).json()).context;
    await page.locator(".mx-score-team.own .profile-action").click();
    await expect(page.locator(".club-profile-hero")).toBeVisible();
    await press("Назад");
    await expect(page.locator(".mx-arena canvas")).toBeVisible();
    expect((await (await page.request.get("/api/state")).json()).context).toBe(session);
    const episode = page.locator(".mx-match-options");
    await episode.locator("summary").click();
    await expect(episode.getByRole("button",{name:"Сохранить эпизод"})).toBeVisible();
    await episode.locator("summary").click();
    await press("Кабинет");
    await press("Сохранения");
    await page
      .locator(".cr-save")
      .filter({ hasText: "Слот 1" })
      .getByRole("button", { name: "Загрузить" })
      .click();
    await expect(peer.locator(".top-date strong")).toHaveText("9 мая 2025 г.");
    await press("← Главное меню");
    await press("Стенд симуляции");
    await expect(
      page.getByTestId("radar"),
    ).toBeVisible();
  } finally {
    await peer.close();
  }
});
