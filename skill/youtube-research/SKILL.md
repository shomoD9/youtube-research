---
name: youtube-research
description: Research YouTube demand, competition and packaging for a video idea with free tools (the ytr CLI around yt-dlp, YouTube autocomplete, Google Trends for YouTube search, Reddit). Use when the user asks for YouTube analytics, video ideas, what works in a niche, competitor or outlier research, title or length evidence, or a data brief to hand to another model.
---

# YouTube research

Answer "what should this video be, and will anyone watch it" with numbers from free sources.

## Tools, cheapest first

1. **`ytr`**, installed with `pipx install "git+https://github.com/shomoD9/youtube-research.git"`. It does search results, video metadata, channel catalogues, top comments, subtitles, autocomplete and the analysis tables. Run `ytr --help` before the first run. `--project DIR` goes before the command; keep raw data in a scratch folder:
   ```bash
   P=/tmp/ytr-villains
   ytr --project $P search villains "villain character analysis" --n 40
   ytr --project $P meta
   ytr --project $P channels UCxxxxxxxxxxxxxxxxxxxxxx --limit 150
   ytr --project $P analyze channels
   ```
2. **Google Trends for YouTube search**, through `pytrends` in its own virtualenv (`python3 -m venv ~/.venvs/trends && ~/.venvs/trends/bin/pip install pytrends`). Use `gprop='youtube'`, at most 5 terms per request, and keep one anchor term in every request so separate requests compare. The numbers are relative and rounded, so small terms are coarse. Google rate-limits this; wait and retry on a 429.
   ```python
   from pytrends.request import TrendReq
   p = TrendReq(hl='en-US', tz=0)
   p.build_payload(['walter white', 'isagi', 'arthur morgan'], timeframe='today 12-m', gprop='youtube')
   df = p.interest_over_time()
   ```
3. **Reddit**, through whatever read access the agent has (web search with `site:reddit.com`, or a Reddit reader tool). Use it for the words fans use and the arguments they have.
4. **Web search** for news, release dates and context.
5. **Paid keyword tools** such as vidIQ, if the user has one, last. Spend them on what the free tools can't do: search volume and competition scores, outlier search across all of YouTube, and title scoring.

No API keys are needed for steps 1–4.

## Method

1. **Seeds.** Write 15–30 search queries: the subject's name, the subject with framings ("philosophy of", "psychology of", "analysis", "explained", "what if"), and wider niche queries. Add `--recent` versions for the newest uploads.
2. **Search and metadata.** Run `search` for each query, then `meta`. Expect 300–800 long-form videos. Metadata for about 800 videos takes several minutes, so run it in the background.
3. **Channels.** Pick 20–40 channels from the results: the big ones, and small ones that broke out. Run `channels` with the `channel_id` from the metadata rows. Handles can point at a different channel with a similar name; ytr warns when a catalogue has fewer than 8 long-form videos. The outlier score (a video's views ÷ its channel's median) removes channel size, so it is the main measure. Views ÷ subscribers from search results is a rough stand-in.
4. **Analyse.** `analyze search` and `analyze channels`. Check the classifier on the subject's titles: if a big share lands in `other` or looks wrong, write a `--taxonomy` file for this subject and rerun.
5. **Comments.** Pull top comments for the 6–10 biggest videos in the niche (`comments`, then `analyze comments`). Read the top 20 per video yourself. The most-liked comments show what the audience repeats.
6. **Openings.** Pull subtitles for the same videos plus a few small-channel breakouts (`subs`, then `analyze openings`). Note how each opening works.
7. **Demand.** `autocomplete --expand` on the subject and the framings. Run Trends on the candidate subjects.
8. **The user's channel.** If the user has a channel, catalogue it too and compare: subscriber count, median long-form views, and their own outliers.

## Output

Write to a folder the user chooses, for example `research/<topic>-<yyyy-mm>/`:

- A data brief with the numbers and their limits. Keep opinion out of it, so another model can use it.
- A separate recommendation file, when the user asks for one.
- `data/`: the TSVs, autocomplete JSON and comment TSV that back the claims.

Write plainly: answer first, short sentences, few adjectives. State every limit: keyword classification, rounded catalogue views, today's subscriber counts, Shorts excluded, search results lean toward videos that already rank.
