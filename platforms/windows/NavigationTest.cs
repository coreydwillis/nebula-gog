using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Nebula;

public partial class MainWindow
{
    private void CaptureNavigationFrame(string name)
    {
        var option = Environment.GetCommandLineArgs()
            .FirstOrDefault(arg => arg.StartsWith("--capture-ui=", StringComparison.OrdinalIgnoreCase));
        if (option is null || Content is not FrameworkElement root) return;
        var folder = option["--capture-ui=".Length..].Trim('"');
        Directory.CreateDirectory(folder);
        root.UpdateLayout();
        int width = Math.Max(1, (int)Math.Ceiling(root.ActualWidth));
        int height = Math.Max(1, (int)Math.Ceiling(root.ActualHeight));
        var bitmap = new RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32);
        bitmap.Render(root);
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));
        using var stream = File.Create(Path.Combine(folder, name + ".png"));
        encoder.Save(stream);
    }

    // Exercises the real WPF page transitions without contacting GOG or changing user data.
    private async Task RunNavigationTestAsync()
    {
        static void Check(bool condition, string message)
        {
            if (!condition) throw new InvalidOperationException(message);
        }

        var game = new GameRecord { Key = "test", Title = "Test Game", Category = "Adventure" };
        _allGames = new List<GameRecord>
        {
            game, new GameRecord { Key = "test-2", Title = "Another Game", Installed = true }
        };
        foreach (var theme in new[] { "light", "dark" })
        {
            ApplyTheme(theme);
            foreach (var mode in new[] { "grid", "mosaic", "list", "details" })
            {
                _viewMode = mode;
                UpdateViewModeButtons();
                ApplyFilter();
                UpdateLayout();
                CaptureNavigationFrame($"nebula-{mode}-{theme}");
                await OpenGamePageAsync(game);
                UpdateLayout();
                Check(GamePage.Visibility == Visibility.Visible, $"{mode}: detail page did not open");
                Check(LibraryPane.Visibility == Visibility.Collapsed, $"{mode}: library remained visible");
                Check(GamePageTitle.Text == game.Title && DetailPanel.Children.Count > 0, $"{mode}: details missing");
                CaptureNavigationFrame($"nebula-detail-{theme}");
                ShowLibraryPage();
                Check(GamePage.Visibility == Visibility.Collapsed && LibraryPane.Visibility == Visibility.Visible,
                    $"{mode}: back navigation failed");
                await ShowGameDetailAsync(game, includeAccount: false);
                Check(GamePage.Visibility == Visibility.Collapsed, $"{mode}: stale refresh reopened the page");
            }
        }
    }
}
