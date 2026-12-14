"""Receive files POSTed by a SharePoint page (download of the current version), written into the given folder. Port 8766."""
import http.server, sys, os
OUT=sys.argv[1]
class H(http.server.BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header('Access-Control-Allow-Origin',os.environ.get('PMF_SP_ORIGIN', '*')); self.send_header('Access-Control-Allow-Private-Network','true')
        self.send_header('Access-Control-Allow-Methods','POST, OPTIONS'); self.send_header('Access-Control-Allow-Headers','Content-Type')
    def do_OPTIONS(self): self.send_response(204); self._cors(); self.end_headers()
    def do_POST(self):
        n=int(self.headers.get('Content-Length',0)); data=self.rfile.read(n); name=os.path.basename(self.path.strip('/')) or 'file.bin'
        open(os.path.join(OUT,name),'wb').write(data)
        self.send_response(200); self._cors(); self.end_headers(); self.wfile.write(str(len(data)).encode())
http.server.HTTPServer(('127.0.0.1',8766),H).serve_forever()
