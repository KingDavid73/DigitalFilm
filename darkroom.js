// The stored edit keeps dormant choices. A preview or export gets a snapshot
// with bypassed groups restored to their defaults, leaving the edit untouched.
const roomGroups = {
  scatter: {scatter_amount:0, scatter_radius:100, scatter_color:60, scatter_backing:100, scatter_threshold:0},
  lab: {lab_mode:'off', lab_lock:[], lab_compensation:75, lab_balance:35,
        lab_red:0, lab_green:0, lab_blue:0, lab_ei:0, lab_process:0},
  calibration: {calibration_stock:0, calibration_curve:[], calibration_amount:0},
  glow: {halation:'stock', halo_amount:70, halo_radius:55, halo_threshold:1.5, halo_tint:85, bloom:0, diffusion:0},
  density: {film_toe:0, film_midtones:0, film_shoulder:0, density_color:0, density_detail:0},
  scanner: {scanner:'original', scanner_amount:100},
  paper: {paper:'off', paper_amount:100, paper_ev:0, paper_contrast:0, paper_enlargement:6, paper_yellow:0, paper_magenta:0},
  print: {tone_curve:[], black_point:0, white_point:0, print_toe:0, print_contrast:0, print_shoulder:0, print_fade:0},
  mono: {mono_filter:'none', filter_strength:100, filter_compensate:true, print_tone:'neutral', tone_amount:60}
};
const roomDefaults = Object.assign({glow_on:true, scatter_on:true, lab_on:true, calibration_on:true, density_on:true, scanner_on:true, paper_on:true, print_on:true, mono_on:true}, ...Object.values(roomGroups));
const densityLooks = {
  Gentle: {film_toe:45, film_midtones:-10, film_shoulder:60, density_color:35, density_detail:25},
  Depth:  {film_toe:20, film_midtones:45, film_shoulder:40, density_color:55, density_detail:60},
  Bold:   {film_toe:-20, film_midtones:65, film_shoulder:15, density_color:75, density_detail:40}
};
function densityChanges(s, mono) {
  const enabled = s.base==='film' && s.strength>0 && s.density_on!==false;
  const curve = enabled && Boolean(s.film_toe || s.film_midtones || s.film_shoulder);
  const color = enabled && !mono && Boolean(s.density_color);
  const detail = enabled && Boolean(s.density_detail);
  return {density:curve || color || detail, film_curve:curve, density_color:color, density_detail:detail};
}
const scannerProfiles = {
  original: ['Original','Stock response'],
  frontier: ['Frontier','Deep blacks'],
  noritsu: ['Noritsu','Open shadows'],
  drum: ['Drum','Fine detail'],
  minilab: ['Minilab','Bold contrast'],
  neutral: ['Neutral','Room to edit']
};
const paperProfiles = {
  off: ['Off','Scan only'],
  endura: ['ENDURA Premier','Kodak'],
  crystal: ['Crystal Archive','Fujifilm'],
  pearl: ['Pearl','Fujifilm'],
  fiber: ['Fiber','B&W · fiber base'],
  rc: ['RC','B&W · resin coat']
};
// Export snapshots already have bypassed controls restored to defaults.
function paperMix(s) {
  return s.strength && s.base==='film' && s.paper_on!==false && s.paper!=='off' ? s.paper_amount : 0;
}
function labActive(s) {
  return Boolean(s.lab_ei || s.lab_process || s.lab_red || s.lab_green || s.lab_blue ||
      (s.lab_mode && s.lab_mode!=='off' && (s.lab_compensation || s.lab_balance)));
}
function printProcess(s) {
  const amount = paperMix(s), labels = responseLabels(s);
  const {label} = structure.changes(s);
  if (label) labels.push(label);
  if (s.strength && s.scatter_amount) labels.push('Scatter '+s.scatter_amount+'%');
  if (s.strength && labActive(s)) labels.push(s.lab_mode==='locked'?'Lab locked':s.lab_mode==='auto'?'Auto lab':'Film lab');
  if (s.strength && s.calibration_stock && stocks.get(s.stock)?.gray_card) labels.push('Gray card');
  if (s.strength && s.calibration_amount && s.calibration_curve?.length) labels.push('Scan match');
  const mono = stocks.get(s.stock)?.monochrome;
  if (densityChanges(s,mono).density) {
    const look = Object.keys(densityLooks).find(name => Object.entries(densityLooks[name])
      .every(([key,value]) => mono && key==='density_color' || s[key]===value));
    labels.push(look ? look+' density' : 'Film density');
  }
  if (s.strength && amount<100 && s.scanner!=='original' && s.scanner_amount)
    labels.push(scannerProfiles[s.scanner][0]+' '+s.scanner_amount+'%');
  if (amount) labels.push(paperProfiles[s.paper][0]+' '+amount+'%');
  return labels;
}
const silverStocks = ['trix400', 'hp5plus', 'delta3200'];
const silverFilm = s => s.base==='film' && !s.infrared && silverStocks.includes(s.standard.stock);

function initDarkroom() {
  const curve = initCurveEditor(()=>sync());
  const tabs = $('roomTabs');
  const refresh = [];
  let active = 'glow', solo = null, difference = false;
  let meter = null;
  const meterStamp = () => JSON.stringify([photo,edit]);
  function labReading(data) {
    meter = null;
    if (active!=='lab' || $('darkroomPanel').hidden) return;
    if (data) {
      const ev = JSON.parse(data);
      if (ev.length===3 && ev.every(Number.isFinite)) meter={ev,stamp:meterStamp()};
    }
    labUI();
  }
  function labUI() {
    const locked = edit.lab_mode==='locked', auto = edit.lab_mode==='auto';
    const usable = meter && meter.stamp===meterStamp() && !before;
    const levels = locked ? edit.lab_lock : auto && usable ? meter.ev : null;
    for (const [id,selected] of [['labManual',!locked&&!auto],['labAuto',auto],['labLock',locked]])
      $(id).setAttribute('aria-pressed',selected);
    $('labLock').disabled = locked || !auto || !usable || !edit.lab_on;
    $('labAutoControls').hidden = !(locked||auto);
    const readout = levels ? 'RGB '+levels.map(v=>(v>0?'+':'')+v.toFixed(2)).join(' / ')+' EV' : '';
    $('labHint').textContent = !edit.lab_on ? 'Bypassed. Adjust a slider to enable the lab.' :
      locked ? 'Locked · '+readout+'. Use Apply to… → Film lab to share this reading.' :
      auto ? (levels ? 'Meter · '+readout+'. Lock roll to reuse this reading.' : 'Metering the frame…') :
      'Set exposure and development independently. Auto meters each frame for lab correction.';
    $('labLights').classList.toggle('active',!!(edit.lab_red||edit.lab_green||edit.lab_blue));
  }
  $('labManual').onclick=()=>update({lab_mode:'off',lab_lock:[]});
  $('labAuto').onclick=()=>update({lab_mode:'auto',lab_lock:[]});
  $('labLock').onclick=()=>{
    if (meter && meter.stamp===meterStamp() && edit.lab_mode==='auto') update({lab_mode:'locked',lab_lock:[...meter.ev]});
  };
  $('matchScan').onclick=()=> {
    endProof();
    openScanMatch(points=>update({calibration_amount:100,calibration_curve:points}), edit.calibration_stock);
  };
  $('clearScan').onclick=()=>update({calibration_amount:0,calibration_curve:[]});
  const densityTarget = $('densityTarget');
  densityTarget.onchange = () => { if (difference && active==='density') schedule(0); };
  function endProof() {
    release();
    if (difference) {
      difference = false;
      pressed('roomDiff',false);
      schedule(0);
    }
  }
  $('roomDiff').onclick = () => {
    release();
    difference = !difference;
    pressed('roomDiff',difference);
    setView(view,false);
  };
  function show(name) {
    endProof();
    active = name;
    for (const button of tabs.children) {
      const selected = button.dataset.group === active;
      button.setAttribute('aria-pressed',selected);
      $(button.getAttribute('aria-controls')).hidden = !selected;
    }
    sync();
    openDensity();
  }
  for (const tab of tabs.children) tab.onclick = () => show(tab.dataset.group);
  $('openPaper').onclick = () => { show('paper'); $('paperTab').focus(); };

  function update(changes) {
    Object.assign(edit,{[active+'_on']:true},changes);
    refresh.forEach(f => f());
    sync();
    setView(view,false);
  }
  $('roomEnable').onchange = () => update({[active+'_on']:$('roomEnable').checked});
  $('roomReset').onclick = () => { endProof(); update(roomGroups[active]); };
  $('filterCompensate').onchange = () => update({filter_compensate:$('filterCompensate').checked});
  for (const button of $('silverChoices').children) button.onclick = () => chooseStock(button.dataset.stock);

  const warmHalo = {halation:'custom', halo_amount:135, halo_radius:90, halo_threshold:1, halo_tint:100};
  const looks = {
    density:densityLooks,
    scatter: {
      Daylight:{scatter_amount:100},
      Chrome:{scatter_amount:85,scatter_radius:70,scatter_color:35,scatter_backing:95,scatter_threshold:1},
      Neon:{scatter_amount:150,scatter_radius:145,scatter_color:90,scatter_backing:25,scatter_threshold:1}
    },
    lab: {
      'Pull −1':{lab_ei:1,lab_process:-1},
      Normal:{}, 'Push +1':{lab_ei:-1,lab_process:1,lab_mode:'auto',lab_compensation:55,lab_balance:30},
      'Push +2':{lab_ei:-2,lab_process:2,lab_mode:'auto',lab_compensation:55,lab_balance:30}
    },
    glow: {
      Halation:warmHalo, Bloom:{bloom:50}, Diffusion:{diffusion:50},
      Gentle:{halation:'custom', bloom:25, diffusion:15},
      Neon:{...warmHalo, bloom:38, diffusion:8},
      Mist:{bloom:50, diffusion:50}
    },
    print: {
      Soft:{white_point:-12, print_toe:30, print_contrast:-15, print_shoulder:60, print_fade:8},
      Punch:{black_point:18, white_point:12, print_toe:14, print_contrast:38, print_shoulder:25},
      Matte:{black_point:5, white_point:-12, print_toe:18, print_contrast:18, print_shoulder:35, print_fade:42}
    }
  };
  const buttons = [];
  function choice(parent, label, values, swatch) {
    const button = document.createElement('button');
    button.textContent = label;
    button.onclick = () => update(values);
    if (swatch) button.style.setProperty('--filter',swatch);
    buttons.push({button,values});
    parent.append(button);
    return button;
  }
  for (const [group, presets] of Object.entries(looks)) {
    for (const [name,values] of Object.entries(presets))
      choice($(group+'Looks'),name,{...roomGroups[group],...values});
  }
  for (const mode of ['Stock','Off','Custom'])
    choice($('halationMode'),mode,{halation:mode.toLowerCase()});
  for (const [group,profiles] of Object.entries({scanner:scannerProfiles,paper:paperProfiles})) {
    for (const [key,[name,hint]] of Object.entries(profiles)) {
      const button = choice($(group+'Choices'),name,{[group]:key});
      button.dataset[group] = key;
      const caption = document.createElement('small');
      caption.textContent = hint;
      button.append(caption);
    }
  }
  for (const [name,swatch] of Object.entries({None:'transparent',Yellow:'#fcce56',Orange:'#f4913e',
                                             Red:'#ec5c4a',Green:'#89c77e',Blue:'#69abe7'}))
    choice($('filterChoices'),name,{mono_filter:name.toLowerCase()},swatch);
  for (const tone of ['Neutral','Warm','Selenium'])
    choice($('silverTones'),tone,{print_tone:tone.toLowerCase()});

  function add(parent,key,label,help,min=0,max=100,unit='%',step=1) {
    refresh.push(slider($(parent),key,label,min,max,step,roomDefaults[key],unit,step<1?1:0,help));
  }
  add('scatterSliders','scatter_amount','Amount','Strength of light spread and backing reflections',0,200);
  add('scatterSliders','scatter_radius','Radius','Scale the scattering distance on the film',25,200);
  add('scatterSliders','scatter_threshold','Threshold','Stops above middle gray where scatter starts',-2,4,'EV');
  add('scatterSliders','scatter_backing','Backing','100% uses stock protection. Lower it for stronger reflections.');
  add('scatterChroma','scatter_color','Color bleed','Carry the source color into neighboring areas.');
  add('labProcess','lab_ei','Film exposure','Light reaching the film, independent of development',-2,2,'EV',.1);
  add('labProcess','lab_process','Develop','Pull on the left or push on the right in whole stops',-2,2,'');
  add('labExposure','lab_compensation','Correction','Strength of the lab’s exposure compensation');
  add('labColor','lab_balance','Balance','Strength of the lab’s color correction');
  for (const name of ['Red','Green','Blue'])
    add('labPoints','lab_'+name.toLowerCase(),name,'Positive points brighten this channel. 12 points equal one stop.',-25,25,'');
  add('cardControl','calibration_stock','Alignment','Align the base film to the middle of the published gray-card range');
  add('referenceMix','calibration_amount','Scan match','Strength of the color and tone curves fitted to the scan');
  add('customHalo','halo_amount','Amount','Strength of the reflected halo',0,200);
  add('customHalo','halo_radius','Radius','Width of the outer halo on the virtual film',10,150,'µm');
  add('customHalo','halo_threshold','Threshold','Only spread light this many stops above middle gray',0,4,'EV',.1);
  add('haloColor','halo_tint','Warmth','Neutral reflection at 0%, deep red at 100%');
  add('opticalSliders','bloom','Bloom','Spread neutral light around bright sources');
  add('opticalSliders','diffusion','Diffusion','Soften local contrast throughout the image');
  add('densityCurve','film_toe','Shadow rolloff','Move right to open shadows gradually or left for deeper blacks.',-100);
  add('densityCurve','film_midtones','Midtones','Move right to separate nearby tones around middle gray or left to soften them.',-100);
  add('densityCurve','film_shoulder','Highlight rolloff','Move right to compress bright tones gradually or left for brighter highlights.',-100);
  add('densityChroma','density_color','Density color','Move right for richer midtones and gentler color at both extremes. Move left for the reverse.',-100);
  add('densityDetail','density_detail','Microcontrast','Move right to emphasize midtone texture and soften fine detail in the shadows and highlights. Move left for the reverse.',-100);
  add('scannerAmount','scanner_amount','Amount','Blend the selected scanner with the stock response. 0% keeps the original scan.');
  add('paperAmount','paper_amount','Amount','Blend the optical print with the selected scan. 100% uses only the print.');
  add('paperExposure','paper_ev','Exposure','Increase enlarger exposure to darken the print',-2,2,'EV',.1);
  add('paperExposure','paper_contrast','Contrast','Change the paper’s contrast around its middle tones',-100,100,'');
  add('paperExposure','paper_enlargement','Enlarge','Optical magnification on paper. 1× is a contact print. Export dimensions stay the same.',1,16,'×');
  add('paperFiltration','paper_yellow','Yellow','Add yellow filtration for a bluer print',-50,50,'');
  add('paperFiltration','paper_magenta','Magenta','Add magenta filtration for a greener print',-50,50,'');
  for (const [key,label,help] of [
    ['black_point','Black point','Open the shadows to the left or deepen the black cutoff to the right'],
    ['white_point','White point','Leave highlight headroom to the left or brighten whites to the right'],
    ['print_toe','Toe','Move right to soften separation near black'],
    ['print_contrast','Midtones','Adjust the slope around middle gray'],
    ['print_shoulder','Shoulder','Move right for a softer highlight rolloff']
  ]) add('printSliders',key,label,help,-100,100,'');
  add('printSliders','print_fade','Fade','Lift the paper black without moving middle gray');
  add('filterSlider','filter_strength','Filter','Amount of optical density applied before development');
  add('toneSlider','tone_amount','Tone','Amount of tint on the finished print');

  // Solo changes the main preview only. Never write the isolated settings
  // into a copied edit, a batch, a stock comparison, or the export.
  function release() {
    if (!solo) return;
    solo.setAttribute('aria-pressed','false');
    solo = null;
    schedule(0);
  }
  for (const b of $('glowSolo').querySelectorAll('button')) {
    function hold() {
      if (solo) return;
      endProof();
      solo = b;
      b.setAttribute('aria-pressed','true');
      setView(view,false);
    }
    b.onpointerdown = e => {
      if (e.button!==0 || solo) return;
      b.setPointerCapture(e.pointerId);
      hold();
    };
    b.onlostpointercapture = b.onpointercancel = b.onpointerup = b.onblur = release;
    b.onkeydown = e => {
      if (e.key===' ' || e.key==='Enter') { e.preventDefault(); if (!e.repeat) hold(); }
    };
    b.onkeyup = release;
  }
  window.addEventListener('blur',release);
  function preview(settings) {
    if ($('darkroomPanel').hidden || settings.before) return;
    if (active==='lab' && settings.strength && settings.lab_mode==='auto') settings.lab_meter=true;
    if (active==='density' && settings.strength) settings.density_graph = true;
    if (difference) settings.difference = active==='density' ? densityTarget.value : active;
    if (!solo) return;
    const layer = solo.dataset.layer;
    if (layer!=='halation') settings.halation = 'off';
    if (layer!=='bloom') settings.bloom = 0;
    if (layer!=='diffusion') settings.diffusion = 0;
  }

  function sync() {
    curve.draw();
    const film = edit.base==='film', silver = silverFilm(edit);
    const stock = stocks.get(currentProfile().stock);
    const mono = stock?.monochrome;
    const density = densityChanges(edit,mono);
    const scatter = film && edit.strength && edit.scatter_on && edit.scatter_amount;
    const lab = film && edit.strength && edit.lab_on && labActive(edit);
    const card = stock?.gray_card, matched = edit.calibration_curve?.length === 15;
    const calibration = film && edit.strength && edit.calibration_on &&
      ((card && edit.calibration_stock) || (matched && edit.calibration_amount));
    for (const id of ['scatterTab','labTab','calibrationTab']) $(id).hidden = !film;
    $('scatterChroma').disabled = Boolean(mono);
    $('scatterHint').textContent = 'Lower backing for stronger reflections. Raise threshold to isolate bright sources.'+
      (mono ? ' This stock scatters white light.' : '');
    $('labColor').disabled = Boolean(mono);
    $('labPointsHint').textContent = mono ? 'The three channels average to one brightness change.' :
      'Positive points brighten that channel. 12 points equal one stop.';
    if (active==='lab') labUI();
    $('cardControl').hidden = !card;
    $('cardHint').textContent = card ?
       'Kodak red density '+card.range.map(v=>v.toFixed(2)).join('–')+' · base '+card.original.toFixed(2)+
       '. Full alignment shifts exposure by '+ev(card.ev)+'.' :
       'Gray-card targets available for Portra 400, Gold 200 and Ektar 100. Scan matching works with every stock.';
    $('clearScan').hidden = $('referenceMix').hidden = !matched;
    $('referenceHint').textContent = matched ? 'Match saved with this edit. The reference stays on your device.' :
        'Pair matching patches in this photo and a film scan, then save the result in Looks.';
    $('densityTab').hidden = !film;
    $('densityChroma').disabled = Boolean(mono);
    $('densityHint').textContent = !edit.density_on ? 'Bypassed. Adjust a slider to enable film density.' :
      mono ? 'The graph shows the first three sliders. Density color needs a color stock.' :
      'The graph shows the first three sliders. All five shape the film before grain and printing.';
    for (const option of densityTarget.options) option.disabled = !density[option.value];
    if (!density[densityTarget.value]) {
      if (active==='density') endProof();
      densityTarget.value = 'density';
    }
    densityTarget.disabled = !density.density;
    const mix = paperMix(edit);
    const replaced = active==='scanner' && mix===100;
    $('glowTab').hidden = !film;
    $('scannerTab').hidden = !film;
    $('paperTab').hidden = !film;
    $('scannerAmount').hidden = edit.scanner==='original';
    $('scannerPause').hidden = !replaced;
    $('scannerSetup').disabled = replaced;
    $('scannerHint').hidden = replaced;
    $('paperSettings').hidden = edit.paper==='off';
    $('paperFilters').hidden = ['fiber','rc'].includes(edit.paper);
    $('paperSlide').hidden = !stock?.reversal;
    const scanName = edit.scanner_on && edit.scanner_amount ? scannerProfiles[edit.scanner][0] : 'Original';
    const size = edit.paper_enlargement===1 ? 'Contact print' : edit.paper_enlargement+'× enlargement';
    $('paperHint').textContent = edit.paper==='off' ? 'Choose a paper to simulate optical printing before the Print curve.' :
      !edit.paper_on ? 'Paper bypassed. Your settings are saved.' :
      !mix ? 'Scan only. Raise Amount to blend in the print.' :
      size+' · '+(mix===100 ? 'Print only' : mix+'% print + '+(100-mix)+'% '+scanName+' scan');
    $('monoTab').hidden = !film || edit.infrared;
    if (!film && active!=='print') return show('print');
    if (edit.infrared && active==='mono') return show('glow');
    const needsStock = active==='mono' && !silver;
    const low = active!=='print' && !edit.strength;
    $('chooseSilver').hidden = !needsStock;
    $('silverControls').hidden = needsStock;
    $('roomBar').hidden = needsStock || replaced;
    $('roomStrength').hidden = !low || needsStock;
    $('roomControls').disabled = low && !needsStock;
    $('roomEnable').checked = edit[active+'_on'];
    $('roomLabel').textContent = {glow:'Glow',scatter:'Light scatter',lab:'Film lab',calibration:'Calibration',density:'Film density',scanner:'Virtual scanner',paper:'Optical print',print:'Print curve',mono:'B&W'}[active];
    $('roomDiff').disabled = low || needsStock || replaced || !edit[active+'_on'] ||
      (active==='lab' && !lab) || (active==='scatter' && !scatter) ||
      (active==='calibration' && !calibration) || (active==='paper' && !mix) || (active==='density' && !density.density);
    if ($('roomDiff').disabled) endProof();
    $('roomControls').classList.toggle('bypassed',!edit[active+'_on'] && !needsStock);
    $('haloControls').hidden = edit.halation!=='custom';
    $('haloColor').hidden = mono;
    $('filterSettings').hidden = edit.mono_filter==='none';
    $('filterCompensate').checked = edit.filter_compensate;
    $('toneSlider').hidden = edit.print_tone==='neutral';
    $('glowSolo').hidden = !edit.glow_on || !(edit.bloom || edit.diffusion);
    for (const {button,values} of buttons)
      button.setAttribute('aria-pressed',Object.entries(values).every(([k,v])=>Array.isArray(v)?JSON.stringify(edit[k])===JSON.stringify(v):edit[k]===v));
    const glow = film && edit.strength && edit.glow_on && (edit.halation!=='stock'||edit.bloom||edit.diffusion);
    const print = edit.print_on && Object.keys(roomGroups.print).some(k=>k==='tone_curve'?edit[k].some(([x,y])=>x!==y):edit[k]);
    const bw = silver && edit.strength && edit.mono_on &&
      ((edit.mono_filter!=='none' && edit.filter_strength) || (edit.print_tone!=='neutral' && edit.tone_amount));
    const scanner = film && edit.strength && edit.scanner_on && edit.scanner!=='original' && edit.scanner_amount;
    $('darkroom').classList.toggle('active',Boolean(glow || scatter || lab || calibration || density.density || scanner || mix || print || bw));
  }
  function normalize(settings) {
    if (settings.base!=='film' || !settings.strength) Object.assign(settings,roomGroups.density,roomGroups.scatter,roomGroups.lab,roomGroups.calibration);
    for (const [key,defaults] of Object.entries(roomGroups)) {
      if (!settings[key+'_on']) Object.assign(settings,defaults);
      delete settings[key+'_on'];
    }
  }
  function plot(data) {
    const points = data ? data.split(' ').map((y,i)=>(i*4)+','+(64-.064*y)) : ['0,64','256,0'];
    $('responseCurve').setAttribute('points',points.join(' '));
  }
  function openDensity() {
    if (active==='lab' && !$('darkroomPanel').hidden) { meter=null;labUI();schedule(0); }
    if (['lab','scatter','calibration'].includes(active) && matchMedia('(min-width:801px)').matches)
      $('darkroomPanel').scrollIntoView({block:'nearest'});
    if (active!=='density' || $('darkroomPanel').hidden) return;
    // Reserve the plot's height now so a slow preview cannot move the sliders
    // under the pointer. Keep previous curves out of the loading state.
    $('stockDensity').removeAttribute('points');
    $('editDensity').removeAttribute('points');
    $('densityGraph').hidden = before || !edit.strength;
    if (matchMedia('(min-width:801px)').matches) $('darkroomPanel').scrollIntoView({block:'nearest'});
    schedule(0);
  }
  function plotDensity(data) {
    const graph = $('densityGraph');
    graph.hidden = true;
    if (!data || active!=='density' || $('darkroomPanel').hidden) return;
    let curves;
    try { curves = JSON.parse(data); } catch { return; }
    for (const key of ['stock','edit']) {
      const samples = curves?.[key];
      if (!Array.isArray(samples) || samples.length!==81 || !samples.every(Number.isFinite)) return;
      const points = samples.map((y,i) => i*4+','+(80-80*y)).join(' ');
      $(key+'Density').setAttribute('points',points);
    }
    graph.hidden = false;
  }
  function stockChanged() {
    endProof();
    if (silverFilm(edit) && active==='glow') show('mono');
    else sync();
  }
  return {sync,normalize,preview,plot,plotDensity,labReading,openDensity,stockChanged,endProof,
          changed() { edit[active+'_on'] = true; sync(); }};
}
