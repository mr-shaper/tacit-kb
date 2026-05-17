"""Migration: 扫 raw/*.md, 加 tx_time = last_ingested + valid_time = 同 (back-compat seed)."""
import sys, pathlib

KB_ROOT = pathlib.Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs" / "AI" / "Claude" / "knowledge-base"


def migrate_file(path: pathlib.Path, dry_run: bool = True) -> dict:
    raw = path.read_text(encoding="utf-8")
    if not raw.startswith("---"):
        return {"path": str(path), "skipped": "no frontmatter"}
    end = raw.find("\n---", 3)
    if end == -1:
        return {"path": str(path), "skipped": "malformed frontmatter"}
    fm = raw[:end + 4]
    body = raw[end + 4:]
    last_ingested = None
    for line in fm.splitlines():
        if line.startswith("last_ingested:"):
            last_ingested = line.split(":", 1)[1].strip()
            break
    if not last_ingested:
        return {"path": str(path), "skipped": "no last_ingested"}
    if "tx_time:" in fm:
        return {"path": str(path), "skipped": "already migrated"}
    new_fm = fm.replace("---\n", f"---\ntx_time: {last_ingested}\nvalid_time: {last_ingested}\n", 1)
    if dry_run:
        return {"path": str(path), "would_add_tx_time": last_ingested}
    path.write_text(new_fm + body, encoding="utf-8")
    return {"path": str(path), "migrated": True, "tx_time": last_ingested}


def main():
    dry_run = "--apply" not in sys.argv
    for md in sorted((KB_ROOT / "raw").rglob("*.md"))[:5]:
        result = migrate_file(md, dry_run=dry_run)
        print(result)


if __name__ == "__main__":
    main()
