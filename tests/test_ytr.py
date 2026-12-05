"""Exercise the installed ytr CLI, its fetch builders, and the reports offline.

unittest discovery loads this module. Fetch tests replace yt-dlp subprocesses
and urlopen, and report tests work on copies of the fixtures.
"""

import csv
import datetime
import io
import json
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

# Unittest discovery imports the installed package just like the console script does.
from ytr import classify, cli, fetch, vtt

TOOL = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"

EXPECTED_OPENING = (
    "Hello everyone and welcome to episode 38 of Analyzing Evil, where we'll be looking at "
    "Walter White from Breaking Bad. This character will be the first anti-hero I"
)


class ProjectTests(unittest.TestCase):
    """Provide a blank test project and run the same entry point as the CLI."""

    def setUp(self):
        """Keep scratch projects inside the toolkit directory for relay jobs."""
        temporary = TemporaryDirectory(prefix="fixture-run-", dir=TOOL)
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name) / "project"

    def cli(self, *args, globals_=()):
        """Call the installed console entry point and collect its output in process."""
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(["--project", str(self.project), *globals_, *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def copy_fixture(self, name, destination):
        """Copy one input fixture to its expected project path."""
        path = self.project / destination
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURES / name, path)

    def put_json(self, name, value):
        """Write fixture data assembled within a test."""
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def read_tsv(self, name):
        """Read a report with the same tab delimiter that the CLI uses."""
        with (self.project / "out" / name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream, delimiter="\t"))


class ClassifierTests(ProjectTests):
    """Check medium boundaries, default order, and taxonomy replacement."""

    def test_required_medium_cases(self):
        """Classify all eight titles from the brief."""
        cases = {
            "How To Write A Terrifying Villain — The Boys": "tv",
            "Why BATMAN BEGINS Still Feels Different": "superhero",
            "Who are you, really? The puzzle of personality": "other",
            "The Psychology of Azula": "anime",
            "Analyzing Evil: Walter White": "tv",
            "Eren Yeager is What Nietzsche Feared": "anime",
            "Studio Ghibli films": "film",
            "Persona 5 analysis": "games",
        }
        for title, medium in cases.items():
            with self.subTest(title=title):
                self.assertEqual(classify.medium(title), medium)

    def test_boundaries_and_framing_priority(self):
        """Allow possessives and plurals while blocking substring collisions."""
        self.assertEqual(classify.medium("Batman’s return"), "superhero")
        self.assertEqual(classify.medium("Joker's dilemma"), "superhero")
        self.assertEqual(classify.medium("Unusual movies"), "film")
        self.assertEqual(classify.medium("A terrifying villain feels different"), "other")
        self.assertEqual(classify.framing("Psychology and philosophy of villains"), "philosophy")
        self.assertEqual(classify.framing("Walter White"), "other")

    def test_taxonomy_cli_override(self):
        """Apply both replacement rule orders through the search analysis."""
        self.copy_fixture("search_meta.jsonl", "meta/source.jsonl")
        result, _, stderr = self.cli("analyze", "search", globals_=(
            "--taxonomy", str(FIXTURES / "taxonomy.json"),
        ))
        self.assertEqual(result, 0, stderr)
        rows = {row["id"]: row for row in self.read_tsv("search_videos.tsv")}
        self.assertEqual(rows["breakout"]["medium"], "second")
        self.assertEqual(rows["breakout"]["framing"], "reason")
        self.assertEqual(rows["tiny"]["medium"], "story")
        self.assertEqual(rows["tiny"]["framing"], "other")
        self.assertEqual(rows["medium"]["medium"], "other")


class FetchTests(ProjectTests):
    """Patch subprocess, clock, and network calls through the installed fetch module."""

    def test_search_merges_ranks_without_duplicates(self):
        """Keep skipped ranks and record additional query hits for each video."""
        raw = (FIXTURES / "search.json").read_text(encoding="utf-8")
        # An explicit executable bypasses both discovery checks.
        with mock.patch.object(cli.shutil, "which") as which, \
                mock.patch("ytr.fetch.subprocess.run", return_value=mock.Mock(stdout=raw)) as run:
            for name in ("first", "first", "second"):
                code, _, stderr = self.cli("search", name, "Walter White", "--n", "5",
                                           globals_=("--ytdlp", "/fake/yt-dlp"))
                self.assertEqual(code, 0, stderr)
            self.assertEqual(run.call_args.args[0], ["/fake/yt-dlp", "--flat-playlist", "-J",
                                                    "ytsearch5:Walter White"])
        which.assert_not_called()

        index = json.loads((self.project / "flat_all.json").read_text(encoding="utf-8"))
        self.assertEqual(len(index["vids"]), 4)
        self.assertEqual(index["hits"]["breakout"], ["first#1", "second#1"])
        self.assertEqual(index["hits"]["tiny"], ["first#3", "second#3"])
        self.assertEqual(index["hits"]["unknown"], ["first#5", "second#5"])
        self.assertEqual((self.project / "search" / "first.json").read_text(encoding="utf-8"), raw)

    def test_search_skips_playlists_and_channels(self):
        """Keep video entries only; playlists in search results would fail in meta on every run."""
        index = fetch.merge_search({}, "q", [
            {"id": "vid1", "ie_key": "Youtube", "url": "https://www.youtube.com/watch?v=vid1"},
            {"id": "PLabc", "ie_key": "YoutubeTab", "url": "https://www.youtube.com/playlist?list=PLabc"},
            {"id": "vid2", "url": "https://www.youtube.com/watch?v=vid2"},
        ])
        self.assertEqual(sorted(index["vids"]), ["vid1", "vid2"])
        self.assertEqual(index["hits"]["vid2"], ["q#3"])

    def test_recent_search_url(self):
        """Retain the double-encoded sort filter and encode the query."""
        args = fetch.search_args("yt-dlp", "Walter & friends/é", 17, recent=True)
        self.assertEqual(args[:-1], ["yt-dlp", "--flat-playlist", "-J", "--playlist-end", "17"])
        self.assertIn("search_query=Walter+%26+friends%2F%C3%A9", args[-1])
        self.assertIn("sp=CAI%253D", args[-1])
        self.assertEqual(parse_qs(urlsplit(args[-1]).query)["search_query"], ["Walter & friends/é"])

    def test_meta_batches_skip_existing_and_resume(self):
        """Skip saved and short videos, keep unknown durations, and verify the projection."""
        self.put_json("flat_all.json", {"vids": {
            "breakout": {"duration": 300}, "exact": {"duration": 240}, "short": {"duration": 239},
            "unknown": {}, "null": {"duration": None},
        }})
        self.copy_fixture("search_meta.jsonl", "meta/existing.jsonl")
        batches = []

        def popen(args, *, stdout):
            """Read each batch and send valid projected rows to its JSONL file."""
            self.assertEqual(args[:-1], [
                "test-yt-dlp", "--skip-download", "--ignore-errors", "--no-warnings", "--print",
                "%(.{id,title,upload_date,view_count,like_count,comment_count,duration,channel,"
                "channel_id,uploader_id,channel_follower_count,tags})j", "-a",
            ])
            urls = Path(args[-1]).read_text(encoding="utf-8").splitlines()
            batches.append(urls)
            for url in urls:
                video_id = parse_qs(urlsplit(url).query)["v"][0]
                stdout.write((json.dumps({"id": video_id}) + "\n").encode())
            return mock.Mock(returncode=0, **{"poll.return_value": 0})

        with mock.patch("ytr.fetch.subprocess.Popen", side_effect=popen) as run:
            code, stdout, stderr = self.cli("meta", "--workers", "2", globals_=("--ytdlp", "test-yt-dlp"))
            self.assertEqual(code, 0, stderr)
            self.assertIn("Metadata 3/3", stdout)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(sorted(map(len, batches)), [1, 2])
            self.assertCountEqual([url for batch in batches for url in batch], [
                "https://www.youtube.com/watch?v=exact", "https://www.youtube.com/watch?v=unknown",
                "https://www.youtube.com/watch?v=null",
            ])
            code, stdout, stderr = self.cli("meta")
            self.assertEqual(code, 0, stderr)
            self.assertIn("Metadata 0/0", stdout)
            self.assertEqual(run.call_count, 2)
        self.assertEqual(len(list((self.project / "meta").glob("*.jsonl"))), 3)
        self.assertEqual(list((self.project / "meta").glob("batches-*")), [])

    def test_meta_reports_progress_and_retains_partial_rows(self):
        """Show the saved count at 30 seconds and retry just the missing ID."""
        self.put_json("flat_all.json", {"vids": {"saved": {}, "missing": {}}})

        def popen(args, *, stdout):
            """Save one row and simulate a worker that exits after a failed video."""
            stdout.write(b'{"id":"saved"}\n{"id":"missing"')
            return mock.Mock(returncode=1, **{"poll.side_effect": [None, 1, 1]})

        with mock.patch("ytr.fetch.subprocess.Popen", side_effect=popen), \
                mock.patch("ytr.fetch.time.monotonic", side_effect=[0.0, 30.0, 30.0]), \
                mock.patch("ytr.fetch.time.sleep"):
            code, stdout, stderr = self.cli("meta", "--workers", "1")
        # A partial fetch is a warning (deleted videos fail every run), so the exit code is 0.
        self.assertEqual(code, 0)
        self.assertEqual(stdout.splitlines(), ["Metadata 0/2", "Metadata 1/2", "Metadata 1/2"])
        self.assertIn("retry missing IDs", stderr)
        self.assertEqual(fetch.pending_meta(self.project, 4), ["missing"])

    def test_channels_normalize_targets_and_warn(self):
        """Use the Videos tab for every supported target form."""
        raw = (FIXTURES / "channel_small.json").read_text(encoding="utf-8")
        targets = ("@Essayist", "UCexample", "https://www.youtube.com/@Another/shorts?feature=share")
        # Make argv assertions independent of where yt-dlp is installed on the test host.
        with mock.patch.object(cli.shutil, "which", return_value="/on-path/yt-dlp"), \
                mock.patch("ytr.fetch.subprocess.run", return_value=mock.Mock(stdout=raw)) as run:
            code, _, stderr = self.cli("channels", *targets, "--limit", "10")
        self.assertEqual(code, 0)
        self.assertEqual(stderr.count("7 videos of at least 4 minutes"), 3)
        self.assertEqual([call.args[0] for call in run.call_args_list], [
            ["yt-dlp", "--flat-playlist", "-J", "--playlist-end", "10", url] for url in (
                "https://www.youtube.com/@Essayist/videos", "https://www.youtube.com/channel/UCexample/videos",
                "https://www.youtube.com/@Another/videos",
            )
        ])
        self.assertEqual({path.name for path in (self.project / "channels").glob("*")},
                         {"Essayist.json", "UCexample.json", "Another.json"})

    def test_comments_and_subtitle_arguments(self):
        """Use the requested extractor settings, and try subtitle languages one at a time."""
        # Keep the bare executable name in these argv checks.
        with mock.patch.object(cli.shutil, "which", return_value="/on-path/yt-dlp"), \
                mock.patch("ytr.fetch.subprocess.run", return_value=mock.Mock(returncode=0)) as run:
            self.assertEqual(self.cli("comments", "breakout", "--max", "33")[0], 0)
            # No .vtt appears in this mock, so every language is tried and the command fails.
            code, _, stderr = self.cli("subs", "breakout")
            self.assertEqual(code, 1)
            self.assertIn("no English subtitles", stderr)
        root = self.project.resolve()
        calls = [call.args[0] for call in run.call_args_list]
        self.assertEqual(calls[0], [
            "yt-dlp", "--skip-download", "--no-warnings", "--write-comments", "--extractor-args",
            "youtube:comment_sort=top;max_comments=33,33,0,0",
            "-o", str(root / "comments/%(id)s.%(ext)s"), "https://www.youtube.com/watch?v=breakout"])
        self.assertEqual([c[c.index("--sub-langs") + 1] for c in calls[1:]], ["en-orig", "en", "en.*"])
        self.assertEqual(calls[1], [
            "yt-dlp", "--skip-download", "--no-warnings", "--write-auto-subs", "--write-subs",
            "--sub-langs", "en-orig", "--sub-format", "vtt", "-o", str(root / "subs/%(id)s.%(ext)s"),
            "https://www.youtube.com/watch?v=breakout"])

    def test_subs_stop_at_first_track(self):
        """Stop asking once a track exists for the video."""
        subs = self.project / "subs"

        def fake_run(args, **kwargs):
            """Pretend yt-dlp saved the original-language auto track."""
            subs.mkdir(parents=True, exist_ok=True)
            (subs / "breakout.en-orig.vtt").write_text("WEBVTT\n", encoding="utf-8")
            return mock.Mock(returncode=0)

        with mock.patch("ytr.fetch.subprocess.run", side_effect=fake_run) as run:
            self.assertEqual(self.cli("subs", "breakout")[0], 0)
        self.assertEqual(run.call_count, 1)

    def test_autocomplete_expand_and_merge(self):
        """Query all letters and keep saved expansions during a later base query."""
        self.put_json("autocomplete.json", {"previous": {"": ["keep"]}, "café": {"": ["old"]}})
        queries = []

        def urlopen(request, *, timeout):
            """Return one UTF-8 or Latin-1 suggestion for each captured request."""
            self.assertEqual(timeout, 20)
            self.assertEqual(request.header_items(), [("User-agent", "Mozilla/5.0 (yt-research)")])
            url = urlsplit(request.full_url)
            self.assertEqual((url.netloc, url.path), ("suggestqueries.google.com", "/complete/search"))
            params = parse_qs(url.query)
            self.assertEqual({param: params[param] for param in ("client", "ds", "hl", "gl")},
                             {"client": ["firefox"], "ds": ["yt"], "hl": ["fr"], "gl": ["ca"]})
            query = params["q"][0]
            queries.append(query)
            encoding = "latin-1" if query.endswith(" é") or len(queries) == 2 else "utf-8"
            return io.BytesIO(json.dumps([query, [f"{query} essai"]], ensure_ascii=False).encode(encoding))

        with mock.patch("ytr.fetch.urllib.request.urlopen", side_effect=urlopen), \
                mock.patch("ytr.fetch.time.sleep") as sleep:
            code, _, stderr = self.cli("autocomplete", "café", "--expand", "--hl", "fr", "--gl", "ca")
            self.assertEqual(code, 0, stderr)
            self.assertEqual(sleep.call_args_list, [mock.call(0.2)] * 26)
            code, _, stderr = self.cli("autocomplete", "café", "new seed é", "--hl", "fr", "--gl", "ca")
            self.assertEqual(code, 0, stderr)

        expected_queries = ["café"] + [f"café {chr(letter)}" for letter in range(ord("a"), ord("z") + 1)]
        self.assertEqual(queries, [*expected_queries, "café", "new seed é"])
        stored = json.loads((self.project / "autocomplete.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["previous"], {"": ["keep"]})
        self.assertEqual(len(stored["café"]), 27)
        self.assertEqual(stored["café"]["a"], ["café a essai"])
        self.assertEqual(stored["café"]["z"], ["café z essai"])
        self.assertEqual(stored["new seed é"], {"": ["new seed é essai"]})

    def test_autocomplete_retains_completed_queries_after_failure(self):
        """Keep the base response when a later letter request fails."""
        responses = [io.BytesIO(b'["idea", ["idea essay"]]'), URLError("connection lost")]
        with mock.patch("ytr.fetch.urllib.request.urlopen", side_effect=responses), \
                mock.patch("ytr.fetch.time.sleep"):
            code, _, stderr = self.cli("autocomplete", "idea", "--expand")
        self.assertEqual(code, 1)
        self.assertIn("connection lost", stderr)
        stored = json.loads((self.project / "autocomplete.json").read_text(encoding="utf-8"))
        self.assertEqual(stored, {"idea": {"": ["idea essay"]}})


class AnalysisTests(ProjectTests):
    """Check report contents and behavior on fixture and empty projects."""

    def test_search_dedup_breakouts_and_queries(self):
        """Keep one row per qualified video and use the first query name in groups."""
        self.copy_fixture("search_meta.jsonl", "meta/source.jsonl")
        ids = ("breakout", "tiny", "edge", "medium", "extra")
        self.put_json("flat_all.json", {"hits": {
            video_id: [f"first#{rank}", f"second#{rank}"] for rank, video_id in enumerate(ids, 1)
        }})
        code, stdout, stderr = self.cli("analyze", "search")
        self.assertEqual(code, 0, stderr)
        rows = {row["id"]: row for row in self.read_tsv("search_videos.tsv")}
        self.assertEqual(len(self.read_tsv("search_videos.tsv")), 5)
        self.assertCountEqual(rows, ids)
        self.assertEqual(rows["breakout"]["queries"], "first#1;second#1")
        age = (datetime.date.today() - datetime.date(2026, 12, 5)).days
        self.assertEqual(rows["breakout"]["age_days"], str(age))
        self.assertEqual(rows["medium"]["age_days"], "")
        self.assertIn("| first | 5 |", stdout)
        breakout_table = stdout.split("### Breakouts", 1)[1].split("### Fastest", 1)[0]
        self.assertIn("Good Channel", breakout_table)
        self.assertIn(r"Walter White \| Why", breakout_table)
        self.assertNotIn("Wrong Count", breakout_table)
        self.assertNotIn("Below Threshold", breakout_table)
        self.assertEqual(stdout, (self.project / "out/search_tables.md").read_text(encoding="utf-8"))

    def test_search_min_minutes_override(self):
        """Apply the analysis duration cutoff independently of the fetch."""
        self.copy_fixture("search_meta.jsonl", "meta/source.jsonl")
        self.assertEqual(self.cli("analyze", "search", "--min-minutes", "0")[0], 0)
        self.assertIn("short", {row["id"] for row in self.read_tsv("search_videos.tsv")})

    def test_channel_median_outlier_and_minimum(self):
        """Use a fractional median and exclude the channel with seven long videos."""
        self.copy_fixture("channel_large.json", "channels/large.json")
        self.copy_fixture("channel_small.json", "channels/small.json")
        code, stdout, stderr = self.cli("analyze", "channels")
        self.assertEqual(code, 0, stderr)
        rows = self.read_tsv("channel_videos.tsv")
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(row["channel"] == "Large catalogue" for row in rows))
        self.assertEqual(rows[0]["channel_median"], "1000.5")
        self.assertEqual(float(rows[0]["outlier"]), round(4200 / 1000.5, 2))
        self.assertEqual(rows[1]["rank_recent"], "2")
        table = stdout.split("### Biggest outliers", 1)[1]
        self.assertIn("Why Walter White", table)
        self.assertNotIn("Why Jesse Pinkman", table)
        self.assertEqual(stdout, (self.project / "out/channel_tables.md").read_text(encoding="utf-8"))

        self.assertEqual(self.cli("analyze", "channels", "--min-videos", "7")[0], 0)
        self.assertEqual(len(self.read_tsv("channel_videos.tsv")), 15)

    def test_comment_themes_and_top_n(self):
        """Exclude replies, export the top two, and count themes across all roots."""
        self.copy_fixture("breakout.info.json", "comments/breakout.info.json")
        code, stdout, stderr = self.cli("analyze", "comments", "--top", "2")
        self.assertEqual(code, 0, stderr)
        rows = self.read_tsv("top_comments.tsv")
        self.assertEqual([row["likes"] for row in rows], ["80", "40"])
        self.assertEqual(rows[1]["comment"], "Well done. Rewatch again.")
        self.assertEqual(rows[1]["video_id"], "breakout")
        self.assertIn("| me/relate | 1 | 25.0% | 80 |", stdout)
        self.assertIn("| request | 1 | 25.0% | 2 |", stdout)
        self.assertIn("| philosophy | 1 | 25.0% | 2 |", stdout)
        self.assertIn("| villain/evil | 0 | 0.0% | 0 |", stdout)
        self.assertEqual(stdout, (self.project / "out/comment_tables.md").read_text(encoding="utf-8"))

    def test_openings_track_preference_and_metadata_fallback(self):
        """Prefer English originals and fill metadata fields from the saved info JSON."""
        self.copy_fixture("rolling.vtt", "subs/breakout.en-orig.vtt")
        for language in ("en", "en-GB", "en-en", "es"):
            self.copy_fixture("manual.vtt", f"subs/breakout.{language}.vtt")
        self.copy_fixture("manual.vtt", "subs/other.es.vtt")
        self.copy_fixture("breakout.info.json", "comments/breakout.info.json")
        self.copy_fixture("search_meta.jsonl", "meta/source.jsonl")
        code, stdout, stderr = self.cli("analyze", "openings", "--seconds", "10")
        self.assertEqual(code, 0, stderr)
        rows = self.read_tsv("openings.tsv")
        self.assertEqual([row["video_id"] for row in rows], ["breakout", "other"])
        self.assertEqual(rows[0]["opening"], "Hello everyone and welcome to episode 38 of Analyzing Evil, where")
        self.assertEqual(rows[0]["views"], "7250")
        self.assertEqual(rows[1]["views"], "")
        self.assertIn(r"## Walter White \| Why · Good Channel · 7,250 views · 8.0 min", stdout)
        self.assertIn("## other", stdout)
        self.assertEqual(stdout, (self.project / "out/openings.md").read_text(encoding="utf-8"))

        (self.project / "meta/source.jsonl").write_text('{"id":"breakout","title":"Projected"}\n', encoding="utf-8")
        self.assertEqual(self.cli("analyze", "openings")[0], 0)
        row = self.read_tsv("openings.tsv")[0]
        self.assertEqual((row["title"], row["channel"], row["views"], row["minutes"]),
                         ("Projected", "Test channel", "4000", "8.3"))

    def test_empty_projects_write_report_headers(self):
        """Create usable report files when no fetches have run."""
        reports = {
            "search": "search_videos.tsv", "channels": "channel_videos.tsv",
            "comments": "top_comments.tsv", "openings": "openings.tsv",
        }
        for command, filename in reports.items():
            with self.subTest(command=command):
                code, stdout, stderr = self.cli("analyze", command)
                self.assertEqual(code, 0, stderr)
                self.assertTrue(stdout)
                self.assertTrue((self.project / "out" / filename).read_text(encoding="utf-8").strip())
                self.assertEqual(self.read_tsv(filename), [])


class CaptionTests(unittest.TestCase):
    """Check timed rolling captions and cue-based manual captions."""

    def test_rolling_sample(self):
        """Emit the sample words once, then test a cutoff at an inline timestamp."""
        text = (FIXTURES / "rolling.vtt").read_text(encoding="utf-8")
        # The source has a one-space payload line immediately before the first caption.
        text = text.replace("\nHello <", "\n \nHello <", 1)
        self.assertEqual(vtt.opening_text(text, 75), EXPECTED_OPENING)
        self.assertEqual(vtt.opening_text(text, 9.129), "Hello everyone and welcome to episode 38")

    def test_manual_sample(self):
        """Decode entities, remove styling, skip adjacent repeats, and stop at the cutoff."""
        text = (FIXTURES / "manual.vtt").read_text(encoding="utf-8")
        self.assertEqual(vtt.opening_text(text, 6), "Two & two. Opening line. Next line.")
        self.assertEqual(vtt.opening_text(text.replace("\n", "\r\n"), 3), "Two & two. Opening line.")


class CLITests(ProjectTests):
    """Check the installed Python entry point and how the CLI launches yt-dlp."""

    def test_ytdlp_uses_path_first(self):
        """Keep the default command name when it resolves on PATH."""
        with mock.patch.object(cli.shutil, "which", return_value="/on-path/yt-dlp") as which, \
                mock.patch("ytr.fetch.subprocess.run", return_value=mock.Mock(stdout='{"entries": []}')) as run:
            code, _, stderr = self.cli("search", "sample", "video essays")
        self.assertEqual(code, 0, stderr)
        which.assert_called_once_with("yt-dlp")
        self.assertEqual(run.call_args.args[0], ["yt-dlp", "--flat-playlist", "-J", "ytsearch40:video essays"])

    def test_ytdlp_uses_executable_next_to_python(self):
        """Use the interpreter's sibling executable when PATH has no yt-dlp."""
        executable = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp"
        sibling = str(Path(sys.executable).with_name(executable))
        with mock.patch.object(cli.shutil, "which", side_effect=[None, sibling]) as which, \
                mock.patch("ytr.fetch.subprocess.run", return_value=mock.Mock(stdout='{"entries": []}')) as run:
            code, _, stderr = self.cli("search", "sample", "video essays")
        self.assertEqual(code, 0, stderr)
        self.assertEqual(which.call_args_list, [mock.call("yt-dlp"), mock.call(sibling)])
        self.assertEqual(run.call_args.args[0], [sibling, "--flat-playlist", "-J", "ytsearch40:video essays"])

    def test_ytdlp_uses_python_module_without_an_executable(self):
        """Pass the module prefix as separate arguments and show it in errors."""
        error = subprocess.CalledProcessError(2, cmd=[sys.executable, "-m", "yt_dlp"])
        with mock.patch.object(cli.shutil, "which", return_value=None), \
                mock.patch("ytr.fetch.subprocess.run", side_effect=error) as run:
            code, _, stderr = self.cli("search", "sample", "video essays")
        self.assertEqual(code, 1)
        self.assertEqual(run.call_args.args[0], [
            sys.executable, "-m", "yt_dlp", "--flat-playlist", "-J", "ytsearch40:video essays",
        ])
        self.assertIn(" -m yt_dlp exited with status 2", stderr)

    def test_all_help_commands_exit_without_project(self):
        """Run the top-level, fetch, and nested analyze help via python -m ytr."""
        commands = [(), ("analyze",)]
        commands.extend((name,) for name in ("search", "meta", "channels", "comments", "subs",
                                             "autocomplete", "status"))
        commands.extend(("analyze", name) for name in ("search", "channels", "comments", "openings"))
        for command in commands:
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, "-m", "ytr", *command, "--help"],
                                        capture_output=True, encoding="utf-8")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage:", result.stdout)

    def test_cli_requires_project_for_actions(self):
        """Reject a module invocation without a project directory."""
        result = subprocess.run([sys.executable, "-m", "ytr", "status"],
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--project", result.stderr)

    def test_status_creates_empty_project_and_counts_inputs(self):
        """Run status via the module with an empty project, then add fixtures."""
        command = [sys.executable, "-m", "ytr", "--project", str(self.project), "status"]
        result = subprocess.run(command, capture_output=True, encoding="utf-8")
        labels = ("Searches", "Unique videos", "Meta rows", "Channels", "Comment files",
                  "Subtitle files", "Autocomplete seeds")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [f"{label}: 0" for label in labels])
        self.assertTrue(self.project.is_dir())
        self.copy_fixture("search.json", "search/first.json")
        self.copy_fixture("search_meta.jsonl", "meta/source.jsonl")
        self.copy_fixture("channel_large.json", "channels/large.json")
        self.copy_fixture("breakout.info.json", "comments/breakout.info.json")
        self.copy_fixture("rolling.vtt", "subs/breakout.en-orig.vtt")
        self.put_json("flat_all.json", {"vids": {"breakout": {}, "tiny": {}}})
        self.put_json("autocomplete.json", {"café": {"": []}})
        code, stdout, stderr = self.cli("status")
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stdout.splitlines(), [f"{label}: {count}" for label, count in
                                              zip(labels, (1, 2, 7, 1, 1, 1, 1))])
