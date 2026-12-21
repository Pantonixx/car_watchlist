import json, os, re, urllib.request, urllib.error

STATE_FILE = "cars_state.json"
TOPIC = os.environ.get("NTFY_TOPIC", "")
ERROR_THRESHOLD = 3  # consecutive failed checks before an error alert

def fetch_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "Accept-Language": "pl",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))

def fetch_all(api_url):
    cars, page = [], 1
    while True:
        sep = "&" if "?" in api_url else "?"
        data = fetch_json(f"{api_url}{sep}page={page}")["data"]
        cars += data["cars"]
        p = data.get("pagination", {})
        if not data["cars"] or page * p.get("per_page", 20) >= p.get("total", 0) or page >= 20:
            break
        page += 1
    return cars

def car_id(car):
    return car["url"].rstrip("/").split("/")[-1]

def describe(c):
    return " | ".join(x for x in [c["title"], c.get("subtitle", ""), " ".join(c.get("chips", []))] if x)

def notify(title, message, url, priority="high", tags="car"):
    if not TOPIC:
        print("NTFY_TOPIC not set, skipping notification")
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{TOPIC}", data=message[:3500].encode("utf-8"),
        headers={"Title": title.encode("utf-8"), "Click": url, "Priority": priority, "Tags": tags})
    urllib.request.urlopen(req, timeout=30)

def main():
    watch = json.load(open("cars_watchlist.json", encoding="utf-8"))
    try:
        state = json.load(open(STATE_FILE))
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}

    for w in watch:
        key, name = w["api_url"], w["name"]
        page_url = w.get("page_url", key)
        st = state.get(key) or {}
        st.setdefault("problems", 0)
        st.setdefault("notified", False)
        problem, new = None, {}
        try:
            cars = fetch_all(key)
            if w.get("title_regex"):
                cars = [c for c in cars if re.search(w["title_regex"], c["title"], re.I)]
            new = {car_id(c): {"title": c["title"], "subtitle": c.get("subtitle", ""),
                               "chips": c.get("chips", []), "url": c["url"]} for c in cars}
            if not new and st.get("cars"):
                problem = "The list came back empty (cars sold, or the feed changed?)"
        except urllib.error.HTTPError as e:
            problem = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError) as e:
            problem = f"Error: {e!r}"

        if problem:
            st["problems"] += 1
            print(f"[PROBLEM {st['problems']}] {name}: {problem}")
            if st["problems"] >= ERROR_THRESHOLD and not st["notified"]:
                notify("Check failed: " + name, problem, page_url, priority="default", tags="warning")
                st["notified"] = True
        else:
            st["problems"], st["notified"] = 0, False
            old = st.get("cars")
            print(f"[OK] {name}: {len(new)} cars")
            if old is None:
                print("     first run: baseline saved, no alert")
            else:
                added = [new[i] for i in new if i not in old]
                removed = [old[i] for i in old if i not in new]
                if added or removed:
                    lines = ["NEW: " + describe(c) for c in added]
                    lines += ["REMOVED: " + describe(c) for c in removed]
                    print("\n".join("     " + l for l in lines))
                    link = added[0]["url"] if len(added) == 1 else page_url
                    notify(("New car: " if added else "Car removed: ") + name,
                           "\n".join(lines), link,
                           priority="high" if added else "low")
            st["cars"] = new
        state[key] = st

    json.dump(state, open(STATE_FILE, "w"), indent=2, ensure_ascii=False)

if __name__ == "__main__":
    main()
