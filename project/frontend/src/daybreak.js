import { forestPhoto } from './forest-media.js';
import './daybreak.css';

const steps = [
  ['Measure', 'Trace emissions back to the bills behind them.'],
  ['Reduce', 'Start with the energy use your team can change.'],
  ['Account', 'Document retired credits against the emissions that remain.'],
];

export function daybreak(route, signedIn) {
  return `<section id="pricing" class="daybreak" aria-labelledby="daybreak-title"><div class="daybreak-seam" aria-hidden="true"></div><div class="daybreak-stage" data-field-parallax>
    <div class="daybreak-copy"><span>Atmos field guide &nbsp;/&nbsp; Carbon credits</span><h2 id="daybreak-title">Reduce first.<br><em>Account for the rest.</em></h2>
    <ol>${steps.map(([verb, text],i)=>`<li data-step="${i}"><b>${verb}</b><span>${text}</span></li>`).join('')}</ol>
    <button class="pill-button dark" data-route="${route}">${signedIn ? 'View your ledger' : 'Create your workspace'} <span aria-hidden="true">↗</span></button></div>
    <figure class="daybreak-window">${forestPhoto('canopy')}<figcaption aria-hidden="true"><strong>01 / Measure</strong><i></i></figcaption></figure>
    </div></section>`;
}

export function mountDaybreak(section) {
  const stage = section.querySelector('.daybreak-stage');
  const seam = section.querySelector('.daybreak-seam');
  const manifesto = section.parentElement.querySelector('.carbon-manifesto');
  const label = stage.querySelector('figcaption strong');
  const media = matchMedia('(prefers-reduced-motion: no-preference)');
  let frame = 0;
  const paint = () => {
    frame = 0;
    const {height, top} = section.getBoundingClientRect();
    // In a short window, let the stage scroll until its bottom is visible before pinning.
    const pinTop = Math.min(68, window.innerHeight - stage.offsetHeight);
    section.style.setProperty('--daybreak-pin', `${pinTop}px`);
    const p = media.matches ? Math.min(1, Math.max(0, (pinTop-top-seam.offsetHeight)/Math.max(1,height-stage.offsetHeight-seam.offsetHeight))) : 1;
    const i = Math.min(2, Math.floor(p*3));
    section.style.setProperty('--day',p);
    section.dataset.phase = i;
    label.textContent = `0${i+1} / ${steps[i][0]}`;
  };
  const request = () => { if (!frame) frame=requestAnimationFrame(paint); };
  // Let a tall chapter finish scrolling into view before the next chapter covers it.
  const measure = () => {
    manifesto.style.setProperty('--manifesto-pin', `${Math.min(68,window.innerHeight-manifesto.offsetHeight)}px`);
    request();
  };
  const size = new ResizeObserver(measure);
  size.observe(manifesto);
  measure();
  window.addEventListener('scroll', request, { passive:true });
  window.addEventListener('resize',measure);
  media.addEventListener('change',request);
  paint();
  return () => {size.disconnect();cancelAnimationFrame(frame);window.removeEventListener('scroll',request);window.removeEventListener('resize',measure);media.removeEventListener('change',request);};
}
