# AI evaluation

*Written by `backend/ai/eval/report.py` from `backend/ai/eval/results/*.json`. Do not edit by hand.*

Every message in `backend/ai/eval/dataset.jsonl` has the answer a careful person would give:
the place, the needs, who is vulnerable, how many people, the water level and whether it is spam.
`run_eval.py` sends each message through the real pipeline (extract, locate, embed, score) and
compares. Nothing here touches the database.

## Results

Latest run shown in the charts: **fake + fake embeddings**, 330 messages.

| Score | fake + fake embeddings |
| --- | --- |
| Needs found | 0.929 |
| Vulnerable people | 0.938 |
| Spam | 1.000 |
| People count | 0.949 |
| Water level | 0.925 |
| Location | 0.993 |
| Urgency | 0.909 |
| Critical recall | 0.864 |
| Duplicates (pair F1) | 0.766 |

![Scores by field](media/ai-eval-fields.png)

### A language model on a sample

The same 50 messages (a fixed slice of the set), read two ways. The model's own run is in
`results/`, and the details of how it was run are in [results.md](results.md). The duplicate score
uses the fake embedder in every column, so it does not measure the model: it compares the
summaries each reader wrote, which is why it is 1.000 for one and 0.000 for the other.

| Score | keyword rules | llama3.1:8b (this machine) |
| --- | --- | --- |
| Needs found | 0.950 | 0.746 |
| Vulnerable people | 0.985 | 0.985 |
| Spam | 1.000 | 1.000 |
| People count | 0.954 | 0.907 |
| Water level | 0.884 | 0.861 |
| Location | 1.000 | 1.000 |
| Urgency | 0.940 | 0.860 |
| Critical recall | 0.850 | 0.900 |
| Duplicates (pair F1) | 1.000 | 0.000 |

| Reader | Median per message | 95th percentile | Messages that failed |
| --- | --- | --- | --- |
| keyword rules | 0.0 s | 0.0 s | 0 |
| llama3.1:8b (this machine) | 23.4 s | 36.2 s | 0 |

Two cautions. The keyword rules were written while looking at this set, so their scores are
the best they will ever look. And the model's first run, which left every field except three
optional in the schema, found almost nothing (needs F1 0.04): a small model told only to fit
the schema leaves optional fields out. Listing every field as required fixed it. That first run is
kept in `results/history/`.

### Urgency

Urgency is never the model's decision. It comes from ten fixed rules (`ai/urgency_rules.py`) applied
to what was extracted, so a missed need or vulnerable person is what lowers it.
Under-triage (the pipeline said less urgent than it should be) happened in
**9.5%** of real requests.

![Urgency confusion](media/ai-eval-urgency.png)

### Needs, one at a time

| Need | Precision | Recall | F1 | Labelled |
| --- | --- | --- | --- | --- |
| evacuation | 1.00 | 0.58 | 0.73 | 52 |
| food | 1.00 | 0.97 | 0.99 | 73 |
| medical | 1.00 | 0.98 | 0.99 | 64 |
| rescue | 1.00 | 0.76 | 0.86 | 71 |
| shelter | 1.00 | 1.00 | 1.00 | 59 |
| water | 1.00 | 0.86 | 0.92 | 49 |

### By language

| Language | Messages | Needs F1 | Location accuracy |
| --- | --- | --- | --- |
| en | 119 | 0.90 | 0.98 |
| ta | 72 | 0.99 | 1.00 |
| tanglish | 103 | 0.91 | 1.00 |

### Confidence

![Calibration](media/ai-eval-calibration.png)

### Duplicates

Two reports count as one incident when they are within 500 m and their summaries are at least as
similar as the cut-off. Every message in this set names a neighbourhood and has no map pin, and a
neighbourhood puts every report at one point, so the cut-off scored is the stricter one the
pipeline applies to such reports (0.90). Two map pins need only
0.85, and one caller's own repeats too; this set has neither, so those are not measured here.
Scored on every pair of generated messages
(92 pairs really are the same incident).

![Duplicate cut-off](media/ai-eval-dedup.png)

### Speed and cost

| Run | Median per message | 95th percentile | Cost per 1,000 messages |
| --- | --- | --- | --- |
| fake + fake embeddings | 9 ms | 18 ms | free |

Time is for extract, locate, embed and score, without the queue or database. The cost is an
estimate from the prompt's length (4 characters a token, 200 tokens an answer) at the prices passed
to `run_eval` as `--input-price` and `--output-price`.

## The data

330 messages: 134 English, 114 Tanglish,
82 Tamil script. About 11% are spam or chain messages. 46 incidents are told
two to four times in different words and languages.

- **Seeds** (`seeds.py`): 67 messages written one at a time to be difficult, among them paraphrases that
  share no words with the keyword baseline, a request that is really a thank-you, two places in one
  message, injection attempts, and messages with no place.
- **Generated** (`generate.py`): templates filled from fixed parameters, so each label is known
  from how the message was made. Different incidents never share place, needs and who is there,
  so a "duplicate" label is never a coin toss.
- A random sample of 60 generated messages was checked against its labels by the AI coding assistant
  that built the set. It found one ambiguous phrase (an elderly person who "cannot walk", not labelled
  as disabled), which was reworded. **No person has reviewed the labels**, and the seeds were written
  by the same assistant, so treat the set as synthetic and unreviewed.

## Read this before trusting a number

- **The fake provider is not a language model.** It is keyword rules that make CI and the demo work
  without a key. Its spam rules and phrasing were written while looking at this dataset, so its
  scores here are a regression guard, not a claim about quality.
  `baseline_fake.json` fails the build if a score drops by more than 0.02.
- The generated messages are cleaner than real ones. Real messages have typos, mixed scripts and
  half sentences that templates do not produce, so expect lower scores on real traffic.
- The fake embedder hashes character trigrams. It cannot tell two incidents in one street apart as well
  as a real embedding model, so its duplicate precision is low. Run with `--embedder fastembed`
  for the number that matters.
- Only one language model has been scored, and only on a slice (see above). Anthropic's own API
  was not: it needs paid credits. The real embedding model (fastembed) was not run either.

## Reproduce

```powershell
cd backend
uv run python -m ai.eval.generate                 # rebuild dataset.jsonl (deterministic)
uv run python -m ai.eval.run_eval --provider fake --embedder fake
uv run python -m ai.eval.report                   # this page and the charts
uv run python -m ai.eval.run_eval --limit 50 --check   # what CI runs
```

A run with `--provider anthropic` or `openai` makes one paid call per message and refuses to start
without `--confirm-paid`.
