using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Principal;
using System.Text;
using Microsoft.Win32;

namespace NebulaSetup
{
    class InstallOptions
    {
        public bool DesktopShortcut = true;
        public bool StartMenuShortcut = true;
    }

    class Installer
    {
        const string PayloadResource = "payload.zip";

        readonly Action<string> log;
        public Installer(Action<string> log) { this.log = log; }

        public static string FindExistingInstallDir()
        {
            try
            {
                using (var k = Registry.CurrentUser.OpenSubKey(ProductInfo.UninstallKey))
                {
                    var loc = k == null ? null : k.GetValue("InstallLocation") as string;
                    if (!string.IsNullOrEmpty(loc) && Directory.Exists(loc))
                        return loc;
                }
            }
            catch (Exception) { }
            return null;
        }

        public static bool IsInstalled(string dir)
        {
            if (string.IsNullOrWhiteSpace(dir))
                return false;
            return File.Exists(Path.Combine(dir, ProductInfo.ExeName));
        }

        public static bool IsAppRunning(string dir)
        {
            var exeName = Path.GetFileNameWithoutExtension(ProductInfo.ExeName);
            foreach (var p in Process.GetProcessesByName(exeName))
            {
                try
                {
                    if (string.IsNullOrEmpty(dir))
                        return true;
                    var path = p.MainModule.FileName;
                    if (IsInside(path, dir))
                        return true;
                }
                catch (Exception) { }
                finally { p.Dispose(); }
            }
            return false;
        }

        public void Install(string dir, InstallOptions o)
        {
            if (string.IsNullOrWhiteSpace(dir))
                throw new InvalidOperationException("Choose an install folder first.");
            dir = Path.GetFullPath(dir);
            if (IsAppRunning(dir))
                throw new InvalidOperationException(ProductInfo.Name + " is currently running. Close it and try again.");

            bool update = IsInstalled(dir);
            log(update ? "Updating existing installation in " + dir : "Installing to " + dir);
            Directory.CreateDirectory(dir);

            var installedFiles = new List<string>();
            var asm = Assembly.GetExecutingAssembly();
            using (var stream = asm.GetManifestResourceStream(PayloadResource))
            {
                if (stream == null)
                    throw new InvalidOperationException("Embedded payload is missing from this setup executable.");
                using (var zip = new ZipArchive(stream, ZipArchiveMode.Read))
                {
                    foreach (var entry in zip.Entries)
                    {
                        if (string.IsNullOrEmpty(entry.Name))
                            continue;
                        var rel = entry.FullName.Replace('/', '\\').TrimStart('\\');
                        var target = Path.GetFullPath(Path.Combine(dir, rel));
                        if (!IsInside(target, dir))
                            throw new InvalidOperationException("Blocked unsafe path in installer payload: " + entry.FullName);

                        Directory.CreateDirectory(Path.GetDirectoryName(target));
                        using (var es = entry.Open())
                        using (var ms = new MemoryStream())
                        {
                            es.CopyTo(ms);
                            FileUtil.WriteAtomic(target, ms.ToArray());
                        }
                        WindowsFiles.Unblock(target);
                        installedFiles.Add(rel);
                        log("  + " + rel);
                    }
                }
            }

            // Copy this setup executable into the install folder as the uninstaller.
            var self = Assembly.GetExecutingAssembly().Location;
            var setupCopy = Path.Combine(dir, ProductInfo.SetupFileName);
            if (!string.Equals(Path.GetFullPath(self), Path.GetFullPath(setupCopy), StringComparison.OrdinalIgnoreCase))
                FileUtil.WriteAtomic(setupCopy, File.ReadAllBytes(self));
            WindowsFiles.Unblock(setupCopy);
            installedFiles.Add(ProductInfo.SetupFileName);

            // Save installed file manifest for clean uninstall without deleting user files.
            var manifestPath = Path.Combine(dir, ProductInfo.ManifestFile);
            FileUtil.WriteAtomic(manifestPath, Encoding.UTF8.GetBytes(string.Join("\r\n", installedFiles.Distinct(StringComparer.OrdinalIgnoreCase)) + "\r\n"));

            // Create Start Menu and optional Desktop shortcuts.
            var appExe = Path.Combine(dir, ProductInfo.ExeName);
            var startDir = StartMenuDir();
            var startLink = Path.Combine(startDir, ProductInfo.ShortcutName);
            var uninstallLink = Path.Combine(startDir, ProductInfo.UninstallShortcutName);
            var desktopLink = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), ProductInfo.ShortcutName);

            if (o.StartMenuShortcut)
            {
                Shortcut.Create(startLink, appExe, dir, appExe, ProductInfo.Name);
                Shortcut.Create(uninstallLink, setupCopy, dir, appExe, "Uninstall " + ProductInfo.Name, "/uninstall");
                log("Created Start Menu shortcuts.");
            }
            else
            {
                DeleteShortcut(startLink, dir);
                DeleteShortcut(uninstallLink, dir);
            }

            if (o.DesktopShortcut)
            {
                Shortcut.Create(desktopLink, appExe, dir, appExe, ProductInfo.Name);
                log("Created Desktop shortcut.");
            }
            else
            {
                DeleteShortcut(desktopLink, dir);
            }

            Register(dir, installedFiles);
            log("Registered in Windows Apps & Features.");
            log("Done.");
        }

        public void Uninstall(string dir)
        {
            if (string.IsNullOrWhiteSpace(dir))
                throw new InvalidOperationException("No installation folder was found.");
            dir = Path.GetFullPath(dir);
            if (IsAppRunning(dir))
                throw new InvalidOperationException(ProductInfo.Name + " is currently running. Close it and try again.");

            log("Removing " + ProductInfo.Name + " from " + dir);

            var startDir = StartMenuDir();
            DeleteShortcut(Path.Combine(startDir, ProductInfo.ShortcutName), dir);
            DeleteShortcut(Path.Combine(startDir, ProductInfo.UninstallShortcutName), dir);
            DeleteShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), ProductInfo.ShortcutName), dir);

            var manifestPath = Path.Combine(dir, ProductInfo.ManifestFile);
            var toRemove = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            if (File.Exists(manifestPath))
            {
                foreach (var line in File.ReadAllLines(manifestPath, Encoding.UTF8))
                {
                    var trimmed = line.Trim();
                    if (!string.IsNullOrEmpty(trimmed))
                        toRemove.Add(trimmed);
                }
            }
            toRemove.Add(ProductInfo.ExeName);
            toRemove.Add(ProductInfo.SetupFileName);
            toRemove.Add(ProductInfo.ManifestFile);
            toRemove.Add(@"native\psygraphics_d3d9.dll");

            foreach (var rel in toRemove)
            {
                var target = Path.GetFullPath(Path.Combine(dir, rel));
                if (!IsInside(target, dir))
                    continue;
                if (File.Exists(target))
                {
                    try
                    {
                        File.SetAttributes(target, FileAttributes.Normal);
                        File.Delete(target);
                        log("  - " + rel);
                    }
                    catch (Exception ex)
                    {
                        log("  ! Could not remove " + rel + ": " + ex.Message);
                    }
                }
            }

            // Remove any Python bytecode caches created under core/ before pruning empty directories.
            var coreDir = Path.Combine(dir, "core");
            if (Directory.Exists(coreDir))
            {
                try
                {
                    foreach (var pycache in Directory.GetDirectories(coreDir, "__pycache__", SearchOption.AllDirectories))
                    {
                        try { Trees.Delete(pycache); } catch (Exception) { }
                    }
                }
                catch (Exception) { }
            }

            // Clean up empty subdirectories and the install directory if empty.
            RemoveEmptyDirs(dir);
            if (Directory.Exists(dir) && !Directory.EnumerateFileSystemEntries(dir).Any())
            {
                try { Directory.Delete(dir); } catch (Exception) { }
            }

            if (RegisteredFor(ProductInfo.UninstallKey, dir))
                Registry.CurrentUser.DeleteSubKeyTree(ProductInfo.UninstallKey, false);
            log("Removed Windows Apps & Features entry.");
            log("Uninstall complete. Your settings in AppData were preserved.");
        }

        static void RemoveEmptyDirs(string root)
        {
            if (!Directory.Exists(root))
                return;
            foreach (var sub in Directory.GetDirectories(root))
            {
                RemoveEmptyDirs(sub);
                if (!Directory.EnumerateFileSystemEntries(sub).Any())
                {
                    try { Directory.Delete(sub); } catch (Exception) { }
                }
            }
        }

        public static void ShortcutsNow(string dir, out bool desktop, out bool startMenu)
        {
            var desk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), ProductInfo.ShortcutName);
            var start = Path.Combine(StartMenuDir(), ProductInfo.ShortcutName);
            desktop = File.Exists(desk) && IsInside(Shortcut.Target(desk), dir);
            startMenu = File.Exists(start) && IsInside(Shortcut.Target(start), dir);
        }

        static string StartMenuDir()
        {
            return Environment.GetFolderPath(Environment.SpecialFolder.Programs);
        }

        static void Register(string dir, List<string> files)
        {
            long bytes = 0;
            foreach (var rel in files)
            {
                var p = Path.Combine(dir, rel);
                if (File.Exists(p))
                    bytes += new FileInfo(p).Length;
            }
            int kb = Math.Max(512, (int)(bytes / 1024));

            using (var k = Registry.CurrentUser.CreateSubKey(ProductInfo.UninstallKey))
            {
                var setupCopy = Path.Combine(dir, ProductInfo.SetupFileName);
                k.SetValue("DisplayName", ProductInfo.Name);
                k.SetValue("DisplayVersion", ProductInfo.Version);
                k.SetValue("Publisher", ProductInfo.Publisher);
                k.SetValue("URLInfoAbout", ProductInfo.RepoUrl);
                k.SetValue("InstallLocation", dir);
                k.SetValue("DisplayIcon", Path.Combine(dir, ProductInfo.ExeName));
                k.SetValue("UninstallString", "\"" + setupCopy + "\" /uninstall /dir=\"" + dir + "\"");
                k.SetValue("QuietUninstallString", "\"" + setupCopy + "\" /uninstall /silent /dir=\"" + dir + "\"");
                k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                k.SetValue("EstimatedSize", kb, RegistryValueKind.DWord);
            }
        }

        void DeleteShortcut(string lnk, string dir)
        {
            try
            {
                if (File.Exists(lnk) && IsInside(Shortcut.Target(lnk), dir))
                {
                    File.SetAttributes(lnk, FileAttributes.Normal);
                    File.Delete(lnk);
                }
            }
            catch (Exception) { }
        }

        static bool RegisteredFor(string key, string dir)
        {
            using (var k = Registry.CurrentUser.OpenSubKey(key))
                return k != null && IsInside(k.GetValue("InstallLocation") as string, dir);
        }

        static bool IsInside(string path, string dir)
        {
            if (string.IsNullOrEmpty(path) || string.IsNullOrEmpty(dir))
                return false;
            var root = Path.GetFullPath(dir).TrimEnd('\\') + '\\';
            var full = Path.GetFullPath(path).TrimEnd('\\') + '\\';
            return full.StartsWith(root, StringComparison.OrdinalIgnoreCase);
        }

        public static bool CanWrite(string dir)
        {
            try
            {
                var target = Path.GetFullPath(dir);
                var existing = target;
                while (!Directory.Exists(existing))
                {
                    var parent = Path.GetDirectoryName(existing);
                    if (string.IsNullOrEmpty(parent) || parent == existing)
                        return false;
                    existing = parent;
                }
                var probe = Path.Combine(existing, "_nebula_write_test_" + Guid.NewGuid().ToString("N") + ".tmp");
                File.WriteAllText(probe, "x");
                File.Delete(probe);
                return true;
            }
            catch (Exception)
            {
                return false;
            }
        }

        public static bool IsElevated()
        {
            using (var id = WindowsIdentity.GetCurrent())
                return new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator);
        }
    }
}
