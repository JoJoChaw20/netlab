#!/bin/sh
# Based on the Week 8 runner. Valid inputs must pass and bad inputs must fail in YANG.
cd "$(dirname "$0")" || exit 1
verdict=$(mktemp) || exit 1
trap 'rm -f "$verdict"' EXIT
trap 'exit 1' HUP INT TERM
fail=0
for file in tests/*.yaml; do
    python3 validate.py "$file" > "$verdict" 2>&1
    status=$?
    name=$(basename "$file")
    case "$name" in
        good*.yaml)
            if [ "$status" -eq 0 ]; then
                printf 'ok    %s\n' "$name"
                continue
            fi
            ;;
        bad-*.yaml)
            if [ "$status" -eq 1 ] && grep -q '^libyang err' "$verdict"; then
                diagnostic=$(sed -n '/^libyang err : /{s/^libyang err : //;p;q;}' "$verdict")
                printf 'ok    %-35s %s\n' "$name" "$diagnostic"
                continue
            fi
            ;;
    esac
    printf 'WRONG %s (exit %s)\n' "$name" "$status"
    cat "$verdict"
    fail=1
done
if [ "$fail" -eq 0 ]; then
    echo "All tests behaved as expected."
fi
exit "$fail"
