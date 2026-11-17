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
  return detail ? JSON.stringify(detail) : 'Request incomplete. Check the session log.';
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
      try { detail = await response.json(); } catch (_) { detail = `Request failed (${response.status})`; }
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

function createBenchmarkLoader(request, getContext, getSession = () => '') {
  return async function loadBenchmark() {
    const context = getContext();
    const session = getSession();
    const report = await request('/api/benchmark' + (session ? '?' + new URLSearchParams({session_id: session}) : ''));
    return context === getContext() && (!session || report.session_id === session) ? report : null;
  };
}

function benchmarkStatus(report) {
  const readiness = report.readiness === 'prepared_unvalidated' ? 'Prepared, not validated' : 'Incomplete preparation';
  return `${readiness} · Group: ${report.group_id || 'not assigned'} · Not scored. No measured camera-parity result.`;
}

function studyComparisonFields(values) {
  const result = {};
  for (const key of ['phone_capture_seconds', 'canon_capture_seconds']) {
    const raw = String(values[key] ?? '').trim();
    const value = raw ? Number(raw) : null;
    if (value !== null && (!Number.isFinite(value) || value <= 0 || value > 86400)) throw new Error('Capture durations must be greater than 0 and at most 86400 seconds, or left blank.');
    result[key] = value;
  }
  for (const key of ['comparison_grid_id', 'reference_set_id']) result[key] = String(values[key] ?? '').trim();
  return result;
}

function createPairScanner(request, getContext) {
  return async folder => {
    const context = getContext();
    const report = await request('/api/pairs/scan', {method: 'POST', json: {folder}});
    return context === getContext() ? report : null;
  };
}

function pairOptions(files, device) {
  return files.filter(file => file.device === device || file.device === 'unknown');
}

function pairGroup(previousFolder, folder, current, suggested) {
  return previousFolder === folder && current.trim() ? current.trim() : suggested;
}

function alignmentContext(state) {
  if (!state || !state.session || !state.alignment || state.alignment.session_id !== state.session.id) throw new Error('Connect to the active session before aligning.');
  return {session_id: state.session.id, epoch: state.alignment.epoch};
}

function sameAlignmentContext(context, state) {
  try { const current = alignmentContext(state); return current.session_id === context.session_id && current.epoch === context.epoch; }
  catch (_) { return false; }
}

if (typeof module !== 'undefined' && module.exports) module.exports = { pairGroup, createPairScanner, pairOptions, createClient, safeAssetUrl, describeError, summarizeFrames, formatMetricNumber, pairingAddress, createBenchmarkLoader, benchmarkStatus, studyComparisonFields, alignmentContext, sameAlignmentContext };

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
    let benchmarkVersion = 0;
    let alignmentKey = '', alignmentEpoch = '', alignmentVersion = 0, alignmentSending = false;
    let alignmentBlobs = [];
    const previews = { canon: { key: '', url: null, version: 0 }, iphone: { key: '', url: null, version: 0 } };
    const api = createClient(() => token);
    const loadBenchmark = createBenchmarkLoader(api, () => `${generation}:${benchmarkVersion}:${state && state.session && state.session.id || ''}`, () => state && state.session && state.session.id || '');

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
      const text = error.name === 'AbortError' ? 'Connection timed out. Check the Mac service and network.' : error.message || String(error);
      message(text, 'error');
      if (error.status === 401 || error.status === 403) {
        token = '';
        generation++;
        try { sessionStorage.removeItem(storageKey); } catch (_) { /* Storage optional. */ }
        connection('Reconnect required', 'error');
        openAuth('The access token is invalid or has changed. Enter it again.');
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
      return Number.isNaN(date.getTime()) ? '—' : date.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    }

    const statusNames = { processed: 'Stacked', accepted: 'Received', stacked: 'Stacked', complete: 'Complete', completed: 'Complete', queued: 'Queued', processing: 'Processing', received: 'Received', uploading: 'Uploading', rejected: 'Rejected', failed: 'Failed', error: 'Error', calibration: 'Calibration', excluded: 'Excluded', idle: 'Idle', connected: 'Connected', capturing: 'Capturing', disconnected: 'Disconnected', stopped: 'Stopped', unavailable: 'Unavailable', watching: 'Watching', running: 'Running', waiting: 'Waiting to connect' };

    function renderDevice(device, fallback) {
      const data = state.devices && state.devices[device] || {};
      const label = data.error || data.message || statusNames[data.state] || data.state || fallback;
      $(device + '-status').textContent = label + (device === 'iphone' && data.last_seen ? ` · Last transfer ${time(data.last_seen)}` : '');
      const verified = device === 'iphone' ? data.state === 'online' : ['ready', 'connected', 'capturing', 'running'].includes(data.state);
      $(device + '-dot').className = `dot ${data.error || data.state === 'error' ? 'error' : verified ? 'connected' : ''}`;
    }

    function displayMetrics(metrics) {
      if (!metrics || typeof metrics !== 'object') return 'No stack measurements yet';
      const labels = { stars: 'Stars', star_count: 'Stars', detected_stars: 'Stars', background_rms: 'Background RMS', noise_sigma: 'Noise σ', snr: 'SNR', alignment_rms: 'Alignment RMS', registration_rms: 'Alignment RMS', registration_rms_px: 'Alignment error/px', rejected_frames: 'Rejected frames', elapsed_seconds: 'Processing s', processing_seconds: 'Processing s' };
      const values = [];
      for (const [key, label] of Object.entries(labels)) {
        const value = metrics[key];
        if (typeof value === 'number' && Number.isFinite(value)) values.push(`${label} ${formatMetricNumber(value)}`);
      }
      const dimensions = metrics.output_height_width;
      const resolution = Array.isArray(dimensions) && dimensions.length === 2 ? [`${dimensions[1]} × ${dimensions[0]} px`] : [];
      return values.length || resolution.length ? values.slice(0, 3).concat(resolution).join(' · ') : 'Preview ready; export the manifest for detailed measurements';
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
        $(device + '-metrics').textContent = `Preview unavailable: ${error.message}`;
        if (error.status === 401 || error.status === 403) handleError(error);
      }
    }

    function renderFrames(frames) {
      const rows = document.createDocumentFragment();
      for (const frame of frames.slice(-50).reverse()) {
        const row = document.createElement('tr');
        const values = [frame.filename || frame.id || 'Image', frame.device === 'canon' ? 'Canon' : frame.device === 'iphone' ? 'iPhone' : frame.device || '—', statusNames[frame.status] || frame.status || '—', time(frame.received_at)];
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
        cell.colSpan = 4; cell.className = 'table-empty'; cell.textContent = 'No files received'; row.append(cell); rows.append(row);
      }
      $('frame-list').replaceChildren(rows);
      $('transfer-count').textContent = frames.length > 50 ? 'Showing latest 50 images' : `${frames.length} records`;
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
      if (!logs.length) { const li = document.createElement('li'); li.className = 'log-empty'; li.textContent = 'No events in this session yet.'; entries.append(li); }
      $('logs').replaceChildren(entries);
    }

    function updatePairing() {
      const urls = state && state.connection_urls || [];
      const mode = $('pair-mode').value;
      $('pair-usb-panel').hidden = mode !== 'usb';
      $('pair-host').value = pairingAddress(mode, urls, $('usb-interface').value, location.origin);
      $('pair-host').placeholder = mode === 'usb' ? 'Detect USB, then select an address' : 'Find the LAN address in Mac network settings';
      $('pair-session').value = state && state.session && state.session.id || '';
    }

    async function detectUSB() {
      $('detect-usb').disabled = true;
      $('usb-interface').replaceChildren(new Option('Detecting…', ''));
      $('usb-status').textContent = 'Reading Mac USB network details…';
      updatePairing();
      try {
        const result = await api('/api/iphone/usb');
        const choices = result.candidates || [];
        $('usb-interface').replaceChildren(new Option(choices.length ? 'Select the USB address' : 'No USB address available', ''));
        for (const item of choices) $('usb-interface').add(new Option(`${item.interface} · ${item.address}`, item.url));
        if (choices.length === 1) $('usb-interface').value = choices[0].url;
        $('usb-status').textContent = result.message || 'Detection complete. Take a test photo to verify transfer.';
      } catch (error) {
        $('usb-interface').replaceChildren(new Option('Detection failed', ''));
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
          option.textContent = (session.name || session.id) + (date && !Number.isNaN(date.getTime()) ? ` · ${date.toLocaleDateString('en-US')}` : '');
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

    function resetBenchmark() {
      benchmarkVersion++;
      $('benchmark-results').replaceChildren();
      $('benchmark-status').textContent = 'Not checked for this session. Save study labels, then select Refresh.';
    }

    function renderBenchmark(report) {
      $('benchmark-status').textContent = benchmarkStatus(report);
      const target = $('benchmark-results'); target.replaceChildren();
      const addText = (tag, text, className = '') => {
        const element = document.createElement(tag); element.textContent = text;
        element.className = className; target.append(element); return element;
      };
      const addList = (heading, items) => {
        if (!items.length) return;
        addText('h3', heading);
        const list = document.createElement('ul');
        for (const text of items) { const item = document.createElement('li'); item.textContent = text; list.append(item); }
        target.append(list);
      };
      addList('Missing requirements', report.blockers || []);
      addList('Review before evaluation', report.warnings || []);
      if ((report.reference_overlap_sha256 || []).length) addText('p', `${report.reference_overlap_sha256.length} overlapping file checksums found in reference data. Review the JSON report before evaluation.`, 'error');
      addText('h3', 'Capture arms');
      const table = document.createElement('table'), header = document.createElement('tr');
      for (const label of ['Arm', 'Data inventory', 'Listed files', 'Sessions and comparison metadata']) {
        const th = document.createElement('th'); th.textContent = label; header.append(th);
      }
      table.append(header);
      for (const arm of report.arms || []) {
        const row = document.createElement('tr');
        const details = (arm.sessions || []).map(session => `${session.name || session.id} (${session.id}): ${session.frame_count} listed files; live preview accepted ${session.preview_accepted_files ?? 'unknown'}, rejected/failed ${session.preview_rejected_files ?? 'unknown'}, pending ${session.preview_pending_files ?? 'unknown'}; reported duration ${session.capture_seconds == null ? 'not recorded' : session.capture_seconds + ' s'}; grid ${session.comparison_grid_id || 'not assigned'}; reference ${session.reference_set_id || 'not assigned'}`).join('\n');
        for (const value of [arm.label || arm.id, arm.available ? 'Data present; validation required' : 'Missing data', arm.frame_count ?? 0, details || 'No matching sessions']) {
          const cell = document.createElement('td'); cell.textContent = String(value); row.append(cell);
        }
        table.append(row);
      }
      const wrapper = document.createElement('div'); wrapper.className = 'table-wrap'; wrapper.append(table); target.append(wrapper);
      const protocol = report.protocol || {};
      const textValue = value => typeof value === 'string' ? value : JSON.stringify(value);
      for (const [key, label] of [['source', 'Protocol source'], ['runtime', 'Runtime'], ['task', 'Evaluation task']]) {
        if (protocol[key]) addText('p', `${label}: ${textValue(protocol[key])}`, 'hint');
      }
      addText('h3', 'P0–P3 implementation readiness');
      const pipelines = protocol.pipelines || [];
      for (const id of ['P0', 'P1', 'P2', 'P3']) {
        const pipeline = pipelines.find(item => String(item.id).toUpperCase() === id);
        const title = pipeline ? `${id} · ${pipeline.label}` : id;
        const status = pipeline ? String(pipeline.status || 'not reported').replaceAll('_', ' ') : 'not reported';
        addText('p', `${title} — ${status}. ${pipeline && pipeline.detail || 'Readiness details are not available.'}`);
      }
      if ((protocol.metrics || []).length) addText('p', `Planned metrics (not measured): ${protocol.metrics.map(textValue).join('; ')}`, 'hint');
    }

    async function refreshBenchmark(exportReport = false) {
      if ($('benchmark-refresh').disabled || $('benchmark-export').disabled) return;
      if (!state || !state.session || !state.session.id) { message('Connect to a capture session first.', 'error'); return; }
      $('benchmark-refresh').disabled = true; $('benchmark-export').disabled = true;
      const version = benchmarkVersion;
      $('benchmark-status').textContent = 'Checking saved capture data and implementation readiness…';
      try {
        const report = await loadBenchmark();
        if (!report) {
          if (version === benchmarkVersion) $('benchmark-status').textContent = 'Connection changed during the check. Select Refresh to try again.';
          return;
        }
        renderBenchmark(report);
        if (exportReport) saveBlob(new Blob([JSON.stringify(report, null, 2)], {type: 'application/json'}), 'benchmark-preparation.json');
      } catch (error) {
        if (version === benchmarkVersion) {
          $('benchmark-results').replaceChildren();
          $('benchmark-status').textContent = 'Preparation check failed. Select Refresh to try again.';
          handleError(error);
        }
      } finally { $('benchmark-refresh').disabled = false; $('benchmark-export').disabled = false; }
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
      const suffix = 'CNN / U-Net / GraXpert are not integrated. Without a reference catalog, recall and camera-parity claims are not reported.';
      $('research-status').textContent = run.error || (run.running ? 'Building a shared stack and comparing classical methods from phone originals…' : suffix);
      const result = run.result;
      if (!result) return;
      $('research-status').textContent = `Used ${result.frames_used} frames, rejected ${(result.rejected || []).length}; ${Number(result.elapsed_seconds).toFixed(1)} s elapsed. ${suffix}`;
      if (result.noise_comparison) {
        const diagnostic = result.noise_comparison, note = document.createElement('p');
        note.className = 'hint';
        const threshold = Number.isFinite(diagnostic.clip_sigma) ? `${formatMetricNumber(diagnostic.clip_sigma)} σ` : 'not reported';
        const rejected = Number.isFinite(diagnostic.rejected_sample_fraction) ? `${formatMetricNumber(diagnostic.rejected_sample_fraction * 100)}%` : 'not reported';
        note.textContent = diagnostic.status === 'available' ? `Fusion diagnostic: sigma-clipped comparison available; threshold ${threshold}, rejected samples ${rejected}. This is a fusion diagnostic, not a star-recovery score.` : `Fusion diagnostic unavailable: ${diagnostic.reason || 'insufficient comparison data'}. No star-recovery score is reported.`;
        target.append(note);
      }
      const table = document.createElement('table');
      const header = document.createElement('tr');
      for (const label of ['Background model', 'Held-out background RMSE ↓', 'High-pass MAD (not a recovery score)', 'Median candidate-star contrast change %']) { const th = document.createElement('th'); th.textContent = label; header.append(th); }
      table.append(header);
      for (const row of result.background_metrics || []) {
        const tr = document.createElement('tr');
        for (const value of [row.method, row.heldout_rmse, row.highpass_mad, row.candidate_contrast_median_change_pct]) {
          const td = document.createElement('td'); td.textContent = typeof value === 'number' ? formatMetricNumber(value) : value ?? 'Unavailable'; tr.append(td);
        }
        table.append(tr);
      }
      const wrapper = document.createElement('div'); wrapper.className = 'table-wrap'; wrapper.append(table); target.append(wrapper);
      const gallery = document.createElement('div'); gallery.className = 'research-gallery'; target.append(gallery);
      const labels = {'none-no-deblur.png': 'Constant sky subtraction · No deblurring', 'plane-no-deblur.png': 'Planar sky · No deblurring', 'quadratic-no-deblur.png': 'Quadratic sky · No deblurring', 'rbf-no-deblur.png': 'Smooth RBF sky · No deblurring', 'quadratic-rl-h0.png': 'Quadratic sky + background-aware RL + h₀', 'noise-clipped-no-deblur.png': 'Sigma-clipped fusion · Same quadratic sky'};
      for (const path of result.preview_urls || []) {
        const figure = document.createElement('figure'), img = document.createElement('img'), caption = document.createElement('figcaption');
        const name = path.split('/').pop(); img.alt = labels[name] || name; caption.textContent = img.alt;
        figure.append(img, caption); gallery.append(figure);
        try {
          const blob = await api(safeAssetUrl(path, location.origin), {responseType: 'blob'});
          if (version !== researchVersion) return;
          const url = URL.createObjectURL(blob); researchBlobs.push(url); img.src = url;
        } catch (error) { if (version === researchVersion) caption.textContent += ` · Load failed: ${error.message}`; }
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
        const number = value => typeof value === 'number' ? formatMetricNumber(value) + '%' : 'Unavailable';
        note.className = 'hint';
        note.textContent = `RL candidate-star local aperture contrast change: median ${number(metrics.median_change_pct)}, absolute change P95 ${number(metrics.abs_p95_change_pct)}. This is not a recovery rate or calibrated flux; h₀ convolution also affects energy within the aperture.`;
        target.append(note);
      }
      if ((result.rejected || []).length) { const note = document.createElement('p'); note.textContent = 'Rejected frames: ' + result.rejected.map(f => `${f.file}: ${f.reason}`).join('; '); target.append(note); }
    }

    async function renderAlignment() {
      const setup = state && state.alignment;
      if (!setup) return;
      const context = alignmentContext(state);
      const epochKey = `${generation}:${context.session_id}:${context.epoch}`;
      if (epochKey !== alignmentEpoch) {
        alignmentEpoch = epochKey;
        $('alignment-confirm').checked = false;
        for (const device of ['canon', 'iphone']) $('alignment-' + device).value = '';
      }
      for (const device of ['canon', 'iphone']) {
        const select = $('alignment-' + device), refs = setup.references[device] || [];
        const signature = refs.map(f => f.id).join('|');
        if (select.dataset.signature !== signature) {
          const old = select.value;
          select.replaceChildren(new Option(`Select a fresh ${device === 'canon' ? 'Canon' : 'iPhone'} frame`, ''));
          for (const frame of refs.slice().reverse()) select.add(new Option(`${frame.filename} · Received ${time(frame.received_at)}`, frame.id));
          select.value = refs.some(f => f.id === old) ? old : refs.length ? refs[refs.length - 1].id : '';
          if (select.value !== old) $('alignment-confirm').checked = false;
          select.dataset.signature = signature;
        }
      }
      const devices = state.devices || {};
      const busy = alignmentSending || setup.running || state.busy || state.queue_count > 0 || Boolean((state.research || {}).running) || Boolean((devices.canon || {}).running) || Boolean((devices.watcher || {}).running);
      $('alignment-run').disabled = busy || !$('alignment-canon').value || !$('alignment-iphone').value || !$('alignment-confirm').checked;
      $('alignment-reset').disabled = busy;
      $('alignment-canon-shot').disabled = busy;
      $('alignment-status').textContent = setup.message + (state.busy || state.queue_count > 0 ? ' Waiting for queued images to finish.' : '');
      const result = setup.state === 'complete' ? setup.result : null;
      const key = epochKey + ':' + setup.state + ':' + (result ? result.id : '');
      if (key === alignmentKey) return;
      alignmentKey = key;
      const version = ++alignmentVersion;
      for (const url of alignmentBlobs) URL.revokeObjectURL(url);
      alignmentBlobs = [];
      const target = $('alignment-results'); target.replaceChildren();
      if (!result) return;
      const info = document.createElement('p');
      const crop = result.crop_xywh;
      info.textContent = `${result.matched_stars} matched stars · Fit RMS ${Number(result.fit_rms_px).toFixed(2)} working px · Crop ${crop[2]} × ${crop[3]} px. ${result.verification_stars ? `Withheld check: ${result.verification_stars} stars, RMS ${Number(result.verification_rms_px).toFixed(2)} px. ` : ''}Inspect stars for doubled edges in the overlay. This does not establish camera parity.`;
      target.append(info);
      const refs = document.createElement('p'); refs.className = 'hint';
      refs.textContent = `Result references: Canon ${result.references.canon.filename}; iPhone ${result.references.iphone.filename}. Calibration ID: ${result.id}.`;
      target.append(refs);
      const gallery = document.createElement('div'); gallery.className = 'research-gallery'; target.append(gallery);
      for (const [index, path] of (result.preview_urls || []).entries()) {
        const figure = document.createElement('figure'), img = document.createElement('img'), caption = document.createElement('figcaption');
        img.alt = ['Canon · Shared crop', 'iPhone · Shared crop', '50/50 overlay · Check star alignment'][index];
        caption.textContent = img.alt; figure.append(img, caption); gallery.append(figure);
        try {
          const blob = await api(safeAssetUrl(path, location.origin), {responseType: 'blob'});
          if (version !== alignmentVersion || !sameAlignmentContext(context, state)) return;
          const url = URL.createObjectURL(blob); alignmentBlobs.push(url); img.src = url;
        } catch (error) { if (version === alignmentVersion) caption.textContent += ` · Load failed: ${error.message}`; }
      }
      if (version !== alignmentVersion || !sameAlignmentContext(context, state)) return;
      const downloads = document.createElement('div'); downloads.className = 'research-downloads';
      for (const path of [...result.preview_urls, ...result.linear_urls, result.summary_url]) {
        const name = path === result.summary_url ? 'alignment.json' : path.split('/').pop();
        const button = document.createElement('button'); button.type = 'button'; button.className = 'quiet'; button.textContent = '↓ ' + name;
        button.addEventListener('click', () => void action(button, async () => {
          if (!sameAlignmentContext(context, state)) throw new Error('Setup changed. Refresh the alignment panel.');
          if (path !== result.summary_url) safeAssetUrl(path, location.origin);
          saveBlob(await api(path, {responseType:'blob'}), name);
        }));
        downloads.append(button);
      }
      target.append(downloads);
    }

    function render(next) {
      state = next;
      const session = state.session || {};
      $('session-name').textContent = session.name || 'Untitled session';
      $('session-id').textContent = session.id || 'No active session';
      if (session.id && sessionsLoadedFor !== session.id) void loadSessions(session.id);
      renderDevice('canon', 'Waiting for USB camera detection');
      renderDevice('iphone', 'Waiting for the first phone image');
      const canon = state.devices && state.devices.canon || {};
      $('canon-folder-recovery').hidden = canon.error_code !== 'usb_claim';
      const ports = (canon.devices || []).filter(device => device.canon);
      const oldPort = $('canon-port').value;
      const signature = ports.map(device => device.port + device.model).join('|');
      if ($('canon-port').dataset.signature !== signature) {
        $('canon-port').dataset.signature = signature;
        $('canon-port').replaceChildren(new Option('Auto-select sole Canon', ''));
        for (const device of ports) $('canon-port').add(new Option(`${device.model} · ${device.port}`, device.port));
        $('canon-port').value = ports.some(d => d.port === oldPort) ? oldPort : canon.selected_port || '';
      }
      if (studySession !== session.id) {
        resetBenchmark();
        studySession = session.id;
        const study = session.study || {};
        $('study-group').value = study.group_id || '';
        for (const key of ['split', 'artifact', 'focus', 'phone_role', 'canon_role']) {
          const control = $('study-' + key);
          control.value = study[key] || control.options[0].value;
        }
        $('study-notes').value = study.notes || '';
        for (const key of ['phone_capture_seconds', 'canon_capture_seconds', 'comparison_grid_id', 'reference_set_id']) $('study-' + key).value = study[key] ?? '';
      }
      void renderResearch(state.research || {}, session.id);
      void renderAlignment();
      const watcher = state.devices && state.devices.watcher || {};
      const watchPath = watcher.path || watcher.directory;
      $('watch-status').textContent = watcher.error || (watchPath ? `${statusNames[watcher.state] || watcher.state || 'Folder'} · ${watchPath}` : 'No folder being watched');
      const frames = Array.isArray(state.frames) ? state.frames : [];
      const summary = summarizeFrames(frames);
      $('metric-total').textContent = state.total_frames !== undefined ? state.total_frames : summary.total;
      $('metric-pending').textContent = state.pending_frames !== undefined ? state.pending_frames : summary.pending;
      $('metric-failed').textContent = state.failed_frames !== undefined ? state.failed_frames : summary.failed;
      const remote = state.remote || {};
      $('compute-mode').textContent = remote.configured ? 'Remote workstation' : 'Local processing';
      const maxSide = state.limits && state.limits.working_max_side;
      $('compute-detail').textContent = remote.configured ? remote.error || remote.message || 'Processing paused on failure; retry after reconnecting' : maxSide ? `CPU · Working long edge up to ${maxSide} px` : 'CPU · Offline stacking available';
      for (const device of ['canon', 'iphone']) {
        const stack = state.stacks && state.stacks[device] || {};
        $(device + '-count').textContent = `${Number(stack.count) || 0} frames`;
        $(device + '-metrics').textContent = stack.error || displayMetrics(stack.metrics);
        document.querySelector(`[data-download="${device}:linear"]`).disabled = !stack.linear_url;
        document.querySelector(`[data-download="${device}:preview"]`).disabled = !stack.preview_url;
        void renderPreview(device, stack);
      }
      renderFrames(frames); renderLogs(Array.isArray(state.logs) ? state.logs : []); updatePairing();
      $('last-refresh').textContent = `Updated ${time(Date.now())}`;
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
        render(next); connection('Workspace online', 'connected');
        if ($('notice').classList.contains('stale')) message('');
      } catch (error) {
        if (current !== generation) return;
        if (error.status === 401 || error.status === 403) handleError(error);
        else { connection('Connection lost', 'error'); message('Cannot reach the Mac service. Showing the last received previews. Reconnecting automatically.', 'stale'); }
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
        render(next); connection('Workspace online', 'connected'); message('');
        void poll();
      } catch (error) { $('auth-error').textContent = error.name === 'AbortError' ? 'Service connection timed out. Check the launch window.' : error.message; }
      finally { clearTimeout(timeout); button.disabled = false; }
    });

    $('lock-button').addEventListener('click', () => openAuth());
    $('close-auth').addEventListener('click', () => { if (token) { $('auth-modal').hidden = true; $('lock-button').focus(); void poll(); } });
    $('session-form').addEventListener('submit', event => {
      event.preventDefault();
      void action(event.currentTarget.querySelector('button'), () => api('/api/session', { method: 'POST', json: { name: $('new-session-name').value.trim() } }), 'New session created. Update the session ID in the phone sync settings.');
    });
    $('session-open-form').addEventListener('submit', event => {
      event.preventDefault();
      const id = $('session-select').value;
      if (!id) return;
      void action(event.currentTarget.querySelector('button'), () => api('/api/session/open', { method: 'POST', json: { id } }), 'Session opened. Saved images will be restacked. Check the session ID on your phone.');
    });
    $('detect-button').addEventListener('click', event => {
      void action(event.currentTarget, async () => {
        const port = $('canon-port').value;
        const result = await api('/api/canon/detect' + (port ? '?' + new URLSearchParams({port}) : ''));
        const cameras = Array.isArray(result.cameras) ? result.cameras : [];
        message(result.status && result.status.message || `Detected ${cameras.length} USB devices. Check the Canon device status.`);
      });
    });
    $('canon-form').addEventListener('submit', event => {
      event.preventDefault();
      void action($('capture-button'), () => api('/api/canon/start', { method: 'POST', json: { frames: Number($('canon-frames').value), interval_seconds: Number($('canon-interval').value), port: $('canon-port').value || null } }), 'Capture requested. Check device status and the session log for progress.');
    });
    $('stop-button').addEventListener('click', event => void action(event.currentTarget, () => api('/api/canon/stop', { method: 'POST', json: {} }), 'Camera stop requested.'));
    $('canon-folder-recovery').addEventListener('click', event => void action(event.currentTarget, async () => {
      const status = await api('/api/canon/stop', {method: 'POST', json: {}});
      if (status.running) throw new Error('Canon is still stopping. Wait, then select folder sync again.');
      $('folder-sync-details').open = true;
      $('watch-device').value = 'canon';
      $('watch-path').focus();
      message('Open EOS Utility and set a download folder. Enter that same folder here, start sync, then take a new photo in EOS Utility. Keep Studio direct capture stopped.');
    }));
    $('diagnostic-button').addEventListener('click', event => void action(event.currentTarget, async () => {
      $('diagnostic-result').hidden = false;
      $('diagnostic-result').textContent = 'Checking drivers and Mac USB devices. This may take about 20 seconds…';
      const report = await api('/api/diagnostics');
      const text = JSON.stringify(report, null, 2);
      $('diagnostic-result').textContent = text;
      saveBlob(new Blob([text], {type: 'application/json'}), 'starfield-connection-diagnostics.json');
    }));
    $('manifest-button').addEventListener('click', event => void action(event.currentTarget, async () => {
      saveBlob(await api('/api/session/manifest', {responseType: 'blob'}), 'session-manifest.json');
    }));
    $('alignment-canon-shot').addEventListener('click', event => void action(event.currentTarget,
      () => api('/api/canon/start', {method:'POST', json:{frames:1, interval_seconds:0, port:$('canon-port').value || null}}),
      'One Canon reference requested. Take one iPhone frame in StarCapture, then select both references.'));
    $('alignment-reset').addEventListener('click', event => void action(event.currentTarget,
      () => api('/api/alignment/reset', {method:'POST', json:alignmentContext(state)}),
      'New alignment started. Take a fresh reference on each device.'));
    for (const device of ['canon', 'iphone']) $('alignment-' + device).addEventListener('change', () => {
      $('alignment-confirm').checked = false; void renderAlignment();
    });
    $('alignment-confirm').addEventListener('change', () => void renderAlignment());
    $('alignment-form').addEventListener('submit', async event => {
      event.preventDefault();
      if ($('alignment-run').disabled) return;
      const context = alignmentContext(state);
      alignmentSending = true; void renderAlignment();
      try {
        const result = await api('/api/alignment/run', {method:'POST', json:{...context,
          canon_frame_id:$('alignment-canon').value, iphone_frame_id:$('alignment-iphone').value,
          confirm_current_setup:$('alignment-confirm').checked}});
        if (sameAlignmentContext(context, state) && result.epoch === context.epoch && result.session_id === context.session_id) {
          state.alignment = result; void renderAlignment();
          message('Reference pair aligned and cropped. Inspect the overlay; originals remain unchanged.');
        }
        await poll();
      } catch (error) { handleError(error); await poll(); }
      finally { alignmentSending = false; void renderAlignment(); }
    });
    $('benchmark-refresh').addEventListener('click', () => void refreshBenchmark());
    $('benchmark-export').addEventListener('click', () => void refreshBenchmark(true));
    $('study-form').addEventListener('submit', event => {
      event.preventDefault();
      const json = {group_id: $('study-group').value.trim(), notes: $('study-notes').value.trim()};
      for (const key of ['split', 'artifact', 'focus', 'phone_role', 'canon_role']) json[key] = $('study-' + key).value;
      try {
        const values = {};
        for (const key of ['phone_capture_seconds', 'canon_capture_seconds', 'comparison_grid_id', 'reference_set_id']) values[key] = $('study-' + key).value;
        Object.assign(json, studyComparisonFields(values));
      } catch (error) { handleError(error); return; }
      void action(event.currentTarget.querySelector('button'), async () => { await api('/api/study', {method: 'PUT', json}); resetBenchmark(); }, 'Study labels saved.');
    });
    $('research-form').addEventListener('submit', event => {
      event.preventDefault();
      void action($('research-run'), () => api('/api/research/run', {method: 'POST', json: {
        max_side: Number($('research-side').value), iterations: Number($('research-iterations').value),
        psf_sigma: Number($('research-psf').value), h0_sigma: Number($('research-h0').value), clip_sigma: Number($('research-clip').value)
      }}), 'Research run submitted. Previews with a shared stretch and downloads will appear when complete.');
    });
    $('watch-form').addEventListener('submit', event => {
      event.preventDefault();
      void action(event.currentTarget.querySelector('button'), () => api('/api/watch/start', { method: 'POST', json: { path: $('watch-path').value.trim(), device: $('watch-device').value } }), 'Folder sync requested.');
    });
    $('watch-stop').addEventListener('click', event => void action(event.currentTarget, () => api('/api/watch/stop', { method: 'POST', json: {} }), 'Folder sync stopped.'));
    $('demo-button').addEventListener('click', event => void action(event.currentTarget, () => api('/api/demo', { method: 'POST', json: {} }), 'Simulated starfield submitted. Simulated images test only the transfer and stacking workflow.'));
    for (const button of document.querySelectorAll('[data-reset]')) button.addEventListener('click', event => {
      const device = button.dataset.reset;
      if (!confirm(`Reset the ${device === 'canon' ? 'Canon' : 'iPhone'} live stack? Original files will be preserved.`)) return;
      void action(event.currentTarget, () => api('/api/reset', { method: 'POST', json: { device } }), 'Live stack reset. Original files preserved.');
    });

    for (const button of document.querySelectorAll('[data-retry]')) button.addEventListener('click', event => {
      void action(event.currentTarget, () => api('/api/retry', { method: 'POST', json: { device: button.dataset.retry } }), 'Retry requested for failed frames. Check the transfer list for results.');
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
      try { await navigator.clipboard.writeText(value); message(`${label} copied.`); }
      catch (_) { message('Clipboard access was blocked. Open the workspace using localhost on your Mac and try again.', 'error'); }
    }
    $('copy-session').addEventListener('click', () => void copy($('pair-session').value, 'Session ID'));
    $('copy-token').addEventListener('click', () => void copy(token, 'Access token'));

    $('upload-files').addEventListener('change', () => { droppedFiles = null; $('upload-progress').textContent = `${$('upload-files').files.length} files selected`; });
    for (const name of ['dragenter', 'dragover']) $('upload-form').addEventListener(name, event => { event.preventDefault(); $('upload-form').classList.add('drag-over'); });
    for (const name of ['dragleave', 'drop']) $('upload-form').addEventListener(name, event => { event.preventDefault(); $('upload-form').classList.remove('drag-over'); });
    $('upload-form').addEventListener('drop', event => { droppedFiles = Array.from(event.dataTransfer.files); $('upload-files').value = ''; $('upload-progress').textContent = `${droppedFiles.length} files selected. Select Import to start transferring.`; });
    $('upload-form').addEventListener('submit', async event => {
      event.preventDefault();
      const files = droppedFiles || Array.from($('upload-files').files);
      if (!files.length) { message('Choose images to import first.', 'error'); return; }
      if (!state || !state.session || !state.session.id) { message('Connect and create a capture session first.', 'error'); return; }
      if (!globalThis.crypto || !crypto.subtle) { message('File verification requires a secure browser context. Open http://localhost:8765 on your Mac.', 'error'); return; }
      const button = $('upload-button'); if (button.disabled) return;
      const session = state.session.id;
      const device = $('upload-device').value;
      button.disabled = true; $('upload-files').disabled = true; $('upload-device').disabled = true;
      let done = 0, failed = 0;
      try {
        for (let index = 0; index < files.length; index++) {
          const file = files[index];
          $('upload-progress').textContent = `Verifying and uploading ${index + 1} / ${files.length} · ${file.name}`;
          try {
            if (state.session.id !== session) throw new Error('The session changed. Import the remaining files into the current session.');
            const maxBytes = state.limits && state.limits.max_upload_bytes;
            if (maxBytes && file.size > maxBytes) throw new Error(`File exceeds the server upload limit of ${Math.round(maxBytes / 1024 / 1024)} MB.`);
            const bytes = await file.arrayBuffer();
            const digest = await crypto.subtle.digest('SHA-256', bytes);
            const sha = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, '0')).join('');
            const id = crypto.randomUUID();
            const query = new URLSearchParams({ session_id: session, filename: file.name });
            await api(`/api/frames/${device}/${id}?${query}`, { method: 'PUT', body: bytes, headers: { 'Content-Type': 'application/octet-stream', 'X-Content-SHA256': sha } });
            done++;
            void poll();
          } catch (error) {
            failed++; handleError(new Error(`${file.name}: ${error.message}`));
            if (error.status === 401 || error.status === 403) { handleError(error); break; }
            if (error.status === 409 || state.session.id !== session) break;
          }
        }
        $('upload-progress').textContent = `${done} / ${files.length} files uploaded${failed ? `; ${failed} failed—see the notice for details` : ''}. See the list below for stacking progress.`;
        if (!failed) { droppedFiles = null; $('upload-files').value = ''; message(`${done} files uploaded and queued for processing.`); }
      } finally { button.disabled = false; $('upload-files').disabled = false; $('upload-device').disabled = false; void poll(); }
    });

    let pairReport = null, pairVersion = 0, pairBusy = false, pairBlobs = [], pairGroupFolder = '';
    const pairContext = () => `${generation}:${pairVersion}:${$('pair-folder').value}`;
    const scanPairFolder = createPairScanner(api, pairContext);
    function clearPairResult() {
      for (const url of pairBlobs) URL.revokeObjectURL(url);
      pairBlobs = []; $('simple-pair-results').replaceChildren();
    }
    function updatePairButton() {
      $('simple-pair-run').disabled = pairBusy || !pairReport || !$('simple-pair-phone').value || !$('simple-pair-canon').value ||
        $('simple-pair-phone').value === $('simple-pair-canon').value || !$('simple-pair-confirm').checked;
    }
    $('advanced-toggle').addEventListener('click', () => {
      const show = $('advanced-workspace').hidden;
      $('advanced-workspace').hidden = !show; $('advanced-sidebar').hidden = !show;
      $('workspace').classList.toggle('simple-workspace', !show);
      $('advanced-toggle').textContent = show ? 'Hide advanced workspace' : 'Show advanced workspace';
      $('advanced-toggle').setAttribute('aria-expanded', String(show));
    });
    $('pair-folder').addEventListener('input', () => {
      pairVersion++; pairReport = null; clearPairResult();
      for (const id of ['simple-pair-phone', 'simple-pair-canon']) $(id).replaceChildren(new Option('Scan the folder first', ''));
      $('simple-pair-confirm').checked = false;
      $('simple-pair-status').textContent = 'Scan this folder after both transfers finish.'; updatePairButton();
    });
    $('pair-scan-form').addEventListener('submit', async event => {
      event.preventDefault(); if (pairBusy) return;
      pairVersion++; pairReport = null; clearPairResult(); updatePairButton();
      const context = pairContext();
      $('simple-pair-status').textContent = 'Reading filenames and camera metadata…';
      try {
        const report = await scanPairFolder($('pair-folder').value.trim());
        if (!report) return;
        pairReport = report;
        $('simple-pair-group').value = pairGroup(pairGroupFolder, report.folder, $('simple-pair-group').value, report.suggested_group_id);
        pairGroupFolder = report.folder;
        for (const [id, device] of [['simple-pair-phone','iphone'], ['simple-pair-canon','canon']]) {
          const files = pairOptions(report.files, device);
          $(id).replaceChildren(new Option('Choose a photo', ''), ...files.map(file => new Option(
            `${file.name} · ${file.model || (file.device === 'unknown' ? 'Unknown device — verify manually' : file.device)}${file.captured_at_exif ? ' · '+file.captured_at_exif : ''}`, file.name)));
          if (files.length === 1 && files[0].device === device) $(id).value = files[0].name;
        }
        $('simple-pair-confirm').checked = false;
        $('simple-pair-status').textContent = `${report.files.length} photos found. Choose one from each device.${report.skipped.length ? ' Skipped: '+report.skipped.map(file => file.name+': '+file.reason).join('; ') : ''}`;
      } catch (error) { if (context === pairContext()) { $('simple-pair-status').textContent = error.message; handleError(error); } }
      finally { updatePairButton(); }
    });
    for (const id of ['simple-pair-phone', 'simple-pair-canon', 'simple-pair-group']) $(id).addEventListener('change', () => {
      pairVersion++; clearPairResult(); $('simple-pair-confirm').checked = false; updatePairButton();
    });
    $('simple-pair-confirm').addEventListener('change', updatePairButton);
    $('simple-pair-form').addEventListener('submit', async event => {
      event.preventDefault(); if (pairBusy || !pairReport || $('simple-pair-run').disabled) return;
      const phone = pairReport.files.find(file => file.name === $('simple-pair-phone').value);
      const canon = pairReport.files.find(file => file.name === $('simple-pair-canon').value);
      if (!phone || !canon) return;
      const context = pairContext(); pairBusy = true; clearPairResult();
      const controls = ['pair-folder','pair-scan','simple-pair-phone','simple-pair-canon','simple-pair-group','simple-pair-confirm'];
      for (const id of controls) $(id).disabled = true;
      updatePairButton(); $('simple-pair-status').textContent = 'Copying originals, matching stars and cropping the shared view. Keep this page open…';
      try {
        const result = await api('/api/pairs/build', {method: 'POST', json: {
          folder: pairReport.folder, phone, canon, group_id: $('simple-pair-group').value.trim(), confirm_pair: true
        }});
        if (context !== pairContext()) return;
        $('simple-pair-status').textContent = `Saved · ${result.matched_stars} matched stars · fit RMS ${formatMetricNumber(result.fit_rms_px)} px · ${result.output_height_width[1]} × ${result.output_height_width[0]} px. Review the target before training.`;
        const path = document.createElement('input'); path.value = result.output_folder; path.readOnly = true; path.setAttribute('aria-label', 'Saved pair folder');
        const button = document.createElement('button'); button.type = 'button'; button.className = 'secondary'; button.textContent = 'Copy folder path';
        button.addEventListener('click', () => void copy(result.output_folder, 'Pair folder path'));
        const gallery = document.createElement('div'); gallery.className = 'research-gallery';
        $('simple-pair-results').append(path, button, gallery);
        const labels = ['Phone input', 'Canon target candidate', 'Alignment overlay'];
        for (const [index, url] of result.preview_urls.entries()) {
          if (!url.startsWith('/api/pairs/file?')) throw new Error('Unexpected preview URL. Outputs are saved in the folder above.');
          const blob = await api(url, {responseType: 'blob'});
          if (context !== pairContext()) return;
          const objectUrl = URL.createObjectURL(blob); pairBlobs.push(objectUrl);
          const figure = document.createElement('figure'), image = document.createElement('img'), caption = document.createElement('figcaption');
          image.src = objectUrl; image.alt = labels[index]; caption.textContent = labels[index]+' · display stretch';
          figure.append(image, caption); gallery.append(figure);
        }
      } catch (error) { if (context === pairContext()) { $('simple-pair-status').textContent = error.message; handleError(error); } }
      finally { pairBusy = false; for (const id of controls) $(id).disabled = false; updatePairButton(); }
    });

    if (token) { $('auth-modal').hidden = true; void poll(); } else openAuth();
    window.addEventListener('beforeunload', () => { clearTimeout(pollTimer); for (const item of Object.values(previews)) if (item.url) URL.revokeObjectURL(item.url); });
  })();
}
