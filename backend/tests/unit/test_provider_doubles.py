"""Contract tests that keep the in-memory provider doubles in step with their ports.

A double that stops implementing a port method silently becomes abstract: every
test that constructs it then fails at collection with an opaque ``TypeError``
(the failure mode behind #137, where ``purge`` was added to ``MailboxProvider``
but not to ``InMemoryMailboxProvider``). This pins the contract at unit speed so
a port change fails here first, naming the missing method.
"""
from __future__ import annotations

import pytest

from app.calendar.providers.base import CalendarProvider
from app.mailbox.providers.base import MailboxError, MailboxProvider
from tests.doubles import InMemoryCalendarProvider, InMemoryMailboxProvider

_DOUBLES = (
    (InMemoryCalendarProvider, CalendarProvider),
    (InMemoryMailboxProvider, MailboxProvider),
)


def test_provider_doubles_implement_every_port_method() -> None:
    for double, port in _DOUBLES:
        unimplemented = sorted(getattr(double, "__abstractmethods__", frozenset()))
        assert not unimplemented, (
            f"{double.__name__} does not implement {port.__name__} abstract method(s): {unimplemented}"
        )


def test_mailbox_double_purge_is_idempotent() -> None:
    mailbox = InMemoryMailboxProvider()
    assert mailbox.purge() == 0
    assert mailbox.purge() == 0


def test_mailbox_double_purge_removes_and_counts_messages() -> None:
    mailbox = InMemoryMailboxProvider()
    mailbox.add(message_id="a@detachment.demo")
    mailbox.add(message_id="b@detachment.demo")
    assert mailbox.purge() == 2
    assert mailbox.list_messages() == []


def test_mailbox_double_purge_fails_closed_when_unreachable() -> None:
    mailbox = InMemoryMailboxProvider(reachable=False)
    with pytest.raises(MailboxError) as exc:
        mailbox.purge()
    assert exc.value.status == 502
