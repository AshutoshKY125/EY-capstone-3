"""On-call channel for training: keeps and shows the alerts that Alertmanager delivers."""
import html
import json
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

received: list[dict] = []


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        for a in body["alerts"]:
            received.append({"received": datetime.now(timezone.utc).isoformat(timespec="seconds"), "status": a["status"],
                             "alert": a["labels"]["alertname"], "severity": a["labels"].get("severity", ""),
                             "summary": a["annotations"].get("summary", ""), "started": a["startsAt"][:19]})
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        rows = "".join("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in r.values()) + "</tr>" for r in reversed(received))
        page = ("<style>body{font:15px sans-serif;background:#f8f2e7;color:#3b2a20;padding:24px}td,th{padding:7px 14px;text-align:left;"
                "border-bottom:1px solid #e3d7c2}</style><h1>On-call channel</h1><table><tr><th>Received<th>Status<th>Alert<th>Severity"
                f"<th>Summary<th>Started</tr>{rows}</table>")
        as_json = self.path.startswith("/json")
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if as_json else "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write((json.dumps(received) if as_json else page).encode())

    def log_message(self, *_):
        pass


ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
