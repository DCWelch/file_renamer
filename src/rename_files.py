import os
import datetime
from tkinter import Tk, Label, Button, filedialog, messagebox, Text, Scrollbar, END, RIGHT, Y, BOTH, LEFT, Frame, BooleanVar, StringVar, Checkbutton, Entry
from PIL import Image, ImageOps
from PIL.ExifTags import TAGS
import mimetypes
import subprocess
from pytz import timezone
import sys
from pillow_heif import register_heif_opener
from duplicates import find_duplicate_photos

eastern = timezone('US/Eastern')

progress_steps = [
    "Waiting...",
    "Launching...",
    "Finding Files...",
    "Extracting Dates...",
    "Sorting Files...",
    "Renaming Files...",
    "Output Statistics...",
    "Complete..."
]

LOG_FILE_NAME = "file_rename_log.txt"

register_heif_opener()

def find_files(folder_path):
    return sorted(
        os.path.join(folder_path, name)
        for name in os.listdir(folder_path)
        if os.path.isfile(os.path.join(folder_path, name))
        and not name.lower().endswith('.txt')
    )


def validate_tag(tag):
    tag = tag.strip()
    if not tag:
        raise ValueError("Enter a tag or uncheck Add filename tag.")
    if any(char in '<>:"/\\|?*' or ord(char) < 32 for char in tag):
        raise ValueError('Tags cannot contain control characters or these characters: < > : " / \\ | ? *')
    return tag


def find_live_photo_pairs(files):
    """Match MOVs to HEIC/JPG/JPEG stills by filename stem, ignoring case."""
    stills = {
        os.path.splitext(os.path.basename(path))[0].casefold(): path
        for path in files if os.path.splitext(path)[1].lower() in ('.heic', '.jpg', '.jpeg')
    }
    return {
        path: stills[os.path.splitext(os.path.basename(path))[0].casefold()]
        for path in files
        if os.path.splitext(path)[1].lower() == '.mov'
        and os.path.splitext(os.path.basename(path))[0].casefold() in stills
    }


def archive_original(source, subfolder):
    originals_folder = os.path.join(os.path.dirname(source), subfolder)
    os.makedirs(originals_folder, exist_ok=True)
    original_name = os.path.basename(source)
    archived_path = os.path.join(originals_folder, original_name)
    stem, extension = os.path.splitext(original_name)
    counter = 2
    while os.path.exists(archived_path):
        archived_path = os.path.join(originals_folder, f'{stem}_{counter}{extension}')
        counter += 1
    os.rename(source, archived_path)
    return archived_path


def convert_heic_to_jpeg(source, destination):
    """Save a JPEG, then archive the original HEIC without replacing older originals."""
    created = False
    try:
        with Image.open(source) as image:
            oriented = ImageOps.exif_transpose(image)
            with oriented.convert('RGB') as rgb:
                options = {'quality': 95, 'exif': oriented.getexif().tobytes()}
                if oriented.info.get('icc_profile'):
                    options['icc_profile'] = oriented.info['icc_profile']
                with open(destination, 'xb') as output:
                    created = True
                    rgb.save(output, format='JPEG', **options)
        stat = os.stat(source)
        os.utime(destination, (stat.st_atime, stat.st_mtime))
        archived_path = archive_original(source, 'original_heics')
    except Exception:
        if created:
            os.remove(destination)
        raise
    return archived_path

def write_log(message):
    log_widget.insert(END, message + "\n")
    log_widget.see(END)
    log_widget.update()
    with open(main_log_file, "a") as log_file:
        log_file.write(message + "\n")
    with open(secondary_log_file, "a") as log_file:
        log_file.write(message + "\n")

def update_progress_bar(current_step):
    for idx, step_label in enumerate(progress_bar_labels):
        if idx == current_step:
            step_label.config(bg="lightgreen", fg="black")
        elif idx < current_step:
            step_label.config(bg="gray", fg="white")
        else:
            step_label.config(bg="lightgray", fg="black")
    progress_bar.update()

def generate_log_filename(base_name, directory):
    """
    Generate a unique log filename in the given directory.
    """
    filename = f"{base_name}.txt"
    counter = 2
    while os.path.exists(os.path.join(directory, filename)):
        filename = f"{base_name}_{counter}.txt"
        counter += 1
    return os.path.join(directory, filename)

def get_date_taken(file_path):
    fallback_creation_time = datetime.datetime.fromtimestamp(os.path.getctime(file_path))
    fallback_modification_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
    date_taken = None
    is_fallback = True
    image = None

    try:
        mime_type, _ = mimetypes.guess_type(file_path)
        if mime_type and mime_type.startswith('image'):
            image = Image.open(file_path)

            if mime_type in ("image/heic", "image/heif"):
                try:
                    try:
                        import piexif
                    except ImportError as e:
                        write_log(f"[ERROR] Failed to import piexif: {e}")

                    metadata = image.info.get("exif")
                    xmp_data = image.info.get("xmp")

                    if metadata:
                        try:
                            exif_dict = piexif.load(metadata)

                            datetime_original = exif_dict.get("Exif", {}).get(piexif.ExifIFD.DateTimeOriginal)
                            if datetime_original:
                                datetime_original = datetime_original.decode("utf-8")  # Convert bytes to string
                                naive_time = datetime.datetime.strptime(datetime_original, '%Y:%m:%d %H:%M:%S')
                                date_taken = eastern.localize(naive_time) if naive_time.tzinfo is None else naive_time.astimezone(eastern)
                                is_fallback = False

                            if date_taken is None:
                                datetime_digitized = exif_dict.get("Exif", {}).get(piexif.ExifIFD.DateTimeDigitized)
                                if datetime_digitized:
                                    datetime_digitized = datetime_digitized.decode("utf-8")
                                    naive_time = datetime.datetime.strptime(datetime_digitized, '%Y:%m:%d %H:%M:%S')
                                    date_taken = eastern.localize(naive_time) if naive_time.tzinfo is None else naive_time.astimezone(eastern)
                                    is_fallback = False
                        except Exception as exif_error:
                            write_log(f"[ERROR] Failed to parse EXIF metadata using piexif for {file_path}: {exif_error}")

                    if date_taken is None and xmp_data:
                        try:
                            import xml.etree.ElementTree as ET
                            root = ET.fromstring(xmp_data)
                            create_date = root.find(".//{http://ns.adobe.com/xap/1.0/}CreateDate")
                            if create_date is not None:
                                naive_time = datetime.datetime.strptime(create_date.text, '%Y-%m-%dT%H:%M:%S')
                                date_taken = eastern.localize(naive_time) if naive_time.tzinfo is None else naive_time.astimezone(eastern)
                                is_fallback = False
                        except Exception as xmp_error:
                            write_log(f"[ERROR] Failed to parse XMP metadata for {file_path}: {xmp_error}")

                except Exception as e:
                    write_log(f"[ERROR] Processing HEIC/HEIF metadata failed for {file_path}: {e}")

            else:
                exif_data = image._getexif()
                if exif_data:
                    for tag, value in exif_data.items():
                        decoded = TAGS.get(tag, tag)
                        if decoded == "DateTimeOriginal":
                            naive_time = datetime.datetime.strptime(value, '%Y:%m:%d %H:%M:%S')
                            date_taken = eastern.localize(naive_time) if naive_time.tzinfo is None else naive_time.astimezone(eastern)
                            is_fallback = False
                            break
                        elif decoded == "DateTimeDigitized":
                            naive_time = datetime.datetime.strptime(value, '%Y:%m:%d %H:%M:%S')
                            date_taken = eastern.localize(naive_time) if naive_time.tzinfo is None else naive_time.astimezone(eastern)
                            is_fallback = False
                            break

        elif mime_type and mime_type.startswith('video'):
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                 "format_tags=creation_time", "-of", "default=noprint_wrappers=1:nokey=1", file_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            creation_time = result.stdout.decode().strip()
            if creation_time:
                naive_time = datetime.datetime.fromisoformat(creation_time.replace('Z', ''))
                date_taken = eastern.localize(naive_time) if naive_time.tzinfo is None else naive_time.astimezone(eastern)
                is_fallback = False

    except Exception as e:
        write_log(f"Error processing file {file_path}:  {e}")
    finally:
        if image is not None:
            image.close()

    if date_taken is None:
        date_taken = eastern.localize(fallback_modification_time)

    return date_taken, is_fallback

def rename_files_by_date(folder_path, convert_heic=False, tag=None, include_minutes_seconds=False,
                         keep_live_photo_stills=False, remove_duplicates=False):
    global main_log_file, secondary_log_file

    if tag is not None:
        tag = validate_tag(tag)

    if getattr(sys, 'frozen', False):
        script_directory = os.path.dirname(os.path.abspath(sys.executable))
    else:
        script_directory = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    logs_directory = os.path.join(script_directory, "logs")

    os.makedirs(logs_directory, exist_ok=True)

    main_log_file = generate_log_filename("file_rename_log", logs_directory)
    secondary_log_file = generate_log_filename("file_rename_log", folder_path)

    write_log("File Rename Log")
    write_log("=" * 40)
    write_log("")

    write_log("Step 1:  Launching rename script...")
    update_progress_bar(1)
    write_log(f"Timezone being used:  {eastern.zone}")

    write_log("Step 2:  Finding files in folder...")
    update_progress_bar(2)
    files = find_files(folder_path)
    preferred_stills = set(find_live_photo_pairs(files).values())
    archived_mov_count = 0
    skipped_pair_count = 0
    if keep_live_photo_stills:
        pairs = find_live_photo_pairs(files)
        excluded = set(pairs)
        for mov_path, still_path in pairs.items():
            try:
                archived_path = archive_original(mov_path, 'original_live_photo_movs')
                archived_mov_count += 1
                write_log(f'Live Photo MOV preserved:  {mov_path}  -->  {archived_path}')
            except OSError as error:
                # Keep both original names intact so the pair can be retried.
                excluded.add(still_path)
                skipped_pair_count += 1
                write_log(f'[ERROR] Could not archive {mov_path}; skipped both files in this pair: {error}')
        files = [path for path in files if path not in excluded]
    duplicates_archived = 0
    if remove_duplicates:
        write_log('Checking for exact duplicate photos (videos are excluded)...')
        duplicates = find_duplicate_photos(files, write_log, preferred=preferred_stills)
        archived = set()
        for duplicate, retained in duplicates:
            try:
                archived_path = archive_original(duplicate, 'duplicates')
                archived.add(duplicate)
                duplicates_archived += 1
                write_log(f'Duplicate photo preserved: {duplicate} --> {archived_path}; kept: {retained}')
            except OSError as error:
                write_log(f'[ERROR] Could not archive duplicate {duplicate}; keeping it in the rename workflow: {error}')
        files = [path for path in files if path not in archived]
    total_files = len(files)
    write_log(f"Found {total_files} files in folder:  {folder_path} (excluding .txt files)")

    write_log("Step 3:  Extracting dates from files...")
    update_progress_bar(3)
    padding_size = len(str(total_files))
    fallback_counter = 0
    file_dates = []

    for file in files:
        date_info = get_date_taken(file)
        date_taken, is_fallback = date_info if isinstance(date_info, tuple) else (None, True)

        fallback_creation_time = datetime.datetime.fromtimestamp(os.path.getctime(file))
        fallback_modification_time = datetime.datetime.fromtimestamp(os.path.getmtime(file))

        if is_fallback:
            fallback_counter += 1

        file_dates.append((file, date_taken, is_fallback, fallback_creation_time, fallback_modification_time))

        if is_fallback:
            write_log(f"No Date Taken Found. Fallback Date Modified for {file}:  {date_taken} ({date_taken.strftime('%Y_%m_%d_%H')})" if date_taken else f"No Date Taken Found. Fallback failed for {file}. Defaulting to unknown date.")
            write_log(f"  Date Taken: N/A")
        else:
            write_log(f"Date Taken for {file}:  {date_taken} ({date_taken.strftime('%Y_%m_%d_%H')})")
            write_log(f"  Date Taken:  {date_taken}")

        write_log(f"  Creation:  {fallback_creation_time}")
        write_log(f"  Last Modified:  {fallback_modification_time}")

    write_log("Step 4:  Sorting files by date...")
    update_progress_bar(4)
    file_dates.sort(key=lambda x: x[1] or fallback_modification_time)  # Sort by date_taken or fallback
    write_log("Files sorted by date.")

    write_log("Step 5:  Renaming files...")
    update_progress_bar(5)
    success_count = 0
    converted_count = 0
    for idx, (file_path, date, is_fallback, _, _) in enumerate(file_dates, start=1):
        if date is None:
            continue
        date_taken_year = str(date.year)
        date_taken_month = str(date.month).zfill(2)
        date_taken_day = str(date.day).zfill(2)
        date_taken_hour = str(date.hour).zfill(2)
        extra_time = date.strftime('_%M_%S') if include_minutes_seconds else ''
        date_taken_id = str(idx).zfill(padding_size)
        prefix = "ZZZ_" if is_fallback else ""
        if tag is not None:
            prefix = f"{tag}_{prefix}"
        extension = os.path.splitext(file_path)[1]
        should_convert = convert_heic and extension.lower() == '.heic'
        if should_convert:
            extension = '.jpg'
        new_name = f"{prefix}{date_taken_year}_{date_taken_month}_{date_taken_day}_{date_taken_hour}{extra_time}_{date_taken_id}{extension}"
        new_path = os.path.normpath(os.path.join(folder_path, new_name))
        try:
            if should_convert:
                archived_path = convert_heic_to_jpeg(file_path, new_path)
                converted_count += 1
                write_log(f"Converted to JPEG:  {file_path}  -->  {new_name}")
                write_log(f"Original HEIC preserved:  {archived_path}")
            elif os.path.normcase(file_path) != os.path.normcase(new_path):
                if os.path.exists(new_path):
                    raise FileExistsError(f"Destination already exists: {new_path}")
                os.rename(file_path, new_path)
                write_log(f"Renamed:  {file_path}  -->  {new_name}")
            else:
                write_log(f"Already named correctly:  {file_path}")
            success_count += 1
        except Exception as e:
            write_log(f"[ERROR] Could not process {file_path}: {e}")

    write_log("Renaming complete.")
    write_log("Step 6:  Output Statistics...")
    update_progress_bar(6)
    write_log(f"Total files processed:  {total_files}")
    write_log(f"Successful: {success_count}; Failed: {total_files - success_count}; Converted to JPEG: {converted_count}")
    write_log(f'Live Photo MOVs archived: {archived_mov_count}; Pairs skipped due to archive errors: {skipped_pair_count}')
    write_log(f'Duplicate photos moved to duplicates: {duplicates_archived}')
    write_log(f"...Of which, the number of files using a fallback timestamp:  {fallback_counter}")
    write_log("File Renaming Complete.")
    update_progress_bar(7)

def create_gui():

    global log_widget, progress_bar, progress_bar_labels
    selected_folder = None

    def refresh_count():
        if not selected_folder:
            return
        files = find_files(selected_folder)
        photos = videos = heic = 0
        for path in files:
            mime = mimetypes.guess_type(path)[0] or ''
            extension = os.path.splitext(path)[1].lower()
            if mime.startswith('image/') or extension in ('.heic', '.heif'):
                photos += 1
            elif mime.startswith('video/'):
                videos += 1
            if extension == '.heic':
                heic += 1
        other = len(files) - photos - videos
        pair_count = len(find_live_photo_pairs(files)) if live_photo_stills_var.get() else 0
        text = f"Found {photos} photos, {videos} videos, {other} other files — {len(files) - pair_count} files to rename."
        if live_photo_stills_var.get():
            text += f'\n{pair_count} paired Live Photo MOVs will be moved to original_live_photo_movs.'
        if convert_heic_var.get():
            text += f"\n{heic} HEIC photos will be converted to JPG."
        if duplicates_var.get():
            text += '\nCounts are before duplicate removal; exact photo comparison runs when you start.'
        count_label.config(text=text)
        count_label.pack(before=format_label, pady=5)
        rename_button.config(state='normal' if files else 'disabled')

    def update_format_preview():
        prefix = '<tag>_' if tag_enabled.get() else ''
        extra_time = '_<minute>_<second>' if minutes_seconds_var.get() else ''
        format_label.config(text=f'Renamed file format: {prefix}<year>_<month>_<day>_<hour>{extra_time}_<id>')

    def toggle_tag():
        tag_entry.config(state='normal' if tag_enabled.get() else 'disabled')
        update_format_preview()
        if tag_enabled.get():
            tag_entry.focus_set()

    def pick_folder():
        nonlocal selected_folder
        folder = filedialog.askdirectory()
        if folder:
            try:
                find_files(folder)
            except OSError as error:
                messagebox.showerror('Cannot read folder', str(error))
                return
            selected_folder = folder
            folder_label.config(text=f"Selected Folder: {folder}")
            pick_folder_button.config(text='Change Folder')
            refresh_count()

    def start_renaming():
        if not selected_folder:
            return
        try:
            tag = validate_tag(tag_text.get()) if tag_enabled.get() else None
        except ValueError as error:
            messagebox.showerror('Invalid tag', str(error))
            return
        for control in controls:
            control.config(state='disabled')
        try:
            log_widget.delete(1.0, END)
            rename_files_by_date(selected_folder, convert_heic_var.get(), tag,
                                 include_minutes_seconds=minutes_seconds_var.get(),
                                 keep_live_photo_stills=live_photo_stills_var.get(),
                                 remove_duplicates=duplicates_var.get())
        except Exception as error:
            messagebox.showerror('Renaming failed', str(error))
        finally:
            for control in controls:
                control.config(state='normal')
            toggle_tag()
            try:
                refresh_count()
            except OSError as error:
                count_label.config(text=f'Cannot read folder: {error}')
                rename_button.config(state='disabled')

    root = Tk()
    root.title("File Renaming Tool")
    convert_heic_var = BooleanVar(value=False)
    minutes_seconds_var = BooleanVar(value=False)
    live_photo_stills_var = BooleanVar(value=False)
    duplicates_var = BooleanVar(value=False)
    tag_enabled = BooleanVar(value=False)
    tag_text = StringVar()

    if hasattr(sys, '_MEIPASS'):
        icon_path = os.path.join(sys._MEIPASS, "file_renamer_icon.ico")
    else:
        icon_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "file_renamer_icon.ico")
    root.iconbitmap(icon_path)

    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    window_width = int(screen_width * 0.75)
    window_height = int(screen_height * 0.75)

    x_position = (screen_width - window_width) // 2
    y_position = (screen_height - window_height) // 2
    root.geometry(f"{window_width}x{window_height}+{x_position}+{y_position}")

    main_frame = Frame(root)
    main_frame.pack(fill=BOTH, expand=True)

    progress_bar = Frame(main_frame)
    progress_bar.pack(fill=BOTH, pady=5)
    progress_bar_labels = []
    for step in progress_steps:
        label = Label(progress_bar, text=step, width=15, padx=5, pady=5, bg="lightgray", fg="black", relief="solid", bd=1)
        label.pack(side=LEFT, fill=BOTH, expand=True)
        progress_bar_labels.append(label)

    folder_label = Label(main_frame, text="No Folder Selected", wraplength=400)
    folder_label.pack(pady=10)

    controls_area = Frame(main_frame)
    controls_area.pack(fill='x', padx=12, pady=5)
    controls_frame = Frame(controls_area)
    controls_frame.pack()
    button_frame = Frame(controls_frame)
    button_frame.grid(row=0, column=1, padx=10, sticky='n')
    left_options_frame = Frame(controls_frame)
    left_options_frame.grid(row=0, column=0, padx=10, sticky='n')
    options_frame = Frame(controls_frame)
    options_frame.grid(row=0, column=2, padx=10, sticky='n')

    pick_folder_button = Button(button_frame, text="Pick Folder", command=pick_folder)
    pick_folder_button.pack(pady=5)

    count_label = Label(main_frame, text='')

    convert_checkbox = Checkbutton(left_options_frame, text='Convert .heic to .jpg',
                                   variable=convert_heic_var, command=refresh_count)
    convert_checkbox.pack(anchor='w', pady=5)
    live_photo_checkbox = Checkbutton(left_options_frame,
                                     text='Keep only still image from iPhone Live Photos',
                                     variable=live_photo_stills_var, command=refresh_count,
                                     wraplength=280, justify='left')
    live_photo_checkbox.pack(anchor='w', pady=5)
    duplicates_checkbox = Checkbutton(left_options_frame, text='Remove Duplicates (photos only)',
                                      variable=duplicates_var, command=refresh_count)
    duplicates_checkbox.pack(anchor='w', pady=5)

    tag_frame = Frame(options_frame)
    tag_frame.pack(anchor='w', pady=5)
    tag_checkbox = Checkbutton(tag_frame, text='Add filename tag', variable=tag_enabled, command=toggle_tag)
    tag_checkbox.pack(side=LEFT)
    tag_entry = Entry(tag_frame, textvariable=tag_text, state='disabled', width=30)
    tag_entry.pack(side=LEFT, padx=5)
    minutes_seconds_checkbox = Checkbutton(options_frame, text='Include minutes and seconds',
                                           variable=minutes_seconds_var, command=update_format_preview)
    minutes_seconds_checkbox.pack(anchor='w', pady=5)
    format_label = Label(main_frame, text='Renamed file format: <year>_<month>_<day>_<hour>_<id>')
    format_label.pack(pady=5)

    rename_button = Button(button_frame, text="Start Renaming", state="disabled", command=start_renaming)
    rename_button.pack(pady=5)
    controls = (pick_folder_button, rename_button, convert_checkbox, tag_checkbox, tag_entry,
                minutes_seconds_checkbox, live_photo_checkbox, duplicates_checkbox)

    def arrange_controls(event):
        options_width = max(left_options_frame.winfo_reqwidth(), options_frame.winfo_reqwidth()) + 20
        required_width = button_frame.winfo_reqwidth() + 20 + 2 * options_width
        wide = event.width >= required_width
        # Balance the options with equal space on the left so the buttons stay centered.
        controls_frame.columnconfigure(0, minsize=options_width if wide else 0)
        controls_frame.columnconfigure(2, minsize=options_width if wide else 0)
        left_options_frame.grid_configure(row=0 if wide else 1, column=0 if wide else 1)
        options_frame.grid_configure(row=0 if wide else 2, column=2 if wide else 1)
        format_label.config(wraplength=max(1, event.width))
        count_label.config(wraplength=max(1, event.width))

    controls_area.bind('<Configure>', arrange_controls)

    log_frame = Frame(main_frame)
    log_frame.pack(fill=BOTH, expand=True, pady=10)

    log_widget = Text(log_frame, wrap="word")
    log_widget.pack(side=LEFT, fill=BOTH, expand=True)

    scrollbar = Scrollbar(log_frame, command=log_widget.yview)
    scrollbar.pack(side=RIGHT, fill=Y)
    log_widget.config(yscrollcommand=scrollbar.set)

    root.mainloop()

if __name__ == "__main__":
    create_gui()
