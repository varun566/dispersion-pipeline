"""Load and validate a run definition from YAML. Anything unexpected is an error, never a guess."""
import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from .analysis import LIMITS
from .cases import DEFAULT_INPUTS, DISTRIBUTIONS, INPUT_NAMES, is_finite_number

GUIDANCE_NAMES = ("zemzev", "pdg")
RUN_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")   # safe as a folder name and in a URL
MUST_BE_POSITIVE = ("thrust_scale", "isp_scale", "cd_scale", "mass_kg", "z0_m")


class ConfigError(ValueError):
    """The run file is wrong. The message names the key."""


@dataclass(frozen=True)
class RunConfig:
    run_id: str
    seed: int = 7
    cases: int = 1000
    shards: int = 1
    guidance: str = "zemzev"
    latin_hypercube: bool = False
    description: str = ""
    inputs: dict = field(default_factory=lambda: {k: dict(v) for k, v in DEFAULT_INPUTS.items()})
    limits: dict = field(default_factory=lambda: dict(LIMITS))

    def __post_init__(self) -> None:
        _validate(self)

    def to_dict(self) -> dict:
        return asdict(self)

    def case_hash(self) -> str:
        """Fingerprint of everything that decides the case results.

        Shard count, limits and the description are left out, because they change no case.
        """
        keys = ("seed", "cases", "guidance", "latin_hypercube", "inputs")
        text = json.dumps({k: self.to_dict()[k] for k in keys}, sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:16]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ConfigError(message)


def _check_keys(where: str, given: dict, allowed: tuple[str, ...], required: tuple[str, ...] = ()) -> None:
    _require(isinstance(given, dict), f"{where} must be a mapping")
    unknown = sorted(str(k) for k in set(given) - set(allowed))
    _require(not unknown, f"unknown key(s) in {where}: {', '.join(unknown)}. Allowed: {', '.join(allowed)}")
    missing = sorted(set(required) - set(given))
    _require(not missing, f"missing key(s) in {where}: {', '.join(missing)}")


def _validate_input(name: str, spec: dict) -> None:
    where = f"inputs.{name}"
    _require(isinstance(spec, dict) and spec.get("dist") in DISTRIBUTIONS,
             f"{where}.dist must be one of: {', '.join(DISTRIBUTIONS)}")
    params = DISTRIBUTIONS[spec["dist"]]
    _check_keys(where, spec, ("dist", *params), params)
    for key in params:
        _require(is_finite_number(spec[key]), f"{where}.{key} must be a finite number")
    if "sigma" in spec:
        _require(spec["sigma"] > 0 or (spec["sigma"] == 0 and spec["dist"] == "normal"),
                 f"{where}.sigma must be positive")
    if "low" in spec:
        _require(spec["low"] < spec["high"], f"{where}.low must be below {where}.high")
    if spec["dist"] == "truncated_normal":
        _require(spec["low"] < spec["mean"] < spec["high"], f"{where}.mean must lie between low and high")
    if name in MUST_BE_POSITIVE:
        lowest = spec["low"] if "low" in spec else spec["mean"] - 6 * spec["sigma"]
        _require(lowest > 0, f"{where} can reach zero or below, which is not physical")


def _validate(cfg: RunConfig) -> None:
    _require(isinstance(cfg.run_id, str) and RUN_ID_PATTERN.fullmatch(cfg.run_id) is not None,
             "run_id must be 1 to 64 letters, digits, '-' or '_', and start with a letter or digit")
    for name, low in (("seed", 0), ("cases", 1), ("shards", 1)):
        value = getattr(cfg, name)
        _require(isinstance(value, int) and not isinstance(value, bool) and value >= low,
                 f"{name} must be a whole number of at least {low}")
    _require(cfg.shards <= cfg.cases, "shards must not exceed cases")
    _require(cfg.guidance in GUIDANCE_NAMES, f"guidance must be one of: {', '.join(GUIDANCE_NAMES)}")
    _require(isinstance(cfg.latin_hypercube, bool), "latin_hypercube must be true or false")
    _require(isinstance(cfg.description, str), "description must be text")
    _check_keys("inputs", cfg.inputs, INPUT_NAMES, INPUT_NAMES)
    for name, spec in cfg.inputs.items():
        _validate_input(name, spec)
    _check_keys("limits", cfg.limits, tuple(LIMITS), tuple(LIMITS))
    for name, value in cfg.limits.items():
        _require(is_finite_number(value) and value > 0, f"limits.{name} must be a positive number")


def config_from_dict(raw: dict) -> RunConfig:
    """Build a config from plain data. Inputs left out of the file keep their default distribution."""
    allowed = tuple(RunConfig.__dataclass_fields__)
    _check_keys("the run file", raw, allowed, ("run_id",))
    merged = dict(raw)
    for key, defaults in (("inputs", DEFAULT_INPUTS), ("limits", LIMITS)):
        given = raw.get(key, {})
        _require(isinstance(given, dict), f"{key} must be a mapping")
        merged[key] = {**{k: dict(v) if isinstance(v, dict) else v for k, v in defaults.items()}, **given}
    return RunConfig(**merged)


def load_config(path: str | Path) -> RunConfig:
    """Read and validate a YAML run file."""
    try:
        raw = yaml.safe_load(Path(path).read_text())
    except yaml.YAMLError as err:
        raise ConfigError(f"{path} is not valid YAML: {err}") from err
    try:
        return config_from_dict(raw)
    except ConfigError as err:
        raise ConfigError(f"{path}: {err}") from err
