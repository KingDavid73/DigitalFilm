// The Vignette amount above this panel remains the optical correction.
const lensDefaults = {
  vignette_midpoint:50, vignette_roundness:0, vignette_feather:50, vignette_protect:0,
  post_vignette:0, post_midpoint:50, post_roundness:0, post_feather:50,
  defringe_purple:0, defringe_green:0, glare:0
};

function initLensTools() {
  const host = $('lensTools');
  host.innerHTML = `
    <details id="lensCorrections">
      <summary>Lens corrections<span id="lensCorrectionState" class="mono"></span></summary>
      <div id="lensControls">
        <div id="lensTabs" class="segment" role="group" aria-label="Lens corrections">
          <button aria-controls="lensShape">Vignette</button>
          <button aria-controls="lensCleanup">Cleanup</button>
          <button aria-controls="lensPost">Post-crop</button>
        </div>
        <div id="lensShape">
          <p>Use Vignette above for the amount. The center stays fixed when you crop.</p>
          <div id="shapeControls"></div>
        </div>
        <div id="lensCleanup">
          <p id="cleanupHint">Reduce color fringes on high-contrast edges. Check at 100%. Cut glare to deepen hazy shadows.</p>
          <fieldset id="cleanupControls" aria-label="Visible light cleanup"></fieldset>
        </div>
        <div id="lensPost">
          <p>Darken or brighten the edges of the final crop independently of the lens correction.</p>
          <div id="postControls"></div>
        </div>
        <div id="lensActions" class="row spread">
          <button id="lensDiff" aria-pressed="false" title="Compare Vignette, Cleanup and Post-crop together at 6×">6× diff · all</button>
          <button id="lensReset" class="plain">Reset tab</button>
        </div>
      </div>
    </details>`;
  const tabs = Array.from($('lensTabs').children);
  const fields = {
    lensShape:['vignette','vignette_midpoint','vignette_roundness','vignette_feather','vignette_protect'],
    lensCleanup:['defringe_purple','defringe_green','glare'],
    lensPost:['post_vignette','post_midpoint','post_roundness','post_feather']
  };
  let tab = 'lensShape', proof = false;
  const cleanupHint = $('cleanupHint').textContent;

  function adjust(id, key, label, hint, min=0, max=100, unit='%', step=1, digits=0) {
    slider($(id),key,label,min,max,step,lensDefaults[key],unit,digits,hint);
  }
  function shape(id, key) {
    adjust(id,key+'_midpoint','Midpoint','Move the transition closer to the center or farther toward the edges');
    adjust(id,key+'_roundness','Roundness','Left follows the frame. Right creates a circle.',-100);
    adjust(id,key+'_feather','Feather','Soften the transition from the center to the edges');
  }
  shape('shapeControls','vignette');
  adjust('shapeControls','vignette_protect','Protection','Reduce strong corner lifts to limit noise. Applies only to positive Vignette values.');
  adjust('cleanupControls','defringe_purple','Purple fringe','Reduce purple fringing on bright edges');
  adjust('cleanupControls','defringe_green','Green fringe','Reduce green fringing on bright edges');
  adjust('cleanupControls','glare','Cut glare','Reduce a neutral veil over shadows and midtones');
  adjust('postControls','post_vignette','Amount','Darken or brighten the corners of the crop',-2,2,'EV',.05,2);
  shape('postControls','post');

  function sync() {
    $('cleanupControls').disabled = edit.infrared;
    $('cleanupHint').textContent = edit.infrared ?
      'Cleanup is unavailable in 590 nm IR to preserve sensor colors.' : cleanupHint;
    const protect = $('vignette_protectSlider').closest('.slider');
    for (const input of protect.querySelectorAll('input')) input.disabled = edit.vignette <= 0;
    for (const button of tabs) {
      const id = button.getAttribute('aria-controls');
      button.setAttribute('aria-pressed',id===tab);
      button.classList.toggle('hasEdits',fields[id].some(key => edit[key]!==defaults[key]));
      $(id).hidden = id!==tab;
    }
    const active = edit.vignette || edit.post_vignette || (!edit.infrared && fields.lensCleanup.some(k => edit[k]));
    $('lensCorrectionState').textContent = active ? 'On' : '';
    pressed('lensDiff',proof);
  }
  function endProof() {
    if (!proof) return false;
    proof = false;
    pressed('lensDiff',false);
    schedule(0);
    return true;
  }
  function preview(settings) {
    if (proof && !settings.before && !$('lightPanel').hidden && !$('generalLight').hidden)
      settings.difference = 'lens';
  }
  for (const button of tabs) {
    button.onclick = () => {
      tab = button.getAttribute('aria-controls');
      sync();
    };
  }
  $('lensTabs').onkeydown = event => {
    if (!['ArrowLeft','ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    const offset = event.key==='ArrowRight' ? 1 : -1;
    const next = tabs[(tabs.indexOf(event.target) + tabs.length + offset) % tabs.length];
    next.focus();
    next.click();
  };
  $('lensDiff').onclick = () => {
    proof = !proof;
    sync();
    setView(view,false);
  };
  $('lensReset').onclick = () => {
    for (const key of fields[tab]) edit[key] = defaults[key];
    refreshSliders.forEach(update => update());
    endProof();
    sync();
    setView(view,false);
  };
  $('lensCorrections').ontoggle = () => {
    if ($('lensCorrections').open) $('lensCorrections').scrollIntoView({block:'nearest'});
    else endProof();
  };
  // Update status indicators after a range, a numeric entry or a slider reset.
  for (const type of ['input','change','dblclick']) host.addEventListener(type, sync);
  sync();
  return {sync,preview,endProof};
}
