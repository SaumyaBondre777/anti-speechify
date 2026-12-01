# Audiobook Reader

Offline text-to-speech for books. Extracts text from PDFs and reads it aloud
with a streaming engine (Kokoro or Piper), with pause, seek, and speed control.

## Setup

    pip install -r requirements.txt

## Usage

    python pdf_extractor.py mybook.pdf    # creates mybook.txt
    python reader_gui.py                  # open the GUI and load mybook.txt

Models download automatically into `models/` on first run.

## Tests

    python pdf_extractor.py
    python speech_synth.py
