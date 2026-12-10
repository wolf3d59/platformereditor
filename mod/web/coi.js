// Cross-origin isolation without server settings.
//
// The emulator needs SharedArrayBuffer, which browsers only give to a page served with
//   Cross-Origin-Opener-Policy: same-origin   and   Cross-Origin-Embedder-Policy: require-corp.
// A static host such as GitHub Pages cannot send those.  This one file is both halves of the usual way round it:
// loaded by the page, it registers itself as a service worker and reloads once; running as the service worker, it
// passes every request through and adds the headers to the answers.  Where the server already sends the headers
// (mod/web/serve.py, Boxedwine's .htaccess) it does nothing.
if (typeof window === 'undefined') {
  self.addEventListener('install', () => self.skipWaiting());
  self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
  self.addEventListener('fetch', e => {
    const r = e.request;
    if (r.cache === 'only-if-cached' && r.mode !== 'same-origin') return;
    const again = r.method === 'GET' ? r.clone() : null;      // one more try if the first fails: a failed answer here is a blank page
    e.respondWith(fetch(r).catch(err => { if (!again) throw err; return new Promise(ok => setTimeout(ok, 400)).then(() => fetch(again)); }).then(res => {
      if (res.status === 0) return res;                      // an opaque answer cannot be rewrapped
      const h = new Headers(res.headers);
      h.set('Cross-Origin-Opener-Policy', 'same-origin');
      h.set('Cross-Origin-Embedder-Policy', 'require-corp');
      h.set('Cross-Origin-Resource-Policy', 'cross-origin');
      return new Response(res.body, { status: res.status, statusText: res.statusText, headers: h });
    }));
  });
} else {
  window.pedIsolated = window.crossOriginIsolated;
  if (!window.pedIsolated) {
    const say = t => addEventListener('DOMContentLoaded', () => { const s = document.getElementById('status'); if (s) s.textContent = t; });
    if (!('serviceWorker' in navigator) || !window.isSecureContext) say('This browser cannot run the game here (no service worker, or the page is not served securely).');
    else if (sessionStorage.getItem('pedCoiTried') === '2') say('Could not set the page up for the emulator. Try another browser, or a normal (not private) window.');
    else navigator.serviceWorker.register(document.currentScript.src).then(reg => {
      const go = () => { sessionStorage.setItem('pedCoiTried', String(1 + +(sessionStorage.getItem('pedCoiTried') || 0))); location.reload(); };
      if (reg.active && !navigator.serviceWorker.controller) go();
      else if (navigator.serviceWorker.controller) go();          // controlled but not yet isolated: one more load
      else navigator.serviceWorker.addEventListener('controllerchange', go);
      say('Setting up...');
    }, err => say('Could not set the page up for the emulator: ' + err));
  } else sessionStorage.removeItem('pedCoiTried');
}
