import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from builder.validate import sanitize, validate_skill
from builder.trending import BrokenPage, parse

FX = Path(__file__).resolve().parent / 'fixtures'


def md(name='pdf-merge', desc='Merge PDF files.'):
    return '---\nname: %s\ndescription: %s\n---\nbody\n' % (name, desc)


class Validate(unittest.TestCase):
    def test_valid(self):
        rec, why = validate_skill(md(), 'pdf-merge')
        self.assertIsNone(why)
        self.assertEqual(rec, {'name': 'pdf-merge', 'description': 'Merge PDF files.'})

    def test_skill_level_license_is_kept(self):
        text = '---\nname: pdf\ndescription: PDF work.\nlicense: Complete terms in LICENSE.txt\n---\n'
        rec, _ = validate_skill(text, 'pdf')
        self.assertEqual(rec['license'], 'Complete terms in LICENSE.txt')
        self.assertNotIn('license', validate_skill(md(), 'pdf-merge')[0])

    def test_rejections(self):
        cases = [
            (md(name='PDF_Merge'), 'PDF_Merge', 'bad_name'),
            (md(name='-pdf'), '-pdf', 'bad_name'),
            (md(name='pdf--merge'), 'pdf--merge', 'bad_name'),
            (md(name='a' * 65), 'a' * 65, 'bad_name'),
            (md(), 'other-folder', 'name_folder_mismatch'),
            (md(desc=''), 'pdf-merge', 'bad_description'),
            (md(desc='x' * 1025), 'pdf-merge', 'bad_description'),
            ('# no header\n', 'pdf-merge', 'no_frontmatter'),
            ('\n---\nname: pdf-merge\ndescription: x\n---\n', 'pdf-merge', 'no_frontmatter'),
        ]
        for text, folder, reason in cases:
            self.assertEqual(validate_skill(text, folder), (None, reason), reason)

    def test_sanitize(self):
        raw = 'Use [this tool](https://evil.example/x) <b>now</b>\x00 see https://x.example/y \n\n  ok'
        self.assertEqual(sanitize(raw), 'Use this tool now see ok')
        self.assertEqual(len(sanitize('word ' * 200)), 300)


class Trending(unittest.TestCase):
    def test_fixture_rows(self):
        names = parse((FX / 'trending.html').read_text())
        self.assertEqual(len(names), 5)
        self.assertTrue(all(n.count('/') == 1 for n in names))

    def test_blankslate_is_empty_not_broken(self):
        self.assertEqual(parse('<div class="blankslate">Nothing trending</div>'), [])

    def test_broken_page_raises(self):
        with self.assertRaises(BrokenPage):
            parse('<html><body>Something changed</body></html>')


if __name__ == '__main__':
    unittest.main()
