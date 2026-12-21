# [File Renamer](https://dcwelch.github.io/file_renamer)

This File Renamer is a Windows tool designed to rename a collection of vacation photos and videos from various sources in a very simple, consistent, and specific way. The new naming format is primarily based on the date taken, when available, and can be represented as follows:
   ```bash
   <tag>_<year>_<month>_<day>_<hour>_<id>
   ```

Note that the <tag> is an optional user input, and <minute> and <second> are also optional.

Examples:
   ```bash
   20230228_092122(0).png  -->  2023_02_28_09_001.png
   Snapchat-286861347.jpg  -->  2023_03_02_17_002.jpg
   Screenshot_20240620_124449_Chrome.jpg  -->  2024_06_20_12_003.jpg
   0 Travel Day (3aaa).heic  -->  2024_06_20_17_004.heic
   0 Travel Day (4).mp4  -->  2024_06_20_17_005.mp4
   ```

This tool was created for a very specific use case (to help organize photos from various common sources at the press of a button), so it is intentionally static and simple. For more complicated and powerful tools, see some of the alternatives listed below. Visit [dcwelch.github.io/file_renamer](https://dcwelch.github.io/file_renamer) for more high-level information on this file renamer.

![example_file_renamer_gui](https://github.com/user-attachments/assets/fcdd43af-fcf1-448f-b83b-66fc174a3122)

## Features
- Renames files using date taken-equivelant metadata (e.g., `DateTimeOriginal` for images)
- Handles missing metadata gracefully with fallback timestamps (typically using last modified date)
  - Designates these files in a separate, reviewable category prefixed with "ZZZ_"
- Support for a majority of common image and videos file formats, including...
  - .png/.jpg/.jpeg image files via `pillow`
  - .heic image files via `pillow-heif`
  - .mp4/.mov video files via `ffprobe`
  - no other file formats are currently tested, but most others should process normally using the fallback date at a minimum
- Logs operations which maintain name mapping to...
  1. A live GUI log window
  2. A log file in the selected directory and a dedicated `logs` directory
- Intuitive GUI built with `Tkinter`
- Built for Windows

## Alternatives

Many similar tasks may find themselves better solved with one of these tools:
- [Bulk Rename Utility](https://www.bulkrenameutility.co.uk/)
- [Microsoft PowerRename](https://learn.microsoft.com/en-us/windows/powertoys/powerrename)
- [Szyszka](https://github.com/qarmin/szyszka)

## Download the latest version of the tool
Visit [dcwelch.github.io/file_renamer](https://dcwelch.github.io/file_renamer) or the repo's [Releases](https://github.com/DCWelch/file_renamer/releases) tab to download the executable and necessary supporting files, which are packaged together in a zip file called `rename_files_executable.zip`.

## Build locally on Windows

1. Install **Python 3.12 or later** with Tcl/Tk support (included in the standard Windows installer). Enable the Python launcher or add Python to PATH. Python and an internet connection are needed for building; Python is not needed to run the finished app.
2. Clone this repository, or download and extract its source ZIP:
   ```powershell
   git clone https://github.com/DCWelch/file_renamer.git
   cd file_renamer
   ```
3. Double-click **`build.bat`** in the repository folder. It creates an isolated `.venv-build` environment, installs the dependencies and PyInstaller, and builds the app. It also creates or updates a **File Renamer** shortcut on your Desktop. The window stays open so you can see success or error messages. No environment activation or administrator privileges are required.
4. Double-click **`rename_files.exe`** in the main repository folder, or use the **File Renamer** Desktop shortcut.

The executable is self-contained, including Python and the Tcl/Tk DLLs needed by the interface. You can copy or share just `rename_files.exe`; no `_internal` folder is needed. Logs are saved in a `logs` folder beside the executable as well as in the selected photo folder. Old build output is kept under `build/legacy-dist` and is no longer used.

To rebuild after changing or updating the source, close the running app and double-click `build.bat` again. This reuses the build environment and replaces `rename_files.exe` in the main repository folder and refreshes the Desktop shortcut.

For a terminal or CI build, run:
```powershell
python scripts/build.py
```
To also create the Desktop shortcut from a terminal, use `python scripts/build.py --desktop-shortcut`. You can recreate the shortcut after moving the executable with `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/create_shortcut.ps1 -ExecutablePath "C:\path\to\rename_files.exe"`.

The script works from any working directory when invoked by its full path. GitHub Actions uses this same script to build its downloadable artifact.

**Video timestamps:** FFmpeg's `ffprobe` is not bundled. Install it and add it to PATH if you want capture dates read from video metadata. Without it, videos use their file modification timestamps and receive the `ZZZ_` fallback marker. Photo processing does not require FFmpeg.

### Run directly from source
If you prefer to run the Python script without building:
```powershell
python -m pip install -r scripts/requirements.txt
python src/rename_files.py
```

## Usage
1. Launch the application (via rename_files.exe)
2. Use the `Pick Folder` button to select a target directory
   - After selection, the button changes to `Change Folder`.
   - The app displays photo, video, and other file counts. Only files directly in this folder are counted; subfolders and `.txt` files are excluded.
3. Optionally select `Convert .heic to .jpg`, `Keep only still image from iPhone Live Photos`, `Add filename tag`, `Include minutes and seconds`, and/or `Remove Duplicates (photos only)`. Including minutes and seconds adds two zero-padded fields after the hour: `<year>_<month>_<day>_<hour>_<minute>_<second>_<id>`. With a tag enabled, `<tag>_` is prepended. The `Renamed file format:` preview updates to reflect these options.
4. Click `Start Renaming` to process the selected directory. All options are off by default. Existing destination files are never overwritten; failures are reported in the log.

### Keep only still images from Live Photos

When `Keep only still image from iPhone Live Photos` is checked, the app matches `.heic`, `.jpg`, or `.jpeg` still images with `.mov` files with the same filename before the extension, ignoring letter case (for example, `IMG_1234.HEIC` and `IMG_1234.MOV`). Matching uses filenames, not Live Photo metadata, and only looks in the selected folder. Standalone MOV files remain in the normal renaming workflow. All three still-image formats use this same setting.

Matched MOV files move into `original_live_photo_movs` with their original filenames before the still images are renamed or HEICs are converted. Existing archived files are preserved by adding a numeric suffix when needed. These MOVs are excluded from renaming, ID numbering, and the displayed count of files to rename; the preview separately shows how many will be archived. If archiving fails, both files in that pair are left unchanged and the error is logged.

This works with `Convert .heic to .jpg`: the JPG stays in the main folder, the HEIC is preserved in `original_heics`, and the MOV is preserved in `original_live_photo_movs`. If JPEG conversion fails, the HEIC stays in place and its MOV remains safely archived. No original MOV is deleted.

All settings are off by default. In wide windows, conversion, Live Photo, and duplicate settings sit to the left of the centered buttons, with tag and time settings to the right. In narrow windows, the options stack below the buttons.

### Remove duplicate photos

`Remove Duplicates (photos only)` is optional and off by default. It ignores filenames and descriptive metadata such as capture dates and comments, compares dimensions after orientation first, and only decodes photos in matching dimension/color-profile groups. Fingerprints narrow the search; exact decoded RGBA pixel comparisons confirm matches, including transparency. A one-pixel difference keeps both photos. Videos are never compared or removed by this setting.

Duplicates move into `duplicates` under their original filenames before renaming and HEIC conversion. Archive filename collisions get numeric suffixes; nothing is overwritten. The log identifies the retained and archived copies, reports scan progress, and gives the final duplicate count. Archive failures leave that photo in the normal rename workflow. The initial folder count is before duplicate removal; scanning begins only after clicking Start Renaming.

The retained copy is chosen deterministically by filename, preferring still images that had matching Live Photo MOVs. Live Photo MOV archiving runs first when enabled, so its behavior is preserved alongside duplicate removal.

To avoid falsely equating different content, photos with different embedded color profiles are kept separately, and multi-frame images, high-bit-depth images, unsupported color modes, and unreadable photos are skipped by the duplicate check. Orientation is applied; other EXIF fields do not affect matching. Resized or recompressed photos generally remain because their pixels differ. This is exact matching, not visual similarity detection.

Scanning adds decoding time for candidate photos. Photos with unique dimensions/profile combinations skip pixel decoding, and memory use is limited to a few decoded images rather than the whole collection. Leave the option unchecked to skip this scan entirely.

## Directory Structure
```plaintext
file_renamer/
|-- rename_files.exe          # Double-click to launch (generated)
|-- build.bat                 # Double-click to build and update Desktop shortcut
|-- README.md
|-- LICENSE
|-- src/
|   |-- rename_files.py       # Application source
|   `-- duplicates.py         # Exact photo matching
|-- assets/
|   `-- file_renamer_icon.ico
|-- scripts/
|   |-- build.py              # Shared local and CI builder
|   |-- create_shortcut.ps1
|   `-- requirements.txt
|-- tests/
|   |-- test_rename_files.py
|   `-- test_duplicates.py
|-- .github/                 # GitHub Actions workflow
|-- .venv-build/             # Isolated build environment (generated)
|-- logs/                    # Runtime logs
`-- build/                   # Build intermediates and legacy output
```

Run the tests from the repository folder with:
```powershell
python -m unittest discover -s tests -v
```

## Contributing and Feedback

Contributions and feedback are always welcome! Here's how you can get involved:

### Reporting Issues or Requesting Features
If you encounter a bug or have ideas for new features, please use the [GitHub Issues](https://github.com/DCWelch/file_renamer/issues) page to...
- **Report Bugs**: Provide a clear description, steps to reproduce, and any relevant logs or screenshots
- **Request Features**: Share your suggestions for new features or improvements

### Submitting Code Contributions
If you'd like to contribute code changes...
1. Fork the repository
2. Create a new branch for your feature or bug fix
3. Submit a pull request with a detailed description of your proposed changes

Any feedback, suggestions, or contributions are greatly appreciated!

## License
This project is licensed under the [MIT License](LICENSE)

## Acknowledgments
- **[`Pillow`](https://pillow.readthedocs.io/)**: For image processing and EXIF metadata handling
- **[`pillow-heif`](https://github.com/carsales/pillow-heif)**: For HEIC/HEIF image support
- **[`pytz`](https://pytz.sourceforge.net/)**: For timezone handling
- **[`FFmpeg`](https://ffmpeg.org/)**: For video metadata extraction via `ffprobe`
- **[`Tkinter`](https://docs.python.org/3/library/tkinter.html)**: For the GUI resources
- **[`Flaticon`](https://www.flaticon.com/)**: [Folder icons](https://www.flaticon.com/free-icons/folder) created by [Freepik](https://www.flaticon.com/authors/freepik)
- The Python community: For providing the libraries and tools that power this application

## Contact
For questions, feedback, or support, feel free to contact me at [dcwelch545@gmail.com](mailto:dcwelch545@gmail.com)
