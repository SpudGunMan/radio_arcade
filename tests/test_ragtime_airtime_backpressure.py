"""RF-independent retry backpressure: no false attempts while Ragtime queued."""
from types import SimpleNamespace
from unittest.mock import Mock
from radio_arcade.ragtime_integration import RagtimeTransport
from radio_arcade.service import ArcadeService


def test_app_retries_wait_for_ragtime_queued_message():
    link = SimpleNamespace(host_up=True, broadcast_ready=True, seconds_left=60.,
                           unrestricted=False, raw={"budget": {}})
    plugin = SimpleNamespace(ready=True, transport=link)
    transport = RagtimeTransport(plugin)
    store = SimpleNamespace(due_outgoing=Mock(return_value=["due"]))
    service = object.__new__(ArcadeService)
    service.transport, service.store = transport, store

    assert service._due_retry_outgoing() == ["due"]
    store.due_outgoing.assert_called_once_with(target=None)
    store.due_outgoing.reset_mock()

    transport._active = b"in Ragtime queue"
    assert service._due_retry_outgoing() == []
    store.due_outgoing.assert_not_called()
    transport._active = None
    transport._waiting.append(b"waiting locally")
    assert service._due_retry_outgoing() == []
    store.due_outgoing.assert_not_called()
    transport._waiting.clear()

    link.seconds_left = 0
    assert service._due_retry_outgoing() == []
    store.due_outgoing.assert_not_called()
    link.unrestricted = True
    assert service._due_retry_outgoing() == ["due"]
    store.due_outgoing.reset_mock()
    transport._retry_grace_until = 10**12
    assert service._due_retry_outgoing() == []
    store.due_outgoing.assert_not_called()
    transport._retry_grace_until = 0
    link.unrestricted = False
    link.seconds_left = 60
    link.broadcast_ready = False
    assert service._due_retry_outgoing() == []
    store.due_outgoing.assert_not_called()


def test_other_transport_retry_semantics_unchanged():
    service = object.__new__(ArcadeService)
    service.transport = SimpleNamespace()
    service.store = SimpleNamespace(due_outgoing=Mock(return_value=["due"]))
    assert service._due_retry_outgoing() == ["due"]
    service.store.due_outgoing.assert_called_once_with(target=None)
