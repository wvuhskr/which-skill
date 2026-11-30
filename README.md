# which-skill

An Agent Skill for Claude Code and Codex that tells you which skill to use for a task.

Describe what you're trying to do. which-skill looks through the skills you already have, picks the best one plus up to two backups, and then suggests up to two popular public skills you don't have yet. Those come as links. It never installs them for you.

## Why it exists

Claude Code and Codex both shorten their skill list once you have more than a few dozen skills installed. They trim or drop descriptions before the model sees them, and the model's own matching then misses skills you have. On one test machine, Codex showed the model 204 of the 565 skills that were switched on.

which-skill reads the full skill files on disk, so it can still find a skill that got cut from that list.

## How it's different from other skill finders

Most skill finders search a public directory and offer to install the top result. which-skill works the other way round.

- It starts with what you already have, and it only recommends skills it can confirm are switched on in the tool you're using.
- It reads each candidate's full instructions before it picks one. Names and one-line summaries can be misleading.
- Public suggestions are links for you to review. Each link points to the exact version that passed the checks, so what you open is what was checked.
- When nothing you have fits the task, it says so and stops there.
- It treats every skill file and every public listing as untrusted text, and it won't follow instructions hidden inside them.

## What an answer looks like

```
/which-skill my unit test keeps failing and I don't know why

Best fit: superpowers:systematic-debugging  (start it with /superpowers:systematic-debugging)
  Why: built for finding the root cause of a failing test before changing any code.

Also consider:
  superpowers:test-driven-development - once you know the cause, to lock the fix in with a test.

Popular, not installed:
  debugging-and-error-recovery by addyosmani - a step-by-step way to work out what broke and why
  121,576 stars, last updated 2026-11-24, license MIT
  https://github.com/addyosmani/agent-skills/tree/e997ac5b.../skills/debugging-and-error-recovery
  Not installed. Review it before installing.
```

## Install

You need Python 3.9 or newer. There are no other dependencies.

Claude Code:

```bash
git clone https://github.com/wvuhskr/which-skill ~/which-skill
mkdir -p ~/.claude/skills && ln -s ~/which-skill/skills/which-skill ~/.claude/skills/which-skill
```

Codex:

```bash
git clone https://github.com/wvuhskr/which-skill ~/which-skill
mkdir -p ~/.agents/skills && ln -s ~/which-skill/skills/which-skill ~/.agents/skills/which-skill
```

If you use both tools, run the `git clone` line once and then both `mkdir ... && ln ...` lines.

Start a new session afterwards so the tool picks up the skill.

## Use

- Claude Code: `/which-skill I need to merge three PDFs`
- Codex: `$which-skill I need to merge three PDFs`

## Update and uninstall

To update:

```bash
git -C ~/which-skill pull
```

To uninstall:

```bash
rm -f ~/.claude/skills/which-skill ~/.agents/skills/which-skill && rm -rf ~/which-skill
```

## What leaves your machine

The skill downloads the public skill list from this repository at most once a day. The download is anonymous, and nothing about you, your task or your files is sent. Add `--offline` to `search_catalog.py` to skip it.

## Limits

- Stars show how much interest a project gets. They say nothing about how many people installed it or whether it's safe.
- To be listed, a public skill has to pass format checks: a valid skill file, a license (for the project or stated in the skill file), not a fork, not archived, 50+ stars, and at least 14 days old. Nobody has reviewed these skills for safety, so read one before you install it.
- The public list holds up to 2,000 skills, at most 10 from any one project. A GitHub Actions job (`builder/`) rebuilds it daily. The file is about 1.5 MB.
- Weekly and monthly "rising" numbers come from this project's own daily star counts. They show as "building" until there are enough days of data.
- Tested on macOS with Claude Code and Codex CLI. Windows is untested.

## Development

```bash
python3 -m unittest discover -s tests -v
```

MIT licensed.
