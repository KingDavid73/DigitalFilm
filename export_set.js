// Export the most recent paste group. Use the single-photo path serially
// so large sets need only one decoded RAW and one renderer at a time.
const setExport = (() => {
  const dialog = $('setDialog'), start = $('setStart'), close = $('setClose');
  const list = $('setList'), all = $('setAll'), status = $('setStatus');
  let jobs = [], running = false, stopping = false;

  function sync() {
    const ids = editTransfer.lastGroup();
    $('saveSet').hidden = ids.length < 2 || !ids.includes(photo);
    $('saveSet').disabled = busy;
  }
  const pending = () => jobs.filter(job => !job.done);
  function selection() {
    const waiting = pending();
    const n = waiting.filter(job=>job.check.checked).length;
    all.disabled = !waiting.length;
    all.checked = n > 0 && n === waiting.length;
    all.indeterminate = n > 0 && n < waiting.length;
    start.hidden = !waiting.length;
    start.disabled = !n;
    start.textContent = 'Export '+n+(n===1?' photo':' photos');
  }
  all.onchange = () => {
    for (const job of pending()) job.check.checked = all.checked;
    selection();
  };
  list.onchange = selection;
  $('saveSet').onclick = () => {
    if (busy || !edgeValid()) return;
    const files = new Map(photoBrowser.opened().map(f=>[f.id,f]));
    const size = $('edge').value === 'custom' ? $('custom').value+' px' : $('edge').selectedOptions[0].text;
    $('setFormat').textContent = format.toUpperCase()+' · '+size;
    status.textContent = '';
    list.replaceChildren();
    jobs = [];
    for (const id of editTransfer.lastGroup()) {
      const f = files.get(id), state = id === photo ? edit : adjustments.get(id);
      if (!f || !state) continue;
      const row = document.createElement('div'), check = document.createElement('input');
      const label = document.createElement('label');
      const name = document.createElement('span'), note = document.createElement('small');
      row.className = 'row';
      check.type = 'checkbox';
      check.checked = true;
      name.textContent = f.name + (f.id===editTransfer.reference() ? ' · Source' : '');
      label.append(check,name);
      row.append(label,note);
      list.append(row);
      const settings = {...options(id,state,f.raw),before:false,view:'fit'};
      jobs.push({row,check,note,settings,done:false});
    }
    close.textContent = 'Cancel';
    selection();
    dialog.showModal();
    list.scrollTop = 0;
  };

  close.onclick = () => {
    if (!running) return dialog.close();
    stopping = true;
    close.textContent = 'Stopping…';
    close.disabled = true;
  };
  dialog.oncancel = e => { if (running) { e.preventDefault(); close.click(); } };
  start.onclick = async () => {
    if (busy) return;
    const batch = pending().filter(job=>job.check.checked);
    if (!batch.length) return;
    busy = running = true;
    stopping = false;
    enableControls();
    start.hidden = true;
    close.textContent = 'Stop after this photo';
    all.disabled = true;
    for (const job of jobs) job.check.disabled = true;
    let saved = 0, failed = 0;
    try {
      for (const job of batch) {
        if (stopping) break;
        const {row,note,check,settings} = job;
        status.textContent = 'Exporting '+(saved+failed+1)+' of '+batch.length;
        note.className = '';
        note.textContent = 'Rendering…';
        row.scrollIntoView({block:'nearest'});
        try {
          const result = await request('export',settings);
          saved++;
          job.done = true;
          check.checked = false;
          note.textContent = result.width+' × '+result.height+' · Saved';
          const path = document.createElement('span');
          path.className = 'muted output';
          path.textContent = result.path;
          row.append(path);
          if (result.folder) {
            const folder = document.createElement('button');
            folder.textContent = 'Open folder';
            folder.onclick = () => {
              request('folder',{id:result.folder}).catch(err=>status.textContent=err.message);
            };
            row.append(folder);
          }
        } catch (error) {
          failed++;
          note.className = 'failed';
          note.textContent = error.message;
        }
      }
      const left = batch.length - saved - failed;
      status.textContent = saved+' saved'+(failed?' · '+failed+' failed':'')+(left?' · '+left+' stopped':'');
    } finally {
      busy = running = false;
      close.textContent = 'Done';
      close.disabled = false;
      for (const job of pending()) job.check.disabled = false;
      selection();
      enableControls();
      if (queued) render();
    }
  };
  dialog.onclose = () => { list.replaceChildren(); jobs = []; };
  return {sync};
})();
