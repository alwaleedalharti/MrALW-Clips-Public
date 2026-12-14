import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'windows'))
from core import ImageStore, MAX_IMAGE, read_frame, send_frame
import settings
from test_transport import example_png
import test_transport

class HistoryTests(unittest.TestCase):
    def test_capacity_and_each_image_expiry(self):
        now = [0.0]; store = ImageStore(clock=lambda: now[0], ttl=60, capacity=3)
        ids = []
        for n in range(4):
            now[0] = n*10; ids.append(store.put(example_png(),32,20))
        self.assertEqual([x['id'] for x in store.history()['items']], list(reversed(ids[1:])))
        self.assertEqual(store.fetch(ids[0]), {'type':'empty'})
        now[0] = 71
        self.assertEqual([x['id'] for x in store.history()['items']], list(reversed(ids[2:])))
        self.assertEqual(store.fetch(ids[1]), {'type':'empty'})

    def test_settings_never_extend_existing_deadlines(self):
        now = [0.0]; store = ImageStore(clock=lambda:now[0], ttl=60, capacity=3)
        first = store.put(example_png(),32,20); now[0] = 10
        store.configure(900,5)
        self.assertEqual(store.fetch(first)['remaining'],50)
        second = store.put(example_png(),32,20)
        self.assertEqual(store.fetch(second)['remaining'],900)
        store.configure(300,1)
        self.assertEqual(store.fetch(first), {'type':'empty'})

    def test_total_memory_limit_evicts_oldest(self):
        store = ImageStore(capacity=5)
        data = b'\x89PNG\r\n\x1a\n' + b'x' * (MAX_IMAGE-8)
        first = store.put(data,1,1)
        for _ in range(3): store.put(data,1,1)
        self.assertEqual(len(store.history()['items']),3)
        self.assertEqual(store.fetch(first),{'type':'empty'})

    def test_wait_wakes_on_new_image_and_clear(self):
        store = ImageStore(); first = store.put(example_png(),32,20)
        result=[]; waiter=threading.Thread(target=lambda:result.append(store.snapshot(first,3)))
        waiter.start(); time.sleep(.1); store.clear(); waiter.join(1)
        self.assertFalse(waiter.is_alive()); self.assertEqual(result,[{'type':'empty'}])

    def test_idle_wait_wakes_on_first_capture(self):
        store = ImageStore()
        results = []
        waiting = threading.Event()
        original_wait = store.changed.wait

        def observe(timeout):
            waiting.set()
            return original_wait(timeout)

        store.changed.wait = observe
        reader = threading.Thread(target=lambda: results.append(store.snapshot("", 3)))
        reader.start()
        self.assertTrue(waiting.wait(2))
        iid = store.put(example_png(), 32, 20)
        reader.join(2)
        self.assertEqual(results[0]["id"], iid)

    def test_empty_wait_is_bounded_and_removal_is_immediate(self):
        from unittest.mock import Mock
        store = ImageStore()
        store.changed.wait = Mock()
        stopping = threading.Event()
        stopping.set()
        for args in [("previous", 3), ("", 0)]:
            self.assertEqual(store.snapshot(*args), {"type": "empty"})
        self.assertEqual(store.snapshot("", 3, stopping=stopping), {"type": "empty"})
        store.changed.wait.assert_not_called()
        store.snapshot("", 3)
        store.changed.wait.assert_called_once_with(timeout=1.0)

    def test_invalid_configuration_and_wait(self):
        for ttl,cap in [(0,1),(300,10),(True,1),(300,True)]:
            with self.assertRaises(ValueError): ImageStore(ttl=ttl,capacity=cap)
        for wait in [-1,4,float('nan'),True,'3']:
            with self.assertRaises(ValueError): ImageStore().snapshot('',wait)

class SettingsTests(unittest.TestCase):
    def test_defaults_are_safe_and_malformed_preferences_are_ignored(self):
        value=settings.validate({'close_action':'erase','ttl':True,'capacity':999,'auto_start':'yes','token':'secret'})
        self.assertEqual(value,settings.DEFAULTS)
        self.assertFalse(value['auto_start']);self.assertEqual(value['close_action'],'tray')

    def test_preferences_atomic_round_trip_and_corruption_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'settings.json'
            value={**settings.DEFAULTS,'close_action':'quit','ttl':900,'capacity':5,'manual_send':True}
            settings.save(value,path)
            self.assertEqual(settings.load(path),value)
            self.assertFalse(path.with_suffix('.tmp').exists())
            path.write_text('{broken')
            self.assertEqual(settings.load(path),settings.DEFAULTS)

class UpgradedTLSTests(test_transport.LiveTLSIntegrationTests):
    # Inherit only setup/helpers, not a second copy of the legacy cases.
    def test_modern_history_fetch_and_copy_receipt(self):
        self.store.configure(300,3)
        old=self.store.put(example_png(),32,20);new=self.store.put(example_png(),32,20)
        peer=self.connect()
        send_frame(peer,{'type':'hello','v':1,'features':2,'token':self.identity['token']})
        self.assertEqual(read_frame(peer),{'type':'ready','features':2})
        send_frame(peer,{'type':'history'}); reply=read_frame(peer)
        self.assertEqual([x['id'] for x in reply['items']],[new,old])
        send_frame(peer,{'type':'fetch','id':old});self.assertEqual(read_frame(peer)['id'],old)
        for stage in ['received','copied']:
            send_frame(peer,{'type':'ack','id':new,'stage':stage});self.assertEqual(read_frame(peer),{'type':'ok'})
        self.assertEqual(self.server.status(new),{'connections':1,'received':True,'copied':True})
        send_frame(peer,{'type':'ack','id':'0'*32,'stage':'copied'});read_frame(peer)
        self.assertFalse(self.server.status('0'*32)['copied'])

    def test_legacy_peer_cannot_use_history_commands(self):
        peer=self.connect();self.authenticate(peer)
        send_frame(peer,{'type':'history'})
        with self.assertRaises((EOFError,OSError)):read_frame(peer)

# The inherited legacy cases already run in test_transport.
for name in list(test_transport.LiveTLSIntegrationTests.__dict__):
    if name.startswith('test_'): setattr(UpgradedTLSTests,name,None)

if __name__=='__main__':unittest.main()

class WindowsStoreActionsTests(unittest.TestCase):
    def test_resend_new_id_wakes_legacy_get_without_extending_deadline(self):
        now=[0.0]; store=ImageStore(clock=lambda:now[0],ttl=60,capacity=3)
        old=store.put(example_png(),32,20); now[0]=12
        newer=store.put(example_png(),32,20)
        result=[]; waiter=threading.Thread(target=lambda:result.append(store.snapshot(newer,3)))
        waiter.start(); time.sleep(.1)
        resent=store.republish(old); waiter.join(1)
        self.assertFalse(waiter.is_alive()); self.assertNotEqual(resent,old)
        self.assertEqual(result[0]['id'],resent); self.assertEqual(result[0]['remaining'],48)
        self.assertEqual(store.fetch(old),{'type':'empty'})
        self.assertEqual(store.fetch(newer)['remaining'],60)
        now[0]=60; self.assertIsNone(store.republish(resent))

    def test_delete_selected_does_not_remove_other_entries_or_extend_ttl(self):
        now=[0.0]; store=ImageStore(clock=lambda:now[0],ttl=60,capacity=3)
        first=store.put(example_png(),32,20); now[0]=5
        second=store.put(example_png(),32,20)
        self.assertTrue(store.remove(first)); self.assertFalse(store.remove(first))
        self.assertEqual(store.fetch(second)['remaining'],60)
        self.assertEqual(store.snapshot('')['id'],second)

    def test_020_settings_migrate_with_safe_accessibility_defaults(self):
        old={'theme':'light','close_action':'minimize','host':'192.168.1.20','manual_send':True,'capacity':3}
        migrated=settings.validate(old)
        for key,value in old.items(): self.assertEqual(migrated[key],value)
        self.assertEqual(migrated['text_scale'],100); self.assertTrue(migrated['monitor_clipboard'])
        self.assertEqual(settings.validate({'text_scale':True,'device_name':' '*10,'reduce_motion':'true'}),settings.DEFAULTS)
