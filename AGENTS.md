# youtube-research

`ytr`, a CLI around yt-dlp for YouTube research, plus the `youtube-research` agent skill. Public, MIT.

- Read `docs/DESIGN.md` first. Update it when structure or decisions change; log work in `docs/_J-Agent-youtube-research.md`.
- Tests: `python3 -m venv .venv && .venv/bin/pip install -e . && .venv/bin/python -m unittest discover -s tests -v`. They must stay offline.
- Release: bump `src/ytr/__init__.py`, add a `CHANGELOG.md` section, push tag `vX.Y.Z`. Push and tag only with Shomo's yes.
- Keep it public-safe: no personal data, channel stats or private paths.
