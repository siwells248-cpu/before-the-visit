# Before the Visit

**An open-source tool that helps patients walk into appointments with the questions that actually matter.**

> Status: early prototype. Built with synthetic data only. Not medical advice.

---

## The problem

Most of us have been there. The doctor asks how you're doing, and you say "I feel fine."

Not because it's true, but because the visit is short and whatever happened three weeks ago is already fuzzy. I almost always need a list before an appointment. When I don't make one, I don't know what to ask.

Physicians feel it from the other side. Their time is limited, and a patient who walks in with clear concerns is easier to help than one they have to pull information out of.

Too many people leave appointments feeling rushed or dejected, like they have no answers and no one cares. Before the Visit is meant to change where that conversation starts.

## What it does

1. **Log symptoms between visits.** A few seconds per entry. What you noticed, when, and how much it bothered you.
2. **Get ready before the appointment.** The tool reads your notes and generates a short list of plain-language questions to bring in, with the most important first.
3. **See where each question comes from.** Every question links to the MedlinePlus health topic page it was grounded in, so you're working from real information and not a model's best guess.

## What it does not do

**It does not diagnose.** It never tells you what's wrong with you. Every output is framed as something to bring to your physician, like "Ask your doctor whether..." The goal is a better conversation with your doctor, not a replacement for one.

## Your data stays with you

Symptom logs are stored locally, on your own machine. Nothing is sent to an account or a company database. The only outside calls are:

- a keyword lookup to MedlinePlus (the condition and general topic terms, never your notes)
- the language model call that turns your notes into questions

Moving that model call to a local model is on the roadmap so that nothing leaves the device.

## Starting focus: diabetes and metabolic conditions

Metabolic conditions involve a lot to track between visits, and early changes are easy to dismiss as normal. That makes them a good place to prove the idea before expanding.

## How it works

```
Symptom log (local file)
        │
        ▼
MedlinePlus Health Topics web service ──► relevant topic pages
        │
        ▼
Language model, with guardrails:
  - no diagnosis
  - questions only, plain language
  - every question tied to a source page
        │
        ▼
3 to 5 questions to bring to your appointment
```

| File | What it does |
|---|---|
| `app.py` | The Streamlit interface: log tab and "Before my visit" tab |
| `symptom_store.py` | Saves and loads the log as JSON in `data/` (git-ignored); builds the MedlinePlus search terms from fixed categories only |
| `medlineplus.py` | Queries the MedlinePlus Health Topics web service and parses the XML |
| `question_generator.py` | Calls the Claude API with the guardrail prompt, then checks every question before it's shown |
| `sample_data/` | Three synthetic diabetes logs |

**Data source:** [MedlinePlus Health Topics web service](https://medlineplus.gov/about/developers/webservices/) from the U.S. National Library of Medicine.

Health information in this tool is from [MedlinePlus.gov](https://medlineplus.gov). MedlinePlus does not endorse this project.

## Running it locally

Requires Python 3.10+ and an [Anthropic API key](https://console.anthropic.com/).

```bash
git clone https://github.com/siwells248-cpu/before-the-visit.git
cd before-the-visit
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # then open .env and paste in your API key
streamlit run app.py
```

`.env` is git-ignored, so your key is never committed. Only `.env.example`, which holds a placeholder, is in the repository.

Pick a sample log from the sidebar to try it without entering anything. Your own entries are saved to `data/symptom_log.json`, which is git-ignored.

All sample data in `/sample_data` is synthetic. Do not commit real health information to this repository.

## Roadmap

- [x] Prototype: symptom log, MedlinePlus grounding, question generation
- [ ] Appointment reminders a week before each visit
- [ ] Physician review of generated questions
- [ ] Open evaluation set for whether generated questions are accurate and useful
- [ ] Local model option so no data leaves the device
- [ ] Patient portal integration through FHIR and [MedlinePlus Connect](https://medlineplus.gov/medlineplus-connect/), so physicians can see a patient's concerns before the visit

## Why I'm building this

I build AI systems that take human input and evaluate it reliably, including an article pitch review system that processed about 1,000 submissions in its first month. Before that, I was a finance partner in pharma. This project combines both with something I've experienced as a patient: walking out of an appointment wishing I'd asked something else.

## License

MIT. See [LICENSE](LICENSE).

---

*Before the Visit is a patient preparation tool. It does not provide medical advice, diagnosis, or treatment. Always talk to a qualified health professional about your health.*
