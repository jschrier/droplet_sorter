# Working on Cathedral

Read [README.md](README.md) for workflows and [ROADMAP.md](ROADMAP.md) for current limits and priorities. [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) records the original design.

- Use Python 3.11+ and `uv sync`. Run `uv run pytest -q` and `uv run ruff check .`. For UI changes also run `node --check review.js` and `uv run python smoke.py` (requires Chrome). Sample tests may skip when reference files are absent.
- Start with `cathedral.py` for CLI, storage and HTTP routes. The UI is `index.html`, `review.js` and `style.css`. Tracking, measurement and batch orchestration live in `tracking.py`, `photometry.py`, `analysis_core.py` and `batch.py`.
- Treat `reference_materials/` as read-only. Use a fresh `--project` folder for experiments. Some existing project files are tracked. Check `git status` and exclude generated data and user review records from code commits.
- Keep TIFF reads bounded. Page numbers exposed to reviewers and workbooks are one-based. Green, violet and blue are consecutive exposures. Measure raw pixels independently of display gain.
- Keep image predictions independent of workbook labels and human edits. Preserve unknown outcomes and separate rail entry from travel. Report coverage alongside agreement. Never silently apply the sample pH calibration.
- Update the README for workflow changes and the roadmap when milestones or validation results change.
