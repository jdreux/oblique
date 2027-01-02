#!/usr/bin/env bash
# Gate 1 of the rework, "True time": one PASS or FAIL line per check; exits 1 if any fails.
#
# Run it from anywhere, with the project's virtual environment active. PYTHON picks another
# interpreter. The video check needs ffmpeg and ffprobe.
set -u

cd "$(dirname "$0")/.." || exit 2
export LIBGL_ALWAYS_SOFTWARE=1 OBLIQUE_REQUIRE_GPU=1
PYTHON=${PYTHON:-python}
logs=$(mktemp -d)

names=(
    "rendering a patch twice gives identical frames"
    "the flash lands on the first frame after every click"
    "a single frame at any time sees the right audio"
    "exported video has its soundtrack"
    "nothing in the render path reads the wall clock"
)
tests=(
    "tests/test_determinism.py"
    "tests/test_click.py -k first_frame"
    "tests/test_click.py -k single_frame"
    "tests/test_video_export.py"
    "tests/test_no_wallclock.py"
)

pids=()
for i in "${!tests[@]}"; do
    # Unquoted on purpose: each entry is a file and its pytest options.
    "$PYTHON" -m pytest --extended -q -p no:cacheprovider ${tests[$i]} >"$logs/$i.log" 2>&1 &
    pids[$i]=$!
done

failed=0
for i in "${!tests[@]}"; do
    status=0
    wait "${pids[$i]}" || status=$? # also when pytest collects nothing
    summary=$(tail -n 1 "$logs/$i.log")
    # A skipped check has not passed either.
    if [[ $status -eq 0 && $summary == *" passed"* && $summary != *skipped* ]]; then
        echo "PASS  ${names[$i]}"
    else
        echo "FAIL  ${names[$i]}  (${tests[$i]}; log: $logs/$i.log)"
        failed=1
    fi
done

[ "$failed" -eq 0 ] && rm -rf "$logs"
exit "$failed"
