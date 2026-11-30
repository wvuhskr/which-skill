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



class CodexInventory(Base):
    def codex(self):
        return inv.finalize(inv.codex_regs(self.home, self.proj, self.env, self.warnings), 'codex')

    def test_roots_and_invocation(self):
        skill(self.home / '.agents' / 'skills', 'one')
        skill(self.home / '.codex' / 'skills' / '.system', 'skill-creator')
        skill(self.proj / '.agents' / 'skills', 'two')
        skill(self.proj / '.codex' / 'skills' / 'nested' / 'deeper', 'three')
        skill(self.tmp / 'etc-codex', 'four')
        regs = {r['name']: r for r in self.codex()}
        self.assertEqual(sorted(regs), ['four', 'one', 'skill-creator', 'three', 'two'])
        self.assertEqual(regs['one']['invocation'], '$one')
        self.assertEqual(regs['skill-creator']['source'], 'system')
        self.assertEqual(regs['two']['source'], 'project')
        self.assertTrue(all(r['enabled'] is True for r in regs.values()))

    def test_codex_home_env_override(self):
        skill(self.tmp / 'ch' / 'skills', 'moved')
        self.env['CODEX_HOME'] = str(self.tmp / 'ch')
        self.assertEqual([r['name'] for r in self.codex()], ['moved'])

    def test_empty_description_is_dropped_with_warning(self):
        skill(self.home / '.agents' / 'skills', 'empty', desc='')
        self.assertEqual(self.codex(), [])
        self.assertEqual(len(self.warnings), 1)

    def test_same_name_two_places_is_ambiguous(self):
        skill(self.home / '.agents' / 'skills', 'dup')
        skill(self.home / '.codex' / 'skills', 'dup')
        regs = self.codex()
        self.assertEqual(len(regs), 2)
        self.assertTrue(all(r['ambiguous_name'] and not r['eligible'] for r in regs))

    def test_disabled_skill_by_path(self):
        md = skill(self.home / '.agents' / 'skills', 'quiet')
        skill(self.home / '.agents' / 'skills', 'loud')
        (self.home / '.codex').mkdir(exist_ok=True)
        (self.home / '.codex' / 'config.toml').write_text(
            'model = "x"\n\n[[skills.config]]\npath = "%s"\nenabled = false\n' % md.parent)
        regs = {r['name']: r for r in self.codex()}
        self.assertFalse(regs['quiet']['enabled'])
        self.assertTrue(regs['loud']['enabled'])

    def test_plugin_needs_explicit_enable(self):
        cache = self.home / '.codex' / 'plugins' / 'cache' / 'mkt'
        skill(cache / 'on' / '1.0.0' / 'skills', 'helper')
        skill(cache / 'on' / '0.9.0' / 'skills', 'old-helper')
        skill(cache / 'off' / '1.0.0' / 'skills', 'helper')
        (self.home / '.codex' / 'config.toml').write_text('[plugins."on@mkt"]\nenabled = true\n')
        regs = {r['name']: r for r in self.codex()}
        self.assertEqual(sorted(regs), ['off:helper', 'on:helper'])
        self.assertTrue(regs['on:helper']['enabled'])
        self.assertFalse(regs['off:helper']['enabled'])

    @unittest.skipUnless(sys.version_info >= (3, 11), 'tomllib only')
    def test_unparseable_config_means_unknown(self):
        skill(self.home / '.agents' / 'skills', 'one')
        (self.home / '.codex').mkdir(exist_ok=True)
        (self.home / '.codex' / 'config.toml').write_text('this is = = not toml [[[\n')
        r = self.codex()[0]
        self.assertEqual(r['enabled'], 'unknown')
        self.assertFalse(r['eligible'])
        self.assertEqual(len(self.warnings), 1)

    def test_toml_fallback_reads_the_two_table_shapes(self):
        entries, plugins = inv._toml_fallback(
            'model = "x"\n[[skills.config]]\npath = "/a/b"\nenabled = false  # off\n'
            '[[skills.config]]\nname = "c"\nenabled = true\n'
            '[other]\nenabled = false\n[plugins."p@m"]\nenabled = true\n')
        self.assertEqual(entries, [{'path': '/a/b', 'enabled': False}, {'name': 'c', 'enabled': True}])
        self.assertEqual(plugins, {'p@m': True})


class CrossTool(Base):
    def test_one_skill_linked_into_both_tools_gives_two_registrations(self):
        real = skill(self.tmp / 'store', 'shared').parent
        for d in (self.home / '.claude' / 'skills', self.home / '.agents' / 'skills'):
            d.mkdir(parents=True)
            os.symlink(real, d / 'shared')
        out = inv.inventory('claude', self.proj, home=self.home, env=self.env)
        regs = {r['tool']: r for r in out['registrations']}
        self.assertEqual(sorted(regs), ['claude', 'codex'])
        self.assertTrue(regs['claude']['eligible'])
        self.assertFalse(regs['codex']['eligible'])
        self.assertEqual(regs['codex']['invocation'], '$shared')
        out = inv.inventory('codex', self.proj, home=self.home, env=self.env)
        regs = {r['tool']: r for r in out['registrations']}
        self.assertFalse(regs['claude']['eligible'])
        self.assertTrue(regs['codex']['eligible'])

    def test_output_shape(self):
        out = inv.inventory('claude', self.proj, home=self.home, env=self.env)
        self.assertEqual(sorted(out), ['project_dir', 'registrations', 'tool', 'warnings'])
        self.assertEqual(out['project_dir'], str(self.proj))
        json.dumps(out)


class Shortlist(Base):
    def test_query_returns_ranked_matches_and_names_only_for_the_rest(self):
        skill(self.home / '.claude' / 'skills', 'pdf-merge', 'Merge PDF files.')
        skill(self.home / '.claude' / 'skills', 'spreadsheet', 'Edit spreadsheets.')
        skill(self.home / '.claude' / 'skills', 'deploy', 'Ship the app. ' + 'x' * 900)
        skill(self.home / '.agents' / 'skills', 'pdf-codex', 'Merge PDF files in Codex.')
        out = inv.inventory('claude', self.proj, home=self.home, env=self.env)
        short = inv.shortlist(out, 'merge my pdf files', top=40)
        self.assertEqual([r['name'] for r in short['matches']], ['pdf-merge'])
        self.assertEqual([r['name'] for r in short['other_tool_matches']], ['pdf-codex'])
        self.assertEqual(short['eligible_names'], ['deploy', 'spreadsheet'])
        self.assertEqual(short['counts'], {'claude': 3, 'codex': 1, 'eligible': 3})
        self.assertEqual(sorted(short), ['counts', 'eligible_names', 'matches', 'other_tool_matches',
                                         'project_dir', 'tool', 'warnings'])

    def test_descriptions_are_trimmed_and_ineligible_matches_rank_after_eligible(self):
        skill(self.home / '.claude' / 'skills', 'deploy', 'Deploy the app. ' + 'x' * 900)
        skill(self.proj / '.claude' / 'skills', 'deploy', 'Deploy the app too.')
        skill(self.home / '.claude' / 'skills', 'deploy-docs', 'Deploy docs.')
        out = inv.inventory('claude', self.proj, home=self.home, env=self.env)
        short = inv.shortlist(out, 'deploy', top=2)
        self.assertEqual([(r['name'], r['eligible']) for r in short['matches']], [('deploy', True), ('deploy-docs', True)])
        self.assertLessEqual(len(short['matches'][0]['description']), inv.DESC_LIMIT + 3)

    def test_installed_index_maps_short_names_to_invocations(self):
        skill(self.home / '.agents' / 'skills', 'pdf')
        ip = self.home / '.claude' / 'plugins' / 'cache' / 'm' / 'marketing-skills' / '1.0.0'
        skill(ip / 'skills', 'cold-email')
        (self.home / '.claude' / 'plugins' / 'installed_plugins.json').write_text(
            json.dumps({'plugins': {'marketing-skills@m': [{'installPath': str(ip)}]}}))
        (self.home / '.claude' / 'settings.json').write_text(json.dumps({'enabledPlugins': {'marketing-skills@m': True}}))
        idx = inv.installed_index(self.proj, home=self.home, env=self.env)
        self.assertEqual(idx, {'cold-email': ['/marketing-skills:cold-email'], 'pdf': ['$pdf']})

    def test_installed_names_covers_both_tools(self):
        skill(self.home / '.claude' / 'skills', 'a-one')
        skill(self.home / '.agents' / 'skills', 'b-two')
        self.assertEqual(inv.installed_names(self.proj, home=self.home, env=self.env), ['a-one', 'b-two'])


class ClaudeExtras(Base):
    def test_plugin_commands_are_listed(self):
        ip = self.home / '.claude' / 'plugins' / 'cache' / 'm' / 'codex' / '1.0.0'
        (ip / 'commands').mkdir(parents=True)
        (ip / 'commands' / 'rescue.md').write_text('---\ndescription: Hand a stuck task to Codex.\n---\nbody\n')
        reg = self.home / '.claude' / 'plugins' / 'installed_plugins.json'
        reg.write_text(json.dumps({'version': 2, 'plugins': {'codex@m': [{'installPath': str(ip)}]}}))
        (self.home / '.claude' / 'settings.json').write_text(json.dumps({'enabledPlugins': {'codex@m': True}}))
        r = self.claude()[0]
        self.assertEqual((r['name'], r['invocation'], r['source'], r['eligible']),
                         ('codex:rescue', '/codex:rescue', 'plugin', True))
        self.assertEqual(r['description'], 'Hand a stuck task to Codex.')

    def _app_bundle(self, account, org, names, mtime):
        b = self.tmp / 'app' / account / org
        (b / '.claude-plugin').mkdir(parents=True)
        (b / '.claude-plugin' / 'plugin.json').write_text(json.dumps({'name': 'anthropic-skills'}))
        for n in names:
            skill(b / 'skills', n)
        os.utime(b, (mtime, mtime))
        return b

    def test_newest_desktop_app_bundle_is_listed(self):
        self._app_bundle('acct1', 'orgA', ['docx-old'], 1000)
        self._app_bundle('acct2', 'orgB', ['docx', 'pdf'], 2000)
        self.env['WHICH_SKILL_CLAUDE_APP_DIR'] = str(self.tmp / 'app')
        regs = {r['name']: r for r in self.claude()}
        self.assertEqual(sorted(regs), ['anthropic-skills:docx', 'anthropic-skills:pdf'])
        r = regs['anthropic-skills:docx']
        self.assertEqual((r['source'], r['invocation'], r['eligible']), ('app', '/anthropic-skills:docx', True))

    def test_missing_app_dir_is_fine(self):
        self.env['WHICH_SKILL_CLAUDE_APP_DIR'] = str(self.tmp / 'nope')
        self.assertEqual(self.claude(), [])


if __name__ == '__main__':
    unittest.main()
