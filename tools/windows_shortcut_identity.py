"""Set and check Windows shortcut notification identity through IPropertyStore."""
import ctypes
from ctypes import wintypes
import uuid

class GUID(ctypes.Structure):
    _fields_ = [('data', ctypes.c_ubyte * 16)]
    @classmethod
    def parse(cls, value):
        return cls((ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(value).bytes_le))

class PROPERTYKEY(ctypes.Structure):
    _fields_ = [('fmtid', GUID), ('pid', wintypes.DWORD)]

class PROPVARIANT(ctypes.Structure):
    _fields_ = [('vt', ctypes.c_ushort), ('reserved1', ctypes.c_ushort),
                ('reserved2', ctypes.c_ushort), ('reserved3', ctypes.c_ushort),
                ('pointer', ctypes.c_void_p), ('extra', ctypes.c_void_p)]

_FMTID = '9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3'
_IID = GUID.parse('886d8eeb-8cf2-4446-8d02-cdba1dbdcf99')
_CLSID = '47596af4-21b9-4c91-bf63-fd8d93e40e53'

def set_identity(path, app_id):
    ole = ctypes.OleDLL('ole32')
    shell = ctypes.OleDLL('shell32')
    ole.CoInitializeEx(None, 2)
    store = ctypes.c_void_p()
    release = None
    shell.SHGetPropertyStoreFromParsingName.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    try:
        shell.SHGetPropertyStoreFromParsingName(str(path), None, 2, ctypes.byref(_IID), ctypes.byref(store))
        vtable = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        call = ctypes.WINFUNCTYPE
        set_value = call(ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(vtable[6])
        commit = call(ctypes.HRESULT, ctypes.c_void_p)(vtable[7])
        release = call(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
        value = ctypes.create_unicode_buffer(app_id)
        guid = GUID.parse(_CLSID)
        for pid, variant in ((5, PROPVARIANT(31, 0, 0, 0, ctypes.cast(value, ctypes.c_void_p), None)),
                             (26, PROPVARIANT(72, 0, 0, 0, ctypes.cast(ctypes.pointer(guid), ctypes.c_void_p), None))):
            key = PROPERTYKEY(GUID.parse(_FMTID), pid)
            hr = set_value(store, ctypes.byref(key), ctypes.byref(variant))
            if hr < 0: raise OSError(f'IPropertyStore.SetValue failed: {hr & 0xffffffff:08x}')
        hr = commit(store)
        if hr < 0: raise OSError(f'IPropertyStore.Commit failed: {hr & 0xffffffff:08x}')
    finally:
        if store and release: release(store)
        ole.CoUninitialize()
