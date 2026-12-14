import io,json,sys,tempfile,time,unittest
from collections import Counter
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"rkd"))
from sources import Sources,decode_index,retry_after

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"state.json"
        self.now=1000.0;self.counts=Counter();self.calls=[]
        self.rows={"1703.05175":{"arxiv_id":"1703.05175","doi":"10.1234/example","title":"Example title"}}
    def tearDown(self):self.tmp.cleanup()
    def sources(self,opener):
        return Sources(self.path,self.counts,time.monotonic()+600,clock=lambda:self.now,sleeper=lambda n:setattr(self,"now",self.now+n),opener=opener)
    def test_rate_limit_fallback_and_persisted_cooldown(self):
        def opener(req,timeout):
            self.calls.append(req.full_url)
            if "arxiv.org" in req.full_url:
                h=Message();h["Retry-After"]="900"
                raise HTTPError(req.full_url,429,"slow down",h,None)
            if "semanticscholar.org" in req.full_url:
                return io.BytesIO(json.dumps([{"title":"Example title","abstract":"A verified source abstract.","externalIds":{"ArXiv":"1703.05175"},"paperId":"abc"}]).encode())
            self.fail("No additional request expected")
        a=self.sources(opener)
        result=a.collect(self.rows)
        self.assertEqual(result["1703.05175"]["provider"],"semantic_scholar")
        self.assertEqual(a.providers["arxiv"]["next_allowed"],1900)
        b=self.sources(opener)
        self.assertFalse(b.ready("arxiv"))
        self.assertNotIn("verified source abstract",self.path.read_text())
        self.assertEqual(self.counts["arxiv_http_429"],1)
    def test_crossref_doi_and_title_rejection(self):
        def opener(req,timeout):
            if "semanticscholar" in req.full_url:return io.BytesIO(b"[null]")
            if "crossref" in req.full_url:return io.BytesIO(json.dumps({"message":{"DOI":"10.1234/example","title":["Different title"],"abstract":"<p>Wrong work.</p>"}}).encode())
            if "openalex" in req.full_url:return io.BytesIO(json.dumps({"doi":"https://doi.org/10.1234/example","id":"https://openalex.org/W123","display_name":"Example title","abstract_inverted_index":{"Valid":[0],"text":[1]}}).encode())
            self.fail("Unexpected request")
        rows={"doi:10.1234/example":{"arxiv_id":None,"doi":"10.1234/example","title":"Example title"}}
        out=self.sources(opener).collect(rows)
        self.assertEqual(out["doi:10.1234/example"]["provider"],"openalex")
        self.assertEqual(out["doi:10.1234/example"]["abstract"],"Valid text")
        self.assertEqual(self.counts["crossref_title_conflict"],1)
    def test_s2_id_mismatch(self):
        def opener(req,timeout):
            if "arxiv.org" in req.full_url:return io.BytesIO(b'<feed xmlns="http://www.w3.org/2005/Atom"/>')
            return io.BytesIO(json.dumps([{"title":"Example title","abstract":"Wrong work","paperId":"abc","externalIds":{"ArXiv":"1703.00001"}}]).encode())
        rows={"1703.05175":{"arxiv_id":"1703.05175","doi":None,"title":"Example title"}}
        self.assertEqual(self.sources(opener).collect(rows),{})
    def test_inverted_index_validation(self):
        self.assertEqual(decode_index({"a":[0],"b":[1]}),"a b")
        self.assertEqual(decode_index({"a":[0],"b":[2]}),"")
        self.assertEqual(decode_index({"a":[0],"b":[0]}),"")
    def test_retry_after_http_date(self):
        self.assertEqual(retry_after({"Retry-After":"Thu, 01 Jan 1970 00:20:00 GMT"},1000),200)
if __name__=="__main__":unittest.main()
