// These presentation controls stay independent of the selected stock and emulsion size.
const filmEffectDefaults = {
  film_border:'off', border_labels:true, frame_number:1,
  leak_style:'off', leak_amount:55, leak_width:38, leak_side:'left', leak_seed:0,
  roll_side:'off', roll_finish:'burn', roll_cut:25
};

function initFilmEffects() {
  const groups = [[$('filmBorder'),'film_border'],[$('leakStyle'),'leak_style'],[$('rollFinish'),'roll_finish']];
  const leakSide = $('leakSide'), rollSide = $('rollSide');
  const mark = $('borderLabels'), number = $('frameNumber'), seed = $('leakSeed');
  const refresh = [];
  let difference = false;
  function endProof() {
    if (!difference) return;
    difference = false;
    pressed('effectsDiff',false);
    schedule(0);
  }
  $('effectsDiff').onclick = () => {
    difference = !difference;
    pressed('effectsDiff',difference);
    setView(view,false);
  };
  function preview(settings) {
    if (difference && !settings.before) settings.difference = 'effects';
  }
  function sync() {
    const framed = edit.film_border!=='off', leaking = edit.leak_style!=='off';
    const partial = edit.roll_side!=='off';
    const fog = (leaking && edit.leak_amount>0) || partial;
    $('effects').classList.toggle('active',framed || fog);
    $('effectsDiff').disabled = !fog;
    if (!fog) endProof();
    for (const [group,key] of groups)
      for (const button of group.children)
        button.setAttribute('aria-pressed',String(button.dataset.value===edit[key]));
    $('borderSettings').hidden = !framed;
    mark.checked = edit.border_labels;
    $('edgeStock').hidden = !mark.checked;
    $('edgeStock').textContent = edit.base==='film' ? stocks.get(currentProfile().stock)?.name || '' : 'Generic film markings';
    number.disabled = !mark.checked;
    number.value = edit.frame_number;
    $('borderFit').hidden = !framed || view!=='detail';
    $('leakSettings').hidden = !leaking;
    $('leakPosition').hidden = !leaking;
    leakSide.value = edit.leak_side;
    seed.value = edit.leak_seed;
    rollSide.value = edit.roll_side;
    $('rollHint').hidden = partial;
    $('rollSettings').hidden = !partial;
    for (const update of refresh) update();
  }
  function change(patch,showFrame=false) {
    if (showFrame) endProof();
    Object.assign(edit,patch);
    if (showFrame && view==='detail' && edit.film_border!=='off') setView('fit',false);
    else if (before) setView(view,false);
    else schedule(0);
    sync();
  }
  for (const [group,key] of groups) for (const button of group.children) {
    button.onclick = () => {
      const value = button.dataset.value;
      const patch = {[key]:value};
      if (key==='leak_style' && value!=='off' && edit.leak_amount===0)
        patch.leak_amount = filmEffectDefaults.leak_amount;
      change(patch,key==='film_border');
    };
  }
  mark.onchange = () => change({border_labels:mark.checked},true);
  leakSide.onchange = () => change({leak_side:leakSide.value});
  rollSide.onchange = () => change({roll_side:rollSide.value});
  $('newLeak').onclick = () => change({leak_seed:(edit.leak_seed+1)%10000});
  $('resetEffects').onclick = () => change(filmEffectDefaults);
  $('borderFit').onclick = () => setView('fit',false);
  for (const [field,key] of [[number,'frame_number'],[seed,'leak_seed']]) {
    field.onkeydown = event => { if (event.key==='Enter') field.blur(); };
    field.onchange = () => {
      if (!field.validity.valid || !Number.isInteger(field.valueAsNumber)) field.value=edit[key];
      else change({[key]:field.valueAsNumber},field===number);
    };
  }
  for (const [container,key,label,min,max,help] of [
    ['leakSliders','leak_amount','Amount',0,100,'Brightness of the light leak'],
    ['leakSliders','leak_width','Width',5,100,'How far the light leak extends into the photo'],
    ['rollSettings','roll_cut','Cutoff',1,90,'Portion of the image obscured from this edge']
  ]) {
    refresh.push(slider($(container),key,label,min,max,1,filmEffectDefaults[key],'%',0,help));
  }
  return {sync,preview,endProof};
}
