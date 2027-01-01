# Shared native UI catalog

The source of truth is `nebula_app/core/ui_catalog.json`. It defines versioned
game detail section IDs, their order, shared dimensions and inline display defaults. GTK reads it directly.
WPF and SwiftUI use generated constants so their packaged apps need no runtime
Python dependency for layout. Run `python scripts/generate_ui_catalog.py` after
editing the catalog and commit both generated files. CI checks for stale output.

Each native adapter supplies the content and interactions for each ID. WPF creates
section hosts in catalog order, GTK inserts sections by catalog rank, and SwiftUI
requests each section in order. Native controls retain their platform accessibility
and keyboard behavior. Add a renderer and a test on each platform when adding an ID.
The library view switcher also uses catalog IDs, labels and ordering. GTK supplies native icons, WPF creates native buttons, and SwiftUI uses a generated view mode enum. Sidebar navigation also uses catalog IDs, labels and ordering. All platforms expose Linux, macOS and Windows filters. Appearance theme choices now share catalog IDs, labels and ordering as well. Preferences sections now share labels, order and platform availability. Each native renderer supplies the controls for its supported sections. Cloud save actions also share IDs, labels and primary-action styling. Game hero actions share visibility rules for installed games, folders and installs. Remaining action definitions are tracked in issue #37.

The platform parity workflow captures light and dark game pages and publishes a
`game-detail-comparison` contact sheet. Review the sheet alongside the original
captures for ordering, typography, spacing, visibility and control behavior.
Native controls can differ in appearance. The three previews use the shared
`parity/fixtures/game-detail.json` fixture. Regenerate the native constants with
`python scripts/generate_ui_catalog.py` after changing it. Windows captures the
game scroll viewport, and the sheet scales each capture to the same width and
crops to the common visible height. Linux window decorations can still appear.
The sheet is a visual review aid. It does not certify pixel equivalence or
replace native interaction tests. Original captures remain available in CI.

To compare downloaded artifacts locally, install Pillow and run
`python scripts/compare_ui_captures.py <artifact-directory> <output.png>`.
