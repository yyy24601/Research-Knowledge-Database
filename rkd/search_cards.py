"""Search saved knowledge cards and generate a compact browsable index."""
import argparse,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def records():
    for p in sorted((ROOT/"data"/"seed").glob("*.jsonl")):
        for line in p.read_text().splitlines():
            if line.strip():yield json.loads(line)
    for p in sorted((ROOT/"data"/"automatic").glob("*.json")):
        yield json.loads(p.read_text())
def main():
    p=argparse.ArgumentParser();p.add_argument("query",nargs="?",default="");p.add_argument("--field");p.add_argument("--limit",type=int,default=30);p.add_argument("--index",action="store_true")
    a=p.parse_args();rows=list(records())
    if a.index:
        lines=["# Knowledge cards","","Abstract-only cards; machine candidates are not reviewed. Missing fields are unknown.","","| Paper | Scope | Status | Fields | Source |","|---|---|---|---:|---|"]
        for r in rows:
            title=r["title"].replace("|"," ")
            lines.append(f'| {title} | {r["scope"]} | {r["status"]} | {len(r["fields"])} | [Abstract]({r["source_url"]}) |')
        (ROOT/"KNOWLEDGE_INDEX.md").write_text("\n".join(lines)+"\n")
        return
    terms=re.findall(r"\w+",a.query.casefold())
    results=[]
    for r in rows:
        v=r["fields"].get(a.field,"") if a.field else " ".join([r["title"],*r.get("topics",[]),*r["fields"].values()])
        score=sum(t in v.casefold() for t in terms)
        if not terms or score==len(terms):results.append((score,r))
    for _,r in sorted(results,key=lambda x:-x[0])[:a.limit]:print(json.dumps(r,ensure_ascii=False))
if __name__=="__main__":main()
