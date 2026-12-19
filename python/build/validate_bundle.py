"""Offline validator for an SB3U-readable asset bundle or a local KK zipmod.
Uses the isolated SB3Agent.exe for binary decoding. Never installs files or starts a game.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from pathlib import Path
import argparse, csv, hashlib, io, json, os, shutil, subprocess, sys, tempfile, xml.etree.ElementTree as ET, zipfile

ROOT = Path(__file__).resolve().parent
DEFAULT_AGENT = ROOT / "bin" / "SB3Agent.exe"


def read_bundle(path: Path, agent: Path = DEFAULT_AGENT, timeout: int = 180) -> dict:
    p = subprocess.run([str(agent.resolve()), "inspect", str(path.resolve()), "--details"],
                       cwd=agent.resolve().parent, capture_output=True, timeout=timeout)
    try:
        report = json.loads(p.stdout)
    except (ValueError, UnicodeError) as exc:
        raise RuntimeError(f"SB3Agent failed ({p.returncode}): {p.stderr[:400]!r}") from exc
    if report.get("schema") != "openkk.sb3agent.v1":
        raise RuntimeError("Unexpected SB3Agent response")
    if not report.get("result"):
        raise RuntimeError(", ".join(report.get("errors", [])) or str(report.get("exception")))
    if p.returncode != 0 and not report.get("errors"):
        raise RuntimeError(f"SB3Agent failed with exit {p.returncode}")
    return report


def by_id(items):
    return {x["id"]: x for x in items}


class Model:
    def __init__(self, data: dict):
        self.d = data
        self.assets = by_id(data["assets"])
        self.objects = by_id(data["gameObjects"])
        self.transforms = by_id(data["transforms"])
        self.by_object = {x["gameObject"]: x["id"] for x in data["transforms"]}
        self.meshes = by_id(data["meshes"])
        self.renderers = by_id(data["renderers"])
        self.filters = {x["gameObject"]: x for x in data["meshFilters"]}
        self.materials = by_id(data["materials"])
        self.textures = by_id(data["textures"])
        self.children = defaultdict(list)
        for t in data["transforms"]:
            self.children[t["parent"]].append(t["id"])

    def audit(self, entry: dict, required: list[str]) -> dict:
        errors, warnings = [], []
        rid = entry["id"]
        result = dict(key=entry["key"], id=rid, name=entry["name"], cls=entry["cls"],
                      preload=entry["preload"], errors=errors, warnings=warnings)
        if entry["file"] != 0:
            errors.append("External container reference is unsupported")
            return result
        if entry["cls"] != "GameObject":
            if required:
                errors.append("Root script requirement expects a GameObject")
            if entry["cls"] == "Texture2D":
                image = self.textures.get(rid)
                result["texture"] = image
                if not image or min(image["width"], image["height"]) < 1:
                    errors.append("Texture metadata is unreadable")
                elif image["bytes"] == 0:
                    warnings.append("No inline texture bytes. Check external resources.")
            return result
        root = self.by_object.get(rid)
        if root is None:
            errors.append("GameObject lacks a readable Transform")
            return result
        if self.transforms[root]["parent"] != 0:
            warnings.append("Container refers to a nested Transform")
        pending, ts = [root], set()
        while pending:
            t = pending.pop()
            if t in ts:
                errors.append(f"Transform loop or duplicate edge at {t}")
                break
            ts.add(t)
            pending.extend(self.children[t])
        gos = {self.transforms[t]["gameObject"] for t in ts}
        missing_gos = gos.difference(self.objects)
        if missing_gos:
            errors.append(f"Missing GameObjects: {sorted(missing_gos)[:8]}")
        if len(gos) != len(ts):
            errors.append("Multiple Transforms map to a single GameObject")
        scoped = {x["id"] for x in self.d["renderers"] if x["gameObject"] in gos}
        monos = [x for x in self.d["monos"] if x["gameObject"] in gos]
        root_scripts = [x["type"] for x in monos if x["gameObject"] == rid]
        for script in required:
            if script not in root_scripts:
                errors.append(f"Missing root script {script}")
        expected = ts | gos | scoped | {x["id"] for x in monos}
        for t in ts:
            obj = self.objects.get(self.transforms[t]["gameObject"])
            if obj and t not in obj["components"]:
                errors.append(f"Missing reciprocal GameObject link for Transform {t}")
        mono_links = {}
        for mb in monos:
            go = self.objects.get(mb["gameObject"])
            if go and mb["id"] not in go["components"]:
                errors.append(f"Script {mb['id']} missing on owner {go['id']}")
            if mb["scriptFile"] == 0:
                script = self.assets.get(mb["scriptId"])
                if not script or script["cls"] != "MonoScript":
                    errors.append(f"Invalid script reference on component {mb['id']}")
            for ref in mb["refs"] or []:
                if ref["file"] or not ref["id"]:
                    continue
                asset = self.assets.get(ref["id"])
                if asset and asset["cls"] in ("SkinnedMeshRenderer", "MeshRenderer"):
                    mono_links[f"{mb['type']}#{mb['id']}.{ref['field']}"] = ref["id"]
                    if ref["id"] not in scoped:
                        errors.append(f"Cross-hierarchy renderer reference {mb['id']}.{ref['field']}")
        groups = defaultdict(list)
        summaries, materials, textures, mesh_ids = [], set(), set(), set()
        for index in sorted(scoped):
            r = self.renderers[index]
            go = self.objects.get(r["gameObject"])
            if go and index not in go["components"]:
                errors.append(f"Renderer {index} missing on owner {go['id']}")
            mesh_filter = self.filters.get(r["gameObject"])
            mesh_id = r["mesh"] or (mesh_filter or {}).get("mesh", 0)
            mesh = self.meshes.get(mesh_id)
            if not mesh:
                errors.append(f"Renderer {index} has no readable local Mesh ({mesh_id})")
                continue
            mesh_ids.add(mesh_id)
            if not mesh["vertices"] or not mesh["faces"]:
                errors.append(f"Empty mesh {mesh_id}")
            if mesh["invalidInfluences"] or mesh["invalidIndices"]:
                errors.append(f"Invalid mesh {mesh_id} indices or skin")
            if r["boneCount"]:
                if mesh["skin"] != mesh["vertices"]:
                    errors.append(f"Renderer {index}: skin count differs from vertex count")
                if r["boneCount"] != mesh["bindposes"]:
                    errors.append(f"Renderer {index}: bone count differs from bind pose count")
                bad = set(r["bones"]).difference(ts)
                if bad:
                    errors.append(f"Renderer {index}: bones outside hierarchy {sorted(bad)[:8]}")
                if r["root"] and r["root"] not in ts:
                    errors.append(f"Renderer {index}: root bone outside hierarchy")
                elif r["root"] == 0:
                    warnings.append(f"Renderer {index}: root bone missing")
            if not r["materials"]:
                warnings.append(f"Renderer {index}: no assigned materials")
            elif len(r["materials"]) != mesh["submeshes"]:
                warnings.append(f"Renderer {index}: material and submesh counts differ")
            for mid in r["materials"]:
                if not mid:
                    warnings.append(f"Renderer {index}: empty material slot")
                    continue
                mat = self.materials.get(mid)
                if not mat:
                    errors.append(f"Renderer {index}: material {mid} is not locally readable")
                    continue
                materials.add(mid)
                if mat["file"] == 0 and mat["shader"] and mat["shader"] not in self.assets:
                    errors.append(f"Material {mid}: missing shader {mat['shader']}")
                for ref in mat["textures"] or []:
                    if ref["file"] or not ref["id"]:
                        continue
                    tid = ref["id"]
                    if tid not in self.textures:
                        warnings.append(f"Material {mid}: {ref['slot']} references non-Texture2D {tid}")
                    else:
                        textures.add(tid)
            cursor = self.by_object.get(r["gameObject"])
            ancestry = []
            visited = set()
            while cursor in ts and cursor not in visited:
                visited.add(cursor)
                owner = self.transforms[cursor]["gameObject"]
                ancestor = self.objects.get(owner, {})
                if owner != rid and ancestor.get("name"):
                    ancestry.append(ancestor["name"])
                cursor = self.transforms[cursor]["parent"]
            for label in set(ancestry):
                if label.lower().startswith("n_"):
                    groups[label].append(index)
            summaries.append(dict(id=index, name=r["name"], mesh=mesh_id, meshName=mesh["name"],
                                  hierarchy=list(reversed(ancestry)),
                                  vertices=mesh["vertices"], faces=mesh["faces"], skin=mesh["skin"],
                                  bones=r["boneCount"], bindposes=mesh["bindposes"], materials=r["materials"],
                                  irregularWeightSums=mesh["irregularWeightSums"]))
        if not scoped:
            warnings.append("No MeshRenderer or SkinnedMeshRenderer in this hierarchy")
        expected.update(mesh_ids | materials | textures)
        preload_ids = {x["id"] for x in entry["preloadRefs"] if x["file"] == 0}
        omitted = sorted(expected - preload_ids)
        if omitted:
            warnings.append(f"Preload slice omits {len(omitted)} linked assets, examples {omitted[:8]}")
        result.update(transforms=len(ts), gameObjects=len(gos), rootScripts=dict(Counter(root_scripts)),
                      groups=dict(sorted(groups.items())), unlinkedRenderers=sorted(scoped-set(mono_links.values())),
                      scripts=dict(Counter(m["type"] for m in monos)), rendererRefs=mono_links, renderers=summaries,
                      materials=[dict(id=i, name=self.materials[i]["name"], shader=self.materials[i]["shader"])
                                 for i in sorted(materials)],
                      textures=[self.textures[i] for i in sorted(textures)], omittedPreloads=len(omitted))
        return result


def audit_data(report, requested=None, required=None, default_all=True):
    data = report["result"]
    selected = {x.casefold() for x in requested or []}
    errors, warnings = list(report.get("errors", [])), list(data["warnings"])
    if data["cabinetCount"] > 1:
        errors.append("More than one cabinet. Coverage is incomplete.")
    counts = Counter(x["key"].casefold() for x in data["containers"])
    for key in sorted(selected):
        if not counts[key]:
            errors.append(f"Missing container {key}")
        elif counts[key] > 1:
            errors.append(f"Ambiguous container {key}")
    entries = [x for x in data["containers"] if x["key"].casefold() in selected or
               (not selected and default_all and x["cls"] == "GameObject")]
    if not entries and not selected and default_all:
        entries = data["containers"]
    if not entries and required:
        errors.append("No matching container for root script requirement")
    model = Model(data)
    audited = [model.audit(x, required or []) for x in entries]
    for item in audited:
        errors.extend(item["key"] + ": " + msg for msg in item["errors"])
        warnings.extend(item["key"] + ": " + msg for msg in item["warnings"])
    return dict(ok=not errors, cabinet=data["cabinet"], sha256=data["sha256"], assetCount=data["assetCount"],
                types=data["types"], containers=audited, errors=errors, warnings=warnings, sb3Log=report["log"][:30])


def norm_path(s):
    name = s.strip().replace("\\", "/")
    if any(p in ("", ".", "..") for p in name.split("/")) or ":" in name or "\x00" in name:
        raise ValueError(f"Unsafe archive path: {name!r}")
    return name.casefold()


def package_name(s):
    path = norm_path(s)
    return path if path.startswith("abdata/") else "abdata/" + path


def decode_csv(payload):
    for codec in ("utf-8-sig", "cp932", "gb18030"):
        try:
            return list(csv.reader(io.StringIO(payload.decode(codec))))
        except UnicodeError:
            continue
    raise ValueError("CSV encoding not recognized")


def nil(s):
    return s.strip().casefold() in ("", "0", "-1", "none")


def png_info(archive, member):
    """Decode a Sideloader loose PNG in memory. Check PNG structure, CRC and actual pixel stream."""
    from PIL import Image
    if member.file_size > 128 * 1024 * 1024:
        raise ValueError("PNG exceeds 128 MiB")
    raw = archive.read(member)
    with Image.open(io.BytesIO(raw),formats=["PNG"]) as im:
        width,height = im.size
        if not (width and height) or width*height > 67108864:
            raise ValueError(f"Unsupported PNG dimensions: {width}x{height}")
        im.verify()
    with Image.open(io.BytesIO(raw),formats=["PNG"]) as im:
        im.load()
        mode=im.mode
    return dict(path=member.filename,width=width,height=height,mode=mode,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest().upper())


def audit_zip(path, args):
    errors, warnings, bundles, link_rows = [], [], {}, []
    references = defaultdict(list)
    all_requested = set(x.casefold() for x in args.container)
    matches = Counter()
    metadata, seen_ids, images = {}, set(), {}
    scratch = ROOT / "scratch"
    scratch.mkdir(exist_ok=True)
    with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory(dir=scratch, prefix="read-") as tmp:
        entries = {}
        for member in archive.infolist():
            if member.is_dir():
                continue
            name = norm_path(member.filename)
            if name in entries:
                raise ValueError("Duplicate archive entry " + name)
            entries[name] = member
        if len(entries) > 10000:
            raise ValueError("Too many archive entries")
        if "manifest.xml" not in entries:
            errors.append("Missing manifest.xml")
        else:
            if entries["manifest.xml"].file_size > 1024 * 1024:
                raise ValueError("Manifest too large")
            raw = archive.read(entries["manifest.xml"])
            if b"<!doctype" in raw.lower():
                raise ValueError("DOCTYPE is not supported")
            manifest = ET.fromstring(raw)
            metadata = {x.tag.casefold(): (x.text or "").strip() for x in manifest}
            if not metadata.get("guid"):
                errors.append("Missing manifest guid")
            if args.author and metadata.get("author") != args.author:
                errors.append(f"Expected author {args.author}")
        for name, member in entries.items():
            if not name.startswith("abdata/list/") or not name.endswith(".csv"):
                continue
            if member.file_size > 4 * 1024 * 1024:
                raise ValueError("CSV too large: " + name)
            rows = decode_csv(archive.read(member))
            start = next((i for i, row in enumerate(rows) if "mainab" in [v.casefold().strip() for v in row]), None)
            if start is None:
                warnings.append("No MainAB header in " + name)
                continue
            header = [v.casefold().strip() for v in rows[start]]
            category = rows[0][0].strip() if rows and rows[0] else ""
            for line, values in enumerate(rows[start + 1:], start + 2):
                if not any(v.strip() for v in values):
                    continue
                row = dict(zip(header, map(str.strip, values)))
                code = row.get("id", "")
                label = f"{name}:{line}"
                if (category, code) in seen_ids:
                    errors.append(f"{label}: duplicate category/ID {category}/{code}")
                seen_ids.add((category, code))
                if not code:
                    errors.append(f"{label}: missing ID")
                linked = {}
                for col, key, cls in [
                    ("mainab", "maindata", "GameObject"), ("thumbab", "thumbtex", "Texture2D"),
                    ("overbodymaskab","overbodymask","Texture2D"), ("overbramaskab","overbramask","Texture2D"),
                    ("maintexab","maintex","Texture2D"), ("colormaskab","colormasktex","Texture2D"),
                    ("maintex02ab","maintex02","Texture2D"), ("colormask02ab","colormask02tex","Texture2D")]:
                    bundle, obj = row.get(col, ""), row.get(key, "")
                    if nil(bundle) or nil(obj):
                        if col == "mainab":
                            errors.append(f"{label}: missing MainAB or MainData")
                        elif not (nil(bundle) and nil(obj)):
                            errors.append(f"{label}: incomplete reference {col}/{key}")
                        continue
                    internal = package_name(bundle)
                    linked[col] = dict(path=internal, name=obj)
                    if not internal.endswith(".unity3d"):
                        errors.append(f"{label}: expected .unity3d path in {col}")
                        continue
                    # Sideloader can resolve chara/thumb.unity3d + Foo from abdata/chara/thumb/Foo.png.
                    loose = norm_path(internal[:-8] + "/" + obj + ".png") if cls=="Texture2D" else None
                    if loose is not None and loose in entries:
                        try:
                            if loose not in images:
                                images[loose] = png_info(archive,entries[loose])
                            linked[col]["loosePNG"] = images[loose]["path"]
                        except Exception as exc:
                            errors.append(f"{label}: invalid PNG {loose}: {exc}")
                    elif internal in entries:
                        references[internal].append((obj, cls, label))
                    else:
                        suffix = f" or loose PNG {loose}" if loose else ""
                        errors.append(f"{label}: {col} missing from package: {internal}{suffix}")
                link_rows.append(dict(source=label, category=category, id=code, name=row.get("name"), parent=row.get("parent"), **linked))
        if not link_rows:
            errors.append("No verifiable MainAB/MainData list rows")
        payloads = [(name, m) for name, m in entries.items() if name.startswith("abdata/") and name.endswith(".unity3d")]
        if not payloads:
            errors.append("No .unity3d payload")
        if sum(m.file_size for _, m in payloads) > args.max_mib * 1024 * 1024:
            raise ValueError("Uncompressed payload exceeds --max-mib")
        for number, (name, member) in enumerate(payloads):
            # Member names are never used as filesystem destinations.
            stage = Path(tmp) / str(number) / "abdata" / "chara"
            stage.mkdir(parents=True)
            file = stage / "payload.unity3d"
            with archive.open(member) as src, file.open("xb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)
            try:
                read = read_bundle(file, args.agent, args.timeout)
            except Exception as exc:
                errors.append(f"{name}: {exc}")
                continue
            data = read["result"]
            index = defaultdict(list)
            for e in data["containers"]:
                index[e["key"].casefold()].append(e)
            selection = set(all_requested).intersection(index)
            for key in selection:
                matches[key] += 1
            checked = set(selection)
            for obj, cls, label in references.get(name, []):
                key = obj.casefold()
                choices = index[key]
                if not choices:
                    errors.append(f"{label}: {obj} missing from {name} container directory")
                elif not any(x["cls"] == cls for x in choices):
                    errors.append(f"{label}: expected {cls} for {obj} in {name}")
                else:
                    checked.add(key)
            summary = audit_data(read, sorted(checked), [], default_all=not checked)
            if args.require_root_script:
                for item in summary["containers"]:
                    if item["cls"] == "GameObject" and (not all_requested or item["key"].casefold() in selection):
                        for script in args.require_root_script:
                            if script not in item.get("rootScripts", {}):
                                summary["errors"].append(f"{item['key']}: Missing root script {script}")
                summary["ok"] = not summary["errors"]
            bundles[name] = summary
            errors.extend(name + ": " + err for err in summary["errors"])
            warnings.extend(name + ": " + msg for msg in summary["warnings"])
        for key in sorted(all_requested):
            if matches[key] != 1:
                errors.append(f"Expected one bundle for {key}, found {matches[key]}")
    return dict(ok=not errors, manifest=metadata, rows=link_rows, loosePNGs=list(images.values()), bundles=bundles, errors=errors, warnings=warnings)


def compare_slots(result, source):
    """Cross-check an explicit OpenKK slot description against the selected game objects."""
    slots = json.loads(source.read_text(encoding="utf-8-sig"))
    by_name = defaultdict(list)
    for bundle in result.get("bundles", {"local":result}).values():
        for obj in bundle["containers"]:
            if obj["cls"] == "GameObject":
                by_name[obj["name"]].append(obj)
    evidence = []
    for expected in slots:
        name = expected["name"]
        errors = []
        matches = by_name[name]
        state_counts = {}
        if len(matches) != 1:
            errors.append(f"Expected one GameObject named {name}, found {len(matches)}")
        else:
            item = matches[0]
            category = int(expected["category"])
            required = ("ChaClothesComponent" if category in [105,108,109,112]
                        else "ChaAccessoryComponent" if category in [122,128,129] else None)
            if required and item.get("rootScripts",{}).get(required) != 1:
                errors.append(f"Expected one root {required}")
            if item.get("unlinkedRenderers"):
                result["warnings"].append(f"{name}: no component references for renderer IDs {item['unlinkedRenderers']}")
            used = set()
            for label, group in expected.get("states", []):
                ids = {r["id"] for r in item.get("renderers",[]) if not group or group in r["hierarchy"]}
                state_counts[label] = len(ids)
                if not ids:
                    errors.append(f"No renderer under {label} group {group!r}")
                if used.intersection(ids):
                    errors.append(f"Duplicate renderer across states at {label}")
                used.update(ids)
            if state_counts and len(used) != len(item.get("renderers",[])):
                errors.append("State groups do not account for every renderer")
            if "rows" in result:
                rows = [r for r in result["rows"] if r.get("mainab",{}).get("name") == name]
                if len(rows) != 1:
                    errors.append(f"Expected one list row, found {len(rows)}")
                else:
                    row = rows[0]
                    if row["id"] != str(expected["ID"]) or row["category"] != str(category):
                        errors.append("List category or ID differs from expected slot")
                    if expected.get("parent") and row.get("parent") != expected["parent"]:
                        errors.append("Accessory parent differs from expected slot")
                    if expected.get("thumbnail") and row.get("thumbab",{}).get("name") != expected["thumbnail"]:
                        errors.append("Thumbnail name differs from expected slot")
        result["errors"].extend(f"{name}: {e}" for e in errors)
        evidence.append(dict(name=name,states=state_counts,ok=not errors,errors=errors))
    result.update(slots=evidence,ok=not result["errors"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--agent", type=Path, default=DEFAULT_AGENT)
    p.add_argument("--container", action="append", default=[], help="AssetBundle container key, repeatable, case-insensitive")
    p.add_argument("--require-root-script", action="append", default=[], help="Require the MonoScript class on each selected root")
    p.add_argument("--slots", type=Path, help="Cross-check expected category, ID, group names and thumbnails using an OpenKK slots JSON")
    p.add_argument("--author", help="Require the exact author in zipmod manifest.xml")
    p.add_argument("--max-mib", type=int, default=2048, help="Max aggregate uncompressed Unity payloads in ZIP mode")
    p.add_argument("--timeout", type=int, default=180, help="Per-SB3Agent process timeout in seconds")
    args = p.parse_args()
    path = args.path.resolve()
    try:
        if path.suffix.lower() in (".zipmod", ".zip"):
            with path.open("rb") as src:
                ident = hashlib.file_digest(src, "sha256").hexdigest().upper()
            result = audit_zip(path, args)
            with path.open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest().upper() != ident:
                    raise RuntimeError("Package changed during validation")
            result["sha256"] = ident
        elif args.author:
            raise ValueError("--author requires a zipmod or zip")
        else:
            result = audit_data(read_bundle(path, args.agent, args.timeout), args.container, args.require_root_script)
        if args.slots:
            compare_slots(result,args.slots)
    except Exception as exc:
        result = dict(ok=False, errors=[f"{type(exc).__name__}: {exc}"], warnings=[])
    result.update(path=str(path), schema="openkk.sb3audit.v1")
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
