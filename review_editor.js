// Inlined by review_html.py. Only the tagged review copy ever gets a write handle.
(() => {
  const eligible = [...document.querySelectorAll('.track[data-audio-hash]')];
  if (!eligible.length) return;
  const bar = document.querySelector('.edit-bar');
  const enable = bar.querySelector('button');
  const info = bar.querySelector('span');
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
  function editor(row, container, handle, snapshot){
    container.innerHTML = `
      <div class="edit-actions">
        <button class="star"></button>
        <label>BPM <input type="text" inputmode="numeric" maxlength="3" autocomplete="off" placeholder="—"></label>
        <button class="tap">Tap beat</button>
      </div>
      <small>Type BPM and press Enter, or tap Space or any arrow key in the field.</small>
      <span role="status"></span>`;
    const star = container.querySelector('.star');
    const input = container.querySelector('input');
    const tap = container.querySelector('.tap');
    const status = container.querySelector('[role=status]');
    const title = row.querySelector('.song strong');
    const bpm = row.querySelector('.comparison > .record b');
    function show(){
      const selected = snapshot.tags.TCOM !== row.dataset.pack;
      star.setAttribute('aria-pressed', String(selected));
      star.textContent = selected ? '★ WOW' : '☆ WOW';
      star.title = 'Set Composer to ' + (selected ? row.dataset.pack : wow());
      title.querySelector('.award')?.remove();
      if (selected) {
        const badge = document.createElement('span');
        badge.className = 'award';
        badge.textContent = ' ★';
        badge.setAttribute('aria-label','WOW');
        title.append(badge);
      }
      bpm.textContent = 'BPM ' + (snapshot.tags.TBPM || '—');
    }
    input.value = snapshot.tags.TBPM || '';
    show();
    let queue = Promise.resolve();
    function commit(id,value){
      pending++;
      status.className = '';
      status.textContent = 'Saving…';
      if (id === 'TCOM') star.disabled = true;
      queue = queue.then(async () => {
        if (snapshot.tags[id] !== value) snapshot = await save(handle,row.dataset,snapshot,id,value);
        show();
        status.textContent = 'Saved · ' + (id === 'TCOM' ? value : 'BPM ' + value);
        status.className = '';
      }).catch(error => {
        if (id === 'TBPM' && input.value === value) input.value = snapshot.tags.TBPM || '';
        status.textContent = 'Save failed. ' + error.message;
        status.className = 'error';
      }).finally(() => {
        if (id === 'TCOM') star.disabled = false;
        pending--;
      });
    }
    star.onclick = () => commit('TCOM', snapshot.tags.TCOM === row.dataset.pack ? wow() : row.dataset.pack);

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
      if (cancel || !/^[1-9]\d{0,2}$/.test(value)){
        input.value = snapshot.tags.TBPM || '';
        status.textContent = cancel ? '' : 'Enter a whole BPM from 1 to 999.';
        return;
      }
      commit('TBPM',value);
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
    tap.onmousedown = e => e.preventDefault();
    tap.onclick = e => beat(e.timeStamp);
    input.onblur = () => finish(beats === 1);
  }

  async function open(row,root){
    const record = row.querySelector('.comparison > .record');
    if (record.querySelector('.editor')) return;
    const container = document.createElement('div');
    container.className = 'editor';
    container.textContent = 'Reading tags…';
    record.append(container);
    try {
      const parts = row.dataset.path.split('/');
      check(parts.every(p => p && p !== '.' && p !== '..') && /\.mp3$/i.test(parts.at(-1)));
      const name = parts.pop();
      let dir = root;
      for (const part of parts) dir = await dir.getDirectoryHandle(part);
      const handle = await dir.getFileHandle(name);
      editor(row,container,handle,await read(handle,row.dataset,true));
    } catch (error) {
      container.textContent = 'Read-only. ' + error.message;
    }
  }

  bar.hidden = false;
  if (!window.showDirectoryPicker || !crypto.subtle){
    enable.hidden = true;
    info.textContent = 'Open this file directly in Chrome to edit WOW and BPM.';
    return;
  }
  info.textContent = 'Choose ' + bar.dataset.folder + ' to save WOW and BPM directly to review MP3s.';
  enable.onclick = async () => {
    enable.disabled = true;
    try {
      const folder = await window.showDirectoryPicker({mode:'readwrite'});
      check(folder.name.normalize() === bar.dataset.folder.normalize(), 'Choose ' + bar.dataset.folder + ' for this report.');
      for (const row of eligible){
        row.addEventListener('toggle', () => { if (row.open) open(row,folder); });
        if (row.open) open(row,folder);
      }
      enable.hidden = true;
      bar.classList.add('done');
      info.className = '';
      info.textContent = 'Editing ' + folder.name + ' · WOW and BPM save directly to the review copy.';
    } catch (error) {
      enable.disabled = false;
      info.className = 'error';
      info.textContent = error.name === 'AbortError' ? 'Editing off. No files changed.' : error.message;
    }
  };
})();
