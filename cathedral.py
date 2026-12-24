"""Local review server and CLI."""

import argparse
import csv
import json
import math
import sqlite3
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from analysis_core import REGIONS, Movie, measure
from workbook import validate

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "reference_materials" / "250811_10_1.tif"
BOOK = ROOT / "reference_materials" / "250811_10 pH difference analysis copy.xlsx"


class Project:
    def __init__(self, movie, folder, calibration=None):
        self.movie, self.folder, self.calibration = movie, folder, calibration
        folder.mkdir(parents=True, exist_ok=True)
        self.info = movie.inspect()
        self.db = sqlite3.connect(folder / "review.sqlite", check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS source(hash TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS edits(
                rev INTEGER PRIMARY KEY, id TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
                reason TEXT, data TEXT
            );
        """)
        with self.db:
            row = self.db.execute("SELECT hash FROM source").fetchone()
            if row and row[0] != self.info["sha256"]:
                raise ValueError("Different TIFF. Use a separate project folder.")
            self.db.execute(
                "INSERT OR IGNORE INTO source VALUES(?)", (self.info["sha256"],)
            )
        if not self.info["pairs"]:
            raise ValueError("No complete G/V/B triplets detected")
        (folder / "inspection.json").write_text(json.dumps(self.info))

    def events(self):
        rows = self.db.execute("""SELECT data,rev FROM edits WHERE rev IN
            (SELECT max(rev) FROM edits GROUP BY id) ORDER BY json_extract(data,'$.page'),id""")
        return [dict(json.loads(data), rev=rev) for data, rev in rows]

    def check(self, e):
        if type(e["page"]) is not int or e["page"] not in self.info["pairs"]:
            raise ValueError("Invalid blue page")
        if (
            e["lane"] not in ("Top", "Bottom")
            or e["entry"] not in ("Y", "N", "U")
            or e["travel"] not in ("Y", "N", "U")
        ):
            raise ValueError("Invalid outcome")
        if e["status"] not in ("Pending", "Reviewed", "Skipped", "Rejected"):
            raise ValueError("Invalid status")
        if e["status"] == "Rejected" and not e["note"].strip():
            raise ValueError("Add a rejection reason")
        if e["cells"] != "?" and not (
            str(e["cells"]).isdigit() and 0 <= int(e["cells"]) <= 999
        ):
            raise ValueError("Enter a cell count or ?")
        if e.get("evidence"):
            p, x, y = e["evidence"]
            if not (
                1 <= p <= self.movie.n
                and 0 <= x < self.movie.w
                and 0 <= y < self.movie.h
            ):
                raise ValueError("Invalid evidence point")
        result = measure(self.movie, e, self.calibration)
        if e["status"] == "Reviewed" and len(result["regions"]) != 4:
            raise ValueError("Place all four regions before completing review")
        return result

    def save(self, event, reason):
        e = event.copy()
        self.check(e)
        if not reason.strip():
            raise ValueError("An edit reason is required")
        rev = e.pop("rev", 0)
        if not e.get("id"):
            e["id"] = uuid.uuid4().hex
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.db.execute(
                "SELECT max(rev) FROM edits WHERE id=?", (e["id"],)
            ).fetchone()[0]
            if rev != (current or 0):
                raise ValueError(
                    "Record changed in another window. Reload before editing."
                )
            cursor = self.db.execute(
                "INSERT INTO edits(id,reason,data) VALUES(?,?,?)",
                (e["id"], reason, json.dumps(e)),
            )
        return dict(e, rev=cursor.lastrowid)

    def seed(self, events):
        known = {e["id"] for e in self.events()}
        for event in events:
            if event["id"] not in known:
                self.save(
                    event,
                    "Automated track"
                    if "track" in event
                    else "Imported workbook proposal",
                )

    def export(self):
        events = self.events()
        rows = []
        for event in events:
            result = self.check(event)
            row = {
                k: v
                for k, v in event.items()
                if k not in ("rois", "evidence", "track", "anchors", "issues")
            }
            row.update(
                source=self.movie.path.name,
                violet_page=event["page"] - 1,
                green_page=event["page"] - 2,
                evidence=json.dumps(event.get("evidence")),
                flags=" | ".join(result["flags"]),
            )
            for k in ("B", "V", "ratio", "pH"):
                row[k] = result.get(k)
            for k in REGIONS:
                row[k + "_xywh"] = json.dumps(event["rois"].get(k))
                for stat, val in result["regions"].get(k, {}).items():
                    row[k + "_" + stat] = val
            rows.append(row)
        if not rows:
            raise ValueError("No saved events")
        with (self.folder / "events.csv").open("w", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=list(dict.fromkeys(k for r in rows for k in r))
            )
            writer.writeheader()
            for row in rows:
                writer.writerow(
                    {
                        k: (
                            "'" + v
                            if isinstance(v, str)
                            and v.lstrip().startswith(("=", "+", "-", "@"))
                            else v
                        )
                        for k, v in row.items()
                    }
                )
        history = [
            {"rev": r, "created": t, "reason": s, "event": json.loads(d)}
            for r, t, s, d in self.db.execute(
                "SELECT rev,created,reason,data FROM edits ORDER BY rev"
            )
        ]
        manifest = {
            "source": self.info,
            "calibration": self.calibration,
            "events": events,
            "history": history,
        }
        (self.folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return str(self.folder.resolve() / "events.csv")


def serve(initial, port, launch):
    from movie_picker import Library

    library = Library(initial, ROOT / "projects" / "opened")
    opening = threading.Lock()
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def handle(self):
            try:
                super().handle()
            except (BrokenPipeError, ConnectionResetError):
                # Browsers cancel obsolete previews during rapid scrubbing.
                pass

        def log_message(self, *args):
            pass

        def reply(self, data, mime="application/json", code=200):
            if mime == "application/json":
                data = json.dumps(data, allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header(
                "Cache-Control",
                "private,max-age=300" if mime == "image/png" else "no-store",
            )
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(data)

        def target(self):
            path = urlparse(self.path).path
            if path.startswith("/movies/"):
                key, _, tail = path[len("/movies/") :].partition("/")
                return library.projects.get(key), "/" + tail
            return initial, path

        def do_GET(self):
            with lock:
                self.get_locked()

        def get_locked(self):
            if self.headers.get("Host") != host:
                return self.send_error(403)
            project, path = self.target()
            if project is None:
                return self.reply(
                    b'Project no longer open. <a href="/">Return to the reviewer</a> to select the TIFF again.',
                    "text/html",
                    404,
                )
            if path == "/movies":
                return self.reply(library.choices(project))
            if path in ("/", "/review.js", "/style.css"):
                mime = {
                    "/": "text/html; charset=utf-8",
                    "/review.js": "text/javascript",
                    "/style.css": "text/css",
                }[path]
                return self.reply(
                    (ROOT / ("index.html" if path == "/" else path[1:])).read_bytes(),
                    mime,
                )
            comparison = (project.folder / "tracking_validation.csv").exists()
            batch_report = (project.folder / "summary.json").exists() and (
                project.folder / "batch.json"
            ).exists()
            if path == "/report" and batch_report:
                from batch_report import render

                return self.reply(
                    render(project.folder, live=True).encode(),
                    "text/html; charset=utf-8",
                )
            if path == "/validation" and comparison:
                from tracking_validation import comparison_page

                return self.reply(
                    comparison_page(project.folder), "text/html; charset=utf-8"
                )
            if path == "/state":
                return self.reply(
                    {
                        "info": project.info,
                        "mode": "batch" if batch_report else "manual",
                        "comparison": comparison,
                        "batch": batch_report,
                        "events": project.events(),
                        "calibration": project.calibration,
                    }
                )
            if path.startswith("/frame/") and path[7:].isdigit():
                n = int(path[7:])
                if 1 <= n <= project.movie.n:
                    return self.reply(project.movie.preview(n), "image/png")
            self.send_error(404)

        def do_POST(self):
            if (
                self.headers.get("Origin") != "http://" + host
                or self.headers.get("Content-Type") != "application/json"
            ):
                return self.send_error(403)
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 65536:
                    return self.send_error(413)
                body = json.loads(self.rfile.read(length))
                project, path = self.target()
                if project is None:
                    return self.send_error(404)
                if path == "/open":
                    if not opening.acquire(blocking=False):
                        return self.reply(
                            {"error": "Another TIFF is opening. Try again shortly."},
                            code=409,
                        )
                    try:
                        url = library.open(body["choice"], body["mode"])
                    except (
                        OSError,
                        ValueError,
                        RuntimeError,
                        sqlite3.Error,
                        IndexError,
                    ) as exc:
                        return self.reply(
                            {"error": str(exc) or "Could not read TIFF"}, code=400
                        )
                    finally:
                        opening.release()
                    return self.reply({"url": url})
                with lock:
                    self.post_locked(project, path, body)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                self.reply({"error": str(exc)}, code=400)

        def post_locked(self, project, path, body):
            if path == "/measure":
                return self.reply(project.check(body))
            if path == "/save":
                return self.reply(project.save(body["event"], body["reason"]))
            if path == "/export":
                return self.reply({"path": project.export()})
            self.send_error(404)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        host = "127.0.0.1:" + str(server.server_port)
        print("Review at http://" + host, flush=True)
        if launch:
            webbrowser.open("http://" + host)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "batch",
            "analyze",
            "validate-tracks",
            "inspect",
            "review",
            "validate",
            "export",
        ],
        nargs="?",
        default="review",
    )
    parser.add_argument(
        "--tracks",
        action="store_true",
        help="Review automated proposals instead of workbook events",
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Open a completed batch with review or export",
    )
    parser.add_argument(
        "--manifest", type=Path, help="Ordered JSON list of TIFF paths for batch"
    )
    parser.add_argument(
        "--controls", type=Path, help="Confirmed control ratios for one batch"
    )
    parser.add_argument("--movie", type=Path, default=SAMPLE)
    parser.add_argument("--project", type=Path)
    parser.add_argument("--workbook", type=Path)
    parser.add_argument(
        "--blank", action="store_true", help="Skip sample proposal import"
    )
    parser.add_argument(
        "--calibration", nargs=2, type=float, metavar=("SLOPE", "INTERCEPT")
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    tracking = args.tracks or args.command in ("analyze", "validate-tracks")
    batch_mode = args.command == "batch" or args.batch
    if (
        args.batch
        and args.command not in ("review", "export")
        or batch_mode
        and args.tracks
    ):
        parser.error(
            "Use batch to process movies, or review/export --batch to open results"
        )
    if (args.manifest or args.controls) and args.command != "batch":
        parser.error("Use batch for manifests and controls")
    folder = args.project or ROOT / "projects" / (
        args.movie.stem + ("-batch" if batch_mode else "-tracks" if tracking else "")
    )
    calibration = None
    if args.calibration:
        if not all(map(math.isfinite, args.calibration)):
            parser.error("Calibration must be finite")
        calibration = dict(zip(("slope", "intercept"), args.calibration))
    if args.command == "batch":
        from batch import run

        movies = [args.movie]
        if args.manifest:
            if args.controls or args.workbook:
                parser.error(
                    "Use separate single-movie runs for per-source controls or workbook comparisons"
                )
            entries = json.loads(args.manifest.read_text())
            if (
                not isinstance(entries, list)
                or not entries
                or not all(isinstance(x, str) for x in entries)
            ):
                parser.error("Manifest must be a nonempty JSON array of TIFF paths")
            movies = [(args.manifest.parent / x).resolve() for x in entries]
            if len(set(movies)) != len(movies):
                parser.error("Repeated movie in manifest")
            folder = args.project or ROOT / "projects" / (args.manifest.stem + "-batch")
        summaries = []
        for index, movie in enumerate(movies, 1):
            target = folder / f"{index:03}-{movie.stem}" if args.manifest else folder
            project = Project(Movie(movie), target, calibration)
            try:
                summary = run(project, args.workbook, args.controls)
                summaries.append(dict(folder=target.name, **summary))
                print(target, json.dumps(summary, indent=2), flush=True)
            finally:
                project.movie.page.cache_clear()
                project.movie.file.close()
                project.db.close()
        if args.manifest:
            (folder / "runs.json").write_text(json.dumps(summaries, indent=2))
        return
    if batch_mode:
        if not (folder / "batch.json").exists():
            parser.error("Run batch first")
        if calibration:
            parser.error("The batch stores its own calibration")
        calibration = json.loads((folder / "batch.json").read_text())["calibration"]
    elif (folder / "batch.json").exists():
        parser.error("Use --batch to open this project")
    project = Project(Movie(args.movie), folder, calibration)
    print(
        project.info["pages"],
        "pages,",
        len(project.info["pairs"]),
        "complete cycles;",
        folder,
        flush=True,
    )
    if batch_mode:
        if args.command == "export":
            print(project.export())
        else:
            serve(project, args.port, not args.no_browser)
        return
    if not tracking and args.command == "review" and (folder / "tracks.json").exists():
        parser.error("Use --tracks to review this tracking project")
    if tracking and args.command != "export":
        if any(e["id"].startswith("row-") for e in project.events()):
            parser.error("Choose a separate project for automated tracks")
        if args.command == "analyze" or not (folder / "tracks.json").exists():
            from tracking import analyze

            proposals = analyze(project.movie, project.info, folder)
            print(len(proposals), "candidate tracks")
        if args.command == "validate-tracks":
            from tracking_validation import validate_tracks

            print(
                json.dumps(
                    validate_tracks(
                        project.movie, project.info, args.workbook or BOOK, folder
                    ),
                    indent=2,
                )
            )
        if args.command in ("review", "analyze"):
            frozen = json.loads((folder / "tracks.json").read_text())
            if frozen["source"] != project.info["sha256"]:
                parser.error("Predictions belong to a different movie")
            project.seed(frozen["events"])
    if args.command == "export":
        print(project.export())
    if args.command == "validate" or (
        args.command == "review"
        and not tracking
        and not args.blank
        and (args.workbook or args.movie.resolve() == SAMPLE)
    ):
        events, report = validate(
            project.movie, project.info, args.workbook or BOOK, folder
        )
        print(json.dumps(report, indent=2), flush=True)
        if args.command == "review":
            project.seed(events)
    if args.command == "review":
        serve(project, args.port, not args.no_browser)


if __name__ == "__main__":
    main()
