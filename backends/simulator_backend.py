"""Interactive eBadge simulator with terminal controls and a pixel display."""

import atexit
import base64
import signal
import struct
import threading
import time
import zlib

from backends.hardware import vga1_8x16
from backends.test_backend import TestBackend
from byui_ebadge import UnsupportedFeatureError


_DISPLAY_WIDTH = 320
_DISPLAY_HEIGHT = 240
_DISPLAY_SCALE = 2


def _png_image_data(pixels):
    """Encode an RGB framebuffer as base64 PNG data for Tkinter."""
    row_size = _DISPLAY_WIDTH * 3
    raw_pixels = bytearray()
    for row in range(_DISPLAY_HEIGHT):
        row_start = row * row_size
        raw_pixels.append(0)
        raw_pixels.extend(pixels[row_start:row_start + row_size])

    def chunk(name, data):
        contents = name + data
        checksum = zlib.crc32(contents) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + contents + struct.pack(">I", checksum)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(
            b"IHDR",
            struct.pack(">2I5B", _DISPLAY_WIDTH, _DISPLAY_HEIGHT, 8, 2, 0, 0, 0),
        )
        + chunk(b"IDAT", zlib.compress(raw_pixels))
        + chunk(b"IEND", b"")
    )
    return base64.b64encode(png).decode("ascii")


class SimulatorBackend(TestBackend):
    """Interactive model for eBadge controls, display, and outputs."""

    def __init__(self):
        super().__init__()
        self._display_lock = threading.Lock()
        self._display_frame = bytearray(_DISPLAY_WIDTH * _DISPLAY_HEIGHT * 3)
        self._display_root = None
        self._display_thread = None
        self._display_started = threading.Event()
        self._display_stopped = threading.Event()
        self._display_close_requested = threading.Event()
        self._display_error = None
        self._display_canvas = None
        self._display_image_item = None
        self._display_photo = None
        self._last_display_frame = None
        self._app = None
        self._app_thread = None
        self._app_started = threading.Event()
        self._app_stopped = threading.Event()
        self._app_error = None
        self._atexit_registered = False
        self._tone_deadline = None

    def initialize(self):
        super().initialize()
        try:
            from textual.app import App, ComposeResult
            from textual.containers import Horizontal, Vertical
            from textual.widgets import Button, Static
        except ImportError as error:
            raise RuntimeError(
                "The simulator needs Textual. Install it with "
                "'python -m pip install textual' or run mode='test'."
            ) from error

        self._start_display_window()
        backend = self

        class BadgeApp(App):
            """Small interactive view of the eBadge board."""

            CSS = """
            Screen { align: center middle; }
            #board { width: 86; height: 35; padding: 0 2; background: #07539b; border: round #56a3e8; }
            #controls { height: 22; align: center middle; }
            #left-controls { width: 29; height: 22; align: center middle; }
            #directions { height: 12; align: center middle; }
            .direction-row { height: 3; align: center middle; }
            #actions { width: 18; height: 6; }
            #action-a-row { height: 3; align: center middle; }
            #action-b-row { height: 3; align: left middle; }
            #brand { width: 8; height: 6; margin: 0 1; content-align: center middle; text-align: center; color: white; text-style: bold; }
            #screen { width: 22; height: 8; margin: 3 1 0 1; border: heavy #d1d5db; background: #111827; color: white; content-align: center middle; text-align: center; }
            #joystick { width: 27; height: 11; align: center middle; }
            #action-area { width: 15; height: 22; align: right bottom; }
            .joystick-row { height: 3; align: center middle; }
            #stick-label { height: 1; content-align: center middle; color: #dbeafe; }
            .pad-button { min-width: 6; height: 3; margin: 0 1; }
            .stick-button { min-width: 5; height: 3; margin: 0 0; }
            #stick-center { min-width: 9; }
            #outputs { height: 6; content-align: center middle; color: white; }
            #help { height: 2; content-align: center middle; color: #dbeafe; }
            """

            TITLE = "BYU-I eBadge Simulator"
            BINDINGS = [("q", "quit", "Quit")]

            def action_quit(self) -> None:
                backend._display_close_requested.set()
                self.exit()

            def compose(self) -> ComposeResult:
                with Vertical(id="board"):
                    with Horizontal(id="controls"):
                        with Vertical(id="left-controls"):
                            with Vertical(id="joystick"):
                                yield Static("Joystick", id="stick-label")
                                with Horizontal(classes="joystick-row"):
                                    yield Button("NW", id="stick-nw", classes="stick-button")
                                    yield Button("N", id="stick-n", classes="stick-button")
                                    yield Button("NE", id="stick-ne", classes="stick-button")
                                with Horizontal(classes="joystick-row"):
                                    yield Button("W", id="stick-w", classes="stick-button")
                                    yield Button("Center", id="stick-center", classes="stick-button")
                                    yield Button("E", id="stick-e", classes="stick-button")
                                with Horizontal(classes="joystick-row"):
                                    yield Button("SW", id="stick-sw", classes="stick-button")
                                    yield Button("S", id="stick-s", classes="stick-button")
                                    yield Button("SE", id="stick-se", classes="stick-button")
                            with Vertical(id="directions"):
                                with Horizontal(classes="direction-row"):
                                    yield Button("Up", id="button-up", classes="pad-button")
                                with Horizontal(classes="direction-row"):
                                    yield Button("Left", id="button-left", classes="pad-button")
                                    yield Button("Right", id="button-right", classes="pad-button")
                                with Horizontal(classes="direction-row"):
                                    yield Button("Down", id="button-down", classes="pad-button")
                        yield Static("BYU\n────\nIDAHO", id="brand")
                        yield Static("320 x 240\nDisplay window", id="screen")
                        with Vertical(id="action-area"):
                            with Vertical(id="actions"):
                                with Horizontal(id="action-a-row"):
                                    yield Button("A", id="button-a", classes="pad-button success")
                                with Horizontal(id="action-b-row"):
                                    yield Button("B", id="button-b", classes="pad-button warning")
                    yield Static(backend._output_text(), id="outputs")
                    yield Static(
                        "Click controls · center the stick to reset · q closes the board",
                        id="help",
                    )

            def on_button_pressed(self, event: Button.Pressed) -> None:
                stick_values = {
                    "stick-nw": (-1.0, 1.0),
                    "stick-n": (0.0, 1.0),
                    "stick-ne": (1.0, 1.0),
                    "stick-w": (-1.0, 0.0),
                    "stick-center": (0.0, 0.0),
                    "stick-e": (1.0, 0.0),
                    "stick-sw": (-1.0, -1.0),
                    "stick-s": (0.0, -1.0),
                    "stick-se": (1.0, -1.0),
                }
                stick = stick_values.get(event.button.id)
                if stick is not None:
                    backend.set_joystick(*stick)
                    return

                button = {
                    "button-a": "A",
                    "button-b": "B",
                    "button-up": "up",
                    "button-down": "down",
                    "button-left": "left",
                    "button-right": "right",
                }.get(event.button.id)
                if button is None:
                    return
                backend.press_button(button)
                self.set_timer(0.18, lambda: backend.release_button(button))

            def on_mount(self) -> None:
                backend._app_started.set()
                self.set_interval(0.1, self.refresh_board)

            def refresh_board(self) -> None:
                self.query_one("#outputs", Static).update(backend._output_text())

        self._app = BadgeApp()
        self._app_thread = threading.Thread(
            target=self._run_app,
            name="byui_ebadge-terminal-simulator",
            daemon=True,
        )
        atexit.register(self.shutdown)
        self._atexit_registered = True
        self._app_thread.start()
        if not self._app_started.wait(timeout=5.0):
            app_error = self._app_error
            self.shutdown()
            if app_error is not None:
                raise RuntimeError("The terminal simulator could not start.") from app_error
            raise RuntimeError("The terminal simulator did not finish starting.")

    def _start_display_window(self):
        self._display_started.clear()
        self._display_stopped.clear()
        self._display_close_requested.clear()
        self._display_error = None
        self._last_display_frame = None
        self._display_thread = threading.Thread(
            target=self._run_display_window,
            name="byui_ebadge-display-window",
            daemon=True,
        )
        self._display_thread.start()
        if not self._display_started.wait(timeout=5.0):
            self._display_close_requested.set()
            raise RuntimeError("The eBadge display window did not finish starting.")
        if self._display_error is not None:
            raise RuntimeError(
                "The eBadge display window could not start. Ensure Tkinter is "
                "available in this Python installation."
            ) from self._display_error

    def _run_display_window(self):
        try:
            import tkinter as tk

            root = tk.Tk()
            root.title("BYU-I eBadge Display - 320 x 240")
            root.resizable(False, False)
            canvas = tk.Canvas(
                root,
                width=_DISPLAY_WIDTH * _DISPLAY_SCALE,
                height=_DISPLAY_HEIGHT * _DISPLAY_SCALE,
                background="black",
                borderwidth=0,
                highlightthickness=0,
            )
            canvas.pack()
            self._display_root = root
            self._display_canvas = canvas
            self._display_image_item = canvas.create_image(0, 0, anchor="nw")
            root.protocol("WM_DELETE_WINDOW", self._close_display_window)
            self._display_started.set()
            self._refresh_display_window()
            root.mainloop()
        except BaseException as error:
            self._display_error = error
            self._display_started.set()
        finally:
            self._display_root = None
            self._display_canvas = None
            self._display_image_item = None
            self._display_photo = None
            self._display_stopped.set()

    def _close_display_window(self):
        self._display_close_requested.set()
        root = self._display_root
        if root is not None:
            root.destroy()

    def _refresh_display_window(self):
        root = self._display_root
        canvas = self._display_canvas
        if root is None or canvas is None:
            return
        if self._display_close_requested.is_set():
            root.destroy()
            return

        with self._display_lock:
            frame = bytes(self._display_frame)
        if frame != self._last_display_frame:
            import tkinter as tk

            image = tk.PhotoImage(
                data=_png_image_data(frame),
                format="png",
            ).zoom(_DISPLAY_SCALE, _DISPLAY_SCALE)
            canvas.itemconfigure(self._display_image_item, image=image)
            self._display_photo = image
            self._last_display_frame = frame
        root.after(33, self._refresh_display_window)

    def _run_app(self):
        """Run Textual in its UI thread without installing process signals.

        Textual's Linux driver installs terminal signal handlers when it
        starts. Python only permits signal handlers to be installed by the
        main thread, while the synchronous byui_ebadge API needs the UI to run
        alongside the user's program. Skip signal registration requested by
        the UI thread; signal calls from the main thread keep normal behavior.
        """
        original_signal = signal.signal
        simulator_thread = threading.current_thread()

        def thread_aware_signal(signal_number, handler):
            if threading.current_thread() is simulator_thread:
                return signal.SIG_DFL
            return original_signal(signal_number, handler)

        signal.signal = thread_aware_signal
        try:
            self._app.run()
        except BaseException as error:
            self._app_error = error
        finally:
            signal.signal = original_signal
            self._app_stopped.set()

    def shutdown(self):
        app = self._app
        app_thread = self._app_thread
        if app is not None:
            try:
                if (
                    app_thread is not None
                    and app_thread.is_alive()
                    and threading.current_thread() is not app_thread
                    and getattr(app, "is_running", False)
                ):
                    app.call_from_thread(app.exit)
                else:
                    app.exit()
            except Exception:
                pass
        if (
            app_thread is not None
            and app_thread.is_alive()
            and threading.current_thread() is not app_thread
        ):
            app_thread.join(timeout=2.0)
        self._app = None
        self._app_thread = None
        self._display_close_requested.set()
        display_thread = self._display_thread
        if (
            display_thread is not None
            and display_thread.is_alive()
            and threading.current_thread() is not display_thread
        ):
            display_thread.join(timeout=2.0)
        self._display_thread = None
        if self._atexit_registered:
            atexit.unregister(self.shutdown)
            self._atexit_registered = False
        super().shutdown()
        self._tone_deadline = None

    def _output_text(self):
        from rich.text import Text

        if (
            self.active_tone is not None
            and self._tone_deadline is not None
            and time.monotonic() >= self._tone_deadline
        ):
            self.active_tone = None
            self._tone_deadline = None

        output = Text("RGB ")
        output.append("●", style="bold {}".format(_color_style(self.rgb_led)))
        output.append(
            " {}   Ring ".format(self.rgb_led),
            style=_color_style(self.rgb_led) if self.rgb_led == "off" else "white",
        )
        for color in self.led_strip:
            output.append("●", style="bold {}".format(_color_style(color)))
        if self.active_tone is None:
            tone = "buzzer off"
        else:
            tone = "buzzer {} Hz".format(self.active_tone[0])
        output.append("   {}".format(tone))
        output.append(
            "\nJoystick: ({:.1f}, {:.1f})".format(*self.joystick_values)
        )
        return output

    def joystick(self):
        return self.joystick_values

    def play_tone(self, frequency_hz, duration_ms):
        super().play_tone(frequency_hz, duration_ms)
        self._tone_deadline = time.monotonic() + duration_ms / 1000.0

    def stop_tone(self):
        super().stop_tone()
        self._tone_deadline = None

    def pause(self, milliseconds):
        time.sleep(milliseconds / 1000.0)

    def display_clear(self, color):
        super().display_clear(color)
        self.display_operations = [("clear", color)]
        pixel = bytes(_color_rgb(color))
        with self._display_lock:
            self._display_frame[:] = pixel * (_DISPLAY_WIDTH * _DISPLAY_HEIGHT)

    def display_text(self, text, x, y, color):
        super().display_text(text, x, y, color)
        foreground = bytes(_color_rgb(color))
        background = bytes((0, 0, 0))
        with self._display_lock:
            for character in str(text):
                code = ord(character)
                if (
                    vga1_8x16.FIRST <= code < vga1_8x16.LAST
                    and x + vga1_8x16.WIDTH <= _DISPLAY_WIDTH
                    and y + vga1_8x16.HEIGHT <= _DISPLAY_HEIGHT
                ):
                    glyph_offset = (code - vga1_8x16.FIRST) * vga1_8x16.HEIGHT
                    for glyph_y in range(vga1_8x16.HEIGHT):
                        bits = vga1_8x16.FONT[glyph_offset + glyph_y]
                        for glyph_x in range(vga1_8x16.WIDTH):
                            pixel = (
                                foreground
                                if bits & (0x80 >> glyph_x)
                                else background
                            )
                            self._set_pixel(x + glyph_x, y + glyph_y, pixel)
                    x += vga1_8x16.WIDTH
        self._trim_display_history()

    def draw_pixel(self, x, y, color):
        super().draw_pixel(x, y, color)
        with self._display_lock:
            self._set_pixel(x, y, bytes(_color_rgb(color)))
        self._trim_display_history()

    def draw_line(self, x1, y1, x2, y2, color):
        super().draw_line(x1, y1, x2, y2, color)
        steep = abs(y2 - y1) > abs(x2 - x1)
        if steep:
            x1, y1 = y1, x1
            x2, y2 = y2, x2
        if x1 > x2:
            x1, x2 = x2, x1
            y1, y2 = y2, y1
        delta_x = x2 - x1
        delta_y = abs(y2 - y1)
        error = delta_x // 2
        step_y = 1 if y1 < y2 else -1
        rgb = bytes(_color_rgb(color))
        with self._display_lock:
            while x1 <= x2:
                if steep:
                    self._set_pixel(y1, x1, rgb)
                else:
                    self._set_pixel(x1, y1, rgb)
                error -= delta_y
                if error < 0:
                    y1 += step_y
                    error += delta_x
                x1 += 1
        self._trim_display_history()

    def draw_rectangle(self, x, y, width, height, color, filled):
        super().draw_rectangle(x, y, width, height, color, filled)
        if width > 0 and height > 0:
            rgb = bytes(_color_rgb(color))
            left = max(0, x)
            top = max(0, y)
            right = min(_DISPLAY_WIDTH, x + width)
            bottom = min(_DISPLAY_HEIGHT, y + height)
            with self._display_lock:
                for row in range(top, bottom):
                    if filled or row in (y, y + height - 1):
                        start = (row * _DISPLAY_WIDTH + left) * 3
                        end = (row * _DISPLAY_WIDTH + right) * 3
                        self._display_frame[start:end] = rgb * (right - left)
                    else:
                        if 0 <= x < _DISPLAY_WIDTH:
                            self._set_pixel(x, row, rgb)
                        right_edge = x + width - 1
                        if 0 <= right_edge < _DISPLAY_WIDTH:
                            self._set_pixel(right_edge, row, rgb)
        self._trim_display_history()

    def display_image(self, path, x, y):
        super().display_image(path, x, y)
        self._draw_bmp(path, x, y)
        self._trim_display_history()

    def _set_pixel(self, x, y, rgb):
        if 0 <= x < _DISPLAY_WIDTH and 0 <= y < _DISPLAY_HEIGHT:
            offset = (y * _DISPLAY_WIDTH + x) * 3
            self._display_frame[offset:offset + 3] = rgb

    def _draw_bmp(self, path, x, y):
        with open(path, "rb") as image_file:
            header = image_file.read(54)
            if len(header) < 54 or header[:2] != b"BM":
                raise ValueError("image must be a BMP file")
            pixel_offset = struct.unpack_from("<I", header, 10)[0]
            width = struct.unpack_from("<i", header, 18)[0]
            signed_height = struct.unpack_from("<i", header, 22)[0]
            bits = struct.unpack_from("<H", header, 28)[0]
            compression = struct.unpack_from("<I", header, 30)[0]
            if width <= 0 or signed_height == 0 or bits != 24 or compression != 0:
                raise ValueError("only uncompressed 24-bit BMP images are supported")

            height = abs(signed_height)
            scale = min(1.0, _DISPLAY_WIDTH / width, _DISPLAY_HEIGHT / height)
            output_width = max(1, int(width * scale))
            output_height = max(1, int(height * scale))
            row_bytes = ((width * 3 + 3) // 4) * 4
            with self._display_lock:
                for output_y in range(output_height):
                    target_y = y + output_y
                    if not 0 <= target_y < _DISPLAY_HEIGHT:
                        continue
                    source_y = int(output_y / scale)
                    bitmap_y = (
                        source_y if signed_height < 0 else height - 1 - source_y
                    )
                    image_file.seek(pixel_offset + bitmap_y * row_bytes)
                    row = image_file.read(row_bytes)
                    if len(row) < row_bytes:
                        raise ValueError(
                            "BMP image ended before all pixel rows were read"
                        )
                    for output_x in range(output_width):
                        target_x = x + output_x
                        if not 0 <= target_x < _DISPLAY_WIDTH:
                            continue
                        source_x = int(output_x / scale)
                        offset = source_x * 3
                        blue, green, red = row[offset:offset + 3]
                        self._set_pixel(
                            target_x, target_y, bytes((red, green, blue))
                        )

    def _trim_display_history(self):
        if len(self.display_operations) > 20:
            self.display_operations = self.display_operations[-20:]

    def scan_wifi(self, include_details=False):
        raise UnsupportedFeatureError(
            "Wi-Fi scanning is not modeled by the terminal simulator."
        )

    def is_wifi_connected(self):
        raise UnsupportedFeatureError(
            "Wi-Fi connections are not modeled by the terminal simulator."
        )

    def wifi_info(self):
        raise UnsupportedFeatureError(
            "Wi-Fi connections are not modeled by the terminal simulator."
        )

    def connect_wifi(self, ssid, password, timeout_ms):
        raise UnsupportedFeatureError(
            "Wi-Fi connections are not modeled by the terminal simulator."
        )

    def disconnect_wifi(self):
        raise UnsupportedFeatureError(
            "Wi-Fi connections are not modeled by the terminal simulator."
        )

    def download_url(self, url, filename, headers):
        raise UnsupportedFeatureError(
            "HTTP requests are not modeled by the terminal simulator."
        )

    def post_url(self, url, data, json, headers):
        raise UnsupportedFeatureError(
            "HTTP requests are not modeled by the terminal simulator."
        )

    def read_accelerometer(self):
        raise UnsupportedFeatureError(
            "Accelerometer readings are not modeled by the terminal simulator."
        )

    def read_battery_voltage(self):
        raise UnsupportedFeatureError(
            "Battery voltage is not modeled by the terminal simulator."
        )

    def read_voltage(self, pin):
        raise UnsupportedFeatureError(
            "External analog voltage is not modeled by the terminal simulator."
        )

    def set_pwm(self, pin, frequency_hz, duty_percent):
        raise UnsupportedFeatureError(
            "External GPIO PWM is not modeled by the terminal simulator."
        )

    def configure_pin(self, pin, mode, pull):
        raise UnsupportedFeatureError(
            "External GPIO configuration is not modeled by the terminal simulator."
        )

    def read_pin(self, pin):
        raise UnsupportedFeatureError(
            "External GPIO reads are not modeled by the terminal simulator."
        )

    def write_pin(self, pin, value):
        raise UnsupportedFeatureError(
            "External GPIO writes are not modeled by the terminal simulator."
        )

    def stop_pwm(self, pin):
        raise UnsupportedFeatureError(
            "External GPIO PWM is not modeled by the terminal simulator."
        )


def _color_rgb(color):
    if isinstance(color, (tuple, list)):
        return tuple(color)
    colors = {
        "off": (0, 0, 0),
        "black": (0, 0, 0),
        "white": (255, 255, 255),
        "red": (255, 0, 0),
        "green": (0, 255, 0),
        "blue": (0, 0, 255),
        "yellow": (255, 255, 0),
        "orange": (255, 128, 0),
        "magenta": (255, 0, 255),
        "cyan": (0, 255, 255),
        "purple": (128, 0, 128),
    }
    return colors.get(color, (255, 255, 255))


def _color_style(color):
    if color == "off":
        return "#808080"
    red, green, blue = _color_rgb(color)
    return "#%02x%02x%02x" % (red, green, blue)
