import canopy from './textures/canopy.webp';
import './daybreak.css';

const steps = [
  ['Measure', 'Trace emissions back to the bills behind them.'],
  ['Reduce', 'Start with the energy use your team can change.'],
  ['Account', 'Document retired credits against the emissions that remain.'],
];

export function daybreak(route, signedIn) {
  return `<section id="pricing" class="daybreak" aria-labelledby="daybreak-title"><div class="daybreak-stage">
    <div class="daybreak-copy"><span>Atmos field guide &nbsp;/&nbsp; Carbon credits</span><h2 id="daybreak-title">Reduce first.<br><em>Account for the rest.</em></h2>
    <ol>${steps.map(([verb, text],i)=>`<li data-step="${i}"><b>${verb}</b><span>${text}</span></li>`).join('')}</ol>
    <button class="pill-button dark" data-route="${route}">${signedIn ? 'View your ledger' : 'Create your workspace'} <span aria-hidden="true">↗</span></button></div>
    <figure class="daybreak-window"><img src="${canopy}" loading="lazy" alt=""><figcaption aria-hidden="true"><strong>01 / Measure</strong><i></i></figcaption></figure>
    </div></section>`;
}

export function mountDaybreak(section) {
  const stage = section.firstElementChild;
  const label = stage.querySelector('figcaption strong');
  const media = matchMedia('(prefers-reduced-motion: no-preference) and (min-height: 700px)');
  let frame = 0;
  const paint = () => {
    frame = 0;
    const {height, top} = section.getBoundingClientRect();
    const p = media.matches ? Math.min(1, Math.max(0, (68-top)/Math.max(1,height-stage.offsetHeight))) : 1;
    const i = Math.min(2, Math.floor(p*3));
    section.style.setProperty('--day',p);
    section.dataset.phase = i;
    label.textContent = `0${i+1} / ${steps[i][0]}`;
  };
  const request = () => { if (!frame) frame=requestAnimationFrame(paint); };
  window.addEventListener('scroll', request, { passive:true });
  window.addEventListener('resize',request);
  media.addEventListener('change',request);
  paint();
  return () => {cancelAnimationFrame(frame);window.removeEventListener('scroll',request);window.removeEventListener('resize',request);media.removeEventListener('change',request);};
}
