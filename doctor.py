import base64, datetime, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

DEPRECATIONS = "https://console.groq.com/docs/deprecations.md"
GROQ_API = "https://api.groq.com/openai/v1"
EXTENSIONS = (".py", ".js", ".jsx", ".ts", ".tsx", ".json", ".yml", ".yaml", ".toml", ".env.example")
SKIP_DIRS = {"node_modules", "venv", ".venv", "dist", "build", "site-packages"}
SKIP_FILES = {"doctor.json", "package-lock.json"}


def http(url, token=None, data=None, method=None):
    headers = {"User-Agent": "repo-doctor", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read().decode("utf-8")


def gh(path, data=None, method=None):
    return json.loads(http("https://api.github.com" + path, os.environ["GH_PAT"], data, method))


def groq(path, data=None):
    return json.loads(http(GROQ_API + path, os.environ["GROQ_API_KEY"], data))


def parse_deprecations(markdown):
    found = {}
    for line in markdown.splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not re.fullmatch(r"\d\d/\d\d/\d\d", cells[1]):
            continue
        date = datetime.datetime.strptime(cells[1], "%m/%d/%y").date()
        options = [o.strip(" `") for o in re.split(r",| or ", cells[2])]
        options = [o for o in options if re.fullmatch(r"[\w./-]+", o)]
        found.setdefault(cells[0], (date, options))

    def current(model, seen):
        # If a suggested replacement is itself retired, follow its replacements.
        if model not in found:
            return [model]
        if model in seen:
            return []
        return [m for option in found[model][1] for m in current(option, seen | {model})]

    return {model: (date, list(dict.fromkeys(m for o in options for m in current(o, {model}))))
            for model, (date, options) in found.items()}


def model_pattern(model):
    # Matches the bare ID and the "groq/<id>" form, but not longer IDs that contain it.
    return re.compile(r"(?:(?<![\w./-])|(?<=groq/))" + re.escape(model) + r"(?![\w/-]|\.\w)")


def read_file(repo, path, ref):
    info = gh(f"/repos/{repo}/contents/{urllib.parse.quote(path)}?ref={urllib.parse.quote(ref)}")
    return base64.b64decode(info["content"]).decode("utf-8"), info["sha"]


def check(rule, text):
    kind, value = rule["type"], rule.get("value")
    if kind == "contains":
        return value.lower() in text.lower()
    if kind == "not_contains":
        return value.lower() not in text.lower()
    if kind == "max_chars":
        return len(text) <= value
    if kind == "json":
        try:
            json.loads(text)
            return True
        except ValueError:
            return False
    raise ValueError(f"unknown rule type: {kind}")


def score(model, tests):
    passed, seconds, tokens = 0, 0.0, 0
    for test in tests:
        messages = [{"role": "user", "content": test["prompt"]}]
        if test.get("system"):
            messages.insert(0, {"role": "system", "content": test["system"]})
        start = time.time()
        try:
            res = groq("/chat/completions", {"model": model, "messages": messages})
            text = res["choices"][0]["message"]["content"] or ""
            tokens += res.get("usage", {}).get("total_tokens", 0)
            passed += all(check(r, text) for r in test["rules"])
        except urllib.error.HTTPError as err:
            print(f"  {model}: HTTP {err.code}")
        seconds += time.time() - start
        time.sleep(float(os.environ.get("TEST_PAUSE", "2")))
    return {"model": model, "passed": passed, "total": len(tests),
            "latency": seconds / len(tests), "tokens": tokens}


def scorecard(rows):
    lines = ["| Candidate | Passed | Avg latency | Tokens |", "|---|---|---|---|"]
    lines += [f"| `{r['model']}` | {r['passed']}/{r['total']} | {r['latency']:.2f}s | {r['tokens']} |"
              for r in rows]
    return "\n".join(lines)


def upsert_issue(repo, title, body):
    # Includes closed issues, so closing one tells the doctor to stop.
    for page in range(1, 6):
        issues = gh(f"/repos/{repo}/issues?state=all&per_page=100&page={page}")
        for issue in issues:
            if issue["title"] == title:
                if issue["state"] == "open" and issue["body"] != body:
                    gh(f"/repos/{repo}/issues/{issue['number']}", {"body": body}, "PATCH")
                return
        if len(issues) < 100:
            break
    print("  Opened", gh(f"/repos/{repo}/issues", {"title": title, "body": body})["html_url"])


def open_pr(repo, base, model, new_model, paths, body):
    branch = "repo-doctor/" + re.sub(r"[^\w-]+", "-", model)
    owner = repo.split("/")[0]
    if gh(f"/repos/{repo}/pulls?state=all&head={owner}:{branch}"):
        print("  PR already exists for", model)
        return
    try:
        sha = gh(f"/repos/{repo}/git/ref/heads/{base}")["object"]["sha"]
        gh(f"/repos/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha})
    except urllib.error.HTTPError as err:
        if err.code != 422:  # branch left over from a failed run
            raise
    for path in paths:
        text, file_sha = read_file(repo, path, branch)
        updated = model_pattern(model).sub(lambda _: new_model, text)
        if updated == text:
            continue
        gh(f"/repos/{repo}/contents/{urllib.parse.quote(path)}", {
            "message": f"fix: replace retired model {model} in {path}",
            "content": base64.b64encode(updated.encode("utf-8")).decode(),
            "sha": file_sha, "branch": branch}, "PUT")
    pr = gh(f"/repos/{repo}/pulls", {"title": f"fix: replace {model} with {new_model}",
                                     "head": branch, "base": base, "body": body})
    print("  Opened", pr["html_url"])


def scan(repo, base, deprecated):
    tree = gh(f"/repos/{repo}/git/trees/{base}?recursive=1")["tree"]
    files = {}
    for item in tree:
        path = item["path"]
        parts = path.split("/")
        if (item["type"] != "blob" or item.get("size", 0) > 200_000
                or not path.endswith(EXTENSIONS) or parts[-1] in SKIP_FILES
                or SKIP_DIRS & set(parts[:-1])):
            continue
        try:
            files[path] = read_file(repo, path, base)[0]
        except UnicodeDecodeError:
            continue
    if not any("groq" in text.lower() for text in files.values()):
        return {}, tree
    hits = {}
    for model in deprecated:
        pattern = model_pattern(model)
        for path, text in files.items():
            for number, line in enumerate(text.split("\n"), 1):
                if pattern.search(line):
                    hits.setdefault(model, []).append((path, number))
    return hits, tree


def diagnose(repo, base, deprecated, live, dry_run):
    hits, tree = scan(repo, base, deprecated)
    if not hits:
        print("  healthy")
        return 0
    tests = []
    if any(item["path"] == "doctor.json" for item in tree):
        tests = json.loads(read_file(repo, "doctor.json", base)[0]).get("tests", [])
    for model, places in hits.items():
        date, options = deprecated[model]
        status = "retired" if date <= datetime.date.today() else "retires"
        where = "\n".join(f"- `{p}` line {n}" for p, n in places)
        rows = [score(m, tests) for m in options if m in live and m not in deprecated] if tests else []
        rows.sort(key=lambda r: (-r["passed"], r["latency"]))
        body = f"Groq lists `{model}` as {status} on {date} (free and developer tiers).\n\n{where}\n\n"
        body += f"Suggested by Groq: {', '.join(options) or 'none'}\n\n"
        body += scorecard(rows) if rows else "No tests run. Add `doctor.json` to get a scorecard and a fix PR."
        print(f"  {model} {status} {date}: {len(places)} place(s)")
        if dry_run:
            print(body)
        elif rows and rows[0]["passed"] == rows[0]["total"]:
            paths = sorted({p for p, _ in places})
            open_pr(repo, base, model, rows[0]["model"], paths, body)
        else:
            upsert_issue(repo, f"repo-doctor: {model} {status} on {date}", body)
    return len(hits)


def main():
    dry_run = os.environ.get("DRY_RUN", "false").lower() == "true"
    deprecated = parse_deprecations(http(DEPRECATIONS))
    if not deprecated:
        sys.exit("Could not read the deprecation table. Groq may have changed the page.")
    live = {m["id"] for m in groq("/models")["data"]}

    wanted = os.environ.get("REPOS") or os.environ.get("GITHUB_REPOSITORY", "")
    if wanted == "all":
        repos = []
        for page in range(1, 6):
            batch = gh(f"/user/repos?affiliation=owner&visibility=public&per_page=100&page={page}")
            repos += [r for r in batch if not r["fork"] and not r["archived"]
                      and r["name"] not in ["repo-doctor"] + os.environ.get("SKIP_REPOS", "").split(",")]
            if len(batch) < 100:
                break
    else:
        repos = [gh(f"/repos/{name.strip()}") for name in wanted.split(",") if name.strip()]

    problems, failures = 0, []
    for r in repos:
        print(r["full_name"])
        try:
            problems += diagnose(r["full_name"], r["default_branch"], deprecated, live, dry_run)
        except Exception as err:
            print("  FAILED:", err)
            failures.append(r["full_name"])
    print(f"\nScanned {len(repos)} repos, found {problems} model problem(s).")
    if failures:
        sys.exit("Failed: " + ", ".join(failures))


if __name__ == "__main__":
    main()