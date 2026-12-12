import json
from pathlib import Path

CHANGES_DIR = Path("changes/")


def read_event_jsonl(root_path: Path = CHANGES_DIR) -> dict[str, list[dict]]:
    event_json_data: dict[str, list[dict]] = {}
    for events_file in sorted(root_path.glob("release-*/events.jsonl")):
        release = events_file.parent.name  # e.g. 'release-01_2026-11-25'
        events = []
        with events_file.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    event = json.loads(line)
                    events.append(event)
        event_json_data[release] = events
    return event_json_data





if __name__ == "__main__":
    events_by_release = read_event_jsonl()
    print([len(events) for events in events_by_release.values()])

