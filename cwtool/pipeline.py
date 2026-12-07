"""From a recording, its video analysis and parameters to ΔPD (cognitive workload)."""

from __future__ import annotations

import csv
import json
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
from scipy.signal import savgol_filter

from cwtool import __version__, luminance, model
from cwtool import hrv as hrv_module
from cwtool import lux as lux_module
from cwtool import quality
from cwtool.params import Parameters
from cwtool.recording import Recording
from cwtool.trim import Trim
from cwtool.video import VideoResult


@dataclass
class Result:
    """Output of :func:`run`, on the uniform analysis grid (``time``) and the ΔPD windows (``cw_time``)."""

    time: np.ndarray            # s, relative, uniform analysis grid
    luminance: np.ndarray       # cd/m², weighted fixation/background
    measured_raw: np.ndarray    # mm, lightly smoothed, scaled and aligned; NaN in long gaps
    measured: np.ndarray        # mm, smoothed, scaled and aligned; NaN in long gaps
    expected: np.ndarray        # mm, Watson & Yellott with dynamics
    cw_time: np.ndarray         # s, ΔPD window centres
    cw: np.ndarray              # mm, ΔPD = measured - expected, smoothed; NaN in long gaps
    cw_rms: float               # mm, residual RMS of ΔPD (about zero)
    cw_sd: float                # mm, standard deviation of ΔPD (unit for normalised ΔPD)
    expected_black: float       # mm, expected PD at the panel black point
    expected_white: float       # mm, expected PD at the panel white point
    offset: float               # mm, shift applied to the measured PD
    pupil_scale: float          # device units to mm actually applied (device scale × correction)
    rate: float                 # Hz, analysis rate
    measured_rate: float        # Hz, rate estimated from the recording's timestamps
    gap_fraction: float         # share of the grid left out of ΔPD: pupil gaps longer than max_gap, unknown luminance
    warnings: list = field(default_factory=list)
    luminance_mode: str = "display"   # see Prepared.mode
    # Lux sensor route (None otherwise): the sensor's average luminance and the video ratio Y_w / Y_frame
    # that distributes it, both on ``time``; the ratio is None with ``lux_use_video`` off.
    luminance_sensor: Optional[np.ndarray] = None       # cd/m²
    luminance_ratio: Optional[np.ndarray] = None
    fixation_weight: float = 0.26     # weight of the gaze circle in the weighted colour
    # How much light is left in ΔPD (see :func:`light_leakage`); NaN when the luminance barely varies.
    leak_slope: float = float("nan")  # mm of ΔPD per tenfold luminance
    leak_r2: float = float("nan")     # share of ΔPD's variance explained by log luminance and its recent change
    # Pupil samples the tracker reports at its ceiling (the pupil is at least that large): their share of the analysed
    # grid, and per ΔPD window whether most of it was at the ceiling (None: the device reports no ceiling)
    censored_fraction: float = 0.0
    cw_censored: Optional[np.ndarray] = None


def _odd(n: int, minimum: int = 3) -> int:
    n = max(int(n), minimum)
    return n if n % 2 else n + 1


def interp_nan(x: np.ndarray) -> np.ndarray:
    """``x`` with NaN samples linearly interpolated (held at the ends)."""
    x = np.asarray(x, dtype=float).copy()
    bad = ~np.isfinite(x)
    if bad.all():
        raise ValueError("signal has no valid samples")
    if bad.any():
        i = np.arange(len(x))
        x[bad] = np.interp(i[bad], i[~bad], x[~bad])
    return x


# Samples with both eyes needed to estimate the difference between them.
MIN_BOTH_EYES = 20


def combine_eyes(left: np.ndarray, right: np.ndarray, eye: str) -> np.ndarray:
    """"left", "right", or "both": the average, falling back to one eye where the other is missing.

    The eyes often differ by a steady amount (up to 0.26 mm on the Varjo calibration recordings), so
    falling back to one eye would step the average by half of it. Where one eye is missing it is
    therefore taken as the other plus the median difference between the eyes, measured on the samples
    with both (open issue 45); with fewer than MIN_BOTH_EYES such samples, the plain fallback is used."""
    left, right = np.asarray(left, dtype=float), np.asarray(right, dtype=float)
    if eye == "left":
        return left
    if eye == "right":
        return right
    both = np.isfinite(left) & np.isfinite(right)
    if both.sum() >= MIN_BOTH_EYES:
        diff = float(np.median(right[both] - left[both]))
        left, right = np.where(np.isnan(left), right - diff, left), np.where(np.isnan(right), left + diff, right)
    pair = np.vstack([left, right])
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(pair, axis=0)


# Pupil speed is measured over at least this span, so the threshold does not depend on the
# sampling rate (sample-to-sample noise would otherwise read as high speed at 200 Hz).
SPEED_SPAN = 0.04  # s


def artefacts(time: np.ndarray, mm: np.ndarray, max_speed: float, padding: float) -> np.ndarray:
    """Samples to drop: those where the pupil changes faster than ``max_speed`` (mm/s) towards
    the previous or next sample at least SPEED_SPAN away (blink edges, tracking jumps), widened by
    ``padding`` s on each side. Physiological pupil responses stay well below 10 mm/s."""
    drop = np.zeros(len(mm), bool)
    ok = np.flatnonzero(np.isfinite(mm) & np.isfinite(time))
    if max_speed <= 0 or len(ok) < 3:
        return drop
    t, v = time[ok], mm[ok]
    prev = np.searchsorted(t, t - SPEED_SPAN, side="right") - 1
    nxt = np.searchsorted(t, t + SPEED_SPAN, side="left")
    fast = np.zeros(len(t), bool)
    has = prev >= 0
    fast[has] |= np.abs(v[has] - v[prev[has]]) / (t[has] - t[prev[has]]) > max_speed
    has = nxt < len(t)
    fast[has] |= np.abs(v[nxt[has]] - v[has]) / (t[nxt[has]] - t[has]) > max_speed
    if not fast.any():
        return drop
    bad_t = t[fast]
    i = np.clip(np.searchsorted(bad_t, time), 1, len(bad_t) - 1) if len(bad_t) > 1 else np.zeros(len(time), int)
    near = np.minimum(np.abs(time - bad_t[np.maximum(i - 1, 0)]), np.abs(time - bad_t[i]))
    return near <= padding


def resample(time: np.ndarray, values: np.ndarray, rate: float, max_gap: float):
    """Put ``values`` on a uniform grid at ``rate`` Hz spanning the valid samples.

    Returns (grid, filled, valid): ``filled`` is linearly interpolated everywhere
    (so filters can run), ``valid`` is False inside gaps longer than ``max_gap`` s.
    """
    ok = np.isfinite(values) & np.isfinite(time)
    t, v = np.asarray(time)[ok], np.asarray(values)[ok]
    order = np.argsort(t)
    t, v = t[order], v[order]
    if len(t) < 2:
        raise ValueError("signal has fewer than two valid samples")
    grid = np.arange(t[0], t[-1] + 0.5 / rate, 1 / rate)
    filled = np.interp(grid, t, v)
    nxt = np.clip(np.searchsorted(t, grid), 1, len(t) - 1)
    span = t[nxt] - t[nxt - 1]
    exact = np.isclose(grid, t[nxt]) | np.isclose(grid, t[nxt - 1])
    valid = exact | (span <= max_gap)
    return grid, filled, valid


def relative_luminances(video: VideoResult, params: Parameters) -> tuple[np.ndarray, np.ndarray]:
    """Gaze-weighted and whole-scene relative luminance (0-1) per video sample, with the
    channel gains as a relative balance."""
    gains = np.asarray(params.gains, dtype=float)
    weights = luminance.SRGB_WEIGHTS * gains / gains.mean()
    return (video.weighted(params.gamma, params.fixation_weight) @ weights,
            video.frame_linear(params.gamma) @ weights)


def scene_luminance(video: VideoResult, params: Parameters) -> np.ndarray:
    """Absolute luminance (cd/m²) for each video sample: the per-pixel-linearised
    fixation and background means are weighted, then mapped onto [l_min, l_max]
    with channel gains."""
    return luminance.absolute_luminance(video.weighted(params.gamma, params.fixation_weight),
                                        params.l_min, params.l_max, params.gains)


# Scaled pupil diameters outside this range (mm) are treated as tracking errors.
PUPIL_RANGE_MM = (1.0, 9.0)
# A median diameter outside this range (mm) suggests a wrong pupil scale.
PLAUSIBLE_MM = (2.0, 8.0)


def steady_pupil(lum, params: Parameters, field_area: float) -> np.ndarray:
    """Light-adapted pupil (mm) for luminance ``lum`` (cd/m²): Watson & Yellott with the
    participant's light sensitivity applied to the luminance."""
    return model.watson_yellott(np.asarray(lum, dtype=float) * params.sensitivity, params.age, field_area,
                                params.eyes)


def dynamic_pupil(steady: np.ndarray, lum: np.ndarray, fs: float, delay: float, attack: Optional[float],
                  release: Optional[float], transient: float = 0.0, escape: float = 2.0,
                  stages: int = 1, fast_share: float = 0.0, fast_attack: float = 1.0) -> np.ndarray:
    """The steady-state pupil ``steady`` for luminance ``lum``, delayed. With the dynamics (``attack``
    given), it then goes through the attack/release filter with ``stages`` constriction stages, minus
    the transient constriction of ``transient`` mm at most, which has the same latency and
    constriction stages. Without them, the transient is not applied either."""
    pd = model.delay(steady, fs, delay)
    if attack is None:
        return pd
    pd = model.attack_release(pd, fs, attack, release, stages, fast_share, fast_attack)
    if transient > 0:
        tr = model.delay(model.escape_transient(lum, fs, escape), fs, delay)
        for _ in range(stages):
            tr = model.lowpass(tr, fs, release)
        pd = pd - transient * tr
    return pd


def expected_pupil(lum: np.ndarray, fs: float, params: Parameters, field_area: float) -> np.ndarray:
    """Expected pupil (mm) on a uniform grid at ``fs`` Hz for luminance ``lum`` (cd/m²), with the
    participant's parameters: :func:`steady_pupil`, then :func:`dynamic_pupil`."""
    dyn = params.dynamics
    return dynamic_pupil(steady_pupil(lum, params, field_area), lum, fs, params.delay,
                         params.attack if dyn else None, params.release if dyn else None,
                         params.transient, params.escape, params.constriction_stages,
                         params.dilation_fast_share, params.dilation_fast)


def windowed_difference(time, a, b, window_n: int):
    """Mean of (a - b) over consecutive windows of ``window_n`` samples, ignoring NaN.
    Windows without valid samples are NaN."""
    n = len(a) // window_n
    if n == 0:
        return np.empty(0), np.empty(0)
    d = (np.asarray(a) - np.asarray(b))[: n * window_n].reshape(n, window_n)
    t = np.asarray(time)[: n * window_n].reshape(n, window_n)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return t.mean(axis=1), np.nanmean(d, axis=1)


# Light leakage: the recent change of log luminance is its excess over a low-pass with this time constant (s);
# ΔPD needs this many windows and this spread of log10 luminance (SD) for the figures, and a note is added above
# LEAK_NOTE_R2.
LEAK_CHANGE_TAU = 2.0
LEAK_MIN_WINDOWS = 20
LEAK_MIN_SPREAD = 0.05
LEAK_NOTE_R2 = 0.1
# Windows within LEAK_SETTLE s after a luminance step (a change of log10 luminance of LEAK_STEP within 0.1 s) are
# left out: the measured pupil is smoothed and the expected one is not, so even a perfect pupil leaves a small
# step-shaped residual there, which the measure would count as light left in ΔPD (issue 50).
LEAK_STEP = 0.1
LEAK_MIN_SD = 0.01    # mm: a ΔPD flatter than this has nothing left for the light to explain
LEAK_SETTLE = 0.5


def light_leakage(cw: np.ndarray, log_lum: np.ndarray, change: np.ndarray) -> tuple[float, float]:
    """How much of ΔPD the light still explains, per ΔPD window: the slope of ΔPD on log10 luminance (mm per
    tenfold luminance) and the R² of ΔPD on log10 luminance and its recent change (both with an intercept).
    A model that removes the light leaves both near 0. NaN when there are too few windows or the luminance
    barely varies. If the task itself changes with the light, this also measures that."""
    ok = np.isfinite(cw) & np.isfinite(log_lum) & np.isfinite(change)
    y, x1, x2 = cw[ok], log_lum[ok], change[ok]
    if ok.sum() < LEAK_MIN_WINDOWS or np.std(x1) < LEAK_MIN_SPREAD:
        return float("nan"), float("nan")
    if np.std(y) < LEAK_MIN_SD:
        return 0.0, 0.0
    slope = float(np.polyfit(x1, y, 1)[0])
    design = np.column_stack([np.ones(len(y)), x1, x2])
    fit = design @ np.linalg.lstsq(design, y, rcond=None)[0]
    r2 = 1 - float(np.sum((y - fit) ** 2) / np.sum((y - y.mean()) ** 2))
    return slope, max(r2, 0.0)


def step_windows(log_lum: np.ndarray, fs: float, window_n: int) -> np.ndarray:
    """Per ΔPD window: True if it starts within LEAK_SETTLE s after (or contains) a luminance step."""
    lag = max(int(round(0.1 * fs)), 1)
    jump = np.zeros(len(log_lum), dtype=bool)
    jump[lag:] = np.abs(log_lum[lag:] - log_lum[:-lag]) > LEAK_STEP
    start = np.flatnonzero(jump & ~np.concatenate([[False], jump[:-1]])) - lag    # where the step began
    near = np.zeros(len(log_lum), dtype=bool)
    for i in start:
        reach = int(round(LEAK_SETTLE * fs))
        near[max(i - reach, 0): i + lag + reach + 1] = True
    n = len(near) // window_n
    return near[: n * window_n].reshape(n, window_n).any(axis=1)


def window_means(x: np.ndarray, window_n: int) -> np.ndarray:
    """Mean of ``x`` over the consecutive windows of :func:`windowed_difference`."""
    n = len(x) // window_n
    return np.asarray(x, dtype=float)[: n * window_n].reshape(n, window_n).mean(axis=1)


def residual_rms(x: np.ndarray) -> float:
    """Root mean square about zero of the finite values (NaN without any)."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    return float(np.sqrt(np.mean(x ** 2))) if len(x) else float("nan")


@dataclass
class Prepared:
    """Signals on the uniform grid before alignment; shared by :func:`run` and the calibration fit."""

    time: np.ndarray
    fs: float
    pupil: np.ndarray           # device units, smoothed, NaN in long gaps
    pupil_fast: np.ndarray      # device units, lightly smoothed, NaN in long gaps
    valid: np.ndarray           # False inside pupil gaps longer than max_gap and where the luminance is unknown
    luminance: np.ndarray       # cd/m²
    scale: Optional[float]      # device units to mm, None for pixel data (fitted per recording)
    notes: list = field(default_factory=list)
    # How the luminance was obtained: "display", "lux sensor", "camera, fixed exposure" or
    # "camera, relative" (lux device without lux data, mapped onto Lmin–Lmax like a display)
    mode: str = "display"
    lux_average: Optional[np.ndarray] = None     # cd/m², the sensor's average luminance (lux route)
    video_ratio: Optional[np.ndarray] = None     # Y_w / Y_frame (lux route with the video)
    censored: Optional[np.ndarray] = None        # True where the pupil is at the tracker's ceiling (a lower bound)

    @property
    def photometric(self) -> bool:
        """The luminance comes from the Lmin/Lmax mapping, so Lmin and Lmax have expected pupils."""
        return self.mode in ("display", "camera, relative")


def iris_factor(profile, params: Parameters) -> float:
    """The multiplier on the device's pupil scale for the participant's measured iris: a device that reports the pupil as a
    ratio to an iris it does not measure (the Varjo) assumes one, and the pupil in mm is that ratio times the participant's
    own. 1 when no iris was measured or the device measures the pupil itself."""
    if params.iris_diameter > 0 and profile.assumed_iris:
        return params.iris_diameter / profile.assumed_iris
    return 1.0


def ceiling_mask(rec: Recording, eyes: list, eye: str) -> Optional[np.ndarray]:
    """True at the samples whose pupil, as used (``eye``: "left", "right" or "both"), the tracker reports at its ceiling;
    None for a device without one."""
    flags = [rec.censored_left, rec.censored_right]
    if all(f is None for f in flags):
        return None
    mask = np.zeros(len(rec.time), dtype=bool)
    for k, name in enumerate(("left", "right")):
        if flags[k] is not None and eye in ("both", name):
            mask |= np.isfinite(eyes[k]) & np.asarray(flags[k], dtype=bool)
    return mask


def prepare(rec: Recording, video: VideoResult, params: Parameters) -> Prepared:
    """Pupil and luminance on the uniform analysis grid, before the pupil scale and alignment.

    Pupil (each eye, in device units): with a known scale, samples outside PUPIL_RANGE_MM and fast
    changes (:func:`artefacts`) are removed; pixel data (no scale) skip both filters, which need
    millimetres. The eyes are combined (``params.eye``), resampled at ``analysis_rate`` (0: the
    device's rate) with gaps up to ``max_gap`` interpolated, and smoothed twice: Savitzky-Golay
    order 2 over 0.5 s (``pupil``) and order 6 over 0.25 s (``pupil_fast``, the "raw" curve).

    Luminance (cd/m²), shifted by ``timelag``: from the lux sensor distributed with the video, the
    fixed-exposure camera, or the display photometry (also used, as relative, for a lux device
    without lux data). See ``docs/processing/pipeline.md``.
    """
    if len(video.time) < 2:
        raise ValueError("Video analysis has too few samples")
    profile = rec.profile
    fs = params.analysis_rate or profile.native_rate
    scale = None
    eyes = [np.asarray(rec.pupil_left, dtype=float), np.asarray(rec.pupil_right, dtype=float)]
    if profile.pupil_scale is not None:
        factor = iris_factor(profile, params)
        scale = profile.pupil_scale * params.pupil_correction * factor
        for k, raw in enumerate(eyes):
            with np.errstate(invalid="ignore"):
                bad = (raw * scale < PUPIL_RANGE_MM[0]) | (raw * scale > PUPIL_RANGE_MM[1])
            raw = np.where(bad, np.nan, raw)
            eyes[k] = np.where(artefacts(rec.time, raw * scale, params.max_pupil_speed,
                                         params.artefact_padding), np.nan, raw)
    raw = combine_eyes(eyes[0], eyes[1], params.eye)
    time, pupil, valid = resample(rec.time, raw, fs, params.max_gap)
    at_ceiling = ceiling_mask(rec, eyes, params.eye)
    if at_ceiling is not None:
        at_ceiling = np.interp(time, rec.time, at_ceiling.astype(float)) > 0.5
    smooth = savgol_filter(pupil, _odd(fs / 2 + 1), 2)
    fast = savgol_filter(pupil, _odd(fs / 4 + 1, 9), 6)
    smooth[~valid] = np.nan
    fast[~valid] = np.nan

    order = np.argsort(video.time)
    vt = video.time[order] - params.timelag
    notes = []
    if params.iris_diameter > 0:
        if profile.assumed_iris:
            notes.append(f"The pupil is scaled ×{iris_factor(profile, params):.3f} for the measured iris of "
                         f"{params.iris_diameter:g} mm ({profile.name} assumes {profile.assumed_iris:.1f} mm).")
        else:
            notes.append(f"The measured iris diameter is not used: {profile.name} measures the pupil itself.")
    lux_average = video_ratio = None
    if rec.luminance_source == "lux_sensor" and rec.lux_values is not None and len(rec.lux_values) >= 2:
        # Pignoni et al. 2021, eq. 5-8: the sensor gives the average luminance of the view; the
        # video distributes it: L = avgL · rL(gaze-weighted) / rL(whole frame).
        avg = luminance_from_lux(rec, params, time)
        lux_average = avg
        lum = avg
        if params.lux_use_video:
            y_w, y_frame = relative_luminances(video, params)
            ratio = np.where(y_frame[order] > 1e-4, y_w[order] / np.maximum(y_frame[order], 1e-4), 1.0)
            limit = params.lux_ratio_limit
            if limit > 0:
                bounded = np.clip(ratio, 1 / max(limit, 1.0), max(limit, 1.0))
                share = float(np.mean(bounded != ratio))
                if share > RATIO_BOUND_NOTE:
                    notes.append(f"The video ratio reached its bound (×{max(limit, 1.0):g}) in {share:.0%} of the video "
                                 "samples: the gaze area is much darker or brighter than the frame there (or the frame "
                                 "is nearly black). Raise 'Max video ratio' if that contrast is real.")
                ratio = bounded
            video_ratio = np.interp(time, vt, ratio)
            lum = avg * video_ratio
            spread = ratio_spread(ratio[y_frame[order] > RATIO_MIN_FRAME])
            if spread > RATIO_SPREAD_WARNING:
                notes.append(f"The video ratio that distributes the sensor's luminance varies ×{spread:.1f} "
                             "(10th to 90th percentile). That is expected when the gazed area differs from the "
                             "rest of the view, or when the sensor sees little of the changing screen; it is noise "
                             "on a uniform view. Compare the luminance and ratio plots with and without "
                             "'Distribute with the scene video'.")
        mode = "lux sensor"
        if rec.lux_sensor != params.light_sensor:
            notes.append(f"No {params.light_sensor} readings for this recording: the {rec.lux_sensor}'s are used.")
        if rec.lux_sensor == "AS7341":
            notes.append("The lux is estimated from the AS7341's bands with the datasheet's typical curves (about 10 % "
                         "for a sensor not calibrated; open issue 58).")
    elif rec.luminance_source == "lux_sensor" and params.camera_exposure == "fixed":
        # Fixed exposure: pixel values are proportional to scene luminance up to saturation.
        y_w, _ = relative_luminances(video, params)
        lum = np.interp(time, vt, params.camera_full_scale * y_w[order])
        clipped = clipped_fraction(video)
        if clipped > CLIPPED_WARNING:
            notes.append(f"The gaze area is saturated in {clipped:.0%} of the video samples: luminance is "
                         "underestimated there. A shorter exposure would avoid it.")
        mode = "camera, fixed exposure"
    else:
        mode = "display"
        if rec.luminance_source == "lux_sensor":
            notes.append("No light sensor data found (neither the TSL2591's lux log nor the AS7341's file): "
                         "luminance is estimated from the scene camera alone, "
                         "mapped onto Lmin–Lmax. With automatic exposure this is only relative; if the "
                         "exposure was fixed, set camera exposure to 'fixed'.")
            mode = "camera, relative"
        lum = np.interp(time, vt, scene_luminance(video, params)[order])

    # Where the luminance is not known it is only interpolated (or held at the ends), so ΔPD is left out there:
    # outside the lux log or in its gaps, and far from any analysed video sample (tracking lost, gaze outside
    # the scene video) whenever the video enters the luminance.
    known = np.ones(len(time), bool)
    if lux_average is not None:
        known &= covered(time, rec.lux_time - params.timelag, LUX_MAX_GAP)
    if lux_average is None or params.lux_use_video:
        known &= covered(time, vt, params.max_gap)
    unknown = valid & ~known
    if unknown.mean() > UNKNOWN_LUMINANCE_NOTE:
        source = "lux reading" if lux_average is not None and not params.lux_use_video else (
            "lux reading or analysed video" if lux_average is not None else "analysed video")
        notes.append(f"The luminance is unknown for {unknown.mean():.0%} of the recording (no {source} nearby); "
                     "ΔPD is left out there.")
    valid = valid & known
    smooth[~valid] = np.nan
    fast[~valid] = np.nan
    return Prepared(time, fs, smooth, fast, valid, lum, scale, notes, mode, lux_average, video_ratio, at_ceiling)


# Lux readings (about 10 Hz) further apart than this (s) leave the luminance unknown between them.
LUX_MAX_GAP = 1.0
# Share of the recording with unknown luminance above which a note says so.
UNKNOWN_LUMINANCE_NOTE = 0.01


def covered(time: np.ndarray, samples: np.ndarray, max_gap: float) -> np.ndarray:
    """True where ``time`` lies between two ``samples`` at most ``max_gap`` s apart, or within ``max_gap`` / 2 of
    a sample (so the ends of a record count up to half a gap beyond it)."""
    time = np.asarray(time, dtype=float)
    s = np.sort(np.asarray(samples, dtype=float))
    s = s[np.isfinite(s)]
    if len(s) == 0:
        return np.zeros(len(time), bool)
    if len(s) == 1:
        return np.abs(time - s[0]) <= max_gap / 2
    i = np.clip(np.searchsorted(s, time), 1, len(s) - 1)
    lo, hi = s[i - 1], s[i]
    inside = (time >= s[0]) & (time <= s[-1]) & (hi - lo <= max_gap)
    return inside | (np.minimum(np.abs(time - lo), np.abs(time - hi)) <= max_gap / 2)


# The video ratio Y_w / Y_frame is judged on frames that are not nearly black, and flagged when its
# 10th to 90th percentile spread exceeds this factor.
RATIO_MIN_FRAME = 0.005
# Share of video samples at the ratio's bound above which a note says so.
RATIO_BOUND_NOTE = 0.05
RATIO_SPREAD_WARNING = 1.5


def ratio_spread(ratio: np.ndarray) -> float:
    """90th / 10th percentile of ``ratio`` (1 = constant); 0 without samples."""
    ratio = np.asarray(ratio, dtype=float)
    ratio = ratio[np.isfinite(ratio) & (ratio > 0)]
    if len(ratio) < 10:
        return 0.0
    p10, p90 = np.percentile(ratio, [10, 90])
    return float(p90 / p10)


# Mean code value above which an area counts as saturated, and the share of saturated samples
# that triggers a warning.
CLIPPED_CODE = 250
CLIPPED_WARNING = 0.05


def clipped_fraction(video: VideoResult) -> float:
    """Share of video samples whose gaze area is saturated in any channel."""
    if not len(video.time):
        return 0.0
    return float((video.fixation_rgb.max(axis=1) >= CLIPPED_CODE).mean())


@dataclass
class CameraCalibration:
    """Result of calibrating a fixed-exposure camera against the lux sensor: the full-scale luminance and how steady it
    was.
    """
    white: float          # cd/m² at full scale for the recording's exposure
    spread: float         # 90th / 10th percentile of the per-sample estimates (1 = perfectly constant)
    samples: int
    notes: list


def calibrate_camera(rec: Recording, video: VideoResult, params: Parameters) -> CameraCalibration:
    """Full-scale luminance of a fixed-exposure scene camera, from a recording that also has a lux log.

    The sensor's average luminance and the whole frame's relative luminance describe the same view, so
    their ratio is the luminance that saturates the camera. It is estimated per video sample and the
    median is kept. A large spread means the exposure was not fixed (or the sensor and camera saw
    different scenes). Apply it to recordings without a lux log made with the same exposure, or scale
    it with camera_reference_ms / camera_exposure_ms.
    """
    if rec.lux_values is None or len(rec.lux_values) < 2:
        raise ValueError("The recording has no lux sensor data to calibrate the camera with")
    order = np.argsort(video.time)
    t = video.time[order] - params.timelag
    _, y_frame = relative_luminances(video, params)
    y_frame = y_frame[order]
    avg = luminance_from_lux(rec, params, t)
    inside = (t >= rec.lux_time[0] - params.timelag) & (t <= rec.lux_time[-1] - params.timelag)
    usable = inside & (y_frame > 0.005) & (video.background_rgb[order].max(axis=1) < CLIPPED_CODE)
    if usable.sum() < 10:
        raise ValueError("Too few video samples overlap the lux log with a usable (not black, not saturated) frame")
    ratio = avg[usable] / y_frame[usable]
    p10, p50, p90 = np.percentile(ratio, [10, 50, 90])
    spread = float(p90 / p10) if p10 > 0 else float("inf")
    notes = []
    if spread > 2:
        notes.append(f"The estimate varies {spread:.1f}× across the recording: the exposure was probably not "
                     "fixed, or the sensor and the camera saw different parts of the scene.")
    return CameraCalibration(float(p50), spread, int(usable.sum()), notes)


def luminance_from_lux(rec: Recording, params: Parameters, time: np.ndarray) -> np.ndarray:
    """Average luminance (cd/m²) from the lux sensor on the analysis grid."""
    smoothed = lux_module.smooth(rec.lux_values, lux_module.smoothing(rec.lux_sensor))
    avg = lux_module.average_luminance(smoothed, params.lux_gain, params.lux_offset, params.lux_solid_angle)
    return np.interp(time, rec.lux_time - params.timelag, avg)


def event_mask(time: np.ndarray, events, labels: str) -> np.ndarray:
    """Samples inside events whose label is in the comma-separated ``labels`` (case-insensitive)."""
    wanted = {x.strip().lower() for x in labels.split(",") if x.strip()}
    mask = np.zeros(len(time), bool)
    for e in events:
        if e.label.strip().lower() in wanted:
            mask |= (time >= e.start) & (time <= e.end)
    return mask


def alignment_offset(expected, measured, valid, params: Parameters, time, events, notes) -> float:
    """Offset (mm) added to the scaled measured PD, according to ``params.alignment``."""
    mode = params.alignment
    if mode == "none":
        return 0.0
    if mode == "fixed":
        return params.pupil_offset
    use = valid & np.isfinite(measured)
    if mode == "baseline":
        base = use & event_mask(time, events, params.baseline_events)
        if base.any():
            return float(np.median(expected[base] - measured[base]))
        notes.append(f"No events labelled '{params.baseline_events}': aligned on the whole recording instead.")
    return float(np.median(expected[use] - measured[use]))


def run(rec: Recording, video: VideoResult, params: Parameters) -> Result:
    """The whole analysis: :func:`prepare`, the expected pupil, the pupil scale (fitted to the expected
    mean for pixel data), the alignment offset, then ΔPD averaged over ``cw_window`` s and smoothed
    (Savitzky-Golay order 1, ``cw_smoothing`` windows each side). Warnings are collected in the result."""
    rec = lux_module.select(rec, params.light_sensor)
    prep = prepare(rec, video, params)
    profile, fs, time, valid = rec.profile, prep.fs, prep.time, prep.valid
    notes = list(prep.notes)
    if profile.experimental:
        notes.insert(0, f"Experimental support for {profile.name}: the reader has not been checked on a real "
                        "recording yet; check the pupil, gaze and timing before relying on the results.")
    notes += rec.notes
    notes += quality.assess(rec).notes()
    if profile.luminance_source == "display":
        notes += luminance.display_notes(params.l_min, params.l_max, profile)
    expected = expected_pupil(prep.luminance, fs, params, profile.field_area)

    scale = prep.scale
    if scale is None:
        # Pixel units: scale so the mean measured PD equals the mean expected PD (2021 method).
        scale = float(np.nanmean(expected[valid]) / np.nanmean(prep.pupil)) * params.pupil_correction
    measured = prep.pupil * scale
    measured_raw = prep.pupil_fast * scale
    offset = alignment_offset(expected, measured, valid, params, time, rec.events, notes)
    measured += offset
    measured_raw += offset
    median = float(np.nanmedian(measured))     # as plotted and exported, after the offset
    if not PLAUSIBLE_MM[0] <= median <= PLAUSIBLE_MM[1]:
        notes.append(f"Median measured pupil is {median:.2f} mm, outside {PLAUSIBLE_MM[0]:g}–"
                     f"{PLAUSIBLE_MM[1]:g} mm: check the pupil scale correction and offset.")

    window_n = max(int(round(params.cw_window * fs)), 1)
    cw_time, cw = windowed_difference(time, measured, expected, window_n)
    good = np.isfinite(cw)
    if good.sum() >= 3:
        smooth = savgol_filter(interp_nan(cw), min(_odd(params.cw_smoothing * 2), _odd(len(cw) - 2)), 1)
        cw = np.where(good, smooth, np.nan)

    cw_censored, censored_fraction = None, 0.0
    if prep.censored is not None:
        censored_fraction = float(prep.censored[valid].mean()) if valid.any() else 0.0
        cw_censored = (window_means(prep.censored.astype(float), window_n) > 0.5)[: len(cw_time)]

    log_lum = np.log10(np.maximum(prep.luminance, 1e-4))
    change = log_lum - model.lowpass(log_lum, fs, LEAK_CHANGE_TAU)
    leak_cw = np.where(step_windows(log_lum, fs, window_n)[: len(cw)], np.nan, cw)
    leak_slope, leak_r2 = light_leakage(leak_cw, window_means(log_lum, window_n), window_means(change, window_n))
    if leak_r2 > LEAK_NOTE_R2:
        notes.append(f"The light still explains {leak_r2:.0%} of the variance of ΔPD ({leak_slope:+.2f} mm per tenfold "
                     "luminance): the model does not remove it fully, so ΔPD changes where the light changes may "
                     "not be workload. Check the parameters (or whether the task itself follows the light).")

    if prep.photometric:
        ends = steady_pupil(np.array([params.l_min, params.l_max]), params, profile.field_area)
    else:
        ends = (float("nan"), float("nan"))  # Lmin/Lmax are not used with a lux sensor or fixed exposure

    return Result(time=time, luminance=prep.luminance, measured_raw=measured_raw, measured=measured,
                  expected=expected, cw_time=cw_time, cw=cw, cw_rms=residual_rms(cw),
                  cw_sd=float(np.nanstd(cw)) if good.any() else float("nan"),
                  expected_black=float(ends[0]), expected_white=float(ends[1]), offset=offset,
                  pupil_scale=scale, rate=fs, measured_rate=rec.measured_rate,
                  gap_fraction=float(1 - valid.mean()), warnings=notes, luminance_mode=prep.mode,
                  luminance_sensor=prep.lux_average, luminance_ratio=prep.video_ratio,
                  fixation_weight=params.fixation_weight, leak_slope=leak_slope, leak_r2=leak_r2,
                  censored_fraction=censored_fraction, cw_censored=cw_censored)


def luminance_route(r: Result) -> Optional[dict]:
    """How the luminance was built from the lux sensor, over the valid part of the recording: the median
    sensor luminance, and, with the video, the median and 10th–90th percentile of its ratio. None for
    the other routes."""
    if r.luminance_sensor is None:
        return None
    sensor = r.luminance_sensor[np.isfinite(r.luminance_sensor)]
    out = {"sensor": float(np.median(sensor)) if len(sensor) else float("nan"), "ratio": None}
    if r.luminance_ratio is not None:
        ratio = r.luminance_ratio[np.isfinite(r.luminance_ratio)]
        if len(ratio):
            out["ratio"] = (float(np.median(ratio)), *(float(x) for x in np.percentile(ratio, [10, 90])))
    return out


def event_means(result: Result, events, trim: Optional[Trim] = None) -> list[tuple[str, float, float, float]]:
    """Mean ΔPD (mm) within each event: (label, start, end, mean). With a ``trim``, an event is clipped to its
    range and averaged over the ΔPD windows that are kept; one with nothing left is dropped."""
    out = []
    keep = trim.keep_mask(result.cw_time) if trim is not None and trim.active else None
    for e in events:
        start, end = e.start, e.end
        if keep is not None:
            if trim.start is not None:
                start = max(start, trim.start)
            if trim.end is not None:
                end = min(end, trim.end)
            if end <= start:
                continue
        sel = (result.cw_time >= start) & (result.cw_time <= end)
        if keep is not None:
            sel &= keep
            if not sel.any():
                continue
        vals = result.cw[sel]
        vals = vals[np.isfinite(vals)]
        out.append((e.label, start, end, float(vals.mean()) if len(vals) else float("nan")))
    return out


def hrv_windows(rec: Recording) -> list[tuple[str, float, float]]:
    """The windows the heart rate variability is computed for: the whole recording and each event, clipped to it
    (``(label, start, end)`` in seconds on the relative clock)."""
    first, last = (float(rec.time[0]), float(rec.time[-1])) if len(rec.time) else (0.0, 0.0)
    return [("recording", first, last)] + [(e.label, max(e.start, first), min(e.end, last))
                                           for e in rec.events if e.end > first and e.start < last]


def export(result: Result, rec: Recording, params: Parameters, out_dir: Path, trim: Optional[Trim] = None,
           sensors=(), hrv: bool = True, hrv_beats: Optional[dict] = None, progress=None) -> list[Path]:
    """Write the results of a recording as one package in ``out_dir``: ``<name>_pupil.csv``, ``<name>_cw.csv``,
    ``<name>_events.csv`` (with events), ``<name>_lux.csv`` (with a lux log), one ``<name>_<sensor>.csv`` for each
    of ``sensors`` (:class:`cwtool.sensors.Sensor`), for a sensor with an ECG (a Shimmer) also its heart rate
    variability (``<name>_<sensor>_hrv.csv`` per window: the recording and each event, and
    ``<name>_<sensor>_beats.csv``, unless ``hrv`` is False; ``hrv_beats`` maps a sensor's name to the beats already found
    for it, :func:`cwtool.hrv.beats_of`, so that the detection is not repeated), ``<name>_params.json`` and
    ``<name>_export.json`` (what the package holds); returns their paths.

    ``trim`` (:class:`cwtool.trim.Trim`) leaves out the parts of the recording that are not wanted, from every
    file; ΔPD in SD units is then normalised with the SD of what is kept. ``progress``, if given, is called with the share
    of the package written (0 to 1). The HRV is worked out on the whole recording and then cut at the export range's
    markers (:func:`cwtool.hrv.analyse`). See docs/reference/outputs.md."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    trim = trim or Trim()
    paths = []
    first, last = (float(rec.time[0]), float(rec.time[-1])) if len(rec.time) else (0.0, 0.0)
    steps, done = 5 + len(sensors), [0]

    def step() -> None:
        done[0] += 1
        if progress is not None:
            progress(min(1.0, done[0] / steps))

    keep = trim.keep_mask(result.time)
    keep_cw = trim.keep_mask(result.cw_time)
    sd = result.cw_sd
    if trim.active:
        kept = result.cw[keep_cw]
        kept = kept[np.isfinite(kept)]
        sd = float(np.std(kept)) if len(kept) else float("nan")

    p = out_dir / f"{rec.name}_pupil.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["timestamp_unix", "timestamp_relative", "luminance_cdm2",
                    "pupil_measured_mm", "pupil_measured_raw_mm", "pupil_expected_mm"])
        for row in zip(result.time[keep] + rec.epoch_start, result.time[keep], result.luminance[keep],
                       result.measured[keep], result.measured_raw[keep], result.expected[keep]):
            w.writerow([f"{v:.6f}" for v in row])
    paths.append(p)
    step()

    p = out_dir / f"{rec.name}_cw.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        ceiling = result.cw_censored
        w.writerow(["timestamp_unix", "timestamp_relative", "delta_pd_mm", "delta_pd_sd"]
                   + (["at_tracker_ceiling"] if ceiling is not None else []))
        flags = ceiling[keep_cw] if ceiling is not None else [None] * int(keep_cw.sum())
        for t, v, c in zip(result.cw_time[keep_cw], result.cw[keep_cw], flags):
            w.writerow([f"{t + rec.epoch_start:.6f}", f"{t:.6f}", f"{v:.6f}", f"{v / sd:.6f}"]
                       + ([int(c)] if ceiling is not None else []))
    paths.append(p)
    step()

    means = event_means(result, rec.events, trim) if rec.events else []
    if means:
        p = out_dir / f"{rec.name}_events.csv"
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["event", "start_relative", "end_relative", "mean_delta_pd_mm", "mean_delta_pd_sd"])
            for label, s, e, m in means:
                w.writerow([label, f"{s:.3f}", f"{e:.3f}", f"{m:.6f}", f"{m / sd:.6f}"])
        paths.append(p)

    step()      # the event means
    if rec.lux_time is not None and len(rec.lux_time):
        p = out_dir / f"{rec.name}_lux.csv"
        sel = trim.keep_mask(rec.lux_time, first, last)
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            # the AS7341's column is its bands' estimate, named so that it is not taken for a lux meter's reading
            w.writerow(["timestamp_unix", "timestamp_relative",
                        "lux (AS7341 estimate)" if rec.lux_sensor == "AS7341" else "lux"])
            for t, v in zip(rec.lux_time[sel], rec.lux_values[sel]):
                w.writerow([f"{t + rec.epoch_start:.6f}", f"{t:.6f}", f"{v:.6f}"])
        paths.append(p)

    sensor_info = []
    for sensor in sensors:
        kept_rows = sensor.select(trim.keep_mask(sensor.unix - rec.epoch_start, first, last))
        p = out_dir / f"{rec.name}_{sensor.name}.csv"
        kept_rows.write_csv(p, rec.epoch_start)
        paths.append(p)
        info = {"file": p.name, "kind": sensor.kind, "source": str(sensor.path), "rows": len(kept_rows),
                "columns": ["timestamp_unix", "timestamp_relative"] + sensor.header[1:]}
        if hrv and hrv_module.has_ecg(sensor):
            try:
                found = hrv_module.analyse(sensor, rec.epoch_start, hrv_windows(rec), trim,
                                           beats=(hrv_beats or {}).get(sensor.name))
            except ImportError as e:                    # NeuroKit2 is not installed: the rest of the package is written
                warnings.warn(str(e))
                info["hrv"] = {"skipped": str(e)}
                found = None
            if found is not None:
                results, beats = found
                files = hrv_module.write_files(results, beats, out_dir, f"{rec.name}_{sensor.name}", rec.epoch_start,
                                               trim, first, last)
                paths += files
                info["hrv"] = {"files": [q.name for q in files], "lead": "II (LL-RA), ExG chip 1 channel 1",
                               "sampling rate (Hz)": round(beats.rate, 2), "ecg gain": beats.gain,
                               "notes": beats.notes}
        sensor_info.append(info)
        step()

    p = out_dir / f"{rec.name}_params.json"
    params.save(p, device=rec.device)
    paths.append(p)

    p = out_dir / f"{rec.name}_export.json"
    p.write_text(json.dumps({
        "recording": rec.name,
        "device": rec.device,
        "route": rec.route or None,
        "scene video": str(rec.scene_video) if rec.scene_video else None,
        "recording folder": str(rec.folder),
        "time": {"timestamp_unix": "Unix time (s)",
                 "timestamp_relative": "seconds from the recording's first sample (time zero of the plots)",
                 "unix time of time zero": rec.epoch_start,
                 "recording span, relative (s)": [first, last]},
        "trim": trim.to_dict() if trim.active else None,
        "kept seconds": (sum(b - a for a, b in trim.kept_spans(first, last)) if trim.active else last - first),
        "delta_pd_sd": "recording" if not trim.active else "kept data",
        "delta_pd_sd_mm": sd,
        "sensors": sensor_info,
        "tracking quality": quality.assess(rec).as_dict(),
        "log alignment": rec.log_alignment,
        "gaze check": rec.gaze_check,
        "gaze offset (deg, right, down)": list(rec.gaze_offset) if rec.gaze_offset else None,
        "gaze offset course": rec.gaze_offset_course,
        "files": [q.name for q in paths] + [p.name],
        "cwtool": __version__,
    }, indent=2))
    paths.append(p)
    return paths
