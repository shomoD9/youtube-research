# ytr: YouTube research from the command line

`ytr` collects public YouTube data for a video idea and turns it into TSV files and Markdown reports: search results, video metadata, channel catalogues, top comments, subtitles and autocomplete suggestions. It answers questions like "which videos on this subject broke out on small channels?" and "how do the biggest essays in this niche open?".

It is a thin layer over [yt-dlp](https://github.com/yt-dlp/yt-dlp). It needs no API keys and no accounts, and it uses only the Python standard library besides yt-dlp.

The repo also ships an agent skill, [`skill/youtube-research`](skill/youtube-research/SKILL.md), that teaches Claude Code, Codex and similar agents a full research method built on `ytr`.

## Install

Python 3.9 or later. With [pipx](https://pipx.pypa.io/):

```sh
pipx install "git+https://github.com/shomoD9/youtube-research.git@v0.1.0"
```

Or download the wheel from the [latest release](https://github.com/shomoD9/youtube-research/releases/latest) and run `pipx install ytr_youtube_research-*.whl`. Either way installs `yt-dlp` with it. YouTube changes often, so keep yt-dlp current with `pipx upgrade ytr-youtube-research` or `pipx runpip ytr-youtube-research install -U yt-dlp`.

## Run a search and compare channels

Every command takes `--project DIR`, the folder that holds one research question's data. It is created on first use.

```sh
P=~/ytr-projects/villains

ytr --project $P search villains "villain character analysis" --n 40
ytr --project $P search villains_recent "villain character analysis" --recent --n 25
ytr --project $P meta
ytr --project $P channels UCxxxxxxxxxxxxxxxxxxxxxx --limit 150
ytr --project $P analyze search
ytr --project $P analyze channels
ytr --project $P status
```

`out/search_tables.md` compares titles by medium, framing and the search that found them. Its breakout table lists videos with at least three views per subscriber from channels with 1,000 to 99,999 subscribers.

`out/channel_tables.md` scores each video against its own channel: views divided by the channel's median. The median uses uploads of at least four minutes with positive view counts. This outlier score removes channel size, so it is the best single measure of a topic or title working.

If `meta` is interrupted or leaves rows missing, run it again. It skips videos it already has.

## Commands

Put `--project DIR` (and optionally `--ytdlp PATH` or `--taxonomy FILE`) before the command. Every command has `--help`.

| Command | Result |
| --- | --- |
| `search NAME "QUERY" [--n 40] [--recent]` | Saves a named search and indexes its videos and positions. `--recent` sorts by upload date. |
| `meta [--min-minutes 4] [--workers 8]` | Fetches metadata for indexed videos that don't have it yet. |
| `channels TARGET... [--limit 150]` | Saves channel catalogues. Takes `@handles`, `UC…` channel IDs or channel URLs. A handle can belong to a different channel with a similar name, so prefer the channel ID from `meta` rows when ytr warns about a short catalogue. |
| `comments ID... [--max 200]` | Saves up to 200 top-level comments per video, ordered by likes. |
| `subs ID...` | Saves one English subtitle track per video (`en-orig`, then `en`, then any English track). |
| `autocomplete "SEED"... [--expand] [--hl en] [--gl us]` | Saves YouTube search suggestions. `--expand` also queries the seed followed by each letter a–z. |
| `status` | Counts what the project holds. |
| `analyze search [--min-minutes 4]` | Writes `search_videos.tsv` and `search_tables.md`. |
| `analyze channels [--min-videos 8]` | Writes `channel_videos.tsv` and `channel_tables.md`. |
| `analyze comments [--top 40]` | Writes `top_comments.tsv` and `comment_tables.md` with theme counts. |
| `analyze openings [--seconds 75]` | Writes `openings.tsv` and `openings.md`: the first 75 seconds of each saved subtitle track. |

Analysis commands also print their Markdown to stdout.

## Project files

```text
<project>/
  search/<name>.json        raw search response
  flat_all.json             video IDs and each search hit as <name>#<rank>
  meta/<stamp>_<k>.jsonl    one metadata row per line
  channels/<slug>.json      raw channel catalogue
  comments/<id>.info.json   video info with comments
  subs/<id>.<lang>.vtt      subtitle tracks
  autocomplete.json         suggestions per seed and letter
  out/                      TSV and Markdown reports
```

## Use your own title categories

`analyze search` and `analyze channels` sort titles into a medium (anime, film, TV, game…) and a framing (psychology, philosophy, craft…). The defaults suit character-analysis and video-essay titles. For another niche, pass a taxonomy file before the command:

```sh
ytr --project $P --taxonomy taxonomy.json analyze search
```

```json
{
  "media": {"tv": "breaking bad|better call saul", "film": "film|movie"},
  "order": ["tv", "film"],
  "framing": [["craft/writing", "how to write|character arc"], ["psychology", "psycholog|personality"]]
}
```

Medium patterns match whole words and allow plural or possessive endings. Both lists match case-insensitively, take the first rule that matches, and fall back to `other`.

## Use it with an agent

Copy or link `skill/youtube-research` into your agent's skills folder:

```sh
git clone https://github.com/shomoD9/youtube-research.git
ln -s "$PWD/youtube-research/skill/youtube-research" ~/.claude/skills/youtube-research
```

The skill covers seed queries, which channels to catalogue, reading comments and openings, Google Trends for YouTube search, and how to write a report another model can use.

## Limits

- Catalogue view counts are rounded (57,000, not 57,214).
- Subscriber counts are today's, not the count when the video was posted. yt-dlp sometimes reports small counts for large channels.
- The four-minute default leaves out Shorts.
- Search results favour videos that already rank.
- Title categories come from keywords. Some titles land in the wrong one and many land in `other`.
- Automatic captions contain transcription errors.
- Heavy use can get rate-limited by YouTube. `meta`, `comments` and `subs` warn about failed videos and carry on; run them again later.

Use it for research on public data, and respect YouTube's terms.

## Develop

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python -m unittest discover -s tests -v
```

The tests run offline against fixtures. To release, bump `__version__` in `src/ytr/__init__.py`, add a section to `CHANGELOG.md`, and push a `vX.Y.Z` tag. The release workflow builds the wheel and sdist and attaches them to a GitHub release.

## License

MIT
