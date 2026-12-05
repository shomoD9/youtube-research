"""Turn saved YouTube research inputs into TSV and Markdown reports.

cli.py dispatches the four analyses here. Search and channel reports use
classify.py, and the openings report reads selected tracks through vtt.py.
"""

import csv
import datetime
import html
import io
import re
from collections import defaultdict
from statistics import median
from urllib.parse import quote

# Read the same project files and defaults used by the installed CLI.
from .classify import DEFAULT
from .project import meta_files, meta_rows, read_object, write_text
from .vtt import opening_text

SEARCH_FIELDS = (
    "id", "title", "channel", "subs", "views", "likes", "comments", "minutes",
    "upload", "age_days", "views_per_day", "views_per_sub", "medium", "framing", "queries",
)
CHANNEL_FIELDS = (
    "channel", "rank_recent", "id", "title", "views", "minutes", "channel_median",
    "outlier", "medium", "framing",
)
COMMENT_FIELDS = ("video_id", "video_title", "channel", "likes", "comment")
OPENING_FIELDS = ("video_id", "title", "channel", "views", "minutes", "opening")
LENGTHS = ((4, 10), (10, 15), (15, 25), (25, 40), (40, 60), (60, float("inf")))
THEMES = {
    "me/relate": r"\bi (?:am|was|feel|felt|relate)|\bme\b|myself|my life|literally me|i see myself",
    "rewatch/again": r"rewatch|again|came back|every year|re-?watch",
    "length/time": r"hour|long video|minutes|length",
    "writing/craft": r"writ|written|writer|character development|arc\b",
    "villain/evil": r"villain|evil|monster|psychopath|sociopath",
    "philosophy": r"philosoph|nietzsche|existential|camus|jung|meaning",
    "sympathy/tragedy": r"tragic|tragedy|sad|cry|cried|heartbreak|pity|sympath",
    "essayist praise": r"great video|amazing video|best video|well done|this video|your channel|"
                       r"underrated channel|deserves",
    "request": r"do a video|please make|next video|part 2|cover\b",
}


def markdown_text(value):
    """Escape Markdown syntax in text supplied by YouTube or a taxonomy."""
    text = html.escape(" ".join(str(value).split()), quote=False)
    return re.sub(r"([\\|`*_{}\[\]()#+!~])", r"\\\1", text)


def video_link(row, title_limit=None):
    """Link a title to its video, shortening the label for the channel table."""
    title = row["title"][:title_limit]
    video_id = quote(row["id"], safe="")
    return f"[{markdown_text(title)}](https://youtu.be/{video_id})"


def markdown_table(heading, columns, rows):
    """Render a Markdown table, including its headers if the sample is empty."""
    def line(cells):
        """Join escaped cells and Markdown links into a table row."""
        return "| " + " | ".join(map(str, cells)) + " |"

    return "\n".join([
        f"### {heading}", "", line(columns), line(["---"] * len(columns)),
        *(line(row) for row in rows),
    ])


def save_report(project, tsv_name, fields, rows, md_name, sections):
    """Write the TSV and the same Markdown shown on stdout."""
    directory = project / "out"
    with io.StringIO(newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        write_text(directory / tsv_name, stream.getvalue())
    markdown = "\n\n".join(sections) + "\n"
    write_text(directory / md_name, markdown)
    print(markdown, end="")


def parsed_date(value):
    """Read yt-dlp's compact upload date, or return None for missing dates."""
    if not isinstance(value, str) or not re.fullmatch(r"\d{8}", value):
        return None
    try:
        return datetime.date(int(value[:4]), int(value[4:6]), int(value[6:]))
    except ValueError:
        return None


def search_rows(project, minimum, taxonomy):
    """Collect one usable metadata row per video ID and sort by views."""
    hits = read_object(project / "flat_all.json").get("hits", {})
    today = datetime.date.today()
    rows = {}
    for record in meta_rows(meta_files(project)):
        video_id = record["id"]
        views = record.get("view_count")
        duration = (record.get("duration") or 0) / 60
        if video_id in rows or not views or duration < minimum:
            continue

        # A later batch can supply the first usable row for a video.
        upload = parsed_date(record.get("upload_date"))
        age = (today - upload).days if upload else None
        subs = record.get("channel_follower_count") or 0
        title = record.get("title") or video_id
        rows[video_id] = dict(
            id=video_id, title=title, channel=record.get("channel") or "", subs=subs,
            views=views, likes=record.get("like_count") or 0,
            comments=record.get("comment_count") or 0, minutes=round(duration, 1),
            upload=str(upload) if upload else "", age_days=age if age is not None else "",
            views_per_day=round(views / max(age, 1)) if age is not None else "",
            views_per_sub=round(views / subs, 2) if subs else "",
            medium=taxonomy.medium(title), framing=taxonomy.framing(title),
            queries=";".join(hits.get(video_id, [])),
        )
    return sorted(rows.values(), key=lambda row: -row["views"])


def group_by(rows, key):
    """Collect report rows by the value returned from key."""
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return groups


def median_ratio(rows):
    """Format the median views per subscriber when a count is available."""
    ratios = [row["views_per_sub"] for row in rows if row["views_per_sub"] != ""]
    return f"{median(ratios):.2f}" if ratios else ""


def recent_upload(row, days):
    """Check the upload age for a known date in the requested period."""
    age = row["age_days"]
    return age != "" and 0 <= age <= days


def search_group_table(rows, key, title, minimum=8):
    """Summarize views, ratios, duration, and upload recency by group."""
    groups = group_by(rows, key)
    ordered = sorted(groups.items(), key=lambda group: -median(r["views"] for r in group[1]))
    cells = []
    for name, videos in ordered:
        if len(videos) < minimum:
            continue
        recent = sum(recent_upload(row, 730) for row in videos)
        cells.append((
            markdown_text(name), len(videos), f"{int(median(r['views'] for r in videos)):,}",
            median_ratio(videos), f"{median(r['minutes'] for r in videos):.0f}",
            f"{recent * 100 // len(videos)}%",
        ))
    columns = ("group", "videos", "median views", "median views/sub", "median min", "uploaded last 2 yrs")
    return markdown_table(title, columns, cells)


def length_groups(rows):
    """Yield the shared duration buckets that contain videos."""
    for lower, upper in LENGTHS:
        videos = [row for row in rows if lower <= row["minutes"] < upper]
        if videos:
            label = f"{lower}+ min" if upper == float("inf") else f"{lower}–{upper} min"
            yield label, videos


def analyze_search(project, minimum, taxonomy=DEFAULT):
    """Write the search sample and its breakdowns, breakouts, and rankings."""
    rows = search_rows(project, minimum, taxonomy)
    sections = [
        f"videos {len(rows)}, channels {len({row['channel'] for row in rows if row['channel']})}",
        search_group_table(rows, lambda row: row["medium"], "Search results by medium"),
        search_group_table(rows, lambda row: row["framing"], "Search results by framing"),
        search_group_table(
            rows, lambda row: row["queries"].split(";", 1)[0].split("#", 1)[0],
            "Search results by first query", 5,
        ),
    ]

    # Use raw view and subscriber counts so rounding cannot qualify a breakout.
    breakouts = [
        row for row in rows if 1000 <= row["subs"] < 100000 and row["views"] >= 3 * row["subs"]
    ]
    sections.append(markdown_table(
        "Breakouts from channels under 100k subscribers (views ≥ 3× subs)",
        ("views/sub", "views", "subs", "channel", "min", "uploaded", "title"),
        ((r["views_per_sub"], f"{r['views']:,}", f"{r['subs']:,}", markdown_text(r["channel"]),
          f"{r['minutes']:.0f}", r["upload"], video_link(r))
         for r in sorted(breakouts, key=lambda row: -row["views_per_sub"])[:30]),
    ))
    recent = [row for row in rows if recent_upload(row, 365)]
    sections.append(markdown_table(
        "Fastest in the last 12 months (views per day)",
        ("views/day", "views", "channel", "subs", "min", "uploaded", "title"),
        ((f"{r['views_per_day']:,}", f"{r['views']:,}", markdown_text(r["channel"]),
          f"{r['subs']:,}", f"{r['minutes']:.0f}", r["upload"], video_link(r))
         for r in sorted(recent, key=lambda row: -row["views_per_day"])[:30]),
    ))
    sections.append(markdown_table(
        "Top 40 by views", ("views", "channel", "subs", "min", "uploaded", "medium", "framing", "title"),
        ((f"{r['views']:,}", markdown_text(r["channel"]), f"{r['subs']:,}", f"{r['minutes']:.0f}",
          r["upload"], markdown_text(r["medium"]), markdown_text(r["framing"]), video_link(r))
         for r in rows[:40]),
    ))
    sections.append(markdown_table(
        "Length (search sample)", ("length", "videos", "median views", "median views/sub"),
        ((label, len(videos), f"{int(median(r['views'] for r in videos)):,}", median_ratio(videos))
         for label, videos in length_groups(rows)),
    ))
    save_report(project, "search_videos.tsv", SEARCH_FIELDS, rows, "search_tables.md", sections)


def channel_rows(project, minimum, taxonomy):
    """Calculate each video's views relative to its channel catalogue median."""
    rows = []
    channels = []
    for path in sorted((project / "channels").glob("*.json")):
        catalogue = read_object(path)
        entries = [
            entry for entry in catalogue.get("entries") or []
            if entry and entry.get("id") and entry.get("view_count")
            and (entry.get("duration") or 0) >= 240
        ]
        if len(entries) < minimum:
            continue
        name = catalogue.get("channel") or catalogue.get("uploader") or path.stem
        typical_views = median(entry["view_count"] for entry in entries)
        channels.append((name, len(entries), typical_views))
        # Ranks count the qualifying uploads in the order of the Videos tab.
        for rank, entry in enumerate(entries, 1):
            title = entry.get("title") or entry["id"]
            rows.append(dict(
                channel=name, rank_recent=rank, id=entry["id"], title=title,
                views=entry["view_count"], minutes=round(entry["duration"] / 60, 1),
                channel_median=typical_views, outlier=entry["view_count"] / typical_views,
                medium=taxonomy.medium(title), framing=taxonomy.framing(title),
            ))
    return channels, rows


def median_outlier(rows):
    """Return the middle score for videos in a report group."""
    return median(row["outlier"] for row in rows)


def channel_group_table(rows, key, title):
    """Summarize outliers by medium or framing for groups of at least eight."""
    groups = group_by(rows, lambda row: row[key])
    cells = []
    for name, videos in sorted(groups.items(), key=lambda group: -median_outlier(group[1])):
        count = len(videos)
        if count < 8:
            continue
        cells.append((
            markdown_text(name), count, len({row["channel"] for row in videos}),
            f"{median_outlier(videos):.2f}",
            f"{sum(row['outlier'] >= 2 for row in videos) / count:.0%}",
            f"{sum(row['outlier'] >= 5 for row in videos) / count:.0%}",
        ))
    columns = (key, "videos", "channels", "median outlier (views ÷ channel median)", "share ≥2×", "share ≥5×")
    return markdown_table(title, columns, cells)


def analyze_channels(project, minimum, taxonomy=DEFAULT):
    """Write normalized catalogue rows and their medium, framing, and length tables."""
    channels, rows = channel_rows(project, minimum, taxonomy)
    groups = group_by(rows, lambda row: (row["medium"], row["framing"]))
    sections = [
        f"channels {len(channels)}, videos {len(rows)}",
        markdown_table(
            "Channels (long-form uploads in each catalogue)", ("channel", "videos", "median views"),
            ((markdown_text(name), count, f"{typical:,}".removesuffix(".0"))
             for name, count, typical in sorted(channels, key=lambda channel: -channel[2])),
        ),
        channel_group_table(rows, "medium", "Which medium beats its own channel median"),
        channel_group_table(rows, "framing", "Which framing beats its own channel median"),
        markdown_table(
            "Medium × framing (cells with ≥10 videos)", ("medium", "framing", "videos", "median outlier"),
            ((markdown_text(medium), markdown_text(framing), len(videos), f"{median_outlier(videos):.2f}")
             for (medium, framing), videos in sorted(groups.items(), key=lambda group: -median_outlier(group[1]))
             if len(videos) >= 10),
        ),
        markdown_table(
            "Length vs outlier", ("length", "videos", "median outlier"),
            ((label, len(videos), f"{median_outlier(videos):.2f}") for label, videos in length_groups(rows)),
        ),
    ]
    # The table's threshold applies before the 45-row display limit.
    biggest = [row for row in rows if row["outlier"] >= 4]
    sections.append(markdown_table(
        "Biggest outliers (≥4× their channel median)", ("outlier", "views", "channel", "medium", "framing", "title"),
        ((f"{r['outlier']:.1f}", f"{r['views']:,}", markdown_text(r["channel"]),
          markdown_text(r["medium"]), markdown_text(r["framing"]), video_link(r, 75))
         for r in sorted(biggest, key=lambda row: -row["outlier"])[:45]),
    ))
    displayed_rows = [dict(row, outlier=round(row["outlier"], 2)) for row in rows]
    save_report(project, "channel_videos.tsv", CHANNEL_FIELDS, displayed_rows, "channel_tables.md", sections)


def comment_infos(project):
    """Yield comment files in ID order for both comments and openings."""
    for path in sorted((project / "comments").glob("*.info.json")):
        info = read_object(path)
        yield info.get("id") or path.name.removesuffix(".info.json"), info


def comment_likes(comment):
    """Treat an absent like count as zero for sorting and theme totals."""
    return comment.get("like_count") or 0


def analyze_comments(project, top):
    """Export the top comments per video and count themes across all top-level comments."""
    rows = []
    all_comments = []
    for video_id, info in comment_infos(project):
        roots = [comment for comment in info.get("comments") or []
                 if comment and comment.get("parent") == "root"]
        all_comments.extend(roots)
        for comment in sorted(roots, key=comment_likes, reverse=True)[:top]:
            # Keep each exported comment on a single TSV line.
            text = re.sub(r"\r\n|[\r\n\t]", " ", comment.get("text") or "")
            rows.append(dict(
                video_id=video_id, video_title=info.get("title") or video_id,
                channel=info.get("channel") or info.get("uploader") or "",
                likes=comment_likes(comment), comment=text,
            ))

    total = len(all_comments)
    cells = []
    for theme, pattern in THEMES.items():
        expression = re.compile(pattern, re.IGNORECASE)
        matches = [comment for comment in all_comments if expression.search(comment.get("text") or "")]
        share = len(matches) / total if total else 0
        cells.append((theme, len(matches), f"{share:.1%}", f"{sum(map(comment_likes, matches)):,}"))
    sections = [
        f"Top-level comments {total}, exported comments {len(rows)}",
        markdown_table("Comment themes", ("theme", "comments", "share of all top-level comments", "total likes"), cells),
    ]
    save_report(project, "top_comments.tsv", COMMENT_FIELDS, rows, "comment_tables.md", sections)


def subtitle_tracks(project):
    """Select one VTT per video, using language preference then filename order."""
    priority = {"en-orig": 0, "en": 1, "en-gb": 1, "en-en": 2}
    grouped = defaultdict(list)
    for path in sorted((project / "subs").glob("*.vtt")):
        video_id, _, language = path.stem.partition(".")
        grouped[video_id].append((priority.get(language.lower(), 3), path))
    for video_id, tracks in sorted(grouped.items()):
        yield video_id, min(tracks)[1]


def analyze_openings(project, seconds):
    """Write the start of each selected track with metadata when available."""
    comments = dict(comment_infos(project))
    metadata = {}
    for row in meta_rows(meta_files(project)):
        metadata.setdefault(row["id"], row)

    rows = []
    sections = [f"# Transcript openings (first {seconds:g} seconds)"]
    for video_id, path in subtitle_tracks(project):
        info = comments.get(video_id, {}).copy()
        # Prefer projected metadata and fill its missing fields from the info JSON.
        info.update({key: value for key, value in metadata.get(video_id, {}).items()
                     if value is not None and value != ""})
        title = info.get("title") or video_id
        channel = info.get("channel") or info.get("uploader") or ""
        views = info.get("view_count")
        duration = info.get("duration")
        minutes = round(duration / 60, 1) if duration is not None else ""
        text = opening_text(path.read_text(encoding="utf-8"), seconds)
        rows.append(dict(video_id=video_id, title=title, channel=channel, views=views,
                         minutes=minutes, opening=text))

        heading = [markdown_text(title)]
        if channel:
            heading.append(markdown_text(channel))
        if views is not None:
            heading.append(f"{views:,} views")
        if duration is not None:
            heading.append(f"{minutes:.1f} min")
        sections.append("## " + " · ".join(heading))
        sections.append(markdown_text(text) if text else "No caption text in this interval.")

    save_report(project, "openings.tsv", OPENING_FIELDS, rows, "openings.md", sections)
