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
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"data"/"automatic"
STATE=ROOT/"data"/"pilot-status.json"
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
    if len(a)>=12 and any(tuple(a[i:i+12]) in {tuple(b[j:j+12]) for j in range(max(0,len(b)-11))} for i in range(len(a)-11)):return False
    if any(n not in source for n in re.findall(r"\b\d+(?:\.\d+)?%?\b",s)):return False
    return True

def evidence_source(ids):
    u="https://export.arxiv.org/api/query?"+urlencode({"id_list":",".join(ids),"max_results":len(ids)})
    with urlopen(Request(u,headers={"User-Agent":"RKD research pilot (github.com/yyy24601/Research-Knowledge-Database)"}),timeout=40) as resp:
        root=ET.fromstring(resp.read(5000000))
    return root.findall("a:entry",NS)

def main():
    p=argparse.ArgumentParser();p.add_argument("--db",type=Path,required=True);p.add_argument("--limit",type=int,default=20)
    a=p.parse_args();db=rkd.connect(a.db)
    done={x["arxiv_id"] for x in read_records() if x.get("arxiv_id") and x.get("fields")}
    rows=[json.loads(x[0]) for x in db.execute("SELECT metadata FROM papers WHERE active=1")]
    rows=[r for r in rows if r["arxiv_id"] and not r["identity_conflict"] and r["arxiv_id"] not in done]
    priority={"prototype-learning","few-shot-learning","metric-learning","meta-learning","representation-similarity"}
    rows.sort(key=lambda r:(not bool(set(r["memberships"])&priority),not bool(r["ccf"] or r["icore"]),-(r["year"] or 0),r["id"]))
    chosen={}
    for r in rows:
        chosen.setdefault(r["arxiv_id"],r)
        if len(chosen)>=max(1,min(a.limit,20)):break
    status={"requested":len(chosen),"source_revision":subprocess.check_output(["git","-C",str(rkd.ROOT),"rev-parse","HEAD"],text=True).strip(),"counts":{}}
    counts=Counter();OUT.mkdir(parents=True,exist_ok=True)
    try:
        if not chosen:return
        try:entries=evidence_source(list(chosen))
        except HTTPError as e:
            counts["provider_http_"+str(e.code)]+=1
            status["provider_error"]="arXiv HTTP "+str(e.code)+"; stop without repeated requests"
            return
        counts["returned"]=len(entries)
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
            "research_gap":"What specific deficiency of prior work is explicitly stated?",
            "key_insight":"What central technical idea is explicitly proposed?",
            "contributions":"What main contribution do the authors explicitly claim?",
            "methodology":"What method or mechanism is explicitly described?",
            "key_findings":"What empirical finding is explicitly reported?",
            "limitations":"What limitation of this work is explicitly acknowledged?",
            "future_work":"What future work is explicitly proposed?"
        }
        for ent in entries:
            uri=ent.findtext("a:id",default="",namespaces=NS)
            aid=rkd.norm_id(uri,"arxiv_id")
            if aid not in chosen:continue
            r=chosen[aid];title=normalize(ent.findtext("a:title",default="",namespaces=NS))
            if rkd.lib.canon(title)!=rkd.lib.canon(r["title"]):
                counts["identity_conflict"]+=1;continue
            abstract=normalize(ent.findtext("a:summary",default="",namespaces=NS))
            if not abstract:counts["abstract_missing"]+=1;continue
            counts["abstract_matched"]+=1
            fields={}
            for field,q in prompts.items():
                # Require explicit cue for higher-risk fields; absent is not a negative finding.
                cues={"research_gap":r"\b(?:however|lack|limited|limitation|challenge|existing|prior|previous|fail|unable)\w*\b",
                      "limitations":r"\b(?:our (?:method|approach|study|work).{0,70}(?:limit|cannot|fails)|limitations of our)\b",
                      "future_work":r"\b(?:future work|future research|we plan|we leave)\b"}
                if field in cues and not re.search(cues[field],abstract,re.I):continue
                prompt="Using ONLY the abstract, answer in one short paraphrased sentence. If not explicit, answer NOT STATED. "+q+"\nAbstract: "+abstract
                inp=tokenizer(prompt,return_tensors="pt",truncation=True,max_length=512)
                with torch.inference_mode():result=model.generate(**inp,max_new_tokens=64,num_beams=2,do_sample=False)
                value=normalize(tokenizer.decode(result[0],skip_special_tokens=True))
                if acceptable(value,abstract):fields[field]=value
            if not fields:counts["no_accepted_fields"]+=1;continue
            card={"arxiv_id":aid,"title":title,"year":r["year"],"venue":r["venue"],"ccf":r["ccf"],"icore":r["icore"],"topics":r["memberships"],"paper_id":r["id"],"source_catalog_revision":status["source_revision"],"source_url":uri,"locator":"Abstract","scope":"abstract","source_version":uri,"source_sha256":hashlib.sha256(abstract.encode()).hexdigest(),"extractor":MODEL,"model_revision":model_revision,"status":"machine_candidate_unreviewed","claim_type":"candidate_author_reported","fields":fields}
            atomic(OUT/(aid.replace("/","_")+".json"),card)
            counts["papers_extracted"]+=1;counts["fields_extracted"]+=len(fields)
    except Exception as e:
        status["pipeline_error"]=type(e).__name__+": "+str(e)[:250]
        raise
    finally:
        status["counts"]=dict(counts)
        atomic(STATE,status)
        print(json.dumps(status,ensure_ascii=False))
if __name__=="__main__":main()
