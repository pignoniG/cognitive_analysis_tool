"""Tests of the gaze check: the dot of each place is found in the scene video, the gaze is compared with it, and the
offset that moves the gaze onto the dots is recovered."""

import cv2
import numpy as np
import pytest

from cwtool import gazecheck
from cwtool.projection import Projection
from cwtool.recording import DeviceProfile, Recording

EPOCH = 1_700_000_000.0
FPS = 30
SIZE = (320, 240)
FOV = (100.0, 75.0)
PLACES = [(0, 0), (-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0)]
FIRST = 5.0          # s: the first place's onset


def _dot_xy(u, v, projection=None):
    """Where the place's logged direction (15° and 12° per grid step, as in VR) falls in the video."""
    proj = projection or Projection.from_fov(FOV)
    return tuple(float(c) for c in proj.from_direction(15 * u, -12 * v)[0])


def _write(folder, offset=(2.0, -1.5), lost=(), noise=0.004, moving=False, vr=True, projection=None, logged=None,
           end=None, gap=20.0):
    """A recording whose video shows the gaze check's dot and whose gaze is the dot turned back by ``offset`` (deg; right,
    down), as a tracker turned on the head would see it. Places in ``lost`` show no dot. ``vr``: the run file logs the
    places' directions (else their screen places); ``projection``: where the directions fall in the video (default: FOV
    centred), the one the recording's profile gives is ``logged`` (default: the same). ``end``: a second gaze check
    ``gap`` s after the first (its own file, gaze rows only, as the validation task writes), with the gaze this far off."""
    folder.mkdir(parents=True, exist_ok=True)
    w, h = SIZE
    second = FIRST + 2 * len(PLACES) + gap                  # the second check's first onset
    total = (second if end is not None else FIRST) + 2 * len(PLACES) + 2
    writer = cv2.VideoWriter(str(folder / "scene.avi"), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (w, h))
    rng = np.random.default_rng(0)
    for n in range(int(total * FPS)):
        t = n / FPS
        frame = np.full((h, w, 3), 128, np.uint8)
        frame[:, : w // 6] = 90                       # something in the background that does not move
        k = int((t - FIRST) // 2)
        if end is not None and t >= second:
            k = int((t - second) // 2)
        if 0 <= k < len(PLACES) and k not in lost:
            x, y = _dot_xy(*PLACES[k], projection)
            if moving:
                x += 0.05 * np.sin(t * 3)
            cv2.circle(frame, (int(x * w), int(y * h)), 6, (0, 0, 0), -1)
            cv2.circle(frame, (int(x * w), int(y * h)), 2, (255, 255, 255), -1)
        writer.write(frame)
    writer.release()
    rows = ["# tool: test", "time,duration,r,g,b,label,onset_unix_ms,phase,target_u,target_v,target_x,target_y,target_az_deg,"
            "target_el_deg", f"0,{FIRST},128,128,128,Gray,{EPOCH * 1000:.0f},light,,,,,,"]
    for k, (u, v) in enumerate(PLACES):
        place = f",,{u * 15},{-v * 12}" if vr else "{:.4f},{:.4f},,".format(*_dot_xy(u, v, projection))
        rows.append(f"{FIRST + 2 * k},2,128,128,128,Gaze target {k + 1},{(EPOCH + FIRST + 2 * k) * 1000:.0f},gaze,{u},{v},"
                    + place)
    (folder / "calibration_run_test.csv").write_text("\n".join(rows) + "\n")
    if end is not None:
        rows = rows[:2] + [f"{second + 2 * k},2,128,128,128,Gaze target {k + 1},{(EPOCH + second + 2 * k) * 1000:.0f},gaze,"
                           f"{u},{v},,,{u * 15},{-v * 12}" for k, (u, v) in enumerate(PLACES)]
        (folder / "gaze_check_end_test.csv").write_text("\n".join(rows) + "\n")
    time = np.arange(0, total, 1 / 100)
    gaze = np.full((len(time), 2), np.nan)
    checks = [(FIRST, offset)] + ([(second, end)] if end is not None else [])
    for start, off in checks:
        for k, (u, v) in enumerate(PLACES):
            inside = (time >= start + 2 * k + 0.3) & (time < start + 2 * k + 2)
            seen = gazecheck.shift_gaze(np.array([_dot_xy(u, v, projection)]), (-off[0], -off[1]),
                                        projection or Projection.from_fov(FOV))[0]
            gaze[inside] = seen + rng.normal(0, noise, (inside.sum(), 2))
    used = logged or projection
    profile = DeviceProfile(name="varjo", pupil_unit="mm", pupil_scale=1.0, luminance_source="display",
                            field_of_view=used.field_of_view if used else FOV, projection=used.as_tuple() if used else None)
    return Recording(name="t", profile=profile, folder=folder, time=time, epoch_start=EPOCH,
                     pupil_left=np.full(len(time), 4.0), pupil_right=np.full(len(time), 4.0), gaze=gaze,
                     scene_video=folder / "scene.avi")


def test_the_offset_is_recovered(tmp_path):
    rec = _write(tmp_path / "rec", offset=(2.0, -1.5))
    result, message = gazecheck.check(rec)
    assert result is not None, message
    assert result.found == 9 and result.source == "calibration_run_test.csv"
    for p in result.places:
        assert p.dot == pytest.approx(_dot_xy(p.u, p.v), abs=0.01)
    assert result.offset_deg == pytest.approx((2.0, -1.5), abs=0.3)          # right and up
    assert result.offset[0] > 0 and result.offset[1] < 0
    assert result.error_before_deg > 3 * result.error_after_deg
    assert result.spread_deg < 1.0 and not result.notes
    assert "9 of 9 places" in result.summary()
    import json
    saved = json.loads(json.dumps(result.as_dict()))                       # goes into the export as it is
    assert saved["found"] == 9 and len(saved["places"]) == 9


def test_places_without_a_dot_are_left_out(tmp_path):
    """On a screen the gaze is compared with the dots found: places without one are left out."""
    rec = _write(tmp_path / "rec", lost=(2, 5), vr=False)
    result, _ = gazecheck.check(rec)
    assert result.reference == "dots"
    assert result.found == 7 and [p.index for p in result.places if p.dot is None] == [3, 6]
    assert any("not clear" in n for n in result.notes)
    assert result.offset_deg == pytest.approx((2.0, -1.5), abs=0.3)


def test_in_vr_the_gaze_is_compared_with_the_logged_directions(tmp_path):
    """In VR the places' directions are known: places whose dot is not found still count, in the head's degrees."""
    rec = _write(tmp_path / "rec", lost=(2, 5))
    result, _ = gazecheck.check(rec)
    assert result.reference == "directions" and result.found == 9
    assert [p.index for p in result.places if p.dot is None] == [3, 6]
    assert result.offset_deg == pytest.approx((2.0, -1.5), abs=0.2)
    assert "dots' directions" in result.summary()


def test_the_videos_projection_is_measured_from_the_dots(tmp_path):
    """A capture not centred on the head's straight ahead and narrower than assumed (as the Quest's over Link): the dots
    measure it, the offset in the head's degrees does not depend on it, and the summary says it differs."""
    from cwtool.devices import quest
    real = quest.LINK_PROJECTION
    rec = _write(tmp_path / "rec", offset=(1.0, 2.0), projection=real, logged=Projection.from_fov(FOV))
    result, _ = gazecheck.check(rec)
    assert result.projection == pytest.approx(real.as_tuple(), abs=0.01)
    assert result.projection_residual < 0.005 and result.projection_differs()
    assert Projection.from_tuple(result.projection).field_of_view == pytest.approx((79.3, 50.0), abs=1.0)
    assert "the video's projection measured" in result.summary()
    same = _write(tmp_path / "same", offset=(1.0, 2.0), projection=real)
    again, _ = gazecheck.check(same)
    assert not again.projection_differs() and "projection" not in again.summary()
    assert again.offset_deg == pytest.approx((1.0, 2.0), abs=0.2)


def test_no_run_file_no_check(tmp_path):
    rec = _write(tmp_path / "rec")
    (tmp_path / "rec" / "calibration_run_test.csv").unlink()
    result, message = gazecheck.check(rec)
    assert result is None and "no calibration run file" in message


def test_a_run_file_without_a_gaze_check_is_not_used(tmp_path):
    rec = _write(tmp_path / "rec")
    (tmp_path / "rec" / "calibration_run_test.csv").write_text(
        f"time,r,g,b,label,onset_unix_ms\n0,128,128,128,Gray,{EPOCH * 1000:.0f}\n")
    assert gazecheck.check(rec)[0] is None



def test_the_offset_found_puts_the_gaze_on_the_dots(tmp_path):
    rec = _write(tmp_path / "rec", offset=(2.0, -1.5))
    first, _ = gazecheck.check(rec)
    total = first.total_offset_deg()
    moved = gazecheck.apply_offset(rec, total)
    assert moved.gaze_offset == pytest.approx(total) and any("gaze offset" in n for n in moved.notes)
    again, _ = gazecheck.check(moved)
    assert again.applied_deg == pytest.approx(total)
    assert again.error_before_deg < 0.5 and max(abs(v) for v in again.offset_deg) < 0.3
    assert again.total_offset_deg() == pytest.approx(total, abs=0.3)
    assert "applied" in again.summary()


def test_the_session_offset_is_saved_with_the_recording_and_applied_on_reading(tmp_path):
    from cwtool import devices
    from conftest import write_varjo_recording
    folder = write_varjo_recording(tmp_path / "varjo", [128] * 4)
    plain = devices.load(folder)
    assert plain.gaze_offset is None and gazecheck.load_offset(folder) is None
    gazecheck.save_offset(folder, (2.0, -1.0))
    assert (folder / gazecheck.OFFSET_FILE).exists() and gazecheck.load_offset(folder) == (2.0, -1.0)
    moved = devices.load(folder)
    assert moved.gaze_offset == (2.0, -1.0)
    ok = np.isfinite(plain.gaze[:, 0])
    assert (moved.gaze[ok, 0] > plain.gaze[ok, 0]).all() and (moved.gaze[ok, 1] < plain.gaze[ok, 1]).all()
    # the same angle is the same shift at the centre: 2° of a 120° field is about 1.4 % of the width there
    assert np.allclose(gazecheck.shift_gaze(np.array([[0.5, 0.5]]), (2.0, 0.0), (120.0, 105.0))[0, 0], 0.5 + np.tan(np.radians(2)) / (2 * np.tan(np.radians(60))))
    assert devices.load(folder, gaze_offset=(0.0, 0.0)).gaze_offset is None            # overridden for one reading
    gazecheck.save_offset(folder, None)
    assert not (folder / gazecheck.OFFSET_FILE).exists()


def test_a_confirmed_offset_is_kept_even_at_zero(tmp_path):
    from cwtool import gazecheck
    assert not gazecheck.offset_confirmed(tmp_path)
    gazecheck.save_offset(tmp_path, (0.0, 0.0))                   # not confirmed: nothing kept
    assert not (tmp_path / gazecheck.OFFSET_FILE).exists()
    gazecheck.save_offset(tmp_path, (0.0, 0.0), confirmed=True)   # confirmed: kept, and nothing applied
    assert gazecheck.offset_confirmed(tmp_path) and gazecheck.load_offset(tmp_path) is None
    gazecheck.save_offset(tmp_path, (1.5, -0.5), source="gaze check", confirmed=True)
    assert gazecheck.offset_confirmed(tmp_path) and gazecheck.load_offset(tmp_path) == (1.5, -0.5)


def test_a_gaze_that_does_not_follow_the_dots_gives_no_offset(tmp_path):
    """A gaze that stays on the centre (the participant did not follow, or the gaze was read at the wrong time: open issue
    67) is said, and no offset is proposed or saved."""
    rec = _write(tmp_path / "rec")
    still = np.where(np.isfinite(rec.gaze), 0.5 + np.random.default_rng(2).normal(0, 0.004, rec.gaze.shape), np.nan)
    rec = rec.__class__(**{**rec.__dict__, "gaze": still})
    result, message = gazecheck.check(rec)
    assert result is not None and message == "the gaze did not follow the dots"
    assert not result.followed and result.follow < gazecheck.MIN_FOLLOW
    assert result.offset_deg is None and result.total_offset_deg() is None
    assert "did not follow the dots" in result.summary() and any("hardly moved" in n for n in result.notes)
    assert result.error_before_deg > 10


def test_a_gaze_that_follows_the_dots_is_said_to(tmp_path):
    result, _ = gazecheck.check(_write(tmp_path / "rec"))
    assert result.followed and result.follow == pytest.approx(1.0, abs=0.1)


def _middle(start):
    return EPOCH + start + len(PLACES)                         # the middle of a check's nine 2 s places


def test_a_second_gaze_check_gives_the_drift(tmp_path):
    rec = _write(tmp_path / "rec", offset=(2.0, -1.5), end=(3.0, -1.0))
    first, _ = gazecheck.check(rec)
    assert first.source == "calibration_run_test.csv" and first.end.source == "gaze_check_end_test.csv"
    assert first.end.found == 9 and first.end.offset_deg == pytest.approx((3.0, -1.0), abs=0.3)
    drift = first.drift()
    assert drift.change_deg == pytest.approx((1.0, 0.5), abs=0.3) and drift.interpolated
    assert drift.start_unix == pytest.approx(_middle(FIRST)) and drift.minutes == pytest.approx((18 + 20) / 60, abs=0.01)
    assert "drift to the second gaze check" in first.summary() and "moved linearly" in first.summary()
    import json
    saved = json.loads(json.dumps(first.as_dict()))
    assert saved["drift"]["interpolated"] and saved["end"]["found"] == 9


def test_a_small_drift_is_interpolated_between_the_checks(tmp_path):
    rec = _write(tmp_path / "rec", offset=(2.0, -1.5), end=(3.0, -1.0))
    first, _ = gazecheck.check(rec)
    total = first.total_offset_deg()
    end = gazecheck.end_offset(first, total)
    assert end[0] == pytest.approx(first.end.total_offset_deg())
    gazecheck.save_offset(rec.folder, total, "gaze check", confirmed=True, end=end)
    course = gazecheck.load_course(rec.folder)
    assert course["start_unix"] == pytest.approx(_middle(FIRST), abs=0.01)
    moved = gazecheck.apply_offset(rec)
    assert moved.gaze_offset_course is not None and any("linearly" in n for n in moved.notes)
    # each check is read with the offset at its time: both are left on their dots
    again, _ = gazecheck.check(moved)
    assert again.applied_deg == pytest.approx(total, abs=0.05)
    assert again.end.applied_deg == pytest.approx(end[0], abs=0.05)
    assert again.error_before_deg < 0.5 and again.end.error_before_deg < 0.5
    # halfway between the checks, the offset is halfway
    half = (course["start_unix"] + course["end_unix"]) / 2
    assert gazecheck.applied_at(moved, half) == pytest.approx(tuple((a + b) / 2 for a, b in zip(total, end[0])), abs=0.002)
    # an operator's change to the first offset moves the second by as much
    nudged = gazecheck.end_offset(first, (total[0] + 0.5, total[1]))
    assert nudged[0] == pytest.approx((end[0][0] + 0.5, end[0][1]))


def test_a_large_drift_keeps_the_first_offset(tmp_path):
    rec = _write(tmp_path / "rec", offset=(2.0, -1.5), end=(6.0, 1.5))
    first, _ = gazecheck.check(rec)
    drift = first.drift()
    assert drift.size_deg == pytest.approx(5.0, abs=0.4) and not drift.interpolated
    assert "only the first offset is used" in first.summary()
    assert gazecheck.end_offset(first, first.total_offset_deg()) is None
    gazecheck.save_offset(rec.folder, first.total_offset_deg(), "gaze check", end=None)
    assert gazecheck.load_course(rec.folder) is None
    assert gazecheck.apply_offset(rec).gaze_offset_course is None


def test_without_a_second_check_there_is_no_drift(tmp_path):
    first, _ = gazecheck.check(_write(tmp_path / "rec"))
    assert first.end is None and first.drift() is None and "drift" not in first.summary()
