#!/usr/bin/env bash
# Grant user namespaces to ONE browser program, the same way Ubuntu's own firefox AppArmor profile
# does (flags=(unconfined) + userns). This ENABLES Firefox's namespace sandbox layer on hosts that
# set kernel.apparmor_restrict_unprivileged_userns=1; it does not relax anything else.
#   install-apparmor-profile.sh <browser-program>
# Works for Brizo and, in the preflight, for Mozilla's Firefox: the program names are taken from
# the path. "<name>-bin" is the same browser without its launcher.
set -euo pipefail
[ -x "${1:?usage: install-apparmor-profile.sh <browser-program>}" ] || { echo "::error::$1 is not a program"; exit 1; }
APP="$(cd "$(dirname "$1")" && pwd -P)"
NAME="$(basename "$1")"
PROFILE=/etc/apparmor.d/brizo-test-build
sudo tee "$PROFILE" >/dev/null <<PROF
abi <abi/4.0>,
include <tunables/global>
profile brizo-test-build "${APP}/{${NAME},${NAME}-bin,glxtest,vaapitest,pingsender}" flags=(unconfined) {
  userns,
}
PROF
sudo apparmor_parser -r "$PROFILE"
echo "AppArmor profile loaded for ${APP}/${NAME}"
