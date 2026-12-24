# Torrent-Services-Stack

[![Verify](https://github.com/eslutz/Torrent-Services-Stack/actions/workflows/ci.yml/badge.svg)](https://github.com/eslutz/Torrent-Services-Stack/actions/workflows/ci.yml)

Reusable Linux media stack with pinned images, Proton WireGuard isolation, forwarded-port synchronization, mount guards, authenticated applications, bounded logs and optional exporters. Python tooling uses only the standard library. It works independently of private infrastructure repositories. The existing public Git history is preserved.

## Setup

1. Install Python 3.11+, Docker Engine with Compose v2 supporting optional env files, Linux kernel WireGuard, findmnt, setpriv, curl and OpenSSL. Create the `torrent-services` group and account with the UID/GID selected in settings. Read the rendered shell helpers before running them; seeding and application wiring modify the deployment.
2. Copy settings.example.json to an ignored settings.local.json. Choose the bind address, library/staging mounts, NFS source, timezone, VPN country/cities, HTTPS application origins, proxy addresses and monitoring destination. Documentation annotations are optional; they cannot inject executable lines. Profile policy is input data. Start with no configured indexers (`[]`) in the non-secret INDEXER_POLICY input. Provider credentials are optional native files, never a private repository credential catalog.
3. Run `python3 stack_renderer.py --settings settings.local.json --output rendered`. The renderer refuses an existing output directory; use a fresh candidate path for every revision. Templates preserve Compose image interpolation such as `${GLUETUN_IMAGE}`. Review the output and image selection file. Relative template paths describe the original root-filesystem layout; install their contents at the absolute APP_ROOT, CONFIG_ROOT and LIBEXEC_ROOT selected in settings rather than blindly copying those layout prefixes.
4. Mount the staging filesystem (ext4 with the expected label) and library NFS export first. Create the documented library directories and readiness marker expected by the rendered guard. Run the rendered seed helper once. Keep mountpoints inaccessible when unmounted, and arrange a systemd pre-start readiness check before any core profile activation. qBittorrent writes and seeds on staging; applications copy completed files to the library.
5. Store the Proton WireGuard key in CONFIG_ROOT/secrets/proton-wireguard-private-key, root:root 0600. Store the qBittorrent password in CONFIG_ROOT/secrets/qbittorrent-webui-password, root:torrent-services 0640. Seeded Swiparr/Torarr native env files remain root:root 0600. Never print credentials, place them in command arguments, or commit runtime state. Fill optional provider fields locally, and provide Jellyfin's API key only if using notifications. The reusable wiring helper skips empty optional credentials.
6. Put every web UI behind an HTTPS reverse proxy. Configure per-name certificates and forward Host/X-Forwarded headers. Install the rendered ingress policy with your approved proxy and monitoring source addresses before publishing backend ports; its DOCKER-USER restrictions protect same-subnet traffic. Allow plaintext backends only from those proxy hosts. Provide the trusted public CA file expected by the exporter; it is client trust, not a private key.
7. Install the rendered helpers, config and lock at the chosen paths. Run verify-torrent-readiness first. Then use `docker compose -p torrent-services --env-file <installed-image-lock> -f <installed-compose> --profile torrent-ready up -d`. Complete first-run admin setup before admitting other clients. Run wire-torrent-apps only after reviewing your provider/profile policy; it configures applications and starts the integrations profile. The optional boolean `ARR_REMOVE_COMPLETED_DOWNLOADS` defaults to true for existing installations; set it to false when a separate verified cleanup process owns completed-job removal. Automatic importing and qBittorrent seeding limits remain independent. Monitoring is a separate optional profile. Media conversion remains opt-in, with the node paused and library mounts read-only; this setup does not activate it.
8. Run `./scripts/verify`. Check container health, trusted HTTPS and proxy headers from a client, denial from a non-proxy source, mounts as the exact media UID, VPN egress/DNS isolation, forwarded-port synchronization, reconnection behavior, import Copy behavior and continued seeding. Capture a predecessor and rollback before any deployment update. Source checks alone do not prove these runtime properties.

Pinned image upgrades are reviewed changes. Do not replace locks with floating tags. Keep deployment authorization separate from source revisions. See NOTICE.md for provenance and upstream attribution.

Unpackerr v1 settings are managed through its Web UI and persisted in the
writable `config/unpackerr/` directory mounted at `/config`. Create that directory
owned by the configured media UID before startup. Configure Starr integrations,
login and metrics keys in the UI; existing deployments must migrate their values
before dropping environment overrides. Do not attach the shared integration env
file to Unpackerr or set `UN_*` settings: those lock fields in its UI. Its native
config/history are private application state and must be included in encrypted
backups, never Git. Serve `/` on a dedicated HTTPS reverse-proxy hostname and use
a separate metrics-only key for HTTPS scrapes. The backend admits only the
configured proxy hosts. Other exporters retain their own native credential files.


The application templates group services in `compose.core.yaml`,
`compose.support.yaml`, and `compose.optional.yaml`. The renderer assembles
one installed `compose.yaml` with shared resources and named profiles.
Jellystat uses the `jellystat` profile and Tdarr uses `media-conversion`.
Set the top-level `include_tunarr` boolean to true only to run Tunarr in this
project. It defaults to false for deployments with a separate TV server.

For a separate primary staging disk, set `PRIMARY_STAGING_MOUNT` and
`PRIMARY_STAGING_UUID` in `values`. The original mount remains visible for
seeding. Without these settings the existing staging directory handles both
new downloads and existing payloads.

## Books service

The core `torrent-ready` profile includes one Chaptarr instance with separate ebook and
audiobook roots. Its staging mount is read-only: completed imports and MP3-to-M4B
conversion must copy sources and preserve torrent payloads. Native conversion is
bounded to two CPUs and 2 GiB; configuration and temporary work stay on local
storage. Run the explicit seed helper after mount checks, then the dedicated
readiness helper before starting Chaptarr. Its startup requires HTTPS, an
authenticated UI, and scoped backend ingress. Use the publisher's stable
release channel and keep the normal application backup schedule active.
