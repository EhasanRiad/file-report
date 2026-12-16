using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.VisualBasic.FileIO;

namespace FileReport
{
    internal sealed class CircleButton : Button
    {
        public string Glyph = "";
        public Color FillColor = Theme.Beige;
        public Color GlyphColor = Theme.Ink;
        public CircleButton()
        {
            FlatStyle = FlatStyle.Flat;
            FlatAppearance.BorderSize = 0;
            BackColor = Theme.Card;
            Cursor = Cursors.Hand;
            Size = new Size(40, 40);
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            e.Graphics.Clear(Parent != null ? Parent.BackColor : Theme.Card);
            using (var brush = new SolidBrush(FillColor))
                e.Graphics.FillEllipse(brush, 1, 1, Width - 3, Height - 3);
            if (Glyph == "min")
                using (var pen = new Pen(GlyphColor, 3))
                    e.Graphics.DrawLine(pen, 13, Height / 2, Width - 13, Height / 2);
            else if (Glyph == "max")
                using (var pen = new Pen(GlyphColor, 2.5f))
                    e.Graphics.DrawRectangle(pen, 13, 13, Width - 26, Height - 26);
            else if (Glyph == "close")
                using (var pen = new Pen(GlyphColor, 3))
                {
                    e.Graphics.DrawLine(pen, 14, 14, Width - 14, Height - 14);
                    e.Graphics.DrawLine(pen, Width - 14, 14, 14, Height - 14);
                }
        }
    }

    internal sealed class ManagerForm : Form
    {
        private sealed class TabState
        {
            public string Path;                 // ফোল্ডার পাথ (ভার্চুয়াল ভিউতে null)
            public string VirtualKind;          // null / big / old / disk
            public string Title;
            public List<string> Back = new List<string>();
            public List<string> Forward = new List<string>();
        }

        private sealed class RowData
        {
            public string Path;
            public string Name;
            public long Size;
            public DateTime Modified;
            public bool IsDir;
            public string TypeLabel;
        }

        private readonly FileIndex index = new FileIndex();
        private readonly List<TabState> tabs = new List<TabState>();
        private TabState currentTab;
        private List<RowData> currentRows = new List<RowData>();
        private readonly Stack<List<Ops.MovePlan>> undoStack =
            new Stack<List<Ops.MovePlan>>();

        // কন্ট্রোল
        private CardPanel topCard;
        private Panel searchPill;
        private TextBox searchBox;
        private Label searchBadge;
        private CardPanel searchDropdown;
        private ListBox searchResults;
        private readonly List<PillButton> filterPills = new List<PillButton>();
        private SearchFilter activeFilter = SearchFilter.All;
        private List<IndexEntry> lastSearchResults = new List<IndexEntry>();
        private string lastQuery = "";
        private readonly System.Windows.Forms.Timer searchDebounce =
            new System.Windows.Forms.Timer { Interval = 120 };
        private readonly System.Windows.Forms.Timer statusTimer =
            new System.Windows.Forms.Timer { Interval = 500 };

        private FlowLayoutPanel sidebarFlow;
        private SidebarItem dupItem, oldItem, bigItem;
        private readonly List<SidebarItem> navItems = new List<SidebarItem>();
        private FlowLayoutPanel tabBar;
        private FlowLayoutPanel breadcrumbBar;
        private ListView fileList;
        private readonly ImageList smallImages = new ImageList { ImageSize = new Size(36, 36), ColorDepth = ColorDepth.Depth32Bit };
        private readonly ImageList largeImages = new ImageList { ImageSize = new Size(56, 56), ColorDepth = ColorDepth.Depth32Bit };
        private bool gridView;
        private int sortColumn;
        private bool sortAsc = true;

        private PictureBox previewImage;
        private Label previewTileLabel;
        private TextBox previewText;
        private Label previewName;
        private Label previewDetails;
        private Label previewDupHint;
        private PillButton openButton, showFolderButton, recycleButton;

        private Label indexStatusLabel;
        private Label selectionLabel;
        private ProgressBar indexProgress;
        private DateTime indexStarted;
        private int indexProgressCount;
        private bool indexFromCache;
        private DateTime lastStaleRebuild = DateTime.MinValue;

        private bool maximized;
        private Rectangle restoreBounds;

        [DllImport("user32.dll")]
        private static extern bool ReleaseCapture();
        [DllImport("user32.dll")]
        private static extern IntPtr SendMessage(IntPtr hWnd, int msg, IntPtr wParam, IntPtr lParam);

        public ManagerForm()
        {
            Text = "ফাইল ম্যানেজার";
            Width = 1460;
            Height = 920;
            MinimumSize = new Size(1120, 700);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Theme.Cream;
            Font = Theme.Font(10.5f);
            FormBorderStyle = FormBorderStyle.None;
            KeyPreview = true;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

            BuildLayout();
            NewTab(HomePath(), null);
            StartIndex();
            statusTimer.Tick += (s, e) => UpdateIndexStatus();
            statusTimer.Start();
            searchDebounce.Tick += (s, e) => { searchDebounce.Stop(); RunSearch(); };
            FormClosing += (s, e) =>
            {
                try { index.SaveCache(); } catch { }
                index.Dispose();
            };
        }

        private static string HomePath()
        {
            return Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        }

        // ================= লেআউট =================
        private void BuildLayout()
        {
            var root = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 3,
                Padding = new Padding(16, 14, 16, 12),
                BackColor = Theme.Cream
            };
            root.RowStyles.Add(new RowStyle(SizeType.Absolute, 86));
            root.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            root.RowStyles.Add(new RowStyle(SizeType.Absolute, 58));
            Controls.Add(root);

            root.Controls.Add(BuildTopBar(), 0, 0);

            var middle = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 3,
                RowCount = 1,
                BackColor = Theme.Cream,
                Margin = new Padding(0, 10, 0, 10)
            };
            middle.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 308));
            middle.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            middle.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 352));
            middle.Controls.Add(BuildSidebar(), 0, 0);
            middle.Controls.Add(BuildMainCard(), 1, 0);
            middle.Controls.Add(BuildPreviewCard(), 2, 0);
            root.Controls.Add(middle, 0, 1);

            root.Controls.Add(BuildStatusBar(), 0, 2);

            BuildSearchDropdown();
        }

        private Control BuildTopBar()
        {
            topCard = new CardPanel { Dock = DockStyle.Fill, Radius = 28 };
            topCard.MouseDown += DragWindow;

            var logo = new Panel { Location = new Point(22, 17), Size = new Size(48, 48), BackColor = Theme.Card };
            logo.Paint += (s, e) =>
            {
                e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
                using (GraphicsPath p = Theme.Rounded(new Rectangle(0, 0, 47, 47), 13))
                using (var brush = new SolidBrush(Theme.Green))
                    e.Graphics.FillPath(brush, p);
                TextRenderer.DrawText(e.Graphics, "ফা", Theme.Font(17f, FontStyle.Bold),
                    new Rectangle(0, 0, 48, 48), Color.White,
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
            };
            logo.MouseDown += DragWindow;
            topCard.Controls.Add(logo);

            var title = new Label
            {
                Text = "ফাইল ম্যানেজার",
                Font = Theme.Font(17f, FontStyle.Bold),
                ForeColor = Theme.Ink,
                AutoSize = true,
                Location = new Point(84, 24),
                BackColor = Theme.Card
            };
            title.MouseDown += DragWindow;
            topCard.Controls.Add(title);

            var dot = new Panel { Size = new Size(14, 14), BackColor = Theme.Card };
            dot.Paint += (s, e) =>
            {
                e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
                using (var brush = new SolidBrush(Theme.Red))
                    e.Graphics.FillEllipse(brush, 0, 0, 13, 13);
            };
            topCard.Controls.Add(dot);

            // সার্চ পিল
            searchPill = new Panel { Height = 52, BackColor = Theme.Card };
            searchPill.Paint += (s, e) =>
            {
                e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
                var rect = new Rectangle(1, 1, searchPill.Width - 3, searchPill.Height - 3);
                using (GraphicsPath p = Theme.Rounded(rect, 26))
                {
                    using (var brush = new SolidBrush(Color.FromArgb(250, 247, 240)))
                        e.Graphics.FillPath(brush, p);
                    using (var pen = new Pen(searchBox.Focused ? Theme.Green : Theme.Line,
                        searchBox.Focused ? 2.5f : 1.5f))
                        e.Graphics.DrawPath(pen, p);
                }
                using (var pen = new Pen(Theme.Grey, 3f))
                {
                    e.Graphics.DrawEllipse(pen, 20, 15, 20, 20);
                    e.Graphics.DrawLine(pen, 36, 31, 48, 43);
                }
            };
            searchBox = new TextBox
            {
                BorderStyle = BorderStyle.None,
                Font = Theme.Font(13f),
                BackColor = Color.FromArgb(250, 247, 240),
                ForeColor = Theme.Ink
            };
            searchBox.TextChanged += (s, e) =>
            {
                searchDebounce.Stop();
                if (string.IsNullOrWhiteSpace(searchBox.Text))
                {
                    HideSearchDropdown();
                    searchBadge.Text = "Ctrl + K";
                }
                else searchDebounce.Start();
                searchPill.Invalidate();
            };
            searchBox.KeyDown += SearchBoxKeyDown;
            searchBox.GotFocus += (s, e) => searchPill.Invalidate();
            searchBox.LostFocus += (s, e) => searchPill.Invalidate();
            searchPill.Controls.Add(searchBox);

            searchBadge = new Label
            {
                Text = "Ctrl + K",
                Font = Theme.Font(10f, FontStyle.Bold),
                ForeColor = Theme.Grey,
                BackColor = Theme.Beige,
                AutoSize = false,
                Size = new Size(104, 34),
                TextAlign = ContentAlignment.MiddleCenter
            };
            searchPill.Controls.Add(searchBadge);
            topCard.Controls.Add(searchPill);

            var minBtn = new CircleButton { Glyph = "min" };
            minBtn.Click += (s, e) => WindowState = FormWindowState.Minimized;
            var maxBtn = new CircleButton { Glyph = "max" };
            maxBtn.Click += (s, e) => ToggleMaximize();
            var closeBtn = new CircleButton
            {
                Glyph = "close",
                FillColor = Theme.RedTint,
                GlyphColor = Theme.Red
            };
            closeBtn.Click += (s, e) => Close();
            topCard.Controls.Add(minBtn);
            topCard.Controls.Add(maxBtn);
            topCard.Controls.Add(closeBtn);

            topCard.Resize += (s, e) =>
            {
                dot.Location = new Point(84 + title.Width + 14, 34);
                int searchW = Math.Max(320, topCard.Width - 760);
                searchPill.Location = new Point(400, 15);
                searchPill.Size = new Size(searchW, 52);
                searchBox.Location = new Point(60, 13);
                searchBox.Size = new Size(searchW - 190, 28);
                searchBadge.Location = new Point(searchW - 118, 9);
                closeBtn.Location = new Point(topCard.Width - 62, 21);
                maxBtn.Location = new Point(topCard.Width - 116, 21);
                minBtn.Location = new Point(topCard.Width - 170, 21);
            };
            return topCard;
        }

        private void DragWindow(object sender, MouseEventArgs e)
        {
            if (e.Button == MouseButtons.Left && !maximized)
            {
                ReleaseCapture();
                SendMessage(Handle, 0xA1, (IntPtr)2, IntPtr.Zero);
            }
        }

        private void ToggleMaximize()
        {
            if (maximized)
            {
                Bounds = restoreBounds;
                maximized = false;
            }
            else
            {
                restoreBounds = Bounds;
                Bounds = Screen.FromControl(this).WorkingArea;
                maximized = true;
            }
        }

        protected override void WndProc(ref Message m)
        {
            const int WM_NCHITTEST = 0x84;
            if (m.Msg == WM_NCHITTEST && !maximized)
            {
                base.WndProc(ref m);
                Point p = PointToClient(new Point(m.LParam.ToInt32() & 0xFFFF,
                    m.LParam.ToInt32() >> 16));
                const int grip = 8;
                bool left = p.X <= grip, right = p.X >= Width - grip;
                bool top = p.Y <= grip, bottom = p.Y >= Height - grip;
                if (left && top) m.Result = (IntPtr)13;
                else if (right && top) m.Result = (IntPtr)14;
                else if (left && bottom) m.Result = (IntPtr)16;
                else if (right && bottom) m.Result = (IntPtr)17;
                else if (left) m.Result = (IntPtr)10;
                else if (right) m.Result = (IntPtr)11;
                else if (top) m.Result = (IntPtr)12;
                else if (bottom) m.Result = (IntPtr)15;
                return;
            }
            base.WndProc(ref m);
        }

        private Control BuildSidebar()
        {
            var card = new CardPanel { Dock = DockStyle.Fill, Radius = 26, Margin = new Padding(0, 0, 12, 0) };
            sidebarFlow = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill,
                FlowDirection = FlowDirection.TopDown,
                WrapContents = false,
                AutoScroll = true,
                BackColor = Theme.Card,
                Padding = new Padding(16, 14, 16, 10)
            };
            card.Controls.Add(sidebarFlow);
            sidebarFlow.Resize += (s, e) =>
            {
                foreach (Control c in sidebarFlow.Controls)
                    c.Width = sidebarFlow.ClientSize.Width - 36;
            };

            AddSectionLabel("দ্রুত অ্যাক্সেস");
            string profile = HomePath();
            AddNavItem("হোম", Theme.Green, profile);
            AddNavItem("Downloads", Theme.Blue, Path.Combine(profile, "Downloads"));
            AddNavItem("Desktop", Theme.Purple,
                Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory));
            AddNavItem("Documents", Theme.Amber,
                Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments));
            AddNavItem("ছবি", Theme.Pink,
                Environment.GetFolderPath(Environment.SpecialFolder.MyPictures));
            var favItem = new SidebarItem("পছন্দের ফোল্ডার", Theme.Red);
            favItem.Clicked += (s, e) => ShowFavorites(favItem);
            sidebarFlow.Controls.Add(favItem);

            AddSectionLabel("ড্রাইভ");
            foreach (DriveInfo drive in DriveInfo.GetDrives())
            {
                try
                {
                    if (!drive.IsReady) continue;
                    double frac = 1.0 - (double)drive.AvailableFreeSpace / drive.TotalSize;
                    string label = drive.Name.TrimEnd('\\') + "  " +
                        (string.IsNullOrEmpty(drive.VolumeLabel) ? "" : drive.VolumeLabel);
                    string usage = Format.Size(drive.TotalSize - drive.AvailableFreeSpace) +
                        " / " + Format.Size(drive.TotalSize);
                    var bar = new DriveBar(label, usage, frac);
                    string root = drive.RootDirectory.FullName;
                    bar.Clicked += (s, e) => Navigate(root);
                    sidebarFlow.Controls.Add(bar);
                }
                catch { }
            }

            AddSectionLabel("স্মার্ট টুলস");
            dupItem = new SidebarItem("ডুপ্লিকেট ফাইল", Theme.Red);
            dupItem.BadgeFill = Theme.RedTint; dupItem.BadgeText = Theme.Red;
            dupItem.Clicked += (s, e) => OpenReportWindow();
            sidebarFlow.Controls.Add(dupItem);

            oldItem = new SidebarItem("পুরনো ফাইল", Theme.Amber);
            oldItem.Clicked += (s, e) => OpenVirtual("old", "পুরনো ফাইল");
            sidebarFlow.Controls.Add(oldItem);

            bigItem = new SidebarItem("বড় ফাইল", Theme.Blue);
            bigItem.Clicked += (s, e) => OpenVirtual("big", "বড় ফাইল");
            sidebarFlow.Controls.Add(bigItem);

            var organizeItem = new SidebarItem("অর্গানাইজ করুন", Theme.Green);
            organizeItem.Clicked += (s, e) => OrganizeCurrentFolder();
            sidebarFlow.Controls.Add(organizeItem);

            var diskItem = new SidebarItem("ডিস্ক অ্যানালাইসিস", Theme.Purple);
            diskItem.Clicked += (s, e) => OpenVirtual("disk", "ডিস্ক অ্যানালাইসিস");
            sidebarFlow.Controls.Add(diskItem);

            var reportItem = new SidebarItem("ফাইল রিপোর্ট (HTML)", Theme.Grey);
            reportItem.Clicked += (s, e) => OpenReportWindow();
            sidebarFlow.Controls.Add(reportItem);

            var devLabel = new Label
            {
                Text = "ডেভেলপার: ইহসান রিয়াদ",
                Font = Theme.Font(10f),
                ForeColor = Theme.Grey,
                AutoSize = false,
                Height = 34,
                BackColor = Theme.Card,
                TextAlign = ContentAlignment.MiddleLeft,
                Margin = new Padding(14, 18, 0, 0)
            };
            sidebarFlow.Controls.Add(devLabel);
            return card;
        }

        private void AddSectionLabel(string text)
        {
            sidebarFlow.Controls.Add(new Label
            {
                Text = text,
                Font = Theme.Font(10f, FontStyle.Bold),
                ForeColor = Theme.Grey,
                AutoSize = false,
                Height = 32,
                BackColor = Theme.Card,
                TextAlign = ContentAlignment.BottomLeft,
                Margin = new Padding(14, 10, 0, 2)
            });
        }

        private void AddNavItem(string label, Color dot, string path)
        {
            var item = new SidebarItem(label, dot) { Tag = path };
            item.Clicked += (s, e) => Navigate(path);
            navItems.Add(item);
            sidebarFlow.Controls.Add(item);
        }

        private Control BuildMainCard()
        {
            var card = new CardPanel { Dock = DockStyle.Fill, Radius = 26, Margin = new Padding(0, 0, 12, 0) };
            var layout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 4,
                BackColor = Theme.Card,
                Padding = new Padding(18, 14, 18, 14)
            };
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 52));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 44));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 54));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            card.Controls.Add(layout);

            tabBar = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill, WrapContents = false,
                BackColor = Theme.Card, AutoScroll = true
            };
            layout.Controls.Add(tabBar, 0, 0);

            var crumbRow = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill, WrapContents = false, BackColor = Theme.Card
            };
            var backBtn = MakePill("<", Theme.Beige, Theme.Ink);
            backBtn.Width = 44;
            backBtn.Click += (s, e) => GoBack();
            var fwdBtn = MakePill(">", Theme.Beige, Theme.Ink);
            fwdBtn.Width = 44;
            fwdBtn.Click += (s, e) => GoForward();
            var upBtn = MakePill("উপরে", Theme.Beige, Theme.Ink);
            upBtn.Click += (s, e) => GoUp();
            crumbRow.Controls.Add(backBtn);
            crumbRow.Controls.Add(fwdBtn);
            crumbRow.Controls.Add(upBtn);
            breadcrumbBar = new FlowLayoutPanel
            {
                AutoSize = true, WrapContents = false, BackColor = Theme.Card,
                Margin = new Padding(10, 4, 0, 0)
            };
            crumbRow.Controls.Add(breadcrumbBar);
            layout.Controls.Add(crumbRow, 0, 1);

            var toolbar = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill, WrapContents = false, BackColor = Theme.Card
            };
            var newFolderBtn = MakePill("নতুন ফোল্ডার", Theme.GreenTint, Theme.GreenDark, true);
            newFolderBtn.Click += (s, e) => NewFolder();
            var copyBtn = MakePill("কপি", Theme.Beige, Theme.Ink);
            copyBtn.Click += (s, e) => CopySelection(false);
            var pasteBtn = MakePill("পেস্ট", Theme.Beige, Theme.Ink);
            pasteBtn.Click += (s, e) => PasteClipboard();
            var zipBtn = MakePill("ZIP করুন", Theme.Beige, Theme.Ink);
            zipBtn.Click += (s, e) => ZipSelection();
            var renameBtn = MakePill("রিনেম", Theme.Beige, Theme.Ink);
            renameBtn.Click += (s, e) => RenameSelection();
            var viewBtn = MakePill("লিস্ট | গ্রিড", Theme.Beige, Theme.Ink);
            viewBtn.Click += (s, e) => ToggleView();
            foreach (Control c in new Control[]
                { newFolderBtn, copyBtn, pasteBtn, zipBtn, renameBtn, viewBtn })
                toolbar.Controls.Add(c);
            layout.Controls.Add(toolbar, 0, 2);

            fileList = new ListView
            {
                Dock = DockStyle.Fill,
                View = View.Details,
                FullRowSelect = true,
                CheckBoxes = true,
                OwnerDraw = true,
                BorderStyle = BorderStyle.None,
                BackColor = Theme.Card,
                Font = Theme.Font(11.5f),
                SmallImageList = smallImages,
                LargeImageList = largeImages,
                AllowDrop = true,
                HideSelection = false
            };
            fileList.Columns.Add("নাম", 400);
            fileList.Columns.Add("সাইজ", 110);
            fileList.Columns.Add("তারিখ", 140);
            fileList.Columns.Add("টাইপ", 110);
            fileList.DrawColumnHeader += DrawColumnHeader;
            fileList.DrawItem += DrawFileItem;
            fileList.DrawSubItem += DrawFileSubItem;
            fileList.ColumnClick += (s, e) =>
            {
                if (sortColumn == e.Column) sortAsc = !sortAsc;
                else { sortColumn = e.Column; sortAsc = true; }
                PopulateList();
            };
            fileList.DoubleClick += (s, e) => OpenSelected();
            fileList.SelectedIndexChanged += (s, e) => OnSelectionChanged();
            fileList.ItemChecked += (s, e) => OnSelectionChanged();
            fileList.KeyDown += FileListKeyDown;
            fileList.ItemDrag += (s, e) =>
            {
                List<string> paths = SelectedPaths();
                if (paths.Count == 0) return;
                var data = new DataObject(DataFormats.FileDrop, paths.ToArray());
                DoDragDrop(data, DragDropEffects.Copy);
            };
            fileList.DragEnter += (s, e) =>
            {
                e.Effect = e.Data.GetDataPresent(DataFormats.FileDrop)
                    ? DragDropEffects.Copy : DragDropEffects.None;
            };
            fileList.DragDrop += (s, e) =>
            {
                var paths = e.Data.GetData(DataFormats.FileDrop) as string[];
                if (paths != null) DropCopy(paths);
            };
            fileList.ContextMenuStrip = BuildContextMenu();
            layout.Controls.Add(fileList, 0, 3);
            return card;
        }

        private PillButton MakePill(string text, Color fill, Color fg, bool bold = false)
        {
            var btn = new PillButton { FillColor = fill, TextColor = fg, Margin = new Padding(0, 4, 10, 4) };
            btn.SetText(text, bold);
            return btn;
        }

        private ContextMenuStrip BuildContextMenu()
        {
            var menu = new ContextMenuStrip { Font = Theme.Font(11f) };
            menu.Items.Add("খুলুন", null, (s, e) => OpenSelected());
            menu.Items.Add("ফোল্ডারে দেখান", null, (s, e) => ShowInFolder());
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("কপি", null, (s, e) => CopySelection(false));
            menu.Items.Add("কাট", null, (s, e) => CopySelection(true));
            menu.Items.Add("পেস্ট", null, (s, e) => PasteClipboard());
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("রিনেম", null, (s, e) => RenameSelection());
            menu.Items.Add("ZIP করুন", null, (s, e) => ZipSelection());
            menu.Items.Add("এখানে আনজিপ করুন", null, (s, e) => UnzipSelection());
            menu.Items.Add("পাথ কপি করুন", null, (s, e) =>
            {
                List<string> paths = SelectedPaths();
                if (paths.Count > 0)
                {
                    try { Clipboard.SetText(string.Join("\r\n", paths)); } catch { }
                }
            });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Recycle Bin-এ পাঠান", null, (s, e) => DeleteSelection());
            return menu;
        }

        private Control BuildPreviewCard()
        {
            var card = new CardPanel { Dock = DockStyle.Fill, Radius = 26 };
            var layout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 1,
                RowCount = 5,
                BackColor = Theme.Card,
                Padding = new Padding(18, 16, 18, 14)
            };
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 196));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            card.Controls.Add(layout);

            var previewHost = new Panel { Dock = DockStyle.Fill, BackColor = Theme.Card };
            previewImage = new PictureBox
            {
                Dock = DockStyle.Fill, SizeMode = PictureBoxSizeMode.Zoom,
                BackColor = Theme.GreenTint, Visible = false
            };
            previewTileLabel = new Label
            {
                Dock = DockStyle.Fill, BackColor = Theme.Green,
                ForeColor = Color.White, Font = Theme.Font(30f, FontStyle.Bold),
                TextAlign = ContentAlignment.MiddleCenter, Text = "ফাইল"
            };
            previewText = new TextBox
            {
                Dock = DockStyle.Fill, Multiline = true, ReadOnly = true,
                BorderStyle = BorderStyle.None, BackColor = Color.FromArgb(250, 247, 240),
                Font = Theme.Font(10f), Visible = false, ScrollBars = ScrollBars.Vertical
            };
            previewHost.Controls.Add(previewImage);
            previewHost.Controls.Add(previewTileLabel);
            previewHost.Controls.Add(previewText);
            layout.Controls.Add(previewHost, 0, 0);

            previewName = new Label
            {
                Dock = DockStyle.Fill, Font = Theme.Font(14f, FontStyle.Bold),
                ForeColor = Theme.Ink, BackColor = Theme.Card,
                AutoSize = false, Height = 58,
                Margin = new Padding(0, 12, 0, 0)
            };
            layout.Controls.Add(previewName, 0, 1);

            previewDetails = new Label
            {
                Dock = DockStyle.Fill, Font = Theme.Font(11f),
                ForeColor = Theme.Ink, BackColor = Theme.Card, AutoSize = false, Height = 104
            };
            layout.Controls.Add(previewDetails, 0, 2);

            previewDupHint = new Label
            {
                Dock = DockStyle.Fill, Font = Theme.Font(11f, FontStyle.Bold),
                ForeColor = Theme.Red, BackColor = Theme.Card, AutoSize = false
            };
            layout.Controls.Add(previewDupHint, 0, 3);

            var buttons = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill, WrapContents = true, BackColor = Theme.Card,
                AutoSize = true
            };
            openButton = MakePill("খুলুন", Theme.Green, Color.White, true);
            openButton.Click += (s, e) => OpenSelected();
            showFolderButton = MakePill("ফোল্ডারে দেখান", Theme.Beige, Theme.Ink);
            showFolderButton.Click += (s, e) => ShowInFolder();
            recycleButton = MakePill("Recycle Bin-এ পাঠান", Theme.RedTint, Theme.Red, true);
            recycleButton.Click += (s, e) => DeleteSelection();
            buttons.Controls.Add(openButton);
            buttons.Controls.Add(showFolderButton);
            buttons.Controls.Add(recycleButton);
            layout.Controls.Add(buttons, 0, 4);
            return card;
        }

        private Control BuildStatusBar()
        {
            var card = new CardPanel { Dock = DockStyle.Fill, Radius = 24 };
            var dot = new Panel { Size = new Size(13, 13), Location = new Point(22, 18), BackColor = Theme.Card };
            dot.Paint += (s, e) =>
            {
                e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
                using (var brush = new SolidBrush(index.IsBuilding ? Theme.Amber : Theme.Green))
                    e.Graphics.FillEllipse(brush, 0, 0, 12, 12);
            };
            card.Controls.Add(dot);
            indexStatusLabel = new Label
            {
                Text = "ইনডেক্স তৈরি হচ্ছে…",
                Font = Theme.Font(11f, FontStyle.Bold),
                ForeColor = Theme.GreenDark,
                AutoSize = true,
                Location = new Point(46, 13),
                BackColor = Theme.Card
            };
            card.Controls.Add(indexStatusLabel);
            indexProgress = new ProgressBar
            {
                Height = 8, Style = ProgressBarStyle.Marquee,
                MarqueeAnimationSpeed = 30, Visible = false
            };
            card.Controls.Add(indexProgress);
            selectionLabel = new Label
            {
                Text = "",
                Font = Theme.Font(11f),
                ForeColor = Theme.Grey,
                AutoSize = true,
                BackColor = Theme.Card
            };
            card.Controls.Add(selectionLabel);
            card.Resize += (s, e) =>
            {
                selectionLabel.Location = new Point(
                    card.Width - selectionLabel.Width - 24, 13);
                indexProgress.Location = new Point(46, 38);
                indexProgress.Width = Math.Max(200, card.Width - 420);
                dot.Invalidate();
            };
            return card;
        }

        private void BuildSearchDropdown()
        {
            searchDropdown = new CardPanel
            {
                Radius = 24, Visible = false, Size = new Size(760, 520)
            };
            var layout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 3,
                BackColor = Theme.Card, Padding = new Padding(18, 14, 18, 12)
            };
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 34));
            layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 52));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            searchDropdown.Controls.Add(layout);

            var header = new Label
            {
                Name = "searchHeader",
                Text = "সাথে সাথে রেজাল্ট",
                Font = Theme.Font(11f, FontStyle.Bold),
                ForeColor = Theme.Grey,
                Dock = DockStyle.Fill, BackColor = Theme.Card
            };
            layout.Controls.Add(header, 0, 0);

            var filters = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill, WrapContents = false, BackColor = Theme.Card
            };
            var defs = new[]
            {
                new KeyValuePair<string, SearchFilter>("সব", SearchFilter.All),
                new KeyValuePair<string, SearchFilter>("ডকুমেন্ট", SearchFilter.Documents),
                new KeyValuePair<string, SearchFilter>("ছবি", SearchFilter.Images),
                new KeyValuePair<string, SearchFilter>("ভিডিও", SearchFilter.Videos),
                new KeyValuePair<string, SearchFilter>("আজকের", SearchFilter.Today)
            };
            foreach (var def in defs)
            {
                var pill = MakePill(def.Key,
                    def.Value == SearchFilter.All ? Theme.Green : Theme.Beige,
                    def.Value == SearchFilter.All ? Color.White : Theme.Ink,
                    def.Value == SearchFilter.All);
                pill.Tag = def.Value;
                pill.Click += (s, e) =>
                {
                    activeFilter = (SearchFilter)pill.Tag;
                    foreach (PillButton p in filterPills)
                    {
                        bool active = (SearchFilter)p.Tag == activeFilter;
                        p.FillColor = active ? Theme.Green : Theme.Beige;
                        p.TextColor = active ? Color.White : Theme.Ink;
                        p.Invalidate();
                    }
                    RunSearch();
                    searchBox.Focus();
                };
                filterPills.Add(pill);
                filters.Controls.Add(pill);
            }
            layout.Controls.Add(filters, 0, 1);

            searchResults = new ListBox
            {
                Dock = DockStyle.Fill,
                BorderStyle = BorderStyle.None,
                DrawMode = DrawMode.OwnerDrawFixed,
                ItemHeight = 66,
                Font = Theme.Font(12f),
                BackColor = Theme.Card,
                IntegralHeight = false
            };
            searchResults.DrawItem += DrawSearchResult;
            searchResults.MouseClick += (s, e) =>
            {
                int i = searchResults.IndexFromPoint(e.Location);
                if (i >= 0) { searchResults.SelectedIndex = i; OpenSearchResult(); }
            };
            layout.Controls.Add(searchResults, 0, 2);

            Controls.Add(searchDropdown);
            searchDropdown.BringToFront();
        }

        // ================= নেভিগেশন =================
        private void NewTab(string path, string virtualKind)
        {
            var tab = new TabState
            {
                Path = path,
                VirtualKind = virtualKind,
                Title = virtualKind != null ? VirtualTitle(virtualKind)
                    : (path == HomePath() ? "হোম" : new DirectoryInfo(path).Name)
            };
            if (string.IsNullOrEmpty(tab.Title)) tab.Title = path;
            tabs.Add(tab);
            currentTab = tab;
            RebuildTabs();
            LoadCurrentTab();
        }

        private static string VirtualTitle(string kind)
        {
            if (kind == "big") return "বড় ফাইল";
            if (kind == "old") return "পুরনো ফাইল";
            return "ডিস্ক অ্যানালাইসিস";
        }

        private void OpenVirtual(string kind, string title)
        {
            var existing = tabs.FirstOrDefault(t => t.VirtualKind == kind);
            if (existing != null)
            {
                currentTab = existing;
                RebuildTabs();
                LoadCurrentTab();
            }
            else NewTab(null, kind);
        }

        private void RebuildTabs()
        {
            tabBar.Controls.Clear();
            foreach (TabState tab in tabs)
            {
                bool active = tab == currentTab;
                var pill = MakePill(tab.Title + "   ×",
                    active ? Theme.Green : Theme.Beige,
                    active ? Color.White : Theme.Ink, active);
                pill.Tag = tab;
                pill.MouseDown += (s, e) =>
                {
                    var t = (TabState)pill.Tag;
                    if (e.X > pill.Width - 34 && tabs.Count > 1)
                    {
                        tabs.Remove(t);
                        if (currentTab == t) currentTab = tabs[tabs.Count - 1];
                        RebuildTabs();
                        LoadCurrentTab();
                    }
                    else if (currentTab != t)
                    {
                        currentTab = t;
                        RebuildTabs();
                        LoadCurrentTab();
                    }
                };
                tabBar.Controls.Add(pill);
            }
            var plus = MakePill("+", Theme.Beige, Theme.Ink, true);
            plus.Width = 48;
            plus.Click += (s, e) => NewTab(HomePath(), null);
            tabBar.Controls.Add(plus);
        }

        private void Navigate(string path)
        {
            if (string.IsNullOrEmpty(path) || !Directory.Exists(path))
            {
                MessageBox.Show(this, "ফোল্ডারটা পাওয়া যাচ্ছে না:\n" + path,
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            if (currentTab == null) { NewTab(path, null); return; }
            if (currentTab.Path != null &&
                !string.Equals(currentTab.Path, path, StringComparison.OrdinalIgnoreCase))
            {
                currentTab.Back.Add(currentTab.Path);
                currentTab.Forward.Clear();
            }
            currentTab.Path = path;
            currentTab.VirtualKind = null;
            currentTab.Title = path == HomePath() ? "হোম"
                : (new DirectoryInfo(path).Name.Length == 0 ? path : new DirectoryInfo(path).Name);
            RebuildTabs();
            LoadCurrentTab();
        }

        private void GoBack()
        {
            if (currentTab == null || currentTab.Back.Count == 0) return;
            string target = currentTab.Back[currentTab.Back.Count - 1];
            currentTab.Back.RemoveAt(currentTab.Back.Count - 1);
            if (currentTab.Path != null) currentTab.Forward.Add(currentTab.Path);
            currentTab.Path = target;
            currentTab.VirtualKind = null;
            currentTab.Title = new DirectoryInfo(target).Name;
            RebuildTabs();
            LoadCurrentTab();
        }

        private void GoForward()
        {
            if (currentTab == null || currentTab.Forward.Count == 0) return;
            string target = currentTab.Forward[currentTab.Forward.Count - 1];
            currentTab.Forward.RemoveAt(currentTab.Forward.Count - 1);
            if (currentTab.Path != null) currentTab.Back.Add(currentTab.Path);
            currentTab.Path = target;
            currentTab.VirtualKind = null;
            currentTab.Title = new DirectoryInfo(target).Name;
            RebuildTabs();
            LoadCurrentTab();
        }

        private void GoUp()
        {
            if (currentTab == null || currentTab.Path == null) return;
            DirectoryInfo parent = Directory.GetParent(currentTab.Path);
            if (parent != null) Navigate(parent.FullName);
        }

        private void RebuildBreadcrumb()
        {
            breadcrumbBar.Controls.Clear();
            if (currentTab == null) return;
            if (currentTab.VirtualKind != null)
            {
                breadcrumbBar.Controls.Add(CrumbLabel(VirtualTitle(currentTab.VirtualKind), null, true));
                return;
            }
            string path = currentTab.Path;
            var parts = new List<KeyValuePair<string, string>>();
            string root = Path.GetPathRoot(path);
            parts.Add(new KeyValuePair<string, string>(
                path == HomePath() ? "হোম" : root.TrimEnd('\\'), root));
            string rel = path.Substring(root.Length);
            string acc = root;
            foreach (string seg in rel.Split(new[] { '\\' }, StringSplitOptions.RemoveEmptyEntries))
            {
                acc = Path.Combine(acc, seg);
                parts.Add(new KeyValuePair<string, string>(seg, acc));
            }
            for (int i = 0; i < parts.Count; i++)
            {
                if (i > 0) breadcrumbBar.Controls.Add(CrumbLabel("›", null, false));
                string target = parts[i].Value;
                bool last = i == parts.Count - 1;
                var label = CrumbLabel(parts[i].Key, target, last);
                if (!last) label.Click += (s, e) => Navigate(target);
                breadcrumbBar.Controls.Add(label);
            }
            foreach (SidebarItem item in navItems)
                item.Active = string.Equals(item.Tag as string, path,
                    StringComparison.OrdinalIgnoreCase);
            foreach (SidebarItem item in navItems) item.Invalidate();
        }

        private Label CrumbLabel(string text, string target, bool bold)
        {
            return new Label
            {
                Text = text,
                Font = Theme.Font(12f, bold ? FontStyle.Bold : FontStyle.Regular),
                ForeColor = bold ? Theme.Ink : Theme.Grey,
                AutoSize = true,
                BackColor = Theme.Card,
                Cursor = target != null && !bold ? Cursors.Hand : Cursors.Default,
                Margin = new Padding(2, 4, 2, 0)
            };
        }

        private void LoadCurrentTab()
        {
            RebuildBreadcrumb();
            if (currentTab == null) return;
            if (currentTab.VirtualKind != null)
            {
                LoadVirtual(currentTab.VirtualKind);
                return;
            }
            string path = currentTab.Path;
            selectionLabel.Text = "লোড হচ্ছে…";
            Task.Run(() =>
            {
                var rows = new List<RowData>();
                try
                {
                    foreach (string dir in Directory.GetDirectories(path))
                    {
                        try
                        {
                            var info = new DirectoryInfo(dir);
                            if ((info.Attributes & FileAttributes.Hidden) != 0) continue;
                            if ((info.Attributes & FileAttributes.System) != 0) continue;
                            rows.Add(new RowData
                            {
                                Path = dir, Name = info.Name, Size = 0,
                                Modified = info.LastWriteTime, IsDir = true,
                                TypeLabel = "ফোল্ডার"
                            });
                        }
                        catch { }
                    }
                    foreach (string file in Directory.GetFiles(path))
                    {
                        try
                        {
                            var info = new FileInfo(file);
                            if ((info.Attributes & FileAttributes.Hidden) != 0) continue;
                            if ((info.Attributes & FileAttributes.System) != 0) continue;
                            rows.Add(new RowData
                            {
                                Path = file, Name = info.Name, Size = info.Length,
                                Modified = info.LastWriteTime, IsDir = false,
                                TypeLabel = TypeLabelOf(info.Extension)
                            });
                        }
                        catch { }
                    }
                }
                catch { }
                BeginInvoke(new Action(() =>
                {
                    if (currentTab == null || currentTab.Path != path) return;
                    currentRows = rows;
                    PopulateList();
                }));
            });
        }

        private void LoadVirtual(string kind)
        {
            var rows = new List<RowData>();
            if (kind == "big" || kind == "old")
            {
                List<IndexEntry> entries = kind == "big"
                    ? index.LargestFiles(200) : index.OldestFiles(180, 200);
                foreach (IndexEntry e in entries)
                    rows.Add(new RowData
                    {
                        Path = e.Path, Name = e.Name, Size = e.Size,
                        Modified = e.Modified, IsDir = false,
                        TypeLabel = TypeLabelOf(e.Extension)
                    });
                if (rows.Count == 0)
                    selectionLabel.Text = index.IsBuilding
                        ? "ইনডেক্স তৈরি হচ্ছে, একটু পর আবার খুলুন"
                        : "কিছু পাওয়া যায়নি";
            }
            else // disk
            {
                foreach (var pair in index.LargestFolders(60))
                {
                    rows.Add(new RowData
                    {
                        Path = pair.Key,
                        Name = pair.Key,
                        Size = pair.Value,
                        Modified = DateTime.MinValue,
                        IsDir = true,
                        TypeLabel = "ফোল্ডার"
                    });
                }
            }
            currentRows = rows;
            PopulateList();
        }

        private static string TypeLabelOf(string extension)
        {
            string ext = (extension ?? "").ToLowerInvariant();
            if (ext.Length == 0) return "ফাইল";
            return ext.TrimStart('.').ToUpperInvariant();
        }

        private void PopulateList()
        {
            IEnumerable<RowData> sorted = currentRows;
            Func<RowData, object> key;
            switch (sortColumn)
            {
                case 1: key = r => r.Size; break;
                case 2: key = r => r.Modified; break;
                case 3: key = r => r.TypeLabel; break;
                default: key = r => r.Name; break;
            }
            sorted = sortAsc
                ? sorted.OrderByDescending(r => r.IsDir).ThenBy(key)
                : sorted.OrderByDescending(r => r.IsDir).ThenByDescending(key);

            fileList.BeginUpdate();
            fileList.Items.Clear();
            foreach (RowData row in sorted)
            {
                string imageKey = ImageKeyFor(row);
                var item = new ListViewItem(row.Name, imageKey) { Tag = row };
                item.SubItems.Add(row.IsDir && currentTab.VirtualKind != "disk"
                    ? "—" : Format.Size(row.Size));
                item.SubItems.Add(row.Modified == DateTime.MinValue
                    ? "" : FriendlyDate(row.Modified));
                item.SubItems.Add(row.TypeLabel);
                fileList.Items.Add(item);
            }
            fileList.EndUpdate();
            OnSelectionChanged();
        }

        private string ImageKeyFor(RowData row)
        {
            string ext = row.IsDir ? "" : Path.GetExtension(row.Name).ToLowerInvariant();
            string key = row.IsDir ? "dir" : (ext.Length == 0 ? "file" : ext);
            if (!smallImages.Images.ContainsKey(key))
            {
                smallImages.Images.Add(key, Theme.TileBitmap(ext, row.IsDir, 36));
                largeImages.Images.Add(key, Theme.TileBitmap(ext, row.IsDir, 56));
            }
            return key;
        }

        private static string FriendlyDate(DateTime dt)
        {
            if (dt.Date == DateTime.Today) return "আজ";
            if (dt.Date == DateTime.Today.AddDays(-1)) return "গতকাল";
            return dt.ToString("yyyy-MM-dd");
        }

        private void ToggleView()
        {
            gridView = !gridView;
            fileList.View = gridView ? View.LargeIcon : View.Details;
            fileList.Invalidate();
        }

        // ================= লিস্ট ড্রয়িং =================
        private void DrawColumnHeader(object sender, DrawListViewColumnHeaderEventArgs e)
        {
            e.Graphics.Clear(Theme.Card);
            string arrow = sortColumn == e.ColumnIndex ? (sortAsc ? " ↑" : " ↓") : "";
            int x = e.ColumnIndex == 0 ? e.Bounds.X + 84 : e.Bounds.X + 4;
            TextRenderer.DrawText(e.Graphics, e.Header.Text + arrow,
                Theme.Font(10.5f, FontStyle.Bold),
                new Rectangle(x, e.Bounds.Y, e.Bounds.Width - (x - e.Bounds.X), e.Bounds.Height),
                Theme.Grey, TextFormatFlags.VerticalCenter | TextFormatFlags.Left);
            using (var pen = new Pen(Theme.Line, 1.5f))
                e.Graphics.DrawLine(pen, e.Bounds.X, e.Bounds.Bottom - 1,
                    e.Bounds.Right, e.Bounds.Bottom - 1);
        }

        private void DrawFileItem(object sender, DrawListViewItemEventArgs e)
        {
            var row = e.Item.Tag as RowData;
            if (row == null) return;
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            bool selected = e.Item.Selected;
            if (gridView)
            {
                if (selected)
                {
                    using (GraphicsPath p = Theme.Rounded(
                        new Rectangle(e.Bounds.X + 2, e.Bounds.Y + 2,
                            e.Bounds.Width - 4, e.Bounds.Height - 4), 14))
                    using (var brush = new SolidBrush(Theme.GreenTint))
                        e.Graphics.FillPath(brush, p);
                }
                string key = ImageKeyFor(row);
                Image img = largeImages.Images[key];
                e.Graphics.DrawImage(img, e.Bounds.X + (e.Bounds.Width - 56) / 2, e.Bounds.Y + 8);
                TextRenderer.DrawText(e.Graphics, row.Name, Theme.Font(10f),
                    new Rectangle(e.Bounds.X + 4, e.Bounds.Y + 70, e.Bounds.Width - 8, 44),
                    Theme.Ink,
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.WordBreak
                    | TextFormatFlags.EndEllipsis);
                return;
            }
            if (selected)
            {
                using (GraphicsPath p = Theme.Rounded(
                    new Rectangle(e.Bounds.X + 2, e.Bounds.Y + 2,
                        e.Bounds.Width - 4, e.Bounds.Height - 4), 12))
                using (var brush = new SolidBrush(Theme.GreenTint))
                    e.Graphics.FillPath(brush, p);
            }
            // চেকবক্স
            var checkRect = new Rectangle(e.Bounds.X + 12, e.Bounds.Y + (e.Bounds.Height - 22) / 2, 22, 22);
            using (GraphicsPath p = Theme.Rounded(checkRect, 6))
            {
                using (var brush = new SolidBrush(e.Item.Checked ? Theme.Green : Theme.Card))
                    e.Graphics.FillPath(brush, p);
                using (var pen = new Pen(e.Item.Checked ? Theme.Green : Theme.Line, 2f))
                    e.Graphics.DrawPath(pen, p);
            }
            if (e.Item.Checked)
                using (var pen = new Pen(Color.White, 3f))
                {
                    e.Graphics.DrawLine(pen, checkRect.X + 5, checkRect.Y + 11,
                        checkRect.X + 9, checkRect.Y + 16);
                    e.Graphics.DrawLine(pen, checkRect.X + 9, checkRect.Y + 16,
                        checkRect.X + 17, checkRect.Y + 6);
                }
            string imageKey = ImageKeyFor(row);
            e.Graphics.DrawImage(smallImages.Images[imageKey],
                e.Bounds.X + 46, e.Bounds.Y + (e.Bounds.Height - 36) / 2);
            TextRenderer.DrawText(e.Graphics, row.Name,
                Theme.Font(11.5f, selected ? FontStyle.Bold : FontStyle.Regular),
                new Rectangle(e.Bounds.X + 94, e.Bounds.Y, e.Bounds.Width - 100, e.Bounds.Height),
                Theme.Ink,
                TextFormatFlags.VerticalCenter | TextFormatFlags.Left
                | TextFormatFlags.EndEllipsis);
        }

        private void DrawFileSubItem(object sender, DrawListViewSubItemEventArgs e)
        {
            if (gridView || e.ColumnIndex == 0) return;
            if (e.Item.Selected)
            {
                using (var brush = new SolidBrush(Theme.GreenTint))
                    e.Graphics.FillRectangle(brush, e.Bounds);
            }
            TextRenderer.DrawText(e.Graphics, e.SubItem.Text, Theme.Font(11f),
                new Rectangle(e.Bounds.X + 4, e.Bounds.Y, e.Bounds.Width - 8, e.Bounds.Height),
                Theme.Grey,
                TextFormatFlags.VerticalCenter | TextFormatFlags.Left
                | TextFormatFlags.EndEllipsis);
        }

        // ================= সিলেকশন ও প্রিভিউ =================
        private List<RowData> CheckedOrSelected()
        {
            var rows = new List<RowData>();
            foreach (ListViewItem item in fileList.CheckedItems)
                if (item.Tag is RowData) rows.Add((RowData)item.Tag);
            if (rows.Count == 0)
                foreach (ListViewItem item in fileList.SelectedItems)
                    if (item.Tag is RowData) rows.Add((RowData)item.Tag);
            return rows;
        }

        private List<string> SelectedPaths()
        {
            return CheckedOrSelected().Select(r => r.Path).ToList();
        }

        private RowData FocusedRow()
        {
            if (fileList.SelectedItems.Count > 0)
                return fileList.SelectedItems[0].Tag as RowData;
            List<RowData> rows = CheckedOrSelected();
            return rows.Count > 0 ? rows[0] : null;
        }

        private void OnSelectionChanged()
        {
            List<RowData> rows = CheckedOrSelected();
            long total = rows.Where(r => !r.IsDir).Sum(r => r.Size);
            selectionLabel.Text = rows.Count == 0
                ? currentRows.Count + "টি আইটেম"
                : rows.Count + "টি নির্বাচিত" + (total > 0 ? " · " + Format.Size(total) : "");
            if (selectionLabel.Parent != null)
                selectionLabel.Location = new Point(
                    selectionLabel.Parent.Width - selectionLabel.Width - 24, 13);
            UpdatePreview(FocusedRow());
        }

        private void UpdatePreview(RowData row)
        {
            previewImage.Visible = false;
            previewText.Visible = false;
            previewTileLabel.Visible = true;
            if (previewImage.Image != null)
            {
                previewImage.Image.Dispose();
                previewImage.Image = null;
            }
            if (row == null)
            {
                previewTileLabel.Text = "ফাইল";
                previewTileLabel.BackColor = Theme.Green;
                previewName.Text = "কিছু নির্বাচন করুন";
                previewDetails.Text = "";
                previewDupHint.Text = "";
                return;
            }
            previewName.Text = row.Name;
            string location = Path.GetDirectoryName(row.Path) ?? "";
            previewDetails.Text =
                "সাইজ:  " + (row.IsDir && currentTab.VirtualKind != "disk"
                    ? "—" : Format.Size(row.Size)) + "\r\n" +
                "অবস্থান:  " + location + "\r\n" +
                "শেষ বদল:  " + (row.Modified == DateTime.MinValue ? "—"
                    : FriendlyDate(row.Modified) + ", " +
                      row.Modified.ToString("HH:mm")) + "\r\n" +
                "টাইপ:  " + row.TypeLabel;

            string ext = Path.GetExtension(row.Name).ToLowerInvariant();
            previewTileLabel.BackColor = Theme.TileColor(ext, row.IsDir);
            previewTileLabel.Text = row.IsDir ? "ফোল্ডার" : row.TypeLabel;

            if (!row.IsDir && IsImageExt(ext) && File.Exists(row.Path))
            {
                string path = row.Path;
                Task.Run(() =>
                {
                    try
                    {
                        using (var stream = new FileStream(path, FileMode.Open,
                            FileAccess.Read, FileShare.ReadWrite))
                        using (Image original = Image.FromStream(stream))
                        {
                            var thumb = new Bitmap(original, ThumbSize(original, 640, 380));
                            BeginInvoke(new Action(() =>
                            {
                                RowData now = FocusedRow();
                                if (now == null || now.Path != path) { thumb.Dispose(); return; }
                                previewImage.Image = thumb;
                                previewImage.Visible = true;
                                previewTileLabel.Visible = false;
                            }));
                        }
                    }
                    catch { }
                });
            }
            else if (!row.IsDir && IsTextExt(ext) && File.Exists(row.Path))
            {
                try
                {
                    string text;
                    using (var reader = new StreamReader(row.Path, true))
                    {
                        char[] buffer = new char[3000];
                        int read = reader.Read(buffer, 0, buffer.Length);
                        text = new string(buffer, 0, read);
                    }
                    previewText.Text = text;
                    previewText.Visible = true;
                    previewTileLabel.Visible = false;
                }
                catch { }
            }

            int dupCount = 0;
            if (!row.IsDir)
            {
                var entry = new IndexEntry
                {
                    Name = row.Name, Path = row.Path, Size = row.Size,
                    Modified = row.Modified, IsDir = false
                };
                dupCount = index.SameNameSizeCount(entry);
            }
            previewDupHint.Text = dupCount > 0
                ? "একই নাম+সাইজের আরও " + dupCount + "টি কপি আছে (ডুপ্লিকেট হতে পারে)"
                : "";
        }

        private static Size ThumbSize(Image img, int maxW, int maxH)
        {
            double scale = Math.Min((double)maxW / img.Width, (double)maxH / img.Height);
            if (scale >= 1) scale = 1;
            return new Size(Math.Max(1, (int)(img.Width * scale)),
                Math.Max(1, (int)(img.Height * scale)));
        }

        private static bool IsImageExt(string ext)
        {
            return ext == ".jpg" || ext == ".jpeg" || ext == ".png" || ext == ".gif"
                || ext == ".bmp" || ext == ".webp";
        }

        private static bool IsTextExt(string ext)
        {
            return ext == ".txt" || ext == ".md" || ext == ".log" || ext == ".csv"
                || ext == ".json" || ext == ".xml" || ext == ".ini";
        }

        // ================= ফাইল অপারেশন =================
        private void OpenSelected()
        {
            RowData row = FocusedRow();
            if (row == null) return;
            if (row.IsDir) { Navigate(row.Path); return; }
            try { Process.Start(row.Path); }
            catch (Exception ex)
            {
                MessageBox.Show(this, "ফাইলটা খোলা যায়নি:\n" + ex.Message,
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void ShowInFolder()
        {
            RowData row = FocusedRow();
            if (row == null) return;
            try { Process.Start("explorer.exe", "/select,\"" + row.Path + "\""); }
            catch { }
        }

        private void CopySelection(bool cut)
        {
            List<string> paths = SelectedPaths();
            if (paths.Count == 0) return;
            try
            {
                var data = new DataObject(DataFormats.FileDrop, paths.ToArray());
                byte[] effect = BitConverter.GetBytes(cut ? 2 : 5); // move / copy
                data.SetData("Preferred DropEffect", new MemoryStream(effect));
                Clipboard.SetDataObject(data, true);
                selectionLabel.Text = paths.Count + "টি " + (cut ? "কাট" : "কপি") + " হয়েছে";
            }
            catch (Exception ex)
            {
                MessageBox.Show(this, "কপি করা যায়নি:\n" + ex.Message,
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void PasteClipboard()
        {
            if (currentTab == null || currentTab.VirtualKind != null)
            {
                MessageBox.Show(this, "এই ভিউতে পেস্ট করা যাবে না — আগে একটা ফোল্ডারে যান।",
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            string[] paths;
            bool move;
            try
            {
                IDataObject data = Clipboard.GetDataObject();
                if (data == null || !data.GetDataPresent(DataFormats.FileDrop)) return;
                paths = data.GetData(DataFormats.FileDrop) as string[];
                move = false;
                object effectObj = data.GetData("Preferred DropEffect");
                var stream = effectObj as MemoryStream;
                if (stream != null && stream.Length >= 4)
                    move = BitConverter.ToInt32(stream.ToArray(), 0) == 2;
            }
            catch { return; }
            if (paths == null || paths.Length == 0) return;
            TransferFiles(paths.ToList(), currentTab.Path, move);
        }

        private void DropCopy(string[] paths)
        {
            if (currentTab == null || currentTab.VirtualKind != null) return;
            TransferFiles(paths.ToList(), currentTab.Path, false);
        }

        // কপি/মুভ — সংঘর্ষে জিজ্ঞেস করে (ডিফল্ট: বাদ দিন, নিরাপদ)
        private void TransferFiles(List<string> sources, string destDir, bool move)
        {
            var collisions = sources
                .Where(p => File.Exists(Path.Combine(destDir, Path.GetFileName(p)))
                         || Directory.Exists(Path.Combine(destDir, Path.GetFileName(p))))
                .ToList();
            int collisionChoice = 0; // 0 skip, 1 replace, 2 rename
            if (collisions.Count > 0)
            {
                collisionChoice = AskCollision(collisions);
                if (collisionChoice < 0) return;
            }

            selectionLabel.Text = (move ? "সরানো হচ্ছে…" : "কপি হচ্ছে…");
            Cursor = Cursors.WaitCursor;
            Task.Run(() =>
            {
                var moves = new List<Ops.MovePlan>();
                var errors = new List<string>();
                foreach (string source in sources)
                {
                    try
                    {
                        string dest = Path.Combine(destDir, Path.GetFileName(source));
                        if (string.Equals(source, dest, StringComparison.OrdinalIgnoreCase))
                            continue;
                        if (File.Exists(dest) || Directory.Exists(dest))
                        {
                            if (collisionChoice == 0) continue;
                            if (collisionChoice == 2) dest = Ops.UniquePath(dest);
                            else // replace: পুরনোটা Recycle Bin-এ, স্থায়ী ডিলিট নয়
                            {
                                if (File.Exists(dest))
                                    FileSystem.DeleteFile(dest, UIOption.OnlyErrorDialogs,
                                        RecycleOption.SendToRecycleBin);
                                else
                                    FileSystem.DeleteDirectory(dest, UIOption.OnlyErrorDialogs,
                                        RecycleOption.SendToRecycleBin);
                            }
                        }
                        if (Directory.Exists(source))
                        {
                            if (move) Directory.Move(source, dest);
                            else CopyDirectory(source, dest);
                        }
                        else if (File.Exists(source))
                        {
                            if (move) File.Move(source, dest);
                            else File.Copy(source, dest);
                        }
                        if (move) moves.Add(new Ops.MovePlan { From = source, To = dest });
                    }
                    catch (Exception ex)
                    {
                        errors.Add(Path.GetFileName(source) + ": " + ex.Message);
                    }
                }
                BeginInvoke(new Action(() =>
                {
                    Cursor = Cursors.Default;
                    if (moves.Count > 0) undoStack.Push(moves);
                    LoadCurrentTab();
                    if (errors.Count > 0)
                        MessageBox.Show(this,
                            "কিছু ফাইলে সমস্যা হয়েছে:\n" + string.Join("\n", errors.Take(8)),
                            "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }));
            });
        }

        private static void CopyDirectory(string source, string dest)
        {
            Directory.CreateDirectory(dest);
            foreach (string file in Directory.GetFiles(source))
                File.Copy(file, Path.Combine(dest, Path.GetFileName(file)));
            foreach (string dir in Directory.GetDirectories(source))
                CopyDirectory(dir, Path.Combine(dest, Path.GetFileName(dir)));
        }

        private int AskCollision(List<string> collisions)
        {
            using (var form = new Form
            {
                Text = "একই নামের ফাইল আছে",
                Width = 520, Height = 300,
                FormBorderStyle = FormBorderStyle.FixedDialog,
                MaximizeBox = false, MinimizeBox = false,
                StartPosition = FormStartPosition.CenterParent,
                BackColor = Theme.Cream, Font = Theme.Font(11f)
            })
            {
                var label = new Label
                {
                    Text = collisions.Count + "টি ফাইলের নাম গন্তব্যে আগে থেকেই আছে:\n" +
                        string.Join("\n", collisions.Take(5).Select(Path.GetFileName)) +
                        (collisions.Count > 5 ? "\n…আরও " + (collisions.Count - 5) + "টি" : "") +
                        "\n\nকী করবেন? (বদলে দিলে পুরনোটা Recycle Bin-এ যাবে)",
                    Location = new Point(20, 16), Size = new Size(470, 150),
                    BackColor = Theme.Cream
                };
                form.Controls.Add(label);
                int result = -1;
                var options = new[]
                {
                    new KeyValuePair<string, int>("বাদ দিন (নিরাপদ)", 0),
                    new KeyValuePair<string, int>("নতুন নামে রাখুন", 2),
                    new KeyValuePair<string, int>("বদলে দিন", 1)
                };
                int x = 20;
                foreach (var option in options)
                {
                    var btn = new PillButton
                    {
                        FillColor = option.Value == 0 ? Theme.Green : Theme.Beige,
                        TextColor = option.Value == 0 ? Color.White : Theme.Ink,
                        Location = new Point(x, 196), Height = 44
                    };
                    btn.SetText(option.Key, option.Value == 0);
                    int value = option.Value;
                    btn.Click += (s, e) => { result = value; form.Close(); };
                    form.Controls.Add(btn);
                    x += btn.Width + 12;
                }
                form.ShowDialog(this);
                return result;
            }
        }

        private void DeleteSelection()
        {
            List<RowData> rows = CheckedOrSelected();
            if (rows.Count == 0) return;
            long total = rows.Where(r => !r.IsDir).Sum(r => r.Size);
            string preview = string.Join("\n", rows.Take(10).Select(r => r.Path));
            if (rows.Count > 10) preview += "\n…আরও " + (rows.Count - 10) + "টি";
            DialogResult answer = MessageBox.Show(this,
                rows.Count + "টি আইটেম" +
                (total > 0 ? " (" + Format.Size(total) + ")" : "") +
                " Recycle Bin-এ পাঠানো হবে।\nস্থায়ী ডিলিট নয় — Recycle Bin থেকে ফেরত আনা যাবে।\n\n" +
                preview + "\n\nনিশ্চিত?",
                "Recycle Bin-এ পাঠান", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
            if (answer != DialogResult.Yes) return;

            var errors = new List<string>();
            foreach (RowData row in rows)
            {
                try
                {
                    if (row.IsDir)
                        FileSystem.DeleteDirectory(row.Path, UIOption.OnlyErrorDialogs,
                            RecycleOption.SendToRecycleBin);
                    else
                        FileSystem.DeleteFile(row.Path, UIOption.OnlyErrorDialogs,
                            RecycleOption.SendToRecycleBin);
                }
                catch (Exception ex) { errors.Add(row.Name + ": " + ex.Message); }
            }
            LoadCurrentTab();
            if (errors.Count > 0)
                MessageBox.Show(this, "কিছু আইটেম পাঠানো যায়নি:\n" +
                    string.Join("\n", errors.Take(8)),
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }

        private void RenameSelection()
        {
            RowData row = FocusedRow();
            if (row == null) return;
            string newName = AskText("রিনেম করুন", "নতুন নাম:", row.Name);
            if (string.IsNullOrWhiteSpace(newName) || newName == row.Name) return;
            if (newName.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
            {
                MessageBox.Show(this, "নামে অবৈধ অক্ষর আছে।", "ফাইল ম্যানেজার",
                    MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            string dest = Path.Combine(Path.GetDirectoryName(row.Path), newName);
            if (File.Exists(dest) || Directory.Exists(dest))
            {
                MessageBox.Show(this, "এই নামে আগে থেকেই কিছু আছে।", "ফাইল ম্যানেজার",
                    MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            try
            {
                if (row.IsDir) Directory.Move(row.Path, dest);
                else File.Move(row.Path, dest);
                undoStack.Push(new List<Ops.MovePlan>
                    { new Ops.MovePlan { From = row.Path, To = dest } });
                LoadCurrentTab();
            }
            catch (Exception ex)
            {
                MessageBox.Show(this, "রিনেম করা যায়নি:\n" + ex.Message,
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void NewFolder()
        {
            if (currentTab == null || currentTab.VirtualKind != null)
            {
                MessageBox.Show(this, "আগে একটা ফোল্ডারে যান।", "ফাইল ম্যানেজার",
                    MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            string name = AskText("নতুন ফোল্ডার", "ফোল্ডারের নাম:", "নতুন ফোল্ডার");
            if (string.IsNullOrWhiteSpace(name)) return;
            try
            {
                string dest = Ops.UniquePath(Path.Combine(currentTab.Path, name));
                Directory.CreateDirectory(dest);
                LoadCurrentTab();
            }
            catch (Exception ex)
            {
                MessageBox.Show(this, "ফোল্ডার বানানো যায়নি:\n" + ex.Message,
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private string AskText(string title, string labelText, string initial)
        {
            using (var form = new Form
            {
                Text = title, Width = 460, Height = 210,
                FormBorderStyle = FormBorderStyle.FixedDialog,
                MaximizeBox = false, MinimizeBox = false,
                StartPosition = FormStartPosition.CenterParent,
                BackColor = Theme.Cream, Font = Theme.Font(11f)
            })
            {
                var label = new Label
                {
                    Text = labelText, Location = new Point(20, 18),
                    AutoSize = true, BackColor = Theme.Cream
                };
                var box = new TextBox
                {
                    Text = initial, Location = new Point(20, 52),
                    Width = 400, Font = Theme.Font(12f)
                };
                string result = null;
                var ok = new PillButton
                {
                    FillColor = Theme.Green, TextColor = Color.White,
                    Location = new Point(20, 104), Height = 44
                };
                ok.SetText("ঠিক আছে", true);
                ok.Click += (s, e) => { result = box.Text.Trim(); form.Close(); };
                var cancel = new PillButton
                {
                    FillColor = Theme.Beige, TextColor = Theme.Ink,
                    Location = new Point(160, 104), Height = 44
                };
                cancel.SetText("বাতিল");
                cancel.Click += (s, e) => form.Close();
                box.KeyDown += (s, e) =>
                {
                    if (e.KeyCode == Keys.Enter) { result = box.Text.Trim(); form.Close(); }
                };
                form.Controls.Add(label);
                form.Controls.Add(box);
                form.Controls.Add(ok);
                form.Controls.Add(cancel);
                form.Shown += (s, e) => { box.Focus(); box.SelectAll(); };
                form.ShowDialog(this);
                return result;
            }
        }

        private void ZipSelection()
        {
            List<string> paths = SelectedPaths();
            if (paths.Count == 0) return;
            string destDir = currentTab != null && currentTab.Path != null
                ? currentTab.Path : Path.GetDirectoryName(paths[0]);
            string baseName = paths.Count == 1
                ? Path.GetFileNameWithoutExtension(paths[0]) : "archive";
            string zipPath = Ops.UniquePath(Path.Combine(destDir, baseName + ".zip"));
            selectionLabel.Text = "ZIP হচ্ছে…";
            Cursor = Cursors.WaitCursor;
            Task.Run(() =>
            {
                string error = null;
                try { Ops.CreateZip(paths, zipPath); }
                catch (Exception ex) { error = ex.Message; }
                BeginInvoke(new Action(() =>
                {
                    Cursor = Cursors.Default;
                    LoadCurrentTab();
                    if (error != null)
                        MessageBox.Show(this, "ZIP করা যায়নি:\n" + error,
                            "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    else
                        selectionLabel.Text = "ZIP তৈরি: " + Path.GetFileName(zipPath);
                }));
            });
        }

        private void UnzipSelection()
        {
            RowData row = FocusedRow();
            if (row == null || row.IsDir ||
                !row.Name.EndsWith(".zip", StringComparison.OrdinalIgnoreCase))
            {
                MessageBox.Show(this, "আগে একটা .zip ফাইল নির্বাচন করুন।",
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            selectionLabel.Text = "আনজিপ হচ্ছে…";
            Cursor = Cursors.WaitCursor;
            string zipPath = row.Path;
            Task.Run(() =>
            {
                string error = null;
                try { Ops.ExtractHere(zipPath); }
                catch (Exception ex) { error = ex.Message; }
                BeginInvoke(new Action(() =>
                {
                    Cursor = Cursors.Default;
                    LoadCurrentTab();
                    if (error != null)
                        MessageBox.Show(this, "আনজিপ করা যায়নি:\n" + error,
                            "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }));
            });
        }

        private void UndoLast()
        {
            if (undoStack.Count == 0)
            {
                selectionLabel.Text = "ফেরত আনার মতো কিছু নেই";
                return;
            }
            List<Ops.MovePlan> moves = undoStack.Pop();
            int undone = Ops.UndoMoves(moves);
            selectionLabel.Text = undone + "টি ফাইল আগের জায়গায় ফেরত গেছে";
            LoadCurrentTab();
        }

        private void OrganizeCurrentFolder()
        {
            if (currentTab == null || currentTab.VirtualKind != null)
            {
                MessageBox.Show(this, "আগে যে ফোল্ডারটা সাজাতে চান সেখানে যান।",
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            List<Ops.MovePlan> plans = Ops.OrganizePlan(currentTab.Path);
            if (plans.Count == 0)
            {
                MessageBox.Show(this, "এই ফোল্ডারে সাজানোর মতো ফাইল নেই।",
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            // প্রিভিউ + কনফার্মেশন ছাড়া কিছু সরবে না
            using (var form = new Form
            {
                Text = "অর্গানাইজ — প্রিভিউ",
                Width = 640, Height = 520,
                FormBorderStyle = FormBorderStyle.FixedDialog,
                MaximizeBox = false, MinimizeBox = false,
                StartPosition = FormStartPosition.CenterParent,
                BackColor = Theme.Cream, Font = Theme.Font(11f)
            })
            {
                var label = new Label
                {
                    Text = plans.Count + "টি ফাইল টাইপ অনুযায়ী সাবফোল্ডারে যাবে। " +
                           "কিছু ডিলিট হবে না, Ctrl+Z দিয়ে ফেরতও আনা যাবে।",
                    Location = new Point(20, 16), Size = new Size(590, 52),
                    BackColor = Theme.Cream
                };
                var list = new ListBox
                {
                    Location = new Point(20, 76), Size = new Size(590, 340),
                    Font = Theme.Font(11f), BorderStyle = BorderStyle.None
                };
                foreach (Ops.MovePlan plan in plans)
                    list.Items.Add(Path.GetFileName(plan.From) + "   →   " +
                        Path.GetFileName(Path.GetDirectoryName(plan.To)) + "\\");
                bool confirmed = false;
                var ok = new PillButton
                {
                    FillColor = Theme.Green, TextColor = Color.White,
                    Location = new Point(20, 432), Height = 46
                };
                ok.SetText("হ্যাঁ, সাজান", true);
                ok.Click += (s, e) => { confirmed = true; form.Close(); };
                var cancel = new PillButton
                {
                    FillColor = Theme.Beige, TextColor = Theme.Ink,
                    Location = new Point(190, 432), Height = 46
                };
                cancel.SetText("বাতিল");
                cancel.Click += (s, e) => form.Close();
                form.Controls.Add(label);
                form.Controls.Add(list);
                form.Controls.Add(ok);
                form.Controls.Add(cancel);
                form.ShowDialog(this);
                if (!confirmed) return;
            }
            var errors = new List<string>();
            List<Ops.MovePlan> done = Ops.ExecuteMoves(plans, errors);
            if (done.Count > 0) undoStack.Push(done);
            LoadCurrentTab();
            selectionLabel.Text = done.Count + "টি ফাইল সাজানো হয়েছে (Ctrl+Z = ফেরত)";
            if (errors.Count > 0)
                MessageBox.Show(this, "কিছু ফাইল সরানো যায়নি:\n" +
                    string.Join("\n", errors.Take(8)),
                    "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }

        private void OpenReportWindow()
        {
            var report = new MainForm();
            report.Show(this);
        }

        // ================= পছন্দের ফোল্ডার =================
        private static string FavoritesPath
        {
            get
            {
                string dir = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                    "FileReport");
                Directory.CreateDirectory(dir);
                return Path.Combine(dir, "favorites.txt");
            }
        }

        private void ShowFavorites(Control anchor)
        {
            var favorites = new List<string>();
            try
            {
                if (File.Exists(FavoritesPath))
                    favorites = File.ReadAllLines(FavoritesPath)
                        .Where(l => Directory.Exists(l)).ToList();
            }
            catch { }
            var menu = new ContextMenuStrip { Font = Theme.Font(11f) };
            foreach (string fav in favorites)
            {
                string target = fav;
                menu.Items.Add(new DirectoryInfo(fav).Name + "  (" + fav + ")",
                    null, (s, e) => Navigate(target));
            }
            if (favorites.Count > 0) menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("বর্তমান ফোল্ডার যোগ করুন", null, (s, e) =>
            {
                if (currentTab == null || currentTab.Path == null) return;
                if (!favorites.Contains(currentTab.Path))
                {
                    favorites.Add(currentTab.Path);
                    try { File.WriteAllLines(FavoritesPath, favorites); } catch { }
                    selectionLabel.Text = "পছন্দের ফোল্ডারে যোগ হয়েছে";
                }
            });
            menu.Show(anchor, new Point(anchor.Width, 0));
        }

        // ================= ইনডেক্স ও সার্চ =================
        private void StartIndex()
        {
            indexStarted = DateTime.Now;
            indexFromCache = index.LoadCache();
            if (indexFromCache)
                indexStatusLabel.Text = "ইনডেক্স তৈরি — " + index.Count +
                    "টি ফাইল · সার্চ সাথে সাথে (হালনাগাদ হচ্ছে…)";
            index.BuildAsync(
                count => { indexProgressCount = count; },
                () =>
                {
                    try
                    {
                        BeginInvoke(new Action(() =>
                        {
                            UpdateIndexStatus();
                            UpdateSmartBadges();
                            if (currentTab != null && currentTab.VirtualKind != null)
                                LoadCurrentTab();
                        }));
                    }
                    catch { }
                });
            UpdateSmartBadges();
        }

        private void UpdateSmartBadges()
        {
            Task.Run(() =>
            {
                try
                {
                    int dup = index.DuplicateGroupCount();
                    int old = index.OldFileCount(180);
                    var big = index.LargestFiles(1);
                    BeginInvoke(new Action(() =>
                    {
                        dupItem.Badge = dup > 0 ? dup + " গ্রুপ" : null;
                        oldItem.Badge = old > 0 ? old + "টি" : null;
                        bigItem.Badge = big.Count > 0 ? Format.Size(big[0].Size) : null;
                        dupItem.Invalidate(); oldItem.Invalidate(); bigItem.Invalidate();
                    }));
                }
                catch { }
            });
        }

        private void UpdateIndexStatus()
        {
            if (index.IsBuilding)
            {
                int seconds = (int)(DateTime.Now - indexStarted).TotalSeconds;
                indexStatusLabel.Text = (indexFromCache
                    ? "সার্চ চালু আছে · ইনডেক্স হালনাগাদ হচ্ছে… "
                    : "ইনডেক্স তৈরি হচ্ছে… ") +
                    indexProgressCount + "টি ফাইল পাওয়া গেছে · " + seconds + " সেকেন্ড";
                indexStatusLabel.ForeColor = Theme.GreenDark;
                indexProgress.Visible = true;
            }
            else
            {
                indexProgress.Visible = false;
                indexStatusLabel.Text = "ইনডেক্স তৈরি — " + index.Count +
                    "টি ফাইল · সার্চ সাথে সাথে" +
                    (index.IsStale ? " (কিছু বদল ধরা পড়েনি, আবার স্ক্যান হবে)" : "");
                if (index.IsStale && !index.IsBuilding &&
                    (DateTime.Now - lastStaleRebuild).TotalMinutes > 10)
                {
                    lastStaleRebuild = DateTime.Now;
                    indexStarted = DateTime.Now;
                    index.BuildAsync(c => { indexProgressCount = c; },
                        () => { try { BeginInvoke(new Action(UpdateSmartBadges)); } catch { } });
                }
            }
        }

        private void RunSearch()
        {
            string query = searchBox.Text.Trim();
            lastQuery = query;
            if (query.Length == 0) { HideSearchDropdown(); return; }
            SearchFilter filter = activeFilter;
            Task.Run(() =>
            {
                FileIndex.SearchOutcome outcome = index.Search(query, filter, 50);
                BeginInvoke(new Action(() =>
                {
                    if (lastQuery != query) return;
                    lastSearchResults = outcome.Results;
                    searchBadge.Text = outcome.ElapsedMs + " ms";
                    var header = searchDropdown.Controls[0].Controls
                        .OfType<Label>().FirstOrDefault();
                    if (header != null)
                        header.Text = "সাথে সাথে রেজাল্ট — পুরো পিসিতে " +
                            outcome.TotalMatches + "টি মিলেছে" +
                            (index.IsBuilding ? " (ইনডেক্স তৈরি হচ্ছে…)" : "");
                    searchResults.BeginUpdate();
                    searchResults.Items.Clear();
                    foreach (IndexEntry entry in outcome.Results)
                        searchResults.Items.Add(entry);
                    searchResults.EndUpdate();
                    if (searchResults.Items.Count > 0)
                        searchResults.SelectedIndex = 0;
                    ShowSearchDropdown();
                }));
            });
        }

        private void ShowSearchDropdown()
        {
            Point pillPos = topCard.PointToScreen(searchPill.Location);
            Point local = PointToClient(pillPos);
            searchDropdown.Location = new Point(local.X, local.Y + searchPill.Height + 10);
            searchDropdown.Width = Math.Max(620, searchPill.Width);
            searchDropdown.Visible = true;
            searchDropdown.BringToFront();
        }

        private void HideSearchDropdown()
        {
            searchDropdown.Visible = false;
        }

        private void DrawSearchResult(object sender, DrawItemEventArgs e)
        {
            if (e.Index < 0 || e.Index >= searchResults.Items.Count) return;
            var entry = searchResults.Items[e.Index] as IndexEntry;
            if (entry == null) return;
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            bool selected = (e.State & DrawItemState.Selected) != 0;
            e.Graphics.Clear(Theme.Card);
            if (selected)
            {
                using (GraphicsPath p = Theme.Rounded(
                    new Rectangle(e.Bounds.X + 4, e.Bounds.Y + 3,
                        e.Bounds.Width - 8, e.Bounds.Height - 6), 16))
                using (var brush = new SolidBrush(Theme.GreenTint))
                    e.Graphics.FillPath(brush, p);
            }
            using (Bitmap tile = Theme.TileBitmap(entry.Extension, entry.IsDir, 44))
                e.Graphics.DrawImage(tile, e.Bounds.X + 16, e.Bounds.Y + 11);

            // মিলে যাওয়া অংশ সবুজ বোল্ড
            string query = lastQuery.Split(' ')[0];
            int matchAt = entry.Name.IndexOf(query, StringComparison.OrdinalIgnoreCase);
            int textX = e.Bounds.X + 76;
            int textY = e.Bounds.Y + 8;
            if (matchAt >= 0 && query.Length > 0)
            {
                string before = entry.Name.Substring(0, matchAt);
                string match = entry.Name.Substring(matchAt, query.Length);
                string after = entry.Name.Substring(matchAt + query.Length);
                using (Font normal = Theme.Font(12.5f))
                using (Font bold = Theme.Font(12.5f, FontStyle.Bold))
                {
                    int x = textX;
                    if (before.Length > 0)
                    {
                        TextRenderer.DrawText(e.Graphics, before, normal,
                            new Point(x, textY), Theme.Ink);
                        x += TextRenderer.MeasureText(before, normal).Width - 4;
                    }
                    TextRenderer.DrawText(e.Graphics, match, bold,
                        new Point(x, textY), Theme.GreenDark);
                    x += TextRenderer.MeasureText(match, bold).Width - 4;
                    if (after.Length > 0)
                        TextRenderer.DrawText(e.Graphics, after, normal,
                            new Point(x, textY), Theme.Ink);
                }
            }
            else
            {
                TextRenderer.DrawText(e.Graphics, entry.Name, Theme.Font(12.5f),
                    new Point(textX, textY), Theme.Ink);
            }
            string meta = (Path.GetDirectoryName(entry.Path) ?? "") +
                (entry.IsDir ? " · ফোল্ডার"
                    : " · " + Format.Size(entry.Size) + " · " + FriendlyDate(entry.Modified));
            TextRenderer.DrawText(e.Graphics, meta, Theme.Font(10f),
                new Rectangle(textX, e.Bounds.Y + 38, e.Bounds.Width - 100, 24),
                Theme.Grey, TextFormatFlags.Left | TextFormatFlags.EndEllipsis);
            if (selected)
            {
                string hint = "Enter — খুলুন";
                using (Font font = Theme.Font(10f, FontStyle.Bold))
                {
                    int w = TextRenderer.MeasureText(hint, font).Width + 28;
                    var rect = new Rectangle(e.Bounds.Right - w - 16,
                        e.Bounds.Y + 14, w, 36);
                    using (GraphicsPath p = Theme.Rounded(rect, 18))
                    using (var brush = new SolidBrush(Theme.Green))
                        e.Graphics.FillPath(brush, p);
                    TextRenderer.DrawText(e.Graphics, hint, font, rect, Color.White,
                        TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
                }
            }
        }

        private void OpenSearchResult()
        {
            var entry = searchResults.SelectedItem as IndexEntry;
            if (entry == null && lastSearchResults.Count > 0)
                entry = lastSearchResults[0];
            if (entry == null) return;
            HideSearchDropdown();
            if (entry.IsDir) Navigate(entry.Path);
            else
            {
                try { Process.Start(entry.Path); }
                catch (Exception ex)
                {
                    MessageBox.Show(this, "ফাইলটা খোলা যায়নি:\n" + ex.Message,
                        "ফাইল ম্যানেজার", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
            }
        }

        private void SearchBoxKeyDown(object sender, KeyEventArgs e)
        {
            if (e.KeyCode == Keys.Enter)
            {
                OpenSearchResult();
                e.Handled = true;
            }
            else if (e.KeyCode == Keys.Escape)
            {
                HideSearchDropdown();
                searchBox.Clear();
                fileList.Focus();
                e.Handled = true;
            }
            else if (e.KeyCode == Keys.Down && searchResults.Items.Count > 0)
            {
                searchResults.SelectedIndex = Math.Min(
                    searchResults.Items.Count - 1, searchResults.SelectedIndex + 1);
                e.Handled = true;
            }
            else if (e.KeyCode == Keys.Up && searchResults.Items.Count > 0)
            {
                searchResults.SelectedIndex = Math.Max(
                    0, searchResults.SelectedIndex - 1);
                e.Handled = true;
            }
        }

        // ================= কীবোর্ড =================
        private void FileListKeyDown(object sender, KeyEventArgs e)
        {
            if (e.KeyCode == Keys.Enter) { OpenSelected(); e.Handled = true; }
            else if (e.KeyCode == Keys.Delete) { DeleteSelection(); e.Handled = true; }
            else if (e.KeyCode == Keys.F2) { RenameSelection(); e.Handled = true; }
            else if (e.KeyCode == Keys.Back) { GoUp(); e.Handled = true; }
            else if (e.Control && e.KeyCode == Keys.C) { CopySelection(false); e.Handled = true; }
            else if (e.Control && e.KeyCode == Keys.X) { CopySelection(true); e.Handled = true; }
            else if (e.Control && e.KeyCode == Keys.V) { PasteClipboard(); e.Handled = true; }
            else if (e.Control && e.KeyCode == Keys.Z) { UndoLast(); e.Handled = true; }
            else if (e.Control && e.KeyCode == Keys.A)
            {
                foreach (ListViewItem item in fileList.Items) item.Selected = true;
                e.Handled = true;
            }
        }

        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (keyData == (Keys.Control | Keys.K))
            {
                searchBox.Focus();
                searchBox.SelectAll();
                return true;
            }
            if (keyData == (Keys.Control | Keys.T))
            {
                NewTab(HomePath(), null);
                return true;
            }
            if (keyData == (Keys.Control | Keys.W) && tabs.Count > 1)
            {
                tabs.Remove(currentTab);
                currentTab = tabs[tabs.Count - 1];
                RebuildTabs();
                LoadCurrentTab();
                return true;
            }
            if (keyData == Keys.Escape && searchDropdown.Visible)
            {
                HideSearchDropdown();
                return true;
            }
            return base.ProcessCmdKey(ref msg, keyData);
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            if (searchDropdown.Visible &&
                !searchDropdown.Bounds.Contains(e.Location))
                HideSearchDropdown();
        }
    }
}
