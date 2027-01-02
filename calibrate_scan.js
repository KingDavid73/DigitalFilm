// Paired-patch color matching. Only the five values per channel leave this dialog.
function openScanMatch(onApply, alignment) {
  if (document.getElementById('scanMatchDialog')) return;
  const levels = [0,64,128,192,255], luma = [.2126,.7152,.0722];
  const gray = rgb => rgb.reduce((n,v,i) => n + v*luma[i],0);
  const settings = {...options(),calibration_stock:alignment,view:'fast',before:false,calibration_curve:[],calibration_amount:0,
    film_border:'off',leak_style:'off',roll_side:'off',preset:'',edge:0,intent:'master',master_negative:false};
  for (const k of ['difference','show_mask','show_band','show_brush','pick_color','trial']) delete settings[k];
  const silver = ['fiber','rc'].includes(settings.paper) && settings.paper_amount === 100;
  const mono = settings.saturation <= -100 || (settings.strength >= 1 &&
    (stocks.get(settings.stock)?.monochrome || silver));

  // Orthogonal projection onto bounded, nondecreasing knot values using pooled
  // adjacent violators. Submitted integers remain monotone after rounding.
  function project(x) {
    const blocks = [];
    for (const v of x) {
      let sum=v, count=1;
      while (blocks.length && blocks.at(-1).mean > sum/count) {
        const prev = blocks.pop();
        sum += prev.sum;
        count += prev.count;
      }
      blocks.push({sum,count,mean:sum/count});
    }
    return blocks.flatMap(b => Array(b.count).fill(Math.min(255,Math.max(0,b.mean))));
  }

  function segment(x) {
    const i = Math.min(3,Math.floor(x/64));
    return [i,(x-levels[i])/(levels[i+1]-levels[i])];
  }

  // The renderer blends the change in linear light when film strength is
  // below 100%. Show that blend without altering the fitted, reusable curve.
  const strength = Math.min(1,settings.strength);
  const linear = x => x<=.04045 ? x/12.92 : ((x+.055)/1.055)**2.4;
  function mapChannel(row,x) {
    const [i,t] = segment(x);
    const target = row[i]+t*(row[i+1]-row[i]);
    if (strength===1) return target;
    const y = (1-strength)*linear(x/255)+strength*linear(target/255);
    return 255*(y<=.0031308 ? 12.92*y : 1.055*y**(1/2.4)-.055);
  }

  function fit(channel) {
    // Least squares with a weak prior toward identity. Penalize abrupt changes
    // in slope between neighboring intervals, especially in unsampled regions.
    const A = levels.map((_,i)=>levels.map((_,j)=>i===j ? .10 : 0));
    const b = levels.map(v=>v*.10);
    function observe(start,w,target,amount) {
      w.forEach((u,i)=>{
        b[start+i] += amount*u*target;
        w.forEach((v,j)=>A[start+i][start+j] += amount*u*v);
      });
    }
    for (const [source,scan] of pairs) {
      const [i,t] = segment(source.rgb[channel]);
      observe(i,[1-t,t],scan.rgb[channel],1);
    }
    for (let i=0;i<3;i++)
      observe(i,[1,-2,1],levels[i]-2*levels[i+1]+levels[i+2],.07);
    const norm = Math.max(...A.map(row=>row.reduce((n,v)=>n+Math.abs(v),0)));
    let x = levels;
    for (let iter=0;iter<180;iter++) {
      const next = project(x.map((v,i)=>v+(b[i]-A[i].reduce((n,a,j)=>n+a*x[j],0))/norm));
      if (next.every((v,i)=>Math.abs(v-x[i])<.0001)) break;
      x = next;
    }
    return x.map(Math.round);
  }

  const modal = document.createElement('dialog');
  modal.id = 'scanMatchDialog';
  modal.setAttribute('aria-labelledby','scanMatchTitle');
  modal.setAttribute('aria-describedby','smHelp');
  modal.innerHTML = `
    <div class="smHead">
      <h2 id="scanMatchTitle">Match a film scan</h2>
      <input id="smFile" type="file" accept="image/jpeg,image/png,.jpg,.jpeg,.png" hidden>
      <button type="button" id="smChoose" autofocus>Choose scan…</button>
    </div>
    <p id="smHelp">Choose a JPEG or PNG of the same scene. Click corresponding areas in both images, starting with a shadow, a midtone and a highlight. Avoid glare and edges.</p>
    <div id="smPanels">
      ${['Current edit','Film scan'].map((title,i)=>`
        <div class="smPanel">
          <div class="smLabel">
            <strong>${title}</strong>
            ${i ? '<span id="smFileName">Local file</span>' :
              '<label><input type="checkbox" id="smPreview" disabled checked> Preview match</label>'}
          </div>
          <div class="smStage">
            <span id="smWaiting${i}">${i ? 'Waiting for a scan' : 'Rendering without a scan match…'}</span>
            <div class="smImage" hidden>
              <canvas role="button" aria-label="Sample ${title.toLowerCase()}" aria-describedby="smKeyboard" tabindex="0"></canvas>
              <div class="smPins" aria-hidden="true"></div><i class="smCursor" aria-hidden="true"></i>
            </div>
          </div>
        </div>`).join('')}
    </div>
    <div class="smToolbar">
      <strong id="smCount"></strong>
      <button type="button" id="smUndo">Undo</button>
      <button type="button" id="smClear" class="plain">Clear</button>
      <span id="smError"></span>
    </div>
    <div id="smPairs"></div>
    <p id="smStatus" role="status"></p>
    <p id="smKeyboard">Arrow keys move the sample point. Hold Shift for larger steps. Press Enter to sample.</p>
    <div class="smFoot">
      <span>Only the fitted curve is kept. The scan stays on this device.</span>
      <button type="button" id="smCancel">Cancel</button>
      <button type="button" class="primary" id="smApply" disabled>Apply match</button>
    </div>`;
  document.body.append(modal);
  const el = id => modal.querySelector('#sm'+id);
  const controller = new AbortController();
  const canvases = [...modal.querySelectorAll('canvas')];
  const images = [null,null], pairs = [];
  let pending = null, curve = null, sequence = 0;

  async function load(side,blob) {
    const token = side ? ++sequence : 0;
    if (side) {
      images[1] = null;
      pairs.length = 0;
      pending = null;
      el('FileName').textContent = '';
      canvases[1].parentElement.hidden = true;
      el('Waiting1').hidden = false;
      el('Waiting1').textContent = 'Opening scan…';
      refresh();
    }
    const url = URL.createObjectURL(blob);
    try {
      const photo = new Image();
      photo.src = url;
      await photo.decode();
      if (!modal.open || (side && token !== sequence)) return;
      const canvas = canvases[side];
      const scale = Math.min(1,1600/Math.max(photo.naturalWidth,photo.naturalHeight));
      canvas.width = Math.max(1,Math.round(photo.naturalWidth*scale));
      canvas.height = Math.max(1,Math.round(photo.naturalHeight*scale));
      const ctx = canvas.getContext('2d',{willReadFrequently:true});
      ctx.fillStyle = '#fff';
      ctx.fillRect(0,0,canvas.width,canvas.height);
      ctx.drawImage(photo,0,0,canvas.width,canvas.height);
      images[side] = ctx.getImageData(0,0,canvas.width,canvas.height);
      canvas.parentElement.style.setProperty('--smRatio',canvas.width/canvas.height);
      canvas.parentElement.hidden = false;
      el('Waiting'+side).hidden = true;
      if (side) el('FileName').textContent = blob.name;
      refresh();
    } catch {
      if (modal.open && (!side || token===sequence))
        el('Waiting'+side).textContent = side ? 'Cannot read the scan. Choose a JPEG or PNG.' : 'Could not decode the preview.';
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  function patch(side,u,v) {
    const {data,width,height} = images[side], rgb = [0,0,0];
    const x = Math.round(u*(width-1)), y = Math.round(v*(height-1));
    const radius = Math.max(1,Math.round(Math.min(width,height)*.005));
    let count=0;
    for (let j=Math.max(0,y-radius);j<=Math.min(height-1,y+radius);j++) {
      for (let i=Math.max(0,x-radius);i<=Math.min(width-1,x+radius);i++) {
        for (let c=0;c<3;c++) rgb[c] += data[(j*width+i)*4+c];
        count++;
      }
    }
    return {u,v,rgb:rgb.map(n=>n/count)};
  }

  function select(side,u,v) {
    if (!images.every(Boolean)) return;
    const point = patch(side,u,v);
    if (pending && pending.side!==side) {
      pairs.push(side ? [pending.point,point] : [point,pending.point]);
      pending = null;
    } else pending = {side,point};
    refresh();
  }

  function renderMatch() {
    if (!images[0]) return;
    const input = images[0], ctx = canvases[0].getContext('2d');
    if (!curve || !el('Preview').checked) return ctx.putImageData(input,0,0);
    const lut = curve.map(row=>Uint8ClampedArray.from({length:256},(_,x)=>mapChannel(row,x)));
    const result = new ImageData(new Uint8ClampedArray(input.data),input.width,input.height);
    for (let i=0;i<result.data.length;i+=4)
      for (let c=0;c<3;c++) result.data[i+c] = lut[c][input.data[i+c]];
    ctx.putImageData(result,0,0);
  }

  function pins() {
    for (const [side,canvas] of canvases.entries()) {
      const wrap = canvas.nextElementSibling;
      wrap.replaceChildren();
      function mark({u,v},number) {
        const dot = document.createElement('span');
        dot.textContent = number;
        dot.style.left = u*100+'%';
        dot.style.top = v*100+'%';
        wrap.append(dot);
      }
      pairs.forEach((pair,i)=>mark(pair[side],i+1));
      if (pending?.side===side) mark(pending.point,'+');
    }
    el('Pairs').replaceChildren();
    pairs.forEach((pair,i)=>{
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.setAttribute('aria-label','Remove pair '+(i+1));
      remove.title = 'Remove this pair';
      remove.append(i+1+'');
      for (const p of pair) {
        const chip = document.createElement('i');
        chip.style.backgroundColor = 'rgb('+p.rgb.map(Math.round).join(',')+')';
        remove.append(chip);
      }
      remove.append('×');
      remove.onclick = () => { pairs.splice(i,1); refresh(); el('Undo').focus(); };
      el('Pairs').append(remove);
    });
  }

  function refresh() {
    pins();
    const n = pairs.length, ready = images.every(Boolean);
    el('Count').textContent = n+(n===1 ? ' pair' : ' pairs');
    el('Undo').disabled = el('Clear').disabled = !n && !pending;
    for (const canvas of canvases) canvas.setAttribute('aria-disabled',String(!ready));
    let hint = '';
    curve = null;
    el('Error').textContent = '';
    if (n>=3) {
      const range = side => {
        const tones = pairs.map(pair=>gray(pair[side].rgb));
        return Math.max(...tones)-Math.min(...tones);
      };
      if (range(0)<48 || range(1)<24)
        hint = 'The samples cover too little brightness range. Add a lighter and a darker pair.';
      else {
        curve = [0,1,2].map(fit);
        if (mono) {
          const neutral = levels.map((_,i)=>Math.round(gray(curve.map(row=>row[i]))));
          curve = [neutral,neutral,neutral];
        }
        let before=0, after=0;
        for (const [a,b] of pairs) for (let c=0;c<3;c++) {
          const target = mono ? gray(b.rgb) : b.rgb[c];
          before += Math.abs(a.rgb[c]-target);
          after += Math.abs(mapChannel(curve[c],a.rgb[c])-target);
        }
        const score = v => (v/(3*n)).toFixed(1);
        el('Error').textContent = 'Mean patch error '+score(before)+' → '+score(after)+' / 255';
        hint = 'Approximate preview. '+(mono ? 'This edit uses a neutral curve. ' : '')+
          'Add more pairs or remove a pair by selecting its swatches.';
      }
    } else if (ready) hint = 'Choose at least three matching pairs across dark, middle and light tones.';
    if (pending) hint = pending.side ? 'Select the same area in the current edit.' : 'Select the same area in the film scan.';
    el('Preview').disabled = !curve;
    el('Apply').disabled = !curve || Boolean(pending);
    el('Status').textContent = hint;
    renderMatch();
  }

  const clamp = v => Math.max(0,Math.min(1,v));
  canvases.forEach((canvas,side)=>{
    let u=.5, v=.5;
    const cursor = canvas.parentElement.querySelector('.smCursor');
    function position() {
      cursor.style.left = u*100+'%';
      cursor.style.top = v*100+'%';
      canvas.setAttribute('aria-label','Sample '+(side ? 'scan' : 'edit')+' at '+Math.round(100*u)+'%, '+Math.round(100*v)+'%');
    }
    canvas.onclick = event => {
      const rect = canvas.getBoundingClientRect();
      if (event.detail) {
        u = clamp((event.clientX-rect.left)/rect.width);
        v = clamp((event.clientY-rect.top)/rect.height);
      }
      position();
      select(side,u,v);
    };
    canvas.onkeydown = event => {
      if (!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Enter',' '].includes(event.key)) return;
      event.preventDefault();
      const step = event.shiftKey ? .05 : .01;
      if (event.key==='ArrowRight') u = clamp(u+step);
      else if (event.key==='ArrowLeft') u = clamp(u-step);
      else if (event.key==='ArrowUp') v = clamp(v-step);
      else if (event.key==='ArrowDown') v = clamp(v+step);
      else if (!event.repeat) select(side,u,v);
      position();
    };
  });
  el('Choose').onclick = () => el('File').click();
  el('File').onchange = event => {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    if (!['image/jpeg','image/png'].includes(file.type)) {
      el('Status').textContent = 'Choose a JPEG or PNG scan.';
      return;
    }
    load(1,file);
  };
  el('Preview').onchange = renderMatch;
  el('Undo').onclick = () => { if (pending) pending=null; else pairs.pop(); refresh(); };
  el('Clear').onclick = () => { pending=null; pairs.length=0; refresh(); };
  el('Cancel').onclick = () => modal.close();
  el('Apply').onclick = () => {
    if (!curve || pending) return;
    if (options().id!==settings.id) {
      el('Status').textContent = 'The current photo changed. Reopen the match for that photo.';
      return;
    }
    const fitted = curve.flat();
    modal.close();
    onApply(fitted);
  };
  modal.onclose = () => { controller.abort(); modal.remove(); };
  modal.showModal();
  refresh();
  request('preview',settings,null,controller.signal).then(response=>response.blob())
    .then(blob=>{ if (modal.open) return load(0,blob); })
    .catch(error=>{ if (modal.open) el('Waiting0').textContent = error.message || 'Cannot load preview.'; });
}
