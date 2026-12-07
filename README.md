# Patra

A personal Windows PDF app with a modern light and dark interface: read, create, edit, organize, convert, OCR, comment, compare, fill forms,
sign, protect, compress and archive PDFs. It runs entirely offline on your PC.

## Install

1. Open the repo on GitHub, go to **Actions → Build Windows app**, and open the latest green run.
2. Download the **Patra-Windows-…** artifact and unzip it.
3. Run **Patra-Setup-….exe**. It installs for your user only and needs no admin rights. You can also use the
   portable zip: unzip it anywhere and run `Patra.exe`.

To make a permanent download link, push a tag such as `v1.0.0`. The build then attaches the installer to a
GitHub Release.

> Windows SmartScreen may warn the first time, because the app isn't code-signed. Choose
> **More info → Run anyway**.

## Features

| Area | What you can do |
| --- | --- |
| Read | Continuous scrolling, zoom (Ctrl + wheel), page thumbnails, bookmarks, find (Ctrl+F), print, password-protected files |
| Create | Combine PDFs, images, Word/Excel/PowerPoint*, text and HTML into one PDF; images to PDF; web page to PDF; typed text to PDF; drag files onto the window |
| Edit | Edit existing text (keeps size and color, re-wraps in the box), find and replace, add text and images, links, headers and footers, page numbers, text or image watermarks, Bates numbering, bookmarks, document properties |
| Organize | Drag thumbnails to reorder; rotate, delete, extract, insert blank pages or pages from another file, crop, resize to paper size, split (every N pages, by ranges, at bookmarks), merge |
| Convert | To Word, Excel (tables become sheets), PowerPoint, PNG/JPG/TIFF, text, HTML |
| OCR | Makes scanned pages searchable and selectable. English, Telugu and Hindi are included, and two languages can be combined |
| Comment | Highlight, underline, strikeout, sticky notes, text boxes, shapes, arrows, freehand drawing, 14 stamps, highlight all matches, comments panel (edit or delete), export comments to Word, flatten |
| Compare | Word-by-word comparison report: summary table, removed text in red, added text in green |
| Forms | Fill fields on the page or in the Form panel; add text, checkbox and dropdown fields; auto-detect fields on flat forms; flatten |
| Sign | Draw, type or upload a signature; create your own digital ID (.pfx); certificate-based digital signatures, visible or invisible; verify signatures |
| Protect | AES-256 passwords with print, copy and edit permissions; remove a password; redact by area, by words, or by patterns (emails, phone numbers, SSN, Aadhaar, PAN…); remove hidden information |
| Compress | Three levels; downsamples images and subsets fonts |
| Standards | PDF/A-1b, 2b and 3b for archiving**; accessibility check with one-click fixes (title, language, field labels) |
| Measure | Measure distances on the page |

\* Office files need Microsoft Office or LibreOffice installed.
\*\* PDF/A needs the free [Ghostscript](https://ghostscript.com/releases/gsdnld.html) installed.

## Add more OCR languages

Download a `*.traineddata` file from [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) and put it in
the `tessdata` folder inside Patra's install folder (`%LOCALAPPDATA%\Programs\Patra\_internal\tessdata`).

## Run from source

```
pip install -r requirements.txt
python run_patra.py
python -m pytest -q          # automated tests for every feature
python run_patra.py --selftest
```

## Limits

- Editing existing text re-wraps it inside the box you draw. It doesn't reflow whole paragraphs across columns or pages.
- Fonts in edited text are matched to the closest standard font (Helvetica, Times or Courier family).
- Conversion to PowerPoint puts each page on a slide as a picture, with the page text in the slide notes.
- A self-made digital ID shows as "identity not verified" to other people. For automatically trusted signatures,
  buy an ID from an Adobe Approved Trust List provider and use that .pfx file in Patra.
- Sending signature requests to other people needs an online service, so Patra doesn't include it.

## License note

Patra uses PyMuPDF (AGPL-3.0). That's fine for personal use. If you ever distribute Patra to others, the
AGPL requires sharing its source code too, or buying a commercial PyMuPDF license.
