import copy,json,unittest,threading
from http.server import HTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from batchproof import reconcile,load_json,InputError
from server import Handler

def req(src=None,tgt=None):
    base=[{"id":"A","n":"0.10"},{"id":"B","n":"0.20"}]
    return {"source":copy.deepcopy(base if src is None else src),"target":copy.deepcopy(base if tgt is None else tgt),"keys":["id"],"measures":[{"field":"n"}]}

class CoreTests(unittest.TestCase):
    def test_clean_exact_decimal(self):
        r=reconcile(req());self.assertEqual(r["verdict"],"pass");self.assertEqual(r["totals"]["n"]["source"],"0.3")
    def test_reordered_keys(self):
        q=req();q["target"].reverse();r=reconcile(q);self.assertEqual(r["verdict"],"pass");self.assertNotEqual(r["source_sha256"],r["target_sha256"])
    def test_missing_extra(self):
        q=req();q["target"][1]["id"]="C";r=reconcile(q);self.assertEqual(r["issue_counts"],{"MISSING_IN_TARGET":1,"UNEXPECTED_IN_TARGET":1})
    def test_offsetting_errors(self):
        q=req();q["target"][0]["n"]="0.20";q["target"][1]["n"]="0.10";r=reconcile(q);self.assertEqual(r["issue_counts"],{"MEASURE_MISMATCH":2});self.assertEqual(r["totals"]["n"]["status"],"match")
    def test_total_mismatch(self):
        q=req();q["target"][0]["n"]="0.11";r=reconcile(q);self.assertEqual(r["issue_counts"],{"MEASURE_MISMATCH":1,"TOTAL_MISMATCH":1})
    def test_missing_measure(self):
        q=req();del q["target"][0]["n"];r=reconcile(q);self.assertEqual(r["verdict"],"fail");self.assertEqual(r["totals"]["n"]["status"],"not_comparable")
    def test_float_rejected(self):
        q=req();q["target"][0]["n"]=0.1
        with self.assertRaises(InputError):reconcile(q)
    def test_duplicate_key(self):
        q=req();q["target"].append(q["target"][0].copy());r=reconcile(q);self.assertEqual(r["counts"]["target_duplicate_rows"],1);self.assertEqual(r["counts"]["compared_unique_valid_keys"],1)
    def test_required_field(self):
        q=req();q["required"]=["category"];r=reconcile(q);self.assertEqual(r["issue_counts"]["MISSING_REQUIRED"],4)
    def test_tolerance_row_and_aggregate(self):
        q=req();q["measures"][0]["absolute_tolerance"]="0.01";q["target"][0]["n"]="0.11";q["target"][1]["n"]="0.21";r=reconcile(q);self.assertEqual(r["issue_counts"],{"TOTAL_MISMATCH":1})
    def test_empty(self):
        self.assertEqual(reconcile(req([],[]))["verdict"],"pass")
    def test_integer_vs_string_key(self):
        r=reconcile(req([{"id":1,"n":"1"}],[{"id":"1","n":"1"}]));self.assertEqual(r["counts"]["source_only_keys"],1)
    def test_boolean_key_invalid(self):
        q=req();q["target"][0]["id"]=True;self.assertEqual(reconcile(q)["issue_counts"]["INVALID_KEY"],1)
    def test_multiple_key_fields(self):
        q={"source":[{"a":"1","b":"x"},{"a":"1","b":"y"}],"target":[{"a":"1","b":"y"},{"a":"1","b":"x"}],"keys":["a","b"]};self.assertEqual(reconcile(q)["verdict"],"pass")
    def test_precision(self):
        q=req([{"id":"X","n":"123456789012345678901234567890.123456789012345678"}],[{"id":"X","n":"123456789012345678901234567890.123456789012345679"}]);self.assertEqual(reconcile(q)["totals"]["n"]["delta_target_minus_source"],"0.000000000000000001")
    def test_no_raw_key_echo(self):
        q=req();q["source"][0]["id"]="sensitive-test-key";r=reconcile(q);self.assertNotIn("sensitive-test-key",json.dumps(r))
    def test_truncation(self):
        q=req([{"id":f"X{i}","n":"1"} for i in range(200)],[]);r=reconcile(q);self.assertTrue(r["issues_truncated"]);self.assertEqual(r["issue_counts"]["MISSING_IN_TARGET"],200);self.assertEqual(len(r["issues"]),100)
    def test_unsafe_nested_rejected(self):
        q=req();q["source"][0]["x"]={"a":1}
        with self.assertRaises(InputError):reconcile(q)
    def test_row_limit(self):
        q=req([{"id":str(i),"n":"1"} for i in range(1001)],[])
        with self.assertRaises(InputError):reconcile(q)
    def test_schema_validation(self):
        q=req();q["measures"][0]["absolute_tolerance"]="-1"
        with self.assertRaises(InputError):reconcile(q)
    def test_nonfinite(self):
        with self.assertRaises(InputError):load_json(b'{"x":NaN}')
    def test_duplicate_json_fields(self):
        with self.assertRaises(InputError):load_json(b'{"x":1,"x":2}')
    def test_large_integer_rejected(self):
        with self.assertRaises(InputError):load_json(b'{"x":'+b'9'*5000+b'}')
    def test_determinism(self):
        self.assertEqual(reconcile(req()),reconcile(req()))
    def test_rules_hash(self):
        q=req();r=reconcile(q);q["measures"][0]["absolute_tolerance"]="1";self.assertNotEqual(r["rules_sha256"],reconcile(q)["rules_sha256"])

class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=HTTPServer(("127.0.0.1",0),Handler)
        cls.base=f"http://127.0.0.1:{cls.server.server_port}"
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def test_health(self):
        with urlopen(self.base+"/health") as r:self.assertEqual(json.load(r)["payment"],"disabled")
    def test_local_api(self):
        with urlopen(Request(self.base+"/v1/reconcile",json.dumps(req()).encode(),{"Content-Type":"application/json"})) as r:self.assertEqual(json.load(r)["verdict"],"pass")
    def test_openapi(self):
        with urlopen(self.base+"/openapi.json") as r:self.assertIn("/v1/reconcile",json.load(r)["paths"])
    def test_agent_manifest(self):
        with urlopen(self.base+"/.well-known/agent-tool.json") as r:self.assertFalse(json.load(r)["payment"]["enabled"])
    def test_bad_json(self):
        with self.assertRaises(HTTPError) as ctx:urlopen(Request(self.base+"/v1/reconcile",b'{"x":',{"Content-Type":"application/json"}))
        self.assertEqual(ctx.exception.code,400)
    def test_mime(self):
        with self.assertRaises(HTTPError) as ctx:urlopen(Request(self.base+"/v1/reconcile",b'{}',{"Content-Type":"text/plain"}))
        self.assertEqual(ctx.exception.code,415)
    def test_no_payment_endpoint(self):
        with self.assertRaises(HTTPError) as ctx:urlopen(self.base+"/pay")
        self.assertEqual(ctx.exception.code,404)

if __name__=="__main__":unittest.main()
