// The clipboard holds a snapshot of the live edit, never flattened preview
// options, paths or pixel data. All transfers stay inside this editor session.
const editTransfer = (() => {
  const bar = $('transferBar');
  bar.innerHTML = `
    <button id="copyEdits" title="Copy this photo’s current edit (Ctrl+C)">
      <svg viewBox="0 0 24 24"><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 5V3H3v12h2"/></svg>Copy
    </button>
    <button id="pasteEdits" title="Paste global edits (Ctrl+V)">Paste</button>
    <button id="applyEdits" aria-haspopup="dialog" title="Choose settings and apply them to photos or picks">Apply to…</button>
    <button id="undoEdits" title="Undo last paste or group edit" aria-label="Undo last paste or group edit">
      <svg viewBox="0 0 24 24"><path d="M3 9h11a7 7 0 0 1 7 7v3M9 3 3 9l6 6"/></svg>
    </button>`;
  const dialog = document.createElement('dialog');
  dialog.id = 'transferDialog';
  dialog.setAttribute('aria-labelledby','transferTitle');
  dialog.innerHTML = `
    <div class="row spread transferHead">
      <h2 id="transferTitle">Apply edits</h2>
      <label class="row">From <select id="transferFrom" autofocus></select></label>
    </div>
    <fieldset id="transferBody">
      <div class="transferSettings">
        <div class="row spread"><strong>Settings</strong>
          <div role="group" aria-label="Select settings">
            <button class="plain" id="transferGlobal">Global</button>
            <button class="plain" id="transferAll">All</button>
            <button class="plain" id="transferNone">None</button>
          </div>
        </div>
        <div id="transferGroups"></div>
        <p class="muted" id="transferHint"></p>
      </div>
      <div class="transferTargets">
        <div class="row spread"><strong>Photos</strong>
          <select id="transferScope" aria-label="Choose photos"></select>
        </div>
        <div class="row spread">
          <label><input type="checkbox" id="transferSelect">Select all</label>
          <span id="transferCount" class="mono muted"></span>
        </div>
        <div id="transferList" role="group" aria-label="Target photos"></div>
        <p id="transferInfo" class="muted"></p>
      </div>
    </fieldset>
    <div class="row transferFoot">
      <p id="transferStatus" role="status" class="muted"></p>
      <button id="transferCancel">Cancel</button>
      <button id="transferApply" class="primary">Apply</button>
    </div>`;
  document.body.append(dialog);

  const groups = [
    ['look', 'Film & development', ['base','strength','development','spectral','variation','crossover','interlayer','film_scale']],
    ['response', 'Film color · light & chemistry', ['response_on',...Object.keys(colorGroups.response)]],
    ['grain', 'Stock & scan grain', ['grainEnabled','grain','emulsion','scan_enabled','scan_amount','scan_size','scan_roughness','scan_color']],
    ['structure', 'Emulsion structure', ['structure_on',...Object.keys(structureDefaults)]],
    ['effects', 'Film borders, leaks & roll ends', Object.keys(filmEffectDefaults)],
    ['tone', 'Contrast, shadows & highlights', ['contrast','shadows','highlights']],
    ['color', 'Vibrance & saturation', ['vibrance','saturation']],
    ['retention', 'Highlight color retention', ['retention_on','highlight_color']],
    ['grade', 'Three-way color grading', ['grade_on',...Object.keys(colorGroups.grade)]],
    ['mixer', 'HSL color ranges', ['mixer_on','hsl']],
    ['detail', 'Texture & clarity', ['texture','clarity']],
    ['lens', 'Lens rendering', ['gradation','microcontrast']],
    ['glow', 'Halation, bloom & diffusion', ['glow_on',...Object.keys(roomGroups.glow)]],
    ['scatter', 'Light scatter', ['scatter_on',...Object.keys(roomGroups.scatter)]],
    ['lab', 'Film lab', ['lab_on',...Object.keys(roomGroups.lab)]],
    ['calibration', 'Calibration', ['calibration_on',...Object.keys(roomGroups.calibration)]],
    ['density', 'Film density', ['density_on',...Object.keys(roomGroups.density)]],
    ['scanner', 'Virtual scanner', ['scanner_on',...Object.keys(roomGroups.scanner)]],
    ['paper', 'Photographic paper', ['paper_on',...Object.keys(roomGroups.paper)]],
    ['print', 'Print curve', ['print_on',...Object.keys(roomGroups.print)]],
    ['mono', 'B&W filters & toning', ['mono_on',...Object.keys(roomGroups.mono)]],
    ['exposure', 'Exposure & auto exposure', ['auto','exposure']],
    ['balance', 'White balance & tint', []],
    ['sharp', 'Sharpening & noise reduction', ['sharpen','denoise']],
    ['ir', 'Infrared adjustments', ['ir_gain','ir_balance','ir_separation']],
    ['vignette', 'Optical vignette', ['vignette','vignette_midpoint','vignette_roundness','vignette_feather','vignette_protect']],
    ['cleanup', 'Defringe & glare', ['defringe_purple','defringe_green','glare']],
    ['post', 'Post-crop vignette', ['post_vignette','post_midpoint','post_roundness','post_feather']],
    ['framing', 'Crop & straighten', ['crop','angle']],
    ['masks', 'Local masks', ['masks']],
    ['studio', 'Studio lighting', ['studio']],
    ['brush', 'Dodge & burn layers', ['brush']],
    ['dust', 'Replace sensor dust (matching RAWs)', []]
  ];
  const local = new Set(['vignette','cleanup','post','framing','masks','studio','brush','dust']);
  const fields = new Map();
  for (const [key,text] of groups) {
    const label = document.createElement('label'), input = document.createElement('input');
    input.type = 'checkbox';
    input.value = key;
    if (key==='vignette') label.className = 'transferDivider';
    label.append(input,text);
    $('transferGroups').append(label);
    fields.set(key,input);
  }
  const sourceMenu = $('transferFrom'), scope = $('transferScope'), list = $('transferList');
  const selectAll = $('transferSelect'), apply = $('transferApply');
  let copied = null, history = [], group = [], reference, source, live, targets = [], selected = new Set(), lastClick;
  const countText = n => n+' photo'+(n===1?'':'s');
  const current = () => ({id:photo,name:$('photoList').selectedOptions[0].text,edit:structuredClone(edit)});
  const available = (key, s) => (!['grain','structure','glow','scatter','density','lab','calibration','scanner','paper'].includes(key)||s.base==='film') &&
    (key!=='response'||supportsResponse(s)) &&
    (key!=='dust'||s.repairs.some(r=>r.enabled!==false && r.kind==='dust')) &&
    (key!=='cleanup'||!s.infrared) && (key!=='mono'||silverFilm(s)) && (key!=='ir'||s.infrared);
  const globalGroups = s => new Set(groups.map(([k])=>k).filter(k=>!local.has(k)&&available(k,s)));
  const chosen = () => new Set([...fields].filter(([k,input])=>input.checked && available(k,source.edit)).map(([k])=>k));
  function sync() {
    bar.hidden = !photo;
    $('copyEdits').disabled = $('applyEdits').disabled = busy;
    $('pasteEdits').disabled = busy || !copied;
    $('undoEdits').disabled = busy || !history.length;
    if (copied) $('pasteEdits').title = 'Paste global edits from '+copied.name+' (Ctrl+V) · Keeps lens corrections, crop and masks';
  }

  // Dormant profiles and per-image calibration points remain with the recipient.
  function compatible(f, s, keys) {
    const infrared = (f.id === photo ? edit : adjustments.get(f.id))?.infrared ?? f.irDefault;
    if (infrared !== undefined && infrared !== s.infrared) return false;
    return f.raw || (!s.infrared && (!keys.has('look') || s.base==='film'));
  }
  function merge(target, s, keys, id) {
    const out = structuredClone(target);
    let notes = [];
    if (keys.has('framing')) {
      // A replacement mask is already relative to the incoming frame.
      if (keys.has('masks')) out.masks = [];
      notes = remapCropPoints(out,s.angle,s.crop,id);
    }
    for (const [k,,props] of groups) {
      if (!keys.has(k)) continue;
      for (const prop of props) {
        if (k==='look' && s.base!=='film' && prop!=='base') continue;
        out[prop] = structuredClone(s[prop]);
      }
    }
    const profile = s.infrared ? 'ir' : 'standard';
    if (keys.has('look') && s.base==='film') {
      out[profile].stock = s[profile].stock;
      if (s.infrared) out.ir.ir_filter = s.ir.ir_filter;
    }
    if (keys.has('balance')) {
      out[profile].temperature = s[profile].temperature;
      out[profile].tint = s[profile].tint;
    }
    return {out,notes};
  }

  function save(id,value) {
    adjustments.set(id,value);
    if (photo!==id) return;
    edit = value;
    syncMode();
    setView(view,false);
  }
  function commit(snapshot, files, keys, skipped = 0, dust = {}) {
    const changes = [], notes = new Set();
    for (const f of files) {
      if (!compatible(f,snapshot.edit,keys)) { ++skipped; continue; }
      let old = f.id===photo ? edit : adjustments.get(f.id);
      if (!old) {
        old = newEdit(f.irDefault,edit.standard.stock);
        if (f.raw && !old.infrared) old.base = 'clean';
      }
      const result = merge(old,snapshot.edit,keys,f.id);
      if (keys.has('dust')) {
        const keep = old.repairs.filter(r=>r.kind!=='dust');
        if (dust[f.id]?.length && keep.length+dust[f.id].length<=256) {
          result.out.repairs = keep.concat(dust[f.id]);
        } else if (keys.size===1) {
          ++skipped;
          continue;
        } else {
          notes.add('Dust skipped on unmatched or full photos.');
        }
      }
      changes.push({id:f.id,old,next:result.out});
      for (const text of result.notes) notes.add(text);
    }
    if (changes.length) {
      history = changes.map(({id,old,next})=>({id,old,after:JSON.stringify(next)}));
      reference = snapshot.id;
      const ids = new Set([snapshot.id,...changes.map(c=>c.id)]);
      const folderOrder = photoBrowser.folderFiles().filter(f=>ids.has(f.id)).map(f=>f.id);
      group = folderOrder.length===ids.size ? folderOrder : fileIds.filter(id=>ids.has(id));
      for (const {id,next} of changes) save(id,next);
    }
    enableControls();
    const message = changes.length ? 'Applied edits to '+countText(changes.length)+'.' : 'No compatible photos.';
    if (skipped) notes.add('Skipped '+skipped+' unavailable or incompatible.');
    notify([message,...notes].join(' '),!changes.length);
  }
  function undo() {
    let restored = 0;
    for (const {id,old,after} of history) {
      // Don't erase adjustments made after a paste.
      if (JSON.stringify(id===photo ? edit : adjustments.get(id)) !== after) continue;
      save(id,old);
      restored++;
    }
    const kept = history.length-restored;
    history = [];
    group = [];
    reference = null;
    enableControls();
    notify('Restored '+countText(restored)+'.'+(kept?' Kept later edits on '+countText(kept)+'.':''));
  }
  function copy() {
    copied = current();
    sync();
    notify('Copied edits from '+copied.name+'. Paste keeps the destination’s lens corrections, crop and masks.');
  }
  function paste() {
    if (!copied) return;
    const file = photoBrowser.opened().find(f=>f.id===photo);
    const keys = globalGroups(copied.edit);
    if (!compatible(file,copied.edit,keys)) {
      notify('Incompatible starting look. Use the same visible or IR mode. Clean RAW and Camera require a RAW file.',true);
      return;
    }
    commit(copied,[file],keys);
  }

  function selectionChanged(updateHint = true) {
    const count = selected.size, hasSettings = chosen().size>0;
    selectAll.indeterminate = count>0 && count<targets.length;
    selectAll.checked = count>0 && count===targets.length;
    selectAll.disabled = targets.length===0;
    $('transferCount').textContent = count+' / '+targets.length;
    apply.textContent = 'Apply to '+countText(count);
    apply.disabled = busy || !count || !hasSettings;
    if (updateHint) $('transferStatus').textContent = !hasSettings ? 'Choose settings to apply.' :
      !count ? 'Select at least one photo.' : 'Edits stay in this session. Export to save.';
    for (const input of list.querySelectorAll('input')) input.checked = selected.has(input.value);
  }
  function selectRange(i,checked,shift) {
    const prev = shift && lastClick!=null ? lastClick : i;
    for (let k=Math.min(i,prev); k<=Math.max(i,prev); k++) {
      const id = targets[k].id;
      if (checked) selected.add(id);
      else selected.delete(id);
    }
    lastClick = i;
    selectionChanged();
  }
  // Large folders stay cheap. Picks and Open photos use the same checkboxes.
  function showRows(start=0) {
    const end = Math.min(targets.length,start+100);
    for (let i=start; i<end; ++i) {
      const f = targets[i], row = document.createElement('label');
      const input = document.createElement('input'), name = document.createElement('span');
      input.type = 'checkbox';
      input.value = f.id;
      input.onclick = e => selectRange(i,input.checked,e.shiftKey);
      name.textContent = name.title = f.name;
      row.append(input,name);
      if (f.id===photo) {
        const tag = document.createElement('small');
        tag.textContent = 'Current';
        row.append(tag);
      }
      list.append(row);
    }
    if (targets.length>end) {
      const next = document.createElement('button');
      next.className = 'plain';
      next.textContent = 'Show more photos';
      next.onclick = () => { next.remove(); showRows(end); };
      list.append(next);
    }
    selectionChanged();
  }
  function refreshTargets(reset = false) {
    const files = (scope.value==='picks' ? photoBrowser.picked() :
                   scope.value==='folder' ? photoBrowser.folderFiles() : photoBrowser.opened());
    const opened = new Map(photoBrowser.opened().map(f=>[f.id,f]));
    const others = files.filter(f=>f.id!==source.id).map(f=>opened.get(f.id) || f);
    const keys = chosen();
    targets = others.filter(f=>compatible(f,source.edit,keys));
    const excluded = others.length-targets.length;
    if (reset) {
      selected.clear();
      if (source!==live && targets.some(f=>f.id===photo)) selected.add(photo);
      else if (scope.value!=='folder') for (const f of targets) selected.add(f.id);
    } else {
      selected = new Set(targets.filter(f=>selected.has(f.id)).map(f=>f.id));
    }
    lastClick = null;
    list.replaceChildren();
    list.scrollTop = 0;
    showRows();
    if (!targets.length) {
      const empty = document.createElement('p');
      empty.textContent = others.length ? 'No compatible photos in this group.' : 'Open more photos or pick them in Browse (P).';
      list.append(empty);
    }
    const hint = excluded ? excluded+' incompatible hidden. Check the starting look or IR mode.' :
      'Shift-click to select a range.';
    $('transferInfo').textContent = hint + (targets.some(f=>f.raw && !opened.has(f.id)) ?
      ' Unopened RAWs are checked for IR when applied.' : '');
  }
  function setGroups(mode) {
    for (const [key,input] of fields) input.checked = mode==='all' || (mode==='global' && !local.has(key));
  }
  function changeSource() {
    source = sourceMenu.value==='current' ? live : copied;
    const s = source.edit;
    for (const [k,input] of fields) input.parentNode.hidden = !available(k,s);
    fields.get('look').parentNode.lastChild.textContent =
      s.base==='film' ? 'Film & development' : s.base==='camera' ? 'Camera look' : 'Clean RAW';
    fields.get('balance').parentNode.lastChild.textContent = s.infrared ? 'Final color & tint' : 'White balance & tint';
    const picks = photoBrowser.picked().filter(f=>f.id!==source.id);
    const opened = photoBrowser.opened().filter(f=>f.id!==source.id);
    const folder = photoBrowser.folderFiles().filter(f=>f.id!==source.id);
    scope.replaceChildren(new Option('Open photos · '+opened.length,'opened'));
    if (picks.length) scope.add(new Option('Picks · '+picks.length,'picks'));
    if (folder.length) scope.add(new Option('Folder · '+folder.length,'folder'));
    scope.value = source===live && picks.length ? 'picks' : opened.length ? 'opened' : folder.length ? 'folder' : 'opened';
    refreshTargets(true);
  }
  function openGroup() {
    live = current();
    sourceMenu.replaceChildren(new Option('Current · '+live.name,'current'));
    if (copied) sourceMenu.add(new Option('Copied · '+copied.name,'copied'));
    sourceMenu.disabled = !copied;
    setGroups('global');
    changeSource();
    dialog.showModal();
  }
  async function applyGroup() {
    if (busy || !selected.size) return;
    const ids = targets.filter(f=>selected.has(f.id)).map(f=>f.id), keys = chosen();
    busy = true;
    enableControls();
    $('transferBody').disabled = $('transferCancel').disabled = apply.disabled = sourceMenu.disabled = true;
    $('transferStatus').textContent = 'Checking photos…';
    try {
      const valid = [], opened = new Map(photoBrowser.opened().map(f=>[f.id,f]));
      // Resolve and add the selected files without decoding or selecting one.
      for (let i=0;i<ids.length;i+=200) {
        const batch = await request('browse-add',{ids:ids.slice(i,i+200)});
        for (const f of batch.files) {
          valid.push(f);
          if (opened.has(f.id)) continue;
          opened.set(f.id,f);
          fileIds.push(f.id);
          $('photoList').add(new Option(f.name,f.id));
        }
        photoBrowser.update({files:[...opened.values()]});
      }
      const dust = {};
      if (keys.has('dust')) {
        const repairs = source.edit.repairs.filter(r=>r.enabled!==false && r.kind==='dust');
        for (let i=0;i<valid.length;i+=200) {
          $('transferStatus').textContent = 'Matching camera and sensor orientation…';
          Object.assign(dust, await request('map-dust',{id:source.id,repairs,ids:valid.slice(i,i+200).map(f=>f.id)}));
        }
      }
      commit(source,valid,keys,ids.length-valid.length,dust);
      dialog.close();
    } catch (error) {
      $('transferStatus').textContent = error.message;
    } finally {
      busy = false;
      $('transferBody').disabled = $('transferCancel').disabled = false;
      sourceMenu.disabled = !copied;
      enableControls();
      selectionChanged(false);
      if (queued) render();
    }
  }
  $('copyEdits').onclick = copy;
  $('pasteEdits').onclick = paste;
  $('applyEdits').onclick = openGroup;
  $('undoEdits').onclick = undo;
  $('transferCancel').onclick = () => dialog.close();
  sourceMenu.onchange = changeSource;
  scope.onchange = () => refreshTargets(true);
  for (const mode of ['Global','All','None']) {
    $('transfer'+mode).onclick = () => { setGroups(mode.toLowerCase()); refreshTargets(); };
  }
  $('transferGroups').onchange = e => {
    if (e.target===fields.get('look')) refreshTargets();
    else selectionChanged();
  };
  selectAll.onchange = () => {
    lastClick = null;
    selected = new Set(selectAll.checked ? targets.map(f=>f.id) : []);
    selectionChanged();
  };
  $('transferHint').textContent = 'Auto exposure and As shot use each photo’s own values. IR samples stay with each photo.';
  apply.onclick = applyGroup;
  dialog.oncancel = e => { if (busy) e.preventDefault(); };
  document.addEventListener('keydown', e => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || busy || !photo || document.querySelector('dialog[open]')) return;
    // Keep normal text copy and paste available in numeric fields.
    if (!e.shiftKey && (e.target.matches('input[type=number], textarea, [contenteditable]') ||
        window.getSelection()?.toString())) return;
    const key = e.key.toLowerCase();
    if (key!=='c' && (key!=='v' || !copied)) return;
    e.preventDefault();
    if (!e.repeat) key==='c' ? copy() : paste();
  });
  function resetSession(ids=[]) {
    history=[];
    group=ids.slice();
    copied=reference=source=live=null;
    selected.clear();
    targets=[];
    $('pasteEdits').title='Paste global edits (Ctrl+V)';
    sync();
  }
  return {sync,resetSession,lastGroup:()=>group.slice(),reference:()=>reference};
})();
