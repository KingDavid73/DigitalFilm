// GPU selection belongs to this computer. Never include it in a photo recipe.
const gpuSettings = (() => {
  const dialog = $('gpuDialog'), status = $('gpuStatus'), message = $('gpuMessage');
  const test = $('gpuTest'), cpu = $('gpuCpu');
  let changing = false, revision = 0;

  function display(state) {
    const automatic = state.mode === 'auto';
    const mode = state.active ? 'GPU' : automatic ? 'Auto' : 'CPU';
    $('gpuIndicator').textContent = $('gpuMenuMode').textContent = mode;
    status.title = status.ariaLabel = 'GPU acceleration · ' + mode +
      (state.active && state.device ? ' · ' + state.device : '');
    status.classList.toggle('active',state.active);
    $('gpuMode').textContent = state.active ? 'GPU enabled' : automatic ? 'GPU check pending' : 'CPU rendering';
    $('gpuDevice').hidden = !state.device;
    $('gpuDevice').textContent = state.device || '';
    message.textContent = state.message;
    const timed = Number.isFinite(state.cpu_ms) && Number.isFinite(state.gpu_ms);
    $('gpuTiming').hidden = !timed;
    if (timed) {
      $('gpuCpuTime').textContent = state.cpu_ms.toFixed(1) + ' ms';
      $('gpuTime').textContent = state.gpu_ms.toFixed(1) + ' ms';
      $('gpuError').textContent = Number.isFinite(state.max_error) ? String(+state.max_error.toPrecision(3)) : '—';
    }
    $('gpuLast').hidden = typeof state.used !== 'boolean';
    $('gpuLast').textContent = 'Last export or full proof · ' + (state.used ? 'GPU assisted' : 'CPU only');
    test.textContent = automatic ? 'Retest GPU' : 'Test & enable GPU';
    cpu.disabled = !automatic;
  }

  async function refresh(action) {
    if (changing) return;
    const current = ++revision;
    changing = Boolean(action);
    test.disabled = cpu.disabled = true;
    message.classList.remove('failed');
    $('gpuResults').setAttribute('aria-busy','true');
    if (action) $('gpuTiming').hidden = true;
    message.textContent = action === 'test' ? 'Comparing GPU and CPU output and speed…' :
      action === 'cpu' ? 'Switching to CPU…' : 'Checking settings…';
    try {
      const state = await request('gpu', action ? {action} : {});
      if (current === revision) display(state);
    } catch (error) {
      if (current !== revision) return;
      $('gpuIndicator').textContent = $('gpuMenuMode').textContent = '—';
      status.title = status.ariaLabel = 'GPU acceleration';
      status.classList.remove('active');
      $('gpuTiming').hidden = $('gpuDevice').hidden = $('gpuLast').hidden = true;
      message.textContent = error.message;
      message.classList.add('failed');
      $('gpuMode').textContent = 'Could not confirm the rendering mode';
      cpu.disabled = false;
    } finally {
      if (current === revision) {
        $('gpuResults').setAttribute('aria-busy','false');
        test.disabled = changing = false;
      }
    }
  }

  status.onclick = $('gpuOpen').onclick = () => {
    if ($('helpMenu').open) {
      $('helpMenu').open = false;
      $('helpMenu').querySelector('summary').focus();
    }
    dialog.showModal();
    refresh();
  };
  $('gpuClose').onclick = () => dialog.close();
  test.onclick = () => refresh('test');
  cpu.onclick = () => refresh('cpu');
  for (const id of ['setDialog', 'outputProof']) {
    $(id).addEventListener('close', () => refresh());
  }
  refresh();
  return {refresh};
})();
