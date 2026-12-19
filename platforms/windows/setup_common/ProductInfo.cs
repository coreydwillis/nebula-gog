using System;
using System.IO;

namespace NebulaSetup
{
    static partial class ProductInfo
    {
        public const string Name = "Nebula";
        public const string Kicker = "GOG COMPANION & GAME LIBRARY";
        public const string Publisher = "Corey Willis";
        public const string RepoSlug = "coreydwillis/nebula-gog";
        public const string RepoUrl = "https://github.com/" + RepoSlug;
        public const string ExeName = "Nebula.exe";
        public const string SetupFileName = "Nebula_Setup.exe";
        public const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\NebulaGOG";
        public const string ShortcutName = Name + ".lnk";
        public const string UninstallShortcutName = "Uninstall " + Name + ".lnk";
        public const string TempFolderPrefix = "Nebula-";
        public const string TempUninstallExe = "Nebula_Uninstall.exe";
        public const string ManifestFile = ".installed-files.txt";

        public static string DefaultInstallDir
        {
            get
            {
                var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                return Path.Combine(local, "Programs", "Nebula");
            }
        }
    }
}
