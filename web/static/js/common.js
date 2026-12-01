// Shared UI behaviour: clickable table rows and the drag-and-drop file picker.
document.querySelectorAll('tr.link').forEach(r => r.addEventListener('click', () => { location.href = r.dataset.href; }));
(function () {
  const drop = document.getElementById('drop'), input = document.getElementById('files'), list = document.getElementById('filelist');
  if (!drop || !input) return;
  const fmt = n => n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';
  const render = () => {
    list.innerHTML = '';
    [...input.files].forEach(f => {
      const li = document.createElement('li');
      const a = document.createElement('span'); a.textContent = f.name;
      const b = document.createElement('span'); b.className = 'muted'; b.textContent = fmt(f.size);
      li.append(a, b); list.appendChild(li);
    });
  };
  input.addEventListener('change', render);
  ['dragenter', 'dragover'].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(e => drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.remove('over'); }));
  drop.addEventListener('drop', ev => {
    const dt = new DataTransfer();
    [...input.files].forEach(f => dt.items.add(f));
    [...ev.dataTransfer.files].forEach(f => dt.items.add(f));
    input.files = dt.files; render();
  });
})();
