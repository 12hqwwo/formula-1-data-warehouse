# Evaluation

30 graded questions (`questions.yaml`) and 10 questions for tuning the prompt
(`dev_questions.yaml`). Never tune the prompt, the notes or the grader to the graded
questions.

## What the set is, and is not

The prompt, the knowledge notes and the questions come from the same project, so a
score does not show how the agent does on questions from elsewhere.

- Four refusal questions (refuse-01, 02, 03 and 05) test rules written in the prompt.
- Four dev questions share a template with a test question: dev-01 with sql-01,
  dev-02 with sql-03, dev-04 with sql-16 and dev-05 with sql-10.

## Run

The database must be loaded and the notes indexed again after they change. Set
`READER_DSN` and `GEMINI_API_KEY` in `.env`. In a local DSN, replace the
`change-me-reader` placeholder with your `READER_PASSWORD`.

```powershell
.venv\Scripts\python.exe eval\crosscheck.py
.venv\Scripts\python.exe eval\run.py --set dev --delay 10
.venv\Scripts\python.exe eval\run.py --set test --delay 10
```

`crosscheck.py` compares the gold SQL with answers computed from the CSV files.

`run.py` saves every answer in `runs/<set>-<model>.jsonl` and resumes there. An answer
is asked again when the question, the model, the code, the notes, the SQL, the data
or `pyproject.toml` changed. The score is printed only when all questions are
answered; exit code 2 means the run is not complete.

Sampling is not fixed, so answers and scores can differ between runs.

## Before publishing a score

The grader is code. It checks that the values or phrases are present, so an answer
that negates them, or lists many names or numbers, can pass, and a correct answer in
unusual words can fail.

Freeze the code first. Publish the first complete test run. If you run again, report
every complete run.

1. A person reads **all 30** saved answers, not only the wrong ones.
2. Publish the automatic score as printed, in the form "x/30".
3. Report manual overrides separately: question id, automatic grade, manual grade and
   the reason. Do not edit the saved answers.
4. State the model and the run dates from the summary file.
5. Copy the final test run into `eval/results/` and commit it. `runs/` is ignored by
   git. It holds one file per set and model, and unchanged code reuses the saved
   answers. So before running again, copy the finished run to `results/` under its own
   name, then delete its files in `runs/`.

```powershell
New-Item -ItemType Directory -Force eval\results
Copy-Item eval\runs\test-*.jsonl, eval\runs\test-*.summary.json eval\results\
```
