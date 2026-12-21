#!/bin/sh
# Build a clean staging tree even with a private umask or a checkout with bytecode.
set -eu
cd "$(dirname "$0")"
umask 022
mkdir -p dist
stage=$(mktemp -d "$PWD"/dist/stage.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
chmod 755 "$stage"
install -Dm644 package/DEBIAN/control "$stage/DEBIAN/control"
cd package
app=usr/share/chay-planner
install -Dm644 ../task-template.csv "$stage/$app/task-template.csv"
install -Dm755 "$app/chay_planner.py" "$stage/$app/chay_planner.py"
for file in "$app/tasks.py" "$app/planner.py" "$app/editor.py" "$app/widgets.py" \
            "$app/inbox.py" "$app/notifications.py" "$app/notification_ui.py" \
            "$app/maintenance.py" "$app/views.py" "$app/tools_ui.py" "$app/audio.py" "$app/transfer.py" "$app/style.css" "$app/valley.svg" \
            etc/xdg/autostart/chay-planner-reminders.desktop \
            usr/share/applications/chay-planner.desktop \
            usr/share/icons/hicolor/scalable/apps/chay-planner.svg
do
    install -Dm644 "$file" "$stage/$file"
done
mkdir -p "$stage/usr/bin"
cp -P usr/bin/chay-planner "$stage/usr/bin/"
cd ..
dpkg-deb --build --root-owner-group -Zxz "$stage" dist
