"use strict";
// Seul l'habillage est gardé sur l'appareil : aucune fiche, aucune photo, aucun coût.
const C="flotte-{{ version }}",P="flotte-page",HORS="/hors-ligne",L=[HORS,{% for f in ("app.css","mobile.css","app.js","theme.js","vitrine.js","icone-192.png","lib/jsQR.js") %}"{{ url_for('static', filename=f)|safe }}",{% endfor %}{% for f in ("red-hat-display-latin-600-normal","red-hat-display-latin-800-normal","red-hat-text-latin-400-normal","red-hat-text-latin-600-normal") %}"/static/fonts/{{ f }}.woff2"{{ "," if not loop.last }}{% endfor %}];
addEventListener("install",e=>e.waitUntil(caches.open(C).then(c=>c.addAll(L)).then(()=>skipWaiting())));
addEventListener("activate",e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C&&x!==P).map(x=>caches.delete(x)))).then(()=>clients.claim())));
addEventListener("fetch",e=>{const r=e.request,u=new URL(r.url);if(r.method!=="GET"||u.origin!==location.origin)return;
 if(r.mode==="navigate"){const app=u.pathname==="/",garde=async()=>app&&await caches.match("/",{cacheName:P})||null;
  // réseau trop lent : au bout de 6 secondes, on ouvre la page gardée
  const f=fetch(r).then(x=>{if(app){const y=x.clone();e.waitUntil(caches.open(P).then(c=>x.ok&&!x.redirected&&x.headers.get("X-Application")?c.put("/",y):c.delete("/")))}return x});
  return e.respondWith(Promise.race([f,new Promise(ok=>setTimeout(ok,6000)).then(garde).then(m=>m||f)]).catch(async()=>await garde()||caches.match(HORS)))}
 if(u.pathname.startsWith("/static/")&&!u.pathname.startsWith("/static/film/"))e.respondWith(caches.match(r).then(m=>m||fetch(r).then(x=>{if(x.ok){const y=x.clone();caches.open(C).then(c=>c.put(r,y))}return x})))});
addEventListener("push",e=>{let d={};try{d=e.data.json()}catch(x){}e.waitUntil(registration.showNotification(d.titre||"Votre parc",{body:d.texte||"",tag:d.tag||undefined,icon:"{{ icone()|safe }}",data:{url:d.url||"/"}}))});
addEventListener("notificationclick",e=>{e.notification.close();const u=new URL(e.notification.data?.url||"/",location.origin);if(u.origin!==location.origin)return;
 e.waitUntil(clients.matchAll({type:"window",includeUncontrolled:true}).then(l=>{const c=l.find(c=>new URL(c.url).pathname==="/");return c?c.focus().then(()=>c.navigate(u.href)).catch(()=>clients.openWindow(u.href)):clients.openWindow(u.href)}))});
