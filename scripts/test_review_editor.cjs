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
  const wait = text => page.locator('.editor [role=status], .choices [role=status]').filter({hasText:text}).waitFor();
  const open = async () => {
    await page.goto(url);
    await page.locator('summary').click();
    await page.locator('#enable').click();
    await input.waitFor();
  };
  await open();
  const accept = page.getByRole('button', {name:'Accept', exact:true});
  const reject = page.getByRole('button', {name:'Reject', exact:true});
  const decided = state => page.locator('.track[data-decision="' + state + '"]').waitFor();
  const unreviewed = page.locator('#unreviewed');
  const decisions = page.locator('#decision-filter');
  const visible = () => page.locator('.track:visible').count();
  await unreviewed.click();
  assert.equal(await decisions.inputValue(), 'undecided');
  assert.equal(await unreviewed.locator('b').textContent(), '1');
  assert.equal(await visible(), 1);
  await accept.click();
  await page.locator('.track[data-decision="accepted"]').waitFor({state:'attached'});
  assert.equal(await visible(), 0);
  assert.equal(await unreviewed.locator('b').textContent(), '0');
  await unreviewed.click();
  assert.equal(await decisions.inputValue(), '');
  assert.equal(await visible(), 1);
  await open();
  assert.equal(await accept.getAttribute('aria-pressed'), 'true');
  await reject.click();
  await decided('rejected');
  await open();
  assert.equal(await reject.getAttribute('aria-pressed'), 'true');
  await decisions.selectOption('undecided');
  assert.equal(await unreviewed.getAttribute('aria-pressed'), 'true');
  assert.equal(await visible(), 0);
  await decisions.selectOption('accepted');
  assert.equal(await visible(), 0);
  await page.locator('#reset').click();
  await reject.click();
  await decided('undecided');
  assert.equal(await unreviewed.locator('b').textContent(), '1');
  await open();
  assert.equal(await reject.getAttribute('aria-pressed'), 'false');
  assert.equal(await accept.getAttribute('aria-pressed'), 'false');
  await star.click();
  await wait('Saved · wow_');
  await decided('wow');
  assert.equal(await accept.getAttribute('aria-pressed'), 'false');
  await unreviewed.click();
  assert.equal(await visible(), 0);
  await decisions.selectOption('accepted');
  assert.equal(await unreviewed.getAttribute('aria-pressed'), 'false');
  assert.equal(await page.locator('.track:visible').count(), 1);
  await page.locator('#reset').click();
  const savedPick = await page.evaluate(async () => {
    const root = await navigator.storage.getDirectory();
    const dir = await root.getDirectoryHandle('Batch-to-review');
    const file = await dir.getFileHandle('swing-decisions.json');
    return JSON.parse(await (await file.getFile()).text()).tracks['fixture.mp3'];
  });
  assert.equal(savedPick.decision, 'accepted');
  assert.equal(savedPick.wow, true);
  await reject.click();
  await decided('rejected');
  await wait('Saved · pack_01.26');
  await open();
  assert.equal(await reject.getAttribute('aria-pressed'), 'true');
  assert.equal(await star.getAttribute('aria-pressed'), 'false');
  await star.click();
  await decided('wow');
  await accept.click();
  await decided('accepted');
  await wait('Saved · pack_01.26');
  await star.click();
  await decided('wow');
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
  await decided('undecided');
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
