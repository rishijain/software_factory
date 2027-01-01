"""Real Docker Sandboxes, no Claude calls. Run on request; it takes a few minutes.

    FACTORY_REAL_SANDBOX=/path/to/a/rails/app python3.12 factory/orchestrator/tests/test_real_sandbox.py -v

Optional: FACTORY_REAL_DECLARATION=<its .toml> (default: projects/_template.toml) and FACTORY_REAL_BRANCH.
Builds the images and a throwaway template from the app's base branch, then runs its tests in a new
sandbox that may reach only the declaration's job hosts. The app itself is only read. The base image is
kept, as the factory uses it too.
"""
import contextlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROGRAM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROGRAM))

import declarations  # noqa: E402
import publishing  # noqa: E402
import sbx  # noqa: E402
import templates  # noqa: E402

PROJECT, JOB = "realtest", "factory-realtest-job"
APP = os.environ.get("FACTORY_REAL_SANDBOX")


@unittest.skipUnless(APP, "set FACTORY_REAL_SANDBOX to a Rails app to run")
class RealSandbox(unittest.TestCase):
    def test_a_sandbox_from_the_template_runs_the_projects_tests(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        home = Path(scratch.name).resolve() / "factory"
        (home / "projects").mkdir(parents=True)
        (home / "projects.json").write_text(json.dumps({PROJECT: {
            "path": str(Path(APP).resolve()), "base_branch": os.environ.get("FACTORY_REAL_BRANCH", "main")}}))
        declared = os.environ.get("FACTORY_REAL_DECLARATION") or PROGRAM.parent / "projects" / "_template.toml"
        (home / "projects" / f"{PROJECT}.toml").write_bytes(Path(declared).read_bytes())
        declaration = declarations.load(home, PROJECT)

        commands, publisher = sbx.Sbx(), publishing.LocalPublisher(home)
        builder = templates.Templates(home, publisher, commands)
        try:
            tag = builder.ensure(PROJECT)
        except templates.Held as held:
            built = (home / "templates" / f"{PROJECT}.log").read_text()
            self.fail(f"{held}\n{built[-4000:]}")
        self.addCleanup(commands.remove_template, tag)
        self.assertIn(tag, commands.templates())

        clone, commit = publisher.prepare(PROJECT)
        subprocess.run(["git", "-C", clone, "checkout", "-q", "--detach", commit], check=True)
        with contextlib.suppress(sbx.SbxError):
            commands.remove(JOB)
        self.addCleanup(commands.remove, JOB)
        commands.create(JOB, tag, "6g", clone=clone)
        commands.allow(JOB, declaration.job_hosts)
        commands.start_services(JOB, declaration.services)

        def inside(script):
            return commands.execute(JOB, "bash", "-c", f"cd {shlex.quote(str(clone))} && {script}",
                                    env=declaration.env)

        self.assertIn("157.", inside("chromium --version"))
        self.assertIn("157.", inside("chromedriver --version"))
        self.assertIn("2.1.306", inside("claude --version"))
        output = inside("CI=true bin/rails db:test:prepare test 2>&1")
        print(output[-1500:])
        # Not the exit code alone: rails can exit 0 after a step aborted.
        self.assertRegex(output, r"[1-9]\d* runs, .* 0 failures, 0 errors")


if __name__ == "__main__":
    unittest.main()
