# AILASH CLI

**AILASH LABS — Song Tagger + Movie/Series Renamer**

One Python command-line application with two tools:

- `ailash tag` — looks up music metadata and writes tags/artwork/lyrics for MP3, WAV, AIFF, FLAC, OGG, OPUS, M4A and MP4 audio.
- `ailash rename` — cleans movie names and formats TV episode names; TVMaze is used for episode titles and OMDb can supply missing movie release years.

Runs on Kali Linux, other Linux distributions, Windows 10/11, and Android Termux. Python 3.9+ is required.

> **Safety:** `rename` is preview-only by default. Use `--apply` to make changes. Always test on a copied folder first. The renamer writes an undo JSON log for each operation; keep that log until you are sure the changes are correct.

## Features

### Music tagger

- iTunes Search API: title, artist, album, album artist, genre, release date, track/disc numbers and cover-art URL.
- LRCLIB: plain and time-synchronised lyrics (when available).
- Deezer: artist image (when available).
- ID3 tags for MP3/WAV/AIFF; Vorbis comments for FLAC/OGG/OPUS; MP4 atoms for M4A/MP4.
- Technical file information can be exported to a JSON sidecar; a CSV report is created after a run.
- No API key is required for the music lookups. Internet access is required for online lookups.

### Movie / series renamer

- Removes common release noise such as resolution, source, codec and release-group labels.
- Recognises common episode patterns such as `S01E05`, `S01 EP 05`, `Season 1 Episode 5` and `1x05`.
- TVMaze episode lookup is free and does not require a key.
- OMDb is optional and is used to look up a missing movie year. Without a key, the cleaned title is retained without a year.
- Optional subfolder renaming, sidecar/subtitle renaming, dry-run preview and undo.

## Install

### Kali Linux / Debian / Ubuntu

```bash
sudo apt update
sudo apt install -y python3 python3-venv git
 git clone https://github.com/ailashailash/ailash-cli.git
cd ailash-cli
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
ailash --help
```

If your distro does not allow system-wide `pip` installs (PEP 668), use the virtual environment above. Do not use `--break-system-packages` for this project.

### Other Linux

Install Python 3.9+ and Git using your distribution's package manager, then run the same `git clone`, virtual-environment and `pip install -e .` commands above.

### Windows 10 / 11 (PowerShell)

Install Python 3.9+ (enable **Add Python to PATH**) and Git. Then:

```powershell
git clone https://github.com/ailashailash/ailash-cli.git
cd ailash-cli
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
ailash --help
```

If PowerShell blocks activation, use Command Prompt instead:

```bat
.venv\Scripts\activate.bat
```

### Android Termux

Install Termux from its official F-Droid or GitHub distribution. Then:

```bash
pkg update && pkg upgrade
pkg install -y python git
termux-setup-storage
git clone https://github.com/ailashailash/ailash-cli.git
cd ailash-cli
python -m pip install --upgrade pip
python -m pip install -e .
ailash --help
```

Grant Termux storage permission when Android asks. Shared storage is normally available under `~/storage/shared/`. Avoid modifying your only copy of media; make a backup first.

## Usage

### Music tagging

Preview matches without changing files:

```bash
ailash tag "/path/to/Music" --recursive --dry-run
```

Write tags, artwork and lyrics:

```bash
ailash tag "/path/to/Music" --recursive
```

Re-tag files that already contain title tags:

```bash
ailash tag "/path/to/Music" --recursive --force
```

Prefer India iTunes store results, and only process MP3/FLAC/M4A:

```bash
ailash tag "/path/to/Music" --country IN --formats mp3,flac,m4a
```

Skip lyrics, cover art or artist images:

```bash
ailash tag "/path/to/Music" --no-lyrics --no-cover --no-artist-image
```

Save synced lyrics as `.lrc` files and technical information as JSON sidecars:

```bash
ailash tag "/path/to/Music" --recursive --save-lrc-files --write-info-json
```

Add or override tags on every processed file:

```bash
ailash tag "/path/to/Music" --extra composer="A. R. Rahman" --extra mood=Energetic --extra language=Tamil
```

### Movie / TV renaming

Preview only (default; no files changed):

```bash
ailash rename "/path/to/Movies"
```

Apply the rename after checking the preview:

```bash
ailash rename "/path/to/Movies" --apply
```

Also rename subfolders and matching subtitles/sidecars:

```bash
ailash rename "/path/to/Movies" --rename-folders --apply
```

Do not rename matching subtitle/sidecar files:

```bash
ailash rename "/path/to/Movies" --no-sidecars --apply
```

Only scan the selected folder, not its subfolders:

```bash
ailash rename "/path/to/Movies" --no-recursive
```

Undo the most recent operation (use the same root folder):

```bash
ailash rename "/path/to/Movies" --undo
```

## API key details

| Service | Used for | API key? | Notes |
|---|---|---:|---|
| Apple iTunes Search | Music title/artist/album/cover lookup | No | Keyless public search endpoint. |
| LRCLIB | Lyrics lookup | No | Lyrics availability varies by track. |
| Deezer | Artist image lookup | No | Public search endpoint; service availability/rate limits may change. |
| TVMaze | TV show and episode titles | No | Public API; rate limits apply. |
| OMDb | Movie title/year lookup when filename has no year | **Yes, optional** | Without it, the tool keeps the cleaned movie title and cannot reliably add a missing year. |

### Get and configure an OMDb key

1. Visit [OMDb API](https://www.omdbapi.com/apikey.aspx) and request a key under its current free/paid options.
2. Check the email/activation steps provided by OMDb.
3. Set it as an environment variable; do not paste the key into a public GitHub file.

Linux / Kali / Termux (current terminal session):

```bash
export OMDB_API_KEY="YOUR_OMDB_KEY"
ailash rename "/path/to/Movies" --apply
```

Windows PowerShell (current session):

```powershell
$env:OMDB_API_KEY = "YOUR_OMDB_KEY"
ailash rename "D:\Movies" --apply
```

The renamer also accepts `--api-key`, but the environment variable is safer because command-line arguments can be stored in shell history or process listings.

**Never commit API keys, `.env` files, personal media, or private screenshots to GitHub.** If a key is accidentally published, revoke/rotate it with the provider.

## Reports and undo

- Music: `ailash_tagging_report.csv` in the selected root folder; optional `<audio-file>.info.json` and `.lrc` sidecars.
- Rename: `.ailash_rename_log_YYYYMMDD_HHMMSS.json` in the selected root folder. Keep it to use `--undo`.
- Existing destination names are skipped to avoid overwriting files.

## Build a distributable package

```bash
python -m pip install build
python -m build
```

The wheel and source archive will be in `dist/`.

## GitHub upload (first time)

Create an **empty public repository** named `ailash-cli` under your GitHub account. Do not initialise it with a README or licence because these are already in this folder. Then:

```bash
git init
git add .
git status
git commit -m "Initial release: AILASH CLI 1.0.0"
git branch -M main
git remote add origin https://github.com/ailashailash/ailash-cli.git
git push -u origin main
```

If `origin` already exists:

```bash
git remote -v
git remote set-url origin https://github.com/ailashailash/ailash-cli.git
git push -u origin main
```

## Screenshots for GitHub

Capture your real terminal after running these commands; do not publish screenshots containing API keys, usernames you want private, or personal file paths:

```bash
ailash --help
ailash tag --help
ailash rename --help
```

Save images in `screenshots/`, then add them to Git:

```bash
git add screenshots/
git commit -m "Add CLI screenshots"
git push
```

## Known limitations

- Metadata services can return a wrong first match for ambiguous filenames. Preview and verify tags before batch use; work on copies.
- Tamil lyrics, cover art and artist images are not guaranteed to exist in the upstream services.
- The metadata tagger currently uses the first iTunes result; it does not provide an interactive candidate picker.
- Audio file support depends on Mutagen and the actual codec/container; some AAC/MP4 variants may not expose all metadata fields consistently.
- File-info values are exported to JSON/report rather than written as fabricated tags.
- API endpoints, rate limits and terms may change. Respect each provider's terms and copyright rules for lyrics/artwork.

## License

MIT. See [LICENSE](LICENSE).
# ailash-cli
# ailash-cli
# ailash-cli
# ailash-cli
