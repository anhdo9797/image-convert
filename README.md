# Image Convert

Image Convert resizes batches of images and can convert their output format.

## Build the macOS app

Run these commands on a Mac with Python and Tkinter installed. To check Tkinter,
run `python3 -m tkinter` and close the test window.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt pyinstaller
.venv/bin/python -m PyInstaller --noconfirm --windowed --name 'Image Convert' \
  --osx-bundle-identifier com.imageconvert.app resize_and_rename.py
ditto -c -k --keepParent 'dist/Image Convert.app' 'dist/image-convert-macos.zip'
```

Open `dist/Image Convert.app` in Finder. To share the app, send
`dist/image-convert-macos.zip`. The build targets the architecture of the Python
interpreter used to create it. GitHub Actions uploads the ZIP as the macOS artifact.
