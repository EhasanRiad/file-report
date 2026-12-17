import os
import sys
import tempfile


def self_test():
    """Headless logic test; writes report next to temp, exit code matters."""
    import core
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        root = os.path.join(tmp, "tree")
        os.makedirs(os.path.join(root, "sub"))
        files = {
            "প্রাইস-লিস্ট.pdf": b"price" * 100,
            "প্রাইস-আপডেট.docx": b"update" * 50,
            "photo.jpg": b"\xff\xd8" * 200,
            os.path.join("sub", "প্রাইস-চার্ট.xlsx"): b"chart" * 10,
            "dup-a.bin": b"same-content",
            "dup-b.bin": b"same-content",
        }
        for name, data in files.items():
            with open(os.path.join(root, name), "wb") as fh:
                fh.write(data)
        old = os.path.join(root, "old.log")
        with open(old, "wb") as fh:
            fh.write(b"old" * 1000)
        past = __import__("time").time() - 200 * 86400
        os.utime(old, (past, past))

        db_path = os.path.join(tmp, "index.db")
        db = core.IndexDB(db_path)
        found, complete = db.scan_root(root)
        if not complete or found < 7:
            failures.append(f"scan found={found} complete={complete}")
        db.close()

        # PERSISTENCE: reopen, search WITHOUT rescanning
        db = core.IndexDB(db_path)
        results, total = db.search("প্রাইস")
        if total != 3 or not results[0].name.startswith("প্রাইস"):
            failures.append(f"persist search total={total}")
        results, total = db.search("প্রাইস", "doc")
        if total != 3:
            failures.append(f"doc filter total={total}")
        results, total = db.search("photo", "image")
        if total != 1:
            failures.append(f"image filter total={total}")
        if not db.largest(1) or db.largest(1)[0].name != "old.log":
            failures.append("largest wrong")
        if not db.oldest() or db.oldest()[0].name != "old.log":
            failures.append("oldest wrong")
        db.close()

        # in-memory instant search over the same index
        mem = core.MemIndex()
        mem.load_db(db_path)
        hits, total, _ = mem.search("প্রাইস")
        if total != 3 or not hits[0].name.startswith("প্রাইস"):
            failures.append(f"mem search total={total}")

        # duplicates
        groups = core.find_duplicates([root])
        if len(groups) != 1 or len(groups[0][1]) != 2:
            failures.append(f"dup groups={len(groups)}")

        # organize + undo
        org = os.path.join(tmp, "org")
        os.makedirs(org)
        for name in ("a.jpg", "b.pdf", "c.mp4", "d.xyz"):
            open(os.path.join(org, name), "wb").write(b"x")
        plan = core.organize_plan(org)
        undo = core.execute_moves(plan)
        if not os.path.exists(os.path.join(org, "ছবি", "a.jpg")):
            failures.append("organize failed")
        core.undo_moves(undo)
        if not os.path.exists(os.path.join(org, "a.jpg")):
            failures.append("undo failed")

        # zip browse inside + extract + traversal guard
        zpath = core.make_zip([os.path.join(root, "প্রাইস-লিস্ট.pdf"),
                               os.path.join(root, "sub")],
                              os.path.join(tmp, "test.zip"))
        zb = core.ZipBrowse(zpath)
        names = [e.name for e in zb.children("")]
        if "প্রাইস-লিস্ট.pdf" not in names or "sub" not in names:
            failures.append(f"zip children={names}")
        inner = [e.name for e in zb.children("sub/")]
        if inner != ["প্রাইস-চার্ট.xlsx"]:
            failures.append(f"zip inner={inner}")
        out_dir = os.path.join(tmp, "out")
        os.makedirs(out_dir)
        extracted = zb.extract(["প্রাইস-লিস্ট.pdf"], out_dir)
        zb.zf.close()
        if not extracted or not os.path.exists(extracted[0]):
            failures.append("zip extract failed")

    report = ("SELF-TEST PASS" if not failures
              else "SELF-TEST FAIL: " + "; ".join(failures))
    try:
        with open(os.path.join(tempfile.gettempdir(), "fmqt-selftest.txt"),
                  "w", encoding="utf-8") as fh:
            fh.write(report)
    except OSError:
        pass
    try:
        print(report)
    except Exception:
        pass  # windowed exe has no stdout
    return 0 if not failures else 1


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    import app
    sys.exit(app.run(sys.argv))
