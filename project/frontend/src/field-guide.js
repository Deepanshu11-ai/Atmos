import './field-guide.css';
import { forestPhoto } from './forest-media.js';

const record = [
  ['Source document', 'Electricity bill', '846 kWh', 'The energy used during the billing period, taken from the utility bill.'],
  ['Emission factor', 'Electricity factor', '0.40 kg CO₂e/kWh', 'An illustrative factor for electricity. Actual factors vary by location, provider, and reporting period.'],
  ['Carbon estimate', 'Estimated emissions', '338.4 kg CO₂e', '846 kWh multiplied by 0.40 kg CO₂e per kWh. The estimate can be traced back to both inputs.'],
];

export function fieldRecord() {
  return `<section class="field-record-band" aria-labelledby="field-record-title"><div class="field-record-grain" aria-hidden="true"></div><div class="field-record site-container">
    <div class="field-record-intro"><p class="field-index">An example from the field</p><h2 id="field-record-title">Show your working.</h2><p>A total is only useful if your team can explain it. Open each part of this example to see how one electricity bill becomes an emissions estimate.</p></div>
    <div class="field-record-sheet">${record.map(([label, title, value, detail], i) => `<details name="field-evidence" ${i === 0 ? 'open' : ''}>
      <summary><span class="field-index">0${i + 1}</span><span>${label}</span><i aria-hidden="true"></i></summary>
      <div class="field-record-entry"><span>${title}</span><strong>${value}</strong><p>${detail}</p></div>
    </details>`).join('')}</div>
  </div></section>`;
}

export function footprintBackdrop() {
  return `<div class="footprint-backdrop" aria-hidden="true">${forestPhoto('canopy')}</div>`;
}

export function mountFieldMotion(root) {
  const scenes = [...root.querySelectorAll('[data-field-parallax]')];
  if (!scenes.length) return () => {};
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let frame = 0;
  const clamp = (n, min, max) => Math.max(min, Math.min(max, n));
  function update() {
    frame = 0;
    const viewport = window.innerHeight;
    scenes.forEach(scene => {
      if (reduced.matches) { scene.style.removeProperty('--field-travel'); scene.style.removeProperty('--field-near'); return; }
      const { top, height } = scene.getBoundingClientRect();
      const center = clamp((viewport / 2 - top - height / 2) / ((height + viewport) / 2), -1, 1);
      const depth = Math.min(100, height * .15);
      scene.style.setProperty('--field-travel', `${center * depth}px`);
      scene.style.setProperty('--field-near', `${center * depth * -1.45}px`);
    });
  }
  const schedule = () => { if (!frame) frame = requestAnimationFrame(update); };
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule);
  reduced.addEventListener('change', schedule);
  update();
  return () => {
    window.removeEventListener('scroll', schedule);
    window.removeEventListener('resize', schedule);
    reduced.removeEventListener('change', schedule);
    cancelAnimationFrame(frame);
  };
}
