import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from builder import ledger, stars

TODAY = '2026-11-30'


def meta(repo='o/r', stars_=100, created='2026-01-01T00:00:00Z', pushed='2026-11-01T00:00:00Z', **kw):
    m = {'repo': repo, 'owner': repo.split('/')[0], 'stars': stars_, 'fork': False, 'archived': False,
         'license': 'MIT', 'pushed_at': pushed, 'created_at': created, 'default_branch': 'main'}
    m.update(kw)
    return m


def entry(result='ok', checked='2026-11-20', pushed='2026-11-01T00:00:00Z', branch='main', skills=True):
    e = {'default_branch': branch, 'pushed_at': pushed, 'checked_commit': 'a' * 40, 'checked_on': checked,
         'result': result, 'missing_builds': 0, 'checker': ledger.CHECKER_VERSION}
    if result == 'ok':
        e['skills'] = [{'path': 'SKILL.md', 'name': 'r', 'description': 'd'}] if skills else []
    return e


class Admit(unittest.TestCase):
    def test_reasons(self):
        self.assertIsNone(ledger.admit(meta(), TODAY))
        self.assertEqual(ledger.admit(meta(fork=True), TODAY), 'fork')
        self.assertEqual(ledger.admit(meta(archived=True), TODAY), 'archived')
        self.assertIsNone(ledger.admit(meta(license=None), TODAY), 'checked per skill instead')
        self.assertIsNone(ledger.admit(meta(license='NOASSERTION'), TODAY))
        self.assertEqual(ledger.admit(meta(stars_=49), TODAY), 'few_stars')
        self.assertEqual(ledger.admit(meta(created='2026-11-20T00:00:00Z'), TODAY), 'too_new')


class NeedsWork(unittest.TestCase):
    def test_triggers(self):
        m = meta()
        self.assertTrue(ledger.needs_work(m, None, TODAY))
        self.assertFalse(ledger.needs_work(m, entry(), TODAY))
        self.assertTrue(ledger.needs_work(m, entry(pushed='2026-10-01T00:00:00Z'), TODAY))
        self.assertTrue(ledger.needs_work(m, entry(branch='master'), TODAY))
        self.assertTrue(ledger.needs_work(m, entry(checked='2026-10-30'), TODAY))
        self.assertTrue(ledger.needs_work(m, entry(skills=False), TODAY))
        self.assertFalse(ledger.needs_work(m, entry(result='rejected:no_valid_skill'), TODAY))
        old = entry()
        old['checker'] = ledger.CHECKER_VERSION - 1
        self.assertTrue(ledger.needs_work(m, old, TODAY), 'checked under an older rule')


class Queue(unittest.TestCase):
    def test_classes_caps_and_order(self):
        metas, led, published = {}, {}, set()
        for i in range(250):  # class A: published, changed
            r = 'a/%03d' % i
            metas[r] = meta(r)
            led[r] = entry(pushed='2026-10-01T00:00:00Z', checked='2026-11-%02d' % (1 + i % 28))
            published.add(r)
        for i in range(80):  # class B: rejected earlier, changed since
            r = 'b/%03d' % i
            metas[r] = meta(r)
            led[r] = entry(result='rejected:no_valid_skill', pushed='2026-10-01T00:00:00Z')
        for i in range(1000):  # class C: never checked
            r = 'c/%04d' % i
            metas[r] = meta(r, stars_=100 + i)
        for i in range(30):  # rejected and unchanged: never queued
            r = 'z/%03d' % i
            metas[r] = meta(r)
            led[r] = entry(result='rejected:no_valid_skill')
        q = ledger.plan_queue(metas, led, published, TODAY)
        self.assertEqual(len(q), 300)
        self.assertEqual(sum(r.startswith('a/') for r in q), 200)
        self.assertEqual(sum(r.startswith('b/') for r in q), 50)
        self.assertEqual(sum(r.startswith('c/') for r in q), 50)
        self.assertFalse(any(r.startswith('z/') for r in q))
        self.assertEqual([r for r in q if r.startswith('c/')][0], 'c/0999')
        a = [led[r]['checked_on'] for r in q if r.startswith('a/')]
        self.assertEqual(a, sorted(a))

    def test_leftover_slots_flow(self):
        metas = {'c/%03d' % i: meta('c/%03d' % i) for i in range(400)}
        self.assertEqual(len(ledger.plan_queue(metas, {}, set(), TODAY)), 300)


class Stars(unittest.TestCase):
    def test_history_deltas_and_flags(self):
        h = {}
        stars.record(h, 'o/r', '2026-11-23', 100)
        stars.record(h, 'o/r', '2026-11-29', 150)
        stars.record(h, 'o/r', TODAY, 190)
        stars.record(h, 'o/r', TODAY, 200)  # same day overwrites
        self.assertEqual(h['o/r'][TODAY], 200)
        d = stars.deltas(h, 'o/r', TODAY)
        self.assertEqual(d['d1'], {'value': 50, 'mature': True})
        self.assertEqual(d['d7'], {'value': 100, 'mature': True})
        self.assertEqual(d['d30'], {'value': 0, 'mature': False})
        self.assertEqual(stars.flags(meta(stars_=200), d, TODAY), [])
        self.assertEqual(stars.flags(meta(stars_=110), {'d7': {'value': 100, 'mature': True}}, TODAY), ['unproven'])
        self.assertEqual(stars.flags(meta(created='2026-11-10T00:00:00Z'), d, TODAY), ['unproven'])

    def test_prune_keeps_35_days(self):
        h = {'o/r': {'2026-10-01': 1, '2026-10-26': 2, TODAY: 3}, 'gone/x': {'2026-09-01': 5}}
        stars.prune(h, TODAY)
        self.assertEqual(h, {'o/r': {'2026-10-26': 2, TODAY: 3}})


if __name__ == '__main__':
    unittest.main()
