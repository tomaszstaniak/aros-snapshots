#!/usr/bin/env python3
"""server.py DRAWER [PORT]: serves the published drawers and fails when a test
asks for it: after GET /ctl/half the address /b can be opened once more and no
longer (apkg reads `current` twice for that); /ctl/none: the same, and /a not at all; /ctl/ok: everything works."""
import functools, http.server, sys
state = {'b': None, 'a': None}      # how often `current` may still be read; None: always


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        first, _, rest = self.path.strip('/').partition('/')
        if first == 'ctl':
            state.update({'half': {'b': 2, 'a': None}, 'none': {'b': 2, 'a': 0}, 'ok': {'b': None, 'a': None}}[rest])
            self.send_response(200); self.send_header('Content-Length', '3'); self.end_headers(); self.wfile.write(b'ok\n')
            return
        if rest == 'current' and state.get(first) is not None:
            if not state[first]:
                self.send_error(503)
                return
            state[first] -= 1
        super().do_GET()


http.server.ThreadingHTTPServer(('127.0.0.1', int((sys.argv[2:] or ['8123'])[0])),
                                functools.partial(Handler, directory=sys.argv[1])).serve_forever()
