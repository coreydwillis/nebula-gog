using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;

namespace Nebula;

public partial class MainWindow : Window
{
    private List<GameRecord> _allGames = new();
    private bool _signedIn;
    private string _activeFilter = "all";

    public MainWindow()
    {
        InitializeComponent();
        Loaded += async (_, _) => await RefreshAsync(sync: false);
    }

    private async Task RefreshAsync(bool sync)
    {
        try
        {
            StatusText.Text = sync ? "Syncing GOG library…" : "Loading library…";
            var auth = await NebulaBridge.RunAsync<AuthStatusResponse>("auth-status");
            _signedIn = auth.SignedIn;
            AuthButton.Content = _signedIn ? $"Sign Out ({auth.Username})" : "Sign In to GOG…";

            var lib = sync
                ? await NebulaBridge.RunAsync<LibraryResponse>("library", "--sync")
                : await NebulaBridge.RunAsync<LibraryResponse>("library");
            _allGames = lib.Games;
            ApplyFilter();
        }
        catch (Exception ex)
        {
            StatusText.Text = ex.Message;
        }
    }

    private void ApplyFilter()
    {
        var query = (SearchBox.Text ?? "").Trim().ToLowerInvariant();
        var filtered = _allGames.Where(g =>
        {
            if (_activeFilter == "hidden" && !g.Hidden) return false;
            if (_activeFilter != "hidden" && g.Hidden) return false;
            if (_activeFilter == "installed" && !g.Installed) return false;
            if (!string.IsNullOrEmpty(query))
            {
                var hay = $"{g.Title} {g.Category} {g.TagsText}".ToLowerInvariant();
                if (!hay.Contains(query)) return false;
            }
            return true;
        }).ToList();

        GamesGrid.ItemsSource = filtered;
        StatusText.Text = $"{filtered.Count} games";
    }

    private void FilterList_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (FilterList.SelectedItem is ListBoxItem item && item.Tag is string tag)
        {
            _activeFilter = tag;
            ApplyFilter();
        }
    }

    private void SearchBox_TextChanged(object sender, TextChangedEventArgs e) => ApplyFilter();

    private void GamesGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        PlayButton.IsEnabled = GamesGrid.SelectedItem is GameRecord g && g.Installed;
    }

    private async void PlayButton_Click(object sender, RoutedEventArgs e) => await LaunchSelectedAsync();

    private async void GamesGrid_MouseDoubleClick(object sender, MouseButtonEventArgs e) => await LaunchSelectedAsync();

    private async Task LaunchSelectedAsync()
    {
        if (GamesGrid.SelectedItem is not GameRecord g || !g.Installed)
            return;
        try
        {
            await NebulaBridge.RunAsync<Dictionary<string, int>>("launch", g.Key, g.InstallDir);
            StatusText.Text = $"Launching {g.Title}…";
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "Could Not Launch", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private async void SyncButton_Click(object sender, RoutedEventArgs e) => await RefreshAsync(sync: true);

    private async void AuthButton_Click(object sender, RoutedEventArgs e)
    {
        if (_signedIn)
        {
            await NebulaBridge.RunAsync<Dictionary<string, bool>>("sign-out");
            await RefreshAsync(sync: false);
            return;
        }
        try
        {
            var login = await NebulaBridge.RunAsync<LoginUrlResponse>("login-url");
            Process.Start(new ProcessStartInfo(login.Url) { UseShellExecute = true });
            var redirect = Microsoft.VisualBasic.Interaction.InputBox(
                "Sign in to GOG in your browser, then paste the full redirect URL (embed.gog.com/on_login_success?...) below:",
                "Sign In to GOG",
                ""
            );
            if (!string.IsNullOrWhiteSpace(redirect))
            {
                await NebulaBridge.RunAsync<Dictionary<string, string>>("exchange-code", redirect);
                await RefreshAsync(sync: true);
            }
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "Sign-In Failed", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }
}
