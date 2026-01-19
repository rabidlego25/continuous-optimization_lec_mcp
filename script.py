#!/usr/bin/env python3
from pathlib import Path
import subprocess
import time

PDF_PATH = Path(__file__).resolve().parent / "con-lec.pdf"


def open_preview_at_page(pdf_path: Path, page: int) -> None:
    # 1) Open in Preview
    subprocess.run(["open", "-a", "Preview", str(pdf_path)], check=False)

    # Give Preview a moment to launch / focus
    time.sleep(0.8)

    # 2) Use AppleScript to jump to the page via Cmd+Opt+G (Go to Page…)
    # Then type the page number and press Return.
    applescript = f'''
    tell application "Preview"
        activate
    end tell
    delay 0.2
    tell application "System Events"
        tell process "Preview"
            set frontmost to true
            keystroke "g" using {{command down, option down}}
            delay 0.2
            keystroke "{page}"
            delay 0.1
            key code 36 -- Return
        end tell
    end tell
    '''
    subprocess.run(["osascript", "-e", applescript], check=False)


def main():
    if not PDF_PATH.exists():
        print(f"Error: PDF not found: {PDF_PATH}")
        return

    try:
        page = int(input("Enter page number: ").strip())
        if page <= 0:
            raise ValueError
    except ValueError:
        print("Please enter a positive integer page number.")
        return

    open_preview_at_page(PDF_PATH, page)


if __name__ == "__main__":
    main()

