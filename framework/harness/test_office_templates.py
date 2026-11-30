#!/usr/bin/env python3
"""Tests - styled Office workbooks of the scaffold. python3 framework/harness/test_office_templates.py

Skipped (exit 0) when openpyxl is not installed: the generator is optional for the engine.
"""
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "framework" / "departements" / "studio" / "generators" / "office-templates" / "office_templates.py"


def run(out, *extra):
    env = dict(os.environ, PMF_PROFILES=str(ROOT / "profiles"))
    return subprocess.run([sys.executable, str(GEN), "demo", "--out", str(out), *extra],
                          capture_output=True, text=True, env=env)


def test_builds_four_workbooks_with_cached_values():
    with tempfile.TemporaryDirectory() as tmp:
        r = run(tmp, "--apply")
        assert r.returncode == 0, r.stdout + r.stderr
        files = sorted(Path(tmp).rglob("*.xlsx"))
        assert [f.name for f in files] == ["RACI_demo.xlsx", "Roadmap_demo.xlsx", "Scope_demo.xlsx", "Risks_demo.xlsx"], files
        for f in files:
            with zipfile.ZipFile(f) as z:
                for name in z.namelist():
                    if name.startswith("xl/worksheets/sheet"):
                        xml = z.read(name).decode("utf-8")
                        empty = re.findall(r'<c r="([A-Z]+\d+)"[^>]*><f>[^<]*</f><v\s*/></c>', xml)
                        assert not empty, f"{f.name} {name}: formulas without a cached value {empty[:3]}"


def test_create_if_absent_and_refuses_synced_folder():
    with tempfile.TemporaryDirectory() as tmp:
        assert run(tmp, "--apply").returncode == 0
        again = run(tmp, "--apply")
        assert again.stdout.count("laissé tel quel") == 4, again.stdout
        synced = Path(tmp) / "OneDrive - Client" / "02 - Project Management"
        refused = run(synced, "--apply")
        assert refused.returncode == 2 and not synced.exists(), refused.stdout


def main():
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        print("SKIP test_office_templates : openpyxl absent")
        return 0
    fns = [test_builds_four_workbooks_with_cached_values, test_create_if_absent_and_refuses_synced_folder]
    ok = 0
    for fn in fns:
        try:
            fn(); ok += 1; print(f"  PASS {fn.__name__}")
        except AssertionError as e:
            print(f"  FAIL {fn.__name__}: {e}")
    print(f"\n{ok}/{len(fns)} tests OK")
    return 0 if ok == len(fns) else 1


if __name__ == "__main__":
    sys.exit(main())
