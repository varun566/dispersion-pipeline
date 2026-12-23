#!/bin/bash
# One array task = one shard. `orchestrate.py submit` sets --array, --job-name and --output,
# and passes three arguments: config file, runs directory, guidance law.
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem-per-cpu=450M
#SBATCH --time=00:30:00
set -euo pipefail

CONFIG=$1
RUNS_DIR=$2
GUIDANCE=$3

# sbatch copies this file elsewhere, so the project folder is the one the job was submitted from.
cd "$SLURM_SUBMIT_DIR"

# Compiled kernels live on shared storage, so only the first task ever compiles.
export NUMBA_CACHE_DIR="${NUMBA_CACHE_DIR:-$RUNS_DIR/.numba_cache}"
export NUMBA_NUM_THREADS="$SLURM_CPUS_PER_TASK"
export OMP_NUM_THREADS=1

"${PYTHON:-python3}" -m dispersion.run_shard --config "$CONFIG" --runs-dir "$RUNS_DIR" --guidance "$GUIDANCE"
