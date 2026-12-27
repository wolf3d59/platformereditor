/* pedgl.js - the page's half of the drawing bridge (see stream.h for the other half).
 *
 * The game runs inside the Boxedwine emulator.  Its stand-in d3d9.dll writes
 * drawing commands into a ring buffer in its own memory; that memory lives in
 * the emulator's WebAssembly heap, which this script can read.  We find the
 * ring, tell the DLL we are listening, and replay the commands with WebGL on a
 * canvas laid over the emulator's own.
 */
(function () {
  'use strict';
  const MAGIC0 = 0x43444550, MAGIC1 = 0x214e4148;       // "PEDCHAN!"
  const PAY = 4080;                                      // ring bytes per 4 KB page (16-byte label)
  const OP = { BACKBUF: 1, RT: 2, PNG: 3, DATA: 4, FREE: 5, TARGET: 6, VIEWPORT: 7, STATE: 8, MATRIX: 9, DRAW: 10, CLEAR: 11, BLIT: 12, PRESENT: 13, SOUND: 14 };

  let pageAt = null;        // heap offset of each ring page, by index
  let ring = 0, rd = 0, rdpos = 0;                       // ring size; bytes read in all; read position in the ring
  let cur = null, busy = false;                          // command being assembled; waiting on an image decode
  let frames = 0, cmds = 0, lastReport = performance.now();
  const DEBUG = /[?&]gldebug/.test(location.search); let debugLeft = 8;      // ...&gldebug names the command behind a WebGL error

  const heap = () => (typeof wasmMemory !== 'undefined' && wasmMemory) ? wasmMemory.buffer : null;

  // ---------------------------------------------------------------- sounds
  // The game's sounds, played here.  snd/index.json lists them (number, file, length, volume); if it is there, and
  // the visitor is not playing with the look and sound of their own copy, the game is told so through two things in
  // the gamepad page (word 127: "the page plays the sounds"; from word 128: each sound's length in ms) and from then
  // on sends requests instead of sound (OP.SOUND, see gmaudio.h): play, stop, pause, volume, pitch.  The files are
  // decoded by the browser; the short ones are fetched at once, the music when it is first wanted.  With a visitor's
  // own copy of the game the list and the files are the ones read out of that copy (ownsound.js) instead.
  const sfx = (function () {
    const S = { settled: false, list: null, plays: 0, late: 0, dupes: 0, lastAt: new Map(), loaded: 0, voices: new Map(), bufs: new Map(), ctx: null, master: null, assetGain: new Map(), assetPitch: new Map() };
    const own = (() => { try { return !!localStorage.getItem('pedOwnLook'); } catch (e) { return false; } })();
    if (!window.AudioContext || /[?&]pagesound=0/.test(location.search)) S.settled = true;
    // a visitor's own copy of the game: its sounds, read out of it when it was dropped on the page (ownsound.js).
    // If there are none (not a file that could be read), the game plays its own sound inside the emulator as before.
    else if (own) Promise.resolve(window.pedOwn ? window.pedOwn.list() : null).then(l => { if (l) { S.list = l; S.own = true; } }, () => {}).then(() => { S.settled = true; if (S.list) start(); });
    else fetch('snd/index.json').then(r => r.ok ? r.json() : null).then(j => { S.list = j; }, () => {}).then(() => { S.settled = true; if (S.list) start(); });
    function start() {
      S.ctx = new AudioContext({ latencyHint: 'interactive' }); S.master = S.ctx.createGain();
      // many effects at once (a screen full of enemies) add up to far more than full scale: a limiter, not clipping
      const lim = S.ctx.createDynamicsCompressor(); lim.threshold.value = -8; lim.knee.value = 6; lim.ratio.value = 20; lim.attack.value = 0.002; lim.release.value = 0.12;
      S.master.connect(lim); lim.connect(S.ctx.destination);
      const wake = () => { if (S.ctx.state !== 'running') S.ctx.resume(); };
      for (const ev of ['keydown', 'mousedown', 'touchstart', 'gamepadconnected']) addEventListener(ev, wake, true);
      // the short sounds now, one after another, so that the first jump is not silent
      (async () => { for (const e of S.list) if (e && e.ms < 9000) await buffer(e.i).catch(() => {}); })();
    }
    function buffer(i) {
      if (!S.bufs.has(i)) { const e = S.list[i];
        S.bufs.set(i, (S.own ? window.pedOwn.data(i) : fetch('snd/' + e.file).then(r => r.arrayBuffer())).then(b => S.ctx.decodeAudioData(b)).then(b => { S.loaded++; S.bufs.set(i, b); return b; })); }
      return Promise.resolve(S.bufs.get(i));
    }
    S.attach = (u, pad) => {
      if (!S.list) return;
      for (const e of S.list) if (e && e.i < 256) u[pad + 128 + e.i] = Math.max(1, Math.round(e.ms));
      u[pad + 127] = 1; console.log('ped: the page plays the game\'s sounds (' + S.list.filter(Boolean).length + ' listed)');
    };
    const pick = id => id >= 100000 ? (S.voices.has(id) ? [S.voices.get(id)] : []) : id < 0 ? [...S.voices.values()] : [...S.voices.values()].filter(v => v.asset === id);
    function begin(v, offset) {                       // (re)start a voice's source at an offset in seconds
      const src = S.ctx.createBufferSource(); src.buffer = v.buf; src.loop = v.loop; src.playbackRate.value = v.pitch;
      src.connect(v.gain); src.onended = () => { if (v.src === src && !v.paused) S.voices.delete(v.handle); };
      v.src = src; v.t0 = S.ctx.currentTime - offset / v.pitch; src.start(0, v.loop ? offset % v.buf.duration : Math.min(offset, v.buf.duration));
    }
    const halt = v => { if (v.src) { const s = v.src; v.src = null; try { s.stop(); } catch (e) {} } };
    S.command = (cmd, id, asset, a, b, c) => {
      if (!S.ctx) return;
      const now = S.ctx.currentTime;
      if (cmd === 1) {                                 // play: handle, sound, loop, gain and pitch in thousandths
        const e = S.list[asset]; if (!e) return; S.plays++;
        // the same effect again within a twentieth of a second only makes it louder: one is enough.  And at most 16
        // effects at a time, as in the game's own mixer: the oldest gives way.
        if (!a) { const t = performance.now(); if (t - (S.lastAt.get(asset) || -1e9) < 50) { S.dupes++; return; } S.lastAt.set(asset, t);
          const fx = [...S.voices.values()].filter(v => !v.loop); if (fx.length >= 16) { halt(fx[0]); S.voices.delete(fx[0].handle); } }
        const v = { handle: id, asset, loop: !!a, pitch: (c || 1000) / 1000, paused: false, src: null, buf: null, gain: S.ctx.createGain(), asked: performance.now() };
        v.gain.gain.value = (e.gain === undefined ? 1 : e.gain) * b / 1000; v.gain.connect(S.master); S.voices.set(id, v);
        buffer(asset).then(buf => {
          if (S.voices.get(id) !== v) return;            // stopped while it was loading
          const waited = (performance.now() - v.asked) / 1000;
          if (!v.loop && waited > 0.3) { S.late++; S.voices.delete(id); return; }   // a late effect is worse than none; music just starts late
          v.buf = buf; if (!v.paused) begin(v, 0);
        }, () => S.voices.delete(id));
      } else if (cmd === 2 || cmd === 3) { for (const v of pick(id)) { halt(v); S.voices.delete(v.handle); } }
      else if (cmd === 4) { for (const v of S.voices.values()) halt(v); S.voices.clear(); }
      else if (cmd === 5) { for (const v of pick(id)) if (!v.paused) { v.paused = true; v.at = v.src ? (now - v.t0) * v.pitch : 0; halt(v); } }
      else if (cmd === 6) { for (const v of pick(id)) if (v.paused) { v.paused = false; if (v.buf) begin(v, v.at || 0); } }
      else if (cmd === 7) { const e = S.list[asset >= 0 && asset < 100000 ? asset : -1];
        for (const v of pick(id)) { const g = (S.list[v.asset].gain === undefined ? 1 : S.list[v.asset].gain) * a / 1000;
          v.gain.gain.cancelScheduledValues(now); if (b > 0) { v.gain.gain.setValueAtTime(v.gain.gain.value, now); v.gain.gain.linearRampToValueAtTime(g, now + b / 1000); } else v.gain.gain.setValueAtTime(g, now); } }
      else if (cmd === 8) { for (const v of pick(id)) { if (v.src) { const at = (now - v.t0) * v.pitch; v.pitch = a / 1000; v.t0 = now - at / v.pitch; v.src.playbackRate.value = v.pitch; } else v.pitch = a / 1000; } }
      else if (cmd === 9) S.master.gain.setValueAtTime(a / 1000, now);
      else if (cmd === 10) { for (const v of pick(id)) { if (v.paused) v.at = a / 1000; else if (v.buf) { halt(v); begin(v, a / 1000); } } }
    };
    window.pedSfx = S;
    return S;
  })();

  // ---------------------------------------------------------------- find the ring
  function findRing() {
    const buf = heap(); if (!buf || !sfx.settled) return false;      // (the list of sounds is asked for first: see "sounds")
    const u = new Uint32Array(buf, 0, buf.byteLength >> 2), found = []; let count = 0;
    for (let i = 0, n = u.length - 4; i < n; i++) {
      if (u[i] === MAGIC0 && u[i + 1] === MAGIC1) { found.push(i); count = u[i + 3]; }
    }
    if (!count || found.length < count) return false;
    const at = new Array(count).fill(-1);
    for (const i of found) if (u[i + 3] === count && u[i + 2] < count) at[u[i + 2]] = i * 4;
    if (at.includes(-1)) return false;
    pageAt = at; ring = u[(at[0] >> 2) + 7];
    rd = u[(at[0] >> 2) + 4]; rdpos = rd % ring;        // nothing is written before we attach, so this is 0
    u[(at[0] >> 2) + 5] = rd;
    sfx.attach(u, (at[u[(at[0] >> 2) + 13]] >> 2) + 4);  // before the game is told anyone is here
    u[(at[0] >> 2) + 6] = 1;                             // "a page is listening"
    console.log('ped: drawing bridge attached, ' + count + ' pages');
    return true;
  }


  // ---------------------------------------------------------------- sound
  // The game's stand-in dsound.dll copies the sound it mixes into a second ring (stream.h).  An audio
  // worklet reads that ring straight from the emulator's memory and plays it.  The game writes by its own
  // clock, so the worklet keeps a small cushion and skips ahead if it ever falls far behind.
  let audio = null;
  const WORKLET = `registerProcessor('ped-ring', class extends AudioWorkletProcessor {
    constructor(o) { super(); const p = o.processorOptions; Object.assign(this, p);
      this.u32 = new Uint32Array(p.buf); this.i16 = new Int16Array(p.buf); this.f32 = new Float32Array(p.buf);
      this.rd = Atomics.load(this.u32, p.written); this.pos = this.rd % p.ring; this.going = false; this.n = 0; this.gaps = 0; this.peak = 0; }
    process(inputs, outputs) {
      const out = outputs[0], frames = out[0].length, fb = this.frame, need = frames * fb, PAY = 4080;
      let have = (Atomics.load(this.u32, this.written) - this.rd) >>> 0;
      const skip = n => { this.rd = (this.rd + n) >>> 0; this.pos = (this.pos + n) % this.ring; have -= n; };
      if (have > this.ring) skip(have - this.cushion - (have - this.cushion) % fb);           // lapped: the ring was overwritten
      else if (have > this.most) skip(have - this.cushion - (have - this.cushion) % fb);      // too far behind: catch up
      else if (this.going && have > this.cushion + this.slack) skip(fb);                        // drifting behind: drop one sample
      if (!this.going && have >= this.cushion) this.going = true;
      if (this.going && have < need) { this.going = false; this.gaps++; }                     // ran dry: wait for the cushion again
      if (this.going) for (let i = 0; i < frames; i++) {
        for (let c = 0; c < out.length; c++) {
          const at = this.pages[(this.pos / PAY) | 0] + 16 + this.pos % PAY + Math.min(c, this.channels - 1) * (fb / this.channels);
          const v = this.float ? this.f32[at >> 2] : this.i16[at >> 1] / 32768;
          out[c][i] = v; const m = v < 0 ? -v : v; if (m > this.peak) this.peak = m;
        }
        this.pos += fb; if (this.pos >= this.ring) this.pos -= this.ring; this.rd = (this.rd + fb) >>> 0;
      }
      if (++this.n % 1500 === 0) { this.port.postMessage({ gaps: this.gaps, peak: this.peak, behind: have / fb }); this.peak = 0; this.gaps = 0; }
      return true;
    } });`;
  function audioStart() {
    const u = new Uint32Array(heap()), c = pageAt[0] >> 2, rate = u[c + 17], channels = u[c + 18], bits = u[c + 19] & 255, float = u[c + 19] > 255;
    if (!rate || audio || !window.AudioContext || !(bits === 16 || (float && bits === 32))) return;
    const ctx = audio = new AudioContext({ sampleRate: rate, latencyHint: 'interactive' }), frame = channels * bits / 8;
    const ms = n => Math.round(rate * n / 1000) * frame;
    ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }))).then(() => {
      const node = new AudioWorkletNode(ctx, 'ped-ring', { numberOfInputs: 0, outputChannelCount: [2], processorOptions: {
        buf: heap(), written: c + 16, ring: u[c + 15] - u[c + 15] % frame, pages: pageAt.slice(u[c + 14]), frame, channels, float, cushion: ms(60), slack: ms(25), most: ms(250) } });
      node.port.onmessage = e => { window.pedSound = e.data; if (DEBUG) console.log('ped: sound peak ' + e.data.peak.toFixed(3) + ', ' + e.data.gaps + ' gaps, ' + Math.round(e.data.behind * 1000 / rate) + ' ms waiting'); };
      node.connect(ctx.destination); window.pedSoundNode = node;          // (kept in reach for tests that record it)
      if (ctx.sampleRate !== rate) console.log('ped: the browser plays at ' + ctx.sampleRate + ' Hz, not the game\'s ' + rate + ': sound will be off pitch');
      console.log('ped: sound attached, ' + rate + ' Hz, ' + channels + ' channels, ' + (float ? 'float' : bits + ' bit') + ', ' + ctx.state);
    }, e => console.log('ped: sound failed: ' + e));
    // browsers keep sound off until the visitor does something
    const wake = () => { if (ctx.state !== 'running') ctx.resume(); };
    for (const ev of ['keydown', 'mousedown', 'touchstart', 'gamepadconnected']) addEventListener(ev, wake, true);
  }

  // ---------------------------------------------------------------- gamepads
  // The browser's gamepads, written the way XInput reports them into the page our xinput1_3.dll reads
  // (noinput.c).  The first connected pad is pad 1.  Only "standard" layouts are mapped button for button.
  const XBTN = [0x1000, 0x2000, 0x4000, 0x8000, 0x100, 0x200, 0, 0, 0x20, 0x10, 0x40, 0x80, 1, 2, 4, 8];
  const padLast = ['', '', '', '']; let padTicks = 0;
  function pads() {
    if (!pageAt) return;
    const u = new Uint32Array(heap()), base = (pageAt[u[(pageAt[0] >> 2) + 13]] >> 2) + 4;
    const list = [...(navigator.getGamepads ? navigator.getGamepads() : [])].filter(g => g && g.connected).slice(0, 4);
    if (DEBUG && list.length && ++padTicks % 1500 === 0) console.log('ped: the game has asked for gamepads 1-4 this often: ' + [0, 1, 2, 3].map(i => u[base + 20 + i]).join(' '));
    const touch = window.pedTouch && window.pedTouch.on ? window.pedTouch : null;     // the thumb controls (touch.js) are part of pad 1
    for (let i = 0; i < 4; i++) {
      const g = list[i], t = i === 0 ? touch : null, at = base + i * 5;
      if (!g && !t) { if (padLast[i]) { u[at] = 0; u[base + 28]++; padLast[i] = ''; console.log('ped: gamepad ' + (i + 1) + ' gone'); } continue; }
      let b = t ? t.bits : 0; if (g) for (let k = 0; k < 16; k++) if (XBTN[k] && g.buttons[k] && g.buttons[k].pressed) b |= XBTN[k];
      const trig = k => g && g.buttons[k] ? Math.round(g.buttons[k].value * 255) : 0;
      const stick = (k, sign) => { const v = Math.round((g && g.axes[k] || 0) * sign * 32767); return (v < -32768 ? -32768 : v > 32767 ? 32767 : v) & 0xffff; };
      const w0 = (b | trig(6) << 16 | trig(7) << 24) >>> 0, w1 = (stick(0, 1) | stick(1, -1) << 16) >>> 0, w2 = (stick(2, 1) | stick(3, -1) << 16) >>> 0;
      const now = w0 + ',' + w1 + ',' + w2;
      if (now !== padLast[i]) {
        if (!padLast[i]) console.log('ped: gamepad ' + (i + 1) + ': ' + (g ? g.id + (g.mapping === 'standard' ? '' : ' (not a standard layout; buttons may be mixed up)') : 'the thumb controls'));
        u[at + 2] = w0; u[at + 3] = w1; u[at + 4] = w2; u[at + 1]++; u[at] = 1;
        if (!padLast[i]) u[base + 28]++;                 // a pad arrived: d3d9.dll tells the game to look again
        padLast[i] = now;
      }
    }
  }
  setInterval(() => { if (pageAt) { pads(); if (!audio) audioStart(); } }, 4);

  // ---------------------------------------------------------------- profiling aid (pedtest.txt bit 32)
  // The game thread spins with marker values in its registers; find them, then let a worker sample the
  // emulated instruction pointer.  window.pedProf('reset') / pedProf('dump') control it.
  let profCtl = null;
  function profAttach() {
    const buf = heap(), u = new Uint32Array(buf, 0, buf.byteLength >> 2), c = pageAt[0] >> 2;
    const spin = u[c + 9]; let regs = -1, eip = -1;
    for (let i = 0, n = u.length - 8; i < n; i++) {
      if (u[i] === 0x50454431 && u[i + 1] === 0x50454432 && u[i + 3] === 0x50454433 && u[i + 6] === 0x50454436 && u[i + 7] === 0x50454437) {
        for (let k = -600; k < 600; k++) if (u[i + k] >= spin && u[i + k] < spin + 64) { regs = i; eip = i + k; break; }
        if (eip >= 0) break;
      }
    }
    console.log('prof: registers at word ' + regs + ', instruction pointer ' + (eip - regs) + ' words on, spin loop at ' + spin.toString(16));
    if (eip >= 0) {
      const src = `onmessage = e => { const u = new Uint32Array(e.data.buf), ctl = e.data.ctl, eip = e.data.eip, idle = e.data.idle;
        let m = new Map(), n = 0, skipped = 0;
        for (;;) { Atomics.wait(ctl, 0, 0, 1); const cmd = Atomics.exchange(ctl, 0, 0);
          if (cmd === 1) { m = new Map(); n = skipped = 0; } if (cmd === 2) postMessage({ n, skipped, list: [...m] });
          if (u[idle]) { skipped++; continue; } const a = u[eip]; m.set(a, (m.get(a) || 0) + 1); n++; } }`;
      const w = new Worker(URL.createObjectURL(new Blob([src], { type: 'text/javascript' })));
      profCtl = new Int32Array(new SharedArrayBuffer(8));
      w.onmessage = e => { const l = e.data.list.sort((a, b) => b[1] - a[1]);
        console.log('prof: dump ' + e.data.n + ' samples, ' + e.data.skipped + ' skipped while waiting, ' + l.length + ' places');
        for (let i = 0; i < l.length; i += 40) console.log('prof: ' + l.slice(i, i + 40).map(x => x[0].toString(16) + ':' + x[1]).join(' '));
        console.log('prof: end of dump'); };
      w.postMessage({ buf, ctl: profCtl, eip, idle: c + 10 });
    }
    u[c + 8] = 1;
  }
  // hot-block recording in a patched emulator (boxedwine/README.md): pedBlocks('start'), later pedBlocks('dump'); pedBlocks('report') in a verification build
  window.pedBlocks = what => { if (pageAt) new Uint32Array(heap())[(pageAt[0] >> 2) + 12] = what === 'start' ? 1 : what === 'dump' ? 2 : 3; };
  window.pedProf = what => { if (profCtl) { Atomics.store(profCtl, 0, what === 'reset' ? 1 : 2); Atomics.notify(profCtl, 0); } };
  setInterval(() => { if (pageAt && !profCtl) { const u = new Uint32Array(heap()); const c = pageAt[0] >> 2; if (u[c + 11] && !u[c + 8]) profAttach(); } }, 200);

  // ---------------------------------------------------------------- WebGL
  const canvas = document.createElement('canvas');
  canvas.id = 'pedgl'; canvas.width = 384; canvas.height = 216;
  const gl = canvas.getContext('webgl', { alpha: false, antialias: false, depth: false, stencil: false, preserveDrawingBuffer: true, premultipliedAlpha: false });
  window.pedglCanvas = canvas;

  const VS = `
    attribute vec3 aPos; attribute vec4 aCol; attribute vec2 aUV;
    uniform mat4 uM; uniform vec2 uPix; uniform float uFlip;
    varying vec4 vCol; varying vec2 vUV;
    void main() {
      vec4 p = uM * vec4(aPos, 1.0);
      // Direct3D 9 puts pixel centres on whole numbers, WebGL on halves: shift half a pixel.
      // Off-screen surfaces are drawn upside down so that row 0 is the top, as in a loaded image.
      gl_Position = vec4(p.x + uPix.x * p.w, uFlip * (p.y - uPix.y * p.w), 0.0, p.w);
      vCol = aCol.bgra; vUV = aUV;
    }`;
  const FS = `
    precision highp float;
    uniform sampler2D uTex; uniform float uSwap; uniform vec2 uAlphaTest;
    varying vec4 vCol; varying vec2 vUV;
    vec3 rgb2hsv(vec3 c) {
      vec4 K = vec4(0.0, -1.0 / 3.0, 2.0 / 3.0, -1.0);
      vec4 p = mix(vec4(c.bg, K.wz), vec4(c.gb, K.xy), step(c.b, c.g));
      vec4 q = mix(vec4(p.xyw, c.r), vec4(c.r, p.yzx), step(p.x, c.r));
      float d = q.x - min(q.w, q.y);
      return vec3(abs(q.z + (q.w - q.y) / (6.0 * d + 1.0e-10)), d / (q.x + 1.0e-10), q.x);
    }
    vec3 hsv2rgb(vec3 c) {
      vec3 p = abs(fract(c.xxx + vec3(1.0, 2.0 / 3.0, 1.0 / 3.0)) * 6.0 - 3.0);
      return c.z * mix(vec3(1.0), clamp(p - 1.0, 0.0, 1.0), c.y);
    }
    void main() {
      vec4 t = texture2D(uTex, vUV);
      if (uSwap > 0.5) {            // Player 2: mod/swap_ps.hlsl
        vec3 h = rgb2hsv(t.rgb);
        float red = step(min(h.x, 1.0 - h.x), 0.0389) * step(0.72, h.y) * step(0.25, h.z);
        vec3 g = hsv2rgb(vec3(fract(h.x + 0.33333), h.y, h.z * 0.85));
        t.rgb = mix(t.rgb * vec3(0.55, 1.0, 0.62), g, red);
      }
      vec4 c = vCol * t;
      if (uAlphaTest.x > 0.5 && c.a <= uAlphaTest.y) discard;
      gl_FragColor = c;
    }`;
  function shader(type, src) { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) console.log('ped: shader: ' + gl.getShaderInfoLog(s)); return s; }
  const U = {}; let white = null;
  function setupGL() {
  const prog = gl.createProgram();
  gl.attachShader(prog, shader(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FS));
  gl.bindAttribLocation(prog, 0, 'aPos'); gl.bindAttribLocation(prog, 1, 'aCol'); gl.bindAttribLocation(prog, 2, 'aUV');
  gl.linkProgram(prog); gl.useProgram(prog);
  for (const n of ['uM', 'uPix', 'uFlip', 'uTex', 'uSwap', 'uAlphaTest']) U[n] = gl.getUniformLocation(prog, n);
  gl.uniform1i(U.uTex, 0);
  const vbuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, vbuf);
  gl.enableVertexAttribArray(0); gl.enableVertexAttribArray(1); gl.enableVertexAttribArray(2);
  gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0);              // the game's vertex: x y z, colour, u v
  gl.vertexAttribPointer(1, 4, gl.UNSIGNED_BYTE, true, 24, 12);
  gl.vertexAttribPointer(2, 2, gl.FLOAT, false, 24, 16);
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
  gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
  }

  function newTexture(w, h, pixels) {
    const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    if (pixels && pixels.byteLength === undefined) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, pixels);   // an image
    else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, pixels || null);
    return t;
  }
  function newTarget(w, h) {
    const tex = newTexture(w, h, null), fbo = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    return { tex, fbo, w, h };
  }
  const objs = new Map();                        // id -> { tex, fbo?, w, h, src? }; id 0 is the back buffer
  setupGL(); white = newTexture(1, 1, new Uint8Array([255, 255, 255, 255]));
  objs.set(0, newTarget(384, 216));
  // Browsers may throw the WebGL context away (driver reset, memory pressure, a busy start-up).  Everything
  // the game uploaded is kept here as well, so the context can be rebuilt and the next frame drawn as usual.
  canvas.addEventListener('webglcontextlost', e => { console.log('ped: WebGL context lost; waiting for the browser to restore it'); e.preventDefault(); });
  window.pedglLoseForTest = () => { const x = gl.getExtension('WEBGL_lose_context'); x.loseContext(); setTimeout(() => x.restoreContext(), 500); };
  canvas.addEventListener('webglcontextrestored', () => {
    setupGL(); white = newTexture(1, 1, new Uint8Array([255, 255, 255, 255]));
    for (const o of objs.values()) {
      if (o.src) o.tex = newTexture(o.w, o.h, o.src); else Object.assign(o, newTarget(o.w, o.h));
    }
    stateDirty = true; console.log('ped: WebGL context restored, ' + objs.size + ' surfaces rebuilt');
  });
  const IDENT = new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
  const BLEND = { 1: gl.ZERO, 2: gl.ONE, 3: gl.SRC_COLOR, 4: gl.ONE_MINUS_SRC_COLOR, 5: gl.SRC_ALPHA, 6: gl.ONE_MINUS_SRC_ALPHA,
                  7: gl.DST_ALPHA, 8: gl.ONE_MINUS_DST_ALPHA, 9: gl.DST_COLOR, 10: gl.ONE_MINUS_DST_COLOR, 11: gl.SRC_ALPHA_SATURATE };
  let target = objs.get(0), vp = [0, 0, 384, 216], st = null, matrix = IDENT, stateDirty = true;
  const quad = new ArrayBuffer(6 * 24), quadF = new Float32Array(quad), quadU = new Uint32Array(quad);

  function applyState() {
    gl.bindFramebuffer(gl.FRAMEBUFFER, target.fbo);
    gl.viewport(vp[0], vp[1], vp[2], vp[3]);
    gl.uniform2f(U.uPix, 1 / vp[2], 1 / vp[3]); gl.uniform1f(U.uFlip, -1);
    gl.uniformMatrix4fv(U.uM, false, matrix);
    const s = st || [0, 2, 1, 0, 0, 0, 0xffffffff, 0, 0, 0, 0, 0];
    if (s[0]) { gl.enable(gl.BLEND); gl.blendFunc(BLEND[s[1]] || gl.ONE, BLEND[s[2]] || gl.ZERO); } else gl.disable(gl.BLEND);
    gl.uniform2f(U.uAlphaTest, s[3], s[4] / 255); gl.uniform1f(U.uSwap, s[5] === 1 ? 1 : 0);
    const o = s[6] === 0xffffffff ? null : objs.get(s[6]);
    gl.bindTexture(gl.TEXTURE_2D, o ? o.tex : white);
    if (s[7]) { gl.enable(gl.SCISSOR_TEST); gl.scissor(s[8], s[9], s[10] - s[8], s[11] - s[9]); } else gl.disable(gl.SCISSOR_TEST);
    stateDirty = false;
  }
  // a textured rectangle with everything else switched off: used for copies and for showing the frame
  function copyRect(tex, u0, v0, u1, v1, flip) {
    const put = (i, x, y, u, v) => { quadF[i * 6] = x; quadF[i * 6 + 1] = y; quadF[i * 6 + 2] = 0; quadU[i * 6 + 3] = 0xffffffff; quadF[i * 6 + 4] = u; quadF[i * 6 + 5] = v; };
    put(0, -1, 1, u0, v0); put(1, 1, 1, u1, v0); put(2, 1, -1, u1, v1); put(3, -1, 1, u0, v0); put(4, 1, -1, u1, v1); put(5, -1, -1, u0, v1);
    gl.disable(gl.BLEND); gl.disable(gl.SCISSOR_TEST);
    gl.uniform2f(U.uPix, 0, 0); gl.uniform1f(U.uFlip, flip); gl.uniformMatrix4fv(U.uM, false, IDENT);
    gl.uniform2f(U.uAlphaTest, 0, 0); gl.uniform1f(U.uSwap, 0);
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.bufferData(gl.ARRAY_BUFFER, quad, gl.DYNAMIC_DRAW); gl.drawArrays(gl.TRIANGLES, 0, 6);
    stateDirty = true;
  }

  // ---------------------------------------------------------------- commands
  function pngEnd(b) {       // the game pads its PNGs with zeros: stop at the end of the IEND chunk
    let p = 8;
    while (p + 12 <= b.length) {
      const len = (b[p] << 24 | b[p + 1] << 16 | b[p + 2] << 8 | b[p + 3]) >>> 0;
      const iend = b[p + 4] === 73 && b[p + 5] === 69 && b[p + 6] === 78 && b[p + 7] === 68;
      p += 12 + len; if (iend) return p;
    }
    return b.length;
  }
  function exec(c) {
    const d = new DataView(c.buf.buffer), w32 = i => d.getUint32(i * 4, true);
    cmds++;
    switch (c.op) {
      case OP.BACKBUF: {
        const w = w32(0), h = w32(1), old = objs.get(0);
        gl.deleteTexture(old.tex); gl.deleteFramebuffer(old.fbo); objs.set(0, newTarget(w, h));
        canvas.width = w; canvas.height = h; target = objs.get(0); stateDirty = true;
        if (window.pedglResized) window.pedglResized(w, h);
        break;
      }
      case OP.RT: { const id = w32(0); if (!objs.has(id)) objs.set(id, newTarget(w32(1), w32(2))); stateDirty = true; break; }
      case OP.PNG: {
        const id = w32(0), n = w32(3), bytes = c.buf.subarray(16, 16 + n);
        const blob = new Blob([bytes.slice(0, pngEnd(bytes))], { type: 'image/png' });
        return createImageBitmap(blob, { premultiplyAlpha: 'none', colorSpaceConversion: 'none' }).then(img => {
          objs.set(id, { tex: newTexture(img.width, img.height, img), w: img.width, h: img.height, src: img }); stateDirty = true;
        }, e => console.log('ped: PNG texture ' + id + ' failed: ' + e));
      }
      case OP.DATA: {
        const id = w32(0), w = w32(1), h = w32(2), px = c.buf.subarray(12, 12 + w * h * 4);
        for (let i = 0; i < px.length; i += 4) { const b = px[i]; px[i] = px[i + 2]; px[i + 2] = b; }     // BGRA -> RGBA
        const old = objs.get(id); if (old) gl.deleteTexture(old.tex);
        objs.set(id, { tex: newTexture(w, h, px), w, h, src: px.slice() }); stateDirty = true;
        break;
      }
      case OP.FREE: { const o = objs.get(w32(0)); if (o) { gl.deleteTexture(o.tex); if (o.fbo) gl.deleteFramebuffer(o.fbo); objs.delete(w32(0)); } break; }
      case OP.TARGET: target = objs.get(w32(0)) || objs.get(0); stateDirty = true; break;
      case OP.VIEWPORT: vp = [w32(0), w32(1), w32(2), w32(3)]; stateDirty = true; break;
      case OP.STATE: st = Array.from({ length: 12 }, (_, i) => w32(i)); stateDirty = true; break;
      case OP.MATRIX: matrix = new Float32Array(c.buf.buffer.slice(0, 64)); stateDirty = true; break;
      case OP.DRAW: {
        if (stateDirty) applyState();
        const n = w32(0);
        gl.bufferData(gl.ARRAY_BUFFER, c.buf.subarray(4, 4 + n * 24), gl.DYNAMIC_DRAW); gl.drawArrays(gl.TRIANGLES, 0, n);
        break;
      }
      case OP.CLEAR: {
        const col = w32(0), x0 = w32(1), y0 = w32(2), x1 = w32(3), y1 = w32(4);
        gl.bindFramebuffer(gl.FRAMEBUFFER, target.fbo);
        gl.enable(gl.SCISSOR_TEST); gl.scissor(x0, y0, x1 - x0, y1 - y0);
        gl.clearColor((col >>> 16 & 255) / 255, (col >>> 8 & 255) / 255, (col & 255) / 255, (col >>> 24) / 255); gl.clear(gl.COLOR_BUFFER_BIT);
        stateDirty = true;
        break;
      }
      case OP.BLIT: {
        const s = objs.get(w32(0)), t = objs.get(w32(5)); if (!s || !t || !t.fbo) break;
        gl.bindFramebuffer(gl.FRAMEBUFFER, t.fbo); gl.viewport(w32(6), w32(7), w32(8), w32(9));
        copyRect(s.tex, w32(1) / s.w, w32(2) / s.h, (w32(1) + w32(3)) / s.w, (w32(2) + w32(4)) / s.h, -1);
        break;
      }
      case OP.SOUND: sfx.command(w32(0), w32(1) | 0, w32(2) | 0, w32(3) | 0, w32(4) | 0, w32(5) | 0); break;
      case OP.PRESENT: {
        const back = objs.get(0);
        gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, canvas.width, canvas.height);
        copyRect(back.tex, 0, 0, 1, 1, 1);
        frames++; window.pedFrames = (window.pedFrames || 0) + 1;      // the page's start-up line watches this
        break;
      }
      default: console.log('ped: unknown drawing command ' + c.op);
    }
    return null;
  }

  // ---------------------------------------------------------------- one game frame per screen refresh
  // A finished frame is shown only when the screen asks for one (requestAnimationFrame), and the ring's read position
  // stays in front of it until then.  The game waits for that position (stream.h, s_frame), so the screen sets the
  // game's pace: it stays at most a frame ahead, and after a hiccup it cannot rush through the frames it missed, which
  // made jumps come out different each time.  Screens near 60 Hz get exactly one frame per refresh; on others a clock
  // hands out 60 a second.  With no refreshes (hidden tab, embedded page scrolled away) frames pass as they come;
  // held for long, the ring would fill and the game would stop drawing for the page.
  const STEP = 1000 / 60; let credit = 0, clock = 0, lastTick = 0, period = STEP;
  function tick(now) {
    const dt = now - lastTick; lastTick = now;
    if (dt > 2 && dt < 40) period += (Math.min(dt, 25) - period) * .05;            // the screen's own refresh time, smoothed
    if (Math.abs(period - STEP) < 1.2) { credit = dt < 4 * STEP ? Math.max(1, Math.min(3, Math.round(dt / period))) : 1; clock = now; }      // a refresh the browser dropped is made up at once, so a jump lasts as long as ever
    else if (now - clock > 4 * STEP) { credit = 1; clock = now; }                    // after a pause: carry on from here, no catching up
    else { let n = 0; while (now + 1 >= clock + STEP) { clock += STEP; n++; } if (n) credit = Math.min(2, n); }
  }

  // ---------------------------------------------------------------- read the ring
  function pump() {
    if (busy || !pageAt) return;
    const buf = heap(), u32 = new Uint32Array(buf), u8 = new Uint8Array(buf), ctl = pageAt[0] >> 2;
    const take = (dst, off, n) => {
      while (n) {
        const o = rdpos % PAY, chunk = Math.min(n, PAY - o), src = pageAt[1 + Math.floor(rdpos / PAY)] + 16 + o;
        dst.set(u8.subarray(src, src + chunk), off);
        off += chunk; n -= chunk; rd = (rd + chunk) >>> 0; rdpos += chunk; if (rdpos >= ring) rdpos -= ring;
      }
    };
    for (;;) {
      const avail = (u32[ctl + 4] - rd) >>> 0;
      if (!cur) {
        if (avail < 8) break;
        const h = new Uint8Array(8); take(h, 0, 8);
        const hv = new DataView(h.buffer);
        cur = { op: hv.getUint32(0, true), buf: new Uint8Array(hv.getUint32(4, true)), got: 0, at: (rd - 8) >>> 0 };
      } else if (cur.got < cur.buf.length) {
        if (!avail) break;
        const n = Math.min(avail, cur.buf.length - cur.got); take(cur.buf, cur.got, n); cur.got += n;
        u32[ctl + 5] = rd;                               // let the game keep writing a long command
      }
      if (cur && cur.got === cur.buf.length) {
        if (cur.op === OP.PRESENT && !document.hidden && performance.now() - lastTick < 250) { if (!credit) { u32[ctl + 5] = cur.at; return; } credit--; }      // hold it for the next refresh
        const c = cur; cur = null;
        const wait = exec(c);
        if (DEBUG && debugLeft > 0) { const e = gl.getError(); if (e) { debugLeft--; console.log('ped: WebGL error ' + e + ' after command ' + c.op + ', target ' + [...objs].find(o => o[1] === target)?.[0] + ', state ' + (st || []).join(',')); } }
        if (wait) { busy = true; u32[ctl + 5] = rd; wait.then(() => { busy = false; pump(); }); return; }
      }
    }
    u32[ctl + 5] = rd;
    const now = performance.now();
    if (now - lastReport > 5000) {
      console.log('ped: page drew ' + (frames * 1000 / (now - lastReport)).toFixed(1) + ' frames a second, ' + Math.round(cmds / Math.max(frames, 1)) + ' commands a frame');
      const err = gl.getError(); if (err || gl.isContextLost()) console.log('ped: WebGL error ' + err + (gl.isContextLost() ? ' (context lost)' : ''));
      frames = 0; cmds = 0; lastReport = now;
    }
  }

  let tries = 0;
  const search = setInterval(() => {
    if (pageAt) { clearInterval(search); return; }
    if (heap() && ++tries < 600) findRing();
  }, 700);
  setInterval(pump, 2);
  (function loop(now) { if (now) tick(now); pump(); requestAnimationFrame(loop); })();
})();
