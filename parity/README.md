# Platform parity

The feature contract in `parity/features.json` records user-facing capabilities and source evidence for Linux, macOS, and Windows. Run `python scripts/check_parity.py` from the repository root. The checker fails when a platform or its declared evidence is missing and publishes source locations in the GitHub Actions summary.

Native build and unit-test jobs remain in the repository's existing CI workflow. Windows also runs the launcher with `--navigation-test` where supported. These checks cover page visibility and navigation state. They do not establish visual equivalence, accessibility compliance, or successful interaction with a running game. Review native builds on each OS for layout, keyboard access, scaling, and real operations.

When adding a feature, update the contract with the UI entry points and relevant action handlers for each platform. Use multiple evidence entries to check both the visible control and its handler. Record intentional OS-specific behavior in the feature description or platform notes. Avoid evidence consisting only of comments or documentation.

The parity workflow also builds the SwiftUI frontend on macOS, compiles Linux frontend sources, and exercises the Windows UI. Existing CI runs the platform builds and shared behavioral tests. Windows capture artifacts support manual visual review.

## Linux baseline

The Linux UI job runs GTK under Xvfb with an empty home directory. It checks startup, uncaught Python exceptions, window dimensions and rendered colors, and uploads a screenshot and log. Compare the GTK artifact with the Windows captures and review the SwiftUI build when a page changes. AppStream and desktop validation run in the same job.
