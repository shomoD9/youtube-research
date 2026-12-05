"""Read and write the project files used by cli.py, fetch.py, and analysis.py.

JSON snapshots use atomic replacement. Metadata workers write JSONL, so
readers can recover complete rows from a batch that stopped partway through.
"""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def read_object(path):
    """Read an object from a project whose file may not have been fetched yet."""
    try:
        return parse_object(path.read_text(encoding="utf-8"), path)
    except FileNotFoundError:
        return {}


def parse_object(text, source):
    """Reject invalid snapshots with the source name in the error."""
    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"{source} contains invalid JSON ({error.msg})") from error
    if not isinstance(value, dict):
        raise ValueError(f"{source} must contain a JSON object")
    return value


def write_text(path, text):
    """Replace a project file after writing its new contents beside it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(text)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_object(path, value):
    """Save a JSON snapshot with readable Unicode and stable insertion order."""
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def meta_files(project):
    """Return metadata batches in filename order for reproducible analysis."""
    return sorted((project / "meta").glob("*.jsonl"))


def meta_rows(paths):
    """Yield complete video records, skipping interrupted or invalid lines."""
    for path in paths:
        with path.open("rb") as stream:
            for line in stream:
                try:
                    row = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"]:
                    yield row
