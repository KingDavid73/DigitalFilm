// Stock recipes and signature looks use copies of the editor's existing controls.
// No photo refers to a saved library entry once Apply has run.
(() => {
  const dialog = document.createElement('dialog');
  dialog.id = 'filmLibraryDialog';
  dialog.setAttribute('aria-labelledby','flTitle');
  dialog.innerHTML = `
    <div class="row spread flHeader">
      <h2 id="flTitle">Film library</h2>
      <button id="flClose" class="plain" aria-label="Close film library">Close ✕</button>
    </div>
    <fieldset id="flControls">
      <div id="flBrowser">
        <div class="flShelf">
          <div class="flSwitch" role="group" aria-label="Library collections">
            <button id="flCurated">Curated</button>
            <button id="flMine">My looks</button>
          </div>
          <input type="search" id="flSearch" placeholder="Find a look or film" aria-label="Find a look or film" hidden>
          <div id="flList" role="group" aria-label="Film looks"></div>
          <div class="row flSaveRow">
            <button id="flNew">＋ Save current</button>
            <button id="flImport">Import…</button>
            <input id="flFile" hidden type="file" accept=".json,application/json">
          </div>
        </div>
        <div class="flMain">
          <div class="flStage">
            <img id="flImage" alt="Preview of the current photo" hidden>
            <p id="flProgress" role="status"></p>
          </div>
          <div class="row spread flCompare" role="group" aria-label="Preview comparison">
            <button id="flOriginal">Current edit</button>
            <button id="flPreview">Selected look</button>
          </div>
          <h3 id="flLookTitle"></h3>
          <p id="flDescription"></p>
          <label class="row" id="flKeepRow"><input type="checkbox" id="flKeep"> <span id="flKeepLabel"></span></label>
          <div id="flManage" class="row">
            <button id="flRename">Rename</button><button id="flUpdate">Update…</button>
            <button id="flExport">Export JSON</button><button id="flDelete">Delete…</button>
          </div>
          <div class="row spread flActions">
            <span id="flStock"></span>
            <button id="flApply" class="primary">Apply look</button>
          </div>
        </div>
      </div>
      <form hidden id="flForm">
        <h3 id="flFormTitle"></h3>
        <p id="flFormHint"></p>
        <label id="flNameRow">Name
          <input id="flName" name="name" maxlength="64" type="text" autocomplete="off" required>
        </label>
        <div id="flKinds">
          <label><input type="radio" name="kind" value="stock" checked>
            <span><b>Custom film stock</b><small>Base film, development, grain, lab, calibration, scanning and printing.</small></span></label>
          <label><input type="radio" name="kind" value="signature">
            <span><b>Signature look</b><small>Also includes exposure, light, contrast, texture, gradation, microcontrast, color grading and HSL.</small></span></label>
          <p>White balance, framing, masks, retouching and photo files stay out of both.</p>
        </div>
        <div class="row flActions">
          <button id="flBack" type="button">Cancel</button>
          <button class="primary" id="flConfirm" type="submit">Save</button>
        </div>
      </form>
    </fieldset>
    <p id="flStatus" role="alert" hidden></p>`;
  document.body.append(dialog);
  const form = $('flForm');
  let state, selected, active, snapshot, origin, mine=false, lastId, action, imported, pending=false;
  let seq=0, previewURL, controller;
  // Comparing the same pair again should not ask the renderer to repeat it.
  const proofs=new WeakMap();
  const isIR = () => snapshot.infrared;
  const current = () => isIR() ? snapshot.ir : snapshot.standard;
  const stockName = key => stocks.get(key)?.name || key;
  const typeName = kind => kind==='signature' ? 'Signature look' : 'Custom film stock';
  function status(message='') {
    $('flStatus').textContent = message;
    $('flStatus').hidden = !message;
  }
  function keys(kind, infrared) {
    return [...state.fields.stock,...(kind==='signature' ? state.fields.signature : []),
            ...(infrared ? state.fields.ir : [])];
  }
  function capture(name,kind) {
    const settings={};
    for (const key of keys(kind,isIR())) {
      const value = key==='ir_filter' ? current().ir_filter : snapshot[key];
      if (value!==undefined) settings[key]=structuredClone(value);
    }
    return {name, kind, version:state.version, format:state.format, stock:current().stock, settings};
  }
  function candidate(item) {
    if (!item) return null;
    const recipe=item.recipe;
    const key=!mine && $('flKeep').checked ? current().stock : recipe.stock;
    const film=stocks.get(key);
    if (!film || Boolean(film.infrared)!==isIR()) return null;
    const trial=structuredClone(snapshot);
    trial.base='film';
    const profile=isIR() ? trial.ir : trial.standard;
    profile.stock=key;
    const neutral=newEdit(isIR());
    for (const name of keys(recipe.kind,isIR())) {
      // Retain the IR channel interpretation when adapting a visible-light
      // curated preset to an infrared film. User recipes include their IR mix.
      if (!mine && state.fields.ir.includes(name)) continue;
      const fallback=name==='ir_filter' ? neutral.ir.ir_filter : neutral[name];
      const value=Object.hasOwn(recipe.settings,name) ? recipe.settings[name] : fallback;
      if (value===undefined) continue;
      if (name==='ir_filter') profile.ir_filter=value;
      else trial[name]=structuredClone(value);
    }
    return trial;
  }
  function clearPreview() {
    ++seq;
    controller?.abort();
    controller=null;
    $('flImage').hidden=true;
    $('flImage').removeAttribute('src');
    if (previewURL) URL.revokeObjectURL(previewURL);
    previewURL=null;
  }
  async function preview(original=false) {
    clearPreview();
    const revision=seq;
    const recipe=original ? snapshot : active;
    pressed('flOriginal',original);
    pressed('flPreview',!original);
    $('flProgress').textContent = !selected ? 'Choose a look' :
      !recipe ? 'Open a matching film mode to preview this look.' : 'Rendering…';
    if (!recipe || !selected) return;
    try {
      let blob=proofs.get(recipe);
      if (!blob) {
        controller=new AbortController();
        const data={...options(origin,recipe),view:'fast',before:false,trial:true};
        const response=await request('preview',data,null,controller.signal);
        blob=await response.blob();
        if (revision!==seq) return;
        proofs.set(recipe,blob);
      }
      previewURL=URL.createObjectURL(blob);
      const image=$('flImage');
      image.src=previewURL;
      image.alt=original ? 'Current edit' : selected.recipe.name+' preview';
      await image.decode();
      if (revision!==seq) return;
      image.hidden=false;
      $('flProgress').textContent='';
    } catch (error) {
      if (revision===seq) $('flProgress').textContent=error.message;
    }
  }
  function describe() {
    const recipe=selected?.recipe;
    active=candidate(selected);
    const film=active && stocks.get(isIR() ? active.ir.stock : active.standard.stock);
    $('flLookTitle').textContent=recipe?.name || (mine ? 'Your personal collection' : '');
    $('flDescription').textContent=!recipe ?
      'Save a recipe from the photo in the editor, or import a Digital Film look.' :
      !active ? 'This recipe requires '+(stocks.get(recipe.stock)?.infrared ? '590 nm infrared' : 'visible light')+' mode.' :
      recipe.description || (recipe.kind==='stock' ?
        'Applies the saved film settings and keeps your current light and color edits.' :
        'Applies the saved film, exposure, light and color settings.');
    $('flStock').textContent=film?.name || '';
    $('flManage').hidden=!mine || !recipe;
    $('flKeepRow').hidden=mine || !recipe;
    $('flKeep').disabled=isIR();
    $('flKeepLabel').textContent='Keep '+stockName(current().stock)+' as the base';
    $('flUpdate').disabled=!active || snapshot.base!=='film';
    $('flApply').disabled=$('flPreview').disabled=$('flOriginal').disabled=!active;
    preview();
  }
  function select(item) {
    selected=item;
    lastId=item?.id;
    for (const button of $('flList').querySelectorAll('button')) {
      button.setAttribute('aria-pressed',String(button.dataset.id===item?.id));
    }
    describe();
  }
  function list(id) {
    pressed('flCurated',!mine);
    pressed('flMine',mine);
    $('flSearch').hidden=!mine || state.items.length<5;
    const query=$('flSearch').hidden ? '' : $('flSearch').value.toLowerCase().trim();
    const items=mine ? state.items.filter(({recipe:r})=>
      (r.name+' '+stockName(r.stock)).toLowerCase().includes(query)) :
      state.curated.map((recipe,i)=>({id:'starter'+i,recipe}));
    const root=$('flList');
    root.replaceChildren();
    for (const item of items) {
      const {name,stock,kind}=item.recipe;
      const button=document.createElement('button'), title=document.createElement('span');
      const hint=document.createElement('small');
      button.dataset.id=item.id;
      button.style.setProperty('--fl-tint',stocks.get(stock)?.color || '#aaa');
      title.textContent=name;
      hint.textContent=mine ? (stocks.get(stock)?.infrared ? 'IR · ' : '')+
        (kind==='signature'?'Signature':'Stock')+' · '+stockName(stock) : stockName(stock);
      button.append(title,hint);
      button.onclick=()=>select(item);
      root.append(button);
    }
    if (!items.length) root.textContent=query ? 'No matching looks.' : 'No saved looks yet.';
    select(items.find(item=>item.id===id) || items[0]);
    root.querySelector('[aria-pressed="true"]')?.scrollIntoView({block:'nearest'});
  }
  function browse(saved,id) {
    action=null;
    imported=null;
    mine=saved;
    $('flBrowser').hidden=false;
    form.hidden=true;
    $('flSearch').value='';
    $('flTitle').textContent='Film library';
    list(id);
    status(state.invalid ? 'A saved look could not be read. The file was left untouched.' : '');
  }
  function editEntry(op) {
    action=op;
    status();
    clearPreview();
    $('flBrowser').hidden=true;
    form.hidden=false;
    const recipe=op==='import' ? imported : selected?.recipe;
    const fromPhoto=op==='save' || op==='update';
    const label={save:'Save current edit',import:'Import look',rename:'Rename look',
      update:'Replace saved settings?',delete:'Delete saved look?'}[op];
    $('flFormTitle').textContent=label;
    $('flFormHint').textContent={
      save:'Save the current '+stockName(current().stock)+' edit on this computer.',
      import:'Save a local copy of this recipe. Existing edits stay as they are.',
      rename:'The name appears in My looks.',
      update:'Replace “'+recipe?.name+'” with the current '+stockName(current().stock)+' edit. Photos already edited will stay as they are.',
      delete:'Remove “'+recipe?.name+'” from this computer. This cannot be undone. Your photos and sessions keep their edits.'
    }[op];
    $('flNameRow').hidden=$('flName').disabled=op==='delete' || op==='update';
    $('flName').value=op==='save' ? '' : recipe?.name || '';
    $('flKinds').hidden=!fromPhoto;
    form.elements.kind.value=op==='update' ? recipe.kind : 'stock';
    $('flConfirm').textContent={save:'Save',import:'Import',rename:'Rename',update:'Replace',delete:'Delete'}[op];
    $('flConfirm').classList.toggle('flDanger',op==='delete');
    if ($('flName').disabled) $('flBack').focus();
    else { $('flName').focus(); $('flName').select(); }
  }
  async function send(payload) {
    pending=true;
    $('flControls').disabled=true;
    $('flClose').disabled=true;
    try { return await request('film-library',payload); }
    finally {
      pending=false;
      $('flControls').disabled=false;
      $('flClose').disabled=false;
    }
  }
  form.onsubmit=async e=>{
    e.preventDefault();
    if (!action || pending) return;
    const name=$('flName').value.trim();
    const payload={op:action==='import'?'save':action};
    if (action==='update' || action==='rename' || action==='delete')
      Object.assign(payload,{id:selected.id,revision:selected.revision});
    if (action==='rename') payload.name=name;
    if (action==='save' || action==='update') payload.recipe=capture(name,form.elements.kind.value);
    if (action==='import') payload.recipe={...imported,name};
    try {
      const op=action;
      state=await send(payload);
      browse(true,state.selected);
      status(op==='delete'?'Look deleted.':'Saved in My looks.');
      ($('flList').querySelector('[aria-pressed="true"]') || $('flMine')).focus();
    } catch (error) { status(error.message); }
  };
  $('flBack').onclick=()=>{
    browse(mine,lastId);
    ($('flList').querySelector('[aria-pressed="true"]') || $('flMine')).focus();
  };
  $('flClose').onclick=()=>dialog.close();
  $('flCurated').onclick=()=>browse(false);
  $('flMine').onclick=()=>browse(true);
  $('flSearch').oninput=()=>list(lastId);
  $('flKeep').onchange=describe;
  $('flPreview').onclick=()=>preview();
  $('flOriginal').onclick=()=>preview(true);
  $('flNew').onclick=()=>editEntry('save');
  $('flUpdate').onclick=()=>editEntry('update');
  $('flRename').onclick=()=>editEntry('rename');
  $('flDelete').onclick=()=>editEntry('delete');
  $('flImport').onclick=()=>$('flFile').click();
  $('flFile').onchange=async e=>{
    const file=e.target.files[0];
    e.target.value='';
    if (!file) return;
    try {
      if (file.size>32*1024) throw new Error('Choose a Digital Film look up to 32 KiB.');
      const value=JSON.parse(await file.text());
      if (!dialog.open) return;
      if (value?.format!==state.format || value.version!==state.version || typeof value.name!=='string')
        throw new Error('Choose a Digital Film look exported from the film library.');
      imported=value;
      editEntry('import');
    } catch (error) { status(error instanceof SyntaxError ? 'Choose a valid Digital Film JSON file.' : error.message); }
  };
  $('flExport').onclick=()=>{
    const recipe=selected.recipe;
    const blob=new Blob([JSON.stringify(recipe,null,2)],{type:'application/json'});
    const url=URL.createObjectURL(blob), link=document.createElement('a');
    link.download='Digital-Film-'+recipe.name.replace(/[^a-zA-Z0-9_-]+/g,'-')+'.json';
    link.href=url;
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  };
  $('flApply').onclick=()=>{
    if (!active || busy || pending) return;
    if (photo!==origin || JSON.stringify(edit)!==JSON.stringify(snapshot)) {
      status('Your edit changed. Reopen the film library to preview it again.');
      return;
    }
    const next=active, name=selected.recipe.name;
    dialog.close();
    photoHistory.record();
    edit=next;
    adjustments.set(photo,edit);
    syncMode();
    setView(view,false);
    notify('Applied '+name+'. All settings remain editable.');
  };
  dialog.oncancel=e=>{
    if (pending || action) e.preventDefault();
    if (!pending && action) $('flBack').click();
  };
  dialog.onclose=()=>{
    clearPreview();
    snapshot=origin=selected=active=action=imported=null;
  };
  $('filmLibrary').onclick=async()=>{
    if (pending || busy || !photo || dialog.open) return;
    snapshot=structuredClone(edit);
    origin=photo;
    status();
    $('flKeep').checked=isIR();
    $('flNew').disabled=snapshot.base!=='film';
    $('flNew').title=snapshot.base==='film'?'Save the photo’s current settings':'Select Film before saving a look';
    form.hidden=$('flBrowser').hidden=true;
    dialog.showModal();
    status('Opening film library…');
    try {
      state=await send({op:'list'});
      browse(mine && state.items.length>0,lastId);
      ($('flList').querySelector('[aria-pressed="true"]') || $('flCurated')).focus({preventScroll:true});
    } catch (error) { status(error.message); }
  };
})();
