"""World Conquest interactive UI and responsive command desk regressions."""
import importlib.util
import json
import os
import subprocess
import unittest
from unittest.mock import patch

from radio_arcade.games.world_conquest import WorldConquestGame


class BrowserMapTests(unittest.TestCase):
    def test_browser_renders_all_coastlines_and_commits_compact_action(self):
        game=WorldConquestGame()
        with patch("radio_arcade.games.world_conquest.randbits",return_value=0x12345678):
            state=game.new_state(("AG7SU","N0AAA"))
        view=game.view_model(state,("AG7SU","N0AAA"))
        script=r"""
const fs=require('fs'),view=JSON.parse(fs.readFileSync(0,'utf8'));
const source=fs.readFileSync('radio_arcade/web_assets/app.js','utf8');
const start=source.indexOf('function renderWorldConquest(');
const end=source.indexOf('\nfunction compileWayfarer(',start);
if(start<0||end<0)throw Error('World Conquest renderer missing');
function node(tag,cls='',text=''){
 return {tag,className:cls,textContent:text,children:[],style:{},attrs:{},events:{},disabled:false,
   append(...items){this.children.push(...items);return this},
   replaceChildren(...items){this.children=[...items]},
   insertBefore(value,next){const index=this.children.indexOf(next);if(index<0)throw Error('missing sibling');this.children.splice(index,0,value)},
   setAttribute(k,v){this.attrs[k]=v},
   addEventListener(name,fn){this.events[name]=fn}
 };
}
const svgElement=(tag,attrs={})=>{const v=node(tag);v.attrs=attrs;return v;};
const state={worldPlan:null,snapshot:{callsign:'AG7SU',transport:'broadcast',tx_enabled:true}};
const sent=[];
const render=new Function('node','svgElement','state','canAct','submitAction','notify',
  source.slice(start,end)+';return renderWorldConquest;')(
  node,svgElement,state,()=>true,action=>sent.push(action),()=>{});
const session={id:'risk-test',revision:0,status:'active',current_player:'AG7SU'};
const host=node('div');
const visit=o=>[o,...o.children.flatMap(visit)];
render(session,view,host);
let all=visit(host);
const groups=all.filter(x=>String(x.attrs.class||'').startsWith('world-territory'));
const mapPolygons=all.filter(x=>x.tag==='polygon');
if(groups.length!==42)throw Error('Expected one keyboard focus per territory');
if(mapPolygons.length<=100)throw Error('Did not render coastlines/islands');
const labels=all.map(x=>x.textContent||'').join('|');
if(!labels.includes('MUSTER ARMIES')||!labels.includes('Commit reinforcements'))throw Error('Top command desk missing');
const own=view.regions.find(x=>x.owner===view.turn_seat);
let target=groups.find(g=>g.attrs['aria-label'].startsWith(own.name+','));
target.events.click();
all=visit(host);
if(state.worldPlan.selected!==own.id)throw Error('First click did not select');
const allocated=state.worldPlan.allocations[own.id];
const current=all.find(g=>g.attrs['aria-label']?.startsWith(own.name+',')&&String(g.attrs.class||'').startsWith('world-territory'));
current.events.click();
if(state.worldPlan.selected!==null)throw Error('Second click did not deselect');
if(state.worldPlan.allocations[own.id]!==allocated)throw Error('Deselect changed draft');
all=visit(host);
const badge=all.find(g=>g.attrs.class==='world-army-badge'&&g.attrs['aria-label']?.startsWith(own.name+','));
badge.events.click();
if(state.worldPlan.selected!==own.id)throw Error('Badge did not select');
all=visit(host);
const badgeAgain=all.find(g=>g.attrs.class==='world-army-badge'&&g.attrs['aria-label']?.startsWith(own.name+','));
const beforeBadge=state.worldPlan.allocations[own.id];
badgeAgain.events.click();
if(state.worldPlan.selected!==null)throw Error('Badge did not deselect');
if(state.worldPlan.allocations[own.id]!==beforeBadge)throw Error('Badge deselect modified draft');
all=visit(host);
all.find(g=>g.attrs['aria-label']?.startsWith(own.name+',')&&String(g.attrs.class||'').startsWith('world-territory')).events.click();
all=visit(host);
if(sent.length)throw Error('Local region inspection transmitted RF');
const partial=all.find(x=>x.tag==='button'&&x.textContent.includes('Place these armies now'));
if(!partial||partial.disabled)throw Error('Incremental reinforcement control missing');
partial.onclick();
if(sent.length!==1||sent[0][0]!==0x12||sent[0][1]!==own.id||sent[0][2]!==state.worldPlan.allocations[own.id])
  throw Error('Wrong incremental reinforcement action');
sent.length=0;
const add=all.find(x=>x.tag==='button'&&x.textContent.includes('Add the rest'));
if(!add||add.disabled)throw Error('Could not allocate reinforcements');
add.onclick();
all=visit(host);
const commit=all.find(x=>x.tag==='button'&&x.textContent.includes('Commit reinforcements'));
if(!commit||commit.disabled)throw Error('Commit action not enabled after allocation');
commit.onclick();
if(sent.length!==1||sent[0][0]!==0x10||sent[0][1]!==own.id)throw Error('Wire action changed');
let initialMap=visit(host).find(x=>x.tag==='svg'&&x.attrs.class==='world-map');
const originalViewBox=initialMap.attrs.viewBox;
let zoom=visit(host).find(x=>x.attrs['aria-label']==='＋ Zoom in');
if(!zoom||zoom.disabled)throw Error('Missing accessible map zoom controls');
zoom.onclick();
let changedMap=visit(host).find(x=>x.tag==='svg'&&x.attrs.class==='world-map');
if(changedMap.attrs.viewBox===originalViewBox)throw Error('Map did not zoom');
let pan=visit(host).find(x=>x.attrs['aria-label']==='Pan east');
pan.onclick();
let pannedMap=visit(host).find(x=>x.tag==='svg'&&x.attrs.class==='world-map');
if(pannedMap.attrs.viewBox===changedMap.attrs.viewBox)throw Error('Map did not pan');
if(sent.length!==1)throw Error('Purely local pan/zoom caused RF');
let fit=visit(host).find(x=>x.attrs['aria-label']==='Fit whole map');fit.onclick();
if(visit(host).find(x=>x.tag==='svg'&&x.attrs.class==='world-map').attrs.viewBox!==originalViewBox)
  throw Error('Fit did not restore the whole map');
const css=fs.readFileSync('radio_arcade/web_assets/style.css','utf8');
if(!css.includes('.world-controls{order:-1;position:relative;top:0}'))throw Error('Narrow command desk order missing');
if(!css.includes('minmax(0,1fr)'))throw Error('Responsive map grid missing');
console.log('PASS: 42 keyboard regions / coastlines / no inspection TX / one-byte territory allocation / mobile controls');
"""
        result=subprocess.run(["node","-e",script],input=json.dumps(view),
                              text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)


@unittest.skipUnless(importlib.util.find_spec("textual"),"terminal extra required")
class TerminalMapTests(unittest.IsolatedAsyncioTestCase):
    async def test_terminal_game_is_playable_with_local_draft(self):
        import tempfile
        from types import SimpleNamespace
        from textual.widgets import Select, Button
        from radio_arcade.settings import Settings
        from radio_arcade.tui import ArcadeTUI
        with tempfile.TemporaryDirectory() as data_dir, patch.dict(
                os.environ,{"RADIO_ARCADE_HOME":data_dir}):
            app=ArcadeTUI(Settings(callsign="N0CALL",transport="practice"))
            async with app.run_test(size=(106,52)) as pilot:
                await pilot.pause(.24)
                self.assertIn("tui",next(g for g in app.engine.catalog()
                                          if g.key=="world-conquest").clients)
                sid=app.engine.create_game("world-conquest")
                app.selected_id=sid
                await app._show_session(sid)
                await pilot.pause(.08)
                self.assertIsNotNone(app.query_one("#world-region",Select))
                self.assertTrue(app.query_one("#world-commit",Button).disabled)
                await app._world_tui_action(SimpleNamespace(
                    button=SimpleNamespace(id="world-add-rest")))
                await pilot.pause(.12)
                self.assertFalse(app.query_one("#world-commit",Button).disabled)
                self.assertEqual(sum(app._world_tui_plan[sid]["alloc"].values()),
                                 app.engine.session(sid)["view"]["remaining"])
                self.assertEqual(app.engine.session(sid)["revision"],0)
                await app._world_tui_action(SimpleNamespace(
                    button=SimpleNamespace(id="world-commit")))
                await pilot.pause(.40)
                self.assertEqual(app.engine.session(sid)["revision"],1)
                self.assertEqual(app.engine.session(sid)["view"]["phase"],"attack")
                self.assertIsNotNone(app.query_one("#world-attack-end",Button))
                await app._world_tui_action(SimpleNamespace(
                    button=SimpleNamespace(id="world-attack-end")))
                await pilot.pause(.40)
                self.assertEqual(app.engine.session(sid)["view"]["phase"],"fortify")
                self.assertIsNotNone(app.query_one("#world-turn-end",Button))


@unittest.skipUnless(importlib.util.find_spec("PySide6"),"desktop extra required")
class DesktopMapTests(unittest.TestCase):
    def test_qt_controls_appear_above_adaptive_map_at_narrow_widths(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from types import SimpleNamespace
        from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QScrollArea,
            QGraphicsView,QFrame,QPushButton)
        from PySide6.QtWidgets import QGraphicsPolygonItem
        from radio_arcade.desktop import ArcadeWindow
        app=QApplication.instance() or QApplication([])
        game=WorldConquestGame()
        with patch("radio_arcade.games.world_conquest.randbits",return_value=0x12345678):
            state=game.new_state(("AG7SU","N0AAA"))
        for width in (350,550,900):
            with self.subTest(width=width):
                root=QWidget();root.resize(width,580)
                layout=QVBoxLayout(root)
                scroll=QScrollArea();scroll.resize(width,490)
                stub=SimpleNamespace(board_layout=layout,board_scroll=scroll,
                    _world_plan=None,_submit_action=lambda data:None,
                    settings=SimpleNamespace(callsign="AG7SU",observer_mode=False,
                                            transport="practice",tx_enabled=True))
                session=dict(id="world-qt",revision=0,status="active",
                             current_player="AG7SU",pending_action=None,resync_pending=False)
                ArcadeWindow._render_world_conquest(stub,session,
                                                     game.view_model(state,("AG7SU","N0AAA")))
                root.show();app.processEvents()
                panel=root.findChild(QFrame,"worldPanel")
                controls=root.findChild(QFrame,"worldCommandDesk")
                board=root.findChild(QGraphicsView,"worldMapView")
                self.assertIsNotNone(controls)
                self.assertIsNotNone(board)
                self.assertLess(controls.geometry().bottom(),board.geometry().top())
                self.assertLessEqual(board.height(),345)
                self.assertGreaterEqual(board.height(),165)
                buttons=controls.findChildren(QPushButton)
                self.assertEqual(len(buttons),5)
                self.assertTrue(any("COMMIT" in button.text() for button in buttons))
                self.assertTrue(any("ALL REMAINING" in button.text() for button in buttons))
                # Island polygons are individually interactive, instead of
                # one inaccurate whole-country blob per territory.
                parts=[item for item in board.scene().items()
                       if isinstance(item,QGraphicsPolygonItem)]
                self.assertGreater(len(parts),100)
                from PySide6.QtCore import QPointF, Qt, QEvent
                from PySide6.QtGui import QMouseEvent
                region=next(r for r in game.view_model(state,("AG7SU","N0AAA"))["regions"]
                            if r["owner"]==0 and -130<r["lon"]<135)
                point=QPointF((region["lon"]+180)*2.5,(86-region["lat"])*2.4)
                tap=board.mapFromScene(point)
                def click():
                    event=QMouseEvent(QEvent.Type.MouseButtonPress,QPointF(tap),
                        Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier)
                    board.mousePressEvent(event)
                click()
                self.assertEqual(stub._world_plan["selected"],region["id"])
                click()
                self.assertIsNone(stub._world_plan["selected"])
                fit_scale=board.transform().m11()
                board.zoom_map(1.5)
                self.assertGreater(board.transform().m11(),fit_scale*1.1)
                board.zoom_map(.01)
                self.assertAlmostEqual(board.transform().m11(),fit_scale,delta=.03)
                root.close();scroll.close();app.processEvents()


if __name__=="__main__":
    unittest.main()
