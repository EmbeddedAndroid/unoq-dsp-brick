# SPDX-License-Identifier: Apache-2.0
"""Reads a music file with the FFmpeg libraries of the App Lab image: 48000 a second, two channels, 16 bit.

    python3 decode.py FILE OUT [SECONDS_MAX]

A process of its own: the file comes from anywhere, and a crash or a file without an end must not stop the music.
"""

import ctypes
import sys
from ctypes import POINTER, byref, c_char_p, c_int, c_int64, c_void_p

RATE = 48000
AUDIO, S16, AGAIN, EOF = 1, 1, -11, -0x20464F45
# Places in the structures of FFmpeg 7, the only version that open_libraries() accepts
STREAMS, STREAM_PARAMETERS, PACKET_STREAM = 48, 16, 36
LAYOUT, SAMPLE_RATE, FRAME_COUNT, FRAME_FORMAT = 128, 152, 112, 116


class Unreadable(Exception):
    """The text is for the user."""


def open_libraries():
    try:
        util, codec, form, swr = (ctypes.CDLL(name) for name in ("libavutil.so.59", "libavcodec.so.61", "libavformat.so.61", "libswresample.so.5"))
    except OSError:
        raise Unreadable("This version of App Lab cannot read music files.") from None
    for lib, name, result, *args in (
        (util, "av_frame_alloc", c_void_p), (util, "av_dict_set", c_int, POINTER(c_void_p), c_char_p, c_char_p, c_int),
        (util, "av_sample_fmt_is_planar", c_int, c_int), (util, "av_opt_get_int", c_int, c_void_p, c_char_p, c_int, POINTER(c_int64)),
        (util, "av_opt_get_chlayout", c_int, c_void_p, c_char_p, c_int, c_void_p), (util, "av_get_bytes_per_sample", c_int, c_int), (util, "av_channel_layout_default", None, c_void_p, c_int),
        (codec, "av_packet_alloc", c_void_p), (codec, "av_packet_unref", None, c_void_p),
        (codec, "avcodec_alloc_context3", c_void_p, c_void_p), (codec, "avcodec_parameters_to_context", c_int, c_void_p, c_void_p),
        (codec, "avcodec_open2", c_int, c_void_p, c_void_p, c_void_p), (codec, "avcodec_send_packet", c_int, c_void_p, c_void_p),
        (codec, "avcodec_receive_frame", c_int, c_void_p, c_void_p),
        (form, "avformat_open_input", c_int, POINTER(c_void_p), c_char_p, c_void_p, POINTER(c_void_p)),
        (form, "avformat_find_stream_info", c_int, c_void_p, c_void_p),
        (form, "av_find_best_stream", c_int, c_void_p, c_int, c_int, c_int, POINTER(c_void_p), c_int),
        (form, "av_read_frame", c_int, c_void_p, c_void_p),
        (swr, "swr_alloc_set_opts2", c_int, POINTER(c_void_p), c_void_p, c_int, c_int, c_void_p, c_int, c_int, c_int, c_void_p),
        (swr, "swr_init", c_int, c_void_p), (swr, "swr_get_out_samples", c_int, c_void_p, c_int),
        (swr, "swr_convert", c_int, c_void_p, c_void_p, c_int, c_void_p, c_int),
    ):
        function = getattr(lib, name)
        function.restype, function.argtypes = result, args
    util.av_log_set_level(-8)
    return util, codec, form, swr


def _at(kind, address, offset):
    return kind.from_address(address + offset).value


def decode(path, seconds_max=900):
    """Yields pieces of the sound as bytes."""
    util, codec, form, swr = open_libraries()
    file, decoder, convert, options = c_void_p(), c_void_p(), c_void_p(), c_void_p()
    # Only music files. FFmpeg also knows playlists, and those can name any other file of the board.
    util.av_dict_set(byref(options), b"format_whitelist", b"mp3,wav,w64,flac,ogg,aac,mov,mp4,m4a,3gp,3g2,mj2", 0)
    util.av_dict_set(byref(options), b"protocol_whitelist", b"file", 0)
    if form.avformat_open_input(byref(file), b"file:" + str(path).encode(), None, byref(options)) < 0 or form.avformat_find_stream_info(file, None) < 0:
        raise Unreadable("This file is not a supported audio format.")
    index = form.av_find_best_stream(file, AUDIO, -1, -1, byref(decoder), 0)
    if index < 0 or not decoder:
        raise Unreadable("This file contains no audio, or it is copy-protected.")
    stream = _at(c_void_p, _at(c_void_p, file.value, STREAMS), 8 * index)
    parameters = _at(c_void_p, stream, STREAM_PARAMETERS)
    channels, rate = _at(c_int, parameters, LAYOUT + 4), _at(c_int, parameters, SAMPLE_RATE)
    if not 1 <= channels <= 8 or not 8000 <= rate <= 384000:
        raise Unreadable(f"This file has {channels} channels and {rate} samples per second, which the mixer does not support.")
    context = c_void_p(codec.avcodec_alloc_context3(decoder))
    if codec.avcodec_parameters_to_context(context, parameters) < 0 or codec.avcodec_open2(context, decoder, None) < 0:
        raise Unreadable("The audio in this file cannot be decoded.")
    layout = ctypes.create_string_buffer(24)
    util.av_channel_layout_default(layout, 2)
    packet, frame = c_void_p(codec.av_packet_alloc()), c_void_p(util.av_frame_alloc())
    room, buffer, left, broken = 0, None, int(seconds_max * RATE), 0

    def samples(pointer, count):
        nonlocal room, buffer
        need = swr.swr_get_out_samples(convert, count)
        if need < 0:
            raise Unreadable("The audio in this file cannot be converted.")
        need += 64
        if need > room:
            room, buffer = need, ctypes.create_string_buffer(need * 4)
        got = swr.swr_convert(convert, byref(c_void_p(ctypes.addressof(buffer))), room, pointer, count)
        return buffer.raw[: max(got, 0) * 4]

    def pace():
        """Samples a second, as the decoder sees it now"""
        value = c_int64()
        return value.value if util.av_opt_get_int(context, b"ar", 0, byref(value)) >= 0 else 0

    def wide():
        """Channels, as the decoder sees them now"""
        value = ctypes.create_string_buffer(24)
        return _at(c_int, ctypes.addressof(value), 4) if util.av_opt_get_chlayout(context, b"ch_layout", 0, value) >= 0 else 0

    ended = False
    while not ended and left > 0:
        ended = form.av_read_frame(file, packet) < 0
        if not ended and _at(c_int, packet.value, PACKET_STREAM) != index:
            codec.av_packet_unref(packet)
            continue
        if codec.avcodec_send_packet(context, None if ended else packet) < 0 and not ended:
            broken += 1  # a damaged piece in the middle is common, a file of nothing else is no music
            if broken > 200:
                raise Unreadable("This file is damaged.")
        codec.av_packet_unref(packet)
        while left > 0 and codec.avcodec_receive_frame(context, frame) == 0:
            kind, count, planes = _at(c_int, frame.value, FRAME_FORMAT), _at(c_int, frame.value, FRAME_COUNT), _at(c_void_p, frame.value, 96)
            if not convert:
                # The first frame knows the format, the file may not say it, or say it wrong.
                first, rate = kind, pace() or rate
                channels = wide() or channels
                if not 1 <= channels <= 8 or not 8000 <= rate <= 384000:
                    raise Unreadable(f"This file has {channels} channels and {rate} samples per second, which the mixer does not support.")
                source = ctypes.create_string_buffer(ctypes.string_at(parameters + LAYOUT, 24), 24)
                if _at(c_int, parameters, LAYOUT) == 0 or _at(c_int, parameters, LAYOUT + 4) != channels:  # the order of the channels is not known
                    util.av_channel_layout_default(source, channels)
                if swr.swr_alloc_set_opts2(byref(convert), layout, S16, RATE, source, kind, rate, 0, None) < 0 or swr.swr_init(convert) < 0:
                    raise Unreadable("The audio in this file cannot be converted.")
            # A file can change its format on the way. Then the converter would read where nothing is.
            apart = util.av_sample_fmt_is_planar(kind)
            enough = count * util.av_get_bytes_per_sample(kind) * (1 if apart else channels)
            if kind != first or not planes or (wide() or channels) != channels or (pace() or rate) != rate or _at(c_int, frame.value, 64) < enough \
                    or not all(_at(c_void_p, planes, 8 * i) for i in range(channels if apart else 1)):
                raise Unreadable("The audio format changes in the middle of this file, which the mixer does not support.")
            data = samples(planes, count)[: left * 4]
            left -= len(data) // 4
            yield data
    if not convert:
        raise Unreadable("This file contains no audio.")
    yield samples(None, 0)[: left * 4]


def main(path, out, seconds_max="900"):
    with open(out, "wb") as file:
        for piece in decode(path, float(seconds_max)):
            file.write(piece)
            file.flush()  # somebody plays the start of it already


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Unreadable as error:
        print(error, file=sys.stderr)
        sys.exit(3)
