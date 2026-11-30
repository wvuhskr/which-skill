import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills' / 'which-skill' / 'scripts'))
from common import match_score, parse_frontmatter, tokens


class ParseFrontmatter(unittest.TestCase):
    def test_plain_values_keep_inner_colons(self):
        f, err = parse_frontmatter('---\nname: my-skill\ndescription: Does a thing: well\n---\nbody')
        self.assertIsNone(err)
        self.assertEqual(f, {'name': 'my-skill', 'description': 'Does a thing: well'})

    def test_quotes_and_trailing_comment(self):
        f, _ = parse_frontmatter('---\nname: "a-b"\ndescription: plain text # note\n---\n')
        self.assertEqual(f['name'], 'a-b')
        self.assertEqual(f['description'], 'plain text')

    def test_folded_block(self):
        f, _ = parse_frontmatter('---\ndescription: >\n  line one\n  line two\nname: n\n---\n')
        self.assertEqual(f['description'], 'line one line two')
        self.assertEqual(f['name'], 'n')

    def test_literal_block(self):
        f, _ = parse_frontmatter('---\ndescription: |\n  line one\n  line two\n---\n')
        self.assertEqual(f['description'], 'line one\nline two')

    def test_plain_continuation_lines(self):
        f, _ = parse_frontmatter('---\ndescription: first\n  second\n---\n')
        self.assertEqual(f['description'], 'first second')

    def test_nested_mapping_is_ignored_not_fatal(self):
        f, err = parse_frontmatter('---\nmetadata:\n  author: x\nname: n\n---\n')
        self.assertIsNone(err)
        self.assertEqual(f['metadata'], '')
        self.assertEqual(f['name'], 'n')

    def test_no_frontmatter(self):
        self.assertEqual(parse_frontmatter('hello'), ({}, 'no frontmatter on line 1'))

    def test_unclosed_frontmatter(self):
        self.assertEqual(parse_frontmatter('---\nname: x\n'), ({}, 'frontmatter not closed'))



class Tokens(unittest.TestCase):
    def test_stopwords_short_words_and_endings(self):
        self.assertEqual(tokens('Help me fix the failing tests in my files'), ['fix', 'fail', 'test', 'file'])

    def test_stem_matches_related_word_forms(self):
        self.assertGreater(match_score(tokens('failing'), 'debugging', 'Use on any test failure.'), 0)
        self.assertEqual(match_score(tokens('merges'), 'pdf', 'Merge PDF files.'), 1)


if __name__ == '__main__':
    unittest.main()
