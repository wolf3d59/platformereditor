// touch.js - thumb controls for Player 1 on a touch screen.
//
// The controls are a gamepad as far as the game can tell: this file keeps window.pedTouch = { on, bits } (XInput
// button bits) and pedgl.js writes it into the first gamepad of the page our xinput1_3.dll reads, beside or in
// place of a real pad.  So nothing is typed at the emulator and no key can stick.
//
// Left thumb: a stick that starts wherever the thumb lands.  How far the thumb has moved from there is the
//   direction; the centre follows a long drag, so turning round takes a short move back, not a trip across the pad.
//   Left and right come on early (the game has no walking speeds: it is the D-pad).  Up and down need a clearly
//   vertical push, so running does not duck or enter a door by accident.
// Right thumb: JUMP and RUN.  What counts is where the thumb is, not where it first landed: resting it across
//   both holds both, and rolling from one onto the other never lets go in between.  A press lasts at least 70 ms
//   so the game, which looks once a frame, sees even the lightest tap.
// The controls sit over the lower corners; touches anywhere else still reach the game as the mouse, for the editor.
// "HIDE PAD" takes them away while building a level.
(function () {
  'use strict';
  const UP = 1, DOWN = 2, LEFT = 4, RIGHT = 8, START = 0x10, JUMP = 0x1000, RUN = 0x4000;
  const T = window.pedTouch = { on: false, bits: 0 };
  const DEAD = 9, REACH = 38, TALL = 17, HOLD = 70;
  let stickBits = 0, btnBits = 0, barBits = 0;
  const out = () => { T.bits = stickBits | btnBits | barBits; };

  const css = document.createElement('style');
  css.textContent = `
  body.touch { overscroll-behavior: none; }
  body.touch h1 { display: none; }
  body.touch #stage { margin-top: 0; outline: 0; }
  body.touch #loading { position: fixed; left: 0; right: 0; top: 70px; margin: 0; z-index: 5; pointer-events: none; text-shadow: 0 0 4px #000; }
  #touch, #touch * { -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; -webkit-tap-highlight-color: transparent; touch-action: none; box-sizing: border-box; }
  #touch { display: none; }
  body.touch #touch { display: block; }
  #tstick, #tbtns { position: fixed; bottom: 0; height: min(58vh, 330px); z-index: 20; }
  #tstick { left: 0; width: 46vw; }
  #tbtns { right: 0; width: 46vw; }
  body.padoff #tstick, body.padoff #tbtns, body.padoff #tbar [data-b] { display: none; }
  #tring { position: absolute; width: 124px; height: 124px; margin: -62px 0 0 -62px; border-radius: 50%; border: 2px solid rgba(255,255,255,.28); background: rgba(20,22,40,.28); pointer-events: none; }
  #tring::before { content: "◀ ▶"; position: absolute; inset: 0; display: flex; align-items: center; justify-content: space-between; padding: 0 8px; color: rgba(255,255,255,.35); font: 14px sans-serif; }
  #tknob { position: absolute; left: 50%; top: 50%; width: 54px; height: 54px; margin: -27px 0 0 -27px; border-radius: 50%; background: rgba(255,255,255,.3); border: 2px solid rgba(255,255,255,.55); }
  #tstick.held #tring { border-color: rgba(255,255,255,.6); } #tstick.held #tknob { background: rgba(255,255,255,.5); }
  .tb { position: absolute; border-radius: 50%; border: 2px solid rgba(255,255,255,.45); background: rgba(20,22,40,.35); color: rgba(255,255,255,.75); font: bold 13px sans-serif; display: flex; align-items: center; justify-content: center; pointer-events: none; }
  .tb.on { background: rgba(242,201,76,.55); border-color: #f2c94c; color: #fff; }
  #tjump { width: 88px; height: 88px; right: max(18px, env(safe-area-inset-right)); bottom: max(26px, env(safe-area-inset-bottom)); }
  #trun { width: 78px; height: 78px; right: calc(max(18px, env(safe-area-inset-right)) + 82px); bottom: calc(max(26px, env(safe-area-inset-bottom)) + 44px); }
  #tbar { position: fixed; right: max(6px, env(safe-area-inset-right)); top: max(6px, env(safe-area-inset-top)); z-index: 21; display: flex; gap: 6px; }
  #tbar button { font: bold 11px sans-serif; padding: 8px 10px; border-radius: 10px; border: 1px solid rgba(255,255,255,.4); background: rgba(20,22,40,.6); color: #dde; }
  @media (orientation: landscape) { #tbar { flex-direction: column; } #tbar button { padding: 9px 6px; min-width: 62px; opacity: .8; } }
  #tbar button.on { background: rgba(242,201,76,.6); color: #fff; }
  @media (orientation: portrait) { #tstick, #tbtns { height: min(44vh, 330px); width: 50vw; } }
  `;
  document.head.appendChild(css);
  const root = document.createElement('div'); root.id = 'touch';
  root.innerHTML = '<div id="tstick"><div id="tring"><div id="tknob"></div></div></div>' +
    '<div id="tbtns"><div class="tb" id="trun">RUN</div><div class="tb" id="tjump">JUMP</div></div>' +
    '<div id="tbar"><button data-b="start">START</button><button id="tselect">SELECT</button><button id="tfull">FULL</button><button id="thide">HIDE PAD</button></div>';
  document.body.appendChild(root);
  const $ = id => document.getElementById(id), stick = $('tstick'), ring = $('tring'), knob = $('tknob'), btns = $('tbtns');

  // ---------------------------------------------------------------- the stick
  let sid = null, x0 = 0, y0 = 0;
  const rest = () => { const r = stick.getBoundingClientRect(); ring.style.left = Math.min(r.width - 70, Math.max(74, r.width * .24)) + 'px'; ring.style.top = (r.height - 96) + 'px'; knob.style.transform = ''; };
  function dirs(dx, dy) {
    const ax = Math.abs(dx), ay = Math.abs(dy), was = stickBits, ease = b => was & b ? .65 : 1;    // a direction already on lets go later than it came on
    let b = 0;
    if (ax >= DEAD * ease(LEFT | RIGHT) && ax > ay * .42) b |= dx < 0 ? LEFT : RIGHT;
    if (ay >= TALL * ease(UP | DOWN) && ay > ax * .9 * ease(UP | DOWN)) b |= dy < 0 ? UP : DOWN;
    stickBits = b; out();
  }
  stick.addEventListener('pointerdown', ev => {
    if (sid !== null) return; sid = ev.pointerId; x0 = ev.clientX; y0 = ev.clientY; T.on = true;
    try { stick.setPointerCapture(sid); } catch (e) {}
    const r = stick.getBoundingClientRect(); ring.style.left = (x0 - r.left) + 'px'; ring.style.top = (y0 - r.top) + 'px'; knob.style.transform = ''; stick.classList.add('held'); dirs(0, 0); ev.preventDefault();
  });
  stick.addEventListener('pointermove', ev => {
    if (ev.pointerId !== sid) return; let dx = ev.clientX - x0, dy = ev.clientY - y0; const d = Math.hypot(dx, dy);
    if (d > REACH) {                                        // the centre follows the thumb
      const k = (d - REACH) / d; x0 += dx * k; y0 += dy * k; dx -= dx * k; dy -= dy * k;
      const r = stick.getBoundingClientRect(); ring.style.left = (x0 - r.left) + 'px'; ring.style.top = (y0 - r.top) + 'px';
    }
    knob.style.transform = `translate(${dx}px,${dy}px)`; dirs(dx, dy); ev.preventDefault();
  });
  for (const t of ['pointerup', 'pointercancel', 'lostpointercapture']) stick.addEventListener(t, ev => { if (ev.pointerId !== sid) return; sid = null; stickBits = 0; out(); stick.classList.remove('held'); rest(); });

  // ---------------------------------------------------------------- JUMP and RUN
  const B = [{ el: $('tjump'), bit: JUMP, at: 0 }, { el: $('trun'), bit: RUN, at: 0 }], fingers = new Map(); let later = 0;
  function press() {
    let want = 0; const now = performance.now();
    for (const f of fingers.values()) {
      let near = null, nd = 1e9, hit = 0;
      for (const b of B) { const r = b.el.getBoundingClientRect(), d = Math.hypot(f.x - (r.left + r.width / 2), f.y - (r.top + r.height / 2)); if (d < r.width * .64) hit |= b.bit; if (d < nd) { nd = d; near = b; } }
      want |= hit || near.bit;                             // a thumb that misses both presses the nearer one
    }
    let wait = 0;
    for (const b of B) {
      if (want & b.bit) { if (!(btnBits & b.bit)) { b.at = now; if (navigator.vibrate) try { navigator.vibrate(8); } catch (e) {} } }
      else if (btnBits & b.bit && now - b.at < HOLD) { want |= b.bit; wait = Math.max(wait, HOLD - (now - b.at)); }
      b.el.classList.toggle('on', !!(want & b.bit));
    }
    btnBits = want; out(); clearTimeout(later); if (wait) later = setTimeout(press, wait + 1);
  }
  btns.addEventListener('pointerdown', ev => { T.on = true; fingers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY }); try { btns.setPointerCapture(ev.pointerId); } catch (e) {} press(); ev.preventDefault(); });
  btns.addEventListener('pointermove', ev => { const f = fingers.get(ev.pointerId); if (!f) return; f.x = ev.clientX; f.y = ev.clientY; press(); ev.preventDefault(); });
  for (const t of ['pointerup', 'pointercancel', 'lostpointercapture']) btns.addEventListener(t, ev => { if (fingers.delete(ev.pointerId)) press(); });

  // ---------------------------------------------------------------- the small buttons
  const start = root.querySelector('[data-b="start"]');
  start.addEventListener('pointerdown', ev => { T.on = true; barBits = START; out(); start.classList.add('on'); setTimeout(() => { barBits = 0; out(); start.classList.remove('on'); }, 140); ev.preventDefault(); });
  $('tselect').addEventListener('click', () => { if (window.pedPlay) window.pedPlay.show(true); });      // the level picker (autoplay.js)
  $('thide').addEventListener('click', () => { const off = document.body.classList.toggle('padoff'); $('thide').textContent = off ? 'SHOW PAD' : 'HIDE PAD'; stickBits = btnBits = 0; fingers.clear(); out(); });
  const full = $('tfull'), de = document.documentElement;
  if (!de.requestFullscreen) full.style.display = 'none';
  full.addEventListener('click', () => {
    if (document.fullscreenElement) { document.exitFullscreen(); return; }
    de.requestFullscreen({ navigationUI: 'hide' }).then(() => { try { screen.orientation.lock('landscape').catch(() => {}); } catch (e) {} }).catch(() => {});
  });

  // nothing in the controls may select text, open a menu, scroll or zoom the page
  for (const t of ['contextmenu', 'selectstart', 'dragstart', 'gesturestart']) root.addEventListener(t, ev => ev.preventDefault());
  for (const t of ['touchstart', 'touchmove', 'touchend']) root.addEventListener(t, ev => { if (!ev.target.closest('button')) ev.preventDefault(); }, { passive: false });

  // ---------------------------------------------------------------- when to show them
  function enable() {
    if (document.body.classList.contains('touch')) return;
    document.body.classList.add('touch'); T.on = true;
    const vp = document.querySelector('meta[name=viewport]'); if (vp) vp.content = 'width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover';
    const help = document.getElementById('help');
    if (help) help.insertAdjacentHTML('afterbegin', '<b>Touch:</b> put your left thumb anywhere in the lower left and drag to move (push clearly up or down for doors, vines and ducking). JUMP and RUN are under the right thumb; lay it across both to run and jump. Taps on the picture are the mouse. HIDE PAD clears the screen for building.<br>');
    rest(); if (window.fit) window.fit();
  }
  T.enable = enable;
  if (matchMedia('(pointer: coarse)').matches || location.hash === '#touch') enable();
  else addEventListener('touchstart', enable, { once: true, passive: true });        // a laptop with a touch screen: on its first touch
  addEventListener('resize', () => { if (sid === null) rest(); });
})();
