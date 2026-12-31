// One soft ellipse per photo. All coordinates exclude export margins.
const subject = (() => {
  const panel = $('subjectPanel'), overlay = $('subjectOverlay'), oval = $('subjectOval');
  const guide = $('subjectGuide'), enabled = $('subjectEnabled');
  const controls = $('subjectSliders');
  const sliders = [
    slider(controls,'subject_ev','Subject',-2,2,.05,0,'EV',2,'Exposure at the center of the oval'),
    slider(controls,'background_ev','Background',-2,2,.05,0,'EV',2,'Exposure outside the oval'),
    slider(controls,'feather','Feather',0,100,1,65,'%',0,'How far the soft transition reaches inside the oval')
  ];
  let gesture;
  const percent = f => 100*f+'%';
  const radius = r => Math.max(.03,Math.min(1,r));
  function sync() {
    enabled.checked = edit.subject_enabled;
    $('subjectOpen').classList.toggle('active',enabled.checked);
    $('subjectState').textContent = enabled.checked ? 'On' : 'Off';
    for (const input of controls.querySelectorAll('input')) input.disabled = !enabled.checked;
    guide.disabled = !enabled.checked;
    $('subjectHelp').textContent = view==='detail' ?
      'Return to Fit or Fast to move the oval.' : 'Drag to move. Pull the handles to resize. H hides the guide.';
    overlay.hidden = panel.hidden || frame.hidden || !frame.naturalWidth || view==='detail' ||
      frame.classList.contains('detail') || !guide.checked || !enabled.checked || before;
    if (overlay.hidden) return;
    const rect = contentRect(), stage = $('stage').getBoundingClientRect();
    Object.assign(overlay.style,{left:rect.left-stage.left+'px',top:rect.top-stage.top+'px',
      width:rect.width+'px',height:rect.height+'px'});
    Object.assign(oval.style,{left:percent(edit.subject_x),top:percent(edit.subject_y),
      width:percent(edit.radius_x*2),height:percent(edit.radius_y*2)});
    $('subjectFeather').style.inset = percent(edit.feather/200);
    $('subjectFeather').hidden = edit.feather===0 || edit.feather===100;
  }
  function close() {
    gesture = null;
    panel.hidden = true;
    $('generalLight').hidden = false;
    sync();
  }
  function change() {
    sync();
    if (before) setView(view,false);
    else schedule(0);
  }
  $('subjectOpen').onclick = () => {
    panel.hidden = false;
    $('generalLight').hidden = true;
    guide.checked = true;
    edit.subject_enabled = true;
    if (view==='detail') setView(overview,false);
    change();
  };
  enabled.onchange = () => { edit.subject_enabled = enabled.checked; change(); };
  $('subjectDone').onclick = close;
  guide.onchange = sync;
  $('subjectReset').onclick = () => {
    for (const key of ['subject_x','subject_y','radius_x','radius_y','feather','subject_ev','background_ev']) {
      edit[key] = defaults[key];
    }
    sliders.forEach(update => update());
    change();
  };
  function point(e) {
    const rect = overlay.getBoundingClientRect();
    return [(e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height];
  }
  overlay.onpointerdown = e => {
    if (busy || e.button !== 0) return;
    e.preventDefault();
    const [px,py] = point(e);
    const handle = e.target.dataset.handle;
    gesture = {handle, px,py, x:edit.subject_x,y:edit.subject_y};
    if (e.target === overlay) {
      gesture.x = edit.subject_x = fractional(px);
      gesture.y = edit.subject_y = fractional(py);
    }
    overlay.setPointerCapture(e.pointerId);
    sync();
  };
  overlay.onpointermove = e => {
    if (!gesture || busy) return;
    const [px,py] = point(e), {handle,x,y} = gesture;
    if (handle==='left' || handle==='right') edit.radius_x = radius(Math.abs(px-x));
    else if (handle==='top' || handle==='bottom') edit.radius_y = radius(Math.abs(py-y));
    else {
      edit.subject_x = fractional(x+px-gesture.px);
      edit.subject_y = fractional(y+py-gesture.py);
    }
    sync();
    schedule(100);
  };
  overlay.onpointercancel = overlay.onpointerup = () => {
    if (gesture) { gesture = null; change(); }
  };
  oval.onkeydown = e => {
    const delta = {ArrowLeft:[-.01,0], ArrowRight:[.01,0], ArrowUp:[0,-.01], ArrowDown:[0,.01]}[e.key];
    if (!delta) return;
    e.preventDefault();
    e.stopPropagation();
    const [dx,dy] = delta;
    if (e.shiftKey) {
      edit.radius_x = radius(edit.radius_x+dx);
      edit.radius_y = radius(edit.radius_y+dy);
    } else {
      edit.subject_x = fractional(edit.subject_x+dx);
      edit.subject_y = fractional(edit.subject_y+dy);
    }
    change();
  };
  document.addEventListener('keydown', e => {
    if (panel.hidden || busy || document.querySelector('dialog[open]') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key.toLowerCase()==='h' && !e.repeat) guide.click();
    if (e.key==='Escape') close();
  });
  new ResizeObserver(sync).observe(frame);
  frame.addEventListener('load',sync);
  return {close,sync};
})();
