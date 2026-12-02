from dataclasses import replace

from policypilot.model import NormalizedRecord

TYPE_TO_PREFIX: dict[str, list[str]] = {
    "policy": ["POL"],
    "procedure": ["CPS-SOP", "DOP"],
    "work_instruction": ["WI", "JA", "SCR", "FAQ"],
    "memo": ["MEMO", "OB", "EML"],
    "minutes": ["CCC-MIN"],
    "report": ["IA", "CT", "QA-RPT", "RCSA", "VDD"],
    "customer_facing": ["LTR", "TERMS"],
    "training": ["TRN", "XLS", "PAGE"],
    "law": ["REG"],
}

PREFIX_TYPE: dict[str, str] = {p: t for t, ps in TYPE_TO_PREFIX.items() for p in ps}

_ORDER = sorted(PREFIX_TYPE, key=len, reverse=True)


def get_doc_type_from_id(doc_id: str) -> str | None:
    d = doc_id.strip()
    return next((PREFIX_TYPE[p] for p in _ORDER if d.startswith(p + "-")), None)


def number_regulations(records: list[NormalizedRecord]) -> list[NormalizedRecord]:
    new_records: list[NormalizedRecord] = []
    groups: dict[str, list[NormalizedRecord]] = {}
    for record in records:
        if record.file.source_system == "eCFR" and record.doc_id is not None:
            groups.setdefault(record.doc_id, []).append(record)
        else:
            new_records.append(record)

    for group in groups.values():
        for n, record in enumerate(sorted(group, key=lambda r: r.valid_from), start=1):
            new_records.append(replace(record, version=n))

    return new_records
