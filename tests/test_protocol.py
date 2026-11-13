from copy import deepcopy

from starfield.protocol import benchmark_report, research_protocol, ARMS


def documents():
    result = []
    for index, (arm_id, _, device, field, role) in enumerate(ARMS):
        result.append({'session': {'id': str(index), 'name': arm_id, 'study': {
            'group_id': 'orion-night1', 'split': 'test', field: role,
            'phone_capture_seconds': 30., 'canon_capture_seconds': 30.,
            'comparison_grid_id': 'shared-grid-1', 'reference_set_id': 'deep-capture-a' if arm_id == 'deep_reference' else ''}},
            'frames': [{'device': device, 'status': 'stacked', 'frame_type': 'light', 'sha256': f'hash-{index}'}]})
    return result


def test_complete_inventory_is_never_a_scientific_parity_pass():
    report = benchmark_report(documents(), '0')
    assert report['readiness'] == 'prepared_unvalidated'
    assert report['status'] == 'not_scored' and report['parity'] is None
    assert all(a['available'] for a in report['arms'])
    assert any('source labels' in w for w in report['warnings'])
    assert any('fewer than three' in w for w in report['warnings'])
    assert all(p['status'] != 'available' for p in research_protocol()['pipelines'])


def test_references_cannot_silently_reuse_benchmark_or_training_content():
    data = documents()
    data[-1]['frames'][0]['sha256'] = data[2]['frames'][0]['sha256']
    report = benchmark_report(data, '0')
    assert report['readiness'] == 'incomplete'
    assert report['reference_overlap_sha256'] == ['hash-2']
    data[-1]['frames'][0]['sha256'] = 'training-hash'
    training = deepcopy(data[-1])
    training['session']['id'] = 'training'
    training['session']['study']['canon_role'] = 'training_target'
    training['session']['study']['group_id'] = 'separate-training-night'
    training['session']['study']['split'] = 'train'
    report = benchmark_report(data+[training], '0')
    assert report['reference_overlap_sha256'] == ['training-hash']


def test_group_filter_failed_frames_and_missing_fields_are_explicit():
    data = documents()
    data[1]['session']['study']['group_id'] = 'different-night'
    data[2]['frames'][0]['status'] = 'error'
    data[3]['session']['study']['canon_capture_seconds'] = 60.
    data[0]['session']['study']['comparison_grid_id'] = ''
    report = benchmark_report(data, '0')
    assert report['readiness'] == 'incomplete'
    assert not report['arms'][1]['available'] and report['arms'][2]['available']
    assert report['arms'][2]['sessions'][0]['preview_rejected_files'] == 1
    assert report['arms'][2]['frame_count'] == 1
    assert any('budgets match' in b for b in report['blockers'])
    assert any('sampling ID' in b for b in report['blockers'])
    assert any('failed' in w for w in report['warnings'])
    assert benchmark_report([], 'missing')['group_id'] is None


def test_mixed_splits_and_unmatched_grids_are_not_comparable():
    data = documents()
    data[-1]['session']['study']['split'] = 'train'
    data[-1]['session']['study']['comparison_grid_id'] = 'other-grid'
    report = benchmark_report(data, '0')
    assert any('multiple dataset splits' in b for b in report['blockers'])
    assert any('grid IDs differ' in b for b in report['blockers'])
