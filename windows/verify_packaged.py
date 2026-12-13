"""Windows-only acceptance of the actual bundled EXE lifecycle.

Run only on the ephemeral CI user profile. Test identity/settings stay private;
this file and its control logic are never bundled in the production app.
"""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import time
from statistics import median
from PySide6.QtCore import QCoreApplication, QStandardPaths
from instance import InstanceGuard
import settings


def wait_until(predicate, timeout=25):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        result=predicate()
        if result: return result
        time.sleep(.01)
    raise AssertionError('Packaged process did not reach its expected state')


def main(executable, baseline=None):
    if os.name!='nt': raise SystemExit('Native Windows required')
    app=QCoreApplication([]); app.setApplicationName('MrALWClip'); app.setOrganizationName('MrALW')
    folder=QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    guard=InstanceGuard(folder)
    assert guard.acquire(),'CI profile already has a running instance'; guard.release()
    preferences={**settings.DEFAULTS,'auto_connect':False,'close_action':'quit','background_hint_seen':True}
    settings.save(preferences)
    user=ctypes.WinDLL('user32',use_last_error=True)
    callback_type=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    user.EnumWindows.argtypes=[callback_type,wintypes.LPARAM]; user.EnumWindows.restype=wintypes.BOOL
    user.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype=wintypes.DWORD
    user.IsWindowVisible.argtypes=[wintypes.HWND]; user.IsWindowVisible.restype=wintypes.BOOL
    user.IsIconic.argtypes=[wintypes.HWND]; user.IsIconic.restype=wintypes.BOOL
    user.ShowWindow.argtypes=[wintypes.HWND,ctypes.c_int]; user.ShowWindow.restype=wintypes.BOOL
    user.PostMessageW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
    user.PostMessageW.restype=wintypes.BOOL
    user.GetWindowTextW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
    user.GetWindowTextW.restype=ctypes.c_int
    def find_window(pid, version=settings.VERSION):
        windows=[]
        @callback_type
        def visit(hwnd,_):
            owner=wintypes.DWORD(); user.GetWindowThreadProcessId(hwnd,ctypes.byref(owner))
            text=ctypes.create_unicode_buffer(256); user.GetWindowTextW(hwnd,text,len(text))
            if owner.value==pid and text.value=='MrALW Clip · '+version: windows.append(hwnd)
            return True
        user.EnumWindows(visit,0)
        return windows[0] if windows else None
    processes=[]
    def spawn(path, *args):
        p=subprocess.Popen([str(Path(path).resolve()), *args])
        processes.append(p)
        return p
    def launch(path=executable, version=settings.VERSION, *args):
        p=spawn(path, *args)
        def ready():
            if p.poll() is not None: raise AssertionError('EXE exited before creating its window')
            pid,_,_=guard.lock.getLockInfo()
            if pid > 0:
                hwnd=find_window(pid,version)
                if hwnd and user.IsWindowVisible(hwnd): return pid,hwnd
            return None
        pid,hwnd=wait_until(ready); return p,pid,hwnd
    def close(p,hwnd):
        assert user.PostMessageW(hwnd,0x0010,0,0)  # WM_CLOSE, persisted X=quit
        assert p.wait(timeout=20)==0
        wait_until(lambda:not guard.path.exists(),timeout=3)
    def measure(path, version):
        # Same runner, identity, preferences and visibility criteria for both EXEs.
        started=time.perf_counter()
        p,pid,hwnd=launch(path,version)
        first=time.perf_counter()-started
        user.ShowWindow(hwnd,0)
        assert not user.IsWindowVisible(hwnd)
        started=time.perf_counter()
        duplicate=spawn(path)
        wait_until(lambda:user.IsWindowVisible(hwnd) and not user.IsIconic(hwnd))
        restored=time.perf_counter()-started
        assert duplicate.wait(timeout=20)==0 and p.poll() is None
        close(p,hwnd)
        return first, restored
    try:
        if baseline:
            samples={'0.3.5':[],settings.VERSION:[]}
            for _ in range(3):
                samples['0.3.5'].append(measure(baseline,'0.3.5'))
                samples[settings.VERSION].append(measure(executable,settings.VERSION))
            for version, rows in samples.items():
                first, restored=zip(*rows)
                print(f'TIMINGS {version} launch={median(first):.3f}s restore={median(restored):.3f}s samples={rows}',flush=True)

        # Include the normal first seconds after startup, absent in quick-exit tests.
        preferences['auto_connect']=True
        settings.save(preferences)
        for cycle in range(3):
            p,pid,hwnd=launch(executable,settings.VERSION,*(['--startup'] if cycle==1 else []))
            time.sleep(4)
            assert p.poll() is None and user.IsWindowVisible(hwnd)
            close(p,hwnd)
        print('Packaged EXE: three idle starts with auto-connect enabled, including --startup',flush=True)
        preferences['auto_connect']=False
        preferences['start_minimized']=True
        settings.save(preferences)
        p=spawn(executable,'--startup')
        wait_until(lambda:guard.path.exists() and guard.lock.getLockInfo()[0]>0)
        time.sleep(1.5)
        pid=guard.lock.getLockInfo()[0]
        hwnd=find_window(pid)
        assert p.poll() is None and (not hwnd or not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd))
        duplicate=spawn(executable)
        assert duplicate.wait(timeout=20)==0
        hwnd=wait_until(lambda:find_window(pid))
        wait_until(lambda:user.IsWindowVisible(hwnd) and not user.IsIconic(hwnd))
        close(p,hwnd)
        print('Packaged EXE: restored after minimized --startup')
        preferences['start_minimized']=False
        settings.save(preferences)
        for _ in range(3):
            p,pid,hwnd=launch(); close(p,hwnd)
        print('Packaged EXE: three complete exits and immediate restarts passed')
        p,pid,hwnd=launch(); user.ShowWindow(hwnd,0)
        assert not user.IsWindowVisible(hwnd)
        duplicate=subprocess.Popen([str(Path(executable).resolve())]); processes.append(duplicate)
        assert duplicate.wait(timeout=20)==0
        wait_until(lambda:user.IsWindowVisible(hwnd),timeout=3)
        assert p.poll() is None
        print('Packaged EXE: duplicate launch restored a natively hidden original window')
        close(p,hwnd)
        preferences['close_action']='tray'; settings.save(preferences)
        p,pid,hwnd=launch()
        assert user.PostMessageW(hwnd,0x0010,0,0)
        wait_until(lambda:not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd),timeout=3)
        duplicate=subprocess.Popen([str(Path(executable).resolve())]); processes.append(duplicate)
        assert duplicate.wait(timeout=20)==0
        wait_until(lambda:user.IsWindowVisible(hwnd) and not user.IsIconic(hwnd),timeout=3)
        assert p.poll() is None
        print('Packaged EXE: duplicate launch restored after actual X-to-tray/minimize')
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]; kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.TerminateProcess.argtypes=[wintypes.HANDLE,wintypes.UINT]; kernel.TerminateProcess.restype=wintypes.BOOL
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]; kernel.WaitForSingleObject.restype=wintypes.DWORD
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]; kernel.CloseHandle.restype=wintypes.BOOL
        handle=kernel.OpenProcess(0x00100001,False,pid)
        assert handle,'Cannot open the test EXE child process'
        try:
            assert kernel.TerminateProcess(handle,17)
            assert kernel.WaitForSingleObject(handle,10000)==0
        finally: kernel.CloseHandle(handle)
        p.wait(timeout=20)
        preferences['close_action']='quit'; settings.save(preferences)
        p,pid,hwnd=launch(); close(p,hwnd)
        print('Packaged EXE: forced child termination and stale-lock restart passed')
    finally:
        for p in processes:
            if p.poll() is None:
                subprocess.run(['taskkill','/PID',str(p.pid),'/T','/F'],capture_output=True,timeout=10)
                p.wait(timeout=10)
    assert guard.acquire(),'Lock remains after acceptance checks'; guard.release()


    log = settings.settings_path().with_name('crash.log')
    assert not log.exists() or log.stat().st_size == 0, 'Unexpected error recorded in the isolated CI profile'


if __name__=='__main__': main(*sys.argv[1:])
