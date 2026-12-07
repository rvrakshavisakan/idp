"""Acknowledged, TTL-safe store-carry-forward message handling."""
from __future__ import annotations

import logging
import math
from threading import RLock
from time import time
from uuid import UUID

from core.models import ForwardingDecision, Message, MessageStatus
from communication.simulated_transport import SimulatedTransport
from relay_selection.engine import RelaySelector

log = logging.getLogger(__name__)


class ForwardingEngine:
    def __init__(self, selector: RelaySelector | None = None, transport=None):
        self.selector = selector or RelaySelector()
        self.transport = transport or SimulatedTransport()
        self.transmissions = 0
        self.successful_transmissions = 0
        self.duplicate_transmissions = 0
        self.payload_bytes_transferred = 0
        self._replication_lock = RLock()

    def process_pending(self, node, peers: dict[str, object], now: float | None = None) -> list[dict]:
        now = time() if now is None else now
        expired = node.expire_messages(now)
        events: list[dict] = [{"type": "expired", "message_id": message_id} for message_id in expired]
        pending = sorted(node.messages.values(), key=lambda message: (-message.priority, message.created_at, message.message_id))
        for message in pending:
            if message.status in {MessageStatus.FORWARDED, MessageStatus.DELIVERED, MessageStatus.EXPIRED}:
                continue
            if message.is_expired(now):
                node.expire_messages(now)
                events.append({"type": "expired", "message_id": message.message_id})
                continue
            direct = message.destination_device_id in {record.device_id for record in node.neighbours.connected()}
            if direct:
                success, reason = self._transfer(node, peers.get(message.destination_device_id), message,
                                                 message.destination_device_id, now, destination=True)
                events.append({"type": "delivery" if success else "transfer_failed", "message_id": message.message_id,
                               "next_hop": message.destination_device_id, "reason": reason})
                continue
            epidemic = getattr(self.selector, "strategy", None) == "epidemic"
            max_relays = max(1, len(node.neighbours.connected())) if epidemic else 1
            decision = self.selector.select(node, message, peers, now, allow_multiple=epidemic, max_relays=max_relays)
            if not decision.selected_device_ids:
                message.status = MessageStatus.WAITING_FOR_RELAY
                log.info("node=%s message=%s waiting for relay: %s", node.device_id, message.message_id, decision.selection_reason)
                events.append({"type": "waiting", "message_id": message.message_id,
                               "decision": decision.to_dict(), "reason": decision.selection_reason})
                continue
            for relay_id in decision.selected_device_ids:
                current = node.messages.get(message.message_id)
                if current is None:
                    break
                current.status = MessageStatus.FORWARDING
                success, reason = self._transfer(node, peers.get(relay_id), current, relay_id, now, destination=False)
                if not success and current.message_id in node.messages:
                    current.status = MessageStatus.WAITING_FOR_RELAY
                if success:
                    log.info("node=%s message=%s selected relay=%s reason=%s", node.device_id, message.message_id, relay_id, decision.selection_reason)
                events.append({"type": "forwarded" if success else "transfer_failed", "message_id": message.message_id,
                               "next_hop": relay_id, "decision": decision.to_dict(), "reason": reason})
        return events

    def _transfer(self, sender, receiver, message: Message, receiver_id: str, now: float, *, destination: bool) -> tuple[bool, str]:
        # Serialize replica-budget changes so concurrent contacts cannot spend the same copy twice.
        with self._replication_lock:
            return self._transfer_locked(sender, receiver, message, receiver_id, now, destination=destination)

    def _transfer_locked(self, sender, receiver, message: Message, receiver_id: str, now: float, *, destination: bool) -> tuple[bool, str]:
        self.transmissions += 1
        record = sender.neighbours.neighbours.get(receiver_id)
        if receiver is None or record is None or not record.connection_status:
            self._feedback(sender, receiver_id, 0.0)
            return False, "peer is not currently reachable"
        if message.is_expired(now):
            sender.expire_messages(now)
            return False, "message expired before transfer"
        if message.message_id in receiver.messages or message.message_id in receiver.delivered_messages:
            self.duplicate_transmissions += 1
            self._feedback(sender, receiver_id, 0.0)
            return False, "receiver already has message"
        if receiver_id in message.path or len(message.path) - 1 >= sender.config.max_hops:
            self._feedback(sender, receiver_id, 0.0)
            return False, "forwarding loop or hop limit"
        if message.replica_budget > 1:
            receiver_budget = message.replica_budget // 2
            sender_budget = message.replica_budget - receiver_budget
        else:
            receiver_budget, sender_budget = 1, 0
        copy = message.copy_for(receiver_id, receiver_budget, now)
        ack = self.transport.transfer_message(sender, receiver, copy, now)
        if ack is None:
            self._feedback(sender, receiver_id, 0.0)
            return False, "authenticated connection or acknowledgement unavailable"
        if (ack.message_id != message.message_id or ack.sender_device_id != sender.device_id
                or ack.receiver_device_id != receiver_id or ack.acknowledgement_id in sender._received_acknowledgements
                or type(ack.accepted) is not bool
                or not isinstance(ack.signature, str)
                or not isinstance(ack.issued_at, (int, float)) or not math.isfinite(ack.issued_at)
                or ack.issued_at > now + sender.config.summary_future_skew_s
                or now - ack.issued_at > sender.config.summary_max_age_s
                or not sender.verifier.verify(receiver_id, ack.unsigned_dict(), ack.signature)):
            self._feedback(sender, receiver_id, 0.0)
            return False, "acknowledgement validation failed"
        try:
            UUID(ack.acknowledgement_id)
        except (ValueError, TypeError, AttributeError):
            self._feedback(sender, receiver_id, 0.0)
            return False, "acknowledgement ID is invalid"
        sender._received_acknowledgements.add(ack.acknowledgement_id)
        if not ack.accepted:
            self._feedback(sender, receiver_id, 0.0)
            return False, ack.reason
        # Only a validated acceptance acknowledgement changes replica ownership.
        self._feedback(sender, receiver_id, 1.0)
        self.successful_transmissions += 1
        self.payload_bytes_transferred += len(message.payload)
        sender.peer_message_ids.setdefault(receiver_id, set()).add(message.message_id)
        receiver.peer_message_ids.setdefault(sender.device_id, set()).add(message.message_id)
        if destination or receiver_id == message.destination_device_id:
            message.status = MessageStatus.DELIVERED
            message.path = copy.path
            message.delivered_at = now
            sender.remove_message(message.message_id, MessageStatus.DELIVERED)
            sender.delivered_messages[message.message_id] = message
            return True, "authenticated delivery acknowledgement"
        if sender_budget == 0:
            sender.remove_message(message.message_id, MessageStatus.FORWARDED)
            return True, "forwarding acknowledgement; single copy moved"
        message.replica_budget = sender_budget
        message.status = MessageStatus.STORED
        return True, f"forwarding acknowledgement; replica budget split {sender_budget}/{receiver_budget}"

    @staticmethod
    def _feedback(node, peer_id: str, outcome: float) -> None:
        alpha = node.config.reliability_alpha
        old = node.forwarding_reliability.get(peer_id, 0.5)
        node.forwarding_reliability[peer_id] = (1.0 - alpha) * old + alpha * outcome
        record = node.neighbours.neighbours.get(peer_id)
        if record:
            record.connection_success_rate = node.forwarding_reliability[peer_id]
