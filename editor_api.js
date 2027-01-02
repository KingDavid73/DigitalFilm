// The manual recipe dialog and the opt-in Codex panel use one validator
// and one renderer. Only the editor can commit a staged token.
(() => {
  const range = (min,max,step=1) => ({min,max,step});
  const signed=range(-100,100), pct=range(0,100), unit=range(0,1,.00001);
  const exposure=range(-2,2,.05), angle=range(-180,180,.1);
  const bool=[true,false];
  const common = {
    auto:bool,exposure:range(-4,4,.1),shadows:exposure,highlights:exposure,
    contrast:signed,clarity:signed,texture:signed,gradation:signed,microcontrast:signed,
    temperature:{...range(2000,12000,50),nullable:true},tint:signed,vibrance:signed,saturation:signed,
    sharpen:[...bool,null],denoise:[...bool,null],
    strength:range(0,3,.05),grain:range(0,2,.05),film_scale:['645','35mm'],
    emulsion:['classic','auto','full'],crossover:range(0,200),interlayer:bool,variation:range(1,12),
    grain_size:range(50,200),grain_clump:pct,grain_tone:signed,dye_spread:pct,film_detail:signed,
    film_toe:signed,film_midtones:signed,film_shoulder:signed,density_color:signed,density_detail:signed,
    scatter_amount:range(0,200),scatter_radius:range(25,200),scatter_color:pct,
    scatter_backing:pct,scatter_threshold:range(-2,4),
    lab_mode:['off','auto','locked'],lab_ei:range(-2,2,.1),lab_process:range(-2,2),
    lab_red:range(-25,25),lab_green:range(-25,25),lab_blue:range(-25,25),
    lab_compensation:pct,lab_balance:pct,calibration_stock:pct,calibration_amount:pct,
    scanner:Object.keys(scannerProfiles),scanner_amount:pct,
    paper:Object.keys(paperProfiles),paper_amount:pct,paper_ev:range(-2,2,.1),
    paper_yellow:range(-50,50),paper_magenta:range(-50,50),paper_contrast:signed,paper_enlargement:range(1,16),
    scan_enabled:bool,scan_amount:range(0,200),scan_color:pct,scan_size:range(40,250),scan_roughness:pct,
    film_border:['off','35mm','120'],border_labels:bool,frame_number:range(1,99),
    leak_style:['off','amber','ruby','prism'],leak_amount:pct,leak_width:range(5,100),
    leak_side:['left','right','top','bottom'],leak_seed:range(0,9999),
    roll_side:['off','left','right','top','bottom'],roll_finish:['burn','blank'],roll_cut:range(1,90),
    vignette:range(-2,3,.05),vignette_midpoint:pct,vignette_roundness:signed,
    vignette_feather:pct,vignette_protect:pct,post_vignette:exposure,post_midpoint:pct,
    post_roundness:signed,post_feather:pct,
    highlight_color:pct,grade_balance:signed,grade_overlap:pct,grade_strength:pct,
    halation:['stock','custom','off'],halo_amount:range(0,200),halo_radius:range(10,150),
    halo_threshold:range(0,4,.1),halo_tint:pct,bloom:pct,diffusion:pct,
    black_point:signed,white_point:signed,print_contrast:signed,print_fade:pct,
    print_shoulder:signed,print_toe:signed
  };
  const standard={glare:pct,defringe_green:pct,defringe_purple:pct,
    development:['normal','under','push','over','pull'],spectral:bool,
    chemistry:range(0,200),spectral_light:Array.from($('spectralLight').options,o=>o.value),spectral_amount:pct,
    mono_filter:['none','yellow','orange','red','green','blue'],filter_strength:pct,
    filter_compensate:bool,print_tone:['neutral','warm','selenium'],tone_amount:pct};
  const infrared={ir_filter:['15','16','21','river','garden','classic'],ir_balance:signed,
    ir_gain:range(-2,2,.1),ir_separation:range(0,200,5)};
  const radial={x:unit,y:unit,rx:range(.001,1,.00001),ry:range(.001,1,.00001),angle};
  const linear={x1:unit,y1:unit,x2:unit,y2:unit};
  const local={invert:bool,ev:exposure,outside:exposure,contrast:signed,highlights:signed,
    shadows:signed,warmth:signed,tint:signed,saturation:signed,clarity:signed,
    low:pct,high:pct,softness:pct,feather:pct};
  const lightTemperature=range(2000,12000,100), gelHue=range(0,360);
  const studio={...radial,style:['softbox','split','beauty','low-key','high-key'],amount:range(0,150),
    side:['left','right'],key_angle:angle,rim_angle:angle,key_softness:pct,rim_softness:pct,
    key_temperature:lightTemperature,rim_temperature:lightTemperature,
    key_gel_hue:gelHue,rim_gel_hue:gelHue,key_gel_strength:pct,rim_gel_strength:pct,
    fill:pct,rim:pct,background:exposure};
  const layer={range:['all','shadows','midtones','highlights'],ev:exposure};
  const stroke={r:range(.001,1,.00001),feather:pct,flow:range(1,100)};
  const keysOf = () => ({...common,...(edit.infrared?infrared:standard),
    base:rawFile&&!edit.infrared?['clean','camera','film']:['film'],
    stock:availableStocks().map(s=>s.id)});
  const fresh = () => crypto.randomUUID();
  let revision, signature, pending, serial=0;
  function guard(ok,message) { if (!ok) throw new Error(message); }
  function object(obj) { return obj && typeof obj==='object' && !Array.isArray(obj) && Object.getPrototypeOf(obj)===Object.prototype; }
  function validate(obj,rules) {
    guard(object(obj),'Expected a settings object.');
    for (const [key,v] of Object.entries(obj)) {
      guard(Object.hasOwn(rules,key),'Unknown setting “'+key+'”.');
      const rule=rules[key];
      if (Array.isArray(rule)) guard(rule.includes(v),'Choose '+key+' from '+rule.join(', ')+'.');
      else if (rule==='array') guard(Array.isArray(v),'Expected a list for '+key+'.');
      else if (rule==='name') guard(typeof v==='string' && v.trim() && v.length<=32,'Use a short layer name.');
      else if (rule==='object') guard(object(v),'Expected an object for '+key+'.');
      else if (v!==null || !rule.nullable) {
        guard(Number.isFinite(v) && v>=rule.min && v<=rule.max &&
          Math.abs(v/rule.step-Math.round(v/rule.step))<1e-6,
          key+' must be '+rule.min+' to '+rule.max+' in steps of '+rule.step+'.');
      }
    }
    return obj;
  }
  function addMask(m) {
    guard(object(m) && ['linear','radial'].includes(m.type),'Specify linear or radial mask type.');
    const line=m.type==='linear';
    validate(m,{type:[m.type],...local,...(line?linear:radial)});
    const shape = line ? {x1:.5,y1:.25,x2:.5,y2:.75} : {x:.5,y:.5,rx:.25,ry:.35,angle:0};
    const result={enabled:true,invert:false,ev:0,outside:0,contrast:0,highlights:0,shadows:0,
      warmth:0,tint:0,saturation:0,clarity:0,low:0,high:100,softness:10,feather:line?100:65,...shape,...m};
    guard(result.low<=result.high && (!line || result.x1!==result.x2 || result.y1!==result.y2),'Check mask limits and endpoints.');
    return result;
  }
  function addLayer(item) {
    validate(item,{...layer,name:'name',strokes:'array'});
    guard(item.strokes?.length && item.ev,'Each layer needs strokes and a nonzero ev.');
    const strokes=item.strokes.map(s=>{
      validate(s,{...stroke,points:'array'});
      guard(s.points?.length && s.points.every(p=>Array.isArray(p) && p.length===2 &&
        p.every(v=>Number.isFinite(v)&&v>=0&&v<=1)),'Use normalized [x,y] brush points.');
      return {r:.06,feather:80,flow:60,erase:false,...s};
    });
    return {name:item.ev>0?'Dodge':'Burn',enabled:true,range:'all',...item,strokes};
  }
  function candidate(settings) {
    const out = structuredClone(edit), patch=structuredClone(settings);
    const extra={studio:'object',add_masks:'array',add_brush:'array',hsl:'array',
      grade_hues:'array',grade_amounts:'array',tone_curve:'array',lab_lock:'array',calibration_curve:'array'};
    validate(patch,{...keysOf(),...extra});
    const profile = out.infrared ? out.ir : out.standard;
    for (const [key,value] of Object.entries(patch)) {
      if (key==='studio') {
        validate(value,studio);
        out.studio = {...out.studio,...value};
      } else if (key==='add_masks') {
        guard(out.masks.length+value.length<=8,'There are only eight local mask slots.');
        out.masks.push(...value.map(addMask));
      } else if (key==='add_brush') {
        guard(out.brush.length+value.length<=12,'There are only twelve brush layers.');
        out.brush.push(...value.map(addLayer));
      } else if (Object.hasOwn(profile,key)) profile[key]=value;
      else out[key]=value;
    }
    if (patch.stock) {
      guard(!patch.base || patch.base==='film','A film stock needs the Film base.');
      out.base='film';
    }
    if (Object.hasOwn(patch,'grain')) out.grainEnabled=patch.grain>0;
    if (Object.hasOwn(patch,'scan_amount') && !Object.hasOwn(patch,'scan_enabled')) out.scan_enabled=patch.scan_amount>0;
    for (const [group,fields] of Object.entries({...roomGroups,...colorGroups,structure:structureDefaults})) {
      if (Object.keys(fields).some(k=>Object.hasOwn(patch,k))) out[group+'_on']=true;
    }
    guard(!(patch.development||patch.spectral) || out.base==='film' && profile.stock==='portra400',
      'Development and the legacy daylight model need Portra 400.');
    guard(!Object.keys(colorGroups.response).some(k=>Object.hasOwn(patch,k)) || supportsResponse(out) && out.strength>0,
      'Film color needs a supported color stock and a positive film strength.');
    guard(!Object.keys(structureDefaults).some(k=>Object.hasOwn(patch,k)) || out.base==='film' && out.strength>0,
      'Emulsion structure needs Film and a positive film strength.');
    guard(!Object.keys(grainDefaults).some(k=>Object.hasOwn(patch,k)) || out.grainEnabled && out.grain>0,
      'Enable stock grain to adjust its size, clumping or tone.');
    for (const group of ['scatter','lab','calibration'])
      guard(!Object.keys(roomGroups[group]).some(k=>Object.hasOwn(patch,k)) || out.base==='film' && out.strength>0,
        'Light scattering, lab and calibration need Film and a positive film strength.');
    guard([0,3].includes(out.lab_lock.length) && out.lab_lock.every(x=>Number.isFinite(x) && Math.abs(x)<=4) &&
          (out.lab_mode!=='locked'||out.lab_lock.length===3),'Use a measured RGB reading to lock a roll.');
    guard([0,15].includes(out.calibration_curve.length) &&
          out.calibration_curve.every((x,i,a)=>Number.isInteger(x)&&x>=0&&x<=255&&(i%5===0||x>=a[i-1])),
          'Use an ordered scan match with five points per channel.');
    guard(!patch.calibration_stock || stocks.get(profile.stock)?.gray_card,'Select Portra 400, Gold 200 or Ektar 100 first.');
    guard(!patch.calibration_amount || out.calibration_curve.length,'Match a reference scan before adjusting its strength.');
    guard(!Object.keys(roomGroups.density).some(k=>Object.hasOwn(patch,k)) || out.base==='film' && out.strength>0,
      'Film density needs Film and a positive film strength.');
    guard(!patch.density_color || !stocks.get(profile.stock)?.monochrome,
      'Density color needs a color film stock.');
    guard(!Object.keys(roomGroups.scanner).some(k=>Object.hasOwn(patch,k)) || out.base==='film' && out.strength>0,
      'A virtual scanner needs Film and a positive film strength.');
    guard(!Object.keys(roomGroups.paper).some(k=>Object.hasOwn(patch,k)) || out.base==='film' && out.strength>0,
      'Optical printing needs Film and a positive film strength.');
    guard(!Object.keys(roomGroups.mono).some(k=>Object.hasOwn(patch,k)) || silverFilm(out),
      'Choose a supported black and white stock for filters and toning.');
    // The regular rendering endpoint validates curves, mixer arrays, studio,
    // mask constraints and stroke limits before a candidate can be accepted.
    return out;
  }
  function current() {
    guard(photo && !busy && !frame.hidden,'Open a photo and wait for the editor.');
    const opt=options();
    const value=JSON.stringify([photo,edit,opt.format,opt.edge,opt.quality,opt.preset,viewing.settings()]);
    if (value!==signature) { revision=fresh();signature=value;pending=null; }
    return revision;
  }
  function read() {
    const revision=current();
    const flat={...edit,...currentProfile()};
    const keys=[...Object.keys(keysOf()),'tone_curve','grade_hues','grade_amounts','hsl','studio',
      'grainEnabled','structure_on','response_on','retention_on','grade_on','mixer_on','glow_on','scatter_on','lab_on','lab_lock','calibration_on','calibration_curve','density_on','scanner_on','paper_on','print_on','mono_on'];
    const opt=options();
    return structuredClone({version:1,revision,mode:edit.infrared?'590nm':'visible',raw:rawFile,
      asShot,settings:Object.fromEntries(keys.map(k=>[k,flat[k]])),
      framing:{crop:edit.crop,angle:edit.angle},masks:edit.masks,brushLayers:edit.brush.map(b=>({
        name:b.name,ev:b.ev,range:b.range,enabled:b.enabled,strokes:b.strokes.length})),repairs:edit.repairs.length,
      output:{format,quality,edge:opt.edge,preset:opt.preset,...viewing.settings()}});
  }
  function capabilities() {
    const responsive=availableStocks().filter(s=>s.color_response).map(s=>s.id);
    return structuredClone({version:1,settings:keysOf(),studio,add_masks:{linear,radial,local},add_brush:{layer,stroke},
      response_guidance:responsive.length ?
        'Film color requires Film strength above zero and one of '+responsive.join(', ')+'. chemistry 0 is off, 100 standard, 200 exaggerated. It interacts across solid colors during development. interlayer acts at edges. spectral_light estimates the scene lighting independently of white balance. original bypasses it and spectral_amount blends it at 0–100%. spectral is the legacy Portra 400 daylight switch.' :
        'Film color controls are unavailable in infrared mode.',
      structure_guidance:'Emulsion structure requires Film strength above zero. With stock grain on, grain_size is a percent of the stock size (100 default), grain_clump adds irregular clusters and grain_tone favors shadows below 0 or highlights above 0. Even with grain off, dye_spread softens fine texture and film_detail adjusts edge contrast (negative softer, positive crisper). Scan grain stays independent. Inspect at 100%.',
      lab_guidance:'Film only. scatter_amount 100 enables stock-sensitive scattering. Lower scatter_backing for warmer returns. lab_ei adds exposure in stops. lab_process pushes (+) or pulls (−) development. lab_mode off allows manual printer lights, auto meters per frame, locked requires the exact lab_lock array of 3 measured RGB EV values. Never invent readings. Positive RGB points brighten that channel (12 per stop). calibration_stock aligns a gray card on portra400, gold200 or ektar100. Only adjust calibration_amount if a 15-point calibration_curve is already fitted.',
      density_guidance:'Film density needs Film with positive strength. These signed controls default to 0. Positive film_toe opens shadows, film_midtones separates middle tones and film_shoulder compresses highlights. Positive density_color enriches midtones and softens color at both extremes (color stocks only). Positive density_detail emphasizes midtone texture and eases it at the extremes. Negative values reverse each effect. This happens before grain and printing.',
      scanner_guidance:'Virtual scanners need Film with strength above zero. original keeps the stock response, frontier deepens blacks, noritsu opens shadows, drum emphasizes fine detail, minilab adds punch and neutral leaves room to edit. scanner_amount blends 0–100% independently of scan grain.',
      paper_guidance:'Optical printing needs Film with strength above zero. Set paper to endura, crystal or pearl for color, fiber or rc for B&W, off for scan only. paper_amount 100 replaces the scanner, lower values mix it back in. Positive paper_ev darkens the print. Positive paper_yellow makes color prints bluer and positive paper_magenta makes them greener. paper_contrast adjusts the paper response before the Print curve. paper_enlargement 1 gives a contact print and 6 is the default.',
      effects_guidance:'Add film effects only when requested. film_border wraps the photo in perforated 35mm or unperforated 120 film with optional stock and frame markings, independent of film_scale. leak_style selects amber, ruby or prism light from leak_side. roll_side covers roll_cut percent from one edge. Use roll_finish burn for a bright edge or blank for dark unexposed film. Keep important details visible. Use off on the relevant selector to remove an effect.',
      studio_guidance:'In studio, key_temperature and rim_temperature control each light independently of global white balance. 5600 K is neutral, lower is warmer, higher is cooler. Each light can also use a gel. Set key_gel_hue or rim_gel_hue in degrees (0 red, 60 yellow, 120 green, 180 cyan, 240 blue, 300 magenta) and its matching key_gel_strength or rim_gel_strength above 0%. Set rim above 0% for rim light. Check the preview because existing surface colors affect the result.',
      grade_hues:'3 integers 0..359',grade_amounts:'3 integers 0..100 (shadows, mids, highlights)',
      hsl:'8 triples [hue -60..60, saturation -100..100, lightness -100..100] in '+bandNames.join(', ')+' order',
      tone_curve:'2..12 monotone [input,output] integer pairs, endpoints 0 and 255, or [] for identity'});
  }
  function asImage(blob) {
    return new Promise((resolve,reject)=>{
      const reader=new FileReader();
      reader.onerror=()=>reject(new Error('Cannot read the preview.'));
      reader.onload=()=>resolve(reader.result);
      reader.readAsDataURL(blob);
    });
  }
  async function preview(recipe, {image=true,mode='fast',cx=.5,cy=.5,review=false}={}) {
    const rev=current();
    guard(object(recipe) && recipe.revision===rev,'The photo or settings changed. Start a fresh recipe.');
    validate(recipe,{version:[1],revision:[rev],settings:'object'});
    guard(recipe.version===1 && recipe.settings && JSON.stringify(recipe).length<128000,'Use a version 1 recipe under 128 KB.');
    validate({mode,cx,cy,image,review},{mode:review?['fast','fit','detail','difference']:['fast','fit','detail'],cx:unit,cy:unit,image:bool,review:bool});
    const trial=candidate(recipe.settings);
    const id=++serial;
    pending=null;
    const spec={...options(photo,trial,rawFile),trial:true,before:false,view:mode==='difference'?'fit':mode,
      x:cx,y:cy,detailWidth:800,detailHeight:600,check_highs:true,check_lows:true};
    if (mode==='difference') spec.comparison={...options(),view:'fit'};
    const response=await request(review?'codex-render':'preview',spec);
    const blob=await response.blob(), jpeg=image ? await asImage(blob) : undefined;
    guard(rev===current() && serial===id,'Preview expired. Try again.');
    const token=fresh();
    pending={token,revision:rev,trial};
    const counts=key=>JSON.parse(response.headers.get(key)||'null');
    const scene=review ? {stats:counts('X-Scene'),detailRect:response.headers.get('X-Detail-Rect'),
      content:response.headers.get('X-Content')} : {};
    return {token,revision:rev,jpeg,...scene,highs:counts('X-Highs'),lows:counts('X-Lows'),
      space:format==='jpeg'?'sRGB':'ProPhoto RGB',output:response.headers.get('X-Output')};
  }
  function discard() { serial++;pending=null; }
  async function apply(token,{copy=false}={}) {
    const rev=current();
    guard(typeof copy==='boolean' && pending && token===pending.token && rev===pending.revision,
      'Stale preview. Preview this recipe again.');
    guard(!document.querySelector('dialog[open]:not(#recipeDialog):not(#codexPanel)'),'Finish the current tool first.');
    const next=pending.trial;
    discard();
    if (copy) {
      const old=photo;
      guard(await loadPhoto('virtual-copy',{id:old}) && photo!==old,'Could not create a virtual copy.');
    }
    photoHistory.record();
    edit=next;
    adjustments.set(photo,edit);
    syncMode();
    setView(view,false);
    return {applied:true,copy};
  }
  const api=Object.freeze({read,capabilities,preview,apply,discard});
  window.digitalFilm=Object.freeze({v1:api});
})();

// The text workflow is also useful when the chat and the editor run on
// different machines. Clipboard writes and the preview download are explicit.
(() => {
  const api=window.digitalFilm.v1;
  const dialog=document.createElement('dialog');
  dialog.id='recipeDialog';
  dialog.setAttribute('aria-labelledby','recipeTitle');
  dialog.innerHTML=`
    <div class="row spread">
      <h2 id="recipeTitle">Try a recipe</h2><button id="recipeClose">Cancel</button>
    </div>
    <div id="recipeGrid">
      <div id="recipeLeft">
        <div id="recipeStage"><img id="recipePhoto" alt="Recipe preview" hidden></div>
        <div class="row spread">
          <span id="recipeCaption" class="muted">Current edit</span>
          <button id="recipeCompare" disabled>Show current</button>
        </div>
      </div>
      <div id="recipeRight">
        <strong>Ask for a first pass</strong>
        <p>Share the brief and preview with Codex, add references and describe your intent. Nothing is sent automatically.</p>
        <div class="row">
          <button id="recipeBrief">Copy brief</button>
          <button id="recipeDownload" disabled>Save preview</button>
        </div>
        <label for="recipeInput">Paste recipe JSON</label>
        <textarea id="recipeInput" spellcheck="false" maxlength="127999" placeholder='{"version":1,"settings":{"contrast":12}}'></textarea>
        <div class="row"><span class="muted">Try</span>
          <button id="recipePortrait">Soft portrait</button><button id="recipeRidge">Mountain light</button>
        </div>
        <div id="recipeStatus" role="status"></div>
      </div>
    </div>
    <div class="row" id="recipeFoot">
      <button id="recipePreview" disabled>Preview recipe</button>
      <button id="recipeApply" disabled>Apply</button>
      <button class="primary" id="recipeCopy" disabled>Apply to virtual copy</button>
    </div>`;
  document.body.append(dialog);
  const area=$('recipeInput'),image=$('recipePhoto'),run=$('recipePreview');
  const say=text=>$('recipeStatus').textContent=text;
  let source, base, trial, generation=0;
  function show(candidate) {
    const result=candidate ? trial : base;
    image.hidden=!result;
    if (result) image.src=result.jpeg;
    const rate=a=>a?.[4] ? (100*a[3]/a[4]).toFixed(2)+'%' : '—';
    $('recipeCaption').textContent=(candidate?'Recipe':'Current edit')+
      (result?' · '+result.space+' · High '+rate(result.highs)+' · Low '+rate(result.lows):'');
    $('recipeCompare').textContent=candidate?'Show current':'Show recipe';
  }
  function state(loading) {
    run.disabled=loading || !base || !area.value.trim();
    $('recipeDownload').disabled=!base;
    $('recipeApply').disabled=$('recipeCopy').disabled=loading || !trial;
    $('recipeCompare').disabled=!base || !trial;
  }
  function reset() {
    generation++;
    trial=null;
    api.discard();
    state(false);
    show(false);
    say('');
  }
  function compact(value) {
    if (Array.isArray(value)) return value.join('|');
    if (value.min!==undefined) return value.min+'..'+value.max+'/'+value.step+(value.nullable?' or null':'');
    return value;
  }
  function brief() {
    const c=api.capabilities();
    const schema=rules=>Object.fromEntries(Object.entries(rules).map(([k,v])=>[k,compact(v)]));
    return [
      'Act as my Digital Film editing assistant. Use the current preview, my intent and any references. Give one JSON object only. Preserve my framing and existing layers. Supply only changed settings as absolute values, never include files or commands.',
      'Required envelope '+JSON.stringify({version:1,revision:source.revision,settings:{}}),
      'Source '+JSON.stringify(source),
      'Available settings (min..max/step, | means choices). Strength and grain 1=100%. Stock selects film. Use development only with portra400. '+JSON.stringify(schema(c.settings)),
      'Optional color arrays. '+[c.grade_hues,c.grade_amounts,c.hsl,c.tone_curve].map((d,i)=>['grade_hues','grade_amounts','hsl','tone_curve'][i]+' '+d).join('. '),
      'Coordinates are 0..1 from top left within the cropped photograph, excluding export margins. Angles clockwise. Protect highlights. Local controls go inside settings.',
      'studio (object, set amount above zero to enable, place ellipse on subject, angle rotates the oval; key_angle and rim_angle rotate their lighting directions clockwise relative to the preset side; key_softness and rim_softness 0 hard, 50 preset, 100 soft) '+JSON.stringify(schema(c.studio)),
      c.studio_guidance,c.effects_guidance,c.response_guidance,c.structure_guidance,c.density_guidance,c.lab_guidance,c.scanner_guidance,c.paper_guidance,
      'add_masks (array, 8 total including existing). Each has type radial or linear, with corresponding fields '+JSON.stringify({radial:schema(c.add_masks.radial),linear:schema(c.add_masks.linear),either:schema(c.add_masks.local)}),
      'add_brush (array, 12 total layers including existing). Use descriptive short names and sparse normalized point paths. Radius r is relative to the short side. Example '+JSON.stringify([{name:'Ridge',ev:.3,range:'midtones',strokes:[{r:.04,feather:85,flow:45,points:[[.2,.45],[.45,.3]]}]}])+' Each layer '+JSON.stringify(schema(c.add_brush.layer))+' each stroke '+JSON.stringify(schema(c.add_brush.stroke))
    ].join('\n');
  }
  $('recipeOpen').onclick=async()=>{
    if (!edgeValid() || busy || frame.hidden) return;
    base=null;
    area.value='';
    source=api.read();
    reset();
    dialog.showModal();
    const id=generation;
    state(true);
    say('Preparing current edit…');
    try {
      const result=await api.preview({version:1,revision:source.revision,settings:{}});
      if (id!==generation) return;
      base=result;
      api.discard();
      show(false);
      say('');
    } catch (e) { if (id===generation) say(e.message); }
    finally { if (id===generation) state(false); }
  };
  area.oninput=()=>{ if (base) reset(); };
  $('recipePortrait').onclick=()=>example({studio:{style:'softbox',side:'left',amount:80,
    fill:52,rim:18,x:.5,y:.42,rx:.31,ry:.47,background:-.6},highlight_color:65,texture:-6});
  $('recipeRidge').onclick=()=>example({add_brush:[
    {name:'Lit ridge',ev:.45,range:'midtones',strokes:[{r:.09,feather:90,flow:70,points:[[.14,.54],[.38,.42],[.56,.32],[.79,.46]]}]},
    {name:'Foreground',ev:-.35,range:'all',strokes:[{r:.24,feather:90,flow:75,points:[[.06,.92],[.48,.89],[.96,.91]]}]}
  ]});
  function example(settings) {
    area.value=JSON.stringify({version:1,settings},null,2);
    if (base) { reset();run.click(); }
  }
  $('recipeBrief').onclick=async()=>{
    try {
      await navigator.clipboard.writeText(brief());
      say('Copied settings and instructions. Share the preview separately.');
    } catch { say('Clipboard unavailable. Allow clipboard access in the editor window.'); }
  };
  $('recipeDownload').onclick=()=>{
    const a=document.createElement('a');
    a.href=base.jpeg;
    a.download='Digital-Film-Preview.jpg';
    a.click();
  };
  $('recipeCompare').onclick=()=>show(image.src!==trial.jpeg);
  run.onclick=async()=>{
    reset();
    const id=generation;
    state(true);
    say('Rendering recipe…');
    try {
      const input=JSON.parse(area.value.trim().replace(/^```(?:json)?\s*|\s*```$/gi,''));
      if (input && typeof input==='object' && !Object.hasOwn(input,'revision')) input.revision=source.revision;
      if (!input?.settings || !Object.keys(input.settings).length) throw new Error('Provide changes inside settings.');
      const result=await api.preview(input);
      if (id!==generation) return;
      trial=result;
      show(true);
      say('Changes · '+Object.keys(input.settings).map(k=>k.replaceAll('_',' ')).join(', '));
    } catch(e) { if (id===generation) say(e.message); }
    finally { if (id===generation) state(false); }
  };
  async function commit(copy) {
    state(true);
    try {
      await api.apply(trial.token,{copy});
      dialog.close();
      notify(copy?'Recipe applied to a new virtual copy.':'Recipe applied. Undo returns to your previous edit.');
    } catch (e) { reset();say(e.message); }
  }
  $('recipeApply').onclick=()=>commit(false);
  $('recipeCopy').onclick=()=>commit(true);
  $('recipeClose').onclick=()=>dialog.close();
  dialog.onclose=()=>{
    generation++;
    api.discard();
    image.removeAttribute('src');
    source=base=trial=null;
  };
})();
