"""Check decimal-to-binary64 conversion independently of any JSON library."""
import math
import unittest

import bloodjson


class RoundingTests(unittest.TestCase):
    def test_halfway_rounding_at_every_binary_exponent(self):
        # For each normal power of two, construct the two midpoints that
        # follow it. Test the exact tie and one decimal unit on either side.
        # The first tie rounds down to even and the second rounds up to even.
        for exponent in range(-1022, 1024):
            x = math.ldexp(1.0, exponent)
            factor = (1 << (exponent - 53)) if exponent >= 53 else 5 ** (53 - exponent)
            scale = min(0, exponent - 53)
            for odd in (1, 3):
                midpoint = ((1 << 53) + odd) * factor
                y = math.nextafter(x, math.inf)
                for direction in (-1, 0, 1):
                    raw = f"{midpoint + direction}e{scale}"
                    expected = y if direction > 0 or (direction == 0 and odd == 3) else x
                    self.assertEqual(bloodjson.loads(raw).hex(), expected.hex(), raw)
                x = y

    def test_subnormal_and_overflow_ties(self):
        # Smallest subnormal is 2**-1074. Zero and the first two subnormals
        # have the same spacing. At the other extreme the tie overflows.
        tiny = math.ldexp(1.0, -1074)
        limit = (1 << 1024) - (1 << 970)
        for sign in ("", "-"):
            for midpoint, exponent, below, tie, above in (
                (5**1075, -1075, 0.0, 0.0, tiny),
                (3 * 5**1075, -1075, tiny, 2 * tiny, 2 * tiny),
                (limit, 0, math.nextafter(math.inf, 0), math.inf, math.inf),
            ):
                for offset, wanted in enumerate((below, tie, above), start=-1):
                    text = f"{sign}{midpoint + offset}e{exponent}"
                    expected = -wanted if sign else wanted
                    self.assertEqual(bloodjson.loads(text.encode()).hex(), expected.hex(), text)


if __name__ == "__main__":
    unittest.main()
