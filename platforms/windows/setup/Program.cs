using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace NebulaSetup
{
    static class SetupProgram
    {
        [STAThread]
        static int Main(string[] args)
        {
            try
            {
                return Run(args);
            }
            finally
            {
                if (Has(args, "/fromtemp"))
                    RemoveTemporaryCopy();
            }
        }

        static void RemoveTemporaryCopy()
        {
            string folder = Path.GetDirectoryName(Application.ExecutablePath);
            if (!Path.GetFileName(folder).StartsWith(ProductInfo.TempFolderPrefix, StringComparison.OrdinalIgnoreCase))
                return;
            var psi = new ProcessStartInfo(WindowsFiles.System("cmd.exe"), "/v:off /c ping 127.0.0.1 -n 3 >nul & del \"%SETUP_TMP%\\" + ProductInfo.TempUninstallExe + "\" & rmdir \"%SETUP_TMP%\"")
            {
                CreateNoWindow = true,
                WindowStyle = ProcessWindowStyle.Hidden,
                UseShellExecute = false,
                WorkingDirectory = Environment.SystemDirectory,
            };
            psi.EnvironmentVariables["SETUP_TMP"] = folder;
            using (Process.Start(psi)) { }
        }

        static int Run(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            bool silent = Has(args, "/silent");
            bool install = Has(args, "/install"), uninstall = Has(args, "/uninstall");
            var dir = Arg(args, "/dir=") ?? Installer.FindExistingInstallDir() ?? ProductInfo.DefaultInstallDir;

            var theme = Arg(args, "/theme=");
            if (theme != null)
            {
                Theme.Forced = theme.ToLowerInvariant();
                Theme.Reload();
            }

            int pid;
            if (int.TryParse(Arg(args, "/waitpid="), out pid))
                WaitFor(pid);

            // Uninstaller running from inside the install folder: copy to temp and re-run so the install folder can be deleted.
            var exeDir = Path.GetFullPath(Path.GetDirectoryName(Application.ExecutablePath)).TrimEnd('\\');
            var targetDir = Path.GetFullPath(dir).TrimEnd('\\');
            if (uninstall && !Has(args, "/fromtemp") && string.Equals(exeDir, targetDir, StringComparison.OrdinalIgnoreCase))
            {
                var tmp = Path.Combine(Path.GetTempPath(), ProductInfo.TempFolderPrefix + Guid.NewGuid().ToString("N"), ProductInfo.TempUninstallExe);
                Directory.CreateDirectory(Path.GetDirectoryName(tmp));
                File.Copy(Application.ExecutablePath, tmp);
                var rest = string.Join(" ", args.Select(Quote)) + " /fromtemp /dir=\"" + dir + "\"";
                Process.Start(new ProcessStartInfo(tmp, rest) { UseShellExecute = false });
                return 0;
            }

            if (silent && (install || uninstall))
            {
                var logPath = Path.Combine(Path.GetTempPath(), Path.ChangeExtension(ProductInfo.SetupFileName, ".log"));
                using (var w = new StreamWriter(logPath, false, new UTF8Encoding(true)))
                {
                    try
                    {
                        var inst = new Installer(line => { w.WriteLine(line); w.Flush(); });
                        if (install)
                            inst.Install(dir, Options(args, dir));
                        else
                            inst.Uninstall(dir);
                        return 0;
                    }
                    catch (Exception ex)
                    {
                        w.WriteLine("!! " + ex);
                        return 1;
                    }
                }
            }

            if (uninstall)
            {
                if (!MessageDialog.Ask(null, ProductInfo.Name + " Setup", "Remove " + ProductInfo.Name + " from this computer?\n\nYour GOG library, installed games, cloud saves, and Nebula settings will not be deleted.", Severity.Info, "Uninstall"))
                    return 0;
                if (!Installer.CanWrite(dir) && !Installer.IsElevated())
                {
                    try { Process.Start(new ProcessStartInfo(Application.ExecutablePath, string.Join(" ", args.Select(Quote))) { Verb = "runas", UseShellExecute = true }); }
                    catch (System.ComponentModel.Win32Exception) { }
                    return 0;
                }
                try
                {
                    new Installer(_ => { }).Uninstall(dir);
                    MessageDialog.Show(null, ProductInfo.Name + " Setup", ProductInfo.Name + " has been uninstalled.", Severity.Success);
                    return 0;
                }
                catch (Exception ex)
                {
                    MessageDialog.Show(null, ProductInfo.Name + " Setup", ex.Message, Severity.Error);
                    return 1;
                }
            }

            if (install && !Installer.CanWrite(dir) && !Installer.IsElevated())
            {
                try { Process.Start(new ProcessStartInfo(Application.ExecutablePath, string.Join(" ", args.Select(Quote))) { Verb = "runas", UseShellExecute = true }); }
                catch (System.ComponentModel.Win32Exception) { }
                return 0;
            }

            var form = new SetupForm(dir);
            if (install)
                form.Shown += (o, e) => form.BeginInvoke(new Action(() => AutoInstall(form, dir, args)));

            var snapshot = Arg(args, "/snapshot=");
            if (snapshot != null)
            {
                form.TopMost = true;
                form.Shown += (o, e) =>
                {
                    for (int n = 0; n < 10; n++)
                    {
                        Application.DoEvents();
                        Thread.Sleep(60);
                    }
                    Directory.CreateDirectory(snapshot);
                    using (var bmp = Theme.CaptureWindow(form))
                        bmp.Save(Path.Combine(snapshot, "setup-" + (Theme.Dark ? "dark" : "light") + ".png"), System.Drawing.Imaging.ImageFormat.Png);
                    form.Close();
                };
            }

            Application.Run(form);
            return 0;
        }

        static void AutoInstall(SetupForm form, string dir, string[] args)
        {
            try
            {
                new Installer(_ => { }).Install(dir, Options(args, dir));
                if (Has(args, "/open"))
                {
                    using (Process.Start(new ProcessStartInfo(WindowsFiles.Explorer, "\"" + Path.Combine(dir, ProductInfo.ExeName) + "\"") { UseShellExecute = false })) { }
                }
                else
                    MessageDialog.Show(form, form.Text, ProductInfo.Name + " v" + ProductInfo.Version + " has been installed.", Severity.Success);
            }
            catch (Exception ex)
            {
                MessageDialog.Show(form, form.Text, ex.Message, Severity.Error);
            }
            form.Close();
        }

        static void WaitFor(int pid)
        {
            try
            {
                using (var p = Process.GetProcessById(pid))
                    p.WaitForExit(60000);
            }
            catch (ArgumentException) { }
            catch (InvalidOperationException) { }
            catch (System.ComponentModel.Win32Exception) { }
        }

        static InstallOptions Options(string[] args, string dir)
        {
            bool update = false, desktop = true, startMenu = true;
            try
            {
                update = Installer.IsInstalled(dir);
                if (update)
                    Installer.ShortcutsNow(dir, out desktop, out startMenu);
            }
            catch (Exception) { }
            bool keep = update && Has(args, "/keepshortcuts");
            return new InstallOptions
            {
                DesktopShortcut = !Has(args, "/nodesktop") && (!keep || desktop),
                StartMenuShortcut = !Has(args, "/nostartmenu") && (!keep || startMenu),
            };
        }

        public static string OptionArgs(InstallOptions o)
        {
            return (o.DesktopShortcut ? "" : " /nodesktop") + (o.StartMenuShortcut ? "" : " /nostartmenu");
        }

        static bool Has(string[] args, string flag)
        {
            return args.Any(a => string.Equals(a, flag, StringComparison.OrdinalIgnoreCase));
        }

        static string Arg(string[] args, string prefix)
        {
            var a = args.FirstOrDefault(x => x.StartsWith(prefix, StringComparison.OrdinalIgnoreCase));
            return a == null ? null : a.Substring(prefix.Length).Trim('"');
        }

        static string Quote(string a)
        {
            return a.Contains(" ") ? "\"" + a + (a.EndsWith("\\") ? "\\" : "") + "\"" : a;
        }
    }
}
