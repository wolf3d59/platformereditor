/*
 * Gamepad bridge for Mario Editor, as a noVNC add-on.
 *
 * The game runs on a remote desktop that is viewed through noVNC. VNC only carries keyboard
 * and mouse, so gamepads plugged into the computer running the browser never reach Wine.
 * This module reads them with the browser's Gamepad API and sends the keys the game (with
 * the two-player mod) already understands:
 *
 *   first pad  -> Player 1 (red):   stick/D-pad = arrows, A/B = X (jump), X/Y/LB/RB/LT/RT = Z (run)
 *   second pad -> Player 2 (green): stick/D-pad = WASD,   A/B = G (jump), X/Y/LB/RB/LT/RT = F (run)
 *   Start = Enter on both pads; Back/Select on the green pad = 2 (Player 2 joins).
 *
 * Click the badge in the bottom-right corner to swap which pad drives which player (with one
 * pad, swapping makes it drive Player 2 while Player 1 uses the keyboard).
 *
 * Installed by install.sh next to noVNC's app/ui.js and loaded from vnc.html.
 */
import UI from './ui.js';
import KeyTable from '../core/input/keysym.js';

const key = (name, code) => ({ keysym: KeyTable['XK_' + name], code });

const PLAYERS = [
    {
        name: 'red', colour: '#e33',
        left: key('Left', 'ArrowLeft'), right: key('Right', 'ArrowRight'),
        up: key('Up', 'ArrowUp'), down: key('Down', 'ArrowDown'),
        jump: key('x', 'KeyX'), run: key('z', 'KeyZ'),
        start: key('Return', 'Enter'), select: null,
    },
    {
        name: 'green', colour: '#3c3',
        left: key('a', 'KeyA'), right: key('d', 'KeyD'),
        up: key('w', 'KeyW'), down: key('s', 'KeyS'),
        jump: key('g', 'KeyG'), run: key('f', 'KeyF'),
        start: key('Return', 'Enter'), select: key('2', 'Digit2'),
    },
];
const ACTIONS = ['left', 'right', 'up', 'down', 'jump', 'run', 'start', 'select'];
const STICK_DEADZONE = 0.5;
const SWAP_KEY = 'mario_gamepad_swap';

let held = new Map();           // code -> keysym the bridge is holding down
let rfb = null;                 // the connection the held keys were sent on
let paused = false;             // page not focused: keys released, pads ignored
let swapped = localStorage.getItem(SWAP_KEY) === '1';
let notice = '';                // why pads can't be read, if they can't

const isDown = b => !!b && (b.pressed || b.value > 0.5);

/* Chrome reports the hat switch of a pad without the standard mapping as one axis whose value
 * is -1 + k*2/7 for direction k (0 = up, clockwise) and about 3.29 at rest. */
function hat(v) {
    if (typeof v !== 'number') return null;
    const k = Math.round((v + 1) * 3.5);
    if (k < 0 || k > 7 || Math.abs(v - (-1 + k * 2 / 7)) > 0.01) return null;
    return { up: k === 7 || k <= 1, right: k >= 1 && k <= 3, down: k >= 3 && k <= 5, left: k >= 5 && k <= 7 };
}

function readPad(p) {
    const b = p.buttons, a = p.axes;
    const s = {
        left: a[0] < -STICK_DEADZONE, right: a[0] > STICK_DEADZONE,
        up: a[1] < -STICK_DEADZONE, down: a[1] > STICK_DEADZONE,
    };
    if (p.mapping === 'standard') {
        s.up = s.up || isDown(b[12]);
        s.down = s.down || isDown(b[13]);
        s.left = s.left || isDown(b[14]);
        s.right = s.right || isDown(b[15]);
    } else {
        const h = hat(a[9]);
        if (h) for (const d of ['up', 'down', 'left', 'right']) s[d] = s[d] || h[d];
    }
    s.jump = isDown(b[0]) || isDown(b[1]);
    s.run = [2, 3, 4, 5, 6, 7].some(i => isDown(b[i]));
    s.select = isDown(b[8]);
    s.start = isDown(b[9]);
    return s;
}

function connectedPads() {
    if (!navigator.getGamepads) {
        notice = window.isSecureContext ? 'this browser has no gamepad support'
            : 'gamepads need the page opened over https or localhost';
        return [];
    }
    try {
        return Array.from(navigator.getGamepads()).filter(p => p && p.connected)
            .sort((x, y) => x.index - y.index);
    } catch (e) {
        notice = 'gamepads are blocked in this frame: open noVNC in its own tab';
        return [];
    }
}

function poll() {
    const pads = connectedPads();
    const want = new Map();
    if (!paused) {
        pads.slice(0, 2).forEach((pad, i) => {
            const player = PLAYERS[swapped ? 1 - i : i];
            const s = readPad(pad);
            for (const act of ACTIONS) {
                if (s[act] && player[act]) want.set(player[act].code, player[act].keysym);
            }
        });
    }
    if (UI.rfb !== rfb) {           // new or closed connection: nothing is held on it
        rfb = UI.rfb || null;
        held = new Map();
    }
    if (rfb) {
        for (const [code, keysym] of held) if (!want.has(code)) rfb.sendKey(keysym, code, false);
        for (const [code, keysym] of want) if (!held.has(code)) rfb.sendKey(keysym, code, true);
        held = want;
    }
    showBadge(pads);
}

/* ---- the badge ---- */
const badge = document.createElement('div');
badge.id = 'mario_gamepad_badge';
badge.title = 'Gamepad bridge for Mario Editor. Click to swap which pad controls which player.';
Object.assign(badge.style, {
    position: 'fixed', right: '6px', bottom: '6px', zIndex: '100000', display: 'none',
    font: '12px/1.4 sans-serif', color: '#fff', background: 'rgba(0,0,0,0.65)',
    padding: '3px 8px', borderRadius: '4px', cursor: 'pointer', userSelect: 'none',
});
badge.addEventListener('mousedown', e => e.stopPropagation());
badge.addEventListener('click', (e) => {
    e.stopPropagation();
    swapped = !swapped;
    localStorage.setItem(SWAP_KEY, swapped ? '1' : '0');
    poll();
});
document.body.appendChild(badge);
let badgeText = null;

function showBadge(pads) {
    let html;
    if (pads.length) {
        html = '🎮 ' + pads.slice(0, 2).map((pad, i) => {
            const player = PLAYERS[swapped ? 1 - i : i];
            const name = pad.id.split('(')[0].trim().slice(0, 28) || 'pad ' + (pad.index + 1);
            return `${name} → <b style="color:${player.colour}">${player.name}</b>`;
        }).join(' · ') + (paused ? ' (paused: click the desktop)' : '');
    } else {
        html = notice ? '🎮 ' + notice : '';
    }
    if (html === badgeText) return;
    badgeText = html;
    badge.innerHTML = html;
    badge.style.display = html ? 'block' : 'none';
}

function setPaused(p) {
    if (paused === p) return;
    paused = p;
    poll();
}
window.addEventListener('blur', () => setPaused(true));
window.addEventListener('focus', () => setPaused(false));
document.addEventListener('visibilitychange', () => setPaused(document.hidden));
window.addEventListener('gamepadconnected', poll);
window.addEventListener('gamepaddisconnected', poll);
setInterval(poll, 8);
