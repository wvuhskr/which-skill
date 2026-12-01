# which-skill

An Agent Skill for Claude Code and Codex that finds the right skill for a task among the ones you already have, and tells you when a skill you're counting on won't actually run.

Once you have more than a few dozen skills installed, Claude Code and Codex cut the skill list short before the model sees it. On one test machine, Codex showed the model 204 of the 565 skills that were switched on. The model can't pick a skill it never saw. which-skill reads the full instructions of every installed skill, ranks them against your task, and only recommends ones it can confirm are switched on in the tool you're using. Skills that are switched off, hidden by another skill with the same name, or installed only in the other tool get flagged instead of recommended.

It also suggests public skills you don't have yet, from a list of about 2,000 popular skills on GitHub that is checked and refreshed every day.

You get links and a recommendation. It never installs anything, and it never runs the skill it picks.

## Two ways to ask

Describe the task. You get the best skill you already have, up to two backups, and up to two public skills worth a look:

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

Put `public` first to skip your installed skills and see up to five public ones. This is the mode to use when you're new to skills or just want to see what's out there:

```
/which-skill public write cold outreach emails for a B2B software product

Public skills for writing cold outreach emails for a B2B software product:

1. cold-email by coreyhaines31 - writes B2B cold emails and follow-ups, and covers what decides whether they reach the inbox.
   63,586 stars, last updated 2026-11-26, license MIT
   https://github.com/coreyhaines31/marketingskills/tree/2bf95edb.../skills/cold-email

2. blitz-copy by Illyism - a general copywriting skill; cold outreach emails are one of the things it writes.
   2,256 stars, last updated 2026-11-29, license MIT
   https://github.com/Illyism/seo-skills/tree/c9ab4c16.../copywriting/blitz-copy

None of these are installed. Review a skill before installing it.
```

If you already have a skill with the same name, the answer says so and tells you how to start it.

In Codex, start with `$which-skill` instead of `/which-skill`. If you installed the Claude Code plugin, start with `/which-skill:which-skill`.

## The public skill list

The public list lives in this repository (`skills/which-skill/catalog.json`), and a GitHub Actions job (`builder/`) rebuilds it every day.

- It looks for candidates through GitHub's search (skill topic tags, plus "skills" in the project name or description) and GitHub's daily trending page.
- Before a project goes on the list, the job opens it and confirms it really contains valid skill files. Lists of links, forks and archived projects don't make it, and projects with no updates in six months rank lower.
- A project needs 50+ stars, a license (for the whole project or stated in each skill file), and to be at least 14 days old. Projects under 30 days old, or whose stars jumped suspiciously fast, are kept off the suggestions.
- Each listed skill links to the exact version that was checked, so what you open is what passed.
- It holds up to 2,000 skills, at most 10 from any one project, so a few huge collections can't crowd everyone else out.
- A skill copied into other projects is listed once, from the most popular project. Sample skills that live in other projects' test folders are left out.
- If a daily run looks wrong (an incomplete search, or a list that suddenly shrinks), the job keeps yesterday's list and fails loudly instead of publishing something broken.

## Why it exists

Claude Code and Codex both shorten their skill list once you have more than a few dozen skills installed. They trim or drop descriptions before the model sees them, and the model's own matching then misses skills you have. which-skill reads the full skill files on disk, so it can still find a skill that got cut from that list.

The other half of the problem is finding new skills. There are thousands on GitHub and most of them are hard to judge from a name. The public list does that first pass for you.

## How it's different from other skill finders

Most skill finders search a public directory and offer to install the top result. They don't look at what you already have. which-skill starts there and stays hands-off:

- It checks what you already have first, and only recommends installed skills it can confirm are switched on in the tool you're using.
- It reads each candidate's full instructions before it picks one. Names and one-line summaries can be misleading.
- Public suggestions are links for you to review. It doesn't install them.
- When nothing fits the task, it says so instead of forcing a match.
- It treats every skill file and every public listing as untrusted text, and it won't follow instructions hidden inside them.

## Install

### Easiest: Claude Code, one command

Type this into a Claude Code chat (Claude Code 2.1.275 or later):

```
/plugin install which-skill --marketplace wvuhskr/which-skill
```

Start a new session, then use it as `/which-skill:which-skill <task>`. Installed this way, it updates itself through Claude Code's plugin system.

### Or ask your AI to do it

Open Claude Code or Codex and send:

```
Install the which-skill skill from https://github.com/wvuhskr/which-skill. Follow its README.
```

It will show you each command before it runs it. Approve them, then start a new session.

### Or install by hand in Terminal

You need Python 3.9 or newer and git. Macs already have both: the first time either one runs, macOS may show a pop-up asking to install the Command Line Tools. Click Install, wait for it to finish, then run the command again. There are no other dependencies.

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

## Update and uninstall

If you installed the Claude Code plugin, type `/plugin uninstall which-skill@which-skill` in a Claude Code chat to remove it.

If you installed by hand, to update:

```bash
git -C ~/which-skill pull
```

The public list also refreshes itself: the skill downloads the latest copy at most once a day.

To uninstall:

```bash
rm -f ~/.claude/skills/which-skill ~/.agents/skills/which-skill && rm -rf ~/which-skill
```

## What leaves your machine

One anonymous download of the public skill list from this repository, at most once a day. Nothing about you, your task or your files is sent. Add `--offline` to `search_catalog.py` to skip it and use the copy that came with your install.

## Limits

- Stars show how much interest a project gets. They say nothing about how many people installed it or whether it's safe.
- Passing the list's checks means a skill is real and well formed. Nobody has reviewed these skills for safety, so read one before you install it.
- Weekly and monthly "rising" numbers come from this project's own daily star counts. They show as "building" until there are enough days of data.
- Tested on macOS with Claude Code and Codex CLI. Windows is untested.

## Development

```bash
python3 -m unittest discover -s tests -v
```

MIT licensed.
