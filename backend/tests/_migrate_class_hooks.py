"""Migrate class setup/teardown hooks from bare requests to admin_client.

Run once from repo root:
    python backend/tests/_migrate_class_hooks.py
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGETS = [
    "test_iter8_features.py",
    "test_iter9_features.py",
    "test_iter10_features.py",
    "test_iter11_auth.py",
]


def migrate_file(path: Path) -> bool:
    src = path.read_text(encoding="utf-8")
    orig = src

    src = re.sub(
        r"def setup_method\(self\):",
        "def setup_method(self, admin_client):",
        src,
    )
    src = re.sub(
        r"def teardown_method\(self\):",
        "def teardown_method(self, admin_client):",
        src,
    )

    # Replace requests.* with admin_client.* only inside setup/teardown bodies.
    parts = re.split(
        r"(def (?:setup|teardown)_method\(self(?:, admin_client)?\):)",
        src,
    )
    out: list[str] = []
    in_hook = False
    for i, part in enumerate(parts):
        if re.match(r"def (?:setup|teardown)_method", part):
            in_hook = True
            out.append(part)
            continue
        if in_hook:
            # End hook at next top-level def/class (line-start def/class).
            m = re.search(r"\n(?=def |class )", part)
            if m:
                body, rest = part[: m.start()], part[m.start() :]
                body = body.replace("requests.", "admin_client.")
                out.append(body)
                out.append(rest)
                in_hook = False
            else:
                out.append(part.replace("requests.", "admin_client."))
            continue
        out.append(part)

    new_src = "".join(out)
    if new_src != orig:
        path.write_text(new_src, encoding="utf-8")
        return True
    return False


def main() -> None:
    changed = 0
    for name in TARGETS:
        p = ROOT / name
        if p.exists() and migrate_file(p):
            print(f"migrated {name}")
            changed += 1
    print(f"done ({changed} files)")


if __name__ == "__main__":
    main()