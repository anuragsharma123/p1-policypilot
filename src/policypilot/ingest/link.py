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
