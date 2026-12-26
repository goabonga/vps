#!/bin/sh
# Chooses the settings of Alertmanager: the ones with the emails once their Secret is there, or
# off.yaml. It says why they are refused to nobody: the reason could show an address.
#   start  chooses them, then becomes Alertmanager with the other arguments
#   check  is the probe: has Alertmanager read them again when they changed, and says whether it
#          answers
set -u

# Succeeds when there is something new.
choose() {
  wanted=/config/off.yaml
  [ -s /email/alertmanager.yaml ] && wanted=/email/alertmanager.yaml
  cmp -s "$wanted" /run/alertmanager/seen && return 1
  cat "$wanted" > /run/alertmanager/seen
  if ! amtool check-config "$wanted" > /dev/null 2>&1; then
    echo "the settings of the emails are not valid: no email is sent" > /proc/1/fd/2
    wanted=/config/off.yaml
  fi
  cat "$wanted" > /run/alertmanager/alertmanager.yaml
}

case "$1" in
  start)
    shift
    choose
    exec alertmanager "$@"
    ;;
  check)
    choose && kill -HUP 1
    nc -z -w 5 127.0.0.1 9093
    ;;
esac
