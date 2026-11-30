import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills' / 'which-skill' / 'scripts'))
import inventory as inv


def skill(root, name, desc='Does things.', fm_name=None):
    d = Path(root) / name
    d.mkdir(parents=True, exist_ok=True)
    (d / 'SKILL.md').write_text('---\nname: %s\ndescription: %s\n---\nbody\n' % (fm_name or name, desc))
    return d / 'SKILL.md'


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.home = self.tmp / 'home'
        self.proj = self.tmp / 'proj'
        (self.proj / '.git').mkdir(parents=True)
        self.home.mkdir()
        self.env = {'WHICH_SKILL_ETC_CODEX': str(self.tmp / 'etc-codex')}
        self.warnings = []

    def tearDown(self):
        self._tmp.cleanup()

    def claude(self):
        return inv.finalize(inv.claude_regs(self.home, self.proj, self.env, self.warnings), 'claude')


class ClaudeInventory(Base):
    def test_personal_skill_is_listed_and_eligible(self):
        md = skill(self.home / '.claude' / 'skills', 'alpha', 'Finds alpha things.')
        regs = self.claude()
        self.assertEqual(len(regs), 1)
        r = regs[0]
        self.assertEqual((r['name'], r['source'], r['tool'], r['invocation']), ('alpha', 'personal', 'claude', '/alpha'))
        self.assertEqual(r['description'], 'Finds alpha things.')
        self.assertEqual(r['path'], str(md))
        self.assertTrue(r['eligible'])

    def test_project_skill_shadowed_by_personal(self):
        personal = skill(self.home / '.claude' / 'skills', 'alpha')
        skill(self.proj / '.claude' / 'skills', 'alpha')
        regs = {r['source']: r for r in self.claude()}
        self.assertIsNone(regs['personal']['shadowed_by'])
        self.assertEqual(regs['project']['shadowed_by'], str(personal))
        self.assertFalse(regs['project']['eligible'])

    def test_project_chain_stops_at_git_root(self):
        sub = self.proj / 'a' / 'b'
        sub.mkdir(parents=True)
        skill(self.tmp / '.claude' / 'skills', 'outside')
        skill(self.proj / '.claude' / 'skills', 'inside')
        self.assertEqual(inv.project_chain(sub), [sub, self.proj / 'a', self.proj])
        names = [r['name'] for r in inv.claude_regs(self.home, sub, self.env, self.warnings)]
        self.assertEqual(names, ['inside'])

    def test_no_git_root_uses_only_project_dir(self):
        lone = self.tmp / 'lone' / 'deep'
        lone.mkdir(parents=True)
        self.assertEqual(inv.project_chain(lone), [lone])

    def test_synced_and_command_sources(self):
        skill(self.home / '.claude' / 'skills' / 'synced', 'from-web')
        cmds = self.home / '.claude' / 'commands'
        cmds.mkdir(parents=True)
        (cmds / 'deploy.md').write_text('Deploy the thing.\n')
        regs = {r['name']: r for r in self.claude()}
        self.assertEqual(regs['from-web']['source'], 'synced')
        self.assertEqual(regs['deploy']['source'], 'command')
        self.assertEqual(self.warnings, [])

    def test_broken_frontmatter_warns_but_lists_by_folder_name(self):
        d = self.home / '.claude' / 'skills' / 'broken'
        d.mkdir(parents=True)
        (d / 'SKILL.md').write_text('no header here\n')
        regs = self.claude()
        self.assertEqual(regs[0]['name'], 'broken')
        self.assertEqual(len(self.warnings), 1)

    def _plugin(self, pid, enabled=None, orphaned=False):
        name, market = pid.split('@')
        ip = self.home / '.claude' / 'plugins' / 'cache' / market / name / '1.0.0'
        skill(ip / 'skills', 'helper')
        if orphaned:
            (ip / '.orphaned_at').write_text('x')
        reg = self.home / '.claude' / 'plugins' / 'installed_plugins.json'
        data = json.loads(reg.read_text()) if reg.exists() else {'version': 2, 'plugins': {}}
        data['plugins'][pid] = [{'scope': 'user', 'installPath': str(ip), 'version': '1.0.0'}]
        reg.write_text(json.dumps(data))
        if enabled is not None:
            st = self.home / '.claude' / 'settings.json'
            cur = json.loads(st.read_text()) if st.exists() else {'enabledPlugins': {}}
            cur['enabledPlugins'][pid] = enabled
            st.write_text(json.dumps(cur))

    def test_plugin_states(self):
        self._plugin('on@m', enabled=True)
        self._plugin('off@m', enabled=False)
        self._plugin('mystery@m')
        self._plugin('gone@m', enabled=True, orphaned=True)
        regs = {r['name']: r for r in self.claude()}
        self.assertEqual(sorted(regs), ['mystery:helper', 'off:helper', 'on:helper'])
        self.assertEqual(regs['on:helper']['invocation'], '/on:helper')
        self.assertEqual([regs[n]['enabled'] for n in ('on:helper', 'off:helper', 'mystery:helper')], [True, False, 'unknown'])
        self.assertEqual([regs[n]['eligible'] for n in ('on:helper', 'off:helper', 'mystery:helper')], [True, False, False])

    def test_project_settings_override_user_settings(self):
        self._plugin('on@m', enabled=True)
        (self.proj / '.claude').mkdir()
        (self.proj / '.claude' / 'settings.local.json').write_text(json.dumps({'enabledPlugins': {'on@m': False}}))
        self.assertFalse(self.claude()[0]['enabled'])

    def test_duplicate_realpath_listed_once(self):
        real = skill(self.tmp / 'store', 'alpha').parent
        (self.home / '.claude' / 'skills').mkdir(parents=True)
        os.symlink(real, self.home / '.claude' / 'skills' / 'alpha')
        os.symlink(real, self.home / '.claude' / 'skills' / 'alpha-again')
        self.assertEqual(len(self.claude()), 1)


if __name__ == '__main__':
    unittest.main()
