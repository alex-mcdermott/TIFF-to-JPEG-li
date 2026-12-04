# TIFF-to-JPEG-li

Turn the 16-bit TIFFs you export from Capture One or Lightroom into small JPEGs
that still look like the TIFF, without giving up your metadata, your colour
profile or your Content Credentials.

It uses [jpegli](https://github.com/google/jpegli), Google's JPEG encoder. jpegli
reads the full 16-bit image, so you get smoother gradients and smaller files
than a normal 8-bit JPEG export, and the result still opens anywhere a JPEG does.
A 240 MB TIFF from a 40 MP camera typically becomes a JPEG of about 2–3 MB.

It runs on **Windows** (a ready-made app) and **macOS** (a Python script you
add to Finder and Capture One). JPEG XL and HEIC versions are included too,
plus a [date/time fix](#datetime-fix) that sets any image's file dates to when
the photo was taken, without changing the image.

> ⚠️ **By default the TIFF is permanently deleted** once its JPEG has been
> written and checked. To keep the TIFFs or send them to the Recycle Bin /
> Trash, change one setting (see [Settings](#settings)) before you start.

- [What it does](#what-it-does)
- [Windows guide](#windows-guide)
- [macOS guide](#macos-guide)
- [Date/time fix](#datetime-fix)
- [Settings](#settings)
- [Content Credentials](#content-credentials)
- [Other formats: JPEG XL, HEIC, AVIF](#other-formats-jpeg-xl-heic-avif)
- [Troubleshooting](#troubleshooting)
- [For developers](#for-developers)

## What it does

For every TIFF you give it, it:

1. **Encodes a JPEG with jpegli.** Images under 28 megapixels get quality 87
   with full-resolution colour (4:4:4). Larger ones get quality 84 with 4:2:0,
   because their pixels are smaller when viewed.
2. **Copies all the metadata back**: EXIF, IPTC, XMP and the ICC colour
   profile, so Display P3 and Adobe RGB exports stay wide-gamut. It also sets
   the file's date to when the photo was taken, and fills in the 35 mm
   equivalent focal length for cameras that don't record it.
3. **Signs it with [Content Credentials](#content-credentials)** (C2PA),
   linked to any provenance already in the TIFF, if you install c2patool.
4. **Replaces the TIFF**: the JPEG is written in one step, so apps never see a
   half-written file, then the TIFF is deleted, sent to the Recycle Bin, or kept.

The app has no window. If something goes wrong you get a message naming the
files, and those TIFFs are left alone.

## Windows guide

### 1. Download

Go to the [**Releases page**](../../releases/latest) and download
`TIFF-to-JPEG-li-windows-….zip`. Unzip it somewhere permanent, for example
`C:\Tools\TIFF-to-JPEG-li`. Capture One and the right-click menu will point
at this folder, so don't leave it in Downloads.

The zip contains:

| File | What it is |
|---|---|
| `TIFF-to-JPEGli.exe` | The JPEG converter |
| `TIFF-to-JPEGli.toml` | Its settings (open in Notepad) |
| `Fix-Image-Dates.exe` | The [date/time fix](#datetime-fix) |
| `TIFF-to-JXL.exe`, `TIFF-to-HEIF.exe` + `.toml` | JPEG XL and HEIC versions (optional) |
| `windows-context-menu.ps1` | Adds both tools to the right-click menu |

### 2. Install the tools it uses

The converter drives a few free command-line tools, and they need to be on
your `PATH` so it can find them.

| Tool | Needed for | How to install |
|---|---|---|
| **ImageMagick** | reading TIFFs | In PowerShell: `winget install ImageMagick.ImageMagick`, or use the [installer](https://imagemagick.org/script/download.php#windows) and tick *Add application directory to your system path* |
| **ExifTool** | metadata | `winget install OliverBetz.ExifTool`, or the [installer](https://oliverbetz.de/pages/Artikel/ExifTool-for-Windows) |
| **cjpegli** (libjxl) | encoding | Download `jxl-x64-windows-static.zip` from the [libjxl releases](https://github.com/libjxl/libjxl/releases), unzip it to e.g. `C:\Program Files\libjxl`, and add its `bin` folder to your `PATH` (see below). This also gives you `cjxl` for JPEG XL. |
| **c2patool** | Content Credentials (optional) | Download the Windows zip from the [c2pa-rs releases](https://github.com/contentauth/c2pa-rs/releases) (look for `c2patool`), unzip, and add the folder to your `PATH` |

**Adding a folder to your PATH:** press Start, type *environment variables*,
open **Edit environment variables for your account**, select **Path** →
**Edit** → **New**, paste the folder, then click OK twice. Restart any open
apps (including Capture One) so they see the change.

Don't want Content Credentials? Skip c2patool and set `enabled = false` under
`[c2pa]` in the settings.

### 3. Check it works

Double-click `TIFF-to-JPEGli.exe`.

- If it says **"missing tools"**, it lists which ones it can't find. Revisit
  step 2, then restart the computer to be sure the PATH change has taken effect.
- If it says **"Drop TIFF files or folders onto this app…"**, you're ready. The
  message also shows where its settings file and log are.

The first time, Windows SmartScreen may say *"Windows protected your PC"*,
because the app isn't code-signed. Click **More info** → **Run anyway**.

### 4. Add your name

Open `TIFF-to-JPEGli.toml` in Notepad and put your name between the quotes:

```toml
author = "Your Name"
```

This is recorded as the author in the Content Credentials. While you're there,
decide what should happen to the TIFFs (`original` under `[output]`, see
[Settings](#settings)).

### 5. Use it

Use any of these:

- **Drag and drop** TIFFs, or a whole folder, onto `TIFF-to-JPEGli.exe`.
- **Right-click menu:** in the unzipped folder, right-click
  `windows-context-menu.ps1` → **Run with PowerShell**, or run:
  ```powershell
  powershell -ExecutionPolicy Bypass -File windows-context-menu.ps1
  ```
  This adds **Convert to JPEG-li** (for TIFFs) and **Apply date/time fix**
  (for images and folders). Then:
  - **A few files:** right-click them and choose the entry. On Windows 11 it's
    under **Show more options**.
  - **Big batches:** right-click → **Send to** → the entry. This hands the
    whole selection to one copy of the app, which converts 8 at a time
    instead of starting them all at once.

  Run the script again if you move the folder, or with `-Uninstall` to remove
  the entries.
- **Capture One:** in your export recipe, on the **File** tab set **Open With**
  to `TIFF-to-JPEGli.exe`. Every exported TIFF is converted as soon as it's
  written.
- **Lightroom Classic:** in **Export**, under **Post-Processing → After
  Export**, choose **Open in Other Application…** and pick
  `TIFF-to-JPEGli.exe`.

## macOS guide

On macOS you run the Python script, and Automator turns it into a Finder
right-click action and an app Capture One can open.

### 1. Install the tools

You need [Homebrew](https://brew.sh). If you don't have it, paste the install
command from brew.sh into Terminal. Then run:

```sh
brew install python imagemagick exiftool c2patool cmake
```

`c2patool` is only needed for Content Credentials. Add `jpeg-xl` for JPEG XL
output and `libheif` for HEIC. The script needs Python 3.11 or newer; the one
Homebrew installs is fine, but the `/usr/bin/python3` that comes with macOS is
too old.

**cjpegli** isn't in Homebrew: its `jpeg-xl` stopped including it when jpegli
moved to its own project, and libjxl publishes no Mac downloads. Build it from
[Google's source](https://github.com/google/jpegli) instead. This takes a few
minutes and needs Apple's command-line tools (`xcode-select --install`, if you
haven't already):

```sh
git clone --depth 1 --recursive --shallow-submodules https://github.com/google/jpegli.git /tmp/jpegli
cmake -S /tmp/jpegli -B /tmp/jpegli/build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF \
  -DBUILD_SHARED_LIBS=OFF -DJPEGLI_ENABLE_OPENEXR=OFF -DCMAKE_DISABLE_FIND_PACKAGE_GIF=ON \
  -DCMAKE_DISABLE_FIND_PACKAGE_JPEG=ON -DCMAKE_DISABLE_FIND_PACKAGE_PNG=ON
cmake --build /tmp/jpegli/build --target cjpegli -j
cp /tmp/jpegli/build/tools/cjpegli "$(brew --prefix)/bin/"
```

The options build a `cjpegli` that uses only macOS's own libraries, so later
Homebrew upgrades can't break it. (A `cjpegli` left over from an older
Homebrew `jpeg-xl` stops working when Homebrew updates its libraries: running
it says *Library not loaded: libjxl_threads*. Delete it and build the new one.)

### 2. Download

On this page click **Code → Download ZIP**, unzip it, rename the folder to
`TIFF-to-JPEG-li` and move it to your home folder's **Applications** folder
(`~/Applications/TIFF-to-JPEG-li`). If you use git:

```sh
git clone https://github.com/alex-mcdermott/TIFF-to-JPEG-li.git ~/Applications/TIFF-to-JPEG-li
```

### 3. Check it works

```sh
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
python3 ~/Applications/TIFF-to-JPEG-li/tiff_to_jpegli.py
```

It either lists any **missing tools**, or says *"Drop TIFF files or folders
onto this app…"*, which means you're ready. To convert a file from Terminal:

```sh
python3 ~/Applications/TIFF-to-JPEG-li/tiff_to_jpegli.py ~/Pictures/photo.tif
```

### 4. Add your name

Copy the example settings next to the script and edit them:

```sh
cd ~/Applications/TIFF-to-JPEG-li
cp tiff_to_jpegli.example.toml tiff_to_jpegli.toml
open -e tiff_to_jpegli.toml
```

Set `author = "Your Name"` and choose what happens to the TIFFs (see
[Settings](#settings)).

### 5. Add it to Finder, Capture One and Lightroom

```sh
python3 ~/Applications/TIFF-to-JPEG-li/macos/install_macos.py
```

This adds, for **Convert to JPEG-li** and **Apply date-time fix**:

- **Finder Quick Actions:** select files, right-click → **Quick Actions** →
  the action. *Convert to JPEG-li* only appears for TIFFs. If one is missing,
  right-click a file → **Quick Actions → Customise…** and switch it on.
- **Apps in `~/Applications`** for Capture One and Lightroom.
  **Capture One:** export recipe → **File** tab → **Open With** → *Convert to
  JPEG-li* (or *Apply date-time fix*). **Lightroom Classic:** **Export →
  Post-Processing → After Export → Open in Other Application…** → the app.
  You can also drop files onto them.

The first time they run, macOS may ask to let them access the folder your
photos are in. Allow it. Run the installer again if you move the folder, or
with `--uninstall` to remove everything it added.

To put the two apps somewhere else, add `--apps-dir`, for example
`--apps-dir /Applications/Tools`. Copies left in the old place are removed.
A folder in `/Applications` needs an administrator to create it first:

```sh
sudo mkdir -p /Applications/Tools && sudo chown "$USER" /Applications/Tools
```

<details>
<summary>Doing it by hand in Automator instead</summary>

1. Open **Automator** → **New Document** → **Quick Action** (for Finder) or
   **Application** (for Capture One / Lightroom).
2. For a Quick Action, set *Workflow receives current* to **image files** in
   **Finder**.
3. Drag in **Run Shell Script**. Set *Shell* to **/bin/zsh** and *Pass input*
   to **as arguments**.
4. Replace its contents with the following. For the date fix, use
   `fix_image_dates.py` instead of `tiff_to_jpegli.py`.
   ```sh
   export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
   python3 "$HOME/Applications/TIFF-to-JPEG-li/tiff_to_jpegli.py" "$@" || true
   ```
   (`|| true` stops Automator adding its own vague error after the script's
   message.)
5. Save it as **Convert to JPEG-li** (an Application goes in **Applications**).

</details>

## Date/time fix

**Fix-Image-Dates** (`fix_image_dates.py` on macOS) sets each file's
**modified** and **created** dates to the photo's EXIF **date taken**, so
Explorer, Finder and photo apps sort your exports by when they were shot. It
works on JPEG, TIFF, PNG, HEIC, AVIF, JPEG XL and raw files, and on whole
folders (including subfolders).

**The image itself is not changed.** Only the file-system dates are, so the
pixels, metadata and Content Credentials stay byte-for-byte identical. Files
without a date taken are left alone, and you're told which ones.

Use it like the converter: drop images or folders on it, use the right-click
**Apply date/time fix** entry (Windows: also on folders; macOS: Quick Action),
or choose it as the **Open With** app in a Capture One or Lightroom export,
for exports in any format. The JPEG converter already does this for its own
output, so you don't need both.

It needs only ExifTool.

## Settings

Each converter reads a settings file **next to it with the same name**:
`TIFF-to-JPEGli.exe` reads `TIFF-to-JPEGli.toml`, and `tiff_to_jpegli.py`
reads `tiff_to_jpegli.toml`. Everything is optional. Anything you leave out
uses the default, and [`tiff_to_jpegli.example.toml`](tiff_to_jpegli.example.toml)
lists every setting with an explanation. The ones you're most likely to want:

```toml
author = "Your Name"   # recorded in the Content Credentials
workers = 0            # files converted at once; 0 = automatic (half your CPU threads, max 8)
sharpen = []           # optional output sharpening, e.g. ["0x0.5+0.35+0.03"]

[jpeg]
small = { quality = 87, subsampling = "444" }   # images under 28 MP
large = { quality = 84, subsampling = "420" }   # everything larger

[output]
original = "delete"    # what happens to the TIFF: "delete", "recycle" or "keep"
```

**Variants without rebuilding:** copy the app under a new name, for example
`TIFF-to-JPEGli-Sharpen.exe`, and give it its own
`TIFF-to-JPEGli-Sharpen.toml`. Several people can share one copy, each with
their own name in their own settings file.

## Content Credentials

[Content Credentials](https://contentcredentials.org) (the C2PA standard)
attach a signed record to the image saying where it came from: here, that the
JPEG was converted from your TIFF, by you. If the TIFF already has credentials
(Capture One can add them on export), the JPEG's record links to them. Anyone
can inspect a file at <https://contentcredentials.org/verify>.

Without your own certificate, c2patool signs with its built-in **test**
certificate, so viewers show the signer as "C2PA Test Signing Cert". To sign
as yourself, see [docs/content-credentials.md](docs/content-credentials.md).
A helper script creates a certificate for you.

## Other formats: JPEG XL, HEIC, AVIF

Each format runs through the same pipeline, with the same settings and safety
checks. The files were tested in XnView MP, Windows' own decoders and
libheif/libjxl, using real photos and a colour test chart.

| | Size at the same quality as the JPEG | Opens in | Content Credentials |
|---|---|---|---|
| **JPEG** (`TIFF-to-JPEGli`) | — | everything | ✅ |
| **JPEG XL** (`TIFF-to-JXL`) | **25–30% smaller** | growing, but patchy | ❌ not yet |
| **HEIC** (`TIFF-to-HEIF`) | about the same | Apple, Windows, most phones | ✅ |
| **AVIF** (PowerShell script) | — | browsers, newer apps | ❌ |

**JPEG is the recommended choice for now.** JPEG XL is genuinely smaller, but
viewer support is still uneven. XnView MP shows wide-gamut JPEG XL clipped
to sRGB, and Windows' JPEG XL extension ignores Display P3. A jpegli JPEG can
later be repacked losslessly as JPEG XL with `cjxl`, so you lose nothing by
waiting.

To use JPEG XL, install `cjxl` (it comes with the libjxl download / `brew
install jpeg-xl`). For HEIC, install libheif's `heif-enc` and `heif-info`: on
Windows through [MSYS2](https://www.msys2.org) (`pacman -S
mingw-w64-x86_64-libheif`, then add `C:\msys64\mingw64\bin` to your PATH),
and on macOS with `brew install libheif`. On macOS run `tiff_to_jxl.py` or
`tiff_to_heif.py` instead of `tiff_to_jpegli.py`.

Details and measurements:
- [docs/heic-colour.md](docs/heic-colour.md): how HEIC colour was tested,
  and why Display P3 HEICs are 8-bit and others 10-bit.
- [`avif/tiff_to_avif.ps1`](avif/tiff_to_avif.ps1): the AVIF converter
  (Windows PowerShell, settings at the top of the script).

## Troubleshooting

**"missing tools"**: the app can't find one of the tools from step 2. Open a
new terminal and type its name (`magick -version`, `exiftool -ver`,
`cjpegli --help`). If that fails, the tool isn't on your PATH yet.

**Something failed**: the message lists the files, and their TIFFs are left
untouched. The details are in the log:
- Windows: `%LOCALAPPDATA%\TIFF-to-JPEGli\TIFF-to-JPEGli.log`
- macOS: `~/Library/Logs/TIFF-to-JPEGli/TIFF-to-JPEGli.log`

(`TIFF-to-JXL`, `TIFF-to-HEIF` and `Fix-Image-Dates` log under their own names.)

**"Signing failed, keeping the unsigned file"** in the log: c2patool couldn't
sign. The JPEG is fine, just without Content Credentials. Set `required = true`
under `[c2pa]` if you'd rather keep the TIFF in that case.

**Settings problem**: a typo in the `.toml` file. The message names the
setting it didn't recognise.

**Testing other apps and websites:** colour handling differs a lot between
platforms. `python scripts/make_test_chart.py charts` makes a colour test
chart in Display P3 and sRGB. Convert it with each format and view it
wherever you'll share your photos. If "Red" looks dull or orange, the
platform decodes it wrongly. If the P3 version looks clearly more saturated
than the sRGB one, the platform ignores colour profiles.

## For developers

```sh
pip install pytest pyinstaller
python -m pytest tests     # end-to-end tests run when the image tools are installed
.\build.ps1                # Windows: builds dist\TIFF-to-JPEGli.exe, TIFF-to-JXL.exe, TIFF-to-HEIF.exe, Fix-Image-Dates.exe
```

On macOS, Homebrew's Python refuses a plain `pip install`
("externally-managed-environment"), so use a virtual environment:

```sh
python3 -m venv .venv
.venv/bin/pip install pytest
.venv/bin/python -m pytest tests
```

The colour tests use the system's own colour profiles (Windows' or macOS's);
the few that check Windows' HEIF decoder are skipped elsewhere.

- `tiff_to_jpegli.py` is the whole engine. `tiff_to_heif.py` and
  `tiff_to_jxl.py` are entry points that pick a different output format, and
  `fix_image_dates.py` reuses its helpers for the date fix.
- `scripts/windows-context-menu.ps1` and `macos/install_macos.py` set up the
  right-click entries and apps.
- Pushing a tag such as `v2.2.1` builds the Windows exes and publishes a
  release (`.github/workflows/release.yml`).
- The repository uses SHA-256 object IDs, so clone with git 2.42 or newer.

Tested on Windows with ImageMagick 7.1.2, ExifTool 13.33, libjxl 0.10.5,
c2patool 0.9.12 and libheif 1.20.2, and on macOS 26.6 (Apple silicon) with
ImageMagick 7.1.2, ExifTool 13.65, jpegli (google/jpegli, November 2026),
libjxl 0.13.0, c2patool 0.29.0 and libheif 1.23.7. See
[CHANGELOG.md](CHANGELOG.md) for what's changed.

## License

[MIT](LICENSE)
