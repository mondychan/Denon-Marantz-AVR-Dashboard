"""Interpret Remote Service evidence without treating an open TCP port as pairing."""
import re


def package_state(output: str):
    version = re.search(r"versionName=(\d+(?:\.\d+)*)", output)
    user = re.search(r"User 0:.*?installed=(true|false).*?enabled=(\d+)", output)
    installed = enabled = None
    if user:
        installed = user[1] == "true"
        if installed and user[2] in {"0","1","2","3","4"}:
            enabled = user[2] in {"0","1"}
    elif re.search(r"unable to find package|unknown package|package .* was not found",output,re.I):
        installed = False
    return installed, enabled, version[1] if version else None


def guidance(*, installed, enabled, version, adb_state, control, pairing, connected, requires_pairing):
    if adb_state=="identity_unverified":
        return "identity", "TV identity changed or could not be verified. Check this profile before sending commands."
    if connected:
        return "ready", "Remote v2 connected"
    if installed is False:
        return "missing", "Install Android TV Remote Service for the current user from Google Play"
    if enabled is False:
        return "disabled", "Enable Remote Service. Auto mode can use authorized ADB in the meantime."
    if version and int(version.split(".")[0])<5:
        return "outdated", "Update Remote Service in Google Play"
    if adb_state=="unauthorized":
        return "unauthorized", "Confirm the USB debugging prompt on the selected TV"
    if not control and not pairing and adb_state!="device":
        return "unreachable", "TV unreachable. Check power and network before pairing again"
    if not control:
        return "control_closed", "Control port 6466 is closed. Check Remote Service."
    if requires_pairing and not pairing:
        return "pairing_closed", "Pairing is required but port 6467 is closed. Check Remote Service."
    if requires_pairing:
        return "pairing_required", "Start pairing and enter the code shown on the TV"
    return "reconnect", "Reconnect to verify Remote v2 before starting another pairing"
