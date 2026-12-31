// Local light stays with the edited photo. The selected mask, guides and
// diagnostic previews belong only to the editor and never to the recipe.
const subject = (() => {
  const panel = $('subjectPanel'), overlay = $('subjectOverlay');
  panel.innerHTML = `
    <div class="row spread" id="maskHead">
      <strong>Masks</strong><span class="muted mono" id="maskCount"></span>
      <button id="subjectDone" title="Return to Light (Esc)">Done</button>
    </div>
    <div id="maskAdd" class="row">
      <button id="maskRadial" title="Add a radial mask">
        <svg viewBox="0 0 24 24"><ellipse cx="12" cy="12" rx="10" ry="7" transform="rotate(-30 12 12)"/><circle cx="12" cy="12" r="2"/></svg>
        + Radial</button>
      <button id="maskLinear" title="Add a linear gradient">
        <svg viewBox="0 0 24 24"><path d="M3 5h18M3 19h18M12 5v14M3 12h18" /><circle cx="12" cy="12" r="2"/></svg>
        + Linear</button>
    </div>
    <p id="maskEmpty" class="muted">Add a radial mask to isolate a subject or a linear gradient to adjust a sky. You can combine up to eight masks.</p>
    <div id="maskEditor" hidden>
      <div class="row" id="maskSelection">
        <input type="checkbox" id="subjectEnabled" aria-label="Enable selected mask" title="Enable selected mask">
        <select id="maskList" aria-label="Selected mask"></select>
        <button id="maskDuplicate" aria-label="Duplicate mask" title="Duplicate mask">
          <svg viewBox="0 0 24 24"><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M5 16H3V3h13v2"/></svg></button>
        <button id="maskDelete" aria-label="Delete mask" title="Delete mask">
          <svg viewBox="0 0 24 24"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7"/></svg></button>
      </div>
      <fieldset id="maskFields">
        <div class="row spread" id="maskProofs">
          <label class="row" title="Show guides (H)"><input type="checkbox" id="subjectGuide" checked>Guides</label>
          <button id="showMask" aria-pressed="false" title="Show the selected mask overlay (O)">Show mask</button>
          <button id="maskDiff" aria-pressed="false" title="Show this mask’s contribution at 6×">6× diff</button>
        </div>
        <p class="muted" id="subjectHelp"></p>
        <div class="row spread" id="maskActions">
          <label class="row" title="Reverse the area selected by the shape"><input id="maskInvert" type="checkbox">Invert</label>
          <button class="plain" id="maskCenter" title="Return the shape to the center of this crop">Recenter</button>
          <button class="plain" id="subjectReset" title="Clear adjustments and luminance limits while keeping placement">Reset edits</button>
        </div>
        <div id="subjectSliders"></div>
        <details id="maskTone"><summary>Tone and color</summary><div id="maskToneSliders"></div></details>
        <details id="maskLuma"><summary>Luminance range<span class="mono" id="maskLumaState"></span></summary>
          <div id="maskLumaSliders"></div>
          <p class="muted">Limit both exposures to a brightness range. Use Show mask to check the selection.</p>
        </details>
      </fieldset>
    </div>`;
  overlay.tabIndex = 0;
  overlay.setAttribute('role','group');
  overlay.setAttribute('aria-label','Move mask with arrow keys. Shift and arrows resize. Use brackets to rotate.');
  overlay.innerHTML = `
    <div id="subjectOval" data-handle="move">
      <div id="subjectFeather"></div>
      <i data-handle="left"></i><i data-handle="top"></i>
      <i data-handle="right"></i><i data-handle="bottom"></i>
      <i data-handle="center" title="Move mask"></i>
    </div>
    <div id="maskLine" data-handle="move">
      <div id="maskTransition"></div>
      <i data-handle="start" title="Drag to move the start"></i>
      <i data-handle="end" title="Drag to move the end"></i>
      <i data-handle="mid" title="Move gradient"></i>
    </div>
    <div id="maskPins"></div>
    <i data-handle="rotate" id="maskRotate" title="Drag to rotate. Hold Shift for 15° steps.">
      <svg viewBox="0 0 24 24"><path d="M20 10a8 8 0 1 0 0 5M20 4v6h-6"/></svg>
    </i>`;

  const list = $('maskList'), enabled = $('subjectEnabled'), guide = $('subjectGuide');
  const oval = $('subjectOval'), line = $('maskLine'), rotate = $('maskRotate');
  const sliders = [], pins = [];
  const limit = 8;
  const clamp = (value,min,max) => Math.min(max,Math.max(min,value));
  const degrees = 180 / Math.PI;
  const angle = value => Math.round((value>180 ? value-360 : value<-180 ? value+360 : value)*10)/10;
  const controls = {ev:0,outside:0,contrast:0,highlights:0,shadows:0,warmth:0,tint:0,saturation:0,
                    clarity:0,low:0,high:100,softness:10};
  const shape = type => type==='linear' ? {x1:.5,y1:.25,x2:.5,y2:.75} : {x:.5,y:.5,rx:.25,ry:.35,angle:0};
  const center = m => m.type==='radial' ? [m.x,m.y] : [(m.x1+m.x2)/2,(m.y1+m.y2)/2];
  const active = () => edit.masks[index];
  let index = 0, proof = '', gesture = null, lastAspect = null;
  for (let i=0; i<limit; i++) {
    const pin = document.createElement('i');
    pin.dataset.pin = i;
    pin.title = 'Select mask '+(i+1);
    pin.textContent = i+1;
    $('maskPins').append(pin);
    pins.push(pin);
  }

  // Work in photo pixels so that rotation and perpendiculars remain correct
  // even on narrow portrait crops. The geometry excludes export borders.
  function dimensions() {
    const [w,h] = output;
    return w && h ? [w,h] : [1,1];
  }
  function getAngle(m) {
    if (m.type==='radial') return m.angle;
    const [w,h] = dimensions();
    return angle(Math.atan2((m.x1-m.x2)*w,(m.y2-m.y1)*h)*degrees);
  }
  function setAngle(m,value) {
    if (m.type==='radial') { m.angle = value; return; }
    const [w,h] = dimensions(), [cx,cy] = center(m);
    const r = Math.hypot((m.x1-m.x2)*w,(m.y1-m.y2)*h)/2;
    const dx = -Math.sin(value/degrees)*r/w, dy = Math.cos(value/degrees)*r/h;
    Object.assign(m,{x1:cx-dx,y1:cy-dy,x2:cx+dx,y2:cy+dy});
  }
  function showGuide(m) {
    const rect = contentRect(), stage = $('stage').getBoundingClientRect();
    const {width:w,height:h} = rect;
    Object.assign(overlay.style,{left:rect.left-stage.left+'px',top:rect.top-stage.top+'px',
      width:w+'px', height:h+'px'});
    const radial = m.type==='radial', [cx,cy] = center(m);
    const x = cx*w, y = cy*h;
    line.hidden = radial;
    oval.hidden = rotate.hidden = !radial;
    if (radial) {
      const rx = m.rx*w, ry = m.ry*h;
      Object.assign(oval.style,{left:x+'px',top:y+'px',width:2*rx+'px',height:2*ry+'px',
        transform:'translate(-50%,-50%) rotate('+m.angle+'deg)'});
      $('subjectFeather').style.inset = m.feather/2+'%';
      $('subjectFeather').hidden = !m.feather || m.feather===100;
      // Prefer a handle above the ellipse, using another axis when cropped.
      const c = Math.cos(m.angle/degrees), s = Math.sin(m.angle/degrees);
      const cursors = ['ew-resize','nwse-resize','ns-resize','nesw-resize'];
      const axis = Math.round(m.angle/45)+4;
      for (const handle of oval.querySelectorAll('i:not([data-handle=center])')) {
        const vertical = ['top','bottom'].includes(handle.dataset.handle);
        handle.style.cursor = cursors[(axis+(vertical ? 2 : 0))%4];
      }
      const candidates = [[0,-ry-26],[rx+26,0],[0,ry+26],[-rx-26,0]];
      const [left,top] = candidates.map(([u,v])=>[x+c*u-s*v,y+s*u+c*v])
        .find(([a,b])=>a>12 && a<w-12 && b>12 && b<h-12) || [w-17,17];
      Object.assign(rotate.style,{left:left+'px',top:top+'px'});
    } else {
      const dx = (m.x2-m.x1)*w, dy = (m.y2-m.y1)*h;
      Object.assign(line.style,{left:x+'px',top:y+'px',width:Math.hypot(dx,dy)+'px',
        transform:'translate(-50%,-50%) rotate('+Math.atan2(dy,dx)+'rad)'});
      line.classList.toggle('inverted',m.invert);
      $('maskTransition').style.width = m.feather+'%';
      $('maskTransition').hidden = m.feather===100;
    }
    pins.forEach((pin,i)=>{
      const other = edit.masks[i];
      pin.hidden = !other?.enabled || i===index;
      if (!pin.hidden) {
        const [px,py] = center(other);
        // A duplicate starts exactly over the active mask. Keep its handle reachable.
        pin.hidden = Math.hypot(px*w-x,py*h-y)<21;
        pin.style.left = px*w+'px';
        pin.style.top = py*h+'px';
      }
    });
  }
  function sync() {
    const count = edit.masks.length;
    $('subjectOpen').classList.toggle('active',edit.masks.some(m=>m.enabled));
    $('subjectState').textContent = count ? count+' added' : 'Radial · Linear';
    const m = active();
    overlay.hidden = panel.hidden || !m?.enabled || !guide.checked || frame.hidden || !frame.naturalWidth ||
      view==='detail' || frame.classList.contains('detail') || before;
    if (!overlay.hidden) showGuide(m);
    if (panel.hidden || !m) return;
    // Crop and size changes update the output dimensions after the renderer
    // responds. A linear gradient's angle depends on that new aspect ratio.
    const aspect = output[0]/output[1];
    if (aspect!==lastAspect) {
      lastAspect = aspect;
      if (m.type==='linear') refreshAngle();
    }
    $('subjectHelp').textContent = view==='detail' ? 'Choose Fit or Fast to edit the shape.' :
      before ? 'Leave Before to see the mask.' : !guide.checked ? 'Press H to show the handles.' :
      m.type==='radial' ? 'Drag to move or resize. Use the curved arrow to rotate. Drag outside to redraw.' :
      'Drag from full effect to none. Move the center to reposition the gradient.';
    $('maskLumaState').textContent = m.low+'–'+m.high+'%';
    $('maskTone').classList.toggle('edited',['contrast','highlights','shadows','warmth','tint','saturation','clarity'].some(k=>m[k]));
  }
  function refresh() {
    gesture = null;
    const count = edit.masks.length;
    index = clamp(index,0,Math.max(0,count-1));
    const m = active();
    if (!m?.enabled) proof = '';
    $('maskCount').textContent = count+' / '+limit;
    $('maskRadial').disabled = $('maskLinear').disabled = $('maskDuplicate').disabled = count>=limit;
    $('maskEmpty').hidden = !!count;
    $('maskEditor').hidden = !count;
    list.replaceChildren(...edit.masks.map((item,i)=>new Option(
      (i+1)+' · '+(item.type==='radial' ? 'Radial' : 'Linear')+(item.enabled ? '' : ' · Off'),i)));
    list.selectedIndex = index;
    enabled.checked = !!m?.enabled;
    $('maskFields').disabled = !m?.enabled;
    $('maskInvert').checked = !!m?.invert;
    pressed('showMask',proof==='mask');
    pressed('maskDiff',proof==='difference');
    sliders.forEach(update=>update());
    sync();
  }
  function renderMask(delay=0) {
    if (before) setView(view,false);
    else schedule(delay);
  }
  function change() {
    refresh();
    renderMask();
  }
  function endProof() {
    gesture = null;
    if (proof) {
      proof = '';
      pressed('showMask',false);
      pressed('maskDiff',false);
      schedule(0);
    }
    sync();
  }
  function close() {
    panel.hidden = true;
    $('generalLight').hidden = false;
    endProof();
  }
  function preview(settings) {
    if (panel.hidden || settings.before || !active()?.enabled) return;
    if (proof==='mask') settings.show_mask = index;
    if (proof==='difference') {
      settings.difference = 'mask';
      settings.diff_mask = index;
    }
  }
  function reveal() {
    if (matchMedia('(min-width:801px)').matches)
      panel.scrollIntoView({block:'nearest'});
  }
  for (const group of panel.querySelectorAll('details')) {
    group.ontoggle = () => {
      if (group.open && matchMedia('(min-width:801px)').matches) group.scrollIntoView({block:'nearest'});
    };
  }
  $('subjectOpen').onclick = () => {
    panel.hidden = false;
    $('generalLight').hidden = true;
    guide.checked = true;
    if (before || view==='detail') setView(overview,false);
    refresh();
    reveal();
  };
  function addMask(type,copy=false) {
    if (edit.masks.length>=limit) return;
    const m = copy ? {...active(),enabled:true} : {
      type, enabled:true, invert:false, ...shape(type), ...controls,
      ...(type==='radial' ? {ev:.3,outside:-.25,feather:65} : {ev:-.35,feather:100})
    };
    index = edit.masks.push(m)-1;
    guide.checked = true;
    if (view==='detail') setView(overview,false);
    change();
    reveal();
  }
  $('maskRadial').onclick = () => addMask('radial');
  $('maskLinear').onclick = () => addMask('linear');
  $('maskDuplicate').onclick = () => addMask(active().type,true);
  $('maskDelete').onclick = () => { edit.masks.splice(index,1); change(); };
  function select(i) {
    const redraw = Boolean(proof);
    index = i;
    refresh();
    if (redraw) renderMask();
  }
  list.onchange = () => select(list.selectedIndex);
  enabled.onchange = () => { active().enabled = enabled.checked; change(); };
  $('maskInvert').onchange = () => { active().invert = $('maskInvert').checked; change(); };
  $('subjectDone').onclick = close;
  guide.onchange = sync;
  $('maskCenter').onclick = () => {
    const m = active(), [cx,cy] = center(m);
    if (m.type==='radial') {
      // Keep the ellipse's proportions when fitting an off-frame mask.
      const [w,h] = dimensions();
      const c = Math.cos(m.angle/degrees), s = Math.sin(m.angle/degrees);
      const scale = Math.max(1,Math.hypot(m.rx*c,m.ry*s*h/w)/.45,Math.hypot(m.rx*s*w/h,m.ry*c)/.45);
      Object.assign(m,{x:.5,y:.5,rx:m.rx/scale,ry:m.ry/scale});
    } else {
      const scale = Math.max(1,Math.abs(m.x2-m.x1)/.9,Math.abs(m.y2-m.y1)/.9);
      for (const key of ['x1','x2']) m[key] = .5+(m[key]-cx)/scale;
      for (const key of ['y1','y2']) m[key] = .5+(m[key]-cy)/scale;
    }
    guide.checked = true;
    if (view==='detail') setView(overview,false);
    change();
  };
  $('subjectReset').onclick = () => { Object.assign(active(),controls); change(); };
  $('showMask').onclick = () => { proof = proof==='mask' ? '' : 'mask'; change(); };
  $('maskDiff').onclick = () => { proof = proof==='difference' ? '' : 'difference'; change(); };

  function adjust(parent,key,name,lo,hi,step,unit,digits,help) {
    const initial = controls[key] ?? 0;
    const update = slider($(parent),'mask'+key[0].toUpperCase()+key.slice(1),name,
      lo,hi,step,initial,unit,digits,help,{
        get:()=>!active() ? initial : key==='angle' ? getAngle(active()) : active()[key],
        set:value=>{
          const m = active();
          if (key==='angle') setAngle(m,value);
          else if (key==='low') m.low = Math.min(value,m.high);
          else if (key==='high') m.high = Math.max(value,m.low);
          else m[key] = value;
          sync();
          renderMask(100);
        },
        reset:()=>key==='feather' ? active().type==='radial' ? 65 : 100 : initial
      });
    sliders.push(update);
    return update;
  }
  const refreshAngle = adjust('subjectSliders','angle','Angle',-180,180,.1,'°',1,'Clockwise rotation in the image plane');
  adjust('subjectSliders','feather','Feather',0,100,1,'%',0,'Width of the soft transition');
  adjust('subjectSliders','ev','Exposure',-2,2,.05,'EV',2,'Exposure in the selected area');
  adjust('subjectSliders','outside','Outside',-2,2,.05,'EV',2,'Exposure on the opposite side of the mask');
  for (const [key,name,help] of [
    ['contrast','Contrast','Adjust contrast inside the selection'],
    ['shadows','Shadows','Lift or deepen dark tones'],
    ['highlights','Highlights','Adjust bright tones'],
    ['clarity','Clarity','Add or soften local contrast'],
    ['warmth','Warmth','Cool to warm'],
    ['tint','Tint','Green to magenta'],
    ['saturation','Saturation','Reduce or enhance color intensity']
  ]) adjust('maskToneSliders',key,name,-100,100,1,'',0,help);
  adjust('maskLumaSliders','low','Low',0,100,1,'%',0,'Exclude darker tones');
  adjust('maskLumaSliders','high','High',0,100,1,'%',0,'Exclude brighter tones');
  adjust('maskLumaSliders','softness','Softness',0,100,1,'%',0,'Soften the luminance boundaries');

  function move(m,original,dx,dy) {
    if (m.type==='radial') {
      m.x = fractional(original.x+dx);
      m.y = fractional(original.y+dy);
    } else {
      const [cx,cy] = center(original);
      dx = fractional(cx+dx)-cx;
      dy = fractional(cy+dy)-cy;
      m.x1 = original.x1+dx; m.x2 = original.x2+dx;
      m.y1 = original.y1+dy; m.y2 = original.y2+dy;
    }
  }
  function point(e,rect) {
    return [(e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height];
  }
  overlay.onpointerdown = e => {
    if (busy || e.button!==0 || !e.isPrimary || !active()?.enabled) return;
    e.preventDefault();
    overlay.focus({preventScroll:true});
    if (e.target.dataset.pin!==undefined) return select(Number(e.target.dataset.pin));
    const rect = overlay.getBoundingClientRect();
    const [px,py] = point(e,rect);
    const handle = e.target.closest('[data-handle]')?.dataset.handle || 'draw';
    gesture = {handle,rect,px,py,original:{...active()},id:e.pointerId};
    overlay.setPointerCapture(e.pointerId);
    if (handle==='draw') {
      const [cx,cy] = center(active());
      move(active(),gesture.original,px-cx,py-cy);
      sync();
    }
  };
  overlay.onpointermove = e => {
    if (!gesture || busy || e.pointerId!==gesture.id) return;
    const {handle,rect,px,py,original:o} = gesture;
    const [x,y] = point(e,rect), {width:w,height:h} = rect;
    const m = active();
    if (handle==='move' || handle==='center' || handle==='mid') {
      move(m,o,x-px,y-py);
    } else if (handle==='rotate') {
      const start = Math.atan2((py-o.y)*h,(px-o.x)*w);
      const current = Math.atan2((y-o.y)*h,(x-o.x)*w);
      const a = o.angle+(current-start)*degrees;
      m.angle = angle(e.shiftKey ? Math.round(a/15)*15 : a);
    } else if (m.type==='linear') {
      if (handle==='draw' && Math.hypot((x-px)*w,(y-py)*h)<5) return;
      const x1 = handle==='draw' ? px : handle==='start' ? x : o.x1;
      const y1 = handle==='draw' ? py : handle==='start' ? y : o.y1;
      const x2 = handle==='start' ? o.x2 : x, y2 = handle==='start' ? o.y2 : y;
      if (Math.hypot((x2-x1)*w,(y2-y1)*h)>=5) Object.assign(m,{x1,y1,x2,y2});
    } else if (handle==='draw') {
      if (Math.hypot((x-px)*w,(y-py)*h)<5) return;
      m.angle = 0;
      m.rx = clamp(Math.abs(x-px),.01,2);
      m.ry = clamp(Math.abs(y-py),.01,2);
    } else {
      // Undo the rotation in pixels, then normalize the two axes separately.
      const c = Math.cos(o.angle/degrees), s = Math.sin(o.angle/degrees);
      const dx = (x-o.x)*w, dy = (y-o.y)*h;
      if (handle==='left' || handle==='right') m.rx = clamp(Math.abs(c*dx+s*dy)/w,.01,2);
      if (handle==='top' || handle==='bottom') m.ry = clamp(Math.abs(c*dy-s*dx)/h,.01,2);
    }
    refreshAngle();
    sync();
    renderMask(90);
  };
  overlay.onpointerup = overlay.onpointercancel = overlay.onlostpointercapture = e => {
    if (!gesture || gesture.id!==e.pointerId) return;
    if (e.type==='pointercancel') Object.assign(active(),gesture.original);
    gesture = null;
    refreshAngle();
    sync();
    renderMask();
  };
  overlay.onkeydown = e => {
    if (busy || e.ctrlKey || e.altKey || e.metaKey || !active()?.enabled) return;
    const m = active();
    const dx = (e.key==='ArrowRight')-(e.key==='ArrowLeft');
    const dy = (e.key==='ArrowDown')-(e.key==='ArrowUp');
    if (e.key==='[' || e.key===']') setAngle(m,angle(getAngle(m)+(e.key===']' ? 1 : -1)));
    else if (!dx && !dy) return;
    else if (!e.shiftKey) move(m,{...m},dx*.01,dy*.01);
    else if (m.type==='radial') {
      m.rx = clamp(m.rx+dx*.01,.01,2);
      m.ry = clamp(m.ry+dy*.01,.01,2);
    } else {
      const [cx,cy] = center(m);
      const k = 1+.05*(dx-dy);
      const length = Math.hypot(m.x1-m.x2,m.y1-m.y2)*k;
      if (length>.02 && length<4) {
        for (const key of ['x1','x2']) m[key] = cx+(m[key]-cx)*k;
        for (const key of ['y1','y2']) m[key] = cy+(m[key]-cy)*k;
      }
    }
    e.preventDefault();
    e.stopPropagation();
    refreshAngle();
    sync();
    renderMask(90);
  };
  document.addEventListener('keydown',e=>{
    if (panel.hidden || busy || e.repeat || e.ctrlKey || e.metaKey || e.altKey ||
        document.querySelector('dialog[open]')) return;
    if (e.key==='Escape') { close(); $('subjectOpen').focus({preventScroll:true}); return; }
    if (!active()?.enabled) return;
    if (e.key.toLowerCase()==='h') guide.click();
    if (e.key.toLowerCase()==='o') $('showMask').click();
  });
  const resize = new ResizeObserver(sync);
  resize.observe(frame);
  resize.observe($('stage'));
  frame.addEventListener('load',sync);
  return {close,sync,refresh,preview,endProof};
})();
