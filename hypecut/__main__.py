import argparse

from .server import App, serve

parser = argparse.ArgumentParser(prog="hypecut", description="Turn long recordings into short vertical clips.")
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=4180)
options = parser.parse_args()

server = serve(App(), options.host, options.port)
print(f"HypeCut is running at http://localhost:{options.port}", flush=True)
try:
    server.serve_forever()
except KeyboardInterrupt:
    pass
