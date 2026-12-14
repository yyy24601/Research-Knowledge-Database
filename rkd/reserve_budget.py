"""Reserve a bounded hosted-runner budget before launching an extraction session.
This is a repository-local safety ceiling, not a GitHub account billing guarantee.
"""
import datetime as dt,json,os
from pathlib import Path
p=Path("data/hosted-budget.json")
month=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
cap=max(0,min(44640,int(os.getenv("RKD_HOSTED_MONTHLY_MINUTES") or "1440")))
state=json.loads(p.read_text()) if p.exists() else {}
if state.get("month")!=month:state={"month":month,"reserved_minutes":0,"sessions":[]}
remaining=max(0,cap-int(state.get("reserved_minutes",0)))
minutes=min(300,remaining) if remaining>=45 else 0
if minutes:
    state["reserved_minutes"]+=minutes
    state["sessions"].append({"run_id":os.getenv("GITHUB_RUN_ID"),"minutes":minutes,"utc":dt.datetime.now(dt.timezone.utc).isoformat()})
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(state,indent=2)+"\n")
with open(os.environ["GITHUB_OUTPUT"],"a") as out:out.write(f"minutes={minutes}\n")
print(json.dumps({"monthly_cap_minutes":cap,"reserved_minutes":state["reserved_minutes"],"this_session_minutes":minutes,"note":"Local reservation only; includes setup allowance, not other repositories or actual account billing."}))
