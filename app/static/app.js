const $ = id => document.getElementById(id);
for (const select of document.querySelectorAll('select[data-submit]')) {
  select.onchange = () => select.form.requestSubmit();
}

// Не перечисляем весь справочник элементов в адресе страницы.
$('filters')?.addEventListener('formdata', event => {
  for (const select of $('filters').querySelectorAll('select[multiple]')) {
    if (select.name !== 'metric' && select.selectedOptions.length === select.options.length) {
      event.formData.delete(select.name);
    }
  }
});

// До сохранения выбранный файл остаётся в форме.
if ($('annual-file')) {
  const form = $('annual-file'), preview = $('import-preview');
  function showSetup() {
    const own = $('setup-mode').value === 'file';
    $('initial-area').hidden = !own;
    $('initial-file').disabled = !own;
    $('initial-file').required = own;
  }
  showSetup();
  $('setup-mode').onchange = showSetup;
  form.oninput = event => {
    if (!preview.contains(event.target)) preview.replaceChildren();
  };
  form.onreset = () => preview.replaceChildren();
  form.onsubmit = async event => {
    if (event.submitter?.value === 'save') return;
    event.preventDefault();
    const data = new FormData(form);
    data.set('action', 'preview');
    preview.textContent = 'Проверка файла…';
    form.inert = true;
    try {
      const response = await fetch(form.getAttribute('action'), {method: 'POST', body: data});
      if (response.ok) preview.innerHTML = await response.text();
      else preview.textContent = [413, 422].includes(response.status) ? await response.text() : 'Не удалось проверить файл. Обновите страницу.';
    } catch {
      preview.textContent = 'Нет связи с приложением.';
    } finally {
      form.inert = false;
    }
  };
}

function escapeHtml(text) {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
}

function shown(value, metric) {
  if (value === null) return 'Нет данных';
  return String(Number(value)).replace('.', ',') + (metric === 'threat_change' ? ' %' : '');
}

if ($('chart-data')) {
  const facts = JSON.parse($('chart-data').textContent);
  const metric = $('chart-metric');
  if (facts.some(f => f.display_value !== null)) {
    const years = facts.map(f => f.year);
    Plotly.newPlot('element-chart', [{
      type: 'scatter', mode: 'lines+markers', x: years,
      y: facts.map(f => f.display_value === null ? null : Number(f.display_value)),
      text: facts.map(f => shown(f.display_value, metric.value)),
      hovertemplate: '%{x}: %{text}<extra></extra>', line: {color: '#3b5ea4'},
    }], {
      title: {text: escapeHtml($('chart-item').selectedOptions[0].textContent.slice(0, 55)), font: {size: 15}},
      height: 330, margin: {t: 54, b: 55, l: 90, r: 30},
      xaxis: {tickvals: years, tickformat: 'd', title: {text: 'Год'}},
      yaxis: {title: {text: metric.selectedOptions[0].textContent}},
    }, {responsive: true, displayModeBar: false});
    $('chart-png').hidden = false;
    $('chart-png').onclick = () => Plotly.downloadImage('element-chart', {
      format: 'png', filename: 'Динамика показателя', width: 1200, height: 480,
    });
  } else $('element-chart').textContent = 'Для выбранного элемента и показателя нет наблюдений.';
}

// Медиана соответствует светлой точке шкалы. Серый слой показывает пропуски.
function colors(low, mid, high) {
  if (low === high) return [[0, '#faf8ef'], [1, '#faf8ef']];
  if (mid === low) return [[0, '#faf8ef'], [1, '#70ad90']];
  if (mid === high) return [[0, '#d97870'], [1, '#faf8ef']];
  return [[0, '#d97870'], [(mid - low) / (high - low), '#faf8ef'], [1, '#70ad90']];
}

async function drawHeatmap(data) {
  const x = data.stages.map((_, i) => i);
  const titles = data.stages.map(name => escapeHtml(name.length > 35 ? name.slice(0, 34) + '…' : name)
    .replace(/^(.{1,17}) /, '$1<br>'));
  const [low, mid, high] = data.scale.length ? data.scale.map(Number) : [0, .5, 1];
  const annotations = [];
  const text = data.cells.map((row, i) => row.map((cell, j) => {
    if (!cell) return '';
    const value = shown(cell.value, data.metric);
    const label = cell.name.length > 21 ? cell.name.slice(0, 20) + '…' : cell.name;
    annotations.push({x: x[j], y: i, text: escapeHtml(label) + '<br><b>' + value + '</b>', showarrow: false});
    return escapeHtml(cell.name) + '<br>' + value + '<br>' + escapeHtml(data.file);
  }));
  const base = {
    type: 'heatmap', x, y: data.cells.map((_, i) => i), text, hoverongaps: false, showscale: false, xgap: 3, ygap: 3,
    hovertemplate: '%{text}<extra></extra>',
  };
  const blank = data.cells.map(row => row.map(c => c ? 0 : null));
  const values = data.cells.map(row => row.map(c => c?.value != null ? Number(c.value) : null));
  const height = Math.max(350, 150 + values.length * 65);
  const plot = $('heatmap-chart');
  plot.style.minWidth = Math.max(650, 185 * x.length) + 'px';
  await Plotly.newPlot(plot, [
    {...base, z: blank, colorscale: [[0, '#e5e7eb'], [1, '#e5e7eb']]},
    {...base, z: values, colorscale: colors(low, mid, high),
     zmin: low === high ? low - 1 : low, zmax: low === high ? high + 1 : high},
  ], {
    title: {text: escapeHtml($('map-title').textContent.trim()), font: {size: 15}, y: 0.97},
    height, annotations, margin: {t: 125, b: 15, l: 12, r: 12}, font: {family: 'Arial', size: 13},
    xaxis: {side: 'top', tickmode: 'array', tickvals: x, ticktext: titles, fixedrange: true, automargin: true},
    yaxis: {autorange: 'reversed', showticklabels: false, fixedrange: true},
  }, {responsive: true, displayModeBar: false});
  $('export-png').disabled = false;
  $('export-png').onclick = () => Plotly.downloadImage(plot, {
    format: 'png', filename: 'Тепловая карта — ' + $('map-title').textContent.trim(), width: Math.max(1200, 190 * x.length), height,
  });
}

if ($('map-data')) drawHeatmap(JSON.parse($('map-data').textContent));
