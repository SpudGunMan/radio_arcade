"""The desktop matching dialog displays unique, available stations and independent reply interests."""
from pathlib import Path
import os
import tempfile
import time
import unittest

from radio_arcade.discovery import Availability, Hand, encode_hand, game_bits, response_channel
from radio_arcade.service import ArcadeService
from radio_arcade.settings import Settings
from radio_arcade.store import SessionStore
try:
    from tests.test_discovery import FakeHandLink
except ImportError:
    from test_discovery import FakeHandLink

try:
    from PySide6.QtWidgets import QApplication
    HAS_QT=True
except ImportError:
    HAS_QT=False


@unittest.skipUnless(HAS_QT,"requires desktop extra")
class DiscoveryDesktopTests(unittest.TestCase):
    def test_matching_shows_available_players_and_retains_selection(self):
        from radio_arcade.desktop import ArcadeWindow
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            mesh={}
            link=FakeHandLink(mesh,"AG7SU");link.incoming=[];mesh["AG7SU"]=link
            service=ArcadeService("AG7SU",link,SessionStore(Path(folder)/"engine"),
                                  discovery_auto_reply=False,discovery_legacy_cq=False)
            window=ArcadeWindow(Settings(callsign="AG7SU",transport="broadcast"))
            window.resize(1366,900);window.show();window._service_ready(service)
            try:
                service.call_cq("nim")
                number=link.round
                game_id=service.registry.by_key("nim").game_id
                def deliver(call,status):
                    word=encode_hand(Hand(call,status,game_bits([game_id]),-10,1))
                    service._hand_event("heard",dict(round=number,channel=response_channel(call,number,40),
                                  channels=40,payload=word,snr=-7.2))
                    for _ in range(3):app.processEvents()
                    window._refresh_cq()
                    app.processEvents()
                deliver("N0AAA",Availability.LOOKING)
                self.assertEqual(window.cq_list.count(),1)
                item=window.cq_list.item(0)
                self.assertEqual(item.data(256)["callsign"],"N0AAA")
                window.cq_list.setCurrentItem(item)
                window._refresh_cq();app.processEvents()
                self.assertIs(window.cq_list.currentItem(),item)
                deliver("N0BBB",Availability.BUSY)
                self.assertEqual(window.cq_list.count(),1)
                deliver("N0AAA",Availability.LOOKING)
                self.assertEqual(window.cq_list.count(),1)
                service.set_match_preferences(["nim"])
                service.set_match_availability(True)
                window.cq_choice.setCurrentIndex(window.cq_choice.findData("tic-tac-toe"))
                self.assertEqual(service.discovery_games,["nim"])
                self.assertTrue(service.discovery_auto_reply)
            finally:
                window.close();service.close();app.processEvents()
