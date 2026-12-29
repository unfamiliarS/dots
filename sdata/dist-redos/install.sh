set -euo pipefail

packages=(
    quickshell cpptrace uv matugen microtex wf-recorder mpvpaper
    hyprland hypridle hyprlock hyprpicker hyprsunset hyprshot hyprland-qtutils
    xdg-desktop-portal-hyprland xdg-desktop-portal-gtk xdg-desktop-portal-kde
    python3.12 python3.12-devel gcc gcc-c++ pkgconf-pkg-config libffi-devel
    cairo-devel dbus-devel gobject-introspection-devel glib2-devel wayland-devel
    libadwaita-devel libsoup3-devel gtk4-devel libportal-gtk4
    bc curl git jq rsync ripgrep yq xdg-utils fontconfig
    bash starship jetbrainsmono-nerd-fonts kitty fuzzel wl-clipboard cliphist wlogout wtype ydotool
    grim slurp swappy tesseract tesseract-langpack-eng tesseract-langpack-rus
    ImageMagick ffmpeg mpv libqalculate qalculate translate-shell
    playerctl pavucontrol cava easyeffects wireplumber
    geoclue2 brightnessctl ddcutil upower gnome-keyring
    plasma-systemmonitor plasma-nm
)

if [[ $SUBCMD_NAME == install || $SUBCMD_NAME == install-deps ]]; then
    if [[ ${SKIP_ALLDEPS:-false} != true ]]; then
        extra_repos=()
        if ! rpm -q --quiet cliphist || ! rpm -q --quiet jetbrainsmono-nerd-fonts; then
            extra_repos+=(--enablerepo=stapel80,stapel80-updates)
        fi
        sudo dnf --refresh "${extra_repos[@]}" \
            --setopt=install_weak_deps=False install "${packages[@]}"
    fi
fi

venv="$XDG_STATE_HOME/quickshell/.venv"
new_venv=false
if [[ $SUBCMD_NAME == install || $SUBCMD_NAME == install-setups ]]; then
    if [[ ${SKIP_ALLSETUPS:-false} != true ]]; then
        mkdir -p "$(dirname "$venv")"
        if [[ ! -x $venv/bin/python ]]; then
            new_venv=true
            uv venv --python /usr/bin/python3.12 "$venv"
        fi
        uv pip install --python "$venv/bin/python" -r sdata/dist-redos/requirements.txt
        uv pip check --python "$venv/bin/python"
        "$venv/bin/python" -c 'import cv2, dbus, gi, cairo, pywayland, numpy'
    fi
fi

if [[ $SUBCMD_NAME == install-deps || $SUBCMD_NAME == install-setups ||
      ${SKIP_ALLFILES:-false} == true ]]; then
    return 0
fi

for cmd in qs matugen hypridle hyprlock hyprctl Hyprland rsync; do
    command -v "$cmd" >/dev/null || { echo "Не найдена команда $cmd" >&2; exit 1; }
done
[[ -x $venv/bin/python ]] || { echo "Не найдено окружение $venv" >&2; exit 1; }

mkdir -p "$XDG_STATE_HOME" "$XDG_CONFIG_HOME" "$XDG_DATA_HOME"
stage=$(mktemp -d "$XDG_STATE_HOME/end4-stage.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
conf="$stage/.config"
hypr="$conf/hypr"
mkdir -p "$conf"
cp -a dots/.config/{hypr,quickshell,kitty,starship.toml} "$conf/"
# Preserve user session, autostart and monitor settings across reinstalls.
hypr_overrides=(custom/env.conf custom/execs.conf monitors.conf workspaces.conf custom/keybinds.conf custom/general.conf custom/rules.conf)
exclusions=()
for override in "${hypr_overrides[@]}"; do
    exclusions+=("--exclude=/$override")
    if [[ -f $XDG_CONFIG_HOME/hypr/$override ]]; then
        cp -p "$XDG_CONFIG_HOME/hypr/$override" "$hypr/$override"
    fi
done
if [[ $XDG_CONFIG_HOME == "$HOME/.config" ]] && ! grep -qs 'starship init bash' "$HOME/.bashrc"; then
    if [[ -f $HOME/.bashrc ]]; then
        cp -p "$HOME/.bashrc" "$stage/.bashrc"
    fi
    cat >> "$stage/.bashrc" <<'EOF'

if [[ $- == *i* ]] && command -v starship >/dev/null 2>&1; then
    eval "$(starship init bash)"
fi
EOF
    bash -n "$stage/.bashrc"
fi
python3 sdata/dist-redos/settings.py "$XDG_CONFIG_HOME/illogical-impulse/config.json" "$conf/illogical-impulse/config.json"
[[ -s $conf/quickshell/ii/assets/images/default_wallpaper.png ]]

fonts="$conf/quickshell/ii/assets/fonts"
mkdir -p "$fonts"
icons_url=https://raw.githubusercontent.com/google/material-design-icons/10ecc14790612ca8fd164e3f4ffe9c16fc50d5b7
cached="$XDG_CONFIG_HOME/quickshell/ii/assets/fonts"
if [[ -f $cached/MaterialSymbolsRounded.ttf && -f $cached/MaterialSymbolsRounded.LICENSE ]]; then
    cp "$cached"/MaterialSymbolsRounded.{ttf,LICENSE} "$fonts/"
else
    curl -fsSL --retry 2 -o "$fonts/MaterialSymbolsRounded.ttf" \
        "$icons_url/variablefont/MaterialSymbolsRounded%5BFILL,GRAD,opsz,wght%5D.ttf"
    curl -fsSL --retry 2 -o "$fonts/MaterialSymbolsRounded.LICENSE" "$icons_url/LICENSE"
fi
(
    cd "$fonts"
    sha256sum -c - <<'EOF'
7e74e36533ccee12c2b81e75bfcf3ccf123d3bb7e7e46d65d94445f23db0c97c  MaterialSymbolsRounded.ttf
58d1e17ffe5109a7ae296caafcadfdbe6a7d176f0bc4ab01e12a689b0499d8bd  MaterialSymbolsRounded.LICENSE
EOF
)

Hyprland --verify-config -c "$hypr/hyprland.conf"
backup=$(mktemp -d "$XDG_STATE_HOME/end4-backup.XXXXXXXX")
echo "Резервная копия: $backup"
python3 sdata/dist-redos/uninstall.py --record "$conf" "$backup" "$new_venv"
# Preserve the old session until the user signs out.
if [[ -n ${HYPRLAND_INSTANCE_SIGNATURE:-} ]]; then
    hyprctl keyword misc:disable_autoreload true
fi
rsync -a --backup --backup-dir="$backup/config" --exclude=/hypr/ "$conf/" "$XDG_CONFIG_HOME/"
# Back up obsolete helpers from earlier end-4 installations.
for helper in scripts/kvantum scripts/colors/code scripts/musicRecognition \
    services/SongRec.qml modules/common/models/quickToggles/MusicRecognitionToggle.qml \
    modules/ii/sidebarRight/quickToggles/androidStyle/AndroidMusicRecognition.qml; do
    path="quickshell/ii/$helper"
    if [[ -e $XDG_CONFIG_HOME/$path ]]; then
        mkdir -p "$backup/config/$(dirname "$path")"
        mv "$XDG_CONFIG_HOME/$path" "$backup/config/$path"
    fi
done
if [[ -f $stage/.bashrc ]]; then
    rsync -a --backup --backup-dir="$backup" "$stage/.bashrc" "$HOME/"
fi
for override in "${hypr_overrides[@]}"; do
    if [[ ! -e $XDG_CONFIG_HOME/hypr/$override && ! -L $XDG_CONFIG_HOME/hypr/$override ]]; then
        install -Dm644 "$hypr/$override" "$XDG_CONFIG_HOME/hypr/$override"
    fi
done
rsync -a --backup --backup-dir="$backup/config/hypr" "${exclusions[@]}" \
    "$hypr/" "$XDG_CONFIG_HOME/hypr/"
chmod u+x "$XDG_CONFIG_HOME/hypr/custom/scripts/start-end4.sh" \
    "$XDG_CONFIG_HOME/hypr/custom/scripts/__restore_video_wallpaper.sh"
mkdir -p "$DOTS_CORE_CONFDIR"
touch "$FIRSTRUN_FILE"
echo 'Оформление установлено. Завершите сеанс и выберите Hyprland на экране входа.'
