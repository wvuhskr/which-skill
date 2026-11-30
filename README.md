# which-skill

An Agent Skill for Claude Code and Codex that answers one question: which skill should I use for this task?

- Looks at the skills you already have installed, for the tool you are in, and picks one best fit plus up to two backups.
- Then suggests up to two popular public skills you do not have, as links only.
- Never installs anything. Never runs the skill it recommends.

## Install

Claude Code:

```bash
git clone https://github.com/wvuhskr/which-skill ~/which-skill && ln -s ~/which-skill/skills/which-skill ~/.claude/skills/which-skill
```

Codex:

```bash
git clone https://github.com/wvuhskr/which-skill ~/which-skill && ln -s ~/which-skill/skills/which-skill ~/.agents/skills/which-skill
```

Needs Python 3.9 or newer. No other dependencies.

## Use

- Claude Code: `/which-skill I need to merge three PDFs`
- Codex: `$which-skill I need to merge three PDFs`

## What leaves your machine

One anonymous download of the public catalog file from this repository, at most once a day. Nothing about you, your task, or your files is sent. Add `--offline` to `search_catalog.py` to skip it.

## Limits you should know

- Stars measure interest. They are not install counts and they are not a safety signal.
- A skill being listed here means it passed format checks (valid skill file; a license for the project or stated in the skill file; not a fork; not archived; 50+ stars; at least 14 days old). It does not mean anyone reviewed it for safety. Read a skill before you install it.
- The public list holds up to 2,000 skills, at most 10 from any one project, rebuilt daily by a GitHub Actions job (`builder/`). It is about 1.5 MB.
- Weekly and monthly "rising" numbers are worked out from this project's own daily star counts and show as "building" until enough days exist.
- Tested on macOS with Claude Code and Codex CLI. Windows is untested.

## Development

```bash
python3 -m unittest discover -s tests -v
```

MIT licensed.
