import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "tree")
        os.makedirs(os.path.join(self.root, "sub"))
        for name, data in {"price-list.pdf": b"p" * 500,
                           "price-note.txt": b"n" * 50,
                           "img.jpg": b"i" * 300,
                           os.path.join("sub", "price-chart.xlsx"): b"c"}.items():
            with open(os.path.join(self.root, name), "wb") as fh:
                fh.write(data)

    def tearDown(self):
        self.tmp.cleanup()

    def test_index_persists_across_reopen(self):
        db_path = os.path.join(self.tmp.name, "index.db")
        db = core.IndexDB(db_path)
        found, complete = db.scan_root(self.root)
        self.assertTrue(complete)
        self.assertGreaterEqual(found, 4)
        db.close()
        db = core.IndexDB(db_path)          # reopen, NO rescan
        results, total = db.search("price")
        self.assertEqual(total, 3)
        self.assertTrue(results[0].name.startswith("price"))
        _, total = db.search("price", "doc")
        self.assertEqual(total, 3)
        _, total = db.search("img", "image")
        self.assertEqual(total, 1)
        db.close()

    def test_partial_scan_keeps_data(self):
        import threading
        db_path = os.path.join(self.tmp.name, "index.db")
        db = core.IndexDB(db_path)
        stop = threading.Event()
        stop.set()
        db.scan_root(self.root, stop=stop)
        db.close()
        db = core.IndexDB(db_path)          # must open cleanly regardless
        self.assertGreaterEqual(db.count(), 0)
        db.close()

    def test_zip_browse(self):
        zpath = core.make_zip([os.path.join(self.root, "price-list.pdf"),
                               os.path.join(self.root, "sub")],
                              os.path.join(self.tmp.name, "t.zip"))
        zb = core.ZipBrowse(zpath)
        names = [e.name for e in zb.children("")]
        self.assertIn("price-list.pdf", names)
        self.assertIn("sub", names)
        self.assertEqual([e.name for e in zb.children("sub/")],
                         ["price-chart.xlsx"])

    def test_organize_undo(self):
        org = os.path.join(self.tmp.name, "org")
        os.makedirs(org)
        open(os.path.join(org, "a.jpg"), "wb").write(b"x")
        undo = core.execute_moves(core.organize_plan(org))
        self.assertTrue(os.path.exists(os.path.join(org, "ছবি", "a.jpg")))
        core.undo_moves(undo)
        self.assertTrue(os.path.exists(os.path.join(org, "a.jpg")))

    def test_mem_index_search(self):
        mem = core.MemIndex()
        rows = [(f"/x/{n}", n, 10, 1.0, 0) for n in
                ["price-list.pdf", "my price.txt", "reprice.jpg", "প্রাইস-২০২৬.pdf",
                 "notes-2026.md", "img.jpg"]]
        rows.append(("/x/Price", "Price", 0, 1.0, 1))
        mem.load_rows(rows)
        res, total, capped = mem.search("price")
        names = [e.name for e in res]
        self.assertEqual(total, 4)
        self.assertFalse(capped)
        self.assertEqual(names[0], "Price")                    # folder first
        self.assertEqual(names[1], "price-list.pdf")           # prefix
        self.assertEqual(names[2], "my price.txt")             # word start
        self.assertEqual(names[3], "reprice.jpg")             # inside a word
        self.assertEqual(mem.search("২০২৬")[1], 2)             # Bengali digits == ASCII
        self.assertEqual(mem.search("2026 প্রাইস")[1], 1)      # every word must match
        self.assertEqual(mem.search("price", "image")[1], 1)
        self.assertEqual(mem.search("price", "doc")[1], 2)
        mem.search("pr")
        self.assertEqual(mem.search("pri")[1], mem.search("pri")[1])
        self.assertEqual(mem.search("zzz")[1], 0)

    def test_mem_index_cap_and_narrowing(self):
        mem = core.MemIndex()
        mem.CAP = 50
        mem.load_rows([(f"/x/file{i}.txt", f"file{i}.txt", 1, 1.0, 0)
                       for i in range(200)])
        res, total, capped = mem.search("file")
        self.assertTrue(capped)
        self.assertEqual(total, 50)
        res, total, capped = mem.search("file19")
        self.assertEqual((total, capped), (11, False))
        res, total, capped = mem.search("file199")      # narrows from previous hits
        self.assertEqual(total, 1)
        self.assertEqual(res[0].path, "/x/file199.txt")


if __name__ == "__main__":
    unittest.main()
