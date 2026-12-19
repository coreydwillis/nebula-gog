using System;
using System.Drawing;
using System.Media;
using System.Windows.Forms;

namespace NebulaSetup
{
    class MessageDialog : Form
    {
        const int W = 460, Pad = 24, TextX = 64, MaxText = 360;
        readonly string message;

        public static void Show(IWin32Window owner, string title, string text, Severity severity)
        {
            using (var d = new MessageDialog(title, text, severity, null, owner == null))
                d.ShowDialog(owner);
        }

        public static bool Ask(IWin32Window owner, string title, string text, Severity severity, string action)
        {
            using (var d = new MessageDialog(title, text, severity, action, owner == null))
                return d.ShowDialog(owner) == DialogResult.OK;
        }

        public static DialogResult Choose(IWin32Window owner, string title, string text, Severity severity, string action, string other)
        {
            using (var d = new MessageDialog(title, text, severity, action, owner == null, other))
                return d.ShowDialog(owner);
        }

        MessageDialog(string title, string text, Severity severity, string action, bool alone, string no = null)
        {
            message = text;
            Text = title;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            ShowInTaskbar = alone;
            StartPosition = alone ? FormStartPosition.CenterScreen : FormStartPosition.CenterParent;
            BackColor = Theme.Window;
            ForeColor = Theme.Text;
            Font = Theme.Body;
            AutoScaleMode = AutoScaleMode.None;
            AccessibleRole = AccessibleRole.Alert;
            AccessibleDescription = text;

            int pad = Theme.S(Pad), width = Theme.S(W), textW = Theme.S(W - Pad - TextX);
            var icon = Theme.Label(Glyph(severity), Theme.Icons(18f));
            icon.ForeColor = IconColor(severity);
            icon.Location = new Point(pad - Theme.S(3), pad);

            var body = new Surface { Location = new Point(Theme.S(TextX), pad) };
            int split = text.IndexOf("\n\n", StringComparison.Ordinal), y = 0;
            if (split > 0)
                y = AddText(body, text.Substring(0, split), Theme.BodyStrong, 0, textW) + Theme.S(8);
            y = AddText(body, split > 0 ? text.Substring(split + 2) : text, Theme.Body, y, textW);
            int shown = Math.Min(y, Theme.S(MaxText));
            body.AutoScroll = y > shown;
            body.Size = new Size(textW + (y > shown ? SystemInformation.VerticalScrollBarWidth : 0), shown);

            int top = pad + Math.Max(shown, icon.PreferredHeight) + Theme.S(24), right = width - pad;
            var ok = AddButton(action ?? "OK", true, DialogResult.OK);
            FluentButton cancel = action != null ? AddButton("Cancel", false, DialogResult.Cancel) : null;
            FluentButton other = no != null ? AddButton(no, false, DialogResult.No) : null;
            foreach (var b in new[] { cancel, other, ok })
            {
                if (b == null) continue;
                b.Location = new Point(right - b.Width, top);
                right = b.Left - Theme.S(8);
            }
            Controls.Add(icon);
            Controls.Add(body);
            ClientSize = new Size(width, top + ok.Height + pad);
            ok.AccessibleDescription = text;
            ActiveControl = ok;
            Shown += (o, e) => Sound(severity).Play();
        }

        static int AddText(Control body, string text, Font font, int y, int width)
        {
            var l = Theme.Label(text, font);
            l.MaximumSize = new Size(width, 0);
            l.Margin = Padding.Empty;
            l.Location = new Point(0, y);
            body.Controls.Add(l);
            return y + l.GetPreferredSize(new Size(width, 0)).Height;
        }

        FluentButton AddButton(string text, bool accent, DialogResult result)
        {
            var b = Theme.Button(text, accent).Fit(112);
            b.Size = new Size(Theme.S(b.Width), Theme.S(b.Height));
            b.Click += (o, e) => DialogResult = result;
            Controls.Add(b);
            return b;
        }

        static string Glyph(Severity s)
        {
            return s == Severity.Success ? Theme.GlyphCompleted : s == Severity.Warning ? Theme.GlyphWarning
                : s == Severity.Error ? Theme.GlyphError : Theme.GlyphInfo;
        }

        static Color IconColor(Severity s)
        {
            return s == Severity.Success ? Theme.Good : s == Severity.Warning ? Theme.Warn : s == Severity.Error ? Theme.Bad : Theme.Accent;
        }

        static SystemSound Sound(Severity s)
        {
            return s == Severity.Error ? SystemSounds.Hand : s == Severity.Warning ? SystemSounds.Exclamation : SystemSounds.Asterisk;
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            Theme.StyleFrame(this);
        }

        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (keyData == Keys.Escape)
            {
                DialogResult = DialogResult.Cancel;
                return true;
            }
            if (keyData == (Keys.Control | Keys.C))
            {
                try { Clipboard.SetText(message); }
                catch (System.Runtime.InteropServices.ExternalException) { }
                return true;
            }
            return base.ProcessCmdKey(ref msg, keyData);
        }
    }
}
