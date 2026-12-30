"""Una web de Ikaros de mentira, que anota lo que le dice el programa."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html><meta charset=utf-8><title>Prueba</title><script>
const note = (...data) => fetch("/nota", {method: "POST", body: JSON.stringify(data)});
window.ikarosState = (state) => note("state", state);
window.ikarosExchange = (question, answer) => note("exchange", question, answer);
window.ikarosRequest = (question) => {
  note("request", question);
  pywebview.api.answered("Mañana tienes una reunión a las 16:30.");
};
const greet = () => { note("api", Object.keys(pywebview.api).sort()); pywebview.api.web_ready(); };
window.pywebview?.api?.web_ready ? greet() : addEventListener("pywebviewready", greet);
</script>"""


def serve(port: int) -> list:
    notes = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE.encode())

        def do_POST(self):
            size = int(self.headers["Content-Length"])
            notes.append(json.loads(self.rfile.read(size)))
            print(notes[-1], flush=True)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("localhost", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return notes
