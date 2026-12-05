#!/usr/bin/env python3
"""Run Storytell's YouTube research toolkit from the command line.

The commands documented in README.md call fetch.py for collection and
analysis.py for offline reports. All results go under the selected project.
"""

import argparse
import math
import subprocess
import sys
from pathlib import Path

# Put this folder on the import path ourselves, so the sibling modules load even under
# `python3 -I` (isolated mode, used when the project holds downloaded data).
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analysis
import fetch
from classify import load_taxonomy
from project import meta_files, meta_rows, read_object


def positive_int(value):
    """Validate options that require at least one item."""
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected an integer of at least 1")
    return number


def nonnegative_int(value):
    """Allow zero for the number of comments exported per video."""
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("expected a nonnegative integer")
    return number


def nonnegative_number(value):
    """Validate duration and cutoff values, including decimals."""
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("expected a finite, nonnegative number")
    return number


def build_parser():
    """Declare the global options, fetch commands, and nested analyses."""
    parser = argparse.ArgumentParser(description="Collect and analyze public YouTube research data.")
    parser.add_argument("--project", required=True, type=Path, help="project directory")
    parser.add_argument("--ytdlp", default="yt-dlp", metavar="PATH", help="yt-dlp executable (default: yt-dlp)")
    parser.add_argument("--taxonomy", type=Path, help="replacement JSON taxonomy for title classification")
    commands = parser.add_subparsers(dest="command", required=True)

    search = commands.add_parser("search", help="fetch and index a named YouTube search")
    search.add_argument("name", help="filename stem and query label")
    search.add_argument("query", help="YouTube search text")
    search.add_argument("--n", default=40, type=positive_int, help="maximum results (default: 40)")
    search.add_argument("--recent", action="store_true", help="sort results by upload date")

    meta = commands.add_parser("meta", help="fetch missing metadata for indexed videos")
    meta.add_argument("--min-minutes", default=4, type=nonnegative_number,
                      help="minimum duration in minutes (default: 4)")
    meta.add_argument("--workers", default=8, type=positive_int, help="parallel batches (default: 8)")

    channels = commands.add_parser("channels", help="fetch channel video catalogues")
    channels.add_argument("targets", metavar="TARGET", nargs="+", help="@handles, UC channel IDs, or channel URLs")
    channels.add_argument("--limit", default=150, type=positive_int, help="entries per channel (default: 150)")

    comments = commands.add_parser("comments", help="fetch top-level comments for video IDs")
    comments.add_argument("ids", metavar="ID", nargs="+")
    comments.add_argument("--max", default=200, type=positive_int, help="comments per video (default: 200)")

    subs = commands.add_parser("subs", help="fetch English WebVTT tracks for video IDs")
    subs.add_argument("ids", metavar="ID", nargs="+")

    autocomplete = commands.add_parser("autocomplete", help="fetch YouTube autocomplete suggestions")
    autocomplete.add_argument("seeds", metavar="SEED", nargs="+")
    autocomplete.add_argument("--expand", action="store_true", help="also query each seed with a through z")
    autocomplete.add_argument("--hl", default="en", help="language code (default: en)")
    autocomplete.add_argument("--gl", default="us", help="country code (default: us)")

    commands.add_parser("status", help="count saved research inputs")

    analyze = commands.add_parser("analyze", help="write TSV and Markdown reports from saved inputs")
    reports = analyze.add_subparsers(dest="report", required=True)
    search_report = reports.add_parser("search", help="compare video views by medium, framing, and query")
    search_report.add_argument("--min-minutes", default=4, type=nonnegative_number,
                               help="minimum duration in minutes (default: 4)")
    channel_report = reports.add_parser("channels", help="compare videos against their channel median")
    channel_report.add_argument("--min-videos", default=8, type=positive_int,
                                help="minimum long-form uploads per channel (default: 8)")
    comment_report = reports.add_parser("comments", help="export most-liked comments and count themes")
    comment_report.add_argument("--top", default=40, type=nonnegative_int,
                                help="comments exported per video (default: 40)")
    openings_report = reports.add_parser("openings", help="extract openings from saved subtitle tracks")
    openings_report.add_argument("--seconds", default=75, type=nonnegative_number,
                                 help="opening duration in seconds (default: 75)")
    return parser


def status(project):
    """Count saved inputs, including valid metadata rows across all batches."""
    counts = (
        ("Searches", sum(1 for _ in (project / "search").glob("*.json"))),
        ("Unique videos", len(read_object(project / "flat_all.json").get("vids", {}))),
        ("Meta rows", sum(1 for _ in meta_rows(meta_files(project)))),
        ("Channels", sum(1 for _ in (project / "channels").glob("*.json"))),
        ("Comment files", sum(1 for _ in (project / "comments").glob("*.info.json"))),
        ("Subtitle files", sum(1 for _ in (project / "subs").glob("*.vtt"))),
        ("Autocomplete seeds", len(read_object(project / "autocomplete.json"))),
    )
    for label, count in counts:
        print(f"{label}: {count}")


def run_analysis(args):
    """Pass parsed analysis options to the selected offline report."""
    if args.report == "search":
        analysis.analyze_search(args.project, args.min_minutes, load_taxonomy(args.taxonomy))
    elif args.report == "channels":
        analysis.analyze_channels(args.project, args.min_videos, load_taxonomy(args.taxonomy))
    elif args.report == "comments":
        analysis.analyze_comments(args.project, args.top)
    elif args.report == "openings":
        analysis.analyze_openings(args.project, args.seconds)


def run(args):
    """Dispatch the selected command after creating its project directory."""
    project = args.project
    project.mkdir(parents=True, exist_ok=True)
    if args.command == "search":
        fetch.fetch_search(project, args.ytdlp, args.name, args.query, args.n, args.recent)
    elif args.command == "meta":
        return fetch.fetch_meta(project, args.ytdlp, args.min_minutes, args.workers)
    elif args.command == "channels":
        fetch.fetch_channels(project, args.ytdlp, args.targets, args.limit)
    elif args.command == "comments":
        return fetch.fetch_comments(project, args.ytdlp, args.ids, args.max)
    elif args.command == "subs":
        return fetch.fetch_subs(project, args.ytdlp, args.ids)
    elif args.command == "autocomplete":
        fetch.fetch_autocomplete(project, args.seeds, args.expand, args.hl, args.gl)
    elif args.command == "status":
        status(project)
    elif args.command == "analyze":
        run_analysis(args)
    return 0


def main(argv=None):
    """Run the CLI and report expected fetch or file errors without a traceback."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except subprocess.CalledProcessError as error:
        print(f"ytr: {args.ytdlp} exited with status {error.returncode}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"ytr: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("ytr: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
