# Source this before calling blood:  source env.sh
L="$(cygpath -u "$LOCALAPPDATA")/Programs"
export PATH="$L/Blood/bin:$L/llvm-23.1.7/bin:$PATH"
export BLOOD_TEST_TIMEOUT_MS=180000                                                # the crafting tests on a slow or busy PC
export BLOOD_CC="$(cygpath -m "$L/llvm-23.1.7/bin/clang.exe")"
export BLOOD_GIT="$(cygpath -m "$L/Blood/git_for_blood.exe")"                  # see tools/git_for_blood.c
[ -f "$BLOOD_GIT" ] || clang -O1 "$(dirname "${BASH_SOURCE[0]}")/tools/git_for_blood.c" -o "$BLOOD_GIT" -municode 2>/dev/null \
    || clang -O1 "$(dirname "${BASH_SOURCE[0]}")/tools/git_for_blood.c" -o "$BLOOD_GIT"
