// Photo history stores only the edit recipe. The batch undo in Apply to…
// remains independent and can reverse changes to an entire set of photos.
const photoHistory = (() => {
  const histories = new Map();
  const undo = $('undoPhoto'), redo = $('redoPhoto');
  let state, activeId, restoring = false, dragId = null, transaction = 0;
  function sync() {
    undo.disabled = busy || !state?.past.length;
    redo.disabled = busy || !state?.future.length;
  }
  function open() {
    activeId = photo;
    state = histories.get(photo);
    const now = JSON.stringify(edit);
    // A group edit can change a photo while it isn't open.
    if (!state || state.current!==now) {
      state = {current:now, past:[], future:[], drag:null};
      if (photo!==null) histories.set(photo,state);
    }
    sync();
  }
  function record() {
    if (restoring || !state || photo===null || photo!==activeId) return;
    const next = JSON.stringify(edit);
    if (state.current===next) return;
    if (!dragId || state.drag!==transaction) {
      state.past.push(state.current);
      if (state.past.length>60) state.past.shift();
    }
    state.drag = dragId ? transaction : null;
    state.current = next;
    state.future.length=0;
    sync();
  }
  function step(from,to) {
    if (!state || !state[from].length || busy || dragId) return;
    const editingMask=!$('subjectPanel').hidden;
    const fixing=retouch.isOpen();
    const wasIR=edit.infrared;
    restoring=true;
    try {
      state[to].push(state.current);
      state.current=state[from].pop();
      edit=JSON.parse(state.current);
      adjustments.set(photo,edit);
      const panel=$('adjustModes').querySelector('[aria-pressed="true"]').id;
      syncMode();
      if (!$(panel).hidden && wasIR===edit.infrared) showPanel(panel);
      if (editingMask && panel==='light') $('subjectOpen').click();
      if (fixing && panel==='light') retouch.open();
      setView(view,false);
    } finally {
      restoring=false;
      sync();
    }
  }
  undo.onclick=()=>step('past','future');
  redo.onclick=()=>step('future','past');
  document.addEventListener('pointerdown',e=>{
    if (!e.isPrimary || e.button!==0) return;
    dragId=e.pointerId;
    transaction++;
  },true);
  function release(e) {
    if (dragId===e.pointerId) dragId=null;
  }
  document.addEventListener('pointerup',release);
  document.addEventListener('pointercancel',release);
  window.addEventListener('blur',()=>{dragId=null;});
  document.addEventListener('keydown',e=>{
    if (!(e.ctrlKey || e.metaKey) || e.altKey || busy || !photo || document.querySelector('dialog[open]')) return;
    if (e.target.matches('input[type=number],textarea,[contenteditable]')) return;
    const key=e.key.toLowerCase();
    if (key!=='z' && key!=='y') return;
    e.preventDefault();
    (key==='y'||e.shiftKey ? redo : undo).click();
  });
  function resetSession() {
    histories.clear();
    state=activeId=dragId=null;
    sync();
  }
  return {open,record,sync,resetSession};
})();
