"""Exercise Browsr's redistributed Python/Tk importer against synthetic Arc files only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

from tools.importer_package import importer_files


def verify(runtime, scratch):
    bundle = runtime / "arc-importer"
    source = scratch / "Synthetic Arc"
    source.mkdir()
    sidebar = source / "StorableSidebar.json"
    sidebar.write_text(json.dumps({"sidebar": {"containers": [{"spaces": [
        "test-space", {"title": "Synthetic Space", "profile": {"default": {}}}]}]}}), encoding="utf-8")
    before = hashlib.sha256(sidebar.read_bytes()).hexdigest()
    environment = {**os.environ, "LOCALAPPDATA": str(scratch), "PYTHONPATH": str(scratch / "poison"),
                   "PYTHONHOME": str(scratch / "missing"), "PATH": os.environ["SystemRoot"] + "\\System32"}
    args = [str(bundle / "pythonw.exe"), "-I", "-B"]
    easels = scratch / "Synthetic Easels.zip"
    with ZipFile(easels, "w") as archive:
        archive.writestr("index.html", "<a href='page.htm'>Easel</a>")
        archive.writestr("page.htm", "<p>Fixture</p>")
    subprocess.run([*args, "-m", "browsr_arc_importer", "easels", "--source", str(easels),
                    "--destination", str(scratch / "Collection")], env=environment,
                   cwd=scratch, check=True, timeout=35)
    assert (scratch / "Collection/Arc Easels.zip").read_bytes() == easels.read_bytes()
    result = subprocess.run([*args, "-m", "browsr_arc_importer", "stage", "--source", str(source),
                             "--destination", str(scratch / "Staged"), "--all", "--easels", str(easels)], env=environment,
                            cwd=scratch, capture_output=True, timeout=35)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    staged = json.loads((scratch / "Staged/Profile 1/Browsr import.json").read_bytes())
    assert [space["name"] for space in staged["spaces"]] == ["Synthetic Space"]
    assert (scratch / "Staged/Easels/Arc Easels.zip").read_bytes() == easels.read_bytes()
    assert json.loads((scratch / "Staged/Import summary.json").read_bytes())["easels"]["pages"] == 2
    # Open the real GUI and verify its asynchronous source picker without taking keyboard focus.
    probe = """
import json, runpy, sys, tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
report, source, browser = map(Path, sys.argv[1:])
collection = report.parent / 'GUI Collection'
filedialog.askopenfilename = lambda **options: str(report.parent / 'Synthetic Easels.zip')
filedialog.asksaveasfilename = lambda **options: str(collection)
class QuietWindow(tk.Tk):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.withdraw()
        self.requested_easels = False
        self.after(40, self.check_preview)
        self.after(12000, self.destroy)
    def check_preview(self):
        def descend(w):
            yield w
            for child in w.winfo_children(): yield from descend(child)
        widgets=list(descend(self))
        tree=next((w for w in widgets if isinstance(w,ttk.Treeview)),None)
        easel_button = next((w for w in widgets if isinstance(w,ttk.Button) and w.cget('text') == 'Save Easels ZIP…'), None)
        if tree and easel_button and tree.get_children() and any('Synthetic Space' in str(tree.item(i)) for i in tree.get_children()):
            if not self.requested_easels and easel_button.instate(['!disabled']):
                self.requested_easels = True
                easel_button.invoke()
            if (collection / 'Inventory.json').is_file() and easel_button.instate(['!disabled']):
                report.write_text(json.dumps(dict(title=self.title(),source=tree.item(tree.get_children()[0])['values'][0],
                    interpreter=sys.executable,paths=sys.path)),encoding='utf-8')
                self.destroy()
                return
        self.after(60,self.check_preview)
tk.Tk=QuietWindow
sys.argv=['browsr_arc_importer','gui','--browser',str(browser),'--source',str(source)]
runpy.run_module('browsr_arc_importer',run_name='__main__')
"""
    evidence = scratch / "picker.json"
    result = subprocess.run([*args, "-c", probe, str(evidence), str(source), str(runtime / "chrome.exe")],
                            cwd=scratch, env=environment, capture_output=True, timeout=25)
    if result.returncode or not evidence.exists():
        raise RuntimeError("Bundled picker failed: " + result.stderr.decode(errors="replace"))
    observed = json.loads(evidence.read_bytes())
    assert observed["title"] == "Import from Arc · Browsr" and observed["source"] == "Synthetic Space"
    assert all(Path(p).is_relative_to(bundle) for p in observed["paths"])
    assert (scratch / "GUI Collection/Arc Easels.zip").read_bytes() == easels.read_bytes()
    assert before == hashlib.sha256(sidebar.read_bytes()).hexdigest()
    print("PASS packaged picker, staged profile and standalone/attached Easel imports; interpreter paths are inside the release.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, help="Already-installed version directory")
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="Browsr package QA ", dir=args.scratch) as temporary:
        scratch = Path(temporary)
        runtime = args.runtime.resolve() if args.runtime else scratch / "Runtime"
        if not args.runtime:
            first = scratch / "first"
            second = scratch / "second"
            first.mkdir()
            second.mkdir()
            manifest = importer_files(first)
            repeat = importer_files(second)
            assert set(manifest) == set(repeat)
            for rel, source in manifest.items():
                if source != repeat[rel]:
                    assert source.read_bytes() == repeat[rel].read_bytes()
                target = runtime / rel
                target.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(source, target)
            print("PASS reproducible package contents including licenses and launcher,", len(manifest), "files")
        verify(runtime, scratch)


if __name__ == "__main__":
    main()
