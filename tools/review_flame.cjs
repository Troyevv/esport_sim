// Run against a disposable game data directory.
const {chromium}=require('../frontend/node_modules/playwright');
const path=require('node:path');
const assert=require('node:assert/strict');
const out=path.resolve(__dirname,'../docs/screenshots/r575');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM || '/usr/bin/chromium',args:['--no-sandbox']});
 try{
 const page=await browser.newPage({viewport:{width:1440,height:1000},hasTouch:true});
 page.setDefaultTimeout(45000);
 const button=name=>page.getByRole('button',{name,exact:true});
 await page.goto(process.env.GAME_URL || 'http://127.0.0.1:8789');
 await button('Новая карьера').click();
 await page.getByLabel('Редакция базы').selectOption('austin-registration/1');
 await button('Настроить карьеру').click();
 await page.getByLabel('Имя персонажа').fill('Проверка FLAME');
 await page.getByLabel('Команда',{exact:true}).selectOption({label:'The MongolZ'});
 await page.getByLabel('Должность').selectOption('owner');
 await button('Создать карьеру').click();
 await page.getByRole('heading',{name:/^(Кабинет команды|День матча)$/}).waitFor();
 await button('Состав').click();await button('Карточки').click();
 const portraits=page.locator('.club-player-card img[src*="/portraits/flame/"]');
 await portraits.nth(4).waitFor({timeout:240000});
 assert.equal(await portraits.count(),5);
 await portraits.evaluateAll(imgs=>Promise.all(imgs.map(i=>i.decode())));
 for(const [name,width,height] of [['desktop',1440,1000],['phone',390,844],['phone-wide',844,390],['tablet',820,1180],['tablet-wide',1180,820]]){
  await page.setViewportSize({width,height});await portraits.first().scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(out,'squad-'+name+'.png')});
  await button('Таблица').tap();await button('Карточки').tap();
 }
 await page.setViewportSize({width:1440,height:1000});await button('Тренерский штаб').click();
 await page.locator('.staff-member').first().click();
 await page.locator('.staff-profile img[src*="/portraits/flame/"]').waitFor({timeout:120000});
 await page.screenshot({path:path.join(out,'staff.png')});
 console.log('Live career, five portraits, staff, five viewports and touch controls passed.');
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exit(1)});
