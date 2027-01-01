"""Local-only HTTP demo. No authentication or payment support; not production-ready."""
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json
from batchproof import reconcile, load_json, InputError, MAX_BYTES, VERSION

ROOT=Path(__file__).resolve().parent

class Handler(BaseHTTPRequestHandler):
    server_version="BatchProofPreview/0.1"
    sys_version=""
    def setup(self):
        super().setup()
        self.connection.settimeout(5)
    def log_message(self,*args): pass  # avoid logging submitted input
    def respond(self,status,data):
        raw=json.dumps(data,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        if self.path=="/health":
            self.respond(200,{"status":"ok","version":VERSION,"payment":"disabled","mode":"local_preview"})
        elif self.path in ("/openapi.json","/.well-known/agent-tool.json"):
            file="openapi.json" if self.path=="/openapi.json" else "agent-tool.json"
            self.respond(200,json.loads((ROOT/file).read_text()))
        else:self.respond(404,{"error":"not_found"})
    def do_POST(self):
        if self.path!="/v1/reconcile":
            self.respond(404,{"error":"not_found"});return
        if self.headers.get("Transfer-Encoding"):
            self.respond(400,{"error":"transfer_encoding_not_supported"});return
        if self.headers.get_content_type()!="application/json":
            self.respond(415,{"error":"content_type_must_be_application_json"});return
        try:
            length=int(self.headers.get("Content-Length","-1"))
            if length<0:raise ValueError
        except ValueError:
            self.respond(411,{"error":"content_length_required"});return
        if length>MAX_BYTES:
            self.respond(413,{"error":"request_too_large"});return
        try:
            raw=self.rfile.read(length)
            if len(raw)!=length:raise InputError("Incomplete body.")
            report=reconcile(load_json(raw))
            self.respond(200,report)
        except InputError as exc: self.respond(400,{"error":"invalid_input","message":str(exc)})
        except TimeoutError: self.respond(408,{"error":"request_timeout"})

if __name__=="__main__":
    print("BatchProof local preview: http://127.0.0.1:8077 (payments disabled)")
    HTTPServer(("127.0.0.1",8077),Handler).serve_forever()
