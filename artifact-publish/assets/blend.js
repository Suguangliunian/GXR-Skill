el('#engine').textContent = `Blender / ${content.engine}` + (content.animated ? ' · 动画' : '');
el('.prose').textContent = content.query;
el('#brief').hidden = !content.query && !content.refs.length;
for (const key of ['refs', 'renders']) {
  for (const [index, url] of content[key].entries()) {
    const open = button('', () => {
      el('dialog img').src = url;
      el('dialog').showModal();
    });
    open.append(image(url, (key === 'refs' ? '参考图 ' : '渲染图 ') + (index + 1)));
    el('#' + key).append(open);
  }
}
el('#renders').parentElement.hidden = !content.renders.length;
el('#videos').parentElement.hidden = !content.videos.length;
for (const url of content.videos) {
  const video = node('video');
  video.src = url;
  video.controls = video.playsInline = true;
  video.preload = 'metadata';
  el('#videos').append(video);
}
const model = viewer(el('#stage'), {glb:'model.glb', name:content.name, preview:content.renders[0]}, content);
el('input').oninput = event => {
  const stops = Number(event.target.value);
  model.exposure = content.exposure * 2 ** stops;
  el('output').textContent = `${stops} EV`;
};
el('#source').textContent = `${content.name} · ${(content.size / 1048576).toFixed(2)} MiB\nSHA-256  ${content.sha256}`;
for (const file of content.downloads) {
  const link = node('a', file.name);
  link.download = file.name;
  link.href = file.url;
  el('#downloads').append(link);
}
