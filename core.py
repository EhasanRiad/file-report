"""Core logic (no Qt): persistent sqlite index, search, organize,
duplicates, zip browsing. Testable headless."""
import hashlib
import os
import shutil
import sqlite3
import time
import zipfile
from dataclasses import dataclass

VERSION = "3.0.0"
APP_NAME = "ফাইল ম্যানেজার"
DEVELOPER = "ইহসান রিয়াদ / Ehasan Riad"
DEVELOPER_URL = "https://facebook.com/EhasanRiad"

SKIP_DIRS = {"$recycle.bin", "system volume information", "$winreagent",
             "recovery", "config.msi"}

CATEGORIES = {
    "ছবি": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".ico", ".heic"},
    "ভিডিও": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv"},
    "অডিও": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"},
    "ডকুমেন্ট": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
                 ".txt", ".md", ".rtf", ".odt", ".csv"},
    "জিপ": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "প্রোগ্রাম": {".exe", ".msi", ".apk", ".bat", ".ps1"},
}
EXT_CATEGORY = {e: c for c, exts in CATEGORIES.items() for e in exts}
FILTER_EXTS = {
    "doc": CATEGORIES["ডকুমেন্ট"],
    "image": CATEGORIES["ছবি"],
    "video": CATEGORIES["ভিডিও"],
}


def fmt_size(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def fmt_date(ts):
    if not ts:
        return "—"
    lt = time.localtime(ts)
    today = time.localtime()
    if (lt.tm_year, lt.tm_yday) == (today.tm_year, today.tm_yday):
        return "আজ"
    if (lt.tm_year, lt.tm_yday) == (today.tm_year, today.tm_yday - 1):
        return "গতকাল"
    return time.strftime("%Y-%m-%d", lt)


def app_data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.local/share")
    path = os.path.join(base, "FileManagerQt")
    os.makedirs(path, exist_ok=True)
    return path


@dataclass
class Entry:
    path: str
    name: str
    size: int = 0
    mtime: float = 0
    is_dir: bool = False

    @property
    def ext(self):
        return os.path.splitext(self.name)[1].lower()


class IndexDB:
    """Persistent index. Commits incrementally during scan, so closing
    the app mid-scan keeps everything found so far; next launch loads
    it instantly and only refreshes stale roots."""

    def __init__(self, db_path=None):
        self.db_path = db_path or os.path.join(app_data_dir(), "index.db")
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS files(
                path TEXT PRIMARY KEY, name TEXT, name_lower TEXT,
                ext TEXT, size INTEGER, mtime REAL, is_dir INTEGER,
                root TEXT, scan_id INTEGER);
            CREATE INDEX IF NOT EXISTS idx_name ON files(name_lower);
            CREATE INDEX IF NOT EXISTS idx_size ON files(size);
            CREATE INDEX IF NOT EXISTS idx_mtime ON files(mtime);
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
        """)
        self.conn.commit()

    def close(self):
        self.conn.commit()
        self.conn.close()

    def meta_get(self, key, default=None):
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def meta_set(self, key, value):
        self.conn.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, str(value)))

    def count(self):
        return self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]

    def root_done_at(self, root):
        v = self.meta_get("root_done:" + root)
        return float(v) if v else 0.0

    def scan_root(self, root, progress=None, stop=None, batch=2000):
        """Scan one root, committing every `batch` entries. Returns count.
        Entries from previous scans under this root that vanished are
        removed only after a COMPLETE scan (partial scan never deletes)."""
        root = os.path.abspath(root)
        scan_id = int(time.time() * 1000)
        found = 0
        buf = []
        started = time.time()

        def flush():
            if buf:
                self.conn.executemany(
                    "INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?,?,?)", buf)
                self.conn.commit()          # <-- persistence point
                buf.clear()

        stack = [root]
        while stack:
            if stop is not None and stop.is_set():
                flush()
                return found, False
            folder = stack.pop()
            try:
                with os.scandir(folder) as it:
                    entries = list(it)
            except OSError:
                continue
            for e in entries:
                try:
                    is_dir = e.is_dir(follow_symlinks=False)
                    if is_dir:
                        if e.name.lower() in SKIP_DIRS:
                            continue
                        stack.append(e.path)
                        size, mtime = 0, e.stat(follow_symlinks=False).st_mtime
                    else:
                        st = e.stat(follow_symlinks=False)
                        size, mtime = st.st_size, st.st_mtime
                except OSError:
                    continue
                buf.append((e.path, e.name, e.name.lower(),
                            os.path.splitext(e.name)[1].lower(),
                            size, mtime, 1 if is_dir else 0, root, scan_id))
                found += 1
                if len(buf) >= batch:
                    flush()
                    if progress:
                        progress(found, time.time() - started)
        flush()
        # complete: drop vanished entries of this root
        self.conn.execute(
            "DELETE FROM files WHERE root=? AND scan_id<>?", (root, scan_id))
        self.meta_set("root_done:" + root, time.time())
        self.conn.commit()
        if progress:
            progress(found, time.time() - started)
        return found, True

    def refresh_dir(self, folder):
        """Watcher hook: re-index one directory (non-recursive)."""
        folder = os.path.abspath(folder)
        try:
            names = {e.name: e for e in os.scandir(folder)}
        except OSError:
            return
        rows = self.conn.execute(
            "SELECT path FROM files WHERE path LIKE ? AND path NOT LIKE ?",
            (folder + os.sep + "%", folder + os.sep + "%" + os.sep + "%")).fetchall()
        for (p,) in rows:
            if os.path.basename(p) not in names:
                self.conn.execute("DELETE FROM files WHERE path=?", (p,))
        root = self._root_of(folder)
        for e in names.values():
            try:
                is_dir = e.is_dir(follow_symlinks=False)
                st = e.stat(follow_symlinks=False)
                self.conn.execute(
                    "INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?,?,?)",
                    (e.path, e.name, e.name.lower(),
                     os.path.splitext(e.name)[1].lower(),
                     0 if is_dir else st.st_size, st.st_mtime,
                     1 if is_dir else 0, root, int(time.time() * 1000)))
            except OSError:
                continue
        self.conn.commit()

    def _root_of(self, path):
        row = self.conn.execute(
            "SELECT root FROM files WHERE ? LIKE root || '%' LIMIT 1",
            (path,)).fetchone()
        return row[0] if row else os.path.splitdrive(path)[0] + os.sep

    def search(self, query, filter_key="all", limit=60):
        q = query.strip().lower()
        if not q:
            return [], 0
        like = "%" + q.replace("%", "\\%").replace("_", "\\_") + "%"
        prefix = q.replace("%", "\\%").replace("_", "\\_") + "%"
        where = "name_lower LIKE ? ESCAPE '\\'"
        params = [like]
        if filter_key in FILTER_EXTS:
            exts = sorted(FILTER_EXTS[filter_key])
            where += " AND ext IN (%s)" % ",".join("?" * len(exts))
            params += exts
        elif filter_key == "today":
            midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
            where += " AND mtime >= ?"
            params.append(midnight)
        total = self.conn.execute(
            f"SELECT COUNT(*) FROM files WHERE {where}", params).fetchone()[0]
        rows = self.conn.execute(
            f"""SELECT path,name,size,mtime,is_dir FROM files WHERE {where}
                ORDER BY (name_lower LIKE ? ESCAPE '\\') DESC,
                         is_dir DESC, length(name), mtime DESC LIMIT ?""",
            params + [prefix, limit]).fetchall()
        return [Entry(*r[:4], bool(r[4])) for r in rows], total

    def largest(self, limit=200):
        rows = self.conn.execute(
            "SELECT path,name,size,mtime,is_dir FROM files "
            "WHERE is_dir=0 ORDER BY size DESC LIMIT ?", (limit,)).fetchall()
        return [Entry(*r[:4], bool(r[4])) for r in rows]

    def oldest(self, days=180, limit=500):
        cutoff = time.time() - days * 86400
        rows = self.conn.execute(
            "SELECT path,name,size,mtime,is_dir FROM files "
            "WHERE is_dir=0 AND mtime<? AND mtime>0 ORDER BY mtime LIMIT ?",
            (cutoff, limit)).fetchall()
        return [Entry(*r[:4], bool(r[4])) for r in rows]

    def largest_folders(self, limit=100):
        rows = self.conn.execute(
            """SELECT substr(path,1,length(path)-length(name)-1) AS folder,
                      SUM(size) AS total, COUNT(*) AS n
               FROM files WHERE is_dir=0 GROUP BY folder
               ORDER BY total DESC LIMIT ?""", (limit,)).fetchall()
        return [Entry(path=r[0] or os.sep, name=os.path.basename(r[0]) or r[0],
                      size=r[1], mtime=0, is_dir=True) for r in rows]

    def same_name_size_count(self, name, size, exclude_path):
        return self.conn.execute(
            "SELECT COUNT(*) FROM files WHERE name_lower=? AND size=? AND path<>?",
            (name.lower(), size, exclude_path)).fetchone()[0]


# ---------------------------------------------------------------------------
# Organize / duplicates / zip
# ---------------------------------------------------------------------------

def organize_plan(folder):
    plan = []
    for name in sorted(os.listdir(folder)):
        src = os.path.join(folder, name)
        if not os.path.isfile(src):
            continue
        cat = EXT_CATEGORY.get(os.path.splitext(name)[1].lower(), "অন্যান্য")
        dst = os.path.join(folder, cat, name)
        if os.path.abspath(src) != os.path.abspath(dst):
            plan.append((src, dst))
    return plan


def unique_path(dst):
    if not os.path.exists(dst):
        return dst
    base, ext = os.path.splitext(dst)
    i = 1
    while os.path.exists(f"{base} ({i}){ext}"):
        i += 1
    return f"{base} ({i}){ext}"


def execute_moves(plan):
    done = []
    for src, dst in plan:
        dst = unique_path(dst)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        done.append((dst, src))          # undo pairs
    return done


def undo_moves(pairs):
    for src, dst in pairs:
        if os.path.exists(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(src, unique_path(dst) if os.path.exists(dst) else dst)


def find_duplicates(folders, progress=None):
    by_size = {}
    for folder in folders:
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS]
            for fn in filenames:
                p = os.path.join(dirpath, fn)
                try:
                    size = os.path.getsize(p)
                except OSError:
                    continue
                if size > 0:
                    by_size.setdefault(size, []).append(p)
    groups = []
    candidates = [(s, ps) for s, ps in by_size.items() if len(ps) > 1]
    total = sum(len(ps) for _, ps in candidates)
    hashed = 0
    for size, paths in candidates:
        by_hash = {}
        for p in paths:
            try:
                h = hashlib.sha256()
                with open(p, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                        h.update(chunk)
                by_hash.setdefault(h.hexdigest(), []).append(p)
            except OSError:
                pass
            hashed += 1
            if progress:
                progress(hashed, total)
        for ps in by_hash.values():
            if len(ps) > 1:
                groups.append((size, sorted(ps)))
    groups.sort(key=lambda g: -g[0] * (len(g[1]) - 1))
    return groups


class ZipBrowse:
    """Browse a .zip inside the app as a virtual folder."""

    def __init__(self, zip_path):
        self.zip_path = zip_path
        self.zf = zipfile.ZipFile(zip_path)
        self.infos = {i.filename: i for i in self.zf.infolist()}

    def children(self, prefix=""):
        """prefix like 'folder/sub/' -> (dirs, files) Entry lists."""
        dirs, files, seen = [], [], set()
        for name, info in self.infos.items():
            if not name.startswith(prefix) or name == prefix:
                continue
            rest = name[len(prefix):]
            head, _, tail = rest.partition("/")
            if tail or name.endswith("/"):
                if head not in seen:
                    seen.add(head)
                    dirs.append(Entry(prefix + head + "/", head, 0,
                                      self._mtime(info), True))
            else:
                files.append(Entry(name, head, info.file_size,
                                   self._mtime(info), False))
        dirs.sort(key=lambda e: e.name.lower())
        files.sort(key=lambda e: e.name.lower())
        return dirs + files

    @staticmethod
    def _mtime(info):
        try:
            return time.mktime(info.date_time + (0, 0, -1))
        except Exception:
            return 0

    def read(self, name, cap=2 * 1024 * 1024):
        with self.zf.open(name) as fh:
            return fh.read(cap)

    def extract(self, names, dest_dir):
        """Extract entries (files or folder prefixes) safely."""
        dest_dir = os.path.abspath(dest_dir)
        out = []
        for name in names:
            targets = [n for n in self.infos
                       if n == name or n.startswith(name.rstrip("/") + "/")]
            for t in targets:
                if t.endswith("/"):
                    continue
                rel = t[len(name.rstrip("/")) + 1:] if name.endswith("/") else \
                    os.path.basename(t)
                dst = os.path.abspath(os.path.join(dest_dir, rel))
                if not dst.startswith(dest_dir + os.sep):
                    continue                      # zip-slip guard
                dst = unique_path(dst)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with self.zf.open(t) as src, open(dst, "wb") as fh:
                    shutil.copyfileobj(src, fh)
                out.append(dst)
        return out

    def extract_all(self, dest_dir):
        return self.extract([n for n in self.infos if not n.endswith("/")],
                            dest_dir) if False else self._extract_all(dest_dir)

    def _extract_all(self, dest_dir):
        dest_dir = os.path.abspath(dest_dir)
        out = []
        for name, info in self.infos.items():
            if name.endswith("/"):
                continue
            dst = os.path.abspath(os.path.join(dest_dir, name))
            if not dst.startswith(dest_dir + os.sep):
                continue
            dst = unique_path(dst)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with self.zf.open(name) as src, open(dst, "wb") as fh:
                shutil.copyfileobj(src, fh)
            out.append(dst)
        return out


def make_zip(paths, zip_path):
    zip_path = unique_path(zip_path)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in paths:
            if os.path.isdir(p):
                base = os.path.dirname(os.path.abspath(p))
                for dirpath, _, filenames in os.walk(p):
                    for fn in filenames:
                        full = os.path.join(dirpath, fn)
                        zf.write(full, os.path.relpath(full, base))
            else:
                zf.write(p, os.path.basename(p))
    return zip_path


def fixed_drives():
    if os.name == "nt":
        import string
        return [f"{c}:\\" for c in string.ascii_uppercase
                if os.path.exists(f"{c}:\\")]
    return [os.path.expanduser("~")]


def drive_usage(path):
    try:
        total, used, free = shutil.disk_usage(path)
        return used, total
    except OSError:
        return 0, 0
