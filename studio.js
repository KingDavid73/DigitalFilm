// The studio dialog renders a draft. Only Apply changes the current photo.
const studioLight = (() => {
  const panel = $('studioPanel');
  const looks = {
    softbox:  ['Softbox', 50,15,-.60,'A broad side light with soft shadows.'],
    split:    ['Split',   12,10,-.65,'A strong side light with very little fill.'],
    beauty:   ['Beauty',  80, 8,-.15,'Soft frontal light with extra fill under the face.'],
    'low-key':['Low key',  8,53,-1.30,'A darker setting with a narrow highlight at the edge.'],
    'high-key':['High key',85,28,.65,'A bright background and gentle, wrapping light.']
  };
  // Preset direction coefficients match Studio.gain in local_light.py.
  const keyDirection={softbox:[.82,.46],split:[1,.07],beauty:[.14,.65],
    'low-key':[.92,.48],'high-key':[.50,.29]};
  panel.setAttribute('aria-labelledby','studioTitle');
  panel.innerHTML = `
    <div id="studioHead" class="row spread">
      <h2 id="studioTitle">Studio lighting</h2>
      <div class="row">
        <label class="row"><input id="studioGuide" type="checkbox" checked>Guide</label>
        <button id="studioBypass" aria-pressed="false" title="Show the edit with Studio off (backslash)">Without Studio</button>
        <button id="studioDiff" aria-pressed="false" title="Amplify the lighting change six times">6× diff</button>
      </div>
    </div>
    <div id="studioBody">
      <div id="studioStage">
        <div id="studioPhoto" tabindex="0" role="group" aria-label="Subject position" aria-describedby="studioHelp" hidden>
          <img id="studioImage" alt="Studio lighting preview" draggable="false">
          <div id="studioOval" aria-hidden="true">
            <i class="pin"></i><i data-axis="left"></i><i data-axis="right"></i>
            <i data-axis="top"></i><i data-axis="bottom"></i>
          </div>
          <div class="studioLightGuide" id="studioKeyGuide" aria-hidden="true"><i></i><span data-light="key_angle" title="Drag to rotate the key light">K</span></div>
          <div class="studioLightGuide rim" id="studioRimGuide" aria-hidden="true"><i></i><span data-light="rim_angle" title="Drag to rotate the rim light">R</span></div>
        </div>
        <span id="studioProof" hidden></span>
        <span id="studioProgress" role="status" hidden></span>
      </div>
      <div id="studioControls">
        <div id="studioLooks" role="group" aria-label="Lighting styles"></div>
        <p id="studioDescription" class="muted"></p>
        <div class="row spread" id="studioSide">
          <span>Light starting side</span>
          <div class="segment" role="group" aria-label="Key light position">
            <button data-side="left" title="Restore preset directions from the left">Left</button><button data-side="right" title="Restore preset directions from the right">Right</button>
          </div>
        </div>
        <div id="studioLighting"></div>
        <p class="muted" id="studioDirectionHint">Drag K or R to aim each light. Softness runs from hard (0%) through the preset (50%) to soft (100%). Fill follows the key.</p>
        <div id="studioColor" role="group" aria-labelledby="studioColorLabel">
          <div class="row spread">
            <strong id="studioColorLabel">Light color</strong>
            <div class="segment" role="group" aria-label="Adjust light color">
              <button id="studioColorKey" aria-controls="studioKeyTemp studioKeyGel">Key</button>
              <button id="studioColorRim" aria-controls="studioRimTemp studioRimGel">Rim</button>
            </div>
          </div>
          <p id="studioRimOff" role="status" hidden>Raise Rim above 0% to see the rim color.</p>
          <div id="studioKeyTemp"></div>
          <div id="studioRimTemp" hidden></div>
          <div id="studioGels" role="group" aria-label="Gel filters">
            <button id="studioGelClear" title="Remove gel and keep the temperature" aria-label="Remove gel"></button>
          </div>
          <div id="studioKeyGel"></div>
          <div id="studioRimGel" hidden></div>
          <div class="row spread">
            <span class="muted" id="studioTempHint">5600 K is neutral.</span>
            <button id="studioColorReset" class="plain">Reset color</button>
          </div>
        </div>
        <div class="row spread" id="studioPosition">
          <strong>Subject area</strong>
          <button id="studioCenter" class="plain">Reset position</button>
        </div>
        <div id="studioShape"></div>
        <p id="studioHelp" class="muted">Drag the oval over your subject. Pull the white dots to resize. Oval rotation aligns the subject shape. Use the arrow keys to nudge, Shift for larger steps and H to hide the guide.</p>
        <p id="studioNote" class="muted">This effect shapes the existing light inside and around the oval. It approximates studio lighting without detecting faces or depth.</p>
      </div>
    </div>
    <div id="studioFoot" class="row">
      <button id="studioRemove" class="plain">Turn off</button>
      <button id="studioCancel">Cancel</button>
      <button id="studioApply" class="primary">Apply</button>
    </div>`;
  const photoBox = $('studioPhoto'), image = $('studioImage'), guide = $('studioGuide');
  const oval = $('studioOval'), stage = $('studioStage');
  const clamp = (v,lo,hi) => Math.min(hi,Math.max(lo,v));
  const round = v => Math.round(v*1000)/1000;
  const sliders = [];
  let draft, proof, url, drag;
  let sequence = 0, timer, pending = false, rendering = false;

  function sync() {
    const amount = edit.studio.amount;
    $('studioOpen').classList.toggle('active',amount>0);
    $('studioState').textContent = amount ? Math.round(amount)+'%' : '';
    $('studioOpen').title = amount ? looks[edit.studio.style][0]+' · '+amount+'% · Edit studio lighting' :
      'Shape a key light, fill, rim and background';
  }

  function range(parent,key,name,min,max,step,unit,scale=1) {
    const row = document.createElement('div');
    row.className = 'studioSlider';
    row.innerHTML = `<label for="studio-${key}">${name}</label><input type="range" id="studio-${key}">
      <output class="mono" for="studio-${key}"></output>`;
    $(parent).append(row);
    const input = row.querySelector('input'), value = row.querySelector('output');
    Object.assign(input,{min,max,step});
    if (key.endsWith('_softness')) {
      input.title='0% hard light · 50% preset softness · 100% soft light';
      input.setAttribute('aria-describedby','studioDirectionHint');
    }
    sliders.push(() => {
      const v = draft[key]*scale;
      input.value = v;
      const position = n => clamp((n-min)/(max-min)*100,0,100)+'%';
      input.style.setProperty('--start',position(Math.min(0,v)));
      input.style.setProperty('--end',position(Math.max(0,v)));
      value.textContent = (step<1 ? (v>0?'+':'')+v.toFixed(2) : Math.round(v))+unit;
      input.setAttribute('aria-valuetext',value.textContent);
    });
    input.oninput = () => change({[key]:input.valueAsNumber/scale});
    input.ondblclick = () => change({[key]:key==='amount' ? 100 : studioDefaults[key]});
    return input;
  }
  range('studioLighting','amount','Intensity',0,150,1,'%');
  range('studioLighting','key_angle','Key rotation',-180,180,1,'°');
  range('studioLighting','key_softness','Key softness',0,100,1,'%');
  range('studioLighting','fill','Fill',0,100,1,'%');
  range('studioLighting','rim','Rim',0,100,1,'%');
  range('studioLighting','rim_angle','Rim rotation',-180,180,1,'°');
  range('studioLighting','rim_softness','Rim softness',0,100,1,'%');
  range('studioLighting','background','Background',-2,2,.05,' EV');
  range('studioShape','rx','Width',4,200,1,'%',200);
  range('studioShape','ry','Height',4,200,1,'%',200);
  range('studioShape','angle','Oval rotation',-180,180,1,'°');

  const lights = {key:'Key', rim:'Rim'};
  let colorLight = 'key';
  function selectHue(light,hue) {
    const strength = light+'_gel_strength';
    change({[light+'_gel_hue']:hue,[strength]:draft[strength] || 70});
  }
  for (const [light,name] of Object.entries(lights)) {
    const temp = range('studio'+name+'Temp',light+'_temperature','Temperature',2000,12000,100,' K');
    temp.setAttribute('aria-describedby','studioTempHint');
    temp.title = 'Lower for warmer light, higher for cooler light';
    const hue = range('studio'+name+'Gel',light+'_gel_hue','Gel hue',0,360,1,'°');
    hue.title = 'Selecting a hue turns on a cleared gel at 70% strength';
    hue.oninput = () => selectHue(light,hue.valueAsNumber);
    range('studio'+name+'Gel',light+'_gel_strength','Gel strength',0,100,1,'%');
    $('studioColor'+name).onclick = () => {
      colorLight = light;
      updateColors();
    };
  }
  const gels = [[0,'Red'],[30,'Amber'],[55,'Yellow'],[120,'Green'],[180,'Cyan'],
    [210,'Azure'],[240,'Blue'],[270,'Violet'],[300,'Magenta']];
  for (const [hue,name] of gels) {
    const button = document.createElement('button');
    button.dataset.hue = hue;
    button.title = name+' gel · '+hue+'°';
    button.setAttribute('aria-label',button.title);
    button.style.setProperty('--gel',`hsl(${hue} 85% 64%)`);
    button.onclick = () => selectHue(colorLight,hue);
    $('studioGels').append(button);
  }
  $('studioGelClear').onclick = () => change({[colorLight+'_gel_strength']:0});
  $('studioColorReset').onclick = () => {
    const values = {};
    for (const field of ['temperature','gel_hue','gel_strength']) {
      const key = colorLight+'_'+field;
      values[key] = studioDefaults[key];
    }
    change(values);
  };
  function updateColors() {
    for (const [light,name] of Object.entries(lights)) {
      const active = light===colorLight, temp = draft[light+'_temperature'];
      const hue = draft[light+'_gel_hue'], strength = draft[light+'_gel_strength'];
      const id = 'studioColor'+name;
      pressed(id,active);
      $('studio'+name+'Temp').hidden = !active;
      $('studio'+name+'Gel').hidden = !active;
      // The swatch hints at the source color. The photo shows its surface response.
      const mix = temp<5600 ? (5600-temp)/3600 : (temp-5600)/6400;
      const source = `color-mix(in srgb, white, ${temp<5600?'#ff993c':'#82b7ff'} ${mix*100}%)`;
      const gel = `hsl(${hue} 85% 64%)`;
      $(id).style.setProperty('--light',`color-mix(in srgb, ${source}, ${gel} ${strength}%)`);
      $(id).title = name+' · '+temp+' K'+(strength?' · '+hue+'° gel at '+strength+'%':' · No gel');
      if (active) {
        $('studioColor').style.setProperty('--gel',gel);
        pressed('studioGelClear',!strength);
        for (const b of $('studioGels').querySelectorAll('[data-hue]')) {
          b.setAttribute('aria-pressed',String(strength>0 && Number(b.dataset.hue)===hue%360));
        }
      }
    }
    $('studioRimOff').hidden = colorLight!=='rim' || draft.rim>0;
    $('studioColorReset').title = 'Restore '+colorLight+' to 5600 K with no gel';
  }
  for (const [style,[name,fill,rim,background]] of Object.entries(looks)) {
    const button = document.createElement('button');
    button.dataset.style = style;
    button.innerHTML = `<span aria-hidden="true"></span>${name}`;
    button.onclick = () => change({style,fill,rim,background,key_softness:50,rim_softness:50,amount:draft.amount || 100});
    $('studioLooks').append(button);
  }
  for (const button of panel.querySelectorAll('[data-side]')) {
    button.onclick = () => change({side:button.dataset.side,key_angle:0,rim_angle:0});
  }
  function baseAngle(key,w,h) {
    const sign=draft.side==='left'?-1:1;
    const [lateral,elevation]=keyDirection[draft.style];
    const [a,b]=key==='key_angle'?[sign*lateral,-elevation]:[-sign,-.25];
    return Math.atan2(b/(draft.ry*h),a/(draft.rx*w))*180/Math.PI + draft.angle;
  }
  function lightGuide(id,key,w,h,fraction) {
    const g=$(id), line=g.querySelector('i'), handle=g.querySelector('span');
    const angle=(baseAngle(key,w,h)+draft[key])*Math.PI/180;
    const c=Math.cos(angle),s=Math.sin(angle),a=angle-draft.angle*Math.PI/180;
    // Intersect the ray with the ellipse, then keep the handle on the photo.
    let distance=fraction/Math.hypot(Math.cos(a)/(draft.rx*w),Math.sin(a)/(draft.ry*h));
    const x=draft.x*w,y=draft.y*h;
    const edge=(p,dir,size)=>dir>0?(size-14-p)/dir:dir<0?(14-p)/dir:Infinity;
    distance=Math.min(distance,edge(x,c,w),edge(y,s,h));
    g.hidden=!guide.checked || !!proof || distance<22 || (key==='rim_angle' && !draft.rim) || !draft.amount
      || x<0 || x>w || y<0 || y>h;
    if (g.hidden) return;
    Object.assign(line.style,{left:x+'px',top:y+'px',width:distance+'px',transform:'rotate('+angle+'rad)'});
    Object.assign(handle.style,{left:x+c*distance+'px',top:y+s*distance+'px'});
  }
  function layout() {
    if (!panel.open || photoBox.hidden || !image.naturalWidth) return;
    const scale = Math.min(stage.clientWidth/image.naturalWidth, stage.clientHeight/image.naturalHeight);
    Object.assign(photoBox.style,{width:image.naturalWidth*scale+'px',height:image.naturalHeight*scale+'px'});
    oval.hidden = !guide.checked || !!proof;
    Object.assign(oval.style,{left:draft.x*100+'%',top:draft.y*100+'%',width:draft.rx*200+'%',
      height:draft.ry*200+'%',transform:'translate(-50%,-50%) rotate('+draft.angle+'deg)'});
    const w=image.naturalWidth*scale,h=image.naturalHeight*scale;
    lightGuide('studioKeyGuide','key_angle',w,h,.68);
    lightGuide('studioRimGuide','rim_angle',w,h,.91);
  }
  new ResizeObserver(layout).observe(stage);

  // Keep one preview in flight. Skip obsolete results during fast drags, even
  // if the dialog has closed and reopened on a different photo.
  function status(text) {
    $('studioProgress').textContent = text;
    $('studioProgress').hidden = !text;
  }
  async function preview() {
    if (!pending || rendering || !panel.open) return;
    rendering = true;
    pending = false;
    const version = sequence;
    let next;
    try {
      const settings = {...options(), trial:true, content_only:true, view:'fast', before:false, edge:0, preset:'',
        studio:proof==='off' ? {...draft,amount:0} : draft};
      if (proof==='diff') settings.difference = 'studio';
      const response = await request('preview',settings);
      if (version!==sequence) return;
      next = URL.createObjectURL(await response.blob());
      const decoded = new Image();
      decoded.src = next;
      await decoded.decode();
      if (version!==sequence) return;
      if (url) URL.revokeObjectURL(url);
      url = image.src = next;
      photoBox.hidden = false;
      status('');
      layout();
      $('studioApply').disabled = false;
    } catch (error) {
      if (version===sequence) {
        status(error.message);
        $('studioApply').disabled = true;
      }
    } finally {
      if (next && next!==url) URL.revokeObjectURL(next);
      rendering = false;
      if (pending) preview();
    }
  }
  function change(values,delay=90) {
    const w=image.naturalWidth,h=image.naturalHeight;
    const shapeChanged=w && h && ['rx','ry','angle'].some(k=>Object.hasOwn(values,k));
    const directions=shapeChanged?Object.fromEntries(['key_angle','rim_angle'].map(k=>[k,baseAngle(k,w,h)+draft[k]])):null;
    Object.assign(draft,values);
    // Repositioning the oval should not swing the lights with it.
    if (directions) for (const k of Object.keys(directions)) {
      if (!Object.hasOwn(values,k)) {
        const delta=directions[k]-baseAngle(k,w,h);
        draft[k]=round(((delta+180)%360+360)%360-180);
      }
    }
    if (proof==='off' && Object.keys(values).length) proof = '';
    for (const b of panel.querySelectorAll('[data-style],[data-side]')) {
      b.setAttribute('aria-pressed',String(b.dataset.style===draft.style || b.dataset.side===draft.side));
    }
    $('studioLooks').classList.toggle('reverse',draft.side==='right');
    $('studioDescription').textContent = looks[draft.style][4];
    pressed('studioBypass',proof==='off');
    pressed('studioDiff',proof==='diff');
    $('studioProof').hidden = !proof;
    $('studioProof').textContent = proof==='off' ? 'Without Studio' : '6× difference · Studio';
    guide.disabled = !!proof;
    $('studioRemove').disabled = !draft.amount;
    sliders.forEach(update=>update());
    updateColors();
    layout();
    sequence++;
    clearTimeout(timer);
    pending = false;
    status('Updating…');
    timer = setTimeout(()=>{pending=true; preview();},delay);
  }
  image.onload = layout;
  guide.onchange = layout;
  $('studioCenter').onclick = () => change({x:.5,y:.45,rx:.32,ry:.48,angle:0});
  $('studioBypass').onclick = () => {proof = proof==='off' ? '' : 'off'; change({},0);};
  $('studioDiff').onclick = () => {proof = proof==='diff' ? '' : 'diff'; change({},0);};
  $('studioRemove').onclick = () => {proof = ''; change({amount:0},0);};
  $('studioCancel').onclick = () => panel.close();
  $('studioApply').onclick = () => {
    edit.studio = {...draft};
    panel.close();
    sync();
    setView(view,false);
  };
  $('studioOpen').onclick = () => {
    if (busy || !photo) return;
    draft = {...studioDefaults,...edit.studio, amount:edit.studio.amount || 100};
    colorLight = 'key';
    proof = '';
    guide.checked = true;
    photoBox.hidden = true;
    $('studioApply').disabled = true;
    panel.showModal();
    $('studioControls').scrollTop = 0;
    change({},0);
  };
  panel.onclose = () => {
    sequence++;
    clearTimeout(timer);
    pending = false;
    drag = null;
    if (url) URL.revokeObjectURL(url);
    url = null;
    image.removeAttribute('src');
  };
  photoBox.onpointerdown = e => {
    if (e.button!==0 || drag || proof) return;
    e.preventDefault();
    photoBox.focus({preventScroll:true});
    guide.checked = true;
    photoBox.setPointerCapture(e.pointerId);
    const rect = photoBox.getBoundingClientRect();
    const axis = e.target.dataset.axis, light=e.target.dataset.light;
    if (light) {drag={id:e.pointerId,rect,light};return;}
    const dx = e.clientX-rect.left-draft.x*rect.width, dy = e.clientY-rect.top-draft.y*rect.height;
    const inside = oval.contains(e.target);
    drag = {id:e.pointerId,rect,axis,dx:inside?dx:0,dy:inside?dy:0};
    if (!inside) photoBox.onpointermove(e);
    layout();
  };
  photoBox.onpointermove = e => {
    if (e.pointerId!==drag?.id) return;
    const {rect,axis,dx,dy,light} = drag, {width:w,height:h} = rect;
    const px = e.clientX-rect.left, py = e.clientY-rect.top;
    if (light) {
      const x=px-draft.x*w,y=py-draft.y*h;
      if (Math.hypot(x,y)<5) return;
      let delta=(Math.atan2(y,x)*180/Math.PI-baseAngle(light,w,h)+540)%360-180;
      if (e.shiftKey) delta=Math.round(delta/15)*15;
      return change({[light]:Math.round(delta)});
    }
    if (!axis) return change({x:clamp((px-dx)/w,0,1),y:clamp((py-dy)/h,0,1)});
    const u = px-draft.x*w, v = py-draft.y*h;
    const a = draft.angle*Math.PI/180;
    if (axis==='left' || axis==='right') change({rx:clamp(Math.abs(u*Math.cos(a)+v*Math.sin(a))/w,.02,1)});
    else change({ry:clamp(Math.abs(v*Math.cos(a)-u*Math.sin(a))/h,.02,1)});
  };
  photoBox.onlostpointercapture = () => {drag=null;};
  panel.onkeydown = e => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat && !e.key.startsWith('Arrow')) return;
    if (e.key.toLowerCase()==='h') guide.click();
    if (e.key==='\\') $('studioBypass').click();
    if (e.key==='Enter' && !e.target.closest('button')) $('studioApply').click();
    if (e.target!==photoBox || !e.key.startsWith('Arrow') || proof) return;
    e.preventDefault();
    const step = e.shiftKey ? 10 : 1;
    const dx = (e.key==='ArrowRight')-(e.key==='ArrowLeft');
    const dy = (e.key==='ArrowDown')-(e.key==='ArrowUp');
    change({x:clamp(draft.x+dx*step/photoBox.clientWidth,0,1),y:clamp(draft.y+dy*step/photoBox.clientHeight,0,1)});
  };
  return {sync};
})();
