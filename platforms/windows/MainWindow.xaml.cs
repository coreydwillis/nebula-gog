using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

namespace Nebula;

public partial class MainWindow : Window
{
    private List<GameRecord> _allGames = new();
    private List<string> _knownTags = new();
    private List<SavedViewRecord> _savedViews = new();
    private List<AccountRecord> _accounts = new();
    private bool _signedIn;
    private bool _dismissedOnboarding;
    private bool _autoFetchBonus;
    private bool _autoCloudSync = true;
    private bool _enableNotifications = true;
    private string _activeFilter = "all";
    private SavedViewRecord? _activeSavedView;
    private string? _selectedTagFilter;
    private string _viewMode = "grid";
    private readonly Dictionary<string, Button> _viewButtons = new();
    private string _sortBy = "installed";
    private bool _displayLoaded;
    private GameRecord? _selectedGame;
    private int _detailRevision;
    private int _libraryRevision;
    private string _activeAccountId = "";
    private string _updateReleaseUrl = "";
    private readonly List<(Border Card, Border ImgBox)> _gridCardRefs = new();
    private readonly List<Border> _mosaicTileRefs = new();
    private CancellationTokenSource? _thumbSaveCts;
    private HashSet<string> _detailsColumns = new(StringComparer.OrdinalIgnoreCase) { "genre", "platform", "status" };
    private string _theme = "system";

    public MainWindow()
    {
        InitializeComponent();
        var navigationIcons = new Dictionary<string, string>
        {
            ["all"] = "\uE80A", ["recent"] = "\uE823", ["installed"] = "\uE73E",
            ["linux"] = "\uE7F8", ["mac"] = "\uE7F8", ["windows"] = "\uE7F4", ["hidden"] = "\uE7B3"
        };
        foreach (var (id, label) in UiCatalog.LibraryNavigation)
        {
            var row = new StackPanel { Orientation = Orientation.Horizontal };
            row.Children.Add(new TextBlock { FontFamily = new FontFamily("Segoe MDL2 Assets"),
                Text = navigationIcons.GetValueOrDefault(id, "\uE80A"), FontSize = 13,
                VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 10, 0), Opacity = 0.85 });
            row.Children.Add(new TextBlock { Text = label, VerticalAlignment = VerticalAlignment.Center });
            FilterList.Items.Add(new ListBoxItem { Tag = id, Content = row });
        }
        FilterList.SelectedIndex = 0;
        foreach (var (id, label) in UiCatalog.LibraryViews)
        {
            var button = new Button { Content = label, Style = (Style)FindResource("SegmentedButtonStyle") };
            button.Click += (_, _) => SetViewMode(id);
            _viewButtons[id] = button;
            ViewModeButtons.Children.Add(button);
        }
        ApplyTheme("system");
        UpdateViewModeButtons();
        Loaded += async (_, _) =>
        {
            if (App.IsNavigationTest)
            {
                try
                {
                    await RunNavigationTestAsync();
                    Application.Current.Shutdown(0);
                }
                catch (Exception ex)
                {
                    Console.Error.WriteLine(ex);
                    Application.Current.Shutdown(1);
                }
                return;
            }
            await RefreshAsync(sync: false);
            if (App.IsSmokeTest)
            {
                Application.Current.Shutdown(0);
                return;
            }
            await CheckForUpdateAsync(silent: true);
            await AutoSetupCometAsync();
        };
    }

    private void UpdateViewModeButtons()
    {
        if (_viewButtons.Count == 0)
            return;
        var accentBg = (Brush)FindResource("AccentBrush");
        var accentFg = (Brush)FindResource("AccentFgBrush");
        var textPrimary = (Brush)FindResource("TextPrimary");
        void StyleBtn(Button btn, bool active)
        {
            btn.Background = active ? accentBg : Brushes.Transparent;
            btn.Foreground = active ? accentFg : textPrimary;
            btn.FontWeight = active ? FontWeights.SemiBold : FontWeights.Normal;
        }
        foreach (var (id, button) in _viewButtons)
            StyleBtn(button, _viewMode == id);
    }

    private Border MakeSectionCard(string heading, UIElement content)
    {
        var section = new StackPanel();
        if (!string.IsNullOrEmpty(heading))
            section.Children.Add(new TextBlock { Text = heading, FontWeight = FontWeights.SemiBold,
                FontSize = 14, Margin = new Thickness(0, 0, 0, 12) });
        section.Children.Add(new Border
        {
            Background = (Brush)FindResource("CardBg"),
            BorderBrush = (Brush)FindResource("CardBorder"),
            BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(12),
            Padding = new Thickness(16), Child = content,
        });
        return new Border { Margin = new Thickness(0, 0, 0, UiCatalog.SectionSpacing), Child = section };
    }

    private Grid MakePlaceholderTextBox(TextBox box, string placeholder)
    {
        var grid = new Grid();
        var ph = new TextBlock
        {
            Text = placeholder,
            Foreground = (Brush)FindResource("TextMuted"),
            VerticalAlignment = VerticalAlignment.Center,
            Margin = new Thickness(8, 0, 8, 0),
            IsHitTestVisible = false,
            Visibility = string.IsNullOrEmpty(box.Text) ? Visibility.Visible : Visibility.Collapsed,
        };
        box.TextChanged += (_, _) => ph.Visibility = string.IsNullOrEmpty(box.Text) ? Visibility.Visible : Visibility.Collapsed;
        grid.Children.Add(box);
        grid.Children.Add(ph);
        return grid;
    }

    private void StyleDialog(Window dlg)
    {
        dlg.Background = (Brush)FindResource("WindowBg");
        dlg.Foreground = (Brush)FindResource("TextPrimary");
        bool dark = _theme == "dark" || (_theme == "system" && IsWindowsDarkMode());
        dlg.SourceInitialized += (_, _) => StyleWindowHandle(dlg, dark);
    }

    private void MainMenu_Click(object sender, RoutedEventArgs e)
    {
        var menu = new ContextMenu { PlacementTarget = MainMenuButton };
        void Add(string label, Action action)
        {
            var item = new MenuItem { Header = label };
            item.Click += (_, _) => action();
            menu.Items.Add(item);
        }
        Add("Install Local File…", () =>
        {
            var picker = new OpenFileDialog
            {
                Title = "Choose a GOG Windows Installer",
                Filter = "Windows installers (*.exe)|*.exe",
                CheckFileExists = true
            };
            if (picker.ShowDialog(this) == true)
                LaunchDownloadedInstallerAndRefresh(picker.FileName, Path.GetFileNameWithoutExtension(picker.FileName));
        });
        if (_signedIn)
        {
            if (_accounts.Count > 1)
            {
                var accounts = new MenuItem { Header = "Switch Account" };
                foreach (var account in _accounts)
                {
                    var item = new MenuItem { Header = account.Username, IsChecked = account.Active };
                    item.IsEnabled = !account.Active;
                    item.Click += async (_, _) =>
                    {
                        try
                        {
                            await NebulaBridge.RunAsync<Dictionary<string, object>>("account-switch", account.UserId);
                            ShowLibraryPage();
                            await RefreshAsync(sync: true);
                        }
                        catch (Exception ex) { StatusText.Text = ex.Message; }
                    };
                    accounts.Items.Add(item);
                }
                menu.Items.Add(accounts);
            }
            Add("Add Another GOG Account…", () => { _ = SignInNewAccountAsync(); });
            Add("Sign Out", () => AuthButton_Click(this, new RoutedEventArgs()));
            Add("GOG Friends…", () => FriendsButton_Click(this, new RoutedEventArgs()));
            Add("Bulk Offline Backup…", OpenBulkBackupWindow);
            Add("Sync GOG Library", () => { _ = RefreshAsync(sync: true); });
        }
        else
            Add("Sign In to GOG…", () => { _ = SignInNewAccountAsync(); });
        menu.Items.Add(new Separator());
        Add("Downloads", () => DownloadsButton_Click(this, new RoutedEventArgs()));
        Add("Preferences…", () => PreferencesButton_Click(this, new RoutedEventArgs()));
        Add("Check for Updates", () => { _ = CheckForUpdateAsync(silent: false); });
        menu.IsOpen = true;
    }

    private async Task AutoSetupCometAsync()
    {
        if (!_signedIn) return;
        try
        {
            var st = await NebulaBridge.RunAsync<CometStatusResponse>("comet-status");
            if (st.Enabled && !st.Installed)
                await NebulaBridge.RunAsync<Dictionary<string, object>>("comet-install");
        }
        catch { }
    }

    private async Task RefreshAsync(bool sync, Task<AuthStatusResponse>? authentication = null,
        Task<LibraryResponse>? library = null)
    {
        int revision = ++_libraryRevision;
        try
        {
            StatusText.Text = sync ? "Syncing GOG library…" : "Loading library…";
            var auth = authentication is null
                ? await NebulaBridge.RunAsync<AuthStatusResponse>("auth-status") : await authentication;
            if (revision != _libraryRevision) return;
            var accountId = !auth.SignedIn ? "" : !string.IsNullOrEmpty(auth.UserId)
                ? "id:" + auth.UserId : !string.IsNullOrEmpty(auth.Username)
                ? "name:" + auth.Username : "unidentified:" + revision;
            if (_activeAccountId != accountId)
            {
                _activeAccountId = accountId;
                _sidebarFriends.Clear();
                SidebarFriendsList.ItemsSource = null;
                SidebarInvitesPanel.Children.Clear();
                _dockedChatFriend = null;
                DockedChatHistory.Text = "";
                DockedChatInput.Text = "";
                DockedChatPanel.Visibility = Visibility.Collapsed;
                DockedChatSplitter.Visibility = Visibility.Collapsed;
                ChatColumn.Width = new GridLength(0);
            }
            _signedIn = auth.SignedIn;
            _accounts = auth.Accounts;
            AuthButton.Content = _signedIn ? $"Sign Out ({auth.Username})" : "Sign In to GOG…";

            var lib = library is not null ? await library : sync
                ? await NebulaBridge.RunAsync<LibraryResponse>("library", "--sync")
                : await NebulaBridge.RunAsync<LibraryResponse>("library");
            if (revision != _libraryRevision) return;
            _allGames = lib.Games;
            _knownTags = lib.KnownTags;
            _savedViews = lib.SavedViews;
            if (lib.Config is not null)
            {
                _autoFetchBonus = lib.Config.AutoFetchBonusContent;
                _autoCloudSync = lib.Config.AutoCloudSync;
                _enableNotifications = lib.Config.EnableNotifications;
                _theme = string.IsNullOrEmpty(lib.Config.Theme) ? "system" : lib.Config.Theme;
                ApplyTheme(_theme);
                if (!_displayLoaded)
                {
                    _viewMode = ValidViewMode(lib.Config.ViewMode);
                    _sortBy = lib.Config.SortBy;
                    _displayLoaded = true;
                    UpdateViewModeButtons();
                }
                ThumbSlider.Value = Math.Clamp(lib.Config.GridThumbSize, 120, 360);
                ThumbSizeLabel.Text = $"{(int)Math.Round(ThumbSlider.Value)} px";
                if (lib.Config.DetailsColumns is not null)
                    _detailsColumns = new HashSet<string>(lib.Config.DetailsColumns, StringComparer.OrdinalIgnoreCase);
                ApplyDetailsColumnsVisibility();
            }
            SavedViewsList.ItemsSource = _savedViews;
            RebuildTagFilterBar();

            bool showOnboarding = !_signedIn && _allGames.Count == 0 && !_dismissedOnboarding;
            OnboardingOverlay.Visibility = showOnboarding ? Visibility.Visible : Visibility.Collapsed;
            MainShell.Visibility = showOnboarding ? Visibility.Collapsed : Visibility.Visible;

            ApplyFilter();
            if (_signedIn && !App.IsNavigationTest)
                _ = RefreshSidebarFriendsAsync();
            else
            {
                FriendsPopupBtn.Visibility = Visibility.Collapsed;
                FriendsDrawer.Visibility = Visibility.Collapsed;
            }
            if (_selectedGame is not null)
            {
                var refreshed = _allGames.FirstOrDefault(g => g.Key == _selectedGame.Key);
                if (refreshed is not null)
                    await ShowGameDetailAsync(refreshed, includeAccount: false);
                else
                    ShowLibraryPage();
            }
        }
        catch (Exception ex)
        {
            if (revision == _libraryRevision) StatusText.Text = ex.Message;
        }
    }

    private List<FriendRecord> _sidebarFriends = new();
    private FriendRecord? _dockedChatFriend;

    private async Task RefreshSidebarFriendsAsync()
    {
        int revision = _libraryRevision;
        try
        {
            FriendsPopupBtn.Visibility = Visibility.Visible;
            var res = await NebulaBridge.RunAsync<FriendsResponse>("friends");
            if (revision != _libraryRevision) return;
            var invs = await NebulaBridge.RunAsync<FriendInvitationsResponse>("friend-invitations");
            if (revision != _libraryRevision) return;
            _sidebarFriends = res.Friends.Take(30).ToList();
            int online = res.Friends.Count(f => f.Status == "online" || !string.IsNullOrEmpty(f.GameTitle));
            FriendsPopupBtn.Content = res.Friends.Count > 0 ? $"Friends ({online} online) ▲" : "Friends ▲";
            SidebarFriendsList.ItemsSource = _sidebarFriends.Select(f =>
                string.IsNullOrEmpty(f.GameTitle) ? $"{f.Username} ({f.Status})" : $"{f.Username} • {f.GameTitle}"
            ).ToList();
            SidebarInvitesPanel.Children.Clear();
            foreach (var inv in invs.Invitations.Where(i => i.Direction == "incoming").Take(3))
            {
                var iv = inv;
                var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 3) };
                row.Children.Add(new TextBlock { Text = iv.Username, FontSize = 11, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 6, 0) });
                var acc = new Button { Content = "✓", Padding = new Thickness(4, 0, 4, 0), Margin = new Thickness(0, 0, 3, 0) };
                acc.Click += async (_, _) => { await NebulaBridge.RunAsync<ActionResultResponse>("friend-action", "accept", iv.UserId); await RefreshSidebarFriendsAsync(); };
                var dec = new Button { Content = "✕", Padding = new Thickness(4, 0, 4, 0) };
                dec.Click += async (_, _) => { await NebulaBridge.RunAsync<ActionResultResponse>("friend-action", "decline", iv.UserId); await RefreshSidebarFriendsAsync(); };
                row.Children.Add(acc);
                row.Children.Add(dec);
                SidebarInvitesPanel.Children.Add(row);
            }
        }
        catch { }
    }

    private async void RefreshSidebarFriends_Click(object sender, RoutedEventArgs e)
    {
        await RefreshSidebarFriendsAsync();
    }

    private async void SidebarStatusCombo_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!_signedIn || SidebarStatusCombo?.SelectedItem is not ComboBoxItem item || item.Tag is not string st)
            return;
        try { await NebulaBridge.RunAsync<ActionResultResponse>("set-status", st); }
        catch { }
    }

    private void FriendsPopupBtn_Click(object sender, RoutedEventArgs e)
    {
        bool open = FriendsDrawer.Visibility != Visibility.Visible;
        FriendsDrawer.Visibility = open ? Visibility.Visible : Visibility.Collapsed;
        int online = _sidebarFriends.Count(f => f.Status == "online" || !string.IsNullOrEmpty(f.GameTitle));
        string baseLbl = _sidebarFriends.Count > 0 ? $"Friends ({online} online)" : "Friends";
        FriendsPopupBtn.Content = open ? $"{baseLbl} ▼" : $"{baseLbl} ▲";
    }

    private async void SidebarFriendsList_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (SidebarFriendsList.SelectedIndex >= 0 && SidebarFriendsList.SelectedIndex < _sidebarFriends.Count)
        {
            var friend = _sidebarFriends[SidebarFriendsList.SelectedIndex];
            SidebarFriendsList.SelectedIndex = -1;
            await OpenDockedChatAsync(friend);
        }
    }

    private async Task OpenDockedChatAsync(FriendRecord friend)
    {
        _dockedChatFriend = friend;
        DockedChatTitle.Text = friend.Username;
        DockedChatSub.Text = string.IsNullOrEmpty(friend.GameTitle) ? friend.Status : $"Playing {friend.GameTitle}";
        DockedChatHistory.Text = "Loading messages…";
        ChatColumn.Width = new GridLength(310);
        DockedChatSplitter.Visibility = Visibility.Visible;
        DockedChatPanel.Visibility = Visibility.Visible;
        await ReloadDockedChatAsync();
    }

    private async Task ReloadDockedChatAsync()
    {
        if (_dockedChatFriend is null) return;
        var friend = _dockedChatFriend;
        int revision = _libraryRevision;
        try
        {
            var hist = await NebulaBridge.RunAsync<ChatHistoryResponse>("chat-history", friend.UserId, "--friend-name", friend.Username);
            if (revision != _libraryRevision || _dockedChatFriend?.UserId != friend.UserId) return;
            DockedChatHistory.Text = hist.Messages.Count == 0
                ? "No messages yet. Say hello!"
                : string.Join(Environment.NewLine + Environment.NewLine, hist.Messages.Select(m => $"{m.SenderName}: {m.Body}"));
            DockedChatHistory.ScrollToEnd();
        }
        catch (Exception ex) { if (revision == _libraryRevision && _dockedChatFriend?.UserId == friend.UserId) DockedChatHistory.Text = ex.Message; }
    }

    private async void RefreshDockedChat_Click(object sender, RoutedEventArgs e) => await ReloadDockedChatAsync();

    private void CloseDockedChat_Click(object sender, RoutedEventArgs e)
    {
        _dockedChatFriend = null;
        DockedChatPanel.Visibility = Visibility.Collapsed;
        DockedChatSplitter.Visibility = Visibility.Collapsed;
        ChatColumn.Width = new GridLength(0);
    }

    private async void InviteDockedChat_Click(object sender, RoutedEventArgs e)
    {
        if (_dockedChatFriend is null) return;
        if (_selectedGame is null || _selectedGame.ProductId <= 0)
        {
            StatusText.Text = "Select a GOG game first to invite your friend.";
            return;
        }
        try
        {
            var res = await NebulaBridge.RunAsync<ActionResultResponse>("send-game-invite", _dockedChatFriend.UserId, _selectedGame.ProductId.ToString());
            StatusText.Text = res.Ok ? $"Invited {_dockedChatFriend.Username} to {_selectedGame.Title}." : res.Message;
            if (res.Ok) await ReloadDockedChatAsync();
        }
        catch (Exception ex) { StatusText.Text = ex.Message; }
    }

    private async void BlockDockedChat_Click(object sender, RoutedEventArgs e)
    {
        if (_dockedChatFriend is null) return;
        try
        {
            var res = await NebulaBridge.RunAsync<ActionResultResponse>("block-user", _dockedChatFriend.UserId);
            StatusText.Text = res.Message;
            if (res.Ok)
            {
                CloseDockedChat_Click(sender, e);
                await RefreshSidebarFriendsAsync();
            }
        }
        catch (Exception ex) { StatusText.Text = ex.Message; }
    }

    private async void SendDockedChat_Click(object sender, RoutedEventArgs e)
    {
        if (_dockedChatFriend is null || string.IsNullOrWhiteSpace(DockedChatInput.Text)) return;
        var msg = DockedChatInput.Text.Trim();
        DockedChatInput.Text = "";
        try
        {
            await NebulaBridge.RunAsync<ActionResultResponse>("chat-send", _dockedChatFriend.UserId, msg);
            await ReloadDockedChatAsync();
        }
        catch (Exception ex) { StatusText.Text = ex.Message; }
    }

    private void DockedChatInput_KeyDown(object sender, System.Windows.Input.KeyEventArgs e)
    {
        if (e.Key == System.Windows.Input.Key.Enter)
            SendDockedChat_Click(sender, e);
    }

    private async Task CheckForUpdateAsync(bool silent)
    {
        try
        {
            var upd = await NebulaBridge.RunAsync<UpdateCheckResponse>("check-update");
            if (upd.UpdateAvailable)
            {
                _updateReleaseUrl = upd.ReleaseUrl;
                UpdateBannerText.Text = $"Nebula {upd.Latest} is available.";
                UpdateBanner.Visibility = Visibility.Visible;
            }
            else if (!silent)
            {
                MessageBox.Show("You are running the latest version of Nebula.", "Up to Date", MessageBoxButton.OK, MessageBoxImage.Information);
            }
        }
        catch { }
    }

    private void RebuildTagFilterBar()
    {
        TagFilterBar.Children.Clear();
        if (_knownTags.Count == 0) return;

        var allBtn = new Button { Content = "All Tags", Padding = new Thickness(8, 2, 8, 2), Margin = new Thickness(0, 0, 4, 4) };
        allBtn.Click += (_, _) => { _selectedTagFilter = null; ApplyFilter(); };
        TagFilterBar.Children.Add(allBtn);

        foreach (var tag in _knownTags)
        {
            var t = tag;
            var btn = new Button { Content = t, Padding = new Thickness(8, 2, 8, 2), Margin = new Thickness(0, 0, 4, 4) };
            btn.Click += (_, _) => { _selectedTagFilter = _selectedTagFilter == t ? null : t; ApplyFilter(); };
            TagFilterBar.Children.Add(btn);
        }
    }

    private bool _sidebarManuallyHidden;

    private void Window_SizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (SidebarColumn is null || SidebarPane is null) return;
        bool narrow = ActualWidth < 820;
        bool show = !narrow && !_sidebarManuallyHidden;
        SidebarColumn.Width = show ? new GridLength(228) : new GridLength(0);
        SidebarPane.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
    }

    private void SidebarToggleBtn_Click(object sender, RoutedEventArgs e)
    {
        if (SidebarColumn is null || SidebarPane is null) return;
        bool currentlyVisible = SidebarPane.Visibility == Visibility.Visible && SidebarColumn.Width.Value > 0;
        bool show = !currentlyVisible;
        _sidebarManuallyHidden = !show;
        SidebarColumn.Width = show ? new GridLength(228) : new GridLength(0);
        SidebarPane.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
    }

    private void GamesGridScroll_SizeChanged(object sender, SizeChangedEventArgs e) => UpdateDynamicGridLayout();

    private void UpdateDynamicGridLayout()
    {
        if (GamesWrapPanel is null || GamesGridScroll is null || ThumbSlider is null) return;
        if (_viewMode != "grid" && _viewMode != "mosaic") return;

        double availW = GamesGridScroll.ViewportWidth > 0
            ? GamesGridScroll.ViewportWidth
            : Math.Max(360, GamesGridScroll.ActualWidth - 18);
        if (availW <= 40) return;

        double targetW = Math.Clamp(ThumbSlider.Value, 140, 340);
        double gap = _viewMode == "mosaic" ? 8.0 : 12.0;
        int cols = Math.Max(1, (int)Math.Floor((availW + gap) / (targetW + gap)));
        if (GamesWrapPanel.Columns != cols)
            GamesWrapPanel.Columns = cols;

        double cellW = Math.Max(110, (availW - gap * cols) / cols);
        double artW = _viewMode == "grid" ? Math.Max(100, cellW - 14) : cellW;
        double artH = Math.Round(artW * 9.0 / 16.0);

        if (_viewMode == "grid")
        {
            foreach (var (_, imgBox) in _gridCardRefs)
                imgBox.Height = artH;
        }
        else if (_viewMode == "mosaic")
        {
            foreach (var tile in _mosaicTileRefs)
                tile.Height = artH;
        }
    }

    private void ApplyFilter()
    {
        if (SearchBox is null || GamesDataGrid is null || StatusText is null ||
            ThumbSliderBox is null || DetailsColumnsBtn is null || GamesGridScroll is null ||
            GamesListBox is null || EmptyStatePanel is null || EmptyTitleText is null ||
            EmptyDescText is null || GamesWrapPanel is null || ThumbSlider is null)
            return;
        if (SectionTitleText is not null)
        {
            SectionTitleText.Text = _activeSavedView is not null
                ? _activeSavedView.Name
                : UiCatalog.LibraryNavigation.FirstOrDefault(view => view.Id == _activeFilter).Label ?? "All Games";
        }
        var query = (SearchBox.Text ?? "").Trim().ToLowerInvariant();
        string filter = _activeSavedView?.BaseFilter ?? _activeFilter;
        var filtered = _allGames.Where(g =>
        {
            if (_activeSavedView is not null)
            {
                if (_activeSavedView.Tags.Count > 0)
                {
                    bool Matches(string tag) => g.Tags.Contains(tag, StringComparer.OrdinalIgnoreCase);
                    if (_activeSavedView.MatchAllTags
                        ? !_activeSavedView.Tags.All(Matches)
                        : !_activeSavedView.Tags.Any(Matches)) return false;
                }
            }
            if (filter == "installed" && !g.Installed) return false;
            if (filter == "recent" && g.LastPlayed <= 0) return false;
            if (filter == "linux" && !g.WorksOnLinux) return false;
            if (filter == "mac" && !g.WorksOnMac) return false;
            if (filter == "windows" && !g.WorksOnWindows) return false;
            if (filter == "hidden" ? !g.Hidden : g.Hidden) return false;
            if (!string.IsNullOrEmpty(_selectedTagFilter) && !g.Tags.Any(t => t.Equals(_selectedTagFilter, StringComparison.OrdinalIgnoreCase)))
                return false;
            if (!string.IsNullOrEmpty(query))
            {
                var hay = $"{g.Title} {g.Category} {g.TagsText}".ToLowerInvariant();
                if (!hay.Contains(query)) return false;
            }
            return true;
        }).ToList();

        var byTitle = StringComparer.CurrentCultureIgnoreCase;
        filtered = filter == "recent" || _sortBy == "recent"
            ? filtered.OrderByDescending(g => g.LastPlayed).ThenBy(g => g.Title, byTitle).ToList()
            : _sortBy switch
            {
                "rating" => filtered.OrderByDescending(g => g.Rating).ThenBy(g => g.Title, byTitle).ToList(),
                "title_asc" => filtered.OrderBy(g => g.Title, byTitle).ToList(),
                "title_desc" => filtered.OrderByDescending(g => g.Title, byTitle).ToList(),
                "linux_first" => filtered.OrderByDescending(g => g.WorksOnLinux).ThenByDescending(g => g.Installed).ThenBy(g => g.Title, byTitle).ToList(),
                _ => filtered.OrderByDescending(g => g.Installed).ThenBy(g => g.Title, byTitle).ToList()
            };
        StatusText.Text = $"{filtered.Count} {(filtered.Count == 1 ? "game" : "games")}";
        ThumbSliderBox.Visibility = (filtered.Count > 0 && (_viewMode == "grid" || _viewMode == "mosaic")) ? Visibility.Visible : Visibility.Collapsed;
        DetailsColumnsBtn.Visibility = (filtered.Count > 0 && _viewMode == "details") ? Visibility.Visible : Visibility.Collapsed;
        if (SubToolbar is not null)
        {
            bool anySub = ThumbSliderBox.Visibility == Visibility.Visible
                || DetailsColumnsBtn.Visibility == Visibility.Visible
                || (TagFilterBar is not null && TagFilterBar.Children.Count > 0);
            SubToolbar.Visibility = anySub ? Visibility.Visible : Visibility.Collapsed;
        }

        if (filtered.Count == 0)
        {
            GamesGridScroll.Visibility = Visibility.Collapsed;
            GamesListBox.Visibility = Visibility.Collapsed;
            GamesDataGrid.Visibility = Visibility.Collapsed;
            EmptyStatePanel.Visibility = Visibility.Visible;
            UpdateEmptyText(query);
            return;
        }

        EmptyStatePanel.Visibility = Visibility.Collapsed;
        GamesGridScroll.Visibility = (_viewMode == "grid" || _viewMode == "mosaic") ? Visibility.Visible : Visibility.Collapsed;
        GamesListBox.Visibility = _viewMode == "list" ? Visibility.Visible : Visibility.Collapsed;
        GamesDataGrid.Visibility = _viewMode == "details" ? Visibility.Visible : Visibility.Collapsed;

        if (_viewMode == "grid")
            RenderGrid(filtered);
        else if (_viewMode == "mosaic")
            RenderMosaic(filtered);
        else if (_viewMode == "list")
            GamesListBox.ItemsSource = filtered;
        else
            GamesDataGrid.ItemsSource = filtered;
    }

    private void UpdateEmptyText(string query)
    {
        if (!string.IsNullOrEmpty(query) || !string.IsNullOrEmpty(_selectedTagFilter))
        {
            EmptyTitleText.Text = "No Matching Games";
            EmptyDescText.Text = "Try clearing your search or tag filter.";
        }
        else if (_activeFilter == "hidden")
        {
            EmptyTitleText.Text = "No Hidden Games";
            EmptyDescText.Text = "Games you hide from their detail page will appear here.";
        }
        else if (_activeFilter == "recent")
        {
            EmptyTitleText.Text = "No Recently Played Games";
            EmptyDescText.Text = "Games you launch in Nebula will appear here.";
        }
        else if (_activeFilter == "installed")
        {
            EmptyTitleText.Text = "No Installed Games";
            EmptyDescText.Text = "Install a game from your GOG library to see it here.";
        }
        else
        {
            EmptyTitleText.Text = _signedIn ? "No Games Here" : "No Games Yet";
            EmptyDescText.Text = _signedIn ? "Click Sync GOG Library to refresh your games." : "Sign in to GOG to browse your library.";
        }
    }

    private void RenderGrid(List<GameRecord> games)
    {
        GamesWrapPanel.Children.Clear();
        _gridCardRefs.Clear();
        double artW = Math.Max(140, ThumbSlider.Value);
        double artH = Math.Round(artW * 9.0 / 16.0);
        foreach (var game in games)
        {
            var g = game;
            var card = new Border
            {
                Focusable = true,
                HorizontalAlignment = HorizontalAlignment.Stretch,
                Margin = new Thickness(0, 0, 12, 12),
                Padding = new Thickness(7),
                CornerRadius = new CornerRadius(10),
                Background = (Brush)FindResource("CardBg"),
                BorderBrush = _selectedGame?.Key == g.Key ? (Brush)FindResource("AccentBrush") : (Brush)FindResource("CardBorder"),
                BorderThickness = new Thickness(_selectedGame?.Key == g.Key ? 2 : 1),
                Cursor = Cursors.Hand,
                Tag = g.Key,
            };
            card.MouseEnter += (_, _) =>
            {
                if (_selectedGame?.Key != g.Key)
                    card.BorderBrush = (Brush)FindResource("AccentBrush");
            };
            card.MouseLeave += (_, _) =>
            {
                if (_selectedGame?.Key != g.Key)
                    card.BorderBrush = (Brush)FindResource("CardBorder");
            };
            var sp = new StackPanel();
            var imgBox = new Border
            {
                HorizontalAlignment = HorizontalAlignment.Stretch,
                Height = artH,
                ClipToBounds = true,
                Background = (Brush)FindResource("DividerBrush"),
                CornerRadius = new CornerRadius(7),
                Margin = new Thickness(0, 0, 0, 7),
            };
            if (!string.IsNullOrEmpty(g.CoverUrl) && Uri.TryCreate(g.CoverUrl, UriKind.Absolute, out var uri))
            {
                var img = new Image { Source = new BitmapImage(uri), Stretch = Stretch.UniformToFill };
                RenderOptions.SetBitmapScalingMode(img, BitmapScalingMode.HighQuality);
                imgBox.Child = img;
            }
            sp.Children.Add(imgBox);
            sp.Children.Add(new TextBlock { Text = g.Title, FontWeight = FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis });

            var metaParts = new List<string>();
            if (!string.IsNullOrEmpty(g.Category)) metaParts.Add(g.Category);
            if (!string.IsNullOrEmpty(g.PlaytimeText)) metaParts.Add(g.PlaytimeText);
            if (g.Rating > 0) metaParts.Add(new string('★', g.Rating));
            if (g.Installed && !string.IsNullOrEmpty(g.Version)) metaParts.Add($"v{g.Version}");
            sp.Children.Add(new TextBlock
            {
                Text = metaParts.Count > 0 ? string.Join(" • ", metaParts) : "GOG Library",
                FontSize = 11,
                Foreground = (Brush)FindResource("TextMuted"),
                TextTrimming = TextTrimming.CharacterEllipsis,
                Margin = new Thickness(0, 1, 0, 5),
            });

            var footer = new DockPanel { LastChildFill = false };
            if (g.Installed && !string.IsNullOrEmpty(g.InstallDir))
            {
                var playBtn = new Button
                {
                    Content = "▶",
                    Padding = new Thickness(7, 1, 7, 1),
                    FontSize = 10,
                    ToolTip = $"Play {g.Title}",
                };
                DockPanel.SetDock(playBtn, Dock.Right);
                playBtn.Click += async (s, ev) =>
                {
                    ev.Handled = true;
                    await LaunchGameAsync(g);
                };
                footer.Children.Add(playBtn);
            }
            var pills = new WrapPanel();
            if (g.Installed)
            {
                pills.Children.Add(new Border
                {
                    CornerRadius = new CornerRadius(999),
                    Padding = new Thickness(6, 1, 6, 1),
                    Margin = new Thickness(0, 0, 4, 0),
                    Background = new SolidColorBrush(Color.FromRgb(220, 245, 229)),
                    Child = new TextBlock { Text = "Installed", FontSize = 10, FontWeight = FontWeights.SemiBold, Foreground = new SolidColorBrush(Color.FromRgb(24, 128, 66)) },
                });
            }
            foreach (var tag in g.Tags.Take(2))
            {
                pills.Children.Add(new Border
                {
                    CornerRadius = new CornerRadius(999),
                    Padding = new Thickness(6, 1, 6, 1),
                    Margin = new Thickness(0, 0, 4, 0),
                    Background = new SolidColorBrush(Color.FromRgb(230, 240, 255)),
                    Child = new TextBlock { Text = tag, FontSize = 10, Foreground = new SolidColorBrush(Color.FromRgb(30, 95, 195)) },
                });
            }
            footer.Children.Add(pills);
            sp.Children.Add(footer);

            card.Child = sp;
            System.Windows.Automation.AutomationProperties.SetName(card, g.Title);
            card.KeyDown += async (_, e) =>
            {
                if (e.Key == Key.Enter || e.Key == Key.Space)
                {
                    e.Handled = true;
                    await OpenGamePageAsync(g);
                }
            };
            card.MouseLeftButtonUp += async (_, _) =>
            {
                UpdateCardSelectionHighlight(g.Key);
                await OpenGamePageAsync(g);
            };
            _gridCardRefs.Add((card, imgBox));
            GamesWrapPanel.Children.Add(card);
        }
        UpdateDynamicGridLayout();
    }

    private void UpdateCardSelectionHighlight(string selectedKey)
    {
        var accent = (Brush)FindResource("AccentBrush");
        var normal = (Brush)FindResource("CardBorder");
        foreach (var (card, _) in _gridCardRefs)
        {
            bool sel = string.Equals(card.Tag as string, selectedKey, StringComparison.Ordinal);
            card.BorderBrush = sel ? accent : normal;
            card.BorderThickness = new Thickness(sel ? 2 : 1);
        }
    }

    private void RenderMosaic(List<GameRecord> games)
    {
        GamesWrapPanel.Children.Clear();
        _gridCardRefs.Clear();
        _mosaicTileRefs.Clear();
        double artW = Math.Max(140, ThumbSlider.Value);
        double artH = Math.Round(artW * 9.0 / 16.0);
        foreach (var game in games)
        {
            var g = game;
            var tile = new Border
            {
                HorizontalAlignment = HorizontalAlignment.Stretch,
                Height = artH,
                Margin = new Thickness(0, 0, 8, 8),
                CornerRadius = new CornerRadius(10),
                ClipToBounds = true,
                Background = new SolidColorBrush(Color.FromRgb(28, 28, 32)),
                BorderBrush = new SolidColorBrush(Color.FromArgb(40, 255, 255, 255)),
                BorderThickness = new Thickness(1),
                Cursor = Cursors.Hand,
                ToolTip = g.Title,
                Focusable = true,
            };
            System.Windows.Automation.AutomationProperties.SetName(tile, g.Title);
            tile.KeyDown += async (_, e) =>
            {
                if (e.Key == Key.Enter || e.Key == Key.Space)
                {
                    e.Handled = true;
                    await OpenGamePageAsync(g);
                }
            };
            var grid = new Grid();
            if (!string.IsNullOrEmpty(g.CoverUrl) && Uri.TryCreate(g.CoverUrl, UriKind.Absolute, out var uri))
            {
                var img = new Image { Source = new BitmapImage(uri), Stretch = Stretch.UniformToFill };
                RenderOptions.SetBitmapScalingMode(img, BitmapScalingMode.HighQuality);
                grid.Children.Add(img);
            }
            var scrim = new Border
            {
                VerticalAlignment = VerticalAlignment.Bottom,
                Padding = new Thickness(8, 22, 8, 7),
                Background = new LinearGradientBrush(
                    new GradientStopCollection
                    {
                        new GradientStop(Color.FromArgb(0, 0, 0, 0), 0.0),
                        new GradientStop(Color.FromArgb(145, 0, 0, 0), 0.55),
                        new GradientStop(Color.FromArgb(230, 0, 0, 0), 1.0),
                    },
                    new Point(0, 0),
                    new Point(0, 1)),
                Child = new TextBlock
                {
                    Text = g.Title,
                    Foreground = Brushes.White,
                    FontWeight = FontWeights.Bold,
                    FontSize = 12.5,
                    TextWrapping = TextWrapping.Wrap,
                    TextTrimming = TextTrimming.CharacterEllipsis,
                    MaxHeight = 34,
                },
            };
            grid.Children.Add(scrim);
            if (g.Installed)
            {
                var pill = new Border
                {
                    HorizontalAlignment = HorizontalAlignment.Right,
                    VerticalAlignment = VerticalAlignment.Top,
                    Margin = new Thickness(6),
                    Padding = new Thickness(6, 2, 6, 2),
                    CornerRadius = new CornerRadius(999),
                    Background = new SolidColorBrush(Color.FromArgb(235, 24, 180, 92)),
                    Child = new TextBlock { Text = "Installed", Foreground = Brushes.White, FontSize = 9.5, FontWeight = FontWeights.Bold },
                };
                grid.Children.Add(pill);
            }
            tile.Child = grid;
            tile.MouseLeftButtonUp += async (_, _) => await OpenGamePageAsync(g);
            _mosaicTileRefs.Add(tile);
            GamesWrapPanel.Children.Add(tile);
        }
        UpdateDynamicGridLayout();
    }

    private async Task OpenGamePageAsync(GameRecord game)
    {
        _selectedGame = game;
        LibraryPane.Visibility = Visibility.Collapsed;
        GamePage.Visibility = Visibility.Visible;
        GamePageTitle.Text = game.Title;
        GamePageScroll.ScrollToTop();
        BackToLibraryButton.Focus();
        await ShowGameDetailAsync(game, includeAccount: false);
    }

    private void ShowLibraryPage()
    {
        ++_detailRevision;
        var previous = _selectedGame;
        _selectedGame = null;
        GamePage.Visibility = Visibility.Collapsed;
        LibraryPane.Visibility = Visibility.Visible;
        DetailPanel.Children.Clear();
        if (previous is not null)
        {
            if (_viewMode == "grid")
                _gridCardRefs.FirstOrDefault(c => Equals(c.Card.Tag, previous.Key)).Card?.Focus();
            else if (_viewMode == "list")
                GamesListBox.Focus();
            else if (_viewMode == "details")
                GamesDataGrid.Focus();
        }
    }

    private void BackToLibrary_Click(object sender, RoutedEventArgs e) => ShowLibraryPage();

    private void SidebarNavigation_PreviewMouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (GamePage.Visibility == Visibility.Visible)
            ShowLibraryPage();
    }

    private async Task ShowGameDetailAsync(GameRecord game, bool includeAccount)
    {
        if (_selectedGame?.Key != game.Key) return;
        int revision = ++_detailRevision;
        _selectedGame = game;
        DetailPanel.Children.Clear();
        var sections = CreateDetailSections();
        var cardBodies = new Dictionary<string, StackPanel>();
        StackPanel Section(string id)
        {
            var host = sections[id];
            host.Visibility = Visibility.Visible;
            return host;
        }
        StackPanel CardBody(string id, string heading)
        {
            if (!cardBodies.TryGetValue(id, out var body))
            {
                body = new StackPanel();
                cardBodies[id] = body;
                Section(id).Children.Add(MakeSectionCard(heading, body));
            }
            return body;
        }

        // Artwork banner, cover, title, badges and primary actions
        var heroGrid = new Grid();
        var heroImgHost = new Border
        {
            Height = UiCatalog.HeroHeight,
            CornerRadius = new CornerRadius(12),
            ClipToBounds = true,
            Background = (Brush)FindResource("CardBg"),
            BorderBrush = (Brush)FindResource("CardBorder"),
            BorderThickness = new Thickness(1),
            Margin = new Thickness(0, 0, 0, UiCatalog.SectionSpacing),
        };
        var heroImg = new Image { Stretch = Stretch.UniformToFill };
        if (!string.IsNullOrEmpty(game.CoverUrl) && Uri.TryCreate(game.CoverUrl, UriKind.Absolute, out var coverUri))
        {
            try
            {
                heroImg.Source = new BitmapImage(coverUri);
                RenderOptions.SetBitmapScalingMode(heroImg, BitmapScalingMode.HighQuality);
            }
            catch { }
        }
        heroGrid.Children.Add(heroImg);
        heroImgHost.Child = heroGrid;
        heroImgHost.Visibility = Visibility.Collapsed;
        Section("hero").Children.Add(heroImgHost);
        var heroHeader = new DockPanel { Margin = new Thickness(0, 0, 0, UiCatalog.SectionSpacing) };
        var cover = new Image { Width = 96, Height = 96, Stretch = Stretch.UniformToFill,
            Source = heroImg.Source, Margin = new Thickness(0, 0, 16, 0) };
        DockPanel.SetDock(cover, Dock.Left);
        var coverHost = new Border { Width = 96, Height = 96, CornerRadius = new CornerRadius(12),
            Background = (Brush)FindResource("CardBg"), Margin = new Thickness(0, 0, 16, 0),
            Child = cover.Source is null
                ? new TextBlock { Text = "🎮", FontSize = 40, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center }
                : cover };
        cover.Margin = new Thickness(0);
        DockPanel.SetDock(coverHost, Dock.Left);
        heroHeader.Children.Add(coverHost);
        var heroInfo = new StackPanel();
        heroInfo.Children.Add(new TextBlock { Text = game.Title, FontSize = 24,
            FontWeight = FontWeights.Bold, TextWrapping = TextWrapping.Wrap });
        var badges = new[] { game.Installed ? "Installed" : "", game.PlatformText,
            game.Category, string.IsNullOrEmpty(game.Version) ? "" : $"v{game.Version}",
            string.IsNullOrEmpty(game.PlaytimeText) ? "" : $"Playtime: {game.PlaytimeText}" };
        heroInfo.Children.Add(new TextBlock { Text = string.Join(" • ", badges.Where(v => !string.IsNullOrEmpty(v))),
            Foreground = (Brush)FindResource("TextMuted"), TextWrapping = TextWrapping.Wrap,
            Margin = new Thickness(0, 6, 0, 8) });
        heroHeader.Children.Add(heroInfo);
        Section("hero").Children.Add(heroHeader);

        // Primary action buttons
        var actionRow = new WrapPanel { Margin = new Thickness(0, 6, 0, 0) };
        if (game.Installed)
        {
            var playBtn = new Button { Content = "▶  Play", Style = (Style)FindResource("AccentButtonStyle"), Padding = new Thickness(18, 7, 18, 7), Margin = new Thickness(0, 0, 8, 6) };
            playBtn.Click += async (_, _) => await LaunchGameAsync(game);
            actionRow.Children.Add(playBtn);

            if (!string.IsNullOrEmpty(game.InstallDir))
            {
                var folderBtn = new Button { Content = "Open Folder", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 8, 6) };
                folderBtn.Click += (_, _) => Process.Start(new ProcessStartInfo(game.InstallDir) { UseShellExecute = true });
                actionRow.Children.Add(folderBtn);
            }
        }
        else if (game.ProductId > 0)
        {
            var instBtn = new Button { Content = "Install", Style = (Style)FindResource("AccentButtonStyle"), Padding = new Thickness(20, 7, 20, 7), Margin = new Thickness(0, 0, 8, 6) };
            instBtn.Click += async (_, _) => await DownloadAndInstallAsync(game.ProductId, game.Title);
            actionRow.Children.Add(instBtn);
        }
        var hideBtn = new Button { Content = game.Hidden ? "Unhide" : "Hide", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 8, 6) };
        hideBtn.Click += async (_, _) =>
        {
            await NebulaBridge.RunAsync<Dictionary<string, object>>("set-meta", game.Key, "--hidden", (!game.Hidden).ToString().ToLowerInvariant());
            await RefreshAsync(sync: false);
        };
        actionRow.Children.Add(hideBtn);
        heroInfo.Children.Add(actionRow);

        // Recommended Enhancements & Official GOG Mods
        if (game.Companions.Count > 0)
        {
            Section("enhancements").Children.Add(new TextBlock
            {
                Text = game.Companions.Count > 1 ? "Recommended Enhancements" : "Recommended Enhancement",
                FontWeight = FontWeights.Bold,
                Margin = new Thickness(0, 6, 0, 4),
            });
            foreach (var comp in game.Companions)
            {
                var c = comp;
                var box = new Border
                {
                    BorderBrush = (Brush)FindResource("CardBorder"),
                    BorderThickness = new Thickness(1),
                    CornerRadius = new CornerRadius(6),
                    Padding = new Thickness(10),
                    Margin = new Thickness(0, 0, 0, 8),
                    Background = (Brush)FindResource("CardBg"),
                };
                var csp = new StackPanel();
                var titleLine = string.IsNullOrEmpty(c.Badge) ? c.Name : $"{c.Name}  [{c.Badge}]";
                csp.Children.Add(new TextBlock { Text = titleLine, FontWeight = FontWeights.SemiBold, TextWrapping = TextWrapping.Wrap });
                var descText = c.Installed
                    ? (string.IsNullOrEmpty(c.InstalledVersion) ? $"Installed • {c.Description}" : $"Installed ({c.InstalledVersion}) • {c.Description}")
                    : c.Description;
                var descBlock = new TextBlock
                {
                    Text = descText,
                    FontSize = 11,
                    Foreground = (Brush)FindResource("TextMuted"),
                    TextWrapping = TextWrapping.Wrap,
                    Margin = new Thickness(0, 2, 0, 6),
                };
                csp.Children.Add(descBlock);
                var btnBar = new WrapPanel();
                if (c.IsGogMod && c.GogProductId > 0)
                {
                    var dlBtn = new Button { Content = "Download & Install", Padding = new Thickness(8, 3, 8, 3), Margin = new Thickness(0, 0, 6, 4) };
                    dlBtn.Click += async (_, _) => await DownloadAndInstallAsync(c.GogProductId, c.Name);
                    btnBar.Children.Add(dlBtn);
                    var gogBtn = new Button { Content = "Get on GOG", Padding = new Thickness(8, 3, 8, 3), Margin = new Thickness(0, 0, 6, 4) };
                    gogBtn.Click += (_, _) => Process.Start(new ProcessStartInfo(c.RepoUrl) { UseShellExecute = true });
                    btnBar.Children.Add(gogBtn);
                }
                else if (c.Installed)
                {
                    var openBtn = new Button
                    {
                        Content = "Open",
                        FontWeight = FontWeights.SemiBold,
                        Padding = new Thickness(10, 3, 10, 3),
                        Margin = new Thickness(0, 0, 6, 4),
                    };
                    openBtn.Click += async (_, _) =>
                    {
                        try
                        {
                            StatusText.Text = $"Launching {c.Name}…";
                            await NebulaBridge.RunAsync<ActionResultResponse>(
                                "launch-companion", c.Id, "--game-dir", game.InstallDir ?? "", "--game-key", game.Key);
                            StatusText.Text = $"Launched {c.Name}.";
                        }
                        catch (Exception ex)
                        {
                            MessageBox.Show(ex.Message, $"Could Not Launch {c.Name}", MessageBoxButton.OK, MessageBoxImage.Warning);
                        }
                    };
                    btnBar.Children.Add(openBtn);

                    var updateBtn = new Button
                    {
                        Content = "Reinstall / Update",
                        Padding = new Thickness(8, 3, 8, 3),
                        Margin = new Thickness(0, 0, 6, 4),
                    };
                    updateBtn.Click += async (_, _) =>
                    {
                        updateBtn.IsEnabled = false;
                        openBtn.IsEnabled = false;
                        updateBtn.Content = "Installing…";
                        StatusText.Text = $"Downloading and installing {c.Name}…";
                        try
                        {
                            var res = await NebulaBridge.RunAsync<CompanionInstallResponse>(
                                "install-companion", c.Id, "--game-dir", game.InstallDir ?? "");
                            StatusText.Text = res.Message;
                            await RefreshAsync(sync: false);
                        }
                        catch (Exception ex)
                        {
                            updateBtn.IsEnabled = true;
                            openBtn.IsEnabled = true;
                            updateBtn.Content = "Reinstall / Update";
                            MessageBox.Show(ex.Message, $"Could Not Install {c.Name}", MessageBoxButton.OK, MessageBoxImage.Warning);
                        }
                    };
                    btnBar.Children.Add(updateBtn);

                    var ghBtn = new Button { Content = "GitHub", Padding = new Thickness(8, 3, 8, 3), Margin = new Thickness(0, 0, 6, 4) };
                    ghBtn.Click += (_, _) => Process.Start(new ProcessStartInfo(c.RepoUrl) { UseShellExecute = true });
                    btnBar.Children.Add(ghBtn);

                    var useCb = new CheckBox
                    {
                        Content = $"Launch {c.Name} when pressing Play",
                        IsChecked = c.UseOnPlay,
                        Margin = new Thickness(0, 4, 0, 0),
                    };
                    useCb.Click += async (_, _) =>
                    {
                        try
                        {
                            await NebulaBridge.RunAsync<Dictionary<string, object>>(
                                "set-companion-pref", game.Key, c.Id, useCb.IsChecked == true ? "true" : "false");
                            await RefreshAsync(sync: false);
                        }
                        catch { }
                    };
                    csp.Children.Add(btnBar);
                    csp.Children.Add(useCb);

                    _ = Task.Run(async () =>
                    {
                        try
                        {
                            var upd = await NebulaBridge.RunAsync<CompanionUpdateResponse>(
                                "check-companion-update", c.Id, "--game-dir", game.InstallDir ?? "");
                            if (upd.UpdateAvailable && !string.IsNullOrEmpty(upd.LatestTag))
                            {
                                Dispatcher.Invoke(() =>
                                {
                                    updateBtn.Content = $"Update ({upd.LatestTag})";
                                    updateBtn.FontWeight = FontWeights.SemiBold;
                                    var note = string.IsNullOrEmpty(upd.InstalledVersion)
                                        ? $"New release {upd.LatestTag}"
                                        : $"{upd.InstalledVersion} -> {upd.LatestTag}";
                                    descBlock.Text = $"Update available ({note}) • {c.Description}";
                                });
                            }
                        }
                        catch { }
                    });
                    box.Child = csp;
                    Section("enhancements").Children.Add(box);
                    continue;
                }
                else
                {
                    if (c.CanInstall)
                    {
                        var instBtn = new Button
                        {
                            Content = "Install",
                            FontWeight = FontWeights.SemiBold,
                            Padding = new Thickness(12, 3, 12, 3),
                            Margin = new Thickness(0, 0, 6, 4),
                        };
                        instBtn.Click += async (_, _) =>
                        {
                            instBtn.IsEnabled = false;
                            instBtn.Content = "Installing…";
                            StatusText.Text = $"Downloading and installing {c.Name}…";
                            try
                            {
                                var res = await NebulaBridge.RunAsync<CompanionInstallResponse>(
                                    "install-companion", c.Id, "--game-dir", game.InstallDir ?? "");
                                StatusText.Text = res.Message;
                                await RefreshAsync(sync: false);
                            }
                            catch (Exception ex)
                            {
                                instBtn.IsEnabled = true;
                                instBtn.Content = "Install";
                                MessageBox.Show(ex.Message, $"Could Not Install {c.Name}", MessageBoxButton.OK, MessageBoxImage.Warning);
                            }
                        };
                        btnBar.Children.Add(instBtn);
                    }
                    var ghBtn = new Button { Content = "GitHub", Padding = new Thickness(8, 3, 8, 3), Margin = new Thickness(0, 0, 6, 4) };
                    ghBtn.Click += (_, _) => Process.Start(new ProcessStartInfo(c.RepoUrl) { UseShellExecute = true });
                    btnBar.Children.Add(ghBtn);
                }
                csp.Children.Add(btnBar);
                box.Child = csp;
                Section("enhancements").Children.Add(box);
            }
        }

        // Tags Card
        var tagsBody = new StackPanel();
        var tagWrap = new WrapPanel { Margin = new Thickness(0, 0, 0, game.Tags.Count > 0 ? 6 : 0) };
        foreach (var t in game.Tags)
        {
            var tagName = t;
            var rmBtn = new Button { Content = $"{tagName} ×", Padding = new Thickness(8, 3, 8, 3), Margin = new Thickness(0, 0, 4, 4), FontSize = 11.5 };
            rmBtn.Click += async (_, _) =>
            {
                await NebulaBridge.RunAsync<Dictionary<string, object>>("tag", game.Key, tagName, "--remove");
                await RefreshAsync(sync: false);
            };
            tagWrap.Children.Add(rmBtn);
        }
        tagsBody.Children.Add(tagWrap);
        var addTagRow = new DockPanel();
        var tagBox = new TextBox { Padding = new Thickness(6, 5, 6, 5), VerticalContentAlignment = VerticalAlignment.Center };
        var addTagBtn = new Button { Content = "Add", Padding = new Thickness(12, 5, 12, 5), Margin = new Thickness(6, 0, 0, 0) };
        DockPanel.SetDock(addTagBtn, Dock.Right);
        async Task SubmitTagAsync()
        {
            var val = tagBox.Text.Trim();
            if (string.IsNullOrEmpty(val)) return;
            await NebulaBridge.RunAsync<Dictionary<string, object>>("tag", game.Key, val);
            await RefreshAsync(sync: false);
        }
        addTagBtn.Click += async (_, _) => await SubmitTagAsync();
        tagBox.KeyDown += async (_, ev) => { if (ev.Key == Key.Enter) { ev.Handled = true; await SubmitTagAsync(); } };
        addTagRow.Children.Add(addTagBtn);
        addTagRow.Children.Add(MakePlaceholderTextBox(tagBox, "Add a tag…"));
        tagsBody.Children.Add(addTagRow);
        Section("tags").Children.Add(MakeSectionCard("Tags", tagsBody));

        // Personal Rating, Notes & Launch Options Card
        var personalBody = new StackPanel();
        var starsRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 10) };
        starsRow.Children.Add(new TextBlock { Text = "Rating", FontSize = 11.5, Foreground = (Brush)FindResource("TextMuted"), VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 8, 0) });
        for (int i = 1; i <= 5; i++)
        {
            int star = i;
            var sb = new Button { Content = star <= game.Rating ? "★" : "☆", Padding = new Thickness(7, 2, 7, 2), Margin = new Thickness(0, 0, 4, 0) };
            sb.Click += async (_, _) =>
            {
                await NebulaBridge.RunAsync<Dictionary<string, object>>("set-meta", game.Key, "--rating", (game.Rating == star ? 0 : star).ToString());
                await RefreshAsync(sync: false);
            };
            starsRow.Children.Add(sb);
        }
        personalBody.Children.Add(starsRow);
        personalBody.Children.Add(new TextBlock { Text = "Notes", FontSize = 11, Foreground = (Brush)FindResource("TextMuted"), Margin = new Thickness(0, 0, 0, 3) });
        var notesBox = new TextBox { Text = game.Notes, Padding = new Thickness(6, 5, 6, 5), Margin = new Thickness(0, 0, 0, 8) };
        personalBody.Children.Add(MakePlaceholderTextBox(notesBox, "Personal notes about this game…"));

        personalBody.Children.Add(new TextBlock { Text = "Launch Arguments", FontSize = 11, Foreground = (Brush)FindResource("TextMuted"), Margin = new Thickness(0, 0, 0, 3) });
        var argsBox = new TextBox { Text = game.LaunchArgs, Padding = new Thickness(6, 5, 6, 5), Margin = new Thickness(0, 0, 0, 8) };
        personalBody.Children.Add(MakePlaceholderTextBox(argsBox, "e.g. -windowed -skipintro"));

        personalBody.Children.Add(new TextBlock { Text = "Environment Variables", FontSize = 11, Foreground = (Brush)FindResource("TextMuted"), Margin = new Thickness(0, 0, 0, 3) });
        var envBox = new TextBox { Text = game.EnvVars, Padding = new Thickness(6, 5, 6, 5), Margin = new Thickness(0, 0, 0, 10) };
        personalBody.Children.Add(MakePlaceholderTextBox(envBox, "KEY=VALUE"));

        var saveMetaBtn = new Button { Content = "Save Notes & Launch Options", Padding = new Thickness(12, 5, 12, 5), HorizontalAlignment = HorizontalAlignment.Left };
        saveMetaBtn.Click += async (_, _) =>
        {
            await NebulaBridge.RunAsync<Dictionary<string, object>>("set-meta", game.Key, "--notes", notesBox.Text, "--launch-args", argsBox.Text, "--env-vars", envBox.Text);
            StatusText.Text = "Saved personal metadata.";
            await RefreshAsync(sync: false);
        };
        personalBody.Children.Add(saveMetaBtn);
        Section("personal").Children.Add(MakeSectionCard("Personal", personalBody));

        // Cloud Saves Card
        if (game.ProductId > 0)
        {
            var csRow = new WrapPanel();
            foreach (var action in UiCatalog.CloudActions)
            {
                var mode = action.Id;
                var b = new Button { Content = action.Label, Padding = new Thickness(12, 5, 12, 5), Margin = new Thickness(0, 0, 6, 0) };
                if (action.Primary) b.Style = (Style)FindResource("AccentButtonStyle");
                b.Click += async (_, _) =>
                {
                    try
                    {
                        var effectiveMode = mode;
                        if (effectiveMode == "sync")
                        {
                            var cRes = await NebulaBridge.RunAsync<CloudConflictsResponse>("cloud-conflicts", game.ProductId.ToString(), game.Key, "--install-dir", game.InstallDir);
                            if (cRes.Conflicts.Count > 0)
                            {
                                var names = string.Join(", ", cRes.Conflicts.Take(4).Select(c => c.RelPath));
                                var ans = MessageBox.Show(
                                    $"Local and GOG Cloud copies both changed recently for: {names}.\n\nYes = Keep Local (Upload)\nNo = Keep Cloud (Download)\nCancel = Abort",
                                    "Cloud Save Conflict",
                                    MessageBoxButton.YesNoCancel,
                                    MessageBoxImage.Warning
                                );
                                if (ans == MessageBoxResult.Cancel) return;
                                effectiveMode = ans == MessageBoxResult.Yes ? "upload" : "download";
                            }
                        }
                        StatusText.Text = $"Syncing cloud saves ({effectiveMode})…";
                        var res = await NebulaBridge.RunAsync<CloudSyncResponse>("cloud-sync", game.ProductId.ToString(), game.Key, "--install-dir", game.InstallDir, "--mode", effectiveMode);
                        var qSuffix = "";
                        try
                        {
                            var q = await NebulaBridge.RunAsync<CloudQuotaResponse>("cloud-quota", game.ProductId.ToString(), game.Key, "--install-dir", game.InstallDir);
                            if (q.UsedBytes > 0 || q.FileCount > 0)
                            {
                                var usedStr = q.UsedBytes >= 1048576 ? $"{q.UsedBytes / 1048576.0:0.00} MB" : $"{Math.Max(1, q.UsedBytes / 1024)} KB";
                                qSuffix = q.QuotaBytes > 0
                                    ? $" • {usedStr} / {q.QuotaBytes / 1048576.0:0} MB ({q.FileCount} files)"
                                    : $" • {usedStr} used ({q.FileCount} files)";
                            }
                        }
                        catch { }
                        StatusText.Text = $"Cloud sync: ↑{res.Uploaded} uploaded, ↓{res.Downloaded} downloaded{qSuffix}.";
                    }
                    catch (Exception ex) { MessageBox.Show(ex.Message, "Cloud Saves", MessageBoxButton.OK, MessageBoxImage.Warning); }
                };
                csRow.Children.Add(b);
            }
            Section("cloud").Children.Add(MakeSectionCard("GOG Cloud Saves", csRow));
        }

        // Verify & Repair + Steam Shortcut Card
        if (game.Installed && !string.IsNullOrEmpty(game.InstallDir))
        {
            var instRow = new WrapPanel();
            var verBtn = new Button { Content = "Verify & Repair Files", Padding = new Thickness(10, 5, 10, 5), Margin = new Thickness(0, 0, 8, 4) };
            verBtn.Click += async (_, _) =>
            {
                var rep = await NebulaBridge.RunAsync<VerifyResponse>("verify", game.InstallDir);
                MessageBox.Show(rep.Summary, "Verify & Repair", MessageBoxButton.OK, MessageBoxImage.Information);
            };
            var steamBtn = new Button { Content = "Add to Steam", Padding = new Thickness(10, 5, 10, 5), Margin = new Thickness(0, 0, 0, 4) };
            steamBtn.Click += async (_, _) =>
            {
                try
                {
                    var sr = await NebulaBridge.RunAsync<ActionResultResponse>("steam-shortcut", game.Key, game.Title, game.InstallDir, "--product-id", game.ProductId.ToString());
                    StatusText.Text = sr.Message;
                    MessageBox.Show(sr.Message, "Steam Shortcut", MessageBoxButton.OK, sr.Ok ? MessageBoxImage.Information : MessageBoxImage.Warning);
                }
                catch (Exception ex) { MessageBox.Show(ex.Message, "Steam Shortcut", MessageBoxButton.OK, MessageBoxImage.Warning); }
            };
            instRow.Children.Add(verBtn);
            instRow.Children.Add(steamBtn);
            Section("installation").Children.Add(MakeSectionCard("Installation", instRow));
        }

        // Async store metadata, achievements & optional account details
        if (game.ProductId > 0)
        {

            try
            {
                var det = App.IsNavigationTest ? CreateDetailPreview() : includeAccount
                    ? await NebulaBridge.RunAsync<GameDetailsResponse>("game-details", game.ProductId.ToString(), "--include-account")
                    : await NebulaBridge.RunAsync<GameDetailsResponse>("game-details", game.ProductId.ToString());
                if (_selectedGame?.Key != game.Key || revision != _detailRevision) return;

                if (det.Store is not null)
                {
                    if (!string.IsNullOrEmpty(det.Store.BackgroundUrl) && Uri.TryCreate(det.Store.BackgroundUrl, UriKind.Absolute, out var bgUri))
                    {
                        try
                        {
                            heroImg.Source = new BitmapImage(bgUri);
                            heroImgHost.Visibility = Visibility.Visible;
                            RenderOptions.SetBitmapScalingMode(heroImg, BitmapScalingMode.HighQuality);
                        }
                        catch { }
                    }
                    var body = !string.IsNullOrEmpty(det.Store.Summary) ? det.Store.Summary : det.Store.Description;
                    if (!string.IsNullOrEmpty(body) || det.Store.ScreenshotUrls.Count > 0 || det.Store.Videos.Count > 0)
                    {
                        var aboutBody = new StackPanel();
                        if (!string.IsNullOrEmpty(body))
                            aboutBody.Children.Add(new TextBlock { Text = body.Length > 500 ? body[..500] + "…" : body, TextWrapping = TextWrapping.Wrap, FontSize = 12, Foreground = (Brush)FindResource("TextMuted"), Margin = new Thickness(0, 0, 0, 10) });
                        if (det.Store.Videos.Count > 0)
                        {
                            aboutBody.Children.Add(new TextBlock
                            {
                                Text = det.Store.Videos.Count > 1 ? "Trailers" : "Trailer",
                                FontWeight = FontWeights.SemiBold,
                                FontSize = 12,
                                Foreground = (Brush)FindResource("TextMuted"),
                                Margin = new Thickness(0, 2, 0, 6),
                            });
                            var tStrip = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 10) };
                            foreach (var vid in det.Store.Videos.Take(6))
                            {
                                var v = vid;
                                var tGrid = new Grid { Width = UiCatalog.MediaWidth, Height = UiCatalog.MediaHeight };
                                if (!string.IsNullOrEmpty(v.ThumbnailUrl) && Uri.TryCreate(v.ThumbnailUrl, UriKind.Absolute, out var turi))
                                {
                                    var tImg = new Image { Source = new BitmapImage(turi), Stretch = Stretch.UniformToFill };
                                    RenderOptions.SetBitmapScalingMode(tImg, BitmapScalingMode.HighQuality);
                                    tGrid.Children.Add(tImg);
                                }
                                var playCircle = new Border
                                {
                                    Width = 44,
                                    Height = 44,
                                    CornerRadius = new CornerRadius(22),
                                    Background = new SolidColorBrush(Color.FromArgb(190, 18, 18, 22)),
                                    BorderBrush = new SolidColorBrush(Color.FromArgb(180, 255, 255, 255)),
                                    BorderThickness = new Thickness(1.5),
                                    HorizontalAlignment = HorizontalAlignment.Center,
                                    VerticalAlignment = VerticalAlignment.Center,
                                    Child = new TextBlock
                                    {
                                        Text = "▶",
                                        FontSize = 16,
                                        Foreground = Brushes.White,
                                        HorizontalAlignment = HorizontalAlignment.Center,
                                        VerticalAlignment = VerticalAlignment.Center,
                                        Margin = new Thickness(3, 0, 0, 0),
                                    },
                                };
                                tGrid.Children.Add(playCircle);
                                var thumbCard = new Border
                                {
                                    CornerRadius = new CornerRadius(8),
                                    ClipToBounds = true,
                                    Background = (Brush)FindResource("DividerBrush"),
                                    BorderBrush = (Brush)FindResource("CardBorder"),
                                    BorderThickness = new Thickness(1),
                                    Child = tGrid,
                                };
                                var tileStack = new StackPanel { Width = UiCatalog.MediaWidth, Margin = new Thickness(0, 0, 10, 8), Cursor = Cursors.Hand };
                                tileStack.Children.Add(thumbCard);
                                tileStack.Children.Add(new TextBlock
                                {
                                    Text = string.IsNullOrEmpty(v.Title) ? "Trailer" : v.Title,
                                    FontSize = 11.5,
                                    Foreground = (Brush)FindResource("TextMuted"),
                                    Margin = new Thickness(2, 4, 0, 0),
                                });
                                tileStack.ToolTip = $"Watch {v.Title}";
                                tileStack.MouseLeftButtonUp += (_, _) => OpenTrailerPlayer(game.Title, v);
                                tStrip.Children.Add(tileStack);
                            }
                            aboutBody.Children.Add(new ScrollViewer { Content = tStrip, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto, VerticalScrollBarVisibility = ScrollBarVisibility.Disabled });
                        }
                        if (det.Store.ScreenshotUrls.Count > 0)
                        {
                            var shots = det.Store.ScreenshotUrls.Take(6).ToList();
                            var strip = new StackPanel { Orientation = Orientation.Horizontal };
                            for (int i = 0; i < shots.Count; i++)
                            {
                                int idx = i;
                                if (!Uri.TryCreate(shots[i], UriKind.Absolute, out var suri)) continue;
                                var thumb = new Image { Source = new BitmapImage(suri), Width = UiCatalog.MediaWidth, Height = UiCatalog.MediaHeight, Stretch = Stretch.UniformToFill };
                                var sbtn = new Button { Content = thumb, Padding = new Thickness(0), Margin = new Thickness(0, 0, 6, 6), BorderThickness = new Thickness(0), Cursor = Cursors.Hand, ToolTip = "Click to enlarge screenshot" };
                                sbtn.Click += (_, _) => ShowScreenshotLightbox(shots, idx);
                                strip.Children.Add(sbtn);
                            }
                            aboutBody.Children.Add(new ScrollViewer { Content = strip, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto, VerticalScrollBarVisibility = ScrollBarVisibility.Disabled });
                        }
                        Section("about").Children.Add(MakeSectionCard("About This Game", aboutBody));
                    }
                }
                if (det.Achievements.Count > 0)
                {
                    int unlocked = det.Achievements.Count(a => a.Unlocked);
                    CardBody("achievements", $"Achievements ({unlocked}/{det.Achievements.Count})").Children.Add(new ProgressBar { Minimum = 0, Maximum = det.Achievements.Count, Value = unlocked, Height = 6, Margin = new Thickness(0, 0, 0, 10) });
                    foreach (var a in det.Achievements.Take(6))
                    {
                        var ach = a;
                        var aRow = new DockPanel { Margin = new Thickness(0, 1, 0, 1) };
                        if (ach.Unlocked && !string.IsNullOrEmpty(ach.Key))
                        {
                            var rBtn = new Button { Content = "Reset", Padding = new Thickness(6, 1, 6, 1), FontSize = 10, Margin = new Thickness(6, 0, 0, 0) };
                            DockPanel.SetDock(rBtn, Dock.Right);
                            rBtn.Click += async (_, _) =>
                            {
                                if (MessageBox.Show($"Clear achievement \"{ach.Name}\" on GOG Galaxy?", "Clear Achievement", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
                                var cr = await NebulaBridge.RunAsync<ActionResultResponse>("clear-achievement", game.ProductId.ToString(), ach.Key);
                                StatusText.Text = cr.Message;
                                if (cr.Ok) await ShowGameDetailAsync(game, includeAccount);
                            };
                            aRow.Children.Add(rBtn);
                        }
                        aRow.Children.Add(new TextBlock { Text = $"{(ach.Unlocked ? "🏆" : "○")} {ach.Name}", FontSize = 12, Foreground = ach.Unlocked ? (Brush)FindResource("TextPrimary") : (Brush)FindResource("TextMuted"), VerticalAlignment = VerticalAlignment.Center });
                        CardBody("achievements", "Achievements").Children.Add(aRow);
                    }
                }
                if (det.Stats.Count > 0)
                {
                    CardBody("stats", "Stats & Leaderboards").Children.Add(new TextBlock { Text = "Game Stats", FontWeight = FontWeights.Bold, Margin = new Thickness(0, 8, 0, 4) });
                    foreach (var st in det.Stats.Take(8))
                        CardBody("stats", "Stats & Leaderboards").Children.Add(new TextBlock { Text = $"{st.Name}: {st.Value}", FontSize = 12, Foreground = (Brush)FindResource("TextMuted") });
                }
                if (det.Leaderboards.Count > 0)
                {
                    CardBody("stats", "Stats & Leaderboards").Children.Add(new TextBlock { Text = "Leaderboards", FontWeight = FontWeights.Bold, Margin = new Thickness(0, 8, 0, 4) });
                    foreach (var lb in det.Leaderboards.Take(2))
                    {
                        var board = lb;
                        var lbHeader = new DockPanel { Margin = new Thickness(0, 2, 0, 2) };
                        var entriesHost = new StackPanel { Margin = new Thickness(0, 0, 0, 6) };
                        void RenderEntries(List<LeaderboardEntryRecord> items)
                        {
                            entriesHost.Children.Clear();
                            if (items.Count == 0)
                                entriesHost.Children.Add(new TextBlock { Text = "No entries found for this scope.", FontSize = 11, Foreground = Brushes.Gray });
                            else
                                foreach (var e in items.Take(8))
                                    entriesHost.Children.Add(new TextBlock { Text = $"#{e.Rank} {e.Username} - {e.Score}", FontSize = 11, Foreground = (Brush)FindResource("TextMuted") });
                        }
                        if (!string.IsNullOrEmpty(board.LeaderboardId))
                        {
                            var scCombo = new ComboBox { ItemsSource = new[] { "Global", "Around Me", "Friends" }, SelectedIndex = 0, Width = 100, FontSize = 11 };
                            DockPanel.SetDock(scCombo, Dock.Right);
                            var scKeys = new[] { "global", "around_user", "friends" };
                            scCombo.SelectionChanged += async (_, _) =>
                            {
                                var sc = scKeys[Math.Max(0, scCombo.SelectedIndex)];
                                try
                                {
                                    var lr = await NebulaBridge.RunAsync<LeaderboardEntriesResponse>("leaderboard-entries", game.ProductId.ToString(), board.LeaderboardId, "--scope", sc, "--count", "10");
                                    RenderEntries(lr.Entries);
                                }
                                catch { }
                            };
                            lbHeader.Children.Add(scCombo);
                        }
                        lbHeader.Children.Add(new TextBlock { Text = board.Name, FontSize = 12, FontWeight = FontWeights.SemiBold, VerticalAlignment = VerticalAlignment.Center });
                        RenderEntries(board.Entries);
                        CardBody("stats", "Stats & Leaderboards").Children.Add(lbHeader);
                        CardBody("stats", "Stats & Leaderboards").Children.Add(entriesHost);
                    }
                }
                if (det.Reviews is not null)
                {
                    CardBody("reviews", "GOG Community Reviews").Children.Add(new TextBlock { Text = $"GOG Community Rating: {det.Reviews.AverageRating:0.0} / 5.0 ★ ({det.Reviews.ReviewCount} reviews)", FontWeight = FontWeights.Bold, Margin = new Thickness(0, 8, 0, 4), TextWrapping = TextWrapping.Wrap });
                    foreach (var r in det.Reviews.Reviews.Take(3))
                    {
                        var head = string.IsNullOrEmpty(r.Title) ? r.Author : $"{r.Title} ({r.Author})";
                        CardBody("reviews", "GOG Community Reviews").Children.Add(new TextBlock { Text = $"{head} • {r.Rating:0.0}★{(r.VerifiedOwner ? " • Verified" : "")}", FontSize = 11, FontWeight = FontWeights.SemiBold, TextWrapping = TextWrapping.Wrap });
                        var snippet = r.Body.Length > 180 ? r.Body[..180] + "…" : r.Body;
                        CardBody("reviews", "GOG Community Reviews").Children.Add(new TextBlock { Text = snippet, FontSize = 11, Foreground = (Brush)FindResource("TextMuted"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 4) });
                    }
                }
                if (det.Builds.Count > 0)
                {
                    if (det.PinnedBuild is not null && !string.IsNullOrEmpty(det.PinnedBuild.BuildId))
                    {
                        var unpinBtn = new Button { Content = $"Pinned: {det.PinnedBuild.VersionName} (Use Latest)", Padding = new Thickness(8, 3, 8, 3), Margin = new Thickness(0, 0, 0, 4), HorizontalAlignment = HorizontalAlignment.Left };
                        unpinBtn.Click += async (_, _) =>
                        {
                            await NebulaBridge.RunAsync<Dictionary<string, object>>("pin-build", game.Key, game.ProductId.ToString(), "--clear");
                            await ShowGameDetailAsync(game, includeAccount);
                        };
                        CardBody("builds", "Versions & Rollback").Children.Add(unpinBtn);
                    }
                    foreach (var b in det.Builds.Take(5))
                    {
                        var build = b;
                        var bRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 3) };
                        var pBtn = new Button { Content = $"Pin {build.DisplayLabel}", Padding = new Thickness(8, 2, 8, 2), Margin = new Thickness(0, 0, 6, 0) };
                        pBtn.Click += async (_, _) =>
                        {
                            await NebulaBridge.RunAsync<Dictionary<string, object>>("pin-build", game.Key, game.ProductId.ToString(), "--build-id", build.BuildId, "--version-name", build.VersionName);
                            await ShowGameDetailAsync(game, includeAccount);
                        };
                        bRow.Children.Add(pBtn);
                        if (game.Installed && !string.IsNullOrEmpty(game.InstallDir))
                        {
                            var instBtn = new Button { Content = "Install / Rollback", Padding = new Thickness(8, 2, 8, 2) };
                            instBtn.Click += async (_, _) =>
                            {
                                StatusText.Text = $"Syncing Galaxy build {build.VersionName}…";
                                var res = await NebulaBridge.RunAsync<GalaxyBuildApplyResponse>("install-galaxy-build", game.ProductId.ToString(), build.BuildId, game.InstallDir, "--game-key", game.Key, "--pin");
                                StatusText.Text = res.Ok ? $"Updated {res.FilesUpdated} files ({res.FilesSkipped} unchanged)." : res.Error;
                                await ShowGameDetailAsync(game, includeAccount);
                            };
                            bRow.Children.Add(instBtn);
                        }
                        CardBody("builds", "Versions & Rollback").Children.Add(bRow);
                    }
                }
                // DLCs & Game Language (IApps)
                try
                {
                    var dlcInfo = App.IsNavigationTest ? CreateDlcPreview() : await NebulaBridge.RunAsync<GameDlcsResponse>("game-dlcs", game.ProductId.ToString(), "--install-dir", game.InstallDir ?? "");
                    if (dlcInfo.Dlcs.Count > 0 || dlcInfo.AvailableLanguages.Count > 1)
                    {
                        if (dlcInfo.AvailableLanguages.Count > 1)
                        {
                            var langBox = new ComboBox { ItemsSource = dlcInfo.AvailableLanguages, SelectedItem = dlcInfo.CurrentLanguage, Width = 180, HorizontalAlignment = HorizontalAlignment.Left, Margin = new Thickness(0, 0, 0, 4) };
                            langBox.SelectionChanged += async (_, _) =>
                            {
                                if (langBox.SelectedItem is string lang)
                                {
                                    var r = await NebulaBridge.RunAsync<ActionResultResponse>("set-game-language", game.ProductId.ToString(), lang, "--install-dir", game.InstallDir ?? "");
                                    StatusText.Text = r.Message;
                                }
                            };
                            CardBody("dlc", "DLCs & Language").Children.Add(langBox);
                        }
                        foreach (var d in dlcInfo.Dlcs)
                        {
                            var dlc = d;
                            var dBtn = new Button { Content = $"{(dlc.Installed ? "Reinstall" : "Install")} DLC: {dlc.Title}", Padding = new Thickness(8, 2, 8, 2), Margin = new Thickness(0, 0, 0, 3), HorizontalAlignment = HorizontalAlignment.Left };
                            dBtn.Click += async (_, _) =>
                            {
                                StatusText.Text = $"Downloading DLC {dlc.Title}…";
                                await NebulaBridge.RunAsync<Dictionary<string, object>>("download-dlc", game.ProductId.ToString(), dlc.Downlink, "--title", dlc.Title);
                                StatusText.Text = $"Downloaded {dlc.Title}.";
                            };
                            CardBody("dlc", "DLCs & Language").Children.Add(dBtn);
                        }
                    }
                }
                catch { }
                // Achievement Friend Comparison
                if (det.Achievements.Count > 0)
                {
                    var cmpBtn = new Button { Content = "Compare Achievements with Friend", Padding = new Thickness(8, 3, 8, 3), Margin = new Thickness(0, 6, 0, 4), HorizontalAlignment = HorizontalAlignment.Left };
                    cmpBtn.Click += async (_, _) =>
                    {
                        try
                        {
                            var fr = await NebulaBridge.RunAsync<FriendsResponse>("friends");
                            if (fr.Friends.Count == 0) { StatusText.Text = "No friends found to compare."; return; }
                            var f = fr.Friends[0];
                            var cmp = await NebulaBridge.RunAsync<CompareAchievementsResponse>("compare-achievements", game.ProductId.ToString(), f.UserId);
                            StatusText.Text = $"Achievements - You: {cmp.MineUnlocked}/{cmp.Total} • {f.Username}: {cmp.FriendUnlocked}/{cmp.Total}";
                        }
                        catch (Exception ex) { StatusText.Text = ex.Message; }
                    };
                    CardBody("achievements", "Achievements").Children.Add(cmpBtn);
                }
                if (det.Account is not null)
                {
                    if (!string.IsNullOrEmpty(det.Account.CdKey))
                    {
                        var kBtn = new Button { Content = $"Copy CD Key ({det.Account.CdKey})", Padding = new Thickness(8, 3, 8, 3), Margin = new Thickness(0, 8, 0, 4), HorizontalAlignment = HorizontalAlignment.Left };
                        kBtn.Click += (_, _) => { Clipboard.SetText(det.Account.CdKey); StatusText.Text = "Copied CD key."; };
                        CardBody("downloads", "Other Downloads").Children.Add(kBtn);
                    }
                    if (det.Account.Extras.Count > 0)
                        CardBody("downloads", "Other Downloads").Children.Add(new TextBlock { Text = $"Bonus Content: {det.Account.Extras.Count} extras available", FontSize = 12, Foreground = Brushes.Gray, Margin = new Thickness(0, 4, 0, 0) });
                }
                else
                {
                    var browseBtn = new Button { Content = "Browse GOG Files (CD Key, DLCs, Extras)", Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(0, 8, 0, 0), HorizontalAlignment = HorizontalAlignment.Left };
                    browseBtn.Click += async (_, _) => await ShowGameDetailAsync(game, includeAccount: true);
                    CardBody("downloads", "Other Downloads").Children.Add(browseBtn);
                }
            }
            catch { }
        }
    }

    private async Task DownloadAndInstallAsync(int productId, string label)
    {
        await StartResumableDownloadAsync(productId, label, downlink: "", destDirOverride: "", openWhenDone: true);
    }

    private Task LaunchGameAsync(GameRecord g)
    {
        if (!g.Installed) return Task.CompletedTask;
        try
        {
            StatusText.Text = $"Syncing cloud saves and launching {g.Title}…";
            _ = Task.Run(async () =>
            {
                try
                {
                    var res = await NebulaBridge.RunAsync<Dictionary<string, int>>(
                        "launch", g.Key, g.InstallDir,
                        "--product-id", g.ProductId.ToString(),
                        "--game-title", g.Title,
                        "--wait");
                    res.TryGetValue("cloud_uploaded", out var up);
                    res.TryGetValue("cloud_downloaded", out var down);
                    if (up > 0 || down > 0)
                    {
                        Dispatcher.Invoke(() => StatusText.Text = $"Cloud saves synced for {g.Title} (↑{up} ↓{down}).");
                    }
                    Dispatcher.Invoke(() => { _ = RefreshAsync(sync: false); });
                }
                catch { }
            });
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "Could Not Launch", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
        return Task.CompletedTask;
    }

    private void FilterList_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (FilterList?.SelectedItem is ListBoxItem item && item.Tag is string tag)
        {
            if (GamePage?.Visibility == Visibility.Visible) ShowLibraryPage();
            _activeFilter = tag;
            _activeSavedView = null;
            if (SavedViewsList is not null)
                SavedViewsList.SelectedItem = null;
            ApplyFilter();
        }
    }

    private void SavedViewsList_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (SavedViewsList?.SelectedItem is SavedViewRecord sv)
        {
            if (GamePage?.Visibility == Visibility.Visible) ShowLibraryPage();
            _activeSavedView = sv;
            FilterList.SelectedItem = null;
            _selectedTagFilter = null;
            _viewMode = ValidViewMode(sv.ViewMode);
            _sortBy = sv.SortBy;
            SearchBox.Text = sv.SearchText;
            UpdateViewModeButtons();
            ApplyFilter();
        }
    }

    private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
    {
        if (SearchPlaceholder is not null)
            SearchPlaceholder.Visibility = string.IsNullOrEmpty(SearchBox.Text) ? Visibility.Visible : Visibility.Collapsed;
        ApplyFilter();
    }
    private static string ValidViewMode(string mode) =>
        UiCatalog.LibraryViews.Any(view => view.Id == mode) ? mode : UiCatalog.LibraryViews[0].Id;

    private async Task SaveDisplayOptionAsync(string option, string value)
    {
        try { await NebulaBridge.RunAsync<ConfigRecord>("config-set", option, value); }
        catch (Exception ex) { StatusText.Text = ex.Message; }
    }

    private void SetViewMode(string mode)
    {
        _viewMode = mode;
        UpdateViewModeButtons();
        ApplyFilter();
        _ = SaveDisplayOptionAsync("--view-mode", mode);
    }

    private async void ListPlayButton_Click(object sender, RoutedEventArgs e)
    {
        e.Handled = true;
        if (sender is FrameworkElement fe && fe.DataContext is GameRecord g)
            await LaunchGameAsync(g);
    }


    private void SortButton_Click(object sender, RoutedEventArgs e)
    {
        var menu = new ContextMenu { PlacementTarget = SortButton };
        foreach (var (key, label) in new (string, string)[]
        {
            ("installed", "Installed First"), ("title_asc", "Title (A–Z)"),
            ("title_desc", "Title (Z–A)"), ("recent", "Recently Played"),
            ("rating", "Rating"), ("linux_first", "Linux First")
        })
        {
            var item = new MenuItem { Header = label, IsCheckable = true, IsChecked = _sortBy == key };
            item.Click += async (_, _) =>
            {
                _sortBy = key;
                ApplyFilter();
                await SaveDisplayOptionAsync("--sort-by", key);
            };
            menu.Items.Add(item);
        }
        menu.IsOpen = true;
    }

    private void ThumbSlider_ValueChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (ThumbSlider is null) return;
        int px = (int)Math.Clamp(Math.Round(ThumbSlider.Value / 8.0) * 8.0, 140, 340);
        if (ThumbSizeLabel is not null)
            ThumbSizeLabel.Text = $"{px} px";
        if (!IsLoaded || (_viewMode != "grid" && _viewMode != "mosaic")) return;
        UpdateDynamicGridLayout();
        _thumbSaveCts?.Cancel();
        _thumbSaveCts = new CancellationTokenSource();
        var token = _thumbSaveCts.Token;
        _ = Task.Run(async () =>
        {
            try
            {
                await Task.Delay(300, token);
                if (!token.IsCancellationRequested)
                    await NebulaBridge.RunAsync<Dictionary<string, object>>("config-set", "--grid-thumb-size", px.ToString());
            }
            catch { }
        }, token);
    }

    private void ApplyDetailsColumnsVisibility()
    {
        ColGenre.Visibility = _detailsColumns.Contains("genre") ? Visibility.Visible : Visibility.Collapsed;
        ColPlatform.Visibility = _detailsColumns.Contains("platform") ? Visibility.Visible : Visibility.Collapsed;
        ColStatus.Visibility = _detailsColumns.Contains("status") ? Visibility.Visible : Visibility.Collapsed;
        ColRating.Visibility = _detailsColumns.Contains("rating") ? Visibility.Visible : Visibility.Collapsed;
        ColPlaytime.Visibility = _detailsColumns.Contains("playtime") ? Visibility.Visible : Visibility.Collapsed;
        ColTags.Visibility = _detailsColumns.Contains("tags") ? Visibility.Visible : Visibility.Collapsed;
        ColVersion.Visibility = _detailsColumns.Contains("version") ? Visibility.Visible : Visibility.Collapsed;
        ColLocation.Visibility = _detailsColumns.Contains("location") ? Visibility.Visible : Visibility.Collapsed;
    }

    private void DetailsColumnsBtn_Click(object sender, RoutedEventArgs e)
    {
        var menu = new ContextMenu();
        var cols = new (string Key, string Label)[]
        {
            ("genre", "Genre"),
            ("platform", "Platform"),
            ("status", "Status"),
            ("rating", "Rating"),
            ("playtime", "Playtime"),
            ("tags", "Tags"),
            ("version", "Version"),
            ("location", "Location"),
        };
        foreach (var (key, label) in cols)
        {
            var mi = new MenuItem
            {
                Header = label,
                IsCheckable = true,
                IsChecked = _detailsColumns.Contains(key),
                StaysOpenOnClick = true,
            };
            mi.Click += async (_, _) =>
            {
                if (mi.IsChecked) _detailsColumns.Add(key);
                else _detailsColumns.Remove(key);
                ApplyDetailsColumnsVisibility();
                var ordered = cols.Where(c => _detailsColumns.Contains(c.Key)).Select(c => c.Key);
                try
                {
                    await NebulaBridge.RunAsync<Dictionary<string, object>>("config-set", "--details-columns", string.Join(",", ordered));
                }
                catch { }
            };
            menu.Items.Add(mi);
        }
        menu.PlacementTarget = DetailsColumnsBtn;
        menu.IsOpen = true;
    }

    private async void GamesListBox_MouseLeftButtonUp(object sender, MouseButtonEventArgs e)
    {
        if (e.OriginalSource is DependencyObject source &&
            ItemsControl.ContainerFromElement(GamesListBox, source) is ListBoxItem item &&
            item.DataContext is GameRecord game)
            await OpenGamePageAsync(game);
    }

    private async void GamesDataGrid_MouseLeftButtonUp(object sender, MouseButtonEventArgs e)
    {
        if (e.OriginalSource is DependencyObject source &&
            ItemsControl.ContainerFromElement(GamesDataGrid, source) is DataGridRow row &&
            row.Item is GameRecord game)
            await OpenGamePageAsync(game);
    }

    private void DismissOnboarding_Click(object sender, RoutedEventArgs e)
    {
        _dismissedOnboarding = true;
        OnboardingOverlay.Visibility = Visibility.Collapsed;
        MainShell.Visibility = Visibility.Visible;
    }

    private void OpenUpdateRelease_Click(object sender, RoutedEventArgs e)
    {
        if (!string.IsNullOrEmpty(_updateReleaseUrl))
            Process.Start(new ProcessStartInfo(_updateReleaseUrl) { UseShellExecute = true });
    }

    private async void InstallUpdate_Click(object sender, RoutedEventArgs e)
    {
        try
        {
            InstallUpdateButton.IsEnabled = false;
            UpdateBannerText.Text = "Downloading and installing update…";
            var res = await NebulaBridge.RunAsync<ApplyUpdateResponse>("apply-update");
            MessageBox.Show(res.Message, "Nebula Update", MessageBoxButton.OK, MessageBoxImage.Information);
            if (res.Updated)
                Application.Current.Shutdown();
        }
        catch (Exception ex)
        {
            InstallUpdateButton.IsEnabled = true;
            MessageBox.Show(ex.Message, "Update Failed", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private async void Window_PreviewKeyDown(object sender, System.Windows.Input.KeyEventArgs e)
    {
        var ctrl = (System.Windows.Input.Keyboard.Modifiers & System.Windows.Input.ModifierKeys.Control) != 0;
        if (GamePage.Visibility == Visibility.Visible &&
            (e.Key == Key.Escape || ((e.Key == Key.Left || e.SystemKey == Key.Left) && Keyboard.Modifiers == ModifierKeys.Alt)))
        {
            ShowLibraryPage();
            e.Handled = true;
        }
        else if (GamePage.Visibility == Visibility.Visible && ctrl && e.Key == Key.F)
        {
            ShowLibraryPage();
            SearchBox.Focus();
            SearchBox.SelectAll();
            e.Handled = true;
        }
        else if (GamePage.Visibility == Visibility.Visible && ctrl && e.Key == Key.OemComma)
        {
            e.Handled = true;
            PreferencesButton_Click(sender, new RoutedEventArgs());
        }
        else if (LibraryPane.Visibility == Visibility.Visible && e.Key == Key.Enter &&
            ((GamesListBox.IsKeyboardFocusWithin && GamesListBox.SelectedItem is GameRecord) ||
             (GamesDataGrid.IsKeyboardFocusWithin && GamesDataGrid.SelectedItem is GameRecord)))
        {
            var game = GamesListBox.IsKeyboardFocusWithin ? GamesListBox.SelectedItem : GamesDataGrid.SelectedItem;
            if (game is GameRecord selected) await OpenGamePageAsync(selected);
            e.Handled = true;
        }
        else if (ctrl && e.Key == System.Windows.Input.Key.F)
        {
            SearchBox.Focus();
            SearchBox.SelectAll();
            e.Handled = true;
        }
        else if (e.Key == System.Windows.Input.Key.F5 || (ctrl && e.Key == System.Windows.Input.Key.R))
        {
            e.Handled = true;
            await RefreshAsync(sync: true);
        }
        else if (ctrl && e.Key == System.Windows.Input.Key.OemComma)
        {
            e.Handled = true;
            PreferencesButton_Click(sender, new RoutedEventArgs());
        }
        else if (e.Key == System.Windows.Input.Key.Escape && !string.IsNullOrEmpty(SearchBox.Text))
        {
            SearchBox.Text = "";
            e.Handled = true;
        }
    }

    private async void SyncButton_Click(object sender, RoutedEventArgs e) => await RefreshAsync(sync: true);

    private void SavedViewsList_ContextMenuOpening(object sender, ContextMenuEventArgs e)
    {
        var source = Mouse.DirectlyOver as DependencyObject;
        var container = source is null ? null : ItemsControl.ContainerFromElement(SavedViewsList, source) as ListBoxItem;
        var view = container?.DataContext as SavedViewRecord ?? SavedViewsList.SelectedItem as SavedViewRecord;
        if (view is null || SavedViewsList.ContextMenu is not ContextMenu menu)
        {
            e.Handled = true;
            return;
        }
        menu.Items.Clear();
        var item = new MenuItem { Header = "Delete View…" };
        item.Click += async (_, _) => await DeleteSavedViewAsync(view);
        menu.Items.Add(item);
    }

    private async Task DeleteSavedViewAsync(SavedViewRecord view)
    {
        if (MessageBox.Show($"Delete the saved view \"{view.Name}\"?", "Delete View",
                MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
        try
        {
            await NebulaBridge.RunAsync<Dictionary<string, object>>("saved-view", "--delete", view.Id);
            if (_activeSavedView?.Id == view.Id)
            {
                _activeSavedView = null;
                FilterList.SelectedItem = FilterList.Items[0];
            }
            await RefreshAsync(sync: false);
        }
        catch (Exception ex) { StatusText.Text = ex.Message; }
    }

    private async void SaveViewButton_Click(object sender, RoutedEventArgs e)
    {
        var name = PromptInput("Save Current View", "Enter a name for this saved view:");
        if (string.IsNullOrWhiteSpace(name)) return;
        var tags = _activeSavedView?.Tags.ToList() ?? new List<string>();
        if (!string.IsNullOrEmpty(_selectedTagFilter) && !tags.Contains(_selectedTagFilter, StringComparer.OrdinalIgnoreCase))
            tags.Add(_selectedTagFilter);
        var args = new List<string> { "saved-view", "--name", name,
            "--filter", _activeSavedView?.BaseFilter ?? _activeFilter, "--tags", string.Join(",", tags),
            "--view-mode", _viewMode, "--sort-by", _sortBy, "--search-text", SearchBox.Text };
        if (_activeSavedView?.MatchAllTags == true) args.Add("--match-all-tags");
        try
        {
            await NebulaBridge.RunAsync<Dictionary<string, object>>(args.ToArray());
            await RefreshAsync(sync: false);
        }
        catch (Exception ex) { StatusText.Text = ex.Message; }
    }

    private sealed class ResumableDownloadItem
    {
        public string Id { get; } = Guid.NewGuid().ToString("N")[..10];
        public string Title { get; set; } = "";
        public string GameTitle { get; set; } = "";
        public int ProductId { get; set; }
        public string Url { get; set; } = "";
        public string AuthHeader { get; set; } = "";
        public string DestDir { get; set; } = "";
        public string DestPath { get; set; } = "";
        public string Status { get; set; } = "Resolving…";
        public double Progress { get; set; }
        public bool IsPaused { get; set; }
        public bool IsDone { get; set; }
        public bool DidFail { get; set; }
        public bool OpenWhenDone { get; set; }
        public string BatchGroupId { get; set; } = "";
        public CancellationTokenSource? Cts { get; set; }
    }

    private readonly List<ResumableDownloadItem> _downloads = new();
    private static readonly System.Net.Http.HttpClient _http = new() { Timeout = Timeout.InfiniteTimeSpan };
    private Action? _refreshDownloadsUi;

    private void NotifyDownloadsChanged()
    {
        Dispatcher.BeginInvoke(() =>
        {
            int active = _downloads.Count(d => !d.IsDone && !d.IsPaused);
            if (DownloadsButton is not null)
                DownloadsButton.Content = active > 0 ? $"Downloads ({active} active)" : "Downloads";
            _refreshDownloadsUi?.Invoke();
        });
    }

    private static string ResolveDownloadFilename(System.Net.Http.HttpResponseMessage resp, string fallbackTitle, string fallbackId)
    {
        var cd = resp.Content.Headers.ContentDisposition;
        var rawName = cd?.FileNameStar ?? cd?.FileName;
        if (!string.IsNullOrWhiteSpace(rawName))
            rawName = rawName.Trim().Trim('"');
        if (string.IsNullOrWhiteSpace(rawName))
        {
            var finalUri = resp.RequestMessage?.RequestUri;
            if (finalUri is not null)
                rawName = Uri.UnescapeDataString(Path.GetFileName(finalUri.AbsolutePath));
        }
        if (string.IsNullOrWhiteSpace(rawName))
            rawName = $"{fallbackTitle}_{fallbackId}.bin";
        var safe = string.Concat(rawName.Split(Path.GetInvalidFileNameChars())).Trim();
        return string.IsNullOrEmpty(safe) ? $"gog_download_{fallbackId}.bin" : safe;
    }

    private async Task StartResumableDownloadAsync(int productId, string label, string downlink = "", string destDirOverride = "", bool openWhenDone = false)
    {
        try
        {
            StatusText.Text = $"Resolving installer for {label}…";
            var args = new List<string> { "resolve-download", productId.ToString() };
            if (!string.IsNullOrEmpty(downlink)) { args.Add("--downlink"); args.Add(downlink); args.Add("--title"); args.Add(label); }
            if (!string.IsNullOrEmpty(destDirOverride)) { args.Add("--dest-dir"); args.Add(destDirOverride); }
            var resolved = await NebulaBridge.RunAsync<ResolveDownloadResponse>(args.ToArray());
            var dir = resolved.DestDir;
            Directory.CreateDirectory(dir);

            var parts = resolved.CompanionParts ?? new List<CompanionPartRecord>();
            string batchId = (openWhenDone && parts.Count > 0) ? Guid.NewGuid().ToString("N") : "";

            var primary = new ResumableDownloadItem
            {
                Title = resolved.Title,
                GameTitle = label,
                ProductId = resolved.ProductId,
                Url = resolved.Url,
                AuthHeader = resolved.AuthHeader,
                DestDir = dir,
                OpenWhenDone = openWhenDone,
                BatchGroupId = batchId,
                Status = "Downloading…",
            };
            _downloads.Insert(0, primary);

            var partItems = new List<ResumableDownloadItem>();
            if (openWhenDone && parts.Count > 0)
            {
                foreach (var p in parts)
                {
                    if (string.IsNullOrWhiteSpace(p.Url)) continue;
                    var pi = new ResumableDownloadItem
                    {
                        Title = string.IsNullOrWhiteSpace(p.Title) ? $"{label} (Data Part)" : p.Title,
                        GameTitle = label,
                        ProductId = resolved.ProductId,
                        Url = p.Url,
                        AuthHeader = p.AuthHeader,
                        DestDir = dir,
                        OpenWhenDone = true,
                        BatchGroupId = batchId,
                        Status = "Downloading…",
                    };
                    _downloads.Insert(0, pi);
                    partItems.Add(pi);
                }
            }

            StatusText.Text = partItems.Count > 0
                ? $"Downloading {label} ({partItems.Count + 1} files). Open Downloads to view progress."
                : $"Downloading {resolved.Title}. Open Downloads to view progress.";
            NotifyDownloadsChanged();

            foreach (var pi in partItems)
                _ = RunDownloadLoopAsync(pi);
            _ = RunDownloadLoopAsync(primary);
        }
        catch (Exception ex)
        {
            StatusText.Text = ex.Message;
            MessageBox.Show(ex.Message, "Download Failed", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private void LaunchDownloadedInstallerAndRefresh(string exePath, string label)
    {
        try
        {
            StatusText.Text = $"Running installer for {label}…";
            var proc = Process.Start(new ProcessStartInfo(exePath)
            {
                UseShellExecute = true,
                WorkingDirectory = Path.GetDirectoryName(exePath) ?? "",
            });
            if (proc is not null)
            {
                _ = Task.Run(async () =>
                {
                    try
                    {
                        await proc.WaitForExitAsync();
                        Dispatcher.Invoke(() => { _ = RefreshAsync(sync: false); });
                    }
                    catch { }
                });
            }
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "Could Not Start Installer", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private async Task RunDownloadLoopAsync(ResumableDownloadItem item)
    {
        item.IsPaused = false;
        item.IsDone = false;
        item.DidFail = false;
        item.Status = "Connecting…";
        try { item.Cts?.Dispose(); } catch { }
        var cts = new CancellationTokenSource();
        item.Cts = cts;
        NotifyDownloadsChanged();

        string partPath = string.IsNullOrEmpty(item.DestPath) ? "" : item.DestPath + ".part";
        try
        {
            long existing = (!string.IsNullOrEmpty(partPath) && File.Exists(partPath)) ? new FileInfo(partPath).Length : 0;
            using var req = new System.Net.Http.HttpRequestMessage(System.Net.Http.HttpMethod.Get, item.Url);
            if (!string.IsNullOrEmpty(item.AuthHeader))
                req.Headers.TryAddWithoutValidation("Authorization", item.AuthHeader);
            if (existing > 0)
                req.Headers.Range = new System.Net.Http.Headers.RangeHeaderValue(existing, null);

            using var resp = await _http.SendAsync(req, System.Net.Http.HttpCompletionOption.ResponseHeadersRead, item.Cts.Token);
            resp.EnsureSuccessStatusCode();

            if (string.IsNullOrEmpty(item.DestPath))
            {
                var fname = ResolveDownloadFilename(resp, item.Title, item.Id);
                item.DestPath = Path.Combine(item.DestDir, fname);
                partPath = item.DestPath + ".part";
            }

            bool append = resp.StatusCode == System.Net.HttpStatusCode.PartialContent && existing > 0;
            long total = (resp.Content.Headers.ContentLength ?? 0) + (append ? existing : 0);
            if (resp.StatusCode == System.Net.HttpStatusCode.PartialContent)
            {
                var range = resp.Content.Headers.ContentRange;
                if (range is null || range.Unit != "bytes" || range.From != existing ||
                    range.To is null || range.Length is null || range.To < range.From ||
                    range.To + 1 != range.Length ||
                    (resp.Content.Headers.ContentLength is long count && count != range.To - range.From + 1))
                    throw new IOException("Download server returned an unexpected byte range.");
                total = range.Length.Value;
            }
            long done = append ? existing : 0;
            var lastUiTick = Environment.TickCount64;

            await using (var netStream = await resp.Content.ReadAsStreamAsync(item.Cts.Token))
            await using (var fileStream = new FileStream(partPath, append ? FileMode.Append : FileMode.Create, FileAccess.Write, FileShare.None))
            {
                var buf = new byte[131072];
                int read;
                while ((read = await netStream.ReadAsync(buf, item.Cts.Token)) > 0)
                {
                    await fileStream.WriteAsync(buf.AsMemory(0, read), item.Cts.Token);
                    done += read;
                    if (total > 0)
                    {
                        item.Progress = (double)done / total;
                        item.Status = $"Downloading ({(int)(item.Progress * 100)}% • {done / 1048576.0:0.0} / {total / 1048576.0:0.0} MB)";
                    }
                    else
                    {
                        item.Status = $"Downloading ({done / 1048576.0:0.0} MB)";
                    }
                    var now = Environment.TickCount64;
                    if (now - lastUiTick >= 200)
                    {
                        lastUiTick = now;
                        NotifyDownloadsChanged();
                    }
                }
            }

            if (total > 0 && done != total)
                throw new IOException("Download was interrupted or its size changed. Retry to resume.");
            File.Move(partPath, item.DestPath, overwrite: true);
            var savedName = Path.GetFileName(item.DestPath);
            item.Progress = 1.0;
            item.Status = $"Completed ({savedName})";
            item.IsDone = true;
            NotifyDownloadsChanged();

            if (item.OpenWhenDone)
            {
                Dispatcher.Invoke(() =>
                {
                    if (!string.IsNullOrEmpty(item.BatchGroupId))
                    {
                        var siblings = _downloads.Where(d => d.BatchGroupId == item.BatchGroupId).ToList();
                        if (siblings.All(d => d.IsDone) && !siblings.Any(d => d.DidFail))
                        {
                            var exeItem = siblings.FirstOrDefault(d => d.DestPath.EndsWith(".exe", StringComparison.OrdinalIgnoreCase));
                            if (exeItem is not null && File.Exists(exeItem.DestPath))
                                LaunchDownloadedInstallerAndRefresh(exeItem.DestPath, string.IsNullOrEmpty(exeItem.GameTitle) ? exeItem.Title : exeItem.GameTitle);
                        }
                        else if (!siblings.All(d => d.IsDone))
                        {
                            int rem = siblings.Count(d => !d.IsDone);
                            StatusText.Text = $"Downloaded {savedName} - waiting for {rem} remaining installer part(s)…";
                        }
                    }
                    else if (item.DestPath.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
                    {
                        LaunchDownloadedInstallerAndRefresh(item.DestPath, string.IsNullOrEmpty(item.GameTitle) ? item.Title : item.GameTitle);
                    }
                    else
                    {
                        StatusText.Text = $"Downloaded {savedName}.";
                    }
                });
            }
        }
        catch (OperationCanceledException)
        {
            if (item.IsPaused)
            {
                item.Status = $"Paused ({(int)(item.Progress * 100)}%)";
            }
            else
            {
                item.Status = "Cancelled";
                item.IsDone = true;
                item.DidFail = true;
                if (!string.IsNullOrEmpty(partPath))
                    try { File.Delete(partPath); } catch { }
            }
            NotifyDownloadsChanged();
        }
        catch (Exception ex)
        {
            item.Status = $"Failed: {ex.Message}";
            item.IsDone = true;
            item.DidFail = true;
            NotifyDownloadsChanged();
        }
        finally
        {
            if (ReferenceEquals(item.Cts, cts))
                item.Cts = null;
            try { cts.Dispose(); } catch { }
        }
    }

    private void DownloadsButton_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new Window
        {
            Title = "Downloads",
            Width = 560,
            Height = 460,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Owner = this,
        };
        StyleDialog(dlg);
        var sp = new DockPanel { Margin = new Thickness(16), LastChildFill = true };
        var host = new StackPanel();
        var scroll = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = host };

        void Rebuild()
        {
            host.Children.Clear();
            if (_downloads.Count == 0)
            {
                host.Children.Add(new TextBlock { Text = "No downloads yet.", Foreground = (Brush)FindResource("TextMuted"), Margin = new Thickness(0, 12, 0, 0) });
                return;
            }
            foreach (var d in _downloads.ToList())
            {
                var item = d;
                var card = new Border
                {
                    Background = (Brush)FindResource("CardBg"),
                    BorderBrush = (Brush)FindResource("CardBorder"),
                    BorderThickness = new Thickness(1),
                    CornerRadius = new CornerRadius(7),
                    Padding = new Thickness(10),
                    Margin = new Thickness(0, 0, 0, 8),
                };
                var box = new StackPanel();
                var top = new DockPanel();
                if (!item.IsDone)
                {
                    var cancelBtn = new Button { Content = "Cancel", Padding = new Thickness(8, 2, 8, 2), Margin = new Thickness(6, 0, 0, 0) };
                    DockPanel.SetDock(cancelBtn, Dock.Right);
                    cancelBtn.Click += (_, _) =>
                    {
                        if (item.IsPaused)
                        {
                            item.IsPaused = false;
                            item.Status = "Cancelled";
                            item.IsDone = true;
                            item.DidFail = true;
                            if (!string.IsNullOrEmpty(item.DestPath))
                                try { File.Delete(item.DestPath + ".part"); } catch { }
                            try { item.Cts?.Dispose(); } catch { }
                            item.Cts = null;
                            NotifyDownloadsChanged();
                        }
                        else
                        {
                            item.IsPaused = false;
                            item.Cts?.Cancel();
                        }
                        Rebuild();
                    };
                    top.Children.Add(cancelBtn);

                    var pauseBtn = new Button { Content = item.IsPaused ? "Resume" : "Pause", Padding = new Thickness(8, 2, 8, 2) };
                    DockPanel.SetDock(pauseBtn, Dock.Right);
                    pauseBtn.Click += (_, _) =>
                    {
                        if (item.IsPaused) _ = RunDownloadLoopAsync(item);
                        else { item.IsPaused = true; item.Cts?.Cancel(); }
                        Rebuild();
                    };
                    top.Children.Add(pauseBtn);
                }
                else if (!item.DidFail && !string.IsNullOrEmpty(item.DestPath) && File.Exists(item.DestPath))
                {
                    var openFolderBtn = new Button { Content = "Show in Folder", Padding = new Thickness(8, 2, 8, 2) };
                    DockPanel.SetDock(openFolderBtn, Dock.Right);
                    openFolderBtn.Click += (_, _) =>
                    {
                        var dir = Path.GetDirectoryName(item.DestPath);
                        if (!string.IsNullOrEmpty(dir))
                            Process.Start(new ProcessStartInfo(dir) { UseShellExecute = true });
                    };
                    top.Children.Add(openFolderBtn);
                }
                top.Children.Add(new TextBlock { Text = item.Title, FontWeight = FontWeights.SemiBold, VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis });
                box.Children.Add(top);
                box.Children.Add(new TextBlock { Text = item.Status, FontSize = 11.5, Foreground = (Brush)FindResource("TextMuted"), Margin = new Thickness(0, 3, 0, 0) });
                if (!item.IsDone)
                    box.Children.Add(new ProgressBar { Minimum = 0, Maximum = 1, Value = item.Progress, Height = 6, Margin = new Thickness(0, 6, 0, 0) });
                card.Child = box;
                host.Children.Add(card);
            }
        }

        var btnRow = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 12, 0, 0) };
        DockPanel.SetDock(btnRow, Dock.Bottom);
        var bulkBtn = new Button { Content = "Bulk Offline Backup…", Padding = new Thickness(12, 5, 12, 5), Margin = new Thickness(0, 0, 8, 0) };
        bulkBtn.Click += (_, _) => { dlg.Close(); OpenBulkBackupWindow(); };
        var clearBtn = new Button { Content = "Clear Finished", Padding = new Thickness(12, 5, 12, 5) };
        clearBtn.Click += (_, _) => { _downloads.RemoveAll(d => d.IsDone); NotifyDownloadsChanged(); Rebuild(); };
        btnRow.Children.Add(bulkBtn);
        btnRow.Children.Add(clearBtn);

        sp.Children.Add(btnRow);
        sp.Children.Add(scroll);
        dlg.Content = sp;
        _refreshDownloadsUi = Rebuild;
        dlg.Closed += (_, _) => { if (_refreshDownloadsUi == Rebuild) _refreshDownloadsUi = null; };
        Rebuild();
        dlg.ShowDialog();
    }


    private void OpenBulkBackupWindow()
    {
        var dlg = new Window
        {
            Title = "Bulk Offline Installer Backup",
            Width = 560,
            Height = 520,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Owner = this,
        };
        StyleDialog(dlg);
        var sp = new StackPanel { Margin = new Thickness(14) };
        var filterRow = new DockPanel { Margin = new Thickness(0, 0, 0, 8) };
        var sortCombo = new ComboBox { ItemsSource = new[] { "Name (A–Z)", "Largest First", "Smallest First" }, SelectedIndex = 0, Width = 140, Margin = new Thickness(8, 0, 0, 0) };
        DockPanel.SetDock(sortCombo, Dock.Right);
        var filterBox = new TextBox { ToolTip = "Filter games…" };
        filterRow.Children.Add(sortCombo);
        filterRow.Children.Add(filterBox);

        var summary = new TextBlock { Text = "Scanning owned GOG games…", Foreground = Brushes.Gray, Margin = new Thickness(0, 0, 0, 8) };
        var listHost = new StackPanel();
        var scroll = new ScrollViewer { Height = 320, Content = listHost };
        var checks = new List<(CheckBox Box, BulkBackupItemRecord Item)>();
        var allItems = new List<BulkBackupItemRecord>();
        var selectedIds = new HashSet<string>();
        var startBtn = new Button { Content = "Download Selected", Padding = new Thickness(12, 5, 12, 5), HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 8, 0, 0), IsEnabled = false };

        void RenderBulkList()
        {
            listHost.Children.Clear();
            checks.Clear();
            var q = (filterBox.Text ?? "").Trim().ToLowerInvariant();
            IEnumerable<BulkBackupItemRecord> seq = allItems;
            if (!string.IsNullOrEmpty(q))
                seq = seq.Where(it => it.GameTitle.ToLowerInvariant().Contains(q) || it.ItemName.ToLowerInvariant().Contains(q));
            seq = sortCombo.SelectedIndex switch
            {
                1 => seq.OrderByDescending(it => it.SizeBytes).ThenBy(it => it.GameTitle),
                2 => seq.OrderBy(it => it.SizeBytes).ThenBy(it => it.GameTitle),
                _ => seq.OrderBy(it => it.GameTitle).ThenBy(it => it.ItemName),
            };
            foreach (var it in seq)
            {
                var cb = new CheckBox { Content = $"{it.GameTitle} - {it.ItemName} ({it.SizeText})", IsChecked = selectedIds.Contains(it.Id), Margin = new Thickness(0, 2, 0, 2) };
                cb.Checked += (_, _) => { selectedIds.Add(it.Id); startBtn.IsEnabled = selectedIds.Count > 0; };
                cb.Unchecked += (_, _) => { selectedIds.Remove(it.Id); startBtn.IsEnabled = selectedIds.Count > 0; };
                checks.Add((cb, it));
                listHost.Children.Add(cb);
            }
            startBtn.IsEnabled = selectedIds.Count > 0;
        }

        filterBox.TextChanged += (_, _) => RenderBulkList();
        sortCombo.SelectionChanged += (_, _) => RenderBulkList();

        dlg.Loaded += async (_, _) =>
        {
            try
            {
                var res = await NebulaBridge.RunAsync<BulkScanResponse>("bulk-scan-installers", "--os", "current");
                summary.Text = $"{res.Space.Count} files • {res.Space.TotalHuman} required • {res.Space.FreeHuman} free";
                allItems.Clear();
                allItems.AddRange(res.Items);
                selectedIds.Clear();
                foreach (var it in allItems) selectedIds.Add(it.Id);
                RenderBulkList();
            }
            catch (Exception ex) { summary.Text = ex.Message; }
        };

        startBtn.Click += async (_, _) =>
        {
            var chosen = allItems.Where(it => selectedIds.Contains(it.Id)).ToList();
            dlg.Close();
            foreach (var it in chosen)
                await StartResumableDownloadAsync(it.ProductId, $"{it.GameTitle} - {it.ItemName}", it.Downlink);
        };

        sp.Children.Add(summary);
        sp.Children.Add(filterRow);
        sp.Children.Add(scroll);
        sp.Children.Add(startBtn);
        dlg.Content = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = sp };
        dlg.ShowDialog();
    }


    private void FriendsButton_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new Window
        {
            Title = "GOG Friends & Chat",
            Width = 500,
            Height = 580,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Owner = this,
        };
        StyleDialog(dlg);
        var sp = new StackPanel { Margin = new Thickness(14) };
        var statusRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 8) };
        var statusCombo = new ComboBox { ItemsSource = new[] { "online", "away", "invisible" }, SelectedIndex = 0, Width = 110, Margin = new Thickness(0, 0, 8, 0) };
        statusCombo.SelectionChanged += async (_, _) =>
        {
            if (statusCombo.SelectedItem is string st)
                await NebulaBridge.RunAsync<ActionResultResponse>("set-status", st);
        };
        var searchBox = new TextBox { Width = 220, Margin = new Thickness(0, 0, 6, 0) };
        var searchBtn = new Button { Content = "Add Friend", Padding = new Thickness(8, 2, 8, 2) };
        statusRow.Children.Add(statusCombo);
        statusRow.Children.Add(searchBox);
        statusRow.Children.Add(searchBtn);
        sp.Children.Add(statusRow);

        var status = new TextBlock { Text = "Loading friends…", Foreground = Brushes.Gray, Margin = new Thickness(0, 0, 0, 6) };
        var invHost = new StackPanel { Margin = new Thickness(0, 0, 0, 6) };
        var list = new ListBox { Height = 220, Margin = new Thickness(0, 0, 0, 8) };
        var chatHistory = new TextBox { Height = 110, IsReadOnly = true, TextWrapping = TextWrapping.Wrap, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Margin = new Thickness(0, 0, 0, 6) };
        var chatRow = new DockPanel();
        var sendBtn = new Button { Content = "Send", Padding = new Thickness(10, 3, 10, 3), Margin = new Thickness(6, 0, 0, 0) };
        DockPanel.SetDock(sendBtn, Dock.Right);
        var chatInput = new TextBox();
        chatRow.Children.Add(sendBtn);
        chatRow.Children.Add(chatInput);

        var blockedHost = new StackPanel { Margin = new Thickness(0, 8, 0, 0) };
        sp.Children.Add(status);
        sp.Children.Add(invHost);
        sp.Children.Add(list);
        sp.Children.Add(chatHistory);
        sp.Children.Add(chatRow);
        sp.Children.Add(blockedHost);
        dlg.Content = sp;

        List<FriendRecord> loadedFriends = new();
        FriendRecord? selectedFriend = null;

        async Task ReloadFriendsAsync()
        {
            var res = await NebulaBridge.RunAsync<FriendsResponse>("friends");
            var invs = await NebulaBridge.RunAsync<FriendInvitationsResponse>("friend-invitations");
            loadedFriends = res.Friends;
            status.Text = res.Friends.Count == 0 ? "No friends found." : $"{res.Friends.Count} friends • {invs.Invitations.Count} pending requests";
            list.ItemsSource = res.Friends.Select(f =>
                string.IsNullOrEmpty(f.GameTitle) ? $"{f.Username} ({f.Status})" : $"{f.Username} - Playing {f.GameTitle}"
            ).ToList();
            invHost.Children.Clear();
            foreach (var inv in invs.Invitations.Where(i => i.Direction == "incoming"))
            {
                var iv = inv;
                var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 3) };
                row.Children.Add(new TextBlock { Text = $"Request: {iv.Username}", VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 8, 0) });
                var acc = new Button { Content = "Accept", Padding = new Thickness(6, 1, 6, 1), Margin = new Thickness(0, 0, 4, 0) };
                acc.Click += async (_, _) => { await NebulaBridge.RunAsync<ActionResultResponse>("friend-action", "accept", iv.UserId); await ReloadFriendsAsync(); };
                var dec = new Button { Content = "Decline", Padding = new Thickness(6, 1, 6, 1) };
                dec.Click += async (_, _) => { await NebulaBridge.RunAsync<ActionResultResponse>("friend-action", "decline", iv.UserId); await ReloadFriendsAsync(); };
                row.Children.Add(acc);
                row.Children.Add(dec);
                invHost.Children.Add(row);
            }
            blockedHost.Children.Clear();
            try
            {
                var blk = await NebulaBridge.RunAsync<UserSearchResponse>("blocked-users");
                if (blk.Users.Count > 0)
                {
                    blockedHost.Children.Add(new TextBlock { Text = "Blocked Users", FontWeight = FontWeights.Bold, Margin = new Thickness(0, 0, 0, 4) });
                    foreach (var bu in blk.Users)
                    {
                        var u = bu;
                        var bRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 3) };
                        bRow.Children.Add(new TextBlock { Text = u.Username, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 8, 0) });
                        var ub = new Button { Content = "Unblock", Padding = new Thickness(6, 1, 6, 1) };
                        ub.Click += async (_, _) =>
                        {
                            var ur = await NebulaBridge.RunAsync<ActionResultResponse>("unblock-user", u.UserId);
                            status.Text = ur.Message;
                            if (ur.Ok) await ReloadFriendsAsync();
                        };
                        bRow.Children.Add(ub);
                        blockedHost.Children.Add(bRow);
                    }
                }
            }
            catch { }
        }

        searchBtn.Click += async (_, _) =>
        {
            var q = searchBox.Text.Trim();
            if (string.IsNullOrEmpty(q)) return;
            var res = await NebulaBridge.RunAsync<UserSearchResponse>("friend-search", q);
            if (res.Users.Count > 0)
            {
                var r = await NebulaBridge.RunAsync<ActionResultResponse>("friend-action", "send", res.Users[0].UserId);
                status.Text = r.Message;
                await ReloadFriendsAsync();
            }
            else status.Text = "No matching GOG user found.";
        };

        list.SelectionChanged += async (_, _) =>
        {
            if (list.SelectedIndex >= 0 && list.SelectedIndex < loadedFriends.Count)
            {
                selectedFriend = loadedFriends[list.SelectedIndex];
                var hist = await NebulaBridge.RunAsync<ChatHistoryResponse>("chat-history", selectedFriend.UserId, "--friend-name", selectedFriend.Username);
                chatHistory.Text = string.Join(Environment.NewLine, hist.Messages.Select(m => $"{m.SenderName}: {m.Body}"));
            }
        };

        sendBtn.Click += async (_, _) =>
        {
            if (selectedFriend is null || string.IsNullOrWhiteSpace(chatInput.Text)) return;
            var msg = chatInput.Text.Trim();
            chatInput.Text = "";
            await NebulaBridge.RunAsync<ActionResultResponse>("chat-send", selectedFriend.UserId, msg);
            var hist = await NebulaBridge.RunAsync<ChatHistoryResponse>("chat-history", selectedFriend.UserId, "--friend-name", selectedFriend.Username);
            chatHistory.Text = string.Join(Environment.NewLine, hist.Messages.Select(m => $"{m.SenderName}: {m.Body}"));
        };

        dlg.Loaded += async (_, _) =>
        {
            try { await ReloadFriendsAsync(); }
            catch (Exception ex) { status.Text = ex.Message; }
        };
        dlg.ShowDialog();
    }


    private void PreferencesButton_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new Window
        {
            Title = "Preferences",
            Width = 480,
            Height = 520,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            ResizeMode = ResizeMode.NoResize,
            Owner = this,
        };
        StyleDialog(dlg);
        var content = new StackPanel { Margin = new Thickness(18) };
        var sections = new Dictionary<string, StackPanel>();
        StackPanel Section(string id)
        {
            if (sections.TryGetValue(id, out var existing)) return existing;
            var definition = UiCatalog.PreferenceSections.First(item => item.Id == id);
            var panel = new StackPanel();
            panel.Children.Add(new TextBlock { Text = definition.Label, FontWeight = FontWeights.Bold, Margin = new Thickness(0, 0, 0, 6) });
            sections.Add(id, panel);
            return panel;
        }
        var sp = Section("dosbox");
        var dosboxBtn = new Button { Content = "Install / Update DOSBox Staging (x64)", Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(0, 0, 0, 10), HorizontalAlignment = HorizontalAlignment.Left };
        dosboxBtn.Click += async (_, _) =>
        {
            dosboxBtn.IsEnabled = false;
            dosboxBtn.Content = "Installing DOSBox Staging…";
            try
            {
                await NebulaBridge.RunAsync<Dictionary<string, object>>("install-dosbox-staging");
                dosboxBtn.Content = "DOSBox Staging Installed ✓";
            }
            catch (Exception ex) { StatusText.Text = ex.Message; dosboxBtn.Content = "Install / Update DOSBox Staging (x64)"; }
            finally { dosboxBtn.IsEnabled = true; }
        };
        sp.Children.Add(dosboxBtn);

        sp = Section("accounts");
        foreach (var acc in _accounts)
        {
            var a = acc;
            var row = new DockPanel { Margin = new Thickness(0, 0, 0, 4) };
            var rmBtn = new Button { Content = a.Active ? "Sign Out" : "Remove", Padding = new Thickness(8, 2, 8, 2), Margin = new Thickness(4, 0, 0, 0) };
            DockPanel.SetDock(rmBtn, Dock.Right);
            rmBtn.Click += async (_, _) =>
            {
                await NebulaBridge.RunAsync<AuthStatusResponse>("account-remove", a.UserId);
                ShowLibraryPage();
                _activeSavedView = null;
                dlg.Close();
                await RefreshAsync(sync: false);
            };
            row.Children.Add(rmBtn);
            if (!a.Active)
            {
                var swBtn = new Button { Content = "Switch", Padding = new Thickness(8, 2, 8, 2) };
                DockPanel.SetDock(swBtn, Dock.Right);
                swBtn.Click += async (_, _) =>
                {
                    await NebulaBridge.RunAsync<Dictionary<string, object>>("account-switch", a.UserId);
                    ShowLibraryPage();
                    _activeSavedView = null;
                    dlg.Close();
                    await RefreshAsync(sync: true);
                };
                row.Children.Add(swBtn);
            }
            row.Children.Add(new TextBlock { Text = a.Active ? $"{a.Username} (Active)" : a.Username, VerticalAlignment = VerticalAlignment.Center });
            sp.Children.Add(row);
        }
        var addAccBtn = new Button { Content = _accounts.Count > 0 ? "Add Another GOG Account…" : "Sign In to GOG…", Padding = new Thickness(10, 4, 10, 4), HorizontalAlignment = HorizontalAlignment.Left, Margin = new Thickness(0, 2, 0, 12) };
        addAccBtn.Click += async (_, _) =>
        {
            dlg.Close();
            await SignInNewAccountAsync();
        };
        sp.Children.Add(addAccBtn);
        sp = Section("downloads");
        var bonusCheck = new CheckBox { Content = "Always Download Bonus Content with games", IsChecked = _autoFetchBonus, Margin = new Thickness(0, 0, 0, 10) };
        bonusCheck.Click += async (_, _) =>
        {
            _autoFetchBonus = bonusCheck.IsChecked == true;
            await NebulaBridge.RunAsync<ConfigRecord>("config-set", "--auto-fetch-bonus-content", _autoFetchBonus ? "true" : "false");
        };
        sp.Children.Add(bonusCheck);

        sp = Section("galaxy");
        var cometCheck = new CheckBox { Content = "Enable Comet In-Game GOG Galaxy SDK Bridge", Margin = new Thickness(0, 0, 0, 6) };
        var cometBtn = new Button { Content = "Download Comet", Padding = new Thickness(12, 5, 12, 5), HorizontalAlignment = HorizontalAlignment.Left, Margin = new Thickness(0, 0, 0, 12) };
        dlg.Loaded += async (_, _) =>
        {
            try
            {
                var st = await NebulaBridge.RunAsync<CometStatusResponse>("comet-status");
                cometCheck.IsChecked = st.Enabled;
                cometBtn.Content = st.Installed ? $"Update Comet ({st.Version})" : "Download Comet";
            }
            catch { }
        };
        cometCheck.Click += async (_, _) =>
        {
            await NebulaBridge.RunAsync<ConfigRecord>("config-set", "--enable-comet", cometCheck.IsChecked == true ? "true" : "false");
        };
        cometBtn.Click += async (_, _) =>
        {
            cometBtn.IsEnabled = false;
            try
            {
                await NebulaBridge.RunAsync<Dictionary<string, object>>("comet-install");
                cometBtn.Content = "Comet Installed";
            }
            catch (Exception ex) { MessageBox.Show(ex.Message, "Comet Download Failed", MessageBoxButton.OK, MessageBoxImage.Warning); }
            cometBtn.IsEnabled = true;
        };
        sp.Children.Add(cometCheck);
        sp.Children.Add(cometBtn);

        var autoCloudCheck = new CheckBox { Content = "Automatic Cloud Save Sync (on launch & exit)", IsChecked = _autoCloudSync, Margin = new Thickness(0, 0, 0, 6) };
        autoCloudCheck.Click += async (_, _) =>
        {
            var config = await NebulaBridge.RunAsync<ConfigRecord>("config-set", "--auto-cloud-sync", autoCloudCheck.IsChecked == true ? "true" : "false");
            _autoCloudSync = config.AutoCloudSync;
        };
        sp.Children.Add(autoCloudCheck);

        sp = Section("backup");
        var syncRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 10) };
        var gogTagBtn = new Button { Content = "Sync GOG Tags & Hidden", Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(0, 0, 6, 0) };
        gogTagBtn.Click += async (_, _) =>
        {
            await NebulaBridge.RunAsync<Dictionary<string, int>>("sync-gog-tags");
            StatusText.Text = "Synced GOG account tags and hidden games.";
            await RefreshAsync(sync: false);
        };
        var folderSyncBtn = new Button { Content = "Sync Folder Now", Padding = new Thickness(10, 4, 10, 4) };
        folderSyncBtn.Click += async (_, _) =>
        {
            var r = await NebulaBridge.RunAsync<SyncFolderResponse>("sync-folder");
            StatusText.Text = r.Ok ? "Synced library metadata." : r.Error;
            await RefreshAsync(sync: false);
        };
        syncRow.Children.Add(gogTagBtn);
        syncRow.Children.Add(folderSyncBtn);
        sp.Children.Add(syncRow);

        var notifCheck = new CheckBox { Content = "Enable Desktop Notifications", IsChecked = _enableNotifications, Margin = new Thickness(0, 0, 0, 12) };
        notifCheck.Click += async (_, _) =>
        {
            var config = await NebulaBridge.RunAsync<ConfigRecord>("config-set", "--enable-notifications", notifCheck.IsChecked == true ? "true" : "false");
            _enableNotifications = config.EnableNotifications;
        };
        Section("galaxy").Children.Add(notifCheck);

        sp = Section("appearance");
        sp.Children.Add(new TextBlock { Text = "Theme", Margin = new Thickness(0, 0, 0, 4) });
        var themeCombo = new ComboBox { Margin = new Thickness(0, 0, 0, 12) };
        foreach (var option in UiCatalog.ThemeOptions)
        {
            var item = new ComboBoxItem { Content = option.Label, Tag = option.Id };
            themeCombo.Items.Add(item);
            if (option.Id == _theme) themeCombo.SelectedItem = item;
        }
        if (themeCombo.SelectedIndex < 0)
            themeCombo.SelectedItem = themeCombo.Items.Cast<ComboBoxItem>().First(item => (string)item.Tag == "system");
        themeCombo.SelectionChanged += async (_, _) =>
        {
            if (themeCombo.SelectedItem is ComboBoxItem cbi && cbi.Tag is string th)
            {
                _theme = th;
                ApplyTheme(th);
                ApplyFilter();
                try { await NebulaBridge.RunAsync<ConfigRecord>("config-set", "--theme", th); }
                catch { }
            }
        };
        sp.Children.Add(themeCombo);

        sp = Section("reset");
        var resetBtn = new Button
        {
            Content = "Reset Everything to Default…",
            Padding = new Thickness(12, 6, 12, 6),
            Foreground = Brushes.IndianRed,
            HorizontalAlignment = HorizontalAlignment.Left,
            Margin = new Thickness(0, 0, 0, 10),
        };
        resetBtn.Click += async (_, _) =>
        {
            var confirm = MessageBox.Show(
                "This signs out of all GOG accounts and clears settings, tags, saved views, playtime, and caches.\n\nInstalled game files on disk will not be deleted.",
                "Reset Everything to Default?",
                MessageBoxButton.YesNo,
                MessageBoxImage.Warning);
            if (confirm != MessageBoxResult.Yes) return;
            try { await NebulaBridge.RunAsync<Dictionary<string, bool>>("reset-all"); }
            catch { }
            _dismissedOnboarding = false;
            ShowLibraryPage();
            _dockedChatFriend = null;
            DockedChatPanel.Visibility = Visibility.Collapsed;
            DockedChatSplitter.Visibility = Visibility.Collapsed;
            ChatColumn.Width = new GridLength(0);
            _theme = "system";
            ApplyTheme("system");
            dlg.Close();
            await RefreshAsync(sync: false);
        };
        sp.Children.Add(resetBtn);

        var backupRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 14) };
        var expBtn = new Button { Content = "Export Backup (.zip)…", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 8, 0) };
        expBtn.Click += async (_, _) =>
        {
            var sfd = new SaveFileDialog { Filter = "ZIP Archive (*.zip)|*.zip", FileName = "nebula-backup.zip" };
            if (sfd.ShowDialog() == true)
            {
                var r = await NebulaBridge.RunAsync<BackupResponse>("backup-export", sfd.FileName);
                MessageBox.Show($"Exported {r.Files} database files and {r.Covers} covers.", "Backup Complete", MessageBoxButton.OK, MessageBoxImage.Information);
            }
        };
        var impBtn = new Button { Content = "Restore Backup…", Padding = new Thickness(12, 6, 12, 6) };
        impBtn.Click += async (_, _) =>
        {
            var ofd = new OpenFileDialog { Filter = "ZIP Archive (*.zip)|*.zip" };
            if (ofd.ShowDialog() == true)
            {
                var r = await NebulaBridge.RunAsync<BackupResponse>("backup-import", ofd.FileName);
                MessageBox.Show($"Restored {r.Files} database files and {r.Covers} covers.", "Restore Complete", MessageBoxButton.OK, MessageBoxImage.Information);
                await RefreshAsync(sync: false);
            }
        };
        backupRow.Children.Add(expBtn);
        backupRow.Children.Add(impBtn);
        Section("backup").Children.Add(backupRow);

        var updBtn = new Button { Content = "Check for Updates", Padding = new Thickness(12, 6, 12, 6), HorizontalAlignment = HorizontalAlignment.Left, Margin = new Thickness(0, 0, 0, 16) };
        updBtn.Click += async (_, _) => await CheckForUpdateAsync(silent: false);
        Section("updates").Children.Add(updBtn);

        foreach (var definition in UiCatalog.PreferenceSections)
            if (sections.TryGetValue(definition.Id, out var panel)) content.Children.Add(panel);

        var closeBtn = new Button { Content = "Close", Padding = new Thickness(16, 6, 16, 6), HorizontalAlignment = HorizontalAlignment.Right, IsCancel = true };
        content.Children.Add(closeBtn);
        dlg.Content = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = content };
        dlg.ShowDialog();
    }


    private async void AuthButton_Click(object sender, RoutedEventArgs e)
    {
        if (_signedIn)
        {
            await NebulaBridge.RunAsync<Dictionary<string, bool>>("sign-out");
            ShowLibraryPage();
            _activeSavedView = null;
            await RefreshAsync(sync: false);
            return;
        }
        await SignInNewAccountAsync();
    }

    private async Task SignInNewAccountAsync()
    {
        try
        {
            var login = await NebulaBridge.RunAsync<LoginUrlResponse>("login-url");
            var dlg = new GogLoginWindow(this, login.Url, login.SuccessPrefix);
            StyleDialog(dlg);
            if (dlg.ShowDialog() == true && !string.IsNullOrWhiteSpace(dlg.RedirectUrl))
            {
                StatusText.Text = "Signing in to GOG…";
                await NebulaBridge.RunAsync<Dictionary<string, string>>("exchange-code", dlg.RedirectUrl);
                _dismissedOnboarding = true;
                await RefreshAsync(sync: true);
            }
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "Sign-In Failed", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    private void ShowScreenshotLightbox(List<string> urls, int startIdx)
    {
        if (urls.Count == 0) return;
        int idx = Math.Clamp(startIdx, 0, urls.Count - 1);
        var dlg = new Window
        {
            Title = $"Screenshot {idx + 1} of {urls.Count}",
            Width = 900,
            Height = 580,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Owner = this,
            Background = Brushes.Black,
        };
        var dock = new DockPanel();
        var topBar = new DockPanel { Background = new SolidColorBrush(Color.FromRgb(30, 30, 30)), LastChildFill = false };
        var titleLbl = new TextBlock { Foreground = Brushes.White, FontWeight = FontWeights.SemiBold, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(12, 8, 12, 8) };
        DockPanel.SetDock(titleLbl, Dock.Left);
        topBar.Children.Add(titleLbl);

        var closeBtn = new Button { Content = "Close", Padding = new Thickness(12, 4, 12, 4), Margin = new Thickness(6), IsCancel = true };
        DockPanel.SetDock(closeBtn, Dock.Right);
        topBar.Children.Add(closeBtn);

        var img = new Image { Stretch = Stretch.Uniform, Margin = new Thickness(12) };
        void Show(int newIdx)
        {
            idx = (newIdx % urls.Count + urls.Count) % urls.Count;
            dlg.Title = $"Screenshot {idx + 1} of {urls.Count}";
            titleLbl.Text = dlg.Title;
            if (Uri.TryCreate(urls[idx], UriKind.Absolute, out var u))
                img.Source = new BitmapImage(u);
        }

        if (urls.Count > 1)
        {
            var nextBtn = new Button { Content = "Next ›", Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(4, 6, 4, 6) };
            var prevBtn = new Button { Content = "‹ Prev", Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(4, 6, 4, 6) };
            nextBtn.Click += (_, _) => Show(idx + 1);
            prevBtn.Click += (_, _) => Show(idx - 1);
            DockPanel.SetDock(nextBtn, Dock.Right);
            DockPanel.SetDock(prevBtn, Dock.Right);
            topBar.Children.Add(nextBtn);
            topBar.Children.Add(prevBtn);
        }

        DockPanel.SetDock(topBar, Dock.Top);
        dock.Children.Add(topBar);
        dock.Children.Add(img);
        dlg.Content = dock;
        Show(idx);
        dlg.ShowDialog();
    }

    private void OpenTrailerPlayer(string gameTitle, StoreVideoRecord video)
    {
        var watchUrl = !string.IsNullOrEmpty(video.WatchUrl) ? video.WatchUrl : video.VideoUrl;
        if (!Uri.TryCreate(video.VideoUrl, UriKind.Absolute, out var embedUri))
        {
            if (Uri.TryCreate(watchUrl, UriKind.Absolute, out _))
                Process.Start(new ProcessStartInfo(watchUrl) { UseShellExecute = true });
            return;
        }

        var dlg = new Window
        {
            Title = $"{gameTitle} - {(string.IsNullOrEmpty(video.Title) ? "Trailer" : video.Title)}",
            Width = 900,
            Height = 560,
            MinWidth = 640,
            MinHeight = 400,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Owner = this,
            Background = Brushes.Black,
        };
        StyleDialog(dlg);

        var dock = new DockPanel();
        var topBar = new DockPanel
        {
            Background = (Brush)FindResource("SidebarBg"),
            LastChildFill = true,
        };
        var topBorder = new Border
        {
            BorderBrush = (Brush)FindResource("DividerBrush"),
            BorderThickness = new Thickness(0, 0, 0, 1),
            Padding = new Thickness(14, 8, 14, 8),
            Child = topBar,
        };
        var closeBtn = new Button { Content = "Close", Foreground = (Brush)FindResource("TextPrimary"), Style = (Style)FindResource("ToolbarButtonStyle"), Padding = new Thickness(12, 5, 12, 5), Margin = new Thickness(6, 0, 0, 0), IsCancel = true };
        DockPanel.SetDock(closeBtn, Dock.Right);
        topBar.Children.Add(closeBtn);

        if (Uri.TryCreate(watchUrl, UriKind.Absolute, out _))
        {
            var openBtn = new Button { Content = "Open in Browser", Foreground = (Brush)FindResource("TextPrimary"), Style = (Style)FindResource("ToolbarButtonStyle"), Padding = new Thickness(12, 5, 12, 5) };
            openBtn.Click += (_, _) => Process.Start(new ProcessStartInfo(watchUrl) { UseShellExecute = true });
            DockPanel.SetDock(openBtn, Dock.Right);
            topBar.Children.Add(openBtn);
        }

        topBar.Children.Add(new TextBlock
        {
            Text = $"{gameTitle}  •  {(string.IsNullOrEmpty(video.Title) ? "Official Trailer" : video.Title)}",
            Foreground = (Brush)FindResource("TextPrimary"),
            FontWeight = FontWeights.SemiBold,
            FontSize = 13.5,
            VerticalAlignment = VerticalAlignment.Center,
            TextTrimming = TextTrimming.CharacterEllipsis,
        });

        DockPanel.SetDock(topBorder, Dock.Top);
        dock.Children.Add(topBorder);

        var web = new Microsoft.Web.WebView2.Wpf.WebView2();
        dock.Children.Add(web);
        dlg.Content = dock;
        dlg.Loaded += async (_, _) =>
        {
            try
            {
                var webViewDir = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "Nebula",
                    "WebView2"
                );
                var env = await Microsoft.Web.WebView2.Core.CoreWebView2Environment.CreateAsync(null, webViewDir);
                await web.EnsureCoreWebView2Async(env);
                var request = web.CoreWebView2.Environment.CreateWebResourceRequest(
                    embedUri.ToString(), "GET", null,
                    "Referer: https://io.github.coreydwillis.nebula/\r\n");
                web.CoreWebView2.NavigateWithWebResourceRequest(request);
            }
            catch
            {
                if (Uri.TryCreate(watchUrl, UriKind.Absolute, out _))
                    Process.Start(new ProcessStartInfo(watchUrl) { UseShellExecute = true });
                dlg.Close();
            }
        };
        dlg.Closed += (_, _) =>
        {
            try { web.Dispose(); } catch { }
        };
        dlg.ShowDialog();
    }

    private static bool IsWindowsDarkMode()
    {
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize");
            var val = key?.GetValue("AppsUseLightTheme");
            return val is int i && i == 0;
        }
        catch { return false; }
    }

    [System.Runtime.InteropServices.DllImport("dwmapi.dll")]
    private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);

    private static void StyleWindowHandle(Window w, bool dark)
    {
        try
        {
            var hwnd = new System.Windows.Interop.WindowInteropHelper(w).Handle;
            if (hwnd == IntPtr.Zero) return;
            int val = dark ? 1 : 0;
            if (DwmSetWindowAttribute(hwnd, 20, ref val, sizeof(int)) != 0)
                DwmSetWindowAttribute(hwnd, 19, ref val, sizeof(int));
        }
        catch { }
    }

    private void StyleWindowFrame(bool dark) => StyleWindowHandle(this, dark);

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);
        bool dark = _theme == "dark" || (_theme == "system" && IsWindowsDarkMode());
        StyleWindowFrame(dark);
    }

    private void ApplyTheme(string theme)
    {
        bool dark = theme == "dark" || (theme == "system" && IsWindowsDarkMode());
        try
        {
            Application.Current.ThemeMode = theme == "dark" ? ThemeMode.Dark
                : theme == "light" ? ThemeMode.Light
                : ThemeMode.System;
        }
        catch { }
        StyleWindowFrame(dark);
        Resources["WindowBg"] = new SolidColorBrush(dark ? Color.FromRgb(32, 32, 32) : Color.FromRgb(243, 243, 243));
        Resources["SidebarBg"] = new SolidColorBrush(dark ? Color.FromRgb(36, 36, 36) : Color.FromRgb(249, 249, 249));
        Resources["InspectorBg"] = new SolidColorBrush(dark ? Color.FromRgb(32, 32, 32) : Color.FromRgb(249, 249, 249));
        Resources["CardBg"] = new SolidColorBrush(dark ? Color.FromRgb(43, 43, 43) : Color.FromRgb(255, 255, 255));
        Resources["CardBorder"] = new SolidColorBrush(dark ? Color.FromRgb(58, 58, 58) : Color.FromRgb(229, 229, 229));
        Resources["DividerBrush"] = new SolidColorBrush(dark ? Color.FromRgb(51, 51, 51) : Color.FromRgb(229, 229, 229));
        Resources["TextPrimary"] = new SolidColorBrush(dark ? Color.FromRgb(255, 255, 255) : Color.FromRgb(26, 26, 26));
        Resources["TextMuted"] = new SolidColorBrush(dark ? Color.FromRgb(185, 185, 190) : Color.FromRgb(93, 93, 93));
        Resources["ChatHistoryBg"] = new SolidColorBrush(dark ? Color.FromRgb(38, 38, 38) : Color.FromRgb(250, 250, 250));
        Color baseAccent = SystemParameters.WindowGlassColor;
        if (baseAccent.A < 200 || (baseAccent.R < 20 && baseAccent.G < 20 && baseAccent.B < 20))
            baseAccent = Color.FromRgb(0, 103, 192);
        static Color BlendColor(Color a, Color b, double t) => Color.FromRgb(
            (byte)Math.Clamp(Math.Round(a.R + (b.R - a.R) * t), 0, 255),
            (byte)Math.Clamp(Math.Round(a.G + (b.G - a.G) * t), 0, 255),
            (byte)Math.Clamp(Math.Round(a.B + (b.B - a.B) * t), 0, 255));
        var accent = dark ? BlendColor(baseAccent, Colors.White, 0.28) : BlendColor(baseAccent, Colors.Black, 0.08);
        var accentHover = dark ? BlendColor(accent, Colors.White, 0.14) : BlendColor(accent, Colors.White, 0.12);
        double lum = accent.R * 0.299 + accent.G * 0.587 + accent.B * 0.114;
        var accentFg = lum > 150 ? Color.FromRgb(18, 18, 18) : Color.FromRgb(255, 255, 255);
        Resources["AccentBrush"] = new SolidColorBrush(accent);
        Resources["AccentHoverBrush"] = new SolidColorBrush(accentHover);
        Resources["AccentFgBrush"] = new SolidColorBrush(accentFg);
        UpdateViewModeButtons();
    }

    private string? PromptInput(string title, string prompt)
    {
        var dialog = new Window
        {
            Title = title,
            Width = 480,
            Height = UiCatalog.HeroHeight,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            ResizeMode = ResizeMode.NoResize,
            Owner = this,
        };
        StyleDialog(dialog);
        var panel = new StackPanel { Margin = new Thickness(16) };
        panel.Children.Add(new TextBlock { Text = prompt, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 10) });
        var inputBox = new TextBox { Padding = new Thickness(6, 4, 6, 4), Margin = new Thickness(0, 0, 0, 12) };
        panel.Children.Add(inputBox);
        var btnRow = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        var cancelBtn = new Button { Content = "Cancel", Padding = new Thickness(14, 5, 14, 5), Margin = new Thickness(0, 0, 8, 0), IsCancel = true };
        var okBtn = new Button { Content = "OK", Padding = new Thickness(14, 5, 14, 5), IsDefault = true };
        okBtn.Click += (_, _) => { dialog.DialogResult = true; dialog.Close(); };
        btnRow.Children.Add(cancelBtn);
        btnRow.Children.Add(okBtn);
        panel.Children.Add(btnRow);
        dialog.Content = panel;
        return dialog.ShowDialog() == true ? inputBox.Text.Trim() : null;
    }
}
