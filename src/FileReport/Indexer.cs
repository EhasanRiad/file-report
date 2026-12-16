using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;

namespace FileReport
{
    internal sealed class IndexEntry
    {
        public string Name;
        public string Path;
        public long Size;
        public DateTime Modified;
        public bool IsDir;
        public string Extension
        {
            get { return IsDir ? "" : (System.IO.Path.GetExtension(Name) ?? "").ToLowerInvariant(); }
        }
    }

    internal enum SearchFilter { All, Documents, Images, Videos, Today }

    // পুরো পিসির ফাইল ইনডেক্স — সার্চ সাথে সাথে হওয়ার মূল কৌশল।
    // প্রথমবার ব্যাকগ্রাউন্ডে স্ক্যান, ক্যাশ %AppData%-তে, watcher দিয়ে হালনাগাদ।
    internal sealed partial class FileIndex : IDisposable
    {
        private readonly Dictionary<string, IndexEntry> entries =
            new Dictionary<string, IndexEntry>(StringComparer.OrdinalIgnoreCase);
        private readonly object gate = new object();
        private readonly List<FileSystemWatcher> watchers = new List<FileSystemWatcher>();
        private volatile bool building;
        private volatile bool stale;

        public bool IsBuilding { get { return building; } }
        public bool IsStale { get { return stale; } }
        public int Count { get { lock (gate) return entries.Count; } }
        public DateTime BuiltAt { get; private set; }
        public int LastBuildCount { get; private set; }

        private static readonly HashSet<string> SkipDirs =
            new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            {
                "$Recycle.Bin", "System Volume Information", "$WinREAgent",
                "Recovery", "Config.Msi", "MSOCache"
            };

        private static string CachePath
        {
            get
            {
                string dir = System.IO.Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                    "FileReport");
                Directory.CreateDirectory(dir);
                return System.IO.Path.Combine(dir, "index-cache.bin");
            }
        }

        public List<string> FixedDrives()
        {
            var drives = new List<string>();
            foreach (DriveInfo d in DriveInfo.GetDrives())
            {
                try
                {
                    if (d.DriveType == DriveType.Fixed && d.IsReady)
                        drives.Add(d.RootDirectory.FullName);
                }
                catch { }
            }
            return drives;
        }

        // ---------- বিল্ড ----------
        public void BuildAsync(Action<int> onProgress, Action onDone)
        {
            if (building) return;
            building = true;
            var thread = new Thread(() =>
            {
                try
                {
                    var fresh = new Dictionary<string, IndexEntry>(
                        StringComparer.OrdinalIgnoreCase);
                    int count = 0;
                    foreach (string drive in FixedDrives())
                        ScanRoot(drive, fresh, ref count, onProgress);
                    lock (gate)
                    {
                        entries.Clear();
                        foreach (var pair in fresh) entries[pair.Key] = pair.Value;
                    }
                    BuiltAt = DateTime.Now;
                    LastBuildCount = count;
                    stale = false;
                    SaveCache();
                    StartWatchers();
                }
                catch { }
                finally
                {
                    building = false;
                    if (onDone != null) onDone();
                }
            });
            thread.IsBackground = true;
            thread.Priority = ThreadPriority.BelowNormal;
            thread.Start();
        }

        // টেস্ট/ছোট স্ক্যানের জন্য সরাসরি রুট দিয়ে বিল্ড
        public void BuildFromRoots(IEnumerable<string> roots)
        {
            var fresh = new Dictionary<string, IndexEntry>(StringComparer.OrdinalIgnoreCase);
            int count = 0;
            foreach (string root in roots)
                ScanRoot(root, fresh, ref count, null);
            lock (gate)
            {
                entries.Clear();
                foreach (var pair in fresh) entries[pair.Key] = pair.Value;
            }
            BuiltAt = DateTime.Now;
            LastBuildCount = count;
        }

        private static void ScanRoot(string root, Dictionary<string, IndexEntry> into,
            ref int count, Action<int> onProgress)
        {
            var stack = new Stack<string>();
            stack.Push(root);
            while (stack.Count > 0)
            {
                string dir = stack.Pop();
                string[] subDirs;
                try { subDirs = Directory.GetDirectories(dir); }
                catch { subDirs = new string[0]; }
                foreach (string sub in subDirs)
                {
                    try
                    {
                        string name = System.IO.Path.GetFileName(sub);
                        if (SkipDirs.Contains(name)) continue;
                        var info = new DirectoryInfo(sub);
                        if ((info.Attributes & FileAttributes.ReparsePoint) != 0) continue;
                        into[sub] = new IndexEntry
                        {
                            Name = name, Path = sub, Size = 0,
                            Modified = info.LastWriteTime, IsDir = true
                        };
                        count++;
                        stack.Push(sub);
                    }
                    catch { }
                }
                string[] files;
                try { files = Directory.GetFiles(dir); }
                catch { continue; }
                foreach (string path in files)
                {
                    try
                    {
                        var info = new FileInfo(path);
                        into[path] = new IndexEntry
                        {
                            Name = info.Name, Path = path, Size = info.Length,
                            Modified = info.LastWriteTime, IsDir = false
                        };
                        count++;
                        if (onProgress != null && count % 5000 == 0) onProgress(count);
                    }
                    catch { }
                }
            }
            if (onProgress != null) onProgress(count);
        }

        // ---------- ক্যাশ ----------
        public bool LoadCache()
        {
            try
            {
                string path = CachePath;
                if (!File.Exists(path)) return false;
                using (var stream = new FileStream(path, FileMode.Open, FileAccess.Read,
                    FileShare.Read, 1024 * 1024))
                using (var reader = new BinaryReader(stream))
                {
                    if (reader.ReadString() != "FRIDX1") return false;
                    long builtTicks = reader.ReadInt64();
                    int n = reader.ReadInt32();
                    var loaded = new Dictionary<string, IndexEntry>(
                        StringComparer.OrdinalIgnoreCase);
                    for (int i = 0; i < n; i++)
                    {
                        string p = reader.ReadString();
                        long size = reader.ReadInt64();
                        long ticks = reader.ReadInt64();
                        bool isDir = reader.ReadBoolean();
                        loaded[p] = new IndexEntry
                        {
                            Name = System.IO.Path.GetFileName(p),
                            Path = p, Size = size,
                            Modified = new DateTime(ticks), IsDir = isDir
                        };
                    }
                    lock (gate)
                    {
                        entries.Clear();
                        foreach (var pair in loaded) entries[pair.Key] = pair.Value;
                    }
                    BuiltAt = new DateTime(builtTicks);
                    LastBuildCount = n;
                    return n > 0;
                }
            }
            catch { return false; }
        }

        public void SaveCache()
        {
            try
            {
                List<IndexEntry> snapshot;
                lock (gate) snapshot = entries.Values.ToList();
                string tmp = CachePath + ".tmp";
                using (var stream = new FileStream(tmp, FileMode.Create, FileAccess.Write,
                    FileShare.None, 1024 * 1024))
                using (var writer = new BinaryWriter(stream))
                {
                    writer.Write("FRIDX1");
                    writer.Write(BuiltAt.Ticks);
                    writer.Write(snapshot.Count);
                    foreach (IndexEntry e in snapshot)
                    {
                        writer.Write(e.Path);
                        writer.Write(e.Size);
                        writer.Write(e.Modified.Ticks);
                        writer.Write(e.IsDir);
                    }
                }
                if (File.Exists(CachePath)) File.Delete(CachePath);
                File.Move(tmp, CachePath);
            }
            catch { }
        }

        // ---------- watcher ----------
        private void StartWatchers()
        {
            lock (gate)
            {
                foreach (FileSystemWatcher w in watchers) { try { w.Dispose(); } catch { } }
                watchers.Clear();
            }
            foreach (string drive in FixedDrives())
            {
                try
                {
                    var watcher = new FileSystemWatcher(drive)
                    {
                        IncludeSubdirectories = true,
                        NotifyFilter = NotifyFilters.FileName | NotifyFilters.DirectoryName
                                     | NotifyFilters.Size | NotifyFilters.LastWrite,
                        InternalBufferSize = 64 * 1024
                    };
                    watcher.Created += (s, e) => Upsert(e.FullPath);
                    watcher.Changed += (s, e) => Upsert(e.FullPath);
                    watcher.Deleted += (s, e) => Remove(e.FullPath);
                    watcher.Renamed += (s, e) => { Remove(e.OldFullPath); Upsert(e.FullPath); };
                    watcher.Error += (s, e) => { stale = true; };
                    watcher.EnableRaisingEvents = true;
                    lock (gate) watchers.Add(watcher);
                }
                catch { stale = true; }
            }
        }

        private void Upsert(string path)
        {
            try
            {
                if (Directory.Exists(path))
                {
                    var info = new DirectoryInfo(path);
                    lock (gate) entries[path] = new IndexEntry
                    {
                        Name = info.Name, Path = path, Size = 0,
                        Modified = info.LastWriteTime, IsDir = true
                    };
                }
                else if (File.Exists(path))
                {
                    var info = new FileInfo(path);
                    lock (gate) entries[path] = new IndexEntry
                    {
                        Name = info.Name, Path = path, Size = info.Length,
                        Modified = info.LastWriteTime, IsDir = false
                    };
                }
            }
            catch { }
        }

        private void Remove(string path)
        {
            lock (gate)
            {
                entries.Remove(path);
                // ফোল্ডার মুছলে ভেতরের এন্ট্রিগুলোও বাদ
                string prefix = path.TrimEnd('\\') + "\\";
                var dead = entries.Keys
                    .Where(k => k.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                    .ToList();
                foreach (string k in dead) entries.Remove(k);
            }
        }

        // ---------- সার্চ ----------
        public sealed class SearchOutcome
        {
            public List<IndexEntry> Results = new List<IndexEntry>();
            public int TotalMatches;
            public long ElapsedMs;
        }

        public SearchOutcome Search(string query, SearchFilter filter, int cap)
        {
            var sw = System.Diagnostics.Stopwatch.StartNew();
            var outcome = new SearchOutcome();
            if (string.IsNullOrWhiteSpace(query)) { outcome.ElapsedMs = 0; return outcome; }
            string[] tokens = query.ToLowerInvariant()
                .Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
            var scored = new List<KeyValuePair<int, IndexEntry>>();
            lock (gate)
            {
                foreach (IndexEntry e in entries.Values)
                {
                    if (!MatchesFilter(e, filter)) continue;
                    string nameLower = e.Name.ToLowerInvariant();
                    bool all = true;
                    foreach (string token in tokens)
                    {
                        if (nameLower.IndexOf(token, StringComparison.Ordinal) < 0 &&
                            e.Path.IndexOf(token, StringComparison.OrdinalIgnoreCase) < 0)
                        { all = false; break; }
                    }
                    if (!all) continue;
                    int rank = nameLower.StartsWith(tokens[0], StringComparison.Ordinal) ? 0
                        : nameLower.IndexOf(tokens[0], StringComparison.Ordinal) >= 0 ? 1 : 2;
                    scored.Add(new KeyValuePair<int, IndexEntry>(rank, e));
                }
            }
            outcome.TotalMatches = scored.Count;
            outcome.Results = scored
                .OrderBy(s => s.Key)
                .ThenByDescending(s => s.Value.Modified)
                .Take(cap)
                .Select(s => s.Value)
                .ToList();
            sw.Stop();
            outcome.ElapsedMs = sw.ElapsedMilliseconds;
            return outcome;
        }

        private static bool MatchesFilter(IndexEntry e, SearchFilter filter)
        {
            switch (filter)
            {
                case SearchFilter.Today:
                    return e.Modified.Date == DateTime.Today;
                case SearchFilter.Documents:
                    return !e.IsDir && IsAny(e.Extension,
                        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
                        ".txt", ".rtf", ".csv", ".odt");
                case SearchFilter.Images:
                    return !e.IsDir && IsAny(e.Extension,
                        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".heic");
                case SearchFilter.Videos:
                    return !e.IsDir && IsAny(e.Extension,
                        ".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv");
                default:
                    return true;
            }
        }

        private static bool IsAny(string value, params string[] options)
        {
            foreach (string o in options) if (value == o) return true;
            return false;
        }

        // ---------- স্মার্ট ভিউ ----------
        public List<IndexEntry> LargestFiles(int take)
        {
            lock (gate)
                return entries.Values.Where(e => !e.IsDir)
                    .OrderByDescending(e => e.Size).Take(take).ToList();
        }

        public List<IndexEntry> OldestFiles(int minDays, int take)
        {
            DateTime cutoff = DateTime.Now.AddDays(-minDays);
            lock (gate)
                return entries.Values.Where(e => !e.IsDir && e.Modified < cutoff)
                    .OrderBy(e => e.Modified).Take(take).ToList();
        }

        public int OldFileCount(int minDays)
        {
            DateTime cutoff = DateTime.Now.AddDays(-minDays);
            lock (gate)
                return entries.Values.Count(e => !e.IsDir && e.Modified < cutoff);
        }

        // সবচেয়ে বেশি জায়গা খাওয়া ফোল্ডার (সরাসরি ফাইলগুলোর যোগফল)
        public List<KeyValuePair<string, long>> LargestFolders(int take)
        {
            lock (gate)
            {
                var totals = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
                foreach (IndexEntry e in entries.Values)
                {
                    if (e.IsDir) continue;
                    string dir = System.IO.Path.GetDirectoryName(e.Path);
                    if (string.IsNullOrEmpty(dir)) continue;
                    long cur;
                    totals.TryGetValue(dir, out cur);
                    totals[dir] = cur + e.Size;
                }
                return totals.OrderByDescending(p => p.Value).Take(take).ToList();
            }
        }

        // একই নাম+সাইজের অন্য কপি কয়টা (সস্তা ডুপ্লিকেট ইঙ্গিত)
        public int SameNameSizeCount(IndexEntry entry)
        {
            if (entry == null || entry.IsDir) return 0;
            lock (gate)
                return entries.Values.Count(e => !e.IsDir
                    && e.Size == entry.Size
                    && string.Equals(e.Name, entry.Name, StringComparison.OrdinalIgnoreCase)
                    && !string.Equals(e.Path, entry.Path, StringComparison.OrdinalIgnoreCase));
        }

        public void Dispose()
        {
            lock (gate)
            {
                foreach (FileSystemWatcher w in watchers) { try { w.Dispose(); } catch { } }
                watchers.Clear();
            }
        }
    }
}

namespace FileReport
{
    internal sealed partial class FileIndex
    {
        // একই নাম+সাইজের গ্রুপ সংখ্যা (ব্যাজের জন্য সস্তা হিসাব)
        public int DuplicateGroupCount()
        {
            lock (gate)
            {
                return entries.Values
                    .Where(e => !e.IsDir && e.Size > 0)
                    .GroupBy(e => e.Name.ToLowerInvariant() + "|" + e.Size)
                    .Count(g => g.Count() > 1);
            }
        }
    }
}
