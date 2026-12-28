'use strict';
{
const $=i=>document.getElementById(i),v=$('v'),jeu=$('v-jeu'),grand=$('v-grand'),haut=matchMedia('(max-aspect-ratio:3/4)');
// pas de lecture automatique si la personne économise ses données ou réduit les animations
const sobre=matchMedia('(prefers-reduced-motion: reduce)').matches||navigator.connection?.saveData||/2g/.test(navigator.connection?.effectiveType||'');
let voulu=!sobre;
const dessin=()=>{const p=v.paused;jeu.querySelector('path').setAttribute('d',p?'M8 5l11 7-11 7Z':'M9 5v14M15 5v14');jeu.setAttribute('aria-label',p?'Lire le film':'Mettre le film en pause')};
const source=()=>{const u=haut.matches?v.dataset.haut:v.dataset.large;if(v.dataset.u!==u){const t=v.currentTime;v.dataset.u=u;v.src=u;v.addEventListener('loadedmetadata',()=>{if(t)v.currentTime=Math.min(t,v.duration-.1)},{once:true})}};
const lire=()=>{source();return v.play().catch(()=>{}).then(dessin)};
v.addEventListener('playing',()=>{v.classList.add('pret');dessin()});v.addEventListener('pause',dessin);
jeu.onclick=()=>{voulu=v.paused;voulu?lire():v.pause()};
grand.onclick=async()=>{voulu=true;await lire();try{await(v.requestFullscreen?.()??v.webkitEnterFullscreen?.())}catch(e){}};
haut.addEventListener('change',()=>{if(!v.paused||voulu)lire()});dessin();
// le film s'arrête quand on ne le voit plus
new IntersectionObserver(([e])=>{e.isIntersecting&&voulu?lire():v.paused||v.pause()},{threshold:.15}).observe(v);
const t=$('tete'),pose=()=>t.classList.toggle('pose',scrollY>40);addEventListener('scroll',pose,{passive:true});pose();
const im=document.querySelectorAll('.vitre img'),li=document.querySelectorAll('.pasa li');
const o=new IntersectionObserver(l=>{for(const e of l)if(e.isIntersecting){const i=+e.target.dataset.i;li.forEach((x,k)=>x.classList.toggle('vu',k===i));im.forEach((x,k)=>x.classList.toggle('vu',k===i))}},{rootMargin:'-46% 0px -46% 0px'});li.forEach(x=>o.observe(x));
}
