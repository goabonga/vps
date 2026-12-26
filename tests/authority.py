# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""The internal authority of a cluster made for a test: scripts/step-ca.py makes it."""

import hashlib
import io
import os
import subprocess
import tarfile
import urllib.request
from pathlib import Path

import yaml

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "step-ca.py"
STEP = "https://github.com/smallstep/cli/releases/download/v0.31.0/step_linux_0.31.0_amd64.tar.gz"
STEP_DIGEST = "a7e13726efa8782f3d5459174dacf602ab3514b9431f2d42a6a75950b7685e5f"


class Authority:
    """Its root is in `directory`, which must be new for each cluster."""

    def __init__(self, directory, shell):
        self.directory = directory
        self.printed = ""
        self.command = directory / "step"
        self.environment = {**os.environ, "STEP": str(self.command), "KUBECTL": f"{shell} /usr/local/bin/k3s kubectl"}

    def download(self):
        """The command of Smallstep, that a runner does not have."""
        with urllib.request.urlopen(STEP, timeout=120) as answer:
            archive = answer.read()
        assert hashlib.sha256(archive).hexdigest() == STEP_DIGEST
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            program = next(item for item in files if item.name.endswith("/bin/step"))
            self.command.write_bytes(files.extractfile(program).read())
        self.command.chmod(0o700)

    def script(self, action, directory=None):
        password = self.directory / "password"
        password.write_text("only for this test")
        command = [SCRIPT, action, "development", "--directory", directory or self.directory / "root"]
        command += ["--root-password-file", password]
        run = subprocess.run(command, env=self.environment, capture_output=True, text=True, check=False)
        self.printed += run.stdout + run.stderr
        return run

    def settings(self):
        """Makes the authority once, and gives the variables of the components that need it."""
        if not self.command.exists():
            self.download()
        run = self.script("init")
        assert run.returncode == 0, run.stderr
        public = yaml.safe_load(run.stdout)
        return {"step-ca": {"step_ca_root": public["step_ca_root"]}, "step-issuer": public}
