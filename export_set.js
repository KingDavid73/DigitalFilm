// Both export paths share one local preference. Only the native folder
// picker can set a new path. No path is stored on a photo or a paste job.
const destination = (() => {
  const panels = [...document.querySelectorAll('.destination')];
  const problem = $('folderProblem');
  let choosing = false;
  function show({folder,invalid}) {
    for (const panel of panels) {
      const line = panel.querySelector('.path');
      line.textContent = invalid ? 'Saved folder unreadable. Choose a folder or use default.' :
        folder || 'Developed beside each original. Dropped files use the app’s Developed folder.';
      line.classList.toggle('custom',Boolean(folder));
      panel.querySelector('.resetLocation').hidden = !folder && !invalid;
    }
  }
  async function change(panel, reset) {
    if (choosing || (busy && !problem.open)) return;
    choosing = true;
    const parent = panel.closest('dialog');
    const buttons = [...(parent || panel).querySelectorAll('button:enabled')];
    buttons.forEach(b=>b.disabled=true);
    try {
      show(await request('export-folder',{default:reset}));
    } catch (error) {
      if (parent===problem) $('folderReason').textContent = error.message;
      else if (parent) $('setStatus').textContent = error.message;
      else notify(error.message,true);
    } finally {
      choosing = false;
      buttons.forEach(b=>b.disabled=false);
    }
  }
  for (const panel of panels) {
    panel.innerHTML = `<strong>Save to</strong>
      <button type="button" class="plain resetLocation" hidden>Use default</button>
      <button type="button" class="pickLocation" title="Choose a folder for all exports on this computer">
        <svg aria-hidden="true"><use href="#folder"/></svg>Change</button>
      <span role="status" class="path"></span>`;
    panel.querySelector('.pickLocation').onclick = () => change(panel,false);
    panel.querySelector('.resetLocation').onclick = () => change(panel,true);
  }
  async function save(settings) {
    for (;;) {
      try { return await request('export',settings); }
      catch (error) {
        if (!error.destinationError) throw error;
        $('folderReason').textContent = error.message;
        problem.returnValue = 'cancel';
        const closed = new Promise(resolve=>problem.addEventListener('close',resolve,{once:true}));
        problem.showModal();
        await closed;
        if (problem.returnValue!=='retry') return null;
      }
    }
  }
  return {show,save};
})();

function printsFrame({settings}) {
  return (settings.film_border === '35mm' || settings.film_border === '120') &&
    settings.border_labels !== false;
}

// A started frame holds its place for retries, even if another photo was
// saved after it. Unstarted photos can be reselected without leaving gaps.
function planRollFrames(jobs, enabled, first) {
  let taken = jobs.filter(job => job.assignedFrame != null).length;
  return jobs.map(job => {
    if (!printsFrame(job) || (!job.done && !job.check.checked)) return null;
    if (job.assignedFrame != null) return job.assignedFrame;
    if (!enabled) return job.settings.frame_number;
    return (first - 1 + taken++) % 99 + 1;
  });
}

// Export the most recent paste group. Use the single-photo path serially
// so large sets need only one decoded RAW and one renderer at a time.
const setExport = (() => {
  const dialog = $('setDialog'), start = $('setStart'), close = $('setClose');
  const list = $('setList'), all = $('setAll'), status = $('setStatus');
  const roll = $('setRoll'), sequence = $('setNumberFrames'), first = $('setFirstFrame');
  let jobs = [], running = false, stopping = false;
  let editedStart = false;

  function sync() {
    const ids = editTransfer.lastGroup();
    $('saveSet').hidden = ids.length < 2 || !ids.includes(photo);
    $('saveSet').disabled = busy;
  }
  const pending = () => jobs.filter(job => !job.done);
  function selection() {
    const waiting = pending();
    const n = waiting.filter(job=>job.check.checked).length;
    const marked = waiting.find(job => job.check.checked && printsFrame(job));
    const locked = jobs.some(job => job.assignedFrame != null);
    if (!locked && !editedStart && marked) first.value = marked.settings.frame_number;
    sequence.disabled = locked;
    first.disabled = locked || !sequence.checked || !marked;
    const valid = first.disabled || first.validity.valid;
    const numbers = planRollFrames(jobs, sequence.checked, first.valueAsNumber);
    jobs.forEach((job,i) => {
      job.frame = valid ? numbers[i] : null;
      job.badge.hidden = job.frame == null;
      job.badge.textContent = job.frame == null ? '' : 'Frame '+job.frame;
    });
    $('setRollHint').textContent = !valid ? 'Enter a whole number from 1 to 99.' :
      !sequence.checked ? 'Use the frame number saved on each photo.' :
      'Only marked borders count. Numbering restarts at 1 after 99.';
    all.disabled = !waiting.length;
    all.checked = n > 0 && n === waiting.length;
    all.indeterminate = n > 0 && n < waiting.length;
    start.hidden = !waiting.length;
    start.disabled = !n || !valid;
    start.textContent = 'Export '+n+(n===1?' photo':' photos');
  }
  sequence.onchange = selection;
  first.oninput = () => { editedStart = true; selection(); };
  all.onchange = () => {
    for (const job of pending()) job.check.checked = all.checked;
    selection();
  };
  list.onchange = selection;
  $('saveSet').onclick = () => {
    if (busy || !edgeValid()) return;
    const files = new Map(photoBrowser.opened().map(f=>[f.id,f]));
    const size = $('edge').value === 'custom' ? $('custom').value+' px' : $('edge').selectedOptions[0].text;
    const target = $('viewIntent');
    $('setFormat').textContent = format.toUpperCase()+' · '+size+
      (target.value==='master' ? '' : ' · '+target.selectedOptions[0].text);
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
      const badge = document.createElement('span');
      badge.className = 'setFrame';
      label.append(check,name,badge);
      row.append(label,note);
      list.append(row);
      const settings = {...options(id,state,f.raw),before:false,view:'fit'};
      const process = [];
      if (settings.strength && settings.scanner!=='original' && settings.scanner_amount)
        process.push(scannerProfiles[settings.scanner][0]+' '+settings.scanner_amount+'%');
      if (settings.master_negative) process.push('Master negative');
      if (process.length) {
        const detail = document.createElement('span');
        detail.className = 'muted setProcess';
        detail.textContent = process.join(' · ');
        name.append(detail);
      }
      jobs.push({row,check,badge,note,settings,done:false});
    }
    roll.hidden = !jobs.some(printsFrame);
    sequence.checked = true;
    editedStart = false;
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
    if (busy || !first.reportValidity()) return;
    const batch = pending().filter(job=>job.check.checked);
    if (!batch.length) return;
    busy = running = true;
    dialog.querySelectorAll('.destination button').forEach(b=>b.disabled=true);
    stopping = false;
    enableControls();
    start.hidden = true;
    close.textContent = 'Stop after this photo';
    all.disabled = true;
    sequence.disabled = first.disabled = true;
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
          const output = job.frame == null ? settings : {...settings,frame_number:job.frame};
          const result = await destination.save(output);
          if (!result) {
            note.textContent = 'Pending';
            break;
          }
          saved++;
          job.done = true;
          job.assignedFrame = job.frame;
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
          job.assignedFrame = job.frame;
          failed++;
          note.className = 'failed';
          note.textContent = error.message;
        }
      }
      const left = batch.length - saved - failed;
      status.textContent = saved+' saved'+(failed?' · '+failed+' failed':'')+(left?' · '+left+' stopped':'');
    } finally {
      busy = running = false;
      dialog.querySelectorAll('.destination button').forEach(b=>b.disabled=false);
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
