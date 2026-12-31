// The editable stage follows the print sliders. The graph above shows both together.
function initCurveEditor(changed) {
  const root = $('pointEditor');
  root.innerHTML = `
    <details><summary>Point curve <span id="pointCount"></span></summary>
      <svg id="pointGraph" tabindex="0" role="group" aria-label="Luminance point curve. Click to add points. Arrow keys move the selected point. Delete removes it."></svg>
      <div class="levels">
        <label>Input <input id="pointInput" type="number" min="0" max="255"></label>
        <label>Output <input id="pointOutput" type="number" min="0" max="255"></label>
      </div>
      <div class="row spread"><button id="pointRemove">Remove point</button>
        <button id="pointClear" class="plain">Reset curve</button></div>
      <p>Click to add a point. Drag or use the arrow keys to adjust. Endpoints set black and white. The graph above includes the print sliders.</p>
    </details>`;
  const svg = $('pointGraph'), input = $('pointInput'), output = $('pointOutput');
  const points = () => edit.tone_curve.length ? edit.tone_curve : [[0,0],[255,255]];
  const clamp = (v,a,b) => Math.min(b,Math.max(a,Math.round(v)));
  let current = 0, held = null;
  const pad = 10;
  // Match the renderer's monotone cubic Hermite tangents on the 0–255 grid.
  function tangents(p) {
    const h = [], s = [];
    for(let i=1;i<p.length;i++) {
      h.push(p[i][0]-p[i-1][0]);
      s.push((p[i][1]-p[i-1][1])/h[i-1]);
    }
    if (p.length===2) return [s[0],s[0]];
    const end = (i,j)=>Math.max(0,((2*h[i]+h[j])*s[i]-h[i]*s[j])/(h[i]+h[j]));
    return p.map((_,i)=>{
      if (!i) return end(0,1);
      if (i===p.length-1) return end(i-1,i-2);
      if (!s[i-1] || !s[i]) return 0;
      const a=2*h[i]+h[i-1], b=h[i]+2*h[i-1];
      return (a+b)/(a/s[i-1]+b/s[i]);
    });
  }
  function draw() {
    const p=points(), w=svg.clientWidth, h=svg.clientHeight;
    current = Math.min(current,p.length-1);
    const fixed = current===0 || current===p.length-1;
    input.value=p[current][0]; output.value=p[current][1];
    input.disabled=$('pointRemove').disabled=fixed;
    $('pointCount').textContent=p.every(([x,y])=>x===y) ? 'Linear' : p.length+' points';
    if (w<=2*pad || h<=2*pad) return;
    const X=x=>pad+(w-2*pad)*x/255, Y=y=>h-pad-(h-2*pad)*y/255;
    const t=tangents(p);
    let d='M'+X(0)+' '+Y(p[0][1]);
    for (let i=1;i<p.length;i++) {
      const [a,b]=p[i-1], [x,y]=p[i], step=(x-a)/3;
      d+=' C'+[X(a+step),Y(b+step*t[i-1]),X(x-step),Y(y-step*t[i]),X(x),Y(y)].join(' ');
    }
    const lines=[0,63.75,127.5,191.25,255].map(n=>'M'+X(n)+' '+pad+'V'+Y(0)+' M'+pad+' '+Y(n)+'H'+X(255)).join(' ');
    svg.innerHTML='<path class="guides" d="'+lines+'"/><path class="guide" d="M'+pad+' '+Y(0)+'L'+X(255)+' '+pad+'"/>'+
      '<path class="trace" d="'+d+'"/>'+p.map(([x,y],i)=>'<circle class="'+(i===current?'current':'')+'" cx="'+X(x)+'" cy="'+Y(y)+'" r="5"/>').join('');
  }
  function save(p) {
    edit.tone_curve=p;
    edit.print_on=true;
    changed();
    draw();
    if (before) setView(view,false); else schedule(75);
  }
  function move(x,y) {
    const p=structuredClone(points()), left=p[current-1], right=p[current+1];
    p[current]=[left && right ? clamp(x,left[0]+1,right[0]-1) : p[current][0],
                clamp(y,left?.[1]??0,right?.[1]??255)];
    save(p);
  }
  function point(e) {
    const r=svg.getBoundingClientRect();
    return [255*(e.clientX-r.left-svg.clientLeft-pad)/(svg.clientWidth-2*pad),
            255-255*(e.clientY-r.top-svg.clientTop-pad)/(svg.clientHeight-2*pad)];
  }
  svg.onpointerdown = e=>{
    if (busy || e.button!==0) return;
    e.preventDefault(); svg.focus({preventScroll:true});
    const [x,y]=point(e), p=structuredClone(points());
    const distances=p.map(([a,b])=>Math.hypot((a-x)*(svg.clientWidth-2*pad)/255,(b-y)*(svg.clientHeight-2*pad)/255));
    const nearest=Math.min(...distances);
    if (nearest<11) { current=distances.indexOf(nearest); draw(); }
    else {
      if (p.length>=12) return notify('Remove a point before adding another.');
      const n=clamp(x,1,254);
      current=p.findIndex(a=>a[0]>=n);
      if (p[current][0]!==n) p.splice(current,0,[n,0]);
      p[current][1]=clamp(y,p[current-1][1],p[current+1][1]);
      save(p);
    }
    held=e.pointerId; svg.setPointerCapture(held);
  };
  svg.onpointermove=e=>{ if (held===e.pointerId && !busy) move(...point(e)); };
  svg.onlostpointercapture=()=>{ held=null; };
  $('pointClear').onclick=()=>{ current=0; save([]); };
  $('pointRemove').onclick=()=>{
    const p=structuredClone(points());
    if (current>0 && current<p.length-1) { p.splice(current--,1); save(p); }
  };
  svg.onkeydown=e=>{
    const amount=e.shiftKey?10:1;
    const delta={ArrowLeft:[-amount,0],ArrowRight:[amount,0],ArrowUp:[0,amount],ArrowDown:[0,-amount]}[e.key];
    if (delta) move(points()[current][0]+delta[0],points()[current][1]+delta[1]);
    else if (e.key==='Delete' || e.key==='Backspace') $('pointRemove').click();
    else if (e.key==='[' || e.key===']') { current=clamp(current+(e.key==='['?-1:1),0,points().length-1); draw(); }
    else return;
    e.stopPropagation(); e.preventDefault();
  };
  for (const f of [input,output]) {
    f.onchange=()=>Number.isFinite(f.valueAsNumber) ? move(input.valueAsNumber,output.valueAsNumber) : draw();
    f.onkeydown=e=>{if(e.key==='Enter') f.blur();};
  }
  new ResizeObserver(draw).observe(svg);
  draw();
  return {draw};
}
