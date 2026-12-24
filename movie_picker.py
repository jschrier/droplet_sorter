"""Local TIFF selection. Only native picks and listed file IDs reach the reader."""

import hashlib
import subprocess
import sys
from pathlib import Path


def browse():
    # Native dialogs run on the server's desktop, outside HTTP worker threads.
    if sys.platform == "darwin":
        cmd = [
            "/usr/bin/osascript",
            "-e",
            """
        try
            set chosen to choose file with prompt "Open a Cathedral TIFF stack" of type {"public.tiff", "tif", "tiff"}
            return POSIX path of chosen
        on error number -128
            return ""
        end try
        """,
        ]
    else:
        cmd = [
            sys.executable,
            "-c",
            """
from tkinter import Tk, filedialog
root=Tk()
root.withdraw()
print(filedialog.askopenfilename(title="Open a Cathedral TIFF stack",filetypes=[("TIFF","*.tif *.tiff *.TIF *.TIFF")]))
root.destroy()
""",
        ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode:
        raise ValueError(
            "Desktop file picker unavailable. Choose a listed TIFF or launch with --movie."
        )
    path = result.stdout.rstrip("\r\n")
    return Path(path) if path else None


class Library:
    """Keep each tab bound to its project, including when another tab switches files."""

    def __init__(self, initial, root):
        self.root = root
        self.projects = {"": initial}
        self.files = {}
        self.mode = "batch" if (initial.folder / "batch.json").exists() else "manual"
        self.remember(initial.movie.path)

    def remember(self, path):
        path = path.resolve()
        key = hashlib.sha256(str(path).encode()).hexdigest()[:20]
        self.files[key] = path
        return key

    def choices(self, current):
        parent = current.movie.path.resolve().parent
        for p in sorted(parent.iterdir()):
            if (
                p.suffix.lower() in (".tif", ".tiff")
                and p.is_file()
                and not p.is_symlink()
            ):
                self.remember(p)
        return [
            {
                "key": key,
                "name": p.name,
                "folder": p.parent.name,
                "active": p == current.movie.path.resolve(),
            }
            for key, p in self.files.copy().items()
            if p.is_file()
        ]

    def open(self, choice, mode):
        from analysis_core import Movie

        if mode not in ("manual", "batch"):
            raise ValueError("Select a review mode")
        if choice == "browse":
            path = browse()
            if path is None:
                return None
            choice = self.remember(path)
        path = self.files.get(choice)
        if (
            not path
            or not path.is_file()
            or path.suffix.lower() not in (".tif", ".tiff")
        ):
            raise ValueError("Choose a readable .tif or .tiff file")
        initial = self.projects[""]
        if path == initial.movie.path.resolve() and mode == self.mode:
            return "/"
        key = choice + "-" + mode
        if key not in self.projects:
            movie = Movie(path)
            project = None
            try:
                folder = self.root / key
                project = type(initial)(movie, folder)
                if mode == "batch":
                    from batch import run

                    run(project)
                self.projects[key] = project
            except Exception:
                movie.file.close()
                if project is not None:
                    project.db.close()
                raise
        return "/movies/" + key + "/"
