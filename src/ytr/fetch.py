"""Fetch public YouTube research inputs for cli.py.

This module builds yt-dlp command lines, runs the external process, and saves
the inputs that analysis.py reads. Autocomplete uses urllib directly.
"""

import datetime
import json
import re
import string
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, quote_plus, unquote, urlencode, urlsplit, urlunsplit

# Write cached inputs in the same project layout that analysis.py reads.
from .project import meta_files, meta_rows, parse_object, read_object, write_object, write_text

METADATA_TEMPLATE = (
    "%(.{id,title,upload_date,view_count,like_count,comment_count,duration,"
    "channel,channel_id,uploader_id,channel_follower_count,tags})j"
)
PROGRESS_INTERVAL = 30
YOUTUBE = "https://www.youtube.com"


def ytdlp_prefix(ytdlp):
    """Keep an executable path as one argument and pass module prefixes through."""
    return [ytdlp] if isinstance(ytdlp, str) else ytdlp


def search_args(ytdlp, query, count, recent=False):
    """Append relevance search or upload-date options to the yt-dlp launcher."""
    args = [*ytdlp_prefix(ytdlp), "--flat-playlist", "-J"]
    if recent:
        # YouTube's recent filter is already double-encoded.
        url = f"{YOUTUBE}/results?search_query={quote_plus(query)}&sp=CAI%253D"
        return args + ["--playlist-end", str(count), url]
    return args + [f"ytsearch{count}:{query}"]


def meta_args(ytdlp, batch_file):
    """Append the metadata projection and batch file to the yt-dlp launcher."""
    return [
        *ytdlp_prefix(ytdlp), "--skip-download", "--ignore-errors", "--no-warnings",
        "--print", METADATA_TEMPLATE, "-a", str(batch_file),
    ]


def channel_args(ytdlp, url, limit):
    """Append the flat catalogue request for a channel's Videos tab to the launcher."""
    return [*ytdlp_prefix(ytdlp), "--flat-playlist", "-J", "--playlist-end", str(limit), url]


def comment_args(ytdlp, output, video_id, maximum):
    """Append options for the most-liked top-level comments to the launcher."""
    extractor_args = f"youtube:comment_sort=top;max_comments={maximum},{maximum},0,0"
    return [
        *ytdlp_prefix(ytdlp), "--skip-download", "--no-warnings", "--write-comments", "--extractor-args",
        extractor_args, "-o", str(output), watch_url(video_id),
    ]


# Subtitle tracks to try, one request each, in order of preference. The analysis needs only one
# track per video, and asking for every English track at once ran into HTTP 429 on 2026-12-05.
SUB_LANGS = ("en-orig", "en", "en.*")


def sub_args(ytdlp, output, video_id, langs="en-orig"):
    """Append options for one manual or automatic English WebVTT track to the launcher."""
    return [
        *ytdlp_prefix(ytdlp), "--skip-download", "--no-warnings", "--write-auto-subs", "--write-subs",
        "--sub-langs", langs, "--sub-format", "vtt",
        "-o", str(output), watch_url(video_id),
    ]


def watch_url(video_id):
    """Turn a bare video ID into the watch URL used by yt-dlp."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", video_id):
        raise ValueError(f"invalid video ID {video_id!r}")
    return f"{YOUTUBE}/watch?v={video_id}"


def flat_response(args):
    """Capture and validate a flat yt-dlp JSON response before saving it."""
    result = subprocess.run(args, check=True, stdout=subprocess.PIPE, encoding="utf-8")
    data = parse_object(result.stdout, "yt-dlp")
    if not isinstance(data.get("entries"), list):
        raise ValueError("yt-dlp returned no playlist entries array")
    return result.stdout, data


def merge_search(index, name, entries):
    """Update the video index and add each rank marker at most once."""
    videos = index.setdefault("vids", {})
    hits = index.setdefault("hits", {})
    # Count rank positions in the original results, including unavailable entries.
    for rank, entry in enumerate(entries, 1):
        if not entry or not entry.get("id"):
            continue
        # Search results also hold playlists and channels (ie_key "YoutubeTab"); keep videos only,
        # or meta would try to fetch a playlist id as a video and fail on every run.
        if entry.get("ie_key") not in (None, "Youtube") or "/playlist" in (entry.get("url") or ""):
            continue
        video_id = entry["id"]
        videos[video_id] = entry
        ranks = hits.setdefault(video_id, [])
        marker = f"{name}#{rank}"
        if marker not in ranks:
            ranks.append(marker)
    return index


def fetch_search(project, ytdlp, name, query, count, recent):
    """Save the raw search response and merge its video IDs into the project."""
    if not name.strip() or name in (".", "..") or any(char in name for char in "/\\#;\x00"):
        raise ValueError("search NAME must be a single filename without # or ;")
    raw, data = flat_response(search_args(ytdlp, query, count, recent))
    write_text(project / "search" / f"{name}.json", raw)
    index_path = project / "flat_all.json"
    write_object(index_path, merge_search(read_object(index_path), name, data["entries"]))


def pending_meta(project, min_minutes):
    """Return eligible IDs that do not already have a complete metadata row."""
    videos = read_object(project / "flat_all.json").get("vids", {})
    seen = {row["id"] for row in meta_rows(meta_files(project))}
    minimum = min_minutes * 60
    return [
        video_id for video_id, entry in videos.items()
        if video_id not in seen
        and (entry.get("duration") is None or entry["duration"] >= minimum)
    ]


def run_meta_batches(ytdlp, directory, batch_dir, video_ids, workers):
    """Run workers together and report saved rows while their output grows."""
    count = min(workers, len(video_ids))
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    batches = []
    # A round-robin split keeps the number of URLs per worker within one.
    for index in range(count):
        batch_file = batch_dir / f"{index + 1}.txt"
        urls = [watch_url(video_id) for video_id in video_ids[index::count]]
        batch_file.write_text("\n".join(urls) + "\n", encoding="utf-8")
        batches.append((batch_file, directory / f"{stamp}_{index + 1}.jsonl"))

    processes = []
    total = len(video_ids)
    print(f"Metadata 0/{total}", flush=True)
    try:
        for batch_file, output_path in batches:
            # Each process owns a different output file, so rows cannot interleave.
            with output_path.open("xb") as output:
                processes.append(subprocess.Popen(meta_args(ytdlp, batch_file), stdout=output))

        outputs = [output_path for _, output_path in batches]
        target_ids = set(video_ids)
        next_report = time.monotonic() + PROGRESS_INTERVAL
        while any(process.poll() is None for process in processes):
            now = time.monotonic()
            if now >= next_report:
                done = target_ids.intersection(row["id"] for row in meta_rows(outputs))
                print(f"Metadata {len(done)}/{total}", flush=True)
                next_report = now + PROGRESS_INTERVAL
            time.sleep(max(0, min(0.5, next_report - time.monotonic())))

        done = target_ids.intersection(row["id"] for row in meta_rows(outputs))
        print(f"Metadata {len(done)}/{total}", flush=True)
        if len(done) < total or any(process.returncode for process in processes):
            # Deleted or private videos fail on every run, so a partial fetch is a warning.
            # It fails only when nothing at all came back.
            print(f"Metadata collection was incomplete ({total - len(done)} missing). "
                  "Rerun meta to retry missing IDs.", file=sys.stderr)
            return 1 if total and not done else 0
        return 0
    finally:
        # Stop and reap any running children if startup fails or the user interrupts.
        for process in processes:
            if process.poll() is None:
                try:
                    process.terminate()
                    process.wait(timeout=2)
                except ProcessLookupError:
                    process.wait()
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def fetch_meta(project, ytdlp, min_minutes, workers):
    """Start one worker per nonempty batch and keep partial results for reruns."""
    video_ids = pending_meta(project, min_minutes)
    if not video_ids:
        print("Metadata 0/0 (no pending videos)", flush=True)
        return 0
    directory = project / "meta"
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="batches-", dir=directory) as batch_dir:
        return run_meta_batches(ytdlp, directory, Path(batch_dir), video_ids, workers)


def channel_target(target):
    """Return the Videos URL and a filename slug for a handle, ID, or URL."""
    if target.startswith("@") and len(target) > 1:
        target = f"{YOUTUBE}/{quote(target, safe='@')}"
    elif re.fullmatch(r"UC[A-Za-z0-9_-]+", target):
        target = f"{YOUTUBE}/channel/{target}"

    url = urlsplit(target)
    if url.scheme not in ("http", "https") or url.hostname not in (
        "youtube.com", "www.youtube.com", "m.youtube.com"
    ):
        raise ValueError(f"expected a YouTube channel handle, ID, or URL, got {target!r}")

    # The first segment identifies a handle. Legacy channel URLs use two segments.
    parts = [unquote(segment) for segment in url.path.strip("/").split("/")]
    if parts[0].startswith("@") and len(parts[0]) > 1:
        identifiers = parts[:1]
    elif len(parts) >= 2 and parts[0] in ("channel", "c", "user") and parts[1]:
        identifiers = parts[:2]
    else:
        raise ValueError(f"expected a YouTube channel URL, got {target!r}")
    if not all(re.fullmatch(r"[@\w.-]+", identifier) and identifier not in (".", "..")
               for identifier in identifiers):
        raise ValueError(f"invalid YouTube channel path in {target!r}")
    path = "/" + "/".join(quote(identifier, safe="@") for identifier in identifiers) + "/videos"
    url = urlunsplit(("https", "www.youtube.com", path, "", ""))
    # Keep legacy names separate from handles, and use the same slug for an ID or its URL.
    slug = "-".join(identifiers if identifiers[0] in ("c", "user") else identifiers[-1:])
    return url, slug.removeprefix("@")


def fetch_channels(project, ytdlp, targets, limit):
    """Save each channel catalogue and flag samples with little long-form data."""
    for target in targets:
        url, slug = channel_target(target)
        raw, data = flat_response(channel_args(ytdlp, url, limit))
        write_text(project / "channels" / f"{slug}.json", raw)
        long_form = sum(1 for entry in data["entries"] if entry and (entry.get("duration") or 0) >= 240)
        if long_form < 8:
            print(f"Warning: {target} has {long_form} videos of at least 4 minutes. "
                  "Check the channel and catalogue limit.", file=sys.stderr)


def fetch_comments(project, ytdlp, video_ids, maximum):
    """Ask yt-dlp to save info JSON and top-level comments for each video.

    A video that fails (deleted, rate-limited) is reported and skipped, so one bad id does not
    stop the batch. Returns 1 only when every video failed."""
    directory = (project / "comments").resolve()
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / "%(id)s.%(ext)s"
    failed = []
    for video_id in video_ids:
        if subprocess.run(comment_args(ytdlp, output, video_id, maximum)).returncode:
            failed.append(video_id)
    if failed:
        print(f"Warning: comments failed for {', '.join(failed)}. Rerun later for these ids.",
              file=sys.stderr)
    return 1 if video_ids and len(failed) == len(video_ids) else 0


def fetch_subs(project, ytdlp, video_ids):
    """Save one English subtitle track per video, trying SUB_LANGS in order.

    The loop stops at the first language that leaves a .vtt file for the video. Videos with no
    track are reported and skipped. Returns 1 only when no video got a track."""
    directory = (project / "subs").resolve()
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / "%(id)s.%(ext)s"
    missing = []
    for video_id in video_ids:
        for langs in SUB_LANGS:
            if list(directory.glob(f"{video_id}.*.vtt")):
                break
            subprocess.run(sub_args(ytdlp, output, video_id, langs))
        if not list(directory.glob(f"{video_id}.*.vtt")):
            missing.append(video_id)
    if missing:
        print(f"Warning: no English subtitles saved for {', '.join(missing)}.", file=sys.stderr)
    return 1 if video_ids and len(missing) == len(video_ids) else 0


def suggestions(query, hl, gl):
    """Return Google autocomplete suggestions from the YouTube search dataset."""
    params = urlencode({"client": "firefox", "ds": "yt", "hl": hl, "gl": gl, "q": query})
    url = "https://suggestqueries.google.com/complete/search?" + params
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (yt-research)"})
    with urllib.request.urlopen(request, timeout=20) as response:
        raw = response.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    data = json.loads(text)
    if (not isinstance(data, list) or len(data) < 2 or not isinstance(data[1], list)
            or not all(isinstance(item, str) for item in data[1])):
        raise ValueError("autocomplete returned an unexpected response")
    return data[1]


def fetch_autocomplete(project, seeds, expand, hl, gl):
    """Merge base and letter searches while saving any completed requests."""
    path = project / "autocomplete.json"
    stored = read_object(path)
    suffixes = ["", *string.ascii_lowercase] if expand else [""]
    first = True
    for seed in seeds:
        updates = {}
        try:
            for suffix in suffixes:
                if not first:
                    time.sleep(0.2)
                first = False
                query = f"{seed} {suffix}" if suffix else seed
                updates[suffix] = suggestions(query, hl, gl)
        finally:
            # Preserve previous expansions and keep results from a partial seed.
            if updates:
                stored.setdefault(seed, {}).update(updates)
                write_object(path, stored)
