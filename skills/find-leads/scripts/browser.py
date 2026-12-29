"""Open a lead's website in real Chrome or Edge and compare its pitch with what visitors see."""
import os, re, shutil, signal, subprocess, tempfile
from pathlib import Path

import pitches
import sites

BY_HAND = "Chrome could not open this site in our check, so confirm the problem yoursesites."


def browser():
    names = [shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge")]
    places = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "/opt/pw-browsers/chromium"]
    return next((p for p in [os.environ.get("LEADS_BROWSER"), *names, *places] if p and os.path.exists(p)), "")


def render(url, seconds=25):
    """The finished page, and Chrome's log, which names any security warning."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        out, log = Path(tmp) / "page.html", Path(tmp) / "log.txt"
        with open(out, "wb") as f, open(log, "wb") as err:
            p = subprocess.Popen([browser(), "--headless=new", *(["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []), "--disable-gpu", "--no-first-run", f"--user-data-dir={tmp}/profile", "--enable-logging=stderr", "--virtual-time-budget=8000", "--dump-dom", url],
                                 stdout=f, stderr=err, start_new_session=True)
            try:
                p.wait(seconds)
            except subprocess.TimeoutExpired:
                if hasattr(os, "killpg"):
                    os.killpg(p.pid, signal.SIGKILL)
                else:
                    p.kill()
                p.wait()
        return out.read_text(encoding="utf-8", errors="replace"), log.read_text(encoding="utf-8", errors="replace")


def wrong(row, dom):
    """The first claim that the finished page contradicts, or an empty string."""
    problems, p = row[7], sites.Page(dom)
    text = " ".join(" ".join(p.text).split())
    if m := re.search(r"Footer still says (\d{4})", problems):
        years = [int(y) for c in re.findall(r"(?:©|copyright)[^.|]{0,40}", text, re.I) for y in re.findall(r"\b(?:19|20)\d\d\b", c)]
        if not years or max(years) != int(m[1]):
            return "footer year"
    if "Not set up for phones" in problems and "viewport" in p.meta:
        return "phone layout"
    if m := re.search(r'Page title is only "(.*)"', problems):
        if not re.sub(r"\s+", " ", p.title).strip().startswith(m[1][:40]):
            return "page title"
    if "No page title" in problems and p.title.strip():
        return "page title"
    if "No search description" in problems and p.meta.get("description"):
        return "search description"
    if "No tap-to-call" in problems and (p.forms or any(h.lower().startswith(("tel:", "mailto:")) for h in p.links)):
        return "contact options"
    if "No preview image" in problems and p.meta.get("og:image"):
        return "preview image"
    return ""


def check(row):
    if row[0][0] == "3" or "spam page" in row[7]:
        return "skip"  # nothing of theirs to compare with; pitches.py already confirmed these
    dom, log = render(row[16])
    if "Security certificate problem" in row[7]:
        return "ok" if "ERR_CERT_" in log else "no certificate warning" if len(dom) >= 1500 else "not opened"
    if len(dom) < 1500 or pitches.BLOCKED.search(sites.Page(dom).title) or "neterror" in dom:
        return "not opened"
    return wrong(row, dom) or "ok"
