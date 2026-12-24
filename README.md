# Cathedral droplet reviewer

A local, single-user tool for measuring grayscale fluorescence in sequential exposures and manually recording a droplet's route. The browser stays on this computer. The original movie and workbook are read-only.

## Automated tracking for the sample

Run the following commands from the repository root. The first command reads the TIFF without opening a workbook. The comparison uses its saved output. The reviewer uses port 8766 so it can run alongside manual review.

```sh
uv run cathedral.py analyze
uv run cathedral.py validate-tracks
uv run cathedral.py review --tracks --port 8766
uv run cathedral.py export --tracks
```

The default tracking folder is `projects/250811_10_1-tracks/`. To try another movie with the **same framing, scale, orientation and acquisition sequence**, supply `--movie PATH` on every command. Pass a matching workbook with `--workbook PATH` for validation. Use a new `--project FOLDER` if predictions change. The software checks image dimensions and file identity, but cannot verify chip alignment. Do not transfer the gates to a different setup without checking them.

Open [the comparison](http://127.0.0.1:8766/validation) after validation. Each linked track opens its current review record. Try [page 33](http://127.0.0.1:8766/?track=track-0007) for an upper branch example or [page 15](http://127.0.0.1:8766/?track=track-0002) for through travel. Use **Fork** to jump to the observation nearest the decision region. **Spot** steps through actual green observations. The green rectangle follows the observed particle and shows the exact area magnified beside the overview. Between detections, the rectangle turns amber and follows an interpolated position. Outside the track it stays at the nearest endpoint. The inset always shows pixels from the current page. The white ring marks the current detection and orange dashes along the path indicate gaps. Turn off **Path** to inspect raw evidence. A marker on an unresolved track may indicate its last observation. Check the predicted trajectory, both exposures and backgrounds, count the cells and correct the labels before completing review. The filter offers both lanes and each travel outcome.

### How the predictions work

- Subtract neighboring green frames to suppress stationary structure. Detect bright components within two lane corridors. Use less smoothing in crowded regions and more at the fast neck. Each observation stores one-based page, x, y, streak width and integrated residual signal.
- Predict forward motion with separate position-dependent speed profiles. Solve a sparse minimum-cost assignment over forward links with a penalty for missing observations and a separate unmatched option per detection. Reconnect fragments only for mutually unique feasible endpoints. A track can still switch identity around a merge. Warnings mark gaps and locally competing links. Spot centers within streaks approximate positions.
- Use the green marker as a proxy for a droplet containing a fluorescent cell. Interpolate to the intervening exposures and assign nearby violet and blue peaks separately, one-to-one per exposure. Propose small fluid regions away from the predicted cell and nearby background strips. Use a pre-sort pair near x = 244 when possible. These are editable estimates. Multiple cells can generate multiple tracks and empty droplets are outside this detector's scope.
- In this top-lane profile, fork engagement is inferred around x = 535–595 or from a preceding approach and a clear upper exit. Require at least two downstream observations in one branch, with no contrary exit evidence. The upper branch corresponds to travel Y. The through channel after observed engagement corresponds to N. Missing, conflicting or excessively fragmented evidence gives U. Entry is Y or unknown because there is no verified non-entry gate. The bottom lane has tracks but no validated route definitions, so its entry and travel stay U.
- The reviewer saves edits separately from `tracks.json`, which contains the original tracks and unpaired downstream fragments. The export contains every status. Track points and history are in `manifest.json`, with measurements, proposed route description and editable outcomes in `events.csv`. Use the review status and final entry/travel fields when summarizing.

### Tracking validation

The sample produced 94 top and 115 bottom candidate tracks. The software proposed both fluid and background measurements in both exposures for 183 tracks. These counts are proposals, not a census of droplets. The chapter below on photometry replay tests workbook-specified regions separately.

The comparison uses only top-lane references for this subvideo. It assigns tracks to recorded blue clicks on the exact same page within 8 pixels, one-to-one by minimum distance, without consulting outcomes. A different page may be selected for the automated photometry. Rows 45 and 47 are 1.45 pixels apart on page 510 and may refer to the same droplet. They remain separate in the denominator. See `tracking_validation.csv` for the full comparison and `tracking_summary.json` for counts by label and time block.

| Workbook travel | Predicted Y | Predicted N | Unknown | Unmatched |
|---|---:|---:|---:|---:|
| Y | 4 | 0 | 1 | 1 |
| N | 0 | 16 | 9 | 1 |

Of 32 reference rows, 30 had a spatial match. The tracker gave 20 definite travel calls (62.5% coverage), all agreeing with the recorded outcomes. Of 11 rows after page 540, 10 matched and eight had definite calls, all agreeing. The same movie informed detector development, including a change to separate merged streaks after checking an early disagreement. These are development results. A spatial match cannot prove identity through the fork. The workbook has only entry Y and no bottom examples. It cannot establish false-positive rates among unlabeled tracks, true detection recall, or reliability on new movies. All records start pending.

## Manual review and measurement replay

From this directory with [uv](https://docs.astral.sh/uv/) installed, run

```sh
uv run cathedral.py review
```

Alternatively use the installed environment with `.venv/bin/python cathedral.py review`. Wait for the initial scan. The browser opens at http://127.0.0.1:8765. Stop with Ctrl+C in the terminal. Use `--port 8766` if the default port is busy. A desktop browser at least 1050 pixels wide is recommended.

The sample starts with 32 **pending** workbook proposals. Classification values come from the workbook. Confirm each visually. Use the **Discrepancies** filter to start with the three flagged events. The project reopens with saved edits intact. To start without proposals use a fresh folder.

```sh
uv run cathedral.py review --blank --project projects/manual
uv run cathedral.py review --movie other.tif --project projects/other
```

## Review one droplet

1. Choose a record, or scrub to a droplet and click **New**. The queue identifies separate droplets on the same page by workbook row or event ID. All page numbers start at 1. The measurement page is the blue exposure.
2. Click the overview near the incubator exit to center the three crops. **Use this cycle** changes the measured triplet and clears old masks after confirmation. Green shows the cell. Violet and blue show the fluid at different times.
3. Select **Fluid**, then click inside the droplet away from the cell and edges in each of violet and blue. Select **Background** and click clear nearby material in each. Cyan marks fluid and amber marks background. Choose diameter before clicking. Imported ellipses retain their original inferred dimensions until replaced. Use **Undo** for one change or **Original** to restore the last loaded state. Display gain never affects raw measurements.
4. Use Left/Right to step one cycle (three pages) or Shift + Left/Right to step one page. You can also use the page number, slider or five same-phase thumbnails. Change the route zoom for detail. This leaves the measurement triplet fixed. Shift-click the overview to record a point and page as evidence. Click the marker button to return there. **Return to G** goes back to the measurement cycle.
5. Count cells or enter `?` for unknown. Set lane, rail entry and travel separately. A droplet can enter without traveling. Use Unknown when identity is uncertain. Add notes for corrections. Use **Complete & next** or Shift + Enter outside text fields. **Save draft**, **Skip** and **Reject** preserve the record. Rejection requires a note. Unsaved edits are local to the browser.
6. **Export saved records** writes events.csv and manifest.json in the project folder. The export includes every status. Filter to Reviewed before summarizing. The manifest includes revision history, masks, one-based pages, source hash and calibration. Keep review.sqlite for resuming. Export overwrites previous exports, so copy snapshots if needed.

## Measurement conventions

Masks use integer [left, top, width, height] bounds in the original image. Pixel centers are at (column + 0.5, row + 0.5). Means, population SD, median, saturation and zero counts use unmodified pixels. Subtract each same-page background mean from its fluid mean. Divide corrected blue by corrected violet. Flag each corrected signal at or below three estimated standard errors of the difference, using the sum of the two variances divided by their respective sample sizes. This is a provisional screen for noisy measurements. Weak violet suppresses the ratio. Review weak blue, zeros, saturation and unequal areas manually.

pH stays blank unless the operator supplies a confirmed slope and intercept for that session. For comparison only, the example workbook uses `--calibration 0.744 6.89`. Pass the same option on a separate CLI export to use those coefficients. The program does not derive calibration from the empty-droplet rows.

## Validation and tests

```sh
uv run cathedral.py inspect
uv run cathedral.py validate
uv run cathedral.py export
uv run pytest -q
uv run python smoke.py
```

The smoke test uses installed Google Chrome and a temporary project. Inspection writes inspection.json with sampled means, timestamps, candidate triplets and unmatched pages. Validation writes validation.csv and validation.json to projects/250811_10_1 by default. It always compares original workbook proposals, independent of review edits. The optional --workbook reader expects this exact layout and cached formulas.

### Sample results

All 2,096 pages decoded. tifffile warns about the final page pointer at EOF. There are 698 complete cycles and two trailing exposures. Only Sheet 1 rows 27–58 refer to this movie's top lane. The validation uses Pasteable columns C–F in groups of four. It excludes later subvideos, template defaults and controls with conflicting provenance.

A fixed 3 × 3 mask reproduces 109 of 128 means. For each recorded X,Y, the importer tests 3 × 3, 4 × 3, 3 × 4 and 4 × 4 ellipses against the intensity-weighted centroid, within 0.00051 px per axis. It never fits the recorded mean. There are 127 unique matches and one fallback to 3 × 3. This reconstructs 125 means within 0.00051 gray units and all four means for 29 of 32 events. The original ImageJ masks were unavailable. These checks validate measurement replay at supplied locations, not independent droplet detection or tracking.

| Sheet 1 row | Exposure | Region | Workbook mean | TIFF mean | pH difference |
|---|---|---|---:|---:|---:|
| 43 | 474 | Blue background | 10.444 | 11.444 | −0.03286 |
| 51 | 884 | Violet fluid | 43.000 | 51.000 | −0.14620 |
| 53 | 1176 | Blue fluid | 15.000 | 16.889 | +0.06261 |

The first two discrepancies have matching weighted centers. Row 53 uses the fallback. Check the original ImageJ selections before attributing a cause. All 32 formula results agree with the workbook when fed its recorded means. Full-precision TIFF values give a mean absolute pH difference of 0.00756 under the example coefficients. This is a replay comparison, not a pH accuracy estimate.

### Scope

The reader expects uniform 8-bit grayscale TIFFs with G brighter than V and V brighter than B. It identifies local triplets using sampled brightness transitions greater than one gray level. Verify channel order visually on new movies. Anomalous cycles may be missed or misidentified. Frames outside accepted triplets remain viewable. Manual mode leaves droplet identity, region placement for new events, cell count and route decisions to the operator. See [the plan](IMPLEMENTATION_PLAN.md) for further development.
