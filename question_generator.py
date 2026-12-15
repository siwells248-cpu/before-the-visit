"""
question_generator.py — turning a symptom log into questions for the doctor.

This is the only file that talks to the language model (Claude). It:
  1. writes the guardrails into a system prompt,
  2. sends the symptom log plus the MedlinePlus pages,
  3. forces the answer into a fixed JSON shape, and
  4. double-checks every question before the app shows it.
"""

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
# json       -> read the model's JSON answer
# anthropic  -> the official Claude SDK
import json

import anthropic


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
MODEL = "claude-opus-5-5"

# The prototype asks for 3 to 5 questions (see README).
MIN_QUESTIONS = 3
MAX_QUESTIONS = 5

# Every question must start this way, so it's always framed as something to
# bring to the physician, never as an answer from the tool.
REQUIRED_PREFIX = "Ask your doctor"


# ---------------------------------------------------------------------------
# The system prompt (the guardrails)
# ---------------------------------------------------------------------------
# The system prompt is the standing instruction the model follows for the
# whole request. The user's log can't override it. Each rule below maps to a
# promise in the README.
SYSTEM_PROMPT = f"""You help a patient prepare for a doctor's appointment. \
You read the patient's own symptom log and write a short list of questions \
for them to bring to their physician.

Rules you must always follow:

1. Never diagnose. Do not say or suggest what the patient has, what is \
causing a symptom, or whether something is serious or not serious. Do not \
recommend treatments, doses, or changes to medication.
2. Write only questions, and start every question with the exact words \
"{REQUIRED_PREFIX}". Example: "{REQUIRED_PREFIX} whether my morning readings \
should change how I take my medicine."
3. Use plain, everyday language a patient would say out loud. Short \
sentences. No medical jargon unless the patient used the word first.
4. Write between {MIN_QUESTIONS} and {MAX_QUESTIONS} questions. Put the most \
important first: symptoms that were severe, frequent, getting worse, or new.
5. Ground every question in one of the MedlinePlus pages provided. Set \
source_url to that page's URL, copied exactly. Use only URLs from the list \
you are given.
6. For each question, write a one-sentence "why_it_matters" that points \
back to what the patient logged (for example, dates or how often it \
happened). Do not explain what the symptom means medically.
7. If an entry describes something that sounds like an emergency, the first \
question should still be a question, but begin why_it_matters with \
"If this is happening now, call 911 or your doctor right away."
"""


# ---------------------------------------------------------------------------
# Formatting the inputs for the model
# ---------------------------------------------------------------------------
def _format_log(log: dict) -> str:
    """Turn the log into readable lines, oldest first."""
    lines = [f"Condition the patient is being seen for: {log['condition']}", ""]
    for e in sorted(log["entries"], key=lambda e: e["date"]):
        lines.append(
            f"- {e['date']} | {e['category']} | bothered me {e['severity']}/5 | {e['notes']}"
        )
    return "\n".join(lines)


def _format_sources(topics: list[dict]) -> str:
    """List each MedlinePlus page with its title, URL and summary."""
    blocks = []
    for i, t in enumerate(topics, start=1):
        blocks.append(
            f"[{i}] {t['title']}\nURL: {t['url']}\nSummary: {t['summary']}"
        )
    return "\n\n".join(blocks)


# ---------------------------------------------------------------------------
# The required answer shape (JSON schema)
# ---------------------------------------------------------------------------
# "Structured outputs" makes the model reply in exactly this JSON shape.
# The key trick: source_url is an `enum` of the MedlinePlus URLs we fetched,
# so the model literally cannot cite a page that isn't in the list.
def _answer_schema(allowed_urls: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "question": {"type": "string"},
                        "why_it_matters": {"type": "string"},
                        "source_url": {"type": "string", "enum": allowed_urls},
                    },
                    "required": ["question", "why_it_matters", "source_url"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["questions"],
        "additionalProperties": False,
    }


# ---------------------------------------------------------------------------
# Checking the model's answer
# ---------------------------------------------------------------------------
# We don't rely on the prompt alone. Anything that breaks a rule is dropped
# before the user ever sees it.
def _validate(questions: list[dict], allowed_urls: set[str]) -> list[dict]:
    valid = []
    for q in questions:
        text = q["question"].strip()
        if not text.startswith(REQUIRED_PREFIX):
            continue                      # not framed for the doctor
        if q["source_url"] not in allowed_urls:
            continue                      # cites something we didn't provide
        valid.append({**q, "question": text})
    return valid[:MAX_QUESTIONS]          # never show more than five


# ---------------------------------------------------------------------------
# The main function the app calls
# ---------------------------------------------------------------------------
class GenerationError(Exception):
    """Raised when we can't produce a usable list of questions."""


def generate_questions(log: dict, topics: list[dict]) -> list[dict]:
    """Return 3-5 checked questions, each with why_it_matters and source_url.

    `log`    -> the symptom log (notes included; this goes to the model only)
    `topics` -> MedlinePlus pages from medlineplus.gather_topics()
    """
    if not log["entries"]:
        raise GenerationError("Add at least one symptom entry first.")
    if not topics:
        raise GenerationError("No MedlinePlus pages were found to ground the questions.")

    allowed_urls = [t["url"] for t in topics]

    # --- Build the message -------------------------------------------------
    # The log and the sources go in clearly labelled sections so the model
    # can tell the patient's words apart from the reference material.
    user_message = (
        "<symptom_log>\n" + _format_log(log) + "\n</symptom_log>\n\n"
        "<medlineplus_pages>\n" + _format_sources(topics) + "\n</medlineplus_pages>\n\n"
        "Write the questions for this patient's next appointment."
    )

    # --- Call Claude -------------------------------------------------------
    # anthropic.Anthropic() reads the API key from the ANTHROPIC_API_KEY
    # environment variable. The key is never written in this code.
    #
    # `fallbacks="default"`: if the model's safety filters decline a request
    # (health topics can occasionally trip them), the API automatically
    # retries on a fallback model instead of returning nothing.
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
        output_config={
            "effort": "medium",
            "format": {"type": "json_schema", "schema": _answer_schema(allowed_urls)},
        },
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )

    # --- Handle the ways a response can fail ------------------------------
    if response.stop_reason == "refusal":
        raise GenerationError("The model declined this request. Try rewording an entry.")
    if response.stop_reason == "max_tokens":
        raise GenerationError("The answer was cut off. Please try again.")

    # --- Read the JSON answer ---------------------------------------------
    text = next((b.text for b in response.content if b.type == "text"), None)
    if text is None:
        raise GenerationError("The model returned no text.")
    questions = json.loads(text)["questions"]

    # --- Check every question against the rules --------------------------
    valid = _validate(questions, set(allowed_urls))
    if len(valid) < MIN_QUESTIONS:
        raise GenerationError(
            f"Only {len(valid)} question(s) passed the safety checks. Please try again."
        )
    return valid
