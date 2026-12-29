#!/usr/bin/env python3
"""Offline check and update of an existing RED OS 8 end-4 installation."""

import argparse
import difflib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
HOME = Path.home()
CONFIG = Path(os.getenv("XDG_CONFIG_HOME") or HOME / ".config")
DATA = Path(os.getenv("XDG_DATA_HOME") or HOME / ".local/share")
STATE = Path(os.getenv("XDG_STATE_HOME") or HOME / ".local/state")
HYPR = CONFIG / "hypr"
SHELL = CONFIG / "quickshell/ii"
MAIN_PACKAGES = ("hyprland", "aquamarine", "hypridle", "hyprsunset", "quickshell", "mpvpaper",
                 "kitty", "starship", "jetbrainsmono-nerd-fonts")


def dependency_names(source):
    install = (source / "sdata/dist-redos/install.sh").read_text()
    block = re.search(r"(?ms)^packages=\(\n(.*?)^\)", install)
    if not block:
        raise ValueError("Не найден список зависимостей в install.sh")
    names = block[1].split()
    if not names or not all(re.fullmatch(r"[a-zA-Z0-9_+.-]+", name) for name in names):
        raise ValueError("Некорректный список зависимостей в install.sh")
    return tuple(dict.fromkeys((*MAIN_PACKAGES, *names)))


def packages(names):
    result = subprocess.run(["rpm", "-q", "--qf", "%{NAME} %{VERSION}-%{RELEASE} %{PAYLOADDIGEST}\\n",
                             *names], stdout=subprocess.PIPE, text=True)
    installed = {}
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[0] in names:
            name, version, digest = fields
            installed[name] = (version, digest)
    return installed


def check_packages(source):
    reference = {}
    if zipfile.is_zipfile(sys.argv[0]):
        with zipfile.ZipFile(sys.argv[0]) as bundle:
            reference = json.loads(bundle.read("rpm.json"))
    names = dependency_names(source)
    installed = packages(names)
    for name in names:
        if name not in installed:
            print(f"Отсутствует RPM {name}")
            continue
        version, digest = installed[name]
        status = ""
        if name in reference and digest != "(none)" and reference[name][1] != "(none)":
            status = "совпадает" if digest == reference[name][1] else "другая сборка"
        if name in MAIN_PACKAGES or status == "другая сборка":
            print(f"RPM  {name} {version}  {status}".rstrip())
    print(f"Проверка RPM: установлено {len(installed)} из {len(names)}.")


def check_fonts(source):
    appearance = source / "dots/.config/quickshell/ii/modules/common/Appearance.qml"
    for filename in re.findall(r'file://(/usr/share/fonts/[^"]+\.ttf)"', appearance.read_text()):
        if not Path(filename).is_file():
            print(f"Не найден шрифт Quickshell {filename}")
            print("Для установки недостающих пакетов запустите ./setup install-deps из форка.")
    symbols = SHELL / "assets/fonts/MaterialSymbolsRounded.ttf"
    if not symbols.is_file():
        print(f"Не найден шрифт панели {symbols}. Для восстановления запустите ./setup install-files.")


def export(destination):
    with destination.open("xb") as file:
        file.write(b"#!/usr/bin/env python3\n")
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.write(__file__, "__main__.py")
            bundle.writestr("rpm.json", json.dumps(packages(dependency_names(ROOT))))
            for folder in ("dots/.config", "sdata/dist-redos"):
                for path in sorted((ROOT / folder).rglob("*")):
                    if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts:
                        bundle.write(path, path.relative_to(ROOT))
    destination.chmod(0o755)
    print(f"Переносимый скрипт {destination}")


def sources(work):
    if not zipfile.is_zipfile(sys.argv[0]):
        return ROOT
    directory = work / "source"
    with zipfile.ZipFile(sys.argv[0]) as bundle:
        bundle.extractall(directory)
        for entry in bundle.infolist():
            if not entry.is_dir():
                (directory / entry.filename).chmod((entry.external_attr >> 16) & 0o777)
    return directory


def diff_lines(path, content):
    if content is None:
        return []
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return [f"Двоичный файл, {len(content)} байт"]
    if path == CONFIG / "AmneziaVPN.ORG/AmneziaVPN.conf":
        # Never include VPN profiles or credentials in the report.
        return re.findall(r"(?m)^[ \t]*startMinimized[ \t]*=.*$", text)
    if path.suffix == ".json":
        text = json.dumps(json.loads(text), ensure_ascii=False, indent=4, sort_keys=True)
    return text.splitlines()


class Plan:
    def __init__(self):
        self.changes = {}

    def add(self, path, content, mode=0o644):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Проверьте тип файла {path}")
        original = path.read_bytes() if path.exists() else None
        if original == content and (content is None or not (mode & 0o111) or os.access(path, os.X_OK)):
            return
        if original is not None and not (mode & 0o111):
            mode = stat.S_IMODE(path.stat().st_mode)
        self.changes[path] = (original, content, mode)

    def report(self, summary):
        section = None
        for path, (original, content, mode) in self.changes.items():
            group = "Рабочая конфигурация"
            if group != section:
                print(f"\n{group}")
                section = group
            action = "Убрать" if content is None else "Добавить" if original is None else "Обновить"
            print(f"{action}  {path}")
            if summary:
                continue
            if original is not None and content is not None:
                old_mode = stat.S_IMODE(path.stat().st_mode)
                if old_mode != mode:
                    print(f"Права доступа: {old_mode:04o} → {mode:04o}")
            if original == content:
                continue
            before = diff_lines(path, original)
            after = diff_lines(path, content)
            if before == after:
                print("Изменится только форматирование файла.")
                continue
            context = 0 if path.suffix in (".ini", ".json", ".conf") else 3
            for line in difflib.unified_diff(before, after, "установлено", "после обновления",
                                             n=context, lineterm=""):
                print(line)
            print()

    def copy(self, source, target, mode=0o644):
        self.add(target, source.read_bytes(), mode)

    def apply(self):
        for path, names in ((CONFIG / "mc/ini", "mc|mcedit"),
                            (CONFIG / "AmneziaVPN.ORG/AmneziaVPN.conf", "AmneziaVPN")):
            if path in self.changes and subprocess.run(
                    ["pgrep", "-u", str(os.getuid()), "-x", names], stdout=subprocess.DEVNULL).returncode == 0:
                raise ValueError(f"Закройте {names.replace('|', ' и ')} перед изменением {path}")
        STATE.mkdir(parents=True, exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix="end4-sync.", dir=STATE))
        print(f"Резервная копия {backup}")
        for path, (original, content, _) in self.changes.items():
            if original is not None:
                saved = backup / path.relative_to("/")
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, saved)
            elif content is not None:
                with (backup / "created.txt").open("a") as created:
                    print(path, file=created)
        applied = []
        try:
            for path, (original, content, mode) in self.changes.items():
                current = path.read_bytes() if path.exists() else None
                if current != original or path.is_symlink():
                    raise ValueError(f"Файл изменился после проверки {path}")
                if content is None:
                    path.unlink()
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                        staged = Path(tmp) / path.name
                        staged.write_bytes(content)
                        staged.chmod(mode)
                        staged.replace(path)
                applied.append(path)
        except BaseException:
            for path in reversed(applied):
                saved = backup / path.relative_to("/")
                if saved.exists():
                    shutil.copy2(saved, path)
                else:
                    path.unlink()
            raise


def check_sources(directory):
    for path in directory.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix == ".py":
            compile(path.read_bytes(), str(path), "exec")
        elif path.suffix == ".sh":
            script = path.read_bytes()
            if path.name == "fuzzel-emoji.sh":
                script = script.split(b"### DATA ###\n", 1)[0]
            subprocess.run(["bash", "-n"], input=script, check=True)


def prepare_shell(plan, work, source):
    sys.path.insert(0, str(source / "sdata/dist-redos"))
    import settings
    tree = source / "dots/.config/quickshell/ii"
    formatter = Path("/usr/lib64/qt6/bin/qmlformat")
    for path in sorted(tree.rglob("*")):
        if path.is_file() and not path.is_symlink():
            target = SHELL / path.relative_to(tree)
            plan.copy(path, target, stat.S_IMODE(path.stat().st_mode))
            if target in plan.changes and path.suffix == ".qml" and formatter.is_file():
                subprocess.run([formatter, path], stdout=subprocess.DEVNULL, check=True)
    for name in ("services/SongRec.qml", "modules/common/models/quickToggles/MusicRecognitionToggle.qml",
                 "modules/ii/sidebarRight/quickToggles/androidStyle/AndroidMusicRecognition.qml"):
        plan.add(SHELL / name, None)
    for distro in ("arch", "cachyos", "debian", "endeavouros", "fedora",
                   "gentoo", "nixos", "nyarch", "ubuntu"):
        plan.add(SHELL / "assets/icons" / f"{distro}-symbolic.svg", None)
    for folder in ("scripts/kvantum", "scripts/colors/code", "scripts/musicRecognition"):
        for path in (SHELL / folder).rglob("*"):
            if path.is_file():
                plan.add(path, None)
    config = CONFIG / "illogical-impulse/config.json"
    migrated = work / "settings.json"
    settings.migrate_settings(config, migrated)
    if migrated.exists():
        plan.copy(migrated, config)
    if config.exists() and json.loads(config.read_text()).get("appearance", {}).get(
            "wallpaperTheming", {}).get("enableTerminal") is False:
        print("Внимание: динамическая палитра терминала отключена в настройках dot-4")


def update_ini(plan, path, section, key, value):
    text = path.read_text() if path.exists() else ""
    section_pattern = rf"(?m)^\[{re.escape(section)}\][ \t]*$"
    header = re.search(section_pattern, text)
    if not header:
        text = text.rstrip() + f"\n[{section}]\n{key}={value}\n"
    else:
        start = header.end()
        following = re.search(r"(?m)^\[", text[start:])
        end = start + following.start() if following else len(text)
        block = text[start:end]
        pattern = rf"(?m)^[ \t]*{re.escape(key)}[ \t]*=.*$"
        block, count = re.subn(pattern, f"{key}={value}", block)
        if count > 1:
            raise ValueError(f"Повтор настройки {key} в {path}")
        if not count:
            block = f"\n{key}={value}" + block
        text = text[:start] + block + text[end:]
    plan.add(path, text.lstrip("\n").encode(), 0o600)


def prepare_apps(plan, work, tools):
    custom = HYPR / "custom/execs.conf"
    commands = custom.read_text()
    vpn = Path("/usr/bin/AmneziaVPN")
    telegram = Path("/usr/bin/Telegram")
    if vpn.is_file():
        update_ini(plan, CONFIG / "AmneziaVPN.ORG/AmneziaVPN.conf", "Conf", "startMinimized", "true")
        desktop = CONFIG / "autostart/AmneziaVPN.desktop"
        entry = """[Desktop Entry]
Type=Application
Name=AmneziaVPN
Exec=/usr/bin/AmneziaVPN --autostart
Icon=/usr/share/pixmaps/AmneziaVPN.png
Terminal=false
NotShowIn=KDE;
"""
        if desktop.exists() and "AmneziaVPN" not in desktop.read_text():
            raise ValueError(f"Неизвестный ярлык {desktop}")
        plan.add(desktop, entry.encode())
    for binary, option in ((vpn, "--autostart"), (telegram, "-startintray")):
        if not binary.is_file():
            print(f"Пропуск, приложение отсутствует {binary}")
            continue
        line = f"exec-once = {binary} {option}"
        guarded = f"exec-once = test ! -x {binary} || {binary} {option}"
        if guarded in commands.splitlines():
            line = guarded
        pattern = rf"(?im)^[ \t]*exec-once\s*=\s*(?:test ! -x /usr/bin/\w+ \|\| )?(?:/usr/bin/)?{binary.name}\b.*$"
        commands, count = re.subn(pattern, line, commands)
        if count > 1:
            raise ValueError(f"Повтор автозапуска {binary.name} в {custom}")
        if not count:
            commands = commands.rstrip() + "\n" + line + "\n"
    plan.add(custom, commands.encode())

    if not shutil.which("mc"):
        print("Пропуск, Midnight Commander отсутствует")
        return
    palette = STATE / "quickshell/user/generated/material_colors.scss"
    if not palette.exists():
        print("Пропуск MC, сначала выберите обои в dot-4 для генерации палитры")
        return
    skin = work / "end4-dark.ini"
    subprocess.run([sys.executable, tools / "dots/.config/quickshell/ii/scripts/colors/render_terminal.py", "--mc", palette, skin], check=True)
    plan.copy(skin, DATA / "mc/skins/end4-dark.ini")
    update_ini(plan, CONFIG / "mc/ini", "Midnight-Commander", "skin", "end4-dark")


def prepare_hypr(plan, work, tools):
    for path in (HYPR / "hyprland/env.conf", HYPR / "custom/env.conf"):
        for line in path.read_text().splitlines():
            if re.match(r"^\s*env\s*=\s*(?:HYPRLAND_NO_SD_VARS\b|QT_QPA_PLATFORMTHEME\s*,\s*gtk3\b)", line):
                print(f"Проверьте локальную настройку в {path}  {line.strip()}")
    source = tools / "dots/.config/hypr"
    for folder in ("hyprland", "custom/scripts", "hyprlock"):
        for path in sorted((source / folder).rglob("*")):
            if path.is_file() and path.name not in ("colors.conf", "env.conf"):
                plan.copy(path, HYPR / path.relative_to(source), stat.S_IMODE(path.stat().st_mode))
    for path in sorted((tools / "dots/.config/kitty").rglob("*")):
        if path.is_file():
            plan.copy(path, CONFIG / "kitty" / path.relative_to(tools / "dots/.config/kitty"),
                      stat.S_IMODE(path.stat().st_mode))
    for name in ("hyprland.conf", "hypridle.conf", "hyprlock.conf", "hyprpaper.conf"):
        plan.copy(source / name, HYPR / name)
    plan.copy(tools / "dots/.config/starship.toml", CONFIG / "starship.toml")
    staged = work / "hypr"
    shutil.copytree(HYPR, staged)
    for path, (_, content, _) in plan.changes.items():
        if path.is_relative_to(HYPR) and content is not None:
            target = staged / path.relative_to(HYPR)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    result = subprocess.run(["Hyprland", "--verify-config", "-c", staged / "hyprland.conf"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode or "config ok" not in result.stdout.lower():
        raise ValueError(result.stdout)
    print("Конфигурация Hyprland проверена")


def main():
    parser = argparse.ArgumentParser(description="Сравнить установленный dot-4 с адаптацией для РЕД ОС 8")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--check", action="store_true", help="показать отличия без записи (по умолчанию)")
    actions.add_argument("--apply", action="store_true", help="применить изменения с резервной копией")
    actions.add_argument("--export", type=Path, help="создать переносимый скрипт из текущего проекта")
    parser.add_argument("--summary", action="store_true", help="показать только список файлов без построчного сравнения")
    args = parser.parse_args()
    if args.export:
        export(args.export)
        return
    if os.geteuid() == 0:
        raise ValueError("Запускайте от своего пользователя, без sudo")
    if not (SHELL / "shell.qml").is_file():
        raise ValueError(f"Не найден установленный dot-4 в {SHELL}")
    with tempfile.TemporaryDirectory(prefix="end4-check.") as temp:
        work = Path(temp)
        tools = sources(work)
        check_packages(tools)
        check_fonts(tools)
        check_sources(tools / "dots")
        check_sources(tools / "sdata/dist-redos")
        print("Синтаксис скриптов проекта проверен")
        plan = Plan()
        prepare_shell(plan, work, tools)
        prepare_apps(plan, work, tools)
        prepare_hypr(plan, work, tools)
        plan.report(args.summary)
        if not plan.changes:
            print("Все проверенные файлы совпадают.")
        elif args.apply:
            plan.apply()
            print(f"Обновлено файлов: {len(plan.changes)}.")
            if CONFIG / "mc/ini" in plan.changes or DATA / "mc/skins/end4-dark.ini" in plan.changes:
                print("Перезапустите MC для применения скина.")
            if any(path.is_relative_to(HYPR) for path in plan.changes):
                print("Для применения настроек запуска войдите в Hyprland заново.")
        else:
            options = "--apply"
            print(f"Различий: {len(plan.changes)}. Для применения запустите с {options}.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(f"Ошибка: {error}")
