---
title: Home
description: "Browse, install and play your GOG games on Linux, Steam Deck, Mac and Windows, with cloud saves, achievements and Steam shortcuts."
---

<div class="hero">
  <div class="hero-header">
    <img class="hero-icon" src="{{ site.icon | relative_url }}" alt="Nebula icon">
    <div>
      <span class="hero-badge">Linux &amp; Steam Deck / Mac / Windows</span>
      <h1>Nebula</h1>
    </div>
  </div>
  <p class="hero-lead">Your GOG library in one app. Sign in, then download, install and play your games, including Windows games on Linux and Mac. Free and open source.</p>
  <div class="hero-actions">
    <a class="btn btn-primary" href="{{ site.releases_url }}">Download Latest Release</a>
    <a class="btn btn-secondary" href="{{ '/docs/getting-started.html' | relative_url }}">Getting Started</a>
    <a class="btn btn-secondary" href="{{ '/docs/features.html' | relative_url }}">Features</a>
  </div>
  <div class="hero-shot">
    <img class="theme-img-dark" src="{{ '/docs/images/nebula-grid-dark.png' | relative_url }}" alt="Nebula library in grid view (dark theme)">
    <img class="theme-img-light" src="{{ '/docs/images/nebula-grid-light.png' | relative_url }}" alt="Nebula library in grid view (light theme)">
  </div>
</div>

<p><small>Screenshots show the Windows app with made-up games.</small></p>

## What It Does

- **Installs your games.** Download from your library, or use a GOG installer you already have. Interrupted downloads pick up where they stopped.
- **Syncs cloud saves.** Local saves are backed up before anything is overwritten.
- **Runs Windows games on Linux and Mac.** Nebula can set up Proton on Linux, or Wine with Metal graphics on Mac.
- **Adds games to Steam.** They show up in Steam Deck Gaming Mode with artwork.
- **Shows achievements and friends.** Compare progress, check leaderboards and chat.
- **Backs up your collection.** Download the offline installers for some or all of your games.

## Screenshots

<div class="shot-grid">
  <figure class="shot-card">
    <img class="theme-img-dark" src="{{ '/docs/images/nebula-mosaic-dark.png' | relative_url }}" alt="Mosaic view (dark theme)">
    <img class="theme-img-light" src="{{ '/docs/images/nebula-mosaic-light.png' | relative_url }}" alt="Mosaic view (light theme)">
    <figcaption>Mosaic view shows the cover art.</figcaption>
  </figure>
  <figure class="shot-card">
    <img class="theme-img-dark" src="{{ '/docs/images/nebula-list-dark.png' | relative_url }}" alt="List view (dark theme)">
    <img class="theme-img-light" src="{{ '/docs/images/nebula-list-light.png' | relative_url }}" alt="List view (light theme)">
    <figcaption>List view fits more games on screen.</figcaption>
  </figure>
</div>

## Install

<div class="card-grid">
  <a class="card" href="{{ '/docs/getting-started.html' | relative_url }}">
    <h3>Linux &amp; Steam Deck</h3>
    <p>Use the <code>.flatpak</code> on Steam Deck and Bazzite, the <code>.deb</code> on Ubuntu and Debian, the <code>.pkg.tar.zst</code> on Arch, or the <code>.AppImage</code>.</p>
  </a>
  <a class="card" href="{{ '/docs/getting-started.html' | relative_url }}">
    <h3>Mac</h3>
    <p>Open <code>Nebula_&lt;version&gt;_macOS.dmg</code> and drag Nebula to Applications. Needs macOS 14 or later and Python 3.</p>
  </a>
  <a class="card" href="{{ '/docs/getting-started.html' | relative_url }}">
    <h3>Windows</h3>
    <p>Run <code>Nebula_&lt;version&gt;_Windows_Setup.exe</code>.</p>
  </a>
</div>

## Your Account

You sign in on GOG's own page, so Nebula never sees your password. It keeps the login token GOG gives it on your computer. Uninstalling Nebula doesn't remove your games.

## Help with Older Games

Nebula can install community tools for some games, including [Psychonauts Launcher](https://coreydwillis.github.io/psychonauts-launcher/), [psycoopdx](https://coreydwillis.github.io/psycoopdx/) and the [Dark Corners of the Earth Launcher](https://coreydwillis.github.io/DCotE-Launcher/). See [Recommended Enhancements](docs/companions.md).
