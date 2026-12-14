"""Independent abstract sources with persisted provider cooldowns.
Never rotate identities or evade rate limits. Only exact identifiers; caller also checks title.
Raw abstracts are ephemeral, never written to the repository.
"""
import json, os, re, time, datetime as dt, email.utils, html
from pathlib import Path
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import xml.etree.ElementTree as ET

NS={"a":"http://www.w3.org/2005/Atom"}
AGENT="RKD literature index (https://github.com/yyy24601/Research-Knowledge-Database)"
def norm(s):return " ".join(str(s or "").split())
def arxiv_id(s):
    return re.sub(r"v\d+$","",re.sub(r"^https?://arxiv.org/abs/","",str(s or "").lower()))
def doi(s):return re.sub(r"^https?://(?:dx\.)?doi.org/","",str(s or "").strip().lower())
def canonical(s):return "".join(c for c in str(s or "").casefold() if c.isalnum())

def retry_after(headers, now):
    value=headers.get("Retry-After","") if headers else ""
    try:return max(0,float(value))
    except (ValueError,TypeError):
        try:return max(0,email.utils.parsedate_to_datetime(value).timestamp()-now)
        except (ValueError,TypeError,OverflowError):return 0

def decode_index(index):
    if not isinstance(index,dict):return ""
    positions={}
    for word,indices in index.items():
        for i in indices or []:
            if not isinstance(i,int) or i<0 or i>10000 or i in positions:return ""
            positions[i]=word
    if not positions or set(positions)!=set(range(max(positions)+1)):return ""
    return norm(" ".join(positions[i] for i in sorted(positions)))

def make(key,title,abstract,url,provider,identifier):
    return dict(key=key,title=norm(title),abstract=norm(abstract),url=url,provider=provider,source_identifier=identifier)

class Sources:
    def __init__(self,path,counts,deadline,clock=time.time,sleeper=time.sleep,opener=urlopen):
        self.path=Path(path);self.counts=counts;self.deadline=deadline
        self.clock=clock;self.sleep=sleeper;self.open=opener
        self.state=json.loads(self.path.read_text()) if self.path.exists() else {}
        self.providers=self.state.setdefault("providers",{})
    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state,indent=2)+"\n");tmp.replace(self.path)
    def ready(self,name):
        return self.clock()>=self.providers.get(name,{}).get("next_allowed",0)
    def request(self,name,url,payload=None,headers=None,interval=3):
        if not self.ready(name) or time.monotonic()+50>=self.deadline:return None
        state=self.providers.setdefault(name,{})
        h={"User-Agent":AGENT,"Accept":"application/json"}
        h.update(headers or {})
        if payload is not None:h["Content-Type"]="application/json"
        try:
            self.counts[name+"_requests"]+=1
            with self.open(Request(url,data=None if payload is None else json.dumps(payload).encode(),headers=h),timeout=35) as response:
                raw=response.read(5000000)
            result=ET.fromstring(raw) if name=="arxiv" else json.loads(raw)
            state.update(failures=0,next_allowed=self.clock()+interval,last_result="ok")
            self.save()
            return result
        except HTTPError as e:
            n=state.get("failures",0)+1
            self.counts[name+"_http_"+str(e.code)]+=1
            if e.code in (404,410):
                state.update(next_allowed=self.clock()+interval,last_result=str(e.code))
            else:
                delay= max(300,min(21600,300*2**min(n-1,6)),retry_after(e.headers,self.clock()))
                if e.code in (401,402,403):delay=max(delay,21600)
                state.update(failures=n,next_allowed=self.clock()+delay,last_result=str(e.code))
            self.save()
            return None
        except (OSError,ValueError,ET.ParseError):
            n=state.get("failures",0)+1
            self.counts[name+"_network_or_parse_error"]+=1
            state.update(failures=n,next_allowed=self.clock()+min(21600,120*2**min(n-1,7)),last_result="network_or_parse_error")
            self.save()
            return None
    def arxiv(self,rows):
        keys=[k for k,r in rows.items() if r.get("arxiv_id")]
        if not keys:return []
        ids=[rows[k]["arxiv_id"] for k in keys]
        keymap={rows[k]["arxiv_id"]:k for k in keys}
        u="https://export.arxiv.org/api/query?"+urlencode({"id_list":",".join(ids),"max_results":len(ids)})
        root=self.request("arxiv",u,headers={"Accept":"application/atom+xml"},interval=15)
        out=[]
        if root is not None:
            for ent in root.findall("a:entry",NS):
                uri=ent.findtext("a:id",default="",namespaces=NS)
                aid=arxiv_id(uri)
                if aid in keymap:
                    out.append(make(keymap[aid],ent.findtext("a:title",namespaces=NS),ent.findtext("a:summary",namespaces=NS),uri.replace("http://","https://",1),"arxiv",aid))
        return out
    def semantic(self,rows):
        keys=list(rows)
        if not keys:return []
        ids=["ARXIV:"+rows[k]["arxiv_id"] if rows[k].get("arxiv_id") else "DOI:"+rows[k]["doi"] for k in keys]
        key=os.getenv("S2_API_KEY","")
        u="https://api.semanticscholar.org/graph/v1/paper/batch?"+urlencode({"fields":"title,abstract,externalIds,url,paperId"})
        items=self.request("semantic_scholar",u,{"ids":ids},{"x-api-key":key} if key else {},interval=5)
        out=[]
        if not isinstance(items,list) or len(items)!=len(keys):return out
        for k,w in zip(keys,items):
            if not isinstance(w,dict):continue
            r=rows[k];ext=w.get("externalIds") or {}
            # Validate the precise identifier used in the request, not positional match alone.
            match=arxiv_id(ext.get("ArXiv"))==r["arxiv_id"] if r.get("arxiv_id") else doi(ext.get("DOI"))==r.get("doi")
            if match and w.get("paperId"):
                out.append(make(k,w.get("title"),w.get("abstract"),"https://www.semanticscholar.org/paper/"+w["paperId"],"semantic_scholar",w["paperId"]))
        return out
    def crossref(self,key,row):
        d=row.get("doi")
        if not d:return []
        w=self.request("crossref","https://api.crossref.org/works/"+quote(d,safe="/"),interval=2)
        if not isinstance(w,dict):return []
        w=w.get("message") or {}
        if doi(w.get("DOI"))!=d:return []
        text=html.unescape(re.sub(r"<[^>]+>"," ",w.get("abstract") or ""))
        return [make(key,(w.get("title") or [""])[0],text,"https://doi.org/"+d,"crossref",d)]
    def openalex(self,key,row):
        d=row.get("doi")
        if not d:return []
        # Keep keyless requests small and account for the shared daily free limit.
        state=self.state.setdefault("openalex_daily",{})
        day=dt.datetime.now(dt.timezone.utc).date().isoformat()
        if state.get("day")!=day:state.clear();state.update(day=day,requests=0)
        if state.get("requests",0)>=40 or not self.ready("openalex"):return []
        state["requests"]=state.get("requests",0)+1
        self.save()
        u="https://api.openalex.org/works/https://doi.org/"+quote(d,safe="/")+"?"+urlencode({"select":"id,doi,display_name,abstract_inverted_index"})
        w=self.request("openalex",u,interval=3)
        if not isinstance(w,dict) or doi(w.get("doi"))!=d:return []
        oid=str(w.get("id") or "")
        if not re.fullmatch(r"https://openalex.org/W\d+",oid):return []
        return [make(key,w.get("display_name"),decode_index(w.get("abstract_inverted_index")),oid,"openalex",oid)]
    def collect(self,rows):
        found={}
        def accept(items):
            for item in items:
                k=item["key"]
                if k not in rows or k in found:continue
                if canonical(item["title"])!=canonical(rows[k]["title"]):
                    self.counts[item["provider"]+"_title_conflict"]+=1
                    continue
                if not item["abstract"]:continue
                found[k]=item
                self.counts[item["provider"]+"_abstracts"]+=1
        def pending():return {k:r for k,r in rows.items() if k not in found}
        accept(self.arxiv(pending()))
        accept(self.semantic(pending()))
        # Crossref and OpenAlex only use known DOI; no title-only guessing.
        for name,fn in (("crossref",self.crossref),("openalex",self.openalex)):
            for k,r in pending().items():
                if not r.get("doi") or time.monotonic()+80>=self.deadline:continue
                delay=max(0,self.providers.get(name,{}).get("next_allowed",0)-self.clock())
                if delay>5:break
                if delay:self.sleep(delay)
                if not self.ready(name):break
                accept(fn(k,r))
        self.save()
        return found
