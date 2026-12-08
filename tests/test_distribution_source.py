import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.distribution_source import archive_source


class SourcePrivacyTests(unittest.TestCase):
    def test_only_committed_source_can_ship(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root)
            git("init", "-q")
            (root / "README.md").write_text("reviewed")
            git("add", "README.md")
            git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                "commit", "-qm", "fixture")
            (root / "History").write_text("not for release")
            out = root / "source.zip"
            revision = archive_source(root, out)
            self.assertEqual(revision, git("rev-parse", "HEAD").decode().strip())
            with zipfile.ZipFile(out) as bundle:
                self.assertEqual(bundle.namelist(), ["README.md"])
            out.unlink()
            (root / "README.md").write_text("private edit")
            with self.assertRaises(ValueError):
                archive_source(root, out)
            self.assertFalse(out.exists())
            git("add", "README.md")
            with self.assertRaises(ValueError):
                archive_source(root, out)

class RuntimePrivacyTests(unittest.TestCase):
    def test_reject_extra_or_substituted_files(self):
        from tools.package_windows_download import check_runtime_paths
        for paths in (["Default/History"], ["locales/fr.pak", "Cookies"],
                      ["arc-importer/tcl/Bookmarks"], ["chrome.exe", "unknown.dll"]):
            with self.assertRaises(ValueError):
                check_runtime_paths(paths, "159.0.8154.59")

class DistributionWorkflowTests(unittest.TestCase):
    def test_upload_requires_separate_opt_in(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/desktop-downloads.yml").read_text()
        self.assertIn("upload_downloads:", workflow)
        self.assertIn("default: false", workflow.split("upload_downloads:", 1)[1].split("permissions:", 1)[0])
        uploads = workflow.split("- uses: actions/upload-artifact@")[1:]
        self.assertEqual(len(uploads), 2)
        for step in uploads:
            self.assertEqual(step.splitlines()[1].strip(), "if: inputs.upload_downloads == true")
