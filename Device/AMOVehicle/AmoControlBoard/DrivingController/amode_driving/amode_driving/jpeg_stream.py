"""Split an MJPEG byte stream into JPEG frames. Free of ROS."""

SOI, EOI = b'\xff\xd8', b'\xff\xd9'


def split_jpegs(buffer: bytearray) -> list[bytes]:
    """Remove and return every complete JPEG at the start of buffer."""
    frames = []
    while True:
        start = buffer.find(SOI)
        if start < 0:
            del buffer[:-1]
            return frames
        end = buffer.find(EOI, start + 2)
        if end < 0:
            del buffer[:start]
            return frames
        frames.append(bytes(buffer[start : end + 2]))
        del buffer[: end + 2]
