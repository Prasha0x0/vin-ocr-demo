// Creating a software WebGL context can block input long enough to miss a frame.
// Do the disposable inspection in a worker, then release its context.
let useStills: boolean | null = null;
try {
  const gl = new OffscreenCanvas(1,1).getContext('webgl2');
  if (gl) {
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    const renderer = String(gl.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER));
    useStills = /swiftshader|llvmpipe|software|softpipe|basic render/i.test(renderer);
    gl.getExtension('WEBGL_lose_context')?.loseContext();
  }
} catch { /* Engines without worker WebGL can still draw on the page. */ }
self.postMessage(useStills);
