"""One local page with all plots: pictures of the dashboard and every PNG in outputs/. Opens in the browser.

    python scripts/view_plots.py            (or double-click view_plots.bat)
"""
import html
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

import common as c

OUT = c.ROOT / "outputs"
BROWSERS = [Path(os.environ.get(v, "")) / p for v in ("ProgramFiles", "ProgramFiles(x86)")
            for p in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]


def dashboard_picture():
    """Picture of the present dashboard, made with the installed Chrome or Edge."""
    exe = next((b for b in BROWSERS if b.exists()), None)
    if exe is None:
        return print("Chrome or Edge not found: no dashboard picture")
    f = OUT / "dashboard" / "dashboard.png"
    f.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        try:
            subprocess.run([exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", f"--user-data-dir={tmp}",
                            "--window-size=1440,3350", "--virtual-time-budget=5000", f"--screenshot={f}",
                            (c.WEB.parent / "index.html" if c.WEB.name == "data" else c.WEB / "index.html").as_uri()],
                           capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            print("The dashboard picture took too long and was skipped")


def main():
    OUT.mkdir(exist_ok=True)
    dashboard_picture()
    files = sorted(OUT.rglob("*.png"), key=lambda f: (f.parent.name != "dashboard", -f.parent.stat().st_mtime, f.name))
    cards = []
    for f in files:
        rel = quote(f.relative_to(OUT).as_posix())
        name = html.escape(f"{f.parent.name.replace('_', ' ')}: {f.stem.replace('_', ' ')}")
        pdf = f.parent / "report.pdf"
        more = f' | <a href="{quote(pdf.relative_to(OUT).as_posix())}">PDF</a>' if pdf.exists() else ""
        date = time.strftime("%d %B %Y, %H:%M", time.localtime(f.stat().st_mtime)).lstrip("0")
        cards.append(f'<figure><a href="{rel}"><img src="{rel}?{int(f.stat().st_mtime)}" alt="{name}"></a>'
                     f'<figcaption><b>{name}</b><br>{date} | <a href="{rel}">full size</a>{more}</figcaption></figure>')
    page = OUT / "plots.html"
    page.write_text(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Plots, Malakand fire project</title><style>
body{{font:16px/1.45 "Segoe UI",Arial,sans-serif;margin:0;padding:20px;background:#f7f6f3;color:#1a1a1a}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:16px;align-items:start}}
figure{{margin:0;background:#fff;border:1px solid #dcdad4;border-radius:8px;padding:12px}}img{{width:100%;display:block}}figcaption{{padding-top:10px}}
</style></head><body><h1>Plots</h1><p>{len(files)} pictures. Click one to see it in full size. <a href="../dashboard/index.html">Open the live dashboard</a></p>
<main>{''.join(cards)}</main></body></html>""", encoding="utf8")
    print(f"{len(files)} plots: {page}")
    if "--no-open" not in sys.argv:
        os.startfile(page)


if __name__ == "__main__":
    main()
