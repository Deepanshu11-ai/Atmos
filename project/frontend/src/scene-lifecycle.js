// Load optional artwork near the viewport without blocking the page UI.
export function mountSceneNear(target, load) {
  if (!target || !window.WebGLRenderingContext || navigator.connection?.saveData) return () => {};
  let disposed = false;
  let unmount;
  const observer = 'IntersectionObserver' in window ? new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting) start();
  }, { rootMargin: '240px 0px' }) : undefined;
  async function start() {
    if (disposed) return;
    observer?.disconnect();
    try {
      const mount = await load();
      if (!disposed && target.isConnected) unmount = mount();
    } catch (error) {
      console.warn('Optional 3D scene could not load.', error);
    }
  }
  if (observer) observer.observe(target);
  else start();
  return () => {
    disposed = true;
    observer?.disconnect();
    unmount?.();
  };
}

// Stop submitting frames to the GPU whenever the canvas or tab is hidden.
export function renderWhenVisible(host, draw) {
  let frame;
  let disposed = false;
  let visible = !('IntersectionObserver' in window);
  const update = () => {
    if (!disposed && visible && !document.hidden) {
      frame ??= requestAnimationFrame(tick);
    } else if (frame !== undefined) {
      cancelAnimationFrame(frame);
      frame = undefined;
    }
  };
  const tick = (time) => {
    frame = undefined;
    draw(time);
    update();
  };
  const observer = 'IntersectionObserver' in window ? new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    update();
  }) : undefined;
  observer?.observe(host);
  document.addEventListener('visibilitychange', update);
  update();
  return () => {
    observer?.disconnect();
    document.removeEventListener('visibilitychange', update);
    disposed = true;
    update();
  };
}
