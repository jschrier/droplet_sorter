# Cathedral implementation status and roadmap

**Current milestone — Phase 3, commit `cca8574`.** The reviewer and batch pipeline are ready for a supervised trial with the experimenter. Unattended scientific use still needs independent validation. The [README](README.md) covers operation and the [implementation plan](IMPLEMENTATION_PLAN.md) explains the original design. Its numbered sections are engineering tasks, while the phases below describe delivery milestones.

## What works today

| Phase | Implemented | Remaining limits |
| --- | --- | --- |
| 1 · Assisted review | Read large TIFFs, inspect synchronized green/violet/blue crops, place fluid and background regions, record routes, save revisions and export results. | The operator must verify identity, exposure order and region placement. |
| 2 · Tracking | Link fluorescent markers across green exposures in both lanes. Display paths, gaps and a moving close-up. Propose top-lane rail entry and travel. | Bottom outcomes and definite rail non-entry remain unresolved. Closely spaced droplets can exchange identities. |
| 3 · Batch analysis | Process individual movies or manifests, align violet and blue measurements, compute corrected ratios, grade proposals, generate review queues, sample records for audit and compare with a workbook. | Automation assumes the sample chip alignment. Grades are heuristic. pH requires explicit coefficients or verified controls. |

The reviewer also supports TIFF selection, field help, an optional quick start and export notifications. Use **Needs review** to inspect flagged events and the batch report’s **Spot checks** to audit automatic calls.

## What the sample establishes

The development movie `250811_10_1.tif` contains 2,096 pages. Batch analysis found 209 fluorescent marker tracks, including 94 top and 115 bottom. It produced 205 ratios and 64 records with both a ratio and definite travel. Of those, 33 passed both quality checks. The review queue contains 176 records, including every bottom track. These counts describe proposals. Empty droplets can be missed and multiple markers can belong to one droplet.

| Comparison with the 32 applicable workbook rows | Result |
| --- | --- |
| Unique spatial matches with an automated ratio | 30 of 32 |
| Definite travel calls with a ratio | 20 of 32 (62.5%) |
| Travel agreement among definite calls | 20 of 20, including 4 traveled and 16 through |
| Unresolved references | 10 matched with unknown travel, 2 unmatched |
| Passed both automatic quality checks | 10 of 32 (31.25%) |
| Mean absolute B/V difference across 30 matches | 0.0621 |
| Mean absolute pH difference on the workbook scale across 30 matches | 0.0462 |

The workbook examples are all top-lane, single-cell, rail-entry-positive records. The movie informed development. Agreement on these selected cases cannot establish detection recall, identity accuracy through the fork, or performance on new experiments. The pH comparison uses the workbook equation for comparison only. It does not establish absolute pH accuracy.

## Next step — run a supervised pilot

Ask the experimenter to review an automatic call and a flagged track, then try an independent movie. Collect corrections, time per usable record, and examples where the software loses identity. Before changing the gates, request marked examples of entry, non-entry, sustained travel and bypass in **both lanes**. Confirm the intended droplet population, exposure timing and order, continuity between files, empty-control provenance, reference pH and correction procedure. Obtain original ImageJ selections if available.

## Phase 4 · Generalize to other recordings

- **High priority:** Add editable, reusable geometry profiles for measurement areas, backgrounds, necks, paths and gates. Register profiles to fixed chip landmarks, detect drift and flag incompatible alignment.
- **High priority:** Implement bottom-lane sorting and explicit non-entry detection using confirmed examples. Preserve unknown outcomes when evidence is insufficient.
- **Medium priority:** Improve wavelength identification using structural contrast, metadata or operator confirmation. Detect missing or repeated exposures and prevent pairing across ambiguous boundaries.

**Milestone check:** On independently acquired movies, verify profile placement and channel order before scoring. Demonstrate both lane directions and verified bypass cases, including examples that should remain unknown.

## Phase 5 · Improve tracking and measurements

- **High priority:** Reduce identity swaps at crossings and merges. Compare forward and backward links, retain competing candidates and make ambiguous fragments easier to review.
- **Medium priority:** Evaluate distance-versus-time plots (kymographs) against the current tracker. Test whether they recover fast passages without increasing false links.
- **Medium priority:** Detect droplets independently of green markers, distinguish empty and multicell droplets, and improve cell exclusion and background placement. Keep uncertain controls out of calibration.
- Improve automatic coverage while measuring errors separately for automatic and flagged cases. Audit both groups.

**Milestone check:** Compare against the Phase 3 baseline on the same held-out clips. Report identity swaps, missed and duplicate events, outcome errors, measurement differences and abstentions together.

## Phase 6 · Validate and prepare for release

- Independently annotate complete early, middle and late windows from multiple experiments. Include both lanes, rare outcomes, weak signals and difficult crossings. Have a second reader repeat measurements and adjudicate disagreements.
- Confirm the calibration workflow and assess control drift. Agree with the experimenter on acceptable measurement error, false-link rate and minimum coverage before enabling unattended use for each lane and condition.
- Expand failure tests for illumination changes, damaged files, stationary debris and overlapping droplets. Benchmark runtime, peak memory, frame-seek latency and reviewer time against ImageJ.
- Export annotated evidence images alongside tables. Package the application and verify installation, recovery and export on a clean target machine.

**Release check:** Publish results on independent movies with denominators, uncertainty and failure examples. Keep unvalidated conditions in assisted review.
