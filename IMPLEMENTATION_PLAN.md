# Cathedral droplet analysis implementation plan

> This document preserves the original design. See the [current status and roadmap](ROADMAP.md) for implemented features, validation results and remaining work.

## What to build first

Link a **pre-sort measurement** to a **later observed route** for the same droplet. Start with the top lane of the supplied movie. Build a local reviewer that can make a complete record from a few clicks, then replace those clicks with automatic proposals. Use the same measurement, evidence and export code in both modes. The first feasibility test is whether an observer and an algorithm can recover identity through the acceleration at the neck. A correct pH assigned to the wrong route is the most dangerous error.

The eventual batch command should accept a TIFF or ordered manifest, a chip geometry profile and optional calibration, and produce a table of events, uncertainty flags, audit images and a review queue. Use Python, tifffile, NumPy, SciPy or OpenCV, SQLite and a small PySide6 viewer as starting choices. Keep the analysis callable without a GUI. No training data or GPU required for the baseline.

## Evidence from the supplied files

- [Procedure demo](reference_materials/Cathedral%20Data%20Analysis%20Procedure%20Demo.mp4), 0–39 s. The acquisition cycles green, violet, blue. Green highlights labeled cells. The operator spots a route, then searches backward to the end of the incubator. At 40–76 s they enhance the display and measure a small circle of fluid away from the cell, then background, first blue then violet. At 77–122 s they score travel, separate top and bottom and use empty droplets for calibration.
- [Sample stack](reference_materials/250811_10_1.tif). All 2,096 uncompressed 1280 × 800 uint8 grayscale pages decoded. The final directory link points to byte 2,146,823,816, exactly EOF. The last pixel block ends there too. Log this warning and check the last page. Never silently ignore other offsets or truncated strips. There are 698 complete cycles plus green and violet. These are sequential exposures, never RGB components at the same instant.
- With one-based page numbers the first three full-frame means are 23.78, 9.84 and 1.56. Sampling every 16th row and column on every page found a rise only and always from blue to green. Brightness drifts substantially. Pages 22–24 show both packed lanes on the left, a narrow fast stream in each and elongated signals downstream. Use separate lane geometry. Increasing image y points down.
- [Example workbook](reference_materials/250811_10%20pH%20difference%20analysis%20copy.xlsx). In Sheet 1, forward-fill subvideo **within each section only**. Rows 27–58 appear to belong to this stack. All 32 are top, one cell, rail entry Y, with 6 travel Y and 26 N. Rows 59 and 61 change subvideo. Do not use the rest as labels for this file. Blank template rows have defaults. The bottom section lacks measurements. Six empty references in Pasteable K:N have a conflicting subvideo label in the main sheet and some main-sheet frame references are broken. Verify provenance before calibration.
- The workbook is a convenience sample. It cannot establish recall, rail non-entry accuracy or population selection rates. Frame 510 alone has three different top measurements near (237,377), (227,383), (241,389). Frame number alone is never a key.

## Build in this order

### 1. Read and inspect

Implement `inspect`, `review`, `analyze` and `export` as separate entry points sharing a project directory. Start with inspect. Index page offsets and metadata once, read selected pages on demand and keep a bounded LRU cache. Never stack the entire file in RAM. Stream sequentially for batch work. Cache cropped detections for later backward searches. Record source fingerprint, dimensions, dtype, timestamps if available, decode failures and software/config versions. Keep inputs read-only.

Store zero-based page indices internally and expose one-based ImageJ pages everywhere else. Use (x,y) from the upper left, pixel centers at (column + 0.5, row + 0.5). Save crop transforms. For this file pages 1, 2, 3 modulo the cycle are G, V, B. For each new file score all three offsets against local brightness order and green structural contrast. Compare to metadata or a user-confirmed frame triplet. Flag weak separation, repetitions and discontinuities, split into verified segments and block ambiguous pairings. Never reset phase blindly or join across files without evidence of continuity. Keep unmatched pages for tracking. Use pixels per page until timing is known.

Produce per-channel contrast-scaled previews, a brightness trace, and editable overlays on a temporal green reference. Seed the top measurement search around x 200–270, y 350–410 in this sample. Draw both measurement polygons, necks, plausible paths, entry lines, downstream travel lines, bypass exits and background regions. Check registration against fixed landmarks throughout. Reuse a saved profile only if walls align. Confirm the bottom direction independently.

### 2. Make one defensible manual record

Allow a click on a downstream streak or upstream droplet. Display synchronized G/V/B crops labeled with actual pages, a lane overview, and a short filmstrip in both time directions. Step one exposure or one cycle. Let the operator mark the same droplet on V and B independently, adjust the four circles, mark cell count or unknown, and set entry and travel independently to Y/N/U. Show live means and ratio. Support undo, skip, save/resume, and keyboard advance. Save original proposals and versioned edits with reasons. Let users add missed events or reject duplicates.

First regression fixture from Pasteable C2:F5 and Sheet 1 row 27, using a 3 × 3 square centered on array index (floor(y), floor(x)) for this test only. These means were reproduced directly from the TIFF to three decimals.

| Region | ImageJ page | x | y | Raw mean |
|---|---:|---:|---:|---:|
| Blue fluid | 15 | 247.464 | 372.500 | 12.444 |
| Blue background | 15 | 247.050 | 359.350 | 2.222 |
| Violet fluid | 14 | 243.526 | 373.519 | 42.000 |
| Violet background | 14 | 242.485 | 354.492 | 14.444 |

The original ellipse masks are unavailable. Do not assume all rows used nine pixels. Test workbook arithmetic separately using the displayed inputs. Expect corrected values 10.222 and 27.556, ratio 0.370954 and pH 7.165990 to six decimals. Preserve full precision in production. This record entered the rail but did not travel.

### 3. Automate measurement upstream

1. Detect fluid disks in V and B separately with local background removal, a size-matched blob filter and separated peaks. Estimate diameter in pixels from reviewed crops. Split touching disks with seeded watershed if necessary. Use raw pages for every intensity calculation. Contrast changes are for detection and display only.
2. Find moving bright spots on green after subtracting a robust same-channel static reference. Mask persistent debris. Associate spots to upstream disks using local motion and uncertainty at the exposure time. Distinguish zero, one, multiple and unresolved. A missed green detection alone does not establish an empty control.
3. Estimate displacement from adjacent local patches or neighboring trajectories. Match V to the next B one-to-one with predicted center, size and neighborhood consistency. Reject near ties. Choose the last good pair still fully inside the pre-sort region, independent of eventual route or measured ratio. Deduplicate repeated appearances of the same droplet. Never copy coordinates blindly between channels.
4. Erode each disk and exclude the projected cell with a margin for motion error, edges, saturation and nearby droplets. Place a small reproducible circle in the remaining fluid, maximizing clearance rather than intensity. Use an equal-area nearby background circle in verified droplet-free material on that same page, excluding walls and debris. Compare against operator choices. Flag inadequate support, high background variation and clipped pixels. Store masks, pixel counts, mean, median, SD and saturation fraction for each region.
5. Compute B = blue fluid mean − blue background mean and V analogously. Report B/V only for reliable V above a noise threshold estimated from blank patches. Keep weak or negative B visible and flagged. Do not clamp or silently discard low signals. Preserve raw measurements even if calibration or routing fails.

### 4. Automate the route and test identity

Use short searches along physical paths. Avoid full-frame all-to-all tracking. For each lane sample narrow strips along each candidate centerline and stack their longitudinal profiles over time into distance-versus-page images (kymographs). Keep channel-specific contrast and actual time gaps. Look for diagonal traces and gate crossings. Compare with the filmstrip, especially where green spots become streaks. If a streak spans a gate, treat its position as an interval.

- Generate upstream departures independently of outcome. Also detect downstream crossings and search backward as in the demo. Retain unpaired events on both sides. Searching only for successful travel would bias results.
- Learn segment-specific transit ranges from hand-linked clips. Allow large forward jumps and changing speeds near the neck. Score candidate links by elapsed time, distance along path, perpendicular deviation, spot evidence and missed observations. Use green as an identity cue and intervening V/B observations to bridge gaps where visible. Do not use pH or presumed selection to break ties.
- Solve competing links jointly in short overlapping windows with one-to-one assignment and an explicit unmatched option. Enforce order only where single-file motion has been checked. Reconcile overlapping windows by event ID. Flag competing paths, inconsistent forward/backward links, merges, gaps and edge-truncated clips. Inspect frame 510 before broadening the search.
- Record lane separately from entry and sustained travel. Require observed crossings in the correct order for travel Y. Require positive alternate-path or departure evidence for N. Loss of visibility gives U. Keep the physical exit label and supporting pages. Confirm the exact gate definitions with the operator using examples, especially entry Y / travel N. In the workbook selected is based on **Travels**, column P, with cell-count stratification.
- If temporal sampling permits several equally plausible assignments, present ranked clips or leave unresolved. If downstream identity is routinely unobservable, ship assisted review with automated photometry and explicit unknowns. Do not infer individual outcomes from aggregate counts.

### 5. Calibration, storage and reporting

Use a run table for acquisition and calibration metadata, an event table keyed by run, source and stable event ID, an observation table for page, channel, coordinates, masks and statistics, and an edit log. Include lane, cell count, control status, entry, travel, exit, corrected signals, ratio, pH, separate measurement and tracking quality flags, review state and evidence links. Save suggested and final values separately. Export flat CSV plus a JSON manifest and reviewable overlays. Recompute derived values after edits without rerunning detection.

Sheet 1 uses A17 × ratio + D17, here 0.744 × ratio + 6.89. The printed rough equation differs. Treat these as example settings only. Record confirmed empty controls, reference pH, slope, intercept, scope and calibration version. If the lab confirms a fixed slope and mean-based offset, use intercept = reference pH − slope × mean(empty ratios). A single reference level cannot identify both parameters. Until the rule and controls are confirmed, export ratios with pH unset. Show empty-control spread and trends over time.

Report counts, eligible denominators, unknowns, exclusions and review fraction by lane and occupancy. Plot individual pH or ratio values by travel with group means and SD when defined. Keep controls separate. Show unmatched and failed measurements by outcome so differential missingness is visible.

## Validation and release decisions

- First run the numerical fixture, then replay pages around 15, 33, 165 and 510 with context through the observed exits. Use early examples for tuning. Reserve contiguous unseen time blocks before tuning, keeping whole tracks together. Match manual anchors by source, lane, page and spatial distance one-to-one. Verify operator clicks are inside the proposed disk, not necessarily at its center.
- Independently annotate complete windows early, middle and late in both lanes, including non-entry, weak signals, multiple cells, empty controls and ambiguous paths. Have a second reader adjudicate uncertain tracks and repeat measurements to estimate human variability. Obtain additional movies before claiming generalization.
- Score detection precision and recall, identity swaps, correct end-to-end pairings, entry and travel confusion matrices, abstentions and automatic coverage. Report raw counts and uncertainty by class. Compare each mean, corrected signal, ratio and calibrated pH with paired differences and bias against repeat-reader variability. Measure reviewer seconds per usable record versus ImageJ.
- Test synthetic phase shifts, omitted pages, partial cycles, unreadable tails, brightness drift, stationary artifacts, touching droplets, skipped gates, low denominators and restart/export reproducibility. Benchmark full-file wall time, pages/s, peak memory and seek latency on the target machine. Profile before adding parallelism.
- Release assisted mode once records can be audited, corrected and regenerated and measurement errors fall within agreed repeatability limits. Enable unattended scoring only for validated lanes and conditions after agreement on acceptable false-link rate and coverage. Audit a random subset of accepted cases as well as flagged ones. Six positive examples cannot certify automation.

## Decisions to obtain from the experimenter

Ask for marked examples defining entry, successful travel and bypass on both lanes, the intended sampling population, the empty-control reference and correction procedure, and whether subvideos are contiguous. Request exposure timing and any saved ImageJ ROIs. These decisions need not delay the reader, fixture, reviewer or feasibility study.
