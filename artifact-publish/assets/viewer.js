const el = selector => document.querySelector(selector);
const node = (type, text, className) => {
  const element = document.createElement(type);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
};
const button = (label, handler) => {
  const element = node('button', label);
  element.onclick = handler;
  return element;
};
function image(src, alt = '') {
  const element = node('img');
  element.src = src;
  element.alt = alt;
  element.loading = 'lazy';
  return element;
}
document.title = el('h1').textContent = content.title;
for (const modal of document.querySelectorAll('dialog')) {
  modal.querySelector('.close').onclick = () => modal.close();
  modal.onclick = event => { if (event.target === modal) modal.close(); };
}
function viewer(stage, file, settings = {}) {
  const model = node('model-viewer');
  model.setAttribute('alt', file.name);
  for (const attribute of ['camera-controls', 'autoplay', 'shadow-intensity']) model.setAttribute(attribute, '1');
  model.setAttribute('interaction-prompt', 'none');
  model.setAttribute('tone-mapping', settings.tone || 'neutral');
  model.setAttribute('environment-image', settings.environment || 'neutral');
  model.setAttribute('exposure', settings.exposure ?? 1);
  const status = node('small', '加载模型中…');
  model.addEventListener('load', () => status.remove());
  model.addEventListener('error', () => status.textContent = '模型加载失败，请通过本地 HTTP 服务打开页面。');
  const controls = node('div', undefined, 'controls');
  for (const [label, orbit] of [['轴测', '35deg 62deg'], ['正视', '0deg 90deg'], ['侧视', '90deg 90deg'], ['俯视', '0deg 0deg']]) {
    controls.append(button(label, () => {
      model.cameraOrbit = orbit + ' auto';
      model.cameraTarget = 'auto auto auto';
      model.fieldOfView = 'auto';
    }));
  }
  const link = node('a', '下载 GLB');
  link.href = file.glb;
  link.download = file.name + '.glb';
  controls.append(link);
  stage.replaceChildren(model, status, controls);
  if (location.protocol === 'file:') {
    status.textContent = '交互预览需通过本地 HTTP 服务打开。';
    if (file.preview) model.replaceWith(image(file.preview, file.name));
  } else {
    customElements.whenDefined('model-viewer').then(() => {
      if (settings.draco) customElements.get('model-viewer').dracoDecoderLocation = new URL('vendor/draco/', location.href).href;
      model.setAttribute('camera-orbit', '35deg 62deg auto');
      model.src = file.glb;
    });
  }
  return model;
}
