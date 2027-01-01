using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Nebula;

public partial class MainWindow
{
    private static T PreviewFixture<T>(string key)
    {
        using var document = JsonDocument.Parse(UiCatalog.DetailPreviewJson);
        return document.RootElement.GetProperty(key).Deserialize<T>()
            ?? throw new InvalidOperationException($"Invalid preview fixture: {key}");
    }

    private static GameDetailsResponse CreateDetailPreview() => PreviewFixture<GameDetailsResponse>("details");
    private static GameDlcsResponse CreateDlcPreview() => PreviewFixture<GameDlcsResponse>("dlcs");

    private void CaptureNavigationFrame(string name)
    {
        var option = Environment.GetCommandLineArgs()
            .FirstOrDefault(arg => arg.StartsWith("--capture-ui=", StringComparison.OrdinalIgnoreCase));
        if (option is null || Content is not FrameworkElement windowRoot) return;
        FrameworkElement root = name.StartsWith("nebula-detail-", StringComparison.Ordinal) ? GamePageScroll : windowRoot;
        var folder = option["--capture-ui=".Length..].Trim('"');
        Directory.CreateDirectory(folder);
        bool detail = ReferenceEquals(root, GamePageScroll);
        double oldWidth = root.Width, oldHeight = root.Height;
        try
        {
            // CI desktops can be smaller than the shared preview viewport.
            // Arrange the scroll viewer directly before rendering its content.
            if (detail)
            {
                root.Width = 1040;
                root.Height = 900;
                root.Measure(new Size(1040, 900));
                root.Arrange(new Rect(0, 0, 1040, 900));
            }
            else root.UpdateLayout();
            int width = Math.Max(1, (int)Math.Ceiling(root.ActualWidth));
            int height = Math.Max(1, (int)Math.Ceiling(root.ActualHeight));
            var bitmap = new RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32);
            bitmap.Render(root);
            if (detail)
            {
                // ScrollViewer templates may leave transparent pixels in offscreen renders.
                var visual = new DrawingVisual();
                using (var drawing = visual.RenderOpen())
                {
                    var bounds = new Rect(0, 0, width, height);
                    drawing.DrawRectangle((Brush)FindResource("WindowBg"), null, bounds);
                    drawing.DrawImage(bitmap, bounds);
                }
                var composite = new RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32);
                composite.Render(visual);
                bitmap = composite;
            }
            var encoder = new PngBitmapEncoder();
            encoder.Frames.Add(BitmapFrame.Create(bitmap));
            using var stream = File.Create(Path.Combine(folder, name + ".png"));
            encoder.Save(stream);
        }
        finally
        {
            root.Width = oldWidth;
            root.Height = oldHeight;
            root.InvalidateMeasure();
        }
    }

    private sealed class RangeTestHandler : System.Net.Http.HttpMessageHandler
    {
        internal readonly List<(string? Range, string? Authorization)> Requests = new();
        protected override Task<System.Net.Http.HttpResponseMessage> SendAsync(
            System.Net.Http.HttpRequestMessage request, CancellationToken cancellationToken)
        {
            Requests.Add((request.Headers.Range?.ToString(), request.Headers.Authorization?.ToString()));
            var status = Requests.Count == 1
                ? System.Net.HttpStatusCode.RequestedRangeNotSatisfiable
                : System.Net.HttpStatusCode.OK;
            return Task.FromResult(new System.Net.Http.HttpResponseMessage(status) { RequestMessage = request });
        }
    }

    private static async Task TestRangeRetryAsync()
    {
        using var handler = new RangeTestHandler();
        using var client = new System.Net.Http.HttpClient(handler);
        var opened = await DownloadTransport.OpenAsync(client, "https://example.com/setup.exe", "Bearer test", 123, CancellationToken.None);
        using var response = opened.Response;
        if (opened.Offset != 0 || response.StatusCode != System.Net.HttpStatusCode.OK ||
            handler.Requests.Count != 2 || handler.Requests[0].Range != "bytes=123-" ||
            handler.Requests[1].Range is not null || handler.Requests.Any(r => r.Authorization != "Bearer test"))
            throw new InvalidOperationException("Stale download range was not retried safely");
    }

    // Exercises the real WPF page transitions without contacting GOG or changing user data.
    private async Task RunNavigationTestAsync()
    {
        static void Check(bool condition, string message)
        {
            if (!condition) throw new InvalidOperationException(message);
        }

        await TestRangeRetryAsync();
        Check(DownloadFilename.Safe("folder%2Fsetup.exe", "fallback.bin") == "setup.exe", "Download basename changed");
        foreach (var unsafeName in new[] { "CON.txt", "LPT¹.zip", "game.exe:stream", "bad%00name", "..", "file." })
            Check(DownloadFilename.Safe(unsafeName, "fallback.bin") == "fallback.bin", "Unsafe download name accepted");
        Width = 1300;
        Height = 960;
        UpdateLayout();
        var game = PreviewFixture<GameRecord>("game");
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
