/**
 * A Svelte action for what is fixed at the top of the portal (the environment's bars, or the test-mode banner). The page
 * lays itself out below it through `--test-mode-banner-height` on the root element, which follows its height as it wraps
 * or loses a bar, and drops to 0 when it goes.
 * @param {HTMLElement} node
 */
export function topBannerInset(node) {
  const root = document.documentElement;
  const apply = () => {
    root.style.setProperty('--test-mode-banner-height', `${node.getBoundingClientRect().height}px`);
    root.classList.add('test-mode-banner-on');
  };
  apply();
  const observer = new ResizeObserver(apply);
  observer.observe(node);
  return {
    destroy() {
      observer.disconnect();
      root.style.setProperty('--test-mode-banner-height', '0px');
      root.classList.remove('test-mode-banner-on');
    },
  };
}
