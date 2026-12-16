using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.VisualBasic.FileIO;

namespace FileReport
{
    internal static class Program
    {
        public const string AppName = "ফাইল ম্যানেজার";
        public const string Version = "2.0.0";
        public const string Developer = "ইহসান রিয়াদ / Ehasan Riad";
        public const string DeveloperUrl = "https://facebook.com/EhasanRiad";

        [STAThread]
        private static int Main(string[] args)
        {
            foreach (string arg in args)
            {
                if (arg.StartsWith("--self-test", StringComparison.OrdinalIgnoreCase))
                {
                    string resultPath = null;
                    int eq = arg.IndexOf('=');
                    if (eq >= 0 && eq + 1 < arg.Length) resultPath = arg.Substring(eq + 1);
                    return SelfTest.Run(resultPath);
                }
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new ManagerForm());
            return 0;
        }
    }

    internal sealed class FileItem
    {
        public string Path;
        public long Size;
        public DateTime Modified;
        public string Extension;
    }

    internal sealed class TypeStat
    {
        public string Type;
        public int Count;
        public long Size;
    }

    internal sealed class DupGroup
    {
        public long Size;
        public List<string> Paths = new List<string>();
    }

    internal sealed class ScanProgress
    {
        public string Message;
        public int? Percent; // null = marquee (unknown total)
    }

    internal sealed class ScanResult
    {
        public List<string> Folders = new List<string>();
        public List<string> SkippedFolders = new List<string>();
        public int OldDays;
        public DateTime ScannedAt;
        public List<FileItem> Files = new List<FileItem>();
        public List<DupGroup> Duplicates = new List<DupGroup>();
        public int ErrorCount;

        // Derived (filled by Recompute)
        public long TotalSize;
        public List<TypeStat> ByType = new List<TypeStat>();
        public long DupWaste;
        public List<FileItem> OldFiles = new List<FileItem>();
        public long OldSize;
        public List<FileItem> BigFiles = new List<FileItem>();

        public void Recompute()
        {
            TotalSize = Files.Sum(f => f.Size);
            ByType = Files
                .GroupBy(f => f.Extension)
                .Select(g => new TypeStat
                {
                    Type = g.Key.Length == 0 ? "(extension নেই)" : g.Key,
                    Count = g.Count(),
                    Size = g.Sum(f => f.Size)
                })
                .OrderByDescending(t => t.Size)
                .ToList();

            Duplicates = Duplicates
                .Where(d => d.Paths.Count > 1)
                .OrderByDescending(d => d.Size)
                .ToList();
            DupWaste = Duplicates.Sum(d => d.Size * (d.Paths.Count - 1));

            DateTime cutoff = ScannedAt.AddDays(-OldDays);
            OldFiles = Files.Where(f => f.Modified < cutoff)
                            .OrderBy(f => f.Modified)
                            .ToList();
            OldSize = OldFiles.Sum(f => f.Size);

            BigFiles = Files.OrderByDescending(f => f.Size).Take(30).ToList();
        }
    }

    internal static class Format
    {
        public static string Size(long bytes)
        {
            if (bytes >= 1024L * 1024 * 1024)
                return (bytes / (1024.0 * 1024 * 1024)).ToString("N2", CultureInfo.InvariantCulture) + " GB";
            if (bytes >= 1024L * 1024)
                return (bytes / (1024.0 * 1024)).ToString("N1", CultureInfo.InvariantCulture) + " MB";
            if (bytes >= 1024L)
                return (bytes / 1024.0).ToString("N0", CultureInfo.InvariantCulture) + " KB";
            return bytes.ToString(CultureInfo.InvariantCulture) + " B";
        }

        public static string Date(DateTime dt)
        {
            return dt.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        }
    }

    internal static class Scanner
    {
        public static async Task<ScanResult> ScanAsync(
            IList<string> folders, int oldDays,
            IProgress<ScanProgress> progress, CancellationToken ct)
        {
            return await Task.Run(() => Scan(folders, oldDays, progress, ct), ct)
                             .ConfigureAwait(false);
        }

        private static ScanResult Scan(
            IList<string> folders, int oldDays,
            IProgress<ScanProgress> progress, CancellationToken ct)
        {
            var result = new ScanResult
            {
                OldDays = oldDays,
                ScannedAt = DateTime.Now
            };
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            foreach (string folder in folders)
            {
                ct.ThrowIfCancellationRequested();
                if (!Directory.Exists(folder))
                {
                    result.SkippedFolders.Add(folder);
                    continue;
                }
                result.Folders.Add(folder);
                Report(progress, "স্ক্যান হচ্ছে: " + folder, null);
                Enumerate(folder, result, seen, progress, ct);
            }

            FindDuplicates(result, progress, ct);
            result.Recompute();
            Report(progress, "সম্পন্ন", 100);
            return result;
        }

        private static void Enumerate(
            string root, ScanResult result, HashSet<string> seen,
            IProgress<ScanProgress> progress, CancellationToken ct)
        {
            var stack = new Stack<string>();
            stack.Push(root);
            int sinceReport = 0;

            while (stack.Count > 0)
            {
                ct.ThrowIfCancellationRequested();
                string dir = stack.Pop();

                string[] subDirs;
                try { subDirs = Directory.GetDirectories(dir); }
                catch { result.ErrorCount++; subDirs = new string[0]; }

                foreach (string sub in subDirs)
                {
                    try
                    {
                        FileAttributes attr = File.GetAttributes(sub);
                        // Junction/symlink ফলো করলে লুপ হতে পারে; hidden/system স্ক্রিপ্টের মতোই বাদ
                        if ((attr & FileAttributes.ReparsePoint) != 0) continue;
                        if ((attr & FileAttributes.Hidden) != 0) continue;
                        if ((attr & FileAttributes.System) != 0) continue;
                        stack.Push(sub);
                    }
                    catch { result.ErrorCount++; }
                }

                string[] files;
                try { files = Directory.GetFiles(dir); }
                catch { result.ErrorCount++; continue; }

                foreach (string path in files)
                {
                    if (!seen.Add(path)) continue; // overlapping ফোল্ডার বাছলে ডাবল গণনা নয়
                    try
                    {
                        var info = new FileInfo(path);
                        if ((info.Attributes & FileAttributes.Hidden) != 0) continue;
                        if ((info.Attributes & FileAttributes.System) != 0) continue;
                        result.Files.Add(new FileItem
                        {
                            Path = info.FullName,
                            Size = info.Length,
                            Modified = info.LastWriteTime,
                            Extension = (info.Extension ?? "").ToLowerInvariant()
                        });
                    }
                    catch { result.ErrorCount++; }

                    if (++sinceReport >= 500)
                    {
                        sinceReport = 0;
                        Report(progress,
                            "স্ক্যান হচ্ছে: " + root + " — এখন পর্যন্ত " + result.Files.Count + "টি ফাইল", null);
                    }
                }
            }
        }

        private static void FindDuplicates(
            ScanResult result, IProgress<ScanProgress> progress, CancellationToken ct)
        {
            var candidates = result.Files
                .Where(f => f.Size > 0)
                .GroupBy(f => f.Size)
                .Where(g => g.Count() > 1)
                .ToList();

            int totalToHash = candidates.Sum(g => g.Count());
            if (totalToHash == 0) return;

            int hashed = 0;
            foreach (var sizeGroup in candidates)
            {
                ct.ThrowIfCancellationRequested();
                var byHash = new Dictionary<string, List<string>>(StringComparer.OrdinalIgnoreCase);

                foreach (FileItem file in sizeGroup)
                {
                    ct.ThrowIfCancellationRequested();
                    string hash = TryHash(file.Path, ct);
                    hashed++;
                    if (hashed % 10 == 0 || hashed == totalToHash)
                    {
                        int pct = (int)(hashed * 100L / totalToHash);
                        Report(progress,
                            "ডুপ্লিকেট খোঁজা হচ্ছে… " + hashed + " / " + totalToHash + "টি ফাইল যাচাই",
                            pct);
                    }
                    if (hash == null) { result.ErrorCount++; continue; }

                    List<string> paths;
                    if (!byHash.TryGetValue(hash, out paths))
                    {
                        paths = new List<string>();
                        byHash[hash] = paths;
                    }
                    paths.Add(file.Path);
                }

                foreach (var pair in byHash)
                {
                    if (pair.Value.Count > 1)
                    {
                        result.Duplicates.Add(new DupGroup
                        {
                            Size = sizeGroup.Key,
                            Paths = pair.Value
                        });
                    }
                }
            }
        }

        private static string TryHash(string path, CancellationToken ct)
        {
            try
            {
                using (var sha = SHA256.Create())
                using (var stream = new FileStream(
                    path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite,
                    1024 * 1024, FileOptions.SequentialScan))
                {
                    byte[] buffer = new byte[1024 * 1024];
                    int read;
                    while ((read = stream.Read(buffer, 0, buffer.Length)) > 0)
                    {
                        ct.ThrowIfCancellationRequested();
                        sha.TransformBlock(buffer, 0, read, null, 0);
                    }
                    sha.TransformFinalBlock(new byte[0], 0, 0);
                    return BitConverter.ToString(sha.Hash).Replace("-", "");
                }
            }
            catch (OperationCanceledException) { throw; }
            catch { return null; }
        }

        private static void Report(IProgress<ScanProgress> progress, string message, int? percent)
        {
            if (progress != null)
                progress.Report(new ScanProgress { Message = message, Percent = percent });
        }
    }

    internal static class HtmlReport
    {
        public static string Build(ScanResult r)
        {
            var sb = new StringBuilder();
            sb.AppendLine("<!DOCTYPE html><html lang=\"bn\"><head><meta charset=\"utf-8\">");
            sb.AppendLine("<title>ফাইল রিপোর্ট</title><style>" +
                "body{font-family:'Hind Siliguri','Nirmala UI','Segoe UI',sans-serif;margin:24px;color:#222}" +
                "h1{font-size:22px}h2{font-size:17px;margin-top:28px}" +
                "table{border-collapse:collapse;width:100%;font-size:13px}" +
                "td,th{border:1px solid #ddd;padding:6px 8px;text-align:left;word-break:break-all}" +
                "th{background:#eef0ff}.card{display:inline-block;background:#f6f6fb;border:1px solid #e2e2ee;" +
                "border-radius:10px;padding:12px 18px;margin:4px 8px 4px 0}.card b{font-size:18px;display:block}" +
                ".warn{color:#b00020;font-weight:bold}footer{margin-top:36px;color:#666;font-size:13px}" +
                "</style></head><body>");

            sb.AppendLine("<h1>ফাইল রিপোর্ট — " +
                r.ScannedAt.ToString("yyyy-MM-dd HH:mm", CultureInfo.InvariantCulture) + "</h1>");
            sb.AppendLine("<p>স্ক্যান করা ফোল্ডার: " +
                Enc(string.Join(" · ", r.Folders)) +
                "<br>এই রিপোর্ট শুধু তথ্য দেয় — কোনো ফাইল ডিলিট বা সরানো হয়নি।</p>");
            if (r.SkippedFolders.Count > 0)
                sb.AppendLine("<p class=\"warn\">পাওয়া যায়নি, বাদ: " +
                    Enc(string.Join(" · ", r.SkippedFolders)) + "</p>");

            sb.AppendLine("<div class='card'><b>" + r.Files.Count + "</b>মোট ফাইল</div>");
            sb.AppendLine("<div class='card'><b>" + Format.Size(r.TotalSize) + "</b>মোট সাইজ</div>");
            sb.AppendLine("<div class='card'><b>" + r.Duplicates.Count +
                " গ্রুপ</b>ডুপ্লিকেট (অপচয় " + Format.Size(r.DupWaste) + ")</div>");
            sb.AppendLine("<div class='card'><b>" + r.OldFiles.Count + "টি</b>" +
                r.OldDays + " দিনের বেশি পুরনো (" + Format.Size(r.OldSize) + ")</div>");

            sb.AppendLine("<h2>টাইপ অনুযায়ী</h2><table><tr><th>টাইপ</th><th>সংখ্যা</th><th>সাইজ</th></tr>");
            foreach (TypeStat t in r.ByType)
                sb.AppendLine("<tr><td>" + Enc(t.Type) + "</td><td>" + t.Count +
                              "</td><td>" + Format.Size(t.Size) + "</td></tr>");
            sb.AppendLine("</table>");

            sb.AppendLine("<h2>ডুপ্লিকেট ফাইল (হুবহু একই কনটেন্ট)</h2>");
            if (r.Duplicates.Count == 0)
            {
                sb.AppendLine("<p>কোনো ডুপ্লিকেট পাওয়া যায়নি।</p>");
            }
            else
            {
                sb.AppendLine("<p class='warn'>একটা করে রেখে বাকিগুলো মুছলে " +
                              Format.Size(r.DupWaste) + " জায়গা খালি হবে।</p>");
                sb.AppendLine("<table><tr><th>সাইজ (প্রতিটি)</th><th>কপি</th><th>পাথ</th></tr>");
                foreach (DupGroup d in r.Duplicates)
                {
                    string paths = string.Join("<br>", d.Paths.Select(Enc));
                    sb.AppendLine("<tr><td>" + Format.Size(d.Size) + "</td><td>" +
                                  d.Paths.Count + "</td><td>" + paths + "</td></tr>");
                }
                sb.AppendLine("</table>");
            }

            sb.AppendLine("<h2>" + r.OldDays +
                " দিনের বেশি পুরনো ফাইল (সবচেয়ে পুরনো আগে, প্রথম ১০০টি)</h2>");
            if (r.OldFiles.Count == 0)
            {
                sb.AppendLine("<p>এত পুরনো ফাইল নেই।</p>");
            }
            else
            {
                sb.AppendLine("<table><tr><th>শেষ বদল</th><th>সাইজ</th><th>পাথ</th></tr>");
                foreach (FileItem f in r.OldFiles.Take(100))
                    sb.AppendLine("<tr><td>" + Format.Date(f.Modified) + "</td><td>" +
                                  Format.Size(f.Size) + "</td><td>" + Enc(f.Path) + "</td></tr>");
                sb.AppendLine("</table>");
            }

            sb.AppendLine("<h2>সবচেয়ে বড় ৩০টি ফাইল</h2>" +
                "<table><tr><th>সাইজ</th><th>শেষ বদল</th><th>পাথ</th></tr>");
            foreach (FileItem f in r.BigFiles)
                sb.AppendLine("<tr><td>" + Format.Size(f.Size) + "</td><td>" +
                              Format.Date(f.Modified) + "</td><td>" + Enc(f.Path) + "</td></tr>");
            sb.AppendLine("</table>");

            sb.AppendLine("<footer>ডেভেলপার: " + Enc(Program.Developer) +
                " · <a href=\"" + Program.DeveloperUrl + "\">" + Program.DeveloperUrl +
                "</a></footer>");
            sb.AppendLine("</body></html>");
            return sb.ToString();
        }

        private static string Enc(string s)
        {
            return WebUtility.HtmlEncode(s ?? "");
        }
    }

    internal sealed class MainForm : Form
    {
        private static readonly Color Accent = Color.FromArgb(79, 70, 229);
        private static readonly Color AccentDark = Color.FromArgb(55, 48, 163);
        private static readonly Color BgSoft = Color.FromArgb(246, 246, 251);

        private readonly CheckedListBox folderList = new CheckedListBox();
        private readonly NumericUpDown oldDaysInput = new NumericUpDown();
        private readonly Button scanButton = new Button();
        private readonly Button cancelButton = new Button();
        private readonly Button exportButton = new Button();
        private readonly Button recycleButton = new Button();
        private readonly ProgressBar progressBar = new ProgressBar();
        private readonly Label statusLabel = new Label();
        private readonly TextBox summaryBox = new TextBox();
        private readonly ListView typeView = new ListView();
        private readonly ListView dupView = new ListView();
        private readonly ListView oldView = new ListView();
        private readonly ListView bigView = new ListView();

        private ScanResult result;
        private CancellationTokenSource scanCts;
        private bool scanning;
        private readonly System.Windows.Forms.Timer scanTimer = new System.Windows.Forms.Timer { Interval = 500 };
        private DateTime scanStarted;
        private string lastProgressMessage = "";
        private int progressPercent = -1;

        public MainForm()
        {
            Text = "ফাইল রিপোর্ট — File Report";
            Width = 980;
            Height = 680;
            MinimumSize = new Size(760, 520);
            StartPosition = FormStartPosition.CenterScreen;
            Font = UiFont(10f);
            BackColor = Color.White;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); }
            catch { /* আইকন না পেলেও অ্যাপ চলবে */ }

            scanTimer.Tick += (s, e) => UpdateScanStatus();
            BuildLayout();
            AddDefaultFolders();
            UpdateButtons();
        }

        private static Font UiFont(float size, FontStyle style = FontStyle.Regular)
        {
            string[] preferred = { "Hind Siliguri", "Nirmala UI", "Segoe UI" };
            using (var installed = new System.Drawing.Text.InstalledFontCollection())
            {
                var names = new HashSet<string>(
                    installed.Families.Select(f => f.Name), StringComparer.OrdinalIgnoreCase);
                foreach (string name in preferred)
                    if (names.Contains(name)) return new Font(name, size, style);
            }
            return new Font(FontFamily.GenericSansSerif, size, style);
        }

        private void BuildLayout()
        {
            var root = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 4,
                Padding = new Padding(0)
            };
            root.RowStyles.Add(new RowStyle(SizeType.Absolute, 64));
            root.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            root.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            root.RowStyles.Add(new RowStyle(SizeType.Absolute, 124));
            Controls.Add(root);

            // --- হেডার ---
            var header = new Panel { Dock = DockStyle.Fill, BackColor = Accent, Height = 64 };
            var title = new Label
            {
                Text = Program.AppName,
                Font = UiFont(17f, FontStyle.Bold),
                ForeColor = Color.White,
                AutoSize = true,
                Location = new Point(16, 8)
            };
            var subtitle = new Label
            {
                Text = "ডুপ্লিকেট, পুরনো আর বড় ফাইলের রিপোর্ট — ডিফল্টে শুধু রিপোর্ট, কিছু ডিলিট হয় না",
                ForeColor = Color.FromArgb(224, 231, 255),
                AutoSize = true,
                Location = new Point(18, 38)
            };
            var aboutButton = new Button
            {
                Text = "সম্পর্কে (About)",
                AutoSize = true,
                FlatStyle = FlatStyle.Flat,
                ForeColor = Color.White,
                BackColor = AccentDark,
                Anchor = AnchorStyles.Top | AnchorStyles.Right
            };
            aboutButton.FlatAppearance.BorderSize = 0;
            aboutButton.Click += (s, e) => ShowAbout();
            header.Controls.Add(title);
            header.Controls.Add(subtitle);
            header.Controls.Add(aboutButton);
            header.Resize += (s, e) =>
                aboutButton.Location = new Point(header.Width - aboutButton.Width - 16, 16);
            root.Controls.Add(header, 0, 0);

            // --- অপশন ---
            var options = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 2,
                RowCount = 2,
                Padding = new Padding(14, 10, 14, 4)
            };
            options.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            options.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            options.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            options.RowStyles.Add(new RowStyle(SizeType.AutoSize));

            var folderLabel = new Label
            {
                Text = "যেসব ফোল্ডার স্ক্যান হবে (টিক দেওয়াগুলো):",
                AutoSize = true,
                Font = UiFont(10f, FontStyle.Bold)
            };
            options.Controls.Add(folderLabel, 0, 0);
            options.SetColumnSpan(folderLabel, 2);

            folderList.Dock = DockStyle.Fill;
            folderList.Height = 78;
            folderList.CheckOnClick = true;
            folderList.BorderStyle = BorderStyle.FixedSingle;
            options.Controls.Add(folderList, 0, 1);

            var folderButtons = new FlowLayoutPanel
            {
                FlowDirection = FlowDirection.TopDown,
                AutoSize = true,
                WrapContents = false,
                Margin = new Padding(8, 0, 0, 0)
            };
            var addFolder = MakeButton("ফোল্ডার যোগ করুন…", false);
            addFolder.Click += (s, e) => AddFolder();
            var removeFolder = MakeButton("নির্বাচিত সরান", false);
            removeFolder.Click += (s, e) => RemoveSelectedFolder();
            folderButtons.Controls.Add(addFolder);
            folderButtons.Controls.Add(removeFolder);
            options.Controls.Add(folderButtons, 1, 1);
            root.Controls.Add(options, 0, 1);

            // --- ট্যাব ---
            var tabs = new TabControl { Dock = DockStyle.Fill, Margin = new Padding(14, 4, 14, 4) };

            summaryBox.Multiline = true;
            summaryBox.ReadOnly = true;
            summaryBox.Dock = DockStyle.Fill;
            summaryBox.BorderStyle = BorderStyle.None;
            summaryBox.BackColor = BgSoft;
            summaryBox.Font = UiFont(11f);
            summaryBox.Text = "ফোল্ডার বেছে \"স্ক্যান করুন\" চাপুন।\r\n\r\n" +
                "• মোট ফাইল ও সাইজ, টাইপ অনুযায়ী ভাগ\r\n" +
                "• ডুপ্লিকেট ফাইল (একই সাইজ + SHA256 হ্যাশ মিলিয়ে) আর অপচয়ের পরিমাণ\r\n" +
                "• অনেক দিন আগের ফাইলের তালিকা\r\n" +
                "• সবচেয়ে বড় ফাইলগুলো\r\n\r\n" +
                "ডিফল্টে শুধু রিপোর্ট তৈরি হয় — কোনো ফাইল ডিলিট বা সরানো হয় না।";
            tabs.TabPages.Add(MakeTab("সারসংক্ষেপ", summaryBox));

            SetupListView(typeView, false,
                new[] { "টাইপ", "সংখ্যা", "সাইজ" }, new[] { 220, 140, 180 });
            tabs.TabPages.Add(MakeTab("টাইপ অনুযায়ী", typeView));

            SetupListView(dupView, true,
                new[] { "গ্রুপ", "প্রতিটির সাইজ", "পাথ" }, new[] { 80, 140, 640 });
            tabs.TabPages.Add(MakeTab("ডুপ্লিকেট", dupView));

            SetupListView(oldView, true,
                new[] { "শেষ বদল", "বয়স (দিন)", "সাইজ", "পাথ" }, new[] { 110, 110, 110, 540 });
            tabs.TabPages.Add(MakeTab("পুরনো ফাইল", oldView));

            SetupListView(bigView, true,
                new[] { "সাইজ", "শেষ বদল", "পাথ" }, new[] { 130, 110, 620 });
            tabs.TabPages.Add(MakeTab("বড় ফাইল", bigView));

            var tabsHost = new Panel { Dock = DockStyle.Fill, Padding = new Padding(14, 4, 14, 4) };
            tabsHost.Controls.Add(tabs);
            root.Controls.Add(tabsHost, 0, 2);

            // --- নিচের বার ---
            var bottom = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 3,
                Padding = new Padding(14, 6, 14, 10),
                BackColor = BgSoft
            };
            bottom.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            bottom.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            bottom.RowStyles.Add(new RowStyle(SizeType.AutoSize));

            var actionRow = new FlowLayoutPanel
            {
                AutoSize = true,
                WrapContents = true,
                Dock = DockStyle.Fill
            };
            var oldLabel = new Label
            {
                Text = "পুরনো ফাইলের সীমা:",
                AutoSize = true,
                Margin = new Padding(0, 8, 4, 0)
            };
            oldDaysInput.Minimum = 1;
            oldDaysInput.Maximum = 3650;
            oldDaysInput.Value = 180;
            oldDaysInput.Width = 70;
            oldDaysInput.Margin = new Padding(0, 4, 2, 0);
            var daysLabel = new Label
            {
                Text = "দিন",
                AutoSize = true,
                Margin = new Padding(0, 8, 14, 0)
            };

            scanButton.Text = "স্ক্যান করুন";
            StylePrimary(scanButton);
            scanButton.Click += async (s, e) => await RunScanAsync();

            cancelButton.Text = "বাতিল";
            StyleSecondary(cancelButton);
            cancelButton.Click += (s, e) => { if (scanCts != null) scanCts.Cancel(); };

            exportButton.Text = "HTML রিপোর্ট এক্সপোর্ট…";
            StyleSecondary(exportButton);
            exportButton.Click += (s, e) => ExportHtml();

            recycleButton.Text = "টিক দেওয়া ফাইল Recycle Bin-এ পাঠান";
            StyleSecondary(recycleButton);
            recycleButton.Click += (s, e) => RecycleChecked();

            actionRow.Controls.Add(oldLabel);
            actionRow.Controls.Add(oldDaysInput);
            actionRow.Controls.Add(daysLabel);
            actionRow.Controls.Add(scanButton);
            actionRow.Controls.Add(cancelButton);
            actionRow.Controls.Add(exportButton);
            actionRow.Controls.Add(recycleButton);
            bottom.Controls.Add(actionRow, 0, 0);

            progressBar.Dock = DockStyle.Fill;
            progressBar.Height = 24;
            progressBar.Margin = new Padding(0, 8, 0, 4);
            progressBar.ForeColor = Accent;
            bottom.Controls.Add(progressBar, 0, 1);

            statusLabel.AutoSize = true;
            statusLabel.Font = UiFont(11f, FontStyle.Bold);
            statusLabel.ForeColor = AccentDark;
            statusLabel.Text = "প্রস্তুত। ডাবল-ক্লিক করলে ফাইলটা Explorer-এ দেখাবে।";
            bottom.Controls.Add(statusLabel, 0, 2);

            root.Controls.Add(bottom, 0, 3);
        }

        private static TabPage MakeTab(string title, Control content)
        {
            var page = new TabPage(title) { BackColor = Color.White, Padding = new Padding(6) };
            content.Dock = DockStyle.Fill;
            page.Controls.Add(content);
            return page;
        }

        private void SetupListView(ListView view, bool checkBoxes, string[] columns, int[] widths)
        {
            view.View = View.Details;
            view.FullRowSelect = true;
            view.GridLines = true;
            view.CheckBoxes = checkBoxes;
            view.HideSelection = false;
            for (int i = 0; i < columns.Length; i++)
                view.Columns.Add(columns[i], widths[i]);
            if (checkBoxes)
                view.ItemChecked += (s, e) => UpdateButtons();
            view.DoubleClick += (s, e) =>
            {
                if (view.SelectedItems.Count == 0) return;
                string path = view.SelectedItems[0].Tag as string;
                if (path != null && File.Exists(path))
                {
                    try
                    {
                        Process.Start("explorer.exe", "/select,\"" + path + "\"");
                    }
                    catch { /* Explorer না খুললেও ক্ষতি নেই */ }
                }
            };
        }

        private Button MakeButton(string text, bool primary)
        {
            var b = new Button { Text = text, AutoSize = true };
            if (primary) StylePrimary(b); else StyleSecondary(b);
            return b;
        }

        private void StylePrimary(Button b)
        {
            b.AutoSize = true;
            b.FlatStyle = FlatStyle.Flat;
            b.BackColor = Accent;
            b.ForeColor = Color.White;
            b.Font = UiFont(10f, FontStyle.Bold);
            b.Padding = new Padding(14, 6, 14, 6);
            b.FlatAppearance.BorderSize = 0;
            b.Margin = new Padding(0, 0, 8, 0);
        }

        private void StyleSecondary(Button b)
        {
            b.AutoSize = true;
            b.FlatStyle = FlatStyle.Flat;
            b.BackColor = BgSoft;
            b.ForeColor = Color.FromArgb(31, 41, 55);
            b.Padding = new Padding(10, 6, 10, 6);
            b.FlatAppearance.BorderColor = Color.FromArgb(209, 213, 219);
            b.Margin = new Padding(0, 0, 8, 0);
        }

        private void AddDefaultFolders()
        {
            string profile = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            string documents = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
            AddFolderItem(Path.Combine(profile, "Downloads"));
            AddFolderItem(desktop);
            AddFolderItem(documents);
        }

        private void AddFolderItem(string path)
        {
            if (string.IsNullOrEmpty(path)) return;
            foreach (object item in folderList.Items)
                if (string.Equals(item.ToString(), path, StringComparison.OrdinalIgnoreCase))
                    return;
            int idx = folderList.Items.Add(path);
            folderList.SetItemChecked(idx, Directory.Exists(path));
        }

        private void AddFolder()
        {
            using (var dialog = new FolderBrowserDialog
            {
                Description = "স্ক্যান করার ফোল্ডার বাছুন",
                ShowNewFolderButton = false
            })
            {
                if (dialog.ShowDialog(this) == DialogResult.OK)
                    AddFolderItem(dialog.SelectedPath);
            }
        }

        private void RemoveSelectedFolder()
        {
            if (folderList.SelectedIndex >= 0)
                folderList.Items.RemoveAt(folderList.SelectedIndex);
        }

        private List<string> CheckedFolders()
        {
            return folderList.CheckedItems.Cast<object>()
                             .Select(i => i.ToString()).ToList();
        }

        private async Task RunScanAsync()
        {
            List<string> folders = CheckedFolders();
            if (folders.Count == 0)
            {
                MessageBox.Show(this, "অন্তত একটা ফোল্ডারে টিক দিন।",
                    Program.AppName, MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }

            scanning = true;
            scanCts = new CancellationTokenSource();
            scanStarted = DateTime.Now;
            lastProgressMessage = "স্ক্যান শুরু হচ্ছে";
            progressPercent = -1;
            summaryBox.Text = "স্ক্যান চলছে…\r\n\r\n" +
                "নিচের প্রগ্রেস বারে অগ্রগতি দেখা যাবে। বড় ফোল্ডার হলে একটু সময় লাগতে পারে।\r\n" +
                "থামাতে চাইলে \"বাতিল\" বাটন চাপুন।";
            UpdateButtons();
            progressBar.Style = ProgressBarStyle.Marquee;
            progressBar.MarqueeAnimationSpeed = 30;
            UpdateScanStatus();
            scanTimer.Start();

            var progress = new Progress<ScanProgress>(p =>
            {
                lastProgressMessage = p.Message;
                if (p.Percent.HasValue)
                {
                    progressPercent = Math.Max(0, Math.Min(100, p.Percent.Value));
                    progressBar.Style = ProgressBarStyle.Continuous;
                    progressBar.Value = progressPercent;
                }
                else
                {
                    progressPercent = -1;
                    progressBar.Style = ProgressBarStyle.Marquee;
                    progressBar.MarqueeAnimationSpeed = 30;
                }
                UpdateScanStatus();
            });

            try
            {
                result = await Scanner.ScanAsync(
                    folders, (int)oldDaysInput.Value, progress, scanCts.Token);
                ShowResult();
                progressBar.Style = ProgressBarStyle.Continuous;
                progressBar.Value = 100;
                statusLabel.Text = "সম্পন্ন: " + result.Files.Count + "টি ফাইল, মোট " +
                    Format.Size(result.TotalSize) +
                    (result.ErrorCount > 0
                        ? " (" + result.ErrorCount + "টি ফাইল/ফোল্ডার পড়া যায়নি, বাদ)"
                        : "");
            }
            catch (OperationCanceledException)
            {
                progressBar.Style = ProgressBarStyle.Continuous;
                progressBar.Value = 0;
                statusLabel.Text = "স্ক্যান বাতিল করা হয়েছে।";
            }
            catch (Exception ex)
            {
                progressBar.Style = ProgressBarStyle.Continuous;
                progressBar.Value = 0;
                statusLabel.Text = "সমস্যা হয়েছে: " + ex.Message;
                MessageBox.Show(this, "স্ক্যানে সমস্যা হয়েছে:\n" + ex.Message,
                    Program.AppName, MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
            finally
            {
                scanTimer.Stop();
                scanning = false;
                if (scanCts != null) { scanCts.Dispose(); scanCts = null; }
                UpdateButtons();
            }
        }

        private void ShowResult()
        {
            var sb = new StringBuilder();
            sb.AppendLine("রিপোর্ট — " +
                result.ScannedAt.ToString("yyyy-MM-dd HH:mm", CultureInfo.InvariantCulture));
            sb.AppendLine("স্ক্যান করা ফোল্ডার: " + string.Join(" · ", result.Folders));
            if (result.SkippedFolders.Count > 0)
                sb.AppendLine("পাওয়া যায়নি, বাদ: " + string.Join(" · ", result.SkippedFolders));
            sb.AppendLine();
            sb.AppendLine("মোট ফাইল: " + result.Files.Count + "টি");
            sb.AppendLine("মোট সাইজ: " + Format.Size(result.TotalSize));
            sb.AppendLine("ডুপ্লিকেট: " + result.Duplicates.Count + " গ্রুপ — একটা করে রেখে " +
                          "বাকিগুলো মুছলে " + Format.Size(result.DupWaste) + " জায়গা খালি হবে");
            sb.AppendLine(result.OldDays + " দিনের বেশি পুরনো: " + result.OldFiles.Count +
                          "টি (" + Format.Size(result.OldSize) + ")");
            if (result.ErrorCount > 0)
                sb.AppendLine("পড়া যায়নি (বাদ): " + result.ErrorCount + "টি ফাইল/ফোল্ডার");
            sb.AppendLine();
            sb.AppendLine("বিস্তারিত উপরের ট্যাবগুলোতে। ডিলিট করতে চাইলে ডুপ্লিকেট / পুরনো / " +
                          "বড় ফাইল ট্যাবে টিক দিয়ে নিচের Recycle Bin বাটন চাপুন — " +
                          "প্রতিবার কনফার্মেশন আসবে, স্থায়ী ডিলিট হবে না।");
            summaryBox.Text = sb.ToString();

            FillList(typeView, result.ByType.Select(t => new ListViewItem(
                new[] { t.Type, t.Count.ToString(), Format.Size(t.Size) })));

            var dupItems = new List<ListViewItem>();
            for (int i = 0; i < result.Duplicates.Count; i++)
            {
                DupGroup group = result.Duplicates[i];
                foreach (string path in group.Paths)
                {
                    dupItems.Add(new ListViewItem(
                        new[] { (i + 1).ToString(), Format.Size(group.Size), path })
                    { Tag = path });
                }
            }
            FillList(dupView, dupItems);

            DateTime now = DateTime.Now;
            FillList(oldView, result.OldFiles.Take(1000).Select(f => new ListViewItem(
                new[]
                {
                    Format.Date(f.Modified),
                    ((int)(now - f.Modified).TotalDays).ToString(),
                    Format.Size(f.Size),
                    f.Path
                }) { Tag = f.Path }));

            FillList(bigView, result.BigFiles.Select(f => new ListViewItem(
                new[] { Format.Size(f.Size), Format.Date(f.Modified), f.Path })
            { Tag = f.Path }));

            UpdateButtons();
        }

        private static void FillList(ListView view, IEnumerable<ListViewItem> items)
        {
            view.BeginUpdate();
            view.Items.Clear();
            foreach (ListViewItem item in items) view.Items.Add(item);
            view.EndUpdate();
        }

        private List<string> CheckedPaths()
        {
            var paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (ListView view in new[] { dupView, oldView, bigView })
                foreach (ListViewItem item in view.CheckedItems)
                    if (item.Tag is string) paths.Add((string)item.Tag);
            return paths.ToList();
        }

        private void RecycleChecked()
        {
            if (result == null) return;
            List<string> paths = CheckedPaths();
            if (paths.Count == 0) return;

            var sizeByPath = result.Files
                .GroupBy(f => f.Path, StringComparer.OrdinalIgnoreCase)
                .ToDictionary(g => g.Key, g => g.First().Size,
                              StringComparer.OrdinalIgnoreCase);
            long total = paths.Sum(p => sizeByPath.ContainsKey(p) ? sizeByPath[p] : 0);

            string preview = string.Join("\n", paths.Take(10));
            if (paths.Count > 10) preview += "\n…আরও " + (paths.Count - 10) + "টি";
            DialogResult answer = MessageBox.Show(this,
                paths.Count + "টি ফাইল (" + Format.Size(total) + ") Recycle Bin-এ পাঠানো হবে।\n" +
                "স্থায়ী ডিলিট নয় — Recycle Bin থেকে ফেরত আনা যাবে।\n\n" + preview +
                "\n\nনিশ্চিত?",
                "Recycle Bin-এ পাঠান", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
            if (answer != DialogResult.Yes) return;

            var deleted = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var failed = new List<string>();
            foreach (string path in paths)
            {
                try
                {
                    if (File.Exists(path))
                    {
                        FileSystem.DeleteFile(path, UIOption.OnlyErrorDialogs,
                            RecycleOption.SendToRecycleBin);
                    }
                    deleted.Add(path);
                }
                catch { failed.Add(path); }
            }

            result.Files.RemoveAll(f => deleted.Contains(f.Path));
            foreach (DupGroup group in result.Duplicates)
                group.Paths.RemoveAll(p => deleted.Contains(p));
            result.Recompute();
            ShowResult();

            statusLabel.Text = deleted.Count + "টি ফাইল Recycle Bin-এ পাঠানো হয়েছে।" +
                (failed.Count > 0 ? " " + failed.Count + "টি পাঠানো যায়নি।" : "");
            if (failed.Count > 0)
            {
                MessageBox.Show(this,
                    "এই ফাইলগুলো Recycle Bin-এ পাঠানো যায়নি (হয়তো অন্য প্রোগ্রামে খোলা আছে):\n" +
                    string.Join("\n", failed.Take(10)),
                    Program.AppName, MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void ExportHtml()
        {
            if (result == null) return;
            using (var dialog = new SaveFileDialog
            {
                Title = "HTML রিপোর্ট সেভ করুন",
                Filter = "HTML ফাইল (*.html)|*.html",
                FileName = "File-Report.html",
                InitialDirectory = Environment.GetFolderPath(
                    Environment.SpecialFolder.DesktopDirectory)
            })
            {
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                try
                {
                    File.WriteAllText(dialog.FileName, HtmlReport.Build(result),
                        new UTF8Encoding(true));
                    statusLabel.Text = "রিপোর্ট সেভ হয়েছে: " + dialog.FileName;
                    DialogResult open = MessageBox.Show(this,
                        "রিপোর্ট সেভ হয়েছে। এখন ব্রাউজারে খুলবেন?",
                        Program.AppName, MessageBoxButtons.YesNo, MessageBoxIcon.Question);
                    if (open == DialogResult.Yes)
                        Process.Start(dialog.FileName);
                }
                catch (Exception ex)
                {
                    MessageBox.Show(this, "রিপোর্ট সেভ করা যায়নি:\n" + ex.Message,
                        Program.AppName, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
            }
        }

        private void ShowAbout()
        {
            using (var form = new Form
            {
                Text = "সম্পর্কে",
                Width = 420,
                Height = 300,
                FormBorderStyle = FormBorderStyle.FixedDialog,
                MaximizeBox = false,
                MinimizeBox = false,
                StartPosition = FormStartPosition.CenterParent,
                Font = Font,
                BackColor = Color.White
            })
            {
                var name = new Label
                {
                    Text = Program.AppName + " (File Report) v" + Program.Version,
                    Font = UiFont(14f, FontStyle.Bold),
                    ForeColor = AccentDark,
                    AutoSize = true,
                    Location = new Point(20, 18)
                };
                var desc = new Label
                {
                    Text = "ডুপ্লিকেট, পুরনো আর বড় ফাইলের রিপোর্ট বানায়।\n" +
                           "ডিফল্টে শুধু রিপোর্ট — ডিলিট শুধু আপনার টিক আর\n" +
                           "কনফার্মেশনের পর, তাও Recycle Bin-এ।",
                    AutoSize = true,
                    Location = new Point(20, 56)
                };
                var dev = new Label
                {
                    Text = "ডেভেলপার: " + Program.Developer,
                    AutoSize = true,
                    Location = new Point(20, 130)
                };
                var link = new LinkLabel
                {
                    Text = Program.DeveloperUrl,
                    AutoSize = true,
                    Location = new Point(20, 156),
                    LinkColor = Accent
                };
                link.LinkClicked += (s, e) =>
                {
                    try { Process.Start(Program.DeveloperUrl); } catch { }
                };
                var close = new Button
                {
                    Text = "বন্ধ করুন",
                    AutoSize = true,
                    Location = new Point(20, 200)
                };
                StyleSecondary(close);
                close.Click += (s, e) => form.Close();
                form.Controls.Add(name);
                form.Controls.Add(desc);
                form.Controls.Add(dev);
                form.Controls.Add(link);
                form.Controls.Add(close);
                form.ShowDialog(this);
            }
        }

        private void UpdateScanStatus()
        {
            if (!scanning) return;
            int seconds = (int)(DateTime.Now - scanStarted).TotalSeconds;
            string dots = new string('.', 1 + (seconds % 3));
            statusLabel.Text = lastProgressMessage + dots +
                (progressPercent >= 0 ? "  (" + progressPercent + "%)" : "") +
                "  —  " + seconds + " সেকেন্ড চলছে";
        }

        private void UpdateButtons()
        {
            scanButton.Text = scanning ? "স্ক্যান হচ্ছে…" : "স্ক্যান করুন";
            scanButton.Enabled = !scanning;
            cancelButton.Enabled = scanning;
            exportButton.Enabled = !scanning && result != null;
            recycleButton.Enabled = !scanning && result != null && CheckedPaths().Count > 0;
            folderList.Enabled = !scanning;
            oldDaysInput.Enabled = !scanning;
        }
    }

    internal static class SelfTest
    {
        public static int Run(string resultPath)
        {
            string root = Path.Combine(Path.GetTempPath(),
                "FileReportSelfTest-" + Guid.NewGuid().ToString("N"));
            try
            {
                Directory.CreateDirectory(root);
                string a = Path.Combine(root, "a.txt");
                string b = Path.Combine(root, "sub", "b.txt");
                string c = Path.Combine(root, "c.txt");
                string old = Path.Combine(root, "old.log");
                string big = Path.Combine(root, "big.bin");
                Directory.CreateDirectory(Path.GetDirectoryName(b));

                File.WriteAllText(a, "same-content-12345");
                File.WriteAllText(b, "same-content-12345");   // a-এর ডুপ্লিকেট
                File.WriteAllText(c, "diff-content-67890");   // একই সাইজ, আলাদা কনটেন্ট
                File.WriteAllText(old, "old");
                File.SetLastWriteTime(old, DateTime.Now.AddDays(-200));
                File.WriteAllBytes(big, new byte[2 * 1024 * 1024]);

                ScanResult r = Scanner.ScanAsync(
                    new List<string> { root, Path.Combine(root, "missing-folder") },
                    180, null, CancellationToken.None)
                    .GetAwaiter().GetResult();

                var failures = new List<string>();
                if (r.Files.Count != 5) failures.Add("files=" + r.Files.Count + " expected 5");
                if (r.SkippedFolders.Count != 1) failures.Add("skipped=" + r.SkippedFolders.Count);
                if (r.Duplicates.Count != 1)
                    failures.Add("dupGroups=" + r.Duplicates.Count + " expected 1");
                else if (r.DupWaste != new FileInfo(a).Length)
                    failures.Add("dupWaste=" + r.DupWaste);
                if (r.OldFiles.Count != 1 || r.OldFiles[0].Path != old)
                    failures.Add("oldFiles=" + r.OldFiles.Count);
                if (r.BigFiles.Count == 0 || r.BigFiles[0].Path != big)
                    failures.Add("biggest is not big.bin");
                if (!r.ByType.Any(t => t.Type == ".txt" && t.Count == 3))
                    failures.Add("type .txt count wrong");

                string html = HtmlReport.Build(r);
                if (!html.Contains(Program.DeveloperUrl)) failures.Add("html branding missing");
                if (!html.Contains("ডুপ্লিকেট")) failures.Add("html dup section missing");

                // ---- v2.0: ইনডেক্স + সার্চ ----
                string priceA = Path.Combine(root, "প্রাইস-লিস্ট.pdf");
                string priceB = Path.Combine(root, "sub", "আমার-প্রাইস.txt");
                string photo = Path.Combine(root, "photo.jpg");
                File.WriteAllText(priceA, "price");
                File.WriteAllText(priceB, "price2");
                File.WriteAllBytes(photo, new byte[100]);
                using (var idx = new FileIndex())
                {
                    idx.BuildFromRoots(new[] { root });
                    if (idx.Count < 8) failures.Add("index count=" + idx.Count);
                    var outcome = idx.Search("প্রাইস", SearchFilter.All, 50);
                    if (outcome.TotalMatches != 2)
                        failures.Add("search matches=" + outcome.TotalMatches + " expected 2");
                    else if (!outcome.Results[0].Name.StartsWith("প্রাইস"))
                        failures.Add("search ranking: starts-with not first");
                    var docOnly = idx.Search("প্রাইস", SearchFilter.Documents, 50);
                    if (docOnly.TotalMatches != 2)
                        failures.Add("doc filter=" + docOnly.TotalMatches);
                    var imgOnly = idx.Search("প্রাইস", SearchFilter.Images, 50);
                    if (imgOnly.TotalMatches != 0)
                        failures.Add("image filter=" + imgOnly.TotalMatches);
                    var today = idx.Search("photo", SearchFilter.Today, 50);
                    if (today.TotalMatches != 1)
                        failures.Add("today filter=" + today.TotalMatches);
                    if (idx.LargestFiles(1).Count == 0 ||
                        idx.LargestFiles(1)[0].Path != big)
                        failures.Add("index largest wrong");
                    if (idx.OldestFiles(180, 10).Count != 1)
                        failures.Add("index oldest wrong");
                }

                // ---- v2.0: অর্গানাইজ প্ল্যান + undo ----
                string orgDir = Path.Combine(root, "org");
                Directory.CreateDirectory(orgDir);
                File.WriteAllText(Path.Combine(orgDir, "a.jpg"), "x");
                File.WriteAllText(Path.Combine(orgDir, "b.pdf"), "y");
                File.WriteAllText(Path.Combine(orgDir, "c.mp4"), "z");
                var plans = Ops.OrganizePlan(orgDir);
                if (plans.Count != 3) failures.Add("organize plans=" + plans.Count);
                if (!plans.Any(pl => pl.To.Contains("ছবি")))
                    failures.Add("organize category ছবি missing");
                var orgErrors = new List<string>();
                var doneMoves = Ops.ExecuteMoves(plans, orgErrors);
                if (doneMoves.Count != 3 || orgErrors.Count != 0)
                    failures.Add("organize execute=" + doneMoves.Count);
                if (!File.Exists(Path.Combine(orgDir, "ছবি", "a.jpg")))
                    failures.Add("organize file not moved");
                int undone = Ops.UndoMoves(doneMoves);
                if (undone != 3 || !File.Exists(Path.Combine(orgDir, "a.jpg")))
                    failures.Add("organize undo=" + undone);

                // ---- v2.0: ZIP roundtrip ----
                string zipPath = Path.Combine(root, "test.zip");
                Ops.CreateZip(new List<string> { a, Path.Combine(root, "sub") }, zipPath);
                string extracted = Ops.ExtractHere(zipPath);
                if (!File.Exists(Path.Combine(extracted, "a.txt")))
                    failures.Add("zip extract a.txt missing");
                if (!File.Exists(Path.Combine(extracted, "sub", "b.txt")))
                    failures.Add("zip extract sub/b.txt missing");

                string report = failures.Count == 0
                    ? "SELF-TEST PASS: files=" + r.Files.Count +
                      " dupGroups=" + r.Duplicates.Count +
                      " dupWaste=" + r.DupWaste +
                      " old=" + r.OldFiles.Count +
                      " total=" + Format.Size(r.TotalSize) +
                      " index+search+organize+zip OK"
                    : "SELF-TEST FAIL: " + string.Join("; ", failures);

                if (!string.IsNullOrEmpty(resultPath))
                    File.WriteAllText(resultPath, report, new UTF8Encoding(true));
                Console.WriteLine(report);
                return failures.Count == 0 ? 0 : 1;
            }
            catch (Exception ex)
            {
                string report = "SELF-TEST FAIL: exception " + ex;
                try
                {
                    if (!string.IsNullOrEmpty(resultPath))
                        File.WriteAllText(resultPath, report, new UTF8Encoding(true));
                }
                catch { }
                Console.WriteLine(report);
                return 1;
            }
            finally
            {
                try { Directory.Delete(root, true); } catch { }
            }
        }
    }
}
