import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { expect, test } from "@playwright/test";

test("парные эпизоды атаки и постпланта воспроизводятся в 2.5D", async ({ page }, info) => {
  test.skip(!process.env.ESPORT_TACTICAL_QA || info.project.name !== "desktop", "Нужны WebGL, Mirage и Dust II");
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto("/?screen=tactical-audit");
  for (const phase of ["attack", "plant", "dust2-plant"]) {
    for (const policy of [13, 14]) {
      const file = new URL(`../../docs/r582/episodes/${phase}-v${policy}.json.gz`, import.meta.url);
      const buffer = gunzipSync(readFileSync(file));
      const plant = phase !== "attack";
      await page.locator('input[type="file"]').setInputFiles({ name: "review.json", mimeType: "application/json", buffer });
      await page.getByLabel("Визуализация записи").selectOption("tactical");
      const scene = page.getByTestId("tactical-view");
      await expect(scene).toHaveAttribute("data-ready", "true");
      const slider = page.getByLabel("Кадр записи");
      await slider.focus();
      await slider.press(plant ? "End" : "Home");
      if (phase === "attack") for (let n = 0; n < 18; n++) await slider.press("ArrowRight");
      await expect(slider).toHaveValue(plant ? "47" : "18");
      const final = JSON.parse(buffer.toString()).frames.at(-1).world;
      const who = plant ? final.agents.find((a: {team: string; alive: boolean}) => a.team === "T" && a.alive).id : "T2";
      await page.getByRole("combobox", {name: "Игрок", exact: true}).selectOption(who);
      const audit = page.locator(".episode-audit");
      if (await audit.getAttribute("open") === null) await audit.locator("summary").first().click();
      const order = audit.locator("details").filter({has: page.getByText("Команда IGL", {exact:true})});
      if (await order.getAttribute("open") === null) await order.locator("summary").click();
      if (policy === 14) await expect(order.locator("pre")).toContainText(plant ? "plantDuties" : "attackDuties");
      await scene.screenshot({path: info.outputPath(`${phase}-v${policy}.png`)});
    }
  }
  expect(errors).toEqual([]);
});
