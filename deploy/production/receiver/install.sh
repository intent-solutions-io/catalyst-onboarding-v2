#!/usr/bin/env bash
# The receiver operator's installer for the journal receiver (9kg.78.7): README "Receiver journal-cycle timer",
# commissioning steps 1 to 5. Run as root on the receiver host:
#
#   install.sh [--apply] --store /path/on/the/mounted/volume/store [--source-tree <dir holding deploy/production>]
#
# The default is a DRY RUN: every action is printed and nothing is changed. --apply performs them. It creates the
# system account, the store directory with its two markers, the configuration directory, receiver.env (only if absent),
# installs the five scripts and five units, prints the SHA-256 of every installed file beside its source, runs
# `systemd-analyze verify`, `systemctl daemon-reload` and `systemd-analyze security`, and stops.
#
# It never enables or starts a unit, never creates, reads or changes a private key, ssh_config or allowed-signers
# (it prints the commands the operator runs for those, and for README steps 6 to 10), and never overwrites an existing
# receiver.env. Every refusal happens before the first change. Running it again changes nothing and says "unchanged".
#
# Tests run it unprivileged with CATALYST_RECEIVER_ROOT=<directory>, which prefixes every host path, and with stand-ins
# for useradd, getent, id, chown, stat, mountpoint, systemctl and systemd-analyze found first on PATH. Unset on a host.
set -euo pipefail
umask 022

ACCOUNT=catalyst-journal-receiver
CONF=/etc/$ACCOUNT
LIBEXEC=/usr/local/libexec/$ACCOUNT
UNITDIR=/etc/systemd/system
DEFAULT_STORE=/srv/catalyst-journal/store
STATE=/var/lib/$ACCOUNT
RECEIVER_SCRIPTS=(journal-cycle-run journal-receiver-deadman journal-receiver-alert)
UNITS=(
  catalyst-journal-cycle.service
  catalyst-journal-cycle.timer
  catalyst-journal-deadman.service
  catalyst-journal-deadman.timer
  catalyst-journal-receiver-alert@.service
)

apply=0
store=
source_tree=
changes=0

die() {
  echo "install.sh: refused: $*" >&2
  exit 1
}

usage() {
  echo "usage: install.sh [--apply] --store /path/on/mounted/volume/store [--source-tree <dir holding deploy/production>]" >&2
  exit 2
}

while (($#)); do
  case "$1" in
    --apply) apply=1 ;;
    --store) (($# >= 2)) || usage; store=$2; shift ;;
    --source-tree) (($# >= 2)) || usage; source_tree=$2; shift ;;
    -h | --help) usage ;;
    *) usage ;;
  esac
  shift
done
[[ -n "$store" ]] || usage

# --- the test root ------------------------------------------------------------------------------------------------
ROOT=
if [[ -n "${CATALYST_RECEIVER_ROOT:-}" ]]; then
  [[ "$CATALYST_RECEIVER_ROOT" == /* && -d "$CATALYST_RECEIVER_ROOT" ]] || die "CATALYST_RECEIVER_ROOT must be an existing absolute directory"
  ROOT=$(realpath -- "$CATALYST_RECEIVER_ROOT")
  [[ "$ROOT" != / ]] || die "CATALYST_RECEIVER_ROOT must not be /"
  echo "TEST ROOT: every host path below is under a prefix directory, not the host's own"
fi

# --- preflight: every refusal comes before the first change ---------------------------------------------------------
[[ "$(uname -s)" == Linux ]] || die "this host is not Linux"
[[ "$(id -u)" == 0 ]] || die "run as root"
[[ -d "$ROOT/run/systemd/system" ]] || die "this host is not running systemd"
for tool in useradd getent id install mktemp stat chown cmp sha256sum mountpoint systemctl systemd-analyze sed realpath; do
  command -v "$tool" >/dev/null 2>&1 || die "required command not found: $tool"
done

[[ "$store" =~ ^/[A-Za-z0-9._@+-]+(/[A-Za-z0-9._@+-]+)+$ ]] || die "--store must be an absolute path of at least two components with no spaces, trailing slash or empty component"
[[ "$store" != *"/./"* && "$store" != *"/../"* && "$store" != */. && "$store" != */.. ]] || die "--store must not contain . or .. components"
mount_point=$(dirname -- "$store")
[[ "$mount_point" != / ]] || die "the store's parent must be the independent volume's mount point, not /"
[[ -d "$ROOT$mount_point" && ! -L "$ROOT$mount_point" ]] || die "the store's parent $mount_point is not a directory"
mountpoint -q -- "$ROOT$mount_point" || die "the store's parent $mount_point is not a mount point: an unmounted volume must fail, never fill the system disk"
[[ ! -e "$ROOT$mount_point/.ciphertext-store" && ! -e "$ROOT$mount_point/.cycle" ]] || die "the bare mount point $mount_point must stay unprovisioned (markers belong in the store directory)"
[[ ! -L "$ROOT$store" ]] || die "the store $store is a symbolic link"
[[ ! -e "$ROOT$store" || -d "$ROOT$store" ]] || die "the store $store exists and is not a directory"
[[ "$(realpath -m -- "$ROOT$store")" == "$ROOT$store" ]] || die "the store path $store passes through a link"

if [[ -z "$source_tree" ]]; then
  source_tree=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
fi
prod="$source_tree/deploy/production"
[[ -d "$prod" ]] || die "no deploy/production under the source tree $source_tree"
src_of() { # the repository file for an installed name
  case "$1" in
    journal-cipher-cycle.sh | journal_ciphertext.py) echo "$prod/$1" ;;
    *) echo "$prod/receiver/$1" ;;
  esac
}
for name in "${RECEIVER_SCRIPTS[@]}" journal-cipher-cycle.sh journal_ciphertext.py "${UNITS[@]}" receiver.env.example; do
  f=$(src_of "$name")
  [[ -f "$f" && ! -L "$f" && -r "$f" ]] || die "missing or unreadable source file: deploy/production/${f#"$prod"/}"
done

env_file=$CONF/receiver.env
if [[ -e "$ROOT$env_file" || -L "$ROOT$env_file" ]]; then
  [[ -f "$ROOT$env_file" && ! -L "$ROOT$env_file" ]] || die "$env_file is not a regular file"
  have=$(sed -n 's/^CATALYST_JOURNAL_STORE=//p' "$ROOT$env_file")
  [[ "$have" == "$store" ]] || die "the existing $env_file does not name CATALYST_JOURNAL_STORE=$store exactly once; fix it or the --store argument (it is never overwritten)"
fi

if ((apply)); then
  echo "install.sh: APPLY"
else
  echo "install.sh: DRY RUN (nothing is changed; add --apply to perform the actions below)"
fi

# --- helpers --------------------------------------------------------------------------------------------------------
unchanged() { echo "unchanged: $1"; }

change() { # change <description> <command...>: print the action, and perform it only under --apply
  local description=$1
  shift
  changes=$((changes + 1))
  if ((apply)); then
    "$@"
    echo "done: $description"
  else
    echo "would: $description"
  fi
}

set_dir() { install -d -m "$2" -- "$ROOT$1" && chown "$3:$4" "$ROOT$1"; }

ensure_dir() { # ensure_dir <path> <mode> <owner> <group>
  local path=$1 mode=$2 owner=$3 group=$4 p="$ROOT$1"
  [[ ! -L "$p" ]] || die "$path is a symbolic link"
  [[ ! -e "$p" || -d "$p" ]] || die "$path exists and is not a directory"
  if [[ -d "$p" && "$(stat -c %a -- "$p"):$(stat -c %U:%G -- "$p")" == "${mode#0}:$owner:$group" ]]; then
    unchanged "directory $path ($mode $owner:$group)"
  else
    change "directory $path ($mode $owner:$group)" set_dir "$path" "$mode" "$owner" "$group"
  fi
}

put_file() { # put_file <source> <destination> <mode> <owner> <group>: replace through a temporary name in the same directory
  local source=$1 dest="$ROOT$2" tmp
  tmp=$(mktemp -- "$dest.new.XXXXXX")
  install -m "$3" -- "$source" "$tmp" || { rm -f -- "$tmp"; return 1; }
  mv -f -- "$tmp" "$dest"
  chown "$4:$5" "$dest"
}

hash_of() { sha256sum -- "$1" | cut -d' ' -f1; }

ensure_file() { # ensure_file <source> <destination> <mode> <owner> <group>
  local source=$1 dest=$2 mode=$3 owner=$4 group=$5 p="$ROOT$2" want have="absent"
  [[ ! -L "$p" ]] || die "$dest is a symbolic link"
  [[ ! -e "$p" || -f "$p" ]] || die "$dest exists and is not a regular file"
  if [[ -f "$p" ]] && cmp -s -- "$source" "$p" \
    && [[ "$(stat -c %a -- "$p"):$(stat -c %U:%G -- "$p")" == "${mode#0}:$owner:$group" ]]; then
    unchanged "file $dest ($mode $owner:$group)"
  else
    change "install $dest ($mode $owner:$group)" put_file "$source" "$dest" "$mode" "$owner" "$group"
  fi
  want=$(hash_of "$source")
  [[ -f "$p" ]] && have=$(hash_of "$p")
  echo "  sha256 source=$want installed=$have"
  if ((apply)) && [[ "$want" != "$have" ]]; then
    die "$dest does not read back as its source"
  fi
}

# --- step 1: the service account ------------------------------------------------------------------------------------
account_exists=0
getent passwd "$ACCOUNT" >/dev/null 2>&1 && account_exists=1

verify_account() { # the account must be exactly what the design allows; an existing one is never modified
  local line uid home shell groups
  line=$(getent passwd "$ACCOUNT") || die "account $ACCOUNT vanished"
  IFS=: read -r _ _ uid _ _ home shell <<<"$line"
  case "$shell" in
    /usr/sbin/nologin | /sbin/nologin | /usr/bin/false | /bin/false) ;;
    *) die "account $ACCOUNT has a login shell ($shell)" ;;
  esac
  ((uid > 0 && uid < 1000)) || die "account $ACCOUNT is not a system account (uid $uid)"
  [[ "$home" != / && ! -e "$ROOT$home" ]] || die "account $ACCOUNT has a home directory"
  groups=$(id -Gn "$ACCOUNT")
  [[ "$groups" == "$ACCOUNT" ]] || die "account $ACCOUNT belongs to supplementary groups ($groups)"
}

create_account() {
  useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin \
    --comment "Catalyst journal receiver" "$ACCOUNT"
  verify_account
}

if ((account_exists)); then
  verify_account
  unchanged "account $ACCOUNT (system user, no login shell, no home, no supplementary groups)"
else
  change "create account $ACCOUNT (system user, no login shell, no home, no supplementary groups)" create_account
fi

# --- steps 2 and 3: configuration directory, environment file, store ---------------------------------------------
ensure_dir "$CONF" 0750 root "$ACCOUNT"

make_env() {
  local tmp
  tmp=$(mktemp -- "$ROOT$env_file.new.XXXXXX")
  if [[ "$store" == "$DEFAULT_STORE" ]]; then
    install -m 0600 -- "$(src_of receiver.env.example)" "$tmp"
  else
    sed "s|^CATALYST_JOURNAL_STORE=.*|CATALYST_JOURNAL_STORE=$store|" "$(src_of receiver.env.example)" >"$tmp"
    chmod 0600 -- "$tmp"
  fi
  [[ "$(sed -n 's/^CATALYST_JOURNAL_STORE=//p' "$tmp")" == "$store" ]] || { rm -f -- "$tmp"; die "could not name the store in the new environment file"; }
  mv -f -- "$tmp" "$ROOT$env_file"
  chown root:root "$ROOT$env_file"
}

restrict_env() {
  chmod 0600 -- "$ROOT$env_file"
  chown root:root "$ROOT$env_file"
}

if [[ -f "$ROOT$env_file" ]]; then
  if [[ "$(stat -c %a:%U:%G -- "$ROOT$env_file")" == "600:root:root" ]]; then
    unchanged "file $env_file (0600 root:root; kept as the operator left it, never overwritten)"
  else
    change "restrict $env_file to 0600 root:root (content untouched)" restrict_env
  fi
else
  change "create $env_file from receiver.env.example (0600 root:root; set the reserve from the capacity estimate)" make_env
fi

ensure_dir "$store" 0700 "$ACCOUNT" "$ACCOUNT"

make_marker() {
  : >"$ROOT$1"
  chmod 0600 -- "$ROOT$1"
  chown "$ACCOUNT:$ACCOUNT" "$ROOT$1"
}
for marker in .ciphertext-store .cycle; do
  m="$store/$marker"
  [[ ! -L "$ROOT$m" ]] || die "$m is a symbolic link"
  [[ ! -e "$ROOT$m" || -f "$ROOT$m" ]] || die "$m exists and is not a regular file"
  if [[ -f "$ROOT$m" && "$(stat -c %a:%U:%G -- "$ROOT$m")" == "600:$ACCOUNT:$ACCOUNT" ]]; then
    unchanged "marker $m (0600 $ACCOUNT)"
  else
    change "marker $m (0600 $ACCOUNT, empty)" make_marker "$m"
  fi
done

# --- step 4: scripts and units ----------------------------------------------------------------------------------
ensure_dir "$LIBEXEC" 0755 root root
for name in "${RECEIVER_SCRIPTS[@]}" journal-cipher-cycle.sh journal_ciphertext.py; do
  ensure_file "$(src_of "$name")" "$LIBEXEC/$name" 0755 root root
done
for name in "${UNITS[@]}"; do
  ensure_file "$(src_of "$name")" "$UNITDIR/$name" 0644 root root
done

# --- step 5: verify, reload, report the exposure score ---------------------------------------------------------------
unit_paths=()
for name in "${UNITS[@]}"; do unit_paths+=("$UNITDIR/$name"); done
if ((apply)); then
  rooted=()
  for path in "${unit_paths[@]}"; do rooted+=("$ROOT$path"); done
  echo "systemd-analyze verify ${unit_paths[*]}"
  systemd-analyze verify "${rooted[@]}" || die "systemd-analyze verify failed; nothing was enabled or started"
  echo "ran: units verified"
  systemctl daemon-reload
  echo "ran: systemctl daemon-reload (nothing is enabled or started)"
  echo "systemd-analyze security catalyst-journal-cycle.service"
  systemd-analyze security catalyst-journal-cycle.service || echo "warning: the exposure score could not be read; judge it by hand"
else
  echo "would: systemd-analyze verify ${unit_paths[*]}"
  echo "would: systemctl daemon-reload (nothing is enabled or started)"
  echo "would: systemd-analyze security catalyst-journal-cycle.service (print the exposure score)"
fi

# --- what the operator does next -------------------------------------------------------------------------------------
cat <<EOF

NOT DONE BY THIS INSTALLER (it never creates or handles a private key, ssh_config or allowed-signers):

Step 3, the keys, owned by the service account, mode 0400, then the pinned configuration (README "Receiver journal-cycle timer"):
  ( umask 077 && ssh-keygen -q -t ed25519 -N '' -C $ACCOUNT-transport -f $CONF/transport-key )
  ( umask 077 && ssh-keygen -q -t ed25519 -N '' -C $ACCOUNT-signing -f $CONF/receiver-signing-key )
  chown $ACCOUNT:$ACCOUNT $CONF/transport-key $CONF/receiver-signing-key
  chmod 0400 $CONF/transport-key $CONF/receiver-signing-key
  chown root:$ACCOUNT $CONF/transport-key.pub $CONF/receiver-signing-key.pub
  chmod 0644 $CONF/transport-key.pub $CONF/receiver-signing-key.pub
  Create $CONF/ssh_config with the pinned aliases journal-source and journal-verifier (pinned host keys, IdentityFile
  $CONF/transport-key, IdentitiesOnly yes), and $CONF/allowed-signers; both root:$ACCOUNT, mode 0640.
  Enroll transport-key.pub on the source and the verifier, and receiver-signing-key.pub as the receiver signer.
  Edit $env_file: set CATALYST_JOURNAL_RESERVE_BYTES from the capacity estimate and check CATALYST_NOTIFY_CMD.
EOF
if [[ "$store" != "$DEFAULT_STORE" ]]; then
  cat <<EOF
  The store is not the default: the cycle unit writes only $DEFAULT_STORE. Add a drop-in before the first cycle:
    mkdir -p /etc/systemd/system/catalyst-journal-cycle.service.d
    printf '[Service]\nReadWritePaths=\nReadWritePaths=$store\n' >/etc/systemd/system/catalyst-journal-cycle.service.d/store.conf
    systemctl daemon-reload
EOF
fi
cat <<EOF

Steps 6 to 10, in this order, each read back on the host ($STATE is created by the unit's StateDirectory on first start):
  6. systemctl start catalyst-journal-receiver-alert@cycle_failed.service      # one real high alert; announce it as a drill
  7. (after the source binding is installed and the receiver and verifier are enrolled)
     systemctl start catalyst-journal-cycle.service
     systemctl show catalyst-journal-cycle.service -p Result -p ExecMainStatus
     stat -c %y $STATE/last-success
  8. touch -d '20 minutes ago' $STATE/last-success
     systemctl start catalyst-journal-deadman.service                          # one urgent alert; then run another cycle
  9. systemctl enable --now catalyst-journal-cycle.timer catalyst-journal-deadman.timer
     systemctl list-timers 'catalyst-journal-*'
 10. In an approved window point the journal-verifier alias at a closed port, confirm the cycle alert and that the
     source watermark does not advance, then restore the alias and confirm recovery.

EOF
if ((changes == 0)); then
  echo "result: unchanged (0 changes)"
elif ((apply)); then
  echo "result: applied $changes change(s)"
else
  echo "result: dry run, $changes action(s) would change the host; nothing was changed"
fi
