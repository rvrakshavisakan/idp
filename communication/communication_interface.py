"""Replaceable transport contracts for summary and message exchange."""
from __future__ import annotations

from typing import Protocol

from core.models import Message, TransferAcknowledgement


class CommunicationInterface(Protocol):
    def exchange_routing_summaries(self, left, right, now: float) -> tuple[bool, bool]: ...
    def transfer_message(self, sender, receiver, message: Message, now: float) -> TransferAcknowledgement | None: ...
