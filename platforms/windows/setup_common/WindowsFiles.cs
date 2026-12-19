using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

// Windows DLLs come from System32, never from the directory this binary runs from (e.g. Downloads).
[assembly: DefaultDllImportSearchPaths(DllImportSearchPath.System32)]

namespace NebulaSetup
{
    static class WindowsFiles
    {
        public static string Explorer { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "explorer.exe"); } }

        public static string System(string name) { return Path.Combine(Environment.SystemDirectory, name); }

        public static void OpenFolder(string folder)
        {
            using (Process.Start(new ProcessStartInfo(Explorer, "\"" + folder + "\"") { UseShellExecute = false })) { }
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
        static extern bool DeleteFile(string path);

        /// <summary>Drop the Mark-of-the-Web zone identifier so Windows loads DLLs and EXEs without warnings.</summary>
        public static void Unblock(string path)
        {
            try { DeleteFile(path + ":Zone.Identifier"); } catch (Exception) { }
        }
    }

    static class FileUtil
    {
        public static void WriteAtomic(string path, byte[] data)
        {
            var full = Path.GetFullPath(path);
            Directory.CreateDirectory(Path.GetDirectoryName(full));
            var tmp = full + ".tmp";
            File.WriteAllBytes(tmp, data);
            if (File.Exists(full))
            {
                File.SetAttributes(full, FileAttributes.Normal);
                File.Replace(tmp, full, null);
            }
            else
            {
                File.Move(tmp, full);
            }
        }
    }

    static class Trees
    {
        public static void Delete(string folder)
        {
            if (!Directory.Exists(folder))
                return;
            if (!IsLink(folder))
            {
                foreach (var f in Directory.GetFiles(folder))
                {
                    File.SetAttributes(f, FileAttributes.Normal);
                    File.Delete(f);
                }
                foreach (var d in Directory.GetDirectories(folder))
                    Delete(d);
            }
            for (int attempt = 0; ; attempt++)
            {
                try { Directory.Delete(folder); return; }
                catch (IOException)
                {
                    if (attempt >= 10) throw;
                    Thread.Sleep(100);
                }
            }
        }

        public static bool IsLink(string path)
        {
            return (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0;
        }
    }

    static class Shortcut
    {
        public static void Create(string lnk, string target, string workDir, string icon, string description, string arguments = "")
        {
            Directory.CreateDirectory(Path.GetDirectoryName(lnk));
            var shellType = Type.GetTypeFromProgID("WScript.Shell");
            dynamic shell = Activator.CreateInstance(shellType);
            try
            {
                dynamic sc = shell.CreateShortcut(lnk);
                sc.TargetPath = target;
                sc.Arguments = arguments;
                sc.WorkingDirectory = workDir;
                sc.IconLocation = icon + ",0";
                sc.Description = description;
                sc.Save();
                Marshal.FinalReleaseComObject(sc);
            }
            finally
            {
                Marshal.FinalReleaseComObject(shell);
            }
        }

        public static string Target(string lnk)
        {
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            try
            {
                dynamic sc = shell.CreateShortcut(lnk);
                string target = sc.TargetPath;
                Marshal.FinalReleaseComObject(sc);
                return target;
            }
            finally
            {
                Marshal.FinalReleaseComObject(shell);
            }
        }
    }
}
