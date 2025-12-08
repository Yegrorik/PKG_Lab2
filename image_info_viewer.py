import os
import threading
import queue
from tkinter import Tk, ttk, filedialog, messagebox, StringVar
from PIL import Image, UnidentifiedImageError, ImageFile

# Fix for reading "broken" files (partially damaged)
ImageFile.LOAD_TRUNCATED_IMAGES = True


class ImageInfoApp:
    SUPPORTED_FORMATS = ('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tif', '.tiff', '.pcx')

    def __init__(self, root):
        self.root = root
        self.root.title("Image Info Viewer PRO — Laboratory work №2")
        self.root.geometry("1100x650")
        self.root.minsize(900, 500)

        self.queue = queue.Queue()
        self.processing_thread = None
        self.stop_flag = threading.Event()

        self._create_ui()
        self._apply_theme()

    # ---------------- UI ----------------

    def _create_ui(self):
        top_frame = ttk.Frame(self.root, padding=10)
        top_frame.pack(fill="x")

        ttk.Button(top_frame, text="Select folder", command=self.select_folder).pack(side="left", padx=5)
        ttk.Button(top_frame, text="Clear", command=self.clear_table).pack(side="left", padx=5)

        self.status_var = StringVar(value="Done.")
        ttk.Label(top_frame, textvariable=self.status_var).pack(side="right")

        # Таблица
        columns = ("File name", "Path", "Size (pix)", "Resolution (dpi)", "Colour depth", "Compression")
        self.tree = ttk.Treeview(self.root, columns=columns, show="headings", height=25)

        for col in columns:
            self.tree.heading(col, text=col, command=lambda c=col: self.sort_column(c, False))
            self.tree.column(col, anchor="center", width=180)

        # Прокрутка
        vsb = ttk.Scrollbar(self.root, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=10, pady=5)
        vsb.pack(side="right", fill="y")

    def _apply_theme(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
        style.configure("Treeview", font=("Segoe UI", 9), rowheight=25)
        style.map("Treeview", background=[("selected", "#d0e0ff")])

    # ---------------- Functions ----------------

    def select_folder(self):
        folder = filedialog.askdirectory(title="Select folder with images")
        if not folder:
            return
        self.clear_table()
        self.status_var.set("Folder scanning...")
        self.stop_flag.clear()

        self.processing_thread = threading.Thread(target=self._process_folder, args=(folder,), daemon=True)
        self.processing_thread.start()
        self.root.after(100, self._update_ui_from_queue)

    def clear_table(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        self.status_var.set("Done.")

    def _process_folder(self, folder):
        count = 0
        try:
            for root_dir, _, files in os.walk(folder):
                for file_name in files:
                    if file_name.lower().endswith(self.SUPPORTED_FORMATS):
                        count += 1
                        file_path = os.path.join(root_dir, file_name)
                        info = self._get_image_info(file_path)
                        if info:
                            self.queue.put(info)
                # Если пользователь закрыл окно
                if self.stop_flag.is_set():
                    break
            self.queue.put(("__DONE__", count))
        except Exception as e:
            self.queue.put(("__ERROR__", str(e)))

    def _get_image_info(self, file_path):
        try:
            with Image.open(file_path) as img:
                width, height = img.size
                dpi = img.info.get("dpi", ("—", "—"))
                dpi_str = f"{dpi[0]}x{dpi[1]}" if isinstance(dpi, tuple) else "—"
                mode = img.mode
                bits_per_pixel = self._mode_to_bpp(mode)
                compression = img.info.get("compression", "—")
                return (
                    os.path.basename(file_path),
                    os.path.abspath(file_path),
                    f"{width}x{height}",
                    dpi_str,
                    bits_per_pixel,
                    compression,
                )
        except (UnidentifiedImageError, OSError):
            return None

    def _update_ui_from_queue(self):
        try:
            while True:
                item = self.queue.get_nowait()
                if item[0] == "__DONE__":
                    self.status_var.set(f"Done. Processed files: {item[1]}")
                    return
                elif item[0] == "__ERROR__":
                    messagebox.showerror("Error", f"Processing error: {item[1]}")
                    return
                else:
                    self.tree.insert("", "end", values=item)
        except queue.Empty:
            pass
        self.root.after(100, self._update_ui_from_queue)

    def sort_column(self, col, reverse):
        l = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        try:
            l.sort(reverse=reverse)
        except Exception:
            l.sort(key=lambda x: str(x[0]), reverse=reverse)
        for index, (val, k) in enumerate(l):
            self.tree.move(k, "", index)
        self.tree.heading(col, command=lambda: self.sort_column(col, not reverse))

    @staticmethod
    def _mode_to_bpp(mode):
        mode_to_bits = {
            "1": 1,
            "L": 8,
            "P": 8,
            "RGB": 24,
            "RGBA": 32,
            "CMYK": 32,
            "I": 32,
            "F": 32,
        }
        return mode_to_bits.get(mode, "—")

    def on_close(self):
        self.stop_flag.set()
        self.root.destroy()


if __name__ == "__main__":
    root = Tk()
    app = ImageInfoApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
