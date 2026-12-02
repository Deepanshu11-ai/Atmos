import { animate, inView, stagger } from 'motion';

let cleanups = [];

export function enhanceMotion(root) {
  cleanups.forEach((cleanup) => cleanup());
  cleanups = [];
  if (!root || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;

  const intro = root.querySelectorAll('.page-head, .carbon-hero-copy > *, .carbon-hero-visual, .carbon-dashboard-hero:not(.field-footprint) > *');
  if (intro.length) {
    const controls = animate(intro, { opacity: [0, 1], y: [20, 0] }, { duration: 0.56, delay: stagger(0.07), easing: [0.16, 1, 0.3, 1] });
    cleanups.push(() => controls.stop());
  }

  root.querySelectorAll('.surface-card, .overview-stat, .pricing-card, .carbon-stat-grid article').forEach((element) => {
    element.style.opacity = '0';
    cleanups.push(inView(element, () => animate(element, { opacity: [0, 1], y: [18, 0], scale: [0.985, 1] }, { duration: 0.45, easing: [0.16, 1, 0.3, 1] }), { amount: 0.15 }));
  });

  root.querySelectorAll('.carbon-signal-strip article, .carbon-stat-grid article').forEach((element) => {
    const cleanup = inView(element, () => animate(element, { rotateX: [3, 0], y: [26, 0] }, { duration: .72, easing: [0.16, 1, .3, 1] }), { amount: .18 });
    cleanups.push(cleanup);
  });

  // Reveal each illustration at its own reading position, including stacked phone layouts.
  root.querySelectorAll('.workflow-new-graphic').forEach((graphic) => {
    cleanups.push(inView(graphic, () => {
      const controls = animate(graphic, { opacity: [.35, 1], y: [25, 0] }, { duration: .65, easing: [.16, 1, .3, 1] });
      cleanups.push(() => controls.stop());
    }, { amount: .2 }));
  });

  // Keep the carbon-accounting section composited as separate visible pieces.
  // Animating the section wrapper can leave its CTA visually detached while
  // the wrapper is hidden by a legacy scroll-reveal rule.
  const credits = root.querySelector('.carbon-credits-section');
  if (credits) {
    const editorial = credits.querySelector('.credits-editorial');
    const visual = credits.querySelector('.credits-visual-panel');
    // The legacy CSS bundle applies reveal transforms in several places. Keep
    // this conversion-critical content rendered in its final layout state;
    // its orbit, glow, and mini cards retain their own non-layout animation.
    [editorial, visual].filter(Boolean).forEach((element) => {
      Object.assign(element.style, { opacity: '1', transform: 'none', filter: 'none', visibility: 'visible' });
    });
  }

  root.querySelectorAll('.carbon-hero-visual, .carbon-dashboard-hero:not(.field-footprint)').forEach((element) => {
    let frame;
    let pointerX = 0;
    let pointerY = 0;
    const isLandingHero = element.classList.contains('carbon-hero-visual');

    const render = () => {
      frame = undefined;
      element.style.setProperty('--parallax-x', `${pointerX.toFixed(2)}px`);
      element.style.setProperty('--parallax-y', `${pointerY.toFixed(2)}px`);

      if (isLandingHero) {
        const box = element.getBoundingClientRect();
        const scrollDepth = Math.max(-1, Math.min(1, ((window.innerHeight * .5) - (box.top + box.height * .5)) / window.innerHeight));
        element.style.setProperty('--hero-scroll-depth', scrollDepth.toFixed(3));
      }
    };
    const scheduleRender = () => {
      if (!frame) frame = requestAnimationFrame(render);
    };
    const pointerMove = (event) => {
      const box = element.getBoundingClientRect();
      pointerX = ((event.clientX - box.left) / box.width - .5) * 14;
      pointerY = ((event.clientY - box.top) / box.height - .5) * 11;
      scheduleRender();
    };
    const pointerLeave = () => {
      pointerX = 0;
      pointerY = 0;
      scheduleRender();
    };
    const scroll = () => scheduleRender();

    render();
    element.addEventListener('pointermove', pointerMove);
    element.addEventListener('pointerleave', pointerLeave);
    if (isLandingHero) window.addEventListener('scroll', scroll, { passive: true });
    cleanups.push(() => {
      element.removeEventListener('pointermove', pointerMove);
      element.removeEventListener('pointerleave', pointerLeave);
      if (isLandingHero) window.removeEventListener('scroll', scroll);
      if (frame) cancelAnimationFrame(frame);
    });
  });
}
