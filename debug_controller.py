from __future__ import annotations

import time

import pygame


def main() -> None:
    pygame.init()
    pygame.joystick.init()

    if pygame.joystick.get_count() == 0:
        print("No controller detected.")
        return

    joy = pygame.joystick.Joystick(0)
    joy.init()

    print(f"Controller: {joy.get_name()}")
    print("Press buttons/sticks/dpad. Ctrl+C to exit.")

    prev_buttons = [False] * joy.get_numbuttons()
    prev_hat = (0, 0)
    prev_axes = [0.0] * joy.get_numaxes()

    try:
        while True:
            pygame.event.pump()

            for idx in range(joy.get_numbuttons()):
                pressed = bool(joy.get_button(idx))
                if pressed and not prev_buttons[idx]:
                    print(f"BUTTON DOWN index={idx}")
                prev_buttons[idx] = pressed

            if joy.get_numhats() > 0:
                hat = joy.get_hat(0)
                if hat != prev_hat:
                    print(f"DPAD hat={hat}")
                    prev_hat = hat

            axis_values = []
            for idx in range(joy.get_numaxes()):
                val = float(joy.get_axis(idx))
                changed = abs(val - prev_axes[idx]) > 0.08
                moved = abs(val) > 0.35
                if changed and moved:
                    axis_values.append((idx, round(val, 3)))
                prev_axes[idx] = val
            if axis_values:
                print(f"AXES active={axis_values}")

            time.sleep(0.04)
    except KeyboardInterrupt:
        pass
    finally:
        joy.quit()
        pygame.joystick.quit()
        pygame.quit()


if __name__ == "__main__":
    main()
