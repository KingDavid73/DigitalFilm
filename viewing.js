// Viewing settings are global export choices. They never change the photo
// recipe, its crop, the selected resolution or the live editing preview.
const viewing = (() => {
  $('viewing').innerHTML = `
    <div class="row spread">
      <label for="filmRender">Film render</label>
      <select id="filmRender" aria-describedby="filmRenderHint">
        <option value="direct">Direct</option>
        <option value="master">Master negative</option>
      </select>
    </div>
    <p id="filmRenderHint" class="muted"></p>
    <div class="row spread">
      <label for="viewIntent">Output for</label>
      <select id="viewIntent">
        <option value="master">Master</option>
        <option value="phone">Phone</option>
        <option value="monitor">Monitor</option>
        <option value="glossy">Glossy print</option>
        <option value="matte">Matte print</option>
      </select>
    </div>
    <div class="row spread" id="viewFinish">
      <label for="viewAmount">Output sharpening</label>
      <select id="viewAmount">
        <option value="0">Off</option><option value="1">Low</option>
        <option value="2" selected>Standard</option><option value="3">High</option>
      </select>
    </div>
    <div id="viewPrint" hidden>
      <label>Print long edge <input type="number" min="4" max="100" step="any" value="24" id="viewInches">in</label>
      <label>Viewing distance <input type="number" min="6" max="200" step="any" value="36" id="viewDistance">in</label>
      <p id="viewDensity" class="mono"></p>
    </div>
    <p id="viewNote" class="muted"></p>
    <button id="viewProof" aria-haspopup="dialog">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12q10-15 20 0-10 15-20 0Z"/><circle cx="12" cy="12" r="3"/></svg>
      Preview output
    </button>`;
  const intent = $('viewIntent'), amount = $('viewAmount'), filmRender = $('filmRender');
  const inches = $('viewInches'), distance = $('viewDistance');
  const print = target => target==='matte' || target==='glossy';
  function bounded(field,value) {
    if (!Number.isFinite(value)) return Number(field.defaultValue);
    return Math.min(+field.max,Math.max(+field.min,value));
  }
  function settings() {
    return {master_negative:filmRender.value==='master',intent:intent.value, amount:intent.value==='master'?0:+amount.value,
      long_inches:bounded(inches,inches.valueAsNumber), distance_inches:bounded(distance,distance.valueAsNumber)};
  }
  function restore(saved={}) {
    filmRender.value = saved.master_negative===true ? 'master' : 'direct';
    intent.value = saved.intent ?? 'master';
    if (!intent.value) intent.value = 'master';
    amount.value = intent.value!=='master' && [0,1,2,3].includes(saved.amount) ? saved.amount : 2;
    inches.value = bounded(inches,saved.long_inches);
    distance.value = bounded(distance,saved.distance_inches);
    sync();
  }
  function size(text) {
    const pair = text?.split(/\s*[x×]\s*/i).map(Number);
    return pair?.length===2 && pair.every(n=>Number.isFinite(n) && n>0) ? pair : null;
  }
  function printSize(dims,long) {
    const density = Math.max(...dims)/long;
    const inches = dims.map(px=>Number((px/density).toFixed(2))).join(' × ');
    return inches+' in · '+Number(density.toFixed(1))+' ppi';
  }
  function sync() {
    const master = intent.value==='master', paper = print(intent.value);
    const active = edit.base==='film' && edit.strength>0;
    $('filmRenderHint').textContent = !active ? 'Applies to photos with an active film effect.' :
      filmRender.value==='master' ? 'Develop at full size, then resize. Exports and rendered proofs can take longer.' :
      'Develop at export size. Faster for small exports.';
    $('viewFinish').hidden = master;
    $('viewPrint').hidden = !paper;
    const dims = size($('resolution').textContent.replace(/ px$/,''));
    $('viewDensity').textContent = paper && dims ? printSize(dims,settings().long_inches) : '';
    $('viewNote').textContent = master ? 'No extra output sharpening.' :
      paper ? 'Sets print density without resizing. Check texture at your viewing distance.' :
      'Sharpening applies at export size. Check fine edges in the rendered proof.';
    $('viewProof').disabled = busy || photo===null || frame.hidden;
  }
  filmRender.onchange = intent.onchange = () => {
    sync();
    if (matchMedia('(min-width:801px)').matches) $('viewing').scrollIntoView({block:'nearest'});
  };
  for (const field of [inches,distance]) {
    field.oninput = sync;
    field.onchange = () => {
      field.value = bounded(field,field.valueAsNumber);
      sync();
    };
    field.onkeydown = event => { if (event.key==='Enter') field.blur(); };
  }

  const dialog = document.createElement('dialog');
  dialog.id = 'outputProof';
  dialog.setAttribute('aria-labelledby','proofTitle');
  dialog.innerHTML = `
    <div id="proofHead" class="row">
      <h2 id="proofTitle">Output preview</h2>
      <span id="proofTarget" class="muted"></span>
      <button id="proofZoom" disabled>100%</button>
      <button id="proofClose" autofocus>Close</button>
    </div>
    <div id="proofStage" tabindex="0" aria-label="Output image">
      <img id="proofPhoto" hidden draggable="false" alt="Output preview">
    </div>
    <div id="proofFooter">
      <div id="proofInfo" class="row">
        <strong id="proofStatus" role="status"></strong>
        <span class="mono" id="proofSize"></span>
        <button id="proofAngle" hidden>View at distance</button>
      </div>
      <p id="proofScale"></p>
      <p id="proofNote" class="muted"></p>
      <p id="proofError" role="alert" hidden></p>
      <button class="primary" id="proofRender">Render proof</button>
    </div>`;
  document.body.append(dialog);
  const stage = $('proofStage'), image = $('proofPhoto'), zoom = $('proofZoom'), render = $('proofRender');
  let job, controller, url, dims, full = false, detail = false, atDistance = false, drag;
  function layout() {
    if (!dialog.open || !dims || image.hidden) return;
    const [w,h] = dims;
    const fit = Math.min(stage.offsetWidth/w,stage.offsetHeight/h);
    const paper = print(job.intent);
    // W3C CSS Values §5.2 defines the reference pixel at 96 ppi and 28 in.
    // This is a visual-angle estimate, independent of real monitor calibration.
    const desired = paper ? 96*28*job.long_inches/(job.distance_inches*Math.max(w,h)) :
      job.intent==='phone' ? 390/w : fit;
    if (fit>=desired) atDistance = false;
    const scale = detail ? 1/(window.devicePixelRatio || 1) : atDistance ? desired : Math.min(fit,desired);
    $('proofAngle').hidden = !paper || fit>=desired || detail;
    $('proofAngle').textContent = atDistance ? 'Fit print' : 'View at distance';
    pressed('proofAngle',atDistance);
    image.style.width = w*scale+'px';
    image.style.height = h*scale+'px';
    image.classList.toggle('inspectable',full);
    stage.classList.toggle('detail',detail || atDistance);
    zoom.textContent = detail ? 'Return' : '100%';
    pressed('proofZoom',detail);
    let note = 'Fit to window';
    if (paper) note = 'Print from '+job.distance_inches+' in · Approximate scale at a 28 in screen distance';
    if (job.intent==='phone') note = 'Phone layout · 390 CSS pixels wide';
    if (atDistance) note += ' · Drag to pan';
    else if (fit<desired) note += ' · Reduced to '+Math.round(100*fit/desired)+'% to fit';
    if (detail) note = '100% · One output pixel per display pixel. Drag to pan or click to return.';
    $('proofScale').textContent = note;
  }
  new ResizeObserver(layout).observe(stage);
  function toggle(x=.5,y=.5,angle=false) {
    if (angle) atDistance = !atDistance;
    else if (full) detail = !detail;
    else return;
    layout();
    stage.scrollLeft = image.clientWidth*x-stage.clientWidth/2;
    stage.scrollTop = image.clientHeight*y-stage.clientHeight/2;
  }
  $('proofAngle').onclick = () => toggle(.5,.5,true);
  zoom.onclick = () => toggle();
  image.onpointerdown = event => {
    if ((!full && !atDistance) || !event.isPrimary || event.button!==0) return;
    image.setPointerCapture(event.pointerId);
    drag = {id:event.pointerId, x:event.clientX, y:event.clientY, left:stage.scrollLeft, top:stage.scrollTop};
  };
  image.onpointermove = event => {
    if (drag?.id!==event.pointerId || (!detail && !atDistance)) return;
    const dx = event.clientX-drag.x, dy = event.clientY-drag.y;
    if (Math.hypot(dx,dy)>3) drag.moved = true;
    stage.scrollLeft = drag.left-dx;
    stage.scrollTop = drag.top-dy;
  };
  image.onpointerup = event => {
    if (drag?.id!==event.pointerId) return;
    const rect = image.getBoundingClientRect();
    if (!drag.moved) toggle((event.clientX-rect.left)/rect.width,(event.clientY-rect.top)/rect.height);
    drag = null;
  };
  image.onpointercancel = () => { drag = null; };
  function clearImage() {
    image.hidden = true;
    image.removeAttribute('src');
    if (url) URL.revokeObjectURL(url);
    url = dims = drag = null;
    full = detail = atDistance = false;
    $('proofAngle').hidden = true;
    zoom.disabled = true;
    zoom.textContent = '100%';
    stage.classList.remove('detail');
  }
  function describe() {
    const fmt = job.format==='jpeg' ? 'JPEG · Quality '+job.quality : 'TIFF · sRGB display conversion';
    const sharp = job.amount ? ['','Low','Standard','High'][job.amount]+' sharpening' : 'Output sharpening off';
    const scan = job.scanner!=='original' && job.scanner_amount && job.strength ?
      ' · '+scannerProfiles[job.scanner][0]+' '+job.scanner_amount+'%' : '';
    const target = job.intent==='master' ? '' : intent.selectedOptions[0].text+' · ';
    $('proofTarget').textContent = target+fmt+' · '+sharp+scan;
    $('proofSize').textContent = dims ? dims.join(' × ')+' px'+
      (print(job.intent)?' · '+printSize(dims,job.long_inches):'') : '';
    const hint = full ? 'Judge contrast at viewing size. Check grain and halos at 100%.' :
      job.master_negative ? 'Choose Render proof to develop the master negative at full size before resizing. No file is saved.' :
      'Full rendering can take a few minutes. No file is saved.';
    const caveat = print(job.intent) ? 'Paper color and printer profiles are not simulated.' :
      job.intent==='phone' ? 'Device color and app recompression are not simulated.' :
      'Color depends on your display.';
    $('proofNote').textContent = hint+' '+caveat;
  }
  async function load(exact) {
    const token = controller = new AbortController();
    render.disabled = true;
    $('proofError').hidden = true;
    $('proofStatus').textContent = exact ? (job.master_negative ? 'Rendering master negative…' : 'Rendering full proof…') : 'Preparing preview…';
    describe();
    let next;
    try {
      const response = await request(exact?'proof':'preview',exact?job:{...job,trial:true,output_preview:true},null,token.signal);
      next = URL.createObjectURL(await response.blob());
      const decoded = new Image();
      decoded.src = next;
      await decoded.decode();
      if (controller!==token || !dialog.open) return;
      clearImage();
      image.src = url = next;
      next = null;
      image.hidden = false;
      dims = size(response.headers.get('X-Output')) || [decoded.naturalWidth,decoded.naturalHeight];
      full = exact;
      zoom.disabled = !full;
      render.hidden = full;
      $('proofStatus').textContent = full ? 'Rendered proof'+(job.master_negative?' · Master negative':'') : 'Quick approximation';
      describe();
      layout();
    } catch (error) {
      if (controller!==token || !dialog.open) return;
      $('proofStatus').textContent = dims?'Quick approximation':'Preview unavailable';
      $('proofError').textContent = error.message;
      $('proofError').hidden = false;
    } finally {
      if (next) URL.revokeObjectURL(next);
      if (controller===token) render.disabled = false;
    }
  }
  $('viewProof').onclick = () => {
    if (busy || photo===null || !edgeValid()) return;
    job = {...options(),view:'fit',before:false};
    stage.classList.toggle('paper',print(job.intent));
    $('proofScale').textContent = '';
    render.hidden = false;
    dialog.showModal();
    load(false);
  };
  render.onclick = () => load(true);
  $('proofClose').onclick = () => dialog.close();
  dialog.onclose = () => {
    controller?.abort();
    controller = job = null;
    clearImage();
  };
  sync();
  return {settings,restore,sync};
})();
