# Repo Doctor

Finds Groq models in your code that are retired or about to be, then opens an issue,
or a pull request if a replacement passes your tests. It never merges.

## Install

Add `GH_PAT` and `GROQ_API_KEY` as repository secrets, then add `.github/workflows/doctor.yml`:

```yaml
on:
  schedule:
    - cron: "30 16 * * *"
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

## Tests (`doctor.json` in the repo being checked)

```json
{"tests": [{"system": "Reply with JSON only.",
            "prompt": "Extract the name from: I am Asha.",
            "rules": [{"type": "json"}, {"type": "contains", "value": "Asha"}]}]}
```

Rule types: `contains`, `not_contains`, `json`, `max_chars`.

## Limits

Only model IDs written in files are found, not ones set in a host's environment variables.
A passing test shows the rules you wrote were met, not that the app behaves identically.