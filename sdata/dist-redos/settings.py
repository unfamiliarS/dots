import json
import shutil


def migrate_settings(source, target):
    if not source.is_file():
        return
    settings = json.loads(source.read_text())
    apps = settings.get("apps", {})
    theming = settings.get("appearance", {}).get("wallpaperTheming", {})
    changed = "enableQtApps" in theming
    theming.pop("enableQtApps", None)
    if "musicRecognition" in settings:
        del settings["musicRecognition"]
        changed = True
    for panel in (settings.get("sidebar", {}).get("quickToggles", {}).get("android", {}),
                  settings.get("waffles", {}).get("actionCenter", {})):
        toggles = panel.get("toggles", [])
        kept = [item for item in toggles if item != "musicRecognition"
                and not (isinstance(item, dict) and item.get("type") == "musicRecognition")]
        if kept != toggles:
            panel["toggles"] = kept
            changed = True
    for key, command in (("changePassword", "passwd"), ("update", "pkexec pacman -Syu")):
        if apps.get(key) == f"kitty -1 --hold=yes fish -i -c '{command}'":
            if key == "update":
                command = "pkexec dnf upgrade --refresh"
            apps[key] = f"kitty -1 --hold=yes bash -i -c '{command}'"
            changed = True
    if not settings.get("lock", {}).get("useHyprlock"):
        clock = settings.setdefault("background", {}).setdefault("widgets", {}).setdefault("clock", {})
        if not clock.get("enable"):
            clock.update(enable=True, showOnlyWhenLocked=True)
        clock["styleLocked"] = "digital"
        clock.setdefault("digital", {})["showDate"] = True
    if changed or settings != json.loads(source.read_text()):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(settings, ensure_ascii=False, indent=4) + "\n")
        shutil.copymode(source, target)


if __name__ == "__main__":
    import sys
    from pathlib import Path
    migrate_settings(Path(sys.argv[1]), Path(sys.argv[2]))
