// This window owns the decision to share an image and to apply a proposal.
// The assistant can suggest revisions while the window keeps the editor inert.
(() => {
  const link=codexLink;
  const panel=document.createElement('dialog');
  panel.id='codexPanel';
  panel.setAttribute('aria-labelledby','cxTitle');
  panel.innerHTML=`
    <div id="cxHead" class="row">
      <h2 id="cxTitle">Edit with Codex</h2>
      <span id="cxStatus" role="status">Private</span>
      <button id="cxStop" hidden>Stop sharing</button>
      <button id="cxSetup" aria-pressed="false" aria-controls="cxSetupPane">Set up</button>
      <button id="cxClose" title="Stop sharing and return to the editor (Esc)">Close</button>
    </div>
    <div id="cxBody">
      <div id="cxViewer">
        <div id="cxModes" class="row" role="group" aria-label="Preview modes">
          <button id="cxFit" title="Return to the selected photo (F)">Fit</button>
          <button id="cxBefore" title="Toggle the current edit (backslash)">Current</button>
          <button id="cxSplit" title="Compare two images side by side (S)">Side by side</button>
          <button id="cxDiff" title="Show 6× the absolute difference from the current edit (D)">6× diff</button>
          <button id="cxDetail" title="Inspect a crop at the selected output resolution. Click the preview to choose a location.">Detail</button>
          <span id="cxClip" class="mono" title="Pixels clipped in any output channel"></span>
        </div>
        <div id="cxStage">
          <figure id="cxCompare" hidden><img draggable="false" alt=""><figcaption></figcaption></figure>
          <figure id="cxPrimary" hidden><img draggable="false" alt=""><figcaption></figcaption></figure>
          <span id="cxWorking" role="status" hidden></span>
        </div>
        <div id="cxBar">
          <label id="cxCompareMenu" class="row" hidden>Compare with <select id="cxAgainst"></select></label>
          <div id="cxStrip" role="group" aria-label="Preview history"></div>
        </div>
      </div>
      <div id="cxSide">
        <div id="cxNav" class="segment" role="group" aria-label="Codex panel">
          <button id="cxBriefTab" aria-controls="cxBriefPane">Brief</button>
          <button id="cxReviewTab" aria-controls="cxReviewPane">Review</button>
        </div>
        <div id="cxBriefPane">
          <fieldset id="cxFields">
            <label for="cxIntent">What are you going for?</label>
            <textarea rows="3" maxlength="1500" id="cxIntent" placeholder="Lead the eye along the sunlit ridge. Keep the foreground cool and the mood quiet."></textarea>
            <label for="cxProtect">What should stay the same? <span class="muted">Optional</span></label>
            <textarea rows="2" maxlength="600" id="cxProtect" placeholder="Snow detail, natural greens and the existing grain"></textarea>
          </fieldset>
          <div class="row spread" id="cxRefHead">
            <strong>Reference photos <span id="cxRefCount" class="muted"></span></strong>
            <button id="cxAdd" title="Add JPEG, PNG, WebP, TIFF or RAF files up to 512 MiB each">+ Add photos</button>
            <input id="cxFiles" type="file" multiple accept=".jpg,.jpeg,.webp,.png,.tif,.tiff,.raf" hidden>
          </div>
          <p id="cxRefHint" class="muted">Drop up to four images here. Choose what to borrow from each one.</p>
          <div id="cxRefs"></div>
        </div>
        <div id="cxReviewPane" hidden>
          <h3 id="cxReviewTitle"></h3>
          <p id="cxReason"></p>
          <p id="cxSummary"></p>
          <details id="cxChanges">
            <summary>Proposed adjustments</summary>
            <dl id="cxValues"></dl>
          </details>
          <label for="cxFeedback">Refinement notes</label>
          <textarea rows="3" maxlength="800" id="cxFeedback" placeholder="Keep that light, but soften the edge of the burn and reduce the blue in the sky."></textarea>
          <p class="muted">Notes don’t start a new pass. Ask Codex to read them and refine this version. The latest 12 drafts are kept.</p>
        </div>
        <div id="cxConnect">
          <div id="cxPrivacy">
            <p>Share this photo’s previews, edit settings, brief and references with a local MCP client. Codex may send them to its model.</p>
            <p class="muted">The original file stays on this computer. Only you can apply edits. Closing stops sharing.</p>
            <button class="primary" id="cxStart">Share this photo</button>
          </div>
          <div id="cxPrompt" hidden>
            <strong id="cxPromptLabel">Continue in Codex</strong>
            <p id="cxAsk"></p>
            <button id="cxCopyPrompt">Copy prompt</button>
            <p class="muted">Paste this into Codex on this computer. Keep this window open while Codex works. Closing stops sharing.</p>
          </div>
        </div>
        <div id="cxSetupPane" hidden>
          <h3>Connect a local Codex client</h3>
          <p>Register Digital Film once on this computer. You can do this before sharing any photos.</p>
          <strong>With the Codex CLI</strong>
          <p>Run this command in PowerShell, then restart Codex.</p>
          <pre id="cxCommand"></pre>
          <button id="cxCommandCopy">Copy command</button>
          <strong>With MCP settings</strong>
          <p>Add a <b>stdio</b> server named <b>digitalfilm</b>. Use the command and arguments below, then restart Codex.</p>
          <div class="muted">Command</div><pre id="cxExecutable"></pre>
          <div class="muted">Arguments · one per line</div><pre id="cxArgs"></pre>
          <strong>For each photo</strong>
          <p>Write a brief, add optional references and choose <b>Share this photo</b>. Ask Codex to use Digital Film, review its previews here, then apply the version you prefer.</p>
          <p class="muted">A separate cloud chat cannot see this computer directly. Use Recipe… in the editor to exchange settings manually.</p>
          <button id="cxBack">Back to editing</button>
        </div>
      </div>
    </div>
    <div class="row" id="cxFoot">
      <span id="cxNotice" role="status"></span>
      <button id="cxReset" class="plain" title="Stop sharing and remove this brief, its references and proposed edits">Clear</button>
      <button id="cxApply">Apply</button>
      <button id="cxCopy" class="primary">Apply to virtual copy</button>
    </div>`;
  document.body.append(panel);

  const roles=['Overall','Color','Lighting','Mood','Composition','Texture'];
  const tabs=['Brief','Review','Setup'];
  let state, tab='Brief', mode='fit', selected, reference, focus=[.5,.5], comparison;
  let inspecting=0, cycle=0, loading=false, committing=false, importing=false;
  let lastRefs, lastHistory, lastDraft, lastState, errorText='', resetting=false;
  const item=id=>[state.current,...state.drafts].find(v=>v?.id===id);
  const isLive=()=>state.status==='live';
  const isLocked=()=>isLive() || loading || state.status==='starting' || committing;
  const label=v=>v===state.current?'Current edit':v.title || 'Draft '+(state.drafts.indexOf(v)+1);
  const refLabel=i=>'Reference '+(i+1)+' · '+state.refs[i].role;
  function say(text='',warning=false) {
    errorText=text;
    $('cxNotice').textContent=text || state.message || (state.drafts.length ?
      'Choose a version to keep. The original file stays unchanged.' : 'Only you can apply a proposed edit.');
    $('cxNotice').classList.toggle('warning',warning || state.status==='offline');
  }
  function report(error) { say(error.message || String(error),true); }
  function showTab(next) {
    tab=next;
    for (const key of tabs) {
      const id='cx'+key;
      $(id+'Pane').hidden=tab!==key;
      pressed(id+(key==='Setup'?'':'Tab'),tab===key);
    }
    $('cxConnect').hidden=$('cxNav').hidden=tab==='Setup';
    $('cxSide').scrollTop=0;
    promptText();
  }
  function promptText() {
    const version=item(state.selected);
    const refine=tab==='Review' && version && version!==state.current;
    $('cxAsk').textContent=refine ?
      'Use Digital Film to refine draft '+version.id+'. Read my latest feedback, inspect the result and present the version that best matches the brief.' :
      'Use Digital Film to read my brief and references. Preview a first pass, inspect the result, refine the light and color where needed and present your best version.';
  }
  for (const key of ['Brief','Review']) $('cx'+key+'Tab').onclick=()=>showTab(key);
  const back=()=>showTab(state.drafts.length?'Review':'Brief');
  $('cxBack').onclick=back;
  $('cxSetup').onclick=()=>tab==='Setup'?back():showTab('Setup');
  async function copyText(field) {
    try {
      await navigator.clipboard.writeText($(field).textContent);
      say(field==='cxAsk'?'Prompt copied. Paste it in Codex.':'Command copied. Run it in PowerShell.');
    } catch { say('Clipboard unavailable. Select the text and copy it manually.',true); }
  }
  $('cxCommandCopy').onclick=()=>copyText('cxCommand');
  $('cxCopyPrompt').onclick=()=>copyText('cxAsk');

  function noticeBusy(text) {
    $('cxWorking').textContent=text;
    $('cxWorking').hidden=!text;
  }
  function picture(id,url,caption,choose) {
    const box=$(id),image=box.querySelector('img');
    if (image.getAttribute('src')!==url) image.src=url;
    box.querySelector('figcaption').textContent=image.alt=caption;
    box.classList.toggle('cxStatic',!choose);
    image.title=choose?'Click to inspect this area':'';
    image.onclick=choose ? e=>{
      const rect=image.getBoundingClientRect();
      focus=[(e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height].map(v=>Math.max(0,Math.min(1,+v.toFixed(5))));
      setMode('detail');
    } : null;
    box.hidden=false;
  }
  function clipping(result) {
    const rate=counts=>counts?.[4] ? (100*counts[3]/counts[4]).toFixed(2)+'%' : '';
    $('cxClip').textContent=result?.highs && result.lows?'High '+rate(result.highs)+' · Low '+rate(result.lows):'';
  }
  function applyButtons() {
    const disabled=!state.current || state.selected==='current' || mode==='reference' || mode==='before' ||
      state.busy || committing || loading || importing || state.status==='starting';
    $('cxApply').disabled=$('cxCopy').disabled=disabled;
  }
  async function setMode(next) {
    const sequence=++inspecting, version=item(state.selected);
    if (!version) return;
    const draft=version!==state.current;
    if (next==='difference' && !draft || next==='before' && !draft) next='fit';
    if (next==='reference' && !state.refs.some(r=>r.id===reference)) next='fit';
    mode=next;
    applyButtons();
    for (const [name,value] of Object.entries({Fit:'fit',Before:'before',Diff:'difference',Split:'split',Detail:'detail'})) {
      pressed('cx'+name,next===value);
    }
    $('cxCompare').hidden=$('cxCompareMenu').hidden=true;
    noticeBusy('');
    clipping(null);
    if (next==='reference') {
      const i=state.refs.findIndex(r=>r.id===reference);
      picture('cxPrimary',state.refs[i].jpeg,refLabel(i),false);
      return;
    }
    const main=next==='before'?state.current:version;
    picture('cxPrimary',main.jpeg,label(main),next!=='before');
    clipping(main);
    if (next==='split') {
      const list=[state.current,...state.drafts].filter(v=>v!==version).map(v=>[v.id,label(v),v.jpeg]);
      state.refs.forEach((r,i)=>list.push([r.id,refLabel(i),r.jpeg]));
      if (!list.length) return setMode('fit');
      $('cxAgainst').replaceChildren(...list.map(([id,text])=>new Option(text,id)));
      const [id,text,image]=list.find(([id])=>id===comparison) || list[0];
      comparison=$('cxAgainst').value=id;
      $('cxCompareMenu').hidden=list.length===1;
      picture('cxCompare',image,text,false);
    }
    if (next!=='difference' && next!=='detail') return;
    noticeBusy(next==='difference'?'Comparing…':'Rendering detail…');
    try {
      const result=await link.inspect(main.id,next,...focus);
      if (sequence!==inspecting) return;
      const caption=next==='detail'?'Detail · '+label(main):'6× difference · Current vs '+label(main);
      picture('cxPrimary',result.jpeg,caption,false);
      clipping(next==='detail'?result:null);
      noticeBusy('');
    } catch(error) {
      if (sequence===inspecting) { setMode('fit'); report(error); }
    }
  }
  $('cxFit').onclick=()=>setMode('fit');
  $('cxBefore').onclick=()=>setMode(mode==='before'?'fit':'before');
  $('cxSplit').onclick=()=>setMode(mode==='split'?'fit':'split');
  $('cxDiff').onclick=()=>setMode(mode==='difference'?'fit':'difference');
  $('cxDetail').onclick=()=>setMode(mode==='detail'?'fit':'detail');
  $('cxAgainst').onchange=()=>{comparison=$('cxAgainst').value;setMode('split');};

  function history() {
    const list=state.current?[state.current,...state.drafts]:[];
    const ids=list.map(v=>v.id).join('|')+' '+state.recommended;
    if (lastHistory!==ids) {
      lastHistory=ids;
      $('cxStrip').replaceChildren(...list.map((version,i)=>{
        const b=document.createElement('button'), thumb=new Image(), title=document.createElement('span');
        thumb.src=version.jpeg;
        thumb.alt='';
        const pick=version.id===state.recommended;
        title.textContent=(pick?'★ ':'')+label(version);
        b.title=(pick?'Recommended · ':'')+label(version);
        b.append(thumb,title);
        b.dataset.version=version.id;
        b.onclick=()=>{
          link.select(version.id);
          if (mode==='reference' || mode==='before') setMode('fit');
          if (i) showTab('Review');
        };
        return b;
      }));
    }
    for (const button of $('cxStrip').children) {
      const on=button.dataset.version===state.selected;
      button.setAttribute('aria-pressed',String(on));
      button.disabled=committing;
      if (on && selected!==state.selected) {
        const strip=$('cxStrip');
        const offset=button.getBoundingClientRect().left-strip.getBoundingClientRect().left;
        if (offset<0 || offset+button.offsetWidth>strip.clientWidth) strip.scrollLeft+=offset-8;
      }
    }
  }
  function changes(version) {
    const draft=version && version!==state.current;
    $('cxReviewTitle').textContent=draft ? label(version):'Current edit';
    $('cxReason').textContent=draft?version.rationale:'Select a draft below the photo to inspect its adjustments.';
    $('cxSummary').hidden=!state.summary || version?.id!==state.recommended;
    $('cxSummary').textContent=state.summary || '';
    $('cxChanges').hidden=!draft;
    if (!draft || lastDraft===version.id) return;
    lastDraft=version.id;
    const rows=[];
    const friendly=s=>s.replaceAll('_',' ').replace(/^./,v=>v.toUpperCase());
    function row(name,value) {
      const term=document.createElement('dt'),description=document.createElement('dd');
      term.textContent=name;
      description.textContent=value;
      rows.push(term,description);
    }
    for (const [key,val] of Object.entries(version.settings)) {
      if (key==='add_masks') val.forEach(m=>row(friendly(m.type)+' mask',m.ev==null?'Local adjustments':m.ev+' EV'));
      else if (key==='add_brush') val.forEach(b=>row(b.name || 'Brush layer',b.ev+' EV · '+(b.range || 'all')));
      else if (key==='studio') row('Studio',[val.style,val.side,val.amount!=null?val.amount+'%':''].filter(Boolean).join(' · ') || 'Adjusted');
      else row(friendly(key),Array.isArray(val)?val.map(v=>Array.isArray(v)?v.join(' / '):v).join(' · '):
        typeof val==='boolean'?(val?'On':'Off'):val===null?'Default':String(val));
    }
    $('cxValues').replaceChildren(...rows);
  }

  function refs() {
    const ids=state.refs.map(r=>r.id).join('|');
    // A note may be in progress when a draft or link status arrives.
    // Only rebuild on membership changes, preserving focus and the caret.
    if (lastRefs!==ids) {
      lastRefs=ids;
      $('cxRefs').replaceChildren(...state.refs.map(({id,jpeg},i)=>{
        const box=document.createElement('div');
        box.className='cxRef';
        box.innerHTML=`
          <button class="cxThumb" type="button"><img alt=""></button>
          <div class="row">
            <select></select>
            <button class="plain cxRemove" title="Remove reference">×</button>
          </div>
          <input type="text" maxlength="360" placeholder="What to borrow…" />`;
        const title='reference '+(i+1);
        box.querySelector('img').src=jpeg;
        const thumb=box.querySelector('.cxThumb'),remove=box.querySelector('.cxRemove');
        thumb.setAttribute('aria-label','View '+title);
        thumb.title='View '+title;
        thumb.onclick=()=>{
          const hide=mode==='reference' && reference===id;
          reference=comparison=id;
          setMode(hide?'fit':'reference');
        };
        remove.setAttribute('aria-label','Remove '+title);
        remove.onclick=()=>{ try {link.removeRef(id);} catch(e) {report(e);} };
        const role=box.querySelector('select'),note=box.querySelector('input');
        role.setAttribute('aria-label','Role for '+title);
        note.setAttribute('aria-label','Notes for '+title);
        role.replaceChildren(...roles.map(r=>new Option(r,r)));
        role.onchange=()=>{
          link.updateRef(id,{role:role.value});
          if (mode==='reference' || mode==='split') setMode(mode);
        };
        note.oninput=()=>link.updateRef(id,{notes:note.value});
        return box;
      }));
      if (mode==='reference' || mode==='split') setMode(mode);
    }
    state.refs.forEach((r,i)=>{
      const box=$('cxRefs').children[i];
      const role=box.querySelector('select'),note=box.querySelector('input');
      role.value=r.role;
      if (note.value!==r.notes) note.value=r.notes;
      role.disabled=note.disabled=box.querySelector('.cxRemove').disabled=isLocked() || importing;
    });
    $('cxRefCount').textContent=state.refs.length+' / 4';
    $('cxRefHint').hidden=state.refs.length>0 || isLocked();
    $('cxAdd').hidden=isLocked();
    $('cxAdd').disabled=importing || state.refs.length>=4;
    $('cxAdd').textContent=importing?'Loading…':'+ Add photos';
  }
  async function addFiles(items) {
    if (isLocked() || importing) return;
    const id=cycle;
    importing=true;
    draw();
    const failed=[];
    try {
      for (const file of items) {
        if (cycle!==id) return;
        if (state.refs.length===4) {failed.push('Four references maximum.');break;}
        try { await link.addRef(file); } catch(error) { failed.push(error.message); }
      }
    } finally {
      if (cycle===id) {
        importing=false;
        draw();
        if (failed.length) say([...new Set(failed)].join(' '),true);
      }
    }
  }
  $('cxAdd').onclick=()=>$('cxFiles').click();
  $('cxFiles').onchange=e=>{
    const files=Array.from(e.target.files);
    e.target.value='';
    addFiles(files);
  };
  panel.ondragover=e=>{
    if (!e.dataTransfer.types.includes('Files')) return;
    e.preventDefault();
    if (!isLocked()) panel.classList.add('cxDropping');
  };
  panel.ondragleave=e=>{ if (!panel.contains(e.relatedTarget)) panel.classList.remove('cxDropping'); };
  panel.ondrop=e=>{
    e.preventDefault();
    panel.classList.remove('cxDropping');
    if (isLocked()) return say('Stop sharing before adding references.',true);
    showTab('Brief');
    addFiles(Array.from(e.dataTransfer.files));
  };
  const fields={intent:'cxIntent',protect:'cxProtect',feedback:'cxFeedback'};
  for (const [key,id] of Object.entries(fields)) $(id).oninput=()=>link.brief({[key]:$(id).value});

  function draw() {
    if (!panel.open || !state) return;
    const v=item(state.selected), available=!!v && !loading;
    const draft=available && v!==state.current;
    const active=isLive(), locked=isLocked();
    $('cxStatus').textContent=({live:'Sharing',starting:'Connecting…',offline:'Disconnected',
      idle:'Private',loading:'Loading…',applying:'Applying…'})[state.status] || 'Private';
    $('cxStatus').classList.toggle('live',active);
    $('cxStop').hidden=!active;
    $('cxStop').disabled=committing;
    $('cxStart').disabled=locked || importing || !available || state.busy;
    $('cxReset').disabled=loading || committing || importing;
    $('cxClose').disabled=committing;
    $('cxStart').textContent=state.status==='starting'?'Connecting…':'Share this photo';
    $('cxPrivacy').hidden=active;
    $('cxPrompt').hidden=!active;
    $('cxFields').disabled=locked;
    $('cxReviewTab').disabled=!state.drafts.length;
    $('cxReviewTab').textContent=state.drafts.length?'Review · '+state.drafts.length:'Review';
    applyButtons();
    $('cxFeedback').disabled=committing;
    $('cxBefore').disabled=$('cxDiff').disabled=!draft;
    $('cxSplit').disabled=!available || !(state.refs.length || state.drafts.length);
    $('cxDetail').disabled=$('cxFit').disabled=!available;
    $('cxCommand').textContent=state.setup || 'Setup command unavailable';
    $('cxCommandCopy').disabled=!state.setup;
    $('cxExecutable').textContent=state.command || 'Unavailable';
    $('cxArgs').textContent=(state.args || []).join('\n');
    for (const [key,id] of Object.entries(fields)) {
      const input=$(id);
      if (input.value!==(state[key] || '')) input.value=state[key] || '';
    }
    const selectChanged=selected!==state.selected;
    refs();
    history();
    changes(v);
    if (!available) {
      $('cxCompare').hidden=$('cxCompareMenu').hidden=$('cxPrimary').hidden=true;
      noticeBusy(loading?'Preparing the current edit…':'Preview unavailable');
    } else if (selectChanged || $('cxPrimary').hidden) {
      selected=state.selected;
      if (draft && tab!=='Setup' && !panel.querySelector('textarea:focus,input:focus')) showTab('Review');
      setMode(mode==='split'?'split':'fit');
    }
    if (tab==='Review' && !state.drafts.length) showTab('Brief');
    promptText();
    if (lastState!==state.message || !errorText) say();
    lastState=state.message;
  }
  link.subscribe(next=>{state=next;draw();});
  async function run(action) {
    const id=cycle;
    say();
    try {await action();}
    catch(e) {if (id===cycle) report(e);}
    finally {if (id===cycle) draw();}
  }
  $('cxStart').onclick=()=>run(()=>link.start());
  $('cxStop').onclick=()=>run(()=>link.stop());
  function resetButton() {
    resetting=false;
    $('cxReset').textContent='Clear';
    $('cxReset').classList.remove('cxConfirm');
  }
  $('cxReset').onblur=()=>{ if (resetting) {resetButton();say();} };
  $('cxReset').onclick=()=>{
    if (!resetting) {
      resetting=true;
      $('cxReset').textContent='Confirm clear';
      $('cxReset').classList.add('cxConfirm');
      say('Clear the brief, references and drafts and stop sharing?',true);
      return;
    }
    resetButton();
    run(async()=>{
      await link.clear();
      showTab('Brief');
      setMode('fit');
      say('Brief and versions cleared.');
    });
  };
  async function apply(copy) {
    const id=state.selected;
    committing=true;
    draw();
    say('Applying adjustments…');
    try {
      if (await link.apply(id,copy)) {
        panel.close();
        notify(copy?'Codex edit applied to a new virtual copy.':'Codex edit applied. Undo restores the previous edit.');
      }
    } catch(e) { report(e); }
    finally {committing=false;draw();}
  }
  $('cxApply').onclick=()=>apply(false);
  $('cxCopy').onclick=()=>apply(true);
  $('cxClose').onclick=()=>panel.close();
  panel.oncancel=e=>{if (committing) e.preventDefault();};
  panel.onclose=()=>{
    ++cycle;
    ++inspecting;
    panel.classList.remove('cxDropping');
    for (const image of panel.querySelectorAll('img')) image.removeAttribute('src');
    $('cxRefs').replaceChildren();
    $('cxStrip').replaceChildren();
    link.close().catch(e=>notify(e.message,true));
  };
  panel.onkeydown=e=>{
    if (committing || e.ctrlKey || e.altKey || e.metaKey || e.target.matches('input,textarea,select')) return;
    const key=e.key.toLowerCase();
    const target=({'s':'cxSplit','d':'cxDiff','f':'cxFit','\\':'cxBefore'})[key];
    if (target && !e.repeat) { e.preventDefault();$(target).click(); }
    if (key==='arrowleft' || key==='arrowright') {
      const list=[...$('cxStrip').children];
      const i=list.findIndex(b=>b.dataset.version===state.selected);
      const button=list[i+(key==='arrowleft'?-1:1)];
      if (button) {e.preventDefault();button.click();button.focus();}
    }
  };
  $('codexOpen').onclick=async()=>{
    if (frame.hidden || busy || !edgeValid()) return;
    const id=++cycle;
    selected=lastRefs=lastHistory=lastDraft=lastState=reference=comparison=null;
    loading=true;
    mode='fit';
    errorText='';
    focus=[.5,.5];
    importing=committing=false;
    resetButton();
    panel.showModal();
    showTab('Brief');
    draw();
    try {
      await link.open();
      if (id===cycle && state.drafts.length) showTab('Review');
    } catch(e) { if(id===cycle) report(e); }
    finally {
      if (id===cycle) {loading=false;draw();}
    }
  };
})();
