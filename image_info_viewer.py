import os
import threading
import queue
from tkinter import Tk, ttk, filedialog, messagebox, StringVar, Toplevel, Text, Scrollbar
from PIL import Image, UnidentifiedImageError, ImageFile
import struct

# Fix for reading "broken" files (partially damaged)
ImageFile.LOAD_TRUNCATED_IMAGES = True


class ImageInfoApp:
    SUPPORTED_FORMATS = ('.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tif', '.tiff', '.pcx')

    def __init__(self, root):
        self.root = root
        self.root.title("Image Info Viewer PRO — Laboratory work №2")
        self.root.geometry("1300x700")  # Увеличили ширину для новой колонки
        self.root.minsize(1000, 550)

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
        ttk.Button(top_frame, text="Show JPEG Details", command=self.show_jpeg_details,
                   state="disabled").pack(side="left", padx=5)
        self.show_jpeg_btn = top_frame.winfo_children()[-1]  # Сохраняем ссылку на кнопку

        self.status_var = StringVar(value="Ready.")
        ttk.Label(top_frame, textvariable=self.status_var).pack(side="right")

        # Таблица с дополнительной колонкой
        columns = ("File name", "Path", "Size (pix)", "Resolution (dpi)",
                   "Colour depth", "Compression", "Quantization Matrix")
        self.tree = ttk.Treeview(self.root, columns=columns, show="headings", height=25)

        # Настраиваем ширину колонок
        column_widths = {
            "File name": 150,
            "Path": 250,
            "Size (pix)": 100,
            "Resolution (dpi)": 120,
            "Colour depth": 100,
            "Compression": 120,
            "Quantization Matrix": 180
        }

        for col in columns:
            self.tree.heading(col, text=col, command=lambda c=col: self.sort_column(c, False))
            self.tree.column(col, anchor="center", width=column_widths.get(col, 150))

        # Прокрутка
        vsb = ttk.Scrollbar(self.root, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(self.root, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.pack(side="top", fill="both", expand=True, padx=10, pady=5)
        vsb.pack(side="right", fill="y")
        hsb.pack(side="bottom", fill="x")

        # Привязываем двойной клик к показу деталей
        self.tree.bind("<Double-1>", self.on_tree_double_click)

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
        self.show_jpeg_btn.config(state="disabled")  # Отключаем кнопку во время сканирования

        self.processing_thread = threading.Thread(target=self._process_folder, args=(folder,), daemon=True)
        self.processing_thread.start()
        self.root.after(100, self._update_ui_from_queue)

    def clear_table(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        self.status_var.set("Ready.")
        self.show_jpeg_btn.config(state="disabled")

    def _process_folder(self, folder):
        count = 0
        try:
            for root_dir, _, files in os.walk(folder):
                for file_name in files:
                    if self.stop_flag.is_set():
                        break

                    if file_name.lower().endswith(self.SUPPORTED_FORMATS):
                        count += 1
                        file_path = os.path.join(root_dir, file_name)
                        info = self._get_image_info(file_path)
                        if info:
                            self.queue.put(info)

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

                # Получаем матрицу квантования для JPEG
                quantization_info = "—"
                if file_path.lower().endswith(('.jpg', '.jpeg')):
                    quantization_tables = self._extract_jpeg_quantization(file_path)
                    if quantization_tables:
                        # Форматируем информацию о матрице
                        q_info = []
                        for table in quantization_tables:
                            if table['precision'] == 8:
                                q_info.append(f"Table {table['id']} (8-bit)")
                            else:
                                q_info.append(f"Table {table['id']} (16-bit)")
                        quantization_info = ", ".join(q_info)

                return (
                    os.path.basename(file_path),
                    os.path.abspath(file_path),
                    f"{width}x{height}",
                    dpi_str,
                    bits_per_pixel,
                    compression,
                    quantization_info,
                )
        except (UnidentifiedImageError, OSError, Exception) as e:
            print(f"Error processing {file_path}: {e}")
            return None

    def _extract_jpeg_quantization(self, file_path):
        """Извлечение матриц квантования из JPEG файла"""
        try:
            with open(file_path, 'rb') as f:
                data = f.read()

            # Ищем маркеры DQT (Define Quantization Table)
            dqt_markers = []
            i = 0
            while i < len(data) - 1:
                if data[i] == 0xFF and data[i + 1] == 0xDB:  # DQT маркер
                    length = struct.unpack('>H', data[i + 2:i + 4])[0]
                    if i + length + 2 <= len(data):
                        dqt_data = data[i:i + length + 2]
                        dqt_markers.append(dqt_data)
                    i += length + 2
                else:
                    i += 1

            tables = []
            for marker in dqt_markers:
                if len(marker) < 5:
                    continue

                # Парсинг таблицы
                precision_and_id = marker[4]  # Байт: precision (4 бита) + id (4 бита)
                table_id = precision_and_id & 0x0F
                precision = (precision_and_id >> 4)  # 0 = 8 бит, 1 = 16 бит

                # Извлекаем значения
                values = []
                if precision == 0:  # 8 бит
                    if len(marker) >= 5 + 64:
                        table_data = marker[5:5 + 64]
                        values = list(table_data)
                else:  # 16 бит
                    if len(marker) >= 5 + 128:
                        table_data = marker[5:5 + 128]
                        for j in range(0, 128, 2):
                            if j + 2 <= len(table_data):
                                val = struct.unpack('>H', table_data[j:j + 2])[0]
                                values.append(val)

                if values and len(values) == 64:
                    # Преобразуем в матрицу 8×8 (зигзаг порядок)
                    zigzag = [
                        0, 1, 5, 6, 14, 15, 27, 28,
                        2, 4, 7, 13, 16, 26, 29, 42,
                        3, 8, 12, 17, 25, 30, 41, 43,
                        9, 11, 18, 24, 31, 40, 44, 53,
                        10, 19, 23, 32, 39, 45, 52, 54,
                        20, 22, 33, 38, 46, 51, 55, 60,
                        21, 34, 37, 47, 50, 56, 59, 61,
                        35, 36, 48, 49, 57, 58, 62, 63
                    ]

                    matrix = [[0] * 8 for _ in range(8)]
                    for idx, val in enumerate(values):
                        if idx < len(zigzag):
                            i = zigzag[idx] // 8
                            j = zigzag[idx] % 8
                            matrix[i][j] = val

                    tables.append({
                        'id': table_id,
                        'precision': 8 if precision == 0 else 16,
                        'matrix': matrix
                    })

            return tables

        except Exception as e:
            print(f"Error extracting quantization from {file_path}: {e}")
            return []

    def _update_ui_from_queue(self):
        try:
            while True:
                item = self.queue.get_nowait()
                if item[0] == "__DONE__":
                    self.status_var.set(f"Done. Processed files: {item[1]}")
                    # Проверяем, есть ли JPEG файлы в таблице
                    self._check_for_jpeg_files()
                    return
                elif item[0] == "__ERROR__":
                    messagebox.showerror("Error", f"Processing error: {item[1]}")
                    return
                else:
                    self.tree.insert("", "end", values=item)
        except queue.Empty:
            pass
        self.root.after(100, self._update_ui_from_queue)

    def _check_for_jpeg_files(self):
        """Проверяем, есть ли JPEG файлы в таблице"""
        for item in self.tree.get_children():
            values = self.tree.item(item, 'values')
            if values and values[0].lower().endswith(('.jpg', '.jpeg')):
                self.show_jpeg_btn.config(state="normal")
                return
        self.show_jpeg_btn.config(state="disabled")

    def show_jpeg_details(self):
        """Показать детали матрицы квантования для выбранного JPEG файла"""
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("Info", "Please select a JPEG file first.")
            return

        item = selection[0]
        values = self.tree.item(item, 'values')
        file_path = values[1]  # Path is the second column

        if not file_path.lower().endswith(('.jpg', '.jpeg')):
            messagebox.showinfo("Info", "Selected file is not a JPEG image.")
            return

        # Извлекаем матрицы квантования
        quantization_tables = self._extract_jpeg_quantization(file_path)

        if not quantization_tables:
            messagebox.showinfo("Info", "No quantization tables found in this JPEG file.")
            return

        # Создаем окно с деталями
        details_window = Toplevel(self.root)
        details_window.title(f"JPEG Details: {os.path.basename(file_path)}")
        details_window.geometry("800x600")

        # Создаем Notebook для вкладок
        notebook = ttk.Notebook(details_window)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        # Общая информация
        general_frame = ttk.Frame(notebook)
        notebook.add(general_frame, text="General Info")

        with Image.open(file_path) as img:
            info_text = f"""
File: {os.path.basename(file_path)}
Path: {file_path}
Size: {img.size[0]} x {img.size[1]} pixels
Mode: {img.mode}
Compression: {img.info.get('compression', 'Unknown')}

Number of quantization tables: {len(quantization_tables)}
            """

            text_widget = Text(general_frame, wrap="word", font=("Consolas", 10))
            text_widget.insert("1.0", info_text)
            text_widget.config(state="disabled")

            scrollbar = Scrollbar(general_frame, command=text_widget.yview)
            text_widget.config(yscrollcommand=scrollbar.set)

            scrollbar.pack(side="right", fill="y")
            text_widget.pack(side="left", fill="both", expand=True)

        # Вкладки для каждой матрицы квантования
        for table in quantization_tables:
            table_frame = ttk.Frame(notebook)
            notebook.add(table_frame, text=f"Quantization Table {table['id']}")

            # Создаем текстовое поле для отображения матрицы
            text_widget = Text(table_frame, wrap="none", font=("Consolas", 10))

            # Форматируем матрицу
            matrix_text = f"Table ID: {table['id']}\n"
            matrix_text += f"Precision: {table['precision']}-bit\n\n"
            matrix_text += "Quantization Matrix (8×8):\n\n"

            matrix = table['matrix']
            for i in range(8):
                row_text = "  ".join(f"{val:4d}" for val in matrix[i])
                matrix_text += f"  {row_text}\n"

            # Добавляем объяснение
            matrix_text += "\n" + "=" * 50 + "\n"
            matrix_text += """
Explanation:
• Upper-left values (low frequencies): Preserved more accurately
• Lower-right values (high frequencies): More aggressively compressed
• Standard JPEG tables are optimized for human visual perception
• Smaller values = less compression for that frequency component
            """

            text_widget.insert("1.0", matrix_text)
            text_widget.config(state="disabled")

            scrollbar = Scrollbar(table_frame, command=text_widget.yview)
            text_widget.config(yscrollcommand=scrollbar.set)

            scrollbar.pack(side="right", fill="y")
            text_widget.pack(side="left", fill="both", expand=True)

        # Кнопка закрытия
        ttk.Button(details_window, text="Close", command=details_window.destroy).pack(pady=10)

    def on_tree_double_click(self, event):
        """Обработка двойного клика по строке в таблице"""
        selection = self.tree.selection()
        if selection:
            self.show_jpeg_details()

    def sort_column(self, col, reverse):
        l = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        try:
            # Пробуем сортировать как числа
            l.sort(key=lambda x: float(x[0]) if x[0].replace('.', '', 1).isdigit() else x[0],
                   reverse=reverse)
        except Exception:
            # Сортируем как строки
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
            "YCbCr": 24,
            "I": 32,
            "F": 32,
            "I;16": 16,
            "I;16L": 16,
            "I;16B": 16,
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