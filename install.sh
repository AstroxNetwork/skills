#!/bin/sh
set -eu

REPOSITORY=AstroxNetwork/holycrab-cli
VERSION=v0.10.5
SOURCE_REF=${HOLYCRAB_INSTALL_REF:-$VERSION}
SOURCE_DIR=${HOLYCRAB_INSTALL_SOURCE_DIR:-}
INSTALL_MCP=${HOLYCRAB_INSTALL_MCP-}
INSTALL_AGENTS=${HOLYCRAB_INSTALL_AGENTS-}
PREFIX=${HOLYCRAB_INSTALL_PREFIX:-"$HOME/.local"}
BIN_DIR="$PREFIX/bin"
LIB_DIR="$PREFIX/lib/holycrab"
TEMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/holycrab-install.XXXXXX")
BACKUP_DIR="$TEMP_DIR/backup"
INSTALL_LOCK_HELD=0
INSTALL_LOCK_DIR="$PREFIX/.holycrab-install.lock"
INSTALL_STARTED=0
INSTALL_COMPLETE=0
HAD_LIB=0
HAD_LAUNCHER=0
HAD_CODEX_SKILL=0
HAD_CLAUDE_SKILL=0
PATH_REG_KIND=none
PATH_REG_DIR="$BIN_DIR"
PATH_REG_PROFILE=
PATH_REG_ADDED=0
PATH_REG_ADDED_THIS_RUN=0
PREVIOUS_PATH_PROFILE=
SHA256_HOLYCRAB_CLI=ce732cda8548c77b53b513321fad5a52d5c695a02b04a9d5f45b240f302ab2fb
SHA256_CAPABILITIES=5010cb67f51645636ffb78419345ba25f1bca2a390709734a60b682fc9593074
SHA256_LAUNCHER=e3b4bce3b4b64d32ccefbbe50990c8bb100d9b88bb16cf5cbe821ef3856ef2f1
SHA256_SKILL=7bba4272b3011de02b8fa67f210ecc60d855e472a635548b4cf496564fbfac89
SHA256_OPENAI_YAML=dbd2fc02cf5625a67f6af88837ed208d8de63e85359dfc923d1c9d465f7557ad
SHA256_SEGNO=28c7d081ed0cf935e0411293a465efd4d500704072cdb039778a2ab8736190c7
SHA256_SEGNO_LICENSE=de6c85fccf5d52902aa13dfe2dc6d2a2a106fc3419ed438f3460f0d4b76a6935

progress() {
  if [ -t 2 ]; then printf '%s\n' "$1" >&2; fi
}

progress "[1/5] Checking Python and installation settings..."

command -v python3 >/dev/null 2>&1 || {
  echo "Python 3.10 or newer is required for HolyCrab." >&2
  exit 1
}
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' || {
  echo "Python 3.10 or newer is required for HolyCrab." >&2
  exit 1
}
python3 -c 'import re, sys; raise SystemExit(0 if re.fullmatch(r"(?:[0-9a-f]{40}|v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))", sys.argv[1]) else 1)' "$SOURCE_REF" || {
  echo "HOLYCRAB_INSTALL_REF must be a full commit hash or stable version tag; installation stopped." >&2
  exit 1
}

remove_managed_profile_block() {
  rollback_profile=$1
  python3 - "$rollback_profile" <<'PY'
import pathlib, sys
path = pathlib.Path(sys.argv[1])
try:
    text = path.read_text(encoding="utf-8")
except FileNotFoundError:
    raise SystemExit(0)
block = '\n# HolyCrab CLI\nexport PATH="$HOME/.local/bin:$PATH"\n'
if block in text:
    path.write_text(text.replace(block, '\n', 1), encoding="utf-8")
PY
}

persist_path() {
  if [ "$PREFIX" != "$HOME/.local" ]; then
    echo "Custom install prefix detected; add this directory to your shell PATH: $BIN_DIR"
    return
  fi

  if [ -n "$PREVIOUS_PATH_PROFILE" ] && [ -f "$PREVIOUS_PATH_PROFILE" ] \
    && grep -F 'export PATH="$HOME/.local/bin:$PATH"' "$PREVIOUS_PATH_PROFILE" >/dev/null 2>&1; then
    PATH_REG_KIND=shell-profile
    PATH_REG_PROFILE=$PREVIOUS_PATH_PROFILE
    PATH_REG_ADDED=1
    progress "PATH is already saved in $PREVIOUS_PATH_PROFILE."
    return
  fi
  PATH_REG_ADDED=0

  shell_name=$(basename "${SHELL:-sh}")
  case "$shell_name" in
    zsh) profile="$HOME/.zshrc" ;;
    bash)
      if [ "$(uname -s)" = "Darwin" ]; then
        profile="$HOME/.bash_profile"
      else
        profile="$HOME/.bashrc"
      fi
      ;;
    sh|dash|ksh) profile="$HOME/.profile" ;;
    *)
      echo "Could not select a profile for $shell_name; add this directory to PATH: $BIN_DIR"
      return
      ;;
  esac

  PATH_REG_KIND=shell-profile
  PATH_REG_PROFILE=$profile
  path_line='export PATH="$HOME/.local/bin:$PATH"'
  if [ -f "$profile" ] && grep -F "$path_line" "$profile" >/dev/null 2>&1; then
    progress "PATH is already saved in $profile."
    return
  fi
  if printf '\n# HolyCrab CLI\n%s\n' "$path_line" >> "$profile"; then
    PATH_REG_ADDED=1
    PATH_REG_ADDED_THIS_RUN=1
    progress "PATH saved in $profile."
  else
    echo "Warning: could not update $profile; add this directory to PATH: $BIN_DIR" >&2
  fi
}

cleanup() {
  cleanup_ok=1
  if [ "$INSTALL_STARTED" = "1" ] && [ "$INSTALL_COMPLETE" != "1" ]; then
    python3 - "$TEMP_DIR/holycrab_cli.py" "$BACKUP_DIR" "$PREFIX" "$INSTALL_AGENTS" <<'PY' || cleanup_ok=0
import importlib.util, pathlib, sys
spec = importlib.util.spec_from_file_location("holycrab_rollback", sys.argv[1])
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
cli.restore_installer_files(pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]),
    [a for a in sys.argv[4].split(",") if a != "none"])
PY
    if [ "$PATH_REG_ADDED_THIS_RUN" = "1" ] && [ -n "$PATH_REG_PROFILE" ]; then
      remove_managed_profile_block "$PATH_REG_PROFILE" || cleanup_ok=0
    fi
    if [ "$cleanup_ok" = "1" ]; then
      echo "HolyCrab installation failed; previous managed files were restored." >&2
    else
      echo "HolyCrab installation failed; recovery is incomplete. Backup retained: $BACKUP_DIR" >&2
    fi
  fi
  if [ "$INSTALL_LOCK_HELD" = "1" ]; then rmdir "$INSTALL_LOCK_DIR" || true; fi
  if [ "$cleanup_ok" = "1" ]; then rm -rf "$TEMP_DIR"; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 129' HUP
trap 'exit 143' TERM

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    python3 -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$1"
  fi
}

verify_sha256() {
  verify_file=$1
  verify_expected=$2
  verify_relative=$3
  verify_actual=$(sha256_file "$verify_file")
  if [ "$verify_actual" != "$verify_expected" ]; then
    echo "SHA-256 verification failed for $verify_relative; installation stopped." >&2
    exit 1
  fi
}

fetch() {
  fetch_relative=$1
  fetch_destination=$2
  fetch_sha256=$3
  if [ "$fetch_relative" = "holycrab/scripts/holycrab_cli.py" ]; then
    progress "[2/5] Downloading and verifying installation files..."
  fi
  if [ -n "$SOURCE_DIR" ]; then
    cp "$SOURCE_DIR/$fetch_relative" "$fetch_destination"
  else
    command -v curl >/dev/null 2>&1 || {
      echo "curl is required to install HolyCrab." >&2
      exit 1
    }
    curl -fsSL "https://raw.githubusercontent.com/$REPOSITORY/$SOURCE_REF/$fetch_relative" -o "$fetch_destination"
  fi
  verify_sha256 "$fetch_destination" "$fetch_sha256" "$fetch_relative"
}

fetch "holycrab/scripts/holycrab_cli.py" "$TEMP_DIR/holycrab_cli.py" "$SHA256_HOLYCRAB_CLI"
fetch "holycrab/references/capabilities.json" "$TEMP_DIR/capabilities.json" "$SHA256_CAPABILITIES"
fetch "bin/holycrab" "$TEMP_DIR/holycrab" "$SHA256_LAUNCHER"
fetch "holycrab/SKILL.md" "$TEMP_DIR/SKILL.md" "$SHA256_SKILL"
fetch "holycrab/agents/openai.yaml" "$TEMP_DIR/openai.yaml" "$SHA256_OPENAI_YAML"
fetch "holycrab/scripts/vendor/segno-1.6.6-py3-none-any.whl" "$TEMP_DIR/segno.whl" "$SHA256_SEGNO"
fetch "holycrab/scripts/vendor/LICENSE.segno" "$TEMP_DIR/LICENSE.segno" "$SHA256_SEGNO_LICENSE"
# BEGIN GENERATED RUNTIME DOWNLOADS
fetch "runtime-files.json" "$TEMP_DIR/runtime-files.json" "3251fd94030ecbba144426fad44b5cb9ffc05fe137dfa2716d376e818d66332b"
mkdir -p "$TEMP_DIR/holycrab_runtime"
mkdir -p "$TEMP_DIR/references/creative"
mkdir -p "$TEMP_DIR/references/creative/h3"
mkdir -p "$TEMP_DIR/references/creative/seedance"
fetch "holycrab/scripts/holycrab_runtime/__init__.py" "$TEMP_DIR/holycrab_runtime/__init__.py" "a957b310045f02b36e31a8fd60f5a3808b0838b59fd353c2a5318d0cceeb2ffe"
fetch "holycrab/scripts/holycrab_runtime/capabilities.py" "$TEMP_DIR/holycrab_runtime/capabilities.py" "d728c2f40a93c469d83a1ee54cd5c659f7f2e2f0c75ffb98d51883581db1fcda"
fetch "holycrab/scripts/holycrab_runtime/cli.py" "$TEMP_DIR/holycrab_runtime/cli.py" "d018de5c44165f41dd12cb9c612a057fd641013a092f31f1fe19c0d6c93c3439"
fetch "holycrab/scripts/holycrab_runtime/exports.py" "$TEMP_DIR/holycrab_runtime/exports.py" "d0dcf10cb10a719b2d8a5d32510c3a20608d5dd88fb14a4225d2d51d23c4a7c6"
fetch "holycrab/scripts/holycrab_runtime/generation.py" "$TEMP_DIR/holycrab_runtime/generation.py" "0795616fd902e88a81472f732e6b20ba15e0181829c27a94c7815bc455751a1e"
fetch "holycrab/scripts/holycrab_runtime/library.py" "$TEMP_DIR/holycrab_runtime/library.py" "e98f665d8fd04d94dfec474828cf423fb3c5f98dce142e31eb21b6677c0f3e8b"
fetch "holycrab/scripts/holycrab_runtime/lifecycle.py" "$TEMP_DIR/holycrab_runtime/lifecycle.py" "129a0661c5a0469e2a65c581841f4bf68ec508dd70d6925bcdd4b3fa327f10df"
fetch "holycrab/scripts/holycrab_runtime/mcp.py" "$TEMP_DIR/holycrab_runtime/mcp.py" "bce1248d8b113d4e0f0cb0449c1a7c3887edb7f93130511dd5b0c4dd5a3e59ef"
fetch "holycrab/scripts/holycrab_runtime/presentation.py" "$TEMP_DIR/holycrab_runtime/presentation.py" "c5fbdc9cc7f14de3fd3a6f7130c91d478443640b6556038cf67617b20be07095"
fetch "holycrab/scripts/holycrab_runtime/real_human.py" "$TEMP_DIR/holycrab_runtime/real_human.py" "e16b0ff8889ec4e545d47cd724a3a305d311d9efbe2420843985c62819854d76"
fetch "holycrab/scripts/holycrab_runtime/results.py" "$TEMP_DIR/holycrab_runtime/results.py" "055db3eea86acdaf5192f0817bac611f0962b88879254ba5feca357131f57238"
fetch "holycrab/scripts/holycrab_runtime/settings.py" "$TEMP_DIR/holycrab_runtime/settings.py" "2668271166aaefa5cbc53dc20fd79abf60ae310971319ef8127f2a6d51ed0fab"
fetch "holycrab/scripts/holycrab_runtime/state.py" "$TEMP_DIR/holycrab_runtime/state.py" "c87236d05ecdcefa64249aa3cf3fa4003918a887751f5469386531fefa330946"
fetch "holycrab/scripts/holycrab_runtime/tasks.py" "$TEMP_DIR/holycrab_runtime/tasks.py" "ef527ad225adde997d9142671ec99ef71e878fe3561a1d7dfefdbe454e679f3a"
fetch "holycrab/scripts/holycrab_runtime/transport.py" "$TEMP_DIR/holycrab_runtime/transport.py" "0020469744a96b96959e1df42e7234b964909a90388ba165234cd380e81ca432"
fetch "holycrab/scripts/holycrab_runtime/uploads.py" "$TEMP_DIR/holycrab_runtime/uploads.py" "4a1c21aa5df008841d1e0425991800ff36ed219ca82284f05deaadf8b0b79cc5"
fetch "holycrab/scripts/holycrab_runtime/downloads.py" "$TEMP_DIR/holycrab_runtime/downloads.py" "627526344861f75788fc4dbf18f122f468fd9e2613c45593a9e3b091a866f330"
fetch "holycrab/scripts/holycrab_runtime/media.py" "$TEMP_DIR/holycrab_runtime/media.py" "eb15a22314ba1be354b47eddfcc66884e8deb9379cfd6feedd7259740acdf6bd"
fetch "holycrab/scripts/holycrab_runtime/skills.py" "$TEMP_DIR/holycrab_runtime/skills.py" "c704273a473ca17a599d63e452cf56ffb11ca2cf92fc0b54caae93db2278900e"
fetch "holycrab/scripts/holycrab_runtime/workflows.py" "$TEMP_DIR/holycrab_runtime/workflows.py" "fb814e4d80ce46b8f84bcbfa85437d5a0fdd33f1631a8b52577866b6b53887bf"
fetch "holycrab/references/creative/SOURCES.md" "$TEMP_DIR/references/creative/SOURCES.md" "c3410ef2b72003d9f6bfe0ca5d07d6afa91f0352aa21f27c6e9b672b5f33c814"
fetch "holycrab/references/creative/audio.md" "$TEMP_DIR/references/creative/audio.md" "143538be9de62fb6bcd5c897008531ea9ee017cf530ee81d9065fcdaab213a2f"
fetch "holycrab/references/creative/catalog.json" "$TEMP_DIR/references/creative/catalog.json" "6c8186de8489c55e5d3e845f1dcbb013d70c9a36a39a9489fc16024a9cbeded9"
fetch "holycrab/references/creative/composition.md" "$TEMP_DIR/references/creative/composition.md" "6abb8c32e9c4cae7365774b397860374c98117c1b2746abaeedb1230acf706df"
fetch "holycrab/references/creative/execution.md" "$TEMP_DIR/references/creative/execution.md" "56a232e01c5034287202e84981653108398647802308d7dc3f76e163ded10bc4"
fetch "holycrab/references/creative/h3.md" "$TEMP_DIR/references/creative/h3.md" "edbebbf73281c90f65518d68e1a9bb27f1ec10bd520f34dea6b81cba812cccb2"
fetch "holycrab/references/creative/h3/base-en.txt" "$TEMP_DIR/references/creative/h3/base-en.txt" "2cfebc096a6e08370f288d468d90b60f7f9bcb938f94bf090816e910e48e75fc"
fetch "holycrab/references/creative/h3/ref-en.txt" "$TEMP_DIR/references/creative/h3/ref-en.txt" "1e574f356716ad55612247ffb7bbccbcdb484ad96599d63c7dca1af186b1fab7"
fetch "holycrab/references/creative/image.md" "$TEMP_DIR/references/creative/image.md" "c06a3a46a303fd52833fd7a7ba85face5c6376894774eafb594a15e480bc9f38"
fetch "holycrab/references/creative/seedance.md" "$TEMP_DIR/references/creative/seedance.md" "9866ad48dc47f11ae5b9eda91fe7b68e15012b09cb72b2157dd82702a864e909"
fetch "holycrab/references/creative/seedance/advanced-techniques.md" "$TEMP_DIR/references/creative/seedance/advanced-techniques.md" "ba96d48c29eb211328894b885e091137a874ea0b71bff6dd49c822340ed0d54a"
fetch "holycrab/references/creative/seedance/checklist-and-limits.md" "$TEMP_DIR/references/creative/seedance/checklist-and-limits.md" "3540f755158839fd74f68558eb5a25865b9f897c9076a91ede55572e4b488f56"
fetch "holycrab/references/creative/seedance/editing-and-extension.md" "$TEMP_DIR/references/creative/seedance/editing-and-extension.md" "7aa000ebc123da8696e9f843725d4f38fa218221783702b1a1996a64eb87e8b4"
fetch "holycrab/references/creative/seedance/long-video-and-timing.md" "$TEMP_DIR/references/creative/seedance/long-video-and-timing.md" "3234541b0927f62373692c93bc30e4c53d1abec2b16cf6a1d4d8efc7b780bbfd"
fetch "holycrab/references/creative/seedance/multi-reference.md" "$TEMP_DIR/references/creative/seedance/multi-reference.md" "f0acf5b0d651b5bab2d4104f4f198df71fbc90ef349742f28cc1a681b2e4f070"
fetch "holycrab/references/creative/video.md" "$TEMP_DIR/references/creative/video.md" "9d5f55e056201cab3d0d4cca3b75e03afde0814dda5c0c185b270fc304f871a2"
fetch "holycrab/references/creative/workflows.md" "$TEMP_DIR/references/creative/workflows.md" "2b613be0dfd7bde015a7c29d541a3db9ccbee26eb175813aea818e9d0916d9d0"
# END GENERATED RUNTIME DOWNLOADS
mkdir -p "$PREFIX"
if ! mkdir "$INSTALL_LOCK_DIR" 2>/dev/null; then
  echo "Another install or uninstall holds $INSTALL_LOCK_DIR. Check that operation before recovering an abandoned lock." >&2
  exit 1
fi
INSTALL_LOCK_HELD=1
settings=$(python3 - "$TEMP_DIR/holycrab_cli.py" "$LIB_DIR/installation.json" "$PREFIX" "$INSTALL_AGENTS" "$INSTALL_MCP" <<'PY'
import importlib.util, pathlib, sys
spec = importlib.util.spec_from_file_location("holycrab_settings", sys.argv[1])
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
settings = cli.installer_settings(cli.read_json_file(pathlib.Path(sys.argv[2]), {}), *sys.argv[3:])
from holycrab_runtime.lifecycle import check_skill_conflicts
check_skill_conflicts(cli.read_json_file(pathlib.Path(sys.argv[2]), {}), settings["agents"], pathlib.Path(sys.argv[1]).parent / "runtime-files.json")
print(settings["agents"] + ":" + settings["mcp"])
PY
)
INSTALL_AGENTS=${settings%:*}
INSTALL_MCP=${settings##*:}
mkdir -p "$BACKUP_DIR"
if [ -f "$LIB_DIR/installation.json" ] && PREVIOUS_PATH_PROFILE=$(python3 - "$LIB_DIR/installation.json" "$BIN_DIR" "$HOME" <<'PY'
import json, pathlib, sys
try:
    value = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
    registration = value.get("pathRegistration", {})
    profile = pathlib.Path(registration.get("profile", "")).expanduser().resolve()
    home = pathlib.Path(sys.argv[3]).expanduser().resolve()
    matches = (
        registration.get("addedByInstaller") is True
        and registration.get("kind") == "shell-profile"
        and pathlib.Path(registration.get("directory", "")).expanduser().resolve()
        == pathlib.Path(sys.argv[2]).expanduser().resolve()
        and profile in {(home / name).resolve() for name in (".zshrc", ".bashrc", ".bash_profile", ".profile")}
    )
except (OSError, ValueError, TypeError):
    matches = False
if matches:
    print(profile)
raise SystemExit(0 if matches else 1)
PY
); then
  PATH_REG_ADDED=1
fi
if [ -d "$LIB_DIR" ]; then cp -R "$LIB_DIR" "$BACKUP_DIR/lib"; HAD_LIB=1; fi
if [ -f "$BIN_DIR/holycrab" ]; then cp "$BIN_DIR/holycrab" "$BACKUP_DIR/holycrab"; HAD_LAUNCHER=1; fi
if [ -d "$HOME/.agents/skills/holycrab" ]; then cp -R "$HOME/.agents/skills/holycrab" "$BACKUP_DIR/codex-skill"; HAD_CODEX_SKILL=1; fi
if [ -d "$HOME/.claude/skills/holycrab" ]; then cp -R "$HOME/.claude/skills/holycrab" "$BACKUP_DIR/claude-skill"; HAD_CLAUDE_SKILL=1; fi
progress "[3/5] Installing verified program files and configuring PATH..."
INSTALL_STARTED=1
mkdir -p "$BIN_DIR" "$LIB_DIR/references" "$LIB_DIR/vendor"
install -m 755 "$TEMP_DIR/holycrab_cli.py" "$LIB_DIR/holycrab_cli.py"
install -m 644 "$TEMP_DIR/capabilities.json" "$LIB_DIR/references/capabilities.json"
install -m 755 "$TEMP_DIR/holycrab" "$BIN_DIR/holycrab"
install -m 644 "$TEMP_DIR/segno.whl" "$LIB_DIR/vendor/segno-1.6.6-py3-none-any.whl"
install -m 644 "$TEMP_DIR/LICENSE.segno" "$LIB_DIR/vendor/LICENSE.segno"

# BEGIN GENERATED RUNTIME INSTALL
mkdir -p "$LIB_DIR/holycrab_runtime"
mkdir -p "$LIB_DIR/references/creative"
mkdir -p "$LIB_DIR/references/creative/h3"
mkdir -p "$LIB_DIR/references/creative/seedance"
install -m 644 "$TEMP_DIR/runtime-files.json" "$LIB_DIR/runtime-files.json"
install -m 644 "$TEMP_DIR/holycrab_runtime/__init__.py" "$LIB_DIR/holycrab_runtime/__init__.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/capabilities.py" "$LIB_DIR/holycrab_runtime/capabilities.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/cli.py" "$LIB_DIR/holycrab_runtime/cli.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/exports.py" "$LIB_DIR/holycrab_runtime/exports.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/generation.py" "$LIB_DIR/holycrab_runtime/generation.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/library.py" "$LIB_DIR/holycrab_runtime/library.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/lifecycle.py" "$LIB_DIR/holycrab_runtime/lifecycle.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/mcp.py" "$LIB_DIR/holycrab_runtime/mcp.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/presentation.py" "$LIB_DIR/holycrab_runtime/presentation.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/real_human.py" "$LIB_DIR/holycrab_runtime/real_human.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/results.py" "$LIB_DIR/holycrab_runtime/results.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/settings.py" "$LIB_DIR/holycrab_runtime/settings.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/state.py" "$LIB_DIR/holycrab_runtime/state.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/tasks.py" "$LIB_DIR/holycrab_runtime/tasks.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/transport.py" "$LIB_DIR/holycrab_runtime/transport.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/uploads.py" "$LIB_DIR/holycrab_runtime/uploads.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/downloads.py" "$LIB_DIR/holycrab_runtime/downloads.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/media.py" "$LIB_DIR/holycrab_runtime/media.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/skills.py" "$LIB_DIR/holycrab_runtime/skills.py"
install -m 644 "$TEMP_DIR/holycrab_runtime/workflows.py" "$LIB_DIR/holycrab_runtime/workflows.py"
install -m 644 "$TEMP_DIR/references/creative/SOURCES.md" "$LIB_DIR/references/creative/SOURCES.md"
install -m 644 "$TEMP_DIR/references/creative/audio.md" "$LIB_DIR/references/creative/audio.md"
install -m 644 "$TEMP_DIR/references/creative/catalog.json" "$LIB_DIR/references/creative/catalog.json"
install -m 644 "$TEMP_DIR/references/creative/composition.md" "$LIB_DIR/references/creative/composition.md"
install -m 644 "$TEMP_DIR/references/creative/execution.md" "$LIB_DIR/references/creative/execution.md"
install -m 644 "$TEMP_DIR/references/creative/h3.md" "$LIB_DIR/references/creative/h3.md"
install -m 644 "$TEMP_DIR/references/creative/h3/base-en.txt" "$LIB_DIR/references/creative/h3/base-en.txt"
install -m 644 "$TEMP_DIR/references/creative/h3/ref-en.txt" "$LIB_DIR/references/creative/h3/ref-en.txt"
install -m 644 "$TEMP_DIR/references/creative/image.md" "$LIB_DIR/references/creative/image.md"
install -m 644 "$TEMP_DIR/references/creative/seedance.md" "$LIB_DIR/references/creative/seedance.md"
install -m 644 "$TEMP_DIR/references/creative/seedance/advanced-techniques.md" "$LIB_DIR/references/creative/seedance/advanced-techniques.md"
install -m 644 "$TEMP_DIR/references/creative/seedance/checklist-and-limits.md" "$LIB_DIR/references/creative/seedance/checklist-and-limits.md"
install -m 644 "$TEMP_DIR/references/creative/seedance/editing-and-extension.md" "$LIB_DIR/references/creative/seedance/editing-and-extension.md"
install -m 644 "$TEMP_DIR/references/creative/seedance/long-video-and-timing.md" "$LIB_DIR/references/creative/seedance/long-video-and-timing.md"
install -m 644 "$TEMP_DIR/references/creative/seedance/multi-reference.md" "$LIB_DIR/references/creative/seedance/multi-reference.md"
install -m 644 "$TEMP_DIR/references/creative/video.md" "$LIB_DIR/references/creative/video.md"
install -m 644 "$TEMP_DIR/references/creative/workflows.md" "$LIB_DIR/references/creative/workflows.md"
# END GENERATED RUNTIME INSTALL

python3 - "$TEMP_DIR/holycrab_cli.py" "$LIB_DIR" <<'PYCACHE'
import importlib.util, pathlib, sys
spec = importlib.util.spec_from_file_location("holycrab_cache", sys.argv[1])
cli = importlib.util.module_from_spec(spec); spec.loader.exec_module(cli)
cli.prepare_runtime_imports(pathlib.Path(sys.argv[2]))
PYCACHE

persist_path

python3 - "$LIB_DIR/installation.json" "$PREFIX" "$INSTALL_AGENTS" "$INSTALL_MCP" \
  "$SHA256_HOLYCRAB_CLI" "$SHA256_CAPABILITIES" "$SHA256_SEGNO" "$SHA256_SEGNO_LICENSE" "$SHA256_LAUNCHER" \
  "$SHA256_SKILL" "$SHA256_OPENAI_YAML" "$PATH_REG_KIND" "$PATH_REG_DIR" "$PATH_REG_PROFILE" "$PATH_REG_ADDED" "$VERSION" <<'PY'
import json, os, pathlib, sys, tempfile
target, prefix, agents, mcp, cli, capabilities, segno, license_hash, launcher, skill, openai, path_kind, path_dir, path_profile, path_added, version = sys.argv[1:]
selected = [item for item in agents.split(",") if item and item != "none"]
core = [
    {"path": "holycrab_cli.py", "sha256": cli},
    {"path": "references/capabilities.json", "sha256": capabilities},
    {"path": "vendor/segno-1.6.6-py3-none-any.whl", "sha256": segno},
    {"path": "vendor/LICENSE.segno", "sha256": license_hash},
    {"path": "../../bin/holycrab", "sha256": launcher},
]
skill_roots = {"codex": pathlib.Path.home() / ".agents/skills/holycrab",
               "claude": pathlib.Path.home() / ".claude/skills/holycrab"}
for agent in selected:
    root = skill_roots.get(agent)
    if root is not None:
        core.extend([
            {"path": str(root / "SKILL.md"), "sha256": skill},
            {"path": str(root / "references/capabilities.json"), "sha256": capabilities},
            {"path": str(root / "agents/openai.yaml"), "sha256": openai},
        ])
value = {
    "schemaVersion": 3,
    "managedBy": "holycrab-installer",
    "version": version.removeprefix("v"),
    "prefix": prefix,
    "agents": selected,
    "mcp": mcp == "1",
    "coreFiles": core,
    "pathRegistration": {
        "kind": path_kind,
        "directory": path_dir,
        "profile": path_profile or None,
        "addedByInstaller": path_added == "1",
    },
}
path = pathlib.Path(target)
release_manifest = json.loads((path.parent / "runtime-files.json").read_text())
core.extend({"path": row["target"], "sha256": row["sha256"]} for row in release_manifest["files"] if row["kind"] == "runtime" and not row.get("legacyVariable"))
for agent in selected:
    core.extend({"path": str(skill_roots[agent] / row["target"]), "sha256": row["sha256"]} for row in release_manifest["files"] if row["target"].startswith("references/creative/"))
core.append({"path": "runtime-files.json", "sha256": __import__("hashlib").sha256((path.parent / "runtime-files.json").read_bytes()).hexdigest()})
fd, temporary = tempfile.mkstemp(prefix=".installation.", suffix=".tmp", dir=path.parent)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
finally:
    try: os.unlink(temporary)
    except FileNotFoundError: pass
PY

install_skill() {
  skill_destination=$1
  mkdir -p "$skill_destination/references" "$skill_destination/agents"
  install -m 644 "$TEMP_DIR/SKILL.md" "$skill_destination/SKILL.md"
  install -m 644 "$TEMP_DIR/capabilities.json" "$skill_destination/references/capabilities.json"
  install -m 644 "$TEMP_DIR/openai.yaml" "$skill_destination/agents/openai.yaml"
  cp -R "$LIB_DIR/references/creative" "$skill_destination/references/"

}

progress "[4/5] Configuring the selected Agents..."
case ",$INSTALL_AGENTS," in
  *,codex,*) install_skill "$HOME/.agents/skills/holycrab" ;;
esac
case ",$INSTALL_AGENTS," in
  *,claude,*) install_skill "$HOME/.claude/skills/holycrab" ;;
esac

repair_or_add_mcp() {
  mcp_agent=$1
  python3 - "$LIB_DIR/holycrab_cli.py" "$mcp_agent" "$BIN_DIR/holycrab" "$BACKUP_DIR/lib/installation.json" <<'PY'
import importlib.util, sys
script, agent, command, previous = sys.argv[1:]
spec = importlib.util.spec_from_file_location("holycrab_installer", script)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
cli.register_installer_mcp(agent, None, command, ["mcp", "serve"], previous,
                         str(__import__("pathlib").Path(previous).parent.parent / "mcp-transaction.json"))
PY
}

if [ "$INSTALL_MCP" = "1" ]; then
  case ",$INSTALL_AGENTS," in
    *,codex,*)
        if ! repair_or_add_mcp codex; then
          echo "Codex connection recovery failed; rolling back installation." >&2
          exit 1
        fi
      ;;
  esac
  case ",$INSTALL_AGENTS," in
    *,claude,*)
        if ! repair_or_add_mcp claude; then
          echo "Claude connection recovery failed; rolling back installation." >&2
          exit 1
        fi
      ;;
  esac
fi

python3 - "$LIB_DIR/holycrab_cli.py" "$BACKUP_DIR/lib/installation.json" "$BACKUP_DIR/mcp-transaction.json" <<'PYFINAL'
import importlib.util, sys
spec=importlib.util.spec_from_file_location("holycrab_finalize", sys.argv[1])
cli=importlib.util.module_from_spec(spec); spec.loader.exec_module(cli)
cli.finalize_installation(sys.argv[2], sys.argv[3])
PYFINAL

progress "[5/5] Verifying the installed CLI version and local health..."
PATH="$BIN_DIR:$PATH"
export PATH
installed_version=$(HOLYCRAB_NO_UPDATE_CHECK=1 "$BIN_DIR/holycrab" --version)
if [ "$installed_version" != "holycrab ${VERSION#v}" ]; then
  echo "Installed CLI version does not match $VERSION; installation stopped." >&2
  exit 1
fi
doctor_report=$(HOLYCRAB_NO_UPDATE_CHECK=1 "$BIN_DIR/holycrab" doctor --json) || true
if ! printf '%s\n' "$doctor_report" | python3 -c 'import json,sys; r=json.load(sys.stdin); raise SystemExit(0 if r.get("runtimeOk") else 1)'; then
  echo "Installed runtime failed verification; installation stopped." >&2
  exit 1
fi
if ! printf '%s\n' "$doctor_report" | python3 -c 'import json,sys; raise SystemExit(0 if json.load(sys.stdin).get("ok") else 1)'; then
  echo "Program installed, but existing local records need attention. Run holycrab doctor; preserve the records." >&2
fi
onboarding_summary=$(printf '%s\n' "$doctor_report" | python3 -c '
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("holycrab_installer", sys.argv[1])
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
print(cli.format_onboarding(json.load(sys.stdin)["onboarding"], installed=True, upgrading=sys.argv[2] == "1"))
' "$LIB_DIR/holycrab_cli.py" "$HAD_LIB")
INSTALL_COMPLETE=1
printf '\n%s\n' "$onboarding_summary"
printf '\nInstalled command:\n  %s\n' "$BIN_DIR/holycrab"
printf '\nIf holycrab is not found in this terminal, run:\n  export PATH="%s:$PATH"\n' "$BIN_DIR"
