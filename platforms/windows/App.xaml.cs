using System.IO;
using System.Windows;
using System.Windows.Threading;

namespace Nebula;

public partial class App : Application
{
    public App()
    {
        DispatcherUnhandledException += OnDispatcherUnhandledException;
        AppDomain.CurrentDomain.UnhandledException += (_, e) =>
        {
            if (e.ExceptionObject is Exception ex)
                WriteCrashLog(ex);
        };
    }

    internal static bool IsNavigationTest =>
        Environment.GetCommandLineArgs().Contains("--navigation-test", StringComparer.OrdinalIgnoreCase);

    internal static bool IsSmokeTest => IsNavigationTest ||
        Environment.GetCommandLineArgs().Any(a => string.Equals(a, "--smoke-test", StringComparison.OrdinalIgnoreCase));

    private void OnDispatcherUnhandledException(object sender, DispatcherUnhandledExceptionEventArgs e)
    {
        WriteCrashLog(e.Exception);
        if (IsSmokeTest)
        {
            Console.Error.WriteLine(e.Exception);
            Shutdown(1);
            e.Handled = true;
            return;
        }
        MessageBox.Show(
            $"Nebula hit an unexpected error and needs to close:\n\n{e.Exception.Message}\n\nDetails were saved to %LOCALAPPDATA%\\Nebula\\crash.log.",
            "Nebula Error",
            MessageBoxButton.OK,
            MessageBoxImage.Error);
    }

    private static void WriteCrashLog(Exception ex)
    {
        try
        {
            var dir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Nebula");
            Directory.CreateDirectory(dir);
            var path = Path.Combine(dir, "crash.log");
            File.AppendAllText(path, $"[{DateTimeOffset.Now:O}]\n{ex}\n\n");
        }
        catch { }
    }
}
