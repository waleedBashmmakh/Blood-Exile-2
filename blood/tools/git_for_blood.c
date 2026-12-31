/* Blood 0.0.28 gives git the config file "NUL", which Git for Windows 2.56 refuses. This passes everything on to git
   with an empty file in its place. env.sh builds it once and points BLOOD_GIT to it. */
#include <windows.h>
#include <wchar.h>

static void mend(const wchar_t *name, const wchar_t *empty) {
    wchar_t now[MAX_PATH];
    DWORD n = GetEnvironmentVariableW(name, now, MAX_PATH);
    if (n && n < MAX_PATH && !_wcsicmp(now, L"NUL")) SetEnvironmentVariableW(name, empty);
}

int wmain(void) {
    wchar_t empty[MAX_PATH], *line = GetCommandLineW();
    DWORD code = 1, n = GetModuleFileNameW(NULL, empty, MAX_PATH - 8);
    wcscpy_s(empty + n, MAX_PATH - n, L".conf");
    CloseHandle(CreateFileW(empty, GENERIC_WRITE, 3, NULL, OPEN_ALWAYS, 0, NULL));
    mend(L"GIT_CONFIG_GLOBAL", empty);
    mend(L"GIT_CONFIG_SYSTEM", empty);
    if (*line == L'"') { line = wcschr(line + 1, L'"'); line = line ? line + 1 : L""; }
    else while (*line && *line != L' ' && *line != L'\t') line++;
    static wchar_t all[32768];
    if (swprintf_s(all, 32768, L"git.exe%s", line) < 0) return 1;
    STARTUPINFOW s = {sizeof s};
    PROCESS_INFORMATION p;
    if (!CreateProcessW(NULL, all, NULL, NULL, TRUE, 0, NULL, NULL, &s, &p)) return 127;
    WaitForSingleObject(p.hProcess, INFINITE);
    GetExitCodeProcess(p.hProcess, &code);
    return (int)code;
}
