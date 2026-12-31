"""Native folder selection and resource lifetime, without showing a window."""
import ctypes
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import desktop


class FolderPickerTests(unittest.TestCase):
    def simulate(self, *, show=0, name=0):
        releases = []
        folder = ctypes.create_unicode_buffer('D:/写真/2026')

        def create(clsid, outer, context, iid, output):
            ctypes.cast(output, ctypes.POINTER(ctypes.c_void_p))[0] = 42
            return 0

        def call(interface, slot, *args):
            if slot == 10:  # GetOptions
                args[0][0] = 0x1000
            elif slot == 9:  # SetOptions
                self.assertEqual(args[0].value, 0x1000 | 0x8 | 0x20 | 0x40 | 0x800 | 0x100000 | 0x2000000)
            elif slot == 3:  # Show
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
            ole = dll.ole32
            ole.CoInitializeEx.return_value = 1  # S_FALSE still requires CoUninitialize
            ole.CoCreateInstance.side_effect = create
            try:
                return desktop.choose_folder_windows()
            finally:
                ole.CoUninitialize.assert_called_once()
                self.assertEqual(releases, [42] if show else [43, 42])
                self.assertEqual(ole.CoTaskMemFree.call_count, int(not show and not name))

    def test_selection(self):
        self.assertEqual(self.simulate(), Path('D:/写真/2026'))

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

        def cancel(interface, slot, *args):
            if slot == 3:
                return ctypes.c_int32(0x800704C7).value
            return invoke(interface, slot, *args)

        with patch.object(desktop, '_shell_call', cancel), ThreadPoolExecutor(1) as pool:
            self.assertIsNone(pool.submit(desktop.choose_folder_windows).result())
