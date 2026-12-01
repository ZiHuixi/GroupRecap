(function () {
  'use strict';

  var root = document.documentElement;
  var viewport = window.visualViewport;
  // The MQQBrowser token is also used outside the QQ app.
  var qqApp = /\bQQ\/[\d.]+|\bV1_AND_SQ_/.test(navigator.userAgent) && /Mobile|Android/i.test(navigator.userAgent);
  root.toggleAttribute('data-standard-qq-paging', qqApp);
  var frame = 0;
  var lastHeight = 0;
  var lastWidth = 0;
  var lastTail = 0;

  function update() {
    frame = 0;
    if (viewport && viewport.scale !== 1) return;
    var height = viewport ? viewport.height : window.innerHeight;
    if (height <= 0) return;
    height = Math.round(height * 100) / 100;
    var width = window.innerWidth;
    var tail = Math.max(0, root.clientHeight - height);
    if (height === lastHeight && width === lastWidth && tail === lastTail) return;
    lastHeight = height;
    lastWidth = width;
    lastTail = tail;
    root.style.setProperty('--standard-reader-visible-height', height + 'px');
    root.style.setProperty('--standard-reader-tail', tail + 'px');
    var styles = getComputedStyle(root);
    var ratio = parseFloat(styles.getPropertyValue('--report-design-ratio')) || 844 / 390;
    var safeTop = parseFloat(styles.getPropertyValue('--report-safe-top')) || 0;
    var safeBottom = parseFloat(styles.getPropertyValue('--report-safe-bottom')) || 0;
    var designHeight = width * ratio + safeTop + safeBottom;
    root.toggleAttribute('data-standard-short-viewport', height < designHeight - 1);
    root.toggleAttribute('data-standard-short-personal', qqApp && height - 36 - safeTop < designHeight - 1);
    root.toggleAttribute('data-standard-compact-viewport', height / width <= 1.85);
    window.dispatchEvent(new Event('standardreaderresize'));
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(update);
  }

  update();
  window.addEventListener('resize', schedule, { passive: true });
  if (viewport) viewport.addEventListener('resize', schedule, { passive: true });
})();
