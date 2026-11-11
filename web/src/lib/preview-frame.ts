/** Signal content readiness without waiting for remote avatar image loads. */
export function previewDocument(html: string, token: string): string {
  const script = '<script>document.addEventListener("DOMContentLoaded",function(){document.documentElement.dataset.editorPreview=' + JSON.stringify(token) + ';parent.postMessage({type:"groupreport-preview-ready",token:' + JSON.stringify(token) + '},"*")},{once:true});</script>'
  return html.replace('</body>',script + '</body>')
}
