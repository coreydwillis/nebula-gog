using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

namespace NebulaSetup
{
    static class Banner
    {
        public static void Paint(Graphics g, Rectangle r, Color behind, string kicker, string title, string subtitle)
        {
            Background(g, r, behind);
            Words(g, r, kicker, title, subtitle);
        }

        public static Color Soft { get { return Theme.HighContrast ? Theme.Text : Color.FromArgb(214, 214, 214); } }

        public static void Background(Graphics g, Rectangle r, Color behind)
        {
            g.Clear(behind);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            using (var clip = Theme.Round(new RectangleF(r.X, r.Y, r.Width, r.Height), Theme.OverlayRadius))
            {
                var state = g.Save();
                g.SetClip(clip);
                var deep = Theme.HighContrast ? Color.Black : Theme.Blend(Theme.Accent, Color.Black, 0.24);
                using (var b = new LinearGradientBrush(r, deep, Theme.Hex(0x101010), LinearGradientMode.Horizontal))
                    g.FillRectangle(b, r);
                g.Restore(state);
                if (Theme.HighContrast)
                    using (var p = new Pen(Theme.Text))
                        g.DrawPath(p, clip);
            }
        }

        static void Words(Graphics g, Rectangle r, string kicker, string title, string subtitle)
        {
            int x = r.X + Theme.S(24);
            var flags = TextFormatFlags.NoPrefix | TextFormatFlags.SingleLine | TextFormatFlags.EndEllipsis;
            int capH = TextRenderer.MeasureText("Ag", Theme.Caption).Height;
            int titleH = TextRenderer.MeasureText("Ag", Theme.Title).Height;
            int subH = TextRenderer.MeasureText("Ag", Theme.Body).Height;
            int y = r.Y + (r.Height - capH - titleH - subH + Theme.S(4)) / 2;
            var white = Theme.HighContrast ? Theme.Text : Color.White;
            var soft = Soft;
            TextRenderer.DrawText(g, kicker, Theme.Caption, new Rectangle(x, y, r.Width - x - Theme.S(16), capH), soft, flags);
            y += capH - Theme.S(2);
            TextRenderer.DrawText(g, title, Theme.Title, new Rectangle(x - Theme.S(1), y, r.Width - x - Theme.S(16), titleH), white, flags);
            y += titleH + Theme.S(2);
            TextRenderer.DrawText(g, subtitle, Theme.Body, new Rectangle(x, y, r.Width - x - Theme.S(16), subH), soft, flags);
        }
    }
}
