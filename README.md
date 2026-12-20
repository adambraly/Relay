# Relay

Relay is a Windows desktop app for downloading images and videos from **Cyberdrop**, **Gofile**, **Flickr**, **Imgur** and other sites. Paste a public link, choose a folder and press **Enter**.

[**Download Relay for Windows x64**](https://github.com/adambraly/Relay/releases/latest/download/Relay-Windows-x64.zip) · [Release notes](https://github.com/adambraly/Relay/releases/latest)

![Relay's link field, folder picker and transfer list](docs/relay.png)

## Get started on Windows

1. On Windows 10 or 11 x64 with .NET Framework 4.8, download **Relay-Windows-x64.zip** from Releases.
2. Extract the ZIP, open the **Relay** folder and double-click **Relay.exe**.
3. Choose **Set up and open**. First use downloads about 137 MB from Python.org and PyPI. Relay verifies each download against its [pinned SHA-256 checksum](tools/windows/runtime.lock) before unpacking it. No separate Python installation or administrator access is needed.

After setup, open **Relay.exe** to launch the app. Keep the extracted folder wherever you prefer. The launcher is unsigned. You can compare the ZIP's SHA-256 checksum with the one in the release notes.

The **Source code** archives are for [running or building from source](#build-and-test).

## Download media

1. Paste a link into **Media link**. To download several links, paste a list with one URL per line.
2. Choose **Browse** or enter an absolute destination under **Save to**. Relay remembers the last folder.
3. Press **Enter** or click **Download**. Double-click a saved file in Transfers to open its folder. Double-click a failed row for the full error.

Click **File**, **Status**, **Progress** or **Size** to sort the transfer list. Click the same header again to reverse the order and a third time to restore the original order. Sorting updates as transfers run and leaves the download queue unchanged.

**Retry failed** retries only the failed rows in place. Saved, skipped and filtered files stay untouched. If a page failed to load, Relay retries that page and ignores files it already listed. You can retry again if some files still fail.

**Stop** keeps partial downloads. **Download** checks the full batch again and resumes partial files when possible. **Ctrl+L** selects the link field. **Clear** clears the table and leaves files on disk. Editing the links or destination, clearing the table or closing Relay ends the current retry session.

The sliders button opens settings for image or video filtering, separate album folders, simultaneous file transfers (1–8, default 4) and retries (0–5, default 3). Changes apply to the next batch. If a host throttles you, lower the parallel file count.

## Which links work?

Copy the public share link from the album or folder. Relay can start saving files while it reads the rest of the album.

| Site | Link type | Example format |
| --- | --- | --- |
| Cyberdrop | Album | `https://cyberdrop.cr/a/ALBUM_ID` |
| Gofile | Folder | `https://gofile.io/d/FOLDER_ID` |
| Flickr | Album | `https://www.flickr.com/photos/USERNAME/albums/ALBUM_ID` |
| Imgur | Album | `https://imgur.com/a/ALBUM_ID` |

- **More galleries** include ImageBam and Reddit. See the [gallery-dl site list](https://gdl-org.github.io/docs/supportedsites.html) for other sites and link types. If a temporary media link expires, try the original page link again.
- **Video pages** use [yt-dlp extractors](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) and FFmpeg. Use individual video URLs. Only the first item of a playlist is requested. Live video is excluded. For sites such as YouTube, Relay detects an existing [supported Node or Deno runtime](https://github.com/yt-dlp/yt-dlp/wiki/EJS) on PATH. The ZIP does not include a JavaScript runtime.
- **Direct files** include JPEG, PNG, WebP, GIF, AVIF, HEIC, MP4, MOV, WebM and MKV. HLS and DASH manifests use the video engine. Simple HTML pages can supply linked files and embedded images or videos. This may also pick up page graphics.

Site support changes over time. The upstream lists cover more features than Relay exposes. Use media you have permission to save. There is no login, browser cookie import or DRM removal. Sites requiring accounts, challenges, or dynamic page scripts can fail. An unsupported page may only expose a preview.

## Files and privacy

Relay starts transfers as files are discovered. It reuses network connections, checks file signatures and known sizes, and assigns numbered names if a filename is taken. Direct transfers use HTTP ranges when the server supports them. Some servers require a restart. Video processing and network timeouts can delay a stop.

Settings and a transfer index are stored in `%LOCALAPPDATA%\Relay`. The index records hashed identifiers, local filenames, sizes, timestamps and resume validators. Relay does not record a history of pasted links. Partial downloads live in the destination as `.relay-…` files or folders and may include video engine metadata. Keep those to resume. If you remove a finished file, the next run fetches it again. Avoid running two copies on the same batch and folder simultaneously.

The Windows launcher stores its versioned components in `%LOCALAPPDATA%\Relay\runtime`. Close Relay and remove this runtime folder to repeat setup or reclaim its space. Your preferences, transfer index and downloaded media are separate.

## Build and test

For development, install [64-bit Python 3.12](https://www.python.org/downloads/windows/), clone the repository or extract a source archive, and open PowerShell in the folder containing `run.py`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe run.py
```

Run the tests and build the public Windows archive with the .NET Framework compiler on Windows.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe run.py --self-test
.\.venv\Scripts\python.exe build.py --release
```

The public ZIP is written to `dist\releases\v<version>\Relay-Windows-x64.zip`. The [packager](tools/release.py) includes the [launcher](tools/windows/Launcher.cs), Relay's own app code, a start guide and notices. Running the extracted launcher with `--self-test` tests setup in a separate temporary runtime and performs an offline transfer check. The first setup test needs network access.

For a local, offline-capable bundle, close Relay and run `build.py` without `--release`. That build refreshes `dist\Relay` and creates `dist\Relay-Windows-x64.zip` with the Python environment and FFmpeg included. Keep the entire folder together. See [third-party notices](CREDITS.md) before redistributing that build.

Tests use simulated album responses, a local HTTP server, a PNG and a synthetic silent HLS clip. Keep runtime dependencies in `requirements.txt` and `tools/windows/runtime.lock` in sync when updating dependencies.

## Credits and license

[gallery-dl](https://github.com/mikf/gallery-dl) supplies the gallery extractors. [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [FFmpeg](https://ffmpeg.org/) handle video downloads and processing. Thanks to [Prezcot, ZeroHackz, Lysagxra and the Cyberdrop-DL contributors](CREDITS.md#design-and-implementation-references) for the projects that informed Relay's design.

Relay's original source is available under the [MIT License](LICENSE). Dependencies retain their own licenses. See [Credits and third-party notices](CREDITS.md) for the complete acknowledgments and notes about distributing builds.
