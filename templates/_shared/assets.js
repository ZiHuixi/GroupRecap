/* Asset paths are resolved by the report exporter. */
(function () {
  function files() {
    return window.__REPORT_DATA__?.sharedAssets?.files || {};
  }
  window.REPORT_SHARED_ASSETS = {
    url(path) {
      const urls = files();
      return Object.hasOwn(urls, path) ? urls[path] : '';
    },
    image(collection, label) {
      const key = String(label ?? '').replace(/^[\[/]+|[\]/]+$/g, '');
      const art = window.__REPORT_DATA__?.sharedAssets?.art || {};
      const entries = Object.hasOwn(art, collection) ? art[collection] : {};
      if (!Object.hasOwn(entries, key)) return '';
      const variants = entries[key];
      const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      return this.url(reduced ? variants.still : (variants.motion || variants.still));
    }
  };
})();
