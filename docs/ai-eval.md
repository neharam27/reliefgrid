# AI evaluation

*Written by `backend/ai/eval/report.py` from `backend/ai/eval/results/*.json`. Do not edit by hand.*

Every message in `backend/ai/eval/dataset.jsonl` has the answer a careful person would give:
the place, the needs, who is vulnerable, how many people, the water level and whether it is spam.
`run_eval.py` sends each message through the real pipeline (extract, locate, embed, score) and
compares. Nothing here touches the database.

## Results

Latest run shown in the charts: **llama3.1:8b + fake embeddings**, 330 messages.

| Score | keyword rules + fake embeddings | keyword rules + fastembed embeddings | llama3.1:8b + fake embeddings |
| --- | --- | --- | --- |
| Needs found | 0.929 | 0.929 | 0.773 |
| Vulnerable people | 0.938 | 0.938 | 0.942 |
| Spam | 1.000 | 1.000 | 0.959 |
| People count | 0.949 | 0.949 | 0.925 |
| Water level | 0.925 | 0.925 | 0.895 |
| Location | 0.993 | 0.993 | 0.993 |
| Urgency | 0.909 | 0.909 | 0.849 |
| Critical recall | 0.864 | 0.864 | 0.907 |
| Duplicates (pair F1) | 0.766 | 0.742 | 0.021 |

![Scores by field](media/ai-eval-fields.png)

Two cautions about the columns. The keyword rules were written while looking at this
set, so their scores are the best they will ever look. And the model's first run, which left every
field except three optional in the schema, found almost nothing (needs F1 0.04 on 50 messages): a
small model told only to fit the schema leaves optional fields out. Listing every field as required
fixed it. That first run is kept in `results/history/`. A column that says "fake embeddings" scores
duplicates by the words in each reader's summary, not their meaning, which is why the model scores
0.02 there. What is embedded is the reader's English summary and the place, not the raw message.


### Urgency

Urgency is never the model's decision. It comes from ten fixed rules (`ai/urgency_rules.py`) applied
to what was extracted, so a missed need or vulnerable person is what lowers it.
Under-triage (the pipeline said less urgent than it should be) happened in
**5.4%** of real requests.

![Urgency confusion](media/ai-eval-urgency.png)

### Needs, one at a time

| Need | Precision | Recall | F1 | Labelled |
| --- | --- | --- | --- | --- |
| evacuation | 0.97 | 0.58 | 0.72 | 52 |
| food | 0.74 | 1.00 | 0.85 | 73 |
| medical | 0.86 | 1.00 | 0.93 | 64 |
| rescue | 0.65 | 0.87 | 0.75 | 71 |
| shelter | 0.73 | 0.80 | 0.76 | 59 |
| water | 0.44 | 0.96 | 0.61 | 49 |

### By language

| Language | Messages | Needs F1 | Location accuracy |
| --- | --- | --- | --- |
| en | 119 | 0.88 | 0.98 |
| ta | 72 | 0.85 | 1.00 |
| tanglish | 103 | 0.60 | 1.00 |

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

| Run | Precision | Recall | F1 at 0.90 | Best F1 on any cut-off scored |
| --- | --- | --- | --- | --- |
| keyword rules + fake embeddings | 0.75 | 0.78 | 0.766 | 0.795 (at 0.95) |
| keyword rules + fastembed embeddings | 0.71 | 0.78 | 0.742 | 0.777 (at 0.95) |
| llama3.1:8b + fake embeddings | 1.00 | 0.01 | 0.021 | 0.265 (at 0.60) |

The last column picks the best cut-off after seeing these answers, so it flatters every run alike.

![Duplicate cut-off](media/ai-eval-dedup.png)

### Speed and cost

| Run | Median per message | 95th percentile | Cost per 1,000 messages |
| --- | --- | --- | --- |
| keyword rules + fake embeddings | 9 ms | 18 ms | free |
| keyword rules + fastembed embeddings | 12 ms | 18 ms | free |
| llama3.1:8b + fake embeddings | 24683 ms | 46930 ms | free |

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
uv run python -m ai.eval.run_eval --provider openai --embedder fake
uv run python -m ai.eval.report                   # this page and the charts
uv run python -m ai.eval.run_eval --limit 50 --check   # what CI runs
```

A run with `--provider anthropic` or `openai` makes one paid call per message and refuses to start
without `--confirm-paid`.
