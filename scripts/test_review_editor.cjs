// Optional browser regression test invoked by test_review.py. No user folder access.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');

async function test(browser, report, fixture) {
  const page = await browser.newPage({offline: true});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  // Give the temporary browser profile a secure origin for its private filesystem.
  const url = 'https://localhost/';
  await page.route(url, route => route.fulfill({contentType:'text/html', path:report}));
  await page.addInitScript(async bytes => {
    window.showDirectoryPicker = async () => {
      const root = await navigator.storage.getDirectory();
      const folder = await root.getDirectoryHandle('Batch-to-review', {create:true});
      const file = await folder.getFileHandle('fixture.mp3', {create:true});
      if (!(await file.getFile()).size) {
        const writer = await file.createWritable();
        await writer.write(Uint8Array.from(atob(bytes), c => c.charCodeAt(0)));
        await writer.close();
      }
      window.fixture = file;
      return folder;
    };
  }, fs.readFileSync(fixture, 'base64'));

  const input = page.locator('.editor input');
  const star = page.locator('.star');
  const wait = text => page.locator('.editor [role=status]').filter({hasText:text}).waitFor();
  const open = async () => {
    await page.goto(url);
    await page.locator('summary').click();
    await page.locator('#enable').click();
    await star.waitFor();
  };
  await open();
  assert.equal(await page.locator('.editor button').count(), 1);
  await star.click();
  await wait('Saved · wow_');
  await input.fill('170');
  await input.press('Enter');
  await wait('Saved · BPM 170');
  await input.evaluate(el => {
    [' ','ArrowUp','ArrowLeft','ArrowDown','ArrowRight'].forEach((key,i) => {
      for (const repeat of [false,true]) {
        const event = new KeyboardEvent('keydown', {key,repeat,cancelable:true});
        Object.defineProperty(event, 'timeStamp', {value:100 + (i + (repeat ? .2 : 0))*60000/160.67});
        el.dispatchEvent(event);
        if (!event.defaultPrevented) throw Error('Unhandled beat key');
      }
    });
  });
  assert.equal(await input.inputValue(), '161');
  await wait('Saved · BPM 161');
  await open();
  assert.equal(await input.inputValue(), '161');
  assert.equal(await star.getAttribute('aria-pressed'), 'true');
  await input.fill('');
  await input.press('Escape');
  assert.equal(await input.inputValue(), '161');
  await input.fill('');
  await input.press('Enter');
  await wait('Saved · BPM cleared');
  await open();
  assert.equal(await input.inputValue(), '');
  assert.equal(await star.getAttribute('aria-pressed'), 'true');
  await star.click();
  await wait('Saved · pack_01.26');
  await input.fill('140');
  await input.press('Enter');
  await wait('Saved · BPM 140');
  await input.fill('');
  await input.press('Tab');
  await wait('Saved · BPM cleared');
  await open();
  assert.equal(await input.inputValue(), '');
  assert.equal(await page.locator('.comparison > .record b').textContent(), 'BPM —');
  const bytes = await page.evaluate(async () =>
    Array.from(new Uint8Array(await (await window.fixture.getFile()).arrayBuffer())));
  assert.deepEqual(errors, []);
  process.stdout.write(Buffer.from(bytes));
}

(async () => {
  const browser = await chromium.launch();
  try {
    await test(browser, ...process.argv.slice(2));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
