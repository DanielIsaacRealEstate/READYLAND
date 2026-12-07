"""Private Chrome profiles per engine - never the user's own Chrome."""
import os, subprocess


def profile_dir(name):
    if not name:
        return None
    if os.path.isabs(name):
        p = name
    elif "\\" in name or "/" in name:
        p = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), name)
    else:
        p = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                         "READYLAND", "profiles", name)
    os.makedirs(p, exist_ok=True)
    return p


def kill_profile_browsers(pdir):
    """Kill only chrome processes whose command line uses this profile dir."""
    if not pdir or os.name != "nt":
        return 0
    needle = os.path.normcase(os.path.abspath(pdir)).replace("'", "''")
    ps = ("$n='%s'; $k=0; Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
          "Where-Object { $_.CommandLine -and $_.CommandLine.ToLower().Contains($n.ToLower()) } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -EA 0; $k++ }; $k" % needle)
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        return int(out or 0)
    except Exception:
        return 0
