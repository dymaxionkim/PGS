"""Seven sensitivity analyses for the PGS loss & efficiency model.

Every sweep re-runs the mesh/bearing/parasitic loss model of :class:`PGS.PGS`
with one parameter varied, and the seven results are exported as PNG charts
(plus the matching numerical CSV data) inside the result folder:

1. ``PGS_Sens_00_NoLoad_BackdriveTorque_Time.png``
   Time-domain required output-shaft backdriving torque under a near-no-load
   reference (Stribeck friction easing from ``mu_s`` down to ``mu_d``).
2. ``PGS_Sens_01_StaticFriction_BreakawayTorque.png``
   Tooth-surface static friction (``mu_s``) vs. required output breakaway
   torque (forward equivalent and reverse backdrive).
3. ``PGS_Sens_02_DynamicFriction_Efficiency.png``
   Dynamic sliding friction (``mu_d``) vs. forward / reverse efficiency.
4. ``PGS_Sens_03_RollingFriction_Efficiency.png``
   Tooth rolling friction (``mu_r``) vs. efficiency, with surface-finish
   reference points.
5. ``PGS_Sens_04_Speed_Efficiency_Churning.png``
   Input rated speed (``ns1``) vs. efficiency and churning loss.
6. ``PGS_Sens_05_InputTorque_Efficiency.png``
   Input-shaft torque (``T_in``) vs. efficiency.
7. ``PGS_Sens_06_OutputTorque_Efficiency.png``
   Output-shaft torque (``T_out``) vs. efficiency.

The rated input torque ``T_in,rated`` sets the load reference used by charts
2, 6 and 7: the equivalent output reference torque is
``T_out,ref = T_in,rated * |i|`` with ``|i|`` the primary lockup ratio.
Charts 1 & 2 keep a minimum reference so a zero load cannot collapse the
curves (see :data:`PGS.STATIC_BREAKAWAY_MIN_T_OUT_REF`).
"""

from __future__ import annotations

import copy
import csv
import math
import os

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from PGS import STATIC_BREAKAWAY_MIN_T_OUT_REF, PGS

SENS_CHART_FILES: dict[str, str] = {
    "noload_backdrive_time": "PGS_Sens_00_NoLoad_BackdriveTorque_Time.png",
    "static_torque": "PGS_Sens_01_StaticFriction_BreakawayTorque.png",
    "mu_d": "PGS_Sens_02_DynamicFriction_Efficiency.png",
    "mu_r": "PGS_Sens_03_RollingFriction_Efficiency.png",
    "speed": "PGS_Sens_04_Speed_Efficiency_Churning.png",
    "torque_in": "PGS_Sens_05_InputTorque_Efficiency.png",
    "torque_out": "PGS_Sens_06_OutputTorque_Efficiency.png",
}

#: Numerical data files written next to the charts (same stem, ``.csv``).
SENS_DATA_FILES: dict[str, str] = {
    key: name.rsplit(".", 1)[0] + ".csv"
    for key, name in SENS_CHART_FILES.items()
}

#: Relative Markdown links used inside the result ``README.md``.
SENS_CHART_REL_PATHS: dict[str, str] = {
    key: "./" + name for key, name in SENS_CHART_FILES.items()
}

#: Human-readable report heading of each chart.
SENS_CHART_TITLES: dict[str, str] = {
    "noload_backdrive_time": (
        "Chart 1 - No-Load Required Backdrive Torque vs. Time"
    ),
    "static_torque": (
        "Chart 2 - Static Friction (mu_s) vs. Required Breakaway Torque"
    ),
    "mu_d": (
        "Chart 3 - Dynamic Friction (mu_d) vs. Forward / Reverse Efficiency"
    ),
    "mu_r": "Chart 4 - Tooth Rolling Friction (mu_r) vs. Efficiency",
    "speed": "Chart 5 - Input Rated Speed (ns1) vs. Efficiency & Churning",
    "torque_in": "Chart 6 - Input Shaft Torque (T_in) vs. Efficiency",
    "torque_out": "Chart 7 - Output Shaft Torque (T_out) vs. Efficiency",
}

# Unified chart palette (matches the GUI accent colours).
_C_FWD = "#2563eb"      # forward / driving
_C_REV = "#ea580c"      # reverse / backdriving
_C_STAT = "#9333ea"     # static breakaway
_C_CHURN = "#7c3aed"    # churning loss
_C_LOCK = "#dc2626"     # self-locking asymptote
_C_CUR = "#1f3f56"      # current design point
_C_REF = "#64748b"      # reference / asymptote helpers


# ------------------------------------------------------------------ helpers
def _fmt_tq(value: float | None) -> str:
    """Format a torque value for a chart annotation."""
    if value is None or not math.isfinite(float(value)):
        return "n/a"
    v = float(value)
    return f"{v:.3f} Nm" if abs(v) < 1.0 else f"{v:.2f} Nm"


def _primary_key(p1: PGS) -> str:
    """Primary lockup key of ``p1`` ('type_3k' for Wolfrom)."""
    return p1.primary_config_key


def _primary_ratio(p1: PGS) -> float:
    """Absolute gear ratio of the primary lockup (1.0 when singular)."""
    raw = p1.g22 if p1.is_wolfrom else p1.g3
    try:
        value = abs(float(raw))
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(value) or value < 1e-9:
        return 1.0
    return value


def _torque_refs(p1: PGS) -> tuple[float, float, float]:
    """Return ``(T_in,ref, T_out,ref, |i|)`` from the rated input torque."""
    ratio = _primary_ratio(p1)
    t_in = max(1e-3, abs(float(getattr(p1, "rated_input_torque", 5.0))))
    return t_in, t_in * ratio, ratio


def _config_label(p1: PGS) -> str:
    return (
        "Type-3K (Carrier Free, Ring2 Output)"
        if p1.is_wolfrom
        else "Ring1 Fixed, Carrier Output (1-stage)"
    )


def _pct(value: float | None) -> float:
    """Efficiency as a percentage, ``nan`` when undefined."""
    if value is None or not math.isfinite(float(value)):
        return float("nan")
    return max(0.0, float(value) * 100.0)


def _new_figure() -> tuple[Figure, object]:
    """Create an Agg-backed figure with the shared PGS chart styling."""
    fig = Figure(figsize=(9.0, 5.2), dpi=110)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.grid(True, color="#e5e7eb", linewidth=0.8)
    ax.tick_params(labelsize=8.5)
    return fig, ax


def _set_titles(fig: Figure, ax, headline: str, detail: str) -> None:
    """Set a bold left-aligned headline plus a small one-line detail subtitle."""
    fig.suptitle(
        headline,
        fontsize=12.0,
        fontweight="bold",
        color="#1f3f56",
        x=0.012,
        y=0.985,
        ha="left",
        va="top",
    )
    ax.set_title(detail, fontsize=8.6, color="#475569", loc="left", pad=6)


def _write_csv(out_path: str, header: list[str], rows: list[list[object]]) -> None:
    """Write one sensitivity data set as CSV (UTF-8, atomic replace)."""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + ".tmp"
    try:
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            for row in rows:
                writer.writerow(row)
        os.replace(tmp, out_path)
    finally:
        if os.path.isfile(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


# ------------------------------------------------ chart 1: no-load backdrive
def sweep_noload_backdrive_time(
    p1: PGS,
    *,
    n_points: int = 121,
) -> dict[str, object] | None:
    """Required output backdriving torque versus time under a near-no-load.

    Starting from standstill (``t = 0``, ``n = 0``, ``mu = mu_s``, churning = 0)
    the input shaft ramps toward ``|ns1|`` on a time scale of one input
    revolution (``T_rev = 60 / |ns1|``):

    - ``n(t) = |ns1| * (1 - exp(-t / tau_n))`` with ``tau_n = 0.5 * T_rev``
    - Stribeck-type easing ``mu(t) = mu_d + (mu_s - mu_d) * exp(-(n(t)/n_str)^2)``
      with ``n_str = 0.25 * |ns1|``
    - Instantaneous required backdrive torque ``T_rev(t) = T_ref / eta_R(t)``
    """
    key = _primary_key(p1)
    res = p1.primary_efficiency
    stat = p1.primary_efficiency_static
    if res is None or stat is None or res.singular:
        return None

    t_ref = max(1e-3, STATIC_BREAKAWAY_MIN_T_OUT_REF)
    mu_d = float(p1.friction_coeff)
    mu_s = float(p1.static_friction_coeff)
    ns1_user = abs(float(p1.ns1))
    is_zero_speed = ns1_user < 1e-6
    ns1_eff = 1.0 if is_zero_speed else ns1_user

    t_rev = 60.0 / ns1_eff
    tau_n = 0.5 * t_rev
    n_str = 0.25 * ns1_eff

    er_stat = stat.reverse_eff
    er_dyn = res.reverse_eff
    t_break = (
        float(t_ref / er_stat)
        if (er_stat is not None and er_stat > 1e-6)
        else None
    )
    er_ss = er_stat if is_zero_speed else er_dyn
    t_ss = float(t_ref / er_ss) if (er_ss is not None and er_ss > 1e-6) else None

    work = copy.deepcopy(p1)

    def _eval(t_s: float) -> tuple[float, float, float, float]:
        """Return ``(speed_rpm, mu_eff, eta_rev_pct, required_torque_nm)``."""
        if is_zero_speed:
            spd = 0.0
            mu_eff = mu_s
            er = er_stat
        else:
            spd = ns1_eff * (1.0 - math.exp(-max(0.0, t_s) / tau_n))
            mu_eff = mu_d + (mu_s - mu_d) * math.exp(-((spd / n_str) ** 2))
            work.ns1 = float(spd)
            work.friction_coeff = float(mu_eff)
            work._calc_efficiency()
            er = work.eff[key].reverse_eff
        eta_pct = (
            float(er * 100.0)
            if (er is not None and math.isfinite(er))
            else float("nan")
        )
        tq = float(t_ref / er) if (er is not None and er > 1e-6) else float("nan")
        return spd, mu_eff, eta_pct, tq

    # 1) Convergence time t_conv on a generous probe window [0, 8 * T_rev].
    if is_zero_speed or t_ss is None:
        t_conv = 1.0 * t_rev
    else:
        probe_t = sorted(
            set(
                list(np.linspace(0.0, 2.0 * t_rev, 100))
                + list(np.linspace(2.0 * t_rev, 8.0 * t_rev, 100))
            )
        )
        probe_tq = [_eval(float(tv))[3] for tv in probe_t]
        finite_diffs = [abs(v - t_ss) for v in probe_tq if math.isfinite(v)]
        amp = max(finite_diffs) if finite_diffs else 0.0
        if amp < 1e-9:
            t_conv = 1.0 * t_rev
        else:
            tol = max(0.01 * amp, 0.002 * abs(t_ss))
            last_unconv = -1
            for idx in range(len(probe_tq) - 1, -1, -1):
                value = probe_tq[idx]
                if (not math.isfinite(value)) or abs(value - t_ss) > tol:
                    last_unconv = idx
                    break
            if last_unconv < 0:
                t_conv = 0.5 * t_rev
            else:
                t_conv = float(probe_t[min(last_unconv + 1, len(probe_t) - 1)])
            t_conv = max(0.25 * t_rev, min(6.0 * t_rev, t_conv))

    t_max = 1.0 * t_conv
    n_pts = max(41, int(n_points))
    split_t = t_max * 0.4
    n_first = max(25, int(n_pts * 0.6))
    n_second = max(16, n_pts - n_first)
    grid_t = sorted(
        set(
            [0.0, t_conv, t_max]
            + [float(v) for v in np.linspace(0.0, split_t, n_first)]
            + [float(v) for v in np.linspace(split_t, t_max, n_second)]
        )
    )

    time_s: list[float] = []
    speed_rpm: list[float] = []
    mu_eff_list: list[float] = []
    rev_eff_pct: list[float] = []
    rev_tq_raw: list[float] = []
    for tv in grid_t:
        spd, mu_e, eta_pct, tq = _eval(float(tv))
        time_s.append(float(tv))
        speed_rpm.append(float(spd))
        mu_eff_list.append(float(mu_e))
        rev_eff_pct.append(float(eta_pct))
        rev_tq_raw.append(float(tq))

    # Interval [0, t_unlock] where the standstill friction locks the drive but
    # the running friction would release it.
    t_unlock_s: float | None = None
    if t_break is None and t_ss is not None:
        for tv, tq in zip(time_s, rev_tq_raw):
            if math.isfinite(tq):
                t_unlock_s = float(tv)
                break

    if t_ss is None:
        rev_tq_plot = [float("nan") for _ in rev_tq_raw]
        y_cap = t_ref * 2.0
    else:
        if t_break is None:
            asym_cap = max(t_ss * 6.0, t_ref * 8.0)
            rev_tq_plot = [
                v if (math.isfinite(v) and v <= asym_cap) else float("nan")
                for v in rev_tq_raw
            ]
        else:
            rev_tq_plot = [
                v if math.isfinite(v) else float("nan") for v in rev_tq_raw
            ]
        plotted = [v for v in rev_tq_plot if math.isfinite(v)]
        data_max = max(plotted) if plotted else max(t_ref, t_ss)
        y_cap = max(data_max, t_ref) * 1.10

    use_ms = t_max < 1.0
    time_scale = 1000.0 if use_ms else 1.0
    return {
        "time_s": time_s,
        "time_display": [tv * time_scale for tv in time_s],
        "time_unit": "ms" if use_ms else "s",
        "time_scale": time_scale,
        "speed_rpm": speed_rpm,
        "mu_eff": mu_eff_list,
        "rev_eff_pct": rev_eff_pct,
        "rev_torque_nm": rev_tq_plot,
        "t_out_ref": t_ref,
        "gear_ratio": _primary_ratio(p1),
        "target_ns1_rpm": ns1_user,
        "is_zero_speed": is_zero_speed,
        "t_rev_s": t_rev,
        "t_conv_s": t_conv,
        "t_max_s": t_max,
        "t_unlock_s": t_unlock_s,
        "t_break_nm": t_break,
        "t_steady_nm": t_ss,
        "current_mu_s": mu_s,
        "current_mu_d": mu_d,
        "current_mu_r": float(p1.rolling_friction_coeff),
        "static_locked": t_break is None,
        "dynamic_locked": t_ss is None,
        "y_cap": float(y_cap),
        "config_label": _config_label(p1),
    }


# --------------------------------------- chart 2: static breakaway torque
def sweep_static_breakaway_torque(
    p1: PGS,
    *,
    n_points: int = 101,
) -> dict[str, object] | None:
    """Sweep the static tooth friction and return required breakaway torques.

    At standstill (``ns1 = 0``, churning = 0) against the rated load
    ``T_out,ref = T_in,rated * |i|``:

    - forward equivalent output breakaway torque ``T_ref / eta_F,stat(mu_s)``
    - reverse (backdrive) output breakaway torque ``T_ref / eta_R,stat(mu_s)``,
      which diverges as ``mu_s -> mu_lock,stat``.
    """
    key = _primary_key(p1)
    stat = p1.primary_efficiency_static
    if stat is None or stat.singular:
        return None

    t_in_ref, t_ref, ratio = _torque_refs(p1)
    cur_mu_s = float(p1.static_friction_coeff)
    cur_mu_r = float(p1.rolling_friction_coeff)
    mu_lock_stat = stat.mu_lock

    if mu_lock_stat is not None and math.isfinite(mu_lock_stat) and mu_lock_stat > 0.0:
        mu_max = (
            max(0.30, cur_mu_s * 1.8, mu_lock_stat * 1.12)
            if mu_lock_stat <= 2.5
            else min(max(0.35, cur_mu_s * 2.5), 2.5)
        )
    else:
        mu_max = max(0.35, cur_mu_s * 2.5)

    base_grid = list(np.linspace(0.0, mu_max, max(25, int(n_points))))
    if (
        mu_lock_stat is not None
        and math.isfinite(mu_lock_stat)
        and 0.0 < mu_lock_stat < mu_max
    ):
        for frac in (0.75, 0.85, 0.90, 0.94, 0.97, 0.985, 0.995):
            base_grid.append(float(mu_lock_stat * frac))
    if 0.0 <= cur_mu_s <= mu_max:
        base_grid.append(float(cur_mu_s))
    mus = sorted(set(round(v, 7) for v in base_grid))

    work = copy.deepcopy(p1)
    fwd_tq: list[float] = []
    rev_tq: list[float] = []
    for ms in mus:
        work.static_friction_coeff = float(ms)
        work._calc_efficiency()
        sres = work.eff_static[key]
        ef = sres.forward_eff
        er = sres.reverse_eff
        fwd_tq.append(
            float(t_ref / ef) if (ef is not None and ef > 1e-6) else float("nan")
        )
        rev_tq.append(
            float(t_ref / er) if (er is not None and er > 1e-6) else float("nan")
        )

    cur_ef = stat.forward_eff
    cur_er = stat.reverse_eff
    cur_fwd_tq = (
        float(t_ref / cur_ef) if (cur_ef is not None and cur_ef > 1e-6) else None
    )
    cur_rev_tq = (
        float(t_ref / cur_er) if (cur_er is not None and cur_er > 1e-6) else None
    )
    cur_rev_locked = cur_er is None or cur_er <= 0.0

    ref_peak = max(
        t_ref * 3.0,
        (cur_rev_tq * 1.6) if cur_rev_tq is not None else t_ref * 3.0,
        (cur_fwd_tq * 1.6) if cur_fwd_tq is not None else t_ref * 3.0,
    )
    y_cap = min(max(ref_peak, t_ref * 2.5), t_ref * 6.0)
    return {
        "mu_s": mus,
        "fwd_torque_nm": [
            v if (math.isfinite(v) and v <= y_cap * 1.05) else float("nan")
            for v in fwd_tq
        ],
        "rev_torque_nm": [
            v if (math.isfinite(v) and v <= y_cap * 1.05) else float("nan")
            for v in rev_tq
        ],
        "t_out_ref": t_ref,
        "t_in_ref": t_in_ref,
        "gear_ratio": ratio,
        "current_mu_s": cur_mu_s,
        "current_mu_r": cur_mu_r,
        "current_fwd_torque_nm": cur_fwd_tq,
        "current_rev_torque_nm": cur_rev_tq,
        "current_fwd_in_torque_nm": (
            cur_fwd_tq / ratio if cur_fwd_tq is not None else None
        ),
        "current_rev_locked": cur_rev_locked,
        "mu_lock_stat": (
            float(mu_lock_stat) if mu_lock_stat is not None else None
        ),
        "y_cap": float(y_cap),
        "config_label": _config_label(p1),
    }


# ------------------------------------- chart 3: dynamic friction efficiency
def sweep_mu_efficiency(p1: PGS, *, n_points: int = 81) -> dict[str, object] | None:
    """Sweep the dynamic sliding friction ``mu_d`` (forward/reverse efficiency)."""
    key = _primary_key(p1)
    res = p1.primary_efficiency
    stat = p1.primary_efficiency_static
    if res is None or stat is None or res.singular:
        return None

    cur_mu = float(p1.friction_coeff)
    cur_mu_s = float(p1.static_friction_coeff)
    cur_mu_r = float(p1.rolling_friction_coeff)
    mu_ref = max(cur_mu, cur_mu_s)

    mu_lock = res.mu_lock
    mu_lock_stat = stat.mu_lock
    lock_candidates = [
        float(v)
        for v in (mu_lock, mu_lock_stat)
        if v is not None and math.isfinite(v) and v > 0.0
    ]
    if lock_candidates:
        lock_hi = max(lock_candidates)
        mu_max = max(0.25, mu_ref * 2.2, lock_hi * 1.15)
        if lock_hi <= 2.5:
            mu_max = max(mu_max, lock_hi * 1.12)
    else:
        mu_max = max(0.25, mu_ref * 2.2)

    mus = [float(v) for v in np.linspace(0.0, mu_max, max(15, int(n_points)))]
    work = copy.deepcopy(p1)
    fwd_pct: list[float] = []
    rev_pct: list[float] = []
    stat_rev_pct: list[float] = []
    for m_val in mus:
        # Pure dynamic sensitivity: hold the static value at the swept value.
        work.friction_coeff = float(m_val)
        work.static_friction_coeff = float(m_val)
        work._calc_efficiency()
        fwd_pct.append(_pct(work.eff[key].forward_eff))
        rev_pct.append(_pct(work.eff[key].reverse_eff))
        stat_rev_pct.append(_pct(work.eff_static[key].reverse_eff))

    return {
        "mu": mus,
        "forward_pct": fwd_pct,
        "reverse_pct": rev_pct,
        "static_reverse_pct": stat_rev_pct,
        "current_mu": cur_mu,
        "current_mu_s": cur_mu_s,
        "current_mu_r": cur_mu_r,
        "current_fwd_pct": _pct(res.forward_eff),
        "current_rev_pct": _pct(res.reverse_eff),
        "static_fwd_pct": _pct(stat.forward_eff),
        "static_rev_pct": _pct(stat.reverse_eff),
        "mu_lock": float(mu_lock) if mu_lock is not None else None,
        "mu_lock_stat": float(mu_lock_stat) if mu_lock_stat is not None else None,
        "churning_pct": float(p1.loss_breakdown.churning_loss) * 100.0,
        "config_label": _config_label(p1),
    }


# ------------------------------------- chart 4: rolling friction efficiency
#: Surface-finish reference points (label, mu_r) used as chart annotations.
FINISH_REFS: tuple[tuple[str, float], ...] = (
    ("Honed Ra<=0.2", 0.0008),
    ("Ground Ra~0.4", 0.0015),
    ("Skived Ra~0.8", 0.0030),
    ("Hobbed Ra~1.6", 0.0050),
    ("Rough Ra>=3.2", 0.0100),
)


def sweep_rolling_friction_efficiency(
    p1: PGS,
    *,
    n_points: int = 61,
) -> dict[str, object] | None:
    """Sweep the tooth rolling friction ``mu_r`` (forward/reverse efficiency)."""
    key = _primary_key(p1)
    res = p1.primary_efficiency
    stat = p1.primary_efficiency_static
    if res is None or stat is None or res.singular:
        return None

    cur_mu_r = float(p1.rolling_friction_coeff)
    mu_r_max = max(0.015, cur_mu_r * 2.5)
    mu_rs = [float(v) for v in np.linspace(0.0, mu_r_max, max(20, int(n_points)))]

    work = copy.deepcopy(p1)
    fwd_pct: list[float] = []
    rev_pct: list[float] = []
    stat_rev_pct: list[float] = []
    for mr in mu_rs:
        work.rolling_friction_coeff = float(mr)
        work._calc_efficiency()
        fwd_pct.append(_pct(work.eff[key].forward_eff))
        rev_pct.append(_pct(work.eff[key].reverse_eff))
        stat_rev_pct.append(_pct(work.eff_static[key].reverse_eff))

    finish_refs: list[dict[str, object]] = []
    for label, value in FINISH_REFS:
        work.rolling_friction_coeff = float(value)
        work._calc_efficiency()
        finish_refs.append(
            {
                "label": label,
                "mu_r": value,
                "fwd_pct": _pct(work.eff[key].forward_eff),
                "rev_pct": _pct(work.eff[key].reverse_eff),
            }
        )

    return {
        "mu_r": mu_rs,
        "forward_pct": fwd_pct,
        "reverse_pct": rev_pct,
        "static_reverse_pct": stat_rev_pct,
        "current_mu_r": cur_mu_r,
        "current_mu_d": float(p1.friction_coeff),
        "current_mu_s": float(p1.static_friction_coeff),
        "current_fwd_pct": _pct(res.forward_eff),
        "current_rev_pct": _pct(res.reverse_eff),
        "finish_refs": finish_refs,
        "config_label": _config_label(p1),
    }


# ------------------------------------------------ chart 5: speed efficiency
def sweep_speed_efficiency(
    p1: PGS,
    *,
    n_points: int = 61,
) -> dict[str, object] | None:
    """Sweep the input rated speed ``ns1`` (efficiency and churning loss)."""
    key = _primary_key(p1)
    res = p1.primary_efficiency
    stat = p1.primary_efficiency_static
    if res is None or stat is None or res.singular:
        return None

    cur_ns1 = abs(float(p1.ns1))
    ns1_max = max(3000.0, cur_ns1 * 2.0)
    speeds = [float(v) for v in np.linspace(0.0, ns1_max, max(15, int(n_points)))]

    work = copy.deepcopy(p1)
    fwd_pct: list[float] = []
    rev_pct: list[float] = []
    churn_pct: list[float] = []
    for spd in speeds:
        work.ns1 = float(spd)
        work._calc_efficiency()
        fwd_pct.append(_pct(work.eff[key].forward_eff))
        rev_pct.append(_pct(work.eff[key].reverse_eff))
        churn_pct.append(float(work.loss_breakdown.churning_loss) * 100.0)

    return {
        "ns1": speeds,
        "forward_pct": fwd_pct,
        "reverse_pct": rev_pct,
        "churn_pct": churn_pct,
        "current_ns1": cur_ns1,
        "current_fwd_pct": _pct(res.forward_eff),
        "current_rev_pct": _pct(res.reverse_eff),
        "static_fwd_pct": _pct(stat.forward_eff),
        "static_rev_pct": _pct(stat.reverse_eff),
        "config_label": _config_label(p1),
    }


# ------------------------------------------------ charts 6/7: torque sweeps
def sweep_torque_efficiency(p1: PGS, *, n_points: int = 81) -> dict[str, object] | None:
    """Efficiency versus input-shaft torque ``T_in`` and output torque ``T_out``.

    Uses the exact load-dependent (mesh + bearing) efficiency plus a constant
    no-load parasitic drag: ``P_delivered = eta_load * P_supplied - P_par``.
    """
    res = p1.primary_efficiency
    if res is None or res.singular:
        return None
    if res.forward_load_eff is None or res.reverse_load_eff is None:
        return None

    t_in_ref, t_out_ref, ratio = _torque_refs(p1)
    ef_load = max(0.0, float(res.forward_load_eff))
    er_load = max(0.0, float(res.reverse_load_eff))
    zeta_par = max(0.0, float(res.parasitic_loss))

    # Dense at low torque (where the parasitic drag dominates) + uniform to 2x.
    n_uniform = max(25, int(n_points) - 24)
    fracs = np.unique(
        np.concatenate(
            [
                np.linspace(0.02, 0.25, 24),
                np.linspace(0.25, 2.00, n_uniform),
                np.array([1.0]),
            ]
        )
    )

    def _eta_driving(eta_load: float, frac: float) -> float:
        if eta_load <= 0.0:
            return 0.0
        return max(0.0, eta_load - zeta_par / frac) * 100.0

    def _eta_driven(eta_load: float, frac: float) -> float:
        if eta_load <= 0.0:
            return 0.0
        return max(0.0, eta_load / (1.0 + zeta_par / frac)) * 100.0

    t_in_vals = [float(f * t_in_ref) for f in fracs]
    t_out_vals = [float(f * t_out_ref) for f in fracs]
    key_fracs = (0.10, 0.25, 0.50, 1.00, 1.50, 2.00)

    return {
        "t_in_nm": t_in_vals,
        "in_fwd_pct": [_eta_driving(ef_load, float(f)) for f in fracs],
        "in_rev_pct": [_eta_driven(er_load, float(f)) for f in fracs],
        "t_out_nm": t_out_vals,
        "out_fwd_pct": [_eta_driven(ef_load, float(f)) for f in fracs],
        "out_rev_pct": [_eta_driving(er_load, float(f)) for f in fracs],
        "t_in_ref": t_in_ref,
        "t_out_ref": t_out_ref,
        "gear_ratio": ratio,
        "eta_f_load_pct": ef_load * 100.0,
        "eta_r_load_pct": er_load * 100.0,
        "parasitic_pct": zeta_par * 100.0,
        "ref_in_fwd_pct": _eta_driving(ef_load, 1.0),
        "ref_in_rev_pct": _eta_driven(er_load, 1.0),
        "ref_out_fwd_pct": _eta_driven(ef_load, 1.0),
        "ref_out_rev_pct": _eta_driving(er_load, 1.0),
        "summary_in": [
            (f * t_in_ref, _eta_driving(ef_load, f), _eta_driven(er_load, f))
            for f in key_fracs
        ],
        "summary_out": [
            (f * t_out_ref, _eta_driven(ef_load, f), _eta_driving(er_load, f))
            for f in key_fracs
        ],
        "current_ns1": abs(float(p1.ns1)),
        "config_label": _config_label(p1),
    }


def compute_all_sweeps(p1: PGS) -> dict[str, object]:
    """Compute all seven sensitivity data sets for the current design."""
    return {
        "noload_backdrive_time": sweep_noload_backdrive_time(p1),
        "static_torque": sweep_static_breakaway_torque(p1),
        "mu_d": sweep_mu_efficiency(p1),
        "mu_r": sweep_rolling_friction_efficiency(p1),
        "speed": sweep_speed_efficiency(p1),
        "torque": sweep_torque_efficiency(p1),
        "t_in_ref": float(getattr(p1, "rated_input_torque", 0.0)),
        "config_label": _config_label(p1),
    }

# ------------------------------------------------------- auto-fit & capture
#: Fractional padding applied around the data range of each axis.
_PAD_X = 0.035
_PAD_Y = 0.075
#: DPI of the captured PNG images and the outer padding (inches) of the crop.
CAPTURE_DPI = 150
CAPTURE_PAD_IN = 0.10


def _finite(values) -> list[float]:
    """Return only the finite floats of ``values`` (``None``/NaN/inf dropped)."""
    out: list[float] = []
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            out.append(number)
    return out


def _axis_range(
    values,
    *,
    zero: bool = False,
    pad: float = _PAD_Y,
    max_cap: float | None = None,
    top_extra: float = 0.0,
) -> tuple[float, float] | None:
    """Return the padded ``(min, max)`` range of the finite ``values``.

    ``top_extra`` reserves additional head-room above the data (fraction of the
    data span), which is used when a legend has to sit inside the upper area.
    """
    fy = _finite(values)
    if not fy:
        return None
    lo, hi = min(fy), max(fy)
    if zero:
        lo = min(0.0, lo)
    if max_cap is not None:
        hi = min(hi, max_cap)
    span = hi - lo
    if span <= 0.0:
        span = max(abs(hi), 1.0) * 0.1
    bottom = 0.0 if (zero and lo >= 0.0) else lo - pad * span
    return bottom, hi + (pad + max(0.0, top_extra)) * span


def _fit_axes(
    ax,
    *,
    xs=(),
    ys=(),
    x_marks=(),
    y_marks=(),
    x_zero: bool = False,
    y_zero: bool = False,
    x_pad: float = _PAD_X,
    y_pad: float = _PAD_Y,
    x_lim: tuple[float, float] | None = None,
    y_lim: tuple[float, float] | None = None,
    y_max_cap: float | None = None,
    y_top_extra: float = 0.0,
) -> None:
    """Autofit one axis to the plotted data with padding (no clipping).

    Only the finite data of the curves plus explicitly supplied marker
    positions are considered, so helper artists (``axvline``/``axhline``, whose
    data lives in axes coordinates) cannot corrupt the range.
    """
    if x_lim is not None:
        ax.set_xlim(*x_lim)
    else:
        span_x = _axis_range(
            list(xs) + list(x_marks), zero=x_zero, pad=x_pad, max_cap=None
        )
        if span_x is not None:
            ax.set_xlim(*span_x)

    if y_lim is not None:
        ax.set_ylim(*y_lim)
    else:
        span_y = _axis_range(
            list(ys) + list(y_marks),
            zero=y_zero,
            pad=y_pad,
            max_cap=y_max_cap,
            top_extra=y_top_extra,
        )
        if span_y is not None:
            ax.set_ylim(*span_y)


def _autofit(fig: Figure, ax, *, legend_loc: str = "best") -> None:
    """Lay out the legend and margins, then draw so the tight crop is stable."""
    handles, labels = ax.get_legend_handles_labels()
    # Dual-axis charts (e.g. efficiency + churning) register their secondary
    # artists here so a single combined legend is rendered.
    extra = getattr(ax, "_pgs_extra_legend", None)
    if extra is not None:
        handles = list(handles) + list(extra[0])
        labels = list(labels) + list(extra[1])
    if handles:
        legend = ax.legend(
            handles,
            labels,
            fontsize=8.3,
            loc=legend_loc,
            framealpha=0.95,
        )
        try:
            legend.get_frame().set_edgecolor("#e5e7eb")
            legend.get_frame().set_linewidth(0.8)
        except AttributeError:  # pragma: no cover - legend frame not created
            pass
    # ``tight_layout`` keeps the axes clear of the headline, subtitle, tick and
    # axis labels; the tight bounding box used when saving then removes the
    # remaining outer whitespace so the captured image is fully self-fitted.
    try:
        fig.tight_layout(pad=1.0)
    except Exception:  # pragma: no cover - layout fallback for exotic artists
        pass
    try:
        fig.canvas.draw()
    except Exception:  # pragma: no cover
        pass


def _save(fig: Figure, out_path: str, *, dpi: int = CAPTURE_DPI) -> None:
    """Capture ``fig`` as a tight, auto-fitted PNG (atomic replace of the old file)."""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + ".tmp"
    try:
        fig.savefig(
            tmp,
            format="png",
            dpi=dpi,
            bbox_inches="tight",
            pad_inches=CAPTURE_PAD_IN,
        )
        os.replace(tmp, out_path)
    finally:
        if os.path.isfile(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


# ------------------------------------------------------------ chart rendering
def _draw_noload(fig: Figure, ax, data: dict[str, object]) -> str:
    """Chart 1 - required backdrive torque versus time."""
    ax.plot(
        data["time_display"],
        data["rev_torque_nm"],
        color=_C_REV,
        linewidth=2.0,
        label="Required backdrive torque T_out,rev(t) [Nm]",
    )
    t_ss = data.get("t_steady_nm")
    t_break = data.get("t_break_nm")
    y_marks: list[float] = []
    if t_ss is not None and math.isfinite(t_ss):
        ax.axhline(
            t_ss,
            linestyle="--",
            color=_C_FWD,
            linewidth=1.2,
            label=f"Steady state T_ss = {_fmt_tq(t_ss)}",
        )
        y_marks.append(float(t_ss))
    if t_break is not None and math.isfinite(t_break):
        ax.plot(
            [0.0],
            [t_break],
            marker="D",
            markersize=7,
            color=_C_STAT,
            linestyle="none",
            label=f"Breakaway T(0) = {_fmt_tq(t_break)}",
        )
        y_marks.append(float(t_break))
    u = data["time_unit"]
    ax.set_xlabel(f"Time [{'ms' if u == 'ms' else 's'}]", fontsize=9.5)
    ax.set_ylabel("Required output backdrive torque [Nm]", fontsize=9.5)
    _fit_axes(
        ax,
        xs=data["time_display"],
        ys=data["rev_torque_nm"],
        y_marks=y_marks,
        x_zero=True,
        y_zero=False,
    )
    headline = (
        "Chart 1 - No-load required backdrive torque vs. time "
        f"(T_out,ref = {data['t_out_ref']:g} Nm fixed min)"
    )
    detail = (
        f"ns1 = {data['target_ns1_rpm']:g} rpm, mu_s = "
        f"{data['current_mu_s']:g} -> mu_d = {data['current_mu_d']:g}, "
        f"mu_r = {data['current_mu_r']:g}, |i| = {data['gear_ratio']:.4f}, "
        f"t_conv = {float(data['t_conv_s']):.3f} s"
        + (", static breakaway SELF-LOCKING" if data.get("static_locked") else "")
    )
    _set_titles(fig, ax, headline, detail)
    return "best"


def _draw_static(fig: Figure, ax, data: dict[str, object]) -> str:
    """Chart 2 - static friction versus required breakaway torque."""
    ax.plot(
        data["mu_s"],
        data["fwd_torque_nm"],
        color=_C_FWD,
        linewidth=2.0,
        label="Forward equivalent breakaway torque",
    )
    ax.plot(
        data["mu_s"],
        data["rev_torque_nm"],
        color=_C_REV,
        linewidth=2.0,
        label="Reverse (backdrive) breakaway torque",
    )
    x_marks: list[float] = [float(data["current_mu_s"])]
    mu_lock = data.get("mu_lock_stat")
    if mu_lock is not None and math.isfinite(mu_lock):
        ax.axvline(
            mu_lock,
            linestyle="--",
            color=_C_LOCK,
            linewidth=1.2,
            label=f"Static self-lock mu_lock,stat = {mu_lock:.4f}",
        )
        x_marks.append(float(mu_lock))
    ax.axvline(
        float(data["current_mu_s"]),
        color=_C_CUR,
        linewidth=1.4,
        label=f"Current mu_s = {data['current_mu_s']:g}",
    )
    ax.set_xlabel("Tooth static friction coefficient mu_s [-]", fontsize=9.5)
    ax.set_ylabel("Required output breakaway torque [Nm]", fontsize=9.5)
    # The reverse curve diverges towards mu_lock,stat, so the visible band is
    # capped (a finite axis max) instead of being auto-scaled to the asymptote.
    _fit_axes(
        ax,
        xs=data["mu_s"],
        ys=list(data["fwd_torque_nm"]) + list(data["rev_torque_nm"]),
        x_marks=x_marks,
        x_zero=True,
        y_zero=True,
        y_max_cap=float(data["y_cap"]),
    )
    headline = "Chart 2 - Static friction (mu_s) vs. required breakaway torque at standstill"
    detail = (
        f"T_out,ref = {data['t_out_ref']:.2f} Nm, T_in,ref = "
        f"{data['t_in_ref']:.3f} Nm, |i| = {data['gear_ratio']:.4f}, "
        f"mu_r = {data['current_mu_r']:g}, churning = 0 at ns1 = 0"
    )
    _set_titles(fig, ax, headline, detail)
    return "lower right"


def _draw_mu(fig: Figure, ax, data: dict[str, object]) -> str:
    """Chart 3 - dynamic friction versus forward/reverse efficiency."""
    ax.plot(
        data["mu"],
        data["forward_pct"],
        color=_C_FWD,
        linewidth=2.0,
        label="Forward efficiency eta_F",
    )
    ax.plot(
        data["mu"],
        data["reverse_pct"],
        color=_C_REV,
        linewidth=2.0,
        label="Reverse efficiency eta_R (dynamic)",
    )
    ax.plot(
        data["mu"],
        data["static_reverse_pct"],
        color=_C_STAT,
        linewidth=1.4,
        linestyle=":",
        label="Reverse efficiency eta_R (static breakaway)",
    )
    x_marks = [float(data["current_mu"])]
    ax.axvline(
        float(data["current_mu"]),
        color=_C_CUR,
        linewidth=1.4,
        label=f"Current mu_d = {data['current_mu']:g}",
    )
    mu_lock = data.get("mu_lock")
    if mu_lock is not None and math.isfinite(mu_lock):
        ax.axvline(
            mu_lock,
            linestyle="--",
            color=_C_LOCK,
            linewidth=1.2,
            label=f"Dynamic self-lock mu_lock = {mu_lock:.4f}",
        )
        x_marks.append(float(mu_lock))
    ax.set_xlabel("Tooth dynamic friction coefficient mu_d [-]", fontsize=9.5)
    ax.set_ylabel("Efficiency [%]", fontsize=9.5)
    _fit_axes(
        ax,
        xs=data["mu"],
        ys=(
            list(data["forward_pct"])
            + list(data["reverse_pct"])
            + list(data["static_reverse_pct"])
        ),
        x_marks=x_marks,
        x_zero=True,
        y_zero=True,
        y_max_cap=100.0,
    )
    headline = "Chart 3 - Dynamic friction (mu_d) vs. forward / reverse efficiency"
    detail = (
        f"mu_r = {data['current_mu_r']:g}; at mu_d = {data['current_mu']:g}: "
        f"eta_F = {data['current_fwd_pct']:.2f}%, eta_R = "
        f"{data['current_rev_pct']:.2f}%, churning = "
        f"{data['churning_pct']:.2f}%"
    )
    _set_titles(fig, ax, headline, detail)
    return "upper right"


def _draw_mu_r(fig: Figure, ax, data: dict[str, object]) -> str:
    """Chart 4 - rolling friction versus efficiency with surface-finish refs."""
    ax.plot(
        data["mu_r"],
        data["forward_pct"],
        color=_C_FWD,
        linewidth=2.0,
        label="Forward efficiency eta_F",
    )
    ax.plot(
        data["mu_r"],
        data["reverse_pct"],
        color=_C_REV,
        linewidth=2.0,
        label="Reverse efficiency eta_R",
    )
    for ref in data.get("finish_refs", []):
        ax.axvline(
            float(ref["mu_r"]),
            color=_C_REF,
            linestyle=":",
            linewidth=0.9,
            alpha=0.85,
        )
        ax.annotate(
            f"{ref['label']}\nF={ref['fwd_pct']:.2f}%",
            xy=(float(ref["mu_r"]), 0.02),
            xycoords=("data", "axes fraction"),
            xytext=(2, 0),
            textcoords="offset points",
            fontsize=6.6,
            color=_C_REF,
            rotation=90,
            va="bottom",
        )
    ax.axvline(
        float(data["current_mu_r"]),
        color=_C_CUR,
        linewidth=1.4,
        label=f"Current mu_r = {data['current_mu_r']:g}",
    )
    ax.set_xlabel("Tooth rolling friction coefficient mu_r [-]", fontsize=9.5)
    ax.set_ylabel("Efficiency [%]", fontsize=9.5)
    _fit_axes(
        ax,
        xs=data["mu_r"],
        ys=list(data["forward_pct"]) + list(data["reverse_pct"]),
        x_marks=[float(data["current_mu_r"])],
        x_zero=True,
        y_zero=False,
        y_max_cap=100.0,
    )
    headline = "Chart 4 - Tooth rolling friction (mu_r) vs. efficiency"
    detail = (
        f"mu_d = {data['current_mu_d']:g}, mu_s = {data['current_mu_s']:g}; "
        f"current mu_r = {data['current_mu_r']:g}: F = "
        f"{data['current_fwd_pct']:.2f}%, R = {data['current_rev_pct']:.2f}% "
        f"(dotted = surface-finish references)"
    )
    _set_titles(fig, ax, headline, detail)
    return "upper right"


def _draw_speed(fig: Figure, ax, data: dict[str, object]) -> str:
    """Chart 5 - input rated speed versus efficiency and churning loss."""
    ax.plot(
        data["ns1"],
        data["forward_pct"],
        color=_C_FWD,
        linewidth=2.0,
        label="Forward efficiency eta_F",
    )
    ax.plot(
        data["ns1"],
        data["reverse_pct"],
        color=_C_REV,
        linewidth=2.0,
        label="Reverse efficiency eta_R",
    )
    ax2 = ax.twinx()
    ax2.plot(
        data["ns1"],
        data["churn_pct"],
        color=_C_CHURN,
        linewidth=1.4,
        linestyle="--",
        label="Churning loss (right axis)",
    )
    ax2.set_ylabel("Churning loss [%]", fontsize=9.5, color=_C_CHURN)
    ax2.tick_params(axis="y", labelsize=8.5, colors=_C_CHURN)
    ax.axvline(
        float(data["current_ns1"]),
        color=_C_CUR,
        linewidth=1.4,
        label=f"Rated ns1 = {data['current_ns1']:g} rpm",
    )
    ax.set_xlabel("Input rated speed ns1 [rpm]", fontsize=9.5)
    ax.set_ylabel("Efficiency [%]", fontsize=9.5)
    _fit_axes(
        ax,
        xs=data["ns1"],
        ys=list(data["forward_pct"]) + list(data["reverse_pct"]),
        x_marks=[float(data["current_ns1"])],
        x_zero=True,
        y_zero=False,
        y_max_cap=100.0,
        # Head-room so the in-axes legend cannot cover the curves.
        y_top_extra=0.32,
    )
    # The right axis is fitted independently to the churning data.
    churn_span = _axis_range(data["churn_pct"], zero=True, pad=_PAD_Y)
    if churn_span is not None:
        ax2.set_ylim(*churn_span)
    headline = "Chart 5 - Input rated speed (ns1) vs. efficiency and churning loss"
    detail = (
        f"at ns1 = {data['current_ns1']:g} rpm: F = "
        f"{data['current_fwd_pct']:.2f}%, R = {data['current_rev_pct']:.2f}%; "
        f"static breakaway: F = {data['static_fwd_pct']:.2f}%, R = "
        f"{data['static_rev_pct']:.2f}%"
    )
    _set_titles(fig, ax, headline, detail)
    handles, labels = ax.get_legend_handles_labels()
    handles2, labels2 = ax2.get_legend_handles_labels()
    ax._pgs_extra_legend = (handles2, labels2)  # merged by _autofit()
    return "upper right"


def _draw_torque(fig: Figure, ax, data: dict[str, object], *, axis: str) -> str:
    """Charts 6/7 - efficiency versus input-shaft / output-shaft torque."""
    if axis == "in":
        x = data["t_in_nm"]
        fwd = data["in_fwd_pct"]
        rev = data["in_rev_pct"]
        t_ref = float(data["t_in_ref"])
        label_x = "Input shaft torque T_in [Nm]"
        headline = "Chart 6 - Input shaft torque (T_in) vs. efficiency"
        detail = (
            f"T_in,ref = {t_ref:.3f} Nm, parasitic = "
            f"{data['parasitic_pct']:.2f}%, load asymptote F = "
            f"{data['eta_f_load_pct']:.2f}% / R = {data['eta_r_load_pct']:.2f}%, "
            f"ns1 = {data['current_ns1']:g} rpm"
        )
    else:
        x = data["t_out_nm"]
        fwd = data["out_fwd_pct"]
        rev = data["out_rev_pct"]
        t_ref = float(data["t_out_ref"])
        label_x = "Output shaft torque T_out [Nm]"
        headline = "Chart 7 - Output shaft torque (T_out) vs. efficiency"
        detail = (
            f"T_out,ref = {t_ref:.2f} Nm (= T_in,rated x |i|), |i| = "
            f"{data['gear_ratio']:.4f}, parasitic = "
            f"{data['parasitic_pct']:.2f}%"
        )
    ax.plot(x, fwd, color=_C_FWD, linewidth=2.0, label="Forward efficiency eta_F")
    ax.plot(x, rev, color=_C_REV, linewidth=2.0, label="Reverse efficiency eta_R")
    ax.axvline(
        t_ref,
        color=_C_CUR,
        linewidth=1.4,
        label=f"Rated reference = {t_ref:.3f} Nm",
    )
    ax.set_xlabel(label_x, fontsize=9.5)
    ax.set_ylabel("Efficiency [%]", fontsize=9.5)
    _fit_axes(
        ax,
        xs=x,
        ys=list(fwd) + list(rev),
        x_marks=[t_ref],
        x_zero=True,
        y_zero=False,
        y_max_cap=100.0,
    )
    _set_titles(fig, ax, headline, detail)
    return "lower right"


#: Drawing function of each chart key.
_DRAWERS: dict[str, object] = {
    "noload_backdrive_time": _draw_noload,
    "static_torque": _draw_static,
    "mu_d": _draw_mu,
    "mu_r": _draw_mu_r,
    "speed": _draw_speed,
}


def _csv_specs(sweeps: dict[str, object]) -> dict[str, tuple[list[str], list[list[object]]]]:
    """Build the ``key -> (header, rows)`` CSV payloads for every chart."""
    specs: dict[str, tuple[list[str], list[list[object]]]] = {}

    nlt = sweeps.get("noload_backdrive_time")
    if nlt:
        specs["noload_backdrive_time"] = (
            ["time_s", "time_display", "speed_rpm", "mu_eff",
             "rev_eff_pct", "rev_torque_nm"],
            [
                [f"{t:.9g}", f"{td:.9g}", f"{sp:.9g}", f"{mu:.9g}",
                 f"{ep:.9g}", f"{tq:.9g}"]
                for t, td, sp, mu, ep, tq in zip(
                    nlt["time_s"], nlt["time_display"], nlt["speed_rpm"],
                    nlt["mu_eff"], nlt["rev_eff_pct"], nlt["rev_torque_nm"],
                )
            ],
        )

    stq = sweeps.get("static_torque")
    if stq:
        specs["static_torque"] = (
            ["mu_s", "forward_torque_nm", "reverse_torque_nm"],
            [
                [f"{mu:.9g}", f"{f:.9g}", f"{r:.9g}"]
                for mu, f, r in zip(
                    stq["mu_s"], stq["fwd_torque_nm"], stq["rev_torque_nm"]
                )
            ],
        )

    mu_d = sweeps.get("mu_d")
    if mu_d:
        specs["mu_d"] = (
            ["mu_d", "forward_pct", "reverse_pct", "static_reverse_pct"],
            [
                [f"{mu:.9g}", f"{f:.6g}", f"{r:.6g}", f"{sr:.6g}"]
                for mu, f, r, sr in zip(
                    mu_d["mu"], mu_d["forward_pct"], mu_d["reverse_pct"],
                    mu_d["static_reverse_pct"],
                )
            ],
        )

    mu_r = sweeps.get("mu_r")
    if mu_r:
        specs["mu_r"] = (
            ["mu_r", "forward_pct", "reverse_pct", "static_reverse_pct"],
            [
                [f"{mr:.9g}", f"{f:.6g}", f"{r:.6g}", f"{sr:.6g}"]
                for mr, f, r, sr in zip(
                    mu_r["mu_r"], mu_r["forward_pct"], mu_r["reverse_pct"],
                    mu_r["static_reverse_pct"],
                )
            ],
        )

    spd = sweeps.get("speed")
    if spd:
        specs["speed"] = (
            ["ns1_rpm", "forward_pct", "reverse_pct", "churning_pct"],
            [
                [f"{n:.9g}", f"{f:.6g}", f"{r:.6g}", f"{c:.6g}"]
                for n, f, r, c in zip(
                    spd["ns1"], spd["forward_pct"], spd["reverse_pct"],
                    spd["churn_pct"],
                )
            ],
        )

    tq = sweeps.get("torque")
    if tq:
        specs["torque_in"] = (
            ["t_in_nm", "forward_pct", "reverse_pct"],
            [
                [f"{t:.9g}", f"{f:.6g}", f"{r:.6g}"]
                for t, f, r in zip(
                    tq["t_in_nm"], tq["in_fwd_pct"], tq["in_rev_pct"]
                )
            ],
        )
        specs["torque_out"] = (
            ["t_out_nm", "forward_pct", "reverse_pct"],
            [
                [f"{t:.9g}", f"{f:.6g}", f"{r:.6g}"]
                for t, f, r in zip(
                    tq["t_out_nm"], tq["out_fwd_pct"], tq["out_rev_pct"]
                )
            ],
        )
    return specs


def save_sensitivity_charts(
    out_dir: str,
    sweeps: dict[str, object],
    *,
    progress=None,
) -> list[str]:
    """Render and save the seven sensitivity charts (PNG) plus their CSV data.

    Every chart is auto-fitted to its plotted data (axes padded to the visible
    range, legend placed automatically) and captured with a tight bounding box,
    so the saved PNG contains the complete curve set without clipping or
    wasted margins.

    Returns the PNG paths that were written; charts whose data could not be
    computed (e.g. a singular design) are skipped.  ``progress`` may be a
    ``design._ProgressTracker``-like object exposing ``update(msg, advance=)``.
    """
    specs = _csv_specs(sweeps)
    written: list[str] = []
    for key, fname in SENS_CHART_FILES.items():
        if key in ("torque_in", "torque_out"):
            data = sweeps.get("torque")
            drawer = _draw_torque
        else:
            data = sweeps.get(key)
            drawer = _DRAWERS[key]
        if data is None:
            continue
        if progress is not None:
            progress.update(f"Saving {fname}...")
        fig, ax = _new_figure()
        if key in ("torque_in", "torque_out"):
            legend_loc = drawer(fig, ax, data, axis="in" if key == "torque_in" else "out")
        else:
            legend_loc = drawer(fig, ax, data)
        _autofit(fig, ax, legend_loc=legend_loc)
        png_path = os.path.join(out_dir, fname)
        _save(fig, png_path)
        written.append(png_path)
        spec = specs.get(key)
        if spec is not None:
            _write_csv(os.path.join(out_dir, SENS_DATA_FILES[key]), spec[0], spec[1])
        if progress is not None:
            progress.update(f"Saved {fname}", advance=1)
    return written


# ------------------------------------------------------------- md summary
def format_sensitivity_markdown(sweeps: dict[str, object]) -> str:
    """Compose the quantitative 7-chart summary block for the result Markdown."""
    paths = SENS_CHART_REL_PATHS
    nlt = sweeps.get("noload_backdrive_time")
    stq = sweeps.get("static_torque")
    mu_d = sweeps.get("mu_d")
    mu_r = sweeps.get("mu_r")
    spd = sweeps.get("speed")
    tq = sweeps.get("torque")

    lines: list[str] = [
        "### Sensitivity Analysis Summary (7 Charts)\n",
        (
            f"* Operating point : {sweeps.get('config_label', 'n/a')} - every "
            "curve below is produced by re-running the full mesh / bearing / "
            "parasitic loss model.\n"
        ),
        (
            "* Numerical data of every curve is saved next to the charts "
            "(`PGS_Sens_*.csv`) so the sweeps can be re-plotted or audited.\n"
        ),
        "\n",
    ]

    if nlt is not None:
        t_break = (
            "Self-Locking (inf)"
            if nlt.get("static_locked") or nlt.get("t_break_nm") is None
            else _fmt_tq(nlt["t_break_nm"])
        )
        t_ss = (
            "Self-Locking (inf)"
            if nlt.get("dynamic_locked") or nlt.get("t_steady_nm") is None
            else _fmt_tq(nlt["t_steady_nm"])
        )
        u = nlt.get("time_unit", "ms")
        scale = float(nlt.get("time_scale", 1000.0))
        tc = float(nlt.get("t_conv_s", 0.0)) * scale
        tm = float(nlt.get("t_max_s", 0.0)) * scale
        lines.append(
            f"* [Chart 1: `{paths['noload_backdrive_time']}`] No-load required "
            f"backdrive torque vs. time (T_out,ref = {nlt['t_out_ref']:g} Nm "
            f"fixed min, ns1 = {nlt['target_ns1_rpm']:g} rpm, mu_s = "
            f"{nlt['current_mu_s']:g} -> mu_d = {nlt['current_mu_d']:g}): "
            f"Breakaway T(0) = {t_break}, steady state T_ss = {t_ss}, "
            f"t_conv = {tc:.2f} {u}, t_max = {tm:.2f} {u}\n"
        )

    if stq is not None:
        cur_f = (
            _fmt_tq(stq["current_fwd_torque_nm"])
            if stq.get("current_fwd_torque_nm") is not None
            else "n/a"
        )
        cur_r = (
            "Self-Locking (inf)"
            if stq.get("current_rev_locked")
            or stq.get("current_rev_torque_nm") is None
            else _fmt_tq(stq["current_rev_torque_nm"])
        )
        mu_lock = (
            f"{stq['mu_lock_stat']:.4f}"
            if stq.get("mu_lock_stat") is not None
            else "None"
        )
        lines.append(
            f"* [Chart 2: `{paths['static_torque']}`] Static friction (mu_s) vs. "
            f"required output breakaway torque (T_out,ref = "
            f"{stq['t_out_ref']:.2f} Nm, T_in,ref = {stq['t_in_ref']:.3f} Nm, "
            f"|i| = {stq['gear_ratio']:.4f}): at mu_s = {stq['current_mu_s']:g}, "
            f"forward equivalent = {cur_f}, reverse (backdrive) = {cur_r}, "
            f"static self-lock mu_lock,stat = {mu_lock}\n"
        )

    if mu_d is not None:
        mu_lock = (
            f"{mu_d['mu_lock']:.4f}" if mu_d.get("mu_lock") is not None else "None"
        )
        lines.append(
            f"* [Chart 3: `{paths['mu_d']}`] Dynamic friction (mu_d) vs. "
            f"forward/reverse efficiency (mu_r = {mu_d['current_mu_r']:g}): at "
            f"mu_d = {mu_d['current_mu']:g}, eta_F = "
            f"{mu_d['current_fwd_pct']:.2f}%, eta_R = "
            f"{mu_d['current_rev_pct']:.2f}%, dynamic self-lock mu_lock = "
            f"{mu_lock}\n"
        )

    if mu_r is not None:
        ref_str = " / ".join(
            f"{r['label']} (mu_r={r['mu_r']:g}): F={r['fwd_pct']:.2f}%, "
            f"R={r['rev_pct']:.2f}%"
            for r in mu_r.get("finish_refs", [])
        )
        lines.append(
            f"* [Chart 4: `{paths['mu_r']}`] Rolling friction (mu_r) vs. "
            f"efficiency (mu_d = {mu_r['current_mu_d']:g}, current mu_r = "
            f"{mu_r['current_mu_r']:g} -> F = {mu_r['current_fwd_pct']:.2f}%, "
            f"R = {mu_r['current_rev_pct']:.2f}%): {ref_str}\n"
        )

    if spd is not None:
        ns = spd["ns1"] or [0.0]
        max_spd = float(ns[-1])
        max_ch = spd["churn_pct"][-1] if spd["churn_pct"] else 0.0
        f_end = spd["forward_pct"][-1] if spd["forward_pct"] else 0.0
        r_end = spd["reverse_pct"][-1] if spd["reverse_pct"] else 0.0
        lines.append(
            f"* [Chart 5: `{paths['speed']}`] Input rated speed (ns1) vs. "
            f"efficiency and churning loss: at ns1 = {spd['current_ns1']:g} rpm "
            f"-> F = {spd['current_fwd_pct']:.2f}%, R = "
            f"{spd['current_rev_pct']:.2f}%; at ns1 = {max_spd:.0f} rpm -> "
            f"churning = {max_ch:.2f}%, F = {f_end:.2f}%, R = {r_end:.2f}%\n"
        )

    if tq is not None:
        in_pts = " / ".join(
            f"{t:.2f} Nm (F={f:.2f}%, R={r:.2f}%)"
            for t, f, r in tq.get("summary_in", [])
        )
        out_pts = " / ".join(
            f"{t:.1f} Nm (F={f:.2f}%, R={r:.2f}%)"
            for t, f, r in tq.get("summary_out", [])
        )
        lines.append(
            f"* [Chart 6: `{paths['torque_in']}`] Input shaft torque (T_in) vs. "
            f"efficiency (T_in,ref = {tq['t_in_ref']:.3f} Nm, parasitic = "
            f"{tq['parasitic_pct']:.2f}%, load asymptote F = "
            f"{tq['eta_f_load_pct']:.2f}% / R = {tq['eta_r_load_pct']:.2f}%): "
            f"{in_pts}\n"
        )
        lines.append(
            f"* [Chart 7: `{paths['torque_out']}`] Output shaft torque (T_out) "
            f"vs. efficiency (T_out,ref = {tq['t_out_ref']:.2f} Nm, |i| = "
            f"{tq['gear_ratio']:.4f}): {out_pts}\n"
        )

    lines.append("\n")
    return "".join(lines)
