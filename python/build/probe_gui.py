"""Read a private bundle copy in an isolated, hidden, read-only SB3U GUI.
Only the temporary test process is controlled. The source and existing windows are never modified.
"""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from queue import Queue, Empty
from threading import Thread
from tempfile import TemporaryDirectory
import argparse, hashlib, json, os, shutil, subprocess, sys
from validate_bundle import ROOT, read_bundle, audit_data


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest().upper()


class IsolatedGUI:
    """Synchronous JSONL client. Intended for disposable tests, not interactive editing."""
    def __init__(self, executable: Path, temp: Path, timeout: int = 45):
        self.executable, self.temp, self.timeout = executable, temp, timeout
        self.seq, self.lines = 0, Queue()
        self.process = None
        self.exit_code = None

    def __enter__(self):
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        args = [str(self.executable), "--hidden"]
        self.process = subprocess.Popen(args, cwd=self.executable.parent,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={**os.environ,"TEMP":str(self.temp),"TMP":str(self.temp)},
            creationflags=subprocess.CREATE_NO_WINDOW, startupinfo=startup)
        def receive():
            for line in self.process.stdout:
                self.lines.put(line)
            self.lines.put(None)
        self.reader = Thread(target=receive, daemon=True)
        self.reader.start()
        try:
            self.ready = self._get()
            if not self.ready.get("ready") or self.ready.get("pid") != self.process.pid:
                raise RuntimeError("Failed to start private GUI: " + str(self.ready))
        except Exception:
            self._finish()
            raise
        return self

    def _get(self):
        try:
            line = self.lines.get(timeout=self.timeout)
        except Empty:
            raise TimeoutError("No response from the private test GUI")
        if not line:
            raise RuntimeError("Test GUI exited before responding")
        return json.loads(line)

    def ask(self, op, *, expect_error=False, **kwargs):
        self.seq += 1
        self.process.stdin.write((json.dumps(dict(seq=self.seq,op=op,**kwargs),ensure_ascii=False)+"\n").encode())
        self.process.stdin.flush()
        reply = self._get()
        if reply.get("seq") != self.seq:
            raise RuntimeError(f"Unexpected response sequence: {reply!r}")
        if expect_error:
            if reply.get("ok"):
                raise RuntimeError("Expected command to be blocked: " + op)
            return reply.get("error","")
        if not reply.get("ok"):
            raise RuntimeError(f"{op}: {reply.get('error')}")
        return reply.get("result")

    def _finish(self):
        if self.process and self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                # This PID always belongs to our disposable hidden test copy.
                self.process.kill()
                self.process.wait(timeout=8)
                raise TimeoutError("The disposable test GUI did not exit after stdin closed")
        self.reader.join(timeout=2)
        self.process.stdout.close()
        self.exit_code = self.process.returncode

    def __exit__(self, typ, value, tb):
        try:
            if typ is None:
                self.ask("exit")
        finally:
            self._finish()
        if typ is None and self.exit_code != 0:
            raise RuntimeError(f"Unexpected GUI exit code {self.exit_code}")


def exercise(path, keys=None, *, source_bin=ROOT / "bin", timeout=45):
    path, source_bin = path.resolve(), source_bin.resolve()
    original = sha(path)
    scratch = ROOT/"scratch"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="ui-read-",dir=scratch) as work:
        base = Path(work)
        agent_dir = base / "bin"
        shutil.copytree(source_bin,agent_dir)
        temp = base/"tmp"
        temp.mkdir()
        target = base/"abdata"/"chara"/path.name
        target.parent.mkdir(parents=True)
        shutil.copyfile(path,target)
        decoded = read_bundle(target,agent_dir/"SB3Agent.exe",timeout)
        binary = audit_data(decoded,keys)
        if not binary["ok"]:
            raise RuntimeError("Bundle validation failed: " + str(binary["errors"][:10]))
        selected = [x for x in binary["containers"] if x["cls"] == "GameObject"]
        if not selected or (keys and len(selected) != len(set(k.casefold() for k in keys))):
            raise ValueError("Expected one or more local GameObject container keys")
        result = dict(schema="openkk.sb3gui.probe.v1", source=str(path), sha256=original,
                      tests=[],errors=[],warnings=[],readOnly=True)
        with IsolatedGUI(agent_dir/"SB3AgentUI.exe",temp,timeout) as ui:
            result["engine"] = ui.ask("hello")
            if not result["engine"]["readOnly"]:
                raise RuntimeError("Unexpected edit mode")
            result["scriptGuard"] = ui.ask("script",command='log("should not run")',expect_error=True)
            if "Read-only mode" not in result["scriptGuard"]:
                raise RuntimeError("Unexpected read-only rejection")
            result["initialControls"] = len(ui.ask("snapshot"))
            result["opened"] = ui.ask("open",path=str(target))
            result["loadedControls"] = len(ui.ask("snapshot"))
            result["variables"] = ui.ask("variables")
            result["animators"] = ui.ask("items",name="animatorsList",limit=1000)
            for item in selected:
                key = item["key"]
                opened = ui.ask("open-container",key=key)
                frame = opened["window"]
                mesh = ui.ask("items",window=frame,name="listViewMesh",limit=1000)
                mat = ui.ask("items",window=frame,name="listViewMaterial",limit=1000)
                tex = ui.ask("items",window=frame,name="listViewTexture",limit=1000)
                tree = ui.ask("items",window=frame,name="treeViewObjectTree",limit=100)
                first = None
                if mesh["total"] > 0:
                    ui.ask("select",window=frame,name="listViewMesh",index=0)
                    first = ui.ask("items",window=frame,name="listViewMesh",limit=1)["rows"][0]
                    if not first["selected"]:
                        result["errors"].append(f"{key}: selected row not reflected by GUI")
                if mesh["total"] != len(item["renderers"]):
                    result["errors"].append(f"{key}: GUI and parsed renderer counts disagree")
                if mesh["total"] <= 1000:
                    actual = Counter(x["cells"][0] for x in mesh["rows"])
                    expected = Counter(r["name"] for r in item["renderers"])
                    if actual != expected:
                        result["warnings"].append(f"{key}: GUI and renderer display names differ")
                if not opened["selected"]:
                    result["warnings"].append(f"{key}: opened by ID without matching display label")
                snapshot = ui.ask("snapshot")
                result["tests"].append(dict(key=key,opened=opened,mesh=mesh,materials=mat,textures=tex,
                                            treeRoots=tree,selectedMesh=first,controls=len(snapshot)))
                docs = ui.ask("documents")
                if any(x["dirty"] for x in docs):
                    raise RuntimeError("Viewing a document unexpectedly marked it dirty")
                ui.ask("close",window=frame)
            result["finalDocuments"] = ui.ask("documents")
            result["log"] = ui.ask("log")
        result["exitCode"] = ui.exit_code
        result["unchanged"] = original == decoded["result"]["sha256"] == sha(target) == sha(path)
        if not result["unchanged"]:
            result["errors"].append("Source or private test copy changed")
        result["ok"] = not result["errors"]
        return result


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle",type=Path)
    p.add_argument("--container",action="append",default=[])
    p.add_argument("--bin",type=Path,default=ROOT/"bin")
    p.add_argument("--timeout",type=int,default=45)
    a=p.parse_args()
    try:
        result=exercise(a.bundle,a.container,source_bin=a.bin,timeout=a.timeout)
    except Exception as e:
        result=dict(ok=False,errors=[f"{type(e).__name__}: {e}"])
    sys.stdout.buffer.write((json.dumps(result,indent=2,ensure_ascii=False)+"\n").encode())
    raise SystemExit(0 if result["ok"] else 1)
