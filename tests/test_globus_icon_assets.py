"""The approved World Conquest icon must retain alpha in bundled clients.

Pure-standard-library PNG decoder, so the lightweight plugin test environment
needn't install Pillow just to check this small graphic asset.
"""
import struct
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def png_corner_alphas(data):
    assert data.startswith(b'\x89PNG\r\n\x1a\n')
    pos, image = 8, bytearray()
    while pos < len(data):
        length = struct.unpack_from('>I', data, pos)[0]
        name = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += length + 12
        if name == b'IHDR':
            width, height, depth, colour = struct.unpack_from('>IIBB', chunk)
            assert (width, height, depth, colour) == (256, 256, 8, 6)
        elif name == b'IDAT':
            image.extend(chunk)
    raw = zlib.decompress(image)
    stride, offset, previous = width * 4, 0, bytearray(width * 4)
    samples = []
    for y in range(height):
        filtering = raw[offset]
        offset += 1
        row = bytearray(raw[offset:offset + stride])
        offset += stride
        for x in range(stride):
            left = row[x - 4] if x >= 4 else 0
            up = previous[x]
            upperleft = previous[x - 4] if x >= 4 else 0
            if filtering == 1:
                row[x] = (row[x] + left) & 255
            elif filtering == 2:
                row[x] = (row[x] + up) & 255
            elif filtering == 3:
                row[x] = (row[x] + ((left + up) // 2)) & 255
            elif filtering == 4:
                p = left + up - upperleft
                nearest = min((left, up, upperleft), key=lambda v: abs(p - v))
                row[x] = (row[x] + nearest) & 255
            else:
                assert filtering == 0
        if y in (0, 128, 255):
            samples.append((y, row[3], row[-1], row[128 * 4 + 3]))
        previous = row
    return samples


class GlobusIconAssetsTests(unittest.TestCase):
    def test_world_conquest_icon_is_transparent_outside_frame(self):
        source = ROOT / 'radio_arcade/web_assets/world-conquest-globus-icon.png'
        bundle = ROOT / 'integrations/ragtime/radio_arcade/web_assets/world-conquest-globus-icon.png'
        self.assertEqual(source.read_bytes(), bundle.read_bytes())
        top, middle, bottom = png_corner_alphas(source.read_bytes())
        self.assertEqual((top[1], top[2], bottom[1], bottom[2]), (0, 0, 0, 0))
        self.assertEqual(middle[3], 255)


if __name__ == '__main__':
    unittest.main()
