// Only painted spots live in the photo recipe. Pins, pending brush strokes
// and diagnostic views stay local to the editor.
const retouch = (() => {
  const panel = $('repairPanel'), overlay = $('repairOverlay'), limit = 256;
  const kinds = {heal:'Heal', clone:'Clone', dust:'Dust'};
  panel.innerHTML = `
    <div class="row" id="repairHead">
      <strong>Spot repair</strong><span id="repairCount" class="mono muted"></span>
      <button id="repairDone" title="Close spot repair (Esc)">Done</button>
    </div>
    <div class="row" id="repairSelection">
      <select id="repairList" aria-label="Selected repair"></select>
      <label class="row"><input id="repairEnabled" type="checkbox">On</label>
      <button id="repairDelete" title="Remove selected repair (Delete)">Delete</button>
    </div>
    <fieldset id="repairBrush">
      <div id="repairKinds" class="segment" role="group" aria-label="Repair tool">
        <button data-kind="heal" title="Blend nearby texture into the surrounding tones">Heal</button>
        <button data-kind="clone" title="Copy color and texture from the source">Clone</button>
        <button data-kind="dust" title="Mark sensor dust for reuse on matching photos">Dust</button>
      </div>
      <div id="repairSliders">
        <div class="slider">
          <label for="repairSizeSlider">Diameter</label>
          <input type="range" id="repairSizeSlider" min="0" max="1000" title="Brush size in original pixels · [ and ] to adjust · Double-click to reset">
          <div class="row value">
            <input type="number" id="repairSize" step="1" aria-label="Diameter in original pixels">
            <span class="unit">px</span>
          </div>
        </div>
      </div>
      <div class="row" id="repairSource">
        <span>Source</span>
        <button id="repairAuto" title="Choose matching texture automatically">Auto</button>
        <button id="repairPick" title="Click the photo to set the source (Alt-click)">Pick</button>
      </div>
    </fieldset>
    <div class="row" id="repairViews">
      <label class="row"><input type="checkbox" id="repairPins" checked> Pins</label>
      <button id="repairZoom" title="Inspect selected repair at 100%">100%</button>
      <button id="repairVisual" title="Visualize dust · High-contrast preview only">Dust view</button>
      <button id="repairDiff" title="Show the change made by all repairs">6× diff</button>
    </div>
    <p id="repairHint" class="muted"></p>
    <p id="repairDustTip" class="muted" hidden>Mark dust by hand. Apply to… can copy these spots to matching photos.</p>`;
  overlay.tabIndex = 0;
  overlay.setAttribute('aria-label','Spot repair. Click or drag to paint. Arrow keys move the selected spot. Alt-click to sample.');
  const canvas = document.createElement('canvas');
  overlay.append(canvas);
  const ctx = canvas.getContext('2d');
  const list = $('repairList'), pins = $('repairPins'), size = $('repairSize'), range = $('repairSizeSlider');
  const brush = {kind:'heal', r:.008, feather:50, opacity:100};
  let index = -1, sources = [], proof = '', picking = false, space = false;
  let shown, geometry, gesture, cursor;
  const clamp = (value, min=0, max=1) => Math.max(min,Math.min(max,value));
  const spots = () => edit.repairs;
  const active = () => spots()[index];
  const isOpen = () => !panel.hidden;
  const settings = () => active() ?? brush;
  const diameter = () => 2*Math.min(...(originalDimensions.get(photo) ?? [1000,1000]));
  const reveal = () => {
    if (matchMedia('(min-width:801px)').matches) panel.scrollIntoView({block:'nearest'});
  };

  // The user works in display coordinates, but the sensor locations must
  // survive different crops, rotated horizons, output sizes and detail pans.
  function projection(rect) {
    const [w,h] = originalDimensions.get(photo);
    const box = cropPixels([w,h],edit.angle,edit.crop);
    const a = edit.angle*Math.PI/180, c = Math.cos(a), s = Math.sin(a);
    const [left,top,width,height] = shown.detail;
    const scaleX = rect.width*output[0]/(width*box.w), scaleY = rect.height*output[1]/(height*box.h);
    const ox = (box.sw/2-box.x)*scaleX-left*rect.width/width;
    const oy = (box.sh/2-box.y)*scaleY-top*rect.height/height;
    return {
      w,h, radius:r => r*Math.min(w,h)*Math.sqrt(scaleX*scaleY),
      project({x,y}) {
        const dx = (x-.5)*w, dy = (y-.5)*h;
        return {x:ox+(c*dx-s*dy)*scaleX, y:oy+(s*dx+c*dy)*scaleY};
      },
      original({x,y}) {
        const dx = (x-ox)/scaleX, dy = (y-oy)/scaleY;
        return {x:clamp(.5+(c*dx+s*dy)/w), y:clamp(.5+(c*dy-s*dx)/h)};
      },
      center(point) {
        const p = this.project(point);
        return {x:clamp((left+p.x*width/rect.width)/output[0]), y:clamp((top+p.y*height/rect.height)/output[1])};
      }
    };
  }
  function source(spot) {
    if (spot.sx!=null) return {x:spot.sx,y:spot.sy};
    const pair = sources[index];
    return pair && spot.enabled && spot.opacity ? {x:pair[0],y:pair[1]} : null;
  }
  function draw() {
    if (overlay.hidden) return;
    ctx.clearRect(0,0,canvas.width,canvas.height);
    const amber = '#f4bf62';
    function stroke(color) {
      ctx.lineWidth = 3;
      ctx.strokeStyle = '#10110eaa';
      ctx.stroke();
      ctx.lineWidth = 1.4;
      ctx.strokeStyle = color;
      ctx.stroke();
    }
    function ring(p,r,color) {
      ctx.beginPath();
      ctx.arc(p.x,p.y,r,0,2*Math.PI);
      stroke(color);
    }
    if (pins.checked) {
      spots().forEach((spot,i) => {
        if (index!==i) ring(geometry.project(spot),4,spot.enabled?'#fffe':'#aaa9');
      });
      const chosen = gesture?.moving || active();
      if (chosen) {
        const p = geometry.project(chosen), r = geometry.radius(chosen.r);
        const sample = source(chosen);
        if (sample) {
          const q = geometry.project(sample);
          ctx.setLineDash([4,4]);
          ctx.beginPath();
          ctx.moveTo(p.x,p.y);
          ctx.lineTo(q.x,q.y);
          stroke('#fff');
          ring(q,Math.max(r,5),'#fff');
          ctx.setLineDash([]);
        }
        ring(p,Math.max(r,5),chosen.enabled?amber:'#bbb');
      }
    }
    if (gesture?.stroke) {
      for (const point of gesture.stroke) ring(geometry.project(point),geometry.radius(point.r),amber);
    }
    if (!space && !gesture && cursor && !cursor.hit) {
      ring(cursor,Math.max(1,geometry.radius(settings().r)),picking?'#fff':amber);
    }
  }
  function sync() {
    const count = spots().length;
    $('repairState').textContent = count || '';
    $('repairOpen').classList.toggle('active',spots().some(item=>item.enabled));
    overlay.hidden = !isOpen() || before || shown?.id!==photo || shown?.before || frame.hidden ||
      !frame.naturalWidth || !originalDimensions.has(photo);
    if (!isOpen()) return;
    $('repairZoom').textContent = view==='detail'?'Fit':'100%';
    $('repairHint').textContent = before ? 'Leave Before to edit spots.' :
      picking ? 'Click the photo to pick a source. Esc cancels.' :
      'Click or drag to paint. '+ (active() ? 'Move the amber target or dashed source.' : 'Use [ and ] to resize.') +
      (view==='detail'?' Space + drag to pan.':'');
    if (overlay.hidden) return;
    const rect = contentRect(), stage = $('stage').getBoundingClientRect();
    geometry = projection(rect);
    Object.assign(overlay.style,{left:rect.left-stage.left+'px',top:rect.top-stage.top+'px',
      width:rect.width+'px',height:rect.height+'px'});
    const density = window.devicePixelRatio || 1;
    const w = Math.ceil(rect.width*density), h = Math.ceil(rect.height*density);
    if (canvas.width!==w || canvas.height!==h) {
      canvas.width = w;
      canvas.height = h;
      ctx.setTransform(density,0,0,density,0,0);
    }
    draw();
  }
  function display(headers,options) {
    const detail = headers.get('X-Detail-Rect')?.split(/\s+/).map(Number) ?? [0,0,...output];
    shown = {id:options.id, before:options.before, detail, view:options.view};
    sources = JSON.parse(headers.get('X-Repair-Sources') || '[]');
    sync();
    if (isOpen()) updateSize();
  }
  function preview(options) {
    if (!isOpen() || options.before) return;
    if (proof==='dust') options.dust_view = true;
    if (proof==='difference') options.difference = 'repairs';
  }
  function endProof() {
    if (proof) { proof = ''; schedule(0); }
    pressed('repairDiff',false);
    pressed('repairVisual',false);
    sync();
  }
  function open() {
    subject.close();
    lensTools.endProof();
    panel.hidden = false;
    $('generalLight').hidden = true;
    if (before) setView(view,false);
    refresh();
    reveal();
  }
  function close() {
    if (!isOpen()) return;
    cancelGesture();
    panel.hidden = true;
    $('generalLight').hidden = false;
    index = -1;
    picking = space = false;
    cursor = null;
    endProof();
  }
  $('repairOpen').title = 'Spot repair (J) · Heal, clone or remove sensor dust';
  pins.title = 'Show or hide repair pins (H)';
  $('repairOpen').onclick = open;
  $('repairDone').onclick = close;
  $('subjectOpen').addEventListener('click',close,true);
  new ResizeObserver(sync).observe(frame);
  new ResizeObserver(sync).observe($('stage'));

  function updateSize() {
    // A logarithmic track keeps a two-pixel correction easy on large sensors.
    const d = diameter(), r = settings().r;
    size.min = Math.max(1,Math.round(.0001*d));
    size.max = Math.max(1,Math.round(.15*d));
    size.value = Math.max(1,Math.round(d*r));
    range.value = 1000*Math.log(r/.0001)/Math.log(1500);
    range.style.setProperty('--start','0%');
    range.style.setProperty('--end',range.value/10+'%');
    range.setAttribute('aria-valuetext',size.value+' pixels');
  }
  function render(delay=0) {
    if (before) setView(view,false);
    else schedule(delay);
  }
  function adjust(key,value) {
    brush[key] = value;
    if (active()) {
      active()[key] = value;
      render(120);
    }
    draw();
  }
  function resize(r) {
    adjust('r',clamp(r,.0001,.15));
    updateSize();
  }
  range.oninput = () => resize(.0001*Math.pow(1500,range.value/1000));
  range.ondblclick = () => resize(.008);
  size.onchange = () => isFinite(size.valueAsNumber) ? resize(size.valueAsNumber/diameter()) : updateSize();
  size.onkeydown = e => { if (e.key==='Enter') size.blur(); };
  const sliders = ['feather','opacity'].map(key=>{
    const title = key==='feather'?'Feather':'Opacity';
    return slider($('repairSliders'),'repair'+title,title,0,100,1,brush[key],'%',0,'',{
      get:()=>settings()[key], set:value=>adjust(key,value)
    });
  });
  function refresh() {
    if (!active()) index = -1;
    const count = spots().length, spot = active();
    const any = spots().some(item=>item.enabled && item.opacity);
    if (proof==='difference' && !any) proof = '';
    $('repairCount').textContent = count+' / '+limit;
    list.replaceChildren(new Option('New spot',-1),...spots().map((item,i)=>
      new Option((i+1)+' · '+kinds[item.kind]+(item.enabled?'':' · Off'),i)));
    list.value = index;
    $('repairEnabled').checked = !!spot?.enabled;
    $('repairEnabled').disabled = $('repairDelete').disabled = !spot;
    for (const button of $('repairKinds').children) button.setAttribute('aria-pressed',button.dataset.kind===settings().kind);
    $('repairAuto').disabled = $('repairPick').disabled = !spot;
    pressed('repairAuto',!picking && spot?.sx==null);
    pressed('repairPick',picking || spot?.sx!=null);
    pressed('repairDiff',proof==='difference');
    pressed('repairVisual',proof==='dust');
    $('repairDiff').disabled = !any;
    $('repairDustTip').hidden = settings().kind!=='dust';
    sliders.forEach(update=>update());
    updateSize();
    sync();
  }
  function changed() {
    sources = [];
    picking = false;
    refresh();
    render();
  }
  list.onchange = () => { index = +list.value; picking = false; pins.checked = true; refresh(); };
  $('repairEnabled').onchange = e => { active().enabled = e.target.checked; changed(); };
  $('repairDelete').onclick = () => { spots().splice(index,1); index = -1; changed(); };
  for (const button of $('repairKinds').children) button.onclick = () => {
    adjust('kind',button.dataset.kind);
    refresh();
  };
  $('repairAuto').onclick = () => { Object.assign(active(),{sx:null,sy:null}); changed(); };
  $('repairPick').onclick = () => { picking = !picking; pins.checked = true; refresh(); };
  pins.onchange = () => { picking = false; refresh(); };
  $('repairZoom').onclick = () => {
    if (view!=='detail' && active() && !overlay.hidden) ({x,y} = geometry.center(active()));
    setView(view==='detail'?'fit':'detail',false);
  };
  for (const [id,value] of [['repairVisual','dust'],['repairDiff','difference']]) $(id).onclick = () => {
    proof = proof===value?'':value;
    render();
    refresh();
  };

  function locate(event) {
    const rect = overlay.getBoundingClientRect();
    const point = {x:event.clientX-rect.left, y:event.clientY-rect.top};
    const distance = spot => {
      const c = geometry.project(spot);
      return Math.hypot(c.x-point.x,c.y-point.y);
    };
    if (pins.checked && !picking) {
      let best = Infinity;
      const consider = (spot,i,donor=false) => {
        const d = distance(spot);
        const radius = index===i ? geometry.radius(spots()[i].r) : 0;
        if (d<best && d<=Math.max(7,radius)) {
          point.hit = {i,donor};
          best = d;
        }
      };
      spots().forEach((spot,i)=>consider(spot,i));
      if (active() && source(active())) consider(source(active()),index,true);
    }
    return point;
  }
  function panMode() { return space && shown?.view==='detail'; }
  function cancelGesture() {
    if (gesture?.pan) overlay.style.transform = frame.style.transform = '';
    gesture = null;
    draw();
  }
  overlay.onpointerdown = event => {
    if (busy || !event.isPrimary || gesture || (event.button!==0 && event.button!==1)) return;
    overlay.focus({preventScroll:true});
    const point = locate(event), original = geometry.original(point);
    if (panMode() || (event.button===1 && shown.view==='detail')) {
      gesture = {pan:true,startX:event.clientX,startY:event.clientY};
    } else if (event.button!==0) return;
    else if (active() && (picking || event.altKey)) {
      Object.assign(active(),{sx:original.x,sy:original.y});
      pins.checked = true;
      return changed();
    } else if (point.hit) {
      index = point.hit.i;
      const donor = point.hit.donor;
      gesture = {donor, start:original, anchor:donor?source(active()):active(), moving:{...active()}};
      refresh();
    } else if (spots().length>=limit) {
      return notify('This photo has 256 repairs. Delete a spot to add another.');
    } else {
      const {r,kind,feather,opacity} = settings();
      gesture = {stroke:[{...original,r,kind,feather,opacity,sx:null,sy:null,enabled:true}]};
    }
    overlay.setPointerCapture(event.pointerId);
    gesture.pointerId = event.pointerId;
    draw();
  };
  function dragTo(event) {
    const g = gesture;
    if (g.pan) {
      const dx = event.clientX-g.startX, dy = event.clientY-g.startY;
      overlay.style.transform = frame.style.transform = 'translate('+dx+'px,'+dy+'px)';
      return;
    }
    const rect = overlay.getBoundingClientRect();
    const pos = geometry.original({x:clamp(event.clientX-rect.left,0,rect.width),y:clamp(event.clientY-rect.top,0,rect.height)});
    if (g.moving) {
      const x = clamp(g.anchor.x+pos.x-g.start.x), y = clamp(g.anchor.y+pos.y-g.start.y);
      if (pos.x!==g.start.x || pos.y!==g.start.y) Object.assign(g.moving,g.donor?{sx:x,sy:y}:{x,y});
    } else {
      // Interpolate between pointer events, including rapid diagonal strokes.
      // One mouse-up commits all dabs as a single undoable photo edit.
      const last = g.stroke.at(-1), {w,h} = geometry;
      const dx = pos.x-last.x, dy = pos.y-last.y;
      const steps = Math.hypot(w*dx,h*dy)/(last.r*Math.min(w,h));
      for (let n=1;n<=steps && spots().length+g.stroke.length<limit;n++) {
        g.stroke.push({...last,x:last.x+dx*n/steps,y:last.y+dy*n/steps});
      }
    }
    draw();
  }
  overlay.onpointermove = event => {
    if (gesture) {
      if (event.pointerId===gesture.pointerId) dragTo(event);
      return;
    }
    cursor = locate(event);
    overlay.style.cursor = panMode()?'grab':cursor.hit?'move':'crosshair';
    draw();
  };
  overlay.onpointerleave = () => { cursor = null; draw(); };
  overlay.onpointercancel = cancelGesture;
  overlay.onpointerup = event => {
    const g = gesture;
    if (!g || g.pointerId!==event.pointerId) return;
    dragTo(event);
    cursor = null;
    cancelGesture();
    if (busy) return;
    if (g.pan) {
      const [left,top,w,h] = shown.detail, rect = contentRect();
      x = clamp(left+w*(.5-(event.clientX-g.startX)/rect.width),w/2,output[0]-w/2)/output[0];
      y = clamp(top+h*(.5-(event.clientY-g.startY)/rect.height),h/2,output[1]-h/2)/output[1];
      setView('detail',false);
      return;
    }
    if (g.moving) {
      if (JSON.stringify(g.moving)===JSON.stringify(active())) return;
      spots()[index] = g.moving;
    } else {
      index = spots().push(...g.stroke)-1;
      if (spots().length===limit) notify('Reached the limit of 256 repairs on this photo.');
    }
    changed();
  };
  overlay.onkeydown = event => {
    if (!active() || busy || gesture) return;
    const dx = (event.key==='ArrowRight')-(event.key==='ArrowLeft');
    const dy = (event.key==='ArrowDown')-(event.key==='ArrowUp');
    if (!dx && !dy) return;
    event.preventDefault();
    event.stopPropagation();
    const pos = geometry.project(active());
    const step = geometry.radius((event.shiftKey?10:1)/Math.min(geometry.w,geometry.h));
    Object.assign(active(),geometry.original({x:pos.x+dx*step,y:pos.y+dy*step}));
    changed();
  };
  document.addEventListener('keydown',event=>{
    if (event.ctrlKey || event.metaKey || event.altKey || busy || photo===null ||
        document.querySelector('dialog[open]') || event.target.matches('input[type=number],textarea,[contenteditable]')) return;
    const key = event.key.toLowerCase();
    if (key==='j' && !event.repeat && !isOpen()) {
      showPanel('light');
      open();
      return;
    }
    if (!isOpen()) return;
    if (key==='escape') {
      if (gesture) cancelGesture();
      else if (picking) { picking=false; refresh(); }
      else { close(); $('repairOpen').focus({preventScroll:true}); }
    }
    if (gesture) return;
    if (key===' ' && view==='detail' && (!event.target.matches('button,input,select') || cursor)) {
      event.preventDefault();
      space = true;
      overlay.style.cursor = 'grab';
      draw();
    }
    if (key==='h' && !event.repeat) pins.click();
    if (key==='delete' && !event.repeat) $('repairDelete').click();
    if (key==='[' || key===']') resize(settings().r*(key==='['?1/1.15:1.15));
  });
  function releaseSpace() {
    space = false;
    overlay.style.cursor = 'crosshair';
    draw();
  }
  document.addEventListener('keyup',e=>{ if (space && e.key===' ') releaseSpace(); });
  window.addEventListener('blur',()=>{releaseSpace(); cancelGesture();});
  return {open,close,isOpen,sync,refresh,display,preview,endProof};
})();
