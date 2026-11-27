"""Local HTTPS contact form for testing LeadFinder without contacting a business.

Supply a TLS certificate and key for localhost. Trust the certificate in the
client that runs the test. Submitted messages are acknowledged and discarded.
"""
import argparse
import ssl
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

FORM = """<!doctype html>
<html lang="sr">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LeadFinder test kontakt forme</title>
<h1>Test kontakt forme</h1>
<p>Poruke poslate ovom obrascu služe za lokalni test.</p>
<form action="/contact" method="post">
  <p><label>Ime <input name="name" required></label></p>
  <p><label>Email <input name="email" type="email" required></label></p>
  <p><label>Naslov <input name="subject" required></label></p>
  <p><label>Poruka <textarea name="message" required></textarea></label></p>
  <button type="submit">Pošalji test</button>
</form>
</html>"""


class ContactHandler(BaseHTTPRequestHandler):
    def respond(self, status, message):
        data = message.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/contact":
            self.respond(200, FORM)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/contact":
            self.send_error(404)
            return
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self.send_error(415)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                self.send_error(413)
                return
            fields = parse_qs(self.rfile.read(size).decode("utf-8"), max_num_fields=10)
        except ValueError:
            self.send_error(400)
            return
        if not all(len(fields.get(key, [])) == 1 for key in ("name", "email", "subject", "message")):
            self.send_error(400)
            return
        self.respond(200, "<p>Test poruka je primljena.</p>")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--port", type=int, default=8443)
    args = parser.parse_args()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(args.cert, args.key)
    with HTTPServer(("127.0.0.1", args.port), ContactHandler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        print(f"https://localhost:{server.server_port}/contact", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
