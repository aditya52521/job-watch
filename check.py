import json, os, smtplib, requests
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage

H = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

def workday(url):
    u = urlparse(url); q = parse_qs(u.query)
    tenant = u.netloc.split(".")[0]
    parts = [p for p in u.path.split("/") if p]
    if parts and len(parts[0]) == 5 and parts[0][2] == "-":  # drop en-US
        parts = parts[1:]
    site = parts[0]
    facets = {k: v for k, v in q.items() if k not in ("q", "redirect")}
    api = f"https://{u.netloc}/wday/cxs/{tenant}/{site}/jobs"
    body = {"appliedFacets": facets, "limit": 20, "offset": 0,
            "searchText": q.get("q", [""])[0]}
    r = requests.post(api, json=body, headers=H, timeout=30)
    r.raise_for_status()
    return {j["externalPath"]: (j["title"], f"https://{u.netloc}/en-US/{site}{j['externalPath']}")
            for j in r.json().get("jobPostings", [])}

def oracle(url):
    u = urlparse(url); q = parse_qs(u.query)
    site = u.path.split("/sites/")[1].split("/")[0]
    f = f"findReqs;siteNumber={site},keyword={q['keyword'][0]},limit=25,sortBy=POSTING_DATES_DESC"
    if "locationId" in q:
        f += f",locationId={q['locationId'][0]},radius={q.get('radius',['25'])[0]},radiusUnit={q.get('radiusUnit',['MI'])[0]}"
    api = f"https://{u.netloc}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
    r = requests.get(api, params={"onlyData": "true", "expand": "requisitionList", "finder": f},
                     headers=H, timeout=30)
    r.raise_for_status()
    items = r.json().get("items", [])
    jobs = items[0].get("requisitionList", []) if items else []
    return {str(j["Id"]): (j["Title"], f"https://{u.netloc}/hcmUI/CandidateExperience/en/sites/{site}/job/{j['Id']}")
            for j in jobs}

def eightfold(url, domain):
    u = urlparse(url); q = parse_qs(u.query)
    api = f"https://{u.netloc}/api/apply/v2/jobs"
    params = {"domain": domain, "query": q.get("query", [""])[0],
              "location": q.get("location", [""])[0], "start": 0, "num": 20}
    r = requests.get(api, params=params, headers=H, timeout=30)
    r.raise_for_status()
    return {str(p["id"]): (p["name"], p.get("canonicalPositionUrl", url))
            for p in r.json().get("positions", [])}

def fetch(entry):
    url = entry if isinstance(entry, str) else entry["url"]
    host = urlparse(url).netloc
    if "myworkdayjobs.com" in host: return url, workday(url)
    if "oraclecloud.com" in host:   return url, oracle(url)
    if "eightfold.ai" in host:      return url, eightfold(url, entry["domain"])
    raise ValueError("Unsupported site: " + url)

sites = json.load(open("sites.json"))
state = json.load(open("state.json")) if os.path.exists("state.json") else {}
new_lines = []

for entry in sites:
    try:
        url, jobs = fetch(entry)
    except Exception as e:
        print("ERROR:", entry, e)
        continue                      # keep old state, no email
    seen = set(state.get(url, []))
    for jid, (title, link) in jobs.items():
        if jid not in seen:
            new_lines.append(f"{title}\n{link}\n")
    state[url] = list(jobs.keys())
    print(url[:60], "->", len(jobs), "jobs")

if new_lines:
    msg = EmailMessage()
    msg["Subject"] = f"{len(new_lines)} new JMeter job(s) found!"
    msg["From"] = msg["To"] = os.environ["EMAIL"]
    msg.set_content("\n".join(new_lines))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(os.environ["EMAIL"], os.environ["APP_PASSWORD"])
        s.send_message(msg)

json.dump(state, open("state.json", "w"), indent=1)
