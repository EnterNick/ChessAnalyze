/* GUI launcher for the optional Windows embeddable distribution.
 * All paths come from the directory of this executable. No shell is used.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>
#include <strsafe.h>

#define CAP 32768
static WCHAR folder[CAP], python[CAP], command[CAP];

static int launch_error(void) {
    MessageBoxW(NULL, L"Не удалось открыть приложение. Распакуйте весь архив "
                      L"и оставьте папку py рядом с ChessAnalyze.exe.",
                L"ChessAnalyze", MB_OK | MB_ICONERROR);
    return 1;
}

int WINAPI wWinMain(HINSTANCE current, HINSTANCE previous, LPWSTR args, int show) {
    (void) current;
    (void) previous;
    (void) show;
    DWORD length = GetModuleFileNameW(NULL, folder, CAP);
    if (!length || length >= CAP)
        return launch_error();

    WCHAR *slash = wcsrchr(folder, L'\\');
    if (!slash)
        return launch_error();
    *slash = L'\0';
    if (FAILED(StringCchPrintfW(python, CAP, L"%ls\\py\\pythonw.exe", folder)) ||
        FAILED(StringCchPrintfW(command, CAP, L"\"%ls\" -B \"%ls\\main.py\" %ls",
                                python, folder, args)) || wcslen(command) >= 32767)
        return launch_error();

    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process = {0};
    startup.cb = sizeof(startup);
    if (!CreateProcessW(python, command, NULL, NULL, FALSE, 0,
                        NULL, NULL, &startup, &process))
        return launch_error();

    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(process.hProcess, &code);
    CloseHandle(process.hProcess);
    /* The application already displayed a diagnostic for library errors. */
    if (code == 3)
        return 3;
    return code ? launch_error() : 0;
}
