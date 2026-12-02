#!/usr/bin/env python3
"""End-to-end self-test for the Wedge proof entry via Flask test client."""
import io
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, '/workspace')

from bondcanvas.web import create_app
from bondcanvas import wedgeproof as wp

PACK = Path('/workspace/data/stereo-paper-inputs')
failures = []


def check(name, cond, detail=''):
    print(('PASS' if cond else 'FAIL'), name, detail)
    if not cond:
        failures.append(name)


def main():
    tmp = Path(tempfile.mkdtemp(prefix='wp-selftest-'))
    try:
        app = create_app(data_root=str(tmp))
        client = app.test_client()

        r = client.get('/health')
        check('health', r.status_code == 200 and r.get_json()['status'] == 'ok')

        r = client.get('/')
        html = r.get_data(as_text=True)
        check('index has wedge panel entry', 'wedgeProofPanel' in html and 'wedge.js' in html)

        r = client.get('/assets/wedge.js')
        check('wedge.js served', r.status_code == 200 and 'Wedge proof' in r.get_data(as_text=True))
        r = client.get('/assets/wedge.css')
        check('wedge.css served', r.status_code == 200 and 'wp-panel' in r.get_data(as_text=True))

        # open practice pack
        r = client.post('/api/wedge-proof/open-pack', json={'source': 'practice'})
        data = r.get_json()
        check('open-pack 200', r.status_code == 200, str(r.status_code))
        pack_id = data['pack']['pack_id']
        check('pack identity', data['pack']['identity'] == {'a1': 'S', 'a3': 'R'})
        check('planner bonds a3', any(b['bond_id'] == 'b3' for b in data['centers']['a3']))

        # candidates + recommendation
        r = client.post('/api/wedge-proof/candidates', json={'pack_id': pack_id})
        cdata = r.get_json()
        rec_key = cdata['recommended_id']
        check('recommended key', rec_key == 'a1:b2:wedge|a3:b3:wedge', rec_key)
        rec = next(c for c in cdata['candidates'] if c['assignment_key'] == rec_key)
        check('recommended usable', rec['usable'] and rec['identity_pass'])
        check('recommended half pass 4.0', rec['half_pass'] and rec['half_narrowest_px'] == 4.0,
              str(rec['half_narrowest_px']))
        old_both = next(c for c in cdata['candidates'] if c['assignment_key'] == 'a1:b2:wedge|a3:b4:wedge')
        check('keep-both-old fails half', old_both['half_pass'] is False and old_both['half_narrowest_px'] == 2.236)
        check('keep-both-old keeps 2', old_both['retention_count'] == 2)

        assignments = rec['assignment']
        r = client.post('/api/wedge-proof/evaluate', json={'pack_id': pack_id, 'assignments': assignments})
        ev = r.get_json()['report']
        check('evaluate combo S,R', ev['stereo_readback_combo'] == ['S', 'R'])
        check('evaluate usable', ev['decision']['usable'])
        check('evaluate retention 1', ev['historical']['retention_count'] == 1)

        r = client.get('/api/wedge-proof/sheet', query_string={
            'pack_id': pack_id, 'assignment': json.dumps(assignments), 'scale': '1'})
        check('full sheet PNG', r.status_code == 200 and r.data[:8] == b'\x89PNG\r\n\x1a\n', f'{r.status_code}')
        r = client.get('/api/wedge-proof/sheet', query_string={
            'pack_id': pack_id, 'assignment': json.dumps(assignments), 'scale': '0.5'})
        check('half sheet PNG', r.status_code == 200 and r.data[:8] == b'\x89PNG\r\n\x1a\n')

        # save master + standard finding + reproduce
        r = client.post('/api/wedge-proof/save-master',
                        json={'pack_id': pack_id, 'assignments': assignments, 'tradeoff': cdata['tradeoff']})
        check('save-master 201', r.status_code == 201, r.get_data(as_text=True)[:300])
        saved = r.get_json()
        fid = saved['finding_id']
        mid = saved['master']['id']
        r = client.get(f'/api/results/{fid}')
        check('finding reopen', r.status_code == 200 and r.get_json()['result']['operation'] == 'wedge-proof')
        r = client.post(f'/api/results/{fid}/reproduce', json={})
        rep = r.get_json()
        check('finding reproduces', rep['reproduced'] is True, str(rep))
        r = client.get(f'/api/wedge-proof/masters/{mid}')
        check('ledger master reopen', r.status_code == 200 and r.get_json()['master']['stereo_readback_combo'] == ['S', 'R'])

        # returns analysis + registration
        expected = {
            'return-21': ('same_substance', ['S', 'R']),
            'return-34': ('separate_other_stereo', ['S', 'S']),
            'return-47': ('separate_other_stereo', ['R', 'S']),
            'return-57': ('same_substance', ['S', 'R']),
        }
        saved_return_ids = {}
        for cap, (reg, combo) in expected.items():
            r = client.post('/api/wedge-proof/returns/analyze',
                            json={'pack_id': pack_id, 'capture': cap, 'master_id': mid})
            d = r.get_json()
            check(f'{cap} combo', d['return_read']['read_combo'] == combo, str(d['return_read']['read_combo']))
            check(f'{cap} registration', d['comparison']['registration'] == reg, d['comparison']['label'])
            r = client.post('/api/wedge-proof/returns/save',
                            json={'pack_id': pack_id, 'capture': cap, 'master_id': mid})
            check(f'{cap} save', r.status_code == 201, str(r.status_code))
            saved_return_ids[cap] = r.get_json()['return_record']['id']
            r = client.post('/api/wedge-proof/returns/cue-sheet',
                            json={'pack_id': pack_id, 'capture': cap})
            check(f'{cap} cue sheet', r.status_code == 200 and r.data[:8] == b'\x89PNG\r\n\x1a\n')

        r = client.get('/api/wedge-proof/records')
        led = r.get_json()['ledger']
        check('ledger index counts', len(led['masters']) == 1 and len(led['returns']) == 4,
              f"masters={len(led['masters'])} returns={len(led['returns'])}")

        # recompute return-21 with an operator re-selection: a3 -> hashed on b3
        rid = saved_return_ids['return-21']
        overrides = {'a1': {'edge': ['a1', 'a3'], 'narrow_at': 'a1'},
                     'a3': {'edge': ['a3', 'a4'], 'narrow_at': 'a3', 'style': 'hashed'}}
        r = client.post(f'/api/wedge-proof/returns/{rid}/recompute', json={'overrides': overrides})
        d = r.get_json()
        check('recompute status', r.status_code == 200, r.get_data(as_text=True)[:200])
        check('recompute flips a3', d['comparison']['registration'] == 'separate_other_stereo'
              and d['return_record']['read_combo'] == ['S', 'S'], str(d['return_record']['read_combo']))
        check('recompute history appended', len(d['return_record']['recompute_history']) == 1)

        # candidate-pending branch with an under-determined read
        pack = wp.open_pack_directory(PACK)
        fake = {'read_combo': [None, 'R'], 'all_centers_read': False,
                'centers': {c: {'evidence_tier': 'insufficient',
                                'photo_reading': {'glyph_state': 'indeterminate', 'geometry_corroborates': False},
                                'support_reading': {'mask_status': 'blank_overlay_missed'},
                                'mask_missed_points': [1]} for c in ['a1', 'a3']}}
        comp = wp.compare_return_to_master(fake, ['S', 'R'], pack.identity)
        check('candidate pending branch', comp['registration'] == 'candidate_pending'
              and comp['registered_as_same_substance'] is False, comp['label'])

        # ZIP pack opening (generic same-format reuse)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
            for p in PACK.iterdir():
                if p.is_file():
                    zf.write(p, arcname='pack/' + p.name)
        r = client.post('/api/wedge-proof/open-pack',
                        data={'pack': (io.BytesIO(buf.getvalue()), 'practice-pack.zip')},
                        content_type='multipart/form-data')
        check('zip open-pack', r.status_code == 200 and r.get_json()['pack']['plate_capture'] == 'plate-11',
              r.get_data(as_text=True)[:200])

        # sheet-file download of a saved ledger sheet
        rec = client.get(f'/api/wedge-proof/returns/{saved_return_ids["return-57"]}').get_json()['return_record']
        r = client.get('/api/wedge-proof/sheet-file', query_string={'path': rec['cue_sheet']})
        check('sheet-file served', r.status_code == 200 and r.data[:8] == b'\x89PNG\r\n\x1a\n')

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print('\n%d failure(s)' % len(failures))
    if failures:
        print('FAILED:', failures)
        sys.exit(1)
    print('ALL WEDGE-PROOF WEB SELF-TESTS PASSED')


if __name__ == '__main__':
    main()
