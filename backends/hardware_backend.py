"""Direct MicroPython driver for the BYU-Idaho eBadge V4.1.1 hardware."""

from byui_ebadge import UnsupportedFeatureError


class HardwareBackend:
    """Implement the public board operations using MicroPython peripherals."""

    _BUTTON_PINS = {
        "A": 34,
        "B": 33,
        "up": 11,
        "down": 47,
        "left": 21,
        "right": 10,
    }
    _COLOR_RGB = {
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
    _ADC_PINS = (13, 14, 15, 16, 17, 18)
    _JOYSTICK_X_PIN = 8
    _JOYSTICK_Y_PIN = 9
    _JOYSTICK_X_CALIBRATION = (2012, 455, 3951)
    _JOYSTICK_Y_CALIBRATION = (1977, 342, 4092)
    _JOYSTICK_DEADZONE = 0.08
    _BATTERY_SENSE_PIN = 12
    _BATTERY_DIVIDER_GAIN = 16.0
    _DISPLAY_WIDTH = 320
    _DISPLAY_HEIGHT = 240
    _DISPLAY_SPI_BAUDRATE = 60000000
    _RGB_PWM_PINS = (2, 4, 5)
    _RGB_PWM_MAX_DUTY = 30
    _BUZZER_PIN = 48
    _LED_STRIP_PIN = 7
    _LED_STRIP_COUNT = 24
    _LED_STRIP_DIM = 4
    _LED_STRIP_TIMING = (350, 800, 700, 600)
    _ACCELEROMETER_ADDRESS = 0x1C

    def __init__(self):
        self._machine = None
        self._utime = None
        self._display_driver = None
        self._font = None
        self._display = None
        self._buttons = {}
        self._rgb_pwms = []
        self._buzzer = None
        self._led_strip_pin = None
        self._led_strip = None
        self._pins = {}
        self._pin_modes = {}
        self._pwms = {}
        self._adcs = {}
        self._joystick_adcs = None
        self._battery_adc = None
        self._accelerometer = None
        self._accelerometer_checked = False

    def initialize(self):
        """Set up the display, buttons, indicator, and buzzer."""
        try:
            import machine
            import utime
            from backends.hardware import st7789py, vga1_8x16
        except ImportError:
            raise RuntimeError(
                "Hardware mode requires MicroPython and the maintained "
                "backends/hardware display driver and font."
            )

        self._machine = machine
        self._utime = utime
        self._display_driver = st7789py
        self._font = vga1_8x16

        spi = machine.SPI(
            1,
            baudrate=self._DISPLAY_SPI_BAUDRATE,
            polarity=1,
            phase=0,
            sck=machine.Pin(46),
            mosi=machine.Pin(3),
            miso=machine.Pin(12),
        )
        self._display = st7789py.ST7789(
            spi,
            240,
            320,
            reset=machine.Pin(1, machine.Pin.OUT),
            cs=machine.Pin(0, machine.Pin.OUT),
            dc=machine.Pin(45, machine.Pin.OUT),
            rotation=3,
            color_order=st7789py.BGR,
        )
        self._display.init([])
        self._display.fill(self._rgb565("black"))

        self._buttons = {
            name: machine.Pin(number, machine.Pin.IN)
            for name, number in self._BUTTON_PINS.items()
        }
        self._rgb_pwms = [
            machine.PWM(machine.Pin(number), freq=1000)
            for number in self._RGB_PWM_PINS
        ]
        self._buzzer = machine.PWM(machine.Pin(self._BUZZER_PIN), freq=1000)
        self._led_strip_pin = machine.Pin(
            self._LED_STRIP_PIN, machine.Pin.OUT, value=0
        )
        self.turn_rgb_led_off()
        self.stop_tone()
        try:
            self.clear_led_strip()
        except UnsupportedFeatureError:
            # The remaining hardware features can still work without this module.
            pass

    def shutdown(self):
        """Turn off owned outputs and release ADC and PWM resources."""
        self.turn_rgb_led_off()
        self.clear_led_strip()
        self.stop_tone()

        for pwm in self._pwms.values():
            self._deinit(pwm)
        self._pwms.clear()
        for pwm in self._rgb_pwms:
            self._deinit(pwm)
        self._rgb_pwms = []
        if self._buzzer is not None:
            self._deinit(self._buzzer)
            self._buzzer = None

        for adc in self._adcs.values():
            self._deinit(adc)
        self._adcs.clear()
        if self._joystick_adcs is not None:
            for adc in self._joystick_adcs:
                self._deinit(adc)
            self._joystick_adcs = None
        if self._battery_adc is not None:
            self._deinit(self._battery_adc)
            self._battery_adc = None
        if self._accelerometer is not None:
            self._deinit(self._accelerometer)
            self._accelerometer = None
        self._pins.clear()
        self._pin_modes.clear()
        self._buttons.clear()
        self._display = None
        self._led_strip = None

    def is_pressed(self, button):
        """Return whether a named physical button is held down."""
        return bool(self._buttons[button].value())

    def joystick(self):
        """Return calibrated normalized ``(x, y)`` joystick directions."""
        if self._joystick_adcs is None:
            self._joystick_adcs = (
                self._new_adc(self._machine.Pin(self._JOYSTICK_X_PIN)),
                self._new_adc(self._machine.Pin(self._JOYSTICK_Y_PIN)),
            )
        x_adc, y_adc = self._joystick_adcs
        x_center, x_low, x_high = self._JOYSTICK_X_CALIBRATION
        y_center, y_low, y_high = self._JOYSTICK_Y_CALIBRATION
        x_value = self._normalize_joystick_axis(
            x_adc.read(), x_center, x_low, x_high
        )
        y_value = self._normalize_joystick_axis(
            y_adc.read(), y_center, y_low, y_high
        )
        return x_value, y_value

    @classmethod
    def _normalize_joystick_axis(cls, raw_value, center, low, high):
        """Map one calibrated ADC axis to -1..1 with a center dead zone."""
        if raw_value < center:
            value = -(center - raw_value) / (center - low)
        else:
            value = (raw_value - center) / (high - center)
        value = max(-1.0, min(1.0, value))
        magnitude = abs(value)
        if magnitude <= cls._JOYSTICK_DEADZONE:
            return 0.0
        magnitude = (magnitude - cls._JOYSTICK_DEADZONE) / (
            1.0 - cls._JOYSTICK_DEADZONE
        )
        return -magnitude if value < 0 else magnitude

    def set_rgb_led(self, color):
        """Set the small onboard RGB indicator."""
        red, green, blue = self._rgb_value(color)
        channels = (red, green, blue)
        for pwm, value in zip(self._rgb_pwms, channels):
            duty = int(value / 255 * self._RGB_PWM_MAX_DUTY / 255 * 1023)
            self._set_pwm_duty(pwm, duty, 1023)

    def turn_rgb_led_off(self):
        """Turn off the small onboard RGB indicator."""
        for pwm in self._rgb_pwms:
            self._set_pwm_duty(pwm, 0, 1023)

    def set_led_strip_pixel(self, index, color):
        """Set one of the 24 addressable LEDs and refresh the strip."""
        strip = self._ensure_led_strip()
        red, green, blue = self._rgb_value(color)
        strip[index] = (
            red // self._LED_STRIP_DIM,
            green // self._LED_STRIP_DIM,
            blue // self._LED_STRIP_DIM,
        )
        strip.write()

    def set_led_strip(self, colors):
        """Update all addressable LEDs as one frame."""
        strip = self._ensure_led_strip()
        strip.fill((0, 0, 0))
        for index, color in enumerate(colors):
            red, green, blue = self._rgb_value(color)
            strip[index] = (
                red // self._LED_STRIP_DIM,
                green // self._LED_STRIP_DIM,
                blue // self._LED_STRIP_DIM,
            )
        strip.write()

    def clear_led_strip(self):
        """Turn off all addressable LEDs."""
        if self._led_strip is not None:
            self._led_strip.fill((0, 0, 0))
            self._led_strip.write()

    def play_tone(self, frequency_hz, duration_ms):
        """Play a buzzer tone for the requested duration."""
        self._buzzer.freq(frequency_hz)
        self._set_pwm_duty(self._buzzer, 512, 1023)
        self._utime.sleep_ms(duration_ms)
        self.stop_tone()

    def stop_tone(self):
        """Stop the buzzer immediately."""
        if self._buzzer is not None:
            self._set_pwm_duty(self._buzzer, 0, 1023)

    def display_clear(self, color):
        """Fill the display with a color."""
        self._display.fill(self._rgb565(color))

    def display_text(self, text, x, y, color):
        """Draw text with a black background at display coordinates."""
        self._display.text(
            self._font,
            str(text),
            x,
            y,
            self._rgb565(color),
            self._rgb565("black"),
        )

    def draw_pixel(self, x, y, color):
        """Draw one display pixel."""
        self._display.pixel(x, y, self._rgb565(color))

    def draw_line(self, x1, y1, x2, y2, color):
        """Draw a display line."""
        self._display.line(x1, y1, x2, y2, self._rgb565(color))

    def draw_rectangle(self, x, y, width, height, color, filled):
        """Draw an outlined or filled display rectangle."""
        draw = self._display.fill_rect if filled else self._display.rect
        draw(x, y, width, height, self._rgb565(color))

    def display_image(self, path, x, y):
        """Draw raw RGB565 or uncompressed 24-bit BMP data in row chunks."""
        if str(path).lower().endswith((".rgb565", ".raw", ".bin")):
            with open(path, "rb") as image_file:
                chunk_rows = 16
                chunk_size = self._DISPLAY_WIDTH * chunk_rows * 2
                buffer = bytearray(chunk_size)
                for row in range(0, self._DISPLAY_HEIGHT, chunk_rows):
                    rows = min(chunk_rows, self._DISPLAY_HEIGHT - row)
                    count = rows * self._DISPLAY_WIDTH * 2
                    read = image_file.readinto(memoryview(buffer)[:count])
                    if read != count:
                        raise ValueError("raw RGB565 image must be exactly 320 x 240 pixels")
                    if self._display.needs_swap:
                        for index in range(0, count, 2):
                            buffer[index], buffer[index + 1] = buffer[index + 1], buffer[index]
                    self._display.blit_buffer(
                        memoryview(buffer)[:count], x, y + row, self._DISPLAY_WIDTH, rows
                    )
                if image_file.read(1):
                    raise ValueError("raw RGB565 image must be exactly 320 x 240 pixels")
            return

        with open(path, "rb") as image_file:
            header = image_file.read(54)
            if len(header) < 54 or header[:2] != b"BM":
                raise ValueError("image must be a BMP file")
            pixel_offset_file = int.from_bytes(header[10:14], "little")
            width = self._read_signed_int32_le(header[18:22])
            signed_height = self._read_signed_int32_le(header[22:26])
            bits = int.from_bytes(header[28:30], "little")
            compression = int.from_bytes(header[30:34], "little")
            if width <= 0 or signed_height == 0 or bits != 24 or compression != 0:
                raise ValueError("only uncompressed 24-bit BMP images are supported")

            height = abs(signed_height)
            top_down = signed_height < 0
            scale = min(
                1.0,
                self._DISPLAY_WIDTH / width,
                self._DISPLAY_HEIGHT / height,
            )
            output_width = max(1, int(width * scale))
            output_height = max(1, int(height * scale))
            row_bytes = ((width * 3 + 3) // 4) * 4

            chunk_rows = 16
            pixels = bytearray(output_width * chunk_rows * 2)
            for chunk_y in range(0, output_height, chunk_rows):
                rows = min(chunk_rows, output_height - chunk_y)
                for row_index in range(rows):
                    output_y = chunk_y + row_index
                    pixel_offset = row_index * output_width * 2
                    source_y = int(output_y / scale)
                    bitmap_y = source_y if top_down else height - 1 - source_y
                    image_file.seek(pixel_offset_file + bitmap_y * row_bytes)
                    row = image_file.read(row_bytes)
                    if len(row) < row_bytes:
                        raise ValueError("BMP image ended before all pixel rows were read")
                    for output_x in range(output_width):
                        source_x = int(output_x / scale)
                        offset = source_x * 3
                        blue, green, red = row[offset], row[offset + 1], row[offset + 2]
                        color = self._rgb565((red, green, blue))
                        byte_index = pixel_offset + output_x * 2
                        if self._display.needs_swap:
                            pixels[byte_index] = color & 0xFF
                            pixels[byte_index + 1] = color >> 8
                        else:
                            pixels[byte_index] = color >> 8
                            pixels[byte_index + 1] = color & 0xFF
                self._display.blit_buffer(
                    memoryview(pixels)[:rows * output_width * 2],
                    x, y + chunk_y, output_width, rows
                )

    @staticmethod
    def _read_signed_int32_le(value):
        """Read a signed little-endian 32-bit integer on MicroPython."""
        result = int.from_bytes(value, "little")
        if result >= 0x80000000:
            result -= 0x100000000
        return result

    def scan_wifi(self, include_details=False):
        """Scan visible Wi-Fi networks, restoring the prior radio state."""
        try:
            import network
        except ImportError:
            raise RuntimeError("Wi-Fi scanning requires the network module")

        wlan = network.WLAN(network.STA_IF)
        was_active = wlan.active()
        if not was_active:
            wlan.active(True)
        try:
            records = wlan.scan()
        finally:
            if not was_active:
                wlan.active(False)

        results = []
        for record in records:
            ssid, _bssid, channel, rssi, authmode, _hidden = record
            if isinstance(ssid, bytes):
                ssid = ssid.decode()
            if include_details:
                results.append({
                    "ssid": ssid,
                    "signal_dbm": rssi,
                    "channel": channel,
                    "security": self._security_name(authmode),
                })
            else:
                results.append((ssid, rssi))
        return results

    def _wlan(self):
        """Return the station interface or raise a clear firmware error."""
        try:
            import network
        except ImportError:
            raise RuntimeError("Wi-Fi requires the MicroPython network module")
        return network.WLAN(network.STA_IF)

    def is_wifi_connected(self):
        """Return whether the station interface has an active connection."""
        return self._wlan().isconnected()

    def wifi_info(self):
        """Return connection state and available station network details."""
        wlan = self._wlan()
        if not wlan.isconnected():
            return {
                "connected": False,
                "ssid": None,
                "signal_dbm": None,
                "ip_address": None,
            }

        try:
            ssid = wlan.config("ssid")
            if isinstance(ssid, bytes):
                ssid = ssid.decode()
        except (AttributeError, OSError, TypeError, ValueError):
            ssid = None

        try:
            signal_dbm = wlan.status("rssi")
        except (AttributeError, OSError, TypeError, ValueError):
            signal_dbm = None

        try:
            ip_address = wlan.ifconfig()[0]
        except (AttributeError, IndexError, OSError, TypeError, ValueError):
            ip_address = None

        return {
            "connected": True,
            "ssid": ssid,
            "signal_dbm": signal_dbm,
            "ip_address": ip_address,
        }

    def connect_wifi(self, ssid, password, timeout_ms):
        """Connect to an access point, respecting the requested timeout."""
        wlan = self._wlan()
        if wlan.isconnected():
            return True
        wlan.active(True)
        wlan.connect(ssid, password)
        start = self._utime.ticks_ms()
        while not wlan.isconnected():
            if self._utime.ticks_diff(self._utime.ticks_ms(), start) >= timeout_ms:
                return False
            self._utime.sleep_ms(100)
        return True

    def disconnect_wifi(self):
        """Disconnect and disable the station interface when it is active."""
        wlan = self._wlan()
        if wlan.active():
            if wlan.isconnected():
                wlan.disconnect()
            wlan.active(False)

    def _requests_module(self):
        """Import the optional MicroPython HTTP client."""
        try:
            import urequests as requests
        except ImportError:
            try:
                import requests
            except ImportError:
                raise RuntimeError(
                    "HTTP requests require the optional urequests or requests "
                    "module on the badge."
                )
        return requests

    def _require_http_wifi(self):
        if not self.is_wifi_connected():
            raise RuntimeError("connect to Wi-Fi before making an HTTP request")

    @staticmethod
    def _response_body(response):
        """Return response content after validating its HTTP status."""
        status = getattr(response, "status_code", None)
        if status is not None and not 200 <= status < 300:
            raise OSError("HTTP request failed with status {}".format(status))
        return response.content

    @staticmethod
    def _close_response(response):
        close = getattr(response, "close", None)
        if close is not None:
            close()

    def download_url(self, url, filename, headers):
        """GET a URL and return response bytes or save them to a file."""
        self._require_http_wifi()
        response = self._requests_module().get(url, headers=headers)
        try:
            content = self._response_body(response)
            if filename is None:
                return content
            with open(filename, "wb") as output:
                output.write(content)
            return filename
        finally:
            self._close_response(response)

    def post_url(self, url, data, json, headers):
        """POST text, bytes, or JSON to a URL and return response bytes."""
        self._require_http_wifi()
        request_headers = dict(headers or {})
        if json is not None:
            import json as json_module

            data = json_module.dumps(json)
            has_content_type = any(
                name.lower() == "content-type" for name in request_headers
            )
            if not has_content_type:
                request_headers["Content-Type"] = "application/json"
        response = self._requests_module().post(
            url,
            data=data,
            headers=request_headers,
        )
        try:
            return self._response_body(response)
        finally:
            self._close_response(response)

    def pause(self, milliseconds):
        """Pause for the requested number of milliseconds."""
        self._utime.sleep_ms(milliseconds)

    def read_accelerometer(self):
        """Return acceleration in g, or ``None`` if the sensor is unavailable."""
        if not self._accelerometer_checked:
            self._accelerometer_checked = True
            try:
                self._accelerometer = self._machine.I2C(
                    0,
                    scl=self._machine.Pin(42),
                    sda=self._machine.Pin(41),
                    freq=400000,
                )
                if (
                    self._ACCELEROMETER_ADDRESS not in self._accelerometer.scan()
                    or self._accelerometer.readfrom_mem(
                        self._ACCELEROMETER_ADDRESS, 0x0D, 1
                    )[0] not in (0x1A, 0x2A)
                ):
                    self._accelerometer = None
                    return None
                self._accelerometer.writeto_mem(
                    self._ACCELEROMETER_ADDRESS, 0x0E, b"\x00"
                )
                self._accelerometer.writeto_mem(
                    self._ACCELEROMETER_ADDRESS, 0x2A, b"\x01"
                )
            except OSError:
                self._accelerometer = None
                return None

        if self._accelerometer is None:
            return None
        try:
            data = self._accelerometer.readfrom_mem(
                self._ACCELEROMETER_ADDRESS, 0x01, 6
            )
        except OSError:
            return None

        values = []
        for index in (0, 2, 4):
            raw = ((data[index] << 8) | data[index + 1]) >> 2
            if raw > 8191:
                raw -= 16384
            values.append(raw / 1024.0)
        return tuple(values)

    def read_battery_voltage(self):
        """Return an uncalibrated estimate of the jumper-selected rail."""
        self._require_wifi_inactive()
        if self._battery_adc is None:
            pin = self._machine.Pin(self._BATTERY_SENSE_PIN)
            self._battery_adc = self._new_adc(pin)
        return self._read_adc_voltage(self._battery_adc) * self._BATTERY_DIVIDER_GAIN

    def configure_pin(self, pin, mode, pull):
        """Configure one exposed GPIO and release conflicting resources."""
        self.stop_pwm(pin)
        adc = self._adcs.pop(pin, None)
        if adc is not None:
            self._deinit(adc)

        pin_mode = self._machine.Pin.IN if mode == "input" else self._machine.Pin.OUT
        if pull is None:
            configured_pin = self._machine.Pin(pin, pin_mode)
        else:
            pull_mode = (
                self._machine.Pin.PULL_UP
                if pull == "up"
                else self._machine.Pin.PULL_DOWN
            )
            configured_pin = self._machine.Pin(pin, pin_mode, pull=pull_mode)
        self._pins[pin] = configured_pin
        self._pin_modes[pin] = mode

    def read_pin(self, pin):
        """Read a previously configured digital input."""
        self._require_pin_mode(pin, "input")
        return self._pins[pin].value()

    def write_pin(self, pin, value):
        """Write a logic level to a previously configured digital output."""
        self._require_pin_mode(pin, "output")
        self._pins[pin].value(value)

    def read_voltage(self, pin):
        """Read an ADC2 input voltage while Wi-Fi is inactive."""
        self._require_pin_mode(pin, "input")
        if pin not in self._ADC_PINS:
            raise ValueError("GPIO{} does not support ADC input".format(pin))
        self._require_wifi_inactive()
        adc = self._adcs.get(pin)
        if adc is None:
            adc = self._new_adc(self._pins[pin])
            self._adcs[pin] = adc
        return self._read_adc_voltage(adc)

    def set_pwm(self, pin, frequency_hz, duty_percent):
        """Set PWM on a previously configured output GPIO."""
        self._require_pin_mode(pin, "output")
        pwm = self._pwms.get(pin)
        if pwm is None:
            pwm = self._machine.PWM(self._pins[pin])
            self._pwms[pin] = pwm
        pwm.freq(frequency_hz)
        duty = int(duty_percent * 65535 / 100)
        self._set_pwm_duty(pwm, duty, 65535)

    def stop_pwm(self, pin):
        """Stop and release PWM configured on a GPIO."""
        pwm = self._pwms.pop(pin, None)
        if pwm is not None:
            self._deinit(pwm)

    def _ensure_led_strip(self):
        if self._led_strip is not None:
            return self._led_strip
        try:
            import neopixel
        except ImportError:
            raise UnsupportedFeatureError(
                "The MicroPython neopixel module is required for the LED strip."
            )
        self._led_strip = neopixel.NeoPixel(
            self._led_strip_pin,
            self._LED_STRIP_COUNT,
            timing=self._LED_STRIP_TIMING,
        )
        return self._led_strip

    def _require_pin_mode(self, pin, mode):
        if pin not in self._pins:
            raise ValueError("configure GPIO{} before using it".format(pin))
        if self._pin_modes[pin] != mode:
            raise ValueError(
                "configure GPIO{} as {} before using it".format(pin, mode)
            )

    def _require_wifi_inactive(self):
        try:
            import network
        except ImportError:
            return
        wlan = network.WLAN(network.STA_IF)
        if wlan.active():
            raise UnsupportedFeatureError(
                "GPIO12 through GPIO18 use ADC2. Turn off Wi-Fi before "
                "taking an analog reading."
            )

    def _new_adc(self, pin):
        adc = self._machine.ADC(pin)
        try:
            adc.atten(self._machine.ADC.ATTN_11DB)
        except AttributeError:
            try:
                adc.init(atten=self._machine.ADC.ATTN_11DB)
            except AttributeError:
                self._deinit(adc)
                raise UnsupportedFeatureError(
                    "The installed MicroPython firmware cannot configure "
                    "ADC attenuation."
                )
        return adc

    def _read_adc_voltage(self, adc):
        reader = getattr(adc, "read_uv", None)
        if reader is None:
            raise UnsupportedFeatureError(
                "Analog voltage requires MicroPython machine.ADC.read_uv()."
            )
        return float(reader()) / 1000000.0

    def _set_pwm_duty(self, pwm, duty, maximum):
        if hasattr(pwm, "duty_u16"):
            duty_u16 = int(duty * 65535 / maximum)
            pwm.duty_u16(duty_u16)
        else:
            pwm.duty(int(duty * 1023 / maximum))

    @staticmethod
    def _deinit(resource):
        deinit = getattr(resource, "deinit", None)
        if deinit is not None:
            deinit()

    @classmethod
    def _rgb_value(cls, color):
        if isinstance(color, str):
            return cls._COLOR_RGB[color]
        return tuple(color)

    @classmethod
    def _rgb565(cls, color):
        red, green, blue = cls._rgb_value(color)
        return ((red & 0xF8) << 8) | ((green & 0xFC) << 3) | (blue >> 3)

    @staticmethod
    def _security_name(authmode):
        names = {
            0: "open",
            1: "WEP",
            2: "WPA-PSK",
            3: "WPA2-PSK",
            4: "WPA/WPA2-PSK",
            5: "WPA2-Enterprise",
            6: "WPA3-PSK",
        }
        return names.get(authmode, "unknown")
