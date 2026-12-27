"""Check decimal-to-binary64 conversion independently of any JSON library."""
import math
import random
import unittest
from fractions import Fraction

import bloodjson


class RoundingTests(unittest.TestCase):
    def test_normal_decimal_scales(self):
        # Cover every fast-path exponent and both transitions to the
        # general parser. Fraction rounds the integer ratio independently
        # of string-to-float conversion.
        rng = random.Random(8259)
        for q in range(-305, 290):
            scale = Fraction(10) ** q
            cases = [1, 5, 2**53 - 1, 2**53, 2**53 + 1, 2**63, 10**19 - 1, 10**19]
            cases.extend(rng.randrange(10**i, 10**(i + 1)) for i in range(19))
            # Move a decimal point through a 19-digit significand, keeping
            # the mathematical value constant by adjusting the exponent.
            digits = "9223372036854775809"
            values = [f"{m}e{q:+d}" for m in cases]
            expected = [float(m * scale).hex() for m in cases]
            for k in range(1, len(digits)):
                values.append(f"-{digits[:-k]}.{digits[-k:]}E{q+k:+d}")
                expected.append(float(-int(digits) * scale).hex())
            actual = bloodjson.loads(("[" + ",".join(values) + "]").encode())
            self.assertEqual([v.hex() for v in actual], expected, q)

    def test_decimal_neighbors_of_rounding_boundaries(self):
        # Decimals immediately around a binary midpoint, without an
        # explicit exponent. Include the transition at powers of two.
        for places in range(1, 19):
            for power in range(-3, 64):
                x = math.ldexp(1.0, power)
                for y in (math.nextafter(x, 0), math.nextafter(x, math.inf)):
                    midpoint = (Fraction(x) + Fraction(y)) / 2
                    scaled = int(midpoint * 10**places)
                    if scaled >= 10**19:
                        continue
                    for n in range(scaled - 1, scaled + 3):
                        digits = str(n).zfill(places + 1)
                        raw = digits[:-places] + "." + digits[-places:]
                        expected = float(Fraction(n, 10**places)).hex()
                        self.assertEqual(bloodjson.loads(raw).hex(), expected, raw)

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
