"""Native Windows shared-HID + Cemuhook DSU gyroscope bridge for LumiNoxeClient.

Reads real 6-axis IMU (gyroscope + accelerometer) directly from:
  1. Windows native HID devices (shared mode FILE_SHARE_READ | FILE_SHARE_WRITE,
     so it never conflicts with Chrome Gamepad API, Steam, or games):
     - Sony DualShock 4 (USB & Bluetooth, auto-wakes full 0x11 IMU report)
     - Sony DualSense / DualSense Edge (USB & Bluetooth, auto-wakes full 0x31 IMU report)
     - Nintendo Switch Pro / Joy-Con (USB handshake + BT 0x30 IMU activation)
     - Third-party controllers exposing Sony/Nintendo HID descriptors
  2. Standard Cemuhook DSU UDP servers (default 127.0.0.1:26760):
     - DS4Windows, BetterJoy, Flydigi Space Station, reWASD, Handheld Companion, etc.

Outputs unified right-handed SDL/Moonlight coordinates:
  +X = right, +Y = up, +Z = toward player
  gyro: deg/s, accel: m/s^2
"""

from __future__ import annotations

import asyncio
import ctypes
import ctypes.wintypes as wt
import json
import os
import random
import socket
import struct
import sys
import threading
import time
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

G_STD = 9.80665
DS_GYRO_SCALE = 2000.0 / 32768.0
DS_ACCEL_SCALE = G_STD / 8192.0
NS_GYRO_SCALE = 4588.0 / 65535.0
NS_ACCEL_SCALE = G_STD / 4096.0

SONY_VID = 0x054C
NINTENDO_VID = 0x057E

DS4_PIDS = {0x05C4, 0x09CC, 0x0BA0}
DS5_PIDS = {0x0CE6, 0x0DF2}
NS_PIDS = {0x2006, 0x2007, 0x2009, 0x200E}


@dataclass
class HidDeviceInfo:
    path: str
    vendor_id: int
    product_id: int
    product_name: str
    kind: str  # "ps4" | "ps5" | "ns"
    usage_page: int
    usage: int
    input_len: int
    output_len: int
    feature_len: int
    transport: str  # "usb" | "bt"

    def to_dict(self) -> dict[str, Any]:
        return {
            "vendor_id": f"0x{self.vendor_id:04x}",
            "product_id": f"0x{self.product_id:04x}",
            "product_name": self.product_name,
            "kind": self.kind,
            "transport": self.transport,
            "input_len": self.input_len,
            "output_len": self.output_len,
            "feature_len": self.feature_len,
        }


def classify_hid_kind(vid: int, pid: int, product_name: str) -> str:
    name = (product_name or "").lower()
    if vid == SONY_VID:
        if pid in DS5_PIDS or "dualsense" in name:
            return "ps5"
        return "ps4"
    if vid == NINTENDO_VID:
        return "ns"
    if "dualsense" in name:
        return "ps5"
    if "dualshock" in name or "ps4" in name or "wireless controller" in name:
        return "ps4"
    if "pro controller" in name or "joy-con" in name or "switch" in name:
        return "ns"
    return ""


# -------------------- Windows Native HID (ctypes, 64-bit safe) --------------------
_WIN_API_READY = False
if sys.platform == "win32":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
    _hid = ctypes.WinDLL("hid", use_last_error=True)

    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    DIGCF_PRESENT = 0x00000002
    DIGCF_DEVICEINTERFACE = 0x00000010
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    FILE_FLAG_OVERLAPPED = 0x40000000
    ERROR_IO_PENDING = 997
    WAIT_OBJECT_0 = 0
    WAIT_TIMEOUT = 0x00000102

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wt.DWORD),
            ("Data2", wt.WORD),
            ("Data3", wt.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
        _fields_ = [
            ("cbSize", wt.DWORD),
            ("InterfaceClassGuid", GUID),
            ("Flags", wt.DWORD),
            ("Reserved", ctypes.c_size_t),
        ]

    class HIDD_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("Size", wt.ULONG),
            ("VendorID", wt.USHORT),
            ("ProductID", wt.USHORT),
            ("VersionNumber", wt.USHORT),
        ]

    class HIDP_CAPS(ctypes.Structure):
        _fields_ = [
            ("Usage", wt.USHORT),
            ("UsagePage", wt.USHORT),
            ("InputReportByteLength", wt.USHORT),
            ("OutputReportByteLength", wt.USHORT),
            ("FeatureReportByteLength", wt.USHORT),
            ("Reserved", wt.USHORT * 17),
            ("NumberLinkCollectionNodes", wt.USHORT),
            ("NumberInputButtonCaps", wt.USHORT),
            ("NumberInputValueCaps", wt.USHORT),
            ("NumberInputDataIndices", wt.USHORT),
            ("NumberOutputButtonCaps", wt.USHORT),
            ("NumberOutputValueCaps", wt.USHORT),
            ("NumberOutputDataIndices", wt.USHORT),
            ("NumberFeatureButtonCaps", wt.USHORT),
            ("NumberFeatureValueCaps", wt.USHORT),
            ("NumberFeatureDataIndices", wt.USHORT),
        ]

    class OVERLAPPED(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_size_t),
            ("InternalHigh", ctypes.c_size_t),
            ("Offset", wt.DWORD),
            ("OffsetHigh", wt.DWORD),
            ("hEvent", ctypes.c_void_p),
        ]

    _hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
    _hid.HidD_GetHidGuid.restype = None

    _hid.HidD_GetAttributes.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDD_ATTRIBUTES)]
    _hid.HidD_GetAttributes.restype = wt.BOOLEAN

    _hid.HidD_GetProductString.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.ULONG]
    _hid.HidD_GetProductString.restype = wt.BOOLEAN

    _hid.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    _hid.HidD_GetPreparsedData.restype = wt.BOOLEAN

    _hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    _hid.HidD_FreePreparsedData.restype = wt.BOOLEAN

    _hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
    _hid.HidP_GetCaps.restype = wt.LONG

    _hid.HidD_GetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.ULONG]
    _hid.HidD_GetFeature.restype = wt.BOOLEAN

    _hid.HidD_SetNumInputBuffers.argtypes = [ctypes.c_void_p, wt.ULONG]
    _hid.HidD_SetNumInputBuffers.restype = wt.BOOLEAN

    _setupapi.SetupDiGetClassDevsW.argtypes = [
        ctypes.POINTER(GUID),
        wt.LPCWSTR,
        wt.HWND,
        wt.DWORD,
    ]
    _setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p

    _setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(GUID),
        wt.DWORD,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
    ]
    _setupapi.SetupDiEnumDeviceInterfaces.restype = wt.BOOL

    _setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
        ctypes.c_void_p,
        wt.DWORD,
        ctypes.POINTER(wt.DWORD),
        ctypes.c_void_p,
    ]
    _setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wt.BOOL

    _setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    _setupapi.SetupDiDestroyDeviceInfoList.restype = wt.BOOL

    _kernel32.CreateFileW.argtypes = [
        wt.LPCWSTR,
        wt.DWORD,
        wt.DWORD,
        ctypes.c_void_p,
        wt.DWORD,
        wt.DWORD,
        ctypes.c_void_p,
    ]
    _kernel32.CreateFileW.restype = ctypes.c_void_p

    _kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    _kernel32.CloseHandle.restype = wt.BOOL

    _kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
    _kernel32.CreateEventW.restype = ctypes.c_void_p

    _kernel32.ResetEvent.argtypes = [ctypes.c_void_p]
    _kernel32.ResetEvent.restype = wt.BOOL

    _kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, wt.DWORD]
    _kernel32.WaitForSingleObject.restype = wt.DWORD

    _kernel32.ReadFile.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        wt.DWORD,
        ctypes.POINTER(wt.DWORD),
        ctypes.POINTER(OVERLAPPED),
    ]
    _kernel32.ReadFile.restype = wt.BOOL

    _kernel32.WriteFile.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        wt.DWORD,
        ctypes.POINTER(wt.DWORD),
        ctypes.POINTER(OVERLAPPED),
    ]
    _kernel32.WriteFile.restype = wt.BOOL

    _kernel32.GetOverlappedResult.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(OVERLAPPED),
        ctypes.POINTER(wt.DWORD),
        wt.BOOL,
    ]
    _kernel32.GetOverlappedResult.restype = wt.BOOL

    _kernel32.CancelIo.argtypes = [ctypes.c_void_p]
    _kernel32.CancelIo.restype = wt.BOOL

    _WIN_API_READY = True


def enumerate_hid_controllers() -> list[HidDeviceInfo]:
    """Enumerate supported gyro-capable HID controllers on Windows (non-exclusive)."""
    if not _WIN_API_READY:
        return []

    hid_guid = GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
    dev_info = _setupapi.SetupDiGetClassDevsW(
        ctypes.byref(hid_guid),
        None,
        None,
        DIGCF_PRESENT | DIGCF_DEVICEINTERFACE,
    )
    if not dev_info or dev_info == INVALID_HANDLE_VALUE:
        return []

    results: list[HidDeviceInfo] = []
    detail_cb_size = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
    try:
        idx = 0
        while True:
            if_data = SP_DEVICE_INTERFACE_DATA()
            if_data.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            ok = _setupapi.SetupDiEnumDeviceInterfaces(
                dev_info, None, ctypes.byref(hid_guid), idx, ctypes.byref(if_data)
            )
            idx += 1
            if not ok:
                break

            req_size = wt.DWORD(0)
            _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info, ctypes.byref(if_data), None, 0, ctypes.byref(req_size), None
            )
            if req_size.value <= 4 or req_size.value > 4096:
                continue

            buf = ctypes.create_string_buffer(req_size.value)
            struct.pack_into("<I", buf, 0, detail_cb_size)
            ok2 = _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info, ctypes.byref(if_data), buf, req_size.value, None, None
            )
            if not ok2:
                continue

            raw_path = buf.raw[4:]
            path = raw_path.decode("utf-16-le", errors="ignore").split("\x00", 1)[0]
            if not path:
                continue

            # Query metadata with access=0 (works even if another app holds an exclusive lock)
            h = _kernel32.CreateFileW(
                path,
                0,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if not h or h == INVALID_HANDLE_VALUE:
                continue
            try:
                attrs = HIDD_ATTRIBUTES()
                attrs.Size = ctypes.sizeof(HIDD_ATTRIBUTES)
                if not _hid.HidD_GetAttributes(h, ctypes.byref(attrs)):
                    continue
                vid = int(attrs.VendorID)
                pid = int(attrs.ProductID)

                name_buf = ctypes.create_unicode_buffer(128)
                pname = ""
                if _hid.HidD_GetProductString(h, name_buf, ctypes.sizeof(name_buf)):
                    pname = name_buf.value.strip()

                kind = classify_hid_kind(vid, pid, pname)
                if not kind:
                    continue

                ppd = ctypes.c_void_p(0)
                usage_page = 0
                usage = 0
                in_len = 0
                out_len = 0
                feat_len = 0
                if _hid.HidD_GetPreparsedData(h, ctypes.byref(ppd)) and ppd.value:
                    try:
                        caps = HIDP_CAPS()
                        if _hid.HidP_GetCaps(ppd, ctypes.byref(caps)) == 0x00110000:  # HIDP_STATUS_SUCCESS
                            usage_page = int(caps.UsagePage)
                            usage = int(caps.Usage)
                            in_len = int(caps.InputReportByteLength)
                            out_len = int(caps.OutputReportByteLength)
                            feat_len = int(caps.FeatureReportByteLength)
                    finally:
                        _hid.HidD_FreePreparsedData(ppd)

                # Only keep Gamepad / Joystick HID collections (UsagePage 0x01, Usage 0x04 or 0x05)
                if usage_page != 0x01 or usage not in (0x04, 0x05):
                    continue
                if in_len <= 0:
                    continue

                is_bt = (
                    (kind in ("ps4", "ps5") and in_len >= 78)
                    or ("bth" in path.lower())
                    or ("{00001124-" in path.lower())
                )
                results.append(
                    HidDeviceInfo(
                        path=path,
                        vendor_id=vid,
                        product_id=pid,
                        product_name=pname or f"{kind.upper()} ({vid:04x}:{pid:04x})",
                        kind=kind,
                        usage_page=usage_page,
                        usage=usage,
                        input_len=in_len,
                        output_len=out_len,
                        feature_len=feat_len,
                        transport="bt" if is_bt else "usb",
                    )
                )
            finally:
                _kernel32.CloseHandle(h)
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(dev_info)

    # Prefer DualSense > Switch > DS4, and USB before BT if identical
    order = {"ps5": 0, "ns": 1, "ps4": 2}
    results.sort(key=lambda d: (order.get(d.kind, 9), 0 if d.transport == "usb" else 1, d.path))
    return results


def _hid_write_overlapped(handle: int, data: bytes, timeout_ms: int = 120) -> bool:
    if not _WIN_API_READY or not data:
        return False
    evt = _kernel32.CreateEventW(None, True, False, None)
    if not evt:
        return False
    try:
        ov = OVERLAPPED()
        ov.hEvent = evt
        written = wt.DWORD(0)
        buf = ctypes.create_string_buffer(data, len(data))
        ok = _kernel32.WriteFile(handle, buf, len(data), ctypes.byref(written), ctypes.byref(ov))
        if ok:
            return True
        err = ctypes.get_last_error()
        if err != ERROR_IO_PENDING:
            return False
        w = _kernel32.WaitForSingleObject(evt, timeout_ms)
        if w == WAIT_OBJECT_0:
            _kernel32.GetOverlappedResult(handle, ctypes.byref(ov), ctypes.byref(written), False)
            return True
        _kernel32.CancelIo(handle)
        return False
    finally:
        _kernel32.CloseHandle(evt)


def _hid_get_feature(handle: int, report_id: int, length: int) -> bytes:
    if not _WIN_API_READY or length <= 1:
        return b""
    buf = ctypes.create_string_buffer(length)
    buf[0] = bytes([report_id & 0xFF])
    if _hid.HidD_GetFeature(handle, buf, length):
        return bytes(buf.raw)
    return b""


def _build_sony_bt_wake(report_id: int, output_len: int) -> bytes:
    size = max(78, output_len)
    pkt = bytearray(size)
    pkt[0] = report_id
    if report_id == 0x11:
        pkt[1] = 0xC0
        pkt[2] = 0x20
    elif report_id == 0x31:
        pkt[1] = 0x02
    crc_input = bytes([0xA2]) + bytes(pkt[:74])
    crc = zlib.crc32(crc_input) & 0xFFFFFFFF
    struct.pack_into("<I", pkt, 74, crc)
    return bytes(pkt)


def _build_switch_subcmd(pkt_num: int, subcmd: int, args: bytes, output_len: int) -> bytes:
    size = max(49, output_len or 49)
    pkt = bytearray(size)
    pkt[0] = 0x01
    pkt[1] = pkt_num & 0x0F
    # Neutral HD rumble payload
    pkt[2:10] = bytes([0x00, 0x01, 0x40, 0x40, 0x00, 0x01, 0x40, 0x40])
    pkt[10] = subcmd & 0xFF
    if args:
        pkt[11 : 11 + len(args)] = args
    return bytes(pkt)


def parse_hid_imu_report(kind: str, raw: bytes) -> Optional[tuple[float, float, float, float, float, float]]:
    """Parse raw Windows HID report (with byte[0] = Report ID) into (gx, gy, gz, ax, ay, az)."""
    if not raw:
        return None
    rid = raw[0]
    n = len(raw)

    if kind == "ps4":
        off = -1
        if rid == 0x01 and n >= 25:
            off = 13
        elif rid == 0x11 and n >= 27:
            off = 15
        if off >= 0:
            gx, gy, gz, ax, ay, az = struct.unpack_from("<6h", raw, off)
            return (
                gx * DS_GYRO_SCALE,
                gy * DS_GYRO_SCALE,
                gz * DS_GYRO_SCALE,
                ax * DS_ACCEL_SCALE,
                ay * DS_ACCEL_SCALE,
                az * DS_ACCEL_SCALE,
            )
    elif kind == "ps5":
        off = -1
        if rid == 0x01 and n >= 28:
            off = 16
        elif rid == 0x31 and n >= 29:
            off = 17
        if off >= 0:
            gx, gy, gz, ax, ay, az = struct.unpack_from("<6h", raw, off)
            return (
                gx * DS_GYRO_SCALE,
                gy * DS_GYRO_SCALE,
                gz * DS_GYRO_SCALE,
                ax * DS_ACCEL_SCALE,
                ay * DS_ACCEL_SCALE,
                az * DS_ACCEL_SCALE,
            )
    elif kind == "ns":
        if rid == 0x30 and n >= 49:
            sgx = sgy = sgz = sax = say = saz = 0.0
            for k in range(3):
                base = 13 + k * 12
                rax, ray, raz, rgx, rgy, rgz = struct.unpack_from("<6h", raw, base)
                # Switch Pro frame (+X forward, +Y left, +Z up) -> SDL (+X right, +Y up, +Z toward player)
                sgx += -rgy * NS_GYRO_SCALE
                sgy += rgz * NS_GYRO_SCALE
                sgz += -rgx * NS_GYRO_SCALE
                sax += -ray * NS_ACCEL_SCALE
                say += raz * NS_ACCEL_SCALE
                saz += -rax * NS_ACCEL_SCALE
            return (sgx / 3.0, sgy / 3.0, sgz / 3.0, sax / 3.0, say / 3.0, saz / 3.0)
    return None


# -------------------- Cemuhook DSU (UDP) Protocol Helpers --------------------
def build_dsu_packet(client_id: int, event_type: int, payload: bytes) -> bytes:
    body = struct.pack("<I", event_type) + payload
    header_wo_crc = struct.pack("<4sHHII", b"DSUC", 1001, len(body), 0, client_id & 0xFFFFFFFF)
    full = bytearray(header_wo_crc + body)
    crc = zlib.crc32(full) & 0xFFFFFFFF
    struct.pack_into("<I", full, 8, crc)
    return bytes(full)


def parse_dsu_data_packet(data: bytes) -> Optional[dict[str, Any]]:
    """Parse a 100-byte DSUS 0x100002 pad data response into SDL/Moonlight IMU coordinates."""
    if len(data) < 100 or data[:4] != b"DSUS":
        return None
    event_type = struct.unpack_from("<I", data, 16)[0]
    if event_type != 0x100002:
        return None
    slot = data[20]
    slot_state = data[21]
    device_model = data[22]
    conn_type = data[23]
    is_active = data[31]
    if slot_state != 2 or device_model == 0:
        return None

    ax_g, ay_g, az_g, g_pitch, g_yaw, g_roll = struct.unpack_from("<6f", data, 76)
    # Standard Cemuhook DSU (+X right, +Y down, +Z forward) -> SDL (+X right, +Y up, +Z toward player)
    return {
        "slot": int(slot),
        "conn": "bt" if conn_type == 2 else "usb",
        "active": bool(is_active),
        "gx": float(g_pitch),
        "gy": float(g_yaw),
        "gz": float(-g_roll),
        "ax": float(ax_g * G_STD),
        "ay": float(-ay_g * G_STD),
        "az": float(-az_g * G_STD),
    }


def probe_dsu_server(dsu_port: int, timeout_s: float = 0.08) -> bool:
    """Fast one-shot Cemuhook DSU 0x100001 info probe to check if a local DSU server is active."""
    port = max(1024, min(65535, int(dsu_port or 26760)))
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(timeout_s)
        if sys.platform == "win32":
            try:
                sock.ioctl(0x9800000C, struct.pack("<I", 0))
            except Exception:
                pass
        sock.bind(("127.0.0.1", 0))
        # 0x100001 info request for slots 0..3
        req = build_dsu_packet(random.randint(1, 0x7FFFFFFF), 0x100001, struct.pack("<i4B", 4, 0, 1, 2, 3))
        sock.sendto(req, ("127.0.0.1", port))
        data, _ = sock.recvfrom(256)
        return len(data) >= 20 and data[:4] == b"DSUS"
    except Exception:
        return False
    finally:
        try:
            sock.close()
        except Exception:
            pass


# -------------------- Unified Local Gyro Bridge Service --------------------
@dataclass(eq=False)
class GyroSubscriber:
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[str]
    source_pref: str = "auto"  # "auto" | "hid" | "dsu"
    dsu_port: int = 26760


class LocalGyroBridge:
    """On-demand Windows HID + Cemuhook DSU reader feeding local WebSocket clients."""

    def __init__(self, log: Optional[Callable[[str], None]] = None, default_dsu_port: int = 26760) -> None:
        self._log = log or (lambda _m: None)
        self._default_dsu_port = int(default_dsu_port)
        self._lock = threading.Lock()
        self._subs: set[GyroSubscriber] = set()
        self._stop_evt = threading.Event()
        self._hid_thread: Optional[threading.Thread] = None
        self._dsu_thread: Optional[threading.Thread] = None

        # Telemetry / status snapshot
        self._active_source: str = ""  # "HID-PS5" | "HID-PS4" | "HID-NS" | "DSU"
        self._active_name: str = ""
        self._active_kind: str = "playstation"
        self._hid_hz: int = 0
        self._dsu_hz: int = 0
        self._last_hid_ts: float = 0.0
        self._last_dsu_ts: float = 0.0
        self._last_hid_report_info: str = ""
        self._last_error: str = ""
        self._dsu_port_active: int = int(default_dsu_port)
        self._dsu_connected: bool = False

    def get_status(self, dsu_port: Optional[int] = None) -> dict[str, Any]:
        devs = enumerate_hid_controllers()
        port = int(dsu_port or self._dsu_port_active or self._default_dsu_port)
        now = time.monotonic()
        with self._lock:
            sub_count = len(self._subs)
            hid_live = (now - self._last_hid_ts) < 1.5
            dsu_live = (now - self._last_dsu_ts) < 1.5
        if not dsu_live and sub_count == 0:
            dsu_live = probe_dsu_server(port, timeout_s=0.07)
        with self._lock:
            status = {
                "ok": True,
                "platform": sys.platform,
                "hid_supported": _WIN_API_READY,
                "subscribers": sub_count,
                "active_source": self._active_source if (hid_live or dsu_live) else "",
                "active_name": self._active_name if (hid_live or dsu_live) else "",
                "active_kind": self._active_kind,
                "hid_devices": [d.to_dict() for d in devs],
                "hid_live": hid_live,
                "hid_hz": self._hid_hz if hid_live else 0,
                "hid_last_report": self._last_hid_report_info,
                "dsu_port": port,
                "dsu_live": dsu_live,
                "dsu_hz": self._dsu_hz if dsu_live else 0,
                "last_error": self._last_error,
            }
        return status

    def subscribe(
        self,
        loop: asyncio.AbstractEventLoop,
        source_pref: str = "auto",
        dsu_port: int = 26760,
    ) -> GyroSubscriber:
        pref = source_pref if source_pref in ("auto", "hid", "dsu") else "auto"
        port = max(1024, min(65535, int(dsu_port or self._default_dsu_port)))
        sub = GyroSubscriber(loop=loop, queue=asyncio.Queue(maxsize=8), source_pref=pref, dsu_port=port)
        with self._lock:
            self._subs.add(sub)
            self._dsu_port_active = port
            self._ensure_workers_locked()
        return sub

    def unsubscribe(self, sub: GyroSubscriber) -> None:
        with self._lock:
            self._subs.discard(sub)
            if not self._subs:
                self._stop_workers_locked()

    def stop(self) -> None:
        with self._lock:
            self._subs.clear()
            self._stop_workers_locked()

    def _ensure_workers_locked(self) -> None:
        if self._stop_evt.is_set():
            self._stop_evt.clear()
        if _WIN_API_READY and (self._hid_thread is None or not self._hid_thread.is_alive()):
            self._hid_thread = threading.Thread(target=self._hid_worker_loop, name="lp-gyro-hid", daemon=True)
            self._hid_thread.start()
        if self._dsu_thread is None or not self._dsu_thread.is_alive():
            self._dsu_thread = threading.Thread(target=self._dsu_worker_loop, name="lp-gyro-dsu", daemon=True)
            self._dsu_thread.start()

    def _stop_workers_locked(self) -> None:
        self._stop_evt.set()
        self._hid_hz = 0
        self._dsu_hz = 0

    def _publish_sample(
        self,
        channel: str,  # "hid" | "dsu"
        source_tag: str,
        kind: str,
        name: str,
        gx: float,
        gy: float,
        gz: float,
        ax: float,
        ay: float,
        az: float,
        hz: int,
        extra_info: str = "",
    ) -> None:
        now = time.monotonic()
        with self._lock:
            if channel == "hid":
                self._last_hid_ts = now
                self._hid_hz = hz
                if extra_info:
                    self._last_hid_report_info = extra_info
            else:
                self._last_dsu_ts = now
                self._dsu_hz = hz
            self._active_source = source_tag
            self._active_name = name
            self._active_kind = "nintendo" if kind == "ns" else "playstation"
            self._last_error = ""
            subs = list(self._subs)
            hid_fresh = (now - self._last_hid_ts) < 0.6

        if not subs:
            return

        payload = json.dumps(
            {
                "t": "imu",
                "src": source_tag,
                "ch": channel,
                "kind": kind,
                "name": name,
                "hz": hz,
                "gx": round(gx, 3),
                "gy": round(gy, 3),
                "gz": round(gz, 3),
                "ax": round(ax, 3),
                "ay": round(ay, 3),
                "az": round(az, 3),
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )

        for sub in subs:
            if sub.source_pref == "hid" and channel != "hid":
                continue
            if sub.source_pref == "dsu" and channel != "dsu":
                continue
            # In auto mode, prefer native HID when HID is actively streaming; otherwise use DSU
            if sub.source_pref == "auto" and channel == "dsu" and hid_fresh:
                continue

            def _enqueue(q: asyncio.Queue[str] = sub.queue, msg: str = payload) -> None:
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    q.put_nowait(msg)
                except asyncio.QueueFull:
                    pass

            try:
                sub.loop.call_soon_threadsafe(_enqueue)
            except Exception:
                pass

    def _hid_worker_loop(self) -> None:
        """Continuously discover and read real Windows HID controller IMU reports."""
        while not self._stop_evt.is_set():
            with self._lock:
                need_hid = any(s.source_pref in ("auto", "hid") for s in self._subs)
            if not need_hid:
                self._stop_evt.wait(0.3)
                continue

            devs = enumerate_hid_controllers()
            if not devs:
                self._stop_evt.wait(0.8)
                continue

            streamed_any = False
            for dev in devs:
                if self._stop_evt.is_set():
                    break
                if self._stream_single_hid_device(dev):
                    streamed_any = True
                    break
            if not streamed_any:
                self._stop_evt.wait(0.8)

    def _stream_single_hid_device(self, dev: HidDeviceInfo) -> bool:
        """Open one Windows HID controller in shared mode and stream IMU until disconnect/stop.

        Returns True if valid IMU packets were received (helps skip dummy/virtual pads).
        """
        access = GENERIC_READ | GENERIC_WRITE
        writable = True
        h = _kernel32.CreateFileW(
            dev.path,
            access,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            FILE_FLAG_OVERLAPPED,
            None,
        )
        if not h or h == INVALID_HANDLE_VALUE:
            writable = False
            h = _kernel32.CreateFileW(
                dev.path,
                GENERIC_READ,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                FILE_FLAG_OVERLAPPED,
                None,
            )
            if not h or h == INVALID_HANDLE_VALUE:
                err = ctypes.get_last_error()
                with self._lock:
                    self._last_error = f"HID open failed ({dev.product_name}, err={err})"
                return False

        evt = _kernel32.CreateEventW(None, True, False, None)
        if not evt:
            _kernel32.CloseHandle(h)
            return False

        valid_frames = 0
        try:
            try:
                _hid.HidD_SetNumInputBuffers(h, 64)
            except Exception:
                pass

            # Wake controller into full 6-axis IMU reporting mode
            if dev.kind == "ps4":
                if dev.feature_len > 1:
                    _hid_get_feature(h, 0x02, dev.feature_len)
                    _hid_get_feature(h, 0x05, dev.feature_len)
                if writable and dev.transport == "bt" and dev.output_len >= 78:
                    _hid_write_overlapped(h, _build_sony_bt_wake(0x11, dev.output_len))
            elif dev.kind == "ps5":
                if dev.feature_len > 1:
                    _hid_get_feature(h, 0x05, dev.feature_len)
                    _hid_get_feature(h, 0x09, dev.feature_len)
                if writable and dev.transport == "bt" and dev.output_len >= 78:
                    _hid_write_overlapped(h, _build_sony_bt_wake(0x31, dev.output_len))
            elif dev.kind == "ns" and writable:
                pkt_num = 0
                if dev.transport == "usb":
                    for cmd in (0x02, 0x04):
                        p = bytearray(max(64, dev.output_len or 64))
                        p[0] = 0x80
                        p[1] = cmd
                        _hid_write_overlapped(h, bytes(p))
                        time.sleep(0.03)
                _hid_write_overlapped(h, _build_switch_subcmd(pkt_num, 0x03, bytes([0x30]), dev.output_len))
                pkt_num += 1
                time.sleep(0.035)
                _hid_write_overlapped(h, _build_switch_subcmd(pkt_num, 0x40, bytes([0x01]), dev.output_len))

            buf_len = max(64, dev.input_len)
            buf = ctypes.create_string_buffer(buf_len)
            source_tag = {"ps5": "HID-PS5", "ns": "HID-NS", "ps4": "HID-PS4"}.get(dev.kind, "HID")

            start_ts = time.monotonic()
            win_start = start_ts
            win_cnt = 0
            cur_hz = 0
            last_send_ts = 0.0
            bt_retry_done = False

            while not self._stop_evt.is_set():
                _kernel32.ResetEvent(evt)
                ov = OVERLAPPED()
                ov.hEvent = evt
                n_read = wt.DWORD(0)
                ok = _kernel32.ReadFile(h, buf, buf_len, ctypes.byref(n_read), ctypes.byref(ov))
                if not ok:
                    err = ctypes.get_last_error()
                    if err == ERROR_IO_PENDING:
                        w = _kernel32.WaitForSingleObject(evt, 120)
                        if w == WAIT_TIMEOUT:
                            _kernel32.CancelIo(h)
                            # If a device emits 0 valid IMU frames for >1.4s (e.g. ViGEmBus dummy pad), try next device
                            if valid_frames == 0 and (time.monotonic() - start_ts) > 1.4:
                                return False
                            continue
                        if w != WAIT_OBJECT_0:
                            _kernel32.CancelIo(h)
                            break
                        if not _kernel32.GetOverlappedResult(h, ctypes.byref(ov), ctypes.byref(n_read), False):
                            break
                    else:
                        break

                got = int(n_read.value)
                if got <= 0:
                    continue
                raw = buf.raw[:got]
                rid = raw[0]

                # Retry BT wake once if Sony controller keeps sending short 0x01 report
                if (
                    not bt_retry_done
                    and dev.kind in ("ps4", "ps5")
                    and rid == 0x01
                    and got < 24
                    and writable
                ):
                    bt_retry_done = True
                    if dev.feature_len > 1:
                        _hid_get_feature(h, 0x05 if dev.kind == "ps5" else 0x02, dev.feature_len)
                    if dev.output_len >= 78:
                        _hid_write_overlapped(
                            h, _build_sony_bt_wake(0x31 if dev.kind == "ps5" else 0x11, dev.output_len)
                        )

                parsed = parse_hid_imu_report(dev.kind, raw)
                if parsed is None:
                    with self._lock:
                        self._last_hid_report_info = f"rid=0x{rid:02x} len={got}"
                    if valid_frames == 0 and (time.monotonic() - start_ts) > 1.6:
                        return False
                    continue

                gx, gy, gz, ax, ay, az = parsed
                # Skip all-zero dummy packets before first real IMU frame (e.g. virtual pad without IMU)
                if valid_frames == 0 and (abs(ax) + abs(ay) + abs(az) + abs(gx) + abs(gy) + abs(gz)) < 0.05:
                    if (time.monotonic() - start_ts) > 1.5:
                        return False
                    continue

                valid_frames += 1
                win_cnt += 1
                now = time.monotonic()
                if now - win_start >= 0.5:
                    cur_hz = int(round(win_cnt / (now - win_start)))
                    win_cnt = 0
                    win_start = now

                # Cap forwarding at ~250Hz to keep WebSocket + browser main thread silky smooth
                if now - last_send_ts >= 0.0038:
                    last_send_ts = now
                    self._publish_sample(
                        channel="hid",
                        source_tag=source_tag,
                        kind=dev.kind,
                        name=dev.product_name,
                        gx=gx,
                        gy=gy,
                        gz=gz,
                        ax=ax,
                        ay=ay,
                        az=az,
                        hz=cur_hz or (60 if dev.kind == "ns" else 250),
                        extra_info=f"rid=0x{rid:02x} len={got} ({dev.transport})",
                    )
        finally:
            _kernel32.CancelIo(h)
            _kernel32.CloseHandle(evt)
            _kernel32.CloseHandle(h)
        return valid_frames > 0

    def _dsu_worker_loop(self) -> None:
        """Subscribe to local Cemuhook DSU UDP server (DS4Windows / BetterJoy / Flydigi / reWASD)."""
        client_id = random.randint(1, 0x7FFFFFFF)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.2)
            # Disable Windows SIO_UDP_CONNRESET (10054) so ICMP Port Unreachable when no DSU server runs won't raise
            if sys.platform == "win32":
                try:
                    sock.ioctl(0x9800000C, struct.pack("<I", 0))
                except Exception:
                    pass
            sock.bind(("127.0.0.1", 0))

            last_sub_ts = 0.0
            win_start = time.monotonic()
            win_cnt = 0
            cur_hz = 0
            last_send_ts = 0.0

            while not self._stop_evt.is_set():
                with self._lock:
                    need_dsu = any(s.source_pref in ("auto", "dsu") for s in self._subs)
                    dsu_port = self._dsu_port_active or self._default_dsu_port
                if not need_dsu:
                    self._stop_evt.wait(0.3)
                    continue

                now = time.monotonic()
                if now - last_sub_ts >= 1.2:
                    last_sub_ts = now
                    try:
                        # 0x100002 subscribe all slots (flags=0, slot=0, mac=00*6)
                        sub_pkt = build_dsu_packet(client_id, 0x100002, b"\x00\x00" + b"\x00" * 6)
                        sock.sendto(sub_pkt, ("127.0.0.1", dsu_port))
                    except Exception:
                        pass

                try:
                    data, _addr = sock.recvfrom(512)
                except socket.timeout:
                    continue
                except OSError:
                    time.sleep(0.1)
                    continue

                parsed = parse_dsu_data_packet(data)
                if not parsed:
                    continue

                win_cnt += 1
                now = time.monotonic()
                if now - win_start >= 0.5:
                    cur_hz = int(round(win_cnt / (now - win_start)))
                    win_cnt = 0
                    win_start = now

                if now - last_send_ts >= 0.0038:
                    last_send_ts = now
                    self._publish_sample(
                        channel="dsu",
                        source_tag=f"DSU:{dsu_port}",
                        kind="ps4",
                        name=f"Cemuhook DSU Slot {parsed['slot']} ({parsed['conn']})",
                        gx=parsed["gx"],
                        gy=parsed["gy"],
                        gz=parsed["gz"],
                        ax=parsed["ax"],
                        ay=parsed["ay"],
                        az=parsed["az"],
                        hz=cur_hz or 250,
                    )
        finally:
            try:
                sock.close()
            except Exception:
                pass
