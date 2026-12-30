@AGENTS.md

## Claude Code only
- Skills: `.claude/skills/` (`verify`, `add-catalog`, `add-processing-step`, `release-voice-pack`, `studio-e2e-test`)
  are thin pointers to `docs/runbooks/`; the content lives in docs so other agents see it too. `game-change` keeps its
  procedure in its own `SKILL.md`; other agents reach it through the `AGENTS.md` task map.
- Subagents — only weaker models and for fully specified tasks; reviews inline.
- Never touch or propose changes to Claude Code settings (`.claude/settings.json`) — automation goes through git hooks, CI, make.
