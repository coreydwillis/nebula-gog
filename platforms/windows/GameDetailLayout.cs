using System.Windows;
using System.Windows.Controls;

namespace Nebula;

public partial class MainWindow
{
    private static readonly string[] DetailSectionOrder =
    [
        "hero", "compatibility", "about", "enhancements", "dlc", "achievements",
        "stats", "reviews", "cloud", "installation", "builds", "tags", "personal", "downloads",
    ];

    private Dictionary<string, StackPanel> CreateDetailSections()
    {
        var sections = new Dictionary<string, StackPanel>();
        foreach (var id in DetailSectionOrder)
        {
            var host = new StackPanel { Tag = id, Visibility = Visibility.Collapsed };
            sections[id] = host;
            DetailPanel.Children.Add(host);
        }
        return sections;
    }
}
