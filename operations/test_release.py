import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import release as r


class Releases(unittest.TestCase):
    def setUp(self):
        self.old = r.pins((r.ROOT / 'images.json').read_text())
        self.new = 'ghcr.io/brporter/todini@sha256:' + 'a' * 64

    def test_exact_allowlist(self):
        for image in ['ghcr.io/brporter/todini:latest', self.new + ';', self.new.upper(),
                      self.new.replace('todini', 'ragbrai'), None]:
            with self.assertRaises(ValueError):
                r.pins(json.dumps({**self.old, 'todini.app': image}))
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
            live = Path(d)/'todini/docker-compose.yml'
            live.parent.mkdir()
            before = r.render('todini', self.old)
            live.write_text('drift')
            with self.assertRaises(RuntimeError):
                r.change('todini.app', self.old, self.new)
            run.assert_not_called()
            live.write_text(before)
            start.side_effect = [RuntimeError('probe failed'), None]
            with self.assertRaises(RuntimeError):
                r.change('todini.app', self.old, self.new)
            self.assertEqual(live.read_text(), before)
            start.assert_called_with('todini', 'app', self.old['todini.app'])
            start.side_effect = None
            r.change('todini.app', self.old, self.new)
            self.assertIn(self.new, live.read_text())
            start.assert_called_with('todini', 'app', self.new)

    def test_unchanged_and_failure_latch(self):
        with tempfile.TemporaryDirectory() as d, patch.object(r, 'STATE', Path(d)), \
                patch.object(r, 'candidate', return_value=('sha', self.old)) as candidate, \
                patch.object(r, 'change', side_effect=RuntimeError) as change:
            r.reconcile()
            change.assert_not_called()
            candidate.return_value = ('next', {**self.old, 'todini.app': self.new})
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    r.reconcile()
            self.assertEqual(change.call_count, 1)

    def test_manifest_history_and_drift(self):
        # Use a real Git merge so a workflow or docs change on top cannot mask a release.
        import subprocess
        from io import BytesIO
        import shutil
        with tempfile.TemporaryDirectory() as d:
            state = Path(d)
            checkout = state / 'source'
            checkout.mkdir()
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=checkout, text=True).strip()
            git('init', '-q', '-b', 'main')
            git('config', 'user.name', 'Test')
            git('config', 'user.email', 'test@example.org')
            git('commit', '-q', '--allow-empty', '-m', 'initial')
            git('switch', '-q', '-c', 'promotion')
            for name in ('images.json', 'inventory.json', 'Caddyfile'):
                shutil.copy(r.ROOT / name, checkout)
            git('add', '.')
            git('commit', '-qm', 'release')
            git('switch', '-q', 'main')
            git('merge', '-q', '--no-ff', '-m', 'merge release', 'promotion')
            sha = git('rev-parse', 'HEAD')
            git('commit', '-q', '--allow-empty', '-m', 'unrelated')
            api = [dict(merged_at='today', merge_commit_sha=sha,
                        base=dict(ref='main', repo=dict(full_name=r.REPO)))]
            real = r.run
            def local(*args, **kwargs):
                return real(*(str(checkout) if arg.startswith('https://') else arg for arg in args),
                            cwd=state, **kwargs)
            with patch.object(r, 'STATE', state), patch.object(r, 'run', local), \
                    patch.object(r, 'urlopen', return_value=BytesIO(json.dumps(api).encode())):
                self.assertEqual(r.candidate(), (sha, self.old))
                (state/'applied').write_text(sha)
                self.assertIsNone(r.candidate())
                with patch.object(r, 'ROOT', state), self.assertRaisesRegex(RuntimeError, 'infrastructure'):
                    r.candidate()
