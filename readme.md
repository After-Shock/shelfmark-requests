# Shelfmark Requests

This fork of [Shelfmark](https://github.com/calibrain/shelfmark) is a request portal for a shared ebook and audiobook library. Readers search for a title, check whether it is already in Calibre or Audiobookshelf, and request missing books. Linked accounts give readers access to Calibre-Web and Audiobookshelf from the portal.

## How requests work

- **Available titles** open in the linked library. Readers can report a problem with an existing item.
- **Released titles** are approved automatically within the reader's weekly quota. Readers can join an existing request without starting another download.
- **Pre-releases** wait for their release date. Readers can track them in the Pre-release tab.
- **Needs action** counts each request once when a search finds a series pack or private release the signed-in admin can review. **Active** keeps unsuccessful searches and failed downloads available for retry. Manual requests search by title and author even without a catalog match. With Pushover enabled, admins receive a search failure alert or a single review alert when a private release or series pack is available.
- **Reports** lists library problems and staged replacements for admins to review. Recently fixed reports stay in **History** for undo.

Shelfmark transfers completed downloads to folders. Point the ebook destination at the import folder watched by your library and the audiobook destination at the folder scanned by Audiobookshelf.

## Running this fork

The [Compose file](docker-compose.yml) builds from this checkout. It describes one host with an external `saltbox` network, Traefik HTTPS routing, a loopback port on 8084 and host-specific mounts.

1. Adapt the network, host rules, user and group IDs, and volume paths before starting. Keep `/config` persistent. The Calibre library mount is read-only. Calibre-Web account provisioning needs write access to its database directory at `/auth`.
2. Check the [volume and path mapping guide](docs/configuration.md). If you use qBittorrent, Shelfmark must be able to read the completed files at the reported or mapped path.
3. From the repository root, validate the edited file with `docker compose config --quiet`, then run `docker compose up -d --build`. Use HTTPS with the supplied secure-cookie setting.
4. Keep the site private during setup. Configure built-in authentication and an admin account before inviting readers. With authentication disabled, anonymous visitors have admin access. When self-registration is enabled, new readers need an invite code.

See the [environment reference](docs/environment-variables.md) for bootstrap and registry settings, [library account controls](docs/configuration.md#admin-library-account-controls) for linking users, and [custom scripts](docs/custom-scripts.md) for post-transfer hooks.

## Optional MyAnonamouse fallback

This is off by default. Only enable it for the tracker account holder, with built-in authentication and one Shelfmark worker. Confirm that the server's outgoing IP and any VPN or seedbox comply with the tracker rules. The integration uses a direct HTTPS connection and ignores environment proxy settings. Do not also configure this tracker in Prowlarr or another primary source.

Generate a fresh API cookie in MyAnonamouse **Preferences → Security**. From the server terminal, run the following command as the container user (UID and GID 1000 in the supplied Compose file).

```sh
docker exec -it -u 1000:1000 shelfmark python /app/scripts/configure_mam.py
```

Enter the **Shelfmark admin username** of the person who owns the tracker account, then paste only the `mam_id` value at the hidden prompt. Keep it out of chat, shell history, logs and source control. This creates or replaces `/config/mam.json` with mode `0600` and enables the fallback without testing the cookie against the tracker. Run the command again to rotate the cookie. The file is read on demand. Remove it or set `enabled` to false to disable access.

When an approved ebook or audiobook has no matching release or series pack, Shelfmark searches MyAnonamouse by title and author. This includes manual entries without catalog metadata and searches where primary sources time out or return partial results. Catalog lookups, failed downloads, sidebar refreshes and restart recovery do not trigger a private search. **Retry** runs the primary search again and can reach the fallback.

With Pushover enabled, a reviewable private match sends **Approval Required**. A tracker error sends **Secondary Search Failed**. With no match, **Search Incomplete** indicates a primary source problem and **No Sources Found** indicates a completed search. Set **Public Site URL** to include a link that opens the request after login. Private results remain in the designated admin’s request view.

Only the designated admin sees the results in **Needs action**. Select one release, confirm the seeding requirements and choose **Approve and save .torrent** to fetch the private file using only `tid`. No freeleech wedge is spent. Use an approved client, check available unsatisfied slots and maintain a global ratio of at least 1.0. Download all files and seed for 72 hours within 30 days after completion. Keep the torrent private. Import a copy into the library and mark the request completed manually in **Active**. Shelfmark never queues these torrents. Disable any automatic stopping or removal in your client and other tools. Keep seeding until **MyAnonamouse confirms the obligation is satisfied**. Shelfmark cannot verify tracker credit or prevent a client from stopping.

Shelfmark only removes torrents from qBittorrent when it can confirm the `shelfmark` tag and public status. This applies to imports, replacement files and stalled downloads, even when the fallback is disabled. Missing or conflicting privacy flags leave the torrent and files in place for manual review.

Shelfmark requests one page of up to 25 active results, caches searches for one hour and allows at most one new search a minute. These are local safeguards. Concurrent or throttled searches are skipped without retries. A rate limit pauses both endpoints for at least an hour, honoring longer Retry-After values. Rejected sessions, redirects or unexpected payloads pause the session. Check the account before replacing the cookie. Offers and duplicate-download protection last up to 24 hours, including when a download times out. All caches and pauses are in memory and reset on restart.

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
