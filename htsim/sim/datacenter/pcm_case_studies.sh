#!/usr/bin/env bash
# Runs the case studies of docs/pcm-results.md and draws their figures.
#   A: every PCM algorithm on every scenario (pcm_eval.py)
#   B: tuning parameters per scenario (pcm_sweep.py): grid sweeps for the incasts,
#      random search for the other scenarios
#   C: an algorithm per job on mixed (pcm_eval.py with -pcm_ccc)
# Results go to pcm_sweep_out/case_studies/ (git-ignored), figures to
# docs/figures/. Takes about 3 hours on many cores. Drawing needs matplotlib:
# python3 -m venv ../../../.venv && ../../../.venv/bin/pip install matplotlib
#
# Usage: ./pcm_case_studies.sh [a] [b] [c] [plots]   (default: all)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

O=pcm_sweep_out/case_studies
A=../pcm/algorithms
PY="$(cd ../../.. && pwd)/.venv/bin/python"
JCT=permutation,alltoall_p1,alltoall_p2,allreduce_ring,allreduce_ring_c4,allreduce_butterfly,mixed
INCAST_METRICS=(--metric incast_8=trims --metric incast_32=trims --metric incast_127=trims)
mkdir -p "$O"
steps=("$@")
[ ${#steps[@]} -eq 0 ] && steps=(a b c plots)
want() { [[ " ${steps[*]} " == *" $1 "* ]]; }

if want a; then
    ./pcm_eval.py --out "$O/caseA"
fi

if want b; then
    # Incasts: grid sweeps of two parameters, tuned for trimmed packets.
    G=(--job mixed=ai "${INCAST_METRICS[@]}")
    ./pcm_sweep.py --pcm $A/dctcp.yaml "${G[@]}" --out "$O/caseB_dctcp" \
        --param P_ALPHA_INIT=0,0.25,0.5,1 --param P_G=0.03125,0.0625,0.125
    ./pcm_sweep.py --pcm $A/swift.yaml "${G[@]}" --out "$O/caseB_swift" \
        --param P_BASE_DELAY=130,160,200 --param P_AI=1,4,8
    ./pcm_sweep.py --pcm $A/timely.yaml "${G[@]}" --out "$O/caseB_timely" \
        --param P_T_HIGH=150,170,200,250 --param P_DELTA=2,10,20
    # Other scenarios: random search over the parameters that mattered when
    # varied one at a time, screened on one seed, reported on seeds 4-8.
    R=(--random 40 --search-seed 1 --scenarios $JCT --job mixed=ai --screen 4 --test-seeds 4,5,6,7,8)
    ./pcm_sweep.py --pcm $A/nscc.yaml "${R[@]}" --out "$O/rand_nscc" \
        --range P_TARGET_QDELAY=30:250:log:int --range P_MAX_CWND=131463:350568:int
    ./pcm_sweep.py --pcm $A/swift.yaml "${R[@]}" --out "$O/rand_swift" \
        --range P_BASE_DELAY=115:300:int --range P_BETA=0.1:1.0 --range P_MAX_CWND=131463:350568:int
    ./pcm_sweep.py --pcm $A/timely.yaml "${R[@]}" --out "$O/rand_timely" \
        --range P_BETA=0.1:1.0 --range P_T_HIGH=140:450:int --range P_UPDATE_INTERVAL=30:300:log:int
fi

if want c; then
    N="-pcm $A/nscc.yaml"
    ./pcm_eval.py --scenarios mixed --seeds 4,5,6 --out "$O/caseC" \
        --algo all_nscc="$N" \
        --algo all_bbr="-pcm $A/bbr.yaml" \
        --algo ai_bbr="$N -pcm_ccc ai=$A/bbr.yaml" \
        --algo ai_dctcp_a0="$N -pcm_ccc ai=$A/dctcp.yaml -pcm_param ai:P_ALPHA_INIT=0" \
        --algo ai_swift="$N -pcm_ccc ai=$A/swift.yaml" \
        --algo ai_timely="$N -pcm_ccc ai=$A/timely.yaml" \
        --algo best_per_job="$N -pcm_ccc ai=$A/bbr.yaml -pcm_ccc bg=$A/bbr.yaml"
fi

if want plots; then
    P=(--a "$O/caseA" --c "$O/caseC"
       --b NSCC="$O/rand_nscc" --b Swift="$O/rand_swift" --b TIMELY="$O/rand_timely"
       --b-incast DCTCP="$O/caseB_dctcp" --b-incast Swift="$O/caseB_swift"
       --b-incast TIMELY="$O/caseB_timely"
       --b-focus NSCC="$O/rand_nscc" --b-focus Swift="$O/rand_swift"
       --b-focus TIMELY="$O/rand_timely"
       --b-focus-incast Swift="$O/caseB_swift" --b-focus-incast TIMELY="$O/caseB_timely")
    "$PY" pcm_plots.py "${P[@]}" --out ../../../docs/figures
    "$PY" pcm_plots.py --slides "${P[@]}" --out ../../../docs/figures
fi
