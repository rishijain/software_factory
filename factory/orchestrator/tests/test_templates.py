"""Building images and templates with a fake `sbx`, on real throwaway git repos."""
import json
import unittest
from pathlib import Path
from unittest import mock

import test_orchestrator as base  # puts the program on sys.path

import cli
import dashboard
import declarations
import fakes
import gitcmd
import publishing
import sbx
import templates


class FakeSbx(sbx.Sbx):
    """Remembers templates and commands. `fail` is a word: a command containing it fails."""

    def __init__(self):
        self.saved, self.sandboxes, self.commands, self.copied, self.fail = set(), {}, [], {}, None

    def run(self, *args, log=None, timeout=None):
        command = " ".join(map(str, args))
        self.commands.append(command)
        if log:
            log.write(f"$ sbx {command}\n")
        if self.fail and self.fail in command:
            raise sbx.SbxError(f"sbx {args[0]} failed with exit 1")
        if args[0] == "create":
            self.sandboxes[args[2]] = args[4]
        elif args[0] == "rm":
            if not self.sandboxes.pop(args[-1], None):
                raise sbx.SbxError("no such sandbox")
        elif args[0] == "cp":
            self.copied[args[2]] = Path(args[1]).read_bytes()
        elif args[:2] == ("template", "save"):
            assert args[2] in self.sandboxes
            self.saved.add(args[3])
        elif args[:2] == ("template", "rm"):
            self.saved.remove(args[-1])
        return ""

    def templates(self):
        return set(self.saved)

    def builds(self):
        return [c.split()[-1] for c in self.commands if c.startswith("template save")]


class TemplateCase(base.FactoryCase):
    def setUp(self):
        super().setUp()
        self.commit(**{"Gemfile": "gem 'rails'\n", "Gemfile.lock": "rails\n", ".ruby-version": "3.4.0\n",
                       "secret.rb": "code\n"})
        self.declare(self.home, "app")
        self.sbx = FakeSbx()
        self.templates = templates.Templates(self.home, publishing.LocalPublisher(self.home), self.sbx,
                                             recheck_seconds=0)

    def commit(self, **files):
        for name, content in files.items():
            (self.repo / name).write_text(content)
        gitcmd.git(self.repo, "add", "-A")
        gitcmd.git(self.repo, "commit", "-q", "-m", "change")

    def declare(self, home, project, setup="bundle install", extra=""):
        (home / "projects" / f"{project}.toml").write_text(
            f'setup = ["{setup}"]\nservices = ["postgres"]\nsetup_hosts = ["rubygems.org:443"]\n{extra}')


class Building(TemplateCase):
    def test_base_then_project_from_the_lockfiles_alone(self):
        tag = self.templates.ensure("app")
        base_tag, project_tag = self.sbx.builds()
        self.assertRegex(base_tag, r"^factory-base:[0-9a-f]{12}$")
        self.assertEqual(tag, project_tag)
        self.assertRegex(tag, r"^factory-p-app:[0-9a-f]{12}$")
        given = {target.split(":", 1)[1] for target in self.sbx.copied if target.startswith("factory-build-p-app:")}
        self.assertEqual({"/tmp/setup/Gemfile", "/tmp/setup/Gemfile.lock", "/tmp/setup/.ruby-version",
                          "/tmp/setup.sh"}, given)
        self.assertIn(b"bundle install", self.sbx.copied["factory-build-p-app:/tmp/setup.sh"])
        self.assertFalse(self.sbx.sandboxes)  # both build sandboxes are gone
        creates = [c for c in self.sbx.commands if c.startswith("create")]
        self.assertFalse(any("--clone" in c for c in creates))  # no repo in a build sandbox
        self.assertFalse(any("anthropic" in c for c in self.sbx.commands))

    def test_the_base_branch_not_the_working_copy(self):
        (self.repo / "Gemfile").write_text("gem 'half-typed'\n")
        self.templates.ensure("app")
        self.assertEqual(b"gem 'rails'\n", self.sbx.copied["factory-build-p-app:/tmp/setup/Gemfile"])

    def test_rebuilt_only_when_what_goes_in_changes(self):
        first = self.templates.ensure("app")
        self.commit(**{"secret.rb": "more code\n"})
        self.assertEqual(first, self.templates.ensure("app"))
        self.assertEqual(2, len(self.sbx.builds()))
        self.commit(**{"Gemfile.lock": "rails\npg\n"})
        second = self.templates.ensure("app")
        self.declare(self.home, "app", setup="bundle install --jobs 8")
        third = self.templates.ensure("app")
        self.assertEqual(3, len({first, second, third}))
        self.assertEqual([third], [t for t in self.sbx.saved if t.startswith("factory-p-")])
        self.assertEqual(1, len([t for t in self.sbx.builds() if t.startswith("factory-base:")]))

    def test_other_peoples_templates_are_left(self):
        self.sbx.saved = {"factory-base:v1", "factory-p-app:v1"}
        self.templates.ensure("app")
        self.assertLessEqual({"factory-base:v1", "factory-p-app:v1"}, self.sbx.saved)

    def test_a_failure_is_not_repeated_until_something_changes(self):
        self.sbx.fail = "bash /tmp/setup.sh"
        for _ in range(2):
            with self.assertRaises(templates.Held):
                self.templates.ensure("app")
        self.assertEqual(1, sum("bash /tmp/setup.sh" in c for c in self.sbx.commands))
        self.assertFalse(self.sbx.sandboxes)
        log = (self.home / "templates" / "app.log").read_text()
        self.assertIn("bash /tmp/setup.sh", log)  # the build's own output is kept
        self.assertIn("FAILED: sbx exec failed", log)
        self.sbx.fail = None
        self.templates.forget_failures()  # the next start
        self.assertTrue(self.templates.ensure("app"))
        self.assertEqual("ready", templates.states(self.home)["app"]["status"])

    def test_what_stops_a_build_before_it_starts(self):
        (self.home / "projects" / "app.toml").unlink()
        with self.assertRaisesRegex(templates.Held, "no declaration"):
            self.templates.ensure("app")
        self.declare(self.home, "app")
        gitcmd.git(self.repo, "rm", "-q", ".ruby-version")
        gitcmd.git(self.repo, "commit", "-q", "-m", "drop")
        with self.assertRaisesRegex(templates.Held, "no .ruby-version"):
            self.templates.ensure("app")
        self.assertEqual([], self.sbx.commands)
        self.assertIn("no .ruby-version", (self.home / "templates" / "app.log").read_text())

    def test_names_sbx_allows(self):
        self.assertEqual("factory-p-app", templates.repository("app"))
        self.assertRegex(templates.repository("My_App"), r"^factory-p-my-app-[0-9a-f]{6}$")
        self.assertNotEqual(templates.repository("my_app"), templates.repository("my.app"))

    def test_a_failing_setup_command_ends_the_script(self):
        script = templates.setup_script(["false && true", "echo 'not reached'"])
        script = "\n".join(line for line in script.splitlines() if not line.startswith(("apt-get", "cd ")))
        done = base.subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(1, done.returncode)
        self.assertNotIn("\nnot reached", done.stdout)


class Declarations(TemplateCase):
    def test_mistakes_are_refused(self):
        for bad in ('setup = "x"', 'services = ["redis"]', 'setup_hosts = ["**"]', 'setup_hosts = ["*.org:443"]',
                    'setup_hosts = ["api.anthropic.com:443"]', 'job_hosts = ["rubygems.org"]',
                    'setup_host = []', "[env]\nA = 1", "["):
            (self.home / "projects" / "app.toml").write_text(bad)
            with self.assertRaises(declarations.DeclarationError, msg=bad):
                declarations.load(self.home, "app")

    def test_the_example_is_valid(self):
        example = Path(base.PROGRAM).parent / "projects" / "_template.toml"
        (self.home / "projects" / "app.toml").write_bytes(example.read_bytes())
        self.assertEqual(("postgres",), declarations.load(self.home, "app").services)


class Holding(TemplateCase):
    def setUp(self):
        super().setUp()
        other = self.repo.parent / "other"
        gitcmd.git(self.repo.parent, "clone", "-q", str(self.repo), str(other))
        registry = json.loads((self.home / "projects.json").read_text())
        registry["other"] = {"path": str(other), "base_branch": "main"}
        (self.home / "projects.json").write_text(json.dumps(registry))
        (self.home / "projects" / "other.md").write_text("# other\n")
        self.queue("- [ ] [app] first", "- [ ] [other] second")

    def runner(self):
        return cli.build_runner(self.home, fakes.FakeAgents(), fakes.FakeSandboxes(), templates=self.templates)

    def test_a_failed_build_holds_only_that_project(self):
        self.declare(self.home, "other", setup="make other")
        self.declare(self.home, "app", setup="make app")
        original = self.sbx.copy

        def copy(source, name, target, log=None):
            if name == "factory-build-p-app":
                raise sbx.SbxError("app's build broke")
            original(source, name, target, log=log)

        with mock.patch.object(self.sbx, "copy", copy):
            runner = self.runner()
            self.assertTrue(runner.run_next())
            self.assertFalse(runner.run_next())
        job, = runner.store.all()
        self.assertEqual(("other", "ready"), (job["project"], job["stage"]))
        self.assertRegex(job["template"], r"^factory-p-other:")
        self.assertIn("- [ ] [app] first", (self.home / "queue.md").read_text())

        shown = dashboard.state(self.home, lambda: None)
        self.assertEqual([("app", "failed", "app's build broke")],
                         [(t["project"], t["status"], t["note"]) for t in shown["templates"]])
        self.assertEqual("project held: its template could not be built", shown["waiting"][0]["why"])

    def test_the_build_log_is_served(self):
        self.sbx.fail = "setup.sh"
        self.assertFalse(self.runner().run_next())
        server = dashboard.serve(self.home, 0, lambda: None)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/api/templates/"
        with base.urllib.request.urlopen(url + "app/log") as response:
            self.assertIn("FAILED", response.read().decode())
            self.assertTrue(response.headers["Content-Type"].startswith("text/plain"))
        for path in ("../log", "%2e%2e/log", "app/../../config.json", "nothing/log"):
            with self.assertRaises(base.urllib.error.HTTPError) as caught:
                base.urllib.request.urlopen(url + path)
            caught.exception.close()


if __name__ == "__main__":
    unittest.main()
