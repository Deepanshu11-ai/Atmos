import ridge from './textures/web/mist-valley.webp';
import ridgePhone from './textures/web/mist-valley-portrait.webp';
import canopy from './textures/web/canopy.webp';
import canopyPhone from './textures/web/canopy-portrait.webp';
import light from './textures/web/canopy-light.gif';

export function forestPhoto(type, className = '', priority = false) {
  const [wide, tall] = type === 'ridge' ? [ridge, ridgePhone] : [canopy, canopyPhone];
  return `<picture><source media="(max-width: 700px) and (orientation: portrait)" srcset="${tall}"><img class="${className}" src="${wide}" alt="" decoding="async" ${priority ? 'fetchpriority="high"' : 'loading="lazy" fetchpriority="low"'}></picture>`;
}

export function manifestoForest() {
  return `<div class="manifesto-forest" data-field-parallax aria-hidden="true">${forestPhoto('canopy')}<picture class="manifesto-light"><source media="(prefers-reduced-motion: no-preference)" srcset="${light}"><img loading="lazy" fetchpriority="low" alt="" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/%3E"></picture></div>`;
}
