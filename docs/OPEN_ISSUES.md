# Open issues

Inconsistencies and suspected errors found while porting the Varjo build (`legacy-varjo`, legacy
`pupil_code/`) to the 2.0 `cwtool` package, and between the code and the Varjo manuscript
("Toward Reliable Pupillometry in Extended Reality Environments", second draft, in preparation and not yet published).
Unless stated otherwise, "the paper" below means this manuscript.

The legacy code has since been removed from `master_v2.0`; file references such as `lum_analysis.py` or `data_tools.py`
point to `legacy-varjo`.

Each issue says where it is, why it matters, what 2.0 currently does and what is proposed.
**Status** is one of: *open* (needs a decision), *kept* (2.0 reproduces the legacy behaviour until decided),
*fixed in 2.0*, *needs data* (needs a sample recording to settle).

Several of these interact. Issues 1, 2, 4, 9 and 12 in particular all change the absolute scale of the
expected or measured pupil, and the calibrated values in Table 2a (Lmax 1500–6500 cd/m²) may be absorbing
them rather than describing the headset or the participant.

Issues about the paper text only (10, 24, 25, 28, 31) were removed in September 2026, to be taken up when the paper
is revised; they remain in the git history of this file.

---

## A. Pupil model and signal

### 1. Measured pupil is multiplied by 2
- **Where:** `lum_analysis.py` (`x * (1 + pupilCoeff)`, default `pupilCoeff = 1`); 2.0 `Parameters.pupil_scale = 2.0`.
- **Problem:** the code comment says Varjo outputs a radius, but the paper says the XR-4 reports pupil
  diameter in mm. Both cannot be true. If Varjo reports a diameter, every measured pupil is doubled.
- **Related:** the Varjo validity filter keeps values between 1 and 9 mm *before* scaling, which only makes
  sense if the value is already a diameter.
- **Proposal:** check against Varjo's documentation and a sample (typical adult diameters are 2–8 mm).
  If it is a diameter, set the default to 1.0 and keep the scale as a per-participant calibration term
  (the paper already discusses glasses biasing the mm conversion).
- **Context (G. Pignoni):** Varjo confirmed by email that its output is the radius. The scaling from eye-camera
  pixels to mm also seems inconsistent between sessions, so a correction is sometimes needed; this is one reason
  for recording calibration data.
- **2.0:** each device profile declares its pupil unit and default scale (Varjo mm ×2; Pupil Core 3D mm ×1;
  pixel data has no default and is scaled by the 2021 ratio method). Participants get a `pupil_correction`
  multiplier (fitted from the calibration sequence in the next step). The 1–9 mm validity range is applied after
  scaling, and a warning is shown when the median diameter is outside 2–8 mm.
- **Varjo sample:** `left_iris_diameter_in_mm` is exactly 6.04 mm in every sample, half of a typical 11–12 mm iris,
  which supports the radius explanation. Being a constant, it cannot serve as an independent per-session scale check.
  Eye tracking runs at 200 Hz (the device profile now says so).
- **A later Varjo Base (30 September 2026 sample):** the iris column reads 12.22 mm (left) and 12.46 mm (right), twice
  the old constant, and the pupil–iris ratio (0.25) is the ratio of the columns in the new units: the file now holds
  diameters (median pupil 3.1 mm, 5–95 % 2.3–5.8). The light fit had already suggested it: its first pupil scale
  correction was 0.52, almost exactly ½. The reader now sets the scale per recording from the median iris (above 9 mm:
  scale 1; below or unreadable: scale 2), so old exports keep working. On that sample the fitted correction was
  0.54–0.72 rather than near 1, but that is not a size mismatch: on the step levels, fixing the scale at 1 fits as
  well as leaving it free (RMS 0.656 against 0.648 mm, photopic weights, black point fitted), and the free fit
  lands near 0.45 in a flat valley. The scale is not determined by one sequence (issues 36 and 42), so a fitted
  correction away from 1 says little; the diameters themselves (median 3.1 mm) are plausible.
- **Decision (September 2026):** the scale is removed from both automatic fits; `pupil_correction` stays a value set by
  hand (default 1). Physiology bounds it on that sample: the longest dark step reaches 6.4 mm and is still rising
  (asymptote 6.4–6.7 mm, recording maximum 7.7 mm), which caps the scale near 1.2, and the 2.2 mm of the white steps
  puts a floor near 0.9.
- **Status:** fixed in 2.0.

### 2. Measured pupil is shifted to match the expected mean
- **Where:** `lum_analysis.py` (`coeff = meanLux - meanRec`); 2.0 `Parameters.align_mean = True`.
- **Problem:** the mean of ΔPD is forced to about zero in every recording. This hides any constant offset,
  so absolute ΔPD levels cannot be compared between recordings, and a mis-set Lmin/Lmax or pupil scale is
  partly masked. The paper does not describe this step; its calibration procedure ("centre the expected and
  measured curves") may in practice be this automatic shift.
- **Proposal:** decide whether it is part of the method. If yes, document it in the paper and consider
  fitting the offset on the calibration sequence (per participant) instead of on each recording.
  If no, default to off.
- **Context (G. Pignoni):** no better matching method was found so far; previous publications compared recordings
  in units of ± one standard deviation of ΔPD.
- **2.0:** `alignment` chooses how the offset is found: "recording" (median over the whole recording, the 1.x
  behaviour but with the median), "baseline" (median over named events, e.g. rest periods), "fixed" (an offset
  fitted on the participant's calibration sequence and reused for their other recordings, which keeps ΔPD's
  absolute level) or "none". ΔPD is exported both in mm and in SD units.
- **Status:** fixed in 2.0.

### 3. The 0.5 s delay is applied even when dynamics are off
- **Where:** `lum_analysis.py` (delay loop sits outside `if pupilDynamics`); 2.0 `Parameters.delay = 0.5`, always applied.
- **Problem:** the paper presents the delay as the first stage of the optional dynamic correction, and gives
  200–500 ms as the physiological range. The code always delays by 500 ms.
- **Proposal:** decide whether the delay is part of the optional correction. Either way, expose it as a
  parameter (2.0 already does) and consider 0.3 s as a default within the literature range.
- **Context (G. Pignoni):** 0.5 s is a good approximation of the eye's response delay; the optional dynamics
  are known to be imperfect.
- **2.0:** the delay stays a separate parameter (default 0.5 s, always applied). The calibration fit
  (`cwtool.fit`, "Fit latency, scale and offset" in the GUI) estimates each participant's latency, dilation and
  constriction time constants, pupil scale correction and offset from the 20 steps of the sequence, given the
  operator's photometric calibration. Latency and constriction speed trade off, so they are fitted jointly.
- **Checked (September 2026):** on the seven Varjo calibration recordings the latency measured from constriction
  onsets is 0.30–0.36 s with a one-stage constriction and 0.20–0.33 s with two (issues 38, 41, 43), within the
  200–500 ms the paper cites; the fitted latency replaces the 0.5 s default per participant.
- **Status:** fixed in 2.0.

### 4. Field size used as a diameter instead of an area
- **Where:** `colour_tools.effectiveCornealFluxDensity` (`L * a * M(e)`), `fieldAngle = 160`; 2.0 `Parameters.field`.
- **Problem:** Watson & Yellott define the corneal flux density as F = L · a · M(e) with *a* the field
  **area in deg²**. The code passes 160 and the UI calls it "field angle". A 160° diameter field is
  about 20 000 deg² (π · 80²), so F is underestimated by roughly 125×. The same predicted pupil then
  needs about 125× more luminance, which may be why calibrated Lmax values sit at 1500–6500 cd/m².
  (For fields this large the formula is also outside the range it was fitted on.)
- **Proposal:** decide whether to treat the parameter as an area (and convert from the headset's FOV),
  or keep it as an empirical "field" constant and say so in the paper. Changing it will change every
  calibrated Lmax.
- **Note:** the 2021 paper (eq. 1) also describes *a* as "field diameter (degrees of view)".
- **Key point:** the formula uses luminance and field only through their product, so the two cannot be
  separated by calibration; any error in the field is absorbed into Lmax.
- **2.0:** the field is the device's visible field area in deg² (from its field of view, e.g. XR-4
  120° × 105° ≈ 9 900 deg²), and Lmin/Lmax are real luminances. Version 1 parameter files are converted exactly
  (Lmin/Lmax × 160 / area). The pilot Lmax values 1500–6500 cd/m² become about 24–105 cd/m²; the default
  Lmax is 70 cd/m² (mean pilot value, converted). A luminance-meter reading of a full-white frame on the XR-4
  would validate the approach.
- **Status:** fixed in 2.0 (needs validation with a luminance meter).

### 5. CW RMS is an RMS about the mean
- **Where:** `lum_analysis.py` (`rms` computed around `meanDistance`); 2.0 `Result.cw_rms`.
- **Problem:** the paper defines CW rms as the root-mean-square of ΔPD. The code computes it about the mean
  (a standard deviation). The two are the same only because of the mean alignment in issue 2.
- **Proposal:** define it once. If mean alignment is turned off, plain RMS of ΔPD is the more natural
  calibration error.
- **2.0:** two figures are reported: residual RMS (√mean ΔPD², the calibration error) and ΔPD SD (the unit
  for normalised ΔPD).
- **Status:** fixed in 2.0.

### 6. Pupil sampling rate is hardcoded to 100 Hz
- **Where:** `lum_analysis.py` (`sampleFreq = 100`); 2.0 `varjo.SAMPLE_RATE = 100`.
- **Problem:** filters, the delay and the ΔPD window are all defined in samples at 100 Hz. The XR-4 can
  also track at 200 Hz, and dropped samples (blinks, invalid rows) make the real rate irregular.
- **Proposal:** estimate the rate from the timestamps, and resample to a uniform grid before filtering.
- **2.0:** the measured rate is estimated from the timestamps; pupil data is resampled onto a uniform grid
  (`analysis_rate`, default 100 Hz), gaps up to `max_gap` (0.5 s) are interpolated and longer ones are left out
  of ΔPD and the RMS. Filters and windows are defined in seconds.
- **Status:** fixed in 2.0.

### 7. Attack/release filter started from 0
- **Where:** `lum_analysis.py` (`y = np.zeros_like(...)`, loop from n = 1).
- **Problem:** the filtered expected pupil starts at 0 and rises with the slow 6 s attack, producing a large
  artefact in the first seconds of every recording when dynamics are on.
- **Status:** fixed in 2.0 (filter starts at the first input value).

### 8. ΔPD windows shifted back by one window
- **Where:** `data_tools.drawDistance` (`sStart = sample * len - len`).
- **Problem:** the first two windows are identical and every window is labelled with a time one window
  (0.2 s) early.
- **Status:** fixed in 2.0 (consecutive, non-overlapping windows).

---

## B. Luminance from the video

### 9. Paper's RGB → cd/m² equation: the Lmin term is divided by the mean gain
- **Where:** paper, "Absolute luminance with per-channel panel gains"; 2.0 `luminance.absolute_luminance` (implemented as written).
- **Problem:** L_px = (L_R + L_G + L_B) / c̄ with L_C = (Lmax · c_C · C_lin + Lmin · (1 − C_lin)) · w_C.
  Dividing by c̄ also scales the black-point term, so with equal gains ≠ 1 black maps to Lmin / c̄, not Lmin.
  The paper's claim that uniform gains reduce to the plain linear mapping only holds for gains of 1.
- **Proposal:** apply the normalisation to the Lmax term only:
  L_px = Σ_C w_C · (Lmax · (c_C / c̄) · C_lin + Lmin · (1 − C_lin)).
- **Also in the code:** in the calibration fit the gains are free, so their overall scale moved the black level
  during the fit, and normalising the reported weights to a mean of 1 afterwards changed it again: the parameters
  applied were not quite those fitted.
- **2.0 (September 2026):** the proposal: gains scale the white-point term only, black is always Lmin, and scaling all
  gains changes nothing (documented in the luminance page as a change from the paper). On the synthetic participant
  the weights and scale are now recovered within 2 % and 1 % (the scale was 10 % high); the sensitivity comes out
  4.0 for a true 3, inside its interval, because dark steps read small (issue 40). On a–g (light fit, then latency,
  scale and offset with two stages and the transient), before → after:

  | | sensitivity | step-level RMS | ΔPD RMS in sequence |
  |---|---|---|---|
  | a | 50.9 → 58.4 | 0.126 → 0.112 mm | 0.132 → 0.127 mm |
  | b | 0.017 → 0.019 | 0.678 → 0.681 mm | 0.529 → 0.534 mm |
  | c | 1.57 → 1.63 | 0.175 → 0.172 mm | 0.199 → 0.199 mm |
  | d | 0.103 → 0.113 | 0.215 → 0.217 mm | 0.345 → 0.346 mm |
  | e | 10.1 → 14.7 | 0.290 → 0.256 mm | 0.264 → 0.244 mm |
  | f | 48.3 → 44.9 | 0.252 → 0.253 mm | 0.148 → 0.151 mm |
  | g | 0.050 → 0.018 | 0.307 → 0.251 mm | 0.240 → 0.220 mm |

- **Status:** fixed in 2.0; the paper's equation should be updated when the pipeline is described.

### 11. Which code produced the pilot results?
- **Where:** legacy `colour_tools.manualRGBtoLuminanceClac`, used by `readCdm2Varjo`.
- **Problem:** the legacy function is not the paper's equation. It adds `rCoeff − gCoeff/2 − bCoeff/2`
  (and so on) to the sRGB weights and then maps the result linearly between Lmin and Lmax. With the Table 2a
  gains (e.g. b_C = 20) that gives negative or extreme weights, so Table 2 was probably not computed with the
  code on `legacy-varjo`. 2.0 implements the paper's equation, with the black-point correction of issue 9.
- **Answer (G. Pignoni, September 2026):** the table came from one of several colour-weighting approaches tried on the
  Varjo branch, and that version may be lost. The paper is a draft that will be reworked to describe 2.0, so its
  pilot numbers do not need to be reproduced.
- **Status:** closed (not pursued).

### 12. Gamma 2.2 inside the piecewise sRGB curve
- **Where:** paper eq. for C_lin; legacy `relativeLuminanceClac` / `manualRGBtoLuminanceClac`; 2.0 `luminance.srgb_to_linear`.
- **Problem:** the piecewise sRGB decoding (linear below 0.04045, ((C' + 0.055) / 1.055)^γ above) is defined
  with γ = 2.4. With γ = 2.2 the two pieces do not meet: at C' = 0.04045 the linear part gives 0.00313 and the
  power part 0.00506. "2.2" is the exponent of the *pure power* approximation of sRGB (C_lin = C'^2.2).
  The legacy code also mixes 2.2 (Varjo luminance) and 2.4 (video averages).
- **Proposal:** either piecewise with 2.4 (exact sRGB) or pure power with an adjustable γ (default 2.2).
- **2.0:** switched to the pure power curve C_lin = (C'/255)^γ with γ adjustable (default 2.2). It is continuous
  for any γ and within 1 % of full scale of exact sRGB at 2.2. Compared with the previous hybrid, mid-tones decode
  about 12 % darker (code 128: 0.218 instead of 0.248), so calibrations made before this change should be
  re-checked on the sequence; this cannot be converted exactly.
- **Status:** fixed in 2.0.

### 13. Averaging gamma-encoded pixel values
- **Where:** legacy `magicwand.mean` / `meanSmall`; 2.0 `video.analyse_frame`.
- **Problem:** the mean of each area is taken on 8-bit gamma-encoded values and linearised afterwards.
  Because the decoding curve is convex, this underestimates the luminance of textured areas
  (e.g. half black, half white averages to code 128 → ~0.22 instead of 0.5 linear).
- **Proposal:** linearise per pixel, then average. This makes the video cache depend on γ, or requires caching
  linear means for a fixed decoding curve (which issue 12 would settle).
- **2.0:** pixels are linearised before averaging. Each area's per-channel histogram gives the mean of
  (C/255)^γ for a grid of γ values (1.4–3.0 in steps of 0.2), which are cached; other γ values are
  interpolated (error below 0.001 of full scale), so γ remains a live parameter without re-reading the video.
  Textured scenes now read brighter than before (a half-black, half-white area gives 0.5 instead of about 0.22).
  Older video caches are re-analysed automatically. γ is limited to 1.4–3.0.
- **Status:** fixed in 2.0.

### 14. Fixation and background weighting done on raw RGB
- **Where:** legacy `vid_analysis.subFrameAsinc` (0.65 weighting applied to encoded RGB means).
- **Problem:** the paper weights relative luminances (rL = w_fix · rL_fix + w_bg · rL_bg).
- **Status:** fixed in 2.0 (weighting on linear values, as in the paper). Results differ slightly from legacy.

### 15. Background includes the fixation area
- **Where:** legacy `magicwand` (background mask is the whole scene circle); 2.0 `VideoSettings.background_excludes_fixation = False`.
- **Problem:** the paper describes rL_bg as "the remainder of the frame". The code includes the fixation circle.
  The effect is small (the fixation circle is ~1.5 % of the scene circle) but the text and code disagree.
- **Proposal:** pick one; 2.0 supports both.
- **Reference:** Eckert et al. (2022) also define the background as "the whole screen except the fixation area".
- **2.0:** the background now excludes the gaze circle by default, matching both papers; including it remains an option.
- **Status:** fixed in 2.0.

### 16. Legacy video CSV has R and G columns swapped
- **Where:** `magicwand.mean` returns B, G, R (OpenCV order) but `subFrameAsinc` unpacks it as B, R, G;
  `readCdm2Varjo` then reads R from the "G_pixval" column and G from "R_pixval".
- **Problem:** the two swaps cancel, so luminance is correct, but `outputFromVideo.csv` is mislabelled for
  anyone reading it directly.
- **Status:** fixed in 2.0 (new cache format, RGB order).
- **Checked again (September 2026) for a green/blue swap:** none in either version. In 1.x only red and green are
  swapped, twice, which cancels; blue is never moved, and the whole-frame average weights the channels equally. In
  2.0 both decoders (PyAV, OpenCV) return pure red, green and blue H.264 frames as R, G, B
  (`tests/test_video.py::test_channels_are_in_rgb_order`); the preview converts OpenCV's BGR to RGB; the cache,
  channel gains, photopic weights and calibration sequence all use R, G, B. The April 2026 Varjo capture shows green
  at 170 s and blue at 230 s, where the built-in order (greys, red, green, blue) puts them given the located start
  and 10 s steps. The calibration scene plays the colours in R, G, B order (confirmed by the author), so the
  capture, the sequence and the analysis agree.

### 17. Fixation circle size is not defined in visual angle
- **Where:** legacy `magicwand` (radius = scene radius / 8); 2.0 `VideoSettings.fixation_ratio`.
- **Problem:** the fixation area is a fraction of the frame, so it covers a different visual angle on each
  device (Varjo, Pupil Core, Neon scene cameras have different FOVs), and the paper does not give its size.
- **Proposal:** define it in degrees per device and report the value in the paper.
- **Reference:** Eckert et al. (2022, sec. 2.6) used a fixation radius of display width / 5 (385 px, 14.8 % of the
  diagonal), 16.35° of their 110.48° diagonal field of view, with weights 26:74 (sec. 3.2.1).
  The 2.0 default is about 5° radius, roughly a tenth of their area, so the 65:35 and 26:74 weights are not directly
  comparable; the paper should report the radius next to the weights.
- **2.0:** the gaze circle is set as a radius in degrees (`fixation_radius_deg`, default 5.25° until October 2026, now
  16.35° as in Eckert et al.; 5.25° equalled the previous
  Varjo default), converted to pixels with each device's vertical field of view, assuming a linear lens mapping.
- **Status:** fixed in 2.0 (the lens mapping is approximate).

---

## C. Data ingestion

### 18. Varjo CSV columns read by position
- **Where:** legacy `readPupilVarjo` / `readGazeVarjo` / `processPupilVarjo`; 2.0 `devices/varjo.py`.
- **Problem:** columns 1, 2, 6, 24–26, 34–36, 39, 43 are hardcoded. A Varjo Base update that adds or reorders
  columns would silently read the wrong data.
- **Proposal:** read by header name once a sample export is available.
- **2.0:** columns are found by header name (checked against a Varjo Base export from April 2026, which matches the
  old positions), with the old positions as a fallback. Varjo Base on Windows writes missing values as `-nan(ind)`,
  which the reader now treats as missing (the first run on real data failed on it).
- **Status:** fixed in 2.0.

### 19. Only the left pupil was range-checked
- **Where:** `processPupilVarjo` (checks column 39 only).
- **Problem:** invalid right-eye values passed through and were averaged into "both".
- **Status:** fixed in 2.0 (each eye filtered independently).

### 20. Gaze from the left eye only
- **Where:** `vid_analysis.magicAnalysis` (`eye = "left"`); 2.0 `varjo.load(gaze_eye="left")`.
- **Problem:** the fixation area follows the left eye's projected gaze while the pupil defaults to the average
  of both eyes. Varjo also exports a combined gaze.
- **Proposal:** use the combined gaze by default; check the vertical flip and the mapping onto the
  3840 × 3744 frame (paper: "only monocular view shown" in Fig. 2) against a sample.
- **Checked on the Varjo sample:** the capture shows the left eye's view. The left eye's projection and the combined
  gaze projected to the left view coincide; the right eye's projection is offset (it is in the right view).
  2.0 now uses the combined gaze (both eyes) by default; "left" and "right" remain options.
- **Status:** fixed in 2.0.

### 21. Video frame index assumes constant frame rate
- **Where:** `readGazeVarjo` (`frame_n = int(t / (1 / fps))`); 2.0 `video.analyse_video`.
- **Problem:** if the capture is variable frame rate or starts at an offset, gaze samples drift away from the
  frames they belong to.
- **Proposal:** use the container's frame timestamps (`CAP_PROP_POS_MSEC`) and check on a sample.
- **Confirmed on the Pupil Core sample:** the scene camera's real capture times (`world_timestamps.npy`) have a
  0.23 s gap at the start and jitter, while the MP4's own timestamps are perfectly regular. A fixed 30 fps mapping
  assigned every gaze sample to the wrong frame, by up to 24 frames (0.8 s).
- **2.0:** readers can supply recorded frame timestamps; gaze samples are then matched to the nearest frame, which
  agrees with Pupil Player's `world_index` for 100 % of the sample's gaze samples. Varjo still uses the frame rate.
- **Varjo sample:** H.264 at a steady 30 fps (all frame intervals 33.33 ms), and gaze timestamps are relative to the
  first video frame, so frame-rate timing is correct for Varjo.
- **Status:** fixed in 2.0.

### 22. Event log times depend on the computer's time zone
- **Where:** `data_tools.readEvents` (dateutil parse of a naive timestamp); 2.0 `varjo.read_event_log`.
- **Problem:** a timestamp without a zone is interpreted in the local time zone of the machine running the
  analysis, so events shift by hours when analysed elsewhere. Events are also assumed to be back-to-back
  (only the first start time is read; the rest are accumulated durations).
- **Proposal:** store event times with a zone or as unix time, and read each event's own start.
- **2.0:** `tools/event_logger.py` writes times with the UTC offset and as Unix time, which the reader prefers. Each
  event starts at its own start time, so gaps between events are kept; a row without a readable start follows the
  previous event. Logs without a zone (old logger) are read in the zone of the computer that recorded when the device
  reveals it: Varjo Base names the gaze file with local time and stores UTC inside, which gives UTC+2 on the seven
  calibration recordings (CEST, April 2026). Pupil Core and Neon logs without a zone are still read in the analysing
  computer's zone.
- **Status:** fixed in 2.0 (Varjo); Pupil devices to check on a sample recording.

### 23. Lux sensor conversion constants are undocumented
- **Where:** `data_tools.readLux` (`1.706061 * x + 0.66935`, then `/ 2.2`, time × 0.001, one file per local hour).
- **Problem:** needed for Pupil Core and Neon. The origin of the constants (sensor calibration? lux → cd/m²?)
  is not documented, and hour-named files depend on the logger's local time.
- **Proposal:** document or re-derive while porting the Pupil readers (the legacy reader is on `legacy-varjo`;
  the logger that writes these files is now `tools/lux_logger.py`).
- **2.0:** ported from the 1.x Pupil Core build (`legacy-pupilCore`): average luminance = (1.706061 · lux + 0.66935) / 2.2 sr, with the three constants
  editable as "lux sensor" parameters. For a uniform field seen by a sensor with half-angle θ, E = π·L·sin²θ
  (L ≈ E / 0.79 for the 60° sensor field of view in the 2021 paper), which differs from dividing by 2.2; the origin
  of the calibration line should still be documented.
- **From the TSL2591 datasheet and the housing (September 2026):**
  - the chip's angular response (datasheet Fig. 12) is close to a cosine: over a hemisphere it integrates to 3.10,
    against π for an ideal cosine, so the bare chip is effectively an illuminance sensor and the geometry can be
    computed rather than measured;
  - the housing (`Lux Sensor/Mount Hardware/Adafruit Pupil lumiance sensor kit.stl`) has a 19 × 16.5 mm pocket for
    the Adafruit board, a 6.5 mm aperture above it, and a funnel widening to about 10.6 mm across at 7 mm from its
    base. The board sits at the bottom of the funnel (G. Pignoni), so the photodiode (0.295 mm below the top of the
    0.65 mm package, datasheet Fig. 18) is level with the funnel's base, 3.7 mm below its rim, which limits the field
    to a half-angle of 55°. For a uniform field the datasheet response integrated over that field gives E / L =
    2.12–2.15 (depending on where the chip sits under the funnel): **the 1.x constant 2.2 is right to 2–4 %**, about
    0.01 mm of modelled pupil. It is not a solid angle, as 1.x called it (the cone's solid angle is 2.70 sr), but the
    cosine-weighted field; the lux sensor page now derives it;
  - the datasheet gives responsivity only as irradiance (264 counts per µW/cm² for a 4000 K white LED, 1120–1510
    counts between units, about ±15 %); lux comes from an empirical formula (Adafruit's library in the logger);
  - effect on the model: in Watson & Yellott a luminance error of ×1.3 moves the pupil by 0.08, 0.04 and 0.02 mm at
    10, 100 and 1000 cd/m² (×2: 0.21, 0.10, 0.04 mm), so the chip's absolute spread matters little and the geometry
    more.
- **Origin of the linear calibration** (G. Pignoni's 2019 master thesis, NTNU, section 4.2, Table 2 and Figure 13): a
  projected screen in a dark room, measured by a Konica Minolta CS-2000 spectroradiometer on a 2° spot at its centre
  and by the head-mounted sensor (lux / 2.2, a field of more than 60° including the darker surround). The thesis notes
  the two diverge because of their fields of view but are linearly related, "so this measure can be used as a simple
  calibration". Regressing the spectroradiometer on the sensor gives slope 1.709 and intercept 0.54 cd/m² (r = 0.9998,
  on the rounded table), matching 1.706061 (the intercept presumably from the unrounded data). The line is thus not a
  sensor calibration but a correction of the field-of-view mismatch in that scene: it maps the sensor's field average
  onto the luminance of the scene's bright centre. It does not carry over to other scenes (in a uniform field the
  factor would be about 1), and with the video it corrects twice, since the 2021 method already turns the field
  average into the luminance at the gaze with the camera's gaze/frame ratio.
- **Proposal:** average luminance = lux / 2.2 (gain 1, offset 0), with 2.2 derived from the housing and the chip's
  lux taken as reported (±15 % between units); optionally confirm the housing's field by turning the sensor in front of
  a distant lamp in 10° steps. For Pupil devices this lowers luminance by about 1.7 relative to 1.x, about 0.1 mm of
  modelled pupil at indoor levels.
- **2.0 (September 2026):** defaults gain 1 and offset 0 (the chip's lux), with 2.2 kept and derived; the parameters
  stay editable, and parameter files that store the 1.x values keep them. To check on the Pupil sample recording.
- **Status:** fixed in 2.0 (to be checked on a Pupil recording).

---

### 26. Saved legacy settings differ from the code defaults
- **Where:** the committed `settings.pkl` (last used settings of the legacy app) vs the defaults in `analysisTool.py`.
- **Values:** scene circle `maskSize` 0.8 (default 0.5), `pupilFiltering` 60 (default 1), `pupilDynamics` on
  (default off), `cameraLum_min` 0 / `cameraLum_max` 180 (defaults 0.02 / 200), age 33.
- **Why it matters:** results depend on which set was used, and the paper should report the values.
  `pupilFiltering` 60 means a ΔPD Savitzky-Golay window of 121 windows of 0.2 s, i.e. about 24 s of smoothing,
  which limits the time resolution of ΔPD far more than the paper suggests.
- **2.0:** scene circle default changed to 0.8 (the old 0.5 covered only half of the visible Varjo disc, which the
  video preview makes obvious). The other defaults are unchanged; `cw_smoothing` is the equivalent of `pupilFiltering`.
- **2.0 (September 2026):** dynamics are on by default, with two constriction stages (the combination that behaved
  best on the calibration recordings, issue 43); the calibration fit sets the time constants per participant.
  Parameter files written before the constriction stages existed load with one stage, as they were fitted.
  `cw_smoothing` keeps its default of 1 (no extra smoothing of ΔPD beyond its 0.2 s windows).
- **Status:** fixed in 2.0.

### 27. Pupil size depends on gaze angle
- **Where:** all devices; not corrected anywhere.
- **Problem:** camera-based eye trackers under-measure the pupil when the eye looks away from the camera
  (pupil foreshortening; Hayes & Petrov 2016, Petersch & Dierkes 2021, cited by Eckert et al. 2022). With fixed eye
  cameras this adds a gaze-dependent error to the measured PD, which could be mistaken for workload in tasks with
  systematic gaze shifts.
- **Checked on the seven Varjo calibration recordings (September 2026):** during the settled part of each step
  (uniform full field, so the light does not depend on gaze), the pupil relative to the step's median against gaze
  direction. Gaze direction explains 1–10 % of the pupil's variance, and the effect over the gaze range used is
  0.07–0.23 mm per eye. But gaze hardly moves on a uniform field: its 5–95 % range spans only 5–14° per participant,
  where a cosine foreshortening predicts about 0.1 mm, consistent with what is seen. These data therefore cannot
  show the effect at the larger angles of real tasks (a cosine law gives about 3 % at 15°, 13 % at 30°, i.e. up to
  0.8 mm on a 6 mm pupil).
- **Observation:** in all seven recordings the combined gaze sits 3–20° to the right of the left-view image centre
  (median about 13°) while participants face a uniform field, where straight ahead would be expected near the
  centre. Each eye's view in a headset is off-centre (more temporal than nasal field), so straight ahead may well map
  right of centre in the left view; this should be confirmed with a fixation target, since it also decides where the
  gaze circle falls in the video analysis.
- **Proposal:** a short recording with fixation targets at known angles (e.g. 0, ±10, ±20, ±30° horizontally and
  vertically) on a uniform background would measure the foreshortening per device and check where straight ahead
  falls in the video; a per-device correction as a function of gaze angle could then be added.
- **Status:** needs data.

### 29. Master combines the lux sensor and camera differently from the 2021 paper
- **Where:** `legacy-pupilCore` `lum_analysis.py` (`useCamera`): Lmin = lux / (10 · frame + 1), Lmax = 11 · Lmin, and the
  result is halved.
- **Problem:** the published method (Pignoni et al. 2021, eq. 5-8) is Lmax = avgL / avgRL, Lmin = 0,
  L = Lmax · aoiRL. The two give different absolute luminances.
- **2.0:** implements the paper's equations with the gaze-weighted relative luminance: L = avgL · rL_w / rL_frame.
  Master's heuristic is not reproduced; add it as an option if results must match 1.x.
- **What the heuristic does** (E the sensor's average luminance, A the whole frame's and S the gaze area's relative
  luminance, 0–1): it works out to L = E/2 · (10·S + 1) / (10·A + 1), against the paper's L = E · S / A.
  1. It caps the contrast: the gaze area is at most 11 times brighter than the average, even in a nearly black frame,
     where S / A amplifies a small, noisy A (2.0 only guards A ≥ 0.0001, i.e. up to 10 000:1).
  2. It floors dark areas at about E/22: with automatic exposure a black pixel means "below the captured range", not
     no light, and lens flare adds light.
  3. It halves everything, apparently an empirical correction; without a calibration sequence on Pupil devices
     nothing absorbs it, so it changes absolute luminance by a factor 2.
- **Proposal:** keep the paper's method, add a bound on the gaze/frame ratio (e.g. 1:10 to 10:1, adjustable), and
  leave out the halving; set the bound on a Pupil recording with a lux log.
- **2.0 (October 2026):** the bound is in: `lux_ratio_limit` ("Max video ratio", default 10) keeps the ratio between
  1/10 and 10, with a note when more than 5 % of the video samples reach it. The floor and the halving are not
  reproduced. The value 10 is a starting point, to be set on a Pupil recording with a lux log.
- **Status:** open; waiting for a Pupil sample recording (G. Pignoni, expected early October 2026).

### 30. Master pooled both eyes and used pixel diameters for Pupil Core
- **Where:** `legacy-pupilCore` `processPupil` (column 6 = 2D diameter in px, eye0 and eye1 rows in one series).
- **2.0:** eyes are kept separate (eye0 = right, eye1 = left) and combined per sample; the 3D model's diameter in mm
  is used when available, pixels (scaled by the 2021 ratio method) otherwise.
- **Status:** changed in 2.0 (results differ from 1.x).

### 32. The Neon reader is written from the documentation only
- **Where:** `cwtool/devices/neon.py`, from the Pupil Labs data format page and `pl-neon-recording` (September 2026).
- **To check on a real recording:** the column names of the Pupil Cloud export (older exports had a single
  `pupil diameter [mm]` column, which is read for both eyes); recordings with several sections (only the longest
  is analysed); the native `eye_state` record layout when there is no `.dtype` file (left diameter at field 0,
  right at field 7); multipart scene videos (only the longest part is analysed); the 0.1 s padding around
  Cloud blinks.
- **Checked on a real native recording (27 October 2026; Pupil Labs' Neon Player sample, format 2.5, app 2.9.26,
  508 s, 100 732 eye samples at 200 Hz):** detection and loading work; `eye_state` has 20 fields (read through
  `eye_state.dtype`, so the `[0, 7]` fallback was not exercised); `worn_200hz.raw` stores 255 for worn (the `< 0.5`
  test copes); medians 3.0 mm (left) and 3.1 mm (right). **Found:** the native format does have blinks
  (`blinks ps1.raw`, 209 of median 0.27 s); they were ignored and the docs said otherwise. Now read, with the same
  0.1 s padding as the Cloud blinks. The sample has no protocol events (only `recording.begin/end`), so marker
  handling is still tested on synthetic data only, and the pupil values were not compared with `pl-neon-recording`.
- **Whole pipeline on the same recording (13 November 2026):** the scene video (1600×1200, 15 141 frames at 30 Hz,
  timestamps from `Neon Scene Camera v1 ps1.time`) is analysed and the gaze, drawn on frames at six times, lands on what
  the wearer looks at (handlebar, car, road, bicycle rack), so the scaling by the video size and the time zero at the
  first frame are right. Field of view from `calibration.bin`: 84° × 68° (pinhole, issue 33). The sample has no lux
  log, so the luminance came from the scene camera alone, relative and with automatic exposure: the expected pupil is
  almost flat, and when the cyclist rides into a covered bicycle park at about 480 s the pupil dilates by 2 mm while
  the expected one moves by 0.3 mm (ΔPD RMS 0.41 mm, light left in ΔPD R² 0.63). That is the camera-only route
  behaving as documented, not a reader fault: a Neon with the scene camera needs the lux sensor (or a fixed exposure)
  like the other glasses.
- **First real Cloud export (14 November 2026; Neon in a Quest 3 frame, data format 2.6, app 2.9.48, 30 s, exported
  without the scene video):** it loads: pupils from `3d_eye_states.csv` (median 4.3 mm both eyes; that file and
  `gaze.csv` now carry more columns, eyelid aperture and per-eye gaze, which are ignored), 200 Hz, blinks from
  `blinks.csv`. **Found:** the folder also held a video recorded by the Quest (1920×1080, 18.8 s, variable frame rate),
  and `_cloud_video` took it as the scene video because it is the only `.mp4`: its 565 frames were given the 606
  timestamps of the Neon's scene camera (20 Hz), and the field of view was computed from the Neon's camera matrix with
  the Quest video's size (95° × 63°). Nothing warned. A foreign video must not be taken as the scene video: match the
  Cloud name (`<section id start>_<start>-<end>.mp4`) or the frame count of `world_timestamps.csv` (open issue 61).
  **Fixed (17 November):** a single video is taken only by the export's name or a matching frame count, and Quest
  captures are never taken.
- **Status:** partly checked (native and Cloud, one recording each, without a lux log); a recording with a lux log
  still needs data.

### 33. Glasses trackers' scene camera field of view comes from a pinhole model
- **Where:** `devices/common.pinhole_fov`, used by the Pupil Core and Neon readers.
- **Problem:** both scene cameras have wide-angle lenses with strong distortion. The pinhole field of view from the
  camera matrix is the view near the image centre (e.g. about 80° instead of Neon's nominal 103° horizontal), and
  it is what converts the gaze circle radius from degrees to pixels. It is right for a gaze circle near the centre
  and increasingly wrong towards the edges. The adapting field used by Watson & Yellott is unaffected (it is the
  binocular visual field).
- **Pupil Core lenses:** the Core's scene camera takes different lenses, so its field of view depends on the lens
  fitted. The 2021 paper used a 100° lens at 1280×720; without `world.intrinsics` the reader falls back to about
  75° × 48.5°, the pinhole value of one default camera matrix. Pupil Labs list the measured fields of view
  ([Pupil Capture, camera field of view](https://docs.pupil-labs.com/core/software/pupil-capture/#camera-field-of-view-fov)):

  | Lens (Pupil Cam1 ID2 unless noted) | Resolution | Horizontal | Vertical | Diagonal |
  |---|---|---|---|---|
  | Wide angle (default) | 1920×1080 | 155° | 85° | |
  | Wide angle | 1280×720 | 103° | 54° | 122° |
  | Wide angle | 640×480 | 103° | 73° | 134° |
  | Narrow angle | 1920×1080 | 62° | 36° | 69° |
  | Narrow angle | 1280×720 | 42° | 24° | 47.5° |
  | Narrow angle | 640×480 | 42° | 32° | 51° |
  | Logitech C930e (discontinued) | 1280×720 | 80° | 51° | 89° |

  The `world.intrinsics` of the recordings of 29 and 30 September 2026 (1280×720) has fx = 794.3 px, fy = 793.5 px
  and strong radial distortion (k1 = −0.376, k2 = 0.164). Its pinhole field of view is 77.7° × 48.8°, against the
  103° × 54° of the wide-angle lens at that resolution, which this camera almost certainly is: the pinhole value
  underestimates the horizontal field by about 25°. The gaze circle's radius in pixels is 5.25° divided by the
  vertical field of view, times the frame height, so 48.8° instead of 54° makes it about 11 % too large. The lens
  in a recording is best identified from its camera matrix and distortion coefficients (the two lenses have very
  different focal lengths); no comparison with the narrow-angle and C930e intrinsics has been made yet.
- **Diffuse field:** the scene camera's whole frame is the "diffuse field" the lux route compares the gaze area
  with (`Y_frame`), and it covers only about 103° × 54° of the eye's 200° × 135°, so that field is a part of what the
  eye sees, and the sensor's may not be the same part.
- **Proposed:** undistort the gaze point and circle with the distortion coefficients, which both devices provide.
- **2.0 (October 2026), Pupil Core:** the field of view now includes the lens distortion (`devices/common.lens_fov`:
  the angle between the middles of opposite edges of the frame, through the principal point, using OpenCV's radial or
  fisheye model with the coefficients of `world.intrinsics`). On the recordings of 29 and 30 September (the file has 8
  coefficients and the principal point at 633.0, 397.4) it gives **103.0° × 53.6°, diagonal 121.5°**, against Pupil
  Labs' 103° × 54° and 122° for the wide-angle lens at 1280×720: the lens is identified and the value checked. The
  sample recording `sample_recording_v2` (5 coefficients) gives 98.6° × 53.0°, diagonal 100°, so that camera is another
  one or its distortion model is less complete. Without `world.intrinsics` the reader assumes 103° × 54°.
  - The gaze circle's radius in pixels is smaller by about 9 % for this camera (13.4 px per degree vertically, from
    53.6°, against 14.7 with the pinhole 48.8°). The central scale of the lens is 13.85 px per degree, so the
    conversion, which treats the frame as linear in angle, is still about 3 % too small at the centre and wrong at the
    edges; a recording's video analysis is made again after the update (the radius is part of its cache key).
- **Still open:** the Neon and Glasses 3 readers keep the pinhole value (no recording of either to check a
  distortion-aware value against; Neon's nominal field is 103° × 77°), the gaze point and circle are not undistorted,
  and the lens comparison with the narrow-angle and C930e intrinsics is not made.
- **Status:** partly fixed (Pupil Core); open for Neon, Glasses 3 and the undistortion.

### 34. Clocks of the Neon phone and the lux logger
- **Where:** Neon timestamps are UTC from the Companion phone's clock (NTP); the lux logger stamps readings with
  the computer's clock, or the Arduino's real-time clock.
- **Problem:** any offset between the clocks shifts the lux signal against the pupil. Pupil Core has the same issue
  (its system time comes from the recording computer, usually the same one that runs the logger).
- **2.0:** compensate with the time lag parameter, as in 1.x. Pupil Labs recommend forcing a time server sync on the
  phone and the computer before a session (offsets under 10 ms, drifting to about 1 s over 24 hours); the
  procedure is in the Neon documentation page. Logging an event visible to both (a light switched on in front of
  the sensor and the camera) would let the offset be measured.
- **Status:** open.

### 35. Fixed-exposure camera as a luminance meter
- **Where:** `pipeline.prepare` (camera exposure "fixed") and `pipeline.calibrate_camera`.
- **Assumptions:** (a) the camera's gain is fixed along with its exposure time; Neon's manual mode sets the exposure
  time, and whether the gain also stays fixed is not documented. (b) After decoding with the gamma parameter, pixel
  values are proportional to luminance; the scene cameras' tone curves are not published, and the one gamma
  parameter serves both the display and the camera. (c) Lens vignetting darkens the edges of wide-angle images, so
  a gaze area near the edge reads darker than it is. (d) The full-scale value scales inversely with exposure time.
  (e) The lux sensor and the camera see comparable parts of the scene when calibrating.
- **To check:** record a static scene at two exposure times with the lux sensor: the calibrated full-scale values
  should differ by the exposure ratio, with a small spread in each. A grey card at the image centre and edge would
  measure vignetting.
- **Status:** needs data.

### 36. Display photometry and participant sensitivity cannot be separated on one sequence
- **Where:** manual calibration in 1.x (Lmin, Lmax, gains, gamma per participant); Table 2a.
- **Problem:** Watson & Yellott depend on luminance × field area only, so a brighter display and a more sensitive
  participant give identical pupils; with the Varjo pupil scale also unknown, per-participant Lmax values mix the
  two. This is a likely reason for the 1500–6500 cd/m² spread of calibrated Lmax in Table 2a on one headset.
- **2.0:** the display photometry (Lmin, Lmax, gamma) is the user's nominal description of the headset, kept in its
  own file; each participant gets a fitted light sensitivity (a factor on luminance) and channel weights. The
  sensitivity includes any common error of the display photometry, so sensitivities are comparable only between
  participants calibrated with the same display photometry. Old participant files keep their Lmin/Lmax/gamma and
  reproduce their results.
- **Open:** if the headset can be measured later, the sensitivities become absolute; a pooled fit over several
  participants could also estimate a common display correction.
- **First real recording (Varjo XR-4, April 2026, default display photometry Lmin 0.02, Lmax 70 cd/m², γ 2.2):**
  - sequence at 16.4 s with 10 s steps; ΔPD RMS in the sequence 0.517 mm with defaults, 0.358 mm with the old fit
    alone (latency 0 s), **0.146 mm** with light sensitivity, then latency from onsets, time constants, scale and
    offset;
  - latency 0.32 s (interquartile range 0.27–0.34 s, 10 onsets), constriction τ 0.20 s, dilation τ 3.7 s;
  - light sensitivity about 40 (95 % interval roughly 9–150), channel weights R 1.55, G 0.41, B 1.04, pupil scale
    correction about 0.63 (so diameter ≈ 1.26 × the reported value, rather than 2 ×);
  - the whole-trace fit clearly prefers high sensitivity: after fitting timing, scale and offset, the sequence RMS is
    0.436 mm at sensitivity 1, 0.337 at 3, 0.249 at 10 and 0.167 at 45 (photopic weights). The pupil is near its
    smallest from grey 73 upwards, which the model reproduces only in its saturated range. Sensitivity and pupil
    scale still trade off (sensitivity 10 with scale 0.94 gives 0.21 mm), so the absolute split between them is
    uncertain; ΔPD in SD units or relative to rest is unaffected.
  - The saturated colour steps constrict the pupil almost as much as white (blue 255: 2.74 mm, where photopic
    luminance predicts 3.67 mm), consistent with the melanopsin-driven pupil response; hence the wide colour prior.
- **Seven participants (Varjo XR-4, calibration recordings a–g, a on 14 April and b–g on 21 April 2026):** video
  re-analysed with the current code; default display photometry; built-in sequence located by *Find in recording*
  (10 s steps, colour match error 9–10 %), except e, placed at 1.8 s by hand (issue 39); then *1. Fit light
  sensitivity* (channel weights, gamma fixed) and *2. Fit latency, scale and offset* (with time constants), as the
  app runs them. a is the recording above; with the new video analysis it gives sensitivity 38 and 0.150 mm.

  | | sensitivity (95 %) | weights R/G/B | light RMS | latency (onsets) | τ dil. / constr. | scale k (diam. / reported) | offset | ΔPD RMS default → light → both |
  |---|---|---|---|---|---|---|---|---|
  | a | 38 (9.5–153) | 1.54 / 0.40 / 1.06 | 0.37 | 0.32 s (10) | 3.9 / 0.21 s | 0.63 (1.25) | +0.63 | 0.517 → 0.250 → 0.150 |
  | b | 0.0063 (0.0010–0.039) | 0.56 / 0.08 / 2.35 | 1.11 | 0.34 s (14) | 1.6 / 0.17 s | 0.94 (1.89) | +3.59 | 0.734 → 0.602 → 0.487 |
  | c | 8.1 (2.0–33) | 0.31 / 0.20 / 2.49 | 0.38 | 0.31 s (13) | 3.2 / 0.09 s | 0.78 (1.57) | +0.53 | 0.517 → 0.384 → 0.213 |
  | d | 0.27 (0.069–1.1) | 0.25 / 0.23 / 2.53 | 0.68 | 0.30 s (14) | 2.8 / 0.15 s | 1.25 (2.49) | −0.21 | 0.662 → 0.604 → 0.506 |
  | e | 5.7 (1.4–23) | 0.68 / 0.05 / 2.27 | 0.77 | 0.26 s (9) | 2.1 / 0.22 s | 0.92 (1.84) | −0.16 | 0.698 → 0.470 → 0.352 |
  | f | 39 (8.0–191) | 0.54 / 0.42 / 2.05 | 0.75 | 0.36 s (14) | 5.4 / 0.13 s | 0.73 (1.47) | +0.40 | 0.720 → 0.302 → 0.188 |
  | g | 0.044 (0.0085–0.23) | 0.37 / 0.37 / 2.27 | 0.51 | 0.27 s (14) | 3.4 / 0.12 s | 0.66 (1.31) | +2.21 | 0.834 → 0.440 → 0.322 |

  Light RMS: steady-state levels after the light fit, mm. Offset in mm on the model's scale. Fitted with the
  sensitivity prior, since removed (issue 42): without it the sensitivities are a 48.5, b 0.0022, c 9.5, d 0.49,
  e 9.0, f 57, g 0.049 (d from its later video analysis, scene circle radius 0.95), and the spread is the same. e lost tracking in most
  red and blue steps (64 % valid samples): 3 steps skipped, 9 onsets.

  - **Latency is consistent:** 0.30–0.36 s in the six complete recordings (0.26 s in e), the same with the step
    estimator below; constriction τ 0.09–0.22 s, dilation τ 1.6–5.4 s. Every participant also has 1–3 negative
    onsets (issue 41).
  - **Channel weights are consistent:** blue weighs 2.0–2.5 and green least (0.05–0.42) in b–g; a, the only
    recording from another day, is the exception (R 1.54, B 1.06).
  - **Sensitivity is not:** it spans four orders of magnitude (0.006–39), and the 95 % intervals of b, g and d do not
    overlap those of a and f. Profiling the light fit over fixed sensitivities (weights, scale and offset refitted):
    between 0.1 and 10, χ² changes by only 11 for b and 14 for d, against 35–190 for the others. The intervals are
    also too narrow: the steady-state residuals (0.55–1.25 mm in the profile) are far above the 0.1 mm noise the
    fit assumes, i.e. the model does not describe the steps within their stated uncertainty.
  - **Most steps are extrapolated:** 11–18 of 20 steps per participant had not settled, and the extrapolated
    levels are often implausible (issue 40). With each step's level taken as the mean of its last 30 % instead, the
    light-fit RMS falls to 0.13–0.32 mm (b 0.62), but the sensitivities still spread: a 43, b 0.76, c 2.9, d 0.050,
    e 7.4, f 105, g 0.033. So extrapolation adds noise but does not explain the spread.
  - **What the sensitivity follows:** the grey staircase. a and f flatten from grey 109 upwards (high sensitivity);
    d and g still shrink at 219–255 (low sensitivity). Because the greys ascend in time, that flattening also
    coincides with 30–80 s into the sequence, so adaptation or re-dilation cannot be told from sensitivity with this
    order.
  - **Sensitivity, scale and offset trade off:** the low sensitivities come with large positive offsets (b +3.6,
    g +2.2 mm; with the step means d +1.4, g +2.6), i.e. a model pupil 1.4–3.6 mm larger than measured. The light fit
    has no prior on the offset. The scale k ranges 0.63–1.25 (diameter 1.25–2.5 × the reported value), so these data
    do not settle the device scale (issue 1) per participant either.
  - ΔPD RMS in the sequence improves for everyone (0.52–0.83 → 0.15–0.51 mm), least for b and d, whose steps the
    model fits worst.
- **Proposal:** do not compare sensitivities between participants yet. Options, in order of effort:
  - a prior on the offset in the light fit (it should be near 0 once the scale is fitted);
  - one sensitivity pooled over all participants of a headset, with only weights, scale and offset per participant
    (the "Open" point above);
  - a pseudo-random step order (Eckert et al., 2022) so that luminance is not confounded with time, and a dark
    step between colours;
  - fix the step level estimator (issue 40).
- **Presenter (September 2026):** the calibration presenter's default sequence (`docs/calibration-tool`, see
  *Calibration presenter*) is meant to do this: 8 grays and R, G, B at four levels in a pseudo-random order, each colour
  after a black step, irregular and partly long steps, two repeats. It has not been recorded yet; the fits need to be
  re-run on it.
- **Status:** decided (display photometry separate, sensitivity per participant); the per-participant sensitivity is
  not reliable on the current sequence (seven participants, September 2026); paper text to follow.

### 37. Pupil scale fitted by regressing the model on the measurement
- **Where:** 2.0 `fit.fit_calibration` (and the first version of the light sensitivity fit).
- **Problem:** fitting `k · measured + b ≈ expected` biases the scale towards zero whenever the measured pupil varies
  in ways the model does not (regression dilution): 0.40 instead of 0.62 on the April 2026 recording. In the light
  fit it also let an extreme sensitivity compress both sides.
- **2.0:** both fits map the model onto the measurement (`measured ≈ c · expected + d`, k = 1/c).
- **Later (September 2026):** the scale is no longer fitted at all, in either fit: one sequence does not determine it
  (issue 1), so `pupil_correction` is a value set by hand and the fits fit the offset only.
- **Status:** fixed in 2.0.

### 38. Latency fitted to 0 s
- **Where:** 2.0 `fit.fit_calibration` on the April 2026 Varjo recording (and synthetic data with re-dilation).
- **Problem:** the fit error hardly depends on latency, and re-dilation after each constriction, which the model does
  not describe, pushed the fitted latency to the lower limit.
- **2.0:** with the sequence, the latency is measured from constriction onsets (20–50 % line extended to baseline):
  0.32 s on that recording.
- **Status:** fixed in 2.0. The model's lack of re-dilation remains (it limits how well any response shape fits).

### 39. Find in recording accepts a sequence that runs past the end of the recording
- **Where:** 2.0 `calibration.locate`.
- **Problem:** a candidate start is scored only on the part of the sequence inside the recording. On calibration
  recording e (September 2026), where tracking, and so the video analysis, is missing during most red and blue steps,
  the true start (1.8 s, 10 s steps) scores 25 % because the gaps are interpolated. A start at 159.9 s with 6 s steps
  scores 18 %: its window runs to 280 s in a 206 s recording, and the 46 s inside happen to match. The app accepts
  anything below 35 %, so the wrong start is set silently.
- **2.0:** a candidate must lie within the recording, give or take its first and last step; only times within
  0.5 s of an analysed video sample are scored, and at least half of the window must have one. Recording e is now
  found at 1.74 s with 10 s steps (error 9.5 %, 70 % of the sequence analysed); the other six starts are unchanged.
  The status bar reports the share of the sequence in tracking gaps.
- **Status:** fixed in 2.0.

### 40. Step levels extrapolated from unsettled steps are unstable
- **Where:** 2.0 `photometry.step_asymptote`, which gives the light sensitivity fit one level per step.
- **What it does:** a step counts as settled when the pupil changes by less than 0.1 mm over its last 30 %; its level
  is then the mean of that part. Otherwise an exponential is fitted from the step's turning point to its end and its
  asymptote used, capped at 1 mm beyond the last second, with half the extrapolated distance added to the step's
  uncertainty.
- **On the seven calibration recordings** (September 2026, current code, no sensitivity prior):
  - 104 of 137 steps (76 %) count as unsettled: all first steps, 82 of 109 after a brighter step, 15 of 21 after a
    darker one;
  - the direction does not follow the physiology: after brightening, 40 unsettled steps are still dilating and 42
    still constricting, where re-dilation (issue 43) would make most of them dilate. The 0.1 mm criterion is at the
    level of the pupil's own fluctuation within a step (0.08–0.24 mm RMS, issue 43), so a random wobble over the
    last 3 s is often taken for a trend and extrapolated;
  - the extrapolation reaches a median 0.34 mm beyond the last second, and 35 % of unsettled steps hit the 1 mm cap;
    the extrapolated levels differ from the end-of-step means by a median 0.41 mm;
  - 33 of 137 steps (2–7 per participant, 7 of 20 in f and g) get an uncertainty above 1 mm, which silently drops
    them from the fit;
  - grey levels go the wrong way (a brighter grey with a larger level, by more than 0.05 mm) 11 times, against 6
    with end-of-step means.
- **Effect on the light fit** (extrapolated levels → mean of each step's last 30 %):

  | | sensitivity (95 %) | steady-state RMS | weights R/G/B | scale k |
  |---|---|---|---|---|
  | a | 48.5 (11–210) → 52.7 (14–190) | 0.342 → 0.123 mm | 1.55/0.41/1.04 → 1.45/0.56/0.99 | 0.60 → 0.61 |
  | b | 0.0022 (0.0004–0.013) → 1.0 (0.18–5.6) | 0.906 → 0.605 mm | 0.55/0.08/2.37 → 0.67/0.09/2.24 | 0.92 → 1.15 |
  | c | 9.5 (2.1–42) → 3.2 (0.91–11) | 0.363 → 0.149 mm | 0.31/0.19/2.49 → 0.48/0.28/2.25 | 0.60 → 0.75 |
  | d | 0.49 (0.11–2.1) → 0.078 (0.029–0.21) | 0.608 → 0.207 mm | 0.25/0.25/2.50 → 0.42/0.16/2.41 | 0.92 → 0.98 |
  | e | 9.0 (2.0–41) → 9.9 (2.3–44) | 0.723 → 0.297 mm | 0.69/0.04/2.27 → 0.36/0.05/2.59 | 0.93 → 0.91 |
  | f | 57 (11–300) → 142 (33–610) | 0.678 → 0.160 mm | 0.53/0.41/2.06 → 0.48/0.26/2.26 | 0.81 → 0.57 |
  | g | 0.049 (0.010–0.23) → 0.031 (0.009–0.10) | 0.496 → 0.278 mm | 0.38/0.42/2.20 → 0.47/0.31/2.22 | 0.56 → 0.58 |

  The model fits the end-of-step levels much better (33–78 % lower RMS) and the channel weights hardly change (blue
  still dominant). The sensitivity moves by up to a factor of 460 (b) and still spreads over four orders of
  magnitude (0.03–142): the estimator adds noise but is not what makes sensitivities incomparable (issue 36).
- **What the end-of-step mean gives up:** a step that really had not settled (slow dilation after darkening, dilation
  τ 2.7–9.6 s in issue 43) is read short of its steady state, biased towards the previous level. With 10 s steps
  and τ above 3 s this is a real bias, but a consistent and bounded one, unlike the extrapolation.
- **Proposal:**
  - now: use the mean of the step's end (e.g. the last 30 %), and flag steps whose trend is both beyond the noise
    and in the direction the dynamics predict (dilating after darkening) instead of extrapolating them;
  - with the new calibration sequence: longer steps, or a dark/dim step before each measured one, so that the end of
    a step is near its steady state; the extrapolation then becomes unnecessary;
  - later, with step 4 of issue 43: fit the light response on the whole trace with the dynamics, which needs no
    per-step levels at all.
- **2.0 (September 2026):** the level is the mean of the step's last 30 %, never extrapolated; only a step still
  dilating by more than 0.1 mm at its end after a darker step is flagged (its level is short of the steady state),
  with half that trend added to its uncertainty. On a–g 1–3 steps per participant are flagged, all darkening steps
  (grey 0 and the first, dimmest step of each hue).
- **Effect on the whole calibration** (same data and fits, old estimator → new; ΔPD RMS in the sequence after both
  fits, two constriction stages without and with the transient):

  | | sensitivity | two stages | two stages + transient |
  |---|---|---|---|
  | a | 48.5 → 50.9 | 0.140 → 0.142 | 0.132 → 0.132 |
  | b | 0.0022 → 0.017 | 0.382 → 0.583 | 0.348 → 0.529 |
  | c | 9.46 → 1.57 | 0.209 → 0.239 | 0.182 → 0.199 |
  | d | 0.491 → 0.103 | 0.502 → 0.427 | 0.424 → 0.345 |
  | e | 9.04 → 10.1 | 0.333 → 0.308 | 0.296 → 0.264 |
  | f | 57.2 → 48.3 | 0.165 → 0.174 | 0.142 → 0.148 |
  | g | 0.0489 → 0.0499 | 0.334 → 0.305 | 0.270 → 0.240 |

  Better for d, e and g, equal for a, worse for c, f and markedly for b, the participant the model fits worst
  (0.68 mm on its step levels). The light fit is judged on the step levels and the result on the whole trace, and
  while the model misses the step levels by 0.2–0.7 mm (issue 43) a cleaner level estimate does not guarantee a
  better whole-trace fit; the extrapolation's wins look accidental (it fitted fluctuations). Kept for being
  principled and robust; step 4 of issue 43 (fitting on the whole trace) would remove the mismatch.
- **Status:** fixed in 2.0 (estimator); longer or dark-preceded steps in the new sequence remain useful.

### 41. Negative constriction onsets are accepted
- **Where:** 2.0 `fit.onset_latency`.
- **Problem:** 14 of the 87 onsets measured on the seven calibration recordings are between −0.2 and −0.7 s, 1–3
  per participant: the pupil starts constricting before the display changes, which a reflex cannot do. They occur
  at brightening steps of every kind (mostly within a colour, e.g. red 191 → 255, blue 64 → 128; in e also grey
  73 → 109 and 109 → 146), and their constrictions are not small (median 1.07 mm, against 0.85 mm at the others).
- **What the pupil does:** averaged over these steps, it is steady until about 0.5 s before the change, then starts
  constricting: 0.25 mm down at the moment of the change, when the pupil at normal steps has not moved yet. By 1 s
  both reach the same depth. So it is an early constriction, not a slow drift under a flat baseline.
- **Ruled out:**
  - the timing of the change: the detected video change is within 0.09 s of the nominal one at these steps, as at
    the others;
  - drift between the video and gaze clocks (the Varjo video is timed by its frame rate): the video's length
    (frames / 30 fps) matches the gaze span within 0.05 s in every recording, and onsets do not shrink over the
    recording in a, c, d, e and f (slopes within ±0.07 s per 100 s);
  - tracking gaps: 1.9 % of the 3 s before these changes lack pupil data, against 1.5 % before the others.
- **Likely cause: anticipation.** The steps change every 10 s in a fixed, ascending order, so each change is
  predictable. Negative onsets cluster late in the sequence (11 of 46 steps in its second half, 3 of 41 in the first),
  and in g the onsets grow earlier as the sequence goes on (median 0.34 s in the first half, 0.20 s in the second;
  −0.34 s per 100 s), as the participant learns the rhythm. Pupil constriction in anticipation of expected light is
  documented, but these data cannot prove it; a sequence with irregular step lengths would.
- **Effect on the latency:** small, because the median is robust. Leaving the negative onsets out moves the median
  by at most 0.04 s (e 0.26 → 0.30 s, g 0.27 → 0.31 s, c 0.32 → 0.34 s, others ≤ 0.01 s), but the reported
  interquartile ranges shrink markedly (e −0.19–0.34 → 0.26–0.38 s, g 0.20–0.34 → 0.23–0.35 s). Anticipated steps may
  also bias the rest of the fit, as the model cannot constrict before the light does.
- **Proposal:**
  - now: discard onsets below a physiological floor (0.1 s; the shortest pupil latencies reported are about 0.2 s)
    and report how many were discarded;
  - with the new calibration sequence: irregular step lengths (e.g. 7–13 s) and a less predictable order, to remove
    anticipation and test whether it was the cause;
  - later, with a model of re-dilation (issue 43): measure onsets against the model's predicted continuation rather
    than a flat level.
- **2.0 (September 2026):** onsets under 0.1 s are left out of the latency, and a note of the fit says how many.
- **Status:** fixed in 2.0 (the latency); whether anticipation is the cause, and removing it, wait for the new
  calibration sequence (irregular step lengths).

### 42. The sensitivity prior breaks the display–sensitivity equivalence
- **Where:** 2.0 `photometry.fit_light_response` (`PRIOR_LOG_SENSITIVITY`);
  `tests/test_photometry.py::test_display_error_is_absorbed_by_the_sensitivity`, which fails on `master_v2.0`.
- **The equivalence:** the model sees luminance only through `sensitivity · L`, and `L` scales with the display
  photometry (Lmin, Lmax). Doubling the datasheet luminance and halving the sensitivity gives identical predictions,
  so the data alone cannot tell them apart. The docs rely on this: "doubling the datasheet luminance halves the
  fitted sensitivity and leaves the predictions unchanged", which is why sensitivities absorb any common error of
  the display photometry and are comparable between participants measured with the same photometry.
- **What breaks it:** the fit adds a weak prior, `log(sensitivity) / log(10)`, to keep poorly determined values
  near 1. The centre, sensitivity 1, means "the display photometry is right", so it depends on what the user enters:
  with the luminance doubled the same participant is pulled towards a different effective luminance. The fit is
  then no longer equivariant, and the prior shifts the sensitivity by different amounts at the two photometries.
- **Size:** on the synthetic test participant the ratio is 1.93 instead of 2 and the predictions differ by up to
  0.021 mm (tolerance 0.02 mm). On the seven calibration recordings (default photometry against doubled):

  | | with prior: s, ratio, max Δ prediction | flat: s, ratio | steady-state RMS, prior → flat |
  |---|---|---|---|
  | a | 38.1 / 19.9, 1.92, 0.024 mm | 48.5 / 24.3, 2.00 | 0.368 → 0.342 mm |
  | b | 0.0049 / 0.0027, 1.80, 0.060 mm | 0.0022 / 0.0011, 2.00 | 1.098 → 0.906 mm |
  | c | 8.03 / 4.22, 1.90, 0.028 mm | 9.46 / 4.73, 2.00 | 0.377 → 0.363 mm |
  | d | 0.522 / 0.277, 1.88, 0.037 mm | 0.491 / 0.246, 2.00 | 0.607 → 0.608 mm |
  | e | 7.35 / 3.92, 1.88, 0.037 mm | 9.04 / 4.52, 2.00 | 0.750 → 0.723 mm |
  | f | 39.0 / 20.8, 1.87, 0.033 mm | 57.2 / 28.6, 2.00 | 0.752 → 0.678 mm |
  | g | 0.053 / 0.027, 1.97, 0.011 mm | 0.049 / 0.024, 2.00 | 0.501 → 0.496 mm |

  (d with its current video analysis, scene circle radius 0.95.) The prediction differences are small, but the prior
  also moves the sensitivity itself by up to a factor of 2.2 (b) and 1.5 (f), always towards 1, so a participant's
  value depends on the datasheet luminance through the prior as well as through the equivalence. With a flat prior
  the equivalence is exact, every fit stays inside its range (none reaches the 0.001–1000 limits), and the fit to the
  steady states is as good or better.
- **Options:**
  1. **Flat prior on the sensitivity** (keep the range and the "reached the limit" note): exact equivalence, the
     test passes as written. Sensitivities then rest on the data alone, which issue 36 shows are weak for some
     participants (b, d); their values are uncertain either way, and the reported interval says so.
  2. **Keep the prior, state the equivalence as approximate:** relax the test and the docs. Sensitivities stay
     shrunk towards "the datasheet is right", by an amount that depends on the datasheet.
  3. **Centre the prior on the headset, not on 1:** e.g. on the median sensitivity of the other participants
     calibrated with the same display photometry (the pooled fit proposed in issue 36). The centre scales with the
     photometry, so the equivalence is exact, and weak fits are still stabilised, by a meaningful value.
- **2.0:** option 1 (September 2026): the sensitivity has no prior, only its range and the note when it reaches a
  limit. Doubling the display luminance now halves the fitted sensitivity exactly and the test passes; the synthetic
  participant (sensitivity 3) is recovered as 2.9 instead of 2.7. Option 3 is not planned.
- **Status:** fixed in 2.0.

### 43. The dynamic model cannot describe the measured step responses
- **Where:** 2.0 `model.delay` and `model.attack_release`: the Watson & Yellott steady state, delayed, through a
  one-pole filter with separate dilation and constriction time constants.
- **Problem:** this model moves monotonically from one steady state to the next. On the 91 brightening and 20
  darkening steps of the seven calibration recordings (issue 36):
  - the pupil constricts by 0.83 mm (median), reaching its minimum 1.0 s after the change, then re-dilates by
    0.43 mm, 59 % of the constriction, within the 10 s step; in 16 % of the brightening steps it ends larger than
    before the change ("pupillary escape");
  - dilation has a fast and a slow phase: 0.71 mm in the first 3 s, then another 0.49 mm by the end of the step;
  - the onset of the constriction is gradual (S-shaped), while a one-pole filter starts at full speed, so the fitted
    constriction τ (0.09–0.22 s) and the delay share the shape of the onset between them;
  - the latency does not depend on the step size (r = 0.06 with the log luminance ratio), so a fixed delay is enough.
  Because of the re-dilation and slow dilation the steady states per step must be extrapolated (issue 40), onsets
  are read against a moving baseline (issue 41), and the whole-trace fit leaves residuals the parameters then absorb.
- **Proposal:** in order of expected gain:
  1. a transient pathway: a constriction proportional to increases in log luminance that decays with an escape time
     constant of a few seconds, added to the sustained response (two parameters);
  2. dilation as the sum of a fast and a slow one-pole (one more time constant and a share);
  3. a second-order (two-pole) constriction, so the delay is the true latency and the onset is S-shaped;
  4. with such a model, fit the light sensitivity on the whole trace together with the dynamics, instead of from
     per-step steady states (removing issue 40), and fit the latency from the model's prediction around each change
     (removing issue 41).
  The new calibration sequence should allow these to be identified: irregular step lengths, return-to-dark steps,
  and some long steps.
- **2.0, step 1 (transient pathway):** with `transient` above 0 the expected pupil is reduced by
  `transient · h / (h + 0.2)`, where `h` is the increase of log luminance over its low-pass with time constant
  `escape` (only increases), delayed like the rest and smoothed with the constriction τ. A transient proportional to
  `h` fitted poorly: the measured escape saturates with the step size (0.25 mm at 0.1 log units, 0.31 at 0.2, 0.43 at
  0.45, 0.52 at 1), so a gain matching small steps overshoots large ones (fitted escape τ collapsed to 0.2–0.5 s or ran
  to 20–30 s). A fitted half-saturation varied from 0.03 to 0.41 between participants without improving the fit, so
  it is fixed at 0.2. Step 2 of the calibration fits `transient` and `escape` optionally. On a–g (light sensitivity
  fit first, latency from onsets, then time constants, scale and offset without → with the transient):

  | | ΔPD RMS in sequence | RMS 0–4 s after brightening | residual at 1 s | transient | escape τ | constr. τ |
  |---|---|---|---|---|---|---|
  | a | 0.150 → 0.143 | 0.151 → 0.129 | −0.12 → +0.02 | 1.15 mm | 0.30 s (limit) | 0.21 → 0.76 s |
  | b | 0.462 → 0.420 | 0.416 → 0.325 | −0.46 → −0.02 | 0.91 mm | 1.13 s | 0.17 → 0.30 s |
  | c | 0.214 → 0.186 | 0.253 → 0.190 | −0.41 → −0.05 | 0.81 mm | 0.73 s | 0.09 → 0.22 s |
  | d | 0.501 → 0.424 | 0.604 → 0.470 | −0.83 → −0.22 | 1.71 mm | 1.07 s | 0.15 → 0.48 s |
  | e | 0.346 → 0.308 | 0.403 → 0.330 | −0.47 → −0.11 | 1.03 mm | 1.42 s | 0.23 → 0.49 s |
  | f | 0.188 → 0.160 | 0.184 → 0.139 | −0.24 → −0.02 | 0.43 mm | 1.07 s | 0.13 → 0.25 s |
  | g | 0.336 → 0.272 | 0.343 → 0.278 | −0.48 → −0.16 | 1.16 mm | 7.16 s | 0.12 → 0.17 s |

  Residual: mean measured − expected relative to the second before brightening steps, mm. Every participant
  improves; the dip at 1 s is mostly removed. The whole-sequence gain is limited because the dip lasts 1–3 s of each
  10 s step. Latency (from onsets), pupil scale (−0.06 to 0) and offset barely change.
- **What it does not yet separate:** the constriction τ rises in every participant (to 0.17–0.76 s): a transient
  that decays quickly, smoothed by a slower constriction, forms the dip, and together they also reshape the
  constriction onset, which step 3 (a two-pole constriction) is meant to model. In a, which has almost no dip, the
  escape τ ends on its lower limit and the transient only does that. In g the escape τ (7.2 s) and dilation τ (3.6 →
  9.6 s) trade off. The transient and escape values are therefore not yet physiological estimates.
- **2.0, step 3 (two-stage constriction):** with `constriction_stages` = 2 a second stage with the constriction τ
  acts during constriction only, so it starts gradually; the transient gets the same smoothing. The latency from
  onsets is corrected by where the 20–50 % construction puts the model's own onset (−0.09 τ for one stage, +0.25 τ for
  two), so `delay` is the latency to the first movement; this also moves one-stage latencies by +0.01–0.02 s.
  On a–g (same light fits; one or two stages, without or with the transient):

  | | ΔPD RMS 1 → 2 stages | with transient 1 → 2 | latency 1 → 2 stages (transient) | constr. τ with transient 1 → 2 | transient, escape τ with 2 stages |
  |---|---|---|---|---|---|
  | a | 0.150 → 0.150 | 0.146 → 0.141 | 0.36 → 0.28 s | 0.94 → 0.18 s | 0.35 mm, 0.55 s |
  | b | 0.463 → 0.463 | 0.421 → 0.421 | 0.36 → 0.29 s | 0.28 → 0.16 s | 0.89 mm, 1.15 s |
  | c | 0.214 → 0.214 | 0.186 → 0.185 | 0.33 → 0.28 s | 0.20 → 0.12 s | 0.77 mm, 0.76 s |
  | d | 0.501 → 0.501 | 0.424 → 0.423 | 0.33 → 0.24 s | 0.41 → 0.21 s | 1.47 mm, 1.22 s |
  | e | 0.346 → 0.345 | 0.309 → 0.307 | 0.29 → 0.20 s | 0.43 → 0.24 s | 0.93 mm, 1.53 s |
  | f | 0.188 → 0.187 | 0.160 → 0.160 | 0.38 → 0.33 s | 0.22 → 0.13 s | 0.41 mm, 1.12 s |
  | g | 0.336 → 0.336 | 0.272 → 0.272 | 0.29 → 0.24 s | 0.16 → 0.13 s | 1.16 mm, 7.17 s |

  - The RMS hardly changes: the onset shape occupies a few hundred milliseconds per step.
  - With the transient, two stages remove the trade-off noted above: the constriction τ per stage falls back to
    0.12–0.24 s, and in a the transient no longer ends on a limit (0.35 mm, escape 0.55 s instead of 1.41 mm with
    escape on its 0.3 s limit and τc 0.94 s). The residual 0.5 s after brightening steps is closer to 0 in a, b, c, f
    and g (g +0.13 → +0.03 mm) and slightly further in d and e (−0.08 → −0.11, −0.13 → −0.15 mm).
  - Latency is 0.20–0.33 s with two stages instead of 0.29–0.38 s: the onset lies after the true start of a gradual
    constriction.
  - In g, escape τ (7.2 s) and dilation τ (9.6 s) still trade off; that is step 2 (two-phase dilation).
- **Status:** steps 1 (transient) and 3 (two-stage constriction) done; dynamics are on by default with two stages,
  the transient 0 until fitted (issue 26); steps 2 and 4 wait for the new calibration sequence. The presenter's default sequence
  (irregular lengths, return-to-dark steps, some long steps, repeats) provides the data for them.
- **What remains (September 2026)**, with two stages and the transient fitted on a–g:
  - after brightening, the mean residual is gone (within ±0.06 mm at every time from 0.5 to 9.5 s);
  - after darkening, the pupil still dilates later than the model: −0.12, −0.15 and −0.13 mm at 0.5, 1 and 1.5 s,
    fading by 4 s (a delayed dilation onset rather than a missing slow phase); but only 20 darkening steps exist
    (about 3 per participant), and their first 4 s hold 3–17 % of the remaining squared error;
  - the error is spread roughly in proportion to time: 18–38 % in the 4 s after brightening (32 % of the time),
    3–17 % after darkening (6 %), 50–74 % in the settled rest of the steps (62 %);
  - in the settled parts, 46–86 % of the error is a constant offset per step (a wrong step level), the rest
    fluctuation within the step (0.08–0.24 mm RMS, which no light model predicts);
  - the per-step offsets (SD 0.11–0.38 mm) follow neither time in the sequence (a linear drift explains 2–36 %) nor
    the step's hue (9–59 %, after the fitted channel weights); they jump irregularly from step to step (b +1.35 mm at
    grey 0; g −0.39 at grey 0, +0.41 at grey 36). With each colour shown once, in a fixed order, a reproducible model
    error cannot be told from the participant's state at that moment.
- **What this means for the open steps:**
  - step 2 (two-phase dilation): the data point to a delayed dilation onset (a dilation latency, or two stages on
    dilation as well) more than to a second slow phase, and the possible gain is small (the darkening phases hold
    3–17 % of the error). It needs a sequence with many more darkening steps; until then it is not worth fitting.
  - step 4 (fit the light response with the dynamics on the whole trace): the largest remaining error is in the step
    levels, which step 4 targets. It would also replace the extrapolated steady states (issue 40). But if the
    offsets are state fluctuations rather than model error, no fit removes them; the new sequence should show each
    colour at least twice, in different orders, so the two can be separated.
- **For the new calibration sequence:** each level at least twice, in a pseudo-random order; irregular step lengths
  (anticipation, issue 41); several returns to dark or to a dim level (dilation); some long steps (slow phases,
  issue 40).
- **Switch (September 2026):** the transient is applied only with `dynamics` on, together with the time constants
  and constriction stages, and the app fits it whenever it fits the dynamics (one option). A parameter file with
  `transient` above 0 and `dynamics` off now leaves the transient out.

### 44. Reference age exposed as a participant setting
- **Where:** 2.0 `Parameters.reference_age` and the parameter panel (until September 2026).
- **Problem:** \(y_0\) = 28.58 years in Watson & Yellott's age correction is the mean age of the observers behind the
  Stanley & Davies formula, a constant of the model; 1.x hard-codes it. Exposing it invited changing it per
  participant.
- **2.0:** `model.REFERENCE_AGE`; removed from the parameters and the panel. Parameter files that still carry
  `reference_age` load (the field is ignored); only a file with a value other than 28.58 would give different results.
- **Status:** fixed in 2.0.

### 45. The Tobii Pro Glasses 3 reader is written without a sample recording
- **Where:** `cwtool/devices/tobii_g3.py` (experimental), from the 1.x branch `legacy-TobiiProIII` (2022) and
  Tobii's recording format.
- **To check on a real recording:**
  - the direction of `gaze2d` y: 2.0 takes the origin at the top left (Tobii's convention as understood here); 1.x
    flipped it, which may have been carried over from the Pupil Core code. Put a gaze marker on the video preview at
    a known target to settle it (`flip_gaze_y` switches);
  - the keys of the scene camera calibration in `recording.g3` (`focal-length`, `resolution`); without them the
    nominal 95° × 63° is used;
  - that gaze timestamps start with the scene video, and that `created` is the start of both (the lux log is
    matched on it);
  - the structure of `eventdata.gz` (events named by `tag`);
  - how often only one eye is tracked (1.x dropped such samples).
- **Review (September 2026)**, things to decide before a real recording arrives:
  - **start time fallback:** without `created`, the start is taken as `recording.g3`'s modification time minus the
    duration. After copying from the SD card that is the copy time, so the lux log and event logs would be matched
    silently at the wrong time. Safer: no fallback (no lux, with a note) unless the video's own creation time is
    usable;
  - **time zone:** `recording.g3` has a `timezone` field, which 1.x used (`ZoneInfo(recordingInfo["timezone"])`).
    2.0 ignores it; it would give event logs without a zone the recording's offset, as Varjo's file name does
    (issue 22). The lux log does not need it: it is matched on the Unix time in each row;
  - **one-eye samples (all glasses trackers):** `pipeline.combine_eyes` averages the eyes and falls back to the one
    tracked, so a stretch with one eye steps the combined pupil by half the difference between the eyes. On the seven
    Varjo recordings that difference is up to 0.26 mm (d; −0.06 to +0.05 mm in the others), i.e. steps of about
    0.13 mm, the order of a workload effect. Varjo is unaffected (both eyes or neither in every sample), but Tobii,
    Pupil Core and Neon report eyes separately. Proposal: fill the missing eye with the other plus the median
    difference between the eyes (from samples with both) before averaging;
  - the camera calibration's principal point is ignored (the pinhole field of view assumes the image centre); minor
    next to the lens distortion of issue 33.
- **2.0 (September 2026), the three points:** no start-time fallback (without `created` the lux log and event logs
  are not read, a note says why, and exported Unix times are empty); `timezone` gives event logs without a zone the
  recording unit's offset; `combine_eyes` bridges a missing eye with the other plus the median difference between the
  eyes (from at least 20 samples with both), for every device. Varjo results are unchanged (no one-eye samples).
  Varjo had no one-eye samples only because its reader required both eyes tracked; since October 2026 it checks
  each eye's status, so one-eye samples are kept and bridged there too.
- **Status:** needs data (the real-recording checks above).


### 46. The VR calibration presenter's colours have not been measured in a headset
- **Where:** `docs/calibration-tool/index.html` (WebXR path, `startVR`), with `vendor/three-slim.module.js`.
- **Checked:** the sphere renders the requested sRGB code exactly to a normal canvas (seven levels read back); the
  screen mode, editor, seeded scrambling and CSV files were run in a browser, and the CSVs load in
  `cwtool.calibration.load_sequence`.
- **Not checked:** the `immersive-vr` session itself. Points to settle on a headset (Varjo XR-4 through Varjo Base or
  SteamVR): that the framebuffer keeps the sRGB value (compare the lux sensor's reading of the grey levels with the
  screen mode's), that the frame timestamps in the log match the display (the page logs the frame's submission,
  not its scan-out), that the selectstart trigger and session end behave, and how the runtime's refresh rate
  affects steps of a few seconds.
- **First headset test (September 2026):** the view stayed black, with `InvalidStateError` from `startVR` and the WebGL
  context lost and restored: the context had not been created XR-compatible, so making it so at session start
  recreated it. Now created with `xrCompatible: true`, and the session is ended if setup fails. If it recurs, the
  browser is probably not on the GPU the headset is connected to (hybrid-graphics computers).
- **Retested (reported by G. Pignoni, October 2026):** after that fix the presenter runs in the headset. Which headset
  and browser, and whether the colours were compared, are not recorded here.
- **Still to measure:** that the framebuffer keeps the sRGB value (the lux sensor's reading of the grey levels
  against the screen mode's), that the logged frame timestamps match the display (they are the frame's submission,
  not its scan-out), and how the runtime's refresh rate affects steps of a few seconds. The trigger and the end of
  the session were not reported on.
- **Status:** the session works; the light in the headset still needs a measurement.

### 47. Fixation and background weights
- **Where:** `Parameters.fixation_weight` (default 0.65), used by every luminance method (`VideoResult.weighted`).
- **Problem:** the value has no published basis for 2.0's gaze circle. 0.65 comes from the 1.x Varjo build
  (`vid_analysis.subFrameAsinc`, issue 14). The 2021 paper used the gaze area alone (a Grab Cut region), i.e. a weight
  of 1 on the glasses. Eckert et al. (2022) found 26 % fixation and 74 % background best (grid search, MAE 0.31 mm), for
  a fixation circle of 16.35° radius; 2.0's circle was 5.25°, about a tenth of that area, so the weights do not
  transfer directly (issue 17). They also found the fixation area alone "prone to errors" and suggest weighting
  towards the screen centre when users turn their head rather than their eyes.
- **Note:** the full-field calibration sequence cannot determine the weight, since fixation and background are the same
  colour on every step. A scene where the gaze moves between areas of different luminance is needed (as in Eckert's
  cube scene).
- **Data (30 September 2026, Pupil Core, laptop screen in a room, lux sensor, 10 steps of the calibration sequence
  over 81 s, right eye):** the sensitivity and offset fit of the calibration box (ΔPD least squares over the sequence)
  with the weight held at each value:

  | Gaze weight | Fitted sensitivity | ΔPD RMS (mm) | Correlation | Expected pupil range (mm) |
  |---|---|---|---|---|
  | 0.30 | 0.036 | 0.76 | 0.41 | 0.87 |
  | 0.65 (default) | 0.084 | 0.72 | 0.51 | 1.21 |
  | 0.90 | 0.245 | 0.685 | 0.57 | 1.48 |
  | 1.00 (gaze area alone) | 2.6 | 0.67 | 0.59 | 1.51 |

  The fit improves steadily towards the gaze area alone, and at 1 the sensitivity comes out near 1 (at lower weights
  it was compensating for a luminance that hardly moved). The gaze area alone is the 2021 paper's choice. A geometric
  sum over areas (gaze circle, rest of the camera frame, and the rest of the 200° × 135° field at the sensor's average)
  was worse than any of these (correlation 0.31, the sensor alone), because the outside of the camera frame is 97 %
  of the field and takes the sensor's level, which barely follows a screen. Caveats: one recording, one participant, a
  screen that fills only part of the view, measured pupils that vary more than the light explains, and a modest gain
  (RMS 0.72 → 0.67 mm). It says nothing about the Varjo, where the display fills the view.
- **2.0:** the calibration box has *Also fit the fixation weight* for glasses with a lux log (`fit_lux_response(...,
  fit_fixation=True)`). It flags a scene where the cost hardly depends on the weight, and a weight at the limit of its
  range. The default stays 0.65 until more recordings are compared.
- **October 2026:** the defaults follow Eckert et al. (2022): gaze circle radius 16.35° and weight 0.26, a published
  reference rather than a value of the 1.x build. Parameter files keep the weight they were saved with (0.65 in
  files from before), and changing the radius needs a new video analysis. The Pupil Core recording above
  preferred the gaze area alone with a 5.25° circle; the comparison should be repeated with the 16.35° circle.
- **Repeated with the 16.35° circle (7 October 2026):** the same recording (`2026_09_30/000`, the run file's onset
  times for the sequence start, current defaults including the dynamics), gaze circle 5.25° and 16.35°, the fit's
  sensitivity and offset with the weight held:

  | Gaze weight | RMS 5.25° (mm) | Correlation 5.25° | RMS 16.35° (mm) | Correlation 16.35° |
  |---|---|---|---|---|
  | 0.26 (Eckert) | 0.82 | 0.42 | 0.85 | 0.37 |
  | 0.50 | 0.80 | 0.48 | 0.82 | 0.43 |
  | 0.65 | 0.78 | 0.51 | 0.80 | 0.47 |
  | 0.90 | 0.75 | 0.56 | 0.76 | 0.55 |
  | 1.00 | 0.75 | 0.55 | 0.74 | 0.58 |

  The trend is the same as before at both radii: the fit improves towards the gaze circle alone, and the weight of
  Eckert et al. (0.26) is the worst on this recording; the larger circle with the gaze alone is the best (RMS 0.74 mm,
  correlation 0.58) but only slightly better than the small circle. The figures differ from the table above (RMS 0.78
  against 0.72 mm at 0.65), because the run is not the same: the sequence is placed from the run file here, and the
  defaults have changed since. The sensitivity stays far from 1 until the weight nears 1 (0.04 at 0.65), so low
  weights are still compensating for a luminance that hardly moves. The caveats above hold (one recording, one
  participant, a screen filling part of the view). It does not support a weight of 0.26 for glasses on a screen in a
  room, but it is not Eckert's scene (a cube moving over the field), so it does not contradict them either.
- **Check against the paper (7 October 2026):** Eckert et al. (2022, sections 3.2.1 and 4) give the weights as
  w_Fixation = 0.26 and w_Background = 0.74, the background being the whole screen except the fixation circle
  (radius display width/5 = 16.35°); `weighted_lin` applies them in that order. The weights come from the cube
  scene (gaze alternating between a black and a white cube on a screen that otherwise stays constant) and the free
  exploration; they suggest that users move the head rather than the gaze, and that the weighting could move towards
  the screen centre.
- **Hypothesis: the weight depends on the task and the scene (G. Pignoni, 7 October 2026).** The pupil follows what is
  attended, not only what reaches the retina, so a small, high-contrast target that the task needs (the odometer
  of a car, a phone screen in a dark room) may count for much more than its area, and a scene with a large, uniform
  surround for much less. The glasses recording above, a screen in a room with the gaze on it, preferred a weight of
  1, which fits. Two things follow if it holds: a single default (0.26, or 0.65 before) cannot suit all tasks, and
  the gaze circle is only a proxy, because attention can leave the gaze point.
  - *References (found on 7 October 2026 through their publishers' and the authors' pages and the 2015 review's
    reference list; the full papers have not been read):*
    Mathôt S., van der Linden L., Grainger J., Vitu F. (2013). The pupillary response to light reflects the focus of
    covert visual attention. *PLoS ONE* 8(10), e78168, doi:10.1371/journal.pone.0078168 (participants fixating the
    centre of a screen with a bright and a dark half: attending the bright half gave a smaller pupil, from about
    600 ms after the cue);
    Binda P., Pereverzeva M., Murray S. O. (2013). Attention to bright surfaces enhances the pupillary light reflex.
    *Journal of Neuroscience* 33, 2199–2204, doi:10.1523/JNEUROSCI.3440-12.2013;
    Mathôt S., Dalmaijer E., Grainger J., Van der Stigchel S. (2014). The pupillary light response reflects exogenous
    attention and inhibition of return. *Journal of Vision* 14(14), 7, doi:10.1167/14.14.7;
    Mathôt S., Van der Stigchel S. (2015). New light on the mind's eye: the pupillary light response as active vision.
    *Current Directions in Psychological Science* 24(5), 374–378, doi:10.1177/0963721415593725 (a review; also links
    the light response to the preparation of eye movements).
    What they show is that attention changes the light response with the gaze fixed. The abstracts do not say how
    the effect depends on the size or contrast of the attended region, and the displays were large bright and dark
    areas, so they do not give a weight for a small target; that stays the hypothesis above.
  - *Test:* record the same participant with the gaze on (a) a small bright target on a dim surround (phone in a dark
    room, a dashboard-like scene), (b) the same target on a bright surround, (c) a uniform field; fit the weight on
    each (*Also fit the fixation weight*) and see whether it moves with the contrast of the target. A weight per
    task type, or one estimated per recording, would then replace the single default.
- **Proposal:** choose the weight together with the circle radius from a reference (G. Pignoni has one suggesting a
  different weighting), possibly per device type, and report both.
- **Status:** open.

### 48. Display black and white: defaults and sanity checks

- **Background:** the Varjo's black and white are not measured (no equipment), and the earlier defaults (0.02 and
  70 cd/m²) came from pilot calibrations. The manufacturer claims 200 cd/m² peak luminance and a 10000:1 contrast;
  brightness is adjustable, so the white can be lower. Zaman et al. (2023) measured about 80 cd/m² (tone mapping
  countered) or 60–65 cd/m² (disabled) on a VR headset, with channel shares near BT.709, and no black level.
- **Data (Varjo sample, 30 September 2026, 8 s steps):** at Lmax 100, fitting the sensitivity alone with Lmin 0.01
  gives a sensitivity of 20 and RMS 0.76 mm; also fitting Lmin gives 0.21 cd/m² (481:1) and 0.66 mm. The black steps
  reach only 4.4 mm: the steps are too short to dark-adapt, so the black is overestimated.
- **2.0:** defaults Lmax 100 and Lmin 0.01 cd/m². The fits no longer fit the pupil offset (`fit_offset` brings it
  back), since an offset hides an error of the sensitivity or the black and white. *Also fit the black level* fits Lmin
  with the white held. Sanity checks (Lmax above 110 % of the claimed peak, Lmin not below Lmax, contrast under
  100:1) are shown as warnings.
- **Proposal:** measure the headset's black and white with a photometer; run the sequence with a long black
  lead-in so the black level can be fitted.
- **Status:** open.

### 49. Sensor logger: clocks and untested paths

- **Where:** `cwtool/logger/` ([Sensor logger](usage/logger.md)).
- **Problem:** the times in the logger's files are meant to be on one clock, the computer's, but none of the mappings
  has been checked against an external reference.
  - *Lux:* stamped when the line arrives over USB; the board reads every ~100 ms (integration time), so the stamp is
    up to that much after the measurement, and later with a busy computer.
  - *Shimmer:* the device clock (24-bit ticks at 32768 Hz) is mapped with the smallest `host - device` difference over
    the last 60 s, which assumes the least delayed sample of each minute has a delay near zero. A Bluetooth link that
    is always delayed by the same amount is not seen. The mapping can step by the jitter of that minimum when the
    window moves.
  - *Shimmer clock setting:* on connecting, the real-time clock is set over Bluetooth and read back; the offset after
    setting includes the round trip (tens of ms, not measured on a device yet). It does not affect the logger's files.
  - *EmotiBit:* relies on LSL's clock synchronisation and the Oscilloscope's timestamps. In a test the newest sample
    was about 0.35 s old on arrival; whether the timestamps are exact is not known. The EmotiBit's own timestamps
    reach LSL through the Oscilloscope, so any offset between the EmotiBit's clock and the Oscilloscope is also
    included.
- **Not tested:** a recording with the real devices through the window (the sources were tested one by one, the window
  with simulated sensors and real EmotiBit and lux); the Shimmer path on Windows and Linux (serial port, never run);
  the logger with two Shimmers; the EmotiBit's irregular streams (HR, SCR_*) with real events; a long recording (the
  Shimmer's 24-bit timestamp wrap every 512 s is handled and unit tested, not run for long on a device).
- **Proposal:** measure the offsets with a common event (a light switched on in front of the lux sensor and the scene
  camera; a tap seen by the Shimmer's and the EmotiBit's accelerometers) and record them in the documentation.
  Consider a visible marker the logger can give to all devices at once.
- **2.0 (October 2026):** `python -m cwtool.logger.clockcheck SESSION` measures from a recorded session the regularity
  of every file (the lux sensor's timestamp jitter), the Shimmer's clock speed and the wander of its mapping onto the
  computer's, and the offset between the Shimmer and the EmotiBit from knocks on a table that both accelerometers feel
  (procedure in [Sensor logger](usage/logger.md#checking-the-clocks)). Checked on synthetic sessions with a known
  offset (recovered to within 10 ms), not yet on a real recording. It does not measure the lux sensor's offset to the
  other devices, or the EmotiBit's against the Pupil clock.
- **Status:** open; the check exists and needs one recording with the real devices.

### 50. A pipeline test fails on `master_v2.0`

- **Where:** `tests/test_varjo_and_pipeline.py::test_result_reports_the_light_left_in_delta_pd`.
- **Problem:** the test expects `leak_r2` below 0.1 (and no "still explains" warning) for a pupil that follows the model
  exactly, and gets 0.157. It fails on this machine at every commit checked, **including 4748c94, which added it**
  (numpy 2.5.2, scipy 1.18.1, OpenCV 5.0), so it is not caused by later changes, the gaze-circle defaults (issue 47)
  or the logger. The other tests of the suite pass.
- **Checked (6 October 2026):** the synthetic video is exact (the colours and the step times come back unchanged),
  and in the middle of each step the measured and the expected pupil are equal to 3 decimals. What is left is ΔPD
  within about 0.4 s of each luminance step (RMS 0.06 mm): the measured pupil is smoothed, the expected one is
  computed from the luminance without the same smoothing, so a perfect pupil still leaves a small step-shaped
  residual, and that residual correlates with the luminance change that the leakage measure (issue: "light left")
  regresses on. So the 0.1 limit is close to what a luminance staircase leaves even for a perfect model, and it
  may be a property of the measure on steps, not of this machine.
- **Fixed (7 October 2026):** the windows within 0.5 s of a luminance step (more than 0.1 change of log10 luminance
  within 0.1 s) are left out of the measure, on both sides, since the residual of smoothing is seen both before and after
  the step. A ΔPD with a spread below 0.01 mm is reported as 0 (R² of a signal that flat is noise). The test now uses
  3 s steps so that windows remain between the steps; with 1 s steps there are too few and the figures are NaN. A flat
  pupil still gives R² above 0.8. The 0.1 limit is unchanged.
- **Status:** fixed in 2.0.

### 51. HRV from the Shimmer's ECG has been compared with NeuroKit2 on one recording, not with a clinical reference

- **Where:** `cwtool/hrv.py`, `docs/processing/hrv.md`.
- **Compared (13 October 2026):** a 5-minute recording at rest (one person, torso electrodes, 256 Hz, lead II, 56 lost
  Bluetooth packets bridged) analysed by `cwtool.hrv` and by NeuroKit2 0.2.13 (`ecg_peaks`, `hrv_time`,
  `hrv_frequency`, `hrv_nonlinear`). The first version of `cwtool.hrv` had its own detector with a threshold on the
  squared slope; it missed 9 of 297 beats, the ones half as tall as the tallest (breathing changes the height of the
  R wave), and gave SDNN 82 ms and RMSSD 52 ms where NeuroKit2's beats gave 95 and 74. The detection now uses
  NeuroKit2's `neurokit` method (with an amplitude check against T waves) and finds 296 of its 297 beats, within
  1.1 ± 1.2 ms. The remaining differences: NeuroKit2's list has the movement artefact of the first seconds (an interval
  swing of 900 ms), which `cwtool.hrv` marks as untrusted; leaving the first 8 s out of NeuroKit2's beats gives SDNN
  83.4 and RMSSD 52.1 ms, against 83.8 and 51.7 for `cwtool.hrv`. On the same beats the measures agree (SDNN, RMSSD,
  pNN50, SD1 to the rounding), except SD2 (116 against 124 ms, other definition) and LF and HF (5 to 12 %, other
  Welch settings and detrending). NeuroKit2's Kubios correction (`signal_fixpeaks`) did not remove the artefact.
- **Review against Pham et al. (2021, Sensors 21(12):3998), the NeuroKit2 HRV review and tutorial (13 October 2026):**
  our preprocessing and detection match the tutorial's (`ecg_clean`, then `ecg_peaks`, default methods) and the
  measures follow it. Changed after the review: windows of 10 to 30 s are accepted for RMSSD (the first version said
  everything under 60 s was rough), the spectrum needs 1 minute instead of 2 (LF is flagged below 2), and CV, MAD,
  pNN20, SD1/SD2, normalised LF and HF and LnHF are reported (the paper asks for absolute and normalised forms). Added
  to the docs: HF follows breathing, LF is not a sympathetic index, LF/HF is not a sympathovagal balance, absolute
  spectral values depend on the method, and the change from a baseline is what carries information. Not adopted: VLF,
  ULF, geometric, entropy, fractal and time-frequency measures (they need long recordings), and RSA from a respiration
  signal (the unit's respiration channel is not recorded).
- **Check against the literature (13 October 2026), from Shaffer & Ginsberg 2017 (Front Public Health 5:258), Laborde et
  al. 2017 (Front Psychol 8:213), Pham et al. 2021, Brennan et al. 2001 and the Kubios descriptions found in other papers;
  the 1996 Task Force text itself could not be opened (HTTP 403), so what is attributed to it is as these papers quote it.**
  Matches: the bands (LF 0.04–0.15, HF 0.15–0.40 Hz); at least 1 minute for HF and 2 for LF (the Task Force's standard
  short-term recording is 5 minutes); RMSSD as the preferred vagal measure over pNN50, with windows of 10 s upward proposed
  and little gain beyond 120 s; HF follows breathing at 9–24 breaths a minute; LF is not a sympathetic index and LF/HF is not
  a sympathovagal balance; SD1 = RMSSD/√2 and SD2 = √(2 SDNN² − SD1²) (so SD1 repeats RMSSD, as the docs say); normal units
  as LF/(LF+HF); the interval series resampled at 4 Hz with a cubic spline and Welch's method (as in Kubios, NeuroKit2 and
  pyHRV); baseline against task change as the quantity of interest; breathing not corrected for but to be controlled or
  recorded; the local-median judgement of intervals is the principle of Kubios's threshold correction. Differences, none of
  them an error: (1) Welch segments are 64 s where Kubios (older report) used 256 s, so LF is coarse (2.6 bins above 0.04 Hz),
  which is why LF is only called usable from 2 minutes, and absolute spectral values are not comparable with other tools;
  (2) Laborde et al. prefer an autoregressive estimate for HF; (3) Task Force normal units divide by total power minus VLF,
  which equals LF+HF when VLF is the rest; (4) sampling rate: the Task Force's minimum is 200 Hz, 125 Hz suffices when RSA is
  normal and 500 Hz is advised when it is weak (Laborde et al.), the tool asks for 200 Hz or more and recommends 256; (5)
  intervals that are not trusted are left out of the time-domain measures and bridged in the spectrum, where Kubios corrects
  (interpolates) the flagged beats; a thesis found deletion best for badly corrupted series and interpolation for lightly
  corrupted ones; (6) our limits (30 % from the local median of 11, 0.25–2.5 s) were chosen on my recordings, not taken from a
  standard; the commonly quoted 20 % rule and Kubios's 0.15–0.45 s thresholds were not verified in their sources, so the
  claim is only the shared principle; (7) Laborde et al. advise not to rely on automatic correction alone and to inspect the ECG:
  the app draws the beats (green circles, red crosses for untrusted intervals) for that, and the first-version `weak ECG`
  note flags a poor signal.
- **Interpolating the untrusted intervals was tried and not adopted (14 October 2026).** The 205 s stretch (5–210 s) of a
  recording at rest (256 Hz, 213 beats, 210 trusted intervals; SDNN 68.9, RMSSD 47.6, pNN50 22.7 %) was taken as the truth;
  200 random sets of healthy intervals were flagged as untrusted (they keep their true value, the estimate must not see it)
  at 2, 5 and 10 % in runs of 1 to 3, and the measures were made with the intervals left out and with them replaced by
  monotone cubic interpolation, as Kubios does. Median bias against the truth, in %: at 2 %, RMSSD +0.7 left out and −1.4
  interpolated, SDNN +0.2 and −0.3, pNN50 −0.4 and −3.5; at 5 %, RMSSD +1.4 and −2.3, SDNN +0.3 and −0.5, pNN50 +0.2 and
  −7.7. Interpolation does not improve the median accuracy: an interpolated value is smoother than the heart, so RMSSD
  and pNN50 read low (pNN50 by about 8 % at 5 % replaced), which is what Kubios warns about; leaving the intervals out
  biases them less. It narrows the spread of RMSSD at 5 % (5th to 95th percentile −9.7 to −1.5 against −18.6 to +3.1,
  when the interval left out happens to be one of the few large successive differences of the series). The test is
  lenient (it flags healthy intervals; real artefacts are missed or extra beats with wrong values) and covers one
  recording of one person. The same recording has 4 real untrusted intervals (1.6 %: Bluetooth losses and a movement
  artefact) and the two ways differ by less than 0.5 ms in RMSSD. The code therefore still leaves untrusted intervals out
  of the time-domain measures; the spectrum interpolates its interval series anyway.
- **Not done:** a clinical ECG with annotated beats or Kubios as a second reference; a recording with a task and
  movement (the artefact handling beyond the first seconds is untested); one lead only; untrusted intervals are left
  out, not repaired; the thresholds of the trust rule (30 % of the local median) are plausible values, not tuned.
- **Proposal:** compare against annotated beats (a public database such as MIT-BIH, resampled to 256 Hz) and run a
  recording with a task; add the ECG and the detected beats as a plot in the app so the detection can be checked by
  eye.
- **Status:** open (needs data).

### 52. The Varjo pupil stops at a ratio of 0.5 in one recording, and not in another

- **Where:** `cwtool/devices/varjo.py` (`ceiling_found`, `CEILING_RATIO`), `cwtool/quality.py`, `cwtool/photometry.py`,
  `cwtool/fit.py`.
- **Seen (10 November 2026):** one VR run (a 26-minute recording with the full calibration, one participant). In both eyes the
  pupil/iris ratio rises normally to 0.48, ends at 0.50 and has almost nothing above 0.52 (left eye: 5 samples between 0.52
  and 0.54 against 3000 in the bin below; right eye: 45 against 2000). In mm, with the fixed 12 mm iris, the values pile up
  at 5.8 to 6.0 mm and end near 6.2. It is 0.8 % (left) and 1.3 % (right) of all samples, 2 to 3 % in the calibration, and all
  of it in 4 of the 34 steps (the black ones, which follow bright steps and last 8 s), where the model expects 6.9 mm. A
  September 2026 sample reached 6.4 to 7.7 mm (ratios 0.52 to 0.62), so the cap is not universal.
- **Now:** the reader looks for the pile-up and the cliff in each recording and only then marks the samples at or above 0.49
  as at the ceiling; the quality report and the notes say how many; the light response fit and the dynamics fit take a step
  that ended at the ceiling as a lower bound (the model is only required to be at least as large as measured there);
  `<name>_cw.csv` has an `at_tracker_ceiling` column. On a synthetic staircase whose dark steps are clipped at 5 mm, one capped
  step moves the fitted sensitivity from 3.0 (true) to 5.9 when taken as measured, and to 3.3 as a lower bound. On the real
  recording the fit does not change: the fitted model already predicts at least the capped value there, so the ceiling
  was not what limited the fit (the ΔPD of the session, whose pupil stays between 2 and 5.5 mm, is unaffected).
- **Not known:** whether the cap is the tracker's, Varjo Base's or the pupil model's; why it is absent in the September
  sample (a Varjo Base version, the participant, the lighting); whether it is exactly 0.5 for every eye and participant. The
  detection thresholds (0.47 to 0.52 against 0.52 to 0.62) come from these two recordings.
- **Proposal:** look for it in every new Varjo recording; ask Varjo; give the calibration a dim lowest level instead of black,
  so that the pupil stays below the ceiling (see the calibration redesign).
- **Status:** open (needs data).

### 53. The Varjo's pupil in mm is the ratio times a constant iris

- **Where:** `cwtool/devices/varjo.py` (`assumed_iris`), `cwtool/pipeline.py` (`iris_factor`), `Parameters.iris_diameter`.
- **Seen (10 November 2026):** in the same recording the iris columns hold one value (12.05 mm left, 12.02 mm right) and the
  pupil in mm equals the ratio times it exactly. So the absolute pupil is as accurate as the participant's iris is
  close to 12 mm (the spread of the population's horizontal visible iris diameter is about ±10 %, with the direction
  unknown for any participant), and the iris cannot be used to see the headset slip.
- **Now:** a participant parameter `iris_diameter` (mm, 0 = not measured) rescales the pupil by it divided by the assumed iris,
  for a device that gives the assumed iris (the Varjo, when its iris column is constant). It changes the amplitude of the
  pupil, not its offset (the alignment re-centres it), so it also changes the fitted sensitivity. Not checked: a measured
  iris against the tracker's pupil on a real participant, or the method of measuring the iris (ruler or photograph).
- **Proposal:** measure the iris of each participant in the protocol; compare the Varjo pupil with a second device (the Neon)
  on the same participant to see whether the scale of 12 mm is too large or too small.
- **Status:** open (needs data).

### 54. The Varjo video shows the picture 0.34 s before the presenter's log says it changed

- **Where:** `cwtool/alignment.py`, `docs/processing/log-alignment.md`.
- **Seen (10 November 2026):** on the first VR run of the validation task, in 156 of the 185 logged changes of the picture
  (the others had no clear change in the video) the video changes 0.338 s before the logged onset: the calibration part (31 changes)
  0.338 s with a spread of 4 ms, the 25 minutes of session (75 changes) 0.338 s with a spread of 7 ms, no drift (below 0.1 ms per
  minute). The fitted pupil latency, measured against the video, is 0.23 s (14 constriction onsets, median 0.27 s), which is
  physiological, so the video and the pupil agree with each other and it is the log that is late. The page's own clock drifted by
  14 ms against the computer's wall clock over the run (`page_vs_wall_ms`), which does not explain it.
- **Now:** the offset is measured from the changes of the picture in each recording and the log's clock is moved onto the
  video's (Varjo only; a switch in the window, `--no-align-log` on the command line); the offset and its uncertainty are in the
  export.
- **Not known:** the cause (the Varjo's conversion of its timestamps to Unix time, the capture's start, or the time the page logs);
  whether it is the same on other runs, headsets and computers; whether the logger's sensor files, written on the computer's clock,
  need the same shift (they are moved with the log's clock, which assumes that the logger and the presenter share the computer).
- **Proposal:** measure it on every Varjo run (it costs nothing); a full-field flash at the start and the end of the task would give
  an unambiguous check; find the cause with a photodiode or a second camera on the headset display.
- **Status:** open (needs data).

### 55. The light response fit depends on where the sequence is placed, because of the black steps

- **Where:** `cwtool/photometry.py` (`step_levels`, `fit_light_response`), the full calibration sequence (13 of its 34 steps are
  black and last 8 s).
- **Seen (11 November 2026):** on the first VR run, with the log aligned to the video (issue 54) the sequence starts at 16.16 s
  instead of 16.50 s, and the fitted sensitivity goes from 3.75 to 28 (gains 0.22, 0.02, 2.76). Moving the start in steps of 0.1 s
  shows a jump between 16.16 and 16.30 s (sensitivity 28 and 4.9). Placed 0.34 s late, the colour window of each black step
  took in the start of the next, brighter step, so the model expected about 5.4 mm for "black", which happened to match the
  pupil; placed correctly, black is black, the model expects 6.9 mm, and the pupil reaches 5.3 to 5.9 mm in 8 s (it is still
  dilating, and four steps are at the tracker's ceiling, issue 52). The fit closes the gap by raising the sensitivity, which also
  raises the effective black. The misplacement was hiding this.
- **Tried:** taking the steps that are still dilating as lower bounds (as the ceiling steps): sensitivity 18, still driven by the
  dim colour steps after black, which are more constricted than their luminance predicts (Blue 64: 3.96 mm against 5.2). Leaving
  the black steps out: sensitivity 4.9 (4.1 to 5.9), gains 1.13, 0.12, 1.75, and the 21 steps fit to 0.26 mm (0.70 with them). In all
  variants (sensitivity 3.6 to 28) the session's ΔPD is the same: RMS 0.45 to 0.49 mm, replicate block SD 0.23 to 0.26 mm, light
  left 3 to 6 %. So the sensitivity is not determined by this sequence, and it is not what limits ΔPD in the session.
- **Not known:** whether the low weight of green (0.02 to 0.12 in every variant) is the eye or the display's primaries (no
  photometry of the headset per channel).
- **Now (11 November 2026):** the calibration is fitted as one time course (`cwtool/calfit.py`), for every device: sensitivity,
  colour weights (display) or offset (lux sensor), latency and time constants together, so a step that has not settled is part of
  the curve. On the run it no longer moves with the start (sensitivity 3.40 at the aligned start and 3.40 at +0.3 s, with the
  colour weights; 2.94 and 2.96 without), the dilation τ is 9.5 s, and the session's ΔPD is as good as the best before (RMS 0.48 mm,
  replicate blocks 0.26 mm apart). With the transient free it went wrong (transient 1 mm, dilation τ 28 s, replicate blocks 0.41 mm
  apart), so the transient is opt-in. On synthetic data (dilation τ 10 s on 10 s steps) the time course gives a sensitivity of
  2.98 (true 3.0), the step levels 3.75. The step-level fits remain in the library and are not used by the app.
- **Display photometry:** not needed for ΔPD and not asked of the user: the fit's values are effective for the headset model and
  its settings (a dimmer display and a less sensitive participant are the same fit, as are the display's primaries and the
  eye's colour weighting). The set-up checklist no longer counts the nominal values as missing.
- **Proposal:** learn the device's effective values from the validation participants (the median colour weights, gamma and black)
  and ship them as the device's profile, so that a new participant's calibration fits only one or two values; report the spread
  of ΔPD over the plausible display values; a calibration sequence without black (a dim lowest level), with long holds only where
  the pupil dilates, and a short grey anchor in every recording.
- **Status:** partly fixed (the fit); the sequence and the device profile are open.

### 56. The session's dark stretches were under-corrected: one dilation time constant is too slow after moderate light

- **Where:** `cwtool/model.py` (`attack_release`), `Parameters.dilation_fast_share`, `Parameters.dilation_fast`.
- **Seen (11 November 2026):** on the first VR run, with the calibration fitted (one dilation time constant, 9.6 s), the
  pupil in the session was larger than the model wherever the light was low: night scene +0.95 mm, uniform grey steps below
  0.5 cd/m² +0.78 mm, overcast scene +0.41 mm, bright conditions about 0. In a dark segment the gap grew from +0.2 mm at 0.5 s
  to +0.9 mm at 3 s and stayed: the pupil re-dilated much faster than the model. In the calibration it did not (its black steps
  follow very bright ones, after which the pupil stays small for seconds), so the fit took the slow time constant. Part of the
  gap is the task: in the dark the n-back blocks were +0.96 mm above the model and the rests +0.49 mm (in dim light +0.31 and
  -0.12), so the load added about 0.45 mm at both light levels, which ΔPD should keep.
- **Now:** the dilation has a fast part (60 %, 1 s, fixed) and a slow part (`attack`, fitted, up to 120 s in the calibration
  fit). On the run: the dark gap +0.79 → +0.35 mm, the session's ΔPD RMS 0.476 → 0.447 mm, replicate blocks 0.26 → 0.23 mm apart,
  light left 5 → 2 %, the calibration's fit error 0.640 → 0.613 mm; the slow part settles at 76 s. Moving the sequence by 0.3 s
  changes nothing. The effective sensitivity becomes 8 to 10 (3.4 with one time constant): the slow part now carries the long
  memory of bright light. Old parameter files are read with one time constant (`dilation_fast_share` 0).
- **Tried:** fitting the two parts freely: the slow one ran to its limit and the sensitivity to 27 (share 0.8); not
  determined by this calibration.
- **Not known:** the share and the fast time constant (60 % and 1 s are the best of a small grid on one recording); whether
  the slow part is better described by the preceding bright and blue light (the post-illumination response), which would be
  more faithful; what remains of the dark gap (+0.35 mm, part of it the task).
- **Proposal:** dark steps after moderate light in the calibration, so that the two parts can be separated; the share and the
  fast time constant from the validation participants (population values); a model of the slow part driven by the preceding
  light.
- **Status:** open (the values need data).

### 57. The calibration sequence redesigned for the time-course fit

- **Where:** `cwtool/calibration.py` (`TIME_COURSE`), `docs/calibration-tool/index.html` (its default preset), the validation
  task's `src/calibration.js`.
- **Why (11 November 2026):** the full calibration's 13 black steps never settled in 8 s and reached the Varjo's ceiling
  (issues 52, 55); every dark step followed a bright one, so the dilation was measured only after bright light (issue 56);
  each colour came after a black reset; regular 8 s steps were anticipated (three constrictions before the change).
- **Now:** the time-course calibration (30 steps, 281 s): eight greys from 12 to 255, no black; dimming after moderate light
  (Gray 128 → 24, Gray 96 → 12) and after bright light (Gray 255 → 24, Blue 255 → 12), each probe linked to its context so it
  works in any participant's order; colours at 128 and 255 after a grey of the same luminance; two repeats; lengths 6 to 20 s.
  The presenter's JavaScript and cwtool give the same order (checked for a participant). The fit can free the two parts of
  the dilation (`fit_dilation_parts`). On the first run (old sequence) freeing them gave a fast share of 0.42 and a slow τ of
  41 s, the best calibration fit (0.571 mm) but a worse session (dark gap +0.67 mm against +0.35 with 0.6 fixed): the old
  sequence measures the dilation after bright light only. On a synthetic participant whose dilation does not depend on the
  preceding light both sequences recover the parts exactly, so the difference can only show on real pupils.
- **Not known:** whether the new sequence separates the two parts on real recordings; whether Gray 12 keeps the pupil below the
  Varjo's ceiling for every participant; the colour weights from equal-luminance changes against those from black resets.
- **Proposal:** record the next participants with it, fit with and without the parts free, and compare the session's dark gap.
- **The only sequence (24 November 2026):** the full calibration, the 20-step staircase and the presenter's other presets
  and generator were removed from cwtool, the presenter and the validation task. Recordings made with them are analysed
  from their run files. The tests keep a 20-step staircase of their own as a synthetic sequence.
- **Status:** open (needs data).

### 58. The AS7341 spectral sensor is logged but not calibrated or used by the analysis

- **Where:** `cwtool/logger/sources/spectral.py`, `Lux Sensor/Arduino Nano/AS7341_spectral_nano`
  ([AS7341 spectral sensor](hardware/spectral-sensor.md)).
- **Why (13 November 2026):** an AS7341 on an Arduino Nano was added as a sensor of the logger. It could tell the
  pupil's effective light better than the TSL2591's lux: the same lux of blue and of red light do not constrict the pupil
  alike (issue 56's blue steps), and the melanopic content of the light is what the slow part of the response follows.
- **Now:** the logger saves the eight bands, clear and NIR in AMS's basic counts (raw / (gain × integration ms)), the
  gain, the integration time and a saturation flag, stamped by the board's clock mapped onto the computer's. The app
  shows and exports the file like the Shimmer's. Since 24 November 2026 a glasses recording without a TSL2591 log
  takes its lux from the AS7341's bands, with the datasheet matrix below (`cwtool/spectral.py`).
- **Not known:** the sensor's responsivity per band (counts per µW/cm²) for this unit, so the counts are not irradiance,
  lux or luminance; the actual gain ratios (nominally 2×, the datasheet allows a few percent), which matter because the
  firmware changes the gain automatically; the angular response in the housing (the TSL2591's field correction, 2.2, does
  not carry over); the two integrations of a spectrum are 50 ms apart, so a fast change of light can fall between them.
  Run on the real board (a CH340 Nano clone, old bootloader) on 13 November 2026: 30 s indoors gave 224 spectra at
  7.52 Hz (133 ± 0.5 ms), gain 256×, no saturation; the gain steps and the clock over a long recording were not checked.
- **Proposal:** calibrate against a spectroradiometer (or a reference lux meter under several sources) to a matrix from
  the ten channels to photopic illuminance and the α-opic (melanopic) irradiances; check the gain ratios by measuring a
  steady light at every gain; then offer the photopic and melanopic estimates to the luminance model next to the lux.
- **The screen as a reference (24 November 2026):** the two runs on the 27" screen (issue 60, firmware 1, 512× and 50 ms
  throughout) checked against the run file's colours, medians of each step from 2 s after its onset. **Additive:** Red
  255 + Green 255 + Blue 255 gives Gray 255 within 2–4 % in F2–F8 and clear (F1 0.85–0.94 at a few counts; NIR 1.08 and
  1.53, the eye camera's infrared of issue 60). **Linear:** the peak-V estimate follows Y across the gray steps within
  1–6 % from Gray 60 up in the first run and from Gray 96 up in the second; below that the first run reads low (0.22× at
  Gray 12) and the second high (1.1–1.3× at Gray 33–76, 1.9× at Gray 12), the quantisation of 0–2 counts per band
  (issue 65) and in the second run a floor that the infrared may explain. **Peak V(λ) weighting** (the bands weighted by V(λ) at their peaks, scaled to
  white) reads Red 255 at 1.57×, Green 255 at 0.85× and Blue 255 at 0.73–0.78× of their sRGB Y, the same in both runs.
  **Correction from the screen alone:** the smallest per-band change of those weights that reproduces the three
  primaries' Y exists, but it is not determined: the two runs give different factors (F4 1.6× in one, 0.6× in the
  other), since a screen offers only three independent spectra (its primaries) for eight bands, and its half levels and
  grays are the same spectra scaled. So a screen can check a calibration, or fit at most three parameters of one (for
  example the scales of an X, Y, Z matrix), not calibrate the bands. It also assumes the screen reproduces sRGB (this one
  through Safari's colour management, not measured), and says nothing of melanopic content beyond what the primaries'
  spectra would.
- **Options, without photometry in the software:**
  1. **Checks needing no reference**, on the board: the gain ratios (a steady light at every gain), the integration
     linearity (50, 100, 200 ms), the dark counts (covered), the dome's angular response (turning the sensor before a
     small lamp), and how much of the clear channel the NIR channel predicts (to remove an eye tracker's infrared).
  2. **The datasheet's typical responsivities:** a matrix from the eight bands to X, Y, Z and melanopic irradiance by
     least squares over a set of spectra (CIE illuminants, LEDs, display primaries), as AMS's application notes do. Needs
     the curves (not in the repository); unit-to-unit spread and the dome's transmission not corrected.
  3. **The screen to check or rescale 2**, as above, from runs already recorded.
  4. **A reference instrument once per sensor build** (a one-off hardware calibration, not needed to run the software):
     a photopic lux meter under several broadband sources for the scale and the photopic weights; a spectroradiometer for
     the full matrix and the melanopic weights.
  5. **The TSL2591 under the same dome:** a common scale only; it is not photopic (Red 1.48×, Green 0.74×, Blue 1.43× of
     their luminance-matched grays in this run), so not a spectral reference.
  6. **The pupil as the detector:** fit a melanopic share next to the photopic signal on the calibration. Not
     identifiable with the present sequence (issue 60: pair changes of 0.1–0.2 mm against 0.15 mm of noise); it would
     need pairs matched in photopic luminance and differing in melanopic content, which need 2 or 4 to be designed.
- **The datasheet's curves, and how much a calibration absorbs the differences between units (24 November 2026):** the
  curves of DS000504 v3-00, Figure 18 and Figure 19 ("measured spectral responsivity relative to F8", 256×, with a diffuser),
  taken from the PDF's vector paths. Their peaks and widths match the datasheet's tables within 1–4 nm.
  The datasheet gives each band's centre as typ ± 10 nm (min–max) and the responsivities as typical only. A simulation,
  from 380 to 780 nm, against the CIE V(λ) and the CIE S 026 melanopic curve:
  - **Spectra:** blackbodies of 1800–10 000 K, phosphor white LEDs, mixes of display primaries, single coloured LEDs,
    three-band fluorescents, and tilted blackbodies; 3000 spectra to fit the matrix and 3000 others to test it.
  - **Units:** units differing from the typical one by a centre shift of σ 3.3 nm (the ±10 nm as 3σ), a width change of
    σ 5 % and a gain change of σ 10 % per band, 200 units.
  - **Errors:** relative to the target, with the error floored at 5 % of a flat spectrum's, after removing a common
    scale (the participant's sensitivity absorbs it).
  - **Results** (RMS, 95th percentile):

    | | photopic | melanopic |
    |---|---|---|
    | the typical unit with its own matrix (the eight bands' limit) | 5 %, 10 % | 13 %, 19 % |
    | another unit, the same generic matrix | 9 %, 19 % | 23 %, 40 % |
    | per-band gains set from one white light | 8 %, 17 % | 20 %, 35 % |
    | the matrix rescaled from a screen's R, G, B and white (with their spectra known for melanopic) | 8 %, 17 % | 17 %, 30 % |
    | a lux meter under 6 lights, the 8 weights refitted | 13 %, 15 % (overfits) | not measurable |
    | the unit's own curves measured | 6 %, 14 % | 14 %, 22 % |

  - **Peak shifts dominate.** A per-band gain correction (one white source) removes little, since the units differ mostly
    in where their bands sit, which only measuring the curves corrects. Half of the photopic error and most of the
    melanopic error remain without measuring them.
  - **Worst case, ±10 nm as 1σ:** the generic matrix gives 19 % and 40 % RMS, against 11 % and 16 % with the unit's
    own curves.
  - **The clear channel added:** the bands' limit falls to 3 % and 5 %, but the generic matrix then gets worse on
    another unit (10 % and 33 %), since it leans on differences between the clear and the bands. So the clear channel is
    worth using only with a unit's own curves.
  - **The largest errors** (up to 1.3× photopic and 3× melanopic) are single narrow LEDs that fall between bands.
  - **For a screen,** whose light is always a mix of its three primaries, rescaling to its primaries is exact for that
    screen. The data show it adds within 2–4 %, as noted above. A screen or headset can therefore be calibrated by
    itself, but only for photopic luminance unless its primaries' spectra are known.
  - **So:** the datasheet's curves give the photopic light within about 10 % RMS and the melanopic within about 25 %
    on a unit that has not been measured. That is enough for photopic use and too rough for the melanopic question of
    issue 60.
  - **Files:** the curves are in `docs/hardware/data/as7341_responsivity.csv`; the simulation scripts are kept outside
    the repository.
- **The datasheet matrix in use (24 November 2026):** the photopic weights are fitted by `tools/as7341_weights.py`,
  with the bands scaled to the datasheet's typical counts under its test light, so the estimate is in lux. They are
  used when a glasses recording has no TSL2591 log; with both, the parameter `light_sensor` chooses (TSL2591 by
  default). On the 22 November
  screen runs (both sensors under their domes) the estimate read 0.92× the TSL2591's lux, and 0.31× it in the run
  with the TSL2591 bare (its dome passes 1/3.0). Against the luminance-matched grays the estimate read red 1.21×,
  green 0.92× and blue 0.70×, where the TSL2591 read 1.48×, 0.74× and 1.43×.
- **Status:** open (needs a calibration).

### 59. VR presenters: the WebXR Layers path is not shown by a Quest 3 over Link

- **Where:** `docs/calibration-tool/index.html` (`setXrSession`, `countView`), the validation task's `src/xrcompat.js`.
- **Why (13 November 2026):** reported by a colleague with a Quest 3 over Link (cable), Windows, Chrome. *Start run in VR*
  left the headset dark with "this page is not responding", while the run went on for its whole length, took the trigger
  and saved a complete file. The WebXR sample "Immersive VR Session" worked in the same setup. Removing
  `XRWebGLBinding.prototype.createProjectionLayer` in the console before starting made the colours appear: three.js then
  draws into the classic `XRWebGLLayer` and not into a WebXR Layers projection layer.
- **Now:** both presenters hide that function while three.js starts the session (the only moment it looks for it) and put
  it back, so the classic layer is used; a *Compatible rendering* box, on by default, switches this off. The run file and
  `session.json` name the layer. Frames in which the session's view was not "visible" or had no head pose are counted, and
  a warning is given when that is most of them.
- **Not known:** whether the Varjo XR-4 shows the classic layer as it showed the projection layer (the 10 November run
  used the projection layer; not rerun since); whether the counts differ from normal in the failing Quest setup, since
  there the frames kept arriving, so the warning may not fire for it; why the projection layer is not shown.
- **Proposal:** run the calibration on the Varjo with the box on and compare the frame statistics with the earlier run; ask
  for one Quest run with the box off, to see what its file counts.
- **Second report (14 November 2026), with the classic layer:** still no picture on the Quest. The console shows, until
  Chrome stops reporting, `WebGL: INVALID_FRAMEBUFFER_OPERATION: clear` / `drawElements: Cannot render to a XRWebGLLayer
  framebuffer outside of an XRSession animation frame callback`. **Cause found in the presenter:** it set three.js's
  animation loop after the session had started. three.js then runs the loop on the page's own frames as well as on the
  headset's (`setAnimationLoop` restarts the page's loop, which only the session's start stops), so every page frame drew
  into the headset's layer outside a headset frame and was refused, and the run was timed by the page's frames, which is
  why it ran to the end and saved a file with the headset dark. The validation task sets its loop before the session and
  draws only while presenting, so it does not have this fault. **Now:** the calibration presenter's loop acts only on
  headset frames (those that bring an `XRFrame`), and a session that has delivered no frame 5 s after it started is ended
  with a message. Whether the headset frames themselves arrive on the Quest over Link is not known: if they do not, the
  run now stops at 5 s and says so; the projection layer may then not have been the cause of the first report either.
- **Retry (14 November 2026), with the fix published:** the calibration works on the Quest 3 over wireless Link (Air
  Link). Not yet tried over the USB cable, the setup of both reports.
- **Status:** open (needs the Quest over the USB cable, and the Varjo test).

### 60. Lux and spectral sensors behind a PTFE dome diffuser: the 2.2 factor no longer holds

- **Where:** `Parameters.lux_solid_angle` (2.2), `lux.average_luminance`,
  [lux sensor, calibration](hardware/lux-sensor.md#calibration); the AS7341 ([open issue 58](#58-the-as7341-spectral-sensor-is-logged-but-not-calibrated-or-used-by-the-analysis)).
- **Why (13 November 2026):** both the TSL2591 and the AS7341 now sit behind a PTFE (teflon) dome diffuser. The 2.2 that
  turns lux into the average luminance of the field was computed for the bare TSL2591 at the bottom of the printed
  funnel: a near-cosine response limited to a 55° half-angle. A dome changes both terms: it attenuates (the PTFE's
  transmission depends on its thickness) and it widens and flattens the angular response, up to beyond 90° from the
  axis. The factor is then unknown, and it is no longer the same for the two sensors unless their domes are alike.
- **Consequences:** a wrong factor scales the luminance by a constant. The participant's light sensitivity, fitted by
  the calibration, absorbs a constant scale, so calibrated recordings are affected little; recordings analysed without a
  calibration are not. The sensor now sees a wider field than the scene camera (about 84° × 68° for the Neon, issue 33),
  while distributing the sensor's average with the video (L = avg · rL(gaze) / rL(frame)) assumes they see the same view.
- **Good for the AS7341:** its interference filters shift with the angle of incidence; AMS recommends a diffuser to keep
  that angle small, so the spectral ratios are more trustworthy with the dome. With the same diffuser on both sensors, the
  AS7341 can be scaled to the TSL2591's lux recording by recording without other instruments.
- **Proposal (no photometry needed):** measure the factor relative to the old housing: a steady, wide scene, the reading
  with and without the dome a few times in the same position; Ω_dome = 2.2 × (lux without / lux with) for the field the
  funnel saw. Then set `lux_solid_angle` per sensor build, and record the build in the session.
- **With and without the dome on a screen (22 November 2026):** two runs of the time-course calibration (seed 2,
  30 light steps) on a 27" screen at 45 cm, recorded with a Pupil Core, the TSL2591 with its dome in the first run and
  without it in the second, the AS7341 under its dome in both (`recordings/2026_11_22/Sensor comparation`). Medians of
  each step from 2 s after its onset:
  - **Attenuation:** white read 7.37 lx with the dome and 22.34 lx without; the slopes of lux against the screen's Y
    (gray steps) are 7.39 and 22.12, so the dome passes **1/3.0** of this field. The AS7341 read white the same in both
    runs (clear 0.0206 and 0.0192), so the screen and the head barely moved. The ratio is for a screen that fills about
    67° × 40° around the axis, not for a wide scene, so it is not yet Ω_dome.
  - **Linearity:** both are proportional to Y above about Y = 0.05 (R² 0.9988 with the dome, 0.9995 without). **With
    the dome the TSL2591 loses the dark end:** Gray 24, 33 and 40 (Y 0.009 to 0.021) all read 0.16 lx, Gray 12 0.05 lx;
    without it they read 0.22, 0.37, 0.68 and 0.08 lx, proportional to Y down to Gray 12.
  - **Spectrum:** the TSL2591's response is not photopic, with or without the dome: Red at 1.5× its luminance-matched
    gray, Green at 0.7–0.8×, Blue at 1.4–1.5× where a rough V(λ) weighting of the AS7341's bands gives 0.7×. Red also
    reads 1.5× on the AS7341, so the screen's red is likely brighter than the run file's sRGB Y says.
  - **The AS7341 at this light:** the gain stayed at its maximum (512×) with 50 ms integrations in every light step,
    leaving about 8 counts in the clear channel at Gray 12 and 0–1 in the spectral bands, so its dim steps are
    quantised (issue 58). In the second run its NIR channel rose from 0 to 0.0005 at Gray 12 and the clear channel's
    floor to 6 % of white, while the TSL2591 did not change: extra infrared. The eye camera was adjusted between the
    runs; the NIR floor appears then (about 640 s into the session) and stays, steady, until the end of the second run,
    so it is most likely the Pupil Core's eye-camera illuminators (850 nm) shining onto the sensor. A sensor mounted on
    an eye tracker can see that tracker's infrared: the NIR channel shows it, and the AS7341's clear channel must not be
    used as the light without removing it. No saturation in either run.
  - **Its timestamps were early** by about 0.19 s: issue 62.
  - **Which signal the pupil follows (22 November 2026):** the two Pupil Core sessions (001 with the dome, 002
    without) were fitted on the calibration (time course, dynamics and dilation parts free, sensor only:
    `lux_use_video` off) with three luminance signals in turn: the TSL2591's lux; the AS7341's bands weighted by V(λ) at
    their peaks; the same weighted by the melanopic sensitivity (CIE S 026) at their peaks. The AS7341 estimates were
    scaled to the TSL2591's white in each session; neither weighting corrects for the bands' own responsivity, so both
    are rough. Fit RMS / correlation: 001 TSL2591 0.43 mm / 0.52, photopic 0.49 / 0.28, melanopic 0.48 / 0.31 (both AS7341
    fits ran to the limits of the sensitivity and dilation τ); 002 0.49 / 0.52, 0.50 / 0.49, 0.48 / 0.54. All fits are
    poor, for reasons the sensors do not explain: the pupil was not adapted in the first 21 s (4–5 mm, rising, against
    2.5 mm later; the lead-in was 5 s), the screen's whole range moved the pupil only 0.25–0.39 mm per tenfold luminance
    (gray steps), and the constriction τ and the fast dilation share ran to their limits. **Matched pairs:** each
    colour step follows its luminance-matched gray, so the pupil's change across that change of colour says which
    signal the pupil follows (last 3 s of each step, turned into mm with the gray steps' slope). Over the 12 pairs the
    pupil got smaller at the colour by 0.12 mm on average (an order effect or a drift, as no signal predicts it); the
    changes correlate with the TSL2591's prediction at r 0.74, the photopic estimate's 0.37, the melanopic's 0.06 and the
    screen's Y (no change) 0.26. Blue constricted (−0.11 to −0.26 mm), as the melanopic weighting predicts, but red did
    too (−0.10 to −0.42 mm), which it does not. **So:** on this data the AS7341 does not beat the TSL2591; with
    pair changes of 0.1–0.2 mm against 0.15 mm of noise, and rough band weights, it does not show that it cannot either.
    A test of the spectral question needs brighter light (more pupil per decade), a long lead-in, repeated pairs, and
    the AS7341's bands calibrated (issue 58). Scripts and figures: kept outside the repository.
- **Decision (23 November 2026):** both sensors keep their domes, also for screens. The TSL2591's dark end under the
  dome was lost to its firmware's gain, not to the dome (issue 64); the AS7341 is to lengthen its integration in dim
  light (issue 65).
- **Status:** open (the wide-scene measurement for Ω_dome; how the dome is fitted, on the funnel or instead of it, not
  known yet; the firmware changes in issues 64 and 65).

### 61. Neon inside a Meta Quest: the luminance has to come from the Quest's own video

- **Where:** not supported yet; `cwtool/devices/neon.py` reads the Neon's data, the display route is the Varjo's
  (`cwtool/devices/varjo.py`, log-to-video alignment).
- **Why (14 November 2026):** a Neon in its Quest 3 frame (`frame_name` "Quest3 XR" in `info.json`) measures the pupil,
  but its scene camera does not see the headset's displays. What the eye sees is in the Quest's own video capture.
- **First sample (13 November, 30 s):** Neon Cloud export plus a Quest capture of the passthrough view (1920×1080, one
  eye's view, H.264 at a variable rate of about 30 fps, 18.8 s, no timestamps). The Quest names its captures
  `com.oculus.vrshell-YYYYMMDD-HHMMSS-0.mp4` with the start of the capture in local time: here 16:59:04–16:59:23,
  while the Neon recorded 17:00:15–17:00:45, so the two do not overlap unless the Quest's clock was over 52 s behind
  (not known). The name gives a coarse start (1 s); the calibration run is still needed for a precise one. The view is a steady desk: the mean luminance changes by 15 % over the clip, so it
  cannot be aligned to the pupil or test the luminance; it only shows the formats.
- **What it needs:** (1) the luminance from the capture as a display device's (relative, scaled by the participant's
  calibration fit, no photometry), from per-frame presentation times, not a constant rate; (2) the capture's clock:
  the VR calibration presenter's run file stamps every step in Unix time, so its steps found in the capture place the
  capture on that clock, as the Varjo's log alignment does; the Neon's clock is its phone's (NTP), so a few tens of ms
  between the two clocks are expected; (3) the gaze in the capture: Neon gives azimuth and elevation in its scene
  camera's frame, which in the Quest frame is fixed relative to the headset but not aligned with its view; until a
  point calibration in the headset gives that rotation, the whole-frame luminance (or a wide gaze weighting) is safer.
- **Two recordings (16 November 2026, Quest 3 + Neon in its frame, Cloud exports, the capture next to the export
  folder):** `DataCalibration_1`, the VR calibration presenter over Link, captured by `com.meta.pclinkservice.server`
  (1920×1080, 421 s, frames every 28–42 ms) with a 414 s Neon recording; `Passthrough_1`, 27 s of passthrough
  (`com.oculus.vrshell`) in a 35 s Neon recording. The names fit the Neon's times (capture from 11:29:13, Neon from
  11:29:14.97; capture from 11:38:07, Neon from 11:38:02.8), so the name is **the capture's start in local time**, to the
  second; the 13 November sample's capture really did not overlap its Neon recording. In the calibration capture the
  steps are clear (32 large changes of luminance between 95 and 410 s) and the pupil follows each bright step. On the
  clock from the name, the pupil's speed matches the capture's luminance changes best 1.3 s later (r 0.38, for a low-pass of
  0.2–0.8 s), against the 0.3 s or so of the light reflex: the name truncates the start to the second (up to 1 s) and
  the Quest's clock may differ from the phone's. So the name places the capture within about a second and the run file
  (or the fit) has to do the rest. The run file of that calibration was not with the data.
- **Next recording:** start the Quest capture and the Neon recording, run the time-course calibration in VR (keep the
  run file), then the task; stop both afterwards.
- **Now (17 November 2026):** the Neon reader has an XR route (`pupil_neon_xr`), taken when `info.json` names a headset
  frame or a Quest capture overlapping the recording lies in its folder or the one above. The capture is the scene
  video, its frames timed from the file; time zero is its start as named, read in the phone's zone (from the recording's
  name and UTC start); the luminance is the display's. The capture is aligned (`Recording.separate_video_clock`) from
  the presenter's run file when there is one, else from the pupil's response (the lag at which the pupil's speed follows
  the picture's changes, less an assumed 0.5 s latency); the pupil, events and sensors move onto the capture's clock.
  The gaze is placed by its direction, with the capture taken as looking straight ahead (110° × 78°). The route is shown
  as a coloured badge in the app (every reader now names its route) and written to the export. On `DataCalibration_1`
  the pupil's response placed the capture 0.80 ± 0.07 s before the name's time (45 changes); the calibration fit then
  brought the model within 0.24 mm of the pupil in its window (r 0.92, from 0.91 mm with the defaults) and the whole
  recording's ΔPD RMS from 1.07 to 0.38 mm.
- **The run file of `DataCalibration_1` (17 November 2026):** the run was the **full calibration** (34 steps, 291 s,
  `full-calibration-gray-rgb`), not the time-course one, which is why the latter matched poorly; with the full sequence,
  `locate` finds it at 117.85 s and the run file at 117.86 s. Aligned by the run file (27 steps, spread 19 ms), the
  capture leads by 2.297 s, against 0.80 s from the pupil's response; with the run file's offset the pupil responds
  before the light (fitted latency 0, window RMS 0.356 mm, r 0.81, whole-recording ΔPD 0.40 mm), with the pupil's 0.45 s
  latency, 0.244 mm, r 0.92, 0.38 mm. The presenter's computer (Windows, over Link) was 1.5 s ahead of the Neon's phone.
  Scanning the offset shows that only the sum of offset and latency is fixed by the light (about 1.25 s on the name's
  clock): the window RMS is the same from 0.4 to 1.3 s. **Now:** the pupil is placed by its response, the run file moves
  only what the computer wrote, and the clocks' difference is reported; with both clocks synced the two would agree. Whether the gaze lands where the participant looked (no calibration in the headset yet; a fixation target at the
  end of the calibration and an operator's x/y gaze offset are planned). The capture's field of view (nominal). Whether
  the capture's picture is what the displays showed (compression, and the Quest's own processing of passthrough).
- **Gaze check (17 November 2026):** both presenters (the calibration presenter and the validation task's calibration)
  now end the calibration with 18 s on the lead-in grey in which a dot with a white centre moves through 9 places, 2 s
  each; in VR the places are directions fixed to the head (±15° × ±12°), so they sit at fixed places in the headset's
  capture. The run file logs them (`phase` = `gaze`, `target_*` columns); cwtool reads them
  (`calibration.gaze_targets`) and leaves them out of the light sequence and of the log alignment. **Then** cwtool finds
  the dot in the video (each place's frames against the median of all places), compares it with the median gaze and
  reports the offset that moves the gaze onto the dots, the error before and after, and the places' spread
  (`cwtool.gazecheck`, [Gaze check](processing/gaze-check.md)); shown in the app, printed and exported, not applied. Tested
  on synthetic videos only. **And** the operator's gaze offset, per session: degrees right and down, filled from the check
  or by hand, saved with the recording (`cwtool_gaze_offset.json`) and applied when it is read (the video is then
  analysed again); `--gaze-offset` / `--save-gaze-offset` on the command line. Not yet tried on a real recording with the
  gaze check.
- **First try in a Quest (18 November 2026):** the gaze check ran; the operator found the targets slightly low-res
  and the dot moving too fast, and wanted a sound to call the participant's attention before it. Changed in both
  presenters: the VR drawing is multisampled (the dot's edges were aliased; the full field has no edges, so its light is
  unchanged) and the dot is smoother; 3 s per place by default (a setting in the calibration presenter, logged as
  `gaze_step_s`); a tone (880 Hz, 0.2 s) then 1 s of grey with no dot before the first place, logged as a `gaze` row with
  no target ("Gaze check cue (tone)") and in `gaze_cue`. The tone comes after the light steps, so the pupil's response to
  it does not touch the fits. That recording's analysis is still to do.
- **Second try, with the 3 s gaze check (23 November 2026, P01, Quest 3 over Link, full calibration with the gaze check):**
  Neon Cloud export (482 s), run file and capture (493 s, 1920×1080, 30 fps variable). The capture had been renamed to
  the run file's name (`calibration_run_P01_vr_20261123-091543.mp4`; its `OCULUS_ATTRIBUTION_ID` tag shows it is a Quest
  capture), so its start was not in the name. Analysed from a copy with the capture named back as a Link capture. Found:
  - **The tone is not in the capture's audio** (the presenter ran on the PC, the capture records the headset's sound), so
    it cannot place the capture.
  - **The Neon's `worn` flag is unreliable in the Quest frame:** 0 for 51 % of the samples, switching 457 times, with the
    eyelids open (median aperture 5.7 mm when 0, 5.3 mm when 1) and the same pupil sizes. cwtool drops `worn` = 0, so the
    pupil counted as tracked 39 % of the time; ignoring the flag (blinks still removed) leaves 4–6 % in gaps.
  - **The run file's alignment can lock a whole step off.** With a capture start 10.5 s from the name's (here: the name I
    gave), the coarse search (±5 s) does not reach it and settles 8.01 s away, where 22 of 34 changes still meet a change
    (the steps are 8 s long); the per-change offsets then agree (±5 ms), so nothing says it is wrong. Named within a
    second, it aligns on 30 changes: the capture runs 1.472 s before the run file's clock (the sequence's first step at
    148.34 s of the capture, the last at 431.38 s, as the run file's 283.01 s apart).
  - **The pupil's response did not place the capture** (r 0.02 within PUPIL_LAGS −2.5 to 3.5 s); searched from −3 to 6 s
    it finds −4.26 ± 0.13 s (60 changes), so the clocks' difference was outside the range.
  - **The gaze check gives the clocks' difference directly.** The Neon's gaze (azimuth, elevation, its own clock) follows
    the run file's targets with r 0.996 and 0.991 at a lag of 3.2 s; each of the 8 saccades crosses half-way 3.191 s
    (SD 0.017 s) after the run file's onset. Less a saccade latency of about 0.2 s, **the phone's clock was about 3.0 s
    ahead of the presenter PC's** (on 16 November the other way, 1.5 s). The capture then sits about 4.45 s before the
    pupil's clock, and the pupil's response (−4.26 s with an assumed 0.5 s latency) agrees with a latency of about 0.3 s.
    Unlike the light, the saccade's latency is short and steady, so the offset and the pupil's latency are no longer
    confounded.
  - **The gaze is accurate in the headset:** after a constant offset of 1.8° left and 2.3° up, the 9 places are 0.8° off
    (median), 3–4.6° at the two lower-left ones; the gains are 1.07 and 1.09.
  - **The capture's field of view is not 110° × 78°.** The 9 dots (head-fixed, ±15° × ±12°), found with contrast 81–94,
    fit a pinhole to within 1 px: square pixels, focal length 1159 px, the head's straight ahead at (979, 420) px, i.e.
    **79° × 50°**, 20° above and 30° below the straight ahead. With 110° × 78° the dots, the gaze and the gaze-weighted
    luminance are placed too close to the centre; the check's degrees are wrong by the same factor.
  - With the run file's offset (the fallback when the pupil fails), the pupil and gaze stay 3 s off the capture: the gaze
    check then sees the gaze one place behind (the gaze at each place is the previous one's) and reports 22° of error.
- **Proposal (23 November 2026):** (1) Neon in a headset: ignore `worn` (the blinks and the eyelid aperture stay). (2) The
  run file's alignment: a coarse search over ±60 s that also needs the colours to match (each step's colour against the
  capture's on either side of a change), so a whole-step lock cannot pass. (3) With a gaze check, place the pupil by the
  gaze: the clocks' difference is the saccades' median crossing less a fixed 0.2 s latency, and the pupil's offset is the
  run file's less it; the pupil's response stays the fallback, searched over a wider range (−8 to 8 s). (4) The capture's
  projection from the gaze check's dots (centre and focal length, as above), saved with the recording like the gaze
  offset and used for the gaze and the luminance weighting; without a check, the Link capture's 79° × 50° with the
  centre at (0.51, 0.39). (5) The gaze offset is then measured in the head's degrees (the dots' known directions), not
  through an assumed field of view.
- **Now (23 November 2026):** all five done. (1) `neon.load` does not use `worn` on the XR route (a note says so).
  (2) `alignment.estimate` takes the run file's step colours (`log_colours`): searched over ±60 s, an offset counts only
  where the picture's colour after the changes correlates with the logged one (≥ 0.6), weighted by it. (3)
  `alignment.estimate_from_gaze`: the gaze's lag behind the places (±20 s), then each saccade's half-way time; the median
  less 0.2 s is the tracker's clock ahead of the computer's, and the pupil's offset is the run file's less it; `find` uses
  it before the pupil's response, whose search is now −8 to 8 s. (4) `cwtool.projection` (centre and focal length);
  `DeviceProfile.projection`; Link captures default to the one measured here, others to 110° × 78° centred; the gaze check
  fits the projection from the dots, and *Apply* or `--save-projection` saves it (`cwtool_capture_projection.json`), read
  by the Neon reader. (5) In VR the gaze check compares the gaze with the logged directions in picture angles of the head.
  On this recording, with the capture named 12 s off: the run file at +10.528 s (30 changes), the clocks 2.99 s apart (8
  saccades, ±6 ms), the gaze check 9 of 9 places, 2.8° off and 0.7° after +1.9° right, +2.2° down; the projection measured
  (0.5097, 0.3887, 0.6037, 1.0729), 0.4 ‰ of the width from the dots. Tests in `tests/test_gazecheck.py`,
  `tests/test_neon_xr.py`, `tests/test_alignment.py`. Not done: finding a renamed capture (here by its
  `OCULUS_ATTRIBUTION_ID` tag); the capture has to keep the Quest's name.
- **Calibration fit on this recording (23 November 2026, gaze offset +1.9° right, +2.2° down applied, full calibration,
  34 steps):** with the defaults the whole recording's ΔPD RMS is 1.18 mm and the light explains 85 % of it. Fitted
  (dynamics on), by alignment:

  | Alignment of the pupil | Pupil offset | Window RMS | r | Latency | Whole ΔPD RMS | Light left (R²) |
  |---|---|---|---|---|---|---|
  | gaze check's saccades (new) | +7.541 s | 0.323 mm | 0.87 | 0.256 s (16 onsets) | 0.379 mm | 0.25 |
  | pupil's response | +7.740 s | 0.323 mm | 0.87 | 0.442 s (15 onsets) | 0.380 mm | 0.24 |
  | run file only (the earlier fallback) | +10.528 s | 0.347 mm | 0.85 | 1.5 s (no onsets) | 0.500 mm | 0.17 |

  The dilation in two parts (`fit_dilation_parts`) is needed here: with one dilation time constant it went to its limit
  (120 s) and the window RMS was 0.583 mm (r 0.76, whole ΔPD 0.647 mm), with the blue weight 40 times the red and green
  (0.069, 0.068, 2.86). With two parts: sensitivity 0.99, weights 0.47, 0.36, **2.17**, dilation τ 30 s, constriction τ
  0.08 s. The gaze check and the pupil's response fit equally (only the offset plus the latency is set by the light); the
  gaze check fixes the offset, so the latency is measured: constriction onsets at 0.28 s median (IQR 0.25–0.31 s), a
  latency of 0.26 s, where the pupil's response assumes 0.5 s and the fit gave 0.44 s. The run file alone leaves the pupil
  3 s late: no onsets, latency 1.5 s, and the whole ΔPD 0.50 mm. The blue weight (2.2 against about 0.4 for red and green)
  stays high whatever the alignment; whether it is the capture's colours against the displays' or the pupil's melanopic
  drive (issue 60) is not known. The two parts of the dilation are now fitted by default in XR (`calfit.dilation_parts_by_default`,
  the app's checkbox set when a recording opens); glasses with a lux sensor keep them fixed. On the Varjo the old sequence's
  parts made the session worse (issue 56): its next runs should be fitted both ways.
  With the capture's original name (`com.meta.pclinkservice.server-20261123-101529-0.mp4`, 1 s after the Neon's start) the
  chain gives the same result as from the name 14 s off: run file at −3.462 s, the gaze check's 8 saccades put the pupil
  at −6.449 s (±0.006 s; 7.541 − 14 = −6.459 from the wrong name), the clocks 2.99 s apart, the sequence found at 148.32 s
  (colour error 8 %). So the Quest's name is 6.4 s from the phone's clock and 3.5 s from the computer's: to a second it
  places nothing, and the run file and the saccades are needed. A capture renamed by hand is not recognised (no start time
  in its metadata, only `OCULUS_ATTRIBUTION_ID`); a recording opened from a folder above its export is not found.
  The gaze is now confirmed before the video is analysed: a quick pass over the capture's colours (10 s; the same
  alignment as the full analysis, the pupil at −6.459 s) feeds the gaze correction window, where the offset is redrawn live
  with each place's error; on this recording *Use the gaze check's offset* (+1.86° right, +2.20° down) leaves 0.3° at the
  centre and 0.7° median, but 3.5° and 2.7° at places 8 and 9 (lower left and left).
  Fixed with it: the video preview drew the gaze unaligned (6.45 s from its frame here, so on another place of the check),
  and the video was analysed with the unaligned gaze; the capture is now aligned from the quick pass before the analysis
  (app and command line), a saved analysis made at other sample times is done again, and the preview follows the
  alignment. On this recording the preview's gaze at place 4 is now 0.03 of the height from the dot (the offset applied).
  The run file lies next to the capture, above the export: the gaze check and the alignment looked there, but the
  sequence was placed only from a run file in the export's own folder, so it opened unplaced until loaded by hand. It is
  now looked for next to the scene video too (`calibration.find_recording_run_file`).
  The saved video analysis was never reused on this recording: its times were written with 6 significant digits (1 ms
  past 100 s), and the aligned samples (−5.35949524 s + k × 5 ms) came back 0.495 ms from the recording's, beyond the
  0.1 ms the reuse allows, so the video was analysed again at every opening. Times are now written to the microsecond.
  From 24 November 2026 the gaze check opens the calibration (right after the lead-in) instead of closing it, in the
  presenter and in the validation task: it is done while the participant is fresh, a run cut short still has it, and its
  28 s on the lead-in grey adapt the pupil before the first light step. The run file's light sequence and its start
  (`calibration.run_start_unix`, which took the first row and would have placed the sequence at the tone) leave the gaze
  rows out, so run files in either order are read the same.
- **First participants (1 December 2026, DBL01 and DBL02, Quest 3 over Link, Neon in its frame, validation task set A
  with the gaze check first; Neon raw-data exports, pipeline 2.10.0, 200 Hz, 27.5 and 25.5 min):** the presenter's files
  were in a `ValidationDocs` subfolder and were not found (issue 66). The pupil is in 88 % and 75 % of the samples; the
  Neon itself reports none missing, the rest is its blinks with BLINK_PADDING (DBL02 blinked 30 to 50 times a minute in
  the task blocks). **The phone's clock was about 27 s behind the presenter page's** (the page about 3 s behind the
  server's, so the phone about 30 s behind the lab): the Neon's gaze traces the nine dots 26.8 and 27.0 s before the run
  file's times. That is outside GAZE_LAGS (±20 s), so the gaze check's saccades were not found, the alignment fell back to
  the run file alone (equal clocks assumed), and the gaze check then read the gaze 27 s late, on the centre after the
  dots: 16.4° and 17.4° off, with no note (issue 67). With the whole recording searched (issue 67, fixed): the
  capture lags the Neon's clock by 31.190 s (±0.008 s, 8 saccades) and 29.361 s (±0.023 s, 5 saccades); the gaze check
  finds 9 and 8 of 9 places, 3.3° and 9.5° off, leaving 1.6° and 0.9° after +2.0° right, +2.6° down and +0.5° right,
  +9.1° down. DBL02's measured projection (79° × 49°, straight ahead at 0.520, 0.388) matches LINK_PROJECTION.
- **Status:** open (route, alignment, gaze check, the clocks from the saccades and the capture's projection implemented and tried on one Quest recording over Link; needs more recordings, and a renamed capture is not found).

### 62. The AS7341's timestamps lag its board's clock drift: about 0.19 s early

- **Where:** `cwtool/logger/base.py` (`ClockMapper`), used by `cwtool/logger/sources/spectral.py` and
  `cwtool/logger/sources/shimmer.py`.
- **Why (22 November 2026):** in the dome comparison (issue 60) the AS7341's spectra changed before the screen did:
  the first spectrum showing a step was stamped on average 0.13 s (its second integration, F5–F8) and 0.07 s (its first,
  F1–F4) before the run file's onset, over 34 steps in two runs; the TSL2591, stamped on arrival, came 0.09 s after.
  A spectrum is stamped at the middle of its two integrations, so it can lead a change by at most about 60 ms.
- **Cause:** `ClockMapper` sets the offset (computer time − board time) to the minimum over the last 60 s, so that the
  USB delay's jitter does not enter. That holds only if the board's clock runs at the computer's rate. The Nano clone's
  clock (a ceramic resonator) runs **0.321 % slow** (3208 ppm; the offset grew 4.26 s over the 22-minute session), so the
  offset keeps growing and the 60 s minimum is always the oldest one: 60 s × 0.00321 = **193 ms** behind. Every sample
  after the first minute is stamped that much early. The Shimmer's crystal drifts by tens of ppm, so its lag is a few ms.
- **Check:** the offset stored in the file 60 s later covers the moment of each spectrum. Taking it as the offset (and
  extrapolating the last minute with the drift) puts the first changed spectrum at +0.06 s (F5–F8, range −0.01 to
  +0.11 s) and +0.12 s (F1–F4) after the onset: within what the stamping at the middle of the spectrum allows, with
  about 50 ms of display latency.
- **Proposal:** (1) `ClockMapper` fits a line through the per-second minima of the window (the offset's lower envelope)
  and evaluates it at the current device time, so the drift is followed without lag and the jitter still does not
  enter; the session file records the mapping's version. (2) cwtool repairs files from older loggers when it reads them
  (as7341 and Shimmer: the stored offset 60 s later, extrapolated at the end, as in the check above). (3) Optionally, the
  lux sensor gets a board-clock stamp too, as it is now stamped on arrival (late by its integration and the USB delay).
- **Now (22 November 2026):** (1) and (2) are done. `ClockMapper` takes each second's minimum offset over the last 60 s
  and the line below them closest to them (the edge of their lower convex hull over their mean device time, as in Moon
  et al. 1999), evaluated at the sample's device time; simulated with this board's drift and USB jitter, the stamps
  are within 0.3 ms of the constant 3 ms USB delay (from 193 ms). `session.json` records `clock mapping`; for a session
  without it, `cwtool.sensors.load_sensors` repairs the files with a `device time (s)` column
  (`repair_lagging_clock`) and says so in the sensor's settings. On this recording the AS7341 moves by +192 ms and its
  first changed spectrum comes 0.06 s (−0.01 to +0.11 s) after the run file's onsets. (3) is not done: the lux sensor is
  still stamped on arrival.
- **Status:** fixed in 2.0 (the lux sensor's stamping on arrival remains).

### 63. The lux log's smoothing undershoots below zero at dim steps, and the calibration fit then fails

- **Where:** `cwtool/lux.py` (`smooth`, until now Savitzky–Golay, 11 samples, order 6, from 1.x), used by
  `pipeline.luminance_from_lux` for the analysis and the calibration fit.
- **Why (22 November 2026):** on the dome comparison's first session (TSL2591 under its dome, 0.03–7.4 lx) the smoothed
  lux went below zero 29 times, down to −14.5 lx after the room light between runs, and inside the calibration at the
  sharp bright-to-dim steps. A negative luminance gives NaN in Watson & Yellott's model (a power of a negative flux), and
  `calfit.fit_calibration` stopped with "Residuals are not finite in the initial point." A sixth-order polynomial over 11
  samples barely smooths and rings at a step; the dimmer the light after a step, the more of it the ringing takes below
  zero, so a dome or a dark screen makes it likely.
- **Now:** `smooth` is a running median of 5 samples (about 0.6 s), held at or above the log's smallest positive
  reading. A median keeps a step's timing and height and cannot overshoot; it also removes single-sample spikes, and
  is a little less noisy than the old filter (0.54 against 0.68 of white noise). The proposal's lower Savitzky–Golay
  order was dropped: tried on a step, order 2 rings as much as order 6 (−7.3 against −6.1 after a step from 100 to 1),
  since any order of 2 or more has negative weights. Effect: the two Core recordings of 29 and 30 September (lux
  route) give the same ΔPD RMS (0.4315 and 0.9491 mm, from 0.4315 and 0.9492); the dome comparison's two calibrations,
  which both failed with the old filter, fit with RMS 0.449 and 0.499 mm (0.434 and 0.490 with the old filter clipped
  at 0.01 lx). Tested in `tests/test_lux_fit.py`.
- **Status:** fixed in 2.0.

### 64. TSL2591 firmware: the gain stays at 25× in dim light, only lux is sent, and readings are stamped on arrival

- **Where:** `Lux Sensor/Adalogger FeatherWing/Light_sd_log_direct` (Feather M4, the board in use) and
  `Lux Sensor/Arduino Nano/Light_sd_log_direct_nano` (the same logic); `cwtool/logger/sources/lux.py`,
  `tools/lux_logger.py`, `cwtool/lux.py`.
- **Why (23 November 2026):** looking for the cause of the dome's lost dark end (issue 60):
  - **Gain.** The firmware starts at 1×, goes to 25× when a reading is under 6000 lx, and goes higher only when
    `calculateLux` returns NaN, which happens only when the full channel reads exactly 0. At 25× and 100 ms one count of
    (full − IR) is 408 / (100 × 25) = **0.163 lx**, so under the dome Gray 24, 33 and 40 all read one count (0.16 lx);
    428× would resolve them 17 times more finely. Going down, overflow is detected only at 0xFFFF, which a 100 ms
    integration never reaches (its full scale is 37888 counts), so a saturated reading at 1× is not seen as one; when
    one is, 100000 lx is sent as a stand-in.
  - **Only lux, with 2 decimals.** The lux is computed on the board, `(full − IR) × (1 − IR / full) / cpl` (Adafruit's
    alternate formula), and the counts, the gain and its changes are lost. Extra infrared, such as the eye camera's
    illuminators that the AS7341 saw in issue 60, cannot be seen in it, and the lux cannot be recomputed.
  - **Time.** The serial line has no time: the logger stamps it on arrival (the part of issue 62 still open). The SD
    file's time is the real-time clock read once at start-up plus `millis()`, taken before the read starts, so about
    50 ms before the middle of the 100 ms integration (more when the gain retries). The SD card is opened and closed for
    every reading in the same loop, which delays the serial line by a varying amount. The real-time clock is set by
    hand, ignores time zones and drifts; 1.x corrected the SD file with a time lag set by hand. The SD file's time is
    also written as two numbers, the milliseconds' billions and the rest, without the rest's leading zeros: when the
    Unix time in ms modulo 10⁹ is under 10⁸ (about 28 hours in every 11.6 days) a digit is lost, the time falls decades
    off, and cwtool leaves those readings out without a word.
- **Proposal (decided 23 November 2026: dome kept, gain fixed, raw channels and the board's time logged; to be shown
  before it is written):**
  1. **Gain from the counts**, as the AS7341 firmware does: after each reading, step down when the full channel is
     above 80 % of full scale (37888 at 100 ms), step up when the next gain (×25, ×17, ×23) would leave it under 50 %;
     no repeat reading, the next one is at the new gain. Saturation is sent as a flag, not 100000 lx.
  2. **A tagged line with the raw channels and the board's time:**
     `TSL2591,<board unix ms at mid-integration>,<gain>,<integration ms>,<full>,<IR>,<saturated>,<lux>`. The board time
     is the SD file's clock (real-time clock at start-up + `millis()`), stamped at the middle of the integration. The
     logger maps it with `ClockMapper` like the AS7341's and writes `device time (s)`, `full`, `ir`, `gain`,
     `saturated` after `lux` in `lux.csv` (cwtool keeps reading the first two columns). A line with one number is the
     old firmware and is read as now.
  3. **The SD file** gets the same mid-integration time and full, IR, gain after the lux column (cwtool reads the lux
     from the fifth column, so old readers still work).
  4. **The SD file's offset from the logger.** The serial line's board time is the SD file's clock, so the logger knows
     the offset between that clock and the computer's (`ClockMapper`'s line) from the first seconds and all along. It
     writes it in `session.json` (offset at the start and end, drift); cwtool can then align the board's SD file of the
     same boot without a time lag set by hand, for example to fill a gap in the serial stream. Measuring the offset
     once at connection would not be enough on its own: the Nano's clock ran 0.32 % slow (11.5 s an hour, issue 62);
     the Feather M4's is crystal-based and probably within tens of ppm (about 0.1 s an hour), but it has not been
     measured; the per-line mapping covers both and gives the connection offset too.
- **Now (23 November 2026):** written as proposed, for the Feather and the Nano (firmware 2, `# TSL2591 lux logger 2`;
  the SD time's lost zeros fixed too); `cwtool.logger.sources.lux` reads both formats, decides the columns from the
  first reading, and writes `SD file clock` (computer − SD file time at the start, after 10 s of readings, and at the
  end; the board clock's drift in ppm) into the source's settings in `session.json`; `tools/lux_logger.py` keeps the
  lux of both. Tests in `tests/test_logger.py` (a board 100 ppm slow with 2–12 ms of USB delay: the stamps within 3 ms
  of the integration's middle). Both compile: the Nano's (73 % of the flash, 59 % of the RAM) and the Feather M4's
  (adafruit:samd 1.7.17, 8 % of the flash), with no warnings from the sketches. The Moteino sketches in the Arduino archive
  are other projects (an O₂ sensor, a LoRa radio), not this sensor.
- **On the board (23 November 2026):** the Feather M4 flashed; under the dome in the room (31 lx) it went from 25× to
  428× at once (5500 counts, about 0.01 lx a count; firmware 1 would have stayed at 25×, 0.16 lx a count). A 60 s
  recording with the sensor logger: `lux.csv` with the seven columns, 8.19 readings a second, the interval's standard
  deviation 0.4 ms (the board's stamps; stamped on arrival the lines vary by milliseconds), `session.json` with the
  firmware and `SD file clock`. Found on the way:
  - **The Feather's clock runs about 460 ppm slow** (464 ppm from the mapped stamps, 442 in `SD file clock`; residual
    about the line 0.8 ms): 1.7 s an hour, so the SD file's times drift by that much from the real-time clock's within a
    session. The Feather M4 has no 32 kHz crystal of its own.
  - **Its real-time clock reads 2096** (`clock ms` 4002538670455): not set, or its CR1220 is flat. The SD file's times
    are then 70 years off; the logger's `SD file clock` offset still aligns them.
- **Light test (23 November 2026, 75 s):** the sensor covered by a hand, uncovered, a phone torch brought close and
  taken away. Covered: 9876×, 420 counts, 0.054 lx (firmware 1 would have read one count, 0.16 lx, or 0). Uncovered:
  down to 428× in one reading (30 lx). Torch: down to 25× in one reading, up to 589 lx. Back to 428× in one reading.
  No reading lost (longest interval 125 ms), no zero or negative lux. The one reading at 99 % of full scale (37589
  counts at 9876×, as the hand came off) is consistent with the light still rising, not clearly clipped; the
  saturation flag was not reached (the torch came on gradually), so saturation and 1× are still untested.
- **Status:** the Feather tested; still to test: saturation (a sudden bright light), the stamps against the run file's
  onsets, the SD file against `lux.csv`, and the Nano version on a board; the Feather's CR1220 to replace (most likely
  flat), then its real-time clock to set (RTClib's `pcf8523` example) and the logger firmware to flash again.

### 65. AS7341: 50 ms integrations leave dim scenes at 0–1 counts in the spectral bands

- **Where:** `Lux Sensor/Arduino Nano/AS7341_spectral_nano` (`ATIME`, `ASTEP`, `adjustGain`);
  `cwtool/logger/sources/spectral.py` reads the integration time from every line already.
- **Why (22 November 2026):** on the screen at 45 cm (issue 60) the gain stayed at its maximum (512×) through every step
  with two 50 ms integrations, leaving about 8 counts in the clear channel at Gray 12 and 0–1 in the spectral bands: the
  dim spectra are quantisation.
- **Proposal (decided 23 November 2026: automatic; to be shown before it is written):** when the gain is at 512× and the
  brightest channel stays under 30 % of full scale, double the integration (`ASTEP`: 50 → 100 → 200 ms); when it goes
  above 80 %, halve it first, and lower the gain only at 50 ms. The full scale follows the integration (18000, 36000,
  65535 counts). At 200 ms a spectrum takes about 430 ms (2.3 a second) against 133 ms now; bright scenes keep 133 ms.
  Basic counts already divide by the integration time, and the board stamps the middle of the two integrations, so the
  logger and cwtool need no change beyond the documentation. Longest integration: 200 ms (decided 23 November 2026,
  with the integration kept as short as the light allows).
- **Now (23 November 2026):** written (`# AS7341 spectral logger 2`): at 512× with the brightest channel under 5400
  counts (30 % of the 50 ms full scale) the integration doubles, to 100 and 200 ms; it halves as soon as the shorter
  one would still give 10 800 counts, and returns to 50 ms at once on saturation; the gain changes only at 50 ms.
  Compiles (21 % of the flash).
- **On the board (23 November 2026):** flashed (`cpu=atmega328old`). In the room it started at 50 ms, raised the gain to
  512×, and went to 200 ms on the next spectrum (the brightest channel from 981 to 3925 counts; at 100 ms it would still
  have been under 5400). 60 s with the sensor logger: 2.30 spectra a second, all at 200 ms and 512×, the board's clock
  3100 ppm slow as before (issue 62), mapped within 0.2 ms.
- **Light test (23 November 2026, the same 75 s as issue 64):** covered, 200 ms at 512×; at the torch it went to 50 ms
  in one spectrum, the next spectrum (50 ms, 512×) was saturated and flagged, and the gain dropped to 64× and then rose
  to 128×; when the torch went away the gain rose to 256× and 512×, then the integration lengthened to 100 ms (the room
  a little brighter than in the first test, so 100 ms was enough). One saturated spectrum in all.
- **Status:** tested on the board.

### 66. The presenter's files in a subfolder of the session are not found

- **Where:** `cwtool/alignment.py` (`_folders`), `cwtool/gazecheck.py` (`_run_file`), `calibration.find_recording_run_file`.
- **Problem (1 December 2026, the first two Quest participants, issue 61):** the session folders came as the Neon export,
  the Quest capture and a `ValidationDocs` folder with the validation task's files (event_log, visual_log, run file,
  n-back log, clock offset, session.json). cwtool looks for them only in the export's folder and the capture's, so the
  recordings opened with no presenter log: the capture could not be aligned (the pupil's response alone, r 0.03, was too
  weak) and the gaze check was not run. With the files next to the capture both worked.
- **Proposal:** either the lab procedure puts the presenter's files next to the capture (as the docs say), or cwtool
  also looks one level down from the capture's folder for files named by the validation task (`*__visual_log.csv`,
  `*__calibration_run_*.csv`), taking them only when their times overlap the recording, as for the capture.
- **Status:** open.

### 67. The gaze check's clock search is ±20 s, and when it fails the check reads the wrong stretch with no note

- **Where:** `cwtool/alignment.py` (`GAZE_LAGS`, `PUPIL_LAGS`, `find`), `cwtool/gazecheck.py` (`check`, `GazeCheck.notes`).
- **Problem (1 December 2026, DBL01 and DBL02, issue 61):** the Neon's phone was about 27 s behind the presenter page.
  `estimate_from_gaze` searches only ±20 s and the pupil's response ±8 s, so both failed and `find` fell back to the run
  file with equal clocks assumed. The gaze check then took the gaze 27 s after the dots, when the participant was back on
  the centre, and reported "a further +1.5° right, +1.9° down would leave 15.7°" (DBL02: −0.8°, +10.0°) with no note;
  `--save-gaze-offset` would have saved that offset. The fallback's own message (equal clocks assumed) is not shown by
  the gaze check.
- **Proposal:** search the gaze check's saccades over the whole overlap of the recording with the run file's places (the
  nine 3 s places are distinctive; ±40 s found both pilots); and when the gaze's spread over the places is far below the
  dots' (e.g. under a quarter), or the error after the offset stays above a few degrees, say that the gaze did not
  follow the dots or the clocks are off, propose no offset, and repeat the alignment's fallback message.
- **Now (1 December 2026):** `estimate_from_gaze` searches every lag that keeps the gaze check inside the recording
  (correlation on 0.1 s means every 0.25 s, then on the full gaze every 0.05 s within 0.5 s); `GAZE_LAGS` is gone. The
  gaze check measures how far the gaze moved over the places against the dots (`GazeCheck.follow`); under a quarter
  (`MIN_FOLLOW`) it proposes no offset (so none can be saved), its summary says the gaze did not follow the dots and a
  note names the two causes. On the two pilots, unchanged otherwise: aligned by the gaze check's 8 and 5 saccades (the
  capture 31.190 s and 29.361 s behind the Neon's clock), 3.3° and 9.5° off, 1.6° and 0.9° after +2.0° right, +2.6° down
  and +0.5° right, +9.1° down. Tests: a phone 3, 27 and −95 s off, a gaze that does not follow (alignment and gaze check).
- **Status:** fixed in 2.0.

### 68. Natural scenes are not compensated: ΔPD is 0.25–0.46 mm higher on them

- **Where:** the luminance of a picture with structure (`cwtool/video.py`: the field and gaze-circle means,
  `fixation_weight`); the validation task's scenes (four 360° panoramas, world-fixed in VR).
- **Problem (3 December 2026, DBL01 and DBL02, Neon in a Quest 3, each with its own calibration fit, issue 61):** over
  the steps inside the n-back blocks, a model of the step means with load level, visual type and a time trend gives the
  scenes **+0.25 ± 0.08 mm (DBL01) and +0.46 ± 0.11 mm (DBL02)** of ΔPD against the constant field; the light steps
  and the colours give −0.12 to +0.14 mm. The measured pupil falls by about 1 mm per tenfold luminance over the steps,
  and ΔPD keeps no slope there (+0.04 and −0.00 mm per decade), so the uniform fields are compensated. By scene (both
  participants, mean ΔPD): indoor +0.62, overcast +0.58, night +0.26, bright +0.14 mm: not in the scenes' luminance
  order, so not light leaking through as on the fields. A ΔPD this large is above any load effect seen in the pilots
  (about 0.1 mm), and it confounds the load comparison wherever the scenes are not evenly spread (validation repo,
  open issue 16).
- **Possible causes (none tested):** the field mean weighs a small bright sky as the pupil does not (the pupil follows
  the central field more than the periphery); the gaze moves over a world-fixed scene, and the gaze circle's
  luminance changes with it, which the fit's uniform fields never tested (`fixation_weight` is not fitted in XR);
  a response to the content itself.
- **Proposal:** (1) compare ΔPD on the scenes with the gaze-circle luminance alone (`fixation_weight` 1) and with a
  centre-weighted field, on these two recordings; (2) for the paper, report the scenes separately from the fields until
  this is settled; (3) leave them out of the load comparison in the analysis of the pilots.
- **Comparison (4 December 2026, DBL01, DBL02 and DBL04, the third Quest pilot of 3 December with hand tracking off):**
  each recording with its own calibration fit (`fit_options_by_default`) and its gaze check's offset applied (DBL01
  +2.0° right, +2.6° down; DBL02 +0.5°, +9.1°; DBL04 +3.2°, +3.5°; 0.6–0.9° left after it); the same step model
  (step means inside the n-back blocks, ΔPD ~ load + visual type + time), the fit's parameters kept and only the
  luminance changed. Scene offset against the constant field, mm:

  | Luminance | DBL01 | DBL02 | DBL04 |
  |---|---|---|---|
  | gaze circle 16.35°, weight 0.26 (now) | +0.31 ± 0.07 | +0.50 ± 0.11 | +0.19 ± 0.09 |
  | gaze circle 16.35° alone | +0.31 ± 0.07 | +0.54 ± 0.11 | +0.11 ± 0.08 |
  | central 5° alone | +0.14 ± 0.06 | +0.40 ± 0.11 | +0.04 ± 0.08 |
  | central 2° alone | +0.13 ± 0.07 | +0.44 ± 0.12 | +0.07 ± 0.08 |

  The weight of the 16.35° circle hardly matters: in these scenes it is about as bright as the rest of the field. A
  central circle of 2–5° roughly halves the offset in DBL01 and brings DBL04's within its error of zero; the light steps
  and the colours do not move (−0.06 to +0.05 mm), as expected for uniform fields. DBL02 keeps +0.40 mm. Its calibration
  fit is the weakest (RMS 0.33 mm, issue 69), and its blocks lost presses (validation repo, issue 12). The indoor
  scene stays high in all three (+0.19, +0.40 and +0.31 mm at 5°). Without the gaze offsets, DBL02's 5° and 2° circles
  sat about 9° below the gaze and gave +0.71 mm, so a narrow centre needs the gaze check. So much of the scenes' ΔPD is
  where the luminance is taken (cause A, centre against field), not the content; DBL02 and the indoor scene leave a part
  unexplained. The scene steps were 7.5 s, short of steady state, in all three.
- **Sweep (4 December 2026, same three recordings and settings):** circle radius 1, 2, 3, 5, 8, 12 and 16.35°, each
  with the circle's weight 0.25, 0.5, 0.75 and 1 (1: the circle alone, no background). Scene offset, mm, at weight 1:

  | Radius | DBL01 | DBL02 | DBL04 |
  |---|---|---|---|
  | 1° | +0.12 | +0.44 | +0.13 |
  | 2° | +0.13 | +0.44 | +0.07 |
  | 3° | +0.13 | +0.41 | +0.05 |
  | 5° | +0.14 | +0.40 | +0.04 |
  | 8° | +0.18 | +0.41 | +0.03 |
  | 12° | +0.25 | +0.49 | +0.05 |
  | 16.35° | +0.31 | +0.54 | +0.11 |

  At every radius a lower weight (more background) raises the offset. Best over the three: 5° alone on the mean scene
  offset (0.25 mm against 0.35 at the default 16.35°, weight 0.25), 8° alone on the RMS over the scenes (0.28 against
  0.39). Leaving one participant out, the value chosen on the other two gave DBL01 +0.14 (default +0.31), DBL02 +0.41
  (+0.49) and DBL04 +0.04 (+0.19), each within 0.02 mm of that participant's own best. The light steps and colours do not
  move with the radius (−0.09 to +0.09 mm). With three participants this only places the range for the validation
  study's own estimate (its H4, 3–8° with the background weight near 0); DBL02's offset does not depend on the radius.
- **Next:** a centre-weighted luminance for pictures with structure (a 3–8° centre with the gaze offset applied, or a
  weight falling with eccentricity), with its radius and weight learned as population defaults evaluated leaving each
  participant out, not fitted on a recording's own scenes, on the validation study's data. Scripts in the session's
  scratchpad (`i68/`), not in the repo.
- **Status:** open (comparison and sweep done on three pilots; the luminance change not decided).

### 69. Colours: ΔPD left by hue after the calibration fit

- **Where:** `cwtool/calfit.py` (the colour weights `gain_r`, `gain_g`, `gain_b`, from the calibration's few colour
  steps).
- **Problem (3 December 2026, DBL01 and DBL02):** on the validation task's equal-luminance colour steps, ΔPD is about
  +0.14 mm on red and blue and about −0.13 mm on cyan, green and magenta (means over both participants, 5 to 14 steps
  each); DBL02 keeps +0.36 mm per decade of luminance over its colour steps (r 0.35). The two fits' colour weights
  differ a lot (green 0.49 and 0.22), and DBL02's fit is the weaker one (0.30 mm against 0.21 mm).
- **Proposal:** check whether the colour weights are determined by the calibration (their intervals; a fit with the
  validation's colour steps held out against one with them in); more colour steps in the calibration if not.
- **Status:** open (needs data).

### 70. A run file of gaze check rows only is taken for the calibration's run file

- **Where:** `cwtool/calibration.py` (`find_run_file`); through it `load_sequence`, `run_start_unix`,
  `gazecheck._run_file`, `alignment.log_onsets`, `alignment.log_colours`, `alignment._gaze_targets` and the main
  window's placing of the calibration from the folder.
- **Problem (7 December 2026, a simulated validation session):** the validation task writes a second gaze check after
  its last block, `gaze_check_end_*.csv`, in the calibration presenter's run format with gaze rows only (validation
  open issue 18). `find_run_file` took any CSV with `onset_unix_ms` and r, g, b columns and kept the last by name, so
  with both files in the recording's folder it took the end check: `load_sequence` failed (no light rows),
  `run_start_unix` gave None, no light steps were found for the alignment, and the gaze check and the clock alignment
  by saccades used the end check's places instead of the opening one's.
- **Proposal:** take only a file with at least one row that is not a gaze row; read the end check on purpose as a
  second gaze check later (its own finder, its offset against the opening one's: the gaze's drift over the session).
- **Now (7 December 2026):** `find_run_file` skips a file whose rows are all phase `gaze`; `gaze_targets` still reads
  such a file when given it. On the simulated session the calibration's run file is found (30 steps, 9 places). Test:
  both files in one folder, and the end check alone (no run file).
- **Status:** fixed in 2.0; the second gaze check is now read (issue 71).

### 71. The gaze's drift over the session: the second gaze check

- **Where:** `cwtool/gazecheck.py` (`check`, `GazeCheck.end`, `GazeCheck.drift`, `Drift`, `end_offset`, `save_offset`,
  `load_course`, `apply_offset`, `applied_at`, `MAX_DRIFT_INTERPOLATED`), `cwtool/calibration.py`
  (`find_end_gaze_check`), the gaze correction's confirming (`main_window._gaze_window_closed`), `--save-gaze-offset`,
  the export (`gaze offset course`).
- **Problem (7 December 2026):** the validation task repeats the gaze check after its last block (validation open issue
  18), about 25 minutes after the first; a tracker or headset that settles on the head moves the gaze's offset over
  the session, and one offset from the first check does not say how much.
- **Now (7 December 2026):** found from the folder, the second check is checked as the first (`GazeCheck.end`), and the
  two total offsets give the drift (size, direction, minutes between the checks' middles), in the gaze check's summary,
  the gaze correction's notes and the export. When the drift is at most 2° (`MAX_DRIFT_INTERPOLATED`), confirming the
  gaze correction (or `--save-gaze-offset`) saves the offset with an end (`end` and `start_unix` in
  `cwtool_gaze_offset.json`): on reading, each sample's offset moves linearly from the first check's middle to the
  second's, held before and after; the operator's change to the first offset in the gaze correction moves the second by
  as much. A larger drift is taken as the tracker having moved at some moment, not slowly: only the first offset is
  saved, and the drift is reported. The samples are placed by their Unix time as read, before the alignment (seconds
  off, against checks about 25 minutes apart: at most a few hundredths of a degree). Tests: the drift measured, a small
  one interpolated (both checks then on their dots, the middle halfway), a large one not, none without a second check.
- **Proposal:** check the 2° limit on the pilots' drifts; when the drift is large, find when the tracker moved (a step
  in the gaze during the rests) and use the second offset after it.
- **Status:** done in 2.0 (the limit to be checked on data).
