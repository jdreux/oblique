#!/usr/bin/env bash
# Gate 3 of the rework, "Engine": one PASS or FAIL line per check; exits 1 if any fails.
#
#   tools/gate3.sh          in a container, a few minutes: bench at 640x360, a 60 s headless soak
#   tools/gate3.sh --mac    on the Mac, about half an hour: bench at 1920x1080, a 20 minute soak of Umbra
#                           with a window and music, which also fails on uneven frames
#
# Run it from anywhere, with the project's virtual environment active. PYTHON picks another
# interpreter. The p99 line says NOT MEASURED unless the bench ran at 1920x1080 on a GPU.
set -u

cd "$(dirname "$0")/.." || exit 2
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}" OBLIQUE_REQUIRE_GPU=1
PYTHON=${PYTHON:-python}

case "$*" in
"")
    export LIBGL_ALWAYS_SOFTWARE=1
    size=640x360 frames=20
    soak=(--minutes 1 --size 320x180 --reload-every 5 --headless)
    ;;
--mac)
    size=1920x1080 frames=300
    soak=(--minutes 20 --size 1920x1080 --reload-every 60)
    ;;
*)
    echo "usage: tools/gate3.sh [--mac]" >&2
    exit 2
    ;;
esac
logs=$(mktemp -d)
failed=0

pass() { echo "PASS  $1"; }
fail() {
    echo "FAIL  $1  ($2)"
    failed=1
}

# One check at a time, so that none distorts the timing of another.
if "$PYTHON" -m oblique.cli bench --suite --size "$size" --frames "$frames" --output "$logs/bench.json" \
    >"$logs/bench.log" 2>&1; then
    # Prints the patches that made GL objects, the patches over 16.7 ms and the renderer, one per line.
    {
        read -r allocating
        read -r slow
        read -r renderer
    } < <("$PYTHON" - "$logs/bench.json" <<'PY'
import json, sys

runs = json.load(open(sys.argv[1]))["patches"]
print(" ".join(name for name, run in runs.items() if run["gl_objects_per_frame"] != 0) or "-")
print(", ".join(f"{name} {run['frame_ms']['p99']} ms" for name, run in runs.items() if run["frame_ms"]["p99"] >= 16.7) or "-")
print(next(iter(runs.values()))["renderer"])
PY
    )
    name="bench suite: a warmed-up frame creates no GL objects"
    if [[ $allocating == - ]]; then pass "$name"; else fail "$name" "$allocating; $logs/bench.json"; fi
    name="bench suite: p99 frame time under 16.7 ms at 1920x1080"
    if [[ $renderer =~ llvmpipe|softpipe|SwiftShader ]]; then
        echo "NOT MEASURED  $name  (software renderer: $renderer)"
    elif [[ $size != 1920x1080 ]]; then
        echo "NOT MEASURED  $name  (ran at $size; use --mac)"
    elif [[ $slow == - ]]; then
        pass "$name ($renderer)"
    else
        fail "$name" "$slow; $logs/bench.json"
    fi
else
    fail "bench suite runs" "log: $logs/bench.log"
fi

# A skipped or deselected-to-nothing check has not passed either.
check() {
    local name=$1 log="$logs/$2.log" status=0 summary
    shift 2
    "$PYTHON" -m pytest --extended -q -p no:cacheprovider -p no:randomly "$@" >"$log" 2>&1 || status=$?
    summary=$(tail -n 1 "$log")
    if [[ $status -eq 0 && $summary == *" passed"* && $summary != *skipped* ]]; then
        pass "$name"
    else
        fail "$name" "$*; log: $log"
    fi
}

check "100 reloads leave the targets as they were" reloads tests/test_reload.py -k 100_reloads
check "a patch that throws keeps the last good picture" faulty tests/core/test_runner.py \
    -k "faulty_reference or keep_the_last_good_picture"

name="soak of Umbra (${soak[*]})"
if "$PYTHON" tools/soak.py --patch projects.umbra.patch "${soak[@]}" --output "$logs/soak" 2>&1 | tee "$logs/soak.log" |
    grep --line-buffered -E "^ *[0-9]+ s  " >&2; [[ ${PIPESTATUS[0]} -eq 0 ]]; then
    pass "$name"
else
    grep -E "^(FAIL|error)" "$logs/soak.log" || tail -n 5 "$logs/soak.log"
    fail "$name" "results: $logs/soak"
fi

echo "Results and logs: $logs"
exit "$failed"
