"""Reserve a bounded hosted-runner budget before launching an extraction session.
This is a repository-local safety ceiling, not a GitHub account billing guarantee.
"""
import datetime as dt,json,os
from urllib.request import Request,urlopen
from pathlib import Path
p=Path("data/hosted-budget.json")
month=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
cap=max(0,min(44640,int(os.getenv("RKD_HOSTED_MONTHLY_MINUTES") or "1440")))
state=json.loads(p.read_text()) if p.exists() else {}
if state.get("month")!=month:state={"month":month,"reserved_minutes":0,"sessions":[]}
# Recheck live visibility; never bypass the private ceiling on a stale event.
public=False
try:
    url=os.environ["GITHUB_API_URL"]+"/repos/"+os.environ["GITHUB_REPOSITORY"]
    headers={"Accept":"application/vnd.github+json","Authorization":"Bearer "+os.environ["RKD_REPO_TOKEN"]}
    with urlopen(Request(url,headers=headers),timeout=20) as response:
        info=json.load(response)
    public=info.get("visibility")=="public" and info.get("private") is False
except Exception:
    pass
remaining=max(0,cap-int(state.get("reserved_minutes",0)))
minutes=235 if public else (min(235,remaining) if remaining>=45 else 0)
if minutes and not public:
    state["reserved_minutes"]+=minutes
    state["sessions"].append({"run_id":os.getenv("GITHUB_RUN_ID"),"minutes":minutes,"utc":dt.datetime.now(dt.timezone.utc).isoformat()})
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(state,indent=2)+"\n")
with open(os.environ["GITHUB_OUTPUT"],"a") as out:out.write(f"minutes={minutes}\n")
print(json.dumps({"public_repository":public,"monthly_cap_minutes":None if public else cap,"reserved_minutes":state["reserved_minutes"],"this_session_minutes":minutes,"note":"Public standard-runner sessions do not consume the private reservation; private or unverifiable visibility retains the local safety cap."}))
