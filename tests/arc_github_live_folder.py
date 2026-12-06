# SPDX-License-Identifier: GPL-3.0-only
"""Run the actual GitHub CLI against an offline Windows socket and a disposable Space."""
import argparse
from contextlib import contextmanager, nullcontext
import ctypes
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import tempfile
import threading
from unittest.mock import patch

from tests.arc_folders_smoke import source_fixture
from tests.arc_visual_smoke import windows
from tests.timed_archive_smoke import launched, wait_for
from tools.arc_transfer import prepare_profile


class Repo:
    account = "MOCK_user"
    items = [{"title": "Private synthetic PR", "url": "https://github.com/fixture/private/pull/7"}]
    requests = 0
    searches = 0


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/user":
            self.reply({"login":"fixture","node_id":self.server.account})
        elif self.path.startswith("/user/teams?"):
            self.reply([{"organization":{"login":"example"},"slug":"engineering"}])
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/graphql":
            self.send_error(404)
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        query = body["variables"]["queryText"]
        for expected in ("is:open","is:pr","author:fixture","review-requested:fixture",
                         "team-review-requested:example/engineering"):
            assert expected in query, query
        self.server.searches += 1
        self.reply({"data":{"viewer":{"id":self.server.account},"search":{
            "nodes":self.server.items,"issueCount":len(self.server.items),
            "pageInfo":{"hasNextPage":False,"endCursor":None}}}})

    def reply(self, data):
        assert self.headers["Host"] == "api.github.com"
        assert self.headers["Authorization"].split()[-1] == "browsr-local-fixture"
        self.server.requests += 1
        wire = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(wire)))
        self.end_headers()
        self.wfile.write(wire)

    def log_message(self, *args):
        pass


@contextmanager
def mock_github():
    # Python builds for Windows may omit AF_UNIX. Winsock supports it natively.
    class Address(ctypes.Structure):
        _fields_ = [("family",ctypes.c_ushort),("path",ctypes.c_char * 108)]

    with tempfile.TemporaryDirectory(prefix="bgh-") as location:
        pathname = Path(location) / "api.sock"
        encoded = os.fsencode(pathname)
        if len(encoded) >= 108:
            raise ValueError("The fixture needs a short Windows temporary directory")
        listener = socket.socket(1,socket.SOCK_STREAM)
        api = ctypes.WinDLL("ws2_32")
        api.accept.restype = ctypes.c_size_t
        address = Address(1,encoded)
        if api.bind(ctypes.c_size_t(listener.fileno()),ctypes.byref(address),ctypes.sizeof(address)):
            raise OSError(api.WSAGetLastError(),"Unable to open local GitHub fixture socket")
        listener.listen()
        repo = Repo()
        stop = threading.Event()
        errors = []
        def handle():
            try:
                while not stop.is_set():
                    if not select.select([listener],[],[],.1)[0]:
                        continue
                    number = api.accept(ctypes.c_size_t(listener.fileno()),None,None)
                    with socket.socket(1,socket.SOCK_STREAM,fileno=number) as peer:
                        peer.settimeout(8)
                        Handler(peer,("fixture",0),repo)
            except Exception as error:
                errors.append(error)
        worker = threading.Thread(target=handle,daemon=True)
        worker.start()
        (Path(location)/"config.yml").write_text("http_unix_socket: '" + str(pathname) + "'\n")
        env = dict(GH_CONFIG_DIR=location, GH_TOKEN="browsr-local-fixture",
                   GITHUB_TOKEN="browsr-local-fixture", GH_NO_UPDATE_NOTIFIER="1",
                   GH_PROMPT_DISABLED="1", HTTPS_PROXY="http://127.0.0.1:1",
                   HTTP_PROXY="http://127.0.0.1:1", NO_PROXY="localhost,127.0.0.1")
        try:
            with patch.dict(os.environ,env):
                yield repo
        finally:
            stop.set()
            worker.join(10)
            listener.close()
            if errors: raise errors[0]


def check(executable, scratch):
    with mock_github() as repo:
        cli = Path(os.environ["ProgramFiles"])/"GitHub CLI/gh.exe"
        if not cli.is_file():
            raise SystemExit("This optional integration test needs the official GitHub CLI for Windows.")
        output = subprocess.check_output([str(cli),"api","--hostname","github.com","user",
                                          "--jq","{login,node_id}"],text=True,timeout=15)
        assert json.loads(output)["node_id"] == repo.account
        if not executable:
            flags=[str(cli),"api","--hostname","github.com","--paginate","--slurp"]
            teams=json.loads(subprocess.check_output([*flags,"user/teams?per_page=100"],timeout=15))
            assert teams[0][0]["slug"]=="engineering"
            query="query($queryText:String!, $endCursor:String) { viewer { id } search(query:$queryText,type:ISSUE,first:100,after:$endCursor) { issueCount pageInfo { hasNextPage endCursor } nodes { ... on PullRequest { title url } } } }"
            variables="queryText=is:open is:pr (author:fixture OR review-requested:fixture OR team-review-requested:example/engineering)"
            graph=json.loads(subprocess.check_output([*flags,"graphql","-f","query="+query,"-f",variables],timeout=15))
            assert graph[0]["data"]["viewer"]["id"]==repo.account
            assert graph[0]["data"]["search"]["nodes"]==repo.items
            print("PASS isolated GitHub CLI account, team list and paginated GraphQL search")
            return
        temp=(nullcontext(tempfile.mkdtemp(prefix="browsr-live-",dir=scratch))
              if os.getenv("BROWSR_KEEP_FIXTURE") else tempfile.TemporaryDirectory(prefix="browsr-live-",dir=scratch))
        with temp as directory:
            root=Path(directory)
            source,profile=root/"arc",root/"profile"
            source.mkdir()
            fixture=source_fixture("http://127.0.0.1:1")
            fixture["sidebar"]["containers"][0]["spaces"].extend(["d",{"title":"Destination","containerIDs":[]}])
            (source/"StorableSidebar.json").write_text(json.dumps(fixture))
            transfer=prepare_profile(source,profile,None)
            sid=transfer["spaces"][0]["id"]
            def prefs():
                return json.loads((profile/"Default/Preferences").read_bytes())["browsr"]
            def records():
                return {key:entry for key,entry in prefs().get("pins",{}).get("catalog",{}).get("records",{}).items()
                        if key.startswith("github:"+sid+":")}
            def action(pid, label):
                hwnd=wait_for(lambda: next((h for h,title in windows(pid) if "Browsr" in title),None))
                ctypes.windll.user32.ShowWindow(ctypes.c_void_p(hwnd),4)
                subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",
                    str(Path(__file__).with_name("arc_space_export_input.ps1")),str(hwnd),str(pid),label],
                    check=True,timeout=50)
            with launched(executable,profile,importing=True,headless=True):
                wait_for(lambda:(profile/"Browsr import result.txt").is_file())
            native_flags=["--force-renderer-accessibility","--enable-features=NetworkServiceInProcess2"]
            with launched(executable,profile,extra_args=native_flags) as pages:
                wait_for(pages)
                action(pages.browser_pid,"LiveCancel")
                assert repo.searches == 0
                action(pages.browser_pid,"LiveConnect")
                try:
                    wait_for(lambda:len(records())==1)
                except AssertionError:
                    print("Fixture:", directory, "requests:",repo.requests,"searches:",repo.searches,
                          "profiles:",[str(p.relative_to(profile)) for p in profile.glob("*/Preferences")], flush=True)
                    raise
                saved=records()
                assert next(iter(saved.values()))["home"]==repo.items[0]["url"]
                assert prefs()["live_folders"]["github"]["account"]==repo.account
                repo.account="other"
                start=repo.requests
                action(pages.browser_pid,"LiveRefresh")
                wait_for(lambda:repo.requests>start)
                assert records()==saved
            repo.account="MOCK_user"
            repo.items=[]
            with launched(executable,profile,extra_args=native_flags) as pages:
                wait_for(lambda: not records())
                folder=lambda: prefs()["sidebar"]["folder_rows"][sid]
                assert any(row.get("folder")=="Pull Requests" for row in folder())
                action(pages.browser_pid,"LiveRemove")
                wait_for(lambda:all(row.get("folder")!="Pull Requests" for row in folder()))
            print("PASS native optional subscription, authenticated account binding, private PR, restart reconciliation and disconnect")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable",nargs="?",type=Path)
    parser.add_argument("--scratch",type=Path)
    args=parser.parse_args()
    check(args.executable,args.scratch)
