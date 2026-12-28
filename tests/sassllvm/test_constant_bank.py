"""Constant bank images in the sm_120 dialect and cubin."""
import unittest

from assembler import assemble
from tools.cubin_reader import ELFReader


def section(pragma):
    source = f"""#fn bank() {{
        {pragma}
        EXIT;[7:7:{{}}:5:1]
    }}"""
    return ELFReader(assemble(source)).section(".nv.constant3")


class ConstantBank(unittest.TestCase):
    def test_byte_order(self):
        self.assertIsNone(section(""))
        for image in [b"\x00", bytes.fromhex("0000803f"), bytes(range(256)) * 256]:
            self.assertEqual(section(f"#pragma CONSTANT3(0x{image.hex()})"), image)

    def test_invalid(self):
        for value in ["0x1", "10", "0x01,0x02", "0x" + "00" * 65537,
                      "0x12)\n#pragma CONSTANT3(0x12"]:
            with self.assertRaisesRegex(SyntaxError, "CONSTANT3"):
                section(f"#pragma CONSTANT3({value})")
