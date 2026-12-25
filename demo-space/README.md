---
title: BTD Transcribe
emoji: 🎙️
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: 6.34.0
python_version: "3.12"
app_file: app.py
pinned: false
startup_duration_timeout: 1h
suggested_hardware: zero-a10g
short_description: One recording in, a week of emails out
---

# BTD Transcribe

Turns a talk, podcast, video or sermon into a recap email, five weekday emails, social posts and the best quotes.

## Settings (Space secrets)

| Name | Needed | What it does |
|---|---|---|
| `AI_GATEWAY_API_KEY` | Yes | Writing and checking |
| `OPENROUTER_API_KEY` | Yes | Speech to text |
| `ACCESS_CODES` | For pilots | Comma separated codes that unlock full recordings and the whole week |

Set `ENGINE` to `gpu` to run open models on the free shared GPU. No keys are needed and nothing is billed.
Set `SHOWCASE` to `true` so visitors only see the examples, and making a week needs an access code.
`CONTACT_URL` is where that button leads: an `https://` form or a `mailto:` link.

Optional variables: `PUBLIC_SPEECH` (`api` or `zerogpu`), `PUBLIC_MAX_MINUTES`, `PUBLIC_DAILY_KITS`,
`VISITOR_DAILY_KITS`, `PILOT_MAX_MINUTES`, `PILOT_DAILY_KITS`, `WRITER_MODEL`, `CHECKER_MODEL`.

Daily caps are stored in `/data` when the Space has persistent storage. Without it they reset on restart,
so also set a spending limit at both AI providers.
