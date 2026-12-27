# BTD Transcribe

One recording in, a checked week of emails out.

- `prompts/` wording given to the AI
- `demo-space/` the Hugging Face Space: `app.py` (web server), `pipeline/` (the work), `static/` (the page)
- `evals/` compare speech and writing models on real recordings
- `web/` the full product, later

## Run it here

    cd demo-space
    py -m uv venv --python 3.12 .venv
    py -m uv pip install --python .venv/Scripts/python.exe -r requirements-dev.txt
    py -m uv run --no-project --env-file ../.env --python .venv/Scripts/python.exe app.py

Tests: `python -m pytest`, then `python tests/browser_check.py <folder for screenshots>`, `tests/showcase_check.py` and `tests/codes_check.py` the same way (they use Edge). None cost money.
