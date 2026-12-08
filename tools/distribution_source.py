"""Package only the committed source tree, never workstation edits."""
import subprocess


def archive_source(root, destination):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root)

    revision = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Commit or isolate staged and unstaged changes before packaging")
    git("archive", "--format=zip", "--output", str(destination.resolve()), revision)
    return revision
