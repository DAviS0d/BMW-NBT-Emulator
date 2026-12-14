#!/bin/sh
ROOT=/mnt/share/aa/evo-startup-M-center-hq-hold
TARGET=/opt/car/data/eva/images
REPO=/fs/sda0/repository/istep/opt/car/data/eva/images
FILES="eva_ani_0x01_10.pdds eva_splash_0x01_10.png"
restore_originals() {
 result=0
 for name in $FILES; do
  cat "$ROOT/backup/$name" > "$TARGET/$name" || result=1
  cmp "$ROOT/backup/$name" "$TARGET/$name" >/dev/null 2>&1 || result=1
 done
 return "$result"
}
case "$1" in --check|--approved|--rollback) ;; *) echo APPROVAL_REQUIRED; exit 2;; esac
for name in $FILES; do
 [ -f "$ROOT/ready/$name" ] && [ -f "$ROOT/backup/$name" ] && [ -f "$TARGET/$name" ] || { echo MISSING_RESOURCE_$name; exit 3; }
 cmp "$TARGET/$name" "$REPO/$name" >/dev/null 2>&1 || { echo ACTIVE_REPOSITORY_MISMATCH_$name; exit 4; }
done
if [ "$1" = --check ]; then
 for name in $FILES; do
  cmp "$ROOT/backup/$name" "$TARGET/$name" >/dev/null 2>&1 || { echo ORIGINAL_CHANGED_$name; exit 5; }
 done
 echo M_CENTER_READY_ORIGINALS_INTACT
 cksum "$ROOT/ready/eva_ani_0x01_10.pdds" "$ROOT/ready/eva_splash_0x01_10.png"
 exit 0
fi
mounted=0
restore_mount() {
 if [ "$mounted" -eq 1 ]; then
  mount -ur /fs/sda0 || { echo READONLY_RESTORE_FAILED; return 1; }
  mounted=0
 fi
}
mount -uw /fs/sda0 || { echo REMOUNT_WRITE_FAILED; exit 8; }
mounted=1
trap restore_mount EXIT
trap 'exit 130' HUP INT TERM
if [ "$1" = --rollback ]; then
 restore_originals || { echo RESTORE_FAILED; exit 9; }
 restore_mount || exit 10
 echo M_CENTER_ORIGINALS_RESTORED
 exit 0
fi
for name in $FILES; do
 cmp "$ROOT/backup/$name" "$TARGET/$name" >/dev/null 2>&1 || { echo ORIGINAL_CHANGED_$name; exit 5; }
done
# Preserve the active/repository hard links. Sources and backups are local and verified.
for name in $FILES; do
 if ! cat "$ROOT/ready/$name" > "$TARGET/$name"; then
  restore_originals; echo M_CENTER_INSTALL_FAILED_ROLLBACK_ATTEMPTED; exit 6
 fi
 if ! cmp "$ROOT/ready/$name" "$TARGET/$name" >/dev/null 2>&1; then
  restore_originals; echo M_CENTER_VERIFY_FAILED_ROLLBACK_ATTEMPTED; exit 7
 fi
done
restore_mount || exit 10
echo M_CENTER_INSTALLED_REBOOT_REQUIRED_READONLY_RESTORED
