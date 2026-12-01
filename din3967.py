"""DIN 3967 tooth-thickness allowance/tolerance tables and backlash conversion.

The GUI no longer asks for the normalised backlash factor ``B`` directly.
Instead the user picks a **DIN 3967 fit code** (``g21`` … ``g28``) for each
stage, and PGS derives ``B`` from the *middle of the tooth thickness tolerance
band* of the gears in that mesh:

* **Table 1** – upper tooth thickness deviation ``A_sne`` of the allowance
  series ``a, ab, b, bc, c, cd, d, e, f, g, h`` (``h`` = 0), selected by the
  reference diameter ``d = |z| · m``.
* **Table 2** – tooth thickness tolerance ``T_sn`` of the tolerance grades
  ``21 … 30``.  The lower deviation is ``A_sni = A_sne - T_sn``.

The tolerance band of one gear is therefore ``[A_sne - T_sn, A_sne]`` and its
middle is

    A_sn,mid = A_sne - T_sn / 2      ->      s_red,mid = |A_sne| + T_sn / 2  [µm]

PGS thins the normal tooth thickness of each gear by ``B · m``, so matching the
mid-band reduction of one gear gives the per-gear backlash factor

    B_gear = (|A_sne| + T_sn / 2) / 1000 / m

A mesh is formed by two gears; PGS applies one factor to every gear of the
stage, so the pair value used by the GUI is the **mean of the two gears' mid
reductions** (their sum is the theoretical mid backlash ``j = 2 · B · m``):

    B_stage = (s_red,mid,1 + s_red,mid,2) / 2 / 1000 / m

With both gears at ``g26`` and ``m = 0.8 mm`` (``d ≈ 10–50 mm``) this returns
``B = 0.040`` — exactly the historical PGS default.

References: DIN 3967:1978, Tables 1 and 2.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------- tables
#: Allowance series, in the column order of DIN 3967 Table 1.
ALLOWANCE_SERIES: tuple[str, ...] = (
    "a", "ab", "b", "bc", "c", "cd", "d", "e", "f", "g", "h",
)

#: Tolerance grades offered by the GUI (``g21`` … ``g28``).
TOLERANCE_GRADES: tuple[int, ...] = tuple(range(21, 29))

#: Read-only select-box values for the ``e1`` / ``e2`` fields.
TOLERANCE_OPTIONS: tuple[str, ...] = tuple(f"g{g}" for g in TOLERANCE_GRADES)

#: Default fit code (reproduces the historical ``B = 0.04`` at m = 0.8 mm).
DEFAULT_TOLERANCE_CODE: str = "g26"

#: Tolerance series of the full table (``21 … 30``); the GUI offers 21…28.
TOLERANCE_SERIES: tuple[int, ...] = tuple(range(21, 31))

# (upper reference diameter [mm], A_sne per series [µm]).
# The first entry covers d <= 10; every later entry covers the range up to
# and including its upper bound.
_ALLOWANCE_TABLE: tuple[tuple[float, tuple[float, ...]], ...] = (
    (10.0, (-100, -85, -70, -58, -48, -40, -33, -22, -10, -5, 0)),
    (50.0, (-135, -110, -95, -75, -65, -54, -44, -30, -14, -7, 0)),
    (125.0, (-180, -150, -125, -105, -85, -70, -60, -40, -19, -9, 0)),
    (280.0, (-250, -200, -170, -140, -115, -95, -80, -56, -26, -12, 0)),
    (560.0, (-330, -280, -230, -190, -155, -130, -110, -75, -35, -17, 0)),
    (1000.0, (-450, -370, -310, -260, -210, -175, -145, -100, -48, -22, 0)),
    (1600.0, (-600, -500, -420, -340, -290, -240, -200, -135, -64, -30, 0)),
    (2500.0, (-820, -680, -560, -460, -390, -320, -270, -180, -85, -41, 0)),
    (4000.0, (-1100, -920, -760, -620, -520, -430, -360, -250, -115, -56, 0)),
    (6300.0, (-1500, -1250, -1020, -840, -700, -580, -480, -330, -155, -75, 0)),
    (10000.0, (-2000, -1650, -1350, -1150, -940, -780, -640, -450, -210, -100, 0)),
)

# (upper reference diameter [mm], T_sn per series [µm]).
_TOLERANCE_TABLE: tuple[tuple[float, tuple[float, ...]], ...] = (
    (10.0, (3, 5, 8, 12, 20, 30, 50, 80, 130, 200)),
    (50.0, (5, 8, 12, 20, 30, 50, 80, 130, 200, 300)),
    (125.0, (6, 10, 16, 25, 40, 60, 100, 160, 250, 400)),
    (280.0, (8, 12, 20, 30, 50, 80, 130, 200, 300, 500)),
    (560.0, (10, 16, 25, 40, 60, 100, 160, 250, 400, 600)),
    (1000.0, (12, 20, 30, 50, 80, 130, 200, 300, 500, 800)),
    (1600.0, (16, 25, 40, 60, 100, 160, 250, 400, 600, 1000)),
    (2500.0, (20, 30, 50, 80, 130, 200, 300, 500, 800, 1300)),
    (4000.0, (25, 40, 60, 100, 160, 250, 400, 600, 1000, 1600)),
    (6300.0, (30, 50, 80, 130, 200, 300, 500, 800, 1300, 2000)),
    (10000.0, (40, 60, 100, 160, 250, 400, 600, 1000, 1600, 2400)),
)

# Longest codes first so "ab" is not parsed as "a" + "b".
_SERIES_BY_LENGTH: tuple[str, ...] = tuple(
    sorted(ALLOWANCE_SERIES, key=len, reverse=True)
)
_TOLERANCE_RE = re.compile(
    r"^\s*(" + "|".join(_SERIES_BY_LENGTH) + r")\s*(\d{2})\s*$", re.IGNORECASE
)


# ------------------------------------------------------------------ lookups
def parse_tolerance_code(code) -> tuple[str, int] | None:
    """Split a DIN 3967 fit code such as ``g26`` into ``("g", 26)``.

    Returns ``None`` for empty or unrecognised input.  The numeric part must be
    one of the DIN 3967 tolerance series (21 … 30).
    """
    if code is None:
        return None
    match = _TOLERANCE_RE.match(str(code))
    if not match:
        return None
    letter = match.group(1).lower()
    grade = int(match.group(2))
    if grade not in TOLERANCE_SERIES:
        return None
    return letter, grade


def _lookup(table, diameter_mm: float, column: int) -> float | None:
    """Return the table cell for ``diameter_mm`` (``None`` when out of range)."""
    try:
        d = float(diameter_mm)
    except (TypeError, ValueError):
        return None
    for upper, values in table:
        if d <= upper:
            return float(values[column])
    return None


def upper_allowance_um(diameter_mm: float, series: str) -> float | None:
    """DIN 3967 Table 1: upper tooth thickness deviation ``A_sne`` [µm]."""
    key = str(series or "").strip().lower()
    if key not in ALLOWANCE_SERIES:
        return None
    return _lookup(_ALLOWANCE_TABLE, diameter_mm, ALLOWANCE_SERIES.index(key))


def tooth_thickness_tolerance_um(diameter_mm: float, grade: int) -> float | None:
    """DIN 3967 Table 2: tooth thickness tolerance ``T_sn`` [µm]."""
    try:
        key = int(grade)
    except (TypeError, ValueError):
        return None
    if key not in TOLERANCE_SERIES:
        return None
    return _lookup(_TOLERANCE_TABLE, diameter_mm, TOLERANCE_SERIES.index(key))


def tolerance_band_um(
    diameter_mm: float, tolerance_code
) -> tuple[float, float] | None:
    """Tooth thickness band ``(A_sni, A_sne)`` of one gear [µm]."""
    parsed = parse_tolerance_code(tolerance_code)
    if parsed is None:
        return None
    letter, grade = parsed
    allowance = upper_allowance_um(diameter_mm, letter)
    tolerance = tooth_thickness_tolerance_um(diameter_mm, grade)
    if allowance is None or tolerance is None:
        return None
    return allowance - tolerance, allowance


def mid_reduction_um(diameter_mm: float, tolerance_code) -> float | None:
    """Mid-band normal tooth thickness reduction ``s_red,mid`` of one gear [µm].

    ``|A_sne| + T_sn / 2`` — the absolute value of the middle of the DIN 3967
    tolerance band.
    """
    band = tolerance_band_um(diameter_mm, tolerance_code)
    if band is None:
        return None
    lower, upper = band
    return abs(0.5 * (lower + upper))


def backlash_factor(
    diameter_mm: float, module_mm: float, tolerance_code
) -> float | None:
    """Single-gear DIN 3967 fit → PGS backlash factor ``B``.

    The mid-band tooth thickness reduction is converted from µm to mm and
    divided by the module.  Returns ``None`` when the code is unknown, the
    module is not positive, or the diameter is outside DIN 3967's range.
    """
    try:
        module = float(module_mm)
    except (TypeError, ValueError):
        return None
    if not (module > 0.0):
        return None
    reduction = mid_reduction_um(diameter_mm, tolerance_code)
    if reduction is None:
        return None
    return reduction / 1000.0 / module


def pair_backlash_factor(
    diameter_1_mm: float,
    diameter_2_mm: float,
    module_mm: float,
    code_1,
    code_2=None,
) -> float | None:
    """Mesh-level backlash factor from the two gears' mid-band reductions.

    ``B = (s_red,mid,1 + s_red,mid,2) / 2 / 1000 / m`` — the mean of the two
    single-gear factors, i.e. one gear of the pair carries half of the
    theoretical mid backlash ``j = 2 · B · m``.
    """
    if code_2 is None:
        code_2 = code_1
    try:
        module = float(module_mm)
    except (TypeError, ValueError):
        return None
    if not (module > 0.0):
        return None
    first = mid_reduction_um(diameter_1_mm, code_1)
    second = mid_reduction_um(diameter_2_mm, code_2)
    if first is None or second is None:
        return None
    return (first + second) / 2.0 / 1000.0 / module
