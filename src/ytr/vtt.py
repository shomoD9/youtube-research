"""Turn YouTube WebVTT tracks into opening text for analysis.analyze_openings.

Rolling tracks identify new words with inline timestamps. Manual tracks
usually provide only a start time for each cue.
"""

import html
import re

TIMESTAMP = r"(?:\d{2,}:)?\d{2}:\d{2}\.\d{3}"
CUE_HEADER = re.compile(rf"^({TIMESTAMP})[ \t]+-->[ \t]+{TIMESTAMP}(?:[ \t]|$)")
INLINE_TIME = re.compile(rf"<({TIMESTAMP})>")
CLASS_TAG = re.compile(r"<c(?:\.[^>\s]+)*>")
TAG = re.compile(r"<[^>]+>")


def timestamp_seconds(timestamp):
    """Convert either WebVTT timestamp format to seconds."""
    parts = timestamp.split(":")
    minutes, seconds = parts[-2:]
    hours = int(parts[0]) if len(parts) == 3 else 0
    return hours * 3600 + int(minutes) * 60 + float(seconds)


def cue_lines(text):
    """Yield a start time and payload lines for each WebVTT cue."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    for block in re.split(r"\n{2,}", text):
        lines = block.splitlines()
        if not lines or re.match(r"^(?:WEBVTT|NOTE|STYLE|REGION)(?:\s|$)", lines[0]):
            continue
        # An optional cue ID can precede the timestamp header.
        for index, line in enumerate(lines[:2]):
            match = CUE_HEADER.match(line)
            if match:
                yield timestamp_seconds(match[1]), lines[index + 1:]
                break


def timed_text(line, cutoff):
    """Keep only the parts of a rolling line that start before the cutoff."""
    parts = INLINE_TIME.split(line)
    if len(parts) == 1:
        return ""
    # Text before the first inline timestamp starts at the cue start time.
    text = [parts[0]]
    for timestamp, segment in zip(parts[1::2], parts[2::2]):
        if timestamp_seconds(timestamp) >= cutoff:
            break
        text.append(segment)
    return "".join(text)


def opening_text(text, seconds):
    """Extract cue text before seconds and collapse whitespace and repeats."""
    cues = list(cue_lines(text))
    rolling = any(CLASS_TAG.search(line) for _, lines in cues for line in lines)
    result = []
    for start, lines in cues:
        if start >= seconds:
            continue
        for line in lines:
            if rolling:
                # Lines without inline times are repeats of the previous cue.
                line = timed_text(line, seconds)
            cleaned = " ".join(html.unescape(TAG.sub("", line)).split())
            if cleaned and (rolling or not result or result[-1] != cleaned):
                result.append(cleaned)
    return " ".join(result)
