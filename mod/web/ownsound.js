// The sounds of a visitor's own copy of the game.
//
// When someone drops their Mario Editor v1.4 exe on the page, the game takes its pictures from that file itself
// (mod/reskin/skin.c).  Sound is different: the page plays the sounds (pedgl.js, "sounds"), and it only ships this
// project's.  So the page reads the dropped file's sounds out of it, here, and keeps them in the browser (IndexedDB,
// never sent anywhere); the player then uses those instead of the files in snd/.
//
// The exe is UPX-packed: the game's data (GameMaker's FORM blob with every sound in it) is inside an LZMA stream at
// a fixed place.  This unpacks that stream, finds the blob, and walks its sound table (SOND: name, volume, which
// recording) and its recordings (AUDO: Ogg or WAV files, whole).  The length of each sound, which the game asks
// about, is read from the file's own headers.  Only the v1.4 layout is understood, the same as skin.c.
window.pedOwn = (function () {
  const IMAGEBASE = 0x400000, C_VA = 0xdcb002, C_LEN = 0x9cc108, U_LEN = 0x1395e25;      // mod/unpack.py

  // ---- LZMA, lc=3 lp=0 pb=2 (a port of the decoder in mod/reskin/skin.c)
  function lzma(inp, outLen) {
    const IsMatch = 0, IsRep = 192, IsRepG0 = 204, IsRepG1 = 216, IsRepG2 = 228, IsRep0Long = 240, PosSlot = 432, SpecPos = 688, Align = 802,
      LenCoder = 818, RepLenCoder = 1332, Literal = 1846, probs = new Uint16Array(1846 + (0x300 << 3)).fill(1024), out = new Uint8Array(outLen);
    let ip = 0, range = 0xffffffff, code = 0, bad = false;
    for (let i = 0; i < 5; i++) code = ((code << 8) | inp[ip++]) >>> 0;
    const norm = () => { if (range < 0x1000000) { if (ip >= inp.length) { bad = true; } range = (range << 8) >>> 0; code = ((code << 8) | (inp[ip++] || 0)) >>> 0; } };
    const bit = p => { norm(); const bound = (range >>> 11) * probs[p];
      if (code < bound) { range = bound >>> 0; probs[p] += (2048 - probs[p]) >> 5; return 0; }
      range = (range - bound) >>> 0; code = (code - bound) >>> 0; probs[p] -= probs[p] >> 5; return 1; };
    const tree = (p, n) => { let m = 1; for (let i = 0; i < n; i++) m = (m << 1) | bit(p + m); return m - (1 << n); };
    const rtree = (p, n) => { let m = 1, s = 0; for (let i = 0; i < n; i++) { const b = bit(p + m); m = (m << 1) | b; s |= b << i; } return s; };
    const direct = n => { let v = 0; while (n--) { norm(); range >>>= 1; code = (code - range) >>> 0; const t = (code >>> 31) ? -1 : 0; code = (code + (range & t)) >>> 0; v = ((v << 1) + (t + 1)) >>> 0; } return v; };
    const len = (p, ps) => !bit(p) ? tree(p + 2 + (ps << 3), 3) : !bit(p + 1) ? 8 + tree(p + 130 + (ps << 3), 3) : 16 + tree(p + 258, 8);
    let state = 0, rep0 = 1, rep1 = 1, rep2 = 1, rep3 = 1, pos = 0, prev = 0;
    while (pos < outLen && !bad) {
      const ps = pos & 3;
      if (!bit(IsMatch + (state << 4) + ps)) {
        const p = Literal + 0x300 * (prev >> 5); let sym = 1;
        if (state >= 7) { let mb = out[pos - rep0];
          do { const mbit = (mb >> 7) & 1; mb <<= 1; const b = bit(p + 0x100 + (mbit << 8) + sym); sym = (sym << 1) | b; if (mbit !== b) break; } while (sym < 0x100); }
        while (sym < 0x100) sym = (sym << 1) | bit(p + sym);
        prev = sym & 255; out[pos++] = prev; state = state < 4 ? 0 : state < 10 ? state - 3 : state - 6; continue;
      }
      let n;
      if (bit(IsRep + state)) {
        if (!bit(IsRepG0 + state)) {
          if (!bit(IsRep0Long + (state << 4) + ps)) { if (rep0 > pos) return null; state = state < 7 ? 9 : 11; prev = out[pos - rep0]; out[pos++] = prev; continue; }
        } else { let d;
          if (!bit(IsRepG1 + state)) d = rep1; else { if (!bit(IsRepG2 + state)) d = rep2; else { d = rep3; rep3 = rep2; } rep2 = rep1; }
          rep1 = rep0; rep0 = d; }
        n = len(RepLenCoder, ps); state = state < 7 ? 8 : 11;
      } else {
        rep3 = rep2; rep2 = rep1; rep1 = rep0; state = state < 7 ? 7 : 10; n = len(LenCoder, ps);
        const slot = tree(PosSlot + ((n < 4 ? n : 3) << 6), 6);
        if (slot >= 4) { const nd = (slot >> 1) - 1; rep0 = ((2 | (slot & 1)) << nd) >>> 0;
          if (slot < 14) rep0 += rtree(SpecPos + rep0 - slot - 1, nd); else { rep0 = (rep0 + ((direct(nd - 4) << 4) >>> 0)) >>> 0; rep0 += rtree(Align, 4); }
        } else rep0 = slot;
        rep0 = (rep0 + 1) >>> 0; if (rep0 === 0) break;
      }
      n += 2; if (rep0 > pos) return null;
      while (n-- && pos < outLen) { prev = out[pos - rep0]; out[pos++] = prev; }
    }
    return bad || pos !== outLen ? null : out;
  }

  // ---- how long a sound file plays, in ms, from its headers (0 if it cannot be told)
  function length(b) {
    const v = new DataView(b.buffer, b.byteOffset, b.byteLength);
    if (b[0] === 0x52 && b[1] === 0x49 && b[2] === 0x46 && b[3] === 0x46) {               // RIFF: bytes of data / bytes a second
      let p = 12, rate = 0;
      while (p + 8 <= b.length) { const id = String.fromCharCode(b[p], b[p + 1], b[p + 2], b[p + 3]), n = v.getUint32(p + 4, true);
        if (id === 'fmt ') rate = v.getUint32(p + 16, true); if (id === 'data') return rate ? Math.round(1000 * n / rate) : 0; p += 8 + n + (n & 1); }
      return 0;
    }
    if (b[0] !== 0x4f || b[1] !== 0x67 || b[2] !== 0x67 || b[3] !== 0x53) return 0;        // Ogg Vorbis: last page's sample count / rate
    let rate = 0; for (let p = 0; p < Math.min(b.length - 16, 200); p++) if (b[p] === 1 && b[p + 1] === 0x76 && b[p + 2] === 0x6f && b[p + 3] === 0x72 && b[p + 4] === 0x62 && b[p + 5] === 0x69 && b[p + 6] === 0x73) { rate = v.getUint32(p + 12, true); break; }
    for (let p = b.length - 27; p >= 0 && rate; p--) if (b[p] === 0x4f && b[p + 1] === 0x67 && b[p + 2] === 0x67 && b[p + 3] === 0x53) {
      const lo = v.getUint32(p + 6, true), hi = v.getUint32(p + 10, true); if (hi === 0xffffffff) continue; return Math.round(1000 * (hi * 4294967296 + lo) / rate); }
    return 0;
  }

  // ---- the exe's bytes -> [{ i, name, ms, gain, data }] or null if it is not a v1.4 exe
  function extract(exe) {
    const v = new DataView(exe.buffer, exe.byteOffset, exe.byteLength);
    if (exe.length < 0x1000 || v.getUint16(0, true) !== 0x5a4d) return null;
    const pe = v.getUint32(0x3c, true); if (pe + 0x200 > exe.length || v.getUint32(pe, true) !== 0x4550) return null;
    const nsec = v.getUint16(pe + 6, true), sec0 = pe + 24 + v.getUint16(pe + 20, true); let off = -1;
    for (let s = 0; s < nsec; s++) { const h = sec0 + 40 * s, va = v.getUint32(h + 12, true), raw = v.getUint32(h + 16, true), ptr = v.getUint32(h + 20, true), rva = C_VA - IMAGEBASE;
      if (rva >= va && rva + C_LEN <= va + raw) off = ptr + rva - va; }
    if (off < 0 || off + C_LEN > exe.length) return null;
    const u = lzma(exe.subarray(off, off + C_LEN), U_LEN); if (!u) return null;
    const d = new DataView(u.buffer); let form = -1;
    for (let p = 0; p + 12 < u.length; p++) if (u[p] === 0x46 && u[p + 1] === 0x4f && u[p + 2] === 0x52 && u[p + 3] === 0x4d && u[p + 8] === 0x47 && u[p + 9] === 0x45 && u[p + 10] === 0x4e && u[p + 11] === 0x38) { form = p; break; }
    if (form < 0) return null;
    const end = form + 8 + d.getUint32(form + 4, true), chunk = {};
    for (let p = form + 8; p + 8 <= end;) { const n = d.getUint32(p + 4, true); chunk[String.fromCharCode(u[p], u[p + 1], u[p + 2], u[p + 3])] = p + 8; p += 8 + n; }
    if (!chunk.SOND || !chunk.AUDO) return null;
    const str = o => { let s = ''; for (let p = form + o; u[p]; p++) s += String.fromCharCode(u[p]); return s; };
    const nsnd = d.getUint32(chunk.SOND, true), naud = d.getUint32(chunk.AUDO, true), list = [];
    for (let i = 0; i < nsnd; i++) {
      const e = form + d.getUint32(chunk.SOND + 4 + 4 * i, true), aid = d.getInt32(e + 32, true);
      if (aid < 0 || aid >= naud) { list.push(null); continue; }
      const a = form + d.getUint32(chunk.AUDO + 4 + 4 * aid, true), n = d.getUint32(a, true), data = u.slice(a + 4, a + 4 + n);
      list.push({ i, name: str(d.getUint32(e, true)), gain: +d.getFloat32(e + 20, true).toFixed(3), ms: length(data), data: data.buffer });
    }
    return list.some(x => x && x.ms) ? list : null;
  }

  // ---- kept in the browser
  const db = () => new Promise((ok, no) => { const r = indexedDB.open('ped-own-sounds', 1); r.onupgradeneeded = () => r.result.createObjectStore('s'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
  const tx = (d, mode, f) => new Promise((ok, no) => { const t = d.transaction('s', mode), out = f(t.objectStore('s')); t.oncomplete = () => ok(out && out.result); t.onerror = t.onabort = () => no(t.error); });
  async function save(list) {
    const d = await db();
    await tx(d, 'readwrite', s => { s.clear(); s.put(list.map(x => x && { i: x.i, name: x.name, gain: x.gain, ms: x.ms }), 'list'); for (const x of list) if (x) s.put(x.data, 'd' + x.i); });
    d.close();
  }
  async function clear() { const d = await db(); await tx(d, 'readwrite', s => { s.clear(); }); d.close(); }
  async function list() { try { const d = await db(), l = await tx(d, 'readonly', s => s.get('list')); d.close(); return l || null; } catch (e) { return null; } }
  async function data(i) { const d = await db(), b = await tx(d, 'readonly', s => s.get('d' + i)); d.close(); return b; }
  return { extract, save, clear, list, data, length };
})();
