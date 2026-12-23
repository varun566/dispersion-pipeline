"""3-DOF landing-burn simulator, compiled with Numba.

State: position r (east, north, up), velocity v, and mass m in a flat, non-rotating pad frame.
Guidance is ZEM/ZEV down to a gate 10 m above the pad. A PD controller flies the last metres.
The vehicle and the initial state match the public companion repo booster-gnc-sim. They are
illustrative numbers, not a real vehicle.

Every kernel is written in plain Python with scalars, so the same source runs compiled
(`simulate_batch`) and interpreted (`simulate_batch_python`). That makes the speedup a fair one.
"""
import math
import types

import numba
import numpy as np
from numba import njit, prange

from .cases import INPUT_NAMES

G0 = 9.80665                 # m/s^2
R_AIR = 287.05287            # J/(kg K)
T_SL, P_SL = 288.15, 101325.0
LAPSE = 0.0065               # K/m, troposphere only (valid below 11 km)

THRUST_MAX = 600e3           # N
THRUST_MIN = 180e3           # N, deep-throttle limit
ISP = 282.0                  # s
M_DRY = 20_000.0             # kg
CD = 1.0
AREA = 10.5                  # m^2
TAN_TILT = math.tan(math.radians(25.0))   # thrust-vector tilt limit from vertical

DT = 0.02                    # s, RK4 step and guidance period
T_LIMIT = 120.0              # s, give up after this long
GATE_Z = 10.0                # m, hand-over height to terminal descent
GATE_VZ = -2.0               # m/s, vertical speed at the gate
TD_VZ = -1.0                 # m/s, touchdown speed target
KP_LAT, KD = 1.0, 2.0        # terminal PD gains: critically damped at 1 rad/s
TF_MIN, TF_MAX, TF_STEP = 5.0, 60.0, 0.25
THROTTLE_MARGIN = 0.90       # share of max thrust the first command may use

OUTPUT_NAMES = ("touch_x_m", "touch_y_m", "miss_m", "touchdown_mps", "fuel_kg", "flight_time_s",
                "max_tilt_deg", "max_q_pa", "landed", "out_of_propellant")
TRAJ_NAMES = ("t", "x", "y", "z", "vx", "vy", "vz", "mass", "tx", "ty", "tz")
N_IN, N_OUT, N_TRAJ = len(INPUT_NAMES), len(OUTPUT_NAMES), len(TRAJ_NAMES)


@njit(cache=True)
def air_density(z):
    """U.S. Standard Atmosphere 1976, troposphere layer."""
    ratio = 1.0 - LAPSE * max(z, 0.0) / T_SL
    pressure = P_SL * ratio ** (G0 / (R_AIR * LAPSE))       # hydrostatic, constant lapse rate
    return pressure / (R_AIR * T_SL * ratio)                # ideal gas law


@njit(cache=True)
def zem_zev(x, y, z, vx, vy, vz, tgo):
    """Commanded thrust acceleration: a = 6 ZEM / tgo^2 - 2 ZEV / tgo.

    ZEM and ZEV are the position and velocity errors at the gate if thrust were zero from now on.
    """
    zem_z = GATE_Z - (z + vz * tgo - 0.5 * G0 * tgo * tgo)
    zev_z = GATE_VZ - (vz - G0 * tgo)
    k1, k2 = 6.0 / (tgo * tgo), 2.0 / tgo
    ax = -k1 * (x + vx * tgo) + k2 * vx
    ay = -k1 * (y + vy * tgo) + k2 * vy
    return ax, ay, k1 * zem_z - k2 * zev_z


@njit(cache=True)
def choose_tf(x, y, z, vx, vy, vz, m):
    """Shortest time-to-go whose first command fits the throttle and tilt limits.

    A fixed time-to-go asks for more thrust than the engine has in heavy or fast cases.
    """
    steps = int((TF_MAX - TF_MIN) / TF_STEP) + 1
    for i in range(steps):
        tgo = TF_MIN + i * TF_STEP
        ax, ay, az = zem_zev(x, y, z, vx, vy, vz, tgo)
        thrust = m * math.sqrt(ax * ax + ay * ay + az * az)
        if az <= 0.0 or math.sqrt(ax * ax + ay * ay) > TAN_TILT * az:
            continue
        if THRUST_MIN <= thrust <= THROTTLE_MARGIN * THRUST_MAX:
            return tgo
    return 0.0                                              # no feasible time-to-go


@njit(cache=True)
def limit_thrust(tx, ty, tz):
    """Apply the tilt limit, then the throttle limits, keeping the vertical part when tilting."""
    tz = max(tz, 1.0)                                       # the engine cannot push downward
    lateral = math.sqrt(tx * tx + ty * ty)
    if lateral > TAN_TILT * tz:
        scale = TAN_TILT * tz / lateral
        tx, ty = tx * scale, ty * scale
    size = math.sqrt(tx * tx + ty * ty + tz * tz)
    scale = min(max(size, THRUST_MIN), THRUST_MAX) / size
    return tx * scale, ty * scale, tz * scale


@njit(cache=True)
def accel(z, vx, vy, vz, m, tx, ty, tz, wind_e, wind_n, cd_scale):
    """Newton's second law with gravity, thrust and drag relative to the moving air."""
    rx, ry = vx - wind_e, vy - wind_n
    speed = math.sqrt(rx * rx + ry * ry + vz * vz)
    k = 0.5 * air_density(z) * CD * cd_scale * AREA * speed     # drag = -k * v_rel
    return (tx - k * rx) / m, (ty - k * ry) / m, (tz - k * vz) / m - G0


@njit(cache=True)
def fly_case(p, out, traj):
    """Fly one case. Fills `out` and, if `traj` has rows, the time history. Returns rows written."""
    thrust_scale, isp_scale, cd_scale = p[0], p[1], p[2]
    wind_e, wind_n, m = p[3], p[4], p[5]
    x, y, z, vx, vy, vz = p[6], p[7], p[8], p[9], p[10], p[11]
    m0 = m
    t, rows = 0.0, 0
    max_q, max_tan = 0.0, 0.0
    landed, dry = False, m <= M_DRY
    tf = choose_tf(x, y, z, vx, vy, vz, m)
    terminal = tf == 0.0
    h = DT

    while t < T_LIMIT:
        tgo = tf - t
        # Hand over at the gate, or half a second early, where the ZEM/ZEV gains blow up.
        if z <= GATE_Z or tgo <= 0.5:
            terminal = True
        if terminal:
            # Ramp from the gate speed to the touchdown speed, and hold the pad centre laterally.
            vz_ref = TD_VZ + (GATE_VZ - TD_VZ) * min(max(z / GATE_Z, 0.0), 3.0)
            ax = -KP_LAT * x - KD * vx
            ay = -KP_LAT * y - KD * vy
            az = G0 + KD * (vz_ref - vz)
        else:
            ax, ay, az = zem_zev(x, y, z, vx, vy, vz, tgo)
        if dry:
            cx = cy = cz = 0.0                              # propellant gone: engine out
        else:
            cx, cy, cz = limit_thrust(ax * m, ay * m, az * m)
            max_tan = max(max_tan, math.sqrt(cx * cx + cy * cy) / cz)
        tx, ty, tz = cx * thrust_scale, cy * thrust_scale, cz * thrust_scale   # delivered thrust
        # rocket equation mass flow: mdot = -T / (Isp * g0)
        mdot = -math.sqrt(tx * tx + ty * ty + tz * tz) / (ISP * isp_scale * G0)

        rx, ry = vx - wind_e, vy - wind_n
        max_q = max(max_q, 0.5 * air_density(z) * (rx * rx + ry * ry + vz * vz))
        if rows < traj.shape[0]:
            row = (t, x, y, z, vx, vy, vz, m, tx, ty, tz)
            for j in range(N_TRAJ):
                traj[rows, j] = row[j]
            rows += 1

        # Classic RK4 with the thrust held over the step.
        hh = 0.5 * h
        a1x, a1y, a1z = accel(z, vx, vy, vz, m, tx, ty, tz, wind_e, wind_n, cd_scale)
        v2x, v2y, v2z = vx + hh * a1x, vy + hh * a1y, vz + hh * a1z
        a2x, a2y, a2z = accel(z + hh * vz, v2x, v2y, v2z, m + hh * mdot, tx, ty, tz,
                              wind_e, wind_n, cd_scale)
        v3x, v3y, v3z = vx + hh * a2x, vy + hh * a2y, vz + hh * a2z
        a3x, a3y, a3z = accel(z + hh * v2z, v3x, v3y, v3z, m + hh * mdot, tx, ty, tz,
                              wind_e, wind_n, cd_scale)
        v4x, v4y, v4z = vx + h * a3x, vy + h * a3y, vz + h * a3z
        a4x, a4y, a4z = accel(z + h * v3z, v4x, v4y, v4z, m + h * mdot, tx, ty, tz,
                              wind_e, wind_n, cd_scale)
        s = h / 6.0
        nx = x + s * (vx + 2.0 * v2x + 2.0 * v3x + v4x)
        ny = y + s * (vy + 2.0 * v2y + 2.0 * v3y + v4y)
        nz = z + s * (vz + 2.0 * v2z + 2.0 * v3z + v4z)
        nvx = vx + s * (a1x + 2.0 * a2x + 2.0 * a3x + a4x)
        nvy = vy + s * (a1y + 2.0 * a2y + 2.0 * a3y + a4y)
        nvz = vz + s * (a1z + 2.0 * a2z + 2.0 * a3z + a4z)

        if nz <= 0.0:
            # Interpolate back to the ground so the touchdown point does not depend on the step.
            f = z / (z - nz)
            x, y, z = x + f * (nx - x), y + f * (ny - y), 0.0
            vx, vy, vz = vx + f * (nvx - vx), vy + f * (nvy - vy), vz + f * (nvz - vz)
            m, t, landed = m + f * h * mdot, t + f * h, True
            break
        x, y, z, vx, vy, vz = nx, ny, nz, nvx, nvy, nvz
        m += h * mdot
        t += h
        if m <= M_DRY:
            m, dry = M_DRY, True                            # latch: the engine never restarts

    if rows < traj.shape[0]:
        row = (t, x, y, z, vx, vy, vz, m, 0.0, 0.0, 0.0)
        for j in range(N_TRAJ):
            traj[rows, j] = row[j]
        rows += 1
    out[0], out[1] = x, y
    out[2] = math.sqrt(x * x + y * y)
    out[3] = math.sqrt(vx * vx + vy * vy + vz * vz)
    out[4], out[5] = m0 - m, t
    out[6], out[7] = math.degrees(math.atan(max_tan)), max_q
    out[8], out[9] = 1.0 if landed else 0.0, 1.0 if dry else 0.0
    return rows


@njit(parallel=True, cache=True)
def _batch(params, out):
    no_traj = np.empty((0, N_TRAJ))
    for i in prange(params.shape[0]):
        fly_case(params[i], out[i], no_traj)


def _check(params: np.ndarray) -> np.ndarray:
    params = np.ascontiguousarray(params, dtype=np.float64)
    if params.ndim != 2 or params.shape[1] != N_IN:
        raise ValueError(f"params must have shape (n, {N_IN}), got {params.shape}")
    return params


def simulate_batch(params: np.ndarray, threads: int | None = None) -> np.ndarray:
    """Fly every row of `params` (columns = INPUT_NAMES). Returns columns = OUTPUT_NAMES."""
    params = _check(params)
    out = np.empty((params.shape[0], N_OUT))
    before = numba.get_num_threads()
    if threads is not None:
        numba.set_num_threads(threads)
    try:
        _batch(params, out)
    finally:
        numba.set_num_threads(before)
    return out


def simulate_trajectory(params: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Refly one case and keep its time history. Returns (outputs, rows with TRAJ_NAMES columns)."""
    params = _check(np.atleast_2d(params))
    out = np.empty(N_OUT)
    traj = np.empty((int(T_LIMIT / DT) + 2, N_TRAJ))
    rows = fly_case(params[0], out, traj)
    return out, traj[:rows].copy()


def _interpreted_fly_case():
    """fly_case and its helpers rebuilt as ordinary Python functions from the same source."""
    scope = dict(globals())
    for name in ("air_density", "zem_zev", "choose_tf", "limit_thrust", "accel", "fly_case"):
        scope[name] = types.FunctionType(globals()[name].py_func.__code__, scope, name)
    return scope["fly_case"]


def simulate_batch_python(params: np.ndarray) -> np.ndarray:
    """Pure-Python baseline: identical code with no compilation."""
    fly = _interpreted_fly_case()
    out = np.empty((len(params), N_OUT))
    no_traj = np.empty((0, N_TRAJ))
    for i, p in enumerate(_check(params)):
        row = [0.0] * N_OUT
        fly(p.tolist(), row, no_traj)                       # lists avoid slow NumPy scalar access
        out[i] = row
    return out


def simulate_paths(params: np.ndarray, every_s: float = 0.4) -> list[np.ndarray]:
    """Thinned time histories of several cases, always including the last instant of each flight."""
    step = max(round(every_s / DT), 1)
    paths = []
    for p in _check(params):
        _, traj = simulate_trajectory(p)
        rows = np.append(np.arange(0, len(traj) - 1, step), len(traj) - 1)
        paths.append(traj[rows])
    return paths
