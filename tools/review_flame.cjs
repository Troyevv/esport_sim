// Exercise a disposable running career through the same controls as the manager.
const { chromium } = require("../frontend/node_modules/playwright");
const path = require("node:path");
const assert = require("node:assert/strict");
const out = path.resolve(__dirname, "../docs/screenshots/r575");
const viewports = [
  ["desktop", 1440, 1000], ["phone", 390, 844], ["phone-wide", 844, 390],
  ["tablet", 820, 1180], ["tablet-wide", 1180, 820]
];

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM || "/usr/bin/chromium",args:["--no-sandbox"]});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1000},hasTouch:true});
    page.setDefaultTimeout(45000);
    const button = name => page.getByRole("button",{name,exact:true});
    const capture = async (prefix, selector) => {
      for (const [name,width,height] of viewports) {
        await page.setViewportSize({width,height});
        const closed = button("Закрыть навигацию");
        if (await closed.isVisible()) await closed.click();
        if (prefix === "squad") {
          await button("Таблица").tap();
          await button("Карточки").tap();
        }
        const cards=page.locator(selector);
        const first=cards.first();
        await first.scrollIntoViewIfNeeded();
        await first.evaluate(el=>{
          el.scrollIntoView({block:"start",behavior:"instant"});
          // Keep the first face below the pinned game header.
          const header=document.querySelector(".topbar");
          window.scrollBy({top:-Math.max(58,header?.getBoundingClientRect().height||0),behavior:"instant"});
        });
        // Wait for portraits which actually intersect this device's viewport.
        await page.waitForFunction(sel=>{
          const visible=[...document.querySelectorAll(sel)].filter(el=>{
            const b=el.getBoundingClientRect();return b.width && b.height && b.top<innerHeight && b.bottom>0 && b.right>0 && b.left<innerWidth;
          });
          return visible.length>0 && visible.every(el=>{
            const image=el.querySelector('img[src*="/portraits/flame/"]');return image?.complete && image.naturalWidth;
          });
        }, selector, {timeout:300000});
        await page.screenshot({path:path.join(out,prefix+"-"+name+".png"),animations:"disabled"});
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      }
      await page.setViewportSize({width:1440,height:1000});
    };
    await page.goto(process.env.GAME_URL || "http://127.0.0.1:8789");
    await button("Новая карьера").click();
    await page.getByLabel("Редакция базы").selectOption("austin-registration/1");
    await button("Настроить карьеру").click();
    await page.getByLabel("Имя персонажа").fill("Проверка FLAME");
    await page.getByLabel("Команда",{exact:true}).selectOption({label:"The MongolZ"});
    await page.getByLabel("Должность").selectOption("owner");
    await button("Создать карьеру").click();
    await page.getByRole("heading",{name:/^(Кабинет команды|День матча)$/}).waitFor();
    await button("Состав").click();await button("Карточки").click();
    await capture("squad",".club-player-visual");
    await button("Тренерский штаб").click();await page.locator(".staff-member").first().click();
    const staff=page.locator('.staff-profile img[src*="/portraits/flame/"]');
    await staff.waitFor({timeout:180000});await staff.evaluate(im=>im.decode());
    await page.screenshot({path:path.join(out,"staff.png"),animations:"disabled"});
    await button("Кабинет").click();await button("Продолжить").click();
    await button("В матч-центр").click();
    await page.locator(".veto-center, .mx-arena canvas").first().waitFor({timeout:90000});
    const veto=page.getByText("Делегировать оставшиеся ходы",{exact:true});
    if (await veto.isVisible()) {await veto.click();await button("Капитану").click();}
    const prepare=button("Перейти к подготовке");
    if (await page.locator(".veto-center").isVisible()) await prepare.click({timeout:90000});
    await page.locator(".mx-arena canvas").first().waitFor();
    await capture("match",".mx-live-player");
    console.log("Roster, staff, match, touch controls and five viewports verified.");
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exit(1)});
