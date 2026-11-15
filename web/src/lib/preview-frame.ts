/** Editor canvases show settled content; trial reading keeps report motion. */
export function previewDocument(html: string, token: string, interactive = false): string {
  // Install before theme scripts run, including synchronous/manual theme boot.
  const bootstrap = '<script>document.documentElement.dataset.editorMotion=' + JSON.stringify(interactive ? 'interactive' : 'static') + ';</script>'
  const style = `<style>
    html[data-editor-motion="static"] *,
    html[data-editor-motion="static"] *::before,
    html[data-editor-motion="static"] *::after { animation: none !important; transition: none !important; }
    html[data-editor-motion="static"] [data-entrance="pending"] > .rc-story,
    html[data-editor-motion="static"] [data-entrance="pending"] .pr-story { opacity: 1 !important; }
  </style>`
  const script = '<script>document.addEventListener("DOMContentLoaded",function(){document.documentElement.dataset.editorPreview=' + JSON.stringify(token) + ';parent.postMessage({type:"groupreport-preview-ready",token:' + JSON.stringify(token) + '},"*")},{once:true});</script>'
  return html.replace(/<head\b[^>]*>/i, head => head + bootstrap + style).replace('</body>',script + '</body>')
}
