"""
symptom_store.py — saving and loading the symptom log.

Everything here stays on the user's own machine. The log is a plain JSON
file, so the user can open it, read it, back it up or delete it at any time.
No database, no account, no network calls in this file.
"""

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
# json     -> read and write the log file
# uuid     -> give every entry a unique id so we can delete one later
# Path     -> handle file paths the same way on Mac, Windows and Linux
import json
import uuid
from pathlib import Path


# ---------------------------------------------------------------------------
# Where files live
# ---------------------------------------------------------------------------
# The user's real log goes in /data. That folder is listed in .gitignore,
# so real health notes can never be committed to the repository by accident.
# Synthetic examples live in /sample_data and ARE committed.
PROJECT_DIR = Path(__file__).parent
USER_LOG_PATH = PROJECT_DIR / "data" / "symptom_log.json"
SAMPLE_DIR = PROJECT_DIR / "sample_data"


# ---------------------------------------------------------------------------
# Symptom categories
# ---------------------------------------------------------------------------
# Each entry is tagged with ONE category from this fixed list. The category
# (not the user's notes) is what we use to look things up on MedlinePlus.
#
# Left side:  what the user sees in the dropdown.
# Right side: the general search term sent to MedlinePlus.
#
# Because the right side is written by us ahead of time, nothing the user
# types can ever end up in the MedlinePlus request.
SYMPTOM_CATEGORIES = {
    "High blood sugar reading": "high blood sugar",
    "Low blood sugar / shaky or sweaty": "low blood sugar",
    "Very thirsty or urinating often": "diabetes symptoms",
    "Tired or low energy": "fatigue",
    "Blurry vision": "diabetic eye problems",
    "Numbness or tingling in hands/feet": "diabetic nerve problems",
    "Foot sore, cut or skin change": "diabetic foot",
    "Weight change": "weight control",
    "Medication side effect or question": "diabetes medicines",
    "Diet or eating question": "diabetic diet",
    "Mood, stress or sleep": "diabetes and mental health",
    "Other": None,  # "Other" adds no extra search term
}

# The conditions the prototype supports. The starting focus is diabetes and
# metabolic conditions (see README). Same rule: these are fixed search terms.
CONDITIONS = [
    "diabetes",
    "type 1 diabetes",
    "type 2 diabetes",
    "prediabetes",
    "metabolic syndrome",
]


# ---------------------------------------------------------------------------
# Reading a log file
# ---------------------------------------------------------------------------
def load_log(path: Path) -> dict:
    """Return the log stored at `path`, or an empty log if there isn't one.

    A log looks like:
        {"condition": "type 2 diabetes", "entries": [ {...}, {...} ]}
    """
    if not path.exists():
        return {"condition": CONDITIONS[0], "entries": []}

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Writing the user's log
# ---------------------------------------------------------------------------
def save_log(log: dict, path: Path = USER_LOG_PATH) -> None:
    """Write the whole log back to disk.

    We write to a temporary file first and then swap it in. If the app
    crashes halfway through writing, the old log is still intact.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(".tmp")
    with temp_path.open("w", encoding="utf-8") as f:
        json.dump(log, f, indent=2, ensure_ascii=False)
    temp_path.replace(path)


# ---------------------------------------------------------------------------
# Adding and removing entries
# ---------------------------------------------------------------------------
def add_entry(log: dict, date: str, category: str, severity: int, notes: str) -> dict:
    """Append one symptom entry to the log and return the updated log."""
    entry = {
        "id": uuid.uuid4().hex,   # random id, contains no personal information
        "date": date,              # "YYYY-MM-DD"
        "category": category,      # one of SYMPTOM_CATEGORIES
        "severity": severity,      # 1 (barely noticed) to 5 (really bothered me)
        "notes": notes.strip(),    # the user's own words; never sent to MedlinePlus
    }
    log["entries"].append(entry)
    return log


def delete_entry(log: dict, entry_id: str) -> dict:
    """Remove the entry with the given id and return the updated log."""
    log["entries"] = [e for e in log["entries"] if e["id"] != entry_id]
    return log


# ---------------------------------------------------------------------------
# Sample logs
# ---------------------------------------------------------------------------
def list_sample_logs() -> dict:
    """Return {display name: file path} for every synthetic sample log."""
    samples = {}
    for path in sorted(SAMPLE_DIR.glob("*.json")):
        # "type2_new_diagnosis.json" -> "Sample: type2 new diagnosis"
        samples[f"Sample: {path.stem.replace('_', ' ')}"] = path
    return samples


# ---------------------------------------------------------------------------
# Turning the log into search terms
# ---------------------------------------------------------------------------
def search_terms_for(log: dict) -> list[str]:
    """Build the list of MedlinePlus search terms for a log.

    This is the privacy boundary for MedlinePlus. It only ever returns:
      1. the condition (picked from CONDITIONS), and
      2. the fixed search term for each category the user logged.
    The user's free-text notes are never read here.
    """
    terms = [log["condition"]]
    for entry in log["entries"]:
        term = SYMPTOM_CATEGORIES.get(entry["category"])
        if term and term not in terms:
            terms.append(term)
    return terms
