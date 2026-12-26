// Levels in and out of the page.
//
// The editor saves a level as Level/NAME.json beside the game.  In the emulator that is a folder of the browser's own
// file system (kept in IndexedDB), so a level made here stays in this browser only.  This lists those files under the
// game, lets each be downloaded (or all of them as one .zip), and takes .json files or such a .zip back in.
//
// The game reads its level folder when it starts and the emulator does not notice files that appear later, so after
// an import the page starts the game again.  Nothing is sent anywhere.
(function () {
  const DIR = '/root/home/username/.wine/drive_c/files/Level';
  const box = document.getElementById('levels'); if (!box) return;
  const listEl = box.querySelector('#levellist'), note = box.querySelector('#levelnote');
  const ready = () => typeof FS !== 'undefined' && FS.readdir && (() => { try { FS.readdir('/root'); return true; } catch (e) { return false; } })();
  const names = () => { try { return FS.readdir(DIR).filter(n => /\.json$/i.test(n)).sort((a, b) => a.localeCompare(b)); } catch (e) { return []; } };
  const say = t => { note.textContent = t; };

  // ---- a plain .zip (stored, no compression) out; stored or deflated entries in
  const crcTable = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
  const crc = b => { let c = 0xffffffff; for (let i = 0; i < b.length; i++) c = crcTable[(c ^ b[i]) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  function zip(files) {                       // [{ name, data: Uint8Array }]
    const enc = new TextEncoder(), parts = [], central = []; let at = 0;
    for (const f of files) {
      const name = enc.encode(f.name), h = new DataView(new ArrayBuffer(30)), c = crc(f.data);
      h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x800, true); h.setUint16(10, 0, true); h.setUint16(12, 0x21, true);
      h.setUint32(14, c, true); h.setUint32(18, f.data.length, true); h.setUint32(22, f.data.length, true); h.setUint16(26, name.length, true);
      const e = new DataView(new ArrayBuffer(46));
      e.setUint32(0, 0x02014b50, true); e.setUint16(4, 20, true); e.setUint16(6, 20, true); e.setUint16(8, 0x800, true); e.setUint16(14, 0x21, true);
      e.setUint32(16, c, true); e.setUint32(20, f.data.length, true); e.setUint32(24, f.data.length, true); e.setUint16(28, name.length, true); e.setUint32(42, at, true);
      parts.push(new Uint8Array(h.buffer), name, f.data); central.push(new Uint8Array(e.buffer), name); at += 30 + name.length + f.data.length;
    }
    const size = central.reduce((n, p) => n + p.length, 0), end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true); end.setUint32(12, size, true); end.setUint32(16, at, true);
    return new Blob([...parts, ...central, new Uint8Array(end.buffer)], { type: 'application/zip' });
  }
  async function unzip(b) {                   // -> [{ name, data }]
    const v = new DataView(b.buffer, b.byteOffset, b.byteLength), out = []; let p = b.length - 22;
    while (p >= 0 && v.getUint32(p, true) !== 0x06054b50) p--;
    if (p < 0) throw new Error('not a zip file');
    let c = v.getUint32(p + 16, true); const n = v.getUint16(p + 10, true);
    for (let i = 0; i < n && v.getUint32(c, true) === 0x02014b50; i++) {
      const method = v.getUint16(c + 10, true), csize = v.getUint32(c + 20, true), nl = v.getUint16(c + 28, true), xl = v.getUint16(c + 30, true), cl = v.getUint16(c + 32, true), lo = v.getUint32(c + 42, true);
      const name = new TextDecoder().decode(b.subarray(c + 46, c + 46 + nl)), start = lo + 30 + v.getUint16(lo + 26, true) + v.getUint16(lo + 28, true), raw = b.subarray(start, start + csize);
      if (!name.endsWith('/')) {
        if (method === 0) out.push({ name, data: raw.slice() });
        else if (method === 8 && window.DecompressionStream) out.push({ name, data: new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer()) });
      }
      c += 46 + nl + xl + cl;
    }
    return out;
  }

  // ---- out
  function download(blob, name) { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 30000); }
  const read = n => FS.readFile(DIR + '/' + n);
  function show() {
    if (!ready()) return;
    const l = names(), key = l.join('|'); if (key === show.last) return; show.last = key;
    listEl.textContent = '';
    if (!l.length) { listEl.textContent = 'None yet. Levels you make with "new level" in the game, or bring in here, are listed.'; return; }
    for (const n of l) {
      const row = document.createElement('span'); row.className = 'level';
      const a = document.createElement('a'); a.href = '#'; a.textContent = n.replace(/\.json$/i, ''); a.title = 'Download ' + n;
      a.onclick = e => { e.preventDefault(); download(new Blob([read(n)], { type: 'application/json' }), n); };
      const x = document.createElement('a'); x.href = '#'; x.textContent = '×'; x.className = 'del'; x.title = 'Remove ' + n + ' from this browser';
      x.onclick = e => { e.preventDefault(); if (!confirm('Remove the level ' + n.replace(/\.json$/i, '') + ' from this browser? The game is started again.')) return;
        try { FS.unlink(DIR + '/' + n); } catch (err) {} say('Removing...'); FS.syncfs(false, () => location.reload()); };
      row.append(a, ' ', x); listEl.append(row, ' ');
    }
  }
  setInterval(show, 2000);
  box.querySelector('#levelsall').onclick = e => { e.preventDefault(); const l = names(); if (!l.length) { say('There are no levels to export yet.'); return; }
    download(zip(l.map(n => ({ name: n, data: read(n) }))), 'platformer-levels.zip'); };

  // ---- in
  // a level's file name is its name in the game: capitals, digits and a few signs, at most 25 characters
  const tidy = n => n.replace(/^.*[\\/]/, '').replace(/\.json$/i, '').toUpperCase().replace(/[^A-Z0-9 !()\-_;,.']/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 25);
  async function take(files) {
    if (!ready()) { say('The game has not started yet; try again in a moment.'); return; }
    let found = [];
    for (const f of files) {
      const b = new Uint8Array(await f.arrayBuffer());
      if (/\.zip$/i.test(f.name) && window.pedTakeOwn) { try { if ((await unzip(b)).some(x => /\.exe$/i.test(x.name))) return window.pedTakeOwn(f); } catch (e) {} }      // the original game's download: its look (play.html)
      if (/\.zip$/i.test(f.name)) { try { found = found.concat((await unzip(b)).filter(x => /\.json$/i.test(x.name))); } catch (e) { say('Could not read ' + f.name + ': ' + e.message); return; } }
      else if (/\.json$/i.test(f.name)) found.push({ name: f.name, data: b });
    }
    const good = [], bad = [];
    for (const f of found) { const name = tidy(f.name); let ok = !!name;
      try { const j = JSON.parse(new TextDecoder().decode(f.data)); ok = ok && j && typeof j === 'object'; } catch (e) { ok = false; }
      (ok ? good : bad).push({ name: name + '.json', data: f.data, from: f.name }); }
    if (!good.length) { say(bad.length ? 'Not a level file: ' + bad.map(x => x.from).join(', ') : 'Choose .json level files, or a .zip of them.'); return; }
    const have = new Set(names().map(n => n.toUpperCase())), over = good.filter(g => have.has(g.name.toUpperCase()));
    if (over.length && !confirm('Replace ' + over.map(g => g.name.replace(/\.json$/i, '')).join(', ') + ' in this browser?')) return;
    try { FS.mkdirTree(DIR); for (const g of good) FS.writeFile(DIR + '/' + g.name, g.data); } catch (e) { say('Could not store the levels: ' + e); return; }
    say('Stored ' + good.length + ' level' + (good.length > 1 ? 's' : '') + (bad.length ? ' (skipped: ' + bad.map(x => x.from).join(', ') + ')' : '') + '. Starting the game again...');
    FS.syncfs(false, err => { if (err) { say('Could not keep the levels: ' + err); return; } location.reload(); });
  }
  box.querySelector('#levelfiles').addEventListener('change', e => { take([...e.target.files]); e.target.value = ''; });
  addEventListener('dragover', e => e.preventDefault(), true);
  addEventListener('drop', e => { const fs = e.dataTransfer ? [...e.dataTransfer.files].filter(f => /\.(json|zip)$/i.test(f.name)) : []; if (fs.length) { e.preventDefault(); e.stopPropagation(); take(fs); } }, true);
  window.pedLevels = { names, zip, unzip, tidy, take };
})();
