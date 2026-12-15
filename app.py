"""
app.py — the Before the Visit prototype (Streamlit).

Run with:  streamlit run app.py

The app has two tabs:
  1. "Symptom log"     -> add, view and delete entries (saved locally)
  2. "Before my visit" -> look up MedlinePlus pages, then generate questions

The heavy lifting lives in three small modules:
  symptom_store.py      -> the local JSON log
  medlineplus.py        -> the MedlinePlus lookup
  question_generator.py -> the Claude call and its guardrails
"""

# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------
import os
from datetime import date

import requests
import streamlit as st
from dotenv import load_dotenv

import medlineplus
import question_generator
import symptom_store as store


# ---------------------------------------------------------------------------
# Load the API key from .env
# ---------------------------------------------------------------------------
# load_dotenv() reads the .env file in this folder (if there is one) and puts
# ANTHROPIC_API_KEY into the environment, where the Claude SDK looks for it.
# .env is git-ignored, so the key stays on this machine. A key that's already
# set in the terminal takes priority over the file.
load_dotenv()


# ---------------------------------------------------------------------------
# Page setup
# ---------------------------------------------------------------------------
# Must be the first Streamlit call. Sets the browser tab title and layout.
st.set_page_config(page_title="Before the Visit", page_icon="📝", layout="centered")

st.title("Before the Visit")
st.caption(
    "Log symptoms between visits, then get a short list of questions to bring "
    "to your appointment. **This tool does not diagnose and is not medical advice.**"
)


# ---------------------------------------------------------------------------
# Cached MedlinePlus lookup
# ---------------------------------------------------------------------------
# Streamlit re-runs this whole file every time the user clicks something.
# @st.cache_data remembers the result for each set of terms for a day, so
# we don't keep hitting MedlinePlus with the same search.
@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def cached_topics(terms: tuple[str, ...]) -> list[dict]:
    return medlineplus.gather_topics(list(terms))


# ---------------------------------------------------------------------------
# Sidebar: choose which log to work with
# ---------------------------------------------------------------------------
# "My log" is the user's own file in /data. The sample logs are synthetic
# and read-only, so people can try the app without entering anything.
with st.sidebar:
    st.header("Log")
    sources = {"My log": store.USER_LOG_PATH, **store.list_sample_logs()}
    choice = st.selectbox("Which log?", list(sources))
    log_path = sources[choice]
    is_sample = choice != "My log"

    if is_sample:
        st.info("Sample logs are synthetic and read-only.")
    else:
        st.caption("Saved only on this computer, in `data/symptom_log.json`.")

# Load the chosen log from disk on every run (it's a small file).
log = store.load_log(log_path)


# ---------------------------------------------------------------------------
# Sidebar: the condition this visit is about
# ---------------------------------------------------------------------------
# Picked from a fixed list so it's always a general term, safe to send to
# MedlinePlus. Changing it on "My log" saves straight away.
with st.sidebar:
    current = log["condition"] if log["condition"] in store.CONDITIONS else store.CONDITIONS[0]
    condition = st.selectbox(
        "Condition",
        store.CONDITIONS,
        index=store.CONDITIONS.index(current),
        disabled=is_sample,
    )
    if not is_sample and condition != log["condition"]:
        log["condition"] = condition
        store.save_log(log)


# ---------------------------------------------------------------------------
# The two tabs
# ---------------------------------------------------------------------------
log_tab, visit_tab = st.tabs(["Symptom log", "Before my visit"])


# ---------------------------------------------------------------------------
# Tab 1a: add a new entry
# ---------------------------------------------------------------------------
# A form groups the inputs so nothing is saved until the user presses "Save".
# clear_on_submit empties the boxes afterwards, ready for the next entry.
with log_tab:
    if not is_sample:
        with st.form("new_entry", clear_on_submit=True):
            st.subheader("Add an entry")
            entry_date = st.date_input("When?", value=date.today(), max_value=date.today())
            category = st.selectbox("What kind of symptom?", list(store.SYMPTOM_CATEGORIES))
            severity = st.slider(
                "How much did it bother you?", 1, 5, 3,
                help="1 = barely noticed, 5 = really bothered me",
            )
            notes = st.text_area(
                "What did you notice?",
                placeholder="e.g. Woke up shaky around 3am, felt better after juice.",
            )
            if st.form_submit_button("Save entry"):
                store.add_entry(log, entry_date.isoformat(), category, severity, notes)
                store.save_log(log)
                st.success("Saved.")


# ---------------------------------------------------------------------------
# Tab 1b: show existing entries, newest first
# ---------------------------------------------------------------------------
# Each entry sits in a collapsible box. On "My log" each one has a delete
# button. Deleting re-saves the file and re-runs the page.
with log_tab:
    st.subheader(f"Entries ({len(log['entries'])})")
    if not log["entries"]:
        st.write("No entries yet.")

    for entry in sorted(log["entries"], key=lambda e: e["date"], reverse=True):
        label = f"{entry['date']} · {entry['category']} · {entry['severity']}/5"
        with st.expander(label):
            st.write(entry["notes"] or "_No notes_")
            if not is_sample and st.button("Delete", key=f"del_{entry['id']}"):
                store.delete_entry(log, entry["id"])
                store.save_log(log)
                st.rerun()


# ---------------------------------------------------------------------------
# Tab 2a: what gets sent where
# ---------------------------------------------------------------------------
# We show the exact MedlinePlus search terms before anything is sent, so the
# user can see their notes aren't in it.
with visit_tab:
    terms = store.search_terms_for(log)

    st.subheader("Get ready for your appointment")
    st.markdown(
        "**Sent to MedlinePlus (search terms only):** "
        + ", ".join(f"`{t}`" for t in terms)
    )
    st.caption(
        "Your notes are never sent to MedlinePlus. To write the questions, your log "
        "and the MedlinePlus pages are sent to the Claude API."
    )


# ---------------------------------------------------------------------------
# Tab 2b: the "Generate" button
# ---------------------------------------------------------------------------
# On click: (1) check the API key, (2) fetch MedlinePlus pages,
# (3) ask Claude for questions. Results go into st.session_state so they
# stay on screen when Streamlit re-runs the page.
with visit_tab:
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    if not has_key:
        st.warning(
            "No API key found. Copy `.env.example` to `.env`, paste in your "
            "`ANTHROPIC_API_KEY`, and restart the app to generate questions."
        )

    if st.button("Generate my questions", type="primary",
                 disabled=not has_key or not log["entries"]):
        try:
            with st.spinner("Looking up MedlinePlus..."):
                topics = cached_topics(tuple(terms))
            with st.spinner("Writing your questions..."):
                questions = question_generator.generate_questions(log, topics)
            st.session_state["result"] = {"log": choice, "questions": questions, "topics": topics}
        except requests.RequestException:
            st.error("Couldn't reach MedlinePlus. Check your internet connection and try again.")
        except question_generator.GenerationError as err:
            st.error(str(err))
        except Exception as err:  # anthropic API errors, unexpected JSON, etc.
            st.error(f"Something went wrong while generating questions: {type(err).__name__}")


# ---------------------------------------------------------------------------
# Tab 2c: show the questions and their sources
# ---------------------------------------------------------------------------
# Each question links to the MedlinePlus page it came from. We look up the
# page title from the URL so the link text is readable.
with visit_tab:
    result = st.session_state.get("result")
    if result and result["log"] == choice:
        titles = {t["url"]: t["title"] for t in result["topics"]}

        st.markdown("### Questions to bring")
        for i, q in enumerate(result["questions"], start=1):
            st.markdown(f"**{i}. {q['question']}**")
            st.caption(q["why_it_matters"])
            st.markdown(f"Source: [{titles.get(q['source_url'], q['source_url'])}]({q['source_url']})")

        with st.expander("All MedlinePlus pages used"):
            for t in result["topics"]:
                st.markdown(f"- [{t['title']}]({t['url']})")


# ---------------------------------------------------------------------------
# Footer: attribution and disclaimer
# ---------------------------------------------------------------------------
# MedlinePlus asks for a text credit. We use text only, no MedlinePlus logo.
st.divider()
st.caption(
    "Health information in this tool is from [MedlinePlus.gov](https://medlineplus.gov). "
    "MedlinePlus does not endorse this project.\n\n"
    "Before the Visit is a patient preparation tool. It does not provide medical "
    "advice, diagnosis, or treatment. Always talk to a qualified health professional "
    "about your health."
)
