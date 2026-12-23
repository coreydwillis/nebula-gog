# GOG API coverage

This inventory records code present in Nebula, not a certification of live API
compatibility. GOG's third-party API reference is
[unofficial and incomplete](https://gogapidocs.readthedocs.io/en/latest/).
Endpoint availability, game entitlements, and game-specific Galaxy support can
vary. Recheck this inventory when changing integration code.

## Implemented integration families

All three native frontends use the shared Python core for GOG operations. Windows
and macOS use `cli_bridge.py`; their resumable file transfers use native networking.

| Capability | API family | Implementation | Existing validation |
| --- | --- | --- | --- |
| OAuth login, refresh, account identity | `auth.gog.com`, `embed.gog.com/userData.json` | `gog_auth.py` | Login URL, code parsing, account storage fixtures; live login and refresh remain to test. |
| Owned library, offline installers, DLC, extras, serial keys, changelog | `embed.gog.com/account/getFilteredProducts`, `account/gameDetails` | `gog_auth.py`, `dlc_manager.py` | Library and detail fixtures; live pagination, multipart downloads, and language selection remain to test. |
| Wishlist IDs | `embed.gog.com/user/wishlist.json` | `gog_auth.fetch_wishlist_ids` | Core helper exists; no dedicated wishlist page or live verification. |
| Product descriptions, screenshots, trailers and artwork | `api.gog.com/products` and image CDNs | `gog_metadata.py`, `library.py` | Metadata and trailer fixtures; inspect actual media on each native UI. |
| Tags and hidden games | `embed.gog.com/account` product/tag endpoints | `library_sync.py` | Parsing and local merge fixtures; live round trips remain to test. |
| Build listing, version pinning and rollback | `content-system.gog.com/products/.../builds` | `galaxy_builds.py` | Build parsing and pin persistence; live per-OS availability remains to test. |
| Galaxy V2 depot manifests, secure links, delta downloads | `content-system.gog.com`, `cdn.gog.com` | `galaxy_depot.py` | Manifest/delta fixtures and checksum checks; real install/update/rollback remains to test. |
| Cloud configuration, game-scoped token and save objects | `remote-config.gog.com`, `auth.gog.com`, `cloudstorage.gog.com` | `cloud_saves.py` | Path mapping, gzip, quota fixtures, containment and atomic replacement regressions; live round trips remain to test. |
| Achievements and friend comparison | `gameplay.gog.com/clients/.../achievements` | `achievements.py` | Parsing and request mocks; live unlock visibility and comparison remain to test. Reset operations alter account state. |
| Profile, friends, invitations, presence and blocking | `users.gog.com`, `chat.gog.com`, `presence.gog.com` | `galaxy_social.py` | Profile/social fixtures and request mocks; live operations and privacy behavior remain to test. |
| Direct chat | `chat.gog.com` chat rooms and messages | `galaxy_social.py` | Message fixtures and request mocks; delivery, pagination, and reconnection remain to test. |
| Cloud playtime, game stats and leaderboards | `gameplay.gog.com` | `galaxy_social.py`, `playtime.py` | Parsing, local playtime and request mocks; live game-scoped permissions and scope selection remain to test. |
| Community review summaries | GOG reviews endpoints | `galaxy_social.fetch_game_reviews` | Review parsing fixtures; live availability and fallback behavior remain to test. |
| In-game Galaxy SDK bridge | External Comet process, game Galaxy SDK | `comet.py`, `runner.py` | Process/asset/prefix fixtures; real achievements and multiplayer need compatible games. |

## Gaps and boundaries

- A chat message containing a lobby connection string is the current
  `send_game_invitation` implementation. It does not establish native Galaxy lobby
  invitation interoperability. Test and document this separately from Comet.
- Installer download selection currently reads the account details response.
  Dedicated product API patch and language-pack downloads are not exposed as a
  separate workflow. Language switching and complete installer downloads are
  different features.
- Shopping cart, checkout, orders, wallet, account security settings, writing
  reviews, and legacy GOG Connect are not implemented launcher features. They
  should not be treated as missing prerequisites for browsing, installing, or
  playing owned games. Any future account or commerce feature needs its own scope
  and validation.
- Fixture tests, source evidence, and successful builds cannot establish that
  every GOG API is used correctly. Live tests must cover entitlement errors,
  revoked/expired sessions, rate limits, offline startup, and account switching.

## Read-only smoke check on 2026-12-22

An existing local Nebula session successfully retrieved an owned library (161
games) and wishlist IDs (105). For sample product `1207666073`, the account details
returned three installer entries and five extras, a forced metadata refresh
succeeded, and build queries for Windows, macOS, and Linux each returned two
entries. Build queries can fall back to the Windows channel, so these counts do
not establish native game availability. No downloads, save writes, social writes,
achievement resets, or account-setting changes were performed in this smoke check.
These results apply to one account and one sample product.

## Native acceptance pass

The v1.0.14 selection fixtures verify that `macos`, `mac`, `osx`, and `darwin`
prefer the Mac installer, incompatible native downloads are omitted from automatic
selection (including DLC), and Windows compatibility fallback remains available
on Linux and macOS. Galaxy update suggestions require a default-branch build;
alternate branches remain available for explicit selection. These fixtures do not
establish that a Windows game works in a compatibility layer.

The v1.0.12 account fixtures cover sign-out during refresh, delayed refresh and
profile-ID repair after account switching, owner-bound library cache writes,
unidentified sessions, isolated UI caches, and simultaneous account writes from
six bridge processes. The native Windows navigation test also completes library
responses in reverse order and verifies that the current result remains displayed.
These tests use isolated credentials and storage rather than a second live account.

The v1.0.11 cloud-save fixtures verify equal-time content conflicts, deferred sync
without transfers, explicit upload/download resolution, listings without ETags,
UTC timestamp interpretation, malformed responses, separate rapid backups, and
folder containment after callbacks and network responses. These are isolated
protocol tests; no live GOG cloud saves were modified.

The v1.0.10 transport check successfully fetched the same 161-game library and
105 wishlist IDs, retrieved the signed-in profile, and followed a sample installer
download to an HTTP 200 response with a positive content length. The installer body
was not saved or executed. Redirect fixtures verify HTTPS enforcement and credential
removal across origins; native multipart downloads receive an authentication value
for each individual URL. Isolated account fixtures verify that explicit sign-out
prevents automatic re-import of another downloader's session.

For Windows, macOS, and Linux, check light/dark/system themes, keyboard navigation,
display scaling, empty/error states, library filters and saved settings. Then test
sign-in, library refresh, multipart download, pause/resume/cancel/retry, install,
launch, repair, uninstall, and cloud backup/restore. Use disposable saves for
upload/download conflict checks. Validate social writes only with test accounts
and consenting recipients.

Record OS, package version, game ID, operation, expected/observed result, and
redacted errors. Never attach login tokens, signed download URLs, private chat,
serial keys, or personal save files to a public issue.
