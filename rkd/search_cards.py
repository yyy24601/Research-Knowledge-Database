"""Search saved knowledge cards and generate a compact browsable index."""
import argparse,json,re,datetime as dt
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def records():
    for p in sorted((ROOT/"data"/"seed").glob("*.jsonl")):
        for line in p.read_text().splitlines():
            if line.strip():yield json.loads(line)
    for p in sorted((ROOT/"data"/"automatic").glob("*.json")):
        yield json.loads(p.read_text())
def focus_labels(r):
    m={str(x).lower() for x in r.get("topics",[])}
    t=r.get("title","").lower()
    cil=bool(m&{"class-il","class-incremental-learning"}) or bool(re.search(r"\b(?:class[ -]incremental|class[ -]il|fscil)\b",t))
    cl=cil or bool(m&{"clrd","continual-learning"}) or bool(re.search(r"\b(?:continual learning|incremental learning|lifelong learning)\b",t))
    few="few-shot-learning" in m or bool(re.search(r"\b(?:few[ -]shot|fscil)\b",t))
    proto=bool(m&{"prototype-learning","prototype"}) or bool(re.search(r"\b(?:prototyp\w*|centroid\w*)\b",t))
    return {"continual":cl,"class_il":cil,"few_shot":few,"prototype":proto}
def progress(rows):
    # Strong identifier groups; residual cross-identifier duplicates are possible.
    byid={}
    for r in rows:
        aid=r.get("arxiv_id") or ("doi:"+r["doi"] if r.get("doi") else None)
        if not aid:continue
        old=byid.get(aid)
        if old is None or len(r.get("fields",{}))>len(old.get("fields",{})):byid[aid]=r
    field_counts=Counter(); focus_fields=Counter(); groups=Counter(); statuses=Counter()
    focus=intersection=screening=reviewed=full_text=0
    for r in byid.values():
        fields={k for k,v in r.get("fields",{}).items() if isinstance(v,str) and v.strip()}
        field_counts.update(fields)
        labels=focus_labels(r)
        for k,v in labels.items():
            if v:groups[k]+=1
        if not any(labels.values()):continue
        focus+=1;focus_fields.update(fields)
        if sum(labels[k] for k in ("continual","few_shot","prototype"))>=2:intersection+=1
        statuses[r.get("status","unknown")]+=1
        # Minimum screening completeness; not a quality or relevance certification.
        if ("research_problem" in fields or "research_question" in fields) and "research_gap" in fields and fields&{"key_insight","methodology","core_mechanism","contributions","novelty"} and len(fields)>=4:screening+=1
        if r.get("status") in {"abstract_reviewed","full_text_reviewed"}:reviewed+=1
        if r.get("scope")=="full_text":full_text+=1
    report={"updated_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"distinct_cards":len(byid),"source_provider_counts":dict(Counter(r.get("source_provider","legacy_or_seed") for r in byid.values())),"focus_topic_candidates":focus,"focus_intersection_candidates":intersection,"focus_minimum_screening_fields":screening,"focus_review_status":dict(statuses),"focus_marked_reviewed":reviewed,"focus_full_text_cards":full_text,"focus_topic_counts":dict(groups),"all_field_counts":dict(field_counts),"focus_field_counts":dict(focus_fields),"milestones":[100,1000],"note":"Distinct identifier groups may contain residual cross-ID duplicates. Topic labels are retrieval hints. Minimum field completeness is not accuracy verification. Milestones track focus-topic candidates separately from completeness and reviewed records."}
    target=ROOT/"data"/"progress.json"
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    return report
def main():
    p=argparse.ArgumentParser();p.add_argument("query",nargs="?",default="");p.add_argument("--field");p.add_argument("--limit",type=int,default=30);p.add_argument("--index",action="store_true")
    a=p.parse_args();rows=list(records())
    if a.index:
        p=progress(rows)
        lines=["# Knowledge cards","","Machine candidates are not reviewed. Missing fields are unknown.","",f"Distinct cards: {p['distinct_cards']}; focus-topic candidates: {p['focus_topic_candidates']}; intersection candidates: {p['focus_intersection_candidates']}; minimum screening fields: {p['focus_minimum_screening_fields']}.","","[Detailed progress and field coverage](data/progress.json)","","| Paper | Scope | Status | Fields | Source |","|---|---|---|---:|---|"]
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
