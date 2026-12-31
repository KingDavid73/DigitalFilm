// A saved session contains recipes and references. The server owns the paths.
const sessions = (() => {
  // Private to this editor window until an explicit session save. A pinned
  // recipe is a patch over one edit, so never carry it over a changed base.
  const notes = new Map();
  const signature = id => JSON.stringify(id===photo ? edit : adjustments.get(id));
  const framing = id => {
    const e = id===photo ? edit : adjustments.get(id);
    return JSON.stringify([e?.crop ?? null,e?.angle ?? 0]);
  };
  const memory = window.intentMemory = Object.freeze({
    read(id) {
      const row=notes.get(id);
      if (!row) return null;
      const data=structuredClone(row.data);
      if (data.pinned.length && row.base!==signature(id)) data.pinned=[];
      if (data.regions?.length && row.frame!==framing(id)) data.regions=[];
      return data;
    },
    write(id, {intent='',protect='',feedback='',regions=[],pinned=[]}) {
      if (!id || !fileIds.includes(id)) return;
      // Never copy the conversation, reference files, images, render tokens
      // or credentials into the session, even if a larger object is passed.
      const data={intent,protect,feedback,...(regions.length?{regions:structuredClone(regions)}:{}),pinned:pinned.slice(0,1).map(({title,rationale,settings})=>
        ({title,rationale,settings:structuredClone(settings)}))};
      if (intent || protect || feedback || data.pinned.length || regions.length) {
        notes.set(id,{data,base:data.pinned.length ? signature(id) : null,frame:regions.length?framing(id):null});
      } else notes.delete(id);
    },
    remove(id) { notes.delete(id); }
  });
  const bar = $('sessionBar');
  bar.innerHTML = `
    <button id="sessions" aria-haspopup="dialog" title="Open a session or save as a new session">
      <svg viewBox="0 0 24 24"><path d="M3 6h7l2 3h9v11H3z M6 3h7l2 3h4"/></svg>
      <span id="sessionLabel">Sessions</span>
    </button>
    <button id="sessionSave" title="Save session (Ctrl+S) · Save as (Ctrl+Shift+S)">Save</button>
    <button id="virtualCopy" title="Try another edit on this photo without duplicating the file">+ Virtual copy</button>
    <button id="virtualDelete" aria-label="Remove virtual copy" title="Remove virtual copy" hidden>
      <svg viewBox="0 0 24 24"><path d="M3 6h18 M9 6V3h6v3 M6 6l1 15h10l1-15 M10 10v7 M14 10v7"/></svg>
    </button>`;
  bar.hidden = false;
  const dialog = document.createElement('dialog');
  dialog.id = 'sessionDialog';
  dialog.setAttribute('aria-labelledby','sessionTitle');
  dialog.innerHTML = `
    <div class="row spread"><h2 id="sessionTitle">Sessions</h2>
      <button id="sessionClose" autofocus>Cancel</button>
    </div>
    <fieldset id="sessionActions">
      <div id="sessionManage">
        <p>Save the open photos, edits, virtual copies and export settings on this computer.
          Keep your originals in place. Changes are saved only when you choose Save.</p>
        <div id="sessionNotes">
          <label><input type="checkbox" id="sessionRemember" aria-describedby="sessionNoteInfo">
            Include edit briefs and pinned drafts</label>
          <p class="muted" id="sessionNoteInfo">Keep the brief, protected details, marked areas and refinement notes.
            One pinned recipe per photo stays available until you change the starting edit.
            Chat history and reference images stay out of the session.</p>
          <div class="row spread" id="sessionCurrent">
            <p id="sessionCurrentName"></p>
            <button type="button" id="sessionUpdate">Save changes</button>
          </div>
        </div>
        <form id="sessionForm">
          <label for="sessionName">New session name</label>
          <div class="row">
            <input type="text" id="sessionName" maxlength="80" autocomplete="off" required>
            <button class="primary" id="sessionSaveAs">Save as</button>
          </div>
        </form>
        <div id="sessionLibrary">
          <label for="sessionList">Saved sessions</label>
          <select id="sessionList" size="5"></select>
          <p id="sessionInfo" class="muted"></p>
          <div class="row spread">
            <p id="sessionWarning">Opening replaces all open edits. Save any changes first.</p>
            <button id="sessionOpen">Open session</button>
          </div>
        </div>
      </div>
      <div id="sessionRemove" hidden>
        <p>The original file and its edits will stay intact. You cannot undo this removal.</p>
        <button id="removeCopy">Remove copy</button>
      </div>
    </fieldset>
    <p id="sessionStatus" role="status" hidden></p>`;
  document.body.append(dialog);
  let current = null, rows = [], partial = false;

  function sync() {
    const active = photoBrowser.opened().find(f => f.id===photo);
    $('sessionLabel').textContent = current?.name || (partial ? 'Partial session' : 'Sessions');
    $('sessions').title = (current ? current.name + ' · ' : '') + 'Open session / Save as';
    $('sessionSave').title = current ?
      'Save edits'+(current.rememberIntent?' with briefs and pinned drafts':' only')+' (Ctrl+S) · Options in Sessions' :
      'Save session (Ctrl+S) · Save as (Ctrl+Shift+S)';
    $('sessions').disabled = busy;
    $('sessionSave').disabled = $('virtualCopy').disabled = $('virtualDelete').disabled = busy || !active;
    $('virtualDelete').hidden = !active?.copy;
  }
  function message(text) {
    $('sessionStatus').textContent = text;
    $('sessionStatus').hidden = !text;
  }
  $('sessionClose').onclick = () => dialog.close();
  $('sessionList').onchange = () => {
    const row = rows[$('sessionList').selectedIndex];
    $('sessionOpen').disabled = !row;
    $('sessionInfo').textContent = row ?
      row.count+' frame'+(row.count===1 ? '' : 's')+' · '+new Date(row.saved).toLocaleString()+
        (row.rememberIntent?' · Includes briefs':'') : '';
  };
  async function manage(saveAs=false) {
    if (busy || dialog.open) return;
    $('sessionManage').hidden = false;
    $('sessionRemove').hidden = true;
    $('sessionTitle').textContent = 'Sessions';
    $('sessionForm').hidden = $('sessionWarning').hidden = !photo;
    $('sessionNotes').hidden = !photo;
    $('sessionRemember').checked = !!current?.rememberIntent;
    $('sessionCurrent').hidden = !current || saveAs;
    $('sessionCurrentName').textContent = current ? 'Current · '+current.name : '';
    $('sessionName').value = current ? current.name+' copy' : '';
    $('sessionLibrary').hidden = true;
    dialog.showModal();
    if (photo && (saveAs || !current)) $('sessionName').select();
    message('Loading saved sessions…');
    try {
      const data = await request('session-list',{});
      rows = data.sessions;
      $('sessionList').replaceChildren(...rows.map(s=>new Option(s.name,s.id)));
      $('sessionList').selectedIndex = rows.length ? 0 : -1;
      $('sessionList').onchange();
      $('sessionLibrary').hidden = !rows.length;
      message(data.skipped ? data.skipped+' unavailable session(s) skipped.' :
        rows.length ? '' : 'No saved sessions yet.');
    } catch (error) { message(error.message); }
  }
  $('sessions').onclick = () => manage();
  $('sessionOpen').onclick = () => {
    const id = $('sessionList').value;
    dialog.close();
    loadPhoto('session-open',{id});
  };
  function snapshot(rememberIntent) {
    const edits = {}, intents = {};
    for (const file of photoBrowser.opened()) {
      edits[file.id] = file.id===photo ? edit : adjustments.get(file.id) ||
        newEdit(file.irDefault && stocks.has('ir590aero'),edit.standard.stock);
      if (rememberIntent && notes.has(file.id)) intents[file.id]=memory.read(file.id);
    }
    return {current:photo, edits, rememberIntent, ...(rememberIntent ? {intents} : {}),
      group:editTransfer.lastGroup(), picks:photoBrowser.picked().map(f=>f.id),
      output:{format,quality,edge:$('edge').value,custom:$('custom').value,
        ...(typeof viewing!=='undefined' ? viewing.settings() : {})}};
  }
  async function save(asNew=false) {
    if (busy || !photo) return;
    if (!asNew && !current) return manage(true);
    if ($('edge').value==='custom' && !$('custom').checkValidity()) {
      if (dialog.open) message('Enter a custom export size between 320 and 12000 pixels first.');
      else edgeValid();
      return;
    }
    busy = true;
    enableControls();
    $('sessionActions').disabled = $('sessionClose').disabled = true;
    try {
      const target = asNew ? {name:$('sessionName').value} : current;
      const keep = dialog.open ? $('sessionRemember').checked : !!current?.rememberIntent;
      current = await request('session-save',{...target,...snapshot(keep)});
      partial = false;
      dialog.close();
      notify('Saved “'+current.name+'” · '+current.count+' frame'+(current.count===1 ? '' : 's'));
    } catch (error) {
      if (dialog.open) message(error.message);
      else notify(error.message,true);
    } finally {
      busy = false;
      $('sessionActions').disabled = $('sessionClose').disabled = false;
      enableControls();
      if (queued) render();
    }
  }
  $('sessionForm').onsubmit = e => { e.preventDefault(); save(true); };
  $('sessionUpdate').onclick = () => save();
  $('sessionSave').onclick = () => save();
  document.addEventListener('keydown', e => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || e.key.toLowerCase()!=='s') return;
    e.preventDefault();
    if (busy || e.repeat || document.querySelector('dialog[open]')) return;
    if (e.target.matches('input[type="number"]')) e.target.blur();
    if (e.shiftKey || !photo) manage(true);
    else save();
  });
  $('virtualCopy').onclick = () => loadPhoto('virtual-copy',{id:photo});
  $('virtualDelete').onclick = () => {
    $('sessionTitle').textContent = 'Remove this virtual copy?';
    $('sessionManage').hidden = true;
    $('sessionRemove').hidden = false;
    message('');
    dialog.showModal();
  };
  $('removeCopy').onclick = () => {
    dialog.close();
    loadPhoto('virtual-delete',{id:photo});
  };

  function prepare(route,state) {
    if (route==='virtual-copy') {
      adjustments.set(state.current,structuredClone(edit));
      const brief=memory.read(photo);
      if (brief) memory.write(state.current,{...brief,pinned:[]});
      if (originalDimensions.has(photo)) originalDimensions.set(state.current,originalDimensions.get(photo));
    } else if (route==='virtual-delete') {
      memory.remove(photo);
      adjustments.delete(photo);
      originalDimensions.delete(photo);
      editTransfer.resetSession(editTransfer.lastGroup().filter(id=>id!==photo));
    } else if (route==='session-open') {
      notes.clear();
      adjustments.clear();
      originalDimensions.clear();
      photoHistory.resetSession();
      editTransfer.resetSession(state.group);
      for (const f of state.files) {
        const recipe = newEdit();
        const saved = state.edits[f.id];
        for (const key of Object.keys(recipe)) {
          if (!Object.hasOwn(saved,key)) continue;
          const value = saved[key], initial = recipe[key];
          if (initial !== null && typeof value !== typeof initial) continue;
          if (initial === null && value !== null && key!=='crop' &&
              typeof value !== (['sharpen','denoise'].includes(key) ? 'boolean' : 'number')) continue;
          recipe[key] = key==='studio' ? {...initial,...value} : value;
        }
        adjustments.set(f.id,recipe);
        if (state.session.rememberIntent && state.intents?.[f.id]) memory.write(f.id,state.intents[f.id]);
      }
      partial = !!(state.missing.length || state.changed.length);
      // Saving a partial restore must never remove missing frames from the original session.
      current = partial ? null : state.session;
      quality = state.output.quality ?? 95;
    }
  }
  function loaded(route,state) {
    if (route==='virtual-delete' && !photoBrowser.folderFiles().length) {
      photoBrowser.restorePicks(photoBrowser.picked().map(f=>f.id));
    }
    if (route!=='session-open') return;
    photoBrowser.restorePicks(state.picks);
    $('custom').value = state.output.custom || '2400';
    $('edge').value = state.output.edge || '0';
    if (!$('edge').value) $('edge').value = '0';
    chooseFormat(state.output.format==='jpeg' ? 'jpeg' : 'tiff');
    if (typeof viewing!=='undefined') viewing.restore(state.output);
    $('edge').onchange();
    $('custom').blur();
    if (partial) {
      const problems = [];
      for (const [kind,files] of [['missing',state.missing],['changed',state.changed]]) {
        if (files.length) problems.push(files.length+' '+kind+' ('+files[0]+(files.length>1 ? ', …' : '')+')');
      }
      notify('Skipped '+problems.join(' and ')+'. Save under a new name to keep the original session.',true);
    }
  }
  return {prepare,loaded,sync};
})();
