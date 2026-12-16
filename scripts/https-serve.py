#!/usr/bin/env python3
"""Serves drawers over HTTPS for a test: the address a distribution names
for its repository and system channel, on a machine of its own.

    https-serve.py --cert server.pem --key server.key --port 443 \\
                   --map /example-aros/packages/x86_64-aros-v1-native=DIR ...
                   [--log requests.log] [--pid FILE] [--slow-if FILE]

Each --map serves one drawer at one URL path. GET and HEAD only; anything
outside the maps is 404. The log has one line per request, so a test can
show which files a guest fetched. Stop it with SIGTERM. While the file
named by --slow-if exists, files are sent at 32 KiB a second, so a test
can cut the connection in the middle of a download.
"""
import argparse, http.server, os, ssl, sys, threading, urllib.parse


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cert', required=True)
    ap.add_argument('--key', required=True)
    ap.add_argument('--port', type=int, default=443)
    ap.add_argument('--map', action='append', default=[], help='URL-PATH=DIRECTORY')
    ap.add_argument('--log')
    ap.add_argument('--pid')
    ap.add_argument('--slow-if')
    a = ap.parse_args()
    maps = []
    for m in a.map:
        url, _, directory = m.partition('=')
        url = url.strip('/')
        maps.append(('/' + url if url else '', os.path.realpath(directory)))
    maps.sort(key=lambda m: -len(m[0]))
    lock = threading.Lock()

    class Handler(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, path):
            path = urllib.parse.unquote(urllib.parse.urlsplit(path).path)
            for url, directory in maps:
                if path == url or path.startswith(url + '/'):
                    rel = os.path.normpath(path[len(url):].lstrip('/')) if path != url else '.'
                    if rel.startswith('..'):
                        return '/nonexistent'
                    return os.path.join(directory, rel)
            return '/nonexistent'

        def copyfile(self, source, outputfile):
            if not (a.slow_if and os.path.exists(a.slow_if)):
                return super().copyfile(source, outputfile)
            import time
            while True:
                block = source.read(4096)
                if not block:
                    break
                outputfile.write(block)
                outputfile.flush()
                time.sleep(0.125)

        def list_directory(self, path):
            self.send_error(404)

        def log_message(self, fmt, *args):
            if a.log:
                with lock, open(a.log, 'a') as f:
                    f.write('%s %s\n' % (self.address_string(), fmt % args))

    server = http.server.ThreadingHTTPServer(('0.0.0.0', a.port), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(a.cert, a.key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    if a.pid:
        with open(a.pid, 'w') as f:
            f.write(str(os.getpid()))
    print(f'serving on port {a.port}: ' + ', '.join(u or '/' for u, _ in maps), flush=True)
    server.serve_forever()


if __name__ == '__main__':
    sys.exit(main())
