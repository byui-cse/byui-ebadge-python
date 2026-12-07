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
# Implementation details still to decide
# --------------------------------------
# - Verify the exact RGB values used for the named colors and gradients during
#   implementation.
# - Working assumption: LED index 0 is physically leftmost on a mounted badge.
#   Verify this against the physical badge before relying on direction mapping.
