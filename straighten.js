// Crop coordinates describe fractions of the full, straightened image. The
// alignment preview is a single transform of the source, just like the export.
const {remapCropPoints,cropPixels} = (() => {
  const box = $('levelDialog'), area = $('levelArea'), img = $('levelPhoto'), canvas = $('levelCrop');
  const field = $('levelInput'), slider = $('levelSlider'), line = $('levelLine');
  const clamp = (v,a,b) => Math.min(b, Math.max(a,v));
  const ratioNames = ['free','original','1:1','3:4','4:3','4:5','5:4','2:3','3:2','9:16','16:9'];
  $('levelTop').insertAdjacentHTML('afterend', `
    <div class="row" id="levelFraming">
      <label class="row">Ratio <select id="levelRatio" disabled></select></label>
      <button id="levelSwap" title="Swap portrait and landscape (X)" disabled>
        <svg viewBox="0 0 24 24"><path d="M3 8h18l-5-5M21 16H3l5 5"/></svg>Swap
      </button>
      <button id="levelClear" class="plain" title="Keep the rotation and restore the full frame">Clear crop</button>
      <output class="mono" id="levelReadout" aria-label="Native crop size"></output>
    </div>`);
  const ratios = $('levelRatio'), swap = $('levelSwap'), readout = $('levelReadout');
  for (const value of ratioNames) {
    const label = {free:'Free', original:'Original', '1:1':'1:1 · Square'}[value];
    ratios.add(new Option(label || value, value));
  }
  const selection = document.createElement('div');
  selection.id = 'levelSelection';
  selection.hidden = true;
  canvas.after(selection);
  selection.append($('levelGuides'));
  for (const edge of ['nw','n','ne','e','se','s','sw','w']) {
    const handle = document.createElement('span');
    handle.dataset.edge = edge;
    selection.append(handle);
  }

  // Match straighten.crop_box, including the inward rounding for locked ratios.
  function pixelBox([width,height], angle, crop) {
    const a = Math.abs(angle)*Math.PI/180;
    const fill = Math.cos(a)+Math.max(width/height,height/width)*Math.sin(a);
    const sw = Math.max(1,Math.floor(width/fill)), sh = Math.max(1,Math.floor(height/fill));
    if (!crop) return {x:0,y:0,w:sw,h:sh,sw,sh};
    let w = clamp(Math.round(crop.w*sw),1,sw), h = clamp(Math.round(crop.h*sh),1,sh);
    if (crop.ratio==='original') {
      [w,h] = [clamp(Math.round(h*sw/sh),1,w),clamp(Math.round(w*sh/sw),1,h)];
    } else if (crop.ratio!=='free') {
      const [p,q] = crop.ratio.split(':').map(Number);
      const step = Math.min(Math.floor(w/p),Math.floor(h/q));
      w = p*step; h = q*step;
    }
    const x = clamp(Math.round((crop.x+crop.w/2)*sw-w/2),0,sw-w);
    const y = clamp(Math.round((crop.y+crop.h/2)*sh-h/2),0,sh-h);
    return {x,y,w,h,sw,sh};
  }

  // Reproject existing local adjustments when the framing changes, including
  // when only a copied crop is pasted onto an already-edited photo.
  function remap(target, nextAngle, nextCrop, id) {
    const warnings = [];
    if (!target.masks.length && !target.brush?.length && !target.studio?.amount && target.ir_x==null) return warnings;
    const size = originalDimensions.get(id);
    const bounds = (angle,crop) => size ? pixelBox(size,angle,crop) :
      {sw:1,sh:1,x:0,y:0,w:1,h:1,...crop};
    const old = bounds(target.angle,target.crop), next = bounds(nextAngle,nextCrop);
    const a = (nextAngle-target.angle)*Math.PI/180;
    const c = Math.cos(a), s = Math.sin(a);
    function project(px,py) {
      const u = old.x+px*old.w-old.sw/2, v = old.y+py*old.h-old.sh/2;
      const x = (c*u-s*v+next.sw/2-next.x)/next.w;
      const y = (s*u+c*v+next.sh/2-next.y)/next.h;
      return [x,y];
    }
    if (target.ir_x!=null) {
      const dest = project(target.ir_x,target.ir_y);
      const inside = dest.every(v=>v>=0 && v<=1);
      if (!inside) warnings.push('IR sample cropped out. Using automatic balance.');
      [target.ir_x,target.ir_y] = inside ? dest : [null,null];
    }
    // Preserve the original subject even when a handle leaves the frame.
    // Only apply the aspect ratio change after rotating in pixel space.
    for (const layer of target.brush || []) {
      for (const stroke of layer.strokes) {
        stroke.points = stroke.points.map(([px,py])=>project(px,py));
        stroke.r *= Math.min(old.w,old.h) / Math.min(next.w,next.h);
      }
    }
    const shapes = target.studio?.amount ? [...target.masks,target.studio] : target.masks;
    for (const m of shapes) {
      if (m.type==='linear') {
        [m.x1,m.y1] = project(m.x1,m.y1);
        [m.x2,m.y2] = project(m.x2,m.y2);
      } else {
        [m.x,m.y] = project(m.x,m.y);
        m.rx *= old.w/next.w;
        m.ry *= old.h/next.h;
        m.angle = (m.angle+nextAngle-target.angle+540)%360-180;
      }
    }
    return warnings;
  }

  let angle, zoom, panX, panY, drag, tool, session, url, space = false;
  let source, crop, pixels, scale;
  function layout() {
    if (canvas.hidden || !box.open) return;
    const aw = area.clientWidth, ah = area.clientHeight;
    const {sw,sh,x,y,w,h} = pixels = pixelBox(source,angle,crop);
    scale = Math.max(.0001,Math.min((aw-36)/sw,(ah-36)/sh)*zoom);
    const mx = Math.max(0,(sw*scale-aw)/2), my = Math.max(0,(sh*scale-ah)/2);
    panX = clamp(panX,-mx,mx);
    panY = clamp(panY,-my,my);
    const left = (aw-sw*scale)/2+panX, top = (ah-sh*scale)/2+panY;
    Object.assign(canvas.style,{left:left+'px',top:top+'px',width:sw*scale+'px',height:sh*scale+'px'});
    img.style.width = source[0]*scale+'px';
    img.style.height = source[1]*scale+'px';
    img.style.transform = 'translate(-50%,-50%) rotate('+angle+'deg)';
    const sx = left+x*scale, sy = top+y*scale;
    Object.assign(selection.style,{left:sx+'px',top:sy+'px',width:w*scale+'px',height:h*scale+'px'});
    selection.classList.toggle('full',w===sw && h===sh);
    // Keep the rotation guide centered on the visible portion when zoomed.
    const mid = (start,extent,limit) => (Math.max(start,0)+Math.min(start+extent,limit))/2-start;
    selection.style.setProperty('--mx',mid(sx,w*scale,aw)+'px');
    selection.style.setProperty('--my',mid(sy,h*scale,ah)+'px');
    readout.textContent = w && h ? w+' × '+h+' px · '+(w*h/1e6).toFixed(1)+' MP' : 'Crop too small';
    $('levelApply').title = 'Full resolution · '+readout.textContent;
    $('levelApply').disabled = !w || !h;
    $('levelClear').disabled = !crop;
    ratios.value = crop?.ratio || 'free';
    swap.disabled = ratios.value==='1:1' || (w===h && ratios.value==='free');
  }

  function setBox(x,y,w,h,ratio=ratios.value) {
    const {sw,sh} = pixels;
    w = clamp(w,1,sw); h = clamp(h,1,sh);
    crop = {x:clamp(x,0,sw-w)/sw, y:clamp(y,0,sh-h)/sh, w:w/sw, h:h/sh, ratio};
    if (w===sw && h===sh && ratio==='free') crop = null;
    layout();
  }
  function chooseRatio(next, reverseFree=false) {
    setTool('crop');
    const {sw,sh,x,y,w,h} = pixels;
    if (next==='free' && !reverseFree) return setBox(x,y,w,h,next);
    const aspect = next==='original' ? sw/sh : next==='free' ? h/w :
      Number(next.split(':')[0])/Number(next.split(':')[1]);
    // Keep framing size and center where possible. Ignore fractional rounding
    // losses when switching between full-height/full-width ratios.
    const factor = sw-w<16 || sh-h<16 ? 1 : Math.max(w/sw,h/sh);
    const ch = Math.min(sh,sw/aspect)*factor, cw = ch*aspect;
    setBox(x+(w-cw)/2,y+(h-ch)/2,cw,ch,next);
  }
  function reverseRatio() {
    if (swap.disabled) return;
    const ratio = ratios.value;
    if (ratio.includes(':')) return chooseRatio(ratio.split(':').reverse().join(':'));
    const {sw,sh,w,h} = pixels;
    const inverse = ratioNames.find(r=>{
      if (!r.includes(':')) return false;
      const [p,q] = r.split(':').map(Number);
      return Math.abs(h-w*p/q)<2;
    });
    if (inverse && (w===sw || h===sh)) chooseRatio(inverse);
    else chooseRatio('free',true);
  }
  function clearCrop() { crop = null; layout(); }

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
      crop:'Drag to draw, resize at the edges or drag inside to move. X swaps the ratio. Space pans.',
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
    if (apply && (angle!==edit.angle || crop!==edit.crop)) {
      const warnings = remap(edit,angle,crop,photo);
      edit.angle = angle;
      edit.crop = crop;
      subject.refresh();
      $('straightenLabel').textContent = crop ? 'Cropped' : angle ? angle.toFixed(2)+'°' : 'Crop / level';
      $('resolution').textContent = '…';
      cancelPicker();
      setView(overview,false);
      if (warnings.length) notify(warnings.join(' '));
    }
  }
  async function start(firstTool) {
    if (box.open || busy || frame.hidden || !photo) return;
    cancelPicker();
    const controller = session = new AbortController();
    zoom = 1;
    space = false;
    panX = panY = 0;
    crop = edit.crop;
    readout.textContent = '';
    canvas.hidden = selection.hidden = line.hidden = $('levelApply').disabled = true;
    ratios.disabled = swap.disabled = $('levelClear').disabled = true;
    ratios.value = crop?.ratio || 'free';
    $('levelState').textContent = 'Preparing alignment preview…';
    $('levelState').hidden = false;
    setTool(firstTool);
    change(edit.angle);
    magnify(1);
    box.showModal();
    area.focus();
    try {
      const res = await request('browse-inspect',{id:photo,width:3200,height:3200},null,controller.signal);
      const blob = await res.blob();
      if (controller !== session) return;
      source = res.headers.get('X-Size').split(' x ').map(Number);
      img.src = url = URL.createObjectURL(blob);
      await img.decode();
      if (controller !== session) return;
      $('levelState').hidden = true;
      canvas.hidden = selection.hidden = ratios.disabled = false;
      layout();
    } catch (err) {
      if (controller === session) $('levelState').textContent = err.message;
    }
  }
  for (const b of $('levelTools').children) b.onclick = () => { setTool(b.dataset.tool); area.focus(); };
  for (const b of $('levelZoom').children) b.onclick = () => { magnify(Number(b.dataset.zoom)); area.focus(); };
  ratios.onchange = () => { chooseRatio(ratios.value); area.focus(); };
  swap.onclick = () => { reverseRatio(); area.focus(); };
  $('levelClear').onclick = () => { clearCrop(); area.focus(); };
  $('levelGrid').onchange = e => $('levelGuides').classList.toggle('grid',e.target.checked);
  $('levelMinus').onclick = () => change(angle-.01);
  $('levelPlus').onclick = () => change(angle+.01);
  $('levelReset').onclick = () => { crop = null; change(0); magnify(1); };
  $('levelCancel').onclick = () => finish(false);
  $('levelApply').onclick = () => finish(true);
  $('straighten').onclick = () => start('crop');
  slider.oninput = () => change(slider.valueAsNumber);
  field.oninput = () => change(field.valueAsNumber,true);
  field.onblur = () => change(angle);
  area.onwheel = e => {
    e.preventDefault();
    if (drag) return;
    const rect = area.getBoundingClientRect();
    magnify(clamp(zoom*(e.deltaY > 0 ? .5 : 2),1,8),e.clientX-rect.left-rect.width/2,e.clientY-rect.top-rect.height/2);
  };

  // Resize from the opposite edge or corner. With a lock, an edge drag also
  // adjusts the perpendicular dimension symmetrically about its midpoint.
  function resizeCrop(dx,dy) {
    const {rect,mode,edge,startX,startY} = drag;
    const {sw,sh,x,y,w,h} = rect;
    if (mode==='move') return setBox(x+dx,y+dy,w,h);
    const draw = mode==='draw';
    const sx = draw ? Math.sign(dx)||1 : edge.includes('e') ? 1 : edge.includes('w') ? -1 : 0;
    const sy = draw ? Math.sign(dy)||1 : edge.includes('s') ? 1 : edge.includes('n') ? -1 : 0;
    const ax = draw ? startX : x+w*(1-sx)/2, ay = draw ? startY : y+h*(1-sy)/2;
    const maxW = sx>0 ? sw-ax : sx<0 ? ax : 2*Math.min(ax,sw-ax);
    const maxH = sy>0 ? sh-ay : sy<0 ? ay : 2*Math.min(ay,sh-ay);
    let rw = (draw?0:w)+sx*dx, rh = (draw?0:h)+sy*dy;
    if (ratios.value==='free') {
      rw = clamp(rw,1,maxW); rh = clamp(rh,1,maxH);
    } else {
      const [p,q] = ratios.value==='original' ? [sw,sh] : ratios.value.split(':').map(Number);
      const factor = !sx ? rh/q : !sy ? rw/p : (rw*p+rh*q)/(p*p+q*q);
      const step = clamp(factor,ratios.value==='original' ? 1/Math.min(p,q) : 1,
                         Math.min(maxW/p,maxH/q));
      rw = step*p; rh = step*q;
      if (ratios.value!=='original') {
        if (step<1) return;
        rw = Math.floor(step)*p; rh = Math.floor(step)*q;
      }
    }
    setBox(ax-rw*(1-sx)/2,ay-rh*(1-sy)/2,rw,rh);
  }
  area.onpointerdown = e => {
    if (canvas.hidden || e.button>1 || drag) return;
    area.focus();
    area.setPointerCapture(e.pointerId);
    let mode = e.button===1 || space ? 'pan' : tool;
    if (mode==='crop') {
      const rect = canvas.getBoundingClientRect();
      const edge = e.target.dataset.edge;
      const full = pixels.w===pixels.sw && pixels.h===pixels.sh;
      mode = edge ? 'resize' : full || e.altKey || !selection.contains(e.target) ? 'draw' : 'move';
      drag = {mode,x:e.clientX,y:e.clientY,edge,rect:pixels,scale,
              startX:clamp((e.clientX-rect.left)/scale,0,pixels.sw),
              startY:clamp((e.clientY-rect.top)/scale,0,pixels.sh)};
      return;
    }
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
    if (drag.scale) {
      if (drag.mode!=='draw' || Math.hypot(dx,dy)>3) resizeCrop(dx/drag.scale,dy/drag.scale);
    } else if (drag.mode==='pan') {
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
    if (e.target===ratios || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key==='Enter' && !e.target.matches('button')) {
      e.preventDefault();
      if (!$('levelApply').disabled) finish(true);
      return;
    }
    if (e.target===field || e.target===slider || e.target===$('levelGrid')) return;
    if (e.key===' ' && !e.target.matches('button')) {
      e.preventDefault(); space=true; area.dataset.tool='pan';
    }
    if (tool==='crop' && !canvas.hidden && e.key.startsWith('Arrow')) {
      e.preventDefault();
      const step = e.shiftKey ? 10 : 1;
      const {x,y,w,h} = pixels;
      const dx = (e.key==='ArrowRight')-(e.key==='ArrowLeft');
      const dy = (e.key==='ArrowDown')-(e.key==='ArrowUp');
      setBox(x+dx*step,y+dy*step,w,h);
    } else if (e.key==='ArrowLeft' || e.key==='ArrowRight') {
      e.preventDefault();
      change(angle+(e.key==='ArrowRight' ? 1 : -1)*(e.shiftKey ? .1 : .01));
    }
    if (e.repeat) return;
    const key = e.key.toLowerCase();
    if (key==='g') $('levelGrid').click();
    if (key==='x') reverseRatio();
    if (key==='c') setTool('crop');
    if (key==='r') setTool('rotate');
  };
  box.onkeyup = e => { if (e.key===' ') { space=false; area.dataset.tool=tool; } };
  document.addEventListener('keydown', e => {
    if (e.repeat || e.metaKey || e.ctrlKey || e.altKey || e.target.matches('input,select')
        || document.querySelector('dialog[open]')) return;
    const key = e.key.toLowerCase();
    if (key==='c' || key==='r') start(key==='c' ? 'crop' : 'rotate');
  });
  return {remapCropPoints:remap,cropPixels:pixelBox};
})();
