// While dragging, transform one unedited preview. Only Apply resamples the
// full-resolution linear source. Positive angles are clockwise in both views.
(() => {
  const box = $('levelDialog'), area = $('levelArea'), img = $('levelPhoto'), crop = $('levelCrop');
  const field = $('levelInput'), slider = $('levelSlider'), line = $('levelLine');
  const clamp = (v,a,b) => Math.min(b, Math.max(a,v));
  let angle, zoom, panX, panY, drag, tool, session, url, space = false;
  let width, height;
  function layout() {
    if (crop.hidden || !box.open) return;
    const aw = area.clientWidth, ah = area.clientHeight;
    const scale = Math.min((aw-16)/width,(ah-16)/height) * zoom;
    const w = width*scale, h = height*scale;
    const mx = Math.max(0,(w-aw)/2), my = Math.max(0,(h-ah)/2);
    panX = clamp(panX,-mx,mx);
    panY = clamp(panY,-my,my);
    const a = Math.abs(angle)*Math.PI/180;
    const fill = Math.cos(a)+Math.max(width/height,height/width)*Math.sin(a);
    const cw = Math.min(aw,w), ch = Math.min(ah,h);
    crop.style.width = cw+'px';
    crop.style.height = ch+'px';
    img.style.width = w*fill+'px';
    img.style.height = h*fill+'px';
    img.style.transform = 'translate(-50%,-50%) translate('+panX+'px,'+panY+'px) rotate('+angle+'deg)';
    const dims = Math.max(1,Math.floor(width/fill))+' × '+Math.max(1,Math.floor(height/fill));
    $('levelApply').title = 'Trim edges to '+dims+' px at full resolution';
  }
  function change(v, typing=false) {
    if (!Number.isFinite(v)) return;
    angle = Math.round(clamp(v,-15,15)*100)/100;
    if (!typing) field.value = angle.toFixed(2);
    slider.value = angle;
    const stop = 50 + angle*100/30;
    slider.style.setProperty('--start',Math.min(stop,50)+'%');
    slider.style.setProperty('--end',Math.max(stop,50)+'%');
    layout();
  }
  function setTool(next) {
    tool = next;
    area.dataset.tool = space ? 'pan' : tool;
    for (const b of $('levelTools').children) b.setAttribute('aria-pressed',b.dataset.tool===tool);
    $('levelHint').textContent = {
      rotate:'Drag left or right to rotate. Hold Shift for fine control or Space to pan. Edges trim automatically.',
      pan:'Drag to move around a magnified preview. Scroll to zoom.',
      line:'Drag along a tilted horizon to level it. The amber guide stays horizontal.'
    }[tool];
  }
  function magnify(next, px=0, py=0) {
    const ratio = next/zoom;
    panX = px-(px-panX)*ratio;
    panY = py-(py-panY)*ratio;
    zoom = next;
    for (const b of $('levelZoom').children) b.setAttribute('aria-pressed',Number(b.dataset.zoom)===zoom);
    layout();
  }
  function finish(apply) {
    session?.abort();
    session = drag = null;
    img.removeAttribute('src');
    if (url) URL.revokeObjectURL(url);
    url = null;
    box.close();
    if (apply && angle !== edit.angle) {
      edit.angle = angle;
      $('straightenLabel').textContent = angle ? angle.toFixed(2)+'°' : 'Straighten';
      $('resolution').textContent = '…';
      setView(overview,false);
    }
  }
  async function start() {
    if (box.open || busy || frame.hidden || !photo) return;
    cancelPicker();
    const controller = session = new AbortController();
    zoom = 1;
    space = false;
    panX = panY = 0;
    crop.hidden = line.hidden = $('levelApply').disabled = true;
    $('levelState').textContent = 'Preparing alignment preview…';
    $('levelState').hidden = false;
    setTool('rotate');
    change(edit.angle);
    magnify(1);
    box.showModal();
    area.focus();
    try {
      const res = await request('browse-inspect',{id:photo,width:3200,height:3200},null,controller.signal);
      const blob = await res.blob();
      if (controller !== session) return;
      [width,height] = res.headers.get('X-Size').split(' x ').map(Number);
      img.src = url = URL.createObjectURL(blob);
      await img.decode();
      if (controller !== session) return;
      $('levelState').hidden = true;
      crop.hidden = $('levelApply').disabled = false;
      layout();
    } catch (err) {
      if (controller === session) $('levelState').textContent = err.message;
    }
  }
  for (const b of $('levelTools').children) b.onclick = () => setTool(b.dataset.tool);
  for (const b of $('levelZoom').children) b.onclick = () => magnify(Number(b.dataset.zoom));
  $('levelGrid').onchange = e => $('levelGuides').classList.toggle('grid',e.target.checked);
  $('levelMinus').onclick = () => change(angle-.01);
  $('levelPlus').onclick = () => change(angle+.01);
  $('levelReset').onclick = () => { change(0); magnify(1); };
  $('levelCancel').onclick = () => finish(false);
  $('levelApply').onclick = () => finish(true);
  $('straighten').onclick = start;
  slider.oninput = () => change(slider.valueAsNumber);
  field.oninput = () => change(field.valueAsNumber,true);
  field.onblur = () => change(angle);
  area.onwheel = e => {
    e.preventDefault();
    const rect = area.getBoundingClientRect();
    magnify(clamp(zoom*(e.deltaY > 0 ? .5 : 2),1,8),e.clientX-rect.left-rect.width/2,e.clientY-rect.top-rect.height/2);
  };
  area.onpointerdown = e => {
    if (crop.hidden || e.button>1) return;
    area.focus();
    area.setPointerCapture(e.pointerId);
    const mode = e.button===1 || space ? 'pan' : tool;
    drag = {mode,x:e.clientX,y:e.clientY,angle,panX,panY};
    if (mode==='line') {
      const rect = area.getBoundingClientRect();
      line.style.left = (drag.x-rect.left)+'px';
      line.style.top = (drag.y-rect.top)+'px';
      line.style.width = '0px';
      line.hidden = false;
    }
  };
  area.onpointermove = e => {
    if (!drag) return;
    const dx = e.clientX-drag.x, dy = e.clientY-drag.y;
    if (drag.mode==='pan') {
      panX = drag.panX+dx; panY = drag.panY+dy;
      layout();
    } else if (drag.mode==='line') {
      line.style.width = Math.hypot(dx,dy)+'px';
      line.style.transform = 'rotate('+Math.atan2(dy,dx)+'rad)';
    } else {
      drag.angle = clamp(drag.angle + dx/(e.shiftKey ? 1000 : 100),-15,15);
      drag.x = e.clientX;
      change(drag.angle);
    }
  };
  area.onpointercancel = () => { drag = null; line.hidden = true; };
  area.onpointerup = e => {
    if (drag?.mode==='line') {
      const dx = e.clientX-drag.x, dy = e.clientY-drag.y;
      if (Math.abs(dx) >= 10) change(angle-Math.atan(dy/dx)*180/Math.PI);
    }
    area.onpointercancel();
  };
  new ResizeObserver(layout).observe(area);
  box.oncancel = e => { e.preventDefault(); finish(false); };
  box.onkeydown = e => {
    e.stopPropagation();
    if (e.key==='Enter' && !e.target.matches('button')) {
      e.preventDefault();
      if (!$('levelApply').disabled) finish(true);
      return;
    }
    if (e.target === field || e.target === slider || e.target === $('levelGrid')) return;
    if (e.key===' ') { e.preventDefault(); space=true; area.dataset.tool='pan'; }
    if (e.key==='ArrowLeft' || e.key==='ArrowRight') {
      e.preventDefault();
      change(angle+(e.key==='ArrowRight' ? 1 : -1)*(e.shiftKey ? .1 : .01));
    }
    if (e.key.toLowerCase()==='g' && !e.repeat) $('levelGrid').click();
  };
  box.onkeyup = e => { if (e.key===' ') { space=false; area.dataset.tool=tool; } };
  document.addEventListener('keydown', e => {
    if (!e.repeat && !e.metaKey && !e.ctrlKey && !e.altKey && !e.target.matches('input,select')
        && e.key.toLowerCase()==='r' && !document.querySelector('dialog[open]')) start();
  });
})();
