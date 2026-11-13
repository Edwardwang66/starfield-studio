"""Proposal inventory and benchmark preparation, not scientific scoring.

Inventory uses explicit session roles and operator-declared capture budgets.
Image availability alone never establishes calibration, common geometry,
reference completeness, or camera parity.
"""
from collections import defaultdict


def research_protocol():
    return {
        'source': 'Preserving Stars in Smartphone Astrophotography Through Camera Supervision (uploaded proposal PDF)',
        'runtime': 'Desktop CPU research diagnostics; iPhone captures and uploads. Full on-device restoration is not implemented.',
        'task': 'Detect and localize faint stars using restored phone observations only.',
        'pipelines': [
            {'id': 'P0', 'label': 'Classical stack + sky + RL', 'status': 'prototype',
             'detail': 'Executable classical diagnostic. Sensor calibration and phone-derived PSF validation are still required.'},
            {'id': 'P1', 'label': 'Residual noise CNN', 'status': 'unavailable',
             'detail': 'Needs a trained checkpoint with validated targets preserving the input PSF and sky. Not simulated by a classical filter.'},
            {'id': 'P2', 'label': 'Deblurring U-Net', 'status': 'unavailable',
             'detail': 'Needs a trained checkpoint and validated sharp h0 targets. Replaces the entire RL+h0 branch when implemented.'},
            {'id': 'P3', 'label': 'GraXpert sky replacement', 'status': 'unavailable',
             'detail': 'Needs a pinned background-only model adapter with validated scaling. Other modules must stay fixed.'}],
        'metrics': ['Recall at a validation-selected threshold targeting 1 FP/MP',
                    'Actual test FP/MP, precision, F1 and localization',
                    'Reference brightness bins, FWHM and flux bias',
                    'Capture, processing and total elapsed time; working resolution'],
        'rules': ['Canon images may supervise training; no Canon test pixels or PSFs enter phone inference.',
                  'Keep related frames, focus series, targets and derivatives in the same split.',
                  'Detect sources before reference matching; no catalog-supplied candidates.',
                  'Use independent deeper references, separate from C1/C2 and training targets.',
                  'Freeze detector settings on validation data and report failures and missing evidence.']}


ARMS = (
    ('phone_custom', 'Custom phone capture', 'iphone', 'phone_role', 'custom_burst'),
    ('phone_native', 'Native iPhone Night mode', 'iphone', 'phone_role', 'native_night'),
    ('canon_c1', 'C1: Canon single exposure', 'canon', 'canon_role', 'c1_single'),
    ('canon_c2', 'C2: Canon matched-time stack', 'canon', 'canon_role', 'c2_matched_stack'),
    ('deep_reference', 'Independent deep Canon reference', 'canon', 'canon_role', 'evaluation_reference'),
)


def benchmark_report(documents, active_session_id):
    current = next((d for d in documents if d['session']['id'] == active_session_id), None)
    group = current['session'].get('study', {}).get('group_id') if current else None
    selected = [d for d in documents if group and d['session'].get('study', {}).get('group_id') == group]
    blockers, warnings, arms = [], [], []
    if not group:
        blockers.append('Save a capture group ID in Study metadata to associate benchmark sessions.')
    splits = {d['session'].get('study', {}).get('split', 'unassigned') for d in selected}
    if len(splits) > 1:
        blockers.append('This capture group spans multiple dataset splits; reconcile it before analysis.')
    elif 'unassigned' in splits:
        blockers.append('Assign this complete capture group to train, validation or test before analysis.')
    by_role = defaultdict(set)
    for arm_id, label, device, field, role in ARMS:
        sessions = []
        for document in selected:
            session = document['session']
            study = session.get('study', {})
            if study.get(field) != role:
                continue
            # Inventory is independent of the live preview's registration/QA.
            # Rejection there must not erase an original from research inventory.
            relevant = [f for f in document.get('frames', []) if f.get('device') == device
                        and f.get('frame_type', 'light') == 'light' and f.get('status') != 'excluded']
            accepted_count = sum(f.get('status') in ('stacked', 'accepted', 'processed', 'complete') for f in relevant)
            rejected = sum(f.get('status') in ('error', 'failed', 'rejected') for f in relevant)
            pending = len(relevant)-accepted_count-rejected
            if rejected:
                warnings.append(f'{session["name"]}: {rejected} {device} files failed or were rejected by live preview. They remain listed; review decode and registration separately before research use.')
            if pending:
                warnings.append(f'{session["name"]}: {pending} {device} files have pending or unknown preview status; research quality is unverified.')
            if not relevant:
                continue
            seconds = study.get('phone_capture_seconds' if device == 'iphone' else 'canon_capture_seconds')
            grid = study.get('comparison_grid_id')
            sessions.append({'id': session['id'], 'name': session['name'], 'frame_count': len(relevant),
                             'preview_accepted_files': accepted_count, 'preview_rejected_files': rejected,
                             'preview_pending_files': pending,
                             'capture_seconds': seconds, 'comparison_grid_id': grid or None,
                             'reference_set_id': study.get('reference_set_id') or None})
            by_role[arm_id].update(f['sha256'] for f in relevant if f.get('sha256'))
            if seconds is None:
                blockers.append(f'{label} / {session["name"]}: measured acquisition duration is missing.')
            if not grid:
                blockers.append(f'{label} / {session["name"]}: common crop/angular sampling ID is missing.')
            if role == 'evaluation_reference' and not study.get('reference_set_id'):
                blockers.append(f'{session["name"]}: label the independent reference capture set.')
            if device == 'iphone' and role == 'custom_burst' and len(relevant) < 3:
                warnings.append(f'{session["name"]}: fewer than three listed phone frames; the robust noise comparison is unavailable.')
        arm = {'id': arm_id, 'label': label, 'role': role, 'available': bool(sessions),
               'sessions': sessions, 'frame_count': sum(s['frame_count'] for s in sessions)}
        arms.append(arm)
        if not sessions:
            blockers.append(f'No files listed for {label}.')
    # Training leakage can cross capture groups: inspect the whole local
    # inventory, not only this group's evaluation sessions.
    training_hashes = {f['sha256'] for d in documents if d['session'].get('study', {}).get('canon_role') == 'training_target'
                       for f in d.get('frames', []) if f.get('device') == 'canon' and f.get('sha256')}
    overlap = by_role['deep_reference'] & (by_role['canon_c1'] | by_role['canon_c2'] | training_hashes)
    if overlap:
        blockers.append('Deep-reference files overlap C1/C2 or training targets by SHA-256. Use independent captures.')
    grid_ids = {s['comparison_grid_id'] for a in arms for s in a['sessions'] if s['comparison_grid_id']}
    if len(grid_ids) > 1:
        blockers.append('Comparison grid IDs differ; do not combine unmatched sky regions or angular sampling.')
    phone_times = {s['capture_seconds'] for a in arms if a['id'] == 'phone_custom' for s in a['sessions'] if s['capture_seconds'] is not None}
    canon_times = {s['capture_seconds'] for a in arms if a['id'] == 'canon_c2' for s in a['sessions'] if s['capture_seconds'] is not None}
    if phone_times and canon_times and not phone_times.intersection(canon_times):
        blockers.append('No declared phone and C2 acquisition budgets match exactly. Do not claim equal-time parity.')
    warnings.extend([
        'File counts are not independent exposure counts: RAW+JPEG pairs and system-fused ProRAW require inspection.',
        'Inventory counts manifest-listed non-excluded light files, not validated research inputs. Live-preview acceptance and rejection do not establish research usability.',
        'Budgets and grid IDs are operator declarations, not verified timing, calibration or registration.',
        'No hash overlap does not prove independence; renamed/processed derivatives can evade this check.',
        'Native Night mode uses different internal frames; its displayed duration is not automatically a matched capture budget.',
        'Independent source labels, reference completeness, frozen validation thresholds and one-to-one matching are not yet configured.',
        'Readiness is a data inventory. It never establishes recall, false-source density or camera parity.'])
    return {'status': 'not_scored', 'session_id': active_session_id, 'group_id': group,
            'readiness': 'incomplete' if blockers else 'prepared_unvalidated',
            'arms': arms, 'blockers': list(dict.fromkeys(blockers)), 'warnings': list(dict.fromkeys(warnings)),
            'reference_overlap_sha256': sorted(overlap), 'parity': None, 'protocol': research_protocol()}
