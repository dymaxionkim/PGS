"""Planetary Gear Set (PGS) sizing.

Computes gear ratios, gear sizes and geometric feasibility checks for
simple and Wolfrom planetary gear sets.

Gear type codes
---------------
0   Simple planetary gear set
1   Wolfrom (3K) planetary gear set; both ring tooth counts (Zr1, Zr2)
    are independent inputs supplied directly via the UI, and the stage-2
    mesh mismatch is absorbed by the ring2 profile shift
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

STANDARD_PRESSURE_ANGLE: float = 20.0
MIN_RIM_FOR_TRIMMING: float = 16.0
ROUND_PRECISION: int = 6
DEFAULT_FRICTION_COEFF: float = 0.08
# Tooth-surface static (breakaway) sliding friction.  Grease contact at
# standstill is typically 1.5x the dynamic value (0.08 -> 0.12).
DEFAULT_STATIC_FRICTION_COEFF: float = 0.12
# Tooth-surface rolling friction for a precision-ground flank (Ra ~= 0.4 um).
DEFAULT_ROLLING_FRICTION_COEFF: float = 0.0015
DEFAULT_BEARING_COEFF: float = 0.002
DEFAULT_BEARING_COEFF_INPUT: float = DEFAULT_BEARING_COEFF
DEFAULT_BEARING_COEFF_PLANET: float = DEFAULT_BEARING_COEFF
DEFAULT_BEARING_COEFF_CARRIER: float = DEFAULT_BEARING_COEFF
DEFAULT_BEARING_COEFF_OUTPUT: float = 0.005
DEFAULT_SEAL_LOSS: float = 0.0
DEFAULT_CHURNING_COEFF: float = 0.005
# Rated input-shaft torque [Nm] used as the load reference of the torque
# sensitivity charts (the matching output reference is T_in * |i|).
DEFAULT_RATED_INPUT_TORQUE: float = 5.0
# Minimum reference output torque [Nm] used by the no-load backdrive chart so
# that a 0 Nm reference does not collapse the whole curve.
STATIC_BREAKAWAY_MIN_T_OUT_REF: float = 0.1
CHURNING_REF_SPEED_RPM: float = 1000.0
BACKDRIVE_MARGINAL_THRESHOLD: float = 0.20


@dataclass
class MeshLossInfo:
    """Single-mesh sliding friction loss summary (carrier-fixed frame)."""

    contact_ratio: float = 0.0
    loss_factor_hv: float = 1.0
    geom_factor_k: float = 0.0
    efficiency: float = 1.0
    used_fallback: bool = False


@dataclass
class MeshLossDetail:
    """Single-mesh sliding (dynamic & static) plus rolling friction loss detail.

    ``k_slide`` (``geom_factor_k``) and ``k_roll`` (``rolling_factor_k``) are
    the dimensionless leverage factors of the two loss mechanisms:

        eta_mesh = max(0, 1 - mu_slide * k_slide - mu_roll * k_roll)

    ``k_slide = pi * (1/z1 +/- 1/z2) * Hv`` is the classic Ohlendorf sliding
    factor, while ``k_roll`` integrates the rolling term over the exact active
    contact path with the same piecewise load sharing ``w(s) = 1/N(s)``:

        k_roll = tan(a_w) + pi * (1/z1 -/+ 1/z2) * s_bar
    """

    contact_ratio: float = 0.0
    loss_factor_hv: float = 1.0
    geom_factor_k: float = 0.0
    mean_s_w: float = 0.0
    rolling_factor_k: float = 0.0
    slide_loss_dyn: float = 0.0
    slide_loss_stat: float = 0.0
    roll_loss: float = 0.0
    efficiency_dyn: float = 1.0
    efficiency_stat: float = 1.0
    used_fallback: bool = False


@dataclass
class LossBreakdown:
    """Bearing, seal and speed-dependent churning loss breakdown."""

    # Geometry-derived effective bearing pitch/bore diameters [mm]
    input_dia: float = 0.0
    pin_dia: float = 0.0
    carrier_dia: float = 0.0
    output_ring_dia: float = 0.0
    output_carrier_dia: float = 0.0
    # Geometry-derived dimensionless bearing leverage factors k
    k_input: float = 0.0
    k_carrier: float = 0.0
    k_output_ring: float = 0.0
    k_output_carrier: float = 0.0
    # Per-bearing load-dependent loss fractions
    bearing_input: float = 0.0
    bearing_mesh1: float = 0.0
    bearing_mesh2: float = 0.0
    bearing_mesh3: float = 0.0
    bearing_carrier: float = 0.0
    bearing_output_ring: float = 0.0
    bearing_output_carrier: float = 0.0
    # External (outside carrier power loop) bearing efficiencies
    bearing_input_eff: float = 1.0
    bearing_carrier_eff: float = 1.0
    bearing_output_ring_eff: float = 1.0
    bearing_output_carrier_eff: float = 1.0
    # Combined external efficiency for the primary configuration (compat)
    bearing_shaft_eff: float = 1.0
    seal_loss: float = 0.0
    churning_loss: float = 0.0
    sun_pitch_vel: float = 0.0


@dataclass
class EfficiencyResult:
    """Expected efficiency and backdrivability summary for one lockup config."""

    forward_eff: float | None = None
    reverse_eff: float | None = None
    forward_load_eff: float | None = None
    reverse_load_eff: float | None = None
    parasitic_loss: float = 0.0
    stages_forward: list[float] | None = None
    stages_reverse: list[float] | None = None
    backdrive_tier: str = ""
    backdrive_detail: str = ""
    backdrivable: bool = False
    mu_lock: float | None = None
    singular: bool = False

    @property
    def conclusion(self) -> str:
        """Two-tier backdrivability conclusion ('Possible' / 'Not Possible')."""
        return "Possible" if self.backdrivable else "Not Possible"


def classify_breakaway_risk(
    dyn_res: EfficiencyResult,
    stat_res: EfficiencyResult,
) -> tuple[str, str]:
    """Classify the combined dynamic vs. static-breakaway backdrivability state.

    Returns ``(code, description)`` where ``code`` is one of:

    - ``singular``          : kinematic speed ratio is infinite (l2 = 1).
    - ``self_locking``      : both the dynamic and the static case lock.
    - ``breakaway_lock``    : runs backdrivable, but the standstill breakaway
                              locks (stick-slip risk at start of reverse drive).
    - ``speed_drag_lock``   : dynamic case locks because of churning drag at
                              speed, while the standstill breakaway is possible.
    - ``breakaway_marginal``: static breakaway works but with < 20% margin.
    - ``good``              : dynamic running and static breakaway both smooth.
    """
    if dyn_res.singular or stat_res.singular:
        return "singular", "Singular (l2 = 1)"
    if not dyn_res.backdrivable and not stat_res.backdrivable:
        return "self_locking", "Self-Locking (dynamic and static breakaway both lock)"
    if dyn_res.backdrivable and not stat_res.backdrivable:
        return (
            "breakaway_lock",
            "Breakaway Lock (backdrivable while running, but self-locks at "
            "standstill breakaway / stick-slip risk)",
        )
    if not dyn_res.backdrivable and stat_res.backdrivable:
        return (
            "speed_drag_lock",
            "Speed-Drag Lock (churning drag locks the running case while the "
            "standstill breakaway stays possible)",
        )
    if stat_res.backdrive_tier == "Marginal":
        return (
            "breakaway_marginal",
            "Breakaway Marginal (static breakaway possible but below the 20% "
            "reverse-efficiency margin)",
        )
    return "good", "Good (dynamic running and static breakaway both backdrivable)"


def ring_shift_factor(
    zp: float,
    xp: float,
    zr: float,
    module: float,
    dc: float,
    alpha_deg: float,
) -> float:
    """Ring-gear profile shift for a zero-backlash internal mesh.

    The planet (teeth ``zp``, shift ``xp``) meshes with the ring (``zr``
    positive teeth) at the carrier radius ``dc``/2.  The operating
    pressure angle of the mesh follows from the centre distance:

        cos(a') = module * cos(a0) * (zr - zp) / dc

    Matching the tooth thicknesses at the operating pitch point (the
    planet tooth must exactly fill the ring tooth space) gives:

        Xr = (zr - zp) * (inv(a0) - inv(a')) / (2 * tan(a0)) - xp

    The backlash factor is deliberately left uncompensated so that the
    B input keeps creating flank clearance as before.
    """
    a0 = np.deg2rad(alpha_deg)
    cos_aw = np.clip(module * np.cos(a0) * (zr - zp) / dc, -1.0, 1.0)
    aw = np.arccos(cos_aw)
    inv_a0 = np.tan(a0) - a0
    inv_aw = np.tan(aw) - aw
    return float((zr - zp) * (inv_a0 - inv_aw) / (2.0 * np.tan(a0)) - xp)


def _hv_piecewise(s_start: float, s_end: float) -> float:
    """Exact tooth loss factor ``Hv`` over contact path ``[s_start, s_end]``.

    Positions are normalised by the base pitch ``p_b`` with the pitch point
    at ``s = 0`` (so ``s_start = -eps_1``, ``s_end = +eps_2`` and transverse
    contact ratio ``eps_a = s_end - s_start``).  Uses piecewise equal load
    sharing ``w(s) = 1 / N(s)`` across the ``N(s)`` simultaneously engaged
    tooth pairs:

        Hv = 2 * integral_{s_start}^{s_end} (|s| / N(s)) ds

    For standard pitch-straddling contact (``0 <= eps_1, eps_2 <= 1`` and
    ``1 <= eps_a <= 2``), this reduces identically to Ohlendorf's formula
    ``1 - eps_a + eps_1**2 + eps_2**2``.  Unlike the closed-form formula, it
    remains exact for profile-shifted all-recess / all-approach meshes and
    for high contact ratios (``eps_a > 2``).
    """
    eps_a = s_end - s_start
    if eps_a <= 0.0:
        return 1.0

    # Discontinuous theoretical contact (eps_a < 1): average |s| over the
    # active contact arc rather than artificially scaling down toward zero.
    if eps_a < 1.0:
        if s_start < 0.0 < s_end:
            return (s_start * s_start + s_end * s_end) / eps_a
        return abs(s_end * s_end - s_start * s_start) / eps_a

    n = int(np.floor(eps_a))
    frac = eps_a - n

    # Breakpoints where the number of simultaneous tooth pairs N(s) changes,
    # plus s = 0 if the contact path crosses the pitch point.
    pts: list[float] = [s_start, s_end]
    for k in range(n + 1):
        p1 = s_start + k
        if s_start < p1 < s_end:
            pts.append(p1)
        if frac > 1e-12:
            p2 = s_start + k + frac
            if s_start < p2 < s_end:
                pts.append(p2)
    if s_start < 0.0 < s_end:
        pts.append(0.0)
    pts.sort()

    hv = 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        if b - a <= 1e-12:
            continue
        mid_u = 0.5 * (a + b) - s_start
        rem = mid_u - np.floor(mid_u)
        n_pairs = (n + 1) if (frac > 1e-12 and rem < frac) else n
        hv += abs(b * b - a * a) / n_pairs
    return float(hv)


def _mean_s_piecewise(s_start: float, s_end: float) -> float:
    """Weighted mean contact coordinate ``s_bar = integral w(s) * s ds``.

    Uses the exact same piecewise equal load sharing ``w(s) = 1 / N(s)`` as
    :func:`_hv_piecewise`.  For symmetric meshes (``s_start = -s_end``),
    ``s_bar == 0.0`` identically, so the rolling factor reduces to
    ``tan(a_w)`` exactly as in the classic rolling-loss formulation.
    """
    eps_a = s_end - s_start
    if eps_a <= 0.0:
        return 0.0
    if eps_a < 1.0:
        return float(0.5 * (s_start + s_end))

    n = int(np.floor(eps_a))
    frac = eps_a - n

    pts: list[float] = [s_start, s_end]
    for k in range(n + 1):
        p1 = s_start + k
        if s_start < p1 < s_end:
            pts.append(p1)
        if frac > 1e-12:
            p2 = s_start + k + frac
            if s_start < p2 < s_end:
                pts.append(p2)
    pts.sort()

    s_bar = 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        if b - a <= 1e-12:
            continue
        mid_u = 0.5 * (a + b) - s_start
        rem = mid_u - np.floor(mid_u)
        n_pairs = (n + 1) if (frac > 1e-12 and rem < frac) else n
        s_bar += 0.5 * (b * b - a * a) / n_pairs
    return float(s_bar)


def _mesh_detail_fallback(
    base_slide: float,
    tan_a0: float,
    mu_d: float,
    mu_s: float,
    mu_r: float,
) -> MeshLossDetail:
    """Degenerate-geometry mesh fallback (``Hv = 1.0``, ``k_roll = tan(a0)``)."""
    k_s = float(base_slide)
    k_r = float(tan_a0)
    sl_d = mu_d * k_s
    sl_s = mu_s * k_s
    rl = mu_r * k_r
    return MeshLossDetail(
        contact_ratio=0.0,
        loss_factor_hv=1.0,
        geom_factor_k=k_s,
        mean_s_w=0.0,
        rolling_factor_k=k_r,
        slide_loss_dyn=sl_d,
        slide_loss_stat=sl_s,
        roll_loss=rl,
        efficiency_dyn=max(0.0, 1.0 - sl_d - rl),
        efficiency_stat=max(0.0, 1.0 - sl_s - rl),
        used_fallback=True,
    )


def _calc_mesh_detail_ext(
    z1: float,
    x1: float,
    z2: float,
    x2: float,
    module: float,
    dc: float,
    addendum: float,
    alpha_deg: float,
    mu_d: float,
    mu_s: float,
    mu_r: float,
) -> MeshLossDetail:
    """External gear mesh (Sun1-Planet1) sliding (dyn/stat) + rolling loss."""
    if z1 <= 0.0 or z2 <= 0.0 or module <= 0.0 or dc <= 0.0:
        return MeshLossDetail(used_fallback=True)
    base_slide = float(np.pi * (1.0 / z1 + 1.0 / z2))
    a0 = np.deg2rad(alpha_deg)
    cos_a0 = float(np.cos(a0))
    tan_a0 = max(0.0, float(np.tan(a0))) if cos_a0 > 1e-6 else 0.0
    if cos_a0 <= 0.0:
        return _mesh_detail_fallback(base_slide, tan_a0, mu_d, mu_s, mu_r)

    aw_cd = dc / 2.0
    rb1 = 0.5 * module * z1 * cos_a0
    rb2 = 0.5 * module * z2 * cos_a0
    cos_aw = (rb1 + rb2) / aw_cd
    ra1 = module * (0.5 * z1 + x1 + addendum)
    ra2 = module * (0.5 * z2 + x2 + addendum)
    pb = float(np.pi * module * cos_a0)

    if not (0.0 < cos_aw < 1.0) or ra1 <= rb1 or ra2 <= rb2 or pb <= 0.0:
        return _mesh_detail_fallback(base_slide, tan_a0, mu_d, mu_s, mu_r)

    aw = float(np.arccos(cos_aw))
    tan_aw = float(np.tan(aw))
    eps1 = float((np.sqrt(ra2 * ra2 - rb2 * rb2) - rb2 * tan_aw) / pb)
    eps2 = float((np.sqrt(ra1 * ra1 - rb1 * rb1) - rb1 * tan_aw) / pb)
    eps_a = eps1 + eps2
    if eps_a <= 0.0:
        return _mesh_detail_fallback(base_slide, tan_a0, mu_d, mu_s, mu_r)

    hv = float(_hv_piecewise(-eps1, eps2))
    mean_s = _mean_s_piecewise(-eps1, eps2)
    k_s = float(base_slide * hv)
    # External mesh: the rolling speed difference scales with 1/z1 - 1/z2.
    k_r = max(0.0, float(tan_aw + np.pi * (1.0 / z1 - 1.0 / z2) * mean_s))
    sl_d = mu_d * k_s
    sl_s = mu_s * k_s
    rl = mu_r * k_r
    return MeshLossDetail(
        contact_ratio=eps_a,
        loss_factor_hv=hv,
        geom_factor_k=k_s,
        mean_s_w=mean_s,
        rolling_factor_k=k_r,
        slide_loss_dyn=sl_d,
        slide_loss_stat=sl_s,
        roll_loss=rl,
        efficiency_dyn=max(0.0, 1.0 - sl_d - rl),
        efficiency_stat=max(0.0, 1.0 - sl_s - rl),
        used_fallback=False,
    )


def _calc_mesh_detail_int(
    zp: float,
    xp: float,
    zr_pos: float,
    xr_pre: float,
    module: float,
    dc: float,
    addendum: float,
    alpha_deg: float,
    mu_d: float,
    mu_s: float,
    mu_r: float,
) -> MeshLossDetail:
    """Internal gear mesh (Planet-Ring, ``zr_pos > zp > 0``) slide + rolling loss."""
    if zp <= 0.0 or zr_pos <= zp or module <= 0.0 or dc <= 0.0:
        return MeshLossDetail(used_fallback=True)
    base_slide = float(np.pi * (1.0 / zp - 1.0 / zr_pos))
    a0 = np.deg2rad(alpha_deg)
    cos_a0 = float(np.cos(a0))
    tan_a0 = max(0.0, float(np.tan(a0))) if cos_a0 > 1e-6 else 0.0
    if cos_a0 <= 0.0:
        return _mesh_detail_fallback(base_slide, tan_a0, mu_d, mu_s, mu_r)

    aw_cd = dc / 2.0
    rbp = 0.5 * module * zp * cos_a0
    rbr = 0.5 * module * zr_pos * cos_a0
    cos_aw = (rbr - rbp) / aw_cd
    rap = module * (0.5 * zp + xp + addendum)
    # Internal ring gear tip circle (innermost tooth tip radius):
    # GPG negates xr_pre internally, so post-convention shift is -xr_pre.
    rar = module * (0.5 * zr_pos - xr_pre - addendum)
    pb = float(np.pi * module * cos_a0)

    if not (0.0 < cos_aw < 1.0) or rap <= rbp or rar <= rbr or pb <= 0.0:
        return _mesh_detail_fallback(base_slide, tan_a0, mu_d, mu_s, mu_r)

    aw = float(np.arccos(cos_aw))
    tan_aw = float(np.tan(aw))
    eps_p = float((np.sqrt(rap * rap - rbp * rbp) - rbp * tan_aw) / pb)
    eps_r = float((rbr * tan_aw - np.sqrt(rar * rar - rbr * rbr)) / pb)
    eps_a = eps_p + eps_r
    if eps_a <= 0.0:
        return _mesh_detail_fallback(base_slide, tan_a0, mu_d, mu_s, mu_r)

    hv = float(_hv_piecewise(-eps_r, eps_p))
    mean_s = _mean_s_piecewise(-eps_r, eps_p)
    k_s = float(base_slide * hv)
    # Internal mesh: both flanks curve the same way, so the rolling speed
    # difference scales with 1/zp + 1/zr.
    k_r = max(0.0, float(tan_aw + np.pi * (1.0 / zp + 1.0 / zr_pos) * mean_s))
    sl_d = mu_d * k_s
    sl_s = mu_s * k_s
    rl = mu_r * k_r
    return MeshLossDetail(
        contact_ratio=eps_a,
        loss_factor_hv=hv,
        geom_factor_k=k_s,
        mean_s_w=mean_s,
        rolling_factor_k=k_r,
        slide_loss_dyn=sl_d,
        slide_loss_stat=sl_s,
        roll_loss=rl,
        efficiency_dyn=max(0.0, 1.0 - sl_d - rl),
        efficiency_stat=max(0.0, 1.0 - sl_s - rl),
        used_fallback=False,
    )


@dataclass
class CheckResult:
    """Results of every geometric feasibility check (status strings)."""

    non_factorizing_1: str = ""
    equal_distance_1: str = ""
    planets_interference_1: str = ""
    involute_interference_1: str = ""
    trimming_interference_1: str = ""
    teeth_number_integer_1: str = ""


class PGS:
    """Planetary Gear Set sizing calculator.

    Set the input attributes, then call :meth:`calc`, optionally followed
    by :meth:`output` (stdout report) and :meth:`checks_run` (geometric
    feasibility checks).
    """

    def __init__(self) -> None:
        # --- Inputs ---
        self.gear_type: int = 1
        self.pressure_angle: float = 20.0
        self.module1: float = 0.5
        self.module2: float = 0.5
        self.num_planets: int = 4
        self.zp2: float = 18.0
        self.zs1: float = 16.0
        self.shift_s1: float = 0.0
        self.shift_p1: float = 0.0
        self.shift_p2: float = 0.0
        self.addendum_factor: float = 1.0
        # Tooth-surface friction: dynamic sliding (running), static sliding
        # (standstill breakaway) and rolling.
        self.friction_coeff: float = DEFAULT_FRICTION_COEFF
        self.static_friction_coeff: float = DEFAULT_STATIC_FRICTION_COEFF
        self.rolling_friction_coeff: float = DEFAULT_ROLLING_FRICTION_COEFF
        self.bearing_coeff_input: float = DEFAULT_BEARING_COEFF_INPUT
        self.bearing_coeff_planet: float = DEFAULT_BEARING_COEFF_PLANET
        self.bearing_coeff_carrier: float = DEFAULT_BEARING_COEFF_CARRIER
        self.bearing_coeff_output: float = DEFAULT_BEARING_COEFF_OUTPUT
        self.seal_loss: float = DEFAULT_SEAL_LOSS
        self.churning_coeff: float = DEFAULT_CHURNING_COEFF
        # Rated input-shaft speed [rpm] and rated input-shaft torque [Nm].
        # ``ns1`` is the rated speed; the rated torque only sets the load
        # reference of the sensitivity charts (T_out,ref = T_in * |i|).
        self.ns1: float = 1000.0
        self.rated_input_torque: float = DEFAULT_RATED_INPUT_TORQUE
        # --- Stage-1 teeth & diameters ---
        self.zr1: float = 0.0
        self.zp1: float = 0.0
        self.ds1: float = 0.0
        self.dp1: float = 0.0
        self.dr1: float = 0.0
        self.dc: float = 0.0
        self.gp1s: float = 0.0
        # --- Stage-2 (Wolfrom) teeth, diameters & ratios ---
        self.zr2: float = 0.0
        self.zs2: float = 0.0
        self.dp2: float = 0.0
        self.ds2: float = 0.0
        self.dr2: float = 0.0
        self.gr2p2: float = 0.0
        self.g1: float = 0.0
        self.g2: float = 0.0
        self.g22: float = 0.0
        self.l1: float = 0.0
        self.l2: float = 0.0
        # --- Wolfrom operating speeds [rpm] (Ring1 fixed, Type-3K) ---
        self.n_carrier: float = 0.0
        self.n_ring1: float = 0.0
        self.n_planet: float = 0.0
        self.n_output: float = 0.0
        # --- Operating speeds of the other two lockup configurations ---
        # Ring2 fixed, carrier output (ratio g1):
        self.n_g1_carrier: float = 0.0
        self.n_g1_ring1: float = 0.0
        self.n_g1_planet: float = 0.0
        # Carrier fixed, ring2 output (ratio g2):
        self.n_g2_planet: float = 0.0
        self.n_g2_ring1: float = 0.0
        self.n_g2_ring2: float = 0.0
        # --- Simple-only ratios ---
        self.g3: float = 0.0
        self.g4: float = 0.0
        # --- Simple operating speeds [rpm] ---
        # "Carrier Fixed, Ring1 Output" (star train; carrier stationary):
        self.n_cf_sun: float = 0.0
        self.n_cf_carrier: float = 0.0
        self.n_cf_ring: float = 0.0
        self.n_cf_planet: float = 0.0
        # "Ring1 Fixed, Carrier Output" (classic reduction):
        self.n_rf_sun: float = 0.0
        self.n_rf_carrier: float = 0.0
        self.n_rf_ring: float = 0.0
        self.n_rf_planet: float = 0.0
        # --- Efficiency & backdrivability ---
        self.mesh_losses: dict[str, MeshLossInfo] = {}
        self.mesh_losses_detail: dict[str, MeshLossDetail] = {}
        self.mesh_losses_static: dict[str, MeshLossInfo] = {}
        self.loss_breakdown: LossBreakdown = LossBreakdown()
        self.eff: dict[str, EfficiencyResult] = {}
        self.eff_static: dict[str, EfficiencyResult] = {}
        # --- Check results ---
        self.checks: CheckResult = CheckResult()

    @property
    def is_wolfrom(self) -> bool:
        """Whether this design is a Wolfrom (two-stage) gear set."""
        return self.gear_type != 0

    @property
    def bearing_coeff(self) -> float:
        """Backward-compatible alias returning the planet bearing coeff."""
        return self.bearing_coeff_planet

    @bearing_coeff.setter
    def bearing_coeff(self, value: float) -> None:
        """Set all four bearing friction coefficients uniformly."""
        v = float(value)
        self.bearing_coeff_input = v
        self.bearing_coeff_planet = v
        self.bearing_coeff_carrier = v
        self.bearing_coeff_output = v

    # ------------------------------------------------------------------ calc
    def calc(self) -> None:
        """Compute derived teeth counts, diameters and ratios."""
        # Both ring tooth counts (Zr1 and, for a Wolfrom, Zr2) are entered
        # directly in the UI (stored negative for the internal rings) and
        # kept as whole numbers.  The stage-1 equal-distance condition fixes
        # the planet1 count:  |zr1| = zs1 + 2*zp1.
        self.zr1 = -float(np.floor(abs(self.zr1) + 0.5))
        if self.is_wolfrom:
            self.zr2 = -float(np.floor(abs(self.zr2) + 0.5))
        self.zp1 = (-self.zr1 - self.zs1) / 2

        self.ds1 = self.zs1 * self.module1
        self.dp1 = self.zp1 * self.module1
        self.dr1 = -self.zr1 * self.module1
        # Carrier diameter: operating centre distance of the shifted
        # sun-planet mesh (linear model - consistent with the offset
        # circle radii m*(z/2 + X) drawn by the generators):
        #   dc/2 = m1*(zs1 + zp1)/2 + m1*(xs1 + xp1)
        self.dc = (self.ds1 + self.dp1
                   + 2.0 * self.module1 * (self.shift_s1 + self.shift_p1))
        self.gp1s = self.dp1 / self.ds1

        if self.is_wolfrom:
            self._calc_stage2()
        else:
            self.g3 = round(1 - self.zr1 / self.zs1, ROUND_PRECISION)
            self.g4 = -round(-self.zr1 / self.zs1, ROUND_PRECISION)
            self._calc_simple_speeds()

        self._calc_efficiency()

    def _calc_simple_speeds(self) -> None:
        """Stage-1 operating speeds [rpm] for the two Simple lockups."""
        # Carrier fixed, Ring1 output (star train): the carrier is clamped at
        # 0.  The external sun-planet mesh gives
        #   n_p = -(zs/zp)*ns1,  then the internal planet-ring mesh gives
        #   n_r = n_c + (zp/|zr|)*(n_p - n_c).
        self.n_cf_sun = self.ns1
        self.n_cf_carrier = 0.0
        self.n_cf_planet = -self.ns1 / self.gp1s
        self.n_cf_ring = round(
            (self.zp1 / -self.zr1) * self.n_cf_planet,
            ROUND_PRECISION)

        # Ring1 fixed, carrier output (classic reduction):
        #   n_c = ns1/g3,  n_p = n_c*(1 - |zr|/zp),  n_r = 0.
        self.n_rf_sun = self.ns1
        self.n_rf_carrier = self.ns1 / self.g3
        self.n_rf_ring = 0.0
        self.n_rf_planet = (
            self.n_rf_carrier * (1.0 - (-self.zr1) / self.zp1))

    def _calc_stage2(self) -> None:
        # Stage-2 planets sit on the shared carrier radius; both ring
        # counts are independent inputs and Ring2's profile shift absorbs
        # the mesh mismatch (see finalize_parameters).
        self.dp2 = self.zp2 * self.module2
        self.ds2 = self.dc - self.dp2
        self.zs2 = self.ds2 / self.module2
        self.dr2 = -self.zr2 * self.module2
        self.gr2p2 = self.dr2 / self.dp2

        self.g1 = round(1 + self.gr2p2 * self.gp1s, ROUND_PRECISION)
        self.g2 = -round(self.gr2p2 * self.gp1s, ROUND_PRECISION)
        self.l1 = self.dr1 / self.ds1
        self.l2 = (self.dr1 * self.dp2) / (self.dr2 * self.dp1)
        self.g22 = round((1 + self.l1) / (1 - self.l2), ROUND_PRECISION)
        if self.l2 > 1:
            self.g22 = -self.g22

        # Operating speeds [rpm] for the Type-3K assembly (Ring1 fixed,
        # Sun1 input, Ring2 output, carrier free):
        #   Ring1 fixed:  n_s1 = (1 + l1) * n_c            ->  n_c
        #   Stage-1 mesh: n_p - n_c = (zr1/zp1) * (n_r1 - n_c)  ->  n_p (Gp1, Gp2)
        #   Stage-2 mesh: n_r2 = (1 - l2) * n_c            ->  n_r2
        #   Ring1 back-solved from the same chain:         ->  n_r1 (= 0 by design)
        self.n_carrier = self.ns1 / (1.0 + self.l1)
        # Note: self.zr1 is stored negative (internal teeth); using its
        # magnitude keeps the fixed-frame directions physical:
        #   n_p - n_c = -(|zr1|/zp1) * n_c  (planet walks on the fixed ring)
        self.n_planet = self.n_carrier * (1.0 - (-self.zr1) / self.zp1)
        self.n_output = self.n_carrier * (1.0 - self.l2)
        self.n_ring1 = round(
            self.n_carrier
            + (self.zp1 / -self.zr1) * (self.n_planet - self.n_carrier),
            ROUND_PRECISION)

        # Config B -- Ring2 fixed, carrier output (ns1/g1 = nc):
        #   Stage-2 internal mesh:  n_p - n_c = -(zr2/zp2) * n_c
        #   Stage-1 external mesh:  n_s1 - n_c = -gp1s * (n_p - n_c)
        #   -> n_s1 = (1 + gp1s*gr2p2) * n_c, i.e. nc = ns1 / g1
        #   Stage-1 internal mesh back-solves ring1.
        self.n_g1_carrier = self.ns1 / self.g1
        self.n_g1_planet = self.n_g1_carrier * (1.0 - self.gr2p2)
        self.n_g1_ring1 = round(
            self.n_g1_carrier
            + (self.zp1 / -self.zr1) * (self.n_g1_planet - self.n_g1_carrier),
            ROUND_PRECISION)

        # Config C -- Carrier fixed, ring2 output:
        #   Stage-1 external mesh:  n_p = -(zs1/zp1) * ns1
        #   Stage-1 internal mesh:  n_r1 = (zp1/zr1) * n_p
        #   Stage-2 internal mesh:  n_r2 = (zp2/zr2) * n_p (= ns1 / g2)
        self.n_g2_planet = -self.ns1 / self.gp1s
        self.n_g2_ring1 = round((self.zp1 / -self.zr1) * self.n_g2_planet,
                                ROUND_PRECISION)
        self.n_g2_ring2 = round(self.n_g2_planet / self.gr2p2,
                                ROUND_PRECISION)

    # ----------------------------------------------------------- efficiency
    @staticmethod
    def _build_eff_result(
        eta_f: float | None,
        eta_r: float | None,
        *,
        eta_f_load: float | None = None,
        eta_r_load: float | None = None,
        parasitic: float = 0.0,
        stages_forward: list[float] | None = None,
        stages_reverse: list[float] | None = None,
        mu_lock: float | None = None,
        singular: bool = False,
    ) -> EfficiencyResult:
        """Build an EfficiencyResult with 3-tier detail and 2-tier conclusion."""
        if singular or eta_f is None or eta_r is None:
            return EfficiencyResult(
                forward_eff=None,
                reverse_eff=None,
                forward_load_eff=None,
                reverse_load_eff=None,
                parasitic_loss=parasitic,
                backdrive_tier="Self-Locking",
                backdrive_detail=(
                    "Self-Locking (Singular ratio l2 = 1: kinematic speed ratio "
                    "is infinite; non-backdrivable)"
                ),
                backdrivable=False,
                mu_lock=mu_lock,
                singular=True,
            )

        if mu_lock is not None:
            if mu_lock <= 0.0:
                lock_note = (
                    "self-locks even at mu = 0.0000 "
                    "(due to bearing/seal/churning losses)"
                )
            else:
                lock_note = f"self-locks at mu >= {mu_lock:.4f}"
        else:
            lock_note = "no kinematic self-locking"

        if eta_r <= 0.0:
            return EfficiencyResult(
                forward_eff=max(0.0, eta_f),
                reverse_eff=eta_r,
                forward_load_eff=eta_f_load,
                reverse_load_eff=eta_r_load,
                parasitic_loss=parasitic,
                stages_forward=stages_forward,
                stages_reverse=stages_reverse,
                backdrive_tier="Self-Locking",
                backdrive_detail=(
                    "Self-Locking (eta_R <= 0%: non-backdrivable due to "
                    f"combined losses; {lock_note})"
                ),
                backdrivable=False,
                mu_lock=mu_lock,
            )
        if eta_r < BACKDRIVE_MARGINAL_THRESHOLD:
            return EfficiencyResult(
                forward_eff=max(0.0, eta_f),
                reverse_eff=eta_r,
                forward_load_eff=eta_f_load,
                reverse_load_eff=eta_r_load,
                parasitic_loss=parasitic,
                stages_forward=stages_forward,
                stages_reverse=stages_reverse,
                backdrive_tier="Marginal",
                backdrive_detail=(
                    "Marginal (0% < eta_R < 20%: theoretically backdrivable, "
                    "but sensitive to static friction & drag variation; "
                    f"{lock_note})"
                ),
                backdrivable=True,
                mu_lock=mu_lock,
            )
        return EfficiencyResult(
            forward_eff=max(0.0, eta_f),
            reverse_eff=eta_r,
            forward_load_eff=eta_f_load,
            reverse_load_eff=eta_r_load,
            parasitic_loss=parasitic,
            stages_forward=stages_forward,
            stages_reverse=stages_reverse,
            backdrive_tier="Good",
            backdrive_detail=(
                "Good (eta_R >= 20%: smoothly backdrivable; "
                f"{lock_note})"
            ),
            backdrivable=True,
            mu_lock=mu_lock,
        )

    @staticmethod
    def _wolfrom_3k_reverse_total(
        mu: float,
        l1: float,
        l2: float,
        k1: float,
        k2: float,
        k3: float,
        psi_b1: float,
        psi_b2: float,
        psi_b3: float,
        eta_b_shaft: float,
        parasitic: float,
    ) -> float:
        """Evaluate total Type-3K reverse efficiency as a function of ``mu``."""
        e1 = max(0.0, 1.0 - mu * k1 - psi_b1)
        e2 = max(0.0, 1.0 - mu * k2 - psi_b2)
        e3 = max(0.0, 1.0 - mu * k3 - psi_b3)
        if e1 <= 0.0 or e2 <= 0.0 or e3 <= 0.0 or eta_b_shaft <= 0.0:
            return -1.0
        if l2 < 1.0:
            eta_r_core = (e1 * (1.0 + l1) / (e3 * (e1 * e2 + l1))) * (
                (e2 * e3 - l2) / (1.0 - l2)
            )
        else:
            eta_r_core = (e1 * (1.0 + l1) / (e1 + e2 * l1)) * (
                (e2 * e3 * l2 - 1.0) / (l2 - 1.0)
            )
        return eta_b_shaft * eta_r_core - parasitic

    def _solve_mu_lock_wolfrom(
        self,
        l1: float,
        l2: float,
        k1: float,
        k2: float,
        k3: float,
        psi_b1: float,
        psi_b2: float,
        psi_b3: float,
        eta_b_shaft: float,
        parasitic: float,
    ) -> float | None:
        """Solve for the critical mesh friction coefficient ``mu_lock`` where
        total Type-3K reverse efficiency reaches zero (including bearing, seal,
        and speed-dependent churning losses).
        """
        if abs(1.0 - l2) < 1e-12 or l2 <= 0.0:
            return None
        if k1 <= 0.0 and k2 <= 0.0 and k3 <= 0.0:
            return None

        def f(mu_val: float) -> float:
            return self._wolfrom_3k_reverse_total(
                mu_val, l1, l2, k1, k2, k3,
                psi_b1, psi_b2, psi_b3, eta_b_shaft, parasitic,
            )

        if f(0.0) <= 0.0:
            return 0.0

        # Upper bracket where at least one mesh efficiency drops to zero.
        caps = [
            (1.0 - pb) / k
            for k, pb in ((k1, psi_b1), (k2, psi_b2), (k3, psi_b3))
            if k > 0.0 and pb < 1.0
        ]
        if not caps:
            return 0.0
        hi = min(caps)
        if f(hi) > 0.0:
            return None
        lo = 0.0
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            if f(mid) > 0.0:
                lo = mid
            else:
                hi = mid
        return float(0.5 * (lo + hi))

    def _calc_loss_breakdown(self) -> LossBreakdown:
        """Compute separated bearing, seal and speed-dependent churning losses.

        Bearing losses are separated into four independent bearing groups whose
        dimensionless leverage factors ``k`` are derived from the gear geometry:

        - **Input Shaft Bearing** (``bearing_coeff_input``):
          ``d_in = clip(ds1 - 6*m1, 0.35*ds1, 0.75*ds1)``, ``k_in = d_in / ds1``,
          ``psi_in = (mu_b_in / cos(alpha0)) * k_in``.
        - **Planet Pin Bearings** (``bearing_coeff_planet``, inside carrier loop):
          ``d_pin = clip(dp_min - 10*m_min, 0.25*dp_min, 0.70*dp_min)``,
          ``psi_b1 = psi_b2 = (mu_b_p / cos(alpha0)) * (d_pin / dp1)``,
          ``psi_b3 = (mu_b_p / cos(alpha0)) * (d_pin / dp2)`` (Wolfrom).
        - **Carrier Bearing** (``bearing_coeff_carrier``, active only for
          Wolfrom Type-3K free-rotating carrier; zero when carrier is fixed;
          merged into Output Shaft Bearing when carrier is the output):
          ``d_car = dc``, ``k_car = dc / (ds1 + dr1) = (dc / ds1) / (1 + l1)``,
          ``psi_car = (mu_b_c / cos(alpha0)) * k_car``.
        - **Output Shaft Bearing** (``bearing_coeff_output``):
          * Ring output (Gr2 for Wolfrom, Gr1 for Simple):
            ``d_out_r = dr_out + 4*m_out``, ``k_out_r = d_out_r / dr_out``.
          * Carrier output (Ring2 Fixed / Simple Ring1 Fixed; applied once
            without double-counting Carrier Bearing):
            ``d_out_c = 0.5 * (ds1 + dc)``, ``k_out_c = d_out_c / dc``.
        - Seal loss (load-independent parasitic): ``zeta_s = max(0, seal_loss)``.
        - Churning loss (load-independent, speed-dependent parasitic):
          ``zeta_c = max(0, churning_coeff) * (|ns1| / 1000 rpm)**2``.
        """
        mu_b_in = max(0.0, float(self.bearing_coeff_input))
        mu_b_p = max(0.0, float(self.bearing_coeff_planet))
        mu_b_c = max(0.0, float(self.bearing_coeff_carrier))
        mu_b_out = max(0.0, float(self.bearing_coeff_output))
        seal = max(0.0, float(self.seal_loss))
        kc = max(0.0, float(self.churning_coeff))
        a0 = np.deg2rad(self.pressure_angle)
        cos_a0 = float(np.cos(a0)) if np.cos(a0) > 1e-6 else 1.0

        # 1. Input shaft bearing (Gs1)
        if self.ds1 > 0.0:
            input_dia = float(
                np.clip(
                    self.ds1 - 6.0 * self.module1,
                    0.35 * self.ds1,
                    0.75 * self.ds1,
                )
            )
            k_input = input_dia / self.ds1
        else:
            input_dia = 0.0
            k_input = 0.0
        psi_b_in = (mu_b_in / cos_a0) * k_input
        eta_b_in = max(0.0, 1.0 - psi_b_in)

        # 2. Planet pin bearings (inside carrier power loop)
        if self.is_wolfrom and self.dp1 > 0.0 and self.dp2 > 0.0:
            if self.dp1 <= self.dp2:
                dp_min, m_min = self.dp1, self.module1
            else:
                dp_min, m_min = self.dp2, self.module2
        else:
            dp_min, m_min = max(0.0, self.dp1), self.module1

        if dp_min > 0.0:
            pin_dia = float(
                np.clip(dp_min - 10.0 * m_min, 0.25 * dp_min, 0.70 * dp_min)
            )
        else:
            pin_dia = 0.0

        psi_b1 = (mu_b_p / cos_a0) * (pin_dia / self.dp1) if self.dp1 > 0.0 else 0.0
        psi_b2 = psi_b1
        psi_b3 = (
            (mu_b_p / cos_a0) * (pin_dia / self.dp2)
            if (self.is_wolfrom and self.dp2 > 0.0)
            else 0.0
        )

        # 3. Carrier bearing (Wolfrom Type-3K free-rotating carrier only)
        if self.is_wolfrom and self.dc > 0.0 and (self.ds1 + self.dr1) > 0.0:
            carrier_dia = float(self.dc)
            k_carrier = carrier_dia / (self.ds1 + self.dr1)
        else:
            carrier_dia = 0.0
            k_carrier = 0.0
        psi_b_car = (mu_b_c / cos_a0) * k_carrier
        eta_b_car = max(0.0, 1.0 - psi_b_car)

        # 4. Output shaft bearing (Ring output vs. Carrier output)
        dr_out, m_out = (
            (self.dr2, self.module2) if self.is_wolfrom else (self.dr1, self.module1)
        )
        if dr_out > 0.0:
            output_ring_dia = float(dr_out + 4.0 * m_out)
            k_output_ring = output_ring_dia / dr_out
        else:
            output_ring_dia = 0.0
            k_output_ring = 0.0
        psi_b_out_ring = (mu_b_out / cos_a0) * k_output_ring
        eta_b_out_ring = max(0.0, 1.0 - psi_b_out_ring)

        if self.dc > 0.0:
            output_carrier_dia = float(0.5 * (self.ds1 + self.dc))
            k_output_carrier = output_carrier_dia / self.dc
        else:
            output_carrier_dia = 0.0
            k_output_carrier = 0.0
        psi_b_out_car = (mu_b_out / cos_a0) * k_output_carrier
        eta_b_out_car = max(0.0, 1.0 - psi_b_out_car)

        eta_b_shaft = (
            eta_b_in * eta_b_car * eta_b_out_ring
            if self.is_wolfrom
            else eta_b_in * eta_b_out_car
        )

        speed_ratio = abs(float(self.ns1)) / CHURNING_REF_SPEED_RPM
        churning = kc * (speed_ratio ** 2)
        sun_pitch_vel = float(
            np.pi * abs(self.ds1) * abs(float(self.ns1)) / 60000.0
        )

        return LossBreakdown(
            input_dia=input_dia,
            pin_dia=pin_dia,
            carrier_dia=carrier_dia,
            output_ring_dia=output_ring_dia,
            output_carrier_dia=output_carrier_dia,
            k_input=k_input,
            k_carrier=k_carrier,
            k_output_ring=k_output_ring,
            k_output_carrier=k_output_carrier,
            bearing_input=psi_b_in,
            bearing_mesh1=psi_b1,
            bearing_mesh2=psi_b2,
            bearing_mesh3=psi_b3,
            bearing_carrier=psi_b_car,
            bearing_output_ring=psi_b_out_ring,
            bearing_output_carrier=psi_b_out_car,
            bearing_input_eff=eta_b_in,
            bearing_carrier_eff=eta_b_car,
            bearing_output_ring_eff=eta_b_out_ring,
            bearing_output_carrier_eff=eta_b_out_car,
            bearing_shaft_eff=eta_b_shaft,
            seal_loss=seal,
            churning_loss=churning,
            sun_pitch_vel=sun_pitch_vel,
        )

    @staticmethod
    def _to_std_mesh(info: MeshLossDetail, *, static: bool) -> MeshLossInfo:
        """Convert a :class:`MeshLossDetail` to the legacy ``MeshLossInfo`` shape."""
        return MeshLossInfo(
            contact_ratio=info.contact_ratio,
            loss_factor_hv=info.loss_factor_hv,
            geom_factor_k=info.geom_factor_k,
            efficiency=info.efficiency_stat if static else info.efficiency_dyn,
            used_fallback=info.used_fallback,
        )

    @property
    def primary_config_key(self) -> str:
        """Primary lockup key: Type-3K for Wolfrom, Ring1-Fixed for Simple."""
        return "type_3k" if self.is_wolfrom else "ring1_fixed"

    @property
    def primary_efficiency(self) -> EfficiencyResult | None:
        """Dynamic (running) efficiency result of the primary lockup config."""
        return self.eff.get(self.primary_config_key)

    @property
    def primary_efficiency_static(self) -> EfficiencyResult | None:
        """Static breakaway efficiency result of the primary lockup config."""
        return self.eff_static.get(self.primary_config_key)

    def _calc_efficiency(self) -> None:
        """Compute running (dynamic) and standstill (static breakaway) efficiency.

        Three tooth-surface friction regimes are evaluated on the same geometry:

        - **Dynamic sliding** (``friction_coeff`` = ``mu_d``): normal running.
        - **Static sliding** (``static_friction_coeff`` = ``mu_s``): standstill
          breakaway, evaluated with ``ns1 = 0`` so that the churning loss is
          exactly zero.
        - **Rolling** (``rolling_friction_coeff`` = ``mu_r``): acts in both
          regimes and is folded into every single-mesh efficiency.

        Setting ``mu_r = 0`` and ``mu_s = mu_d`` reproduces the previous
        (pure sliding) model exactly.
        """
        mu_d = max(0.0, float(self.friction_coeff))
        mu_s = max(0.0, float(self.static_friction_coeff))
        mu_r = max(0.0, float(self.rolling_friction_coeff))

        zr1_pos = -self.zr1
        xr1 = (
            ring_shift_factor(
                self.zp1, self.shift_p1, zr1_pos,
                self.module1, self.dc, self.pressure_angle,
            )
            if self.dc > 0.0 and zr1_pos > self.zp1 > 0.0
            else 0.0
        )
        m1 = _calc_mesh_detail_ext(
            self.zs1, self.shift_s1, self.zp1, self.shift_p1,
            self.module1, self.dc, self.addendum_factor,
            self.pressure_angle, mu_d, mu_s, mu_r,
        )
        m2 = _calc_mesh_detail_int(
            self.zp1, self.shift_p1, zr1_pos, xr1,
            self.module1, self.dc, self.addendum_factor,
            self.pressure_angle, mu_d, mu_s, mu_r,
        )
        self.loss_breakdown = self._calc_loss_breakdown()

        detail: dict[str, MeshLossDetail] = {
            "Gs1-Gp1": m1,
            "Gp1-Gr1": m2,
        }
        if self.is_wolfrom:
            zr2_pos = -self.zr2
            xr2 = (
                ring_shift_factor(
                    self.zp2, self.shift_p2, zr2_pos,
                    self.module2, self.dc, self.pressure_angle,
                )
                if self.dc > 0.0 and zr2_pos > self.zp2 > 0.0
                else 0.0
            )
            detail["Gp2-Gr2"] = _calc_mesh_detail_int(
                self.zp2, self.shift_p2, zr2_pos, xr2,
                self.module2, self.dc, self.addendum_factor,
                self.pressure_angle, mu_d, mu_s, mu_r,
            )

        self.mesh_losses_detail = detail
        self.mesh_losses = {
            key: self._to_std_mesh(value, static=False)
            for key, value in detail.items()
        }
        self.mesh_losses_static = {
            key: self._to_std_mesh(value, static=True)
            for key, value in detail.items()
        }

        if self.is_wolfrom:
            meshes = (detail["Gs1-Gp1"], detail["Gp1-Gr1"], detail["Gp2-Gr2"])
            self.eff = self._eval_wolfrom_regime(*meshes, is_static=False)
            self.eff_static = self._eval_wolfrom_regime(*meshes, is_static=True)
        else:
            meshes = (detail["Gs1-Gp1"], detail["Gp1-Gr1"])
            self.eff = self._eval_simple_regime(*meshes, is_static=False)
            self.eff_static = self._eval_simple_regime(*meshes, is_static=True)

    def _eval_wolfrom_regime(
        self,
        m1: MeshLossDetail,
        m2: MeshLossDetail,
        m3: MeshLossDetail,
        *,
        is_static: bool,
    ) -> dict[str, EfficiencyResult]:
        """Evaluate every Wolfrom lockup for one friction regime."""
        lb = self.loss_breakdown
        eff1 = m1.efficiency_stat if is_static else m1.efficiency_dyn
        eff2 = m2.efficiency_stat if is_static else m2.efficiency_dyn
        eff3 = m3.efficiency_stat if is_static else m3.efficiency_dyn

        # Planet-pin bearing and tooth rolling loss both live inside the
        # carrier power loop, so both are subtracted from each mesh.
        e1 = max(0.0, eff1 - lb.bearing_mesh1)
        e2 = max(0.0, eff2 - lb.bearing_mesh2)
        e3 = max(0.0, eff3 - lb.bearing_mesh3)
        # External support bearings per lockup configuration:
        # - Type-3K (Carrier Free, Ring2 Output): Input + Carrier + Output(Ring2)
        # - Ring2 Fixed (Carrier Output): Input + Output(Carrier) once (no double-count)
        # - Carrier Fixed (Ring2 Output): Input + Output(Ring2) (Carrier stationary)
        eta_ext_3k = (
            lb.bearing_input_eff
            * lb.bearing_carrier_eff
            * lb.bearing_output_ring_eff
        )
        eta_ext_r2f = lb.bearing_input_eff * lb.bearing_output_carrier_eff
        eta_ext_cf = lb.bearing_input_eff * lb.bearing_output_ring_eff
        # At standstill breakaway (ns1 = 0) the churning loss is strictly zero.
        parasitic = lb.seal_loss if is_static else (lb.seal_loss + lb.churning_loss)
        l1, l2 = self.l1, self.l2

        # Config A: Type-3K (Carrier Free, Ring1 Fixed, Ring2 Output)
        if abs(1.0 - l2) < 1e-12 or l2 <= 0.0:
            eff_3k = self._build_eff_result(
                None, None, parasitic=parasitic, singular=True
            )
        else:
            if l2 < 1.0:
                eta_f_core = ((1.0 + e1 * e2 * l1) / (1.0 + l1)) * (
                    (1.0 - l2) / (1.0 - e2 * e3 * l2)
                )
                if e1 <= 0.0 or e2 <= 0.0 or e3 <= 0.0:
                    eta_r_core = -1.0
                else:
                    eta_r_core = (e1 * (1.0 + l1) / (e3 * (e1 * e2 + l1))) * (
                        (e2 * e3 - l2) / (1.0 - l2)
                    )
            else:
                eta_f_core = (e3 * (e2 + e1 * l1) / (1.0 + l1)) * (
                    (l2 - 1.0) / (l2 - e2 * e3)
                )
                if e1 <= 0.0 or e2 <= 0.0 or e3 <= 0.0:
                    eta_r_core = -1.0
                else:
                    eta_r_core = (e1 * (1.0 + l1) / (e1 + e2 * l1)) * (
                        (e2 * e3 * l2 - 1.0) / (l2 - 1.0)
                    )
            eta_f_load = eta_ext_3k * eta_f_core
            eta_r_load = eta_ext_3k * eta_r_core if eta_r_core > 0.0 else eta_r_core
            eta_f_tot = max(0.0, eta_f_load - parasitic)
            eta_r_tot = eta_r_load - parasitic
            # The rolling loss rolls into the same carrier-loop budget as the
            # planet-pin bearing loss, so it shifts the self-locking threshold
            # mu_lock exactly like psi_b does.
            mu_lock = self._solve_mu_lock_wolfrom(
                l1, l2,
                m1.geom_factor_k, m2.geom_factor_k, m3.geom_factor_k,
                lb.bearing_mesh1 + m1.roll_loss,
                lb.bearing_mesh2 + m2.roll_loss,
                lb.bearing_mesh3 + m3.roll_loss,
                eta_ext_3k, parasitic,
            )
            eff_3k = self._build_eff_result(
                eta_f_tot, eta_r_tot,
                eta_f_load=eta_f_load,
                eta_r_load=eta_r_load,
                parasitic=parasitic,
                mu_lock=mu_lock,
            )

        # Config B: Ring2 Fixed, Carrier Output (Ring1 idling; Mesh 1 + Mesh 3)
        # Carrier is the output shaft: Output Shaft Bearing applied once (no Carrier Bearing double-counting).
        e13 = e1 * e3
        p_b = self.gr2p2 * self.gp1s
        eta_f_b_load = eta_ext_r2f * ((1.0 + e13 * p_b) / (1.0 + p_b))
        eta_r_b_load = (
            eta_ext_r2f * ((e13 * (1.0 + p_b)) / (e13 + p_b))
            if (e13 + p_b) > 0.0
            else 0.0
        )
        eff_b = self._build_eff_result(
            max(0.0, eta_f_b_load - parasitic),
            eta_r_b_load - parasitic,
            eta_f_load=eta_f_b_load,
            eta_r_load=eta_r_b_load,
            parasitic=parasitic,
        )

        # Config C: Carrier Fixed, Ring2 Output (simple 2-mesh train; Carrier stationary)
        eta_c_load = eta_ext_cf * e13
        eff_c = self._build_eff_result(
            max(0.0, eta_c_load - parasitic),
            eta_c_load - parasitic,
            eta_f_load=eta_c_load,
            eta_r_load=eta_c_load,
            parasitic=parasitic,
        )

        return {
            "type_3k": eff_3k,
            "ring2_fixed": eff_b,
            "carrier_fixed": eff_c,
        }

    def _simple_stage_efficiencies(
        self,
        eta_f_core: float,
        eta_r_core: float,
        eta_ext: float,
        stage_ratio: float,
        *,
        is_static: bool = False,
    ) -> tuple[list[float], list[float]]:
        """Compute 1-, 2- and 3-stage Simple total efficiencies.

        Per-stage core (mesh + planet pin bearing) efficiencies multiply per
        stage, external input/output shaft bearings and housing seal loss apply
        once, and each downstream stage's churning loss scales down with
        ``1 / stage_ratio**(2*j)``.  In the static breakaway regime the
        churning term is dropped entirely (``ns1 = 0``).
        """
        lb = self.loss_breakdown
        r = max(1.0, abs(stage_ratio))
        fwd: list[float] = []
        rev: list[float] = []
        churn_acc = 0.0
        for stage in range(1, 4):
            if is_static:
                parasitic_k = lb.seal_loss
            else:
                churn_acc += lb.churning_loss / (r ** (2 * (stage - 1)))
                parasitic_k = lb.seal_loss + churn_acc
            ef_k = max(0.0, eta_ext * (eta_f_core ** stage) - parasitic_k)
            er_k = eta_ext * (eta_r_core ** stage) - parasitic_k
            fwd.append(ef_k)
            rev.append(er_k)
        return fwd, rev

    def _eval_simple_regime(
        self,
        m1: MeshLossDetail,
        m2: MeshLossDetail,
        *,
        is_static: bool,
    ) -> dict[str, EfficiencyResult]:
        """Evaluate every Simple lockup for one friction regime."""
        lb = self.loss_breakdown
        eff1 = m1.efficiency_stat if is_static else m1.efficiency_dyn
        eff2 = m2.efficiency_stat if is_static else m2.efficiency_dyn
        e1 = max(0.0, eff1 - lb.bearing_mesh1)
        e2 = max(0.0, eff2 - lb.bearing_mesh2)
        e0 = e1 * e2
        # External support bearings:
        # - Carrier Fixed (Ring1 Output): Input + Output(Ring1) (Carrier stationary)
        # - Ring1 Fixed (Carrier Output): Input + Output(Carrier) once (no double-count)
        eta_ext_cf = lb.bearing_input_eff * lb.bearing_output_ring_eff
        eta_ext_rf = lb.bearing_input_eff * lb.bearing_output_carrier_eff
        parasitic = lb.seal_loss if is_static else (lb.seal_loss + lb.churning_loss)
        p = (-self.zr1) / self.zs1 if self.zs1 > 0.0 else 0.0

        # Config 1: Carrier Fixed, Ring1 Output (star train)
        eta_cf_load = eta_ext_cf * e0
        cf_fwd, cf_rev = self._simple_stage_efficiencies(
            e0, e0, eta_ext_cf, self.g4, is_static=is_static
        )
        eff_cf = self._build_eff_result(
            cf_fwd[0], cf_rev[0],
            eta_f_load=eta_cf_load,
            eta_r_load=eta_cf_load,
            parasitic=parasitic,
            stages_forward=cf_fwd,
            stages_reverse=cf_rev,
        )

        # Config 2: Ring1 Fixed, Carrier Output (classic 2K-H reduction)
        eta_f_rf_core = (1.0 + p * e0) / (1.0 + p) if (1.0 + p) > 0.0 else 0.0
        eta_r_rf_core = (e0 * (1.0 + p)) / (e0 + p) if (e0 + p) > 0.0 else 0.0
        eta_f_rf_load = eta_ext_rf * eta_f_rf_core
        eta_r_rf_load = eta_ext_rf * eta_r_rf_core
        rf_fwd, rf_rev = self._simple_stage_efficiencies(
            eta_f_rf_core, eta_r_rf_core, eta_ext_rf, self.g3,
            is_static=is_static,
        )
        eff_rf = self._build_eff_result(
            rf_fwd[0], rf_rev[0],
            eta_f_load=eta_f_rf_load,
            eta_r_load=eta_r_rf_load,
            parasitic=parasitic,
            stages_forward=rf_fwd,
            stages_reverse=rf_rev,
        )

        return {
            "carrier_fixed": eff_cf,
            "ring1_fixed": eff_rf,
        }

    def breakaway_risk(self) -> tuple[str, str]:
        """Classify the primary lockup's dynamic-vs-static backdrivability state.

        Returns ``(code, description)`` where ``code`` is one of ``singular``,
        ``self_locking``, ``breakaway_lock``, ``breakaway_marginal``,
        ``speed_drag_lock`` or ``good``.
        """
        dyn = self.primary_efficiency
        stat = self.primary_efficiency_static
        if dyn is None or stat is None:
            return "singular", "N/A (no result)"
        return classify_breakaway_risk(dyn, stat)


    @staticmethod
    def _fmt_pct(value: float | None, *, clamp_zero: bool = False) -> str:
        if value is None:
            return "N/A"
        if clamp_zero and value <= 0.0:
            return "0.00 [%] (Self-Locking)"
        return f"{value * 100.0:.2f} [%]"

    def _mesh_summary_text(self) -> str:
        names = list(self.mesh_losses_detail.keys())
        dyn = " / ".join(
            f"{self.mesh_losses_detail[n].efficiency_dyn * 100.0:.2f}%"
            for n in names
        )
        stat = " / ".join(
            f"{self.mesh_losses_detail[n].efficiency_stat * 100.0:.2f}%"
            for n in names
        )
        roll = " / ".join(
            f"{self.mesh_losses_detail[n].roll_loss * 100.0:.3f}%" for n in names
        )
        crs = " / ".join(
            f"{self.mesh_losses_detail[n].contact_ratio:.2f}"
            if not self.mesh_losses_detail[n].used_fallback
            else "N/A*"
            for n in names
        )
        suffix = (
            " (*fallback Hv=1.0 used for degenerate mesh)"
            if any(self.mesh_losses_detail[n].used_fallback for n in names)
            else ""
        )
        return (
            f"Mesh Efficiency ({' / '.join(names)}) : Dynamic = {dyn}, "
            f"Static Breakaway = {stat} "
            f"(Rolling Loss = {roll}; Contact Ratio = {crs}){suffix}"
        )
    def _bearing_summary_text(self) -> str:
        lb = self.loss_breakdown
        if self.is_wolfrom:
            return (
                f"Bearing Loss : "
                f"Input = {lb.bearing_input * 100.0:.2f}% "
                f"(k={lb.k_input:.2f}, db={lb.input_dia:.2f} [mm]) / "
                f"Planet Pin (d_pin={lb.pin_dia:.2f} [mm]; M1/M2/M3) = "
                f"{lb.bearing_mesh1 * 100.0:.2f}% / "
                f"{lb.bearing_mesh2 * 100.0:.2f}% / "
                f"{lb.bearing_mesh3 * 100.0:.2f}% / "
                f"Carrier (Type-3K) = {lb.bearing_carrier * 100.0:.2f}% "
                f"(k={lb.k_carrier:.2f}, db={lb.carrier_dia:.2f} [mm]) / "
                f"Output (Ring2 = {lb.bearing_output_ring * 100.0:.2f}% "
                f"[k={lb.k_output_ring:.2f}, db={lb.output_ring_dia:.2f} mm]; "
                f"Carrier-Out = {lb.bearing_output_carrier * 100.0:.2f}% "
                f"[k={lb.k_output_carrier:.2f}, db={lb.output_carrier_dia:.2f} mm])"
            )
        return (
            f"Bearing Loss : "
            f"Input = {lb.bearing_input * 100.0:.2f}% "
            f"(k={lb.k_input:.2f}, db={lb.input_dia:.2f} [mm]) / "
            f"Planet Pin (d_pin={lb.pin_dia:.2f} [mm]; M1/M2) = "
            f"{lb.bearing_mesh1 * 100.0:.2f}% / "
            f"{lb.bearing_mesh2 * 100.0:.2f}% / "
            f"Output (Ring1 = {lb.bearing_output_ring * 100.0:.2f}% "
            f"[k={lb.k_output_ring:.2f}, db={lb.output_ring_dia:.2f} mm]; "
            f"Carrier-Out = {lb.bearing_output_carrier * 100.0:.2f}% "
            f"[k={lb.k_output_carrier:.2f}, db={lb.output_carrier_dia:.2f} mm])"
        )

    # --------------------------------------------- markdown report tables
    @staticmethod
    def _md_table(
        header: list[str],
        rows: list[list[str]],
        aligns: list[str] | None = None,
    ) -> list[str]:
        """Render a GFM pipe table (``| a | b |`` + separator row) as lines."""
        def _sep(align: str) -> str:
            if align == "r":
                return "---:"
            if align == "c":
                return ":---:"
            return "---"

        align_list = aligns or ["l"] * len(header)
        out = ["| " + " | ".join(header) + " |\n"]
        out.append("| " + " | ".join(_sep(a) for a in align_list) + " |\n")
        for row in rows:
            out.append("| " + " | ".join(str(cell) for cell in row) + " |\n")
        return out

    @staticmethod
    def _num_pct(value: float | None) -> str:
        """Efficiency as a bare percentage number (``0.9096`` -> ``90.96``)."""
        if value is None:
            return "n/a"
        return f"{value * 100.0:.2f}"

    @staticmethod
    def _config_label(res: EfficiencyResult) -> str:
        """One-word risk label of a lockup result (used inside markdown tables)."""
        if res.singular:
            return "Singular"
        if not res.backdrivable:
            return "Self-Locking"
        return res.backdrive_tier or "N/A"

    def lockup_comparison_rows(self) -> list[dict[str, str]]:
        """Comparison rows of every lockup config (dynamic vs. static breakaway)."""
        if self.is_wolfrom:
            configs = [
                ("Type-3K (Carrier Free, Ring2 Output)", self.g22, "type_3k"),
                ("Ring2 Fixed, Carrier Output", self.g1, "ring2_fixed"),
                ("Carrier Fixed, Ring2 Output", self.g2, "carrier_fixed"),
            ]
        else:
            configs = [
                ("Carrier Fixed, Ring1 Output", self.g4, "carrier_fixed"),
                ("Ring1 Fixed, Carrier Output", self.g3, "ring1_fixed"),
            ]
        rows: list[dict[str, str]] = []
        for label, ratio, key in configs:
            dyn = self.eff.get(key)
            stat = self.eff_static.get(key)
            if dyn is None or stat is None:
                continue
            if dyn.singular or ratio is None or not np.isfinite(float(ratio)):
                ratio_str = "inf (Singular)"
            else:
                ratio_str = f"{float(ratio):.4f}"
            if dyn.mu_lock is not None and np.isfinite(dyn.mu_lock):
                if stat.mu_lock is not None and np.isfinite(stat.mu_lock):
                    mu_str = f"{dyn.mu_lock:.4f} / {stat.mu_lock:.4f}"
                else:
                    mu_str = f"{dyn.mu_lock:.4f} / None"
            else:
                mu_str = "None"
            rows.append(
                {
                    "lockup": label,
                    "ratio": ratio_str,
                    "fwd_dyn": self._num_pct(dyn.forward_eff),
                    "rev_dyn": self._num_pct(dyn.reverse_eff),
                    "fwd_stat": self._num_pct(stat.forward_eff),
                    "rev_stat": self._num_pct(stat.reverse_eff),
                    "verdict": (
                        f"{self._config_label(dyn)} / {self._config_label(stat)}"
                    ),
                    "mu_lock": mu_str,
                    "detail_dyn": (
                        f"forward {self._fmt_pct(dyn.forward_eff)}, "
                        f"reverse {self._fmt_pct(dyn.reverse_eff, clamp_zero=True)}"
                    ),
                    "detail_stat": (
                        f"forward {self._fmt_pct(stat.forward_eff)}, "
                        f"reverse {self._fmt_pct(stat.reverse_eff, clamp_zero=True)}"
                    ),
                    "risk": classify_breakaway_risk(dyn, stat)[1],
                }
            )
        return rows

    def lockup_comparison_markdown_lines(self) -> list[str]:
        """Compose the lockup-by-lockup efficiency / backdrivability table block.

        Headline: 'Lockup 구성별 효율 및 역구동성 비교 (동적 운전 vs. 정지 이탈)'
        — every lockup config is compared between the running (mu_d, churning
        included) and the standstill breakaway (mu_s, churning = 0) regime.
        """
        rows = self.lockup_comparison_rows()
        lines: list[str] = [
            "### Lockup 구성별 효율 및 역구동성 비교 (동적 운전 vs. 정지 이탈)\n",
            (
                "* Lockup Configuration Comparison - Efficiency & Backdrivability "
                "(dynamic running vs. static breakaway)\n"
            ),
            (
                f"* Comparison Basis : dynamic mu_d = {self.friction_coeff:g} at "
                f"ns1 = {self.ns1:g} [rpm]; static breakaway mu_s = "
                f"{self.static_friction_coeff:g} at ns1 = 0 [rpm]; tooth rolling "
                f"mu_r = {self.rolling_friction_coeff:g} applied to both regimes\n"
            ),
            (
                "* Verdict codes : Good (eta_R >= 20%), Marginal "
                f"({BACKDRIVE_MARGINAL_THRESHOLD * 100.0:.0f}% > eta_R > 0), "
                "Self-Locking (eta_R <= 0), Singular (l2 = 1)\n"
            ),
            "\n",
        ]
        lines.extend(
            self._md_table(
                [
                    "Lockup Configuration",
                    "Ratio",
                    "eta_F dyn [%]",
                    "eta_R dyn [%]",
                    "eta_F stat [%]",
                    "eta_R stat [%]",
                    "Verdict (dyn / stat)",
                    "mu_lock (dyn / stat)",
                ],
                [
                    [
                        r["lockup"],
                        r["ratio"],
                        r["fwd_dyn"],
                        r["rev_dyn"],
                        r["fwd_stat"],
                        r["rev_stat"],
                        r["verdict"],
                        r["mu_lock"],
                    ]
                    for r in rows
                ],
                ["l", "r", "r", "r", "r", "r", "l", "r"],
            )
        )
        lines.append("\n")
        for r in rows:
            lines.append(f"* {r['lockup']} :\n")
            lines.append(f"  * Dynamic (mu_d, ns1 = {self.ns1:g} rpm) = {r['detail_dyn']}\n")
            lines.append(f"  * Static breakaway (mu_s, ns1 = 0 rpm) = {r['detail_stat']}\n")
            lines.append(f"  * Breakaway Risk = {r['risk']}\n")
        code, desc = self.breakaway_risk()
        lines.append(f"\n* Breakaway Risk Classification (primary lockup) = {code} : {desc}\n")
        lines.append(
            "  * The dynamic verdict uses mu_d with the seal + churning drag, while "
            "the static breakaway verdict uses mu_s at standstill, where the "
            "churning loss is exactly zero.\n"
        )
        lines.append("\n")
        return lines

    def mesh_loss_rows(self) -> list[list[str]]:
        """Per-mesh sliding/rolling decomposition rows (for the markdown table)."""
        rows: list[list[str]] = []
        for name, info in self.mesh_losses_detail.items():
            rows.append(
                [
                    name,
                    "N/A*" if info.used_fallback else f"{info.contact_ratio:.3f}",
                    f"{info.loss_factor_hv:.4f}",
                    f"{info.geom_factor_k:.4f}",
                    f"{info.rolling_factor_k:.4f}",
                    f"{info.slide_loss_dyn * 100.0:.2f}% / {info.slide_loss_stat * 100.0:.2f}%",
                    f"{info.roll_loss * 100.0:.3f}%",
                    f"{info.efficiency_dyn * 100.0:.2f}% / {info.efficiency_stat * 100.0:.2f}%",
                ]
            )
        return rows

    def bearing_loss_rows(self) -> list[list[str]]:
        """Four bearing groups (input / planet pin / carrier / output) loss rows."""
        lb = self.loss_breakdown
        if self.is_wolfrom:
            pin_k = (
                f"{lb.pin_dia / self.dp1:.3f} / {lb.pin_dia / self.dp2:.3f}"
                if (self.dp1 > 0.0 and self.dp2 > 0.0)
                else "0.000"
            )
            pin_loss = (
                f"{lb.bearing_mesh1 * 100.0:.2f}% / "
                f"{lb.bearing_mesh2 * 100.0:.2f}% / "
                f"{lb.bearing_mesh3 * 100.0:.2f}%"
            )
        else:
            pin_k = f"{lb.pin_dia / self.dp1:.3f}" if self.dp1 > 0.0 else "0.000"
            pin_loss = (
                f"{lb.bearing_mesh1 * 100.0:.2f}% / "
                f"{lb.bearing_mesh2 * 100.0:.2f}%"
            )
        rows: list[list[str]] = [
            [
                "Input Shaft (mu_b_in)",
                f"{self.bearing_coeff_input:g}",
                f"{lb.input_dia:.2f}",
                f"{lb.k_input:.3f}",
                f"{lb.bearing_input * 100.0:.2f}%",
                "All lockups (external support)",
            ],
            [
                "Planet Pin M1/M2/M3 (mu_b_p)"
                if self.is_wolfrom
                else "Planet Pin M1/M2 (mu_b_p)",
                f"{self.bearing_coeff_planet:g}",
                f"{lb.pin_dia:.2f}",
                pin_k,
                pin_loss,
                "Inside the carrier power loop",
            ],
        ]
        if self.is_wolfrom:
            rows.append(
                [
                    "Carrier Support (mu_b_c)",
                    f"{self.bearing_coeff_carrier:g}",
                    f"{lb.carrier_dia:.2f}",
                    f"{lb.k_carrier:.3f}",
                    f"{lb.bearing_carrier * 100.0:.2f}%",
                    "Type-3K free carrier only",
                ]
            )
        ring_label = "Ring2" if self.is_wolfrom else "Ring1"
        rows.append(
            [
                f"Output - {ring_label} Out (mu_b_out)",
                f"{self.bearing_coeff_output:g}",
                f"{lb.output_ring_dia:.2f}",
                f"{lb.k_output_ring:.3f}",
                f"{lb.bearing_output_ring * 100.0:.2f}%",
                f"{ring_label} output lockups",
            ]
        )
        rows.append(
            [
                "Output - Carrier Out (mu_b_out)",
                f"{self.bearing_coeff_output:g}",
                f"{lb.output_carrier_dia:.2f}",
                f"{lb.k_output_carrier:.3f}",
                f"{lb.bearing_output_carrier * 100.0:.2f}%",
                "Carrier output lockups (once)",
            ]
        )
        return rows

    def loss_breakdown_markdown_lines(self) -> list[str]:
        """Compose the detailed loss decomposition block.

        Headline: '손실 상세 분해 (치면 미끄럼·구름 · 4그룹 베어링 · 기생 손실)'
        — tooth sliding (dynamic/static) + rolling, the four bearing groups and
        the load-independent parasitic losses.
        """
        lb = self.loss_breakdown
        lines: list[str] = [
            "### 손실 상세 분해 (치면 미끄럼·구름 · 4그룹 베어링 · 기생 손실)\n",
            (
                "* Loss Breakdown - tooth sliding & rolling, 4 bearing groups, "
                "parasitic losses (Involute mesh, carrier-fixed frame)\n"
            ),
            "\n",
            (
                "**1) Tooth mesh loss decomposition - sliding (dynamic/static) + "
                f"rolling (mu_d = {self.friction_coeff:g}, mu_s = "
                f"{self.static_friction_coeff:g}, mu_r = "
                f"{self.rolling_friction_coeff:g})**\n"
            ),
            "\n",
        ]
        lines.extend(
            self._md_table(
                [
                    "Mesh",
                    "eps_alpha",
                    "Hv",
                    "k_slide",
                    "k_roll",
                    "Sliding Loss (dyn/stat)",
                    "Rolling Loss",
                    "Mesh Efficiency (dyn/stat)",
                ],
                self.mesh_loss_rows(),
                ["l", "r", "r", "r", "r", "r", "r", "r"],
            )
        )
        lines.append(
            "\n* Single-mesh model : eta_mesh = max(0, 1 - mu_slide * k_slide "
            "- mu_r * k_roll), with the piecewise load sharing w(s) = 1/N(s) "
            "applied to both integrals.\n"
        )
        if any(i.used_fallback for i in self.mesh_losses_detail.values()):
            lines.append(
                "* Degenerate geometry detected in some mesh: the fallback "
                "Hv = 1.0 and k_roll = tan(alpha0) were applied (marked N/A*).\n"
            )
        lines.append("\n")
        lines.append(
            "**2) Four bearing groups (effective diameter db and leverage k; "
            "identical for dynamic and static breakaway)**\n"
        )
        lines.append("\n")
        lines.extend(
            self._md_table(
                [
                    "Bearing Group",
                    "mu_b",
                    "db [mm]",
                    "Leverage k",
                    "Loss Fraction",
                    "Applied Condition",
                ],
                self.bearing_loss_rows(),
                ["l", "r", "r", "r", "r", "l"],
            )
        )
        lines.append(
            "\n* Bearing model : psi = (mu_b / cos(alpha0)) * k with "
            "k = db / d_ref; planet-pin losses are subtracted from every mesh "
            "inside the carrier loop, the other three groups act on the shaft.\n"
        )
        lines.append("\n")
        lines.append("**3) Parasitic losses (load-independent)**\n")
        lines.append("\n")
        lines.extend(
            self._md_table(
                [
                    "Parasitic Term",
                    "Dynamic (ns1)",
                    "Static Breakaway (ns1=0)",
                    "Model",
                ],
                [
                    [
                        "Seal loss (zeta_s)",
                        f"{lb.seal_loss * 100.0:.2f}%",
                        f"{lb.seal_loss * 100.0:.2f}%",
                        "constant fraction",
                    ],
                    [
                        "Churning loss (kc)",
                        f"{lb.churning_loss * 100.0:.2f}%",
                        "0.00%",
                        f"kc * (|ns1| / {CHURNING_REF_SPEED_RPM:g} rpm)^2",
                    ],
                    [
                        "Sun1 pitch velocity (vt_s1)",
                        f"{lb.sun_pitch_vel:.2f} m/s",
                        "0.00 m/s",
                        "pi * ds1 * ns1 / 60000",
                    ],
                ],
                ["l", "r", "r", "l"],
            )
        )
        lines.append("\n")
        return lines

    def efficiency_markdown_lines(self) -> list[str]:
        """Compose the '### Efficiency & Backdrivability' block (dynamic + static)."""
        lb = self.loss_breakdown
        if self.is_wolfrom:
            mu_b_str = (
                f"mu_b(in/p/c/out) = "
                f"{self.bearing_coeff_input:g}/"
                f"{self.bearing_coeff_planet:g}/"
                f"{self.bearing_coeff_carrier:g}/"
                f"{self.bearing_coeff_output:g}"
            )
        else:
            mu_b_str = (
                f"mu_b(in/p/out) = "
                f"{self.bearing_coeff_input:g}/"
                f"{self.bearing_coeff_planet:g}/"
                f"{self.bearing_coeff_output:g}"
            )
        lines: list[str] = [
            "### Efficiency & Backdrivability (Involute Sliding [Dynamic/Static] + Rolling + Bearing + Seal + Churning)\n",
            (
                f"* Loss Inputs : mu (dynamic) = {self.friction_coeff:g}, "
                f"mu_s (static breakaway) = {self.static_friction_coeff:g}, "
                f"mu_r (rolling) = {self.rolling_friction_coeff:g}, "
                f"{mu_b_str}, "
                f"zeta_s = {self.seal_loss:g}, "
                f"kc = {self.churning_coeff:g} (@{CHURNING_REF_SPEED_RPM:g} rpm), "
                f"ns1 (rated input speed) = {self.ns1:g} [rpm], "
                f"T_in (rated input torque) = {self.rated_input_torque:g} [Nm]\n"
            ),
            f"* {self._mesh_summary_text()}\n",
            f"* {self._bearing_summary_text()}\n",
            (
                f"* Parasitic Losses : Seal = {lb.seal_loss * 100.0:.2f} [%], "
                f"Churning = {lb.churning_loss * 100.0:.2f} [%] "
                f"(at ns1 = {self.ns1:g} [rpm], vt_s1 = {lb.sun_pitch_vel:.2f} [m/s]; "
                f"static breakaway ns1 = 0 -> Churning = 0.00 [%])\n"
            ),
        ]
        if self.is_wolfrom:
            configs = [
                ("Type-3K : Carrier Free, Ring2 Output", self.eff["type_3k"],
                 self.eff_static["type_3k"]),
                ("Ring2 Fixed, Carrier Output", self.eff["ring2_fixed"],
                 self.eff_static["ring2_fixed"]),
                ("Carrier Fixed, Ring2 Output", self.eff["carrier_fixed"],
                 self.eff_static["carrier_fixed"]),
            ]
            for label, res, sres in configs:
                _, risk_desc = classify_breakaway_risk(res, sres)
                lines.append(f"* {label} :\n")
                if res.forward_load_eff is not None:
                    lines.append(
                        f"  * Forward Efficiency = {self._fmt_pct(res.forward_eff)} "
                        f"(Mesh+Bearing = {res.forward_load_eff * 100.0:.2f} [%], "
                        f"Parasitic = {res.parasitic_loss * 100.0:.2f} [%])\n"
                    )
                else:
                    lines.append(
                        f"  * Forward Efficiency = {self._fmt_pct(res.forward_eff)}\n"
                    )
                if res.reverse_load_eff is not None and res.reverse_eff is not None and res.reverse_eff > 0.0:
                    lines.append(
                        f"  * Reverse Efficiency = "
                        f"{self._fmt_pct(res.reverse_eff, clamp_zero=True)} "
                        f"(Mesh+Bearing = {res.reverse_load_eff * 100.0:.2f} [%], "
                        f"Parasitic = {res.parasitic_loss * 100.0:.2f} [%])\n"
                    )
                else:
                    lines.append(
                        f"  * Reverse Efficiency = "
                        f"{self._fmt_pct(res.reverse_eff, clamp_zero=True)}\n"
                    )
                lines.append(
                    f"  * Backdrivability Assessment (3-Tier) = {res.backdrive_detail}\n"
                )
                lines.append(
                    f"  * Backdrivable (Conclusion) = {res.conclusion}\n"
                )
                lines.append(
                    f"  * Static Breakaway Forward Efficiency (ns1=0, mu_s, mu_r) = "
                    f"{self._fmt_pct(sres.forward_eff)}\n"
                )
                lines.append(
                    f"  * Static Breakaway Reverse Efficiency (ns1=0, mu_s, mu_r) = "
                    f"{self._fmt_pct(sres.reverse_eff, clamp_zero=True)}\n"
                )
                lines.append(
                    f"  * Static Breakaway Assessment (3-Tier) = {sres.backdrive_detail}\n"
                )
                lines.append(
                    f"  * Static Breakaway Backdrivable = {sres.conclusion} "
                    f"({risk_desc})\n"
                )
        else:
            configs = [
                ("Carrier Fixed, Ring1 Output", self.eff["carrier_fixed"],
                 self.eff_static["carrier_fixed"]),
                ("Ring1 Fixed, Carrier Output", self.eff["ring1_fixed"],
                 self.eff_static["ring1_fixed"]),
            ]
            for label, res, sres in configs:
                _, risk_desc = classify_breakaway_risk(res, sres)
                lines.append(f"* {label} :\n")
                if res.stages_forward is not None and res.stages_reverse is not None:
                    sf = res.stages_forward
                    sr = res.stages_reverse
                    lines.append(
                        f"  * Forward Efficiency = "
                        f"{sf[0] * 100.0:.2f} [%] (1-stage), "
                        f"{sf[1] * 100.0:.2f} [%] (2-stages), "
                        f"{sf[2] * 100.0:.2f} [%] (3-stages)\n"
                    )
                    if sr[0] <= 0.0:
                        lines.append(
                            "  * Reverse Efficiency = 0.00 [%] (Self-Locking)\n"
                        )
                    else:
                        lines.append(
                            f"  * Reverse Efficiency = "
                            f"{max(0.0, sr[0]) * 100.0:.2f} [%] (1-stage), "
                            f"{max(0.0, sr[1]) * 100.0:.2f} [%] (2-stages), "
                            f"{max(0.0, sr[2]) * 100.0:.2f} [%] (3-stages)\n"
                        )
                else:
                    lines.append("  * Forward Efficiency = N/A\n")
                    lines.append("  * Reverse Efficiency = N/A\n")
                lines.append(
                    f"  * Backdrivability Assessment (3-Tier) = {res.backdrive_detail}\n"
                )
                lines.append(
                    f"  * Backdrivable (Conclusion) = {res.conclusion}\n"
                )
                if sres.stages_forward is not None and sres.stages_reverse is not None:
                    ssf = sres.stages_forward
                    ssr = sres.stages_reverse
                    lines.append(
                        f"  * Static Breakaway Forward Efficiency (ns1=0, mu_s, mu_r) = "
                        f"{ssf[0] * 100.0:.2f} [%] (1-stage), "
                        f"{ssf[1] * 100.0:.2f} [%] (2-stages), "
                        f"{ssf[2] * 100.0:.2f} [%] (3-stages)\n"
                    )
                    if ssr[0] <= 0.0:
                        lines.append(
                            "  * Static Breakaway Reverse Efficiency (ns1=0, mu_s, mu_r) = "
                            "0.00 [%] (Self-Locking)\n"
                        )
                    else:
                        lines.append(
                            f"  * Static Breakaway Reverse Efficiency (ns1=0, mu_s, mu_r) = "
                            f"{max(0.0, ssr[0]) * 100.0:.2f} [%] (1-stage), "
                            f"{max(0.0, ssr[1]) * 100.0:.2f} [%] (2-stages), "
                            f"{max(0.0, ssr[2]) * 100.0:.2f} [%] (3-stages)\n"
                        )
                lines.append(
                    f"  * Static Breakaway Assessment (3-Tier) = {sres.backdrive_detail}\n"
                )
                lines.append(
                    f"  * Static Breakaway Backdrivable = {sres.conclusion} "
                    f"({risk_desc})\n"
                )
        lines.append("\n")
        return lines


    def _print_efficiency(self) -> None:
        """Print the efficiency & backdrivability block to stdout."""
        for line in self.efficiency_markdown_lines():
            text = line.rstrip("\n")
            if text.startswith("  * "):
                print("  " + text[4:])
            elif text.startswith("* "):
                print(text[2:])
            elif text:
                print(text)

    # --------------------------------------------------------------- output
    def output(self) -> None:
        """Print ratios, speeds, efficiency/backdrivability and gear sizes to stdout."""
        if self.is_wolfrom:
            self._output_wolfrom()
        else:
            self._output_simple()

    def _output_wolfrom(self) -> None:
        print("\n##### Wolfrom Planetary Gear Set")
        print("### Ratio")
        print("Ratio (Sun-Planet1) = ", self.gp1s, "")
        print("Ratio (Planet2-Ring2) = ", self.gr2p2, "")
        print("Ratio Total (Ring2 Fiexed, Carrier Output) = ", self.g1, "")
        print("Ratio Total (Carrier Fixed, Ring2 Output) = ", self.g2, "")
        print("Ratio Total (Type-3K : Carrier Free, Ring2 Output) = ", self.g22, "")
        print("(Sign + / - : co-rotating / counter-rotating relative to Gs1) ")
        self._print_speed(
            "(Type-3K : Carrier Free, Ring2 Output)",
            [("Input Gear Speed (Gs1)", self.ns1),
             ("Carrier Speed", self.n_carrier),
             ("1st Ring Gear Speed (Gr1)", self.n_ring1),
             ("Planet Gear Speed (Gp1,Gp2)", self.n_planet),
             ("2nd Ring Gear Speed (Gr2)", self.n_output)])
        self._print_speed(
            "(Ring2 Fiexed, Carrier Output)",
            [("Input Gear Speed (Gs1)", self.ns1),
             ("Carrier Speed", self.n_g1_carrier),
             ("1st Ring Gear Speed (Gr1)", self.n_g1_ring1),
             ("Planet Gear Speed (Gp1,Gp2)", self.n_g1_planet),
             ("2nd Ring Gear Speed (Gr2)", 0.0)])
        self._print_speed(
            "(Carrier Fixed, Ring2 Output)",
            [("Input Gear Speed (Gs1)", self.ns1),
             ("Carrier Speed", 0.0),
             ("1st Ring Gear Speed (Gr1)", self.n_g2_ring1),
             ("Planet Gear Speed (Gp1,Gp2)", self.n_g2_planet),
             ("2nd Ring Gear Speed (Gr2)", self.n_g2_ring2)])
        self._print_efficiency()
        print("### Size")
        print("Sun = ", self.ds1, " [mm],  ", self.zs1, " [ea]")
        print("Planet1 = ", self.dp1, " [mm],  ", self.zp1, " [ea]")
        print("Ring1 = ", self.dr1, " [mm],  ", self.zr1, " [ea]")
        print("Planet2 = ", self.dp2, " [mm],  ", self.zp2, " [ea]")
        print("Ring2 = ", self.dr2, " [mm],  ", self.zr2, " [ea]")

    def _print_speed(self, config: str, rows: list[tuple[str, float]]) -> None:
        """Print one '### Speed (...)' block for the given lockup config."""
        print("### Speed", config, "")
        for label, value in rows:
            print(label, " = ", self._signed(value), " [rpm]")

    def _output_simple(self) -> None:
        print("\n##### Simple Planetary Gear Set")
        print("### Ratio")
        print("Ratio (Sun-Planet1) = ", self.gp1s, "")
        print("Ratio (Total, Carrier Output) = ", self.g3, " (1-stage),  ",
              self.g3 ** 2, " (2-stages),  ", self.g3 ** 3, " (3-stages)")
        print("Ratio (Total, Ring1 Output) = ", self.g4, " (1-stage),  ",
              self.g4 ** 2, " (2-stages),  ", self.g4 ** 3, " (3-stages)")
        self._print_speed(
            "(Carrier Fixed, Ring1 Output)",
            [("Input Gear Speed (Gs1)", self.n_cf_sun),
             ("Carrier Speed", self.n_cf_carrier),
             ("Ring Gear Speed (Gr1)", self.n_cf_ring),
             ("Planet Gear Speed (Gp1)", self.n_cf_planet)])
        self._print_speed(
            "(Ring1 Fixed, Carrier Output)",
            [("Input Gear Speed (Gs1)", self.n_rf_sun),
             ("Carrier Speed", self.n_rf_carrier),
             ("Ring Gear Speed (Gr1)", self.n_rf_ring),
             ("Planet Gear Speed (Gp1)", self.n_rf_planet)])
        self._print_efficiency()
        print("### Size")
        print("Sun = ", self.ds1, " [mm],  ", self.zs1, " [ea]")
        print("Planet1 = ", self.dp1, " [mm],  ", self.zp1, " [ea]")
        print("Ring1 = ", self.dr1, " [mm],  ", self.zr1, " [ea]")

    # --------------------------------------------------------------- checks
    def checks_run(self) -> None:
        """Run all geometric feasibility checks and print the results."""
        print("\n\n### Checks")
        self._check_non_factorizing()
        self._check_equal_distance()
        self._check_planets_interference()
        self._check_involute_interference()
        self._check_trimming_interference()
        self._check_teeth_integer()

    @staticmethod
    def _label(condition: bool, ok: str, fail: str) -> str:
        return ok if condition else fail

    @staticmethod
    def _emit(heading: str, result: str) -> None:
        print(f"# {heading} : ")
        print(result)

    @staticmethod
    def _signed(value: float) -> str:
        """Format a speed value with an explicit +/- direction sign."""
        return f"{float(value):+.6g}"

    def _check_non_factorizing(self) -> None:
        cond = (self.zs1 % self.num_planets != 0
                and (-self.zr1) % self.num_planets != 0)
        self.checks.non_factorizing_1 = self._label(cond, "Good for noise", "No good for noise")
        self._emit("Sequential Mesh Condition (Non-Factorizing, Not Required) 1",
                   self.checks.non_factorizing_1)

    def _check_equal_distance(self) -> None:
        cond = (self.zs1 - self.zr1) % self.num_planets == 0
        self.checks.equal_distance_1 = self._label(cond, "OK", "Fail")
        self._emit("Planet Numbers (Equal Distance Condition) 1",
                   self.checks.equal_distance_1)

    def _check_planets_interference(self) -> None:
        cond = (self.pressure_angle == STANDARD_PRESSURE_ANGLE
                and self.num_planets < np.pi / np.arcsin((self.zp1 + 2) / (self.zp1 + self.zs1)))
        self.checks.planets_interference_1 = self._label(cond, "OK", "Fail")
        self._emit("Planets Interference (Non-Overlap Condition) 1",
                   self.checks.planets_interference_1)
        if self.pressure_angle != STANDARD_PRESSURE_ANGLE:
            print("No Check (Non-Standard) ")

    def _involute_thresh(self, zp: float) -> float:
        sin_a = np.sin(np.deg2rad(self.pressure_angle))
        temp = (zp * sin_a) ** 2
        return (temp - 4) / (2 * temp - 4)

    def _check_involute_interference(self) -> None:
        cond = (self.pressure_angle == STANDARD_PRESSURE_ANGLE
                and (-self.zr1) >= self._involute_thresh(self.zp1))
        self.checks.involute_interference_1 = self._label(cond, "OK", "Fail")
        self._emit("Involute Interference Condition 1", self.checks.involute_interference_1)
        if self.pressure_angle != STANDARD_PRESSURE_ANGLE:
            print("No Check (Non-Standard) ")

    def _check_trimming_interference(self) -> None:
        cond = (self.pressure_angle == STANDARD_PRESSURE_ANGLE
                and (-self.zr1 - self.zp1) >= MIN_RIM_FOR_TRIMMING)
        self.checks.trimming_interference_1 = self._label(cond, "OK", "Fail")
        self._emit("Trimming Interference 1", self.checks.trimming_interference_1)
        if self.pressure_angle != STANDARD_PRESSURE_ANGLE:
            print("No Check (Non-Standard) ")
            self.checks.trimming_interference_1 = "No Check (Non-Standard)"

    def _check_teeth_integer(self) -> None:
        def is_int(v: float) -> bool:
            return round(float(v), ROUND_PRECISION).is_integer()

        cond = is_int(self.zs1) and is_int(self.zp1) and is_int(self.zr1)
        self.checks.teeth_number_integer_1 = self._label(cond, "OK", "Fail")
        self._emit("Teeth Numbers which is Integer 1", self.checks.teeth_number_integer_1)