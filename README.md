# Repo Doctor

[![repo-doctor](https://github.com/ayush-s-tomar/repo-doctor/actions/workflows/doctor.yml/badge.svg)](https://github.com/ayush-s-tomar/repo-doctor/actions/workflows/doctor.yml)

**Find retired Groq models in your code before your demo breaks.**

A GitHub Action that checks your files against Groq's deprecation list. It opens an issue,
or a pull request if a replacement passes your tests. It never merges.

```mermaid
flowchart LR
  A[Scan files] --> B{Retired or retiring model?}
  B -- No --> C[Do nothing]
  B -- Yes --> D{Replacement passes your tests?}
  D -- Yes --> E[Open pull request]
  D -- No tests or failing --> F[Open issue]
```

## Example finding

From its first dry run:

```text
llama-3.1-8b-instant retired 2026-08-16: 3 place(s)
- backend/ai_scorer.py line 10
- streamlit/streamlit_app.py line 40
- streamlit/streamlit_app.py line 42
Suggested by Groq: openai/gpt-oss-20b
```

## Quick start

1. Create a fine-grained token for your repo with read and write access to Contents,
   Issues and Pull requests (plus Workflows if model names appear in workflow files).
2. Add it as the `GH_PAT` secret, and your Groq key as `GROQ_API_KEY`.
3. Add `.github/workflows/doctor.yml`:

```yaml
name: repo-doctor
on:
  schedule:
    - cron: "30 3 * * *"   # 9:00 AM IST
  workflow_dispatch:
jobs:
  doctor:
    runs-on: ubuntu-latest
    steps:
      - uses: ayush-s-tomar/repo-doctor@v1
        with:
          github-token: ${{ secrets.GH_PAT }}
          groq-api-key: ${{ secrets.GROQ_API_KEY }}
          dry-run: "true"   # remove once the report looks right
```

## Inputs

| Input | Required | Default | Meaning |
|---|---|---|---|
| `github-token` | yes | | Token described above |
| `groq-api-key` | yes | | Groq API key |
| `repos` | no | current repo | `owner/name` list, or `all` your public repos |
| `dry-run` | no | `false` | Report in the log only |

With `repos: all`, set the `SKIP_REPOS` environment variable to a comma-separated list
of repo names to leave out.

## Get fix pull requests

Add `doctor.json` to the repo being checked:

```json
{"tests": [{"system": "Reply with JSON only.",
            "prompt": "Extract the name from: I am Asha.",
            "rules": [{"type": "json"}, {"type": "contains", "value": "Asha"}]}]}
```

Rule types: `contains`, `not_contains`, `json`, `max_chars`.

## Limits

- It also flags model names in comments, tests and price lists. Close those issues and
  they stay closed.
- It cannot see model names set in your host's environment variables.
- Passing tests do not prove the new model behaves the same. Review every pull request,
  including token limits.

## Roadmap

- Ignore comments, tests and price tables
- Test tool calling