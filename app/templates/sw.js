"use strict";
// Seul l'habillage est gardé sur l'appareil : aucune fiche, aucune photo, aucun coût.
const C="flotte-{{ version }}",HORS="/hors-ligne",L=[HORS,{% for f in ("app.css","mobile.css","app.js","theme.js","vitrine.js","icone-192.png","lib/jsQR.js") %}"{{ url_for('static', filename=f)|safe }}",{% endfor %}{% for f in ("red-hat-display-latin-600-normal","red-hat-display-latin-800-normal","red-hat-text-latin-400-normal","red-hat-text-latin-600-normal") %}"/static/fonts/{{ f }}.woff2"{{ "," if not loop.last }}{% endfor %}];
addEventListener("install",e=>e.waitUntil(caches.open(C).then(c=>c.addAll(L)).then(()=>skipWaiting())));
addEventListener("activate",e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C).map(x=>caches.delete(x)))).then(()=>clients.claim())));
addEventListener("fetch",e=>{const r=e.request,u=new URL(r.url);if(r.method!=="GET"||u.origin!==location.origin)return;
 if(r.mode==="navigate")return e.respondWith(fetch(r).catch(()=>caches.match(HORS)));
 if(u.pathname.startsWith("/static/"))e.respondWith(caches.match(r).then(m=>m||fetch(r).then(x=>{if(x.ok){const y=x.clone();caches.open(C).then(c=>c.put(r,y))}return x})))});
