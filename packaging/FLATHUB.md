# Testing the Flathub package

The local Flatpak Builder manifest uses the repository checkout. From a clean checkout run

    flatpak install --user flathub org.flatpak.Builder
    flatpak run --command=flatpak-builder org.flatpak.Builder --user --install-deps-from=flathub --install --force-clean ../build-nebula-gog packaging/io.github.coreydwillis.Nebula.json
    flatpak run io.github.coreydwillis.Nebula

For a submission, replace the first module source with a Git source using the public repository URL, release tag and matching full commit ID. Keep the pinned dependency archives. Build with `flathub-build`, lint the manifest and exported repository, and inspect the application under Wayland and X11. Verify game-folder access, updates and the help links. Review file permissions and the Flathub AI policy before submitting.

[Bazzite Bazaar](https://docs.bazzite.gg/Installing_and_Managing_Software/Flatpak/) uses Flathub. Follow the [requirements](https://docs.flathub.org/docs/for-app-authors/requirements) and [submission procedure](https://docs.flathub.org/docs/for-app-authors/submission).
