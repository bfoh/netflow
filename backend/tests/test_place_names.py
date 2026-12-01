"""Every message that sends a person to Settings names a tab that exists (D-139).

The Settings tabs are those of frontend/src/pages/SettingsPage.tsx; a message naming another
place ("Settings → For all systems", a page that was merged away) leaves the person searching."""

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "undm"
PAGE = Path(__file__).resolve().parents[2] / "frontend" / "src" / "pages" / "SettingsPage.tsx"
STALE = ("Files page", "Drivers page", "Project settings)", "Logins tab first")


def test_settings_tabs_named_by_messages_exist():
    tabs = re.findall(r'<Tabs\.Tab value="\w+">([^<]+)</Tabs\.Tab>', PAGE.read_text())
    assert "Templates" in tabs and "Certificate" in tabs
    wrong = []
    for path in SRC.rglob("*.py"):
        # Joined across string literals that continue on the next line.
        text = re.sub(r'"\s*\n\s*(f?)"', "", path.read_text())
        for m in re.finditer(r"Settings → ([A-Z][a-z]+(?: [a-z]+)*)", text):
            name = m.group(1)
            if not any(t == name or t.startswith(name + " ") or name.startswith(t) for t in tabs):
                wrong.append(f"{path.relative_to(SRC)}: Settings → {name}")
        wrong += [f"{path.relative_to(SRC)}: {s}" for s in STALE if s in text]
    assert not wrong, wrong
