// Folder navigation is independent of editor selection. Edit photo and
// Apply to… register the selected entries with the editor.
const photoBrowser = (() => {
  const dialog = $('browseDialog'), stage = $('browseStage'), image = $('browsePhoto');
  const strip = $('browseStrip'), track = $('browseTrack');
  const raw = $('browseRaw'), picks = new Set();
  let folder = null, opened = [], files = [], index = 0, onlyPicks = false;
  let zoom = false, develop = false, center = [.5,.5], size = [], drag;
  let serial = 0, timer, resizeTimer, overlayTimer, activeURL, full = false;
  const current = () => files[index];
  const available = () => folder ? folder.files : opened;
  const clamp = (x, min, max) => Math.min(max, Math.max(min, x));
  const native = () => zoom || (develop && current()?.raw);
  const density = () => window.devicePixelRatio || 1;

  function update(state) {
    opened = state.files;
    if (state.browser?.files.length) setFolder(state.browser);
    if (state.browseError) notify(state.browseError, true);
    $('browse').hidden = !available().length;
    if (state.startBrowsing && folder) open();
  }
  function setFolder(next) {
    folder = next;
    picks.clear();
    onlyPicks = zoom = develop = false;
    raw.checked = next.files.some(f => f.raw);
    index = 0;
    clearImages();
  }
  async function choose() {
    if (busy) return;
    busy = true;
    enableControls();
    if (dialog.open) status('Choose a folder…');
    else showProgress('Choose a folder…');
    try {
      const next = await request('browse-folder', {});
      if (next) {
        setFolder(next);
        $('browse').hidden = false;
        $('notice').hidden = true;
        open();
      } else if (dialog.open) show(index);
    } catch (error) {
      if (dialog.open) status(error.message);
      else notify(error.message, true);
    } finally {
      busy = false;
      showProgress('');
      enableControls();
      if (queued) render();
    }
  }
  function open() {
    if (!available().length) return;
    if (pickingNeutral) cancelPicker();
    if (!dialog.open) dialog.showModal();
    $('browseFolder').textContent = folder?.name || 'Open photos';
    $('browseChoose').ariaLabel = 'Open another folder';
    $('browseChoose').title = (folder?.name || 'Open photos') + ' · Open another folder';
    $('browseRawLabel').hidden = !available().some(f => f.raw);
    if (!folder) raw.checked = false;
    stage.focus();
    filter(available().some(f=>f.id===photo) ? photo : files[index]?.id);
  }
  function close() {
    setFull(false);
    ++serial;
    clearTimeout(timer);
    clearTimeout(resizeTimer);
    dialog.close();
    clearImages();
    zoom = false;
    drawEditorStrip();
  }
  async function editCurrent() {
    if (busy || !current()) return;
    const id = current().id;
    close();
    const group = picks.has(id) ? available().filter(f => picks.has(f.id)).map(f=>f.id) : [];
    if (await loadPhoto('browse-edit', {id}, null, group)) frame.focus();
  }
  $('browseBack').onclick = close;
  $('browseEdit').onclick = editCurrent;
  $('browse').onclick = open;
  $('openFolder').onclick = $('emptyFolder').onclick = $('browseChoose').onclick = choose;

  function filter(preferred = current()?.id) {
    const all = available();
    const eligible = raw.checked ? all.filter(f => f.raw) : all;
    if (!eligible.some(f => picks.has(f.id))) onlyPicks = false;
    files = onlyPicks ? eligible.filter(f => picks.has(f.id)) : eligible;
    const i = files.findIndex(f => f.id === preferred);
    clearStrip();
    show(i < 0 ? Math.min(index, files.length - 1) : i);
  }
  function selection() {
    const picked = picks.has(current().id);
    $('browseCount').textContent = picks.size;
    $('browsePicks').disabled = !picks.size;
    pressed('browsePicks', onlyPicks);
    pressed('browsePick', picked);
    $('browsePick').querySelector('span').textContent = picked ? 'Picked' : 'Pick';
    $('browseInfo').textContent = (picked ? '✓  ' : '') + current().name + '  ·  ' + (index+1) + ' / ' + files.length;
    drawStrip();
  }
  function pick() {
    const id = current().id;
    if (picks.has(id)) picks.delete(id);
    else picks.add(id);
    if (onlyPicks) filter();
    else selection();
    reveal();
  }
  raw.onchange = () => filter();
  $('browsePick').onclick = pick;
  $('browsePicks').onclick = () => {
    onlyPicks = !onlyPicks;
    if (onlyPicks && !available().some(f => f.raw && picks.has(f.id))) raw.checked = false;
    filter();
  };

  // Virtualize the strip. At most two thumbnail requests run at once,
  // and the queue follows the visible range even on a large scrollbar jump.
  const cells = new Map();
  let working = 0;
  const step = () => parseFloat(getComputedStyle(strip).getPropertyValue('--step'));
  function discard(i, button) {
    button.remove();
    if (button.url) URL.revokeObjectURL(button.url);
    cells.delete(i);
  }
  function clearStrip() { cells.forEach((b,i) => discard(i,b)); }
  async function thumbs() {
    if (working >= 2 || !dialog.open || full) return;
    const cell = Array.from(cells.values()).find(b => !b.started);
    if (!cell) return;
    const f = cell.file;
    cell.started = true;
    ++working;
    try {
      const res = await request('browse-image', {id:f.id, thumb:true});
      const blob = await res.blob();
      if (!cell.isConnected) return;
      const thumb = new Image();
      thumb.alt = '';
      thumb.src = cell.url = URL.createObjectURL(blob);
      cell.replaceChildren(thumb);
    } catch {
      cell.textContent = 'Unavailable';
    } finally {
      --working;
      thumbs();
    }
  }
  function drawStrip() {
    if (full || !dialog.open || !files.length) return;
    const w = step(), start = Math.max(0, Math.floor(strip.scrollLeft/w)-1);
    const end = Math.min(files.length, Math.ceil((strip.scrollLeft+strip.clientWidth)/w)+1);
    track.style.width = files.length*w + 'px';
    cells.forEach((b,i) => { if (i<start || i>=end) discard(i,b); });
    for (let i=start; i<end; ++i) {
      let b = cells.get(i);
      if (!b) {
        b = document.createElement('button');
        b.file = files[i];
        b.textContent = i+1;
        b.title = b.ariaLabel = b.file.name;
        b.onclick = () => show(i);
        b.ondblclick = editCurrent;
        track.append(b);
        cells.set(i,b);
      }
      b.style.left = i*w+3+'px';
      b.tabIndex = i===index ? 0 : -1;
      b.setAttribute('aria-current',String(i===index));
      b.classList.toggle('picked',picks.has(b.file.id));
    }
    thumbs(); thumbs();
  }
  function centerStrip() {
    if (full) return;
    const width = step();
    track.style.width = files.length*width+'px';
    strip.scrollLeft = (index+.5)*width - strip.clientWidth/2;
    drawStrip();
  }
  strip.onscroll = drawStrip;
  strip.onwheel = e => {
    if (!e.deltaY || e.ctrlKey) return;
    e.preventDefault();
    strip.scrollLeft += e.deltaY*(e.deltaMode === 1 ? 28 : 1);
  };

  // Keep only a few compressed previews. Revoke object URLs on handoff.
  const cache = new Map();
  let preloadTimer;
  function clearImages() {
    clearTimeout(preloadTimer);
    cache.clear();
    clearStrip();
    image.removeAttribute('src');
    image.hidden = true;
    if (activeURL) URL.revokeObjectURL(activeURL);
    activeURL = null;
  }
  function camera(id) {
    if (!cache.has(id)) {
      const job = request('browse-image', {id}).then(async res => ({
        blob: await res.blob(), source:res.headers.get('X-Source')
      }));
      cache.set(id, job);
      job.catch(() => { if (cache.get(id) === job) cache.delete(id); });
    }
    const value = cache.get(id);
    cache.delete(id);
    cache.set(id,value);
    if (cache.size > 4) cache.delete(cache.keys().next().value);
    return value;
  }
  function status(message = '', loading = false) {
    const el = $('browseStatus');
    el.textContent = message;
    el.classList.toggle('loading',loading);
    el.hidden = !message;
  }
  let inspecting = false, waiting = false;
  async function paint(token) {
    if (token !== serial || !dialog.open) return;
    const f = current(), detail = native();
    // Skip superseded RAW requests. A camera preview can still appear
    // immediately while a previous photo finishes demosaicing.
    if (detail && inspecting) { waiting = true; return; }
    if (detail) inspecting = true;
    let url;
    try {
      let data;
      if (detail) {
        const width = Math.round(stage.clientWidth*density()), height = Math.round(stage.clientHeight*density());
        const res = await request('browse-inspect',{id:f.id, native:zoom, width, height, x:center[0], y:center[1]});
        data = {blob:await res.blob(), source:res.headers.get('X-Source'),
                size:res.headers.get('X-Size').split(' x ').map(Number)};
      } else {
        data = await camera(f.id);
      }
      if (token !== serial) return;
      const test = new Image();
      test.src = url = URL.createObjectURL(data.blob);
      await test.decode();
      if (token !== serial) return;
      size = data.size || [test.naturalWidth,test.naturalHeight];
      image.classList.toggle('native',zoom);
      image.style.width = zoom ? test.naturalWidth/density()+'px' : '';
      image.style.setProperty('--ratio',test.naturalWidth/test.naturalHeight);
      image.alt = f.name;
      image.title = zoom ? 'Drag to pan · Click to fit' : 'Click to inspect at 100%';
      image.src = url;
      image.hidden = false;
      if (activeURL) URL.revokeObjectURL(activeURL);
      activeURL = url;
      $('browseSource').textContent = data.source + ' · ' + size.join(' × ');
      status();
      if (!detail && files[index+1]) {
        preloadTimer = setTimeout(() => {
          if (serial === token) camera(files[index+1].id).catch(() => {});
        },150);
      }
    } catch (error) {
      if (token === serial) {
        image.hidden = true;
        $('browseSource').textContent = '';
        status('Could not display this photo. Try another frame or switch preview mode.');
      }
    } finally {
      if (url && url !== activeURL) URL.revokeObjectURL(url);
      if (detail) {
        inspecting = false;
        if (waiting) {
          waiting = false;
          if (dialog.open && native()) paint(serial);
        }
      }
    }
  }
  function refresh(delay = 0) {
    const token = ++serial;
    clearTimeout(timer);
    clearTimeout(preloadTimer);
    waiting = false;
    pressed('browseZoom',zoom);
    pressed('browseCamera',!native());
    pressed('browseDevelop',native());
    $('browseCamera').parentNode.hidden = !current().raw;
    status();
    timer = setTimeout(() => {
      if (token === serial) {
        status(native() ? 'Reading original pixels…' : 'Loading preview…',true);
        paint(token);
      }
    }, delay);
  }
  function show(i) {
    if (!files[i]) return;
    index = i;
    drag = null;
    image.style.transform = '';
    image.hidden = true;
    $('browseName').textContent = current().name;
    $('browseIndex').textContent = (i+1) + ' / ' + files.length;
    $('browsePrev').disabled = !i;
    $('browseNext').disabled = i === files.length-1;
    $('browseSource').textContent = '';
    refresh(native() ? 100 : 22);
    centerStrip();
    selection();
    reveal();
  }
  function zoomAt(point = [.5,.5]) {
    center = point;
    zoom = !zoom;
    refresh();
  }
  $('browsePrev').onclick = () => show(index-1);
  $('browseNext').onclick = () => show(index+1);
  $('browseZoom').onclick = () => zoomAt();
  $('browseCamera').onclick = () => { zoom = develop = false; refresh(); };
  $('browseDevelop').onclick = () => { zoom = false; develop = true; refresh(); };

  image.onpointerdown = e => {
    if (e.button !== 0 || busy || image.hidden) return;
    image.setPointerCapture(e.pointerId);
    drag = [e.clientX,e.clientY];
  };
  image.onpointermove = e => {
    if (drag && zoom) image.style.transform = 'translate('+(e.clientX-drag[0])+'px,'+(e.clientY-drag[1])+'px)';
  };
  image.onpointercancel = () => { drag = null; image.style.transform = ''; };
  image.onpointerup = e => {
    if (!drag) return;
    const delta = [e.clientX-drag[0],e.clientY-drag[1]];
    image.onpointercancel();
    if (Math.hypot(...delta) < 5) {
      const rect = image.getBoundingClientRect();
      zoomAt([(e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height]);
    } else if (zoom) {
      center = size.map((n,i) => {
        const margin = [image.naturalWidth,image.naturalHeight][i] / 2;
        const start = clamp(center[i]*n,margin,n-margin);
        return clamp(start - delta[i]*density(),margin,n-margin)/n;
      });
      refresh();
    } else if (Math.abs(delta[0]) > 55) show(index-Math.sign(delta[0]));
  };
  function reveal() {
    clearTimeout(overlayTimer);
    dialog.classList.remove('idle');
    $('browseOverlay').hidden = !full;
    if (full) overlayTimer = setTimeout(() => {
      $('browseOverlay').hidden = true;
      dialog.classList.add('idle');
    },1600);
  }
  function setFull(on) {
    if (on === full) return;
    full = on;
    dialog.classList.toggle('immersive',full);
    if (on) document.documentElement.requestFullscreen?.().catch(() => {});
    else if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    stage.focus();
    reveal();
    if (!on) centerStrip();
  }
  document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement) setFull(false); });
  $('browseFull').onclick = () => setFull(true);
  $('browseExit').onclick = () => setFull(false);
  stage.addEventListener('pointermove',reveal);
  new ResizeObserver(() => {
    if (!dialog.open) return;
    centerStrip();
    clearTimeout(resizeTimer);
    if (native()) resizeTimer = setTimeout(() => {
      if (dialog.open && native()) refresh();
    },200);
  }).observe(stage);
  function escape() {
    if (busy) return;
    if (full) setFull(false);
    else if (zoom) zoomAt();
    else close();
  }
  dialog.oncancel = e => { e.preventDefault(); escape(); };
  dialog.addEventListener('click', e => {
    if (e.detail && dialog.open && e.target.closest('button, input, label')) {
      stage.focus({preventScroll:true});
    }
  });
  document.addEventListener('keydown', e => {
    if (e.altKey || e.ctrlKey || e.metaKey || busy || document.querySelector('dialog[open]:not(#browseDialog)')) return;
    const key = e.key.toLowerCase();
    if (!dialog.open) {
      if (key === 'b' && !e.repeat && !e.target.matches('input, select') && available().length) open();
      return;
    }
    const actions = {
      arrowleft:() => show(index-1), arrowright:() => show(index+1),
      home:() => show(0), end:() => show(files.length-1),
      p:pick, f:() => setFull(!full), ' ':() => zoomAt(),
      escape, b:close, enter:editCurrent
    };
    if (!Object.hasOwn(actions,key)) return;
    if (key.startsWith('arrow') || key==='home' || key==='end') stage.focus({preventScroll:true});
    if ((key === 'enter' || key === ' ') && e.target.matches('button:focus-visible,input:focus-visible')) return;
    e.preventDefault();
    if (!e.repeat || key.startsWith('arrow')) actions[key]();
  });
  // Match the folder browser's source thumbnails, with bounded visible
  // cells and two in-flight requests. Never render every RAW to fill the strip.
  const editorStrip = $('editStrip'), editorTrack = $('editTrack'), editorCells = new Map();
  let editorWorking = 0, editorKey = '', activePhoto = null;
  const editorStep = () => parseFloat(getComputedStyle(editorStrip).getPropertyValue('--step'));
  function dropEditorCell(i,b) {
    b.remove();
    if (b.url) URL.revokeObjectURL(b.url);
    editorCells.delete(i);
  }
  function clearEditorCells() { editorCells.forEach((b,i)=>dropEditorCell(i,b)); }
  async function editorThumb() {
    if (editorWorking >= 2 || editorStrip.hidden || dialog.open || busy) return;
    const b = Array.from(editorCells.values()).find(cell=>!cell.started);
    if (!b) return;
    b.started = true;
    ++editorWorking;
    try {
      const response = await request('browse-image',{id:b.file.id,thumb:true});
      const blob = await response.blob();
      if (!b.isConnected) return;
      const thumb = new Image();
      thumb.alt = '';
      thumb.src = b.url = URL.createObjectURL(blob);
      b.replaceChildren(thumb);
    } catch {
      if (b.isConnected) b.textContent = 'Unavailable';
    } finally {
      --editorWorking;
      editorThumb();
    }
  }
  function drawEditorStrip() {
    if ($('editStripPanel').hidden || editorStrip.hidden) return;
    const w = editorStep();
    if (!w || !editorStrip.clientWidth) return;
    const first = Math.max(0,Math.floor(editorStrip.scrollLeft/w)-1);
    const end = Math.min(opened.length,Math.ceil((editorStrip.scrollLeft+editorStrip.clientWidth)/w)+1);
    editorTrack.style.width = opened.length*w+'px';
    editorCells.forEach((b,i)=>{if(i<first||i>=end) dropEditorCell(i,b);});
    for (let i=first;i<end;i++) {
      const f=opened[i];
      let b = editorCells.get(i);
      if (!b) {
        b = document.createElement('button');
        b.file = f;
        b.textContent = i+1;
        b.title = b.ariaLabel = f.name;
        b.onclick = () => { if (!busy && f.id!==photo) loadPhoto('select',{id:f.id}); };
        editorTrack.append(b);
        editorCells.set(i,b);
      }
      b.style.left = i*w+3+'px';
      b.disabled = busy;
      b.setAttribute('aria-current',String(f.id===photo));
    }
    editorThumb(); editorThumb();
  }
  function syncEditorStrip() {
    const panel=$('editStripPanel');
    panel.hidden = photo===null || opened.length<2;
    if (panel.hidden) { clearEditorCells(); return; }
    const position=opened.findIndex(f=>f.id===photo);
    $('editStripCount').textContent = (position+1)+' / '+opened.length;
    const key=opened.map(f=>f.id).join(',');
    const changed=key!==editorKey || activePhoto!==photo;
    if (key!==editorKey) clearEditorCells();
    editorKey=key;
    activePhoto=photo;
    if (!editorStrip.hidden && changed) {
      const w=editorStep();
      editorTrack.style.width=opened.length*w+'px';
      const left=position*w, right=left+w;
      if (left<editorStrip.scrollLeft || right>editorStrip.scrollLeft+editorStrip.clientWidth)
        editorStrip.scrollLeft=left- Math.max(0,(editorStrip.clientWidth-w)/2);
    }
    drawEditorStrip();
  }
  $('editStripToggle').onclick=()=>{
    editorStrip.hidden=!editorStrip.hidden;
    $('editStripToggle').setAttribute('aria-expanded',String(!editorStrip.hidden));
    if (editorStrip.hidden) clearEditorCells();
    else { activePhoto=null; syncEditorStrip(); }
  };
  editorStrip.onscroll=drawEditorStrip;
  editorStrip.onwheel=e=>{
    if (!e.deltaY || e.ctrlKey) return;
    e.preventDefault(); editorStrip.scrollLeft+=e.deltaY;
  };
  new ResizeObserver(drawEditorStrip).observe(editorStrip);

  return {
    restorePicks(ids) {
      folder = null;
      index = 0;
      onlyPicks = zoom = develop = raw.checked = false;
      picks.clear();
      for (const id of ids) picks.add(id);
      clearImages();
      $('browse').hidden = !opened.length;
    },
    syncEditorStrip,
    update,
    opened: () => opened.slice(),
    picked: () => available().filter(f => picks.has(f.id)),
    folderFiles: () => folder?.files || []
  };
})();
