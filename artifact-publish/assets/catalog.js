const names = {'assembly':'装配', 'assembly-completion':'装配补全', 'edit':'编辑', 'cae':'仿真', 'text':'文本建模'};
const categoryName = key => Object.hasOwn(names, key) ? names[key] : key;
let category = null;
let preferPhoto = false;
const detail = el('#detail');
const stage = el('#stage');
const parts = el('#parts');
const cards = el('#cards');
const hasCompare = content.cases.some(item => item.images.length && item.models.length);
el('#priority').hidden = !hasCompare;
el('#priority').onclick = () => {
  preferPhoto = !preferPhoto;
  el('#priority').textContent = preferPhoto ? '模型优先' : '参考图优先';
  draw();
};
el('#search').oninput = draw;
for (const key of [null, ...new Set(content.cases.map(item => item.category))]) {
  const tab = button(key === null ? '全部' : categoryName(key), () => {
    category = key;
    for (const other of el('#categories').children) other.ariaPressed = String(other === tab);
    draw();
  });
  tab.ariaPressed = String(key === null);
  el('#categories').append(tab);
}
function draw() {
  const search = el('#search').value.trim().toLowerCase();
  const list = content.cases.filter(item => (category === null || category === item.category) &&
    [item.id, item.category, categoryName(item.category), item.title, item.prompt,
     ...item.models.map(model => model.name)].join(' ').toLowerCase().includes(search));
  const banner = category && Object.hasOwn(content.banners, category) && content.banners[category];
  el('#banner').hidden = !banner;
  if (banner) el('#banner').src = banner;
  el('#total').textContent = `${list.length} 项 · ${list.reduce((total, item) => total + item.models.length, 0)} 个预览`;
  cards.replaceChildren();
  for (const item of list) {
    const card = button('', () => openCase(item));
    const preview = node('div', undefined, 'thumb');
    const pair = [item.models[0]?.preview, item.images[0]].filter(Boolean);
    if (preferPhoto) pair.reverse();
    if (pair.length) preview.append(...pair.map(src => image(src)));
    else preview.append(node('p', excerpt(item) || (item.sources ? '暂无模型预览' : '查看题目')));
    const catalog = node('div', undefined, 'meta');
    const count = item.models.length || item.images.length;
    catalog.append(node('span', `${categoryName(item.category)} / ${item.id}`), node('span', count ? `${count} 个${item.models.length ? '模型' : '参考图'}` : '题面'));
    card.append(preview, catalog, node('h3', item.title));
    cards.append(card);
  }
}
function excerpt(item) {
  return item.prompt.split('\n').filter(line => !line.startsWith('#')).join(' ').trim().slice(0, 135);
}
function openCase(item) {
  detail.querySelector('h2').textContent = item.title;
  el('#prompt').textContent = item.prompt.replace(/^# .*\n/, '').trim();
  el('#prompt').hidden = !el('#prompt').textContent;
  const references = item.images.map((src, index) => ({name:`参考图 ${index + 1}`, preview:src}));
  const groups = [item.models, references];
  el('#media').hidden = !groups.some(group => group.length);
  el('#views').replaceChildren();
  const tabs = groups.map((group, index) => {
    const tab = button(index ? '参考图' : (group.some(file => file.glb) ? '交互模型' : '结构图'), () => {
      tabs.forEach(other => other.ariaPressed = String(other === tab));
      parts.replaceChildren(...group.map((file, slot) => new Option(file.name, String(slot))));
      parts.hidden = group.length <= 1;
      parts.onchange = () => {
        const file = group[parts.selectedIndex];
        el('#info').textContent = file.dimensions ? `${file.dimensions.map(num => +num.toPrecision(4)).join(' × ')} ${file.unit === 'unknown' ? '原始单位' : file.unit} · ${file.triangles.toLocaleString()} 三角面` : '';
        if (file.glb) viewer(stage, file);
        else stage.replaceChildren(image(file.preview, file.name));
      };
      parts.onchange();
    });
    if (group.length) el('#views').append(tab);
    return tab;
  });
  if (!el('#media').hidden) tabs[references.length && (preferPhoto || !item.models.length) ? 1 : 0].click();
  if (el('#media').hidden && el('#prompt').hidden) {
    el('#prompt').hidden = false;
    el('#prompt').textContent = '本项暂无可用预览';
  }
  detail.showModal();
  el('#prompt').scrollTop = 0;
}
detail.addEventListener('close', () => stage.replaceChildren());
draw();
