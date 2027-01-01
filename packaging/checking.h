/*
 * Looks if the app beside this program is the one it was built with, before any of it runs.
 *
 * tools/build_app.py writes three fingerprints into this program: of the list of the app's files (assets/files.json), of
 * app/src/start_app.py, and of original.zip, which holds all of them once more. Only program code counts. Colors,
 * pictures and words may be changed.
 *
 * When something was changed, the originals come back out of original.zip. With a window the person is asked first.
 * Whoever wants an app of their own builds it from the source. That one gets fingerprints of its own, and is as strict
 * about its files as this one.
 *
 * This notices what was done to the files. Whoever controls the computer can also change this program itself. Then it is
 * not the original any more, which its own fingerprint shows (SHA256SUMS.txt of the release).
 */

#include <stdint.h>

#ifndef _WIN32
#include <sys/stat.h>
#include <sys/wait.h>
#endif

#define FILES 4096   /* How many files the list may have. */
#define SHOWN 6      /* How many names a message has. */

typedef struct {
    char *strName;
    char *strPrint;
} Listed;

typedef struct {
    char strNames[SHOWN][200];
    int intCount;
} Changed;


/* ---- Fingerprints: SHA-256, as FIPS 180-4 describes it ---- */

static const uint32_t lstRounds[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01,
    0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
    0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
    0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08,
    0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
};

static uint32_t turn(uint32_t intWord, int intBy)
{
    return (intWord >> intBy) | (intWord << (32 - intBy));
}

/* Takes 64 bytes into the fingerprint. */
static void take_in(uint32_t lstState[8], const unsigned char *bytBlock)
{
    uint32_t lstWords[64], lstNow[8], intOne, intTwo;
    int intItem;

    for (intItem = 0; intItem < 16; intItem++)
        lstWords[intItem] = (uint32_t)bytBlock[intItem * 4] << 24 | (uint32_t)bytBlock[intItem * 4 + 1] << 16 |
                            (uint32_t)bytBlock[intItem * 4 + 2] << 8 | (uint32_t)bytBlock[intItem * 4 + 3];
    for (; intItem < 64; intItem++) {
        intOne = lstWords[intItem - 15];
        intTwo = lstWords[intItem - 2];
        lstWords[intItem] = lstWords[intItem - 16] + (turn(intOne, 7) ^ turn(intOne, 18) ^ (intOne >> 3)) +
                            lstWords[intItem - 7] + (turn(intTwo, 17) ^ turn(intTwo, 19) ^ (intTwo >> 10));
    }
    memcpy(lstNow, lstState, sizeof lstNow);
    for (intItem = 0; intItem < 64; intItem++) {
        intOne = lstNow[7] + (turn(lstNow[4], 6) ^ turn(lstNow[4], 11) ^ turn(lstNow[4], 25)) +
                 ((lstNow[4] & lstNow[5]) ^ (~lstNow[4] & lstNow[6])) + lstRounds[intItem] + lstWords[intItem];
        intTwo = (turn(lstNow[0], 2) ^ turn(lstNow[0], 13) ^ turn(lstNow[0], 22)) +
                 ((lstNow[0] & lstNow[1]) ^ (lstNow[0] & lstNow[2]) ^ (lstNow[1] & lstNow[2]));
        memmove(lstNow + 1, lstNow, 7 * sizeof *lstNow);
        lstNow[4] += intOne;
        lstNow[0] = intOne + intTwo;
    }
    for (intItem = 0; intItem < 8; intItem++)
        lstState[intItem] += lstNow[intItem];
}

/* The fingerprint of some bytes, as 64 letters. */
static void print_of(const unsigned char *bytData, size_t intSize, char strPrint[65])
{
    uint32_t lstState[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    unsigned char bytEnd[128] = {0};
    size_t intAt, intRest = intSize % 64, intLast = intRest < 56 ? 64 : 128;
    uint64_t intBits = (uint64_t)intSize * 8;
    int intItem;

    for (intAt = 0; intAt + 64 <= intSize; intAt += 64)
        take_in(lstState, bytData + intAt);
    memcpy(bytEnd, bytData + intAt, intRest);
    bytEnd[intRest] = 0x80;
    for (intItem = 0; intItem < 8; intItem++)
        bytEnd[intLast - 1 - (size_t)intItem] = (unsigned char)(intBits >> (intItem * 8));
    for (intAt = 0; intAt < intLast; intAt += 64)
        take_in(lstState, bytEnd + intAt);
    for (intItem = 0; intItem < 8; intItem++)
        snprintf(strPrint + intItem * 8, 9, "%08x", lstState[intItem]);
}


/* ---- Files ---- */

static FILE *open_file(const char *strPath)
{
#ifdef _WIN32
    wchar_t *strWide = to_wide(strPath);
    FILE *filData = strWide != NULL ? _wfopen(strWide, L"rb") : NULL;
    free(strWide);
    return filData;
#else
    return fopen(strPath, "rb");
#endif
}

/* All of a file, with a zero behind it. Free the answer. NULL when it cannot be read. */
static unsigned char *read_file(const char *strPath, size_t *intSize)
{
    FILE *filData = open_file(strPath);
    unsigned char *bytData = NULL;
    long intLong;

    if (filData == NULL)
        return NULL;
    if (fseek(filData, 0, SEEK_END) == 0 && (intLong = ftell(filData)) >= 0 && fseek(filData, 0, SEEK_SET) == 0 &&
        (bytData = malloc((size_t)intLong + 1)) != NULL) {
        *intSize = fread(bytData, 1, (size_t)intLong, filData);
        bytData[*intSize] = 0;
        if (*intSize != (size_t)intLong) {
            free(bytData);
            bytData = NULL;
        }
    }
    fclose(filData);
    return bytData;
}

/* Windows and git can change the ends of lines in a text, which is no difference here. Gives the new size. */
static size_t plain_ends(unsigned char *bytData, size_t intSize)
{
    size_t intFrom, intTo = 0;

    for (intFrom = 0; intFrom < intSize; intFrom++)
        if (!(bytData[intFrom] == '\r' && intFrom + 1 < intSize && bytData[intFrom + 1] == '\n'))
            bytData[intTo++] = bytData[intFrom];
    bytData[intTo] = 0;
    return intTo;
}

/* Says if a file is the one with this fingerprint. One that is there and cannot be read says nothing about a change. */
static int is_file(const char *strPath, const char *strPrint)
{
    size_t intSize = 0;
    unsigned char *bytData = read_file(strPath, &intSize);
    char strNow[65];

    if (bytData == NULL) {
#ifdef _WIN32
        wchar_t *strWide = to_wide(strPath);
        DWORD intKind = strWide != NULL ? GetFileAttributesW(strWide) : INVALID_FILE_ATTRIBUTES;
        free(strWide);
        return intKind != INVALID_FILE_ATTRIBUTES && !(intKind & FILE_ATTRIBUTE_DIRECTORY);
#else
        struct stat objLook;
        return stat(strPath, &objLook) == 0 && S_ISREG(objLook.st_mode);
#endif
    }
    intSize = plain_ends(bytData, intSize);
    print_of(bytData, intSize, strNow);
    free(bytData);
    return strcmp(strNow, strPrint) == 0;
}


/* ---- Comparing ---- */

static int ends_with(const char *strText, const char *strEnd)
{
    size_t intText = strlen(strText), intEnd = strlen(strEnd);
    return intText >= intEnd && strcmp(strText + intText - intEnd, strEnd) == 0;
}

/* Says if Python or the control panel would run a file with this name. The same kinds as in core/ownfiles.py. */
static int is_code(const char *strName)
{
    static const char *const lstEnds[] = {".py", ".pyw", ".pyc", ".pyd", ".so", ".js"};
    size_t intItem;

    for (intItem = 0; intItem < sizeof lstEnds / sizeof *lstEnds; intItem++)
        if (ends_with(strName, lstEnds[intItem]))
            return 1;
    return 0;
}

static void note(Changed *objChanged, const char *strName)
{
    if (objChanged->intCount < SHOWN)
        snprintf(objChanged->strNames[objChanged->intCount], sizeof objChanged->strNames[0], "%s", strName);
    objChanged->intCount++;
}

/* Reads the list: {"name": "fingerprint", ...}. It was compared before, so it is exactly as it was written. */
static int read_list(char *strText, Listed *lstFiles)
{
    int intCount = 0;
    char *ptrAt = strText;

    while (intCount < FILES) {
        char *ptrName = strchr(ptrAt, '"'), *ptrEnd, *ptrPrint;
        if (ptrName == NULL || (ptrEnd = strchr(ptrName + 1, '"')) == NULL || (ptrPrint = strchr(ptrEnd + 1, '"')) == NULL ||
            (ptrAt = strchr(ptrPrint + 1, '"')) == NULL)
            break;
        *ptrEnd = *ptrAt = '\0';
        lstFiles[intCount].strName = ptrName + 1;
        lstFiles[intCount++].strPrint = ptrPrint + 1;
        ptrAt++;
    }
    return intCount;
}

/* Goes through a folder for code that is not in the list. strBelow is the way to it from app/src. */
static void find_more(const char *strSource, const char *strBelow, const Listed *lstFiles, int intCount, Changed *objChanged);

static void look_at(const char *strSource, const char *strBelow, const char *strName, int intFolder, const Listed *lstFiles,
                    int intCount, Changed *objChanged)
{
    char strWhole[LONGEST];
    int intItem;

    if (strcmp(strName, ".") == 0 || strcmp(strName, "..") == 0 || strcmp(strName, "__pycache__") == 0)
        return;
    snprintf(strWhole, sizeof strWhole, "%s%s%s", strBelow, *strBelow ? "/" : "", strName);
    if (intFolder) {
        find_more(strSource, strWhole, lstFiles, intCount, objChanged);
        return;
    }
    if (!is_code(strName) || strcmp(strWhole, "start_app.py") == 0)
        return;
    if (strncmp(strWhole, "xkpal/", 6) == 0)
        for (intItem = 0; intItem < intCount; intItem++)
            if (strcmp(lstFiles[intItem].strName, strWhole + 6) == 0)
                return;
    note(objChanged, strWhole);
}

static void find_more(const char *strSource, const char *strBelow, const Listed *lstFiles, int intCount, Changed *objChanged)
{
    char strFolder[LONGEST * 2];
#ifdef _WIN32
    WIN32_FIND_DATAW objItem;
    HANDLE ptrSearch;
    wchar_t *strWide;

    snprintf(strFolder, sizeof strFolder, "%s\\%s%s*", strSource, strBelow, *strBelow ? "\\" : "");
    strWide = to_wide(strFolder);
    ptrSearch = strWide != NULL ? FindFirstFileW(strWide, &objItem) : INVALID_HANDLE_VALUE;
    free(strWide);
    if (ptrSearch == INVALID_HANDLE_VALUE)
        return;
    do {
        char *strName = to_plain(objItem.cFileName);
        if (strName != NULL)
            look_at(strSource, strBelow, strName, (objItem.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0, lstFiles,
                    intCount, objChanged);
        free(strName);
    } while (FindNextFileW(ptrSearch, &objItem));
    FindClose(ptrSearch);
#else
    DIR *ptrFolder;
    struct dirent *ptrItem;
    struct stat objLook;
    char strItem[LONGEST * 3];

    snprintf(strFolder, sizeof strFolder, "%s/%s", strSource, strBelow);
    if ((ptrFolder = opendir(strFolder)) == NULL)
        return;
    while ((ptrItem = readdir(ptrFolder)) != NULL) {
        snprintf(strItem, sizeof strItem, "%s/%s", strFolder, ptrItem->d_name);
        if (stat(strItem, &objLook) == 0)
            look_at(strSource, strBelow, ptrItem->d_name, S_ISDIR(objLook.st_mode), lstFiles, intCount, objChanged);
    }
    closedir(ptrFolder);
#endif
}

/* Compares everything. Gives how many files are not as they were published. */
static int compare(const char *strTop, Changed *objChanged)
{
    static Listed lstFiles[FILES];
    char strSource[LONGEST + 40], strPath[LONGEST * 2];
    unsigned char *bytList;
    size_t intSize = 0;
    int intCount, intItem;

    memset(objChanged, 0, sizeof *objChanged);
    snprintf(strSource, sizeof strSource, "%s" SLASH "app" SLASH "src", strTop);
    snprintf(strPath, sizeof strPath, "%s/start_app.py", strSource);
    if (!is_file(strPath, START_PRINT))
        note(objChanged, "start_app.py");
#ifdef SIGN_PRINT
    /* The signature of the makers, with which the app checks its updates. */
    snprintf(strPath, sizeof strPath, "%s/xkpal/assets/files.sig", strSource);
    if (!is_file(strPath, SIGN_PRINT))
        note(objChanged, "xkpal/assets/files.sig");
#endif
    snprintf(strPath, sizeof strPath, "%s/xkpal/assets/files.json", strSource);
    if (!is_file(strPath, LIST_PRINT) || (bytList = read_file(strPath, &intSize)) == NULL) {
        note(objChanged, "xkpal/assets/files.json");
        return objChanged->intCount;
    }
    intCount = read_list((char *)bytList, lstFiles);
    for (intItem = 0; intItem < intCount; intItem++) {
        if (!is_code(lstFiles[intItem].strName))
            continue;
        snprintf(strPath, sizeof strPath, "%s/xkpal/%s", strSource, lstFiles[intItem].strName);
        if (!is_file(strPath, lstFiles[intItem].strPrint))
            note(objChanged, lstFiles[intItem].strName);
    }
    find_more(strSource, "", lstFiles, intCount, objChanged);
    free(bytList);
    return objChanged->intCount;
}


/* ---- Putting the originals back ---- */

/* Asks a question with two answers. Without a window there is nobody to ask, and the answer is yes. */
static int agrees(const char *strWords)
{
#ifdef _WIN32
    wchar_t *strWide = to_wide(strWords);
    int intAnswer = strWide != NULL ? MessageBoxW(NULL, strWide, L"" TITLE, MB_YESNO | MB_ICONWARNING | MB_SETFOREGROUND) : IDNO;
    free(strWide);
    return intAnswer == IDYES;
#else
    int intEnd = 0;
    pid_t intChild;

#ifndef __APPLE__
    if (getenv("DISPLAY") == NULL && getenv("WAYLAND_DISPLAY") == NULL)
        return 1;
#endif
    if ((intChild = fork()) == 0) {
#ifdef __APPLE__
        execl("/usr/bin/osascript", "osascript", "-e", "on run argv", "-e",
              "display alert \"" TITLE "\" message (item 1 of argv) as warning buttons {\"Close\", \"Put them back\"} "
              "default button 2 cancel button 1",
              "-e", "end run", strWords, (char *)NULL);
#else
        execlp("zenity", "zenity", "--question", "--no-markup", "--title", TITLE, "--text", strWords, (char *)NULL);
        execlp("kdialog", "kdialog", "--title", TITLE, "--yesno", strWords, (char *)NULL);
#endif
        /* Nothing here can ask. */
        _exit(0);
    }
    return intChild < 0 || (waitpid(intChild, &intEnd, 0) == intChild && WIFEXITED(intEnd) && WEXITSTATUS(intEnd) == 0);
#endif
}

/* Lets the Python beside this program unpack original.zip, and waits for it. Says if it worked. */
static int unpack(const char *strTop, const char *strSpare, int intWindow)
{
#ifdef _WIN32
    char strLine[LONGEST * 4], strProgram[LONGEST + 40];
    wchar_t *strWide, *strWideProgram;
    STARTUPINFOW objHow = {0};
    PROCESS_INFORMATION objRuns = {0};
    DWORD intEnd = 1;

    objHow.cb = sizeof objHow;
    snprintf(strProgram, sizeof strProgram, "%s\\python\\pythonw.exe", strTop);
    snprintf(strLine, sizeof strLine, "\"%s\" -I \"%s\" \"%s\"", strProgram, strSpare, strTop);
    strWide = to_wide(strLine);
    strWideProgram = to_wide(strProgram);
    if (strWide != NULL && strWideProgram != NULL &&
        CreateProcessW(strWideProgram, strWide, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, NULL, &objHow, &objRuns)) {
        WaitForSingleObject(objRuns.hProcess, INFINITE);
        GetExitCodeProcess(objRuns.hProcess, &intEnd);
        CloseHandle(objRuns.hThread);
        CloseHandle(objRuns.hProcess);
    }
    if (intEnd != 0 && intWindow && strWide != NULL && strWideProgram != NULL) {
        /* The app was installed for everybody, so an administrator has to allow it. */
        SHELLEXECUTEINFOW objAsk = {0};
        objAsk.cbSize = sizeof objAsk;
        objAsk.fMask = SEE_MASK_NOCLOSEPROCESS;
        objAsk.lpVerb = L"runas";
        objAsk.lpFile = strWideProgram;
        objAsk.lpParameters = strWide + wcslen(strWideProgram) + 3;
        objAsk.nShow = SW_HIDE;
        if (ShellExecuteExW(&objAsk) && objAsk.hProcess != NULL) {
            WaitForSingleObject(objAsk.hProcess, INFINITE);
            GetExitCodeProcess(objAsk.hProcess, &intEnd);
            CloseHandle(objAsk.hProcess);
        }
    }
    free(strWide);
    free(strWideProgram);
    return intEnd == 0;
#else
    char strProgram[LONGEST + 40];
    int intEnd = 1;
    pid_t intChild;

    (void)intWindow;
    snprintf(strProgram, sizeof strProgram, "%s/python/bin/python3", strTop);
    if ((intChild = fork()) == 0) {
        execl(strProgram, strProgram, "-I", strSpare, strTop, (char *)NULL);
        _exit(1);
    }
    return intChild > 0 && waitpid(intChild, &intEnd, 0) == intChild && WIFEXITED(intEnd) && WEXITSTATUS(intEnd) == 0;
#endif
}

/* Says if the app may run: it is as it was published, or it is so again. */
static int untouched(const char *strTop, int intWindow)
{
    static Changed objChanged;
    char strSpare[LONGEST + 40], strWords[3000];
    int intItem;
    size_t intUsed;

    if (compare(strTop, &objChanged) == 0)
        return 1;
    intUsed = (size_t)snprintf(strWords, sizeof strWords, "Program files of this app were changed:\n\n");
    for (intItem = 0; intItem < objChanged.intCount && intItem < SHOWN; intItem++)
        intUsed += (size_t)snprintf(strWords + intUsed, sizeof strWords - intUsed, "%s\n", objChanged.strNames[intItem]);
    if (objChanged.intCount > SHOWN)
        intUsed += (size_t)snprintf(strWords + intUsed, sizeof strWords - intUsed, "and %d more\n", objChanged.intCount - SHOWN);
    snprintf(strWords + intUsed, sizeof strWords - intUsed,
             "\nPut the originals back? Your settings, servers and backups stay, and the changed files are kept in a folder "
             "beside the app.\n\nFor an app of your own, build it from the source on GitHub.");
    fprintf(stderr, "%s\n", strWords);
    if (intWindow && !agrees(strWords))
        return 0;
    snprintf(strSpare, sizeof strSpare, "%s" SLASH "original.zip", strTop);
    if (is_file(strSpare, SPARE_PRINT) && unpack(strTop, strSpare, intWindow) && compare(strTop, &objChanged) == 0)
        return 1;
    snprintf(strWords, sizeof strWords, "The original files could not be put back. Install the app again. "
                                        "Your settings, servers and backups stay.");
    if (intWindow)
        tell(strWords);
    else
        fprintf(stderr, "%s\n", strWords);
    return 0;
}
