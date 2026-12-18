# Environment Variables

This reference covers bootstrap variables and environment overrides for the settings registered by the generator.

> **Auto-generated** - Do not edit manually. Run `python scripts/generate_env_docs.py` to regenerate.

## Table of Contents

- [Bootstrap Configuration](#bootstrap-configuration)
- [General](#general)
- [Search Mode](#search-mode)
- [Downloads](#downloads)
- [Network](#network)
- [Advanced](#advanced)
- [Prowlarr](#prowlarr)
- [AudiobookBay](#audiobookbay)
- [Libgen Search](#libgen-search)
- [Z-Library Search](#z-library-search)
- [Download Clients](#download-clients)
- [Metadata Providers](#metadata-providers)
  - [Hardcover](#metadata-providers-hardcover)
  - [Open Library](#metadata-providers-open-library)
  - [Google Books](#metadata-providers-google-books)
- [Direct Download](#direct-download)
  - [Download Sources](#direct-download-download-sources)
  - [Cloudflare Bypass](#direct-download-cloudflare-bypass)
  - [Mirrors](#direct-download-mirrors)

---

## Bootstrap Configuration

These environment variables are used at startup before the settings system loads. They typically configure paths and server settings.

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `CONFIG_DIR` | Directory for storing configuration files and plugin settings. | string (path) | `/config` |
| `LOG_ROOT` | Root directory for log files. | string (path) | `/var/log/` |
| `TMP_DIR` | Staging directory for downloads before moving to destination. | string (path) | `/tmp/shelfmark` |
| `ENABLE_LOGGING` | Enable file logging under LOG_ROOT/shelfmark/ (including shelfmark.log and startup logs). | boolean | `true` |
| `FLASK_HOST` | Host address for the Flask web server. | string | `0.0.0.0` |
| `FLASK_PORT` | Port number for the Flask web server. | number | `8084` |
| `SESSION_COOKIE_SECURE` | Enable secure cookies (requires HTTPS). | boolean | `false` |
| `CWA_DB_PATH` | Path to the Calibre-Web database for authentication integration. | string (path) | `/auth/app.db` |
| `DOCKERMODE` | Indicates the application is running inside a Docker container. | boolean | `false` |

<details>
<summary>Detailed descriptions</summary>

#### `CONFIG_DIR`

Directory for storing configuration files and plugin settings.

- **Type:** string (path)
- **Default:** `/config`

#### `LOG_ROOT`

Root directory for log files.

- **Type:** string (path)
- **Default:** `/var/log/`

#### `TMP_DIR`

Staging directory for downloads before moving to destination.

- **Type:** string (path)
- **Default:** `/tmp/shelfmark`

#### `ENABLE_LOGGING`

Enable file logging under LOG_ROOT/shelfmark/ (including shelfmark.log and startup logs).

- **Type:** boolean
- **Default:** `true`

#### `FLASK_HOST`

Host address for the Flask web server.

- **Type:** string
- **Default:** `0.0.0.0`

#### `FLASK_PORT`

Port number for the Flask web server.

- **Type:** number
- **Default:** `8084`

#### `SESSION_COOKIE_SECURE`

Enable secure cookies (requires HTTPS).

- **Type:** boolean
- **Default:** `false`

#### `CWA_DB_PATH`

Path to the Calibre-Web database for authentication integration.

- **Type:** string (path)
- **Default:** `/auth/app.db`

#### `DOCKERMODE`

Indicates the application is running inside a Docker container.

- **Type:** boolean
- **Default:** `false`

</details>

## General

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `PUBLIC_URL` | The address users reach this site at. Used for links in emails, such as password reset links. Self-service password reset is offered when this and SMTP (Downloads → Email) are set. | string | _none_ |
| `CALIBRE_WEB_URL` | Adds a navigation button to your book library (Calibre-Web Automated, Booklore, etc). | string | _none_ |
| `CWA_USER_SYNC_ENABLED` | Automatically create a matching account in Calibre-Web (Automated) when a user signs up here, using the same username and password. Requires your Calibre-Web app.db to be mounted at /auth/app.db (or via CWA_DB_PATH). New users get regular Calibre-Web permissions. | boolean | `false` |
| `AUDIOBOOK_LIBRARY_URL` | Adds a separate navigation button for your audiobook library (Audiobookshelf, Plex, etc). When both URLs are set, icons are shown instead of text. | string | _none_ |
| `ABS_API_TOKEN` | API token for duplicate detection. Find it in ABS Settings → Users → your user → API Token. | string (secret) | _none_ |
| `ABS_PATH_MAPPINGS` | One per line: Audiobookshelf folder=same folder inside Shelfmark, e.g. /Audiobooks=/UnRaid/audiobooks. Leave empty to turn off automatic file swaps. | string | _none_ |
| `ABS_USER_SYNC_ENABLED` | Automatically create an active matching account on your Audiobookshelf server with access to all libraries when a user signs up here, using the same username and password. The API token above must belong to an ABS admin account. | boolean | `false` |
| `SUPPORTED_FORMATS` | Book formats to include in search results. ZIP/RAR archives are extracted automatically and book files are used if found. | string (comma-separated) | `epub,mobi,azw3,fb2,djvu,cbz,cbr` |
| `SUPPORTED_AUDIOBOOK_FORMATS` | Audiobook formats to include in search results. ZIP/RAR archives are extracted automatically and audiobook files are used if found. | string (comma-separated) | `m4b,mp3` |
| `BOOK_LANGUAGE` | Default language filter for searches. | string (comma-separated) | `en` |
| `NOTIFY_REQUESTS_VIA_EMAIL` | Send email notifications to users when their book requests are approved, denied, fulfilled, or failed. Uses the SMTP settings from the Downloads tab. | boolean | `false` |
| `PUSHOVER_ENABLED` | Send Pushover push notifications to the admin for actionable request and report alerts (needs action, series packs, awaiting approval, quota limits). | boolean | `false` |
| `PUSHOVER_USER_KEY` | Your Pushover user key from pushover.net/dashboard. | string | _none_ |
| `PUSHOVER_API_TOKEN` | Your Pushover application API token from pushover.net/apps. | string (secret) | _none_ |
| `DISCORD_WEBHOOK_ENABLED` | Send Discord notifications via webhook for new requests, available books, and admin alerts. | boolean | `false` |
| `DISCORD_WEBHOOK_URL` | The Discord webhook URL to send notifications to. | string | _none_ |
| `DISCORD_NOTIFY_NEW_REQUEST` | Send a Discord notification when a new book request is submitted. | boolean | `true` |
| `DISCORD_NOTIFY_BOOK_AVAILABLE` | Send a Discord notification when a requested book becomes available. | boolean | `true` |

<details>
<summary>Detailed descriptions</summary>

#### `PUBLIC_URL`

**Public Site URL**

The address users reach this site at. Used for links in emails, such as password reset links. Self-service password reset is offered when this and SMTP (Downloads → Email) are set.

- **Type:** string
- **Default:** _none_

#### `CALIBRE_WEB_URL`

**Library URL**

Adds a navigation button to your book library (Calibre-Web Automated, Booklore, etc).

- **Type:** string
- **Default:** _none_

#### `CWA_USER_SYNC_ENABLED`

**Create Calibre-Web Accounts on Signup**

Automatically create a matching account in Calibre-Web (Automated) when a user signs up here, using the same username and password. Requires your Calibre-Web app.db to be mounted at /auth/app.db (or via CWA_DB_PATH). New users get regular Calibre-Web permissions.

- **Type:** boolean
- **Default:** `false`

#### `AUDIOBOOK_LIBRARY_URL`

**Audiobook Library URL**

Adds a separate navigation button for your audiobook library (Audiobookshelf, Plex, etc). When both URLs are set, icons are shown instead of text.

- **Type:** string
- **Default:** _none_

#### `ABS_API_TOKEN`

**Audiobookshelf API Token**

API token for duplicate detection. Find it in ABS Settings → Users → your user → API Token.

- **Type:** string (secret)
- **Default:** _none_

#### `ABS_PATH_MAPPINGS`

**Audiobookshelf folder mappings**

One per line: Audiobookshelf folder=same folder inside Shelfmark, e.g. /Audiobooks=/UnRaid/audiobooks. Leave empty to turn off automatic file swaps.

- **Type:** string
- **Default:** _none_

#### `ABS_USER_SYNC_ENABLED`

**Create Audiobookshelf Accounts on Signup**

Automatically create an active matching account on your Audiobookshelf server with access to all libraries when a user signs up here, using the same username and password. The API token above must belong to an ABS admin account.

- **Type:** boolean
- **Default:** `false`

#### `SUPPORTED_FORMATS`

**Supported Book Formats**

Book formats to include in search results. ZIP/RAR archives are extracted automatically and book files are used if found.

- **Type:** string (comma-separated)
- **Default:** `epub,mobi,azw3,fb2,djvu,cbz,cbr`

#### `SUPPORTED_AUDIOBOOK_FORMATS`

**Supported Audiobook Formats**

Audiobook formats to include in search results. ZIP/RAR archives are extracted automatically and audiobook files are used if found.

- **Type:** string (comma-separated)
- **Default:** `m4b,mp3`

#### `BOOK_LANGUAGE`

**Default Book Languages**

Default language filter for searches.

- **Type:** string (comma-separated)
- **Default:** `en`

#### `NOTIFY_REQUESTS_VIA_EMAIL`

**Email Request Notifications**

Send email notifications to users when their book requests are approved, denied, fulfilled, or failed. Uses the SMTP settings from the Downloads tab.

- **Type:** boolean
- **Default:** `false`

#### `PUSHOVER_ENABLED`

**Pushover Admin Notifications**

Send Pushover push notifications to the admin for actionable request and report alerts (needs action, series packs, awaiting approval, quota limits).

- **Type:** boolean
- **Default:** `false`

#### `PUSHOVER_USER_KEY`

**User Key**

Your Pushover user key from pushover.net/dashboard.

- **Type:** string
- **Default:** _none_

#### `PUSHOVER_API_TOKEN`

**API Token**

Your Pushover application API token from pushover.net/apps.

- **Type:** string (secret)
- **Default:** _none_

#### `DISCORD_WEBHOOK_ENABLED`

**Enable Discord Notifications**

Send Discord notifications via webhook for new requests, available books, and admin alerts.

- **Type:** boolean
- **Default:** `false`

#### `DISCORD_WEBHOOK_URL`

**Discord Webhook URL**

The Discord webhook URL to send notifications to.

- **Type:** string
- **Default:** _none_

#### `DISCORD_NOTIFY_NEW_REQUEST`

**Notify on New Requests**

Send a Discord notification when a new book request is submitted.

- **Type:** boolean
- **Default:** `true`

#### `DISCORD_NOTIFY_BOOK_AVAILABLE`

**Notify when Book Available**

Send a Discord notification when a requested book becomes available.

- **Type:** boolean
- **Default:** `true`

</details>

## Search Mode

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `SEARCH_MODE` | How you want to search for and download books. | string (choice) | `universal` |
| `AA_DEFAULT_SORT` | Default sort order for search results. | string (choice) | `relevance` |
| `METADATA_PROVIDER` | Choose which metadata provider to use for book searches. | string (choice) | `openlibrary` |
| `METADATA_PROVIDER_AUDIOBOOK` | Metadata provider for audiobook searches. Uses the book provider if not set. | string (choice) | _empty string_ |
| `DEFAULT_RELEASE_SOURCE` | The release source tab to open by default in the release modal. | string (choice) | `libgen` |

<details>
<summary>Detailed descriptions</summary>

#### `SEARCH_MODE`

**Search Mode**

How you want to search for and download books.

- **Type:** string (choice)
- **Default:** `universal`
- **Options:** `direct` (Direct), `universal` (Universal)

#### `AA_DEFAULT_SORT`

**Default Sort Order**

Default sort order for search results.

- **Type:** string (choice)
- **Default:** `relevance`
- **Options:** `relevance` (Most relevant), `newest` (Newest (publication year)), `oldest` (Oldest (publication year)), `largest` (Largest (filesize)), `smallest` (Smallest (filesize)), `newest_added` (Newest (open sourced)), `oldest_added` (Oldest (open sourced))

#### `METADATA_PROVIDER`

**Book Metadata Provider**

Choose which metadata provider to use for book searches.

- **Type:** string (choice)
- **Default:** `openlibrary`
- **Options:** `hardcover` (Hardcover), `openlibrary` (Open Library), `googlebooks` (Google Books)

#### `METADATA_PROVIDER_AUDIOBOOK`

**Audiobook Metadata Provider**

Metadata provider for audiobook searches. Uses the book provider if not set.

- **Type:** string (choice)
- **Default:** _empty string_
- **Options:** `""` (Use book provider), `hardcover` (Hardcover), `openlibrary` (Open Library), `googlebooks` (Google Books)

#### `DEFAULT_RELEASE_SOURCE`

**Default Release Source**

The release source tab to open by default in the release modal.

- **Type:** string (choice)
- **Default:** `libgen`
- **Options:** `prowlarr` (Prowlarr), `audiobookbay` (AudiobookBay), `libgen` (Libgen), `zlib` (Z-Library)

</details>

## Downloads

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `INGEST_DIR` | Directory where downloaded files are saved. Use {User} for per-user folders (e.g. /books/{User}). | string | `/books` |
| `FILE_ORGANIZATION` | Choose how downloaded book files are named and organized. | string (choice) | `rename` |
| `TEMPLATE_RENAME` | Variables: {Author}, {Title}, {Year}, {User}. Universal adds: {Series}, {SeriesPosition}, {Subtitle}. Use arbitrary prefix/suffix: {Vol. SeriesPosition - } outputs 'Vol. 2 - ' when set, nothing when empty. Rename templates are filename-only (no '/' or '\'); use Organize for folders. | string | `{Author} - {Title} ({Year})` |
| `TEMPLATE_ORGANIZE` | Use / to create folders. Variables: {Author}, {Title}, {Year}, {User}. Universal adds: {Series}, {SeriesPosition}, {Subtitle}. Use arbitrary prefix/suffix: {Vol. SeriesPosition - } outputs 'Vol. 2 - ' when set, nothing when empty. | string | `{Author}/{Title} ({Year})` |
| `HARDLINK_TORRENTS` | Create hardlinks instead of copying. Preserves seeding but archives won't be extracted. Don't use if destination is a library ingest folder. | boolean | `false` |
| `EMAIL_SMTP_HOST` | SMTP server hostname or IP (e.g., smtp.gmail.com). | string | _none_ |
| `EMAIL_SMTP_PORT` | SMTP server port (587 is typical for STARTTLS, 465 for SSL). | number | `587` |
| `EMAIL_SMTP_SECURITY` | Transport security mode for SMTP. | string (choice) | `starttls` |
| `EMAIL_SMTP_USERNAME` | SMTP username (leave empty for no authentication). | string | _none_ |
| `EMAIL_SMTP_PASSWORD` | SMTP password (required if Username is set). | string (secret) | _none_ |
| `EMAIL_FROM` | From address used for emails (e.g., Shelfmark <mail@example.com>). Leave blank to default to the SMTP username. | string | _none_ |
| `EMAIL_SMTP_TIMEOUT_SECONDS` | How long to wait for SMTP operations before failing. | number | `60` |
| `EMAIL_ALLOW_UNVERIFIED_TLS` | Disable TLS certificate verification (not recommended). | boolean | `false` |
| `DESTINATION_AUDIOBOOK` | Leave empty to use Books destination. | string | _none_ |
| `FILE_ORGANIZATION_AUDIOBOOK` | Choose how downloaded audiobook files are named and organized. | string (choice) | `rename` |
| `TEMPLATE_AUDIOBOOK_RENAME` | Variables: {Author}, {Title}, {Year}, {User}, {Series}, {SeriesPosition}, {Subtitle}, {PartNumber}. Use arbitrary prefix/suffix: {Vol. SeriesPosition - } outputs 'Vol. 2 - ' when set, nothing when empty. Rename templates are filename-only (no '/' or '\'); use Organize for folders. | string | `{Author} - {Title}` |
| `TEMPLATE_AUDIOBOOK_ORGANIZE` | Use / to create folders. Variables: {Author}, {Title}, {Year}, {User}, {Series}, {SeriesPosition}, {Subtitle}, {PartNumber}. Use arbitrary prefix/suffix: {Vol. SeriesPosition - } outputs 'Vol. 2 - ' when set, nothing when empty. | string | `{Author}/{Title}/{Title}{ - Part }{PartNumber}` |
| `HARDLINK_TORRENTS_AUDIOBOOK` | Create hardlinks instead of copying. Preserves seeding but archives won't be extracted. Don't use if destination is a library ingest folder. | boolean | `true` |
| `AUTO_OPEN_DOWNLOADS_SIDEBAR` | Automatically open the downloads sidebar when a new download is queued. | boolean | `false` |
| `DOWNLOAD_TO_BROWSER` | Automatically download completed files to your browser. | boolean | `false` |
| `MAX_CONCURRENT_DOWNLOADS` | Maximum number of simultaneous downloads. | number | `3` |
| `STATUS_TIMEOUT` | How long to keep completed/failed downloads in the queue display. | number | `3600` |

<details>
<summary>Detailed descriptions</summary>

#### `INGEST_DIR`

**Destination**

Directory where downloaded files are saved. Use {User} for per-user folders (e.g. /books/{User}).

- **Type:** string
- **Default:** `/books`
- **Required:** Yes

#### `FILE_ORGANIZATION`

**File Organization**

Choose how downloaded book files are named and organized.

- **Type:** string (choice)
- **Default:** `rename`
- **Options:** `none` (None), `rename` (Rename Only), `organize` (Rename and Organize)

#### `TEMPLATE_RENAME`

**Naming Template**

Variables: {Author}, {Title}, {Year}, {User}. Universal adds: {Series}, {SeriesPosition}, {Subtitle}. Use arbitrary prefix/suffix: {Vol. SeriesPosition - } outputs 'Vol. 2 - ' when set, nothing when empty. Rename templates are filename-only (no '/' or '\'); use Organize for folders.

- **Type:** string
- **Default:** `{Author} - {Title} ({Year})`

#### `TEMPLATE_ORGANIZE`

**Path Template**

Use / to create folders. Variables: {Author}, {Title}, {Year}, {User}. Universal adds: {Series}, {SeriesPosition}, {Subtitle}. Use arbitrary prefix/suffix: {Vol. SeriesPosition - } outputs 'Vol. 2 - ' when set, nothing when empty.

- **Type:** string
- **Default:** `{Author}/{Title} ({Year})`

#### `HARDLINK_TORRENTS`

**Hardlink Book Torrents**

Create hardlinks instead of copying. Preserves seeding but archives won't be extracted. Don't use if destination is a library ingest folder.

- **Type:** boolean
- **Default:** `false`

#### `EMAIL_SMTP_HOST`

**SMTP Host**

SMTP server hostname or IP (e.g., smtp.gmail.com).

- **Type:** string
- **Default:** _none_

#### `EMAIL_SMTP_PORT`

**SMTP Port**

SMTP server port (587 is typical for STARTTLS, 465 for SSL).

- **Type:** number
- **Default:** `587`
- **Constraints:** min: 1, max: 65535

#### `EMAIL_SMTP_SECURITY`

**SMTP Security**

Transport security mode for SMTP.

- **Type:** string (choice)
- **Default:** `starttls`
- **Options:** `none` (None), `starttls` (STARTTLS), `ssl` (SSL/TLS)

#### `EMAIL_SMTP_USERNAME`

**Username**

SMTP username (leave empty for no authentication).

- **Type:** string
- **Default:** _none_

#### `EMAIL_SMTP_PASSWORD`

**Password**

SMTP password (required if Username is set).

- **Type:** string (secret)
- **Default:** _none_

#### `EMAIL_FROM`

**From Address**

From address used for emails (e.g., Shelfmark <mail@example.com>). Leave blank to default to the SMTP username.

- **Type:** string
- **Default:** _none_

#### `EMAIL_SMTP_TIMEOUT_SECONDS`

**SMTP Timeout (seconds)**

How long to wait for SMTP operations before failing.

- **Type:** number
- **Default:** `60`
- **Constraints:** min: 1, max: 600

#### `EMAIL_ALLOW_UNVERIFIED_TLS`

**Allow Unverified TLS**

Disable TLS certificate verification (not recommended).

- **Type:** boolean
- **Default:** `false`

#### `DESTINATION_AUDIOBOOK`

**Destination**

Leave empty to use Books destination.

- **Type:** string
- **Default:** _none_

#### `FILE_ORGANIZATION_AUDIOBOOK`

**File Organization**

Choose how downloaded audiobook files are named and organized.

- **Type:** string (choice)
- **Default:** `rename`
- **Options:** `none` (None), `rename` (Rename Only), `organize` (Rename and Organize)

#### `TEMPLATE_AUDIOBOOK_RENAME`

**Naming Template**

Variables: {Author}, {Title}, {Year}, {User}, {Series}, {SeriesPosition}, {Subtitle}, {PartNumber}. Use arbitrary prefix/suffix: {Vol. SeriesPosition - } outputs 'Vol. 2 - ' when set, nothing when empty. Rename templates are filename-only (no '/' or '\'); use Organize for folders.

- **Type:** string
- **Default:** `{Author} - {Title}`

#### `TEMPLATE_AUDIOBOOK_ORGANIZE`

**Path Template**

Use / to create folders. Variables: {Author}, {Title}, {Year}, {User}, {Series}, {SeriesPosition}, {Subtitle}, {PartNumber}. Use arbitrary prefix/suffix: {Vol. SeriesPosition - } outputs 'Vol. 2 - ' when set, nothing when empty.

- **Type:** string
- **Default:** `{Author}/{Title}/{Title}{ - Part }{PartNumber}`

#### `HARDLINK_TORRENTS_AUDIOBOOK`

**Hardlink Audiobook Torrents**

Create hardlinks instead of copying. Preserves seeding but archives won't be extracted. Don't use if destination is a library ingest folder.

- **Type:** boolean
- **Default:** `true`

#### `AUTO_OPEN_DOWNLOADS_SIDEBAR`

**Auto-Open Downloads Sidebar**

Automatically open the downloads sidebar when a new download is queued.

- **Type:** boolean
- **Default:** `false`

#### `DOWNLOAD_TO_BROWSER`

**Download to Browser**

Automatically download completed files to your browser.

- **Type:** boolean
- **Default:** `false`

#### `MAX_CONCURRENT_DOWNLOADS`

**Max Concurrent Downloads**

Maximum number of simultaneous downloads.

- **Type:** number
- **Default:** `3`
- **Requires restart:** Yes
- **Constraints:** min: 1, max: 10

#### `STATUS_TIMEOUT`

**Status Timeout (seconds)**

How long to keep completed/failed downloads in the queue display.

- **Type:** number
- **Default:** `3600`
- **Constraints:** min: 60, max: 86400

</details>

## Network

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `CUSTOM_DNS` | DNS provider for domain resolution. 'Auto' rotates through providers on failure. | string (choice) | `auto` |
| `CUSTOM_DNS_MANUAL` | Comma-separated list of DNS server IP addresses (e.g., 8.8.8.8, 1.1.1.1). | string | _none_ |
| `USE_DOH` | Use encrypted DNS queries for improved reliability and privacy. | boolean | `true` |
| `PROXY_MODE` | Choose proxy type. SOCKS5 handles all traffic through a single proxy. | string (choice) | `none` |
| `HTTP_PROXY` | HTTP proxy URL (e.g., http://proxy:8080) | string | _none_ |
| `HTTPS_PROXY` | HTTPS proxy URL (leave empty to use HTTP proxy for HTTPS) | string | _none_ |
| `SOCKS5_PROXY` | SOCKS5 proxy URL. Supports auth: socks5://user:pass@host:port | string | _none_ |
| `NO_PROXY` | Comma-separated hosts to bypass proxy (e.g., localhost,127.0.0.1,10.*,*.local) | string | _none_ |

<details>
<summary>Detailed descriptions</summary>

#### `CUSTOM_DNS`

**DNS Provider**

DNS provider for domain resolution. 'Auto' rotates through providers on failure.

- **Type:** string (choice)
- **Default:** `auto`
- **Options:** `auto` (Auto (Recommended)), `system` (System), `google` (Google), `cloudflare` (Cloudflare), `quad9` (Quad9), `opendns` (OpenDNS), `manual` (Manual)

#### `CUSTOM_DNS_MANUAL`

**Manual DNS Servers**

Comma-separated list of DNS server IP addresses (e.g., 8.8.8.8, 1.1.1.1).

- **Type:** string
- **Default:** _none_

#### `USE_DOH`

**Use DNS over HTTPS**

Use encrypted DNS queries for improved reliability and privacy.

- **Type:** boolean
- **Default:** `true`

#### `PROXY_MODE`

**Proxy Mode**

Choose proxy type. SOCKS5 handles all traffic through a single proxy.

- **Type:** string (choice)
- **Default:** `none`
- **Options:** `none` (None (Direct Connection)), `http` (HTTP/HTTPS Proxy), `socks5` (SOCKS5 Proxy)

#### `HTTP_PROXY`

**HTTP Proxy**

HTTP proxy URL (e.g., http://proxy:8080)

- **Type:** string
- **Default:** _none_

#### `HTTPS_PROXY`

**HTTPS Proxy**

HTTPS proxy URL (leave empty to use HTTP proxy for HTTPS)

- **Type:** string
- **Default:** _none_

#### `SOCKS5_PROXY`

**SOCKS5 Proxy**

SOCKS5 proxy URL. Supports auth: socks5://user:pass@host:port

- **Type:** string
- **Default:** _none_

#### `NO_PROXY`

**No Proxy**

Comma-separated hosts to bypass proxy (e.g., localhost,127.0.0.1,10.*,*.local)

- **Type:** string
- **Default:** _none_

</details>

## Advanced

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `URL_BASE` | Optional URL path prefix. Use a path like /shelfmark (no hostname). Leave blank for root. | string | _none_ |
| `DEBUG` | Enable verbose logging to console and file. Not recommended for normal use. | boolean | `false` |
| `MAIN_LOOP_SLEEP_TIME` | How often the download queue is checked for new items. | number | `5` |
| `DOWNLOAD_PROGRESS_UPDATE_INTERVAL` | How often download progress is broadcast to the UI. | number | `1` |
| `CUSTOM_SCRIPT` | Path to a script to run after each successful download. Must be executable. | string | _none_ |
| `CUSTOM_SCRIPT_PATH_MODE` | Pass the path to the custom script as an absolute path or relative to the destination folder. | string (choice) | `absolute` |
| `CUSTOM_SCRIPT_JSON_PAYLOAD` | Send a JSON payload to the script via stdin. Useful for multi-file imports (audiobooks) or richer metadata without relying on path parsing. | boolean | `false` |
| `COVERS_CACHE_ENABLED` | Cache book covers on the server for faster loading. | boolean | `true` |
| `COVERS_CACHE_TTL` | How long to keep cached covers. Set to 0 to keep forever (recommended for static artwork). | number | `0` |
| `COVERS_CACHE_MAX_SIZE_MB` | Maximum disk space for cached covers. Oldest images are removed when limit is reached. | number | `500` |
| `METADATA_CACHE_ENABLED` | When disabled, all metadata searches hit the provider API directly. | boolean | `true` |
| `METADATA_CACHE_SEARCH_TTL` | How long to cache search results. Default: 300 (5 minutes). Max: 604800 (7 days). | number | `300` |
| `METADATA_CACHE_BOOK_TTL` | How long to cache individual book details. Default: 600 (10 minutes). Max: 604800 (7 days). | number | `600` |

<details>
<summary>Detailed descriptions</summary>

#### `URL_BASE`

**Base Path**

Optional URL path prefix. Use a path like /shelfmark (no hostname). Leave blank for root.

- **Type:** string
- **Default:** _none_
- **Requires restart:** Yes

#### `DEBUG`

**Debug Mode**

Enable verbose logging to console and file. Not recommended for normal use.

- **Type:** boolean
- **Default:** `false`
- **Requires restart:** Yes

#### `MAIN_LOOP_SLEEP_TIME`

**Queue Check Interval (seconds)**

How often the download queue is checked for new items.

- **Type:** number
- **Default:** `5`
- **Requires restart:** Yes
- **Constraints:** min: 1, max: 60

#### `DOWNLOAD_PROGRESS_UPDATE_INTERVAL`

**Progress Update Interval (seconds)**

How often download progress is broadcast to the UI.

- **Type:** number
- **Default:** `1`
- **Requires restart:** Yes
- **Constraints:** min: 1, max: 10

#### `CUSTOM_SCRIPT`

**Custom Script Path**

Path to a script to run after each successful download. Must be executable.

- **Type:** string
- **Default:** _none_

#### `CUSTOM_SCRIPT_PATH_MODE`

**Custom Script Path Mode**

Pass the path to the custom script as an absolute path or relative to the destination folder.

- **Type:** string (choice)
- **Default:** `absolute`
- **Options:** `absolute` (Absolute), `relative` (Relative)

#### `CUSTOM_SCRIPT_JSON_PAYLOAD`

**Custom Script JSON Payload**

Send a JSON payload to the script via stdin. Useful for multi-file imports (audiobooks) or richer metadata without relying on path parsing.

- **Type:** boolean
- **Default:** `false`

#### `COVERS_CACHE_ENABLED`

**Enable Cover Cache**

Cache book covers on the server for faster loading.

- **Type:** boolean
- **Default:** `true`

#### `COVERS_CACHE_TTL`

**Cache TTL (days)**

How long to keep cached covers. Set to 0 to keep forever (recommended for static artwork).

- **Type:** number
- **Default:** `0`
- **Constraints:** min: 0, max: 365

#### `COVERS_CACHE_MAX_SIZE_MB`

**Max Cache Size (MB)**

Maximum disk space for cached covers. Oldest images are removed when limit is reached.

- **Type:** number
- **Default:** `500`
- **Constraints:** min: 50, max: 5000

#### `METADATA_CACHE_ENABLED`

**Enable Metadata Caching**

When disabled, all metadata searches hit the provider API directly.

- **Type:** boolean
- **Default:** `true`

#### `METADATA_CACHE_SEARCH_TTL`

**Search Results Cache (seconds)**

How long to cache search results. Default: 300 (5 minutes). Max: 604800 (7 days).

- **Type:** number
- **Default:** `300`
- **Constraints:** min: 60, max: 604800

#### `METADATA_CACHE_BOOK_TTL`

**Book Details Cache (seconds)**

How long to cache individual book details. Default: 600 (10 minutes). Max: 604800 (7 days).

- **Type:** number
- **Default:** `600`
- **Constraints:** min: 60, max: 604800

</details>

## Prowlarr

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `PROWLARR_ENABLED` | Enable searching for books via Prowlarr indexers | boolean | `false` |
| `PROWLARR_URL` | Base URL of your Prowlarr instance | string | _none_ |
| `PROWLARR_API_KEY` | Found in Prowlarr: Settings > General > API Key | string (secret) | _none_ |
| `PROWLARR_INDEXERS` | Select which indexers to search. 📚 = has book categories. Leave empty to search all. | string (comma-separated) | _empty list_ |
| `PROWLARR_AUTO_EXPAND` | Automatically retry search without category filtering if no results are found | boolean | `false` |

<details>
<summary>Detailed descriptions</summary>

#### `PROWLARR_ENABLED`

**Enable Prowlarr source**

Enable searching for books via Prowlarr indexers

- **Type:** boolean
- **Default:** `false`

#### `PROWLARR_URL`

**Prowlarr URL**

Base URL of your Prowlarr instance

- **Type:** string
- **Default:** _none_
- **Required:** Yes

#### `PROWLARR_API_KEY`

**API Key**

Found in Prowlarr: Settings > General > API Key

- **Type:** string (secret)
- **Default:** _none_
- **Required:** Yes

#### `PROWLARR_INDEXERS`

**Indexers to Search**

Select which indexers to search. 📚 = has book categories. Leave empty to search all.

- **Type:** string (comma-separated)
- **Default:** _empty list_

#### `PROWLARR_AUTO_EXPAND`

**Auto-expand search on no results**

Automatically retry search without category filtering if no results are found

- **Type:** boolean
- **Default:** `false`

</details>

## AudiobookBay

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `ABB_ENABLED` | Enable AudiobookBay as a release source for audiobooks. | boolean | `false` |
| `ABB_HOSTNAME` | AudiobookBay domain (e.g., audiobookbay.lu, audiobookbay.is). Required to enable searches. | string | _empty string_ |
| `ABB_FI_FALLBACK` | Search audiobookbay.fi once if the primary host finds no relevant results. If certificate validation fails, the retry may expose your query or return altered results. Download details stay on the primary host. | boolean | `false` |
| `ABB_PAGE_LIMIT` | Maximum number of search result pages to fetch (1-10). | number | `1` |
| `ABB_EXACT_PHRASE` | Wrap generated queries in quotes for stricter matching. If no results are found, Shelfmark retries without quotes. | boolean | `false` |
| `ABB_RATE_LIMIT_DELAY` | Delay between requests in seconds to avoid rate limiting (0-10). | number | `1.0` |

<details>
<summary>Detailed descriptions</summary>

#### `ABB_ENABLED`

**Enable AudiobookBay**

Enable AudiobookBay as a release source for audiobooks.

- **Type:** boolean
- **Default:** `false`

#### `ABB_HOSTNAME`

**Hostname**

AudiobookBay domain (e.g., audiobookbay.lu, audiobookbay.is). Required to enable searches.

- **Type:** string
- **Default:** _empty string_
- **Required:** Yes

#### `ABB_FI_FALLBACK`

**Try audiobookbay.fi after a missed search**

Search audiobookbay.fi once if the primary host finds no relevant results. If certificate validation fails, the retry may expose your query or return altered results. Download details stay on the primary host.

- **Type:** boolean
- **Default:** `false`

#### `ABB_PAGE_LIMIT`

**Max Pages to Search**

Maximum number of search result pages to fetch (1-10).

- **Type:** number
- **Default:** `1`
- **Constraints:** min: 1, max: 10

#### `ABB_EXACT_PHRASE`

**Prefer Exact-Phrase Search**

Wrap generated queries in quotes for stricter matching. If no results are found, Shelfmark retries without quotes.

- **Type:** boolean
- **Default:** `false`

#### `ABB_RATE_LIMIT_DELAY`

**Rate Limit Delay (seconds)**

Delay between requests in seconds to avoid rate limiting (0-10).

- **Type:** number
- **Default:** `1.0`
- **Constraints:** min: 0.0, max: 10.0

</details>

## Libgen Search

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `LIBGEN_SEARCH_ENABLED` | Search the Libgen catalogue directly, including CBZ/CBR comics and manga that Anna's Archive does not index. Uses the Libgen mirrors configured under Mirrors for both search and download. | boolean | `false` |
| `LIBGEN_SEARCH_MAX_RESULTS` | Maximum number of results to request per search (1-100). | number | `25` |

<details>
<summary>Detailed descriptions</summary>

#### `LIBGEN_SEARCH_ENABLED`

**Enable Libgen Search**

Search the Libgen catalogue directly, including CBZ/CBR comics and manga that Anna's Archive does not index. Uses the Libgen mirrors configured under Mirrors for both search and download.

- **Type:** boolean
- **Default:** `false`

#### `LIBGEN_SEARCH_MAX_RESULTS`

**Max Results**

Maximum number of results to request per search (1-100).

- **Type:** number
- **Default:** `25`
- **Constraints:** min: 1, max: 100

</details>

## Z-Library Search

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `ZLIB_SEARCH_ENABLED` | Search and download from Z-Library with your account. Free accounts are limited to 10 downloads per day. | boolean | `false` |
| `ZLIB_ACCOUNT_URL` | Domain your account logs in on. | string | `https://z-library.sk` |
| `ZLIB_EMAIL` | Email | string | _empty string_ |
| `ZLIB_PASSWORD` | Password | string (secret) | _empty string_ |
| `ZLIB_SEARCH_MAX_RESULTS` | Maximum number of results to request per search (1-50). | number | `10` |

<details>
<summary>Detailed descriptions</summary>

#### `ZLIB_SEARCH_ENABLED`

**Enable Z-Library Search**

Search and download from Z-Library with your account. Free accounts are limited to 10 downloads per day.

- **Type:** boolean
- **Default:** `false`

#### `ZLIB_ACCOUNT_URL`

**Z-Library URL**

Domain your account logs in on.

- **Type:** string
- **Default:** `https://z-library.sk`

#### `ZLIB_EMAIL`

**Email**

- **Type:** string
- **Default:** _empty string_

#### `ZLIB_PASSWORD`

**Password**

- **Type:** string (secret)
- **Default:** _empty string_

#### `ZLIB_SEARCH_MAX_RESULTS`

**Max Results**

Maximum number of results to request per search (1-50).

- **Type:** number
- **Default:** `10`
- **Constraints:** min: 1, max: 50

</details>

## Download Clients

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `PROWLARR_TORRENT_CLIENT` | Choose whether to enable qBittorrent for torrent releases | string (choice) | _empty string_ |
| `QBITTORRENT_URL` | Web UI URL of your qBittorrent instance | string | _none_ |
| `QBITTORRENT_USERNAME` | qBittorrent Web UI username | string | _none_ |
| `QBITTORRENT_PASSWORD` | qBittorrent Web UI password | string (secret) | _none_ |
| `QBITTORRENT_API_KEY` | Found in qBittorrent: Options > Web UI > API Key (qBittorrent 5.2.0+). Used instead of the username and password when set. | string (secret) | _none_ |
| `QBITTORRENT_CATEGORY` | Category to assign to book downloads in qBittorrent | string | `books` |
| `QBITTORRENT_CATEGORY_AUDIOBOOK` | Category for audiobook downloads. Leave empty to use the book category. | string | _empty string_ |
| `QBITTORRENT_DOWNLOAD_DIR` | Server-side directory where torrents are downloaded (optional, uses qBittorrent default if not specified) | string | _none_ |
| `QBITTORRENT_TAG` | Tag(s) to assign to qBittorrent downloads. Leave empty for no tags. | string | _empty list_ |
| `TORRENT_HANDOFF_ONLY` | Send the torrent to the client and finish. Shelfmark won't wait for it or import files, so use this when the client's download folder isn't mounted here (e.g. qBittorrent on another machine). | boolean | `false` |

<details>
<summary>Detailed descriptions</summary>

#### `PROWLARR_TORRENT_CLIENT`

**Torrent Client**

Choose whether to enable qBittorrent for torrent releases

- **Type:** string (choice)
- **Default:** _empty string_
- **Options:** `""` (None), `qbittorrent` (qBittorrent)

#### `QBITTORRENT_URL`

**qBittorrent URL**

Web UI URL of your qBittorrent instance

- **Type:** string
- **Default:** _none_

#### `QBITTORRENT_USERNAME`

**Username**

qBittorrent Web UI username

- **Type:** string
- **Default:** _none_

#### `QBITTORRENT_PASSWORD`

**Password**

qBittorrent Web UI password

- **Type:** string (secret)
- **Default:** _none_

#### `QBITTORRENT_API_KEY`

**API Key**

Found in qBittorrent: Options > Web UI > API Key (qBittorrent 5.2.0+). Used instead of the username and password when set.

- **Type:** string (secret)
- **Default:** _none_

#### `QBITTORRENT_CATEGORY`

**Book Category**

Category to assign to book downloads in qBittorrent

- **Type:** string
- **Default:** `books`

#### `QBITTORRENT_CATEGORY_AUDIOBOOK`

**Audiobook Category**

Category for audiobook downloads. Leave empty to use the book category.

- **Type:** string
- **Default:** _empty string_

#### `QBITTORRENT_DOWNLOAD_DIR`

**Download Directory**

Server-side directory where torrents are downloaded (optional, uses qBittorrent default if not specified)

- **Type:** string
- **Default:** _none_

#### `QBITTORRENT_TAG`

**Tags**

Tag(s) to assign to qBittorrent downloads. Leave empty for no tags.

- **Type:** string
- **Default:** _empty list_

#### `TORRENT_HANDOFF_ONLY`

**Hand Off Only**

Send the torrent to the client and finish. Shelfmark won't wait for it or import files, so use this when the client's download folder isn't mounted here (e.g. qBittorrent on another machine).

- **Type:** boolean
- **Default:** `false`

</details>

## Metadata Providers

### Metadata Providers: Hardcover

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `HARDCOVER_ENABLED` | Enable Hardcover as a metadata provider for book searches | boolean | `false` |
| `HARDCOVER_API_KEY` | Get your API key from hardcover.app/account/api | string (secret) | _none_ |
| `HARDCOVER_DEFAULT_SORT` | Default sort order for Hardcover search results. | string (choice) | `relevance` |
| `HARDCOVER_EXCLUDE_COMPILATIONS` | Filter out compilations, anthologies, and omnibus editions from search results | boolean | `false` |
| `HARDCOVER_EXCLUDE_UNRELEASED` | Filter out books with a release year in the future | boolean | `false` |

<details>
<summary>Detailed descriptions</summary>

#### `HARDCOVER_ENABLED`

**Enable Hardcover**

Enable Hardcover as a metadata provider for book searches

- **Type:** boolean
- **Default:** `false`

#### `HARDCOVER_API_KEY`

**API Key**

Get your API key from hardcover.app/account/api

- **Type:** string (secret)
- **Default:** _none_
- **Required:** Yes

#### `HARDCOVER_DEFAULT_SORT`

**Default Sort Order**

Default sort order for Hardcover search results.

- **Type:** string (choice)
- **Default:** `relevance`
- **Options:** `relevance` (Most relevant), `popularity` (Most popular), `rating` (Highest rated), `newest` (Newest), `oldest` (Oldest)

#### `HARDCOVER_EXCLUDE_COMPILATIONS`

**Exclude Compilations**

Filter out compilations, anthologies, and omnibus editions from search results

- **Type:** boolean
- **Default:** `false`

#### `HARDCOVER_EXCLUDE_UNRELEASED`

**Exclude Unreleased Books**

Filter out books with a release year in the future

- **Type:** boolean
- **Default:** `false`

</details>

### Metadata Providers: Open Library

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `OPENLIBRARY_ENABLED` | Enable Open Library as a metadata provider for book searches | boolean | `true` |
| `OPENLIBRARY_DEFAULT_SORT` | Default sort order for Open Library search results. | string (choice) | `relevance` |

<details>
<summary>Detailed descriptions</summary>

#### `OPENLIBRARY_ENABLED`

**Enable Open Library**

Enable Open Library as a metadata provider for book searches

- **Type:** boolean
- **Default:** `true`

#### `OPENLIBRARY_DEFAULT_SORT`

**Default Sort Order**

Default sort order for Open Library search results.

- **Type:** string (choice)
- **Default:** `relevance`
- **Options:** `relevance` (Most relevant), `newest` (Newest), `oldest` (Oldest)

</details>

### Metadata Providers: Google Books

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `GOOGLEBOOKS_ENABLED` | Enable Google Books as a metadata provider for book searches | boolean | `false` |
| `GOOGLEBOOKS_API_KEY` | Get your API key from Google Cloud Console (APIs & Services > Credentials) | string (secret) | _none_ |
| `GOOGLEBOOKS_DEFAULT_SORT` | Default sort order for Google Books search results. | string (choice) | `relevance` |

<details>
<summary>Detailed descriptions</summary>

#### `GOOGLEBOOKS_ENABLED`

**Enable Google Books**

Enable Google Books as a metadata provider for book searches

- **Type:** boolean
- **Default:** `false`

#### `GOOGLEBOOKS_API_KEY`

**API Key**

Get your API key from Google Cloud Console (APIs & Services > Credentials)

- **Type:** string (secret)
- **Default:** _none_
- **Required:** Yes

#### `GOOGLEBOOKS_DEFAULT_SORT`

**Default Sort Order**

Default sort order for Google Books search results.

- **Type:** string (choice)
- **Default:** `relevance`
- **Options:** `relevance` (Most relevant), `newest` (Newest)

</details>

## Direct Download

### Direct Download: Download Sources

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `AA_DONATOR_KEY` | Enables fast download access on AA. Get this from your donator account page. | string (secret) | _none_ |
| `FAST_SOURCES_DISPLAY` | Always tried first, no waiting or bypass required. | JSON array | _see UI for defaults_ |
| `SOURCE_PRIORITY` | Fallback sources, may have waiting. Requires bypasser. Drag to reorder. | JSON array | _see UI for defaults_ |
| `MAX_RETRY` | Maximum retry attempts for failed downloads. | number | `10` |
| `DEFAULT_SLEEP` | Wait time between download retry attempts. | number | `5` |
| `AA_CONTENT_TYPE_ROUTING` | Override destination based on content type metadata. | boolean | `false` |
| `AA_CONTENT_TYPE_DIR_FICTION` | Fiction Books | string | _none_ |
| `AA_CONTENT_TYPE_DIR_NON_FICTION` | Non-Fiction Books | string | _none_ |
| `AA_CONTENT_TYPE_DIR_UNKNOWN` | Unknown Books | string | _none_ |
| `AA_CONTENT_TYPE_DIR_MAGAZINE` | Magazines | string | _none_ |
| `AA_CONTENT_TYPE_DIR_COMIC` | Comic Books | string | _none_ |
| `AA_CONTENT_TYPE_DIR_STANDARDS` | Standards Documents | string | _none_ |
| `AA_CONTENT_TYPE_DIR_MUSICAL_SCORE` | Musical Scores | string | _none_ |
| `AA_CONTENT_TYPE_DIR_OTHER` | Other | string | _none_ |

<details>
<summary>Detailed descriptions</summary>

#### `AA_DONATOR_KEY`

**Account Donator Key**

Enables fast download access on AA. Get this from your donator account page.

- **Type:** string (secret)
- **Default:** _none_

#### `FAST_SOURCES_DISPLAY`

**Fast downloads**

Always tried first, no waiting or bypass required.

- **Type:** JSON array
- **Default:** _see UI for defaults_

#### `SOURCE_PRIORITY`

**Slow downloads**

Fallback sources, may have waiting. Requires bypasser. Drag to reorder.

- **Type:** JSON array
- **Default:** _see UI for defaults_

#### `MAX_RETRY`

**Max Retries**

Maximum retry attempts for failed downloads.

- **Type:** number
- **Default:** `10`
- **Constraints:** min: 1, max: 50

#### `DEFAULT_SLEEP`

**Retry Delay (seconds)**

Wait time between download retry attempts.

- **Type:** number
- **Default:** `5`
- **Constraints:** min: 1, max: 60

#### `AA_CONTENT_TYPE_ROUTING`

**Enable Content-Type Routing**

Override destination based on content type metadata.

- **Type:** boolean
- **Default:** `false`

#### `AA_CONTENT_TYPE_DIR_FICTION`

**Fiction Books**

- **Type:** string
- **Default:** _none_

#### `AA_CONTENT_TYPE_DIR_NON_FICTION`

**Non-Fiction Books**

- **Type:** string
- **Default:** _none_

#### `AA_CONTENT_TYPE_DIR_UNKNOWN`

**Unknown Books**

- **Type:** string
- **Default:** _none_

#### `AA_CONTENT_TYPE_DIR_MAGAZINE`

**Magazines**

- **Type:** string
- **Default:** _none_

#### `AA_CONTENT_TYPE_DIR_COMIC`

**Comic Books**

- **Type:** string
- **Default:** _none_

#### `AA_CONTENT_TYPE_DIR_STANDARDS`

**Standards Documents**

- **Type:** string
- **Default:** _none_

#### `AA_CONTENT_TYPE_DIR_MUSICAL_SCORE`

**Musical Scores**

- **Type:** string
- **Default:** _none_

#### `AA_CONTENT_TYPE_DIR_OTHER`

**Other**

- **Type:** string
- **Default:** _none_

</details>

### Direct Download: Cloudflare Bypass

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `USE_CF_BYPASS` | Attempt to bypass Cloudflare protection on download sites. | boolean | `true` |
| `USING_EXTERNAL_BYPASSER` | Use FlareSolverr or similar external service instead of built-in bypasser. Caution: May have limitations with custom DNS, Tor and proxies. You may experience slower downloads and and poorer reliability compared to the internal bypasser. | boolean | `false` |
| `EXT_BYPASSER_URL` | URL of the external bypasser service (e.g., FlareSolverr). | string | `http://flaresolverr:8191` |
| `EXT_BYPASSER_PATH` | API path for the external bypasser. | string | `/v1` |
| `EXT_BYPASSER_TIMEOUT` | Timeout for external bypasser requests in milliseconds. | number | `60000` |

<details>
<summary>Detailed descriptions</summary>

#### `USE_CF_BYPASS`

**Enable Cloudflare Bypass**

Attempt to bypass Cloudflare protection on download sites.

- **Type:** boolean
- **Default:** `true`
- **Requires restart:** Yes

#### `USING_EXTERNAL_BYPASSER`

**Use External Bypasser**

Use FlareSolverr or similar external service instead of built-in bypasser. Caution: May have limitations with custom DNS, Tor and proxies. You may experience slower downloads and and poorer reliability compared to the internal bypasser.

- **Type:** boolean
- **Default:** `false`
- **Requires restart:** Yes

#### `EXT_BYPASSER_URL`

**External Bypasser URL**

URL of the external bypasser service (e.g., FlareSolverr).

- **Type:** string
- **Default:** `http://flaresolverr:8191`
- **Requires restart:** Yes

#### `EXT_BYPASSER_PATH`

**External Bypasser Path**

API path for the external bypasser.

- **Type:** string
- **Default:** `/v1`
- **Requires restart:** Yes

#### `EXT_BYPASSER_TIMEOUT`

**External Bypasser Timeout (ms)**

Timeout for external bypasser requests in milliseconds.

- **Type:** number
- **Default:** `60000`
- **Requires restart:** Yes
- **Constraints:** min: 10000, max: 300000

</details>

### Direct Download: Mirrors

| Variable | Description | Type | Default |
|----------|-------------|------|---------|
| `OPEN_SLUM_ORDER` | Rank LibGen mirrors before use. Keep all fallbacks and pinned URLs. | boolean | `false` |
| `AA_BASE_URL` | Select 'Auto' to try mirrors from your list on startup and fall back on failures. Choosing a specific mirror locks Shelfmark to that mirror (no fallback). | string (choice) | `auto` |
| `AA_MIRROR_URLS` | Editable list of AA mirrors. Used to populate the Primary Mirror dropdown and the order used when Auto is selected. Type a URL and press Enter to add. Order matters for auto-rotation | string | `https://annas-archive.gl,https://annas-archive.pk,https://annas-archive.gd` |
| `AA_ADDITIONAL_URLS` | Deprecated. Use Mirrors instead. This is kept for backwards compatibility with existing installs and environment variables. | string | _none_ |
| `LIBGEN_ADDITIONAL_URLS` | Comma-separated list of custom LibGen mirrors to add to the defaults. | string | _none_ |
| `ZLIB_PRIMARY_URL` | Z-Library mirror to use for downloads. | string (choice) | `https://z-lib.fm` |
| `ZLIB_ADDITIONAL_URLS` | Comma-separated list of custom Z-Library mirror URLs. | string | _none_ |
| `WELIB_PRIMARY_URL` | Welib mirror to use for downloads. | string (choice) | `https://welib.org` |
| `WELIB_ADDITIONAL_URLS` | Comma-separated list of custom Welib mirror URLs. | string | _none_ |

<details>
<summary>Detailed descriptions</summary>

#### `OPEN_SLUM_ORDER`

**Prefer healthy mirrors**

Rank LibGen mirrors before use. Keep all fallbacks and pinned URLs.

- **Type:** boolean
- **Default:** `false`

#### `AA_BASE_URL`

**Primary Mirror**

Select 'Auto' to try mirrors from your list on startup and fall back on failures. Choosing a specific mirror locks Shelfmark to that mirror (no fallback).

- **Type:** string (choice)
- **Default:** `auto`
- **Options:** `auto` (Auto (Recommended)), `https://annas-archive.gl` (annas-archive.gl), `https://annas-archive.pk` (annas-archive.pk), `https://annas-archive.gd` (annas-archive.gd)

#### `AA_MIRROR_URLS`

**Mirrors**

Editable list of AA mirrors. Used to populate the Primary Mirror dropdown and the order used when Auto is selected. Type a URL and press Enter to add. Order matters for auto-rotation

- **Type:** string
- **Default:** `https://annas-archive.gl,https://annas-archive.pk,https://annas-archive.gd`

#### `AA_ADDITIONAL_URLS`

**Additional Mirrors (Legacy)**

Deprecated. Use Mirrors instead. This is kept for backwards compatibility with existing installs and environment variables.

- **Type:** string
- **Default:** _none_

#### `LIBGEN_ADDITIONAL_URLS`

**Additional Mirrors**

Comma-separated list of custom LibGen mirrors to add to the defaults.

- **Type:** string
- **Default:** _none_

#### `ZLIB_PRIMARY_URL`

**Primary Mirror**

Z-Library mirror to use for downloads.

- **Type:** string (choice)
- **Default:** `https://z-lib.fm`
- **Options:** `https://z-lib.fm` (z-lib.fm), `https://z-lib.gs` (z-lib.gs), `https://z-lib.id` (z-lib.id), `https://z-library.sk` (z-library.sk), `https://zlibrary-global.se` (zlibrary-global.se)

#### `ZLIB_ADDITIONAL_URLS`

**Additional Mirrors**

Comma-separated list of custom Z-Library mirror URLs.

- **Type:** string
- **Default:** _none_

#### `WELIB_PRIMARY_URL`

**Primary Mirror**

Welib mirror to use for downloads.

- **Type:** string (choice)
- **Default:** `https://welib.org`
- **Options:** `https://welib.org` (welib.org)

#### `WELIB_ADDITIONAL_URLS`

**Additional Mirrors**

Comma-separated list of custom Welib mirror URLs.

- **Type:** string
- **Default:** _none_

</details>
