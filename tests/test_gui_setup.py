"""Opening a recording sets up what its folder already holds (the presenter's calibration run file, a display photometry
file), shows the tracking quality, and takes the participant's iris diameter."""

import dataclasses
import json
import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
pytest.importorskip("pyqtgraph")

pytestmark = pytest.mark.usefixtures("isolated_qsettings")

from PySide6.QtWidgets import QApplication  # noqa: E402

from cwtool import calibration  # noqa: E402
from cwtool.gui.main_window import MainWindow  # noqa: E402
from cwtool.params import DisplayPhotometry, Parameters, unused_parameters  # noqa: E402
from conftest import write_varjo_recording  # noqa: E402

EPOCH = 1_700_000_000.0


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait_for(app, condition, timeout=30):
    end = time.time() + timeout
    while not condition() and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    return condition()


def write_run_file(path, start_unix):
    """A run file in the calibration presenter's layout: four steps, one second each."""
    rows = [("time", "duration", "r", "g", "b", "label", "onset_unix_ms")]
    for i, (g, label) in enumerate([(0, "Black"), (128, "Gray 128"), (255, "Gray 255"), (0, "Black")]):
        rows.append((float(i), 1.0, g, g, g, label, round((start_unix + i) * 1000)))
    path.write_text("# tool: test\n# status: completed\n" + "\n".join(",".join(map(str, r)) for r in rows) + "\n")


def test_the_folders_run_file_and_photometry_set_up_the_recording(app, tmp_path):
    folder = write_varjo_recording(tmp_path / "rec", [128, 255, 0, 128, 64, 200, 90, 128], pupil_mm=3.0, iris_mm=12.0)
    write_run_file(folder / "session__calibration_run_x.csv", EPOCH + 2.0)
    (folder / "._session__calibration_run_x.csv").write_bytes(b"\x00\x05\x16\x07\xb0")      # macOS's companion file
    DisplayPhotometry("varjo", 0.05, 140.0, 2.2, "measured").save(folder / "display_photometry.json")
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.recording is not None)
        assert len(w.sequence.steps) == 4
        assert w.sequence_check.isChecked() and w.sequence_start.value() == pytest.approx(2.0, abs=0.02)
        params = w.params_panel.params()
        assert (params.l_min, params.l_max) == (0.05, 140.0)
        text = w.recording_label.text()
        assert "tracking:" in text and "fixed iris of 12.0 mm" in text
    finally:
        w.close()


def test_a_recording_without_them_keeps_the_manual_steps(app, tmp_path):
    folder = write_varjo_recording(tmp_path / "rec", [128, 255, 0, 128], pupil_mm=3.0)
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.recording is not None)
        assert not w.sequence_check.isChecked()
        assert "tracking:" in w.recording_label.text()
        assert "XR: Varjo capture" in w.recording_label.text()          # the route stands out at the top
    finally:
        w.close()


def test_the_route_of_a_neon_in_a_quest_stands_out(app, tmp_path):
    from test_neon_xr import _xr_recording
    from cwtool import palette
    folder, _ = _xr_recording(tmp_path)
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.recording is not None)
        text = w.recording_label.text()
        assert "XR: Meta Quest capture (com.oculus.vrshell)" in text and palette.ROUTE_XR in text
    finally:
        w.close()


def test_the_finders_ignore_other_files(tmp_path):
    (tmp_path / "events.csv").write_text("a,b\n1,2\n")
    (tmp_path / "notes.json").write_text('{"kind": "something else"}')
    (tmp_path / "bad.json").write_text("not json")
    (tmp_path / "._run.csv").write_bytes(b"\xb0\x00")
    assert calibration.find_run_file(tmp_path) is None and DisplayPhotometry.find(tmp_path) is None
    # another log with onset times (the n-back log has them, and sorts after the run file) is not a calibration run
    (tmp_path / "x__nback_log.csv").write_text("block,n,item,digit,onset_unix_ms\n1,2,1,5,1700000001000\n")
    assert calibration.find_run_file(tmp_path) is None
    write_run_file(tmp_path / "a_calibration_run_1.csv", EPOCH)
    write_run_file(tmp_path / "b_calibration_run_2.csv", EPOCH)
    assert calibration.find_run_file(tmp_path).name == "b_calibration_run_2.csv"        # the last by name
    DisplayPhotometry("varjo", 0.01, 100.0).save(tmp_path / "photometry.json")
    assert DisplayPhotometry.find(tmp_path).name == "photometry.json"
    assert calibration.find_run_file(tmp_path / "missing") is None


def test_the_iris_field_is_for_devices_that_assume_an_iris(tmp_path):
    from cwtool import devices
    rec = devices.load(write_varjo_recording(tmp_path / "a", [128] * 4, iris_mm=12.0))
    assert "iris_diameter" not in unused_parameters(rec, Parameters())
    rec = devices.load(write_varjo_recording(tmp_path / "b", [128] * 4))               # no iris in the file
    assert "iris_diameter" in unused_parameters(rec, Parameters())


def test_the_log_is_aligned_to_the_video_in_the_window_and_in_the_export(app, tmp_path):
    """A Varjo recording whose visual log is 0.3 s behind its video: the window aligns it when the video is ready, moves the
    events and the sequence start, and the export says so; the switch undoes it."""
    from cwtool import devices
    colours = [0, 255, 0, 200, 0, 120, 255, 0, 90, 180, 0, 255]
    folder = write_varjo_recording(tmp_path / "rec", colours, seconds_per_level=5.0, fps=30, pupil_mm=3.0)
    epoch = devices.load(folder).epoch_start
    rows = ["Event,Start Time,End Time,Duration (s),Start (unix s),End (unix s)"]
    rows += [f"step,a,b,5,{epoch + 5.0 * i + 0.3:.3f},0" for i in range(len(colours))]
    (folder / "x__visual_log.csv").write_text("\n".join(rows) + "\n")
    (folder / "x_event_log.csv").write_text("Event,Start Time,End Time,Duration (s),Start (unix s),End (unix s)\n"
                                            f"Task,2026-01-01T00:00:00,2026-01-01T00:00:10,10,{epoch + 10.3:.3f},{epoch + 20.3:.3f}\n")
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.result is not None)
        assert w.log_alignment is not None and w.log_alignment.offset == pytest.approx(-0.3, abs=0.04)
        assert "log aligned to the video" in w.video_label.text()
        assert w.recording.epoch_start == pytest.approx(epoch + 0.3, abs=0.04)
        assert w._raw_recording.epoch_start == epoch and w.recording is not w._raw_recording
        assert w.recording.events and w.recording.events[0].start == pytest.approx(10.0, abs=0.04)
        # exported: the alignment is in the package's description and the events are on the video's clock
        import json
        paths = pipeline_export(w, tmp_path / "out")
        info = json.loads(next(p for p in paths if p.name.endswith("_export.json")).read_text())
        assert info["log alignment"]["n"] >= 8 and info["time"]["unix time of time zero"] == pytest.approx(epoch + 0.3, abs=0.04)
        # the switch undoes it
        w.align_check.setChecked(False)
        assert w.log_alignment is None and w.recording is w._raw_recording
        assert w.recording.events[0].start == pytest.approx(10.3, abs=0.01)
    finally:
        w.close()


def pipeline_export(w, out):
    from cwtool import pipeline
    return pipeline.export(w.result, w.recording, w.params_panel.params(), out, hrv=False)


def test_the_gaze_check_is_shown_with_the_scene_video(app, tmp_path):
    """A Varjo recording whose capture shows the gaze check's dot and whose folder holds the run file: the scene video's
    panel says how the gaze compares with the dots (the synthetic gaze stays at the centre, so it did not follow them)."""
    import shutil
    from test_gazecheck import _write
    folder = write_varjo_recording(tmp_path / "varjo", [128] * 25, seconds_per_level=1.0, fps=30, size=(320, 240))
    source = _write(tmp_path / "src")
    shutil.copy(source.scene_video, folder / "varjo_capture_test.avi")
    shutil.copy(source.folder / "calibration_run_test.csv", folder)
    w = MainWindow()
    try:
        w.open_recording(folder)
        # the gaze is confirmed before the video is analysed
        assert wait_for(app, lambda: w.gaze_window is not None)
        assert w.video is None and w.open_panel.states["analyse"] == "pending"
        w.gaze_window.accept()
        assert wait_for(app, lambda: w.video is not None and w.gaze_check is not None)
        assert "the gaze did not follow the dots" in w.video_label.text()
        assert w.recording.gaze_check["found"] == 9 and w.recording.gaze_check["offset_deg"] is None
    finally:
        w.close()


def _gaze_check_recording(tmp_path):
    import shutil
    from test_gazecheck import _write
    folder = write_varjo_recording(tmp_path / "varjo", [128] * 25, seconds_per_level=1.0, fps=30, size=(320, 240))
    source = _write(tmp_path / "src")
    shutil.copy(source.scene_video, folder / "varjo_capture_test.avi")
    shutil.copy(source.folder / "calibration_run_test.csv", folder)
    return folder


def test_the_gaze_correction_window_shows_the_offset_live_and_its_confirmation_is_kept(app, tmp_path, monkeypatch):
    from cwtool import gazecheck
    # the synthetic gaze stays at the centre, which the check would call not followed; the window's workings are tested here
    monkeypatch.setattr(gazecheck, "MIN_FOLLOW", 0.0)
    folder = _gaze_check_recording(tmp_path)
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.gaze_window is not None)
        g = w.gaze_window
        assert w.open_panel.states["gaze"] == "running" and "waiting" in w.open_panel.details["gaze"].text()
        assert g.table.rowCount() == 9 and g.from_check.isEnabled()
        median = lambda: float(np.median([e for e in g.errors() if e is not None]))
        assert median() == pytest.approx(g.check.error_before_deg, abs=0.01)     # as recorded
        g.from_check.click()                       # the gaze check's offset, redrawn live: its error left
        assert median() == pytest.approx(g.check.error_after_deg, abs=0.01)
        assert f"{g.check.error_after_deg:.1f}°" in g.median.text()
        g.go_to_place(4)                           # a place's middle, its gaze drawn
        assert len(g.gaze_at(g.t)) > 0 and "place 5" in g.time_label.text()
        offset = g.offset()
        g.accept()
        assert wait_for(app, lambda: w.result is not None and w.open_panel.running() is None, 60)
        assert gazecheck.offset_confirmed(folder)
        assert tuple(w.recording.gaze_offset or (0.0, 0.0)) == pytest.approx(offset, abs=0.01)
        # opened again: confirmed before, so the video is analysed without asking
        w.open_recording(folder)
        assert wait_for(app, lambda: w.open_panel.states.get("gaze") == "done")
        assert "confirmed before" in w.open_panel.details["gaze"].text() and w.gaze_window is None
    finally:
        w.close()


def test_without_confirming_the_gaze_the_video_is_not_analysed(app, tmp_path):
    folder = _gaze_check_recording(tmp_path)
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.gaze_window is not None)
        w.gaze_window.reject()
        app.processEvents()
        assert w.video is None and w.open_panel.states["gaze"] == "cancelled"
        assert w.open_panel.states["analyse"] == "skipped" and w.open_panel.action_button.isVisibleTo(w)
        w.open_panel.action_button.click()         # asked again from the panel
        assert wait_for(app, lambda: w.gaze_window is not None)
        w.gaze_window.reject()
    finally:
        w.close()


def test_the_session_gaze_offset_is_applied_from_the_window(app, tmp_path):
    """No gaze check: the video is analysed at once; the gaze correction opens from the side panel and applies the offset."""
    from cwtool import gazecheck
    folder = write_varjo_recording(tmp_path / "varjo", [128, 200, 60, 128], pupil_mm=3.0)
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.result is not None and w.open_panel.running() is None)
        assert w.gaze_window is None and "not asked" in w.open_panel.details["gaze"].text()
        assert w.gaze_offset_label.text() == "Gaze offset: none" and w.gaze_window_button.isEnabled()
        w.gaze_window_button.click()
        assert wait_for(app, lambda: w.gaze_window is not None)
        assert w.gaze_window.table.rowCount() == 0 and not w.gaze_window.from_check.isEnabled()
        w.gaze_window.dx.setValue(1.5)
        before = w.recording
        w.gaze_window.accept()
        assert wait_for(app, lambda: w.recording is not before and w.recording is not None and w.recording.gaze_offset)
        assert w.recording.gaze_offset == (1.5, 0.0) and gazecheck.load_offset(folder) == (1.5, 0.0)
        assert w.gaze_offset_label.text() == "Gaze offset: +1.50° right, +0.00° down (confirmed)"
    finally:
        w.close()


def test_a_run_file_next_to_a_quest_capture_places_the_sequence(app, tmp_path):
    """A Neon in a Quest: the run file lies next to the capture in the export's parent folder, not in the export, and is
    still found and placed when the recording opens (it was found only by Load sequence)."""
    from test_neon_xr import START_NS, _xr_recording
    folder, capture = _xr_recording(tmp_path)
    write_run_file(capture.parent / "calibration_run_P01_vr_x.csv", START_NS / 1e9 + 0.5)
    assert calibration.find_run_file(folder) is None
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.recording is not None)
        assert len(w.sequence.steps) == 4 and w.sequence_check.isChecked()
        assert w.plots._sequence_visible and len(w.plots._sequence_items) == 4
    finally:
        w.close()


def test_a_quest_recording_reopens_with_the_alignment_saved_with_its_analysis(app, tmp_path, monkeypatch):
    """A video on its own clock is aligned by a quick pass over its colours before it is analysed. The alignment is saved
    with the analysis, so the next opening takes both and skips the quick pass; a changed offset is aligned again."""
    from test_neon_xr import _xr_recording
    from cwtool import alignment, video
    from cwtool.gui import main_window
    folder, _ = _xr_recording(tmp_path)
    shift = alignment.LogAlignment(offset=-0.3172, uncertainty=0.01, sd=0.01, n=5, candidates=0, drift_per_min=0.0,
                                   span=10.0, source="test", moves="pupil")
    monkeypatch.setattr(MainWindow, "_alignment_work",
                        staticmethod(lambda raw, v, on: (shift, "", alignment.align(raw, shift), None, "")))
    quick_passes = []
    real_quick = main_window.quick_colours
    monkeypatch.setattr(main_window, "quick_colours", lambda *a, **k: quick_passes.append(1) or real_quick(*a, **k))
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.result is not None and w.open_panel.running() is None, 60)
        assert quick_passes == [1]
        assert video.saved_alignment(folder) == pytest.approx(dataclasses.asdict(shift))

        w.open_recording(folder)
        assert wait_for(app, lambda: w.result is not None and w.open_panel.running() is None, 60)
        assert quick_passes == [1]                                   # no second quick pass
        assert "as saved with the analysis" in w.open_panel.details["gaze"].text()
        assert "using the saved analysis" in w.open_panel.details["analyse"].text()

        # An analysis saved without its alignment (by an earlier version) is reused and given it
        meta = json.loads((folder / video.CACHE_JSON).read_text())
        del meta["alignment"]
        (folder / video.CACHE_JSON).write_text(json.dumps(meta))
        w.open_recording(folder)
        assert wait_for(app, lambda: w.result is not None and w.open_panel.running() is None, 60)
        assert quick_passes == [1, 1] and "using the saved analysis" in w.open_panel.details["analyse"].text()
        assert video.saved_alignment(folder) == pytest.approx(dataclasses.asdict(shift))
        w.open_recording(folder)
        assert wait_for(app, lambda: w.result is not None and w.open_panel.running() is None, 60)
        assert quick_passes == [1, 1]
    finally:
        w.close()


def test_parameters_saved_in_the_recordings_folder_are_loaded_when_it_opens(app, tmp_path):
    from cwtool.params import PARAMS_FILE
    folder = write_varjo_recording(tmp_path / "rec", [128, 255, 0, 128], pupil_mm=3.0)
    other = write_varjo_recording(tmp_path / "other", [128, 255, 0, 128], pupil_mm=3.0)
    Parameters(sensitivity=2.75).save(folder / PARAMS_FILE, participant_only=True, device="varjo")
    Parameters(sensitivity=1.5).save(tmp_path / "elsewhere.json", device="varjo")          # an export's: not marked
    assert Parameters.find(folder) == folder / PARAMS_FILE and Parameters.find(tmp_path) is None
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.recording is not None)
        assert w.params_panel.params().sensitivity == 2.75 and w._params_path == folder / PARAMS_FILE
        assert not w.params_dirty()
        assert wait_for(app, lambda: w.result is not None and w.open_panel.running() is None, 60)
        w.open_recording(other)
        assert wait_for(app, lambda: w.recording is not None and w.recording.folder == other)
        assert w._params_path == folder / PARAMS_FILE           # kept, but Save asks for the open recording's folder
    finally:
        w.close()
    Parameters().save(folder / PARAMS_FILE, participant_only=True, device="pupil_core")
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.recording is not None)
        assert w._params_path is None and "pupil_core" in (w._params_note or "")       # another device's: not used
    finally:
        w.close()


def test_a_display_devices_parameters_in_its_folder_keep_the_fitted_black_and_gamma(app, tmp_path):
    """Gamma and the black level can be fitted on the recording: saved in its folder they go with the parameters and are
    used when it opens, rather than a photometry file (the folder's, or the last one used with the device)."""
    import json
    from cwtool.params import PARAMS_FILE
    folder = write_varjo_recording(tmp_path / "rec", [128, 255, 0, 128], pupil_mm=3.0)
    DisplayPhotometry("varjo", 0.05, 140.0, 2.2, "measured").save(folder / "display_photometry.json")
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.recording is not None)
        assert w.params_panel.params().gamma == 2.2
        assert wait_for(app, lambda: w.result is not None and w.open_panel.running() is None, 60)
        p = w.params_panel.params()
        p.gamma, p.l_min, p.sensitivity = 2.63, 0.31, 1.7                  # as a fit with gamma and black would leave them
        w.params_panel.set_params(p)
        w._params_path = folder / PARAMS_FILE
        w.save_params()
        saved = json.loads((folder / PARAMS_FILE).read_text())
        assert (saved["gamma"], saved["l_min"], saved["l_max"]) == (2.63, 0.31, 140.0)
    finally:
        w.close()
    w = MainWindow()
    try:
        w.open_recording(folder)
        assert wait_for(app, lambda: w.recording is not None)
        p = w.params_panel.params()
        assert (p.gamma, p.l_min, p.l_max, p.sensitivity) == (2.63, 0.31, 140.0, 1.7)
        assert not w.params_dirty()
    finally:
        w.close()
