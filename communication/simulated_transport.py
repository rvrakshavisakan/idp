"""Simulation-only authenticated summary and message transport."""
from __future__ import annotations

from core.models import Message, TransferAcknowledgement
from communication.routing_exchange import serialize_summary


class SimulatedTransport:
    def exchange_routing_summaries(self, left, right, now: float) -> tuple[bool, bool]:
        left_summary = left.generate_summary(now)
        right_summary = right.generate_summary(now)
        left.summary_bytes_sent += len(serialize_summary(left_summary))
        right.summary_bytes_sent += len(serialize_summary(right_summary))
        accepted_left = left.receive_summary(right.device_id, right_summary, now)
        accepted_right = right.receive_summary(left.device_id, left_summary, now)
        return accepted_left, accepted_right

    def transfer_message(self, sender, receiver, message: Message, now: float) -> TransferAcknowledgement | None:
        if receiver is None:
            return None
        sender.consume_energy(sender.config.radio_tx_energy_mj)
        sender_link = sender.neighbours.neighbours.get(receiver.device_id)
        receiver_link = receiver.neighbours.neighbours.get(sender.device_id)
        if not sender_link or not sender_link.connection_status or not receiver_link or not receiver_link.connection_status:
            return None
        sender_summary_at = sender.peer_summary_at.get(receiver.device_id)
        receiver_summary_at = receiver.peer_summary_at.get(sender.device_id)
        if (sender_summary_at is None or receiver_summary_at is None
                or now - sender_summary_at > sender.config.summary_max_age_s
                or now - receiver_summary_at > receiver.config.summary_max_age_s):
            return None
        receiver.consume_energy(receiver.config.radio_rx_energy_mj)
        accepted, reason = receiver.receive_message(message, now)
        acknowledgement = TransferAcknowledgement(
            message_id=message.message_id,
            sender_device_id=sender.device_id,
            receiver_device_id=receiver.device_id,
            accepted=accepted,
            issued_at=now,
            reason=reason,
        )
        acknowledgement.signature = receiver.verifier.sign(receiver.device_id, acknowledgement.unsigned_dict())
        return acknowledgement
