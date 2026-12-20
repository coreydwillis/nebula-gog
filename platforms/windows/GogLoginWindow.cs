using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace Nebula;

/// <summary>
/// Embedded GOG sign-in window, matching the Linux WebKit login dialog and the
/// macOS WKWebView sheet. The login URL and success prefix both come from the
/// shared Python core (cli_bridge login-url), so the OAuth flow is identical
/// on every platform. Falls back to browser + paste only if WebView2 is missing.
/// </summary>
public sealed class GogLoginWindow : Window
{
    private readonly string _loginUrl;
    private readonly string _successPrefix;
    private readonly Grid _root = new();
    private readonly TextBlock _status = new() { Foreground = System.Windows.Media.Brushes.Gray, TextWrapping = TextWrapping.Wrap };
    private WebView2? _web;
    private string? _tempDataDir;
    private bool _handled;

    /// <summary>The captured on_login_success redirect URL, or null if cancelled.</summary>
    public string? RedirectUrl { get; private set; }

    public GogLoginWindow(Window owner, string loginUrl, string successPrefix)
    {
        Owner = owner;
        Title = "Sign In to GOG";
        Width = 520;
        Height = 660;
        WindowStartupLocation = WindowStartupLocation.CenterOwner;
        _loginUrl = loginUrl;
        _successPrefix = successPrefix;
        Content = _root;
        Loaded += async (_, _) => await InitWebViewAsync();
        Closed += (_, _) => CleanupWebView();
    }

    private async Task InitWebViewAsync()
    {
        try
        {
            // Isolated, throwaway profile so a previous GOG web login never leaks in.
            var dataDir = Path.Combine(Path.GetTempPath(), "Nebula-GogLogin-" + Guid.NewGuid().ToString("N"));
            _tempDataDir = dataDir;
            var env = await CoreWebView2Environment.CreateAsync(null, dataDir);
            var web = new WebView2();
            _web = web;
            _root.Children.Add(web);
            await web.EnsureCoreWebView2Async(env);
            web.CoreWebView2.NavigationStarting += OnNavigationStarting;
            web.CoreWebView2.Navigate(_loginUrl);
        }
        catch (Exception)
        {
            ShowBrowserFallback("Embedded sign-in needs the Microsoft Edge WebView2 Runtime, which ships with Windows 10 and 11. You can sign in with your browser instead.");
        }
    }

    private void CleanupWebView()
    {
        try { _web?.Dispose(); } catch { }
        _web = null;
        var dir = _tempDataDir;
        _tempDataDir = null;
        if (!string.IsNullOrEmpty(dir))
        {
            _ = Task.Run(async () =>
            {
                for (int i = 0; i < 6; i++)
                {
                    try
                    {
                        if (Directory.Exists(dir))
                            Directory.Delete(dir, recursive: true);
                        break;
                    }
                    catch
                    {
                        await Task.Delay(300);
                    }
                }
            });
        }
    }

    private void OnNavigationStarting(object? sender, CoreWebView2NavigationStartingEventArgs e)
    {
        if (_handled || !e.Uri.StartsWith(_successPrefix, StringComparison.OrdinalIgnoreCase))
            return;
        _handled = true;
        e.Cancel = true;
        RedirectUrl = e.Uri;
        DialogResult = true;
        Close();
    }

    private void ShowBrowserFallback(string reason)
    {
        _root.Children.Clear();
        var sp = new StackPanel { Margin = new Thickness(20) };
        sp.Children.Add(new TextBlock { Text = "Sign In to GOG", FontSize = 20, FontWeight = FontWeights.Bold, Margin = new Thickness(0, 0, 0, 8) });
        _status.Text = reason;
        sp.Children.Add(_status);
        var open = new Button { Content = "Open GOG Sign-In in Browser", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 14, 0, 10), HorizontalAlignment = HorizontalAlignment.Left };
        open.Click += (_, _) => Process.Start(new ProcessStartInfo(_loginUrl) { UseShellExecute = true });
        sp.Children.Add(open);
        sp.Children.Add(new TextBlock { Text = "After signing in, copy the full address starting with embed.gog.com/on_login_success and paste it here:", TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 6) });
        var box = new TextBox { Padding = new Thickness(6, 4, 6, 4), Margin = new Thickness(0, 0, 0, 12) };
        sp.Children.Add(box);
        var row = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        var cancel = new Button { Content = "Cancel", Padding = new Thickness(14, 5, 14, 5), Margin = new Thickness(0, 0, 8, 0), IsCancel = true };
        var ok = new Button { Content = "Complete Sign-In", Padding = new Thickness(14, 5, 14, 5), IsDefault = true };
        ok.Click += (_, _) =>
        {
            if (string.IsNullOrWhiteSpace(box.Text)) return;
            RedirectUrl = box.Text.Trim();
            DialogResult = true;
            Close();
        };
        row.Children.Add(cancel);
        row.Children.Add(ok);
        sp.Children.Add(row);
        _root.Children.Add(sp);
    }
}
