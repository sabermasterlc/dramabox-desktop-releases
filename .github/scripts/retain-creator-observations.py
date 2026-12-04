"""Keep the most recent public observations for each author project."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

LIMIT = 100
FEED = Path("projects.json")
ARCHIVE_ROOT = Path("project-history")
PROJECT_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
ARCHIVE_NAME = re.compile(r"20\d{2}-(0[1-9]|1[0-2])\.json")


def observation_key(row):
    timestamp, fraction, offset = re.fullmatch(
        r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})",
        row["updatedAt"],
    ).groups()
    when = datetime.fromisoformat(timestamp + ("+00:00" if offset == "Z" else offset))
    nanoseconds = int((fraction or "").ljust(9, "0"))
    source = row["source"]
    if when.tzinfo is None or not isinstance(source, str):
        raise ValueError("Invalid observation time or source")
    return when.astimezone(timezone.utc), nanoseconds, source


def compact_feed(feed):
    if feed["version"] != 1 or not isinstance(feed["projects"], list):
        raise ValueError("Unsupported author project feed")

    seen_ids = set()
    deletions = set()
    old_count = 0
    kept_count = 0
    for project in feed["projects"]:
        project_id = project["id"]
        if not PROJECT_ID.fullmatch(project_id) or project_id in seen_ids:
            raise ValueError(f"Invalid or duplicate project ID: {project_id}")
        seen_ids.add(project_id)
        project_directory = ARCHIVE_ROOT / project_id
        paths = {
            file for file in project_directory.glob("*.json")
            if ARCHIVE_NAME.fullmatch(file.name)
        }
        for listed in project.get("historyFiles", []):
            file = Path(listed)
            if file.parent != project_directory or not ARCHIVE_NAME.fullmatch(file.name):
                raise ValueError(f"Archive does not belong to {project_id}: {listed}")
            paths.add(file)

        observations = {}
        for file in sorted(paths):
            archive = json.loads(file.read_bytes())
            if archive["version"] != 1 or archive["projectId"] != project_id:
                raise ValueError(f"Invalid archive for {project_id}: {file}")
            observations.update((observation_key(row), row) for row in archive["history"])
        metrics = project.get("metrics") or {}
        if all(isinstance(value, str) and value for value in (metrics.get("updatedAt"), metrics.get("source"))):
            observations[observation_key(metrics)] = metrics
        observations.update(
            (observation_key(row), row) for row in project.get("history", [])
        )
        recent = [observations[key] for key in sorted(observations)[-LIMIT:]]
        project["history"] = recent
        if recent:
            project["metrics"] = recent[-1]
        project.pop("historyFiles", None)
        deletions.update(paths)
        old_count += len(observations)
        kept_count += len(recent)
    return deletions, old_count, kept_count


def main():
    original = json.loads(FEED.read_bytes())
    feed = json.loads(FEED.read_bytes())
    deletions, old_count, kept_count = compact_feed(feed)
    if feed != original:
        temporary = FEED.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(feed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        temporary.replace(FEED)
    for file in sorted(deletions):
        file.unlink()
    print(
        f"{len(feed['projects'])} projects, {old_count} → {kept_count} unique "
        f"observations, {len(deletions)} archive files removed."
    )


if __name__ == "__main__":
    main()
