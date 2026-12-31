"""Native folder selection and resource lifetime, without showing a window."""
import ctypes
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import desktop


class FolderPickerTests(unittest.TestCase):
    def simulate(self, *, show=0, name=0, title="Browse photos"):
        releases = []
        locations = []
        clients = []
        folder = ctypes.create_unicode_buffer('D:/写真/2026')

        def create(clsid, outer, context, iid, output):
            ctypes.cast(output, ctypes.POINTER(ctypes.c_void_p))[0] = 42
            return 0

        def shell_item(path, context, iid, out):
            locations.append(path.value)
            ctypes.cast(out, ctypes.POINTER(ctypes.c_void_p))[0] = 44
            return 0

        def call(interface, slot, *args):
            if slot == 10:  # GetOptions
                args[0][0] = 0x1000
            elif slot == 9:  # SetOptions
                self.assertEqual(args[0].value, 0x1000 | 0x8 | 0x20 | 0x40 | 0x800 | 0x100000 | 0x2000000)
            elif slot == 24:  # SetClientGuid
                clients.append(bytes(args[0].contents))
            elif slot == 12:  # SetFolder
                self.assertEqual(args[0].value, 44)
                locations.append('SetFolder')
            elif slot == 3:  # Show
                self.assertEqual(locations, [str(Path.home()), 'SetFolder'])
                self.assertEqual(len(clients), 1)
                return show
            elif slot == 20:  # GetResult
                args[0][0] = 43
            elif slot == 5:  # GetDisplayName
                self.assertEqual(args[0].value, 0x80058000)
                if not name:
                    args[1][0] = ctypes.cast(folder, ctypes.c_wchar_p)
                return name
            elif slot == 2:  # Release
                releases.append(interface.value)
            return 0

        with patch.object(ctypes, 'windll', create=True) as dll, \
                patch.object(desktop, '_dialog_owner', return_value=None), \
                patch.object(desktop, '_shell_call', call):
            dll.shell32.SHCreateItemFromParsingName.side_effect = shell_item
            ole = dll.ole32
            ole.CoInitializeEx.return_value = 1  # S_FALSE still requires CoUninitialize
            ole.CoCreateInstance.side_effect = create
            try:
                return desktop.choose_folder_windows(title, initial=Path.home())
            finally:
                ole.CoUninitialize.assert_called_once()
                self.assertEqual(releases, [44, 42] if show else [44, 43, 42])
                self.assertEqual(ole.CoTaskMemFree.call_count, int(not show and not name))

    def test_selection(self):
        self.assertEqual(self.simulate(), Path('D:/写真/2026'))
        self.assertEqual(self.simulate(title='Choose export folder'), Path('D:/写真/2026'))

    def test_cancel_and_error(self):
        self.assertIsNone(self.simulate(show=ctypes.c_int32(0x800704C7).value))
        with self.assertRaises(OSError):
            self.simulate(name=-1)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows shell')
    def test_windows_dialog_setup(self):
        # Use the actual COM class and options on a fresh thread, as in the
        # HTTP handler. Stop at Show so an unattended build never needs input.
        from concurrent.futures import ThreadPoolExecutor
        invoke = desktop._shell_call
        slots = []

        def cancel(interface, slot, *args):
            slots.append(slot)
            if slot == 3:
                return ctypes.c_int32(0x800704C7).value
            return invoke(interface, slot, *args)

        with patch.object(desktop, '_shell_call', cancel), ThreadPoolExecutor(1) as pool:
            self.assertIsNone(pool.submit(desktop.choose_folder_windows, initial=Path.home()).result())
        self.assertIn(12, slots, "SetFolder must run with a valid explicit starting directory")
        self.assertIn(24, slots)
