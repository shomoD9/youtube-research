# Agent journal: youtube-research

## 2026-12-05 - Claude Opus 5.5 - Claude Code desktop

- Split the ytr toolkit out of `_storytell/tools/yt-research` (commit 6be9c4f) into this repo, so it can be published as open source on Shomo's request.
- Scanned the code and fixtures for keys, paths and personal data before publishing; found only "Storytell" in two docstrings.
- Sent the packaging to Codex through relay (src layout, relative imports, pyproject, yt-dlp fallback, CI, tag release workflow, MIT licence). Reviewed it: 27 offline tests pass, a live search works with yt-dlp off PATH.
- Wrote README, CHANGELOG, docs/DESIGN.md and a public version of the youtube-research agent skill without Shomo's channel, credit and tool-preference details.
- Released v0.1.0 on GitHub from a tag.
