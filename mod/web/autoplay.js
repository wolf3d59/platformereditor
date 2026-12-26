// autoplay.js - the level picker: SELECT on the touch controls, "Start again" under the game.
//
// The first level comes from the address (?play=1, ?play=2, ?level=NAME) and is given to the game as an argument
// (play.html).  A change of level in a running game works the game's menus as a player would, because a restart
// takes the best part of a minute: out of the level by the pause menu, Enter on the title, the level's name typed
// into the menu's search box, a click on "play".  Which screen the game is on is told by the music it asks the
// page to play (pedgl.js, "sounds"): the title's and the menu's tune, or a level's.
(function () {
  'use strict';
  const LEVELS = [['THE LONG NIGHT', 'From 1-1 to the last castle, one long road'], ['TUTORIAL', 'How the level editor works']];
  const touch = () => document.body.classList.contains('touch') || matchMedia('(pointer: coarse)').matches;
  const wait = ms => new Promise(r => setTimeout(r, ms)), canvas = () => document.getElementById('canvas'), status = document.getElementById('status');
  function key(type, code, name, num) { const e = new KeyboardEvent(type, { code, key: name, bubbles: true, cancelable: true }); for (const k of ['keyCode', 'which']) Object.defineProperty(e, k, { get: () => num }); canvas().dispatchEvent(e); }
  async function tap(code, name, num, ms) { key('keydown', code, name, num); await wait(ms || 90); key('keyup', code, name, num); await wait(ms || 90); }
  const ENTER = ['Enter', 'Enter', 13], DOWN = ['ArrowDown', 'ArrowDown', 40], JUMP = ['KeyX', 'x', 88], TWO = ['Digit2', '2', 50], BACK = ['Backspace', 'Backspace', 8];
  async function type(text) { for (const c of text) await tap(c === ' ' ? 'Space' : /\d/.test(c) ? 'Digit' + c : 'Key' + c, c.toLowerCase(), c.charCodeAt(0), 60); }
  async function click(x, y) {
    const c = canvas(), r = c.getBoundingClientRect(), o = { clientX: r.left + x * r.width / 384, clientY: r.top + y * r.height / 256, bubbles: true, cancelable: true, button: 0, view: window };
    c.dispatchEvent(new MouseEvent('mousemove', o)); await wait(200); c.dispatchEvent(new MouseEvent('mousedown', Object.assign({ buttons: 1 }, o))); await wait(140); c.dispatchEvent(new MouseEvent('mouseup', o)); await wait(100);
  }
  // the tune that is on: 'title', 'menu', another tune's name (a level), or '' while there is none
  function tune() {
    const S = window.pedSfx; if (!S || !S.list) return '';
    for (const v of S.voices.values()) { const e = S.list[v.asset]; if (v.loop && e) return e.name === 'snd_titlemusic' ? 'title' : e.name.replace(/^snd_(music_)?/, ''); }
    return '';
  }
  const inMenus = () => tune() === 'title' || tune() === '';      // (the title and the menu share a tune)
  let busy = false;
  const say = t => { if (status) status.textContent = t; };
  async function until(ok, ms) { const t = performance.now(); while (!ok()) { if (performance.now() - t > ms) return false; await wait(100); } return true; }
  async function go(name, players) {
    if (busy) return; busy = true; document.body.classList.add('going');
    try {
      say('Loading ' + name + '...');
      if (!await until(() => (window.pedFrames || 0) > 2 && tune(), 300000)) throw new Error('the game did not start');
      for (let n = 0; n < 12; n++) {
        if (!inMenus()) {                                          // in a level: pause, and "return to main menu", the third line
          await tap(...ENTER); await wait(450); await tap(...DOWN); await tap(...DOWN); await wait(150); await tap(...JUMP);
          if (!await until(() => tune() === 'title', 5000)) continue;
          await wait(900);
        }
        // Enter gets past the title (nothing happens if this is the menu already, or if it comes too early: then the
        // next time round); then the name goes into the search box and "play" is the only line left
        await tap(...ENTER); await wait(700);
        for (let k = 0; k < 26; k++) await tap(...BACK, 18);
        await type(name); await wait(300); await click(302, 50);
        if (await until(() => !inMenus(), 2500)) {
          if (players === 2) for (let k = 0; k < 2; k++) { await wait(1500); await tap(...TWO); }      // (a second press does nothing)
          else { await wait(1500); await tap('Digit1', '1', 49); }                                  // (the game keeps Player 2 from level to level)
          say(players === 2 ? 'Playing alone? Press 1 to send the green reaper home, 2 to bring it back.' : ''); return true;
        }
      }
      throw new Error('could not open the level');
    } catch (e) { say('Could not go straight to ' + name + ' (' + e.message + '). Press Enter, type its name and click "play".'); return false; }
    finally { busy = false; document.body.classList.remove('going'); }
  }

  // ---------------------------------------------------------------- the picker
  const css = document.createElement('style'); css.textContent = `
  #picker { position: fixed; inset: 0; z-index: 40; background: rgba(8,9,18,.86); display: flex; align-items: center; justify-content: center; } #picker[hidden] { display: none; }
  #picker > div { width: min(430px, 92vw); max-height: 92vh; overflow: auto; background: #14162a; border: 1px solid #44476a; border-radius: 14px; padding: 14px 16px 16px; text-align: left; }
  #picker h2 { margin: 0 0 8px; font-size: 16px; } #picker .lv { display: flex; gap: 8px; align-items: center; margin: 8px 0; } #picker .lv > span { flex: 1; } #picker small { display: block; color: #8d90b0; }
  #picker button, #quick button { font: bold 13px sans-serif; padding: 9px 12px; border-radius: 9px; border: 1px solid #55598a; background: #262a4c; color: #eceefc; cursor: pointer; } #picker .top { display: flex; align-items: center; justify-content: space-between; } #picker .top h2 { margin: 0; }
  #quick { margin: 10px auto; } #quick button { margin: 0 4px 4px 0; } body.touch #quick { display: none; }`;
  document.head.appendChild(css);
  const box = document.createElement('div'); box.id = 'picker'; box.hidden = true;
  box.innerHTML = '<div><div class="top"><h2>Play</h2><button class="x">Close</button></div>' + LEVELS.map(([n, d], i) => `<div class="lv"><span><b>${n}</b><small>${d}</small></span><button data-i="${i}" data-p="1">1 player</button><button data-i="${i}" data-p="2">2 players</button></div>`).join('') + '<div class="lv"><span><b>Original look and music</b><small>Use the pictures and sounds of Mario Editor v1.4</small></span><button id="toskin">How</button></div></div>';
  document.body.appendChild(box);
  const show = on => { box.hidden = !on; if (on) for (const b of box.querySelectorAll('[data-p]')) { if (touch()) { b.style.display = b.dataset.p === '2' ? 'none' : ''; b.textContent = 'Play'; } } };
  box.addEventListener('click', e => { if (e.target === box || e.target.classList.contains('x')) return show(false); const b = e.target.closest('[data-p]'); if (b && !busy) { show(false); go(LEVELS[b.dataset.i][0], +b.dataset.p); canvas().focus(); } });
  box.querySelector('#toskin').onclick = () => { show(false); window.pedSkin(true); };
  const quick = document.getElementById('quick'); if (quick) { quick.innerHTML = '<button id="pick">Start again</button> <button id="skin">Original look and music</button>'; quick.querySelector('#skin').onclick = () => window.pedSkin(true); quick.querySelector('#pick').onclick = () => show(true); }
  window.pedPlay = { go, tune, show, levels: LEVELS.map(l => l[0]) };
})();
