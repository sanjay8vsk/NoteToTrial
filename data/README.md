# data/

Local working data. **Everything in these folders is ignored by git and must never be committed.**

**Synthetic data only.** This version of NoteToTrial must never contain real patient data.

Data flows in one direction:

```
raw/  ──►  extracted/  ──►  normalized/
```

| Folder | Contains | Written by | Rule |
|---|---|---|---|
| `raw/` | Source data exactly as received: Synthea output, synthetic notes, downloaded trial records (`raw/trials/`) | Ingestion steps only | Never modified after it's written |
| `extracted/` | Facts found by the NLP pipeline, each with the note ID, character span and text it came from | NLP extraction | Can be deleted and regenerated from `raw/` |
| `normalized/` | Extracted facts mapped to standard codes | Normalization | Can be deleted and regenerated from `extracted/` |

Why keep them apart: if extracted output overwrote or mixed with the source text, you could no
longer check whether a fact was really in the note.

Why ignore even synthetic data: generated data is large and can be regenerated with a fixed seed,
and the habit of never committing data protects against committing real data by mistake.

Small hand-made files used by tests go in `tests/fixtures/`, not here.
