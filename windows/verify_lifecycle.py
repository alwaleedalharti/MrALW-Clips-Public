"""Regression checks using real Qt event loops and separate desktop processes."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch, Mock
from PySide6.QtCore import QTimer, QSysInfo, QLockFile
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QPushButton
from app import Window
from instance import InstanceGuard, windows_process_dead
import settings


def child(folder, action, close_action):
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    app.setApplicationName('MrALWClip'); app.setOrganizationName('MrALW')
    guard = InstanceGuard(folder)
    if not guard.acquire(): return 81
    w = Window(preview=True, preferences={**settings.DEFAULTS, 'close_action': close_action, 'auto_connect': False})
    try: guard.listen(w)
    except RuntimeError:
        if os.name=='nt': raise
        # Some hosted Linux workspaces prohibit Unix-domain sockets. Windows
        # named-pipe activation is still mandatory in the native CI checks.
    app.aboutToQuit.connect(w.shutdown); w.show()
    ready = Path(folder)/'ready.json'; command = Path(folder)/'command'
    tick = QTimer(); tick.setInterval(25)
    def poll():
        if not command.exists(): return
        value=command.read_text(); command.unlink()
        if value=='exit':
            if action=='button':
                next(b for b in w.findChildren(QPushButton) if b.text()=='خروج كامل').click()
            elif action=='tray':
                next(a for a in w.tray.contextMenu().actions() if a.text()=='خروج كامل').trigger()
            else: w.close()
        elif value=='hide': w.hide()
        elif value=='minimize': w.showMinimized()
        elif value=='state':
            (Path(folder)/'state.json').write_text(json.dumps({'visible':w.isVisible(),'minimized':w.isMinimized()}))
    tick.timeout.connect(poll); tick.start()
    QTimer.singleShot(150,lambda:ready.write_text(json.dumps({'pid':os.getpid()})))
    QTimer.singleShot(10000,lambda:app.exit(82))
    try: return app.exec()
    finally:
        w.shutdown(); w.network_executor.shutdown(wait=True); w.executor.shutdown(wait=True); guard.release()


def await_file(path, process, timeout=7):
    deadline=time.monotonic()+timeout
    while not path.exists() and time.monotonic()<deadline and process.poll() is None: time.sleep(.025)
    if not path.exists(): raise AssertionError('Process did not reach the expected state: '+str(process.poll()))


class LifecycleChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        endpoint=QLocalServer(); endpoint.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        cls.activation_available=endpoint.listen('MrALWClip-probe-'+str(os.getpid())); endpoint.close()
        if os.name=='nt' and not cls.activation_available: raise AssertionError('Windows local activation unavailable')
    def start_child(self, folder, action='button', preference='tray'):
        ready=Path(folder)/'ready.json'; ready.unlink(missing_ok=True)
        p=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--child',folder,action,preference],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        self.addCleanup(self.dispose,p); await_file(ready,p); return p
    @staticmethod
    def dispose(p):
        if p.poll() is None: p.kill()
        p.communicate(timeout=10)
    def command(self, folder, value): (Path(folder)/'command').write_text(value)
    def test_lock_metadata_and_live_owner_use_actual_pyside_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            owner=InstanceGuard(folder); self.assertTrue(owner.acquire())
            try:
                pid,host,name=owner.lock.getLockInfo()
                self.assertEqual(pid,os.getpid()); self.assertEqual(host,QSysInfo.machineHostName())
                contender=InstanceGuard(folder); self.assertFalse(contender.acquire())
                self.assertIn(str(pid),contender.failure_message())
            finally: owner.release()
    def test_full_exit_button_terminates_event_loop_for_every_x_preference(self):
        for preference in ('tray','minimize','quit'):
            with self.subTest(preference=preference),tempfile.TemporaryDirectory() as folder:
                p=self.start_child(folder,preference=preference); self.command(folder,'exit')
                self.assertEqual(p.wait(timeout=5),0)
                self.assertFalse((Path(folder)/'instance.lock').exists())
                second=self.start_child(folder,preference=preference); self.command(folder,'exit')
                self.assertEqual(second.wait(timeout=5),0)
    def test_full_exit_tray_action_terminates_without_visible_window(self):
        with tempfile.TemporaryDirectory() as folder:
            p=self.start_child(folder,action='tray'); self.command(folder,'hide'); time.sleep(.1)
            self.command(folder,'exit'); self.assertEqual(p.wait(timeout=5),0)
    def test_x_quit_preference_terminates_and_releases_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            p=self.start_child(folder,action='x',preference='quit'); self.command(folder,'exit')
            self.assertEqual(p.wait(timeout=5),0); self.assertFalse((Path(folder)/'instance.lock').exists())
    def test_duplicate_launch_restores_hidden_and_minimized_owner(self):
        if not self.activation_available: self.skipTest('Hosted Linux prohibits Unix-domain sockets; Windows CI required')
        with tempfile.TemporaryDirectory() as folder:
            p=self.start_child(folder); second=InstanceGuard(folder)
            self.assertFalse(second.acquire()); self.assertEqual(second.lock.staleLockTime(),0)
            for state in ('hide','minimize'):
                self.command(folder,state); time.sleep(.1)
                self.assertTrue(second.request_activation())
                output=Path(folder)/'state.json'; output.unlink(missing_ok=True)
                self.command(folder,'state'); await_file(output,p)
                self.assertEqual(json.loads(output.read_text()),{'visible':True,'minimized':False})
            self.command(folder,'exit'); self.assertEqual(p.wait(timeout=5),0)
    def test_forced_process_termination_does_not_block_next_instance(self):
        with tempfile.TemporaryDirectory(prefix='MrALW-اختبار-') as folder:
            p=self.start_child(folder); p.kill(); p.wait(timeout=5)
            second=self.start_child(folder); self.command(folder,'exit'); self.assertEqual(second.wait(timeout=5),0)
    def test_legacy_lock_recovery_requires_confirmed_dead_local_owner(self):
        # Force Qt's documented non-ASCII-hostname edge case through the fallback.
        with tempfile.TemporaryDirectory() as folder:
            guard=InstanceGuard(folder); guard.path.write_bytes(b'legacy-lock')
            guard.lock=Mock(); guard.lock.error.return_value=QLockFile.LockError.LockFailedError
            guard.lock.getLockInfo.return_value=(123,QSysInfo.machineHostName(),'MrALWClip')
            for dead in (False,None):
                guard.lock.tryLock.return_value=False
                with patch('instance.windows_process_dead',return_value=dead): self.assertFalse(guard.acquire())
                guard.lock.removeStaleLockFile.assert_not_called()
            guard.lock.tryLock.side_effect=[False,True]; guard.lock.removeStaleLockFile.return_value=True
            with patch('instance.windows_process_dead',return_value=True): self.assertTrue(guard.acquire())
            guard.lock.removeStaleLockFile.assert_called_once()
    def test_foreign_or_changed_lock_and_permission_failure_are_not_deleted(self):
        with tempfile.TemporaryDirectory() as folder:
            guard=InstanceGuard(folder); guard.path.write_bytes(b'lock'); guard.lock=Mock()
            guard.lock.tryLock.return_value=False; guard.lock.error.return_value=QLockFile.LockError.LockFailedError
            guard.lock.getLockInfo.return_value=(123,'different-host','MrALWClip')
            with patch('instance.windows_process_dead',return_value=True): self.assertFalse(guard.acquire())
            guard.lock.getLockInfo.return_value=(123,QSysInfo.machineHostName(),'MrALWClip')
            def changed(pid): guard.path.write_bytes(b'new-owner'); return True
            with patch('instance.windows_process_dead',side_effect=changed): self.assertFalse(guard.acquire())
            guard.lock.error.return_value=QLockFile.LockError.PermissionError
            self.assertFalse(guard.acquire()); self.assertIn('صلاحيات',guard.failure_message())
            guard.lock.removeStaleLockFile.assert_not_called()
    @unittest.skipUnless(os.name=='nt','Native Windows process handles')
    def test_windows_live_dead_and_invalid_process_checks(self):
        self.assertFalse(windows_process_dead(os.getpid())); self.assertIsNone(windows_process_dead(0))
        p=subprocess.Popen([sys.executable,'-c','pass']); p.wait(timeout=5)
        self.assertTrue(windows_process_dead(p.pid))


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--child',nargs=3); args=parser.parse_args()
    if args.child: raise SystemExit(child(*args.child))
    app=QApplication([]); app.setQuitOnLastWindowClosed(False)
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(LifecycleChecks))
    raise SystemExit(0 if result.wasSuccessful() else 1)
