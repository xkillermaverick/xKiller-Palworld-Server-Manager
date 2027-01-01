/*
 * The small program people open: "xKiller Outpost".
 *
 * It has one job. It loads the Python that lies beside it, and lets that Python run the app. The app then runs inside
 * this program, so the computer shows it under its own name and icon.
 *
 * The folder looks like this. On a Mac all of it, except for this program, is in Contents/Resources of the app.
 *
 *     xKiller Outpost(.exe)   this program
 *     python                                  Python with its packages, as its makers built it
 *     app/src                                 the app, as readable text
 *     original.zip                            the program files of the app once more, for the time when somebody changed them
 *
 * Nothing in this folder ever changes, and checking.h makes sure of that before the app runs. app/src/start_app.py looks
 * for a newer version among the user's own files, and only takes one that the makers of the app signed.
 *
 * The app may have found a newer Python on this computer and tried everything with it. Then it opens this program once
 * more with "--use-python LIBRARY PROGRAM" in front, and the app runs on that one. When it cannot be loaded, the Python
 * beside this program does it, as always.
 *
 * It needs nothing but the system: Python is loaded while it runs, through functions that stay the same for years
 * (PEP 741). tools/build_app.py builds it for every system.
 */

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#ifndef UNICODE
#define UNICODE
#endif
#define _CRT_SECURE_NO_WARNINGS
#include <windows.h>
#include <shellapi.h>
#include "preloader.h"
#define SLASH "\\"
#else
#include <dirent.h>
#include <dlfcn.h>
#include <limits.h>
#include <unistd.h>
#define SLASH "/"
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif
#endif

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define TITLE "xKiller Outpost"
#define LONGEST 4096   /* The longest path, in bytes. */
#define MOST 16        /* How many libraries are looked at. */

typedef struct PyInitConfig PyInitConfig;

/* The functions of Python that are used here. */
typedef struct {
    PyInitConfig *(*fncCreate)(void);
    int (*fncSetInt)(PyInitConfig *, const char *, long long);
    int (*fncSetStr)(PyInitConfig *, const char *, const char *);
    int (*fncSetStrList)(PyInitConfig *, const char *, size_t, char *const *);
    int (*fncGetError)(PyInitConfig *, const char **);
    int (*fncStart)(PyInitConfig *);
    int (*fncRunMain)(void);
} Python;


/* ---- What each system does in its own way ---- */

#ifdef _WIN32

/* Turns the app's own form of text into the one of Windows. Free the answer. */
static wchar_t *to_wide(const char *strText)
{
    int intSize = MultiByteToWideChar(CP_UTF8, 0, strText, -1, NULL, 0);
    wchar_t *strWide = calloc((size_t)intSize + 1, sizeof(wchar_t));
    if (strWide != NULL)
        MultiByteToWideChar(CP_UTF8, 0, strText, -1, strWide, intSize);
    return strWide;
}

/* Turns text from Windows into the app's own form. Free the answer. */
static char *to_plain(const wchar_t *strWide)
{
    int intSize = WideCharToMultiByte(CP_UTF8, 0, strWide, -1, NULL, 0, NULL, NULL);
    char *strText = calloc((size_t)intSize + 1, 1);
    if (strText != NULL)
        WideCharToMultiByte(CP_UTF8, 0, strWide, -1, strText, intSize, NULL, NULL);
    return strText;
}

/* The full path of this program. */
static int own_path(char *strPath)
{
    wchar_t strWide[LONGEST];
    DWORD intLength = GetModuleFileNameW(NULL, strWide, LONGEST);
    char *strPlain = (intLength > 0 && intLength < LONGEST) ? to_plain(strWide) : NULL;
    int intGood = strPlain != NULL && strlen(strPlain) < LONGEST;
    if (intGood)
        strcpy(strPath, strPlain);
    free(strPlain);
    return intGood;
}

/* The names in a folder that begin with some letters. Gives how many there are. */
static int names_in(const char *strFolder, const char *strBegin, char strNames[MOST][256])
{
    char strPattern[LONGEST + 300];
    WIN32_FIND_DATAW objItem;
    HANDLE ptrSearch;
    wchar_t *strWide;
    int intCount = 0;

    snprintf(strPattern, sizeof strPattern, "%s\\%s*", strFolder, strBegin);
    strWide = to_wide(strPattern);
    ptrSearch = strWide != NULL ? FindFirstFileW(strWide, &objItem) : INVALID_HANDLE_VALUE;
    free(strWide);
    if (ptrSearch == INVALID_HANDLE_VALUE)
        return 0;
    do {
        char *strName = to_plain(objItem.cFileName);
        if (strName != NULL && strlen(strName) < 256)
            strcpy(strNames[intCount++], strName);
        free(strName);
    } while (intCount < MOST && FindNextFileW(ptrSearch, &objItem));
    FindClose(ptrSearch);
    return intCount;
}

/* Loads a library, which finds the files it needs in its own folder. */
static void *load(const char *strPath)
{
    wchar_t *strWide = to_wide(strPath);
    void *ptrLibrary = strWide != NULL ? (void *)LoadLibraryExW(strWide, NULL, LOAD_WITH_ALTERED_SEARCH_PATH) : NULL;
    free(strWide);
    return ptrLibrary;
}

/* Finds a function in a library. */
static void *function_in(void *ptrLibrary, const char *strName)
{
    return (void *)GetProcAddress((HMODULE)ptrLibrary, strName);
}

/* Shows why the app cannot start. */
static void tell(const char *strWords)
{
    wchar_t *strWide = to_wide(strWords);
    if (strWide != NULL)
        MessageBoxW(NULL, strWide, L"" TITLE, MB_ICONWARNING | MB_SETFOREGROUND);
    free(strWide);
}

#else

/* The full path of this program, also when it was opened through a link. */
static int own_path(char *strPath)
{
    char strFound[LONGEST];
#ifdef __APPLE__
    uint32_t intSize = sizeof strFound;
    if (_NSGetExecutablePath(strFound, &intSize) != 0)
        return 0;
#else
    ssize_t intLength = readlink("/proc/self/exe", strFound, sizeof strFound - 1);
    if (intLength <= 0)
        return 0;
    strFound[intLength] = '\0';
#endif
    return realpath(strFound, strPath) != NULL;
}

/* The names in a folder that begin with some letters. Gives how many there are. */
static int names_in(const char *strFolder, const char *strBegin, char strNames[MOST][256])
{
    DIR *ptrFolder = opendir(strFolder);
    struct dirent *ptrItem;
    int intCount = 0;

    if (ptrFolder == NULL)
        return 0;
    while (intCount < MOST && (ptrItem = readdir(ptrFolder)) != NULL)
        if (strncmp(ptrItem->d_name, strBegin, strlen(strBegin)) == 0 && strlen(ptrItem->d_name) < 256)
            strcpy(strNames[intCount++], ptrItem->d_name);
    closedir(ptrFolder);
    return intCount;
}

/* Loads a library, and lets the packages of Python use what is in it. */
static void *load(const char *strPath)
{
    return dlopen(strPath, RTLD_NOW | RTLD_GLOBAL);
}

/* Finds a function in a library. */
static void *function_in(void *ptrLibrary, const char *strName)
{
    return dlsym(ptrLibrary, strName);
}

/* Shows why the app cannot start. Opened from a menu there is no black window, so a small message is shown too. */
static void tell(const char *strWords)
{
    fprintf(stderr, "%s\n", strWords);
    if (isatty(STDERR_FILENO))
        return;
#ifdef __APPLE__
    execl("/usr/bin/osascript", "osascript", "-e", "on run argv", "-e",
          "display alert \"" TITLE "\" message (item 1 of argv) as warning", "-e", "end run", strWords, (char *)NULL);
#else
    execlp("zenity", "zenity", "--error", "--no-markup", "--title", TITLE, "--text", strWords, (char *)NULL);
    execlp("kdialog", "kdialog", "--title", TITLE, "--error", strWords, (char *)NULL);
    execlp("notify-send", "notify-send", TITLE, strWords, (char *)NULL);
#endif
}

#endif

/* tools/build_app.py gives the fingerprints. Compiled without them, this program runs whatever lies beside it. */
#ifdef LIST_PRINT
#include "checking.h"
#endif

/* Says if the app opens its window with these words. A job in the background, or a start in the tray, asks nobody. */
static int shows_window(int intWords, char **lstWords)
{
    static const char *const lstSilent[] = {
        "--service", "--no-window", "--headless", "--at-boot", "--minimized", "--self-test", "--try", "--fixed",
    };
    int intItem;
    size_t intSilent;

    for (intItem = 1; intItem < intWords; intItem++)
        for (intSilent = 0; intSilent < sizeof lstSilent / sizeof *lstSilent; intSilent++)
            if (lstWords[intItem] != NULL && strcmp(lstWords[intItem], lstSilent[intSilent]) == 0)
                return 0;
    return 1;
}


/* ---- Finding Python ---- */

/* Finds the functions in a library that was loaded. */
static int take_functions(void *ptrLibrary, Python *objPython)
{
    if (ptrLibrary == NULL)
        return 0;
    *(void **)&objPython->fncCreate = function_in(ptrLibrary, "PyInitConfig_Create");
    *(void **)&objPython->fncSetInt = function_in(ptrLibrary, "PyInitConfig_SetInt");
    *(void **)&objPython->fncSetStr = function_in(ptrLibrary, "PyInitConfig_SetStr");
    *(void **)&objPython->fncSetStrList = function_in(ptrLibrary, "PyInitConfig_SetStrList");
    *(void **)&objPython->fncGetError = function_in(ptrLibrary, "PyInitConfig_GetError");
    *(void **)&objPython->fncStart = function_in(ptrLibrary, "Py_InitializeFromInitConfig");
    *(void **)&objPython->fncRunMain = function_in(ptrLibrary, "Py_RunMain");
    return objPython->fncCreate && objPython->fncSetInt && objPython->fncSetStr && objPython->fncSetStrList &&
           objPython->fncGetError && objPython->fncStart && objPython->fncRunMain;
}

/* Loads the Python that lies beside this program. */
static int load_python(const char *strTop, Python *objPython, char *strProgram)
{
    char strFolder[LONGEST + 300], strLibrary[LONGEST + 600], strNames[MOST][256];
    void *ptrLibrary = NULL;
    int intFound, intItem;

#ifdef _WIN32
    /* python315.dll, and not python3.dll, which is only for packages. */
    snprintf(strFolder, sizeof strFolder, "%s\\python", strTop);
    snprintf(strProgram, LONGEST + 600, "%s\\pythonw.exe", strFolder);
    intFound = names_in(strFolder, "python3", strNames);
    for (intItem = 0; intItem < intFound && ptrLibrary == NULL; intItem++) {
        size_t intLength = strlen(strNames[intItem]);
        if (intLength < 12 || strcmp(strNames[intItem] + intLength - 4, ".dll") != 0)
            continue;
#else
    snprintf(strFolder, sizeof strFolder, "%s/python/lib", strTop);
    snprintf(strProgram, LONGEST + 600, "%s/python/bin/python3", strTop);
    intFound = names_in(strFolder, "libpython3.", strNames);
    for (intItem = 0; intItem < intFound && ptrLibrary == NULL; intItem++) {
        if (strncmp(strNames[intItem], "libpython3.so", 13) == 0)
            continue;
#endif
        snprintf(strLibrary, sizeof strLibrary, "%s" SLASH "%s", strFolder, strNames[intItem]);
        ptrLibrary = load(strLibrary);
    }
    return take_functions(ptrLibrary, objPython);
}


/* ---- Running it ---- */

/*
 * Starts Python the way its own program would start, with the words that follow. Gives the exit code.
 * A Python of the computer may have packages of its own. They are left alone: the app brings what it needs.
 */
static int run_python(const Python *objPython, const char *strProgram, int intWords, char **lstWords, int intOwnPackages)
{
    PyInitConfig *ptrConfig = objPython->fncCreate();
    const char *strProblem = NULL;
    char strWords[2048];

    if (ptrConfig == NULL)
        return 1;
    /*
     * With the path of its real program, Python finds its files as usual. The rest of a new configuration keeps out
     * whatever another Python on this computer was told to do.
     */
    if (objPython->fncSetStr(ptrConfig, "executable", strProgram) == 0 &&
        objPython->fncSetInt(ptrConfig, "parse_argv", 1) == 0 &&
        objPython->fncSetInt(ptrConfig, "install_signal_handlers", 1) == 0 &&
        objPython->fncSetInt(ptrConfig, "configure_locale", 1) == 0 &&
        objPython->fncSetInt(ptrConfig, "utf8_mode", 1) == 0 &&
        objPython->fncSetInt(ptrConfig, "site_import", intOwnPackages) == 0 &&
        objPython->fncSetStrList(ptrConfig, "argv", (size_t)intWords, lstWords) == 0 &&
        objPython->fncStart(ptrConfig) == 0)
        return objPython->fncRunMain();
    objPython->fncGetError(ptrConfig, &strProblem);
    snprintf(strWords, sizeof strWords, "Python did not start.\n\n%s",
             strProblem != NULL ? strProblem : "It did not say why.");
    tell(strWords);
    return 1;
}

/* Runs the app that lies beside this program. */
static int run(int intWords, char **lstWords)
{
    char strTop[LONGEST + 16], strStart[LONGEST + 80], strProgram[LONGEST + 600];
    char **lstAll = calloc((size_t)intWords + 3, sizeof(char *));
    Python objPython;
    char *ptrEnd;
    int intItem, intAll = 2, intFrom = 1, intOther;

    if (lstAll == NULL || !own_path(strTop) || (ptrEnd = strrchr(strTop, SLASH[0])) == NULL) {
        tell("This program could not find its own folder.");
        return 1;
    }
    *ptrEnd = '\0';
#ifdef __APPLE__
    /* From Contents/MacOS to Contents/Resources. */
    ptrEnd = strrchr(strTop, '/');
    if (ptrEnd != NULL && strcmp(ptrEnd, "/MacOS") == 0)
        strcpy(ptrEnd, "/Resources");
#endif
#ifdef LIST_PRINT
    if (!untouched(strTop, shows_window(intWords, lstWords)))
        return 1;
#endif
    snprintf(strStart, sizeof strStart, "%s" SLASH "app" SLASH "src" SLASH "start_app.py", strTop);
    lstAll[0] = lstWords[0];
    lstAll[1] = strStart;
    intOther = intWords > 3 && strcmp(lstWords[1], "--use-python") == 0;
    if (intOther) {
        intFrom = 4;
        intOther = strlen(lstWords[3]) < LONGEST && take_functions(load(lstWords[2]), &objPython);
        /* The app hears which one it runs on, because one that cannot be loaded should not be tried again. */
        lstAll[intAll++] = intOther ? "--on-python" : "--no-python";
    }
    for (intItem = intFrom; intItem < intWords; intItem++)
        lstAll[intAll++] = lstWords[intItem];
    if (intOther)
        return run_python(&objPython, lstWords[3], intAll, lstAll, 0);
    if (load_python(strTop, &objPython, strProgram))
        return run_python(&objPython, strProgram, intAll, lstAll, 1);
    tell("The app's own files are missing beside this program. Unpack the whole download, or install the app again.");
    return 1;
}

#ifdef _WIN32

/* Where Windows starts the program. The words come in Windows' form of text. */
int WINAPI wWinMain(HINSTANCE ptrHere, HINSTANCE ptrBefore, LPWSTR strLine, int intShow)
{
    int intWords = 0, intItem;
    wchar_t **lstWide = CommandLineToArgvW(GetCommandLineW(), &intWords);
    char **lstWords = calloc((size_t)intWords + 1, sizeof(char *));

    (void)ptrHere, (void)ptrBefore, (void)strLine, (void)intShow;
    if (lstWide == NULL || lstWords == NULL)
        return 1;
    for (intItem = 0; intItem < intWords; intItem++)
        lstWords[intItem] = to_plain(lstWide[intItem]);
    if (shows_window(intWords, lstWords))
        preloader_begin(L"" TITLE, NULL, L"Software\\xKiller Clan\\" TITLE, intWords > 1 && strcmp(lstWords[1], "--use-python") == 0);
    return run(intWords, lstWords);
}

#else

/* Where Linux and a Mac start the program. */
int main(int intWords, char **lstWords)
{
    return run(intWords, lstWords);
}

#endif
