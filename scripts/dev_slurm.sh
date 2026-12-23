#!/bin/sh
# Run a command inside the single-node development Slurm, for example:
#   scripts/dev_slurm.sh python3 scripts/slurm_run.py --runs-dir /shared
# SLURM_CPUSET picks the cores Slurm may use. The default leaves some for the rest of the machine.
set -eu
cd "$(dirname "$0")/.."
docker build -q -f slurm/docker/Dockerfile -t dispersion-slurm . >/dev/null
CPU="$(sysctl -n machdep.cpu.brand_string 2>/dev/null || true)"
exec docker run --rm --init --hostname slurm --cpuset-cpus "${SLURM_CPUSET:-0-9}" \
    -e HOST_CPU_MODEL="$CPU" -v "$PWD":/work --tmpfs /shared "${SLURM_IMAGE:-dispersion-slurm}" "$@"
