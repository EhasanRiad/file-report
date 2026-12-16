using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;

namespace FileReport
{
    // ফাইল অপারেশনের UI-মুক্ত লজিক (সেলফ-টেস্টে যাচাইযোগ্য)
    internal static class Ops
    {
        public static string CategoryOf(string extension)
        {
            switch ((extension ?? "").ToLowerInvariant())
            {
                case ".jpg": case ".jpeg": case ".png": case ".gif": case ".bmp":
                case ".webp": case ".svg": case ".heic":
                    return "ছবি";
                case ".mp4": case ".mkv": case ".avi": case ".mov": case ".webm": case ".wmv":
                    return "ভিডিও";
                case ".mp3": case ".wav": case ".flac": case ".ogg": case ".m4a":
                    return "অডিও";
                case ".pdf": case ".doc": case ".docx": case ".xls": case ".xlsx":
                case ".ppt": case ".pptx": case ".txt": case ".rtf": case ".csv": case ".odt":
                    return "ডকুমেন্ট";
                case ".zip": case ".rar": case ".7z": case ".tar": case ".gz":
                    return "আর্কাইভ";
                case ".exe": case ".msi": case ".apk":
                    return "সফটওয়্যার";
                default:
                    return "অন্যান্য";
            }
        }

        public sealed class MovePlan
        {
            public string From;
            public string To;
        }

        // অর্গানাইজ প্ল্যান: ফোল্ডারের ফাইলগুলো টাইপ অনুযায়ী সাবফোল্ডারে।
        // শুধু প্ল্যান বানায়, কিছু সরায় না — প্রিভিউ + কনফার্মেশনের পর Execute।
        public static List<MovePlan> OrganizePlan(string folder)
        {
            var plans = new List<MovePlan>();
            if (!Directory.Exists(folder)) return plans;
            foreach (string path in Directory.GetFiles(folder))
            {
                string category = CategoryOf(Path.GetExtension(path));
                string destDir = Path.Combine(folder, category);
                string dest = UniquePath(Path.Combine(destDir, Path.GetFileName(path)));
                plans.Add(new MovePlan { From = path, To = dest });
            }
            return plans;
        }

        public static string UniquePath(string path)
        {
            if (!File.Exists(path) && !Directory.Exists(path)) return path;
            string dir = Path.GetDirectoryName(path);
            string name = Path.GetFileNameWithoutExtension(path);
            string ext = Path.GetExtension(path);
            for (int i = 2; i < 10000; i++)
            {
                string candidate = Path.Combine(dir, name + " (" + i + ")" + ext);
                if (!File.Exists(candidate) && !Directory.Exists(candidate))
                    return candidate;
            }
            return path;
        }

        // প্ল্যান কার্যকর করে; সফল মুভগুলো ফেরত দেয় (Undo-র জন্য)
        public static List<MovePlan> ExecuteMoves(List<MovePlan> plans, List<string> errors)
        {
            var done = new List<MovePlan>();
            foreach (MovePlan plan in plans)
            {
                try
                {
                    string destDir = Path.GetDirectoryName(plan.To);
                    if (!Directory.Exists(destDir)) Directory.CreateDirectory(destDir);
                    string dest = UniquePath(plan.To);
                    File.Move(plan.From, dest);
                    done.Add(new MovePlan { From = plan.From, To = dest });
                }
                catch (Exception ex)
                {
                    errors.Add(Path.GetFileName(plan.From) + ": " + ex.Message);
                }
            }
            return done;
        }

        // Undo: উল্টো দিকে সরানো
        public static int UndoMoves(List<MovePlan> done)
        {
            int undone = 0;
            foreach (MovePlan plan in Enumerable.Reverse(done))
            {
                try
                {
                    if (File.Exists(plan.To) && !File.Exists(plan.From))
                    {
                        string dir = Path.GetDirectoryName(plan.From);
                        if (!Directory.Exists(dir)) Directory.CreateDirectory(dir);
                        File.Move(plan.To, plan.From);
                        undone++;
                    }
                }
                catch { }
            }
            return undone;
        }

        // ---------- ZIP ----------
        public static void CreateZip(IList<string> paths, string zipPath)
        {
            using (var stream = new FileStream(zipPath, FileMode.CreateNew))
            using (var archive = new ZipArchive(stream, ZipArchiveMode.Create))
            {
                foreach (string path in paths)
                {
                    if (File.Exists(path))
                    {
                        archive.CreateEntryFromFile(path, Path.GetFileName(path),
                            CompressionLevel.Optimal);
                    }
                    else if (Directory.Exists(path))
                    {
                        string baseName = new DirectoryInfo(path).Name;
                        foreach (string file in Directory.GetFiles(
                            path, "*", SearchOption.AllDirectories))
                        {
                            string rel = (baseName + "\\" +
                                file.Substring(path.Length).TrimStart('\\'))
                                .Replace('\\', '/');
                            archive.CreateEntryFromFile(file, rel, CompressionLevel.Optimal);
                        }
                    }
                }
            }
        }

        // zip-এর পাশে একই নামের ফোল্ডারে খোলে; তৈরি ফোল্ডারের পাথ ফেরত দেয়
        public static string ExtractHere(string zipPath)
        {
            string dir = Path.GetDirectoryName(zipPath);
            string name = Path.GetFileNameWithoutExtension(zipPath);
            string dest = UniquePath(Path.Combine(dir, name));
            Directory.CreateDirectory(dest);
            ZipFile.ExtractToDirectory(zipPath, dest);
            return dest;
        }
    }
}
