#!/bin/bash
# BeeOne Cloud: a service of the clients stack with the client apps of the volume /home/frappe/client-apps (T-2742).
#   run.sh hup  <command…>   gunicorn: on an update of the client apps — graceful reload (HUP: new workers take the new
#                            code, the running requests end on the old one); nobody's request is cut
#   run.sh term <command…>   bench worker / schedule: the command is stopped (TERM: a worker ends its current job) and
#                            started again on the new code; the container keeps running
# The provisioner updates one client app at a time (POST /apps/<app>/update) and touches client-apps/reload.
set -uo pipefail
CA=/home/frappe/client-apps
APPS=/home/frappe/frappe-bench/apps
mode=$1
shift

link_apps() {
    # apps/<app> → the current version of every client app of the volume (an app baked into the image is left alone)
    for p in "$CA"/py/*; do
        [ -e "$p" ] || continue
        a=$(basename "$p")
        [ -d "$APPS/$a" ] && [ ! -L "$APPS/$a" ] && continue
        ln -sfn "$CA/$a" "$APPS/$a"
    done
}

# on every change of client-apps/reload: $1 (a function) is called
watch_reload() {
    local last now
    last=$(stat -c %Y "$CA/reload" 2>/dev/null || echo 0)
    while sleep 3; do
        now=$(stat -c %Y "$CA/reload" 2>/dev/null || echo 0)
        [ "$now" = "$last" ] && continue
        last=$now
        link_apps
        "$1"
    done
}

# the package directory must exist before Python starts: a path missing at start is never looked at again (forked
# gunicorn workers inherit that), even after the provisioner adds an app
mkdir -p "$CA/py"
link_apps

if [ "$mode" = hup ]; then
    pid=$$
    hup() { kill -HUP "$pid"; }
    watch_reload hup &
    exec "$@"
fi

# term: this script stays PID 1 (a Python PID 1 without a handler ignores TERM) and restarts the command itself
child=
stopping=
trap 'stopping=1; [ -n "$child" ] && kill -TERM "$child" 2>/dev/null' TERM INT
# the watcher runs in a subshell: it learns the current command from a file
PIDFILE=/tmp/run-sh-child.pid
restart_child() { kill -TERM "$(cat "$PIDFILE" 2>/dev/null)" 2>/dev/null; }
watch_reload restart_child &
watcher=$!
while :; do
    "$@" &
    child=$!
    echo "$child" > "$PIDFILE"
    # wait returns early when a trapped signal arrives: wait again until the command has ended
    while kill -0 "$child" 2>/dev/null; do wait "$child"; done
    [ -n "$stopping" ] && break
    echo "run.sh: restarting $* on the new client apps" >&2
    sleep 1
done
kill "$watcher" 2>/dev/null
