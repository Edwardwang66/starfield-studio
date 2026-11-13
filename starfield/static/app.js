/* Starfield Studio: no external scripts, fonts, telemetry, or image hosts. */
'use strict';

function pairingAddress(mode, urls, usbAddress, origin) {
  if (mode === 'usb') return usbAddress || '';
  return (urls || []).find(url => typeof url === 'string' && !/localhost|127\.0\.0\.1/.test(url)) ||
    (['localhost', '127.0.0.1', '[::1]'].includes(new URL(origin).hostname) ? '' : origin);
}

function describeError(payload) {
  const detail = payload && payload.detail !== undefined ? payload.detail : payload;
  if (Array.isArray(detail)) return detail.map(item => item && item.msg ? `${(item.loc || []).join('.')}: ${item.msg}` : String(item)).join('; ');
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail.message === 'string') return detail.message;
  return detail ? JSON.stringify(detail) : '请求未完成，请查看会话记录。';
}

function createClient(getToken, fetcher = globalThis.fetch) {
  return async function request(path, options = {}) {
    if (!path.startsWith('/api/')) throw new Error('Only local API paths are supported.');
    const headers = { ...(options.headers || {}), Authorization: `Bearer ${getToken()}` };
    let body = options.body;
    if (options.json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(options.json); }
    const response = await fetcher(path, { method: options.method || 'GET', headers, body, signal: options.signal, cache: 'no-store', redirect: 'error' });
    if (!response.ok) {
      let detail;
      try { detail = await response.json(); } catch (_) { detail = `请求失败 (${response.status})`; }
      const error = new Error(describeError(detail));
      error.status = response.status;
      throw error;
    }
    if (options.responseType === 'blob') return response.blob();
    if (response.status === 204) return null;
    return response.json();
  };
}

function safeAssetUrl(input, origin, allowExport = false) {
  const url = new URL(input, origin);
  if (url.origin !== new URL(origin).origin || url.username || url.password) throw new Error('Preview must be same-origin.');
  if (!url.pathname.startsWith('/api/files/') && !(allowExport && /^\/api\/export\/(canon|iphone)$/.test(url.pathname))) throw new Error('Preview must use the file endpoint.');
  return url.pathname + url.search;
}

function summarizeFrames(frames) {
  const summary = { total: frames.length, ready: 0, pending: 0, failed: 0 };
  for (const frame of frames) {
    if (['processed', 'accepted', 'stacked', 'complete', 'completed', 'calibration', 'excluded'].includes(frame.status)) summary.ready++;
    else if (['error', 'failed', 'rejected'].includes(frame.status)) summary.failed++;
    else summary.pending++;
  }
  return summary;
}

function formatMetricNumber(value) {
  if (value !== 0 && Math.abs(value) < 0.01) return value.toExponential(2);
  return Number.isInteger(value) ? String(value) : value.toFixed(2);
}

if (typeof module !== 'undefined' && module.exports) module.exports = { createClient, safeAssetUrl, describeError, summarizeFrames, formatMetricNumber, pairingAddress };

if (typeof document !== 'undefined') {
  (() => {
    const $ = id => document.getElementById(id);
    const storageKey = 'starfield.token';
    let token = '';
    try { token = sessionStorage.getItem(storageKey) || ''; } catch (_) { /* Private browser storage may be disabled. */ }
    let state = null;
    let pollTimer = null;
    let polling = false;
    let pollAgain = false;
    let generation = 0;
    let droppedFiles = null;
    let sessionsLoadedFor = null;
    let studySession = null, researchKey = '', researchVersion = 0;
    let researchBlobs = [];
    const previews = { canon: { key: '', url: null, version: 0 }, iphone: { key: '', url: null, version: 0 } };
    const api = createClient(() => token);

    function message(text, kind = '') {
      $('notice').textContent = text;
      $('notice').className = `notice ${kind}`;
      $('notice').hidden = !text;
    }

    function connection(text, kind = '') {
      const pill = $('connection-status');
      pill.className = `status-pill ${kind}`;
      pill.replaceChildren(document.createElement('i'), document.createTextNode(text));
    }

    function openAuth(error = '') {
      clearTimeout(pollTimer);
      $('pair-modal').hidden = true;
      $('auth-modal').hidden = false;
      $('close-auth').hidden = !token;
      $('auth-error').textContent = error;
      $('token-input').value = '';
      $('token-input').focus();
    }

    function handleError(error) {
      const text = error.name === 'AbortError' ? '连接超时。请检查 Mac 服务与网络。' : error.message || String(error);
      message(text, 'error');
      if (error.status === 401 || error.status === 403) {
        token = '';
        generation++;
        try { sessionStorage.removeItem(storageKey); } catch (_) { /* Storage optional. */ }
        connection('需要重新连接', 'error');
        openAuth('访问令牌无效或已变更。请重新输入。');
      }
    }

    async function action(button, work, success) {
      if (button.disabled) return;
      button.disabled = true;
      try {
        await work();
        if (success) message(success);
        await poll();
      } catch (error) { handleError(error); }
      finally { button.disabled = false; }
    }

    function time(value) {
      if (value === undefined || value === null || value === '') return '—';
      const date = new Date(typeof value === 'number' && value < 1e12 ? value * 1000 : value);
      return Number.isNaN(date.getTime()) ? '—' : date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    }

    const statusNames = { processed: '已合成', accepted: '已接收', stacked: '已合成', complete: '已完成', completed: '已完成', queued: '排队中', processing: '处理中', received: '已接收', uploading: '传输中', rejected: '未采用', failed: '失败', error: '异常', calibration: '校准帧', excluded: '未参与合成', idle: '待机', connected: '已连接', capturing: '采集中', disconnected: '未连接', stopped: '已停止', unavailable: '不可用', watching: '监听中', running: '运行中', waiting: '等待连接' };

    function renderDevice(device, fallback) {
      const data = state.devices && state.devices[device] || {};
      const label = data.error || data.message || statusNames[data.state] || data.state || fallback;
      $(device + '-status').textContent = label + (device === 'iphone' && data.last_seen ? ` · 最近传输 ${time(data.last_seen)}` : '');
      const verified = device === 'iphone' ? data.state === 'online' : ['ready', 'connected', 'capturing', 'running'].includes(data.state);
      $(device + '-dot').className = `dot ${data.error || data.state === 'error' ? 'error' : verified ? 'connected' : ''}`;
    }

    function displayMetrics(metrics) {
      if (!metrics || typeof metrics !== 'object') return '尚无合成测量';
      const labels = { stars: '星点', star_count: '星点', detected_stars: '星点', background_rms: '背景 RMS', noise_sigma: '噪声 σ', snr: 'SNR', alignment_rms: '配准 RMS', registration_rms: '配准 RMS', registration_rms_px: '配准误差/px', rejected_frames: '剔除帧', elapsed_seconds: '处理秒', processing_seconds: '处理秒' };
      const values = [];
      for (const [key, label] of Object.entries(labels)) {
        const value = metrics[key];
        if (typeof value === 'number' && Number.isFinite(value)) values.push(`${label} ${formatMetricNumber(value)}`);
      }
      const dimensions = metrics.output_height_width;
      const resolution = Array.isArray(dimensions) && dimensions.length === 2 ? [`${dimensions[1]} × ${dimensions[0]} px`] : [];
      return values.length || resolution.length ? values.slice(0, 3).concat(resolution).join(' · ') : '已生成预览；详细测量见导出记录';
    }

    async function renderPreview(device, stack) {
      const item = previews[device];
      const key = `${state.session && state.session.id}:${stack.count}:${stack.updated_at || ''}:${stack.preview_url || ''}`;
      if (key === item.key) return;
      item.key = key;
      const version = ++item.version;
      if (!stack.preview_url) {
        if (item.url) URL.revokeObjectURL(item.url);
        item.url = null;
        $(device + '-preview').hidden = true;
        $(device + '-preview').removeAttribute('src');
        $(device + '-empty').hidden = false;
        return;
      }
      try {
        const path = safeAssetUrl(stack.preview_url, location.origin);
        const blob = await api(path, { responseType: 'blob' });
        if (version !== item.version) return;
        const newUrl = URL.createObjectURL(blob);
        if (item.url) URL.revokeObjectURL(item.url);
        item.url = newUrl;
        $(device + '-preview').src = newUrl;
        $(device + '-preview').hidden = false;
        $(device + '-empty').hidden = true;
      } catch (error) {
        if (version !== item.version) return;
        item.key = ''; // Retry on the next state poll.
        $(device + '-metrics').textContent = `预览暂不可用：${error.message}`;
        if (error.status === 401 || error.status === 403) handleError(error);
      }
    }

    function renderFrames(frames) {
      const rows = document.createDocumentFragment();
      for (const frame of frames.slice(-50).reverse()) {
        const row = document.createElement('tr');
        const values = [frame.filename || frame.id || '图像', frame.device === 'canon' ? 'Canon' : frame.device === 'iphone' ? 'iPhone' : frame.device || '—', statusNames[frame.status] || frame.status || '—', time(frame.received_at)];
        values.forEach((value, index) => {
          const cell = document.createElement('td');
          cell.textContent = value;
          if (index === 0) cell.title = String(value);
          if (index === 2) {
            const badge = document.createElement('span');
            badge.textContent = value;
            badge.className = 'status-text ' + (['error', 'failed', 'rejected'].includes(frame.status) ? 'bad' : ['processed', 'accepted', 'stacked'].includes(frame.status) ? 'good' : '');
            cell.replaceChildren(badge);
            if (frame.error) cell.title = frame.error;
          }
          row.append(cell);
        });
        rows.append(row);
      }
      if (!frames.length) {
        const row = document.createElement('tr'); const cell = document.createElement('td');
        cell.colSpan = 4; cell.className = 'table-empty'; cell.textContent = '没有收到文件'; row.append(cell); rows.append(row);
      }
      $('frame-list').replaceChildren(rows);
      $('transfer-count').textContent = frames.length > 50 ? '显示最近 50 张' : `${frames.length} 条记录`;
    }

    function renderLogs(logs) {
      const entries = document.createDocumentFragment();
      for (const log of logs.slice(-30).reverse()) {
        const li = document.createElement('li');
        if (['error', 'warning', 'warn'].includes(log.level)) li.className = 'error';
        const timestamp = document.createElement('time'); timestamp.textContent = time(log.time || log.timestamp);
        const content = document.createElement('span'); content.textContent = log.message || '';
        li.append(timestamp, content); entries.append(li);
      }
      if (!logs.length) { const li = document.createElement('li'); li.className = 'log-empty'; li.textContent = '当前会话尚无事件。'; entries.append(li); }
      $('logs').replaceChildren(entries);
    }

    function updatePairing() {
      const urls = state && state.connection_urls || [];
      const mode = $('pair-mode').value;
      $('pair-usb-panel').hidden = mode !== 'usb';
      $('pair-host').value = pairingAddress(mode, urls, $('usb-interface').value, location.origin);
      $('pair-host').placeholder = mode === 'usb' ? '检测 USB 后选择地址' : '请在 Mac 网络设置查看局域网地址';
      $('pair-session').value = state && state.session && state.session.id || '';
    }

    async function detectUSB() {
      $('detect-usb').disabled = true;
      $('usb-interface').replaceChildren(new Option('正在检测…', ''));
      $('usb-status').textContent = '正在读取 Mac USB 网络…';
      updatePairing();
      try {
        const result = await api('/api/iphone/usb');
        const choices = result.candidates || [];
        $('usb-interface').replaceChildren(new Option(choices.length ? '请选择对应的 USB 地址' : '没有可用 USB 地址', ''));
        for (const item of choices) $('usb-interface').add(new Option(`${item.interface} · ${item.address}`, item.url));
        if (choices.length === 1) $('usb-interface').value = choices[0].url;
        $('usb-status').textContent = result.message || '检测完成；请试拍确认传输。';
      } catch (error) {
        $('usb-interface').replaceChildren(new Option('检测失败', ''));
        $('usb-status').textContent = error.message;
        if (error.status === 401) handleError(error);
      } finally { $('detect-usb').disabled = false; updatePairing(); }
    }

    async function loadSessions(currentId) {
      sessionsLoadedFor = currentId;
      const currentGeneration = generation;
      try {
        const result = await api('/api/sessions');
        if (generation !== currentGeneration || sessionsLoadedFor !== currentId) return;
        const choices = document.createDocumentFragment();
        for (const session of Array.isArray(result.sessions) ? result.sessions : []) {
          const option = document.createElement('option');
          option.value = session.id;
          const date = session.created_at ? new Date(session.created_at) : null;
          option.textContent = (session.name || session.id) + (date && !Number.isNaN(date.getTime()) ? ` · ${date.toLocaleDateString()}` : '');
          option.selected = session.id === currentId;
          choices.append(option);
        }
        $('session-select').replaceChildren(choices);
      } catch (error) {
        sessionsLoadedFor = null;
        if (error.status === 401 || error.status === 403) handleError(error);
      }
    }

    function saveBlob(blob, name) {
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url; link.download = name;
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    }

    async function renderResearch(run, sessionId) {
      $('research-run').disabled = Boolean(run.running);
      const key = `${sessionId}:${run.id || ''}:${run.state}`;
      if (key === researchKey) return;
      researchKey = key;
      const version = ++researchVersion;
      for (const url of researchBlobs) URL.revokeObjectURL(url);
      researchBlobs = [];
      const target = $('research-results'); target.replaceChildren();
      const suffix = 'CNN / U-Net / GraXpert 尚未接入；无参考目录，暂不报告召回率或相机追平结论。';
      $('research-status').textContent = run.error || (run.running ? '正在从手机原始帧生成共同堆栈与经典方法对比…' : suffix);
      const result = run.result;
      if (!result) return;
      $('research-status').textContent = `使用 ${result.frames_used} 帧，拒绝 ${(result.rejected || []).length} 帧，用时 ${Number(result.elapsed_seconds).toFixed(1)} 秒。${suffix}`;
      const table = document.createElement('table');
      const header = document.createElement('tr');
      for (const label of ['背景模型', '留出背景 RMSE ↓', '高频 MAD（非恢复分数）', '候选星对比度变化中位数 %']) { const th = document.createElement('th'); th.textContent = label; header.append(th); }
      table.append(header);
      for (const row of result.background_metrics || []) {
        const tr = document.createElement('tr');
        for (const value of [row.method, row.heldout_rmse, row.highpass_mad, row.candidate_contrast_median_change_pct]) {
          const td = document.createElement('td'); td.textContent = typeof value === 'number' ? formatMetricNumber(value) : value ?? '不可用'; tr.append(td);
        }
        table.append(tr);
      }
      const wrapper = document.createElement('div'); wrapper.className = 'table-wrap'; wrapper.append(table); target.append(wrapper);
      const gallery = document.createElement('div'); gallery.className = 'research-gallery'; target.append(gallery);
      const labels = {'none-no-deblur.png': '常量天空扣除 · 不去模糊', 'plane-no-deblur.png': '平面天空 · 不去模糊', 'quadratic-no-deblur.png': '二次多项式天空 · 不去模糊', 'rbf-no-deblur.png': '平滑 RBF 天空 · 不去模糊', 'quadratic-rl-h0.png': '二次天空 + 背景感知 RL + h₀'};
      for (const path of result.preview_urls || []) {
        const figure = document.createElement('figure'), img = document.createElement('img'), caption = document.createElement('figcaption');
        const name = path.split('/').pop(); img.alt = labels[name] || name; caption.textContent = img.alt;
        figure.append(img, caption); gallery.append(figure);
        try {
          const blob = await api(safeAssetUrl(path, location.origin), {responseType: 'blob'});
          if (version !== researchVersion) return;
          const url = URL.createObjectURL(blob); researchBlobs.push(url); img.src = url;
        } catch (error) { if (version === researchVersion) caption.textContent += ` · 加载失败：${error.message}`; }
      }
      if (version !== researchVersion) return;
      const downloads = document.createElement('div'); downloads.className = 'research-downloads';
      for (const path of [...(result.linear_urls || []), result.summary_url].filter(Boolean)) {
        const name = path === result.summary_url ? 'research-run.json' : path.split('/').pop();
        const button = document.createElement('button'); button.type = 'button'; button.className = 'quiet'; button.textContent = '↓ ' + name;
        button.addEventListener('click', () => void action(button, async () => {
          if (!path.startsWith('/api/research/result/')) safeAssetUrl(path, location.origin);
          saveBlob(await api(path, {responseType: 'blob'}), name);
        }));
        downloads.append(button);
      }
      target.append(downloads);
      if (result.rl_contrast_diagnostic) {
        const metrics = result.rl_contrast_diagnostic, note = document.createElement('p');
        const number = value => typeof value === 'number' ? formatMetricNumber(value) + '%' : '不可用';
        note.className = 'hint';
        note.textContent = `RL 候选星局部孔径对比度变化：中位数 ${number(metrics.median_change_pct)}，绝对变化 P95 ${number(metrics.abs_p95_change_pct)}。这不是恢复率或已标定通量，h₀ 卷积也会影响孔径内能量。`;
        target.append(note);
      }
      if ((result.rejected || []).length) { const note = document.createElement('p'); note.textContent = '拒绝记录：' + result.rejected.map(f => `${f.file}: ${f.reason}`).join('；'); target.append(note); }
    }

    function render(next) {
      state = next;
      const session = state.session || {};
      $('session-name').textContent = session.name || '未命名会话';
      $('session-id').textContent = session.id || '尚未建立会话';
      if (session.id && sessionsLoadedFor !== session.id) void loadSessions(session.id);
      renderDevice('canon', '等待检测 USB 相机');
      renderDevice('iphone', '等待手机传入第一张图像');
      const canon = state.devices && state.devices.canon || {};
      const ports = (canon.devices || []).filter(device => device.canon);
      const oldPort = $('canon-port').value;
      const signature = ports.map(device => device.port + device.model).join('|');
      if ($('canon-port').dataset.signature !== signature) {
        $('canon-port').dataset.signature = signature;
        $('canon-port').replaceChildren(new Option('自动选择唯一 Canon', ''));
        for (const device of ports) $('canon-port').add(new Option(`${device.model} · ${device.port}`, device.port));
        $('canon-port').value = ports.some(d => d.port === oldPort) ? oldPort : canon.selected_port || '';
      }
      if (studySession !== session.id) {
        studySession = session.id;
        const study = session.study || {};
        $('study-group').value = study.group_id || '';
        for (const key of ['split', 'artifact', 'focus', 'phone_role', 'canon_role']) {
          const control = $('study-' + key);
          control.value = study[key] || control.options[0].value;
        }
        $('study-notes').value = study.notes || '';
      }
      void renderResearch(state.research || {}, session.id);
      const watcher = state.devices && state.devices.watcher || {};
      const watchPath = watcher.path || watcher.directory;
      $('watch-status').textContent = watcher.error || (watchPath ? `${statusNames[watcher.state] || watcher.state || '目录'} · ${watchPath}` : '尚未监听文件夹');
      const frames = Array.isArray(state.frames) ? state.frames : [];
      const summary = summarizeFrames(frames);
      $('metric-total').textContent = state.total_frames !== undefined ? state.total_frames : summary.total;
      $('metric-pending').textContent = state.pending_frames !== undefined ? state.pending_frames : summary.pending;
      $('metric-failed').textContent = state.failed_frames !== undefined ? state.failed_frames : summary.failed;
      const remote = state.remote || {};
      $('compute-mode').textContent = remote.configured ? '远程工作站' : '本机处理';
      const maxSide = state.limits && state.limits.working_max_side;
      $('compute-detail').textContent = remote.configured ? remote.error || remote.message || '故障暂停处理；恢复后重试' : maxSide ? `CPU · 工作图长边上限 ${maxSide} px` : 'CPU · 无需网络即可合成';
      for (const device of ['canon', 'iphone']) {
        const stack = state.stacks && state.stacks[device] || {};
        $(device + '-count').textContent = `${Number(stack.count) || 0} 帧`;
        $(device + '-metrics').textContent = stack.error || displayMetrics(stack.metrics);
        document.querySelector(`[data-download="${device}:linear"]`).disabled = !stack.linear_url;
        document.querySelector(`[data-download="${device}:preview"]`).disabled = !stack.preview_url;
        void renderPreview(device, stack);
      }
      renderFrames(frames); renderLogs(Array.isArray(state.logs) ? state.logs : []); updatePairing();
      $('last-refresh').textContent = `更新于 ${time(Date.now())}`;
    }

    async function poll() {
      if (!token) return;
      if (polling) { pollAgain = true; return; }
      clearTimeout(pollTimer); polling = true;
      const current = generation;
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 15000);
      try {
        const next = await api('/api/state', { signal: controller.signal });
        if (current !== generation) return;
        render(next); connection('工作台在线', 'connected');
        if ($('notice').classList.contains('stale')) message('');
      } catch (error) {
        if (current !== generation) return;
        if (error.status === 401 || error.status === 403) handleError(error);
        else { connection('连接中断', 'error'); message('暂时无法连接 Mac 服务。当前预览为上次收到的结果，将自动重连。', 'stale'); }
      } finally {
        clearTimeout(timeout); polling = false;
        if (token) { pollTimer = setTimeout(poll, pollAgain ? 0 : 2000); pollAgain = false; }
      }
    }

    $('auth-form').addEventListener('submit', async event => {
      event.preventDefault();
      const button = event.currentTarget.querySelector('button');
      if (button.disabled) return;
      button.disabled = true; $('auth-error').textContent = '';
      const proposed = $('token-input').value.trim();
      if (!proposed) { button.disabled = false; return; }
      const candidate = createClient(() => proposed);
      const controller = new AbortController(); const timeout = setTimeout(() => controller.abort(), 15000);
      try {
        const next = await candidate('/api/state', { signal: controller.signal });
        generation++; token = proposed;
        try { sessionStorage.setItem(storageKey, token); } catch (_) { /* Continue without persistent tab storage. */ }
        $('token-input').value = ''; $('auth-modal').hidden = true;
        render(next); connection('工作台在线', 'connected'); message('');
        void poll();
      } catch (error) { $('auth-error').textContent = error.name === 'AbortError' ? '服务连接超时，请检查启动窗口。' : error.message; }
      finally { clearTimeout(timeout); button.disabled = false; }
    });

    $('lock-button').addEventListener('click', () => openAuth());
    $('close-auth').addEventListener('click', () => { if (token) { $('auth-modal').hidden = true; $('lock-button').focus(); void poll(); } });
    $('session-form').addEventListener('submit', event => {
      event.preventDefault();
      void action(event.currentTarget.querySelector('button'), () => api('/api/session', { method: 'POST', json: { name: $('new-session-name').value.trim() } }), '已建立新会话。请在手机同步设置中更新会话 ID。');
    });
    $('session-open-form').addEventListener('submit', event => {
      event.preventDefault();
      const id = $('session-select').value;
      if (!id) return;
      void action(event.currentTarget.querySelector('button'), () => api('/api/session/open', { method: 'POST', json: { id } }), '已打开所选会话；已有图像将重新合成。请核对手机会话 ID。');
    });
    $('detect-button').addEventListener('click', event => {
      void action(event.currentTarget, async () => {
        const port = $('canon-port').value;
        const result = await api('/api/canon/detect' + (port ? '?' + new URLSearchParams({port}) : ''));
        const cameras = Array.isArray(result.cameras) ? result.cameras : [];
        message(result.status && result.status.message || `检测到 ${cameras.length} 个 USB 设备。请查看 Canon 控制状态。`);
      });
    });
    $('canon-form').addEventListener('submit', event => {
      event.preventDefault();
      void action($('capture-button'), () => api('/api/canon/start', { method: 'POST', json: { frames: Number($('canon-frames').value), interval_seconds: Number($('canon-interval').value), port: $('canon-port').value || null } }), '已请求开始相机采集，实际状态见设备和会话记录。');
    });
    $('stop-button').addEventListener('click', event => void action(event.currentTarget, () => api('/api/canon/stop', { method: 'POST', json: {} }), '已请求停止相机采集。'));
    $('diagnostic-button').addEventListener('click', event => void action(event.currentTarget, async () => {
      $('diagnostic-result').hidden = false;
      $('diagnostic-result').textContent = '正在检查驱动和 Mac USB 枚举，最多约 20 秒…';
      const report = await api('/api/diagnostics');
      const text = JSON.stringify(report, null, 2);
      $('diagnostic-result').textContent = text;
      saveBlob(new Blob([text], {type: 'application/json'}), 'starfield-connection-diagnostics.json');
    }));
    $('manifest-button').addEventListener('click', event => void action(event.currentTarget, async () => {
      saveBlob(await api('/api/session/manifest', {responseType: 'blob'}), 'session-manifest.json');
    }));
    $('study-form').addEventListener('submit', event => {
      event.preventDefault();
      const json = {group_id: $('study-group').value.trim(), notes: $('study-notes').value.trim()};
      for (const key of ['split', 'artifact', 'focus', 'phone_role', 'canon_role']) json[key] = $('study-' + key).value;
      void action(event.currentTarget.querySelector('button'), () => api('/api/study', {method: 'PUT', json}), '实验标签已保存。');
    });
    $('research-form').addEventListener('submit', event => {
      event.preventDefault();
      void action($('research-run'), () => api('/api/research/run', {method: 'POST', json: {
        max_side: Number($('research-side').value), iterations: Number($('research-iterations').value),
        psf_sigma: Number($('research-psf').value), h0_sigma: Number($('research-h0').value)
      }}), '研究任务已提交。结束后显示共同拉伸对比图和导出文件。');
    });
    $('watch-form').addEventListener('submit', event => {
      event.preventDefault();
      void action(event.currentTarget.querySelector('button'), () => api('/api/watch/start', { method: 'POST', json: { path: $('watch-path').value.trim(), device: $('watch-device').value } }), '已请求开始文件夹同步。');
    });
    $('watch-stop').addEventListener('click', event => void action(event.currentTarget, () => api('/api/watch/stop', { method: 'POST', json: {} }), '文件夹同步已停止。'));
    $('demo-button').addEventListener('click', event => void action(event.currentTarget, () => api('/api/demo', { method: 'POST', json: {} }), '模拟星场已提交。模拟图像仅用于验证传输与合成流程。'));
    for (const button of document.querySelectorAll('[data-reset]')) button.addEventListener('click', event => {
      const device = button.dataset.reset;
      if (!confirm(`重置 ${device === 'canon' ? 'Canon' : 'iPhone'} 的实时合成？原始文件会保留。`)) return;
      void action(event.currentTarget, () => api('/api/reset', { method: 'POST', json: { device } }), '实时合成已重置，原始文件保留。');
    });

    for (const button of document.querySelectorAll('[data-retry]')) button.addEventListener('click', event => {
      void action(event.currentTarget, () => api('/api/retry', { method: 'POST', json: { device: button.dataset.retry } }), '已请求重新处理失败帧，结果见传输列表。');
    });

    for (const button of document.querySelectorAll('[data-download]')) button.addEventListener('click', event => {
      void action(event.currentTarget, async () => {
        const [device, type] = button.dataset.download.split(':');
        const stack = state && state.stacks && state.stacks[device] || {};
        const path = safeAssetUrl(stack[type + '_url'], location.origin, type === 'linear');
        const blob = await api(path, { responseType: 'blob' });
        const objectUrl = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = objectUrl;
        link.download = `${device}-${state.session && state.session.id || 'stack'}-${type}.${type === 'linear' ? 'tiff' : 'png'}`;
        document.body.append(link); link.click(); link.remove();
        setTimeout(() => URL.revokeObjectURL(objectUrl), 2000);
      });
    });

    $('pair-button').addEventListener('click', () => { updatePairing(); $('pair-modal').hidden = false; $('close-pair').focus(); if ($('pair-mode').value === 'usb') detectUSB(); });
    $('pair-mode').addEventListener('change', () => { updatePairing(); if ($('pair-mode').value === 'usb') detectUSB(); });
    $('detect-usb').addEventListener('click', detectUSB);
    $('usb-interface').addEventListener('change', updatePairing);
    $('close-pair').addEventListener('click', () => { $('pair-modal').hidden = true; $('pair-button').focus(); });
    $('pair-modal').addEventListener('click', event => { if (event.target === $('pair-modal')) $('close-pair').click(); });
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape') {
        if (!$('pair-modal').hidden) $('close-pair').click();
        else if (!$('auth-modal').hidden && token) $('close-auth').click();
      }
      if (event.key === 'Tab') {
        const modal = !$('auth-modal').hidden ? $('auth-modal') : !$('pair-modal').hidden ? $('pair-modal') : null;
        if (!modal) return;
        const controls = Array.from(modal.querySelectorAll('button,input,select,a[href]')).filter(element => !element.hidden && !element.disabled);
        const first = controls[0], last = controls[controls.length - 1];
        if (event.shiftKey && (document.activeElement === first || !modal.contains(document.activeElement))) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && (document.activeElement === last || !modal.contains(document.activeElement))) { event.preventDefault(); first.focus(); }
      }
    });
    async function copy(value, label) {
      try { await navigator.clipboard.writeText(value); message(`${label}已复制。`); }
      catch (_) { message('浏览器不允许复制。请在 Mac 上通过 localhost 打开工作台后重试。', 'error'); }
    }
    $('copy-session').addEventListener('click', () => void copy($('pair-session').value, '会话 ID'));
    $('copy-token').addEventListener('click', () => void copy(token, '访问令牌'));

    $('upload-files').addEventListener('change', () => { droppedFiles = null; $('upload-progress').textContent = `已选择 ${$('upload-files').files.length} 个文件`; });
    for (const name of ['dragenter', 'dragover']) $('upload-form').addEventListener(name, event => { event.preventDefault(); $('upload-form').classList.add('drag-over'); });
    for (const name of ['dragleave', 'drop']) $('upload-form').addEventListener(name, event => { event.preventDefault(); $('upload-form').classList.remove('drag-over'); });
    $('upload-form').addEventListener('drop', event => { droppedFiles = Array.from(event.dataTransfer.files); $('upload-files').value = ''; $('upload-progress').textContent = `已选择 ${droppedFiles.length} 个文件，点击导入开始传输`; });
    $('upload-form').addEventListener('submit', async event => {
      event.preventDefault();
      const files = droppedFiles || Array.from($('upload-files').files);
      if (!files.length) { message('请先选择要导入的图像。', 'error'); return; }
      if (!state || !state.session || !state.session.id) { message('请先连接并建立拍摄会话。', 'error'); return; }
      if (!globalThis.crypto || !crypto.subtle) { message('浏览器需要安全环境来校验文件。请在 Mac 上通过 http://localhost:8765 打开工作台。', 'error'); return; }
      const button = $('upload-button'); if (button.disabled) return;
      const session = state.session.id;
      const device = $('upload-device').value;
      button.disabled = true; $('upload-files').disabled = true; $('upload-device').disabled = true;
      let done = 0, failed = 0;
      try {
        for (let index = 0; index < files.length; index++) {
          const file = files[index];
          $('upload-progress').textContent = `正在校验并传输 ${index + 1} / ${files.length} · ${file.name}`;
          try {
            if (state.session.id !== session) throw new Error('会话已变更。请在当前会话重新导入余下文件。');
            const maxBytes = state.limits && state.limits.max_upload_bytes;
            if (maxBytes && file.size > maxBytes) throw new Error(`文件超过服务上传上限 ${Math.round(maxBytes / 1024 / 1024)} MB。`);
            const bytes = await file.arrayBuffer();
            const digest = await crypto.subtle.digest('SHA-256', bytes);
            const sha = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, '0')).join('');
            const id = crypto.randomUUID();
            const query = new URLSearchParams({ session_id: session, filename: file.name });
            await api(`/api/frames/${device}/${id}?${query}`, { method: 'PUT', body: bytes, headers: { 'Content-Type': 'application/octet-stream', 'X-Content-SHA256': sha } });
            done++;
            void poll();
          } catch (error) {
            failed++; handleError(new Error(`${file.name}：${error.message}`));
            if (error.status === 401 || error.status === 403) { handleError(error); break; }
            if (error.status === 409 || state.session.id !== session) break;
          }
        }
        $('upload-progress').textContent = `${done} / ${files.length} 个文件已上传${failed ? `，${failed} 个失败；详情见提示` : ''}。合成进度见下方列表。`;
        if (!failed) { droppedFiles = null; $('upload-files').value = ''; message(`${done} 个文件已上传并进入处理队列。`); }
      } finally { button.disabled = false; $('upload-files').disabled = false; $('upload-device').disabled = false; void poll(); }
    });

    if (token) { $('auth-modal').hidden = true; void poll(); } else openAuth();
    window.addEventListener('beforeunload', () => { clearTimeout(pollTimer); for (const item of Object.values(previews)) if (item.url) URL.revokeObjectURL(item.url); });
  })();
}
