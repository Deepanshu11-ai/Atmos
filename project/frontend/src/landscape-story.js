import './landscape-story.css';
import valley from './textures/mist-valley.webp';
import canopy from './textures/canopy.webp';

// Native scroll interpretation of framer.com/marketplace/components/stack-deck/.
// Photographs: images.unsplash.com/photo-1470071459604-3b5ec3a7fe05 and photo-1448375240586-882707db888b.
export function landscapeStory(route, signedIn) {
  return `<section class="landscape-story" aria-label="The Atmos carbon field guide">
    <div class="canopy-runway"><div class="landscape-stage"><div class="landscape-panel landscape-opening">
      <img class="landscape-photo" src="${canopy}" alt="" fetchpriority="high">
      <div class="canopy-haze" aria-hidden="true"></div>
      <div class="forest-floor-mist" aria-hidden="true"></div>
      <div class="landscape-body"><p class="landscape-folio"><i></i> Atmos carbon field guide <i></i></p>
        <h1>See the forest.<br><em>Trace the footprint.</em></h1>
        <p class="landscape-lede">Turn the energy behind every bill into emissions you can trace, explain and reduce.</p>
        <div class="landscape-actions"><button data-route="${route}">${route === 'marketplace' ? 'Open seller workspace' : signedIn ? 'Open workspace' : 'Start measuring'} <span aria-hidden="true">↗</span></button><a href="#how-it-works" data-scroll="how-it-works">Explore the workflow</a></div>
      </div>
      <div class="landscape-caption"><span>01 &nbsp;/&nbsp; Into the canopy</span><span class="canopy-scroll"><i aria-hidden="true"></i> Scroll to explore ↓</span></div>
    </div>
    <div class="landscape-panel landscape-detail">
      <img class="landscape-photo" src="${valley}" alt="" loading="lazy">
      <div class="landscape-body"><p class="landscape-folio"><i></i> Field note &nbsp;/&nbsp; Electricity</p>
        <h2>Every tonne<br>has a source.</h2>
        <p class="landscape-lede">Follow an estimate back to the meter reading that produced it. See the activity, the factor and the result together.</p>
        <div class="landscape-equation"><small>Worked example</small><span>846 kWh × 0.40 kg CO₂e/kWh</span><strong>= 338.4 kg CO₂e</strong></div>
      </div>
      <div class="landscape-caption"><span>02 &nbsp;/&nbsp; The evidence</span>${signedIn ? '' : '<button data-route="register" data-seller-signup>Sell land carbon credits ↗</button>'}</div>
    </div></div></div>
  </section>`;
}

export function mountLandscapeStory(story) {
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const runway = story.querySelector('.canopy-runway');
  const stage = runway.querySelector('.landscape-stage');
  const opening = stage.querySelector('.landscape-opening');
  const detail = stage.querySelector('.landscape-detail');
  let frame = 0;
  function paint() {
    frame = 0;
    const { top, height } = runway.getBoundingClientRect();
    const pinned = getComputedStyle(stage).position === 'sticky';
    const p = pinned ? Math.max(0, Math.min(1, (parseFloat(getComputedStyle(stage).top) - top) / Math.max(1, height - stage.offsetHeight))) : 0;
    const reveal = Math.min(1, Math.max(0, (p - .17) / .73));
    story.style.setProperty('--drift', `${p * 6}%`);
    story.style.setProperty('--zoom', String(1 + p * .46));
    story.style.setProperty('--reveal-inset', `${100 * (1 - reveal)}%`);
    story.style.setProperty('--title-lift', `${-72 * p}px`);
    opening.inert = pinned && reveal > .58;
    detail.inert = pinned && reveal <= .58;
    story.style.setProperty('--path', String(p));
  }
  const schedule = () => { if (!frame) frame = requestAnimationFrame(paint); };
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule);
  motion.addEventListener('change', schedule);
  paint();
  return () => {
    window.removeEventListener('scroll', schedule);
    window.removeEventListener('resize', schedule);
    motion.removeEventListener('change', schedule);
    cancelAnimationFrame(frame);
  };
}
