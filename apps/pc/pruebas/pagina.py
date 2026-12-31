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
// El plan lo pone la prueba: [accion, nombre del elemento, texto].
window.plan = [];
window.permits = [];
window.ikarosPilot = (step) => note("pilot", step);
window.ikarosPermission = (question) => {
  note("permission", question);
  if (question) pywebview.api.permit(permits.shift() ?? false);
};
window.ikarosStep = (view) => {
  note("step", view);
  const [action, name, text] = plan.shift() ?? ["done", null, "Listo."];
  if (action === "wait") return;
  const found = view.elements.find((e) => name && e.name.includes(name));
  pywebview.api.stepped({action, number: found?.number ?? null, text: text ?? ""});
};
const greet = () => { note("api", Object.keys(pywebview.api).sort()); pywebview.api.web_ready(); };
window.pywebview?.api?.web_ready ? greet() : addEventListener("pywebviewready", greet);
</script>"""

# Un sitio cualquiera, para que el piloto lo use en un navegador de verdad.
SITE = {
    "/sitio": """<title>Tienda de musica</title><form action=/resultados>
<input name=q aria-label="Buscar canciones" style="font-size:2em"></form>
<p>Tarjeta 4111 1111 1111 1111</p>""",
    "/resultados": """<title>Resultados</title>
<h1><a href=/sonando>Primera cancion</a></h1>""",
    "/sonando": """<title>Sonando</title><h1>Sonando</h1><form action=/enviado>
<button style="font-size:2em">Enviar</button></form>""",
    "/enviado": "<title>Enviado</title><h1>Enviado</h1>",
    "/clave": """<title>Entrar</title><input aria-label=Usuario>
<input type=password aria-label=Secreto value=girasol>""",
}


def serve(port: int) -> list:
    notes = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.partition("?")[0]
            page = SITE.get(path)
            if page:
                notes.append(["visit", self.path])
                page = f"<!doctype html><meta charset=utf-8>{page}"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write((page or PAGE).encode())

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
