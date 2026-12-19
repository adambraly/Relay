# Relay

Relay is a Windows desktop app for downloading images and videos from **Cyberdrop**, **Gofile**, **Flickr**, **Imgur** and other sites. Paste a public link, choose a folder and press **Enter**.

![Relay's link field, folder picker and transfer list](docs/relay.png)

## Run on Windows

This repository contains the source. Install [64-bit Python 3.12](https://www.python.org/downloads/windows/), then [download the source ZIP](https://github.com/adambraly/Relay/archive/refs/heads/main.zip) and extract it, or clone the repository. Open PowerShell in the folder containing `run.py`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

On subsequent launches, run only the last command. To make a portable Windows app for your own machine, see [Build and test](#build-and-test).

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
- **Video pages** use [yt-dlp extractors](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) and bundled FFmpeg. Use individual video URLs. Only the first item of a playlist is requested. Live video is excluded. For sites such as YouTube, Relay detects an existing [supported Node or Deno runtime](https://github.com/yt-dlp/yt-dlp/wiki/EJS) on PATH. The ZIP does not include a JavaScript runtime.
- **Direct files** include JPEG, PNG, WebP, GIF, AVIF, HEIC, MP4, MOV, WebM and MKV. HLS and DASH manifests use the video engine. Simple HTML pages can supply linked files and embedded images or videos. This may also pick up page graphics.

Site support changes over time. The upstream lists cover more features than Relay exposes. Use media you have permission to save. There is no login, browser cookie import or DRM removal. Sites requiring accounts, challenges, or dynamic page scripts can fail. An unsupported page may only expose a preview.

## Files and privacy

Relay starts transfers as files are discovered. It reuses network connections, checks file signatures and known sizes, and assigns numbered names if a filename is taken. Direct transfers use HTTP ranges when the server supports them. Some servers require a restart. Video processing and network timeouts can delay a stop.

Settings and a transfer index are stored in `%LOCALAPPDATA%\Relay`. The index records hashed identifiers, local filenames, sizes, timestamps and resume validators. Relay does not record a history of pasted links. Partial downloads live in the destination as `.relay-…` files or folders and may include video engine metadata. Keep those to resume. If you remove a finished file, the next run fetches it again. Avoid running two copies on the same batch and folder simultaneously.

## Build and test

After creating the virtual environment above, install the development tools and run the checks.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe run.py --self-test
.\.venv\Scripts\python.exe build.py
```

The build produces `dist\Relay\Relay.exe` and `dist\Relay-Windows-x64.zip`. Keep the entire folder together, including `_internal`. Close the app before rebuilding. The build script refreshes the output folder and runs an offline check before zipping. The check uses a temporary loopback server, a PNG and a synthetic silent HLS clip. It exercises the download button, then verifies repeat downloads are skipped. Run `Relay.exe --self-test` to repeat it. On failure, see `relay-check.log` in the working directory.

Pinned extractor versions are in `requirements.txt`. When hosts change, update and test the relevant package, then rebuild. Tests use simulated album and file responses for site-specific behavior.

## Credits and license

[gallery-dl](https://github.com/mikf/gallery-dl) supplies the gallery extractors. [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [FFmpeg](https://ffmpeg.org/) handle video downloads and processing. Thanks to [Prezcot, ZeroHackz, Lysagxra and the Cyberdrop-DL contributors](CREDITS.md#design-and-implementation-references) for the projects that informed Relay's design.

Relay's original source is available under the [MIT License](LICENSE). Dependencies retain their own licenses. See [Credits and third-party notices](CREDITS.md) for the complete acknowledgments and notes about distributing builds.
