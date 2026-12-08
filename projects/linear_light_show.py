# Linear light show requirements
#
# Purpose
# -------
# Create a light wave that can travel across one eBadge or through a chain of
# eBadges and then return in the opposite direction.
#
# Pin names and electrical assumptions
# ------------------------------------
# The names IO13 through IO16 below refer to the eBadge header labels and to
# ESP32 GPIO 13 through GPIO 16. They do not mean numeric pins 1013 through
# 1016. Connections between badges must use 3.3 V logic and a shared ground.
#
# Inputs and direction
# --------------------
# - A HIGH signal on IO13 starts a left-to-right wave.
# - A HIGH signal on IO15 starts a right-to-left wave.
# - Pressing button B also starts a left-to-right wave.
# - Pressing button A also starts a right-to-left wave.
# - Each external HIGH activation starts only one wave. The input must return
#   LOW before another HIGH can start a new wave.
# - Each button press starts only one wave. Holding a button does not repeat
#   the wave; the button must be released before another press can start one.
#
# On-screen light controls
# ------------------------
# - Show a grid of light options on the badge display whenever the program is
#   waiting for a wave.
# - Let the option grid fill the entire display area.
# - Arrange the options in a 4-column by 4-row grid.
# - Place choices left to right, top to bottom in these rows:
#   red, green, blue, dim blue;
#   white, dim white, amber, dim amber;
#   purple, aquamarine, magenta, snow;
#   rainbow, sunrise, ocean, Christmas.
# - Each grid cell is a complete choice, such as a solid color or a pattern.
# - Use the D-pad to move the selection between grid cells.
# - Keep the selected option visibly highlighted so the user can tell which
#   settings the next wave will use.
# - Style each option's text to represent its color or pattern: for example,
#   render "blue" in blue and render "rainbow" with rainbow-colored letters.
# - Some cells may offer dimmer versions of colors or patterns. These can fill
#   otherwise empty grid positions; brightness is part of the selected option,
#   not a separate setting controlled by Left and Right.
# - Include these choices: solid red, green, blue, dim blue, white, dim white,
#   amber, dim amber, purple, aquamarine, and magenta; plus snow, rainbow,
#   sunrise, ocean, and Christmas patterns.
# - Dim blue, dim white, and dim amber use 50% of their corresponding full
#   brightness.
# - Snow alternates blue and white from one LED to the next along the strip.
# - Rainbow assigns a fixed color to each LED along the strip. The wave sweeps
#   brightness across those fixed colors; the colors do not move or cycle.
# - Sunrise assigns a fixed multi-color gradient to LEDs along the strip. The
#   wave sweeps brightness across those fixed colors.
# - Sunrise uses a red-to-orange-to-yellow gradient along the strip.
# - Ocean assigns a fixed blue-to-aquamarine gradient to LEDs along the strip.
#   The wave sweeps brightness across those fixed colors.
# - Christmas alternates fixed red and green LED colors along the strip. The
#   wave sweeps brightness across those fixed colors.
# - Button A and button B continue to start waves; they are not used to confirm
#   a grid selection. Changes made with the D-pad take effect immediately.
# - A wave received from another badge uses that badge's locally selected
#   color/effect and brightness. Control signals do not transmit settings.
#
# Wave behavior
# -------------
# - One wave crosses all 24 addressable LEDs on one badge in 1,000 ms.
# - The moving wave has five LEDs following its leading edge.
# - The five trailing LEDs fade down toward zero brightness behind the leading
#   edge.
# - Use a linear brightness fade across the five trailing LEDs, with brightness
#   reaching zero immediately beyond the tail.
# - A left-to-right wave begins at the physical left end of the LED strip and
#   finishes at the physical right end.
# - A right-to-left wave begins at the physical right end of the LED strip and
#   finishes at the physical left end.
# - A new button press or external input activation may start a wave while
#   other waves are in progress. Each wave progresses independently and keeps
#   the light option that was selected when it started.
# - If both directions are requested at the same time, start a wave from each
#   end. Let them continue toward and past each other; apply the overlap color
#   blending rule while they share LEDs.
# - Allow at most four active waves at once. A wave remains active through its
#   trailing fade and cleanup.
# - Ignore a new button or input request while four waves are active.
# - When waves overlap on an LED, blend their colors and use the highest
#   brightness of the contributing waves. Cap the blend so overlap does not
#   make that LED brighter than its brightest individual contributor.
# - Blend overlapping colors by averaging their RGB color values, then apply
#   the highest contributing brightness while respecting the brightness cap.
# - When a left-to-right wave reaches its destination, IO14 is HIGH for 100 ms
#   and then LOW. When a right-to-left wave reaches its destination, IO16 is
#   HIGH for 100 ms and then LOW.
# - If multiple waves reach the same destination close together, send distinct
#   100 ms pulses with a LOW interval between them so downstream badges can
#   detect each wave separately.
# - Raising the outgoing pin must not stop or truncate the local light
#   animation. The wave should finish its remaining motion and cleanup after
#   the pin has been raised.
#
# Chaining badges
# ---------------
# - Connect IO14 on each badge to IO13 on the next badge. This passes a
#   left-to-right wave forward through the line.
# - Connect IO16 on each badge to IO15 on the previous badge. This passes a
#   right-to-left wave back through the line.
# - To make a terminating line that returns once, connect IO14 to IO15 on the
#   last badge. The last badge then starts the return wave after its forward
#   wave finishes.
# - To repeat continuously, also connect IO16 to IO13 on the first badge. The
#   first badge then starts a new forward wave after the return wave finishes.
# - All badges run the same program; wiring determines their place in the line.
#
# Hardware detail to verify
# -------------------------
# - Working assumption: LED index 0 is physically leftmost on a mounted badge.
#   Verify this against the physical badge before relying on direction mapping.

"""Run a chained, selectable linear light show on an eBadge V4.1.1.

From the repository root, deploy it with
``python deploy.py --install-library projects/linear_light_show.py``. The
terminal simulator does not model the external GPIO signals this program needs.
"""

import time

import byui_ebadge


LED_COUNT = 24
GRID_COLUMNS = 4
GRID_ROWS = 4
CELL_WIDTH = 80
CELL_HEIGHT = 60
WAVE_MS = 1000
TRAIL_LEDS = 5
FRAME_MS = 10
DEBOUNCE_MS = 20
PULSE_HIGH_MS = 100
PULSE_LOW_MS = 50
MAX_ACTIVE_WAVES = 4

LEFT_TO_RIGHT = 1
RIGHT_TO_LEFT = -1

RED = (255, 0, 0)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)
WHITE = (255, 255, 255)
AMBER = (255, 191, 0)
PURPLE = (128, 0, 128)
AQUAMARINE = (127, 255, 212)
MAGENTA = (255, 0, 255)
ORANGE = (255, 128, 0)
YELLOW = (255, 255, 0)

RAINBOW_STOPS = (
    RED,
    ORANGE,
    YELLOW,
    GREEN,
    (0, 255, 255),
    BLUE,
    (148, 0, 211),
)
SUNRISE_STOPS = (RED, ORANGE, YELLOW)
OCEAN_STOPS = (BLUE, AQUAMARINE)

# Each tuple stores the screen label, pattern kind, solid color (if any), and
# brightness multiplier. Keep this order aligned with the 4x4 grid above.
OPTIONS = (
    ("Red", "solid", RED, 1.0),
    ("Green", "solid", GREEN, 1.0),
    ("Blue", "solid", BLUE, 1.0),
    ("Dim Blue", "solid", BLUE, 0.5),
    ("White", "solid", WHITE, 1.0),
    ("Dim White", "solid", WHITE, 0.5),
    ("Amber", "solid", AMBER, 1.0),
    ("Dim Amber", "solid", AMBER, 0.5),
    ("Purple", "solid", PURPLE, 1.0),
    ("Aquamarine", "solid", AQUAMARINE, 1.0),
    ("Magenta", "solid", MAGENTA, 1.0),
    ("Snow", "snow", None, 1.0),
    ("Rainbow", "rainbow", None, 1.0),
    ("Sunrise", "sunrise", None, 1.0),
    ("Ocean", "ocean", None, 1.0),
    ("Christmas", "christmas", None, 1.0),
)

BUTTON_DIRECTIONS = (
    (byui_ebadge.BUTTON_B, LEFT_TO_RIGHT),
    (byui_ebadge.BUTTON_A, RIGHT_TO_LEFT),
)
NAVIGATION_BUTTONS = (
    byui_ebadge.BUTTON_UP,
    byui_ebadge.BUTTON_DOWN,
    byui_ebadge.BUTTON_LEFT,
    byui_ebadge.BUTTON_RIGHT,
)
INPUT_DIRECTIONS = (
    (byui_ebadge.GPIO13, LEFT_TO_RIGHT),
    (byui_ebadge.GPIO15, RIGHT_TO_LEFT),
)
OUTPUT_PINS = (
    (LEFT_TO_RIGHT, byui_ebadge.GPIO14),
    (RIGHT_TO_LEFT, byui_ebadge.GPIO16),
)


def _now_ms():
    """Return a millisecond clock supported by MicroPython and CPython."""
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def _elapsed_ms(now, earlier):
    """Return elapsed time while handling MicroPython clock wraparound."""
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(now, earlier)
    return now - earlier


def _deadline(now, delay_ms):
    """Return a future clock value with wraparound-safe MicroPython support."""
    if hasattr(time, "ticks_add"):
        return time.ticks_add(now, delay_ms)
    return now + delay_ms


def _deadline_reached(now, deadline):
    """Return whether ``now`` has reached a clock deadline."""
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(now, deadline) >= 0
    return now >= deadline


def _scale_color(color, factor):
    """Scale an RGB color without allowing a channel outside 0..255."""
    return tuple(max(0, min(255, int(channel * factor))) for channel in color)


def _interpolate(first, second, amount):
    """Linearly interpolate between two RGB tuples."""
    return tuple(
        max(0, min(255, int(a + (b - a) * amount + 0.5)))
        for a, b in zip(first, second)
    )


def _gradient_color(stops, position):
    """Return a color from an evenly spaced fixed gradient."""
    if len(stops) == 1:
        return stops[0]
    position = max(0.0, min(float(LED_COUNT - 1), position))
    segment_count = len(stops) - 1
    scaled_position = position * segment_count / float(LED_COUNT - 1)
    segment = int(scaled_position)
    if segment >= segment_count:
        return stops[-1]
    return _interpolate(stops[segment], stops[segment + 1], scaled_position - segment)


def _pattern_color(option_index, led_index):
    """Return an option's fixed color at one physical strip position."""
    _label, kind, color, _brightness = OPTIONS[option_index]
    if kind == "solid":
        return color
    if kind == "snow":
        return BLUE if led_index % 2 == 0 else WHITE
    if kind == "rainbow":
        return _gradient_color(RAINBOW_STOPS, led_index)
    if kind == "sunrise":
        return _gradient_color(SUNRISE_STOPS, led_index)
    if kind == "ocean":
        return _gradient_color(OCEAN_STOPS, led_index)
    if kind == "christmas":
        return RED if led_index % 2 == 0 else GREEN
    return (0, 0, 0)


def _label_color(option_index, character_index, character_count):
    """Return a label character color that previews its option."""
    _label, kind, color, brightness = OPTIONS[option_index]
    if kind == "solid":
        return _scale_color(color, brightness)
    if kind in ("snow", "christmas"):
        if kind == "snow":
            return BLUE if character_index % 2 == 0 else WHITE
        return RED if character_index % 2 == 0 else GREEN
    position = 0.0
    if character_count > 1:
        position = character_index * (LED_COUNT - 1) / float(character_count - 1)
    if kind == "rainbow":
        return _gradient_color(RAINBOW_STOPS, position)
    if kind == "sunrise":
        return _gradient_color(SUNRISE_STOPS, position)
    if kind == "ocean":
        return _gradient_color(OCEAN_STOPS, position)
    return WHITE


def draw_option_grid(selected_index):
    """Draw the complete 4x4 option grid and highlight the selected choice."""
    byui_ebadge.display_clear(byui_ebadge.BLACK)
    for option_index in range(len(OPTIONS)):
        _draw_option_cell(option_index, option_index == selected_index)


def _draw_option_cell(option_index, is_selected):
    """Draw one option cell with its label and optional selection border."""
    row = option_index // GRID_COLUMNS
    column = option_index % GRID_COLUMNS
    x = column * CELL_WIDTH
    y = row * CELL_HEIGHT
    option = OPTIONS[option_index]
    byui_ebadge.draw_rectangle(
        x,
        y,
        CELL_WIDTH,
        CELL_HEIGHT,
        (20, 20, 20),
        filled=True,
    )
    byui_ebadge.draw_rectangle(
        x,
        y,
        CELL_WIDTH,
        CELL_HEIGHT,
        WHITE if is_selected else (70, 70, 70),
    )
    label = option[0]
    label_width = len(label) * 8
    text_x = x + max(0, (CELL_WIDTH - label_width) // 2)
    text_y = y + (CELL_HEIGHT - 16) // 2
    for character_index, character in enumerate(label):
        byui_ebadge.display_text(
            character,
            x=text_x + character_index * 8,
            y=text_y,
            color=_label_color(option_index, character_index, len(label)),
        )


class _EdgeDetector:
    """Debounce one button or external input and report rising edges."""

    def __init__(self):
        self.raw_value = False
        self.stable_value = False
        self.changed_at = _now_ms()

    def update(self, value, now):
        """Return True once when a debounced value changes from low to high."""
        value = bool(value)
        if value != self.raw_value:
            self.raw_value = value
            self.changed_at = now
        if (
            self.raw_value != self.stable_value
            and _elapsed_ms(now, self.changed_at) >= DEBOUNCE_MS
        ):
            self.stable_value = self.raw_value
            return self.stable_value
        return False


class LinearLightShow:
    """Manage the option grid, concurrent waves, and chained GPIO pulses."""

    def __init__(self):
        self.selected_index = 0
        self.waves = []
        self.button_edges = {}
        self.input_edges = {}
        self.pulses = {}
        self.last_frame = None

    def initialize(self):
        """Configure the four chain pins and initialize button edge tracking."""
        byui_ebadge.configure_pin(byui_ebadge.GPIO14, mode="output")
        byui_ebadge.configure_pin(byui_ebadge.GPIO16, mode="output")
        byui_ebadge.write_pin(byui_ebadge.GPIO14, byui_ebadge.LOW)
        byui_ebadge.write_pin(byui_ebadge.GPIO16, byui_ebadge.LOW)
        byui_ebadge.configure_pin(byui_ebadge.GPIO13, mode="input", pull="down")
        byui_ebadge.configure_pin(byui_ebadge.GPIO15, mode="input", pull="down")

        buttons = tuple(button for button, _direction in BUTTON_DIRECTIONS)
        buttons += NAVIGATION_BUTTONS
        self.button_edges = {button: _EdgeDetector() for button in buttons}
        self.input_edges = {
            pin: _EdgeDetector() for pin, _direction in INPUT_DIRECTIONS
        }
        now = _now_ms()
        self.pulses = {
            pin: {"pending": 0, "high_until": None, "next_start": now}
            for _direction, pin in OUTPUT_PINS
        }

    def run(self):
        """Run the nonblocking input, wave, pulse, and LED refresh loop."""
        self.initialize()
        draw_option_grid(self.selected_index)
        try:
            while True:
                now = _now_ms()
                events = self._read_inputs(now)
                for direction in events:
                    self._start_wave(direction, now)
                self._advance_waves(now)
                self._service_pulses(now)
                frame = self._compose_frame(now)
                if frame != self.last_frame:
                    byui_ebadge.set_led_strip(frame)
                    self.last_frame = frame
                byui_ebadge.pause(FRAME_MS)
        finally:
            self._turn_outputs_low()
            byui_ebadge.clear_led_strip()

    def _read_inputs(self, now):
        """Read controls, update the grid, and return newly requested waves."""
        events = []
        previous_selection = self.selected_index
        navigation = (
            (byui_ebadge.BUTTON_UP, -GRID_COLUMNS),
            (byui_ebadge.BUTTON_DOWN, GRID_COLUMNS),
            (byui_ebadge.BUTTON_LEFT, -1),
            (byui_ebadge.BUTTON_RIGHT, 1),
        )
        selection_changed = False
        for button, movement in navigation:
            if self.button_edges[button].update(
                byui_ebadge.is_pressed(button), now
            ):
                row = self.selected_index // GRID_COLUMNS
                column = self.selected_index % GRID_COLUMNS
                if movement == -GRID_COLUMNS or movement == GRID_COLUMNS:
                    row = (row + movement // GRID_COLUMNS) % GRID_ROWS
                else:
                    column = (column + movement) % GRID_COLUMNS
                self.selected_index = row * GRID_COLUMNS + column
                selection_changed = True

        for button, direction in BUTTON_DIRECTIONS:
            if self.button_edges[button].update(
                byui_ebadge.is_pressed(button), now
            ):
                events.append(direction)

        for pin, direction in INPUT_DIRECTIONS:
            if self.input_edges[pin].update(byui_ebadge.is_high(pin), now):
                events.append(direction)

        if selection_changed:
            _draw_option_cell(previous_selection, False)
            _draw_option_cell(self.selected_index, True)
        return events

    def _start_wave(self, direction, now):
        """Start one wave with the current option, unless the limit is full."""
        if len(self.waves) >= MAX_ACTIVE_WAVES:
            return
        self.waves.append(
            {
                "direction": direction,
                "started_at": now,
                "option_index": self.selected_index,
                "signal_sent": False,
            }
        )

    def _advance_waves(self, now):
        """Queue end signals and discard waves after their full trailing fade."""
        remaining = []
        tail_ms = int(
            (TRAIL_LEDS + 1) * WAVE_MS / float(LED_COUNT - 1) + 0.5
        )
        for wave in self.waves:
            elapsed = _elapsed_ms(now, wave["started_at"])
            if elapsed >= WAVE_MS and not wave["signal_sent"]:
                output_pin = self._output_pin(wave["direction"])
                self.pulses[output_pin]["pending"] += 1
                wave["signal_sent"] = True
            if elapsed < WAVE_MS + tail_ms:
                remaining.append(wave)
        self.waves = remaining

    def _output_pin(self, direction):
        """Return the chain output used when a wave reaches its destination."""
        return (
            byui_ebadge.GPIO14
            if direction == LEFT_TO_RIGHT
            else byui_ebadge.GPIO16
        )

    def _service_pulses(self, now):
        """Send queued pulses without blocking other animations or inputs."""
        for pin in (byui_ebadge.GPIO14, byui_ebadge.GPIO16):
            pulse = self.pulses[pin]
            high_until = pulse["high_until"]
            if high_until is not None:
                if _deadline_reached(now, high_until):
                    byui_ebadge.write_pin(pin, byui_ebadge.LOW)
                    pulse["high_until"] = None
                    pulse["next_start"] = _deadline(now, PULSE_LOW_MS)
            elif (
                pulse["pending"] > 0
                and _deadline_reached(now, pulse["next_start"])
            ):
                byui_ebadge.write_pin(pin, byui_ebadge.HIGH)
                pulse["pending"] -= 1
                pulse["high_until"] = _deadline(now, PULSE_HIGH_MS)

    def _wave_position(self, wave, now):
        """Return the moving leading-edge position for one wave."""
        elapsed = max(0, _elapsed_ms(now, wave["started_at"]))
        travel = min(float(WAVE_MS), float(elapsed)) / WAVE_MS
        if wave["direction"] == LEFT_TO_RIGHT:
            position = travel * (LED_COUNT - 1)
            if elapsed > WAVE_MS:
                position += (elapsed - WAVE_MS) * (LED_COUNT - 1) / float(WAVE_MS)
            return position
        position = (LED_COUNT - 1) * (1.0 - travel)
        if elapsed > WAVE_MS:
            position -= (elapsed - WAVE_MS) * (LED_COUNT - 1) / float(WAVE_MS)
        return position

    def _compose_frame(self, now):
        """Blend all active waves into one brightness-capped RGB frame."""
        frame = []
        for led_index in range(LED_COUNT):
            red_sum = 0.0
            green_sum = 0.0
            blue_sum = 0.0
            contributor_count = 0
            maximum_brightness = 0.0

            for wave in self.waves:
                position = self._wave_position(wave, now)
                if wave["direction"] == LEFT_TO_RIGHT:
                    distance = position - led_index
                else:
                    distance = led_index - position
                if distance < 0 or distance > TRAIL_LEDS:
                    continue

                trail_brightness = 1.0 - distance / float(TRAIL_LEDS + 1)
                color = _pattern_color(wave["option_index"], led_index)
                _label, _kind, _base, option_brightness = OPTIONS[
                    wave["option_index"]
                ]
                color_peak = max(color)
                brightness = (
                    color_peak / 255.0 * option_brightness * trail_brightness
                )
                if color_peak == 0 or brightness <= 0:
                    continue

                red_sum += color[0] / float(color_peak)
                green_sum += color[1] / float(color_peak)
                blue_sum += color[2] / float(color_peak)
                contributor_count += 1
                maximum_brightness = max(maximum_brightness, brightness)

            if contributor_count == 0:
                frame.append((0, 0, 0))
                continue

            scale = maximum_brightness * 255.0 / contributor_count
            frame.append(
                (
                    min(255, int(red_sum * scale + 0.5)),
                    min(255, int(green_sum * scale + 0.5)),
                    min(255, int(blue_sum * scale + 0.5)),
                )
            )
        return frame

    def _turn_outputs_low(self):
        """Leave both chain outputs low when the program stops."""
        for pin in (byui_ebadge.GPIO14, byui_ebadge.GPIO16):
            try:
                byui_ebadge.write_pin(pin, byui_ebadge.LOW)
            except Exception:
                pass


def main():
    """Run on MicroPython hardware and explain the simulator limitation."""
    try:
        import machine  # noqa: F401
    except ImportError:
        print(
            "The linear light show needs GPIO13–GPIO16 and an eBadge. "
            "External GPIO is not modeled by the terminal simulator."
        )
        return

    byui_ebadge.initialize(mode="hardware")
    try:
        print("Linear light show running. Press Ctrl-C to stop.")
        LinearLightShow().run()
    except KeyboardInterrupt:
        pass
    finally:
        byui_ebadge.clear_led_strip()
        byui_ebadge.shutdown()


if __name__ == "__main__":
    main()
