# Steps that need a human

## 1. Run the array on a multi-node cluster (optional, needs an account)
The 32-task array was run on a real Slurm scheduler, but on a single-node development setup in Docker. To repeat it on a
cluster such as CWRU HPC (if the account is still active) or a cloud VM with Slurm:

1. Copy the repo to storage that every node can see, and `cd` into it.
2. Create the environment with Python 3.11 or newer: `python3 -m venv .venv && .venv/bin/python -m pip install -e .`
3. Edit the `#SBATCH` lines in `slurm/run_array.sbatch` if the site needs `--partition` or `--account`.
4. Run `mkdir -p "$HOME/dispersion-runs"`.
5. Run `PYTHON="$PWD/.venv/bin/python" .venv/bin/python scripts/slurm_run.py --runs-dir "$HOME/dispersion-runs" --note "<cluster name, node count>"`.
6. Run `.venv/bin/python scripts/make_readme_tables.py` and commit `results/slurm_run.json` with the README.
