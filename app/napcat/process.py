"""Windows job ownership: launcher exit does not orphan its QQ children."""
import ctypes
from ctypes import wintypes
import subprocess
import threading
import sys

DLL_LOCK = threading.Lock()


def _sid_integrity(advapi, sid):
    advapi.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    advapi.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
    count = advapi.GetSidSubAuthorityCount(sid)[0]
    return advapi.GetSidSubAuthority(sid, count - 1)[0] if count else None


def integrity_levels(executable):
    """Read process/image integrity labels; never change tokens or file ACLs."""
    if sys.platform != 'win32':
        return None, None
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    adv = ctypes.WinDLL('advapi32', use_last_error=True)
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.LocalFree.argtypes = [ctypes.c_void_p]
    adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p]
    adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    token = wintypes.HANDLE()
    process_level, image_level = None, None
    if adv.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(token)):
        try:
            size = wintypes.DWORD()
            adv.GetTokenInformation(token, 25, None, 0, ctypes.byref(size))  # TokenIntegrityLevel
            buffer = ctypes.create_string_buffer(size.value)
            if adv.GetTokenInformation(token, 25, buffer, len(buffer), ctypes.byref(size)):
                sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
                process_level = _sid_integrity(adv, sid)
        finally:
            k.CloseHandle(token)
    # An executable in a directory with an inherited Low label starts at Low
    # even when its parent is Medium. ZIP extraction to a normal folder avoids
    # inheriting the development directory's security metadata.
    adv.GetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    adv.GetNamedSecurityInfoW.restype = wintypes.DWORD
    adv.GetAce.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    sacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    result = adv.GetNamedSecurityInfoW(str(executable), 1, 0x10, None, None, None,
                                     ctypes.byref(sacl), ctypes.byref(descriptor))
    try:
        if result == 0 and sacl.value:
            count = ctypes.c_ushort.from_address(sacl.value + 4).value
            for index in range(count):
                ace = ctypes.c_void_p()
                if adv.GetAce(sacl, index, ctypes.byref(ace)) and ctypes.c_ubyte.from_address(ace.value).value == 0x11:
                    image_level = _sid_integrity(adv, ace.value + 8)
                    break
    finally:
        if descriptor.value:
            k.LocalFree(descriptor)
    return process_level, image_level


def startup_issue(executable):
    process_level, image_level = integrity_levels(executable)
    if any(level is not None and level < 8192 for level in (process_level, image_level)):
        return ('当前程序或 NapCat 位于 Windows 低完整性环境，QQ 无法创建隔离窗口。'
                '请关闭程序，将完整 ZIP 解压到桌面或下载目录的新文件夹，再打开其中的 GroupReport.exe；'
                '请勿直接复制旧 EXE 或继续使用原构建目录')
    return ''


class BasicLimits(ctypes.Structure):
    _fields_ = [('PerProcessUserTimeLimit', ctypes.c_longlong), ('PerJobUserTimeLimit', ctypes.c_longlong),
                ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]


class IOCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in ('ReadOperationCount', 'WriteOperationCount',
                 'OtherOperationCount', 'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [('BasicLimitInformation', BasicLimits), ('IoInfo', IOCounters),
                ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]


class Accounting(ctypes.Structure):
    _fields_ = [(name, ctypes.c_longlong) for name in ('TotalUserTime', 'TotalKernelTime', 'ThisPeriodTotalUserTime', 'ThisPeriodTotalKernelTime')] + [
        (name, wintypes.DWORD) for name in ('TotalPageFaultCount', 'TotalProcesses', 'ActiveProcesses', 'TotalTerminatedProcesses')]


class OwnedProcess:
    def __init__(self, command, cwd, env):
        issue = startup_issue(command[0])
        if issue:
            raise ValueError(issue)
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        k = self.kernel
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.GetDllDirectoryW.argtypes = [wintypes.DWORD, wintypes.LPWSTR]
        k.SetDllDirectoryW.argtypes = [wintypes.LPCWSTR]
        self.handle = k.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError('无法创建 NapCat 进程管理组')
        limits = ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            self.close()
            raise OSError('无法设置 NapCat 进程管理组')
        try:
            # PyInstaller changes the DLL search directory to its _internal.
            # QQ must inherit the system search path, not Python's bundled DLLs.
            with DLL_LOCK:
                directory = ctypes.create_unicode_buffer(32768)
                length = k.GetDllDirectoryW(len(directory), directory)
                if length >= len(directory):
                    raise OSError('程序 DLL 路径过长，无法启动 QQ')
                if not k.SetDllDirectoryW(None):
                    raise OSError('无法为 QQ 恢复系统 DLL 搜索目录')
                try:
                    self.process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW | 0x00000004)  # CREATE_SUSPENDED
                finally:
                    k.SetDllDirectoryW(directory.value or None)
            if not k.AssignProcessToJobObject(self.handle, int(self.process._handle)):
                self.process.terminate()
                raise OSError('无法管理 NapCat 子进程，启动已停止')
            ntdll = ctypes.WinDLL('ntdll')
            ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
            ntdll.NtResumeProcess.restype = ctypes.c_long
            if ntdll.NtResumeProcess(int(self.process._handle)) != 0:
                raise OSError('NapCat 启动进程未恢复')
        except Exception:
            self.close()
            raise

    def running(self):
        info = Accounting()
        return bool(self.handle and self.kernel.QueryInformationJobObject(self.handle, 1, ctypes.byref(info), ctypes.sizeof(info), None) and info.ActiveProcesses)

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None
