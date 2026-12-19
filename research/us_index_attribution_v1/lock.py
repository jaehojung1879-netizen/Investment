from pathlib import Path
import hashlib


def manifest():
    files = [
        p
        for p in Path(".").glob("*")
        if p.is_file()
        and (
            p.name.startswith("query")
            or p.suffix == ".pdf"
            or p.name
            in [
                "pros.htm",
                "nt.htm",
                "openfigi.json",
                "extra.json",
                "fix.json",
                "gics",
                "h.csv",
                "index_attribution.py",
            ]
        )
    ]
    return "".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p}\n"
        for p in sorted(files + list(Path("px").iterdir()) + list(Path("xml").iterdir()))
    )
