"""Enumerate Vulkan physical devices without requiring third-party tools."""

from __future__ import annotations

import argparse
import ctypes
import json
from dataclasses import asdict, dataclass


_VK_SUCCESS = 0
_VENDOR_NAMES = {
    0x1002: "amd",
    0x10DE: "nvidia",
    0x8086: "intel",
}
_DEVICE_TYPES = {
    0: "other",
    1: "integrated",
    2: "discrete",
    3: "virtual",
    4: "cpu",
}


@dataclass(frozen=True, slots=True)
class VulkanDevice:
    name: str
    vendor: str
    vendor_id: str
    device_id: str
    device_type: str
    api_version: str


class VkApplicationInfo(ctypes.Structure):
    _fields_ = [
        ("sType", ctypes.c_uint32),
        ("pNext", ctypes.c_void_p),
        ("pApplicationName", ctypes.c_char_p),
        ("applicationVersion", ctypes.c_uint32),
        ("pEngineName", ctypes.c_char_p),
        ("engineVersion", ctypes.c_uint32),
        ("apiVersion", ctypes.c_uint32),
    ]


class VkInstanceCreateInfo(ctypes.Structure):
    _fields_ = [
        ("sType", ctypes.c_uint32),
        ("pNext", ctypes.c_void_p),
        ("flags", ctypes.c_uint32),
        ("pApplicationInfo", ctypes.POINTER(VkApplicationInfo)),
        ("enabledLayerCount", ctypes.c_uint32),
        ("ppEnabledLayerNames", ctypes.c_void_p),
        ("enabledExtensionCount", ctypes.c_uint32),
        ("ppEnabledExtensionNames", ctypes.c_void_p),
    ]


def _decode_version(value: int) -> str:
    return f"{(value >> 22) & 0x7F}.{(value >> 12) & 0x3FF}.{value & 0xFFF}"


def enumerate_vulkan_devices() -> list[VulkanDevice]:
    """Create a minimal Vulkan instance and return all physical devices."""
    if hasattr(ctypes, "WinDLL"):
        loader = ctypes.WinDLL("vulkan-1.dll")
    else:
        loader = ctypes.CDLL("libvulkan.so.1")

    app_info = VkApplicationInfo(
        sType=0,
        pNext=None,
        pApplicationName=b"local-ocr-workbench",
        applicationVersion=1,
        pEngineName=b"local-ocr-workbench",
        engineVersion=1,
        apiVersion=(1 << 22),
    )
    create_info = VkInstanceCreateInfo(
        sType=1,
        pNext=None,
        flags=0,
        pApplicationInfo=ctypes.pointer(app_info),
        enabledLayerCount=0,
        ppEnabledLayerNames=None,
        enabledExtensionCount=0,
        ppEnabledExtensionNames=None,
    )
    instance = ctypes.c_void_p()
    loader.vkCreateInstance.argtypes = [
        ctypes.POINTER(VkInstanceCreateInfo),
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    loader.vkCreateInstance.restype = ctypes.c_int32
    result = loader.vkCreateInstance(ctypes.byref(create_info), None, ctypes.byref(instance))
    if result != _VK_SUCCESS:
        raise RuntimeError(f"vkCreateInstance failed with VkResult={result}")

    loader.vkEnumeratePhysicalDevices.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    loader.vkEnumeratePhysicalDevices.restype = ctypes.c_int32
    loader.vkGetPhysicalDeviceProperties.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    loader.vkGetPhysicalDeviceProperties.restype = None
    loader.vkDestroyInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    loader.vkDestroyInstance.restype = None

    devices: list[VulkanDevice] = []
    try:
        count = ctypes.c_uint32()
        result = loader.vkEnumeratePhysicalDevices(instance, ctypes.byref(count), None)
        if result != _VK_SUCCESS:
            raise RuntimeError(f"vkEnumeratePhysicalDevices(count) failed with VkResult={result}")
        if count.value == 0:
            return []
        handles = (ctypes.c_void_p * count.value)()
        result = loader.vkEnumeratePhysicalDevices(instance, ctypes.byref(count), handles)
        if result != _VK_SUCCESS:
            raise RuntimeError(f"vkEnumeratePhysicalDevices(list) failed with VkResult={result}")
        for handle in handles[: count.value]:
            # VkPhysicalDeviceProperties begins with five uint32 values followed by
            # deviceName[256]. Allocate ample trailing storage for the full struct.
            buffer = ctypes.create_string_buffer(4096)
            loader.vkGetPhysicalDeviceProperties(handle, buffer)
            api_version, _driver, vendor_id, device_id, device_type = (
                int.from_bytes(buffer.raw[offset : offset + 4], "little")
                for offset in (0, 4, 8, 12, 16)
            )
            raw_name = buffer.raw[20:276].split(b"\0", 1)[0]
            name = raw_name.decode("utf-8", errors="replace")
            devices.append(
                VulkanDevice(
                    name=name,
                    vendor=_VENDOR_NAMES.get(vendor_id, f"0x{vendor_id:04x}"),
                    vendor_id=f"0x{vendor_id:04x}",
                    device_id=f"0x{device_id:04x}",
                    device_type=_DEVICE_TYPES.get(device_type, str(device_type)),
                    api_version=_decode_version(api_version),
                )
            )
    finally:
        loader.vkDestroyInstance(instance, None)
    return devices


def probe() -> dict[str, object]:
    """Return a JSON-serializable Vulkan probe result."""
    try:
        devices = enumerate_vulkan_devices()
    except Exception as exc:
        return {
            "vulkan_available": False,
            "devices": [],
            "error": f"{type(exc).__name__}: {exc}",
        }
    return {
        "vulkan_available": True,
        "devices": [asdict(device) for device in devices],
        "error": None,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--require-vendor", choices=("amd", "nvidia"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = probe()
    matching = []
    if args.require_vendor:
        matching = [item for item in result["devices"] if item["vendor"] == args.require_vendor]
        result["required_vendor"] = args.require_vendor
        result["matching_devices"] = matching
        result["ok"] = bool(result["vulkan_available"] and matching)
        exit_code = 0 if result["ok"] else 1
    else:
        exit_code = 0 if result["vulkan_available"] else 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
