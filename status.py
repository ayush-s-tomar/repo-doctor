import datetime, json, os, time, urllib.request

DEMOS = {
    "Portfolio": "https://ayush-s-tomar.vercel.app/",
    "AskMyDocs (app + database)": "https://intellect-docs-ai.vercel.app/api/health",
    "SalesAgent": "https://salesagent-theta.vercel.app/",
    "Resume Screener": "https://resume-screener-finetune.onrender.com/",
    "AgentLoop": "https://agentloop.onrender.com/",
    "StartupScope": "https://startupscope-q76d.onrender.com/",
}


def probe(url):
    error = ""
    for attempt in range(3):
        start = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "repo-doctor"})
            with urllib.request.urlopen(req, timeout=90) as res:
                res.read(1)
            return True, f"{time.time() - start:.1f}s"
        except Exception as err:
            error = str(getattr(err, "code", "") or getattr(err, "reason", err))
            if attempt < 2:
                time.sleep(float(os.environ.get("RETRY_PAUSE", "30")))
    return False, error


def open_issue(name, url, detail):
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GH_PAT"]
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "repo-doctor"}
    api = f"https://api.github.com/repos/{repo}/issues"
    title = f"Demo down: {name}"

    def call(address, data=None):
        req = urllib.request.Request(address, data=data, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as res:
            return json.loads(res.read())

    if any(i["title"] == title for i in call(api + "?state=open&per_page=100")):
        return
    body = f"{url} failed on two days in a row. Last error: {detail}"
    print("Opened", call(api, json.dumps({"title": title, "body": body}).encode())["html_url"])


def main():
    today = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)).date()
    try:
        with open("status.json", encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    rows, alerts = [], []
    for name, url in DEMOS.items():
        up, detail = probe(url)
        old = state.get(name, {"fails": 0, "date": ""})
        if up:
            fails = 0
        elif old["date"] == str(today):
            fails = old["fails"]
        elif old["date"] == str(today - datetime.timedelta(days=1)):
            fails = old["fails"] + 1
        else:
            fails = 1
        state[name] = {"fails": fails, "date": str(today)}
        rows.append(f"| [{name}]({url}) | {'Up' if up else 'DOWN'} | {detail} |")
        if fails >= 2:
            alerts.append((name, url, detail))
        print(name, "up" if up else "DOWN", detail)
    with open("STATUS.md", "w", encoding="utf-8") as f:
        f.write(f"# Demo status\n\nLast checked: {today} (IST). \"Up\" means the address responded; "
                "it does not prove every feature works.\n\n| Demo | State | Response time or error |\n|---|---|---|\n"
                + "\n".join(rows) + "\n")
    with open("status.json", "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    for alert in alerts:
        open_issue(*alert)


if __name__ == "__main__":
    main()
