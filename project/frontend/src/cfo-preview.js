const cash = 1_420_000;
export const scenarios = [
  { name: 'Spend less', burn: 80_000, note: 'Reducing monthly net spend by $20k extends runway by about 3.6 months.' },
  { name: 'Current plan', burn: 100_000, note: 'At the current pace, the team has just over 14 months before cash runs out.' },
  { name: 'Spend more', burn: 125_000, note: 'An extra $25k in monthly net spend brings the projected cash-out date forward by about 2.8 months.' },
];

function runwayModel() {
  // Project a row of solid tiles onto the drawing plane. Each tile is one month.
  const tiles = Array.from({ length: 18 }, (_, i) => {
    const x = 41 + i * 23.4;
    const y = 208 - i * 3.25;
    return `<g class="cfo-tile" data-month="${i + 1}">
      <path class="cfo-tile-side" d="M${x} ${y}l20 -2.78 74 -62v13l-74 62-20 2.78Z"/>
      <path class="cfo-tile-top" d="M${x} ${y}l20 -2.78 74 -62-20 2.78Z"/>
    </g>`;
  }).reverse().join('');
  return `<svg class="cfo-model" viewBox="0 15 565 265" aria-hidden="true" focusable="false">
    <defs><pattern id="cfo-grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M0 24V0H24" fill="none" stroke="#b1addb" stroke-opacity=".45"/></pattern></defs>
    <path d="M0 15H565V280H0Z" fill="url(#cfo-grid)"/>
    <path d="M25 219L467 158 557 82 115 143Z" fill="#c8c4ed"/>
    <path d="M25 233V219L467 158 557 82V96L467 172Z" fill="#9f99c9"/>
    ${tiles}
    <g data-cfo-marker>
      <path d="M0 0v-62" stroke="#44379e" stroke-width="1.5" stroke-dasharray="3 3"/>
      <circle cy="-62" r="6" fill="#ffb97a" stroke="#44379e" stroke-width="1.5"/>
    </g>
    <path d="M25 248L467 187" stroke="#8e87bd" stroke-width="1"/>
    <text x="26" y="269">Now</text><text x="469" y="207" text-anchor="end">18 months</text>
  </svg>`;
}

export function cfoPreview(back) {
  return `<div class="cfo-teaser">
    <header class="cfo-header">
      <div class="cfo-brand"><span aria-hidden="true">✳</span> Atmos <span class="cfo-brand-divider" aria-hidden="true"></span> AI CFO</div>
      <a class="cfo-back" href="#${back}" data-route="${back}"><span aria-hidden="true">←</span> ${back === 'home' ? 'Back to Atmos' : back === 'bills' ? 'Back to bills' : 'Back to workspace'}</a>
    </header>
    <main class="cfo-main">
      <div class="cfo-intro">
        <p class="cfo-status"><span></span> Coming soon</p>
        <h1>Know how much time your cash buys.</h1>
        <p class="cfo-description">See how changes in spending affect your runway, then get a weekly brief on what moved and what to review next.</p>
      </div>
      <section class="cfo-stage" aria-labelledby="cfo-preview-title">
        <div class="cfo-stage-head"><h2 id="cfo-preview-title">Runway simulator</h2><span>Sample data</span></div>
        <div class="cfo-controls" role="group" aria-label="Spending scenario">${scenarios.map(({name}, i) => `<button type="button" data-action="cfo-scenario" data-scenario="${i}" aria-pressed="${i === 1}">${name}</button>`).join('')}</div>
        <div class="cfo-model-wrap">
          ${runwayModel()}
          <div class="cfo-reading" role="status" aria-atomic="true"><span>Projected runway</span><strong><span data-cfo-months>14.2</span> <small>months</small></strong></div>
        </div>
        <dl class="cfo-assumptions"><div><dt>Cash on hand</dt><dd>$1.42M</dd></div><div><dt>Monthly net spend</dt><dd data-cfo-burn>$100,000</dd></div></dl>
      </section>
      <section class="cfo-brief" aria-labelledby="cfo-brief-title">
        <div><p>Sample weekly brief</p><h2 id="cfo-brief-title">What changes with this plan?</h2></div>
        <div><p data-cfo-note>${scenarios[1].note}</p><p>Estimates assume monthly net spend stays constant.</p></div>
      </section>
    </main>
  </div>`;
}

export function setCfoScenario(host, index) {
  const scenario = scenarios[index];
  if (!host || !scenario) return;
  const months = cash / scenario.burn;
  host.querySelectorAll('[data-scenario]').forEach(button => button.setAttribute('aria-pressed', String(Number(button.dataset.scenario) === index)));
  host.querySelector('[data-cfo-months]').textContent = (Math.round(months * 10) / 10).toFixed(1);
  host.querySelector('[data-cfo-burn]').textContent = `$${scenario.burn.toLocaleString('en-US')}`;
  host.querySelector('[data-cfo-note]').textContent = scenario.note;
  host.querySelectorAll('[data-month]').forEach(tile => {
    const month = Number(tile.dataset.month);
    tile.classList.toggle('is-funded', month <= Math.floor(months));
    tile.classList.toggle('is-partial', month === Math.ceil(months) && !Number.isInteger(months));
  });
  const position = months - 1;
  host.querySelector('[data-cfo-marker]').setAttribute('transform', `translate(${88 + position * 23.4} ${176 - position * 3.25})`);
}
