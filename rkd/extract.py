"""Private RKD abstract pilot. Model outputs are unreviewed; missing fields stay absent.
No raw abstracts are persisted. Source identity and abstract fingerprint are saved.
"""
import argparse, hashlib, json, os, re, time, subprocess
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import xml.etree.ElementTree as ET
import rkd
from sources import Sources
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"data"/"automatic"
STATE=ROOT/"data"/"pilot-status.json"
ATTEMPTS=ROOT/"data"/"extraction-attempts.json"
PROVIDERS=ROOT/"data"/"provider-state.json"
MODEL="google/flan-t5-base"
NS={"a":"http://www.w3.org/2005/Atom"}

def atomic(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    tmp.replace(path)

def read_records():
    for p in sorted((ROOT/"data"/"seed").glob("*.jsonl")):
        for line in p.read_text().splitlines():
            if line.strip():yield json.loads(line)
    for p in sorted(OUT.glob("*.json")):
        yield json.loads(p.read_text())

def normalize(t):return " ".join(t.split())
def words(t):return re.findall(r"\w+",t.casefold())
def acceptable(s,source):
    if not s or len(words(s))<4 or len(words(s))>65 or s.casefold().strip(". ") in {"not stated","not specified","unknown","not available"}:return False
    if re.search(r"\b(?:as an ai|cannot answer|not stated|not specified|unknown)\b",s,re.I):return False
    a=words(s);b=words(source)
    source_ngrams={tuple(b[j:j+12]) for j in range(max(0,len(b)-11))}
    if len(a)>=12 and any(tuple(a[i:i+12]) in source_ngrams for i in range(len(a)-11)):return False
    if any(n not in source for n in re.findall(r"\b\d+(?:\.\d+)?%?\b",s)):return False
    return True

def evidence_source(ids):
    u="https://export.arxiv.org/api/query?"+urlencode({"id_list":",".join(ids),"max_results":len(ids)})
    with urlopen(Request(u,headers={"User-Agent":"RKD research pilot (github.com/yyy24601/Research-Knowledge-Database)"}),timeout=40) as resp:
        root=ET.fromstring(resp.read(5000000))
    return root.findall("a:entry",NS)

def main():
    p=argparse.ArgumentParser();p.add_argument("--db",type=Path,required=True);p.add_argument("--limit",type=int,default=40);p.add_argument("--minutes",type=float,default=35)
    a=p.parse_args();db=rkd.connect(a.db)
    deadline=time.monotonic()+a.minutes*60
    attempts=json.loads(ATTEMPTS.read_text()) if ATTEMPTS.exists() else {}
    def identity(x):return x.get("arxiv_id") or ("doi:"+x["doi"] if x.get("doi") else None)
    existing={identity(x):x for x in read_records() if identity(x) and x.get("fields")}
    def sufficiently_complete(x):
        keys=set(x.get("fields",{}))
        return len(keys)>=4 and bool(keys&{"research_problem","research_question"}) and "research_gap" in keys and bool(keys&{"key_insight","methodology","core_mechanism","contributions","novelty"})
    # Incomplete machine cards remain eligible for one revised extraction after a cooldown.
    done={aid for aid,x in existing.items() if x.get("status")!="machine_candidate_unreviewed" or sufficiently_complete(x) or attempts.get(aid,{}).get("quality_retries",0)>=1}
    rows=[json.loads(x[0]) for x in db.execute("SELECT metadata FROM papers WHERE active=1")]
    linked_dois={r["doi"] for r in rows if r.get("arxiv_id") and r.get("doi")}
    linked_dois.update(x["doi"] for x in existing.values() if x.get("doi") and x.get("arxiv_id"))
    rows=[r for r in rows if identity(r) and not r["identity_conflict"] and identity(r) not in done and (r.get("arxiv_id") or r["doi"] not in linked_dois)]
    # Topic labels are retrieval hints, not reviewed relevance. Overlap precedes venue tier.
    rank={"A*":0,"A":1,"B":2,"C":3}
    def priority(r):
        m=set(r["memberships"])
        core=bool(m&{"CLRD","continual-learning","class-il","class-incremental-learning"})
        cil=bool(m&{"class-il","class-incremental-learning"})
        few="few-shot-learning" in m
        proto=bool(m&{"prototype-learning","prototype"})
        tier=0 if cil and few and proto else 1 if core and few and proto else 2 if cil and (few or proto) else 3 if sum((core,few,proto))>=2 else 4 if (core or few or proto) else 5
        return (tier,min(rank.get(str(r["ccf"]).upper(),4),rank.get(str(r["icore"]).upper(),4)),not cil,-(r["year"] or 0),r["id"])
    # Count pending distinct arXiv IDs by priority, not topic memberships.
    all_pending={}
    for r in sorted(rows,key=priority):all_pending.setdefault(identity(r),r)
    queue_counts=Counter("P"+str(priority(r)[0]) for r in all_pending.values())
    ranked_counts=Counter("P"+str(priority(r)[0]) for r in all_pending.values() if priority(r)[1]<=2)
    now=time.time()
    def eligible_now(r):
        previous=attempts.get(identity(r),{})
        return now>=previous.get("retry_at",previous.get("time",0)+7*86400)
    rows=[r for r in rows if eligible_now(r)]
    rows.sort(key=lambda r:(priority(r)[:2],identity(r) in existing,priority(r)[2:]))
    chosen={}
    for r in rows:
        chosen.setdefault(identity(r),r)
        if len(chosen)>=max(1,min(a.limit,80)):break
    started=time.monotonic()
    status={"requested":len(chosen),"pending_identifier_by_priority":dict(queue_counts),"pending_high_rank_by_priority":dict(ranked_counts),"source_revision":subprocess.check_output(["git","-C",str(rkd.ROOT),"rev-parse","HEAD"],text=True).strip(),"counts":{}}
    counts=Counter();OUT.mkdir(parents=True,exist_ok=True)
    sources=Sources(PROVIDERS,counts,deadline)
    try:
        if not chosen:return
        entries=[]
        selected=list(chosen)
        for start in range(0,len(selected),20):
            if time.monotonic()+240>=deadline:break
            subset={k:chosen[k] for k in selected[start:start+20]}
            found=sources.collect(subset)
            entries.extend(found.values())
            for key in subset.keys()-found.keys():
                attempts[key]={**attempts.get(key,{}),"time":time.time(),"retry_at":time.time()+1800,"state":"source_temporarily_unavailable"}
            atomic(ATTEMPTS,attempts)
            if not found:
                # Preserve provider backoff and let the outer session wait/retry.
                break
            if start+20<len(selected):time.sleep(15)
        counts["returned"]=len(entries)
        if not entries:return
        from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
        import torch
        torch.set_num_threads(min(4,os.cpu_count() or 2))
        tokenizer=AutoTokenizer.from_pretrained(MODEL,trust_remote_code=False)
        model=AutoModelForSeq2SeqLM.from_pretrained(MODEL,trust_remote_code=False,use_safetensors=True)
        model.eval()
        model_revision=getattr(model.config,"_commit_hash",None)
        prompts={
            "abstract_summary":"Summarize the central research problem and approach.",
            "research_problem":"What research problem is explicitly addressed?",
            "research_question":"What specific question is explicitly investigated?",
            "motivation":"What motivation for this work is explicitly stated?",
            "novelty":"What difference from prior methods is explicitly claimed?",
            "conclusion":"What conclusion is explicitly stated?",
            "research_gap":"What specific deficiency of prior work is explicitly stated?",
            "key_insight":"What central technical idea is explicitly proposed?",
            "contributions":"What main contribution do the authors explicitly claim?",
            "methodology":"What method or mechanism is explicitly described?",
            "key_findings":"What empirical finding is explicitly reported?",
            "limitations":"What limitation of this work is explicitly acknowledged?",
            "future_work":"What future work is explicitly proposed?"
        }
        for ent in entries:
            aid=ent["key"]
            uri=ent["url"]
            if time.monotonic()+120>=deadline:counts["time_budget_reached"]+=1;break
            if aid not in chosen:continue
            r=chosen[aid];title=normalize(ent["title"])
            if rkd.lib.canon(title)!=rkd.lib.canon(r["title"]):
                counts["identity_conflict"]+=1;attempts[aid]={"time":time.time(),"state":"identity_conflict"};continue
            abstract=normalize(ent["abstract"])
            if not abstract:counts["abstract_missing"]+=1;attempts[aid]={"time":time.time(),"state":"abstract_missing"};continue
            counts["abstract_matched"]+=1
            fields={}
            pending=[]
            for field,q in prompts.items():
                # Require explicit cue for higher-risk fields; absent is not a negative finding.
                cues={"research_gap":r"\b(?:however|lack|limited|limitation|challenge|existing|prior|previous|fail|unable)\w*\b",
                      "limitations":r"\b(?:our (?:method|approach|study|work).{0,70}(?:limit|cannot|fails)|limitations of our)\b",
                      "future_work":r"\b(?:future work|future research|we plan|we leave)\b"}
                if field in cues and not re.search(cues[field],abstract,re.I):continue
                prompt="Using ONLY the abstract, answer in one short paraphrased sentence. If not explicit, answer NOT STATED. "+q+"\nAbstract: "+abstract
                pending.append((field,prompt))
            for start in range(0,len(pending),4):
                part=pending[start:start+4]
                inp=tokenizer([q for _,q in part],return_tensors="pt",padding=True,truncation=True,max_length=512)
                with torch.inference_mode():result=model.generate(**inp,max_new_tokens=48,num_beams=1,do_sample=False)
                for (field,_),value in zip(part,tokenizer.batch_decode(result,skip_special_tokens=True)):
                    value=normalize(value)
                    if acceptable(value,abstract):fields[field]=value
            if not fields:
                counts["no_accepted_fields"]+=1
                attempts[aid]={"time":time.time(),"state":"no_accepted_fields","quality_retries":int(aid in existing)}
                continue
            card={"arxiv_id":r.get("arxiv_id"),"doi":r.get("doi"),"title":title,"year":r["year"],"venue":r["venue"],"ccf":r["ccf"],"icore":r["icore"],"topics":r["memberships"],"paper_id":r["id"],"source_catalog_revision":status["source_revision"],"source_url":uri,"locator":"Abstract","scope":"abstract","source_version":uri,"source_provider":ent["provider"],"source_identifier":ent["source_identifier"],"source_sha256":hashlib.sha256(abstract.encode()).hexdigest(),"extractor":MODEL,"model_revision":model_revision,"status":"machine_candidate_unreviewed","claim_type":"candidate_author_reported","fields":fields}
            previous=existing.get(aid)
            if previous and (len(fields)<len(previous.get("fields",{})) or (sufficiently_complete(previous) and not sufficiently_complete(card))):
                counts["retained_previous"]+=1
            else:
                filename=aid.replace("/","_") if not aid.startswith("doi:") else "doi-"+hashlib.sha256(aid.encode()).hexdigest()[:32]
                atomic(OUT/(filename+".json"),card)
                counts["papers_extracted"]+=1;counts["fields_extracted"]+=len(fields)
            attempts[aid]={"time":time.time(),"state":"candidate_saved","quality_retries":int(aid in existing)}
            atomic(ATTEMPTS,attempts)
    except Exception as e:
        status["pipeline_error"]=type(e).__name__+": "+str(e)[:250]
        raise
    finally:
        status["provider_state"]=sources.providers
        status["counts"]=dict(counts)
        status["elapsed_seconds"]=round(time.monotonic()-started,1)
        atomic(ATTEMPTS,attempts)
        atomic(STATE,status)
        print(json.dumps(status,ensure_ascii=False))
if __name__=="__main__":main()
