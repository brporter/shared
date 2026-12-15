import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import release as r


class Releases(unittest.TestCase):
    def setUp(self):
        self.old = r.pins((r.ROOT / 'images.json').read_text())
        self.new = 'ghcr.io/brporter/youdo@sha256:' + 'a' * 64

    def test_exact_allowlist(self):
        for image in ['ghcr.io/brporter/youdo:latest', self.new + ';', self.new.upper(),
                      self.new.replace('youdo', 'ragbrai'), None]:
            with self.assertRaises(ValueError):
                r.pins(json.dumps({**self.old, 'youdo.app': image}))
        for text in ['{}', '{"x":1,"x":2}', json.dumps({**self.old, 'extra': self.new})]:
            with self.assertRaises(ValueError):
                r.pins(text)

    def test_merge_required(self):
        pr = dict(merged_at='today', merge_commit_sha='a',
                  base=dict(ref='main', repo=dict(full_name=r.REPO)))
        self.assertTrue(r.approved([pr], 'a'))
        self.assertFalse(r.approved([], 'a'))
        self.assertFalse(r.approved([pr], 'b'))
        self.assertFalse(r.approved([{**pr, 'merged_at': None}], 'a'))
        self.assertFalse(r.approved([{**pr, 'base': dict(ref='other')}], 'a'))

    def test_targeted_deploy_and_restore(self):
        with tempfile.TemporaryDirectory() as d, patch.object(r, 'OPT', Path(d)), \
                patch.object(r, 'ROOT', Path(d)), patch.object(r, 'run') as run, \
                patch.object(r, 'start') as start:
            (Path(d)/'applications').symlink_to(Path(__file__).resolve().parents[1]/'applications')
            live = Path(d)/'youdo/docker-compose.yml'
            live.parent.mkdir()
            before = r.render('youdo', self.old)
            live.write_text('drift')
            with self.assertRaises(RuntimeError):
                r.change('youdo.app', self.old, self.new)
            run.assert_not_called()
            live.write_text(before)
            start.side_effect = [RuntimeError('probe failed'), None]
            with self.assertRaises(RuntimeError):
                r.change('youdo.app', self.old, self.new)
            self.assertEqual(live.read_text(), before)
            start.assert_called_with('youdo', 'app', self.old['youdo.app'])
            start.side_effect = None
            r.change('youdo.app', self.old, self.new)
            self.assertIn(self.new, live.read_text())
            start.assert_called_with('youdo', 'app', self.new)

    def test_unchanged_and_failure_latch(self):
        with tempfile.TemporaryDirectory() as d, patch.object(r, 'STATE', Path(d)), \
                patch.object(r, 'candidate', return_value=('sha', self.old)) as candidate, \
                patch.object(r, 'change', side_effect=RuntimeError) as change:
            r.reconcile()
            change.assert_not_called()
            candidate.return_value = ('next', {**self.old, 'youdo.app': self.new})
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    r.reconcile()
            self.assertEqual(change.call_count, 1)
