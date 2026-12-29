"""Synthetic staged-load evidence stays separate from live G2 acceptance."""

import json
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

import test_wine_no_steam as spawn_fixture
from wine_no_steam import verify
from staged_battle import NATIVE_SOURCE, NO_STEAM_DLLS, digest


class StagedLoadTest(unittest.TestCase):
    save = spawn_fixture.SpawnReviewTest.save
    write_engine = spawn_fixture.SpawnReviewTest.write_engine

    def setUp(self):
        spawn_fixture.SpawnReviewTest.setUp(self)
        self.run_id = str(uuid.uuid4())
        self.manifest['run_id'] = self.run_id
        self.manifest['capture_kind'] = 'synthetic'
        self.manifest['runtime_identity'] = {
            'proton_sha256': 'd' * 64, 'runtime_sha256': 'e' * 64,
            'dlls': {name: 'f' * 64 for name in NO_STEAM_DLLS},
            'no_steam': True,
        }
        self.manifest['staged_export'] = {
            'export': {'project_sha256': 'c' * 64, 'run_id': str(uuid.uuid4()),
                       'revision': 7, 'staged_sha256': 'a' * 64,
                       'source_sha256': NATIVE_SOURCE,
                       'artifact': 'scn_multi_scene_1.sco',
                       'gates': {'G1': 'PASS'},
                       'validation': {'warnings': ['ai_mesh_stale']}},
            'mounted_sha256': 'a' * 64, 'read_only': True, 'interfaces': ['lo'],
            'checked_before_launch': True,
        }
        self.plan[4]['load_candidate'] = True
        self.events[4]['step']['load_candidate'] = True
        self.manifest['actions'] = self.plan
        (self.out / 'load_views.json').write_text(json.dumps({
            'run_id': self.run_id,
            'views': [{'shot': 'shot_1.png', 'sha256': digest(self.out / 'shot_1.png'),
                       'elapsed': 4.5}],
        }))

    def replay(self):
        self.save()
        return verify(self.directory, 'wse2')['staged_load']

    def test_complete_load_record(self):
        result = self.replay()
        self.assertEqual(result['status'], 'READY FOR REVIEW')
        self.assertEqual(result['export'], self.manifest['staged_export']['export'])
        self.assertEqual(result['map'], 'multi_scene_1')
        self.assertEqual(result['mode'], 'multiplayer_bt')
        self.assertEqual(result['views'][0]['shot'], 'shot_1.png')
        self.assertEqual(result['g2'], 'NOT VERIFIED')

    def test_wrong_mount(self):
        self.manifest['staged_export']['mounted_sha256'] = 'f' * 64
        with self.assertRaises(ValueError):
            self.replay()

    def test_export_requires_g1_pass(self):
        report = self.manifest['staged_export']['export']
        for gates in ({}, {'G1': 'NOT VERIFIED'}, {'G1': 'FAIL'}):
            with self.subTest(gates=gates):
                report['gates'] = gates
                with self.assertRaises(ValueError):
                    self.replay()

    def test_event_times_cannot_go_backwards(self):
        self.events[3]['elapsed'] = 5.0
        with self.assertRaises(ValueError):
            self.replay()

    def test_other_run_view(self):
        path = self.out / 'load_views.json'
        data = json.loads(path.read_text())
        data['run_id'] = str(uuid.uuid4())
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.replay()

    def test_wrong_map_or_mode(self):
        for line in ('Starting map multi_scene_2 in mode multiplayer_bt',
                     'Starting map multi_scene_1 in mode multiplayer_duel'):
            with self.subTest(line=line):
                self.write_engine(line)
                self.assertEqual(self.replay()['status'], 'INCOMPLETE')

    def test_menu_only(self):
        self.plan[4].pop('load_candidate')
        self.events[4]['step'].pop('load_candidate')
        self.assertEqual(self.replay()['status'], 'INCOMPLETE')

    def test_missing_runtime(self):
        del self.manifest['runtime_identity']
        with self.assertRaises(ValueError):
            self.replay()

    def test_missing_no_steam_dll(self):
        for name in NO_STEAM_DLLS:
            with self.subTest(name=name):
                dlls = dict(self.manifest['runtime_identity']['dlls'])
                del dlls[name]
                self.manifest['runtime_identity']['dlls'] = dlls
                with self.assertRaises(ValueError):
                    self.replay()
                self.manifest['runtime_identity']['dlls'][name] = 'f' * 64

    def test_capture_kind_is_required(self):
        for kind in (None, '', 'unknown'):
            with self.subTest(kind=kind):
                self.manifest['capture_kind'] = kind
                with self.assertRaises(ValueError):
                    self.replay()

    def test_live_record_still_needs_visual_review(self):
        self.manifest['capture_kind'] = 'live'
        result = self.replay()
        self.assertEqual(result['status'], 'READY FOR REVIEW')
        self.assertEqual(result['capture_kind'], 'live')
        self.assertEqual(result['g2'], 'NOT VERIFIED')

    def test_missing_view(self):
        (self.out / 'load_views.json').unlink()
        self.assertEqual(self.replay()['status'], 'INCOMPLETE')

    def test_identical_post_start_shot_keeps_candidate(self):
        (self.out / 'shot_faction.png').write_bytes((self.out / 'shot_1.png').read_bytes())
        self.assertEqual(self.replay()['status'], 'READY FOR REVIEW')

    def test_pre_start_shot_excludes_candidate(self):
        (self.out / 'shot_menu.png').write_bytes((self.out / 'shot_1.png').read_bytes())
        self.assertEqual(self.replay()['status'], 'INCOMPLETE')

    def test_cli_rejects_changed_view_without_output(self):
        self.save()
        command = [sys.executable, '-B',
                   str(Path(__file__).with_name('wine_no_steam.py')),
                   str(self.directory), 'wse2']
        valid = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(json.loads(valid.stdout)['staged_load']['status'], 'READY FOR REVIEW')
        (self.out / 'shot_1.png').write_bytes(b'changed view')
        invalid = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertEqual(invalid.stdout, '')


if __name__ == '__main__':
    unittest.main()
