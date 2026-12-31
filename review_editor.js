// Inlined by review_html.py. Only the tagged review copy ever gets a write handle.
(() => {
  const eligible = [...document.querySelectorAll('.track[data-audio-hash]')];
  if (!eligible.length) return;
  const bar = document.querySelector('.edit-bar');
  const enable = bar.querySelector('button');
  const info = bar.querySelector('span');
  const autoAdvance = get('auto-advance');
  const autoEnabled = () => autoAdvance.getAttribute('aria-pressed') === 'true';
  autoAdvance.onclick = () => {
    const on = !autoEnabled();
    autoAdvance.setAttribute('aria-pressed',String(on));
    autoAdvance.textContent = 'Auto-advance · ' + (on ? 'On' : 'Off');
  };
  const encoder = new TextEncoder();
  const decoder = new TextDecoder('utf-8', {fatal:true});
  const wow = () => 'wow_' + String(new Date().getFullYear()).slice(-2);
  function check(ok, message = 'Unsupported ID3 tags. This track is read-only.'){
    if (!ok) throw new Error(message);
  }

  // The tagging helper produces unflagged ID3v2.4 tags. Leave all other formats alone.
  function size(bytes, offset){
    let n = 0;
    for (let i = offset; i < offset + 4; i++) {
      check(bytes[i] < 128);
      n = n * 128 + bytes[i];
    }
    return n;
  }
  function parse(bytes, pack){
    const frames = [];
    const tags = {};
    let i = 10;
    while (bytes[i]) {
      check(i + 10 <= bytes.length);
      const id = decoder.decode(bytes.subarray(i,i+4));
      const length = size(bytes,i+4);
      const end = i + 10 + length;
      check(/^[A-Z0-9]{4}$/.test(id) && length && end <= bytes.length);
      if (['TCOM','TCON','TBPM'].includes(id)){
        check(!(id in tags) && !bytes[i+8] && !bytes[i+9] && [0,3].includes(bytes[i+10]));
        tags[id] = decoder.decode(bytes.subarray(i+11,end)).replace(/\0$/, '');
      }
      frames.push({id, raw:bytes.subarray(i,end)});
      i = end;
    }
    check(bytes.subarray(i).every(b => b === 0));
    check(tags.TCON === pack && (tags.TCOM === pack || /^wow_\d{2}$/.test(tags.TCOM)),
          'Genre or Composer has changed. Check the pack tags before editing.');
    check(tags.TBPM === undefined || /^\d{1,3}$/.test(tags.TBPM));
    return {frames,tags,bytes};
  }
  function patch(snapshot, id, value){
    const out = new Uint8Array(snapshot.bytes.length);
    out.set(snapshot.bytes.subarray(0,10));
    let offset = 10;
    function append(frame){
      check(offset + frame.length <= out.length, 'No space left in the ID3 tag. File unchanged.');
      out.set(frame,offset);
      offset += frame.length;
    }
    function replacement(){
      if (id === 'TBPM' && value === undefined) return; // Drop the frame when cleared.
      // All allowed values fit in a single 7-bit size byte. UTF-8 plus trailing NUL.
      const raw = encoder.encode(value);
      append(Uint8Array.of(...encoder.encode(id),0,0,0,raw.length+2,0,0,3,...raw,0));
    }
    for (const frame of snapshot.frames){
      if (frame.id === id) replacement();
      else append(frame.raw);
    }
    if (!(id in snapshot.tags)) replacement();
    check(parse(out,snapshot.tags.TCON).tags[id] === value);
    return out;
  }

  async function read(handle, data, verifyAudio){
    const file = await handle.getFile();
    const header = new Uint8Array(await file.slice(0,10).arrayBuffer());
    check(file.size === Number(data.size) && decoder.decode(header.subarray(0,6)) === 'ID3\x04\0\0',
          'File differs from this report. Regenerate it before editing.');
    const end = 10 + size(header,6);
    check(end < file.size);
    const bytes = new Uint8Array(await file.slice(0,end).arrayBuffer());
    if (verifyAudio) {
      const digest = await crypto.subtle.digest('SHA-256', await file.slice(end).arrayBuffer());
      const hex = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,'0')).join('');
      check(hex === data.audioHash, 'Recording differs from this report. Check the selected folder.');
    }
    return parse(bytes,data.pack);
  }
  function equal(a,b){
    return a.length === b.length && a.every((v,i) => v === b[i]);
  }
  async function save(handle, data, snapshot, id, value){
    const updated = patch(snapshot,id,value);
    const stream = await handle.createWritable({keepExistingData:true,mode:'exclusive'});
    try {
      const fresh = await read(handle,data,true);
      check(equal(fresh.bytes,snapshot.bytes), 'Tags changed elsewhere. Reopen the report before editing.');
      await stream.write(updated);
      await stream.close();
    } catch (error) {
      await stream.abort().catch(()=>{});
      throw error;
    }
    const saved = await read(handle,data,true);
    check(equal(saved.bytes,updated), 'Could not verify saved tags. Reopen the report to check.');
    return saved;
  }

  let pending = 0;
  window.addEventListener('beforeunload', e => {
    if (pending) { e.preventDefault(); e.returnValue = ''; }
  });
  async function appEdit(row,snapshot,changes) {
    const data = await appRequest('edit', {path:row.dataset.path, audio:row.dataset.audioHash,
      before:row.dataset.decision, previousBpm:snapshot.tags.TBPM || '', ...changes});
    return {tags:{TCOM:data.composer, TBPM:data.bpm || undefined}};
  }
  function editor(row, container, handle, snapshot, folder){
    container.innerHTML = `
      <div class="edit-actions">
        <label>BPM <input type="text" inputmode="numeric" maxlength="3" autocomplete="off" placeholder="—"></label>
      </div>
      <small>Type or clear BPM and press Enter. Tap Space or any arrow key to count beats.</small>
      <span role="status"></span>`;
    const input = container.querySelector('input');
    const status = container.querySelector('[role=status]');
    const bpm = row.querySelector('.comparison > .record b');
    function showBpm(){
      bpm.textContent = 'BPM ' + (snapshot.tags.TBPM || '—');
    }
    input.value = snapshot.tags.TBPM || '';
    showBpm();
    const selected = snapshot.tags.TCOM !== row.dataset.pack;
    if (selected || row.dataset.decision === 'wow'){
      displayDecision(row,selected ? 'wow' : 'undecided');
      updateDecisions();
    }
    async function setComposer(value){
      if (snapshot.tags.TCOM !== value){
        snapshot = await save(handle,row.dataset,snapshot,'TCOM',value);
      } else {
        const fresh = await read(handle,row.dataset,true);
        check(equal(fresh.bytes,snapshot.bytes), 'Tags changed elsewhere. Reopen the report.');
      }
    }
    const group = row.querySelector('.choices');
    const feedback = group.querySelector('[role=status]');
    const controls = group.querySelectorAll('button');
    feedback.textContent = '';
    for (const button of controls){
      button.disabled = false;
      button.onclick = () => {
        const choice = button.dataset.choice === row.dataset.decision ? 'undecided' : button.dataset.choice;
        const advanceAfterSave = autoEnabled() && choice !== 'undecided';
        const playingAtClick = current;
        pending++;
        controls.forEach(b => b.disabled = true);
        feedback.className = '';
        feedback.textContent = 'Saving…';
        queue = queue.then(async () => {
          const original = snapshot.tags.TCOM;
          const composer = choice === 'wow' ? wow() : row.dataset.pack;
          try {
            if (inApp) {
              snapshot = await appEdit(row,snapshot,{choice});
              row.savedChoice = choice;
            } else await writeChoice(folder,row,choice,() => setComposer(composer));
          } catch (error) {
            if (snapshot.tags.TCOM !== original) await setComposer(original);
            throw error;
          }
          // Avoid interrupting a manual change of track while the write was pending.
          const advance = advanceAfterSave && autoEnabled() && row.open && !row.hidden &&
            current === playingAtClick;
          displayDecision(row,choice);
          updateDecisions();
          feedback.textContent = 'Saved · ' + (original === composer ? labels[choice] : composer);
          if (advance) {
            const saved = labels[choice] + ' · ' + row.querySelector('.song strong').textContent;
            info.textContent = previewNext(row) ? saved : saved + ' · End of filtered list';
          }
        }).catch(error => {
          feedback.className = 'error';
          feedback.textContent = 'Check decision. ' + error.message;
        }).finally(() => {
          pending--;
          controls.forEach(b => b.disabled = false);
        });
      };
    }

    function commitBpm(value){
      pending++;
      status.className = '';
      status.textContent = 'Saving…';
      queue = queue.then(async () => {
        if (inApp) snapshot = await appEdit(row,snapshot,{bpm:value || ''});
        else if (snapshot.tags.TBPM !== value) snapshot = await save(handle,row.dataset,snapshot,'TBPM',value);
        showBpm();
        status.textContent = 'Saved · BPM ' + (value ?? 'cleared');
        status.className = '';
      }).catch(error => {
        if (input.value === (value ?? '')) input.value = snapshot.tags.TBPM || '';
        status.textContent = 'Save failed. ' + error.message;
        status.className = 'error';
      }).finally(() => { pending--; });
    }

    let dirty = false, timer, first, beats = 0, tempo;
    function markDirty(){
      if (!dirty) pending++;
      dirty = true;
      status.className = '';
      clearTimeout(timer);
    }
    function finish(cancel = false){
      clearTimeout(timer);
      beats = 0;
      if (!dirty) return;
      pending--;
      dirty = false;
      const value = input.value.trim();
      if (cancel || (input.value !== '' && !/^[1-9]\d{0,2}$/.test(value))){
        input.value = snapshot.tags.TBPM || '';
        status.textContent = cancel ? '' : 'Enter a whole BPM from 1 to 999.';
        return;
      }
      commitBpm(value || undefined);
    }
    function beat(time){
      markDirty();
      if (!beats) {
        first = time;
        status.textContent = 'Tap again on the next beat';
      } else if (time > first) {
        // Derive every estimate from elapsed time, never from the rounded display.
        tempo = 60000 * beats / (time - first);
        input.value = String(Math.round(tempo));
        status.textContent = (beats + 1) + ' beats · Pause to save';
      }
      beats++;
      timer = setTimeout(() => finish(beats === 1),1500);
    }
    input.oninput = () => {
      markDirty();
      beats = 0;
      status.textContent = 'Enter to save · Esc to cancel';
    };
    input.onkeydown = e => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.isComposing) return;
      if (e.key === ' ' || ['ArrowUp','ArrowRight','ArrowDown','ArrowLeft'].includes(e.key)){
        e.preventDefault();
        if (!e.repeat) beat(e.timeStamp);
      } else if (e.key === 'Enter' || e.key === 'Escape'){
        e.preventDefault();
        finish(e.key === 'Escape');
      }
    };
    input.onblur = () => finish(beats === 1);
  }

  // Serialize choices and tag changes. Only entering or leaving WOW changes Composer.
  const decisionsFile = 'swing-decisions.json';
  const labels = {wow:'WOW',accepted:'Accepted',rejected:'Rejected',undecided:'Unreviewed'};
  const decisionFilter = document.getElementById('decision-filter');
  let queue = Promise.resolve();

  async function readChoices(file){
    const text = await (await file.getFile()).text();
    if (!text) return {version:1,tracks:{}};
    const data = JSON.parse(text);
    check(data?.version === 1 && data.tracks && typeof data.tracks === 'object' && !Array.isArray(data.tracks),
          'Unrecognised swing-decisions.json. Check the file before saving.');
    return data;
  }
  function decisionFor(data,row){
    const entry = data.tracks[row.dataset.path];
    if (entry?.audio_hash !== row.dataset.audioHash) return null;
    if (entry.decision === 'accepted' && entry.wow) return 'wow';
    return ['accepted','rejected','undecided'].includes(entry.decision) ? entry.decision : null;
  }
  function displayDecision(row,choice){
    row.dataset.decision = choice;
    const selected = choice === 'wow';
    const star = row.querySelector('.star');
    star.textContent = selected ? '★ WOW' : '☆ WOW';
    star.title = selected ? 'Restore ' + row.dataset.pack : 'Accept and set Composer to ' + wow();
    const title = row.querySelector('.song strong');
    title.querySelector('.award')?.remove();
    if (selected) title.insertAdjacentHTML('beforeend','<span class="award" aria-label="WOW"> ★</span>');
    row.querySelector('.decision-label').textContent = choice === 'undecided' || selected ? '' : labels[choice];
    row.querySelectorAll('[data-choice]').forEach(button =>
      button.setAttribute('aria-pressed',String(button.dataset.choice === choice)));
  }
  const purge = get('purge');
  const dialog = get('purge-dialog');
  const result = get('purge-result');
  const confirmDelete = get('purge-confirm');
  const rejected = () => eligible.filter(row =>
    row.savedChoice === 'rejected' && row.dataset.decision === 'rejected');

  const stage = get('review-stage');
  const previewMoves = get('preview-moves');
  const nextMoves = get('next-moves');
  nextMoves.onclick = () => previewMoves.click();
  let deletionFailed = false;
  const staging = bar.dataset.folder === '_TO_REVIEW';
  let workingFolder, batchFolder;
  stage.hidden = false;
  function remainingReviews(){
    return rows.filter(row => !['accepted','wow','rejected'].includes(row.dataset.decision)).length;
  }
  function refreshBanner(){
    const n = rejected().length;
    const left = remainingReviews();
    const blocked = stage.dataset.blocked === '1';
    const picks = rows.filter(row => matchesDecision(row,'accepted')).length;
    get('progress').textContent = blocked ? 'Resolve pending files, missing tags or read errors before moving picks.' :
      left ? left + ' of ' + rows.length + ' tracks still need a decision' :
      'Review complete · ' + picks + ' accepted · ' + (rows.length - picks) + ' rejected';
    previewMoves.disabled = blocked || left > 0 || !picks;
    nextMoves.hidden = deletionFailed || previewMoves.disabled || picks !== rows.length;
    nextMoves.textContent = 'Preview moves for ' + picks + (picks === 1 ? ' pick' : ' picks') + ' →';
    purge.hidden = blocked || left > 0 || !n;
    purge.textContent = 'Permanently delete ' + n + ' rejected review ' + (n === 1 ? 'file' : 'files') + '…';
  }

  // Validate the complete batch before creating any files, even with a filter active.
  const moveStatus = get('move-status');
  const applyMoves = get('apply-moves');
  const moveDialog = get('move-dialog');
  const confirmMoves = get('confirm-moves');
  const normalize = name => normal(name.trim().replace(/\s+/g,' '));
  let plannedMoves = [], extras = [];

  async function checkFolder(folder) {
    check(folder.name === '_TO_REVIEW' || folder.name.endsWith('-to-review'), 'Select the _TO_REVIEW folder.');
    const files = [];
    const expected = new Set(eligible.map(row => row.dataset.path.normalize()));
    async function scan(dir, prefix) {
      for await (const [name, entry] of dir.entries()) {
        if (entry.kind === 'directory') {
          await scan(entry,prefix + name + '/');
        } else if (/\.mp3$/i.test(name)) {
          const path = prefix + name;
          check(expected.delete(path.normalize()), 'Unexpected MP3: ' + path + '. Refresh the report.');
        } else if (!prefix && name === '.swing-work.json') {
          const work = JSON.parse(await (await entry.getFile()).text());
          check(!Object.keys(work.pending || {}).length,'Finish preparing pending tracks first.');
        } else if (prefix || ![decisionsFile,'Open Swing.command'].includes(name)) {
          const file = await entry.getFile();
          files.push({path:prefix + name,dir,name,file});
        }
      }
    }
    await scan(folder,'');
    check(!expected.size, 'Files are missing. Refresh the report.');
    return files.sort((a,b) => a.path.localeCompare(b.path));
  }
  function sameExtra(a,b) {
    return a.size === b.size && a.lastModified === b.lastModified;
  }
  async function removeExtras(files) {
    for (const item of files) {
      const current = await (await item.dir.getFileHandle(item.name)).getFile();
      check(sameExtra(current,item.file),'Cleanup stopped. File changed: ' + item.path);
      await item.dir.removeEntry(item.name);
      item.removed = true;
    }
  }
  async function checkChoice(folder,data,row) {
    const {handle,dir,name} = await locate(folder,row);
    const snapshot = await read(handle,row.dataset,true);
    const saved = decisionFor(data,row);
    const isWow = /^wow_\d{2}$/.test(snapshot.tags.TCOM);
    const choice = row.dataset.decision;
    check((saved === choice || (choice === 'wow' && !(row.dataset.path in data.tracks))) &&
      isWow === (choice === 'wow'), 'Decision or tag changed for ' + name + '. Reopen the report.');
    return {handle,dir,name,snapshot};
  }
  async function requireFree(folder,name) {
    check(/^[^/\\]+\.mp3$/i.test(name), 'Invalid destination filename.');
    try {
      await folder.getFileHandle(name);
      throw new Error('Already exists: ' + name);
    } catch (error) {
      if (error.name !== 'NotFoundError') throw error;
    }
  }
  async function copyPick(folder,data,move,destination) {
    const {row,name} = move;
    const {handle,snapshot} = await checkChoice(folder,data,row);
    await requireFree(destination,name);
    const target = await destination.getFileHandle(name,{create:true});
    const stream = await target.createWritable({mode:'exclusive'});
    try {
      check(!(await target.getFile()).size, 'Destination occupied: ' + name);
      await stream.write(await handle.getFile());
      await stream.close();
    } catch (error) {
      await stream.abort().catch(()=>{});
      throw error;
    }
    // read() checks the complete audio hash and size. Compare every ID3 byte too.
    const copy = await read(target,row.dataset,true);
    check(equal(copy.bytes,snapshot.bytes),'Copied tags differ for ' + name);
    return copy.bytes;
  }
  function remapRow(row,name) {
    const path = row.dataset.path;
    const record = row.querySelector('.comparison > .record');
    const link = record.querySelector('a');
    const base = new URL('../'.repeat(path.split('/').length-1) || './',link.href);
    link.href = new URL(encodeURIComponent(name),base).href;
    record.querySelector('code').textContent = name;
    const copy = row.querySelector('.deck')?.copies[0];
    if (copy) {
      copy.url = link.href;
      copy.button.title = name;
    }
    text[rows.indexOf(row)] = normal(row.querySelector('summary').textContent + ' ' + name);
    row.dataset.path = name;
    row.dataset.flat = name;
  }
  const controls = [decisionsFile, '.swing-work.json', 'Open Swing.command'];
  async function checkBatch(parent,folder) {
    check(await (await parent.getDirectoryHandle('_TO_REVIEW')).isSameEntry(folder),
      'Select the batch folder containing this _TO_REVIEW folder.');
    const reserved = new Set(['_TO_LIBRARY', ...controls].map(normalize));
    for await (const name of parent.keys()) {
      check(!reserved.has(normalize(name)), 'Already exists in batch folder: ' + name);
    }
    for await (const [name,entry] of folder.entries()) {
      if (controls.includes(name) && name !== decisionsFile) {
        check(entry.kind === 'file' && typeof entry.move === 'function',
          'Use Collect picks in Swing Music to preserve the batch files.');
      }
    }
  }
  async function removeEmptyTree(parent,name) {
    const dir = await parent.getDirectoryHandle(name);
    const children = [];
    for await (const [child,entry] of dir.entries()) {
      check(entry.kind === 'directory', 'Unexpected file left in review: ' + child);
      children.push(child);
    }
    for (const child of children) await removeEmptyTree(dir,child);
    await parent.removeEntry(name);
  }
  async function moveBatch(folder,plan) {
    if (staging) {
      check(plan.length === rows.length, 'Resolve rejected tracks in review first.');
      await checkBatch(batchFolder,folder);
    }
    const current = await checkFolder(folder);
    check(current.length === extras.length && current.every((item,i) =>
      item.path === extras[i].path && sameExtra(item.file,extras[i].file)),
      'Non-MP3 files changed. Preview again.');
    const sourceFile = await folder.getFileHandle(decisionsFile,{create:true});
    const data = await readChoices(sourceFile);
    for (const row of eligible) await checkChoice(folder,data,row);
    const before = JSON.stringify(data);
    const destination = staging ? await batchFolder.getDirectoryHandle('_TO_LIBRARY',{create:true}) : folder;
    const file = staging ? await batchFolder.getFileHandle(decisionsFile,{create:true}) : sourceFile;
    const writer = await file.createWritable({mode:'exclusive'});
    try {
      if (staging) check(!(await file.getFile()).size, 'Batch decisions already exist.');
      for (const {name} of plan) await requireFree(destination,name);
      for (const [i,move] of plan.entries()) {
        moveStatus.textContent = 'Copying and verifying ' + (i+1) + ' of ' + plan.length + '…';
        move.tags = await copyPick(folder,data,move,destination);
        move.label.textContent = 'Verified';
        const {path,audioHash,decision} = move.row.dataset;
        data.tracks[move.name] = {audio_hash:audioHash, decision:'accepted', wow:decision === 'wow', moved_from:path};
        if (move.name !== path) delete data.tracks[path];
      }
      check(JSON.stringify(await readChoices(sourceFile)) === before, 'Review decisions changed.');
      await writer.write(JSON.stringify(data,null,2) + '\n');
      await writer.close();
    } catch (error) {
      await writer.abort().catch(()=>{});
      throw error;
    }
    if (staging) {
      check(JSON.stringify(await readChoices(file)) === JSON.stringify(data), 'Check saved decisions.');
      const records = [];
      for await (const [name,entry] of folder.entries()) {
        if (controls.includes(name) && name !== decisionsFile) records.push(entry);
      }
      for (const entry of records) await entry.move(batchFolder,entry.name);
    }
    // Keep all sources until all copies and the updated decisions are durable.
    for (const [i,move] of plan.entries()) {
      moveStatus.textContent = 'Finishing move ' + (i+1) + ' of ' + plan.length + '…';
      const {row,name,tags} = move;
      const saved = await readChoices(file);
      check(saved.tracks[name]?.moved_from === row.dataset.path &&
        saved.tracks[name].audio_hash === row.dataset.audioHash &&
        saved.tracks[name].decision === 'accepted', 'Decisions changed. Check both paths.');
      const source = await locate(folder,row);
      const copy = await destination.getFileHandle(name);
      check(equal((await read(copy,row.dataset,true)).bytes,tags) &&
        equal((await read(source.handle,row.dataset,true)).bytes,tags), 'Files changed. Check both paths.');
      await source.dir.removeEntry(source.name);
      move.label.textContent = 'Moved';
      move.done = true;
    }
    await removeExtras(extras);
    if (staging) {
      check(JSON.stringify(await readChoices(sourceFile)) === before, 'Review decisions changed.');
      await folder.removeEntry(decisionsFile);
      await removeEmptyTree(batchFolder,'_TO_REVIEW');
    }
  }
  applyMoves.onclick = async () => {
    if (pending || !(plannedMoves.length || extras.length)) return;
    if (!workingFolder) {
      await enable.onclick();
      if (workingFolder && !previewMoves.disabled) await previewMoves.onclick();
      else moveStatus.textContent = workingFolder ? 'Return to review to check the latest decisions.' : info.textContent;
      return;
    }
    if (staging) {
      try {
        batchFolder = await window.showDirectoryPicker({id:'swing-batch', mode:'readwrite', startIn:workingFolder});
        await checkBatch(batchFolder,workingFolder);
      } catch (error) {
        moveStatus.textContent = error.name === 'AbortError' ? 'Selection cancelled.' : error.message;
        return;
      }
    }
    get('move-cleanup').hidden = !extras.length;
    get('cleanup-label').textContent = 'Permanently delete ' + extras.length + ' non-MP3 files after verification';
    get('cleanup-list').replaceChildren(...extras.map(item => {
      const li = document.createElement('li');
      li.textContent = item.path;
      return li;
    }));
    const action = plannedMoves.length ? 'Move ' + plannedMoves.length + ' tracks' : '';
    get('move-title').textContent = action ? action + '?' : 'Clean up this folder?';
    confirmMoves.classList.toggle('with-cleanup', !!extras.length);
    confirmMoves.textContent = action + (extras.length ?
      (action ? ' and delete ' : 'Delete ') + extras.length + ' extras' : '');
    moveDialog.showModal();
  };
  confirmMoves.onclick = async () => {
    if (pending || !workingFolder || !(plannedMoves.length || extras.length) || remainingReviews()) return;
    moveDialog.close();
    const plan = plannedMoves;
    pending++;
    get('back-review').disabled = applyMoves.disabled = true;
    moveStatus.textContent = 'Checking files and saved decisions…';
    try {
      await moveBatch(workingFolder,plan);
      get('stage-title').textContent = 'Moves complete';
      get('move-summary').textContent = plan.length + ' moved · ' + (staging ? '_TO_LIBRARY' : workingFolder.name);
      moveStatus.textContent = 'All copies verified. ' + (extras.length ? extras.length + ' non-MP3 files deleted. ' : '') + 'The main library is unchanged.';
      applyMoves.hidden = true;
      get('back-review').hidden = true;
    } catch (error) {
      const done = plan.filter(m => m.done).length;
      moveStatus.className = 'error';
      if (extras.length) get('move-summary').textContent = done + ' moved · ' +
        extras.filter(item => item.removed).length + ' non-MP3 files deleted';
      moveStatus.textContent = 'Stopped after ' + done + ' of ' + plan.length + ' moves. ' +
        error.message + ' Check the folder for partial copies and refresh the report before retrying.';
      get('back-review').disabled = plan.some(m => m.tags);
      plannedMoves = [];
      extras = [];
    } finally {
      pending--;
    }
  };

  previewMoves.onclick = async () => {
    if (previewMoves.disabled) return;
    if (pending) {
      get('progress').textContent = 'Wait for pending edits to finish.';
      return;
    }
    plannedMoves = [];
    extras = [];
    const used = new Set();
    for (const row of eligible) {
      if (staging ? normalize(row.dataset.path) === normalize(row.dataset.flat) : !row.dataset.path.includes('/'))
        used.add(normalize(row.dataset.path));
    }
    if (workingFolder) {
      try {
        extras = await checkFolder(workingFolder);
        if (!staging) for await (const name of workingFolder.keys()) used.add(normalize(name));
      } catch (error) {
        get('progress').textContent = moveStatus.textContent = error.message;
        applyMoves.disabled = true;
        return;
      }
    }
    if (pending || previewMoves.disabled) return;
    const picks = eligible.filter(row => matchesDecision(row,'accepted'))
      .sort((a,b) => a.dataset.order - b.dataset.order);
    const list = get('move-list');
    list.replaceChildren();
    let moves = 0, collisions = 0;
    for (const row of picks){
      const {path,flat} = row.dataset;
      const same = normalize(path) === normalize(flat);
      const ready = same && !staging;
      let name = ready ? path : flat;
      const stem = flat.slice(0,-4);
      const suffix = stem.match(/ \[([1-9]\d{0,8})\]$/);
      let number = suffix ? Number(suffix[1]) : 1;
      const base = suffix ? stem.slice(0,suffix.index) : stem;
      if (!ready) {
        moves++;
        while (!same && used.has(normalize(name))) name = base + ' [' + (++number) + '].mp3';
        if (name !== flat) collisions++;
        used.add(normalize(name));
      }
      const line = document.createElement('div');
      line.className = 'move-row';
      for (const [tag,value] of [['span',path],['b',name],['strong',ready ? 'In place' : 'Move']]){
        const cell = document.createElement(tag);
        cell.textContent = value;
        line.append(cell);
      }
      list.append(line);
      if (!ready) plannedMoves.push({row,name,label:line.lastElementChild});
    }
    stopPlayback();
    get('move-summary').textContent = moves + ' to move · ' + (picks.length - moves) +
      ' already in place · ' + collisions + ' name collisions · ' + (rows.length - picks.length) + ' rejected';
    const supported = !!(window.showDirectoryPicker && crypto.subtle);
    applyMoves.disabled = staging && picks.length !== rows.length;
    moveStatus.className = '';
    applyMoves.hidden = (!moves && !extras.length) || !supported;
    applyMoves.textContent = workingFolder ?
      staging ? 'Select batch folder…' : (moves ? 'Move ' + moves + ' tracks…' : 'Review cleanup…') : 'Select review folder…';
    moveStatus.textContent = applyMoves.disabled ? 'Return to review to resolve rejected MP3s first.' :
      staging && workingFolder ? 'Select the parent folder containing _TO_REVIEW. Confirm the move to _TO_LIBRARY in the next dialog.' :
      extras.length ? 'Preview only. Review ' + extras.length +
      ' non-MP3 files for permanent deletion in the confirmation window.' :
      !moves ? 'All accepted tracks are already in place.' :
      !supported ? 'Open this report in Chrome to move files.' :
      workingFolder ? 'Preview only. Check the filenames before confirming. Rejected MP3s stay in place.' :
      'Select ' + bar.dataset.folder + ' to check the saved decisions and filenames before confirming.';
    get('review-page').hidden = true;
    get('move-page').hidden = false;
    get('stage-title').textContent = 'Move preview';
    get('stage-name').textContent = 'Stage 2';
    window.scrollTo(0,0);
    get('back-review').focus({preventScroll:true});
  };
  get('back-review').onclick = () => {
    get('move-page').hidden = true;
    get('review-page').hidden = false;
    get('stage-title').textContent = 'Listening review';
    get('stage-name').textContent = 'Stage 1';
    previewMoves.focus();
  };
  async function locate(root,row){
    const parts = row.dataset.path.split('/');
    check(parts.every(p => p && p !== '.' && p !== '..' && !p.includes('\\')) && /\.mp3$/i.test(parts.at(-1)));
    const name = parts.pop();
    let dir = root;
    for (const part of parts) dir = await dir.getDirectoryHandle(part);
    return {dir,name,handle:await dir.getFileHandle(name)};
  }
  function dropRow(row){
    if (current && row.contains(current.deck)) stopPlayback();
    const i = rows.indexOf(row);
    rows.splice(i,1);
    text.splice(i,1);
    eligible.splice(eligible.indexOf(row),1);
    row.remove();
  }
  async function deleteRejected(folder,targets){
    if (inApp) {
      await appRequest('purge', {targets:Object.fromEntries(targets.map(r=>[r.dataset.path,r.dataset.audioHash]))});
      for (const row of targets) dropRow(row);
      return;
    }
    const file = await folder.getFileHandle(decisionsFile);
    const stream = await file.createWritable({mode:'exclusive'});
    let data, removed = 0;
    try {
      data = await readChoices(file);
      for (const row of targets){
        const entry = data.tracks[row.dataset.path];
        check(decisionFor(data,row) === 'rejected' && entry.wow === false &&
          row.dataset.decision === 'rejected', 'A decision changed. Reopen the report.');
      }
      for (const row of targets){
        const {dir,name,handle} = await locate(folder,row);
        const snapshot = await read(handle,row.dataset,true);
        check(snapshot.tags.TCOM === row.dataset.pack, 'Composer changed. Check the track before deletion.');
        if (current && row.contains(current.deck)) stopPlayback();
        await dir.removeEntry(name);
        removed++;
        delete data.tracks[row.dataset.path];
        dropRow(row);
      }
    } finally {
      if (removed) {
        try {
          await stream.write(JSON.stringify(data,null,2) + '\n');
          await stream.close();
        } catch (error) {
          await stream.abort().catch(()=>{});
          throw new Error('Could not update the decisions file. ' + error.message);
        }
      } else await stream.abort();
    }
  }
  function enableDeletion(folder){
    purge.onclick = () => {
      if (pending || remainingReviews()) {
        result.textContent = 'Wait for pending edits to finish, then try again.';
        return;
      }
      const targets = rejected();
      if (!targets.length) return;
      get('purge-list').replaceChildren(...targets.map(row => {
        const item = document.createElement('li');
        item.textContent = row.dataset.path;
        return item;
      }));
      confirmDelete.textContent = 'Delete permanently (' + targets.length + ')';
      dialog.showModal();
      confirmDelete.onclick = async () => {
        if (pending || remainingReviews()) return;
        pending++;
        confirmDelete.disabled = get('purge-cancel').disabled = true;
        dialog.oncancel = e => e.preventDefault();
        const before = rows.length;
        let error = '';
        try {
          await deleteRejected(folder,targets);
        } catch (e) {
          error = ' Stopped. ' + e.message;
        } finally {
          pending--;
          confirmDelete.disabled = get('purge-cancel').disabled = false;
          dialog.oncancel = null;
          dialog.close();
          deletionFailed = !!error || before - rows.length !== targets.length;
          updateDecisions();
          result.textContent = 'Deleted ' + (before - rows.length) + ' of ' + targets.length +
            ' review files.' + error + ' Totals above are from before deletion.';
          if (!nextMoves.hidden) nextMoves.focus();
        }
      };
    };
  }

  function updateDecisions(){
    refreshBanner();
    for (const option of decisionFilter.options){
      if (!option.value) continue;
      const count = eligible.filter(row => matchesDecision(row,option.value)).length;
      option.textContent = labels[option.value] + ' (' + count + ')';
    }
    update();
  }
  async function loadChoices(folder){
    let data;
    try {
      data = await readChoices(await folder.getFileHandle(decisionsFile));
    } catch (error) {
      if (error.name !== 'NotFoundError') throw error;
      data = {tracks:{}};
    }
    const moved = new Map(Object.entries(data.tracks).filter(([name,entry]) =>
      /^[^/\\]+\.mp3$/i.test(name) && entry?.moved_from).map(([name,entry]) => [entry.moved_from,name]));
    // A saved HTML snapshot may still list files removed in an earlier session.
    for (const row of [...eligible]){
      try {
        await locate(folder,row);
      } catch (error) {
        if (error.name !== 'NotFoundError') throw error;
        const name = moved.get(row.dataset.path);
        if (!name || data.tracks[name].audio_hash !== row.dataset.audioHash) {
          dropRow(row);
          continue;
        }
        await read(await folder.getFileHandle(name),row.dataset,true);
        remapRow(row,name);
      }
      row.savedChoice = decisionFor(data,row);
      displayDecision(row,row.savedChoice ?? row.dataset.decision);
    }
    updateDecisions();
  }
  async function writeChoice(folder,row,choice,applyComposer){
    const file = await folder.getFileHandle(decisionsFile,{create:true});
    const stream = await file.createWritable({mode:'exclusive'});
    try {
      const data = await readChoices(file);
      check(decisionFor(data,row) === row.savedChoice, 'Decision changed elsewhere. Reopen this report.');
      data.tracks[row.dataset.path] = {
        moved_from:data.tracks[row.dataset.path]?.moved_from,
        audio_hash:row.dataset.audioHash,
        decision:choice === 'wow' ? 'accepted' : choice,
        wow:choice === 'wow'
      };
      await stream.write(JSON.stringify(data,null,2) + '\n');
      await applyComposer();
      await stream.close();
    } catch (error) {
      await stream.abort().catch(()=>{});
      throw error;
    }
    row.savedChoice = choice;
  }
  for (const row of eligible){
    row.querySelector('.song strong').insertAdjacentHTML('afterend','<span class="decision-label"></span>');
    row.querySelector('.comparison > .record').insertAdjacentHTML('beforeend',`
      <div class="choices">
        <div class="decision-group" role="group" aria-label="Review decision">
          <button class="star" data-choice="wow" disabled>☆ WOW</button>
          <button data-choice="accepted" disabled>Accept</button>
          <button data-choice="rejected" disabled>Reject</button>
        </div>
        <span role="status">Enable editing to save decisions</span>
      </div>`);
    displayDecision(row,row.dataset.decision);
  }
  decisionFilter.hidden = false;
  updateDecisions();

  async function open(row,root){
    const record = row.querySelector('.comparison > .record');
    if (record.querySelector('.editor')) return;
    const container = document.createElement('div');
    container.className = 'editor';
    container.textContent = 'Reading tags…';
    record.append(container);
    try {
      if (inApp) {
        editor(row,container,null,{tags:{TCOM:row.dataset.composer,TBPM:row.dataset.bpm || undefined}},null);
        return;
      }
      const {handle} = await locate(root,row);
      editor(row,container,handle,await read(handle,row.dataset,true),root);
    } catch (error) {
      container.textContent = 'Read-only. ' + error.message;
    }
  }

  bar.hidden = false;
  if (inApp) {
    enable.hidden = true;
    autoAdvance.hidden = false;
    bar.classList.add('done');
    info.textContent = 'Decisions, WOW and BPM save to this batch.';
    for (const row of eligible) {
      row.savedChoice = row.dataset.decision;
      row.addEventListener('toggle',()=>{ if (row.open) open(row,null); });
    }
    enableDeletion(null);
    refreshBanner();
    previewMoves.onclick = () => { if (!pending) location.href = './#flatten'; };
    const query = get('query'), album = get('album');
    let lastPath = '', seconds = 0, timer, lastSave = 0;
    function remember() {
      clearTimeout(timer);
      const row = current?.deck.closest('.track') || eligible.find(r=>r.open && !r.hidden);
      if (row && lastPath !== row.dataset.path) { lastPath = row.dataset.path; seconds = 0; }
      if (current?.index === 0) seconds = Math.floor(audio.currentTime || 0);
      lastSave = Date.now();
      appRequest('position',{path:lastPath,seconds,filter,query:query.value,album:album.value,
        decision:decisionFilter.value,auto:autoEnabled()}).catch(()=>{info.textContent='Could not save listening position.';});
    }
    function schedule(){ clearTimeout(timer); timer = setTimeout(remember,350); }
    window.addEventListener('pagehide',remember);
    window.addEventListener('pageshow',e=>{if(e.persisted) location.reload();});
    audio.addEventListener('timeupdate',()=>{if (Date.now()-lastSave>4000) remember();});
    audio.addEventListener('pause',schedule);
    document.addEventListener('click',schedule);
    document.addEventListener('input',schedule);
    document.addEventListener('change',schedule);
    appRequest('resume').then(state=>{
      if (state.auto) autoAdvance.click();
      if (location.hash === '#all') return;
      query.value = state.query || '';
      album.value = state.album || '';
      if (album.selectedIndex < 0) album.selectedIndex = 0;
      decisionFilter.value = state.decision || '';
      filter = state.filter || 'all';
      update();
      const previous = eligible.find(r=>r.dataset.path === state.path);
      const next = r=>!r.hidden && r.dataset.decision === 'undecided';
      const row = (previous && next(previous) && previous) ||
        eligible.slice(eligible.indexOf(previous)+1).find(next) || eligible.find(next) ||
        (previous && !previous.hidden && previous);
      if (!row) return;
      row.open = true;
      lastPath = row.dataset.path;
      seconds = previous === row ? Number(state.seconds) || 0 : 0;
      if (seconds) {
        const resume = document.createElement('button');
        resume.textContent = 'Resume at ' + clock(seconds);
        resume.onclick = ()=>{play(row.querySelector('.deck'),0,'single',seconds);resume.remove();};
        row.querySelector('.sources').prepend(resume);
      }
      requestAnimationFrame(()=>row.scrollIntoView({block:'center'}));
    }).catch(error=>{info.textContent=error.message;});
    return;
  }
  if (!window.showDirectoryPicker || !crypto.subtle){
    enable.hidden = true;
    info.textContent = 'Open this file directly in Chrome to save decisions, WOW and BPM.';
    return;
  }
  info.textContent = 'Choose ' + bar.dataset.folder + ' to save decisions, WOW and BPM.';
  enable.onclick = async () => {
    enable.disabled = true;
    try {
      const folder = await window.showDirectoryPicker({mode:'readwrite'});
      check(folder.name.normalize() === bar.dataset.folder.normalize(), 'Choose ' + bar.dataset.folder + ' for this report.');
      await loadChoices(folder);
      for (const row of eligible){
        row.addEventListener('toggle', () => { if (row.open) open(row,folder); });
        if (row.open) open(row,folder);
      }
      workingFolder = folder;
      enableDeletion(folder);
      enable.hidden = true;
      autoAdvance.hidden = false;
      bar.classList.add('done');
      info.className = '';
      info.textContent = 'Editing ' + folder.name + ' · WOW counts as accepted. Click the selected action again to undo. Reject keeps the file until you confirm deletion at the bottom.';
    } catch (error) {
      enable.disabled = false;
      info.className = 'error';
      info.textContent = error.name === 'AbortError' ? 'Editing off. No files changed.' : error.message;
    }
  };
})();
