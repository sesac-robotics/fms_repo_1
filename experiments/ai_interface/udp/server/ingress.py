"""Raw UDP datagrams: timing probes, AMO1 test chunks and AMO2 live chunks."""

from time import monotonic_ns

from common.protocol import (
    ALL_VISIONS,
    CLOCK_PROBE,
    CLOCK_PROBE_MAGIC,
    CLOCK_REPLY,
    CLOCK_REPLY_MAGIC,
    PREVIEW_ONLY,
    SERVICES,
    TIMING_ENABLE,
    parse_datagram,
)

from server.interface import (
    ASSEMBLY_SECONDS,
    MAX_ACTIVE,
    PREVIEW_ASSEMBLY_SECONDS,
    Assembly,
)
from server.replies import reply, send_reply


class PacketIngress:
    """Mixin for Receiver: turn one datagram into an assembled frame."""

    def receive(self, address, data, now):
        if data == TIMING_ENABLE:
            if address in self.timing_senders or len(self.timing_senders) < MAX_ACTIVE:
                self.timing_senders[address] = now + 25
            return
        if data.startswith(CLOCK_PROBE_MAGIC) and len(data) == CLOCK_PROBE.size:
            server_receive = monotonic_ns()
            _, client_send = CLOCK_PROBE.unpack(data)
            send_reply(self.sock, address, CLOCK_REPLY.pack(
                CLOCK_REPLY_MAGIC, client_send, server_receive, monotonic_ns(),
            ))
            return
        try:
            chunk = parse_datagram(data)
        except ValueError:
            return
        if chunk.robot_id is not None:
            self.receive_live(address, chunk, now)
            return
        key = (address, chunk.frame_id)
        if chunk.index == 0 and key in self.frame_timings:
            send_reply(self.sock, address, self.frame_timings[key][1])
        if key in self.running:
            return
        if key in self.recent:
            result = self.recent[key][1]
            if chunk.index == 0 and result is not None:
                reply(self.sock, address, result)
            return
        route = chunk.vision_id
        if route not in (ALL_VISIONS, PREVIEW_ONLY) and route not in SERVICES:
            if chunk.index == 0:
                self.partial.pop(key, None)
                self.finish(key, {"ok": False, "error": "unknown_vision_id", "vision_id": chunk.vision_id})
            return
        if key not in self.partial:
            if len(self.partial) + len(self.running) >= MAX_ACTIVE:
                if route != PREVIEW_ONLY:
                    self.finish(key, {"ok": False, "error": "interface_busy"})
                return
            timeout = PREVIEW_ASSEMBLY_SECONDS if route == PREVIEW_ONLY else ASSEMBLY_SECONDS
            self.partial[key] = Assembly(chunk, now, now + timeout)

        assembly = self.partial[key]

        def record_timing(completed_ns):
            self.record_timing(key, now, completed_ns, cache=True)

        try:
            image = assembly.add(chunk)
            if image is None:
                return
            jobs = self.accept_frame(
                chunk.frame_id, route, image, assembly.started_at, record_timing, "UDP image assembled",
            )
        except ValueError as error:
            del self.partial[key]
            if route != PREVIEW_ONLY:
                self.finish(key, {"ok": False, "error": str(error)})
            return
        del self.partial[key]
        if jobs:
            self.running[key] = (route, jobs)
        else:
            self.remember(key, None)
