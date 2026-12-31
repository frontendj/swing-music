// Disposable source and review folders from test_app.py. Only approve a tag preview in the disposable Batch.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(4000);
    for (const [url, selected, expected] of JSON.parse(process.argv[2])) {
      await page.goto(url);
      await page.locator('nav .on').waitFor();
      const stage = await page.locator('nav .on').getAttribute('data-stage');
      const shown = await page.locator('#path').textContent();
      console.log('Selected', selected.split('/').pop(), '· displayed', shown.split('/').pop(), '· stage', stage);
      assert.equal(stage, expected);
      assert.equal(shown, selected);
      assert.equal(await page.locator('#name').textContent(), selected.split('/').pop());
      if (expected === 'intake') {
        await page.getByText('Scan results').waitFor();
        assert.equal(await page.locator('[data-op]').count(),0);
        assert.equal(await page.locator('#songs').count(),0);
        assert.equal(await page.locator('[data-issue=missing]').count(),1);
        assert.equal(await page.locator('[data-issue=names]').count(),1);
        if(selected.endsWith('/Incoming')){
          assert.equal(await page.locator('[data-issue=loose]').count(),1);
          await page.locator('#content [data-stage=split]').click();
          assert.equal(await page.locator('audio').count(),1);
          await page.locator('[data-op=split]').click();
          await page.locator('#plan[open]').waitFor();
          assert.equal(await page.locator('#items .entry').count(),2);
          const player = page.locator('#plan audio');
          const cuts = page.locator('#items .cut');
          assert.equal(await cuts.count(), 2);
          assert.equal(await player.getAttribute('src'), await page.locator('#content audio').getAttribute('src'));
          await cuts.nth(1).click();
          await page.locator('#items [data-cut-index="1"][aria-current]').waitFor();
          assert.ok(await player.evaluate(a => !a.paused && a.currentTime >= 2 && a.currentTime < 3));
          await cuts.first().click();
          await page.locator('#items [data-cut-index="0"][aria-current]').waitFor();
          assert.ok(await player.evaluate(a => !a.paused && a.currentTime < 1));
          await page.locator('#cancel').click();
          await player.waitFor({state: 'detached'});
        } else {
          assert.equal(await page.locator('nav [data-stage=split]').count(),0);
          assert.equal(await page.locator('#content [data-stage=review]').count(),0);
        }
        await page.locator('#content [data-stage=tags]').click();
        await page.locator('[data-op=tag]').first().click();
        await page.locator('#plan[open]').waitFor();
        assert.equal(await page.locator('#items .entry').count(),1);
        assert.equal(await page.locator('#plan audio').count(),0);
        const folder=selected.split('/').pop();
        assert.ok((await page.locator('#message').textContent()).includes(selected+'/_TO_REVIEW'));
        if (folder === 'Batch') {
          await page.locator('#confirm').click();
          await page.locator('#content [data-stage=archive]').waitFor();
        } else {
          await page.locator('#cancel').click();
        }
        await page.locator('nav [data-stage=intake]').click();
        await page.getByText('Scan results').waitFor();
        assert.equal(await page.locator('#path').textContent(),selected);
      }
    }
  } finally {
    await browser.close();
  }
})().catch(e => {console.error(e.message); process.exitCode = 1;});
