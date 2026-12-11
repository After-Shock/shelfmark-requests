# Directory and Volume Setup

Shelfmark writes completed files to a destination folder. Point your library's importer at that folder. For torrents, also mount the download directory so Shelfmark can read the files that qBittorrent saves.

## Direct Download Setup

Direct downloads do not use an external download client. A simple two-folder setup is enough.

Required volumes:

| Container path | Purpose | Notes |
| --- | --- | --- |
| `/config` | Settings, database, cover cache | Configurable via `CONFIG_DIR` |
| `/books` | Destination folder for completed files | Configurable via `INGEST_DIR` and Settings -> Downloads -> Destination |

Add these mounts to the Shelfmark service in your [Compose file](../docker-compose.yml).

```yaml
services:
  shelfmark:
    volumes:
      - /path/to/config:/config
      - /path/to/books:/books
```

Notes:
- Point `/books` to your library ingest folder (Calibre-Web, Booklore, Audiobookshelf, etc) for automatic import.
- Ensure `PUID`/`PGID` (or legacy `UID`/`GID`) match the owner of the host directories to avoid permission errors.

## Torrent Setup

When a download goes through an external client such as qBittorrent, the client reports a path (for example `/data/torrents/books/MyBook.epub`). Use the same path in both containers or configure a remote path mapping.

Required volumes:

| Container path | Purpose | Notes |
| --- | --- | --- |
| `/config` | Settings, database, cover cache | Configurable via `CONFIG_DIR` |
| `/books` | Destination folder for processed files | Configurable via `INGEST_DIR` |
| `<client path>` | Download client path | Mount the same files at the reported or mapped path |

Side-by-side example with qBittorrent:

```yaml
services:
  shelfmark:
    volumes:
      - /path/to/config:/config
      - /path/to/books:/books
      - /path/to/downloads:/data/torrents

  qbittorrent:
    volumes:
      - /path/to/downloads:/data/torrents  # Same container path
```

### Remote Path Mappings

If the paths differ, open **Settings → Advanced → Remote Path Mappings** and select qBittorrent. The mapping translates paths to files already accessible to Shelfmark.

Example:
- Client reports `/data/torrents/books/...`
- Shelfmark can see the same files at `/downloads/books/...`
- Add a mapping from Remote Path `/data/torrents` to Local Path `/downloads`

## File Processing Options

### Transfer Method (Download Client Only)

By default Shelfmark copies ebook torrents and tries to hardlink audiobook torrents. Both methods preserve the original for seeding. Hardlinks share file contents with the original.

Hardlink requirements and behavior:
- Source and destination must be on the same filesystem.
- If hardlinking is enabled but not possible, Shelfmark falls back to copying.
- Archive extraction is disabled while hardlinking is enabled.
- Do not use hardlinking if your destination is a library ingest folder.

### File Organization

Shelfmark supports three organization modes for the destination:
- None. Keep original filenames from the source.
- Rename Only. Rename files using a template.
- Rename and Organize. Create folders and rename using templates. Do not use with ingest folders.

Configure templates in Settings -> Downloads. Template syntax details are documented separately.

## Common Mistakes

- "Download failed - file not found": Path mismatch between Shelfmark and the download client. Ensure container paths match or use Remote Path Mappings.
- "Permission denied": `PUID`/`PGID` do not match the host directories. Ensure Shelfmark can read the client path and write to the destination.
- "Hardlinks not working" or "Files being copied instead": Source and destination are on different filesystems. Move the destination or accept copy fallback.
- "Downloads work but library does not see them": Destination does not point to the library ingest folder. Check Settings -> Downloads -> Destination.
- CIFS/SMB shares: Use the `nobrl` mount option to avoid database lock errors. Example: `//server/share /mnt/share cifs nobrl,... 0 0`

## Related Documentation

- [Environment variables](environment-variables.md)
- [Custom scripts](custom-scripts.md)

## Admin library account controls

Open **Settings → Users**, edit a user, and find **Library accounts**. Each library shows the linked account's actual username and email. Select an existing account and use **Review link**, then confirm the requests and library usernames. Usernames may differ. Accounts already linked to another requests user cannot be selected.

Linking preserves the external account, history and password. **Unlink** removes the requests-site association without deleting the library user. These actions save immediately, separately from profile changes.

To unify passwords after linking, use **Set shared password**, enter and confirm a known current password or a new one, review the affected accounts, and confirm. This updates the requests password first, then each linked library independently. Check each result: a failed library update does not undo successful updates elsewhere. Re-enter the chosen password to retry. A user can also complete a requests-site password reset to update linked accounts. Existing passwords cannot be retrieved.

Audiobookshelf may retain an OpenID association after a requests-site unlink. If a different account is blocked by a previous OpenID association, unlink OpenID for the previous account in Audiobookshelf before selecting the new account. The controls do not reassign an account already bound to another OpenID identity. Library services that cannot expose enough association information may refuse a new link until that information is available.
