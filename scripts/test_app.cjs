// test_app.py provides the server and disposable tracks.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  page.setDefaultTimeout(5500);
  const errors = [];
  page.on('pageerror', (e) => {
    errors.push(e.message);
    console.error(e.message);
  });
  try {
    await page.goto(process.argv[2]);
    await page.getByText('Start listening', { exact: false }).click();
    const opened = page.locator('.track[open]');
    const wow = opened.locator('[data-choice=wow]');
    await wow.waitFor();
    const first = await opened.getAttribute('data-path');
    await wow.click();
    await opened.locator('.choices [role=status]').filter({ hasText: 'Saved' }).waitFor();
    await opened.locator('input').fill('178');
    await opened.locator('input').press('Enter');
    await opened.locator('.editor [role=status]').filter({ hasText: 'Saved' }).waitFor();
    await page.locator('#auto-advance').click();
    await page.locator('#unreviewed').click();
    await page.waitForResponse((res) => res.url().endsWith('/position'));
    await page.reload();
    await opened.locator('[data-choice=accepted]').waitFor();
    assert.notEqual(await opened.getAttribute('data-path'), first);
    assert.equal(await page.locator('#decision-filter').inputValue(), 'undecided');
    assert.equal(await page.locator('#auto-advance').getAttribute('aria-pressed'), 'true');
    await opened.locator('[data-choice=accepted]').click();
    await opened.locator('.record.active').first().waitFor();
    await opened.locator('[data-choice=rejected]').click();
    const next = page.locator('#next-moves');
    assert.equal(await next.isVisible(), false);
    await page.locator('#purge').click();
    await page.locator('#purge-confirm').click();
    await page.locator('#purge-result').filter({ hasText: 'Deleted 1 of 1' }).waitFor();
    assert.equal(await next.innerText(), 'Preview moves for 2 picks →');
    assert.equal(await page.locator('#plan[open]').count(), 0);
    await next.click();
    await page.locator('#plan[open]').waitFor();
    assert.equal(await page.locator('#items .entry').count(), 2);
    assert.match(await page.locator('#message').innerText(), /_TO_LIBRARY/);
    await page.locator('#cancel').click();
    await page.locator('[data-preview=flatten]').click();
    await page.locator('#confirm').click();
    await page.locator('[data-preview=migrate]').waitFor();
    assert.match(await page.locator('#path').innerText(), /_TO_LIBRARY$/);
    await page.reload();
    await page.locator('[data-preview=migrate]').click();
    await page.locator('#plan[open]').waitFor();
    assert.equal(await page.locator('#items .entry').count(), 2);
    await page.locator('#confirm').click();
    await page.locator('#notice').filter({ hasText: '2 verified copies' }).waitFor();
    assert.deepEqual(errors, []);
  } catch (e) {
    console.error((await page.locator('body').innerText()).slice(-900));
    throw e;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
