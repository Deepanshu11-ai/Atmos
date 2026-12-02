import './landscape-story.css';
import { forestPhoto } from './forest-media.js';

const stations = [
  ['Ridgeline', 'A clearer view', 'of carbon.', 'Trace your footprint from the first meter reading to the decisions that follow.'],
  ['Tree line', 'Start with', 'the source.', 'A utility bill records what your team used. That reading is where the inventory begins.'],
  ['Understory', 'Give each reading', 'a measure.', 'Connect activity to an emission factor to see the carbon behind each kilowatt-hour.'],
  ['Forest floor', 'Find the places', 'to cut back.', 'Compare sources and reporting periods to decide where a reduction could make a difference.'],
  ['Clearing', 'Keep a record', 'of change.', 'Bring estimates, source documents, and retired credits together for the next review.'],
];

export function landscapeStory(route, signedIn) {
  return `<section class="landscape-story" aria-label="Atmos forest transect">
    <div class="transect-stage">
      <div class="transect-world" aria-hidden="true">${forestPhoto('ridge','transect-ridge',true)}${forestPhoto('canopy','transect-trees')}<div class="transect-mist"></div></div>
      <div class="transect-edition"><span>ATMOS &nbsp;/&nbsp; FIELD SERIES</span><span>FOREST TRANSECT &nbsp;—&nbsp; Nº 01</span></div>
      <div class="transect-body"><div class="transect-copy">${stations.map(([station, first, last, copy], i) => {
        const tag = i === 0 ? 'h1' : 'h2';
        return `<article class="transect-station" data-station="${i}"><p class="transect-location"><i></i> 0${i + 1} &nbsp;/&nbsp; ${station}</p><${tag}>${first}<br><em>${last}</em></${tag}><p class="transect-lede">${copy}</p></article>`;
      }).join('')}</div><div class="transect-actions"><button data-route="${route}">${route === 'marketplace' ? 'Open seller workspace' : signedIn ? 'Open workspace' : 'Start measuring'} ↗</button><a href="#how-it-works" data-scroll="how-it-works">Skip to workflow ↓</a></div></div>
      <div class="transect-footer"><div class="transect-scale"><span>Scroll to traverse</span><span aria-hidden="true">↓</span></div><nav class="transect-rail" aria-label="Forest chapters">${stations.map(([name], i) => `<button type="button" data-stop="${i}" aria-label="Chapter ${i + 1}: ${name}"><small>0${i + 1}</small><span>${name}</span></button>`).join('')}</nav></div>
    </div></section>`;
}

export function mountLandscapeStory(root) {
  const stage = root.querySelector('.transect-stage');
  const articles = [...root.querySelectorAll('[data-station]')];
  const buttons = [...root.querySelectorAll('[data-stop]')];
  const pinned = matchMedia('(prefers-reduced-motion: no-preference) and (min-height: 540px)');
  let frame = 0;
  function geometry() {
    return { start: root.getBoundingClientRect().top + scrollY - (parseFloat(getComputedStyle(stage).top) || 0), travel: Math.max(1, root.offsetHeight - stage.offsetHeight) };
  }
  function paint() {
    frame = 0;
    if (!pinned.matches) { articles.forEach(el => { el.inert = false; }); return; }
    const { start, travel } = geometry();
    const p = Math.min(1, Math.max(0, (scrollY - start) / travel));
    root.style.setProperty('--journey', p.toFixed(5));
    root.style.setProperty('--forest', Math.max(0, Math.min(1, (p - .12) / .62)).toFixed(4));
    articles.forEach((el,i) => {
      const d = p * 4 - i;
      const visible = Math.round(p * 4) === i;
      el.inert = !visible;
      el.style.opacity = String(Math.max(0, Math.min(1, (0.5 - Math.abs(d)) * 6 + .08)));
      el.style.transform = `translateY(${-Math.max(-1, Math.min(1, d)) * 42}px)`;
      buttons[i].setAttribute('aria-current', visible ? 'step' : 'false');
    });
  }
  function request() { if (!frame) frame = requestAnimationFrame(paint); }
  function jump(e) {
    const button = e.target.closest('[data-stop]');
    if (!button || !pinned.matches) return;
    const { start, travel } = geometry();
    window.scrollTo({ top: start + Number(button.dataset.stop) * travel / 4, behavior: 'instant' });
  }
  root.addEventListener('click', jump);
  window.addEventListener('scroll', request, { passive:true });
  window.addEventListener('resize', request);
  pinned.addEventListener('change', request);
  const size = new ResizeObserver(request);
  size.observe(stage);
  paint();
  return () => { size.disconnect(); root.removeEventListener('click', jump); window.removeEventListener('scroll', request); window.removeEventListener('resize', request); pinned.removeEventListener('change', request); cancelAnimationFrame(frame); };
}
