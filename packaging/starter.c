/*
 * The small program people open: "xKiller Palworld Server Manager".
 *
 * It has one job. It finds the newest version of the app beside itself, loads the Python that came with it, and lets
 * that Python run the app. The app then runs inside this program, so the computer shows it under its own name and icon.
 *
 * The folder looks like this. On a Mac all of it, except for this program, is in Contents/Resources of the app.
 *
 *     xKiller Palworld Server Manager(.exe)   this program
 *     current.txt                             the name of the folder in use
 *     app-2.0.0/python                        Python with its packages, as its makers built it
 *     app-2.0.0/src                           the app, as readable text
 *
 * An update adds a second app folder and changes current.txt. So nothing is replaced while it is in use, and when the
 * new version cannot be loaded, the one before is still there and is used instead.
 *
 * It needs nothing but the system: Python is loaded while it runs, through functions that stay the same for years
 * (PEP 741). tools/build_app.py builds it for every system.
 */

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define UNICODE
#define _CRT_SECURE_NO_WARNINGS
#include <windows.h>
#include <shellapi.h>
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

#define TITLE "xKiller Palworld Server Manager"
#define LONGEST 4096   /* The longest path, in bytes. */
#define MOST 16        /* How many app folders are looked at. */

/* Lets the rest of a command line go to Python itself instead of to the app. The app uses this for its own jobs. */
#define AS_PYTHON "--python"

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

/* Says if a file or folder is there. */
static int exists(const char *strPath)
{
    wchar_t *strWide = to_wide(strPath);
    int intThere = strWide != NULL && GetFileAttributesW(strWide) != INVALID_FILE_ATTRIBUTES;
    free(strWide);
    return intThere;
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

/* Opens a file for reading. */
static FILE *open_file(const char *strPath)
{
    wchar_t *strWide = to_wide(strPath);
    FILE *ptrFile = strWide != NULL ? _wfopen(strWide, L"rb") : NULL;
    free(strWide);
    return ptrFile;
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

/* Says if a file or folder is there. */
static int exists(const char *strPath)
{
    return access(strPath, F_OK) == 0;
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

/* Opens a file for reading. */
static FILE *open_file(const char *strPath)
{
    return fopen(strPath, "rb");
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


/* ---- Finding the app ---- */

/* Only a plain name counts, never a path: current.txt must not lead out of this folder. */
static int is_plain(const char *strName)
{
    const char *strAllowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_";
    return strncmp(strName, "app-", 4) == 0 && strspn(strName, strAllowed) == strlen(strName);
}

/* The folders with a version of the app. The one in current.txt comes first. */
static int find_apps(const char *strTop, char strApps[MOST][256])
{
    char strFile[LONGEST + 32], strCurrent[256] = "", strFound[MOST][256];
    int intCount = 0, intFound, intItem;
    FILE *ptrFile;

    snprintf(strFile, sizeof strFile, "%s" SLASH "current.txt", strTop);
    ptrFile = open_file(strFile);
    if (ptrFile != NULL) {
        if (fgets(strCurrent, sizeof strCurrent, ptrFile) != NULL)
            strCurrent[strcspn(strCurrent, " \r\n")] = '\0';
        fclose(ptrFile);
    }
    if (is_plain(strCurrent))
        strcpy(strApps[intCount++], strCurrent);
    intFound = names_in(strTop, "app-", strFound);
    for (intItem = 0; intItem < intFound && intCount < MOST; intItem++)
        if (is_plain(strFound[intItem]) && strcmp(strFound[intItem], strCurrent) != 0)
            strcpy(strApps[intCount++], strFound[intItem]);
    return intCount;
}

/* Loads the Python of one version. */
static int load_python(const char *strApp, Python *objPython, char *strProgram)
{
    char strFolder[LONGEST + 300], strLibrary[LONGEST + 600], strNames[MOST][256];
    void *ptrLibrary = NULL;
    int intFound, intItem;

#ifdef _WIN32
    /* python315.dll, and not python3.dll, which is only for packages. */
    snprintf(strFolder, sizeof strFolder, "%s\\python", strApp);
    snprintf(strProgram, LONGEST + 600, "%s\\pythonw.exe", strFolder);
    intFound = names_in(strFolder, "python3", strNames);
    for (intItem = 0; intItem < intFound && ptrLibrary == NULL; intItem++) {
        size_t intLength = strlen(strNames[intItem]);
        if (intLength < 12 || strcmp(strNames[intItem] + intLength - 4, ".dll") != 0)
            continue;
#else
    snprintf(strFolder, sizeof strFolder, "%s/python/lib", strApp);
    snprintf(strProgram, LONGEST + 600, "%s/python/bin/python3", strApp);
    intFound = names_in(strFolder, "libpython3.", strNames);
    for (intItem = 0; intItem < intFound && ptrLibrary == NULL; intItem++) {
        if (strncmp(strNames[intItem], "libpython3.so", 13) == 0)
            continue;
#endif
        snprintf(strLibrary, sizeof strLibrary, "%s" SLASH "%s", strFolder, strNames[intItem]);
        ptrLibrary = load(strLibrary);
    }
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


/* ---- Running it ---- */

/* Starts Python the way its own program would start, with the words that follow. Gives the exit code. */
static int run_python(const Python *objPython, const char *strProgram, int intWords, char **lstWords)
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
        objPython->fncSetStrList(ptrConfig, "argv", (size_t)intWords, lstWords) == 0 &&
        objPython->fncStart(ptrConfig) == 0)
        return objPython->fncRunMain();
    objPython->fncGetError(ptrConfig, &strProblem);
    snprintf(strWords, sizeof strWords, "The Python that comes with this app did not start.\n\n%s",
             strProblem != NULL ? strProblem : "It did not say why.");
    tell(strWords);
    return 1;
}

/* Finds the app beside this program and runs it. */
static int run(int intWords, char **lstWords)
{
    static char strApps[MOST][256];
    char strTop[LONGEST], strApp[LONGEST + 300], strProgram[LONGEST + 600];
    char **lstAll = calloc((size_t)intWords + 4, sizeof(char *));
    int intApps, intItem, intAll = 0;
    Python objPython;
    char *ptrEnd;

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
    lstAll[intAll++] = lstWords[0];
    if (intWords > 1 && strcmp(lstWords[1], AS_PYTHON) == 0) {
        intItem = 2;
    } else {
        lstAll[intAll++] = "-m";
        lstAll[intAll++] = "xkpal.start";
        intItem = 1;
    }
    for (; intItem < intWords; intItem++)
        lstAll[intAll++] = lstWords[intItem];

    intApps = find_apps(strTop, strApps);
    for (intItem = 0; intItem < intApps; intItem++) {
        snprintf(strApp, sizeof strApp, "%s" SLASH "%s", strTop, strApps[intItem]);
        if (exists(strApp) && load_python(strApp, &objPython, strProgram))
            return run_python(&objPython, strProgram, intAll, lstAll);
    }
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
    return run(intWords, lstWords);
}

#else

/* Where Linux and a Mac start the program. */
int main(int intWords, char **lstWords)
{
    return run(intWords, lstWords);
}

#endif
