using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Nebula;

public partial class MainWindow
{
    private static GameDetailsResponse CreateDetailPreview() => new()
    {
        Store = new StoreMetaRecord { Summary = "Explore the game, watch trailers and browse screenshots before managing your installation and personal settings." },
        Achievements = [new AchievementRecord { Name = "First Steps", Description = "Complete the opening chapter." }],
        Stats = [new GameStatRecord { Name = "Chapters completed", Value = "1" }],
        Reviews = new ReviewsSummaryRecord { AverageRating = 4.5, ReviewCount = 12 },
        Builds = [new GalaxyBuildRecord { BuildId = "preview", DisplayLabel = "Version 1.0" }],
    };

    private static GameDlcsResponse CreateDlcPreview() => new()
    {
        AvailableLanguages = ["English", "French"],
        Dlcs = [new GameDlcRecord { Title = "Adventure Pack", SizeText = "1 GB" }],
    };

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

        var game = new GameRecord { Key = "test", Title = "Test Game", Category = "Adventure",
            ProductId = 1, Installed = true, WorksOnWindows = true, InstallDir = @"C:\Games\Preview", PlaytimeText = "1 hour" };
        _allGames = new List<GameRecord>
        {
            game, new GameRecord { Key = "test-2", Title = "Another Game", Installed = true }
        };
        foreach (var theme in new[] { "light", "dark" })
        {
            ApplyTheme(theme);
            Check(FilterList.Items.OfType<ListBoxItem>().Select(item => (string)item.Tag)
                .SequenceEqual(UiCatalog.LibraryNavigation.Select(item => item.Id)), "Library navigation order changed");
            Check(ViewModeButtons.Children.Count == UiCatalog.LibraryViews.Length, "Library view buttons missing");
            Check(ViewModeButtons.Children.OfType<Button>().Select(b => (string)b.Content)
                .SequenceEqual(UiCatalog.LibraryViews.Select(view => view.Label)), "Library view order changed");
            foreach (var mode in UiCatalog.LibraryViews.Select(view => view.Id))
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
                var sections = DetailPanel.Children.OfType<StackPanel>().ToList();
                Check(sections.Select(s => (string)s.Tag).SequenceEqual(UiCatalog.GameDetailSections), "Game detail section order changed");
                Check(sections.First(s => (string)s.Tag == "about").Visibility == Visibility.Visible, "Store content did not load");
                Check(sections.First(s => (string)s.Tag == "dlc").Visibility == Visibility.Visible, "DLC content did not load");
                Check(sections.First(s => (string)s.Tag == "achievements").Visibility == Visibility.Visible, "Achievement content did not load");
                CaptureNavigationFrame($"nebula-detail-{theme}");
                ShowLibraryPage();
                Check(GamePage.Visibility == Visibility.Collapsed && LibraryPane.Visibility == Visibility.Visible,
                    $"{mode}: back navigation failed");
                await ShowGameDetailAsync(game, includeAccount: false);
                Check(GamePage.Visibility == Visibility.Collapsed, $"{mode}: stale refresh reopened the page");
            }
        }
        // Exercise the real refresh handler with deliberately reversed response order.
        var delayed = new TaskCompletionSource<LibraryResponse>();
        var oldLoad = RefreshAsync(false, Task.FromResult(new AuthStatusResponse { SignedIn = true, UserId = "101" }), delayed.Task);
        await RefreshAsync(false, Task.FromResult(new AuthStatusResponse { SignedIn = true, UserId = "202" }),
            Task.FromResult(new LibraryResponse { Games = [new GameRecord { Key = "new-account", Title = "Current Account" }] }));
        delayed.SetResult(new LibraryResponse { Games = [new GameRecord { Key = "old-account", Title = "Previous Account" }] });
        await oldLoad;
        Check(_allGames.Count == 1 && _allGames[0].Key == "new-account", "Late library response replaced the current account");
    }
}
