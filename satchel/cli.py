"""Command-line interface, for scripting and headless use.

    satchel list                    show installed addons
    satchel search <words>          search the local catalogue
    satchel install <url|source:id> install an addon (GitHub: owner/repo works too)
    satchel update [--yes]          check for and apply updates
    satchel remove <name>           remove an addon
    satchel identify                match unmanaged folders to catalogue entries
    satchel backup                  back up the WTF folder
    satchel installs                list detected WoW installations
    satchel check-connection        test that each enabled source can be reached securely
    satchel report                  print an error report to paste into a bug report
    satchel netlog                  (with any command) print every request made
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import SettingsStore
from .errors import build_report, log_exception, log_file, new_issue_url, setup_logging
from .installs import Installation, detect_installations, installation_from_path
from .manager import Manager


def _installation(mgr: Manager, path: str | None) -> Installation:
    s = mgr.settings
    candidates = [path] if path else [s.selected_installation, *s.installations]
    for c in candidates:
        if c:
            inst = installation_from_path(Path(c))
            if inst:
                return inst
    found = detect_installations()
    if found:
        return found[0]
    sys.exit("No WoW installation found. Pass --wow <path to _retail_ or similar>.")


def _resolve_spec(mgr: Manager, spec: str):
    for src in mgr.sources.values():
        rid = src.id_from_url(spec)
        if rid:
            return src.id, rid
    if ":" in spec:
        sid, rid = spec.split(":", 1)
        if sid in mgr.sources:
            return sid, rid
    hits = mgr.catalog.search(spec, limit=1)
    if hits:
        return hits[0].source, hits[0].id
    sys.exit(f"Couldn't find an addon matching '{spec}'.")


# One small, cheap address per source. GitHub's rate_limit endpoint doesn't count
# against the hourly limit.
CHECK_URLS = {
    "tukui": "https://api.tukui.org/v1/addons",
    "wowi": "https://api.mmoui.com/v3/game/WOW/filedetails/7032.json",
    "github": "https://api.github.com/rate_limit",
}


def _check_connection(mgr: Manager) -> int:
    """Exit code 0 = all reachable, 1 = some failed, 2 = a certificate couldn't be verified."""
    import ssl
    failed = cert_failed = 0
    for sid in mgr.sources:
        url = CHECK_URLS.get(sid)
        if not url:
            continue
        try:
            resp = mgr.http.request(url)
            ok = resp.status == 200
            detail = "OK" if ok else f"HTTP {resp.status}"
        except Exception as e:
            ok, detail = False, str(e)
            cause = getattr(e.__cause__, "reason", e.__cause__)
            cert_failed += isinstance(cause, ssl.SSLCertVerificationError)
        failed += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {sid:7} {detail if not ok else url}")
    return 2 if cert_failed else 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="satchel", description="Private WoW addon manager")
    ap.add_argument("--wow", help="path to a WoW game folder such as .../World of Warcraft/_retail_")
    ap.add_argument("--offline", action="store_true", help="block all network access for this run")
    ap.add_argument("--netlog", action="store_true", help="print every network request at the end")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("installs")
    sub.add_parser("check-connection")
    sub.add_parser("report")
    sub.add_parser("list")
    p = sub.add_parser("search"); p.add_argument("words", nargs="+")
    p = sub.add_parser("install"); p.add_argument("spec")
    p = sub.add_parser("update"); p.add_argument("--yes", action="store_true")
    p = sub.add_parser("remove"); p.add_argument("name")
    p = sub.add_parser("identify"); p.add_argument("--adopt", action="store_true")
    sub.add_parser("backup")
    args = ap.parse_args(argv)
    setup_logging()

    store = SettingsStore()
    if args.offline:
        store.settings.offline_mode = True
    mgr = Manager(store)
    progress = lambda msg, frac: print(f"  {msg}", file=sys.stderr) if frac in (-1, 0.0, 1.0) else None

    try:
        if args.cmd == "check-connection":
            return _check_connection(mgr)
        if args.cmd == "report":
            print(build_report({"Command line": "yes",
                                "Sources": ", ".join(mgr.sources) or "none",
                                "Offline mode": str(store.settings.offline_mode)}))
            print(f"Paste this into a bug report: {new_issue_url()}", file=sys.stderr)
            return 0
        if args.cmd == "installs":
            for i in detect_installations():
                print(f"{i.flavor.label:24} {i.path}")
            return 0

        inst = _installation(mgr, args.wow)
        if args.cmd == "list":
            for r in mgr.installed(inst):
                warn = f"  (missing: {', '.join(r.missing_deps)})" if r.missing_deps else ""
                print(f"{r.name[:40]:40} {r.version[:18]:18} {r.source_label}{warn}")
        elif args.cmd == "search":
            mgr.catalog.refresh()
            for a in mgr.catalog.search(" ".join(args.words), inst.flavor, limit=25):
                print(f"{a.source}:{a.id:12} {a.name[:40]:40} {a.version[:16]:16} {a.author}")
        elif args.cmd == "install":
            mgr.catalog.refresh()
            sid, rid = _resolve_spec(mgr, args.spec)
            remote = mgr.catalog.get(f"{sid}:{rid}") or mgr.sources[sid].resolve([rid], mgr.catalog.addons).get(rid)
            if not remote:
                sys.exit("Addon not found.")
            mgr.install(inst, remote, progress)
        elif args.cmd == "update":
            updates = mgr.check_updates(inst)
            managed = mgr.state.managed(inst.path)
            c = mgr.last_check
            for sid, err in mgr.update_errors.items():
                print(f"Couldn't check {sid}: {err}", file=sys.stderr)
            if c.get("unmanaged"):
                print(f"{c['unmanaged']} addon(s) aren't managed by Satchel and weren't checked. "
                      "Run 'satchel identify' to take over the ones it can find.")
            if not updates:
                print(f"All {c.get('checked', 0)} managed addon(s) are up to date."
                      if c.get("checked") else "No addons are managed by Satchel yet, so none were checked.")
                return 0
            for key, r in updates.items():
                print(f"{r.name}: {managed[key].version} → {r.version}")
            if args.yes or input("Update all? [y/N] ").strip().lower() == "y":
                for name, err in mgr.update_all(inst, updates, progress):
                    print(f"FAILED {name}: {err}", file=sys.stderr)
        elif args.cmd == "remove":
            rows = [r for r in mgr.installed(inst) if r.name.lower() == args.name.lower()
                    or args.name in r.folders]
            if not rows:
                sys.exit("No installed addon with that name.")
            mgr.remove(inst, rows[0])
            print(f"Removed {rows[0].name}.")
        elif args.cmd == "identify":
            mgr.catalog.refresh()
            for folders, a in mgr.identify(inst):
                print(f"{', '.join(folders)} → {a.name} ({a.source})")
                if args.adopt:
                    mgr.adopt(inst, folders, a)
            for name, folders, reason in mgr.identify_skipped:
                print(f"Only outdated copies: {name}: {reason}.")
            if mgr.identify_unfound:
                print("Not on Tukui, WoWInterface or GitHub: " + ", ".join(mgr.identify_unfound))
        elif args.cmd == "backup":
            out = mgr.backup_wtf(inst)
            print(out or "No WTF folder to back up.")
    except SystemExit:
        raise
    except Exception as e:
        log_exception(f"Command '{args.cmd}' failed", e)
        print(f"Error: {e}\n\nDetails were saved to {log_file()}.\n"
              "Run 'satchel report' to get a report you can paste into a bug report.", file=sys.stderr)
        return 1
    finally:
        if args.netlog:
            print("\nNetwork requests this run:", file=sys.stderr)
            for e in mgr.http.log:
                print(f"  {e.status:>10}  {e.bytes:>10} B  {e.url}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
