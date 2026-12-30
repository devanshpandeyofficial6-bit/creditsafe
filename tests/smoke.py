import json, os, time, urllib.request as u, urllib.error, uuid

def call(path, token, body=None, key=None):
    h = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    if key: h["Idempotency-Key"] = key
    req = u.Request("http://localhost:8000" + path, json.dumps(body).encode() if body else None, h)
    try:
        with u.urlopen(req) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, {}

A, B = os.environ["DEMO_TOKEN_A"], os.environ["DEMO_TOKEN_B"]
bal = lambda: call("/api/credits", A)[1]["balance"]
start, key = bal(), str(uuid.uuid4())
first = call("/api/generate", A, {"prompt": "ad"}, key)[1]["job_id"]
assert call("/api/generate", A, {"prompt": "ad"}, key)[1]["job_id"] == first
assert bal() == start - 1; print("PASS no double charge")
assert call("/api/jobs/" + first, B)[0] == 404; print("PASS user B cannot read A's job")
bad = call("/api/generate", A, {"prompt": "fail please"}, str(uuid.uuid4()))[1]["job_id"]
for job, want in ((first, "succeeded"), (bad, "failed")):
    for _ in range(120):
        if call("/api/jobs/" + job, A)[1]["status"] == want: break
        time.sleep(5)
    else: raise SystemExit("FAIL " + want)
    print("PASS job", want)
assert bal() == start - 1; print("PASS failed job refunded")
