using System.Windows;
using System.Windows.Controls;

namespace Nebula;

public partial class MainWindow
{
    private Dictionary<string, StackPanel> CreateDetailSections()
    {
        DetailPanel.MaxWidth = UiCatalog.ContentWidth;
        var sections = new Dictionary<string, StackPanel>();
        foreach (var id in UiCatalog.GameDetailSections)
        {
            var host = new StackPanel { Tag = id, Visibility = Visibility.Collapsed };
            sections[id] = host;
            DetailPanel.Children.Add(host);
        }
        return sections;
    }
}
