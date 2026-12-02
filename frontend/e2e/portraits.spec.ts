import { openLab } from "./openLab";
import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";


test("Ноябрьский срез, доступный флаг и клубная форма", async ({
  page,
}, info) => {
  test.setTimeout(300000);
  await openLab(page);
  await page.getByRole("button", { name: "База сцены", exact: true }).click();
  await expect(page.getByLabel("Пакет и редакция")).toHaveValue(
    "scene-20261125-staff/1",
  );
  await page.getByLabel("Поиск", { exact: true }).fill("ZywOo");
  await page.locator(".db-list").getByRole("button", { name: /ZywOo/ }).click();
  await expect(page.locator(".pf-heading")).toContainText("Mathieu Herbaut");
  await expect(
    page
      .locator(".pf-heading")
      .getByRole("img", { name: "Франция", exact: true }),
  ).toBeVisible();
  await page.locator(".pf-heading").scrollIntoViewIfNeeded();
  await expect(page.locator(".pf-heading img.game-portrait")).toHaveAccessibleName(
    /Team Vitality/, {timeout:180000},
  );
  await expect(
    page.getByText("Rating 3.0", { exact: true }).first(),
  ).toBeVisible();
  await page.locator(".pf-heading").scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("zywoo-profile.png") });
  await page.getByText("Примерочная формы", { exact: true }).click();
  await page.getByLabel("Комплект формы").selectOption({ label: "Astralis" });
  await page.locator(".kit-preview").scrollIntoViewIfNeeded();
  await expect(
    page.locator(".kit-preview img.game-portrait"),
  ).toHaveAccessibleName(/Astralis/,{timeout:120000});
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.locator(".kit-preview").scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("scene-november.png") });
  await page.getByRole("button", { name: "Сравнить комплекты" }).click();
  for (const [i, name] of [
    "Team Vitality",
    "Astralis",
    "Team Falcons",
  ].entries()) {
    await page
      .getByLabel("Команда комплекта " + (i + 1))
      .selectOption({ label: name });
  }
  const comparison = page.getByRole("region", {
    name: "Сравнение формы · ZywOo",
  });
  const faces = comparison.locator('img[src*="/portraits/flame/"]');
  await expect(faces).toHaveCount(3,{timeout:180000});
  const heads = await faces.evaluateAll(nodes => nodes.map(node => new URL((node as HTMLImageElement).src).pathname));
  expect(new Set(heads).size).toBe(1);
  expect(heads[0]).toMatch(/^\/api\/portraits\/flame\/[a-f0-9]{64}\/[a-f0-9]{64}$/);
  for (const name of ["Team Vitality", "Astralis", "Team Falcons"]) {
    await expect(
      comparison.getByRole("img", { name: "ZywOo · условный портрет · " + name }),
    ).toBeVisible();
  }
  await comparison.screenshot({ path: info.outputPath("zywoo-kits.png") });
  await page.getByRole("button", { name: "Один комплект" }).click();
  const organizations = page.getByRole("navigation", { name: "Раздел базы" });
  await organizations.getByRole("button", { name: /^Команды/ }).click();
  await page.getByLabel("Поиск", { exact: true }).fill("Team Vitality");
  await page
    .locator(".db-list")
    .getByRole("button", { name: /Team Vitality/ })
    .click();
  await expect(page.locator(".pf-heading")).toContainText("Игровая эмблема");
  await page.locator(".pf-heading").scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("vitality-profile.png") });
  await page.getByLabel("Поиск", { exact: true }).fill("Acend");
  await page.locator(".db-list").getByRole("button", { name: /Acend/ }).click();
  await expect(page.locator(".pf-heading")).toContainText(
    "Оригинальная эмблема",
  );
  await page.locator(".pf-heading").scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("acend-profile.png") });
});

test("Одна внешность в двух командах и у свободного агента", async ({
  page,
}, info) => {
  await openLab(page);
  await page.getByRole("button", { name: "База сцены", exact: true }).click();
  const pack = (
    await (await page.request.get("/api/database/austin-registration/1")).json()
  ).package;
  const seasonal = (
    await (await page.request.get("/api/database/scene-20261125-clubs/1")).json()
  ).package;
  for (const [k, team] of Object.entries(seasonal.teams) as [string, any][]) {
    if (team.name === "Astralis")
      pack.teams[k] = {
        name: team.name,
        fields: {},
        origin: "model",
        organization: null,
        region: team.region,
        tier: team.tier,
        logo: team.logo,
      };
  }
  pack.id = "portrait-pilot-" + info.project.name;
  pack.title = "Проверка внешности · демонстрационные персонажи";
  const roster = Object.values(pack.rosters).find(
    (r: any) => r.name === "Vitality",
  ) as { players: string[]; team: string };
  const pids = roster.players.slice(0, 2);
  const heads = pids.map((pid, i) => {
    const bytes = readFileSync(
      new URL("./fixtures/portraits/model-" + (i ? "b" : "a") + ".png",import.meta.url),
    );
    const image = "data:image/png;base64," + bytes.toString("base64");
    Object.assign(pack.players[pid], {
      name: "Модель " + (i ? "Б" : "А"),
      photo: null,
      realName: null,
      nationality: null,
      appearance: {
        image,
        author: "EsportSim · демонстрационная внешность",
        source: "https://github.com/Troyevv/esport_sim",
        license: "CC0",
        changes: "Синтетический пример, выделены голова и шея",
      },
    });
    return image;
  });
  const photoPlayer = pack.players[roster.players[2]];
  photoPlayer.name = "Локальная фотография";
  photoPlayer.photo = {...pack.players[pids[0]].appearance, author: "Автор загруженной фотографии"};
  // Python and JS emit the same canonical ordering for this JSON document.
  const canonical = (v: any): any =>
    Array.isArray(v)
      ? v.map(canonical)
      : v && typeof v === "object"
        ? Object.fromEntries(
            Object.keys(v)
              .sort()
              .map((k) => [k, canonical(v[k])]),
          )
        : v;
  const sha256 = createHash("sha256")
    .update(JSON.stringify(canonical(pack)))
    .digest("hex");
  await page.getByLabel("Файл пакета").setInputFiles({
    name: "pilot.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify({ package: pack, sha256 })),
  });
  await expect(page.getByLabel("Пакет и редакция")).toHaveValue(pack.id + "/1");
  await page.getByLabel("Поиск", {exact:true}).fill(photoPlayer.name);
  await page.locator(".db-list").getByRole("button", {name:new RegExp(photoPlayer.name)}).click();
  await expect(page.locator(".pf-heading img").first()).toHaveAttribute("src", heads[0]);
  await expect(page.locator(".pf-heading .pf-credit")).toContainText(photoPlayer.photo.author);
  for (const [i, pid] of pids.entries()) {
    await page
      .getByLabel("Поиск", { exact: true })
      .fill(pack.players[pid].name);
    await page
      .locator(".db-list")
      .getByRole("button", { name: new RegExp(pack.players[pid].name) })
      .click();
    const lab = page.locator(".kit-studio");
    if (
      !(await lab.getAttribute("open")) &&
      !(await lab.locator("select").isVisible())
    )
      await lab.locator("summary").click();
    const portrait = lab.locator(".game-portrait");
    for (const [key, label] of [
      ["first", "Vitality"],
      ["second", "Astralis"],
      ["free", "Свободный агент"],
    ]) {
      await lab.locator("select").selectOption({ label });
      await expect(
        portrait.locator('[data-layer="appearance"]'),
      ).toHaveAttribute("href", heads[i]);
      await expect(portrait).toHaveAccessibleName(
        new RegExp(key === "free" ? "нейтральная" : label),
      );
      if (info.project.name === "desktop")
        await portrait.screenshot({
          path: info.outputPath("pilot-" + i + "-" + key + ".png"),
          omitBackground: true,
        });
    }
  }
  // Change the real roster records in a new revision through the same API
  // used by the editor; the profile must re-resolve its kit on reload.
  const pairs = Object.entries(pack.rosters) as [
    string,
    { name: string; players: string[] },
  ][];
  const [oldId, old] = pairs.find(([, r]) => r.name === "Vitality")!;
  const [newId, next] = pairs.find(([, r]) => r.name === "Falcons")!;
  const pid = pids[0];
  for (const [j, [rid, record]] of [
    [
      oldId,
      { ...old, captain: null, players: old.players.filter((x) => x !== pid) },
    ],
    [
      newId,
      { ...next, captain: null, players: [pid, ...next.players.slice(1)] },
    ],
  ].entries()) {
    const res = await page.request.post(
      "/api/database/" + pack.id + "/" + (j + 1) + "/rosters/" + rid,
      {
        headers: { Origin: new URL(page.url()).origin },
        data: { create: false, record },
      },
    );
    expect(res.ok(), await res.text()).toBeTruthy();
  }
  await page.reload();
  await page.getByRole("button", { name: "База сцены", exact: true }).click();
  await page.getByLabel("Пакет и редакция").selectOption(pack.id + "/3");
  await page.getByLabel("Поиск", { exact: true }).fill("Модель А");
  await page
    .locator(".db-list")
    .getByRole("button", { name: /Модель А/ })
    .click();
  await page.locator(".pf-heading").scrollIntoViewIfNeeded();
  await expect(page.locator(".pf-heading .game-portrait")).toHaveAccessibleName(
    /Falcons/,
  );
  await expect(
    page.locator('.pf-heading [data-layer="appearance"]'),
  ).toHaveAttribute("href", heads[0]);
  await page.getByRole("button",{name:"Студия внешности",exact:true}).click();
  await page.getByRole("button",{name:"Портреты штаба",exact:true}).click();
  await page.getByText("Посадка формы",{exact:true}).click();
  const collar=page.getByRole("slider",{name:"Воротник",exact:true});
  await collar.focus();await collar.press("ArrowRight");
  await expect(collar).toHaveValue("1");
  await page.getByRole("button",{name:"Сохранить изменения",exact:true}).click();
  await expect(page.getByText("Редакция 4 сохранена",{exact:true})).toBeVisible();
  const saved=(await (await page.request.get("/api/database/"+pack.id+"/4")).json()).package;
  expect(Object.values(saved.staff).some((r:any)=>r.portraitFit?.collar===1)).toBeTruthy();
  await page.getByRole("button",{name:"Сбросить посадку",exact:true}).click();
  await page.getByRole("button",{name:"Сохранить изменения",exact:true}).click();
  await expect(page.getByText("Редакция 5 сохранена",{exact:true})).toBeVisible();

});

test("Однокнопочный импорт сохраняет уже подготовленную внешность", async ({
  page,
}, info) => {
  await openLab(page);
  await page.getByRole("button", { name: "База сцены", exact: true }).click();
  const { package: p } = await (
    await page.request.get("/api/database/austin-registration/1")
  ).json();
  const [pid, r] = Object.entries(p.players)[0] as [string, any];
  const bytes = readFileSync(new URL("./fixtures/portraits/model-a.png",import.meta.url));
  r.appearance = {
    image: "data:image/png;base64," + bytes.toString("base64"),
    author: "EsportSim",
    source: "https://github.com/Troyevv/esport_sim",
    license: "CC0",
    changes: "Тестовая модель",
  };
  Object.assign(p, {
    id: "studio-ready-" + info.project.name,
    title: "Готовая внешность · пилот",
    players: { [pid]: r },
    rosters: {},
    teams: {},
    organizations: {},
    history: {},
    staff: {},
  });
  const ordered = (v: any): any =>
    Array.isArray(v)
      ? v.map(ordered)
      : v && typeof v === "object"
        ? Object.fromEntries(
            Object.keys(v)
              .sort()
              .map((k) => [k, ordered(v[k])]),
          )
        : v;
  const sha256 = createHash("sha256")
    .update(JSON.stringify(ordered(p)))
    .digest("hex");
  await page.getByLabel("Файл пакета").setInputFiles({
    name: "studio.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify({ package: p, sha256 })),
  });
  await expect(page.getByLabel("Пакет и редакция")).toHaveValue(p.id + "/1");
  await page.getByText("Студийные портреты", { exact: true }).click();
  await page.getByRole("button", { name: "Пилот · 3 игрока" }).click();
  await expect(page.locator(".db-import-studio")).toContainText("Завершено", {
    timeout: 16000,
  });
  await expect(
    page.locator('.pf-heading [data-layer="appearance"]'),
  ).toHaveAttribute("href", r.appearance.image);
  if (info.project.name === "phone-portrait")
    await page
      .locator(".db-import-studio")
      .screenshot({ path: info.outputPath("studio-import.png") });
});
