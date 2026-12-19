# Testing the Flathub package

The local Flatpak Builder manifest uses the repository checkout. From a clean checkout run

    flatpak install --user flathub org.flatpak.Builder
    flatpak run --command=flatpak-builder org.flatpak.Builder --user --install-deps-from=flathub --install --force-clean ../build-nebula-gog packaging/io.github.coreydwillis.Nebula.json
    flatpak run io.github.coreydwillis.Nebula

## Before a Flathub submission

The JSON manifest in this repository was generated with AI for local builds and CI. Flathub prohibits AI-generated and AI-assisted manifests, including edited versions. A human maintainer must write a separate manifest independently, author all submission and review messages personally and disclose the affected parts and approximate extent of AI-generated application code, packaging, documentation and other material. See the [generative AI policy](https://docs.flathub.org/docs/for-app-authors/requirements#generative-ai-policy).

Check the application ID against the repository URL and review sandbox permissions. Test the independently prepared build under Wayland and X11, including game-folder access, updates and help links. Run the Flathub linter and review the exported package before submission.

[Bazzite Bazaar](https://docs.bazzite.gg/Installing_and_Managing_Software/Flatpak/) uses Flathub. Follow the [requirements](https://docs.flathub.org/docs/for-app-authors/requirements) and [submission procedure](https://docs.flathub.org/docs/for-app-authors/submission).
