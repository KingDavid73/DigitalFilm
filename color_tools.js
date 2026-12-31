// Each edit gets its own arrays. Only active values go to the renderer.
const colorGroups = {
  retention:{highlight_color:0},
  grade:{grade_hues:[220,35,45], grade_amounts:[0,0,0], grade_balance:0, grade_overlap:50, grade_strength:100},
  mixer:{hsl:Array.from({length:8},()=>[0,0,0])}
};
const colorDefaults = Object.assign({retention_on:true,grade_on:true,mixer_on:true}, ...Object.values(colorGroups));
const colorLabels = {retention:'Highlights', grade:'Grading', mixer:'HSL'};
const bandNames = ['Red','Orange','Yellow','Green','Aqua','Blue','Purple','Magenta'];

function initColorTools() {
  const tabs = $('colorTabs');
  const zones = ['Shadows','Midtones','Highlights'];
  const swatches = ['#eb5555','#f69946','#e7cf59','#72c578','#5fcec8','#649cf6','#ac82ee','#e77ad0'];
  const sliders = [];
  let tool = 'basic', zone = 0, band = 0;
  let proof = '', sampleToken = '', gesture = null;
  const checking = () => !$('colorPanel').hidden && tool==='retention';
  const enabled = () => edit[tool+'_on'];

  function normalize(settings) {
    for (const [key,defaults] of Object.entries(colorGroups)) {
      if (!settings[key+'_on']) Object.assign(settings,defaults);
      delete settings[key+'_on'];
    }
  }
  function preview(settings) {
    if ($('colorPanel').hidden || settings.before) return;
    if (checking()) settings.check_lows = settings.check_highs = true;
    if (proof==='difference') settings.difference = tool;
    if (proof==='highs') settings.show_highs = true;
    if (proof==='lows') settings.show_lows = true;
    if (proof==='mask') settings.show_band = band;
    if (proof==='picker') settings.pick_color = true;
  }
  function display(headers,settings) {
    $('clipSpace').textContent = settings.format==='tiff' ? 'ProPhoto RGB' : 'sRGB';
    sampleToken = headers.get('X-Color-Sample') || '';
    if (proof==='picker' && !gesture) pickerHint();
    renderCounts($('highCounts'), headers.get('X-Highs'), 'Highlights', 'above white');
    renderCounts($('lowCounts'), headers.get('X-Lows'), 'Shadows', 'at or below black');
  }
  function renderCounts(output,data,title,range) {
    output.hidden = !data;
    output.replaceChildren();
    if (!data) return;
    const heading = document.createElement('strong');
    heading.textContent = title;
    output.append(heading);
    const counts = JSON.parse(data);
    for (const [i,label] of ['R','G','B','Any'].entries()) {
      const item = document.createElement('span');
      const percent = counts[i] * 100 / counts[4];
      item.textContent = label+' '+(percent>0 && percent<.01 ? '<0.01' : percent.toFixed(2))+'%';
      item.title = counts[i].toLocaleString()+' of '+counts[4].toLocaleString()+' preview pixels '+range;
      output.append(item);
    }
  }
  function pickerHint() {
    $('pickNote').textContent = proof!=='picker' ? 'Pick a color from the photo, then drag up or down to adjust it.' :
      sampleToken ? 'Click a color or drag vertically. The range is locked during a drag. Esc exits.' :
      'Preparing the color sample…';
  }
  function sync() {
    const changed = {
      retention:edit.retention_on && edit.highlight_color,
      grade:edit.grade_on && edit.grade_strength && edit.grade_amounts.some(Boolean),
      mixer:edit.mixer_on && edit.hsl.some(row=>row.some(Boolean))
    };
    $('color').classList.toggle('hasEdits',Object.values(changed).some(Boolean));
    for (const b of tabs.children) {
      const key = b.dataset.tool, selected = key===tool;
      b.classList.toggle('hasEdits',Boolean(changed[key]));
      b.setAttribute('aria-pressed',selected);
      $(b.getAttribute('aria-controls')).hidden = !selected;
    }
    $('colorAdjust').hidden = tool==='basic';
    $('colorGroup').textContent = colorLabels[tool] || '';
    $('colorEnabled').checked = Boolean(enabled());
    $('colorDiff').disabled = !enabled();
    $('colorAdjust').classList.toggle('bypassed',!enabled());
    pressed('colorDiff',proof==='difference');
    pressed('showHighs',proof==='highs');
    pressed('showLows',proof==='lows');
    pressed('showBand',proof==='mask');
    pressed('pickBand',proof==='picker');
    frame.classList.toggle('pickingBand',proof==='picker');
    $('pickBand').querySelector('span').textContent = proof==='picker' ? 'Done' : 'Pick color';
    for (const b of $('retentionLevels').children)
      b.setAttribute('aria-pressed',Number(b.dataset.value)===edit.highlight_color);
    $('bandName').textContent = bandNames[band];
    Array.from($('mixerBands').children).forEach((b,i)=>{
      b.setAttribute('aria-pressed',i===band);
      b.classList.toggle('hasEdits',edit.hsl[i].some(Boolean));
    });
    $('zoneName').textContent = zones[zone];
    Array.from($('gradeWheels').children).forEach((b,i)=>{
      b.setAttribute('aria-pressed',i===zone);
      const hue = edit.grade_hues[i], level = edit.grade_amounts[i], angle = hue*Math.PI/180;
      const cursor = b.querySelector('i');
      cursor.style.left = 50 + level*.5*Math.cos(angle)+'%';
      cursor.style.top = 50 + level*.5*Math.sin(angle)+'%';
      b.setAttribute('aria-label',zones[i]+', hue '+hue+'°, amount '+level+'%. Select to adjust with sliders.');
    });
    $('wheelAmountSlider').style.setProperty('--tint','hsl('+edit.grade_hues[zone]+' 76% 62%)');
    $('mixerSatSlider').style.setProperty('--tint',swatches[band]);
    sliders.forEach(refresh=>refresh());
  }
  function change(action) {
    action();
    edit[tool+'_on'] = true;
    sync();
    if (before) setView(view,false);
    else schedule();
  }
  function endProof() {
    gesture = null;
    sampleToken = '';
    if (proof) {
      proof = '';
      sync();
      schedule(0);
    }
    pickerHint();
  }
  function toggle(mode) {
    const next = proof===mode ? '' : mode;
    endProof();
    proof = next;
    pickerHint();
    sync();
    setView(view,false);
    if (proof==='picker') frame.scrollIntoView({block:'nearest'});
  }
  function panel(mode) {
    endProof();
    if (tool==='retention' && mode==='color') schedule(0);
  }
  for (const b of tabs.children) b.onclick = () => {
    endProof();
    tool = b.dataset.tool;
    sync();
    if (checking()) setView(view,false);
    if (matchMedia('(min-width:801px)').matches) $('colorPanel').scrollIntoView({block:'nearest'});
  };
  $('colorEnabled').onchange = () => {
    const checked = $('colorEnabled').checked;
    if (proof==='difference') endProof();
    edit[tool+'_on'] = checked;
    sync();
    setView(view,false);
  };
  $('colorReset').onclick = () => {
    endProof();
    change(()=>Object.assign(edit,structuredClone(colorGroups[tool])));
  };
  $('colorDiff').onclick = () => toggle('difference');
  $('showLows').onclick = () => toggle('lows');
  $('showHighs').onclick = () => toggle('highs');
  $('showBand').onclick = () => toggle('mask');
  $('pickBand').onclick = () => toggle('picker');
  for (const b of $('retentionLevels').children)
    b.onclick = () => change(()=>edit.highlight_color=Number(b.dataset.value));

  function add(parent,key,name,min,max,unit,help,get,set,reset) {
    const binding = {get,set:value=>change(()=>set(value)),reset};
    sliders.push(slider($(parent),key,name,min,max,1,0,unit,0,help,binding));
  }
  function scalar(parent,key,name,min,unit,help) {
    add(parent,key,name,min,100,unit,help,()=>edit[key],v=>edit[key]=v,()=>colorDefaults[key]);
  }
  scalar('retentionSlider','highlight_color','Retention',0,'%','Smooth bright colors before output clipping');
  add('wheelSliders','wheelHue','Hue',0,359,'°','Choose the tint of this tonal range',
      ()=>edit.grade_hues[zone],v=>edit.grade_hues[zone]=v,()=>colorDefaults.grade_hues[zone]);
  add('wheelSliders','wheelAmount','Amount',0,100,'%','Strength of this wheel',
      ()=>edit.grade_amounts[zone],v=>edit.grade_amounts[zone]=v);
  scalar('gradeControls','grade_balance','Balance',-100,'','Move the transition between shadows and highlights');
  scalar('gradeControls','grade_overlap','Overlap',0,'%','Widen the transition between neighboring tone ranges');
  scalar('gradeControls','grade_strength','Strength',0,'%','Scale the effect of all three wheels together');
  for (const [i,key] of ['mixerHue','mixerSat','mixerLight'].entries()) {
    const limit = i===0 ? 60 : 100;
    add('mixerSliders',key,['Hue','Saturation','Luminance'][i],-limit,limit,i===0?'°':'%',
        ['Rotate the selected colors','Adjust their color intensity','Lighten or darken the selected colors'][i],
        ()=>edit.hsl[band][i],v=>edit.hsl[band][i]=v);
  }

  function resetWheel() {
    change(()=>{
      edit.grade_hues[zone] = colorDefaults.grade_hues[zone];
      edit.grade_amounts[zone] = 0;
    });
  }
  $('resetWheel').onclick = resetWheel;
  zones.forEach((name,i)=>{
    const b = document.createElement('button');
    b.innerHTML = '<span class="disc"><i></i></span>'+name;
    b.title = 'Drag to tint · Double-click to reset '+name.toLowerCase();
    $('gradeWheels').append(b);
    b.onclick = () => { zone=i; sync(); };
    b.ondblclick = resetWheel;
    const disc = b.querySelector('.disc');
    function paint(e) {
      const r = disc.getBoundingClientRect();
      const dx = e.clientX-r.left-r.width/2, dy = e.clientY-r.top-r.height/2;
      const amount = Math.min(100,Math.round(200*Math.hypot(dx,dy)/r.width));
      change(()=>{
        edit.grade_amounts[i] = amount;
        if (amount) edit.grade_hues[i] = (360+Math.round(Math.atan2(dy,dx)*180/Math.PI))%360;
      });
    }
    disc.onpointerdown = e => {
      if (busy || e.button!==0 || !e.isPrimary) return;
      disc.setPointerCapture(e.pointerId);
      zone = i;
      paint(e);
    };
    disc.onpointermove = e => { if (disc.hasPointerCapture(e.pointerId)) paint(e); };
  });
  function selectBand(i) {
    band = i;
    sync();
    if (proof==='mask') schedule(0);
  }
  bandNames.forEach((name,i)=>{
    const b = document.createElement('button');
    b.textContent = name;
    b.style.setProperty('--swatch',swatches[i]);
    b.onclick = () => selectBand(i);
    b.ondblclick = () => change(()=>edit.hsl[i]=[0,0,0]);
    $('mixerBands').append(b);
  });
  $('resetBand').onclick = () => change(()=>edit.hsl[band]=[0,0,0]);

  // The service samples the current render just after the print curve.
  // Capture the range once, even if the color changes under the pointer.
  function adjustDrag(g) {
    if (g.index===undefined || busy) return;
    const limit = g.prop===0 ? 60 : 100;
    const delta = Math.round((g.start-g.last)*limit/140);
    const value = Math.min(limit,Math.max(-limit,g.base+delta));
    if (edit.hsl[g.index][g.prop]!==value) change(()=>edit.hsl[g.index][g.prop]=value);
  }
  function startPick(e) {
    if (proof!=='picker') return false;
    if (!sampleToken || !e.isPrimary || before) return true;
    const r = contentRect();
    const px = (e.clientX-r.left)/r.width, py = (e.clientY-r.top)/r.height;
    if (!(px>=0 && px<=1 && py>=0 && py<=1)) {
      $('pickNote').textContent = 'Pick inside the photograph, away from its border.';
      return true;
    }
    frame.setPointerCapture(e.pointerId);
    const g = gesture = {id:e.pointerId,start:e.clientY,last:e.clientY,prop:Number($('pickProperty').value)};
    request('pick-color',{token:sampleToken,x:px,y:py}).then(({band:index})=>{
      if (gesture!==g) return;
      if (index===null) {
        $('pickNote').textContent = 'That spot is nearly neutral. Try a more colorful area.';
        gesture = null;
        return;
      }
      g.index = index;
      g.base = edit.hsl[index][g.prop];
      selectBand(index);
      $('pickNote').textContent = bandNames[index]+' selected. Drag up to increase, down to decrease. Esc exits.';
      adjustDrag(g);
      if (g.done) gesture = null;
    }).catch(error=>{
      if (gesture===g) {
        gesture = null;
        $('pickNote').textContent = error.message;
      }
    });
    return true;
  }
  frame.addEventListener('pointermove',e=>{
    if (gesture?.id!==e.pointerId || gesture.done) return;
    gesture.last = e.clientY;
    adjustDrag(gesture);
  });
  frame.addEventListener('pointerup',e=>{
    if (gesture?.id!==e.pointerId) return;
    gesture.last = e.clientY;
    gesture.done = true;
    adjustDrag(gesture);
    if (gesture.index!==undefined) gesture = null;
  });
  frame.addEventListener('pointercancel',()=>{ gesture = null; });
  pickerHint();
  sync();
  return {normalize,preview,display,endProof,checking,panel,startPick,
          stockChanged() { endProof(); sync(); }};
}
