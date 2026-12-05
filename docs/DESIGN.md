# youtube-research design

`ytr` is a command-line tool that saves public YouTube data for one research question into a project folder and writes TSV and Markdown reports from it. The repo also holds an agent skill that teaches the research method built on it.

It started on 2026-12-05 as `tools/yt-research/` in Shomo's private `_storytell` repo, written for research on character-analysis video essays. It was split out the same day as an open-source project.

## Layout

```text
src/ytr/
  __init__.py   version
  __main__.py   python -m ytr
  cli.py        argument parsing, yt-dlp resolution, command dispatch
  fetch.py      builds yt-dlp command lines, runs them, saves raw JSON/JSONL/VTT
  project.py    reads and writes project files (atomic JSON, JSONL rows)
  analysis.py   offline reports: search, channels, comments, openings
  classify.py   title taxonomy: medium and framing rules, --taxonomy loader
  vtt.py        WebVTT parsing for the openings report
tests/          offline unittest suite with fixtures; mocks yt-dlp and urlopen
skill/youtube-research/SKILL.md   the agent skill
.github/workflows/ci.yml          tests on Python 3.9–3.13, Linux and macOS
.github/workflows/release.yml     on a vX.Y.Z tag: test, build, GitHub release
```

## Decisions

- **Standard library plus yt-dlp.** No other runtime dependency, so `pipx install` is quick and nothing breaks between Python versions. yt-dlp is called as a subprocess, which keeps ytr independent of yt-dlp's Python API.
- **yt-dlp is a package dependency.** pipx installs it in ytr's own environment. When `yt-dlp` is not on PATH, ytr uses the one next to its Python, then `python -m yt_dlp`. `--ytdlp PATH` overrides both.
- **Project folders hold raw data.** Fetch commands save what yt-dlp returns; analysis commands only read those files. Reports can be rerun or changed without fetching again.
- **The outlier score is the main measure.** Views divided by the channel's median long-form views removes channel size.
- **Releases come from tags.** `__version__` in `src/ytr/__init__.py` is the only version number. The release workflow fails if the tag doesn't match it, and takes the notes from `CHANGELOG.md`. Releases go to GitHub only, not PyPI.
- **Distribution name `ytr-youtube-research`, command `ytr`.** A three-letter distribution name would be easy to confuse with other packages, so it carries the repo name; the import package and command stay `ytr`.
