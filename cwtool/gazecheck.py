"""The calibration's gaze check: where the dot was in the scene video against where the eye tracker says the gaze was.

The calibration presenter (and the validation task's calibration) opens with a dot moving through 9 places, 3 s each, on the
lead-in grey; its run file logs each place's onset (``phase`` = ``gaze``, :func:`cwtool.calibration.gaze_targets`). For each
place this module

1. finds the dot in the scene video: the frames of the place's window (after the eyes have had time to get there) are
   averaged, the average over all the places' windows is the background (the dot is elsewhere in each), and the dot is
   the strongest blob of the difference; its contrast against the difference's noise says how sure that is;
2. takes the gaze in the same window (the median of the tracker's gaze, normalised to the video);
3. gives the difference, dot minus gaze.

The median difference over the places found, as an angle, is the offset that would move the gaze onto the dots; its spread
and the residual after removing it say whether one offset is enough. Nothing is applied here: the operator decides (open
issue 61).

In VR the presenter logs each place's direction from the head (``target_az_deg``, ``target_el_deg``) and the dot is fixed to
the head, so (open issue 61, 23 November 2026):

- the offset is measured in the head's degrees, between those directions and the gaze's, without going through the
  video's assumed field of view (the gaze needs no dot found in the video);
- the dots found in the video, at known directions, measure the video's projection (``cwtool.projection``): a Quest
  capture over Link covers 79° × 50°, not centred on the head's straight ahead. It is reported, and saved with the
  recording on request (``cwtool.devices.quest.save_projection``), so the gaze is placed through it from then on.

This works when the dot is the only thing that changes between the places: a head-fixed dot in a headset's capture (Varjo,
Quest), or a monitor seen by glasses' scene camera with the head still. A moving head shifts the background and lowers
the dots' contrast; places whose dot is not clear are left out and said.

A second gaze check after the session's last block (the validation task's ``gaze_check_end_*.csv``, gaze rows only, open
issue 70) is checked the same way (:attr:`GazeCheck.end`), and the two offsets give the gaze's drift over the session
(:class:`Drift`). When it is small (at most MAX_DRIFT_INTERPOLATED), the session's offset is saved with both ends and moved
linearly in time from the first to the second (:func:`apply_offset`); a larger drift is a tracker or headset that moved on
the head at some moment, not a slow drift, so only the first offset is used and the drift is reported.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from cwtool import calibration
from cwtool.projection import Projection, direction_to_angles, fit, of_profile
from cwtool.recording import Recording
from cwtool.video import FrameClock

SETTLE = 0.6            # s after a place's onset before its window starts: the saccade and the eyes' settling
END_MARGIN = 0.2        # s before the next place
FRAMES_PER_PLACE = 6    # frames averaged in a window
WIDTH = 320             # px, width the frames are scaled to
MIN_CONTRAST = 6.0      # the dot's peak against the difference's robust noise (MADs) below which it is not found
MIN_GAZE_SAMPLES = 20   # gaze samples a window needs
MIN_PLACES = 3          # places needed for an offset
NOISE_FLOOR = 1.0       # grey levels: the noise is never taken as smaller (a clean synthetic or static picture)
MIN_PROJECTION_DOTS = 5         # dots at known directions needed to measure the video's projection
MAX_PROJECTION_RESIDUAL = 0.01  # normalised widths: a projection that leaves the dots further off is not trusted
PROJECTION_NOTE = (2.0, 0.01)   # deg of field, normalised centre: a measured projection this far from the one in use is news
MIN_FOLLOW = 0.25       # the gaze's spread over the places as a share of the dots' below which it did not follow them
MAX_DRIFT_INTERPOLATED = 2.0    # deg: the two gaze checks' offsets this close are interpolated over the session


@dataclass
class Place:
    """One place of the gaze check."""
    index: int                         # 1-based, as the run file's label
    u: float                           # grid place (right, down)
    v: float
    start: float                       # s, recording time of the analysed window
    end: float
    dot: Optional[tuple]               # (x, y) normalised video coordinates of the dot found, None if not found
    contrast: float                    # the dot's peak in robust noise units
    gaze: Optional[tuple]              # (x, y) median gaze in the window, None without enough samples
    gaze_spread: float                 # normalised: median distance of the gaze samples from their median
    samples: int
    target_deg: Optional[tuple] = None  # picture angles (deg; right, down) of the place's logged direction (VR runs)
    gaze_deg: Optional[tuple] = None    # picture angles of the median gaze, through the video's projection

    @property
    def difference(self) -> Optional[tuple]:
        """Dot minus gaze (normalised), when both are known."""
        if self.dot is None or self.gaze is None:
            return None
        return (self.dot[0] - self.gaze[0], self.dot[1] - self.gaze[1])


@dataclass
class GazeCheck:
    """The gaze check's result."""
    places: list
    offset: Optional[tuple]            # (dx, dy) normalised, at the video's centre: the offset below there
    offset_deg: Optional[tuple]        # deg (right, down): the angle that moves the gaze onto the dots; None if too few
    spread_deg: float                  # median distance (deg) of the places' differences from the offset
    error_before_deg: float            # median distance (deg) between gaze and dot, as recorded
    error_after_deg: float             # the same with the offset added
    source: str                        # the run file
    notes: list = field(default_factory=list)
    applied_deg: Optional[tuple] = None   # the session's gaze offset already applied to the gaze compared
    reference: str = "dots"            # what the gaze is compared with: "dots" (found in the video) or "directions" (logged)
    projection: Optional[tuple] = None  # the video's projection measured from the dots (cx, cy, fx, fy), when it could be
    projection_residual: float = float("nan")   # normalised: the dots' median distance from the fitted projection
    projection_used: Optional[tuple] = None     # the projection the gaze was placed with
    follow: float = float("nan")       # the gaze's spread over the places as a share of the dots' (1: it went as far)
    time_unix: Optional[float] = None  # s, the middle of the check's places on the presenting computer's clock
    end: Optional["GazeCheck"] = None  # the second gaze check, after the session's last block, when there is one

    def drift(self) -> Optional["Drift"]:
        """The gaze's drift from this check to the second one, when both give an offset."""
        if self.end is None:
            return None
        a, b = self.total_offset_deg(), self.end.total_offset_deg()
        if a is None or b is None or self.time_unix is None or self.end.time_unix is None:
            return None
        return Drift(a, b, self.time_unix, self.end.time_unix)

    @property
    def followed(self) -> bool:
        """False when the gaze hardly moved between the places: no offset is proposed then."""
        return not (self.follow < MIN_FOLLOW)

    @property
    def found(self) -> int:
        if self.reference == "directions":
            return sum(p.gaze is not None for p in self.places)
        return sum(p.difference is not None for p in self.places)


    def summary(self) -> str:
        applied = (f" (with the session's offset of {self.applied_deg[0]:+.1f}° right, {self.applied_deg[1]:+.1f}° down "
                   "applied)") if self.applied_deg else ""
        if not self.followed:
            return (f"gaze check{applied}: the gaze did not follow the dots (it moved {self.follow:.0%} as far as they did "
                    f"over {self.found} of {len(self.places)} places); no offset proposed")
        if self.offset_deg is None:
            return f"gaze check{applied}: {self.found} of {len(self.places)} places usable, too few for an offset"
        dx, dy = self.offset_deg
        against = "the dots' directions" if self.reference == "directions" else "the dots"
        text = (f"gaze check{applied}: {self.found} of {len(self.places)} places; gaze off {against} by "
                f"{self.error_before_deg:.1f}° (median); a further {dx:+.1f}° right, {dy:+.1f}° down would leave "
                f"{self.error_after_deg:.1f}° (places' spread {self.spread_deg:.1f}°)")
        if self.projection_differs():
            text += f"; the video's projection measured: {Projection.from_tuple(self.projection).describe()}"
        if self.end is not None:
            drift = self.drift()
            text += ("; " + drift.summary()) if drift is not None else \
                f"; second gaze check ({self.end.source}): {self.end.summary().split(': ', 1)[-1]}, no drift measured"
        return text

    def projection_differs(self) -> bool:
        """Whether the projection measured from the dots differs from the one the gaze was placed with."""
        if self.projection is None:
            return False
        if self.projection_used is None:
            return True
        new, old = Projection.from_tuple(self.projection), Projection.from_tuple(self.projection_used)
        field = max(abs(a - b) for a, b in zip(new.field_of_view, old.field_of_view))
        return field > PROJECTION_NOTE[0] or max(abs(new.cx - old.cx), abs(new.cy - old.cy)) > PROJECTION_NOTE[1]

    def total_offset_deg(self) -> Optional[tuple]:
        """The session's offset that would put the gaze on the dots: the one applied plus the one found."""
        if self.offset_deg is None:
            return None
        a = self.applied_deg or (0.0, 0.0)
        return (a[0] + self.offset_deg[0], a[1] + self.offset_deg[1])

    def as_dict(self) -> dict:
        out = asdict(self)
        out["found"] = self.found
        out["summary"] = self.summary()
        if self.end is not None:
            out["end"] = self.end.as_dict()
            drift = self.drift()
            out["drift"] = drift.as_dict() if drift is not None else None
        return out


@dataclass
class Drift:
    """How the gaze check's offset changed from the first check to the second (deg; right, down)."""
    start_deg: tuple                   # the session's total offset at the first check
    end_deg: tuple                     # at the second
    start_unix: float                  # s, the checks' middles on the presenting computer's clock
    end_unix: float

    @property
    def change_deg(self) -> tuple:
        return (self.end_deg[0] - self.start_deg[0], self.end_deg[1] - self.start_deg[1])

    @property
    def size_deg(self) -> float:
        return float(np.hypot(*self.change_deg))

    @property
    def minutes(self) -> float:
        return (self.end_unix - self.start_unix) / 60.0

    @property
    def interpolated(self) -> bool:
        """Whether the offset is moved linearly between the checks: a drift this small is taken as a slow one."""
        return self.size_deg <= MAX_DRIFT_INTERPOLATED and self.end_unix > self.start_unix

    def summary(self) -> str:
        dx, dy = self.change_deg
        text = (f"drift to the second gaze check {self.minutes:.1f} min later: {self.size_deg:.1f}° ({dx:+.1f}° right, "
                f"{dy:+.1f}° down; its offset {self.end_deg[0]:+.1f}° right, {self.end_deg[1]:+.1f}° down)")
        if self.interpolated:
            return text + "; the offset is moved linearly between the two"
        return (text + f"; more than {MAX_DRIFT_INTERPOLATED:.0f}°: the tracker moved on the head at some moment, so only "
                "the first offset is used")

    def as_dict(self) -> dict:
        out = asdict(self)
        out.update(change_deg=self.change_deg, size_deg=self.size_deg, minutes=self.minutes,
                   interpolated=self.interpolated, summary=self.summary())
        return out


def _folders(rec: Recording) -> list:
    folders = [rec.folder]
    if rec.scene_video is not None and Path(rec.scene_video).parent != Path(rec.folder):
        folders.append(Path(rec.scene_video).parent)
    return [f for f in folders if f is not None]


def _run_file(rec: Recording) -> Optional[Path]:
    for folder in _folders(rec):
        found = calibration.find_run_file(folder)
        if found is not None and calibration.gaze_targets(found):
            return found
    return None


def _end_file(rec: Recording) -> Optional[Path]:
    """The second gaze check's run file next to the recording (:func:`cwtool.calibration.find_end_gaze_check`)."""
    for folder in _folders(rec):
        found = calibration.find_end_gaze_check(folder)
        if found is not None and calibration.gaze_targets(found):
            return found
    return None


def _window_frames(cap, clock: FrameClock, start: float, end: float, n_frames: int) -> Optional[np.ndarray]:
    """The mean of up to FRAMES_PER_PLACE frames between ``start`` and ``end`` (video clock), grey, scaled to WIDTH."""
    first, last = (int(i) for i in clock.index(np.array([start, end])))
    if first < 0 or last < 0 or last < first or first >= n_frames:
        return None
    wanted = set(np.linspace(first, min(last, n_frames - 1), FRAMES_PER_PLACE).round().astype(int))
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    frames = []
    for i in range(first, min(last, n_frames - 1) + 1):
        ok = cap.grab()
        if not ok:
            break
        if i in wanted:
            ok, frame = cap.retrieve()
            if ok:
                h, w = frame.shape[:2]
                small = cv2.resize(frame, (WIDTH, max(1, round(h * WIDTH / w))), interpolation=cv2.INTER_AREA)
                frames.append(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(float))
    return np.mean(frames, axis=0) if frames else None


def _find_dot(diff: np.ndarray, radius_px: float) -> tuple[Optional[tuple], float]:
    """The strongest blob of ``diff`` (normalised x, y) and its peak in robust noise units."""
    k = max(3, int(round(radius_px)) * 2 + 1)
    blurred = cv2.GaussianBlur(diff, (k, k), 0)
    noise = max(1.4826 * float(np.median(np.abs(blurred - np.median(blurred)))), NOISE_FLOOR)
    base = float(np.median(blurred))
    y, x = np.unravel_index(int(np.argmax(blurred)), blurred.shape)
    contrast = float((blurred[y, x] - base) / noise)
    # the blob's weighted centre above half its peak (the peak itself sits anywhere on a flat top)
    above = (blurred > base + 0.5 * (blurred[y, x] - base)).astype(np.uint8)
    _, labels = cv2.connectedComponents(above)
    blob = labels == labels[y, x]
    weights = (blurred - base) * blob
    ys, xs = np.indices(blurred.shape)
    total = float(weights.sum())
    cx, cy = (float((weights * xs).sum() / total), float((weights * ys).sum() / total)) if total > 0 else (float(x), float(y))
    h, w = diff.shape
    return ((cx + 0.5) / w, (cy + 0.5) / h), contrast


def check(rec: Recording, run_file: Optional[Path] = None, dot_deg: float = 1.6) -> tuple[Optional[GazeCheck], str]:
    """The gaze check of ``rec`` from the run file in its folder (or its scene video's), and a message (why there is none
    when it is None). ``rec`` must already be aligned to its video (the run file's Unix times are placed by its
    ``epoch_start``). ``dot_deg`` is the dot's diameter, which sizes the blob looked for. Found from the folder, a second
    gaze check next to it is checked too (:attr:`GazeCheck.end`, :meth:`GazeCheck.drift`)."""
    if run_file is not None:
        return _check(rec, run_file, dot_deg)
    run_file = _run_file(rec)
    if run_file is None:
        return None, "no calibration run file with a gaze check next to the recording"
    first, message = _check(rec, run_file, dot_deg)
    end_file = _end_file(rec)
    if first is not None and end_file is not None:
        first.end, _ = _check(rec, end_file, dot_deg)
    return first, message


def applied_at(rec: Recording, unix: Optional[float]) -> Optional[tuple]:
    """The session's gaze offset applied to ``rec``'s gaze at ``unix`` (s, presenting computer's clock): the one saved, or
    on its course between the two gaze checks when it moves (:func:`apply_offset`)."""
    course = rec.gaze_offset_course
    if course is None or unix is None:
        return rec.gaze_offset
    return tuple(float(v) for v in _course_offsets(course, np.array([unix]))[0])


def _course_offsets(course: dict, unix: np.ndarray) -> np.ndarray:
    """The offset (deg; right, down) at each of ``unix``: linear between the course's two ends, held before and after."""
    t0, t1 = course["start_unix"], course["end_unix"]
    w = np.clip((np.asarray(unix, dtype=float) - t0) / (t1 - t0), 0.0, 1.0)[:, None]
    return (1 - w) * np.asarray(course["start_deg"], dtype=float) + w * np.asarray(course["end_deg"], dtype=float)


def _check(rec: Recording, run_file: Path, dot_deg: float) -> tuple[Optional[GazeCheck], str]:
    if rec.scene_video is None:
        return None, "no scene video"
    if not np.isfinite(rec.epoch_start):
        return None, "the recording does not give its Unix start time"
    targets = calibration.gaze_targets(run_file)
    if not targets:
        return None, f"no gaze check in {run_file.name}"
    when = float(np.mean([t.onset_unix + t.duration / 2 for t in targets]))
    applied = applied_at(rec, when)
    cap = cv2.VideoCapture(str(rec.scene_video))
    if not cap.isOpened():
        return None, f"cannot open {Path(rec.scene_video).name}"
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        clock = FrameClock(fps, rec.scene_frame_times)
        windows = []
        for k, t in enumerate(targets):
            start = t.onset_unix - rec.epoch_start + SETTLE
            end = t.onset_unix - rec.epoch_start + max(t.duration, SETTLE + 0.4) - END_MARGIN
            windows.append((k, t, start, end, _window_frames(cap, clock, start, end, n_frames)))
    finally:
        cap.release()
    means = [w[4] for w in windows if w[4] is not None]
    directions = all(t.direction is not None for t in targets)
    if len(means) < MIN_PLACES and not directions:
        return None, f"the video covers only {len(means)} of the gaze check's {len(targets)} places"
    background = np.median(np.stack(means), axis=0) if len(means) >= MIN_PLACES else None
    proj = of_profile(rec.profile)
    fov = proj.field_of_view
    radius_px = background.shape[1] * (dot_deg / 2) / fov[0] if background is not None else 0.0

    places, notes = [], []
    gaze = np.asarray(rec.gaze, dtype=float)
    time = np.asarray(rec.time, dtype=float)
    for k, t, start, end, mean in windows:
        dot, contrast = (None, 0.0)
        if mean is not None and background is not None:
            dot, contrast = _find_dot(np.abs(mean - background), radius_px)
            if contrast < MIN_CONTRAST:
                dot = None
        inside = (time >= start) & (time <= end) & np.isfinite(gaze).all(axis=1)
        g, spread, g_deg = None, float("nan"), None
        if inside.sum() >= MIN_GAZE_SAMPLES:
            g = tuple(float(v) for v in np.median(gaze[inside], axis=0))
            spread = float(np.median(np.hypot(*(gaze[inside] - g).T)))
            g_deg = tuple(float(v) for v in proj.to_angles(np.array(g)))
        target = tuple(float(v) for v in direction_to_angles(*t.direction)[0]) if t.direction is not None else None
        places.append(Place(k + 1, t.u, t.v, float(start), float(end), dot, contrast, g, spread, int(inside.sum()),
                            target, g_deg))

    lost = [p.index for p in places if p.dot is None]
    if lost:
        notes.append(f"The dot was not clear in the video at places {', '.join(map(str, lost))} (a moving head, or the "
                     "video does not show it there).")
    no_gaze = [p.index for p in places if p.gaze is None]
    if no_gaze:
        notes.append(f"Too little gaze at places {', '.join(map(str, no_gaze))}.")

    # The video's projection from the dots at known directions (VR): where the head's directions fall in the video.
    measured, residual = None, float("nan")
    with_dot = [(t.direction, p.dot) for t, p in zip(targets, places) if t.direction is not None and p.dot is not None]
    if len(with_dot) >= MIN_PROJECTION_DOTS:
        dirs = np.array([d for d, _ in with_dot])
        if len(np.unique(dirs[:, 0])) >= 2 and len(np.unique(dirs[:, 1])) >= 2:
            fitted, residual = fit(dirs, np.array([p for _, p in with_dot]))
            if fitted.fx > 0 and fitted.fy > 0 and residual <= MAX_PROJECTION_RESIDUAL:
                measured = fitted.as_tuple()
            else:
                notes.append(f"The dots do not fit one projection (median {residual:.3f} of the width off): the video's "
                             "projection was not measured.")

    # The offset is an angle (a tracker turned on the head, or in a headset, shifts the gaze by the same angle everywhere):
    # each place's difference in picture angles, their median, and the error left when the gaze is moved by it as the
    # session's offset would move it (:func:`shift_gaze`, an addition in picture angles). In VR the places' logged
    # directions are the reference, in the head's degrees; otherwise the dots found, through the video's projection.
    if directions:
        usable = [p for p in places if p.gaze is not None]
        reference = np.array([p.target_deg for p in usable]) if usable else np.zeros((0, 2))
    else:
        usable = [p for p in places if p.difference is not None]
        reference = proj.to_angles(np.array([p.dot for p in usable])) if usable else np.zeros((0, 2))
    kind = "directions" if directions else "dots"
    if len(usable) < MIN_PLACES:
        return GazeCheck(places, None, None, float("nan"), float("nan"), float("nan"), run_file.name, notes,
                         applied_deg=applied, reference=kind, projection=measured,
                         projection_residual=residual, projection_used=proj.as_tuple(), time_unix=when), f"only {len(usable)} places usable"
    seen = np.array([p.gaze_deg for p in usable])
    # A gaze that hardly moves between places did not follow the dots (or is read at the wrong time: clocks far apart,
    # open issue 67); an offset from it would be wrong, so none is proposed.
    reach = float(np.sqrt(np.var(reference, axis=0).sum()))
    follow = float(np.sqrt(np.var(seen, axis=0).sum()) / reach) if reach > 0 else float("nan")
    if follow < MIN_FOLLOW:
        notes.append(f"The gaze hardly moved between the places ({follow:.0%} of the dots' spread): the participant did not "
                     "follow the dots, or the gaze was read at the wrong time (the tracker's clock far from the "
                     "presenter's computer's, and the recording not aligned by the gaze check's saccades). No offset is "
                     "proposed.")
        diffs_deg = reference - seen
        before = float(np.median(np.hypot(*diffs_deg.T)))
        return GazeCheck(places, None, None, float("nan"), before, float("nan"), run_file.name, notes,
                         applied_deg=applied, reference=kind, projection=measured, projection_residual=residual,
                         projection_used=proj.as_tuple(), follow=follow, time_unix=when), "the gaze did not follow the dots"
    diffs_deg = reference - seen
    offset_deg = tuple(float(v) for v in np.median(diffs_deg, axis=0))
    before = float(np.median(np.hypot(*diffs_deg.T)))
    after = float(np.median(np.hypot(*(diffs_deg - offset_deg).T)))
    centre = np.array([[proj.cx, proj.cy]])
    offset = tuple(float(v) for v in (shift_gaze(centre, offset_deg, proj) - centre)[0])
    return GazeCheck(places, offset, offset_deg, after, before, after, run_file.name, notes,
                     applied_deg=applied, reference=kind, projection=measured, projection_residual=residual,
                     projection_used=proj.as_tuple(), follow=follow, time_unix=when), "checked"


# The operator's gaze offset, per recording (session): how a tracker sits on the head, or in a headset, changes between
# sessions, so the offset is saved next to the recording, as the trim is, and applied when it is read.
OFFSET_FILE = "cwtool_gaze_offset.json"


def load_offset(folder: Optional[Path]) -> Optional[tuple]:
    """The gaze offset (deg; right, down) saved with the recording in ``folder``, or None."""
    import json
    path = Path(folder) / OFFSET_FILE if folder is not None else None
    if path is None or not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
        dx, dy = float(data["right_deg"]), float(data["down_deg"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return (dx, dy) if (dx, dy) != (0.0, 0.0) else None


def load_course(folder: Optional[Path]) -> Optional[dict]:
    """The gaze offset's course saved with the recording, when it moves between two gaze checks: ``start_deg``,
    ``end_deg`` (deg; right, down), ``start_unix``, ``end_unix`` (s, the presenting computer's clock); else None."""
    import json
    path = Path(folder) / OFFSET_FILE if folder is not None else None
    if path is None or not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
        end = data["end"]
        course = {"start_deg": (float(data["right_deg"]), float(data["down_deg"])),
                  "end_deg": (float(end["right_deg"]), float(end["down_deg"])),
                  "start_unix": float(data["start_unix"]), "end_unix": float(end["unix"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return course if course["end_unix"] > course["start_unix"] else None


def end_offset(check: Optional[GazeCheck], offset_deg: tuple) -> Optional[tuple]:
    """The offset at the second gaze check to save with ``offset_deg`` (the one confirmed for the first), as
    :func:`save_offset`'s ``end``: the second check's offset moved as the operator moved the first's from its check's, when
    the drift is small enough to interpolate; else None (the first offset alone)."""
    drift = check.drift() if check is not None else None
    if drift is None or not drift.interpolated:
        return None
    moved = (offset_deg[0] - drift.start_deg[0], offset_deg[1] - drift.start_deg[1])
    return ((drift.end_deg[0] + moved[0], drift.end_deg[1] + moved[1]), drift.start_unix, drift.end_unix)


def save_offset(folder: Path, offset_deg: Optional[tuple], source: str = "operator", confirmed: bool = False,
                end: Optional[tuple] = None) -> Path:
    """Save the gaze offset (deg; right, down) with the recording; None or zero removes it, unless ``confirmed``: the
    operator confirmed it in the gaze correction (:func:`offset_confirmed`), a zero offset too. ``end``: (offset at the
    second gaze check, the first check's Unix time, the second's), to move the offset linearly between them
    (:func:`end_offset`)."""
    import json
    from datetime import datetime
    path = Path(folder) / OFFSET_FILE
    offset_deg = tuple(offset_deg) if offset_deg is not None else (0.0, 0.0)
    if offset_deg == (0.0, 0.0) and not confirmed and end is None:
        path.unlink(missing_ok=True)
        return path
    data = {"right_deg": round(float(offset_deg[0]), 3), "down_deg": round(float(offset_deg[1]), 3), "source": source,
            "saved": datetime.now().isoformat(timespec="seconds")}
    if end is not None:
        (ex, ey), start_unix, end_unix = end
        data["start_unix"] = round(float(start_unix), 3)
        data["end"] = {"right_deg": round(float(ex), 3), "down_deg": round(float(ey), 3), "unix": round(float(end_unix), 3)}
    if confirmed:
        data["confirmed"] = True
    path.write_text(json.dumps(data, indent=2))
    return path


def offset_confirmed(folder: Optional[Path]) -> bool:
    """Whether the operator confirmed the gaze correction of the recording in ``folder`` (the app then analyses its video
    without asking)."""
    import json
    path = Path(folder) / OFFSET_FILE if folder is not None else None
    if path is None or not path.exists():
        return False
    try:
        return bool(json.loads(path.read_text()).get("confirmed"))
    except (OSError, ValueError, AttributeError):
        return False


def has_gaze_check(rec: Recording) -> bool:
    """Whether the run file next to the recording has a gaze check (the app then asks for the gaze to be confirmed)."""
    return _run_file(rec) is not None


def shift_gaze(gaze: np.ndarray, offset_deg: tuple, projection) -> np.ndarray:
    """Gaze in normalised video coordinates moved by ``offset_deg`` (deg; right, down) in picture angles, through
    ``projection`` (a :class:`~cwtool.projection.Projection`, or a field of view centred), so the same offset is the same
    angle anywhere in the picture."""
    proj = projection if isinstance(projection, Projection) else Projection.from_fov(projection)
    gaze = np.asarray(gaze, dtype=float)
    out = proj.from_angles(proj.to_angles(gaze.reshape(-1, 2)) + np.asarray(offset_deg, dtype=float))
    return out.reshape(gaze.shape)


def apply_offset(rec: Recording, offset_deg: Optional[tuple] = None) -> Recording:
    """``rec`` with the gaze offset applied: ``offset_deg`` when given, else the one saved with it (none: unchanged). A
    saved offset with an end at a second gaze check moves linearly from the first check's to the second's (each sample by
    its Unix time on the recording's clock, the read one: before the alignment, which moves it by seconds, against
    checks tens of minutes apart), held before the first and after the second."""
    from dataclasses import replace
    course = load_course(rec.folder) if offset_deg is None else None
    if course is not None:
        offsets = _course_offsets(course, rec.epoch_start + np.asarray(rec.time, dtype=float)) \
            if np.isfinite(rec.epoch_start) else None
        if offsets is not None:
            (ax, ay), (bx, by) = course["start_deg"], course["end_deg"]
            moved = proj_shift(rec, offsets)
            return replace(rec, gaze=moved, gaze_offset=(float(ax), float(ay)), gaze_offset_course=course,
                           notes=list(rec.notes) + [
                               f"The gaze is moved by {ax:+.2f}° right, {ay:+.2f}° down at the first gaze check, then "
                               f"linearly to {bx:+.2f}° right, {by:+.2f}° down at the second "
                               f"{(course['end_unix'] - course['start_unix']) / 60:.1f} min later (the session's gaze "
                               f"offset and its drift, {OFFSET_FILE})."])
    offset = offset_deg if offset_deg is not None else load_offset(rec.folder)
    if offset is None or tuple(offset) == (0.0, 0.0):
        return rec
    dx, dy = offset
    return replace(rec, gaze=shift_gaze(rec.gaze, offset, of_profile(rec.profile)), gaze_offset=(float(dx), float(dy)),
                   notes=list(rec.notes) + [f"The gaze is moved by {dx:+.2f}° right, {dy:+.2f}° down (the session's gaze "
                                            f"offset, {OFFSET_FILE})."])


def proj_shift(rec: Recording, offsets: np.ndarray) -> np.ndarray:
    """``rec``'s gaze moved by a per-sample offset (n × 2 deg; right, down) in picture angles."""
    proj = of_profile(rec.profile)
    gaze = np.asarray(rec.gaze, dtype=float)
    return proj.from_angles(proj.to_angles(gaze) + offsets)
