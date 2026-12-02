"""Real-browser regression: placed ships must not create an 11th ocean row.

Qt WebEngine exercises the same DOM/CSS grid flow as Firefox and Chromium.
This test does not transmit RF and uses an isolated local-practice web server.
"""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
try:
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWidgets import QApplication
    from PySide6.QtWebEngineWidgets import QWebEngineView
    HAS_WEB_ENGINE = True
except ImportError:
    HAS_WEB_ENGINE = False


@unittest.skipUnless(HAS_WEB_ENGINE, "requires PySide6 WebEngine")
class NavalBrowserGridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController, make_server
        self.directory = tempfile.TemporaryDirectory()
        self.home = patch.dict(os.environ, {"RADIO_ARCADE_HOME": self.directory.name})
        self.home.start()
        self.controller = WebController(Settings(callsign="AG7SU", transport="practice"),
                                        settings_path=str(Path(self.directory.name)/"settings.json"))
        self.server = make_server(self.controller, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.window = QWebEngineView()
        self.window.resize(950, 850)
        self.window.show()

    def tearDown(self):
        self.window.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.controller.close()
        self.home.stop()
        self.directory.cleanup()
        self.app.processEvents()

    def js(self, code, timeout_ms=10000):
        done = QEventLoop()
        values = []
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(done.quit)
        timer.start(timeout_ms)
        def arrived(value):
            values.append(value)
            done.quit()
        self.window.page().runJavaScript(code, arrived)
        done.exec()
        self.assertTrue(values, "WebEngine JavaScript evaluation timed out")
        return values[0]

    def load(self):
        done = QEventLoop()
        result = []
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(done.quit)
        timer.start(15000)
        def loaded(ok):
            result.append(ok)
            done.quit()
        self.window.loadFinished.connect(loaded)
        self.window.setUrl(QUrl(f"http://127.0.0.1:{self.server.server_port}/"))
        done.exec()
        self.window.loadFinished.disconnect(loaded)
        self.assertEqual(result, [True])
        self.assertTrue(self.js("typeof renderBattleship === 'function'"))
        # Drain the initial asynchronous /api/state and /api/session calls.
        for _ in range(60):
            if self.js("Boolean(document.querySelector('.battleship-view .battleship-grid'))"):
                return
            done = QEventLoop()
            QTimer.singleShot(80, done.quit)
            done.exec()
        self.fail("Naval setup grid was not rendered")

    def grid(self):
        return json.loads(self.js('''JSON.stringify((()=>{
          const grid=document.querySelector('.battleship-view .battleship-grid');
          if(!grid)return null;
          const cells=[...grid.querySelectorAll('.battleship-cell')];
          const positions=cells.map(cell=>{
            const r=cell.getBoundingClientRect(), style=getComputedStyle(cell);
            return {x:Math.round(r.x),y:Math.round(r.y),row:style.gridRowStart,
                    col:style.gridColumnStart,index:Number(cell.dataset.oceanCell)};
          });
          return {count:cells.length, rows:new Set(positions.map(p=>p.y)).size,
            cols:new Set(positions.map(p=>p.x)).size, overlays:grid.querySelectorAll('.bs-fleet-ship').length,
            explicit:positions.every((p,i)=>p.row===String(Math.floor(i/10)+1)&&
                                           p.col===String(i%10+1)&&p.index===i)};
        })())'''))

    def test_sea_warfare_replacing_ocean_with_ship_keeps_ten_by_ten(self):
        self.controller.engine.create_game("sea-warfare")
        self.load()
        before=self.grid()
        self.assertEqual((before["count"],before["rows"],before["cols"]),(100,10,10))
        self.assertTrue(before["explicit"])
        self.js("document.querySelector('[data-ocean-cell=\"0\"]').click();true")
        after=self.grid()
        self.assertEqual((after["count"],after["rows"],after["cols"]),(100,10,10))
        self.assertEqual(after["overlays"],1)
        self.assertTrue(after["explicit"])

    def test_sea_warfare_undo_and_rotation_keep_grid_and_draft(self):
        self.controller.engine.create_game("sea-warfare")
        self.load()
        self.js("document.querySelector('[data-ocean-cell=\"0\"]').click();true")
        self.assertEqual(self.grid()["overlays"],1)
        self.js("document.querySelector('.bs-undo').click();true")
        self.assertEqual(self.grid()["overlays"],0)
        self.assertEqual(self.grid()["rows"],10)
        self.js("document.querySelector('.bs-rotate').click();true")
        self.assertIn("vertical",self.js("document.querySelector('.bs-rotate').textContent"))
        self.js("document.querySelector('[data-ocean-cell=\"0\"]').click();true")
        self.assertEqual(self.grid()["overlays"],1)
        self.assertTrue(self.grid()["explicit"])
        draft=self.js("localStorage.getItem('ra-bs-draft-'+state.selectedId)")
        self.assertTrue(json.loads(draft)["vertical"])
        # Selecting a ship must never increase the number of ocean buttons.
        self.assertEqual(self.grid()["count"],100)

    def test_classic_battleship_placing_ship_does_not_add_ocean_cells(self):
        self.controller.engine.create_game("battleship-classic")
        self.load()
        self.js("document.querySelector('[data-ocean-cell=\"0\"]').click();true")
        after=self.grid()
        self.assertEqual((after["count"],after["rows"],after["cols"]),(100,10,10))
        self.assertEqual(after["overlays"],1)
        self.assertTrue(after["explicit"])

    def test_sea_warfare_deployed_fleet_stays_ten_by_ten(self):
        sid=self.controller.engine.create_game("sea-warfare")
        ships=[[row*10+col for col in range(length)]
               for row,length in enumerate([5,4,3,3,3,2])]
        self.controller.engine.place_battleship_fleet(sid,ships)
        self.load()
        after=self.grid()
        self.assertEqual((after["count"],after["rows"],after["cols"]),(100,10,10))
        self.assertEqual(after["overlays"],6)
        self.assertTrue(after["explicit"])


if __name__ == "__main__":
    unittest.main()
