# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""A Git repository that the tested host serves, with commits signed by keys made here."""

import time
from contextlib import contextmanager

WORK = "/root/goabonga-vps-flux-test"
PORT = 18083
GIT = f"GNUPGHOME={WORK}/gpg git -C {WORK}/repository"

# Serves the repositories of a directory over HTTP, with the program of git.
SERVER = """
import http.server, os, subprocess, sys
class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self):
        path, _, query = self.path.partition("?")
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        env = dict(os.environ, GIT_PROJECT_ROOT=sys.argv[2], GIT_HTTP_EXPORT_ALL="1", PATH_INFO=path,
                   QUERY_STRING=query, REQUEST_METHOD=self.command,
                   CONTENT_TYPE=self.headers.get("Content-Type", ""), CONTENT_LENGTH=str(len(body)),
                   HTTP_CONTENT_ENCODING=self.headers.get("Content-Encoding", ""),
                   GIT_PROTOCOL=self.headers.get("Git-Protocol", ""))
        out = subprocess.run(["git", "http-backend"], input=body, env=env, stdout=subprocess.PIPE).stdout
        head, _, content = out.partition(b"\\r\\n\\r\\n")
        fields = dict(line.split(": ", 1) for line in head.decode().split("\\r\\n"))
        self.send_response(int(fields.pop("Status", "200").split()[0]))
        for name, value in fields.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)
    do_GET = do_POST = answer
http.server.ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1])), Handler).serve_forever()
"""


class Repository:
    """The repository that Flux follows."""

    def __init__(self, host):
        self.host = host

    def key(self, name):
        gpg = f"GNUPGHOME={WORK}/gpg gpg --batch --quiet"
        self.host.check_output(f"{gpg} --passphrase '' --quick-gen-key {name}@example.com ed25519 sign never")
        return self.host.check_output(f"{gpg} --armor --export {name}@example.com")

    def commit_all(self, signer="trusted"):
        """Commits the files as they are, signed by the given key, or not signed."""
        sign = f"-S{signer}@example.com" if signer else "--no-gpg-sign"
        self.host.check_output(f"{GIT} add -A && {GIT} commit -q {sign} -m 'a test'")

    def commit(self, value, signer="trusted", directory="wanted"):
        """Changes the value, or removes it, in a commit signed by the given key, or not signed."""
        path = f"{WORK}/repository/{directory}"
        manifest = (
            "apiVersion: v1\nkind: ConfigMap\n"
            f"metadata: {{name: fluxtest, namespace: default}}\ndata: {{value: {value}}}"
        )
        content = f"cat > {path}/value.yaml <<'YAML'\n{manifest}\nYAML"
        self.host.check_output(f"mkdir -p {path} && touch {path}/.keep")
        self.host.check_output(content if value else f"rm {path}/value.yaml")
        self.commit_all(signer)

    def tag(self, name):
        self.host.check_output(f"{GIT} tag {name}")


@contextmanager
def serve(host):
    host.check_output(f"mkdir -m 700 {WORK} {WORK}/gpg && git init -q -b main {WORK}/repository")
    host.check_output(f"{GIT} config user.name test && {GIT} config user.email trusted@example.com")
    host.check_output(f"cat > {WORK}/server.py <<'PYTHON'\n{SERVER}\nPYTHON")
    host.check_output(
        f"systemd-run --quiet --collect --unit=fluxtest-git --setenv=HOME=/root python3 {WORK}/server.py {PORT} {WORK}"
    )
    try:
        yield Repository(host)
    finally:
        host.run("systemctl stop fluxtest-git")
        host.run(f"GNUPGHOME={WORK}/gpg gpgconf --kill all; rm -r {WORK}")


def eventually(check, timeout=90):
    deadline = time.monotonic() + timeout
    while not (done := check()) and time.monotonic() < deadline:
        time.sleep(1)
    return done
