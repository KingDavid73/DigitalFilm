// This window owns the decision to share an image and to apply a proposal.
// The assistant can suggest revisions while the window keeps the editor inert.
(() => {
  const link=codexLink;
  const panel=document.createElement('dialog');
  panel.id='codexPanel';
  panel.setAttribute('aria-labelledby','cxTitle');
  panel.innerHTML=`
    <div id="cxHead" class="row">
      <h2 id="cxTitle">Edit with ChatGPT</h2>
      <span id="cxStatus" role="status">Signed out</span>
      <button id="cxSignOut" class="plain" hidden>Sign out</button>
      <button id="cxStop" hidden>Stop sharing</button>
      <div id="cxClient" class="segment" role="group" aria-label="Edit here or use an external client">
        <button id="cxNative" aria-pressed="true">ChatGPT</button>
        <button id="cxExternal" aria-pressed="false" title="Connect another local Codex client">External Codex</button>
      </div>
      <button id="cxSetup" aria-pressed="false" aria-controls="cxSetupPane" hidden>Set up</button>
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
          <button id="cxMark" aria-pressed="false" title="Drag an oval over a part of the photograph">Mark area</button>
          <span id="cxClip" class="mono" title="Pixels clipped in any output channel"></span>
        </div>
        <div id="cxStage">
          <figure id="cxCompare" hidden><img draggable="false" alt=""><figcaption></figcaption></figure>
          <figure id="cxPrimary" hidden><img draggable="false" alt=""><div id="cxAreaOverlay" aria-hidden="true" hidden></div><figcaption></figcaption></figure>
          <span id="cxWorking" role="status" hidden></span>
        </div>
        <div id="cxBar">
          <label id="cxCompareMenu" class="row" hidden>Compare with <select id="cxAgainst"></select></label>
          <div id="cxStrip" role="group" aria-label="Preview history"></div>
        </div>
      </div>
      <div id="cxRail">
       <div id="cxSide">
        <div id="cxNav" class="segment" role="group" aria-label="Edit and review">
          <button id="cxBriefTab" aria-controls="cxBriefPane">Brief</button>
          <button id="cxReviewTab" aria-controls="cxReviewPane">Review</button>
          <button id="cxHistoryTab" aria-controls="cxHistoryPane">Chat</button>
        </div>
        <div id="cxBriefPane">
          <fieldset id="cxFields">
            <label for="cxIntent">How should the photo feel?</label>
            <textarea rows="3" maxlength="1500" id="cxIntent" placeholder="Where should your eye go first? Describe the light, colors or mood you have in mind."></textarea>
            <div id="cxIdeas" role="group" aria-label="Start with an idea">
              <button type="button">Soft portrait</button>
              <button type="button">Evening glow</button>
              <button type="button">More depth</button>
            </div>
            <label for="cxProtect">What should stay the same? <span class="muted">Optional</span></label>
            <textarea rows="2" maxlength="600" id="cxProtect" placeholder="Snow detail, natural greens and the existing grain"></textarea>
          </fieldset>
          <div class="row spread" id="cxRefHead">
            <strong>Reference photos <span id="cxRefCount" class="muted"></span></strong>
            <button id="cxAdd" title="Add JPEG, PNG, WebP, TIFF or RAW files up to 512 MiB each">+ Add photos</button>
            <input id="cxFiles" type="file" multiple accept=".jpg,.jpeg,.webp,.png,.tif,.tiff" hidden>
          </div>
          <p id="cxRefHint" class="muted">Drop up to four images here. Choose what to borrow from each one.</p>
          <div id="cxRefs"></div>
        </div>
        <div id="cxReviewPane" hidden>
          <div class="row spread">
            <h3 id="cxReviewTitle"></h3>
            <button id="cxPin" aria-pressed="false" title="Pin one draft per photo. In Sessions, select “Include edit briefs and pinned drafts” to save it.">Pin draft</button>
          </div>
          <p id="cxReason"></p>
          <p id="cxSummary"></p>
          <details id="cxChanges">
            <summary>Proposed adjustments</summary>
            <dl id="cxValues"></dl>
          </details>
        </div>
        <div id="cxHistoryPane" hidden>
          <div id="cxMessages" aria-label="Conversation about this photo"></div>
        </div>
        <div id="cxReply" hidden>
          <label for="cxFeedback">What would you change?</label>
          <textarea rows="3" maxlength="800" id="cxFeedback" placeholder="Keep that light, but give the foreground less attention."></textarea>
          <p id="cxExternalHint" class="muted">Notes don’t start a new pass. Ask Codex to read them and refine this version.</p>
        </div>
        <div id="cxAreas" hidden>
          <div class="row spread"><strong>Marked areas <span id="cxAreaCount" class="muted"></span></strong><button id="cxAreaAdd">+ Mark area</button></div>
          <p class="muted" id="cxAreaHelp">Drag an oval around a part of the photo, then describe the change. Marked areas guide the edit and never appear in exports.</p>
          <div id="cxAreaNotes"></div>
        </div>
        <div id="cxConnect" hidden>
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
       <div id="cxActions">
         <div id="cxError" role="alert" hidden></div>
         <div id="cxLogin">
           <p id="cxPlanInfo">Use your ChatGPT plan or credits for editing. Signing in keeps the photo private until you request a draft.</p>
           <div class="row" id="cxAccountRow" hidden>
             <select id="cxAccounts" aria-label="Choose a ChatGPT account"></select>
             <button class="plain" id="cxForget" title="Remove this saved account from this computer">Forget</button>
           </div>
           <button id="cxSignIn" data-oai-siwc-button>Continue with ChatGPT</button>
         </div>
         <div id="cxLoggingIn" hidden>
           <p role="status">Finish signing in and allowing plan use in your browser.</p>
           <button id="cxCancelLogin">Cancel sign-in</button>
         </div>
         <div id="cxSend" hidden>
           <div class="row spread" id="cxPlan">
             <span>Using ChatGPT plan</span>
             <a href="https://chatgpt.com/settings/usage" target="_blank" rel="noopener noreferrer">Manage usage</a>
           </div>
           <div class="row" id="cxModelRow" hidden>
             <label for="cxModels">Model</label>
             <select id="cxModels"></select>
             <button id="cxRefreshModels" title="Refresh available models">Refresh</button>
           </div>
           <p id="cxDisclosure">Send previews, references, settings and notes to ChatGPT. Your original stays here.</p>
           <p id="cxProgress" role="status" hidden></p>
           <button id="cxDevelop" class="primary" aria-describedby="cxDisclosure">Develop draft</button>
           <button id="cxCancelTurn" hidden>Stop</button>
         </div>
       </div>
      </div>
    </div>
    <div class="row" id="cxFoot">
      <span id="cxNotice" role="status"></span>
      <button id="cxReset" class="plain" title="Stop sharing and remove this brief, its references and proposed edits">Clear</button>
      <button id="cxApply">Apply</button>
      <button id="cxCopy" class="primary">Apply to virtual copy</button>
    </div>
    <dialog id="cxWelcome" aria-labelledby="cxWelcomeHeading" aria-describedby="cxWelcomeBody">
      <h2 id="cxWelcomeHeading">You’re using your ChatGPT plan</h2>
      <p id="cxWelcomeBody">Eligible AI requests use your ChatGPT plan or credits. You can <a href="https://chatgpt.com/settings/usage" target="_blank" rel="noopener noreferrer">manage usage</a> in ChatGPT settings.</p>
      <button id="cxGotIt" class="primary" autofocus>Got it</button>
    </dialog>`;
  document.body.append(panel);

  const roles=['Overall','Color','Lighting','Mood','Composition','Texture'];
  const tabs=['Brief','Review','Setup','History'];
  let state, tab='Brief', mode='fit', selected, reference, focus=[.5,.5], comparison;
  let external=false, authBusy=false, lastChat, turnInProgress=false, forgetting=false;
  let lastAccount, welcomeAccount, previousCount;
  let inspecting=0, cycle=0, loading=false, committing=false, importing=false;
  let lastRefs, lastHistory, lastDraft, lastState, errorText='', resetting=false;
  const item=id=>[state.current,...state.drafts].find(v=>v?.id===id);
  const isLive=()=>state.status==='live';
  const running=()=>state.status==='native' || Boolean(state.native?.running);
  const isLocked=()=>isLive() || running() || loading || state.status==='starting' || committing;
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
    $('cxConnect').hidden=!external || tab==='Setup';
    updateAreas();
    $('cxNav').hidden=tab==='Setup';
    $('cxReply').hidden=tab!=='Review' && tab!=='History';
    $('cxSide').scrollTop=0;
    if (tab==='History') $('cxSide').scrollTop=$('cxSide').scrollHeight;
    promptText();
  }
  function promptText() {
    const version=item(state.selected);
    const refine=tab==='Review' && version && version!==state.current;
    $('cxAsk').textContent=refine ?
      'Use Digital Film to refine draft '+version.id+'. Read my latest feedback, inspect the result and present the version that best matches the brief.' :
      'Use Digital Film to read my brief and references. Preview a first pass, inspect the result, refine the light and color where needed and present your best version.';
  }
  for (const key of ['Brief','Review','History']) $('cx'+key+'Tab').onclick=()=>showTab(key);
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
      if (marking || suppressClick) return;
      const rect=image.getBoundingClientRect();
      focus=[(e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height].map(v=>Math.max(0,Math.min(1,+v.toFixed(5))));
      setMode('detail');
    } : null;
    box.hidden=false;
  }
  const areaBox=$('cxAreaOverlay'), areaImage=$('cxPrimary').querySelector('img');
  let marking=false, drag=null, pending=null, suppressClick=false, lastShapes='';
  function stopMarking() {
    marking=false;drag=null;pending=null;
    areaImage.classList.remove('cxMarking');
    pressed('cxMark',false);
  }
  function areaLocked() {
    return !state?.current || running() || loading || committing || state.busy || state.status==='starting';
  }
  const shapes=()=>state?.regions || [];
  function bounds() {
    const image=areaImage.getBoundingClientRect(), parent=$('cxPrimary').getBoundingClientRect();
    return {left:image.left-parent.left,top:image.top-parent.top,width:image.width,height:image.height};
  }
  function paintAreas() {
    if (!panel.open || mode!=='fit' || !state?.current || areaImage.hidden || $('cxPrimary').hidden) {
      areaBox.hidden=true;return;
    }
    const r=bounds();
    areaBox.hidden=!(r.width && r.height && (shapes().length || pending));
    if (areaBox.hidden) return;
    Object.assign(areaBox.style,{left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'});
    areaBox.replaceChildren();
    for (const [i,a] of [...shapes(),...(pending?[pending]:[])].entries()) {
      const oval=document.createElement('div');
      oval.className='cxOval';
      Object.assign(oval.style,{left:a.x*100+'%',top:a.y*100+'%',width:a.w*100+'%',height:a.h*100+'%'});
      const badge=document.createElement('span');
      badge.textContent=String(i+1);
      oval.append(badge);areaBox.append(oval);
    }
  }
  function updateAreas() {
    if (!state || !panel.open) return;
    const list=shapes(), locked=areaLocked();
    if (locked && marking) stopMarking();
    $('cxMark').disabled=locked || list.length>=12;
    $('cxAreaAdd').disabled=$('cxMark').disabled;
    $('cxAreas').hidden=tab==='Setup' || !state.current;
    $('cxAreaCount').textContent=list.length?list.length+'/12':'';
    $('cxAreaHelp').textContent=marking?'Drag to draw an oval. Release to add its note. Esc cancels.':
      'Drag an oval around a part of the photo, then describe the change. Marked areas guide the edit and never appear in exports.';
    const signature=JSON.stringify(list.map(({x,y,w,h})=>[x,y,w,h]));
    const root=$('cxAreaNotes');
    if (signature!==lastShapes || root.children.length!==list.length) {
      lastShapes=signature;
      root.replaceChildren(...list.map((a,i)=>{
        const row=document.createElement('div');row.className='cxAreaNote';
        const head=document.createElement('div');head.className='row spread';
        const name=document.createElement('label');name.htmlFor='cxAreaNote'+i;name.textContent='Area '+(i+1);
        const del=document.createElement('button');del.textContent='Remove';del.type='button';
        del.setAttribute('aria-label','Remove area '+(i+1));
        del.onclick=()=>run(()=>link.regions(shapes().filter((_,j)=>j!==i)));
        head.append(name,del);
        const note=document.createElement('textarea');note.id='cxAreaNote'+i;note.rows=2;note.maxLength=320;
        note.placeholder='What should change here?';note.value=a.note;
        note.oninput=()=>run(()=>link.regions(shapes().map((r,j)=>j===i?{...r,note:note.value}:r)));
        row.append(head,note);return row;
      }));
    }
    [...root.children].forEach((row,i)=>{
      const note=row.querySelector('textarea');
      if (note.value!==list[i].note) note.value=list[i].note;
      note.disabled=row.querySelector('button').disabled=locked;
    });
    paintAreas();
  }
  async function startMarking() {
    if (marking) {stopMarking();updateAreas();return;}
    if (areaLocked() || shapes().length>=12) return;
    if (tab==='Setup') showTab('Brief');
    await setMode('fit');
    marking=true;pressed('cxMark',true);areaImage.classList.add('cxMarking');
    updateAreas();say('Draw an oval on the photo to add a targeted instruction.');
  }
  $('cxMark').onclick=$('cxAreaAdd').onclick=()=>run(startMarking);
  const point=e=>{
    const r=areaImage.getBoundingClientRect();
    return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))];
  };
  areaImage.addEventListener('pointerdown',e=>{
    if (!marking || e.button!==0 || areaLocked()) return;
    e.preventDefault();drag=point(e);areaImage.setPointerCapture(e.pointerId);
  });
  areaImage.addEventListener('pointermove',e=>{
    if (!drag) return;
    const [x,y]=point(e),[a,b]=drag;
    pending={x:Math.min(x,a),y:Math.min(y,b),w:Math.abs(x-a),h:Math.abs(y-b)};
    paintAreas();
  });
  areaImage.addEventListener('pointercancel',()=>{drag=pending=null;paintAreas();});
  areaImage.addEventListener('pointerup',e=>{
    if (!drag) return;
    const [a,b]=drag,[x,y]=point(e);
    const rect={x:Math.min(a,x),y:Math.min(b,y),w:Math.abs(a-x),h:Math.abs(b-y),note:''};
    drag=pending=null;
    suppressClick=true;setTimeout(()=>suppressClick=false,0);
    if (rect.w<.008 || rect.h<.008) {paintAreas();return;}
    stopMarking();
    run(()=>{
      const index=shapes().length;link.regions([...shapes(),rect]);
      const field=$('cxAreaNote'+index);field.scrollIntoView({block:'nearest'});field.focus();
    });
  });
  new ResizeObserver(paintAreas).observe(areaImage);
  areaImage.addEventListener('load',paintAreas);
  function clipping(result) {
    const rate=counts=>counts?.[4] ? (100*counts[3]/counts[4]).toFixed(2)+'%' : '';
    $('cxClip').textContent=result?.highs && result.lows?'High '+rate(result.highs)+' · Low '+rate(result.lows):'';
  }
  function applyButtons() {
    const disabled=!state.current || state.selected==='current' || mode==='reference' || mode==='before' ||
      state.busy || committing || loading || importing || state.status==='starting' || running();
    $('cxApply').disabled=$('cxCopy').disabled=disabled;
  }
  async function setMode(next) {
    const sequence=++inspecting, version=item(state.selected);
    if (!version) return;
    const draft=version!==state.current;
    if (next==='difference' && !draft || next==='before' && !draft) next='fit';
    if (next==='reference' && !state.refs.some(r=>r.id===reference)) next='fit';
    mode=next;
    if (next!=='fit') stopMarking();
    updateAreas();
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
    const ids=list.map(v=>v.id+!!v.pinned).join('|')+' '+state.recommended;
    if (lastHistory!==ids) {
      lastHistory=ids;
      $('cxStrip').replaceChildren(...list.map((version,i)=>{
        const b=document.createElement('button'), thumb=new Image(), title=document.createElement('span');
        thumb.src=version.jpeg;
        thumb.alt='';
        const pick=version.id===state.recommended;
        title.textContent=(pick?'★ ':'')+(version.pinned?'◆ ':'')+label(version);
        b.title=(pick?'Recommended · ':'')+(version.pinned?'Pinned · ':'')+label(version);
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
      button.disabled=committing || running();
      if (on && selected!==state.selected) {
        const strip=$('cxStrip');
        const offset=button.getBoundingClientRect().left-strip.getBoundingClientRect().left;
        if (offset<0 || offset+button.offsetWidth>strip.clientWidth) strip.scrollLeft+=offset-8;
      }
    }
  }
  function changes(version) {
    const draft=version && version!==state.current;
    $('cxPin').hidden=!draft;
    $('cxPin').disabled=running() || committing;
    $('cxPin').textContent=version?.pinned?'Unpin':'Pin draft';
    pressed('cxPin',Boolean(version?.pinned));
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
      else if (key==='studio') {
        // A refinement can change just the hue or strength of an existing light.
        const setup={...studioDefaults,...edit.studio,...val};
        row('Studio',setup.amount ? [setup.style,setup.side,setup.amount+'%'].join(' · ') : 'Off');
        for (const light of ['key','rim']) {
          if (!setup.amount || (light==='rim' && !setup.rim)) continue;
          const temp=light+'_temperature', strength=light+'_gel_strength';
          if (setup[temp]!==studioDefaults[temp] || val[temp]!=null)
            row(friendly(temp),setup[temp]+' K');
          if (setup[strength] || val[strength]!=null)
            row(friendly(light)+' gel',setup[strength] ? setup[light+'_gel_hue']+'° at '+setup[strength]+'%' : 'Off');
        }
      } else row(friendly(key),Array.isArray(val)?val.map(v=>Array.isArray(v)?v.join(' / '):v).join(' · '):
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
    if (isLocked()) return say('Finish the current request before adding references.',true);
    showTab('Brief');
    addFiles(Array.from(e.dataTransfer.files));
  };
  const fields={intent:'cxIntent',protect:'cxProtect',feedback:'cxFeedback'};
  for (const [key,id] of Object.entries(fields)) $(id).oninput=()=>link.brief({[key]:$(id).value});
  const ideas=[
    'Bring my eye to the face with soft light. Keep skin texture and let the background fade gently.',
    'Make this feel like a long summer evening. Give the highlights a warm glow and keep the shadows cool.',
    'Draw my eye through the scene. Deepen the foreground and bring out the light in the distance.'
  ];
  [...$('cxIdeas').children].forEach((b,i)=>{
    b.title=ideas[i];
    b.onclick=()=>{
      const field=$('cxIntent');
      link.brief({intent:[field.value.trim(),ideas[i]].filter(Boolean).join(' ').slice(0,field.maxLength)});
      field.focus();
      field.setSelectionRange(field.value.length,field.value.length);
    };
  });

  function switchClient(useExternal) {
    if (isLocked() || authBusy || state.native?.state==='signing_in') return;
    external=useExternal;
    showTab(state.selected==='current'?'Brief':'Review');
    say();
    draw();
  }
  $('cxExternal').onclick=()=>switchClient(true);
  $('cxNative').onclick=()=>switchClient(false);
  $('cxPin').onclick=()=>run(async()=>{
    await link.pin(state.selected);
    if (item(state.selected)?.pinned) say('One draft pinned. In Sessions, select “Include edit briefs and pinned drafts” to save it.');
  });
  function accountAction(action) {
    if (authBusy || isLocked()) return;
    authBusy=true;
    draw();
    return run(async()=>{
      try { await action(); }
      finally { authBusy=false; }
    });
  }
  $('cxSignIn').onclick=()=>accountAction(()=>link.signIn($('cxAccounts').value || null));
  $('cxSignOut').onclick=()=>accountAction(()=>link.signOut());
  $('cxCancelLogin').onclick=()=>accountAction(()=>link.cancelLogin());
  $('cxModels').onchange=e=>{
    const model=e.target.value;
    accountAction(()=>link.selectModel(model));
  };
  $('cxRefreshModels').onclick=()=>accountAction(()=>link.refreshModels());
  const resetForget=()=>{
    forgetting=false;
    $('cxForget').textContent='Forget';
  };
  $('cxForget').onblur=resetForget;
  $('cxAccounts').onchange=()=>{
    resetForget();
    $('cxForget').hidden=!$('cxAccounts').value || $('cxAccounts').value===state.native?.active;
  };
  $('cxForget').onclick=()=>{
    if (!forgetting) {
      forgetting=true;
      $('cxForget').textContent='Confirm';
      return;
    }
    resetForget();
    const id=$('cxAccounts').value;
    if (id) accountAction(()=>link.forget(id));
  };
  $('cxGotIt').onclick=()=>$('cxWelcome').close();
  $('cxWelcome').onclose=()=>{
    if (state.native?.welcome) run(()=>link.acknowledgePlan());
  };
  $('cxDevelop').onclick=()=>run(async()=>{
    if (!state.intent.trim() && !state.feedback.trim() && !state.refs.length && !state.regions.some(r=>r.note.trim())) {
      showTab('Brief');
      $('cxIntent').focus();
      say('Describe a change, choose an idea or add a reference photo.',true);
      return;
    }
    await link.develop();
  });
  $('cxCancelTurn').onclick=()=>run(()=>link.cancelTurn());

  function chooseOptions(select,items,value) {
    // Keep focus intact while a login or model response is arriving.
    const signature=JSON.stringify(items);
    if (select.dataset.options!==signature) {
      select.dataset.options=signature;
      select.replaceChildren(...items.map(([id,label])=>new Option(label,id)));
    }
    if (value!=null && select.value!==value) select.value=value;
  }
  function chat(native) {
    const entries=native.history || [];
    $('cxHistoryTab').hidden=external;
    $('cxHistoryTab').disabled=!entries.length;
    const signature=JSON.stringify(entries);
    if (signature===lastChat) return;
    lastChat=signature;
    const log=$('cxMessages');
    log.replaceChildren(...entries.map(({role,text})=>{
      const box=document.createElement('div'), author=document.createElement('strong'), words=document.createElement('p');
      const mine=role==='user';
      box.className=mine?'cxYou':'cxGPT';
      author.textContent=mine?'You':'ChatGPT';
      words.textContent=text;
      box.append(author,words);
      return box;
    }));
    if (tab==='History') {
      if (entries.length) $('cxSide').scrollTop=$('cxSide').scrollHeight;
      else showTab('Brief');
    }
  }
  function assistant(available,draft) {
    const native=state.native || {}, live=running();
    const login=native.state==='signing_in', connected=native.state==='connected';
    const locked=isLocked() || authBusy || importing;
    const accounts=native.accounts || [], models=native.models || [];
    const account=accounts.find(a=>a.id===native.active);
    $('cxClient').querySelectorAll('button').forEach(b=>b.disabled=locked || login);
    pressed('cxExternal',external);
    pressed('cxNative',!external);
    $('cxTitle').textContent=external?'Edit with Codex':'Edit with ChatGPT';
    $('cxSetup').hidden=!external;
    $('cxConnect').hidden=!external || tab==='Setup';
    updateAreas();
    $('cxExternalHint').hidden=!external;
    $('cxActions').hidden=external || loading;
    $('cxSignOut').hidden=external || login || !(connected || native.active);
    $('cxSignOut').disabled=locked;
    $('cxIdeas').hidden=!!state.intent.trim() || isLocked();
    $('cxHistoryTab').hidden=external;
    if (external) return;
    const status=$('cxStatus');
    status.textContent=loading?'Loading…':live?'Working…':login?'Signing in…':connected?(account?.label || 'Signed in'):native.active?'Reconnect':'Signed out';
    status.title=connected?(account?.label || 'ChatGPT connected'):'';
    status.classList.toggle('live',connected);
    $('cxAccountRow').hidden=!accounts.length;
    const picker=$('cxAccounts');
    chooseOptions(picker,[...accounts.map(a=>[a.id,a.label]),['','Use another account']]);
    if (lastAccount!==native.active && account) picker.value=account.id;
    lastAccount=native.active;
    $('cxForget').hidden=!picker.value || picker.value===native.active;
    $('cxLogin').hidden=connected || login;
    $('cxLoggingIn').hidden=!login;
    $('cxSend').hidden=!connected;
    for (const id of ['cxSignIn','cxCancelLogin','cxAccounts','cxForget','cxModels','cxRefreshModels']) $(id).disabled=locked;
    const message=native.error || (native.state==='error' ? native.message : '');
    $('cxError').textContent=message || '';
    $('cxError').hidden=!message;
    $('cxSend').classList.toggle('cxLimit',/usage limit|quota|credits|rate limit/i.test(message || ''));
    const choices=models.map(m=>[m.slug,m.display_name || m.slug]);
    if (native.model && !choices.some(([slug])=>slug===native.model)) choices.unshift([native.model,native.model]);
    if (!native.model) choices.unshift(['','Choose a model']);
    chooseOptions($('cxModels'),choices,native.model || '');
    $('cxModels').disabled=locked || !models.length;
    $('cxModelRow').hidden=live || (models.length===1 && !!native.model && !message);
    $('cxRefreshModels').hidden=!!native.model && !message;
    $('cxDisclosure').hidden=live;
    $('cxCancelTurn').hidden=$('cxProgress').hidden=!live;
    $('cxProgress').textContent=live?(native.progress || 'Preparing the preview…'):'';
    $('cxDevelop').hidden=live;
    $('cxDevelop').disabled=!connected || !native.model || !available || state.busy || locked;
    $('cxDevelop').textContent=message?'Try again':draft?'Refine draft':state.feedback.trim()?'Send reply':'Develop draft';
    if (native.welcome && connected && !loading && welcomeAccount!==(native.active || 'connected') && !$('cxWelcome').open) {
      welcomeAccount=native.active || 'connected';
      $('cxWelcome').showModal();
    }
    chat(native);
    if (!turnInProgress && live) previousCount=native.history?.length;
    // A clarifying question can arrive without a new rendered version.
    const latest=native.history?.at(-1);
    if (turnInProgress && !live && !message && latest?.role==='assistant' &&
        native.history.length>previousCount && (!draft || latest.text!==state.summary)) showTab('History');
    turnInProgress=live;
  }

  function draw() {
    if (!panel.open || !state) return;
    const v=item(state.selected), available=!!v && !loading;
    const draft=available && v!==state.current;
    const active=isLive(), locked=isLocked();
    if (external) {
      $('cxStatus').textContent=({live:'Sharing',starting:'Connecting…',offline:'Disconnected',
        idle:'Private',loading:'Loading…',applying:'Applying…'})[state.status] || 'Private';
      $('cxStatus').title='';
      $('cxStatus').classList.toggle('live',active);
    }
    assistant(available,draft);
    $('cxStop').hidden=!active;
    $('cxStop').disabled=committing;
    $('cxStart').disabled=locked || importing || !available || state.busy;
    $('cxReset').disabled=loading || committing || importing || running() || authBusy || state.native?.state==='signing_in';
    $('cxClose').disabled=committing;
    $('cxStart').textContent=state.status==='starting'?'Connecting…':'Share this photo';
    $('cxPrivacy').hidden=active;
    $('cxPrompt').hidden=!active;
    $('cxFields').disabled=locked;
    $('cxApply').hidden=$('cxCopy').hidden=!state.drafts.length;
    $('cxReviewTab').disabled=!state.drafts.length;
    $('cxReviewTab').textContent=state.drafts.length?'Review · '+state.drafts.length:'Review';
    applyButtons();
    $('cxFeedback').disabled=committing || running();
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
    updateAreas();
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
        notify(copy?'Draft applied to a new virtual copy.':'Draft applied. Undo restores the previous edit.');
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
    stopMarking();
    for (const image of panel.querySelectorAll('img')) image.removeAttribute('src');
    $('cxRefs').replaceChildren();
    $('cxStrip').replaceChildren();
    $('cxMessages').replaceChildren();
    link.close().catch(e=>notify(e.message,true));
  };
  panel.onkeydown=e=>{
    if ($('cxWelcome').open) return;
    if (e.key==='Escape' && marking) {e.preventDefault();stopMarking();updateAreas();return;}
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
    selected=lastRefs=lastHistory=lastDraft=lastState=reference=comparison=lastChat=null;
    external=turnInProgress=false;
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
