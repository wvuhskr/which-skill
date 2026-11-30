import subprocess
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parents[1] / 'builder' / 'push_guard.sh'


def git(cwd, *args):
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid'] + list(args),
                          cwd=str(cwd), capture_output=True, text=True, check=True).stdout.strip()


class PushGuard(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        t = Path(self._tmp.name)
        self.origin, self.a, self.b = t / 'origin.git', t / 'a', t / 'b'
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', str(self.origin)], check=True)
        subprocess.run(['git', 'clone', '-q', str(self.origin), str(self.a)], check=True, capture_output=True)
        git(self.a, 'checkout', '-q', '-b', 'main')
        git(self.a, 'commit', '-q', '--allow-empty', '-m', 'init')
        git(self.a, 'push', '-q', 'origin', 'main')
        subprocess.run(['git', 'clone', '-q', str(self.origin), str(self.b)], check=True, capture_output=True)

    def tearDown(self):
        self._tmp.cleanup()

    def guard(self, cwd, expected):
        return subprocess.run(['bash', str(GUARD), expected, 'main'], cwd=str(cwd), capture_output=True, text=True)

    def test_both_saves_succeed(self):
        base = git(self.a, 'rev-parse', 'HEAD')
        git(self.a, 'commit', '-q', '--allow-empty', '-m', 'ledger')
        self.assertEqual(self.guard(self.a, base).returncode, 0)
        progress = git(self.a, 'rev-parse', 'HEAD')
        git(self.a, 'commit', '-q', '--allow-empty', '-m', 'catalog')
        self.assertEqual(self.guard(self.a, progress).returncode, 0)
        self.assertEqual(git(self.a, 'ls-remote', 'origin', 'refs/heads/main').split()[0], git(self.a, 'rev-parse', 'HEAD'))

    def test_unrelated_commit_between_saves_blocks_publish_keeps_progress(self):
        base = git(self.a, 'rev-parse', 'HEAD')
        git(self.a, 'commit', '-q', '--allow-empty', '-m', 'ledger')
        self.assertEqual(self.guard(self.a, base).returncode, 0)
        progress = git(self.a, 'rev-parse', 'HEAD')
        git(self.b, 'pull', '-q', 'origin', 'main')
        git(self.b, 'commit', '-q', '--allow-empty', '-m', 'someone else')
        git(self.b, 'push', '-q', 'origin', 'main')
        git(self.a, 'commit', '-q', '--allow-empty', '-m', 'catalog')
        r = self.guard(self.a, progress)
        self.assertEqual(r.returncode, 1)
        self.assertIn('not pushing', r.stderr)
        git(self.b, 'fetch', '-q')
        self.assertEqual(git(self.b, 'log', '--format=%s', 'origin/main').splitlines(), ['someone else', 'ledger', 'init'])

    def test_remote_moved_before_first_save_blocks(self):
        base = git(self.a, 'rev-parse', 'HEAD')
        git(self.b, 'commit', '-q', '--allow-empty', '-m', 'someone else')
        git(self.b, 'push', '-q', 'origin', 'main')
        git(self.a, 'commit', '-q', '--allow-empty', '-m', 'ledger')
        self.assertEqual(self.guard(self.a, base).returncode, 1)


if __name__ == '__main__':
    unittest.main()
