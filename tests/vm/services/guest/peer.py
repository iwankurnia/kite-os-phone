#!/usr/bin/python3
"""Somebody else's Bluetooth device, for the phone in the test: Google's Bumble as the stack, on a controller of its own from
BlueZ's emulator (btvirt), which carries what the two say to each other. peer.py phone|headphones NAME

phone        shows a code when it is paired, takes files (kept in /run/kite-test/received) and sends some
headphones   ask nothing, have no screen, play what they get (SBC over A2DP); counted, not heard

What happens stands in /run/kite-test/peer-ROLE.log, a line each. Orders, a line each, to the socket beside it:
  off | on            out of reach, and back
  hidden | shown      not found by others any more, but still there
  no | yes            answers questions with no
  slow | quick        takes files slowly
  pair ADDRESS        asks the phone to pair
  send ADDRESS FILE   as "Share, Bluetooth" on the other phone does"""
import asyncio
import os
import struct
import sys
import time

sys.path.insert(0, os.environ.get("BUMBLE", "/usr/share/kite-test/bumble"))
from bumble import a2dp, avdtp, core, hci, pairing, rfcomm, sdp  # noqa: E402
from bumble.device import Device, DeviceConfiguration  # noqa: E402
from bumble.transport import open_transport  # noqa: E402

PLACE = os.environ.get("KITE_TEST_RUN", "/run/kite-test")
SERVER = os.environ.get("BTVIRT", "/tmp/bt-server-bredrle")
PUSH = core.UUID.from_16_bits(0x1105, "OBEX Object Push")
CONNECT, DISCONNECT, PUT, FINAL, ABORT = 0x80, 0x81, 0x02, 0x80, 0xFF
GO_ON, DONE, FORBIDDEN = 0x90, 0xA0, 0xC3
NAME, LENGTH, BODY, END = 0x01, 0xC3, 0x48, 0x49
CHANNEL = 12


def headers(data):
    """OBEX headers -> [(id, value)]"""
    out = []
    while data:
        kind = data[0]
        if kind >> 6 in (0, 1):
            size = struct.unpack(">H", data[1:3])[0]
            out.append((kind, data[3:size]))
        else:
            size = 2 if kind >> 6 == 2 else 5
            out.append((kind, int.from_bytes(data[1:size], "big")))
        data = data[max(1, size):]
    return out


def header(kind, value):
    if kind == LENGTH:
        return bytes([kind]) + struct.pack(">I", value)
    return bytes([kind]) + struct.pack(">H", len(value) + 3) + value


def packet(code, body=b""):
    return bytes([code]) + struct.pack(">H", len(body) + 3) + body


class Packets:
    """Whole OBEX packets out of what comes over the wire in pieces."""

    def __init__(self, dlc):
        self.dlc, self.data, self.whole = dlc, b"", asyncio.Queue()
        dlc.sink = self.more
        dlc.on("close", lambda: self.whole.put_nowait(None))

    def more(self, data):
        self.data += data
        while len(self.data) >= 3 and len(self.data) >= struct.unpack(">H", self.data[1:3])[0]:
            size = struct.unpack(">H", self.data[1:3])[0]
            self.whole.put_nowait(self.data[:size])
            self.data = self.data[size:]

    async def next(self):
        one = await self.whole.get()
        if one is None:
            raise ConnectionError("the other side has gone")
        return one


class Asked(pairing.PairingDelegate):
    def __init__(self, peer):
        screen = peer.role == "phone"
        super().__init__(self.DISPLAY_OUTPUT_AND_YES_NO_INPUT if screen else self.NO_OUTPUT_NO_INPUT)
        self.peer = peer

    async def accept(self):
        self.peer.say("asked to pair")
        return self.peer.willing

    async def confirm(self, auto=False):
        self.peer.say("asked to agree")
        return self.peer.willing

    async def compare_numbers(self, number, digits):
        self.peer.say("shows %0*d" % (digits, number))
        await asyncio.sleep(1)
        return self.peer.willing


class Peer:
    def __init__(self, role, name):
        self.role, self.name = role, name
        self.willing, self.slow = True, 0.0
        self.log = open(os.path.join(PLACE, "peer-%s.log" % role), "a", encoding="utf-8")
        self.frames, self.said = 0, 0.0

    def say(self, words):
        self.log.write(words + "\n")
        self.log.flush()
        print(words, flush=True)

    async def run(self):
        transport = await open_transport("unix:" + SERVER)
        headphones = self.role == "headphones"
        config = DeviceConfiguration(name=self.name, class_of_device=0x240418 if headphones else 0x5A020C, classic_enabled=True,
                                     le_enabled=False)
        self.device = device = Device.from_config_with_hci(config, transport.source, transport.sink)
        # (headphones have no way to protect against somebody in the middle, and do not ask for it)
        device.pairing_config_factory = lambda _connection: pairing.PairingConfig(mitm=not headphones, delegate=Asked(self))
        if headphones:
            device.sdp_service_records = {0x00010001: a2dp.make_audio_sink_service_sdp_records(0x00010001)}
        else:
            record = rfcomm.make_service_sdp_records(0x00010002, CHANNEL, PUSH)
            layers = next(a for a in record if a.id == sdp.SDP_PROTOCOL_DESCRIPTOR_LIST_ATTRIBUTE_ID)
            layers.value.value.append(sdp.DataElement.sequence([sdp.DataElement.uuid(core.UUID.from_16_bits(0x0008))]))
            record += [
                sdp.ServiceAttribute(sdp.SDP_BLUETOOTH_PROFILE_DESCRIPTOR_LIST_ATTRIBUTE_ID, sdp.DataElement.sequence([
                    sdp.DataElement.sequence([sdp.DataElement.uuid(PUSH), sdp.DataElement.unsigned_integer_16(0x0100)])])),
                sdp.ServiceAttribute(0x0303, sdp.DataElement.sequence([sdp.DataElement.unsigned_integer_8(0xFF)]))]
            device.sdp_service_records = {0x00010002: record}
            rfcomm.Server(device).listen(lambda dlc: asyncio.ensure_future(self.receive(dlc)), CHANNEL)
        device.on("connection", self.connected)
        await device.power_on()
        if headphones:
            avdtp.Listener.for_device(device).on("connection", self.listens)
        await device.set_discoverable(True)
        await device.set_connectable(True)
        self.say("here: %s" % device.public_address)
        path = os.path.join(PLACE, "peer-%s.sock" % self.role)
        if os.path.exists(path):
            os.unlink(path)
        async with await asyncio.start_unix_server(self.orders, path) as server:
            await server.serve_forever()

    def connected(self, connection):
        self.say("connected")
        connection.on("disconnection", lambda _reason: self.say("disconnected"))
        connection.on("pairing_failure", lambda reason: self.say("not paired: %s" % reason))
        connection.on("connection_encryption_change", lambda: self.say("encrypted" if connection.is_encrypted else "in clear"))
        connection.on("classic_pairing", lambda: self.say("paired"))
        connection.on("classic_pairing_failure", lambda status: self.say("not paired: %s" % status))

    # -- headphones
    def listens(self, server):
        self.say("sound connected")
        sbc = a2dp.SbcMediaCodecInformation
        sink = server.add_sink(avdtp.MediaCodecCapabilities(
            media_type=avdtp.AVDTP_AUDIO_MEDIA_TYPE, media_codec_type=a2dp.A2DP_SBC_CODEC_TYPE,
            media_codec_information=sbc(
                sampling_frequency=sbc.SamplingFrequency.SF_48000 | sbc.SamplingFrequency.SF_44100,
                channel_mode=sbc.ChannelMode.MONO | sbc.ChannelMode.DUAL_CHANNEL | sbc.ChannelMode.STEREO | sbc.ChannelMode.JOINT_STEREO,
                block_length=sbc.BlockLength.BL_4 | sbc.BlockLength.BL_8 | sbc.BlockLength.BL_12 | sbc.BlockLength.BL_16,
                subbands=sbc.Subbands.S_4 | sbc.Subbands.S_8,
                allocation_method=sbc.AllocationMethod.LOUDNESS | sbc.AllocationMethod.SNR, minimum_bitpool_value=2, maximum_bitpool_value=53)))
        sink.on("rtp_packet", self.heard)

    def heard(self, one):
        self.frames += one.payload[0] & 0x0F
        if time.monotonic() - self.said > 1:
            self.said = time.monotonic()
            self.say("heard %d frames" % self.frames)

    # -- files
    async def receive(self, dlc):
        wire, name, data, size = Packets(dlc), "file", b"", None
        try:
            while True:
                one = await wire.next()
                code = one[0]
                if code == CONNECT:
                    dlc.write(packet(DONE, bytes([0x10, 0]) + struct.pack(">H", 0x1000)))
                elif code & 0x7F == PUT:
                    for kind, value in headers(one[3:]):
                        if kind == NAME:
                            name = value.decode("utf-16-be").rstrip("\0")
                        elif kind == LENGTH:
                            size = value
                        elif kind in (BODY, END):
                            data += value
                    if not self.willing:
                        self.say("refused %s" % name)
                        dlc.write(packet(FORBIDDEN))
                        data = b""
                        continue
                    if self.slow:
                        await asyncio.sleep(self.slow)
                    if code & FINAL:
                        os.makedirs(PLACE + "/received", exist_ok=True)
                        with open(os.path.join(PLACE, "received", os.path.basename(name)), "wb") as f:
                            f.write(data)
                        self.say("received %s, %d of %s" % (name, len(data), size))
                        data = b""
                    dlc.write(packet(DONE if code & FINAL else GO_ON))
                else:                           # the end, or given up
                    if code == ABORT:
                        self.say("given up at %d" % len(data))
                    dlc.write(packet(DONE))
        except ConnectionError:
            if data:
                self.say("cut off at %d" % len(data))

    async def connection(self, address):
        there = self.device.find_connection_by_bd_addr(hci.Address(address, hci.Address.PUBLIC_DEVICE_ADDRESS), transport=core.PhysicalTransport.BR_EDR)
        return there or await self.device.connect(address, transport=core.PhysicalTransport.BR_EDR)

    async def pair(self, address):
        connection = await self.connection(address)
        await connection.authenticate()
        await connection.encrypt()
        self.say("paired with it")

    async def send(self, address, path):
        connection = await self.connection(address)
        channel = await rfcomm.find_rfcomm_channel_with_uuid(connection, PUSH)
        if not channel:
            self.say("it takes no files")
            return
        if not connection.is_encrypted:
            await connection.authenticate()
            await connection.encrypt()
        mux = await rfcomm.Client(connection).start()
        dlc = await mux.open_dlc(channel)
        wire = Packets(dlc)
        dlc.write(packet(CONNECT, bytes([0x10, 0]) + struct.pack(">H", 0x1000)))
        answer = await wire.next()
        room = min(struct.unpack(">H", answer[5:7])[0], 0x1000) - 64
        with open(path, "rb") as f:
            data = f.read()
        head = header(NAME, os.path.basename(path).encode("utf-16-be") + b"\0\0") + header(LENGTH, len(data))
        while True:
            piece, data = data[:room - len(head)], data[room - len(head):]
            dlc.write(packet(PUT | (0 if data else FINAL), head + header(BODY if data else END, piece)))
            head, answer = b"", await wire.next()
            if answer[0] != (GO_ON if data else DONE):
                self.say("not taken: %#x" % answer[0])
                break
            if not data:
                self.say("sent %s" % os.path.basename(path))
                break
        dlc.write(packet(DISCONNECT))
        await asyncio.sleep(1)
        await mux.disconnect()

    # -- orders
    async def orders(self, reader, writer):
        line = (await reader.readline()).decode().strip()
        word, _, rest = line.partition(" ")
        try:
            if word in ("off", "on"):
                if word == "off":
                    for connection in list(self.device.connections.values()):
                        await connection.disconnect()
                await self.device.set_discoverable(word == "on")
                await self.device.set_connectable(word == "on")
            elif word in ("hidden", "shown"):
                await self.device.set_discoverable(word == "shown")
            elif word in ("no", "yes"):
                self.willing = word == "yes"
            elif word in ("slow", "quick"):
                self.slow = .3 if word == "slow" else 0.0
            elif word == "pair":
                await self.pair(rest)
            elif word == "send":
                await self.send(*rest.split(" ", 1))
            else:
                raise ValueError(line)
            writer.write(b"done\n")
        except Exception as e:                  # noqa: BLE001 - the test reads it
            self.say("%s: %s: %s" % (line, type(e).__name__, e))
            writer.write(("%s: %s\n" % (type(e).__name__, e)).encode())
        await writer.drain()
        writer.close()


asyncio.run(Peer(sys.argv[1], sys.argv[2]).run())
