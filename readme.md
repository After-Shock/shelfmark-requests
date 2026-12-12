# Shelfmark Requests

This fork of [Shelfmark](https://github.com/calibrain/shelfmark) is a request portal for a shared ebook and audiobook library. Readers search for a title, check whether it is already in Calibre or Audiobookshelf, and request missing books. Linked accounts give readers access to Calibre-Web and Audiobookshelf from the portal.

## How requests work

- **Available titles** open in the linked library. Readers can report a problem with an existing item.
- **Released titles** are approved automatically within the reader's weekly quota. Readers can join an existing request without starting another download.
- **Pre-releases** wait for their release date. Readers can track them in the Pre-release tab.
- **Needs action** lists series packs awaiting admin approval. **Active** keeps unsuccessful searches and failed downloads available for retry. Manual requests search by title and author even without a catalog match.
- **Pushover** sends **Request Needs Manual Action** when the initial search finds no usable release or fails. The alert includes the reason and a link to the request when **Public Site URL** is set. A series pack gets its own alert instead.
- **Reports** lists library problems and staged replacements for admins to review. Recently fixed reports stay in **History** for undo.

Shelfmark transfers completed downloads to folders. Point the ebook destination at the import folder watched by your library and the audiobook destination at the folder scanned by Audiobookshelf.

## Running this fork

The [Compose file](docker-compose.yml) builds from this checkout. It describes one host with an external `saltbox` network, Traefik HTTPS routing, a loopback port on 8084 and host-specific mounts.

1. Adapt the network, host rules, user and group IDs, and volume paths before starting. Keep `/config` persistent. The Calibre library mount is read-only. Calibre-Web account provisioning needs write access to its database directory at `/auth`.
2. Check the [volume and path mapping guide](docs/configuration.md). If you use qBittorrent, Shelfmark must be able to read the completed files at the reported or mapped path.
3. From the repository root, validate the edited file with `docker compose config --quiet`, then run `docker compose up -d --build`. Use HTTPS with the supplied secure-cookie setting.
4. Keep the site private during setup. Configure built-in authentication and an admin account before inviting readers. With authentication disabled, anonymous visitors have admin access. When self-registration is enabled, new readers need an invite code.

See the [environment reference](docs/environment-variables.md) for bootstrap and registry settings, [library account controls](docs/configuration.md#admin-library-account-controls) for linking users, and [custom scripts](docs/custom-scripts.md) for post-transfer hooks.

## Mirror status and manual searches

Go to **Settings → Direct Download → Mirrors → Check OpenSLUM** to see a timestamped report for saved mirrors and manual catalogs. [OpenSLUM](https://open-slum.org/) checks public pages from its own network. **Protected** means a challenge prevented verification. Even **Up** cannot confirm that a catalog search, login or download will work.

**Prefer healthy mirrors** is off by default. When enabled, Shelfmark ranks existing LibGen mirrors before use and Anna’s Archive mirrors in Auto mode at startup or when mirror settings change. For LibGen, the last ten minutes of actual catalog checks take priority. Shelfmark stores only the hostname and whether the search returned a results table. Among otherwise equal mirrors, verified pages come first. Protected and unlisted hosts retain their relative order, followed by degraded and down hosts. Pinned URLs, account login destinations and the trusted host list stay unchanged. Shelfmark requests only the public dashboard, caches it for ten minutes and ignores reports more than an hour old. If no recent report is available, regular mirror selection continues.

For failed ebooks in **Requests → Active**, admins can search Memory of the World, Randombook or Project Gutenberg. Clicking a link sends only the title as the search term to the selected catalog. These searches do not change the request or start downloads.

## Torrent cleanup

Shelfmark only removes torrents from qBittorrent when it can confirm the `shelfmark` tag and public status. Missing or conflicting privacy flags leave the torrent and files in place for manual review.

## Health Monitoring

The application exposes a health endpoint at `/api/health` (no authentication required). Add a health check to your compose:

```yaml
healthcheck:
  test: ["CMD", "curl", "-sf", "http://localhost:8084/api/health"]
  interval: 30s
  timeout: 30s
  retries: 3
```

## Logging

Logs are available via:
- `docker logs <container-name>`
- `/var/log/shelfmark/` inside the container (when `ENABLE_LOGGING=true`)

Log level is configurable via Settings or `LOG_LEVEL` environment variable.

## Development

```bash
# Frontend (run in src/frontend)
npm install
npx vite             # Dev server (localhost:5173)
npx tsc --noEmit     # TypeScript checks

# Backend (Docker)
docker compose up -d --build
```

The frontend dev server proxies to the backend on port 8084.

## Release Versioning

Shelfmark Requests uses semantic versions in `major.minor.patch` form. The root
`VERSION` file is the release source of truth. For every release:

1. Update `VERSION`.
2. Set the same value in `pyproject.toml`, `src/frontend/package.json`, and both
   root package version fields in `src/frontend/package-lock.json`.
3. Run backend tests, frontend tests, TypeScript checking, and the production build.
4. Commit the release changes.
5. After explicit approval, create an annotated tag: `git tag -a vX.Y.Z -m "Release vX.Y.Z"`.
6. Build and deploy from the tagged commit.

`RELEASE_VERSION` can override the displayed release version in packaged builds,
but only when it contains a valid numeric semantic version.

## Architecture

The React frontend talks to the Flask backend over HTTP and Socket.IO. Metadata providers and release sources register via decorators. The download queue coordinates direct downloads and qBittorrent transfers, then sends files through folder processing.

## Contributing

Contributions are welcome! Please file issues or submit pull requests on GitHub.

## License

MIT License - see [LICENSE](LICENSE) for details.

## ⚠️ Disclaimers

### Copyright Notice

This tool can access various sources including those that might contain copyrighted material. Users are responsible for:
- Ensuring they have the right to download requested materials
- Respecting copyright laws and intellectual property rights
- Using the tool in compliance with their local regulations

### Library Integration

Downloads are written atomically (via intermediate `.crdownload` files) to prevent partial files from being ingested. However, if your library tool (CWA, Booklore, Calibre) is actively scanning or importing, there's a small chance of race conditions. If you experience database errors or import failures, try pausing your library's auto-import during bulk downloads.

## Support

For issues or questions, please [file an issue](https://github.com/After-Shock/shelfmark-requests/issues) on GitHub.
