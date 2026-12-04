"""macOS-compatible plugin startup and byte-stable Ragtime framing.

The Unix release manifest executes `python3`, which may resolve to a Python
version different from the user's Terminal-selected interpreter. Exercise the
entire bundled backend in isolated interpreters without PySide6.
"""
from __future__ import annotations
import ast
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from radio_arcade.ragtime_framing import wrap,decode_frame

ROOT=Path(__file__).resolve().parents[1]
PLUGIN=ROOT/'integrations/ragtime'
SMOKE='''
import builtins,sys,tempfile
folder=sys.argv[1]
sys.path.insert(0,folder)
original=builtins.__import__
def deny_qt(name,*args,**kwargs):
    if name=='PySide6' or name.startswith('PySide6.'):
        raise ImportError('Simulated PySide6-free macOS plugin runtime')
    return original(name,*args,**kwargs)
builtins.__import__=deny_qt
from radio_arcade.ragtime_framing import AppRecord,wrap,decode_frame
from ragtime_plugin import FakeRagtime,Plugin
from radio_arcade.ragtime_integration import RagtimeArcade
from radio_arcade.gearbox import parse_modes
assert decode_frame(wrap(b'hello',app=1,sender='AG7SU'))[0].data==b'hello'
assert isinstance(AppRecord.__annotations__['to'],str)
with tempfile.TemporaryDirectory() as directory:
    p=Plugin(app=1,name='Arcade',version='0.3.3',max_data=240)
    f=FakeRagtime(call='AG7SU',app=1)
    bridge=RagtimeArcade(p,data_dir=directory,enable_web=False)
    f.attach(p);f.pump()
    assert 'arcade' in f.tabs and not f.sent and not f.errors
    assert 'PySide6' not in sys.modules
    p.stop();f.pump()
print('BROWSER_ONLY_PASS',sys.version.split()[0])
'''


def test_framing_encoding_frozen_across_typing_fix():
    frame=wrap(b'Hello, arcade!',app=1,sender='AG7SU',timestamp=1690000000)
    assert frame.hex()=='a0501c077a7a0800000064bb5a8000010048656c6c6f2c2061726361646521'
    decoded=decode_frame(frame)
    assert len(decoded)==1 and decoded[0].data==b'Hello, arcade!'


def test_bundle_parses_python39_and_defers_framing_annotations():
    for file in PLUGIN.rglob('*.py'):
        ast.parse(file.read_text(encoding='utf-8'),filename=str(file),feature_version=(3,9))
    import radio_arcade.ragtime_framing as framing
    assert isinstance(framing.AppRecord.__annotations__['to'],str)


@pytest.mark.parametrize('version',['3.9','3.14'])
def test_browser_only_plugin_under_old_and_new_interpreters(version):
    interpreter=shutil.which('python'+version)
    if not interpreter:
        pytest.skip('Python '+version+' not available on this test runner')
    result=subprocess.run([interpreter,'-I','-c',SMOKE,str(PLUGIN)],
        cwd=ROOT,text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    assert 'BROWSER_ONLY_PASS' in result.stdout
    assert 'PySide6' not in result.stderr
