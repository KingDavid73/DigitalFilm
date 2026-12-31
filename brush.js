// Dodge and burn drafts live in the dialog. Committing makes a single entry
// in photo history, while strokes and layer changes can be undone separately.
const brushLight = (() => {
  const panel = $('brushPanel');
  panel.setAttribute('aria-labelledby','brushTitle');
  panel.innerHTML = `
    <div id="brushHead" class="row">
      <h2 id="brushTitle">Dodge &amp; burn</h2>
      <div id="brushHistory" class="row">
        <button id="brushUndo" title="Undo (Ctrl+Z)">Undo</button>
        <button id="brushRedo" title="Redo (Ctrl+Y)">Redo</button>
      </div>
      <div id="brushActions" class="row">
        <button id="brushCancel">Cancel</button>
        <button class="primary" id="brushApply">Apply</button>
      </div>
    </div>
    <div id="brushWorkspace">
      <div id="brushStage" tabindex="0" aria-label="Paint on the photo. Hold Alt to erase or Space to pan.">
        <div id="brushSurface" hidden>
          <img id="brushPhoto" draggable="false" alt="Dodge and burn preview">
          <canvas id="brushPaint"></canvas>
          <i id="brushCursor" hidden><i></i></i>
        </div>
        <span id="brushProgress" role="status"></span>
      </div>
      <div id="brushBar" class="row">
        <div class="row" id="brushZoom">
          <button id="brushFit" title="Fit the whole image">Fit</button>
          <button id="brushMinus" aria-label="Zoom out">−</button>
          <span id="brushScale" class="mono"></span>
          <button id="brushPlus" aria-label="Zoom in">+</button>
        </div>
        <div id="brushProof" class="row">
          <button id="brushBefore" title="Hide all dodge and burn layers">Before</button>
          <button id="brushMask" title="Show the selected layer’s mask (M)">Mask</button>
          <button id="brushDiff" title="Show the changes from all brush layers at 6×">6× diff</button>
        </div>
      </div>
    </div>
    <div id="brushTools">
      <div class="row spread"><strong>Light layers</strong><span id="brushCount" class="mono muted"></span></div>
      <div class="row" id="brushAdd">
        <button id="brushDodge" title="Add a layer to lighten painted areas">+ Dodge</button>
        <button id="brushBurn" title="Add a layer to darken painted areas">+ Burn</button>
      </div>
      <div id="brushLayers" role="group" aria-label="Light layers"></div>
      <p class="muted" id="brushEmpty">Add a Dodge layer for light or a Burn layer for shade. Paint with a soft brush and build the effect in passes.</p>
      <div id="brushEditor">
        <div id="brushNameLine" class="row">
          <input id="brushName" aria-label="Layer name" maxlength="40" autocomplete="off">
          <button id="brushCopy" title="Duplicate this layer">Duplicate</button>
          <button id="brushDelete" title="Delete this layer">Delete</button>
        </div>
        <div id="brushExposure"></div>
        <div id="brushRangeLine" class="row spread">
          <label for="brushRange">Tonal range</label>
          <select id="brushRange">
            <option value="all">All tones</option><option value="shadows">Shadows</option>
            <option value="midtones">Midtones</option><option value="highlights">Highlights</option>
          </select>
        </div>
        <div id="brushMode" class="segment" role="group" aria-label="Brush mode">
          <button id="brushDraw" title="Add to the mask (B)">Paint</button>
          <button id="brushErase" title="Remove from the mask (E or hold Alt)">Erase</button>
        </div>
        <div id="brushSliders"></div>
        <p id="brushHelp" class="muted">[ ] resize · Alt erases · Space pans<br>Use the wheel to zoom. Shift-click draws a straight line from the last stroke.</p>
        <div id="brushBudget" class="mono muted"></div>
      </div>
    </div>`;
  const image = $('brushPhoto'), stage = $('brushStage'), surface = $('brushSurface');
  const canvas = $('brushPaint'), ctx = canvas.getContext('2d'), cursor = $('brushCursor');
  const layers = $('brushLayers'), progress = $('brushProgress');
  const tip = {r:.065,feather:85,flow:35};
  const maxLayers = 12, maxStrokes = 300, maxPoints = 6000;
  const clamp = (n,lo,hi) => Math.min(hi,Math.max(lo,n));
  let draft = [], index = 0, past = [], future = [], merge, erase = false, proof = '';
  let url, controller, timer, revision = 0, waiting = false, gesture, pending = [];
  let zoom = 1, left = 0, top = 0, space = false, animation;
  const current = () => draft[index];
  const count = (items=draft) => {
    let strokes = 0, points = 0;
    for (const layer of items) for (const stroke of layer.strokes) {
      strokes++;
      points += stroke.points.length;
    }
    return {strokes,points};
  };
  function sync() {
    const n = edit.brush.length;
    $('brushOpen').classList.toggle('active',edit.brush.some(l=>l.enabled && l.strokes.length));
    $('brushState').textContent = n ? n+(n===1?' layer':' layers') : '';
  }
  function status(text,error=false) {
    progress.textContent = text;
    progress.classList.toggle('error',error);
    progress.hidden = !text;
  }
  function snapshot() {
    // Stroke paths are immutable after pointer-up, so history can share them.
    return {draft:draft.map(layer=>({...layer,strokes:layer.strokes.slice()})),index};
  }
  function save(group='') {
    if (!group || merge!==group) {
      past.push(snapshot());
      if (past.length>60) past.shift();
    }
    merge = group;
    future = [];
  }
  function step(from,to) {
    if (gesture || !from.length) return;
    to.push(snapshot());
    ({draft,index}=from.pop());
    merge = null;
    pending = [];
    refresh();
    queue();
  }
  $('brushUndo').onclick = () => step(past,future);
  $('brushRedo').onclick = () => step(future,past);
  panel.addEventListener('pointerup',()=>{ merge=null; });
  panel.addEventListener('keyup',()=>{ merge=null; });

  // Coalesce slow preview requests. A prior response cannot replace a newer
  // draft or a different photo after a cancel and reopen.
  function queue(delay=0) {
    revision++;
    clearTimeout(timer);
    waiting = false;
    timer = setTimeout(()=>{waiting = true; preview();},delay);
  }
  async function preview() {
    if (controller || !waiting || !panel.open) return;
    waiting = false;
    const token = controller = new AbortController(), version = revision;
    const optionsDraft = {...options(),preset:'',edge:0,trial:true,content_only:true,view:'fit',before:false,
      brush:proof==='before'?[]:draft};
    if (proof==='mask') optionsDraft.show_brush = index;
    if (proof==='diff') optionsDraft.difference = 'brush';
    status(url?'Updating preview…':'Preparing preview…');
    let next;
    try {
      const response = await request('preview',optionsDraft,null,token.signal);
      if (revision!==version) return;
      next = URL.createObjectURL(await response.blob());
      const decoded = new Image();
      decoded.src = next;
      await decoded.decode();
      if (revision!==version) return;
      if (url) URL.revokeObjectURL(url);
      image.src = url = next;
      next = null;
      if (surface.hidden) {
        canvas.width = decoded.naturalWidth;
        canvas.height = decoded.naturalHeight;
        surface.hidden = false;
      }
      pending = [];
      layout();
      status('');
    } catch (error) {
      if (revision===version) status(error.message,true);
    } finally {
      if (next) URL.revokeObjectURL(next);
      if (controller===token) { controller=null; if (waiting) preview(); }
    }
  }
  function finish(apply) {
    panel.close();
    revision++;
    clearTimeout(timer);
    controller?.abort();
    controller = gesture = null;
    waiting = false;
    surface.hidden = cursor.hidden = true;
    image.removeAttribute('src');
    if (url) URL.revokeObjectURL(url);
    url = null;
    if (apply) {
      edit.brush = draft.filter(layer=>layer.strokes.length);
      sync();
      setView(view,false);
    }
    draft = []; past = []; future = []; pending = [];
  }
  $('brushOpen').onclick = () => {
    if (busy || !photo || panel.open) return;
    draft = structuredClone(edit.brush);
    if (!draft.length) draft.push(newLayer(1));
    index = 0;
    zoom = 1;
    left = top = 0;
    space = erase = false;
    merge = proof = '';
    panel.showModal();
    refresh();
    queue();
    stage.focus();
  };
  panel.oncancel = e=>{e.preventDefault();finish(false);};
  $('brushApply').onclick = ()=>finish(true);
  $('brushCancel').onclick = ()=>finish(false);

  const controls = [
    slider($('brushExposure'),'brushEv','Exposure',-2,2,.05,.35,'EV',2,'Change the entire painted layer',{
      get:()=>current()?.ev ?? .35,
      set:value=>{
        if (!current()) return;
        save('ev');
        current().ev = value;
        refresh();
        queue(130);
      }, reset:()=>current()?.ev<0?-.35:.35
    })
  ];
  for (const [key,label,min,max,step,hint] of [
    ['r','Diameter',.2,200,.2,'Percentage of the shorter photo edge'],
    ['feather','Feather',0,100,1,'Softness between the inner and outer circles'],
    ['flow','Flow',1,100,1,'Fraction applied per pass. Overlapping strokes build gradually.']
  ]) {
    const factor = key==='r'?200:1;
    controls.push(slider($('brushSliders'),'brush'+label,label,min,max,step,tip[key]*factor,'%',key==='r'?1:0,hint,{
      get:()=>tip[key]*factor,set:value=>{tip[key]=value/factor; showCursor();}
    }));
  }
  function refresh() {
    const layer = current(), total = count();
    const full = draft.length>=maxLayers;
    if (proof==='mask' && !layer?.enabled) proof='';
    $('brushCount').textContent = draft.length+' / '+maxLayers;
    $('brushEmpty').hidden = !!layer;
    $('brushEditor').hidden = !layer;
    $('brushDodge').disabled = $('brushBurn').disabled = full;
    $('brushUndo').disabled = !past.length;
    $('brushRedo').disabled = !future.length;
    $('brushMask').disabled = !layer?.enabled;
    pressed('brushBefore',proof==='before');
    pressed('brushMask',proof==='mask');
    pressed('brushDiff',proof==='diff');
    pressed('brushDraw',!erase);
    pressed('brushErase',erase);
    const scroll = layers.scrollTop;
    layers.replaceChildren();
    draft.forEach((item,i)=>{
      const row = document.createElement('div');
      row.className = 'row';
      const check = document.createElement('input');
      check.type = 'checkbox';
      check.checked = item.enabled;
      check.setAttribute('aria-label','Enable '+item.name);
      check.onchange = () => {save(); item.enabled=check.checked; refresh(); queue();};
      const button = document.createElement('button');
      button.setAttribute('aria-pressed',i===index);
      button.title = item.name+' · '+item.range+' · '+item.strokes.length+' strokes';
      const name = document.createElement('span'), stop = document.createElement('span');
      name.textContent = item.name;
      stop.className = 'mono';
      stop.textContent = (item.ev>0?'+':'')+item.ev.toFixed(2)+' EV';
      button.append(name,stop);
      button.onclick = () => {index=i; erase=false; refresh(); if (proof==='mask') queue();};
      row.append(check,button);
      layers.append(row);
    });
    layers.scrollTop = scroll;
    if (layer) {
      const extra = count([layer]);
      $('brushCopy').disabled = full || extra.strokes+total.strokes>maxStrokes || extra.points+total.points>maxPoints;
      $('brushName').value = layer.name;
      $('brushRange').value = layer.range;
      $('brushBudget').textContent = total.strokes+' / 300 strokes · '+total.points+' / 6000 points';
      controls.forEach(update=>update());
    }
    showCursor();
  }
  function newLayer(sign) {
    return {name:(sign===1?'Dodge ':'Burn ')+(draft.length+1),enabled:true,ev:sign*.35,range:'all',strokes:[]};
  }
  function add(layer) {
    save();
    index = draft.push(layer)-1;
    erase = false;
    proof = '';
    refresh();
    layers.scrollTop = layers.scrollHeight;
    queue();
  }
  $('brushDodge').onclick = () => add(newLayer(1));
  $('brushBurn').onclick = () => add(newLayer(-1));
  $('brushCopy').onclick = () => add({...current(),name:[...current().name].slice(0,35).join('')+' copy',strokes:current().strokes.slice()});
  $('brushDelete').onclick = () => {
    save();
    draft.splice(index,1);
    index = Math.max(0,Math.min(index,draft.length-1));
    refresh();
    queue();
  };
  $('brushName').onchange = e=>{
    const name = e.target.value.replace(/[\p{C}\p{Z}]/gu,' ').trim();
    if (name && name!==current().name) { save(); current().name=name; }
    refresh();
  };
  $('brushName').onkeydown = e=>{ if (e.key==='Enter') e.target.blur(); };
  $('brushRange').onchange = e=>{ save(); current().range=e.target.value; refresh(); queue(); };
  $('brushDraw').onclick = () => {erase=false;refresh();};
  $('brushErase').onclick = () => {erase=true;refresh();};
  for (const [id,key] of [['brushBefore','before'],['brushMask','mask'],['brushDiff','diff']]) {
    $(id).onclick = () => {
      proof = proof===key?'':key;
      refresh();
      queue();
    };
  }

  // Scale the preview without changing stored point coordinates. This is a
  // fit render enlarged for drawing, not a full-resolution detail request.
  function layout() {
    if (!panel.open || surface.hidden) return;
    const w = stage.clientWidth, h = stage.clientHeight;
    const scale = zoom*Math.min(w/canvas.width,h/canvas.height);
    const width = canvas.width*scale, height = canvas.height*scale;
    left = width<=w ? (w-width)/2 : clamp(left,w-width,0);
    top = height<=h ? (h-height)/2 : clamp(top,h-height,0);
    Object.assign(surface.style,{left:left+'px',top:top+'px',width:width+'px',height:height+'px'});
    $('brushScale').textContent = +zoom.toFixed(1)+'×';
    $('brushMinus').disabled = zoom===1;
    $('brushPlus').disabled = zoom===8;
    showCursor();
    paint();
  }
  function magnify(value,x=stage.clientWidth/2,y=stage.clientHeight/2) {
    if (gesture || surface.hidden) return;
    const next = clamp(value,1,8);
    left = x-(x-left)*next/zoom;
    top = y-(y-top)*next/zoom;
    zoom = next;
    layout();
  }
  $('brushFit').onclick = () => magnify(1);
  $('brushMinus').onclick = () => magnify(zoom/1.5);
  $('brushPlus').onclick = () => magnify(zoom*1.5);
  stage.onwheel = e=>{
    e.preventDefault();
    const rect = stage.getBoundingClientRect();
    magnify(zoom*Math.pow(1.18,-Math.sign(e.deltaY)),e.clientX-rect.left,e.clientY-rect.top);
  };
  new ResizeObserver(layout).observe(stage);
  function showCursor(alt=false) {
    const width = 2*tip.r*Math.min(surface.clientWidth,surface.clientHeight);
    cursor.style.width = cursor.style.height = width+'px';
    cursor.firstChild.style.inset = tip.feather/2+'%';
    cursor.classList.toggle('erase',gesture?.stroke?.erase ?? (alt || erase));
    surface.classList.toggle('pan',space || !!gesture?.pan);
  }
  // Draw temporary guides while the real exposure and tone range are being
  // evaluated. Trace the whole path at once so a pause cannot darken a dab.
  function paint() {
    if (animation) return;
    animation = requestAnimationFrame(()=>{
      animation = null;
      ctx.clearRect(0,0,canvas.width,canvas.height);
      if (surface.hidden) return;
      const strokes = gesture?.stroke ? [...pending,gesture] : pending;
      for (const {stroke,ev} of strokes) {
        const {points,r,feather,flow} = stroke;
        if (!points.length) continue;
        const path = new Path2D();
        for (const [x,y] of points) path.lineTo(x*canvas.width,y*canvas.height);
        if (points.length===1) path.lineTo(points[0][0]*canvas.width+.01,points[0][1]*canvas.height);
        ctx.lineCap = ctx.lineJoin = 'round';
        ctx.strokeStyle = stroke.erase?'#75d3ff':proof==='mask'?'#ff3252':ev>=0?'white':'black';
        const steps = feather?8:1;
        ctx.globalAlpha = (.14+flow*.002)/steps;
        for (let i=0;i<steps;i++) {
          ctx.lineWidth = 2*Math.min(canvas.width,canvas.height)*r*(1-i*feather/(steps*100));
          ctx.stroke(path);
        }
      }
    });
  }
  function point(event,last=false) {
    const rect = surface.getBoundingClientRect();
    const x = clamp((event.clientX-rect.left)/rect.width,0,1);
    const y = clamp((event.clientY-rect.top)/rect.height,0,1);
    cursor.hidden = space || !!gesture?.pan || !current();
    cursor.style.left = x*100+'%';
    cursor.style.top = y*100+'%';
    showCursor(event.altKey);
    if (!gesture?.stroke) return;
    const {points,r} = gesture.stroke, prev = points.at(-1);
    // Keep enough vertices for curves without storing every jitter sample.
    const spacing = last ? .1 : Math.max(.9,Math.min(10,.14*r*Math.min(rect.width,rect.height)));
    if (prev && Math.hypot((x-prev[0])*rect.width,(y-prev[1])*rect.height)<spacing) return;
    if (points.length>=gesture.room) {
      status('Point limit reached. Undo a stroke to free space.',true);
      return;
    }
    points.push([+x.toFixed(5),+y.toFixed(5)]);
    paint();
  }
  surface.onpointerdown = event=>{
    if (gesture || !event.isPrimary || ![0,1,5].includes(event.button)) return;
    stage.focus({preventScroll:true});
    if (space || event.button===1) {
      gesture = {pan:true,x:event.clientX-left,y:event.clientY-top};
    } else {
      const layer = current();
      if (!layer?.enabled) return status('Choose an enabled layer before painting.',true);
      if (proof==='before') return status('Leave Before to paint.',true);
      const {strokes,points} = count();
      if (strokes>=maxStrokes || points>=maxPoints) return status('Brush limit reached. Remove a stroke or layer to continue.',true);
      const previous = layer.strokes.at(-1)?.points.at(-1);
      const line = event.shiftKey && previous && points<maxPoints-1;
      gesture = {room:maxPoints-points,ev:layer.ev,
        stroke:{...tip,r:+tip.r.toFixed(5),erase:erase || event.altKey || event.button===5,points:line?[previous]:[]}};
    }
    gesture.id = event.pointerId;
    surface.setPointerCapture(event.pointerId);
    point(event);
  };
  surface.onpointermove = event=>{
    if (gesture && event.pointerId!==gesture.id) return;
    if (gesture?.pan) {
      left = event.clientX-gesture.x;
      top = event.clientY-gesture.y;
      layout();
    } else point(event);
  };
  surface.onpointerleave = () => {cursor.hidden = true;};
  function cancel() {
    gesture = null;
    cursor.hidden = true;
    paint();
    showCursor();
  }
  surface.onpointercancel = cancel;
  surface.onpointerup = event=>{
    if (event.pointerId!==gesture?.id) return;
    if (gesture.stroke) {
      point(event,true);
      save();
      current().strokes.push(gesture.stroke);
      pending.push(gesture);
      refresh();
      queue(90);
    }
    gesture = null;
    paint();
    showCursor();
  };
  panel.onkeydown = event=>{
    const key = event.key.toLowerCase();
    if (event.target.matches('input:not([type=range]), select')) return;
    if (event.ctrlKey || event.metaKey) {
      if (key==='z' || key==='y') {
        event.preventDefault();
        $(key==='y'||event.shiftKey?'brushRedo':'brushUndo').click();
      }
      return;
    }
    if (gesture) {
      if (key==='escape') { event.preventDefault(); cancel(); }
      return;
    }
    if (key===' ' && !event.target.matches('button')) {
      event.preventDefault();
      space = true;
      cursor.hidden = true;
    }
    if (key==='[' || key===']') {
      const change = Math.max(1,Math.round(tip.r*170));
      tip.r = clamp((Math.round(tip.r*1000)+(key==='['?-change:change))/1000,.001,1);
      controls.forEach(update=>update());
    }
    if (!event.repeat && current()) {
      if (key==='b' || key==='e') { erase=key==='e'; refresh(); }
      if (key==='m') $('brushMask').click();
    }
    showCursor(event.altKey);
  };
  panel.addEventListener('keyup',e=>{ if (e.key===' ') space=false; showCursor(e.altKey); });
  window.addEventListener('blur',()=>{if (panel.open) {space=false;cancel();}});
  return {sync};
})();
