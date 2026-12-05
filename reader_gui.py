"""
reader_gui.py - Simple desktop reader built on speech_synth.py

Run:
    python reader_gui.py
"""
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from speech_synth import StreamingReader, SpeechError, MIN_RATE, MAX_RATE


class ReaderApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Audiobook Reader")
        self.geometry("780x580")
        self.reader = None
        self.last_chunk = -1
        self.error_shown = False
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(150, self._tick)

    # ----- layout -----

    def _build(self):
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Button(top, text="Open text file", command=self.open_file).pack(side="left")
        self.file_label = ttk.Label(top, text="No file loaded")
        self.file_label.pack(side="left", padx=10)

        ctrl = ttk.Frame(self, padding=(10, 0))
        ctrl.pack(fill="x")
        self.btn_prev = ttk.Button(ctrl, text="Prev", width=8,
                                   command=lambda: self._do(lambda r: r.prev_chunk()))
        self.btn_play = ttk.Button(ctrl, text="Play", width=10, command=self.toggle_play)
        self.btn_stop = ttk.Button(ctrl, text="Stop", width=8,
                                   command=lambda: self._do(lambda r: r.stop()))
        self.btn_next = ttk.Button(ctrl, text="Next", width=8,
                                   command=lambda: self._do(lambda r: r.next_chunk()))
        for btn in (self.btn_prev, self.btn_play, self.btn_stop, self.btn_next):
            btn.pack(side="left", padx=3)

        speed_row = ttk.Frame(self, padding=10)
        speed_row.pack(fill="x")
        ttk.Label(speed_row, text="Speed").pack(side="left")
        self.speed_var = tk.DoubleVar(value=1.0)
        self.speed = ttk.Scale(speed_row, from_=MIN_RATE, to=MAX_RATE,
                               variable=self.speed_var, command=self._speed_moved)
        self.speed.pack(side="left", fill="x", expand=True, padx=10)
        # Apply the new speed only when the slider is released, to avoid rebuilding audio on every move
        self.speed.bind("<ButtonRelease-1>", self._speed_released)
        self.speed_label = ttk.Label(speed_row, text="1.00x", width=6)
        self.speed_label.pack(side="left")

        vol_row = ttk.Frame(self, padding=10)
        vol_row.pack(fill="x")
        ttk.Label(vol_row, text="Volume").pack(side="left")
        self.volume_var = tk.DoubleVar(value=1.0)
        self.volume = ttk.Scale(vol_row, from_=0.0, to=2.0,
                                variable=self.volume_var, command=self._volume_moved)
        self.volume.pack(side="left", fill="x", expand=True, padx=10)
        self.volume_label = ttk.Label(vol_row, text="1.00x", width=6)
        self.volume_label.pack(side="left")

        body = ttk.Frame(self, padding=(10, 0))
        body.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(body, orient="vertical")
        self.listbox = tk.Listbox(body, font=("Segoe UI", 10), activestyle="none",
                                  yscrollcommand=scroll.set)
        scroll.config(command=self.listbox.yview)
        self.listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.listbox.bind("<Double-Button-1>", self._on_double_click)

        bottom = ttk.Frame(self, padding=10)
        bottom.pack(fill="x", side="bottom")
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.pack(fill="x")
        self.status = ttk.Label(self, relief="sunken", anchor="w", padding=5)
        self.status.pack(fill="x", side="bottom")

    # ----- actions -----

    def _do(self, action):
        if not self.reader:
            return
        try:
            action(self.reader)
        except SpeechError as e:
            messagebox.showerror("Error", str(e))

    def toggle_play(self):
        if not self.reader:
            return
        st = self.reader.status()
        if st["playing"] and not st["paused"]:
            self.reader.pause()
        else:
            self.reader.play()

    def _speed_moved(self, _value=None):
        self.speed_label.config(text=f"{self.speed_var.get():.2f}x")

    def _speed_released(self, _event=None):
        rate = round(self.speed_var.get(), 2)
        self._do(lambda r: r.set_rate(rate))

    def _volume_moved(self, _value=None):
        self.volume_label.config(text=f"{self.volume_var.get():.2f}x")

    def _volume_released(self, _event=None):
        volume = round(self.volume_var.get(), 2)
        self._do(lambda r: r.set_volume(volume))

    def _on_double_click(self, _event=None):
        sel = self.listbox.curselection()
        if sel and self.reader:
            index = sel[0]
            self._do(lambda r: (r.seek(index), r.play()))

    def open_file(self):
        path = filedialog.askopenfilename(
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except OSError as e:
            messagebox.showerror("Error", f"Cannot read file: {e}")
            return

        if self.reader:
            self.reader.close()
            self.reader = None
        self.config(cursor="watch")
        self.status.config(text="Loading voice model...")
        self.update_idletasks()
        try:
            self.reader = StreamingReader(text, speed=round(self.speed_var.get(), 2),
                              volume=round(self.volume_var.get(), 2))
        except SpeechError as e:
            messagebox.showerror("Error", str(e))
            return
        finally:
            self.config(cursor="")

        self.file_label.config(text=os.path.basename(path))
        self.listbox.delete(0, "end")
        for i, chunk in enumerate(self.reader.chunks, 1):
            self.listbox.insert("end", f"{i:4d}  {chunk[:110]}")
        self.progress.config(maximum=len(self.reader.chunks), value=0)
        self.last_chunk = -1
        self.error_shown = False

    # ----- refresh loop -----

    def _tick(self):
        if self.reader:
            st = self.reader.status()
            if st["chunk"] != self.last_chunk:
                self.last_chunk = st["chunk"]
                self.listbox.selection_clear(0, "end")
                self.listbox.selection_set(st["chunk"])
                self.listbox.see(st["chunk"])
                self.progress.config(value=st["chunk"] + 1)

            playing = st["playing"] and not st["paused"]
            self.btn_play.config(text="Pause" if playing else "Play")
            if st["error"]:
                self.status.config(text=f"Error: {st['error']}")
                if not self.error_shown:
                    self.error_shown = True
                    messagebox.showerror("Playback error", st["error"])
            else:
                state = "Playing" if playing else ("Paused" if st["paused"] else "Stopped")
                preview = st["text"][:90].replace("\n", " ")
                self.status.config(
                    text=f"{state}   |   chunk {st['chunk'] + 1} of {st['total']}   |   {preview}")
        self.after(150, self._tick)

    def _on_close(self):
        if self.reader:
            self.reader.close()
        self.destroy()


if __name__ == "__main__":
    ReaderApp().mainloop()
