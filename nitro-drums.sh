#!/bin/bash
# Starts Hydrogen for the Alesis Nitro and gives its audio thread real-time priority,
# so a busy CPU can't make the sound cut out. "--boost" only applies the priority.
boost() {
    for _ in $(seq 60); do
        pid=$(ps -eo pid=,args= | awk '$2 == "/app/bin/hydrogen" {print $1; exit}')
        tid=$([ -n "$pid" ] && ps -L -o tid=,comm= -p "$pid" | awk '/data-loop/ {print $1; exit}')
        if [ -n "$tid" ]; then
            prlimit --rttime=200000:200000 --pid "$pid"     # RealtimeKit insists on this limit
            busctl --system call org.freedesktop.RealtimeKit1 /org/freedesktop/RealtimeKit1 \
                org.freedesktop.RealtimeKit1 MakeThreadRealtimeWithPID ttu "$pid" "$tid" 15
            return
        fi
        sleep 0.5
    done
    return 1
}
[ "$1" = "--boost" ] && { boost; exit; }
boost &
exec flatpak run org.hydrogenmusic.Hydrogen --nosplash --kit NitroRock
