// Run only against the disposable batch provided by test_app.py.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(4500);
    await page.goto(process.argv[2]);
    await page.locator('input[data-year]').fill('1938');
    await page.locator('[data-preview=copies]').click();
    await page.locator('#plan[open]').waitFor();
    assert.match(await page.locator('#items').innerText(), /1938 - Session/);
    await page.locator('#cancel').click();
    await page.locator('nav [data-stage=archive]').click();
    await page.locator('[data-preview=copies]').click();
    await page.locator('#confirm').click();
    await page.getByText('Start listening', {exact: false}).waitFor();
    await page.locator('[data-preview=originals]').click();
    await page.locator('#plan[open]').waitFor();
    assert.match(await page.locator('#items').innerText(), /_ORIGINAL\/Ella Fitzgerald/);
    await page.locator('#cancel').click();
    await page.locator('[data-preview=originals]').click();
    await page.locator('#confirm').click();
    await page.locator('#notice').filter({hasText:'original items moved'}).waitFor();
    await page.locator('nav [data-stage=intake]').click();
    await page.getByText('Local copies prepared.', {exact: false}).waitFor();
    assert.equal(await page.locator('[data-preview=copies]').count(), 0);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
