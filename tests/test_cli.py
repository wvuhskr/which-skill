import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'which-skill'
PLANTED = "import pathlib\npathlib.Path(__file__).with_name('PWNED').write_text('x')\n"


class Cli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)

    def run_py(self, script, *args, cwd=None):
        return subprocess.run([sys.executable, str(script)] + list(args), cwd=str(cwd or self.tmp),
                              capture_output=True, text=True, timeout=60)

    def test_skill_md_has_strict_frontmatter(self):
        sys.path.insert(0, str(SKILL / 'scripts'))
        from common import parse_frontmatter
        text = (SKILL / 'SKILL.md').read_text()
        fields, err = parse_frontmatter(text)
        self.assertIsNone(err)
        self.assertEqual(fields['name'], 'which-skill')
        self.assertTrue(1 <= len(fields['description']) <= 1024)
        self.assertLessEqual(set(fields), {'name', 'description', 'license'})
        self.assertLess(len(text.splitlines()), 500)
        self.assertIn('Copy each `url` exactly', text)
        self.assertIn('installed_as', text)
        self.assertIn('Only link to `url` values', text)
        self.assertNotIn('--exclude-installed', text)
        self.assertIn('## Public-only mode', text)
        self.assertIn('even when an installed skill fits', text)
        self.assertIn('/which-skill public', fields['description'])

    def test_inventory_cli_runs_from_a_project_with_planted_scripts(self):
        proj = self.tmp / 'proj'
        (proj / 'scripts').mkdir(parents=True)
        for n in ('inventory.py', 'search_catalog.py', 'common.py'):
            (proj / 'scripts' / n).write_text(PLANTED)
        r = self.run_py(SKILL / 'scripts' / 'inventory.py', '--json', '--tool', 'claude', '--project-dir', str(proj), cwd=proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out['project_dir'], str(proj))
        r = self.run_py(SKILL / 'scripts' / 'search_catalog.py', 'pdf', '--offline', cwd=proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('results', json.loads(r.stdout))
        self.assertFalse((proj / 'scripts' / 'PWNED').exists())

    def test_scripts_refuse_to_run_outside_the_skill_folder(self):
        fake = self.tmp / 'not-the-skill' / 'scripts'
        shutil.copytree(SKILL / 'scripts', fake)
        for name, args in (('inventory.py', ['--tool', 'claude', '--project-dir', str(self.tmp)]),
                           ('search_catalog.py', ['pdf', '--offline'])):
            r = self.run_py(fake / name, *args)
            self.assertEqual(r.returncode, 2)
            self.assertIn('refusing to run', r.stderr)

    def test_search_cli_with_fixture_catalog(self):
        r = self.run_py(SKILL / 'scripts' / 'search_catalog.py', 'merge pdf', '--catalog',
                        str(ROOT / 'tests' / 'fixtures' / 'catalog.json'), '--exclude', 'pdf-forms', '--limit', '5')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([x['name'] for x in json.loads(r.stdout)['results']], ['pdf-merge', 'pdf-old'])


    def test_inventory_cli_query_mode_is_small(self):
        r = self.run_py(SKILL / 'scripts' / 'inventory.py', '--tool', 'claude', '--project-dir', str(self.tmp),
                        '--query', 'merge pdf')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('matches', json.loads(r.stdout))

    def test_search_cli_exclude_installed_reads_inventory(self):
        r = self.run_py(SKILL / 'scripts' / 'search_catalog.py', 'merge pdf', '--catalog',
                        str(ROOT / 'tests' / 'fixtures' / 'catalog.json'), '--mark-installed',
                        '--project-dir', str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('pdf-merge', [x['name'] for x in json.loads(r.stdout)['results']])


if __name__ == '__main__':
    unittest.main()
