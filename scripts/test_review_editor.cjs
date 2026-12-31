// Optional browser regression test invoked by test_review.py. No user folder access.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');

async function test(browser, report, fixture, sequence) {
  const page = await browser.newPage({offline: true});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  // Give the temporary browser profile a secure origin for its private filesystem.
  const url = 'https://localhost/';
  await page.route(url, route => route.fulfill({contentType:'text/html', path:report}));
  await page.addInitScript(async bytes => {
    window.showDirectoryPicker = async options => {
      const root = await navigator.storage.getDirectory();
      if (options?.id === 'swing-batch') return root;
      const folder = await root.getDirectoryHandle('_TO_REVIEW', {create:true});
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
  const moves = page.locator('#preview-moves');
  assert.equal(await moves.isDisabled(), true);
  const choices = page.getByRole('group', {name:'Review decision'}).getByRole('button');
  assert.deepEqual(await choices.allTextContents(), ['☆ WOW','Accept','Reject']);
  const boxes = await choices.evaluateAll(buttons => buttons.map(b => b.getBoundingClientRect()));
  for (let i = 1; i < boxes.length; i++) {
    assert.equal(boxes[i].left, boxes[i-1].right);
    assert.equal(boxes[i].top, boxes[0].top);
  }
  const review = page.locator('.comparison > .record');
  const matches = page.locator('.library .record:visible');
  for (const source of ['Review','Library 1','Library 2']) {
    await page.locator('.sources').getByRole('button', {name:source}).click();
    assert.equal(await matches.count(), 2);
    assert.ok((await matches.first().boundingBox()).x > (await review.boundingBox()).x);
    assert.ok((await page.locator('.record.active .kicker').textContent()).startsWith(source));
  }
  await page.locator('#stop').click();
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
    const dir = await root.getDirectoryHandle('_TO_REVIEW');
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
  // Use the same private folder with fresh tracks for filtered auto-advance.
  await page.evaluate(async () => {
    const dir = await window.showDirectoryPicker();
    const source = await window.fixture.getFile();
    for (const name of ['next.mp3','skip.mp3','third.mp3','z-last.mp3']) {
      const handle = await dir.getFileHandle(name, {create:true});
      const writer = await handle.createWritable();
      await writer.write(source);
      await writer.close();
    }
  });
  await page.route(url, route => route.fulfill({contentType:'text/html', path:sequence}));
  await page.goto(url);
  await page.locator('#enable').click();
  const auto = page.locator('#auto-advance');
  await auto.waitFor();
  assert.equal(await auto.getAttribute('aria-pressed'), 'false');
  const track = name => page.locator('.track[data-path="' + name + '.mp3"]');
  await track('skip').locator('summary').click();
  await track('skip').locator('[data-choice=rejected]').click();
  await track('skip').locator('.choices [role=status]').filter({hasText:'Saved'}).waitFor();
  await track('skip').locator('summary').click();
  await unreviewed.click();
  await auto.click();
  await track('fixture').locator('summary').click();
  for (const [name,choice,next] of [
    ['fixture','accepted','next'], ['next','rejected','third'], ['third','wow','z-last']
  ]) {
    await track(name).locator('[data-choice=' + choice + ']').click();
    await track(next).locator('.comparison > .record.active').waitFor();
    assert.equal(await track(name).getAttribute('data-decision'), choice);
    assert.equal(await track(name).isVisible(), false);
  }
  assert.equal(await moves.isDisabled(), true);
  assert.equal(await page.locator('#purge').isVisible(), false);
  await track('z-last').locator('[data-choice=accepted]').click();
  await page.locator('.edit-bar [role=status]').filter({hasText:'End of filtered list'}).waitFor();
  assert.equal(await visible(), 0);
  assert.equal(await page.locator('.record.active').count(), 0);
  assert.equal(await moves.isEnabled(), true);
  await moves.click();
  await page.locator('#move-page').waitFor();
  assert.equal(await page.locator('#review-page').isVisible(), false);
  assert.equal(await page.locator('.move-row').count(), 3);
  assert.deepEqual(await page.locator('.move-row b').allTextContents(), [
    'Ella Fitzgerald - Song.mp3','Ella Fitzgerald - Song [2].mp3','Ella Fitzgerald - Song [3].mp3']);
  await page.locator('#back-review').click();
  assert.equal(await page.locator('#review-page').isVisible(), true);
  const purge = page.locator('#purge');
  const nextMoves = page.locator('#next-moves');
  assert.equal(await nextMoves.isVisible(), false);
  assert.match(await purge.textContent(), /2 rejected/);
  await purge.click();
  assert.deepEqual(await page.locator('#purge-list li').allTextContents(), ['next.mp3','skip.mp3']);
  await page.locator('#purge-cancel').click();
  assert.equal(await page.locator('.track').count(), 5);
  await purge.click();
  await page.locator('#purge-confirm').click();
  await page.locator('#purge-result').filter({hasText:'Deleted 2 of 2'}).waitFor();
  assert.equal(await purge.isVisible(), false);
  assert.equal(await page.locator('.track').count(), 3);
  assert.equal(await nextMoves.innerText(), 'Preview moves for 3 picks →');
  await nextMoves.click();
  await page.locator('#move-page').waitFor();
  assert.equal(await page.locator('.move-row').count(), 3);
  await page.locator('#back-review').click();
  const remaining = await page.evaluate(async () => {
    const dir = await window.showDirectoryPicker();
    const names = [];
    for await (const name of dir.keys()) if (name.endsWith('.mp3')) names.push(name);
    const file = await dir.getFileHandle('swing-decisions.json');
    return [names.sort(),Object.keys(JSON.parse(await (await file.getFile()).text()).tracks).sort()];
  });
  for (const names of remaining) assert.deepEqual(names,['fixture.mp3','third.mp3','z-last.mp3']);
  await page.reload();
  await page.locator('#enable').click();
  await auto.waitFor();
  assert.equal(await page.locator('.track').count(), 3);
  assert.equal(await purge.isVisible(), false);
  assert.equal(await nextMoves.isVisible(), true);
  // The entire move stays inside this temporary browser's private filesystem.
  await moves.click();
  await page.locator('#apply-moves').click();
  await page.locator('#cancel-moves').click();
  assert.equal(await page.locator('#move-dialog').isVisible(), false);
  await page.evaluate(async () => {
    const dir = await window.showDirectoryPicker();
    await dir.getFileHandle('Ella Fitzgerald - Song.mp3',{create:true});
  });
  await page.locator('#apply-moves').click();
  await page.locator('#confirm-moves').click();
  await page.locator('#move-status').filter({hasText:'Unexpected MP3'}).waitFor();
  await page.evaluate(async () => {
    const dir = await window.showDirectoryPicker();
    await dir.removeEntry('Ella Fitzgerald - Song.mp3');
    const folder = await dir.getDirectoryHandle('Album',{create:true});
    await folder.getFileHandle('cover.jpg',{create:true});
    const work = await (await dir.getFileHandle('.swing-work.json',{create:true})).createWritable();
    await work.write('{"pending":{}}');
    await work.close();
    const file = await dir.getFileHandle('third.mp3');
    const out = await (await folder.getFileHandle('third.mp3',{create:true})).createWritable();
    await out.write(await file.getFile());
    await out.close();
    await dir.removeEntry('third.mp3');
    const saved = await dir.getFileHandle('swing-decisions.json');
    const data = JSON.parse(await (await saved.getFile()).text());
    data.tracks['Album/third.mp3'] = data.tracks['third.mp3'];
    delete data.tracks['third.mp3'];
    const writer = await saved.createWritable();
    await writer.write(JSON.stringify(data));
    await writer.close();
    window.showDirectoryPicker = async options => options?.id === 'swing-batch' ? navigator.storage.getDirectory() : dir;
  });
  // Generate a fresh report snapshot for the nested source.
  await page.route(url, route => route.fulfill({contentType:'text/html',
    body:fs.readFileSync(sequence,'utf8').replaceAll('third.mp3','Album/third.mp3')}));
  await page.reload();
  await page.locator('#enable').click();
  await auto.waitFor();
  await moves.click();
  await page.locator('#move-page').waitFor();
  const names = await page.locator('.move-row b').allTextContents();
  const sources = await page.locator('.move-row span').allTextContents();
  const originals = await page.evaluate(async paths => {
    const dir = await window.showDirectoryPicker();
    window.showDirectoryPicker = async options => options?.id === 'swing-batch' ? navigator.storage.getDirectory() : dir;
    return Promise.all(paths.map(async path => {
      const parent = path.includes('/') ? await dir.getDirectoryHandle('Album') : dir;
      const file = await parent.getFileHandle(path.split('/').at(-1));
      return Array.from(new Uint8Array(await (await file.getFile()).arrayBuffer()));
    }));
  },sources);
  await page.locator('#apply-moves').click();
  await page.locator('#move-dialog').waitFor();
  assert.deepEqual(await page.locator('#cleanup-list li').allTextContents(),['Album/cover.jpg']);
  await page.locator('#confirm-moves').click();
  await page.locator('#move-status').filter({hasText:/All copies verified|Stopped/}).waitFor();
  assert.match(await page.locator('#move-status').textContent(), /All copies verified/);
  const output = await page.evaluate(async names => {
    const parent = await navigator.storage.getDirectory();
    const dir = await parent.getDirectoryHandle('_TO_LIBRARY');
    const file = await parent.getFileHandle('swing-decisions.json');
    await parent.getFileHandle('.swing-work.json');
    const saved = JSON.parse(await (await file.getFile()).text());
    const paths = [];
    for await (const name of dir.keys()) if (name.endsWith('.mp3')) paths.push(name);
    for await (const name of parent.keys()) if (name === '_TO_REVIEW') paths.push(name);
    const contents = await Promise.all(names.map(async name =>
      Array.from(new Uint8Array(await (await (await dir.getFileHandle(name)).getFile()).arrayBuffer()))));
    return {paths:paths.sort(),contents,from:names.map(name => saved.tracks[name].moved_from)};
  },names);
  assert.deepEqual(output.contents, originals);
  assert.deepEqual(output.paths,[...names].sort());
  assert.deepEqual(output.from,sources);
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
