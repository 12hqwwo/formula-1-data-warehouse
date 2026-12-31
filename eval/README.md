# Evaluation

30 graded questions (`questions.yaml`) and 10 questions for tuning the prompt
(`dev_questions.yaml`). Never tune the prompt, the notes or the grader to the graded
questions.

## Run

The database must be loaded and the notes indexed again after they change. Set
`READER_DSN` and `GEMINI_API_KEY` in `.env`.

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

## Before publishing a score

The grader is code. It checks that the values or phrases are present, so an answer
that negates them, or lists many names or numbers, can pass, and a correct answer in
unusual words can fail.

1. A person reads **all 30** saved answers, not only the wrong ones.
2. Publish the automatic score as printed, in the form "x/30".
3. Report manual overrides separately: question id, automatic grade, manual grade and
   the reason. Do not edit the saved answers.
4. State the model and the run dates from the summary file.
