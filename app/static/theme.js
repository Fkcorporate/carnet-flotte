'use strict';
{// Clair ou sombre : clair au départ, puis le choix de la personne sur ce navigateur.
const R=document.documentElement;
const lu=()=>{try{const t=localStorage.getItem('theme');return t==='dark'||t==='light'?t:null}catch(e){return null}};
let choix=lu();
const sombre=()=>choix==='dark';
const ICO={dark:'<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z" fill="currentColor"/>',light:'<circle cx="12" cy="12" r="4.5" fill="currentColor"/><path d="M12 1.5v3M12 19.5v3M1.5 12h3M19.5 12h3M4.6 4.6l2.1 2.1M17.3 17.3l2.1 2.1M19.4 4.6l-2.1 2.1M6.7 17.3l-2.1 2.1" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'};
let b;
function poser(){R.dataset.theme=sombre()?'dark':'light';if(b){const s=sombre();b.innerHTML=`<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">${ICO[s?'light':'dark']}</svg><span>${s?'Mode clair':'Mode sombre'}</span>`;b.setAttribute('aria-label',s?'Passer en mode clair':'Passer en mode sombre');b.title=b.getAttribute('aria-label')}}
poser();addEventListener('storage',e=>{if(e.key==='theme'||e.key===null){choix=lu();poser()}});
addEventListener('DOMContentLoaded',()=>{const h=document.querySelector('.top .row,.outils .row,.top');if(!h)return;b=document.createElement('button');b.type='button';b.className='theme non';
 b.onclick=()=>{const v=sombre()?'light':'dark';choix=v;try{localStorage.setItem('theme',v)}catch(e){}poser()};
 const d=h.matches('.row')?h.firstElementChild:h.children.length>1?h.lastElementChild:null;h.insertBefore(b,d||null);poser()});
}
