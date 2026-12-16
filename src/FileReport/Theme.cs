using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Windows.Forms;

namespace FileReport
{
    // কলম "সাদা খাতা" ডিজাইন সিস্টেম — উষ্ণ ক্রিম, গভীর সবুজ, লাল ডট, গোল সাদা কার্ড
    internal static class Theme
    {
        public static readonly Color Cream = Color.FromArgb(245, 239, 227);
        public static readonly Color Card = Color.White;
        public static readonly Color Green = Color.FromArgb(0, 107, 79);
        public static readonly Color GreenDark = Color.FromArgb(0, 84, 61);
        public static readonly Color GreenTint = Color.FromArgb(224, 240, 233);
        public static readonly Color Red = Color.FromArgb(230, 57, 70);
        public static readonly Color RedTint = Color.FromArgb(253, 232, 233);
        public static readonly Color Ink = Color.FromArgb(30, 42, 38);
        public static readonly Color Grey = Color.FromArgb(122, 128, 120);
        public static readonly Color Beige = Color.FromArgb(239, 231, 216);
        public static readonly Color Line = Color.FromArgb(232, 224, 208);
        public static readonly Color Amber = Color.FromArgb(245, 166, 35);
        public static readonly Color Blue = Color.FromArgb(59, 111, 212);
        public static readonly Color Purple = Color.FromArgb(124, 77, 196);
        public static readonly Color Pink = Color.FromArgb(214, 51, 132);

        private static string fontName;

        public static Font Font(float size, FontStyle style = FontStyle.Regular)
        {
            if (fontName == null)
            {
                string[] preferred = { "Hind Siliguri", "Nirmala UI", "Segoe UI" };
                using (var installed = new System.Drawing.Text.InstalledFontCollection())
                {
                    var names = new HashSet<string>(
                        installed.Families.Select(f => f.Name), StringComparer.OrdinalIgnoreCase);
                    fontName = preferred.FirstOrDefault(n => names.Contains(n)) ?? "Segoe UI";
                }
            }
            return new Font(fontName, size, style);
        }

        public static GraphicsPath Rounded(Rectangle r, int radius)
        {
            var path = new GraphicsPath();
            int d = radius * 2;
            path.AddArc(r.X, r.Y, d, d, 180, 90);
            path.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            path.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }

        public static Color TileColor(string extension, bool isDir)
        {
            if (isDir) return Amber;
            switch ((extension ?? "").ToLowerInvariant())
            {
                case ".pdf": return Red;
                case ".doc": case ".docx": case ".txt": case ".rtf": return Blue;
                case ".xls": case ".xlsx": case ".csv": return Green;
                case ".jpg": case ".jpeg": case ".png": case ".gif": case ".bmp":
                case ".webp": case ".svg": return Pink;
                case ".mp4": case ".mkv": case ".avi": case ".mov": case ".webm": return Purple;
                case ".mp3": case ".wav": case ".flac": case ".ogg": return Color.FromArgb(0, 150, 136);
                case ".zip": case ".rar": case ".7z": return Amber;
                case ".exe": case ".msi": return Color.FromArgb(84, 98, 111);
                default: return Color.FromArgb(140, 148, 140);
            }
        }

        // ফাইল টাইপ টাইল (রঙিন গোল বর্গ + অক্ষর) / ফোল্ডার আইকন বিটম্যাপ
        public static Bitmap TileBitmap(string extension, bool isDir, int size)
        {
            var bmp = new Bitmap(size, size);
            using (Graphics g = Graphics.FromImage(bmp))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                if (isDir)
                {
                    using (var brush = new SolidBrush(Amber))
                    {
                        g.FillRectangle(brush, 2, size * 0.14f, size * 0.46f, size * 0.26f);
                        using (GraphicsPath p = Rounded(
                            new Rectangle(2, (int)(size * 0.26f), size - 4, (int)(size * 0.62f)), 6))
                            g.FillPath(brush, p);
                    }
                }
                else
                {
                    using (GraphicsPath p = Rounded(new Rectangle(1, 1, size - 2, size - 2), 8))
                    using (var brush = new SolidBrush(TileColor(extension, false)))
                        g.FillPath(brush, p);
                    string letter = string.IsNullOrEmpty(extension)
                        ? "?" : extension.TrimStart('.').Substring(0, 1).ToUpperInvariant();
                    using (Font font = Font(size * 0.42f, FontStyle.Bold))
                    using (var brush = new SolidBrush(Color.White))
                    {
                        SizeF ts = g.MeasureString(letter, font);
                        g.DrawString(letter, font, brush,
                            (size - ts.Width) / 2, (size - ts.Height) / 2);
                    }
                }
            }
            return bmp;
        }
    }

    // গোল সাদা কার্ড প্যানেল
    internal sealed class CardPanel : Panel
    {
        public int Radius = 22;
        public CardPanel()
        {
            BackColor = Theme.Cream;
            DoubleBuffered = true;
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            var rect = new Rectangle(1, 1, Width - 3, Height - 3);
            using (GraphicsPath p = Theme.Rounded(rect, Radius))
            {
                using (var brush = new SolidBrush(Theme.Card)) e.Graphics.FillPath(brush, p);
                using (var pen = new Pen(Theme.Line, 1.5f)) e.Graphics.DrawPath(pen, p);
            }
        }
    }

    // পিল বাটন
    internal sealed class PillButton : Button
    {
        public Color FillColor = Theme.Beige;
        public Color TextColor = Theme.Ink;
        public PillButton()
        {
            FlatStyle = FlatStyle.Flat;
            FlatAppearance.BorderSize = 0;
            BackColor = Theme.Card;
            Cursor = Cursors.Hand;
            Font = Theme.Font(10.5f);
            AutoSize = false;
            Height = 38;
        }
        public void SetText(string text, bool bold = false)
        {
            Text = text;
            Font = Theme.Font(10.5f, bold ? FontStyle.Bold : FontStyle.Regular);
            using (Graphics g = CreateGraphics())
                Width = (int)g.MeasureString(text, Font).Width + 36;
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            e.Graphics.Clear(Parent != null ? Parent.BackColor : Theme.Card);
            var rect = new Rectangle(1, 1, Width - 3, Height - 3);
            Color fill = Enabled ? FillColor : Theme.Beige;
            using (GraphicsPath p = Theme.Rounded(rect, Height / 2))
            using (var brush = new SolidBrush(fill))
                e.Graphics.FillPath(brush, p);
            TextRenderer.DrawText(e.Graphics, Text, Font, rect,
                Enabled ? TextColor : Theme.Grey,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
        }
    }

    // সাইডবারের একটা সারি (রঙিন ডট + লেবেল + ব্যাজ)
    internal sealed class SidebarItem : Panel
    {
        public string Label;
        public string Badge;
        public Color DotColor = Theme.Green;
        public Color BadgeFill = Theme.Beige;
        public Color BadgeText = Theme.Ink;
        public bool Active;
        public event EventHandler Clicked;

        public SidebarItem(string label, Color dot, string badge = null)
        {
            Label = label;
            DotColor = dot;
            Badge = badge;
            Height = 42;
            BackColor = Theme.Card;
            Cursor = Cursors.Hand;
            DoubleBuffered = true;
            Click += (s, e) => { if (Clicked != null) Clicked(this, e); };
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            e.Graphics.Clear(Theme.Card);
            if (Active)
            {
                using (GraphicsPath p = Theme.Rounded(new Rectangle(0, 2, Width - 2, Height - 4), 14))
                using (var brush = new SolidBrush(Theme.GreenTint))
                    e.Graphics.FillPath(brush, p);
            }
            using (var brush = new SolidBrush(DotColor))
                e.Graphics.FillEllipse(brush, 14, Height / 2 - 6, 12, 12);
            using (Font font = Theme.Font(11.5f, Active ? FontStyle.Bold : FontStyle.Regular))
                TextRenderer.DrawText(e.Graphics, Label, font,
                    new Rectangle(40, 0, Width - 120, Height),
                    Active ? Theme.GreenDark : Theme.Ink,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.Left);
            if (!string.IsNullOrEmpty(Badge))
            {
                using (Font font = Theme.Font(9.5f, FontStyle.Bold))
                {
                    int bw = TextRenderer.MeasureText(Badge, font).Width + 22;
                    var rect = new Rectangle(Width - bw - 10, Height / 2 - 15, bw, 30);
                    using (GraphicsPath p = Theme.Rounded(rect, 15))
                    using (var brush = new SolidBrush(BadgeFill))
                        e.Graphics.FillPath(brush, p);
                    TextRenderer.DrawText(e.Graphics, Badge, font, rect, BadgeText,
                        TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
                }
            }
        }
    }

    // ড্রাইভ ব্যবহারের বার
    internal sealed class DriveBar : Panel
    {
        public string Label;
        public string Usage;
        public double Fraction;
        public event EventHandler Clicked;

        public DriveBar(string label, string usage, double fraction)
        {
            Label = label; Usage = usage; Fraction = fraction;
            Height = 58;
            BackColor = Theme.Card;
            Cursor = Cursors.Hand;
            DoubleBuffered = true;
            Click += (s, e) => { if (Clicked != null) Clicked(this, e); };
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            e.Graphics.Clear(Theme.Card);
            using (Font font = Theme.Font(11f))
                TextRenderer.DrawText(e.Graphics, Label, font,
                    new Rectangle(14, 0, Width - 160, 28), Theme.Ink,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.Left);
            using (Font font = Theme.Font(9.5f))
                TextRenderer.DrawText(e.Graphics, Usage, font,
                    new Rectangle(Width - 160, 0, 146, 28), Theme.Grey,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.Right);
            var track = new Rectangle(14, 36, Width - 28, 10);
            using (GraphicsPath p = Theme.Rounded(track, 5))
            using (var brush = new SolidBrush(Theme.Beige))
                e.Graphics.FillPath(brush, p);
            int w = Math.Max(10, (int)(track.Width * Math.Min(1.0, Fraction)));
            using (GraphicsPath p = Theme.Rounded(new Rectangle(track.X, track.Y, w, 10), 5))
            using (var brush = new SolidBrush(Fraction > 0.85 ? Theme.Red : Theme.Green))
                e.Graphics.FillPath(brush, p);
        }
    }
}
