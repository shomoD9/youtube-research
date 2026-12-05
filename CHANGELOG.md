# Changelog

## [0.1.0] - 2026-12-05

First public release.

- `ytr` commands: `search`, `meta`, `channels`, `comments`, `subs`, `autocomplete`, `status`.
- Reports: `analyze search` (medium, framing, query and breakout tables), `analyze channels` (outlier scores against each channel's median), `analyze comments` (top comments and theme counts), `analyze openings` (first 75 seconds of each subtitle track).
- Custom title taxonomies with `--taxonomy`.
- Installs with pipx and finds the bundled yt-dlp when none is on PATH.
- Agent skill `skill/youtube-research` with the full research method.
