using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace NebulaSetup
{
    class SetupForm : Form
    {
        readonly TextField path = new TextField();
        readonly InfoBar statusBar = new InfoBar();
        readonly FluentCheck chkDesktop = Theme.Check("Create a Desktop shortcut");
        readonly FluentCheck chkStart = Theme.Check("Add to Start Menu");
        readonly TextField logBox = new TextField(true);
        readonly FluentButton btnInstall = Theme.Button("Install", true);
        readonly FluentButton btnUninstall = Theme.Button("Uninstall", false, Theme.GlyphDelete);
        readonly FluentButton btnClose = Theme.Button("Close");
        readonly FluentButton btnLaunch = Theme.Button("Launch", true, Theme.GlyphPlay);
        readonly Surface options = new Surface { IsCard = true };
        readonly Surface bottom = new Surface();
        InkLabel optionsHead, note;
        bool scaled;

        const int W = 720, H = 620, M = 20;

        public SetupForm(string initialDir)
        {
            Text = ProductInfo.Name + " Setup";
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Theme.Window;
            ForeColor = Theme.Text;
            Font = Theme.Body;
            AutoScaleMode = AutoScaleMode.None;
            ClientSize = new Size(W, H);
            DoubleBuffered = true;

            var head = new DoubleBufferedPanel { Bounds = new Rectangle(M - 4, M - 4, W - 2 * M + 8, 96) };
            head.Paint += (o, e) => Banner.Paint(e.Graphics, head.ClientRectangle, Theme.Window, ProductInfo.Kicker, ProductInfo.Name, "Setup v" + ProductInfo.Version + " - No extra runtimes required");
            Controls.Add(head);

            int y = 132;
            var l = Theme.Label("Install folder", Theme.BodyStrong);
            l.Location = new Point(M, y);
            Controls.Add(l);

            path.Bounds = new Rectangle(M, y + 26, W - 2 * M - 128, 32);
            path.Text = initialDir ?? ProductInfo.DefaultInstallDir;
            path.Box.TextChanged += (o, e) => Revalidate();
            Controls.Add(path);

            var browse = Theme.Button("Browse...", false, Theme.GlyphFolder);
            browse.Fit(120);
            browse.Location = new Point(W - M - browse.Width, y + 26);
            path.Width = browse.Left - 8 - M;
            browse.Click += (o, e) => Browse();
            Controls.Add(browse);

            statusBar.Bounds = new Rectangle(M, y + 70, W - 2 * M, 48);
            Controls.Add(statusBar);

            y += 132;
            var ol = optionsHead = Theme.Label("Options", Theme.BodyStrong);
            ol.Location = new Point(M, y);
            Controls.Add(ol);

            options.Bounds = new Rectangle(M, y + 26, W - 2 * M, 84);
            chkDesktop.Checked = chkStart.Checked = true;
            chkDesktop.Location = new Point(14, 12);
            chkStart.Location = new Point(14, 42);
            options.Controls.Add(chkDesktop);
            options.Controls.Add(chkStart);

            btnUninstall.Fit(124);
            btnUninstall.Location = new Point(options.Width - 16 - btnUninstall.Width, 12);
            btnUninstall.Click += (o, e) => RunUninstall();
            options.Controls.Add(btnUninstall);
            Controls.Add(options);

            y += 126;
            note = Theme.Label("Installs " + ProductInfo.Name + " as a self-contained Windows app (bundled .NET 10 + Python runtime). Your GOG library, saves, and settings are kept in AppData.", Theme.Caption, Ink.Secondary);
            note.MaximumSize = new Size(W - 2 * M, 0);
            note.Location = new Point(M, y);
            Controls.Add(note);
            y += 24;
            logBox.Bounds = new Rectangle(M, y, W - 2 * M, H - 68 - y - 8);
            logBox.Box.Font = Theme.Mono;
            Controls.Add(logBox);

            bottom.Bounds = new Rectangle(0, H - 64, W, 64);
            bottom.Paint += (o, e) =>
            {
                using (var p = new Pen(Theme.Divider))
                    e.Graphics.DrawLine(p, 0, 0, bottom.Width, 0);
            };
            btnClose.Fit(120);
            btnClose.Location = new Point(W - M - btnClose.Width, 16);
            btnClose.Click += (o, e) => Close();
            btnLaunch.Fit(140);
            btnInstall.Width = btnLaunch.Width;
            btnInstall.Location = new Point(btnClose.Left - 8 - btnInstall.Width, 16);
            btnInstall.Click += (o, e) => RunInstall();
            btnLaunch.Bounds = btnInstall.Bounds;
            btnLaunch.Visible = false;
            btnLaunch.Click += (o, e) =>
            {
                using (Process.Start(new ProcessStartInfo(WindowsFiles.Explorer, "\"" + Path.Combine(Dir, ProductInfo.ExeName) + "\"") { UseShellExecute = false })) { }
                Close();
            };
            bottom.Controls.AddRange(new Control[] { btnClose, btnInstall, btnLaunch });
            Controls.Add(bottom);

            Revalidate();
            Theme.ScaleToDpi(this);
            scaled = true;
            Relayout();
            ActiveControl = btnInstall;
            Theme.Changed += OnThemeChanged;
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            Theme.StyleFrame(this);
        }

        protected override void WndProc(ref Message m)
        {
            base.WndProc(ref m);
            if ((m.Msg == 0x001A || m.Msg == 0x0015 || m.Msg == 0x031A || m.Msg == 0x0320) && IsHandleCreated)
                BeginInvoke(new Action(() => Theme.Reload()));
        }

        void OnThemeChanged()
        {
            BackColor = Theme.Window;
            ForeColor = Theme.Text;
            Theme.StyleFrame(this);
            Invalidate(true);
        }

        string Dir { get { return path.Text.Trim().Trim('"'); } }

        void Browse()
        {
            string selected = FolderPicker.Select(this, "Choose install folder for " + ProductInfo.Name, Dir);
            if (selected != null)
                path.Text = selected;
        }

        void Revalidate()
        {
            bool valid = !string.IsNullOrWhiteSpace(Dir) && Path.IsPathRooted(Dir);
            if (!valid)
            {
                statusBar.Severity = Severity.Error;
                statusBar.Text = "Enter a valid full path for the installation folder.";
                btnInstall.Enabled = false;
                btnUninstall.Visible = false;
            }
            else
            {
                bool installed = Installer.IsInstalled(Dir);
                bool needsAdmin = !Installer.CanWrite(Dir);
                statusBar.Severity = installed ? Severity.Info : Severity.Success;
                statusBar.Text = (installed
                    ? "An existing installation was found in this folder and will be updated to v" + ProductInfo.Version + "."
                    : "Ready to install " + ProductInfo.Name + " v" + ProductInfo.Version + ".")
                    + (needsAdmin ? "\nAdministrator permission will be requested to write to this folder." : "");
                btnInstall.Enabled = true;
                btnInstall.Text = installed ? "Update" : "Install";
                btnUninstall.Visible = installed;
            }
            Relayout();
        }

        void Relayout()
        {
            if (!scaled)
                return;
            statusBar.Fit();
            optionsHead.Top = statusBar.Bottom + Theme.S(16);
            options.Top = optionsHead.Bottom + Theme.S(6);
            note.Top = options.Bottom + Theme.S(14);
            logBox.Top = note.Bottom + Theme.S(6);
            logBox.Height = Math.Max(Theme.S(48), bottom.Top - Theme.S(14) - logBox.Top);
        }

        void Log(string line)
        {
            logBox.Box.AppendText(line + Environment.NewLine);
        }

        InstallOptions Options()
        {
            return new InstallOptions
            {
                DesktopShortcut = chkDesktop.Checked,
                StartMenuShortcut = chkStart.Checked,
            };
        }

        void RunInstall()
        {
            if (!EnsureWritable("/install"))
                return;
            var o = Options();
            if (Run(() => new Installer(Log).Install(Dir, o)))
            {
                btnInstall.Visible = false;
                btnUninstall.Visible = false;
                btnLaunch.Visible = true;
                MessageDialog.Show(this, Text, ProductInfo.Name + " v" + ProductInfo.Version + " has been installed.", Severity.Success);
            }
        }

        void RunUninstall()
        {
            if (!MessageDialog.Ask(this, Text, "Remove " + ProductInfo.Name + " from this computer?\n\nYour GOG library, installed games, cloud saves, and Nebula settings will not be deleted.", Severity.Info, "Uninstall"))
                return;
            if (!EnsureWritable("/uninstall"))
                return;
            if (Run(() => new Installer(Log).Uninstall(Dir)))
            {
                MessageDialog.Show(this, Text, ProductInfo.Name + " has been uninstalled.", Severity.Success);
                Revalidate();
            }
        }

        bool Run(Action work)
        {
            Cursor = Cursors.WaitCursor;
            try
            {
                work();
                return true;
            }
            catch (Exception ex)
            {
                Log("!! " + ex.Message);
                MessageDialog.Show(this, Text, ex.Message, Severity.Error);
                return false;
            }
            finally
            {
                Cursor = Cursors.Default;
            }
        }

        bool EnsureWritable(string verb)
        {
            if (Installer.CanWrite(Dir))
                return true;
            if (Installer.IsElevated())
            {
                MessageDialog.Show(this, Text, "Cannot write to " + Dir + ".", Severity.Error);
                return false;
            }
            var args = verb + " /dir=\"" + Dir + "\"" + (verb == "/install" ? SetupProgram.OptionArgs(Options()) : "");
            try
            {
                Process.Start(new ProcessStartInfo(Application.ExecutablePath, args) { Verb = "runas", UseShellExecute = true });
                Close();
            }
            catch (Exception) { }
            return false;
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            Theme.Changed -= OnThemeChanged;
            base.OnFormClosed(e);
        }
    }
}
