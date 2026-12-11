"""Windows job ownership: launcher exit does not orphan its QQ children."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import threading
import sys

DLL_LOCK = threading.Lock()
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
MAX_PATH = 260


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
                '请关闭程序，将完整 ZIP 解压到桌面或下载目录的新文件夹，再打开其中的 GroupRecap.exe；'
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


class _ProcessIdList(ctypes.Structure):
    _fields_ = [('NumberOfAssignedProcesses', wintypes.DWORD),
                ('NumberOfProcessIdsInList', wintypes.DWORD),
                ('ProcessIdList', ctypes.c_size_t * 64)]


class ProcessEntry32W(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD),
                ('cntUsage', wintypes.DWORD),
                ('th32ProcessID', wintypes.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t),
                ('th32ModuleID', wintypes.DWORD),
                ('cntThreads', wintypes.DWORD),
                ('th32ParentProcessID', wintypes.DWORD),
                ('pcPriClassBase', wintypes.LONG),
                ('dwFlags', wintypes.DWORD),
                ('szExeFile', wintypes.WCHAR * MAX_PATH)]


class FixedFileInfo(ctypes.Structure):
    _fields_ = [(name, wintypes.DWORD) for name in (
        'dwSignature', 'dwStrucVersion', 'dwFileVersionMS', 'dwFileVersionLS',
        'dwProductVersionMS', 'dwProductVersionLS', 'dwFileFlagsMask', 'dwFileFlags',
        'dwFileOS', 'dwFileType', 'dwFileSubtype', 'dwFileDateMS', 'dwFileDateLS')]


def find_running_processes(name='QQ.exe', exclude_pids=()):
    """Return PIDs of running Windows processes matching executable name."""
    if sys.platform != 'win32':
        return []
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry32W)]
    k.Process32FirstW.restype = wintypes.BOOL
    k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry32W)]
    k.Process32NextW.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == INVALID_HANDLE_VALUE:
        return []
    excluded = {int(pid) for pid in exclude_pids if pid is not None}
    target = name.lower()
    pids = []
    try:
        entry = ProcessEntry32W()
        entry.dwSize = ctypes.sizeof(ProcessEntry32W)
        if k.Process32FirstW(snapshot, ctypes.byref(entry)):
            while True:
                if entry.szExeFile.lower() == target and entry.th32ProcessID not in excluded:
                    pids.append(int(entry.th32ProcessID))
                if not k.Process32NextW(snapshot, ctypes.byref(entry)):
                    break
    finally:
        k.CloseHandle(snapshot)
    return pids


def file_version(executable):
    """Read Windows PE FileVersion string, or None when unavailable."""
    if sys.platform != 'win32' or not executable:
        return None
    try:
        version = ctypes.WinDLL('version', use_last_error=True)
        version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        version.GetFileVersionInfoW.restype = wintypes.BOOL
        version.VerQueryValueW.argtypes = [
            ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]
        version.VerQueryValueW.restype = wintypes.BOOL
        path = str(executable)
        dummy = wintypes.DWORD()
        size = version.GetFileVersionInfoSizeW(path, ctypes.byref(dummy))
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not version.GetFileVersionInfoW(path, 0, size, buf):
            return None
        ptr = ctypes.c_void_p()
        length = wintypes.UINT()
        if not version.VerQueryValueW(buf, '\\', ctypes.byref(ptr), ctypes.byref(length)):
            return None
        if not ptr.value or length.value < ctypes.sizeof(FixedFileInfo):
            return None
        info = FixedFileInfo.from_address(ptr.value)
        if info.dwSignature != 0xFEEF04BD:
            return None
        major = (info.dwFileVersionMS >> 16) & 0xFFFF
        minor = info.dwFileVersionMS & 0xFFFF
        patch = (info.dwFileVersionLS >> 16) & 0xFFFF
        build = info.dwFileVersionLS & 0xFFFF
        return f'{major}.{minor}.{patch}.{build}' if build else f'{major}.{minor}.{patch}'
    except OSError:
        return None


class OwnedProcess:
    def __init__(self, command, cwd, env, log_path=None):
        issue = startup_issue(command[0])
        if issue:
            raise ValueError(issue)
        self.log_path = Path(log_path) if log_path else None
        self.process = None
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
        def _win_os_error(msg, code):
            err = OSError(None, msg, None, code or None)
            err.evidence = {'subReason': 'process_job_failed', 'failureStage': 'runtime_start',
                            'osError': code or None}
            return err

        ctypes.set_last_error(0)
        self.handle = k.CreateJobObjectW(None, None)
        if not self.handle:
            raise _win_os_error('无法创建 NapCat 进程管理组', ctypes.get_last_error())
        limits = ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ctypes.set_last_error(0)
        if not k.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            err_code = ctypes.get_last_error()
            self.close()
            raise _win_os_error('无法设置 NapCat 进程管理组', err_code)
        try:
            log_file = None
            if self.log_path is not None:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                log_file = self.log_path.open('wb')
            try:
                # PyInstaller changes the DLL search directory to its _internal.
                # QQ must inherit the system search path, not Python's bundled DLLs.
                with DLL_LOCK:
                    directory = ctypes.create_unicode_buffer(32768)
                    length = k.GetDllDirectoryW(len(directory), directory)
                    if length >= len(directory):
                        raise OSError('程序 DLL 路径过长，无法启动 QQ')
                    ctypes.set_last_error(0)
                    if not k.SetDllDirectoryW(None):
                        raise _win_os_error('无法为 QQ 恢复系统 DLL 搜索目录', ctypes.get_last_error())
                    try:
                        stdout_target = log_file if log_file is not None else subprocess.DEVNULL
                        stderr_target = subprocess.STDOUT if log_file is not None else subprocess.DEVNULL
                        self.process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=stdout_target, stderr=stderr_target,
                            creationflags=subprocess.CREATE_NO_WINDOW | 0x00000004)  # CREATE_SUSPENDED
                    finally:
                        k.SetDllDirectoryW(directory.value or None)
            finally:
                # Child inherits the file handle on CreateProcess; close parent copy immediately.
                if log_file is not None:
                    log_file.close()
            ctypes.set_last_error(0)
            if not k.AssignProcessToJobObject(self.handle, int(self.process._handle)):
                err_code = ctypes.get_last_error()
                self.process.terminate()
                raise _win_os_error('无法管理 NapCat 子进程，启动已停止', err_code)
            ntdll = ctypes.WinDLL('ntdll')
            ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
            ntdll.NtResumeProcess.restype = ctypes.c_long
            status = ntdll.NtResumeProcess(int(self.process._handle))
            if status != 0:
                err = OSError('NapCat 启动进程未恢复')
                err.evidence = {'subReason': 'process_job_failed', 'failureStage': 'runtime_start',
                                'exitCode': status}
                raise err
        except Exception:
            self.close()
            raise

    def running(self):
        info = Accounting()
        return bool(self.handle and self.kernel.QueryInformationJobObject(self.handle, 1, ctypes.byref(info), ctypes.sizeof(info), None) and info.ActiveProcesses)

    def pids(self):
        """Return PIDs currently owned by this job object."""
        if not self.handle:
            return set()
        info = _ProcessIdList()
        if self.kernel.QueryInformationJobObject(self.handle, 3, ctypes.byref(info), ctypes.sizeof(info), None):
            count = min(int(info.NumberOfProcessIdsInList), len(info.ProcessIdList))
            return {int(info.ProcessIdList[index]) for index in range(count) if info.ProcessIdList[index]}
        if self.process is not None and self.process.pid:
            return {int(self.process.pid)}
        return set()

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None
