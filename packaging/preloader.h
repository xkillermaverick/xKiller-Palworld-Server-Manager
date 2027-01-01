/*
 * The preloader: the logo, whose two halves come together, the name of the program, and a ring that turns until the
 * program's own window is there. It is native Windows, so it stands on the screen right after the double click, long
 * before anything larger is loaded. It draws in a thread of its own, so the ring turns evenly while the program works.
 *
 * It needs the icon of the program as resource 1, and the libraries gdiplus, gdi32, user32 and advapi32.
 * With a commercial license it shows somebody's own logo and text, which the program wrote down in the registry.
 * A click ends it. Somebody who turned animations off in Windows, or the start screen off in the program, never sees it.
 */
#ifndef PRELOADER_H
#define PRELOADER_H

#include <windows.h>

#ifndef SPI_GETCLIENTAREAANIMATION
#define SPI_GETCLIENTAREAANIMATION 0x1042 /* Since Windows Vista. An older one does not know the question. */
#endif

#define PRELOADER_CLASS L"xKillerPreloader"
#define PRELOADER_WIDE 380
#define PRELOADER_HIGH 270
#define PRELOADER_LOGO 96
#define PRELOADER_ICON 256     /* The largest picture in the icon. */
#define PRELOADER_RING 30
#define PRELOADER_APART 74      /* How far each half stands from its place at first. */
#define PRELOADER_CUT 42        /* Where the logo is cut, between the arrow and the K. */
#define PRELOADER_MEET 620      /* Milliseconds until the halves meet. */
#define PRELOADER_TURN 900      /* Milliseconds for one turn of the ring. */
#define PRELOADER_GONE 180      /* Milliseconds to fade out. */
#define PRELOADER_LONGEST 30000 /* Something went wrong when there is still no window after this long. */

/* GDI+ has its names in a header for C++ only. These are the ones used here. */
typedef struct { UINT32 intVersion; void *ptrSpeak; BOOL blnNoThread; BOOL blnNoCodecs; } PreloaderGdip;
typedef struct { float dblX, dblY, dblWide, dblHigh; } PreloaderBox;
int WINAPI GdiplusStartup(ULONG_PTR *, const PreloaderGdip *, void *);
int WINAPI GdipCreateFromHDC(HDC, void **);
int WINAPI GdipDeleteGraphics(void *);
int WINAPI GdipSetSmoothingMode(void *, int);
int WINAPI GdipSetTextRenderingHint(void *, int);
int WINAPI GdipCreateSolidFill(DWORD, void **);
int WINAPI GdipDeleteBrush(void *);
int WINAPI GdipCreatePen1(DWORD, float, int, void **);
int WINAPI GdipSetPenStartCap(void *, int);
int WINAPI GdipSetPenEndCap(void *, int);
int WINAPI GdipDeletePen(void *);
int WINAPI GdipDrawArc(void *, void *, float, float, float, float, float, float);
int WINAPI GdipCreatePath(int, void **);
int WINAPI GdipAddPathArc(void *, float, float, float, float, float, float);
int WINAPI GdipClosePathFigure(void *);
int WINAPI GdipFillPath(void *, void *, void *);
int WINAPI GdipDeletePath(void *);
int WINAPI GdipCreateFontFamilyFromName(const WCHAR *, void *, void **);
int WINAPI GdipGetGenericFontFamilySansSerif(void **);
int WINAPI GdipCreateFont(const void *, float, int, int, void **);
int WINAPI GdipDeleteFont(void *);
int WINAPI GdipCreateStringFormat(int, WORD, void **);
int WINAPI GdipSetStringFormatAlign(void *, int);
int WINAPI GdipDeleteStringFormat(void *);
int WINAPI GdipCreateBitmapFromFile(const WCHAR *, void **);
int WINAPI GdipCreateHICONFromBitmap(void *, HICON *);
int WINAPI GdipDisposeImage(void *);
int WINAPI GdipDrawString(void *, const WCHAR *, int, const void *, const PreloaderBox *, const void *, const void *);

/* What the thread needs to know. */
static struct {
    const WCHAR *strTitle;      /* The name under the logo. */
    const WCHAR *strUntil;      /* It ends when a window with a title that begins like this is there. */
    BOOL blnDark;
    BOOL blnClicked;
    BOOL blnFound;
    DWORD intFrom;              /* How much of it was seen already, in milliseconds. */
    int intDots;                /* 96 for a normal screen, more for a fine one. */
    WCHAR strText[82];          /* Somebody's own text, or nothing. */
    WCHAR strLogo[MAX_PATH];    /* The file with somebody's own logo, or nothing. */
    HWND ptrWindow;
} objPreloader;

/* A length on this screen. */
static int preloader_size(int intLength)
{
    return MulDiv(intLength, objPreloader.intDots, 96);
}

/* A number in the registry of this user, or another one when there is none. */
static DWORD preloader_choice(const WCHAR *strPlace, const WCHAR *strName, DWORD intElse)
{
    HKEY ptrKey;
    DWORD intValue = intElse, intSize = sizeof intValue, intKind = 0;

    if (RegOpenKeyExW(HKEY_CURRENT_USER, strPlace, 0, KEY_QUERY_VALUE, &ptrKey) != ERROR_SUCCESS)
        return intElse;
    if (RegQueryValueExW(ptrKey, strName, NULL, &intKind, (BYTE *)&intValue, &intSize) != ERROR_SUCCESS || intKind != REG_DWORD)
        intValue = intElse;
    RegCloseKey(ptrKey);
    return intValue;
}

/* A text in the registry of this user. It stays empty when there is none, or when it is too long. */
static void preloader_words(const WCHAR *strPlace, const WCHAR *strName, WCHAR *strInto, DWORD intRoom)
{
    HKEY ptrKey;
    DWORD intSize = (intRoom - 1) * sizeof(WCHAR), intKind = 0;

    ZeroMemory(strInto, intRoom * sizeof(WCHAR));
    if (RegOpenKeyExW(HKEY_CURRENT_USER, strPlace, 0, KEY_QUERY_VALUE, &ptrKey) != ERROR_SUCCESS)
        return;
    if (RegQueryValueExW(ptrKey, strName, NULL, &intKind, (BYTE *)strInto, &intSize) != ERROR_SUCCESS || intKind != REG_SZ)
        ZeroMemory(strInto, intRoom * sizeof(WCHAR));
    RegCloseKey(ptrKey);
}

/* Somebody's own logo as an icon, or nothing when the file is gone or no picture. */
static HICON preloader_own(void)
{
    void *ptrPicture = NULL;
    HICON ptrIcon = NULL;

    if (objPreloader.strLogo[0] == 0 || GdipCreateBitmapFromFile(objPreloader.strLogo, &ptrPicture) != 0)
        return NULL;
    if (GdipCreateHICONFromBitmap(ptrPicture, &ptrIcon) != 0)
        ptrIcon = NULL;
    GdipDisposeImage(ptrPicture);
    return ptrIcon;
}

/* A click on it, and nothing else. */
static LRESULT CALLBACK preloader_hears(HWND ptrWindow, UINT intWhat, WPARAM intWord, LPARAM intLong)
{
    if (intWhat == WM_LBUTTONDOWN)
        objPreloader.blnClicked = TRUE;
    return DefWindowProcW(ptrWindow, intWhat, intWord, intLong);
}

/* Looks at one window of the screen: is it the one this is waiting for? */
static BOOL CALLBACK preloader_looks(HWND ptrWindow, LPARAM intUnused)
{
    WCHAR strTitle[200];
    RECT recPlace;
    DWORD intProcess = 0;
    int intAt = 0;

    (void)intUnused;
    if (ptrWindow == objPreloader.ptrWindow || !IsWindowVisible(ptrWindow))
        return TRUE;
    if (objPreloader.strUntil != NULL) {
        GetWindowTextW(ptrWindow, strTitle, 200);
        while (objPreloader.strUntil[intAt] != 0 && objPreloader.strUntil[intAt] == strTitle[intAt])
            intAt++;
        objPreloader.blnFound = objPreloader.strUntil[intAt] == 0;
        return !objPreloader.blnFound;
    }
    /* A window of this very program. The small hidden ones that libraries make do not count. */
    GetWindowThreadProcessId(ptrWindow, &intProcess);
    if (intProcess == GetCurrentProcessId() && GetWindowRect(ptrWindow, &recPlace) &&
        recPlace.right - recPlace.left > 200 && recPlace.bottom - recPlace.top > 100)
        objPreloader.blnFound = TRUE;
    return !objPreloader.blnFound;
}

/* Fills a card with round corners. */
static void preloader_card(void *ptrCanvas, int intWide, int intHigh)
{
    void *ptrPath = NULL, *ptrFill = NULL;
    float dblRound = (float)preloader_size(48), dblRight = (float)intWide - dblRound, dblFoot = (float)intHigh - dblRound;

    GdipCreatePath(0, &ptrPath);
    GdipAddPathArc(ptrPath, 0, 0, dblRound, dblRound, 180, 90);
    GdipAddPathArc(ptrPath, dblRight, 0, dblRound, dblRound, 270, 90);
    GdipAddPathArc(ptrPath, dblRight, dblFoot, dblRound, dblRound, 0, 90);
    GdipAddPathArc(ptrPath, 0, dblFoot, dblRound, dblRound, 90, 90);
    GdipClosePathFigure(ptrPath);
    GdipCreateSolidFill(objPreloader.blnDark ? 0xFF1C1C1E : 0xFFF5F5F7, &ptrFill);
    GdipFillPath(ptrCanvas, ptrFill, ptrPath);
    GdipDeleteBrush(ptrFill);
    GdipDeletePath(ptrPath);
}

/* Writes the name below the logo. */
static void preloader_name(void *ptrCanvas, int intWide)
{
    void *ptrFamily = NULL, *ptrFont = NULL, *ptrMiddle = NULL, *ptrInk = NULL;
    PreloaderBox recPlace;

    recPlace.dblX = (float)preloader_size(12);
    recPlace.dblY = (float)preloader_size(164);
    recPlace.dblWide = (float)(intWide - 2 * preloader_size(12));
    recPlace.dblHigh = (float)preloader_size(34);
    if (GdipCreateFontFamilyFromName(L"Segoe UI Semibold", NULL, &ptrFamily) != 0)
        GdipGetGenericFontFamilySansSerif(&ptrFamily);
    GdipCreateFont(ptrFamily, (float)preloader_size(19), 0, 2, &ptrFont);
    GdipCreateStringFormat(0x1000, 0, &ptrMiddle);
    GdipSetStringFormatAlign(ptrMiddle, 1);
    GdipCreateSolidFill(objPreloader.blnDark ? 0xFFF5F5F7 : 0xFF1C1C1E, &ptrInk);
    GdipDrawString(ptrCanvas, objPreloader.strTitle, -1, ptrFont, &recPlace, ptrMiddle, ptrInk);
    GdipDeleteBrush(ptrInk);
    GdipDeleteStringFormat(ptrMiddle);
    GdipDeleteFont(ptrFont);
}

/* Draws the ring: a pale circle, and a blue piece of it that goes round. */
static void preloader_ring(void *ptrCanvas, int intWide, DWORD intTime)
{
    void *ptrPen = NULL;
    float dblSize = (float)preloader_size(PRELOADER_RING), dblLeft = ((float)intWide - dblSize) / 2;
    float dblTop = (float)preloader_size(211);

    GdipCreatePen1(0x30808080, (float)preloader_size(3), 2, &ptrPen);
    GdipDrawArc(ptrCanvas, ptrPen, dblLeft, dblTop, dblSize, dblSize, 0, 360);
    GdipDeletePen(ptrPen);
    GdipCreatePen1(0xFF0A84FF, (float)preloader_size(3), 2, &ptrPen);
    GdipSetPenStartCap(ptrPen, 2);
    GdipSetPenEndCap(ptrPen, 2);
    GdipDrawArc(ptrCanvas, ptrPen, dblLeft, dblTop, dblSize, dblSize,
                (float)(intTime % PRELOADER_TURN) * 360 / PRELOADER_TURN, 90);
    GdipDeletePen(ptrPen);
}

/* A picture in memory that Windows can put on the screen with its transparent parts. */
static HBITMAP preloader_sheet(HDC ptrScreen, int intWide, int intHigh, DWORD **lstDots)
{
    BITMAPINFO objAbout;

    ZeroMemory(&objAbout, sizeof objAbout);
    objAbout.bmiHeader.biSize = sizeof objAbout.bmiHeader;
    objAbout.bmiHeader.biWidth = intWide;
    objAbout.bmiHeader.biHeight = -intHigh;
    objAbout.bmiHeader.biPlanes = 1;
    objAbout.bmiHeader.biBitCount = 32;
    return CreateDIBSection(ptrScreen, &objAbout, DIB_RGB_COLORS, (void **)lstDots, NULL, 0);
}

/*
 * Draws the icon at another size. Every dot is the average of those it stands for, because Windows itself only picks one
 * of them, which looks torn.
 */
static void preloader_icon(HDC ptrScreen, HICON ptrIcon, DWORD *lstTo, int intSize)
{
    HDC ptrLarge = CreateCompatibleDC(ptrScreen);
    DWORD *lstFrom = NULL;
    HBITMAP ptrSheet = preloader_sheet(ptrScreen, PRELOADER_ICON, PRELOADER_ICON, &lstFrom);
    HGDIOBJ ptrBefore = SelectObject(ptrLarge, ptrSheet);
    int intX, intY, intFromX, intFromY, intPart;

    if (lstFrom != NULL) {
        DrawIconEx(ptrLarge, 0, 0, ptrIcon, PRELOADER_ICON, PRELOADER_ICON, 0, NULL, DI_NORMAL);
        GdiFlush();
        for (intY = 0; intY < intSize; intY++)
            for (intX = 0; intX < intSize; intX++) {
                DWORD lstSum[4] = {0, 0, 0, 0}, intCount = 0, intDot = 0;
                int intRight = max(intX * PRELOADER_ICON / intSize + 1, (intX + 1) * PRELOADER_ICON / intSize);
                int intFoot = max(intY * PRELOADER_ICON / intSize + 1, (intY + 1) * PRELOADER_ICON / intSize);
                for (intFromY = intY * PRELOADER_ICON / intSize; intFromY < intFoot; intFromY++)
                    for (intFromX = intX * PRELOADER_ICON / intSize; intFromX < intRight; intFromX++, intCount++)
                        for (intPart = 0; intPart < 4; intPart++)
                            lstSum[intPart] += lstFrom[intFromY * PRELOADER_ICON + intFromX] >> (8 * intPart) & 255;
                for (intPart = 0; intPart < 4; intPart++)
                    intDot |= (lstSum[intPart] / intCount) << (8 * intPart);
                lstTo[intY * intSize + intX] = intDot;
            }
    }
    SelectObject(ptrLarge, ptrBefore);
    DeleteObject(ptrSheet);
    DeleteDC(ptrLarge);
}

/* One picture of it. The halves are cut from the icon, which lies ready on the second sheet. */
static void preloader_draw(HDC ptrSheet, HDC ptrLogo, int intWide, int intHigh, DWORD intTime)
{
    void *ptrCanvas = NULL;
    int intLogo = preloader_size(PRELOADER_LOGO), intLeft = (intWide - intLogo) / 2, intTop = preloader_size(46);
    int intCut = MulDiv(intLogo, PRELOADER_CUT, PRELOADER_LOGO), intAway = 0, intSeen = 255;
    BLENDFUNCTION objMix;

    PatBlt(ptrSheet, 0, 0, intWide, intHigh, BLACKNESS);
    GdipCreateFromHDC(ptrSheet, &ptrCanvas);
    GdipSetSmoothingMode(ptrCanvas, 4);
    GdipSetTextRenderingHint(ptrCanvas, 4);
    preloader_card(ptrCanvas, intWide, intHigh);
    preloader_name(ptrCanvas, intWide);
    preloader_ring(ptrCanvas, intWide, intTime);
    GdipDeleteGraphics(ptrCanvas);
    if (intTime < PRELOADER_MEET) {
        /* Fast at first and slower towards the end: what is left of the way, three times over itself. */
        float dblLeft = 1 - (float)intTime / PRELOADER_MEET;
        intAway = (int)((float)preloader_size(PRELOADER_APART) * dblLeft * dblLeft * dblLeft);
        intSeen = min(255, 60 + (int)(intTime * 3 / 4));
    }
    objMix.BlendOp = AC_SRC_OVER;
    objMix.BlendFlags = 0;
    objMix.SourceConstantAlpha = (BYTE)intSeen;
    objMix.AlphaFormat = AC_SRC_ALPHA;
    GdiAlphaBlend(ptrSheet, intLeft - intAway, intTop, intCut, intLogo, ptrLogo, 0, 0, intCut, intLogo, objMix);
    GdiAlphaBlend(ptrSheet, intLeft + intCut + intAway, intTop, intLogo - intCut, intLogo,
                  ptrLogo, intCut, 0, intLogo - intCut, intLogo, objMix);
}

/* Shows it, and stays until the window of the program is there. */
static DWORD WINAPI preloader_runs(void *ptrUnused)
{
    HINSTANCE ptrHere = GetModuleHandleW(NULL);
    PreloaderGdip objAsk;
    ULONG_PTR intToken = 0;
    WNDCLASSW objKind;
    RECT recScreen;
    HDC ptrScreen, ptrSheet, ptrLogo;
    DWORD *lstDots = NULL, *lstLogo = NULL;
    DWORD intBegan, intTime, intEnds = 0, intLooked = 0;
    int intWide, intHigh, intLogo;
    HICON ptrIcon;
    POINT pntPlace, pntZero = {0, 0};
    SIZE objSize;
    BLENDFUNCTION objMix;
    MSG objNews;

    (void)ptrUnused;
    ZeroMemory(&objAsk, sizeof objAsk);
    objAsk.intVersion = 1;
    if (GdiplusStartup(&intToken, &objAsk, NULL) != 0)
        return 0;
    ptrScreen = GetDC(NULL);
    objPreloader.intDots = GetDeviceCaps(ptrScreen, LOGPIXELSX);
    intWide = preloader_size(PRELOADER_WIDE);
    intHigh = preloader_size(PRELOADER_HIGH);
    intLogo = preloader_size(PRELOADER_LOGO);
    ZeroMemory(&objKind, sizeof objKind);
    objKind.lpfnWndProc = preloader_hears;
    objKind.hInstance = ptrHere;
    objKind.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_APPSTARTING);
    objKind.lpszClassName = PRELOADER_CLASS;
    RegisterClassW(&objKind);
    SystemParametersInfoW(SPI_GETWORKAREA, 0, &recScreen, 0);
    pntPlace.x = (recScreen.left + recScreen.right - intWide) / 2;
    pntPlace.y = (recScreen.top + recScreen.bottom - intHigh) / 2;
    objSize.cx = intWide;
    objSize.cy = intHigh;
    objPreloader.ptrWindow = CreateWindowExW(WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                                             PRELOADER_CLASS, objPreloader.strTitle, WS_POPUP, pntPlace.x, pntPlace.y,
                                             intWide, intHigh, NULL, NULL, ptrHere, NULL);
    ptrSheet = CreateCompatibleDC(ptrScreen);
    SelectObject(ptrSheet, preloader_sheet(ptrScreen, intWide, intHigh, &lstDots));
    ptrLogo = CreateCompatibleDC(ptrScreen);
    SelectObject(ptrLogo, preloader_sheet(ptrScreen, intLogo, intLogo, &lstLogo));
    ptrIcon = preloader_own();
    if (ptrIcon == NULL)
        ptrIcon = (HICON)LoadImageW(ptrHere, MAKEINTRESOURCEW(1), IMAGE_ICON, PRELOADER_ICON, PRELOADER_ICON, 0);
    if (objPreloader.ptrWindow == NULL || lstDots == NULL || lstLogo == NULL || ptrIcon == NULL)
        return 0;
    preloader_icon(ptrScreen, ptrIcon, lstLogo, intLogo);
    objMix.BlendOp = AC_SRC_OVER;
    objMix.BlendFlags = 0;
    objMix.AlphaFormat = AC_SRC_ALPHA;
    intBegan = GetTickCount() - objPreloader.intFrom;
    for (;;) {
        while (PeekMessageW(&objNews, NULL, 0, 0, PM_REMOVE))
            DispatchMessageW(&objNews);
        intTime = GetTickCount() - intBegan;
        if (intEnds == 0 && intTime - intLooked > 100) {
            intLooked = intTime;
            EnumWindows(preloader_looks, 0);
        }
        if (intEnds == 0 && (objPreloader.blnFound || objPreloader.blnClicked || intTime > PRELOADER_LONGEST))
            intEnds = intTime;
        if (intEnds != 0 && intTime - intEnds >= PRELOADER_GONE)
            break;
        preloader_draw(ptrSheet, ptrLogo, intWide, intHigh, intTime);
        objMix.SourceConstantAlpha = (BYTE)(intEnds == 0 ? 255 : 255 - (intTime - intEnds) * 255 / PRELOADER_GONE);
        UpdateLayeredWindow(objPreloader.ptrWindow, ptrScreen, &pntPlace, &objSize, ptrSheet, &pntZero, 0, &objMix, ULW_ALPHA);
        ShowWindow(objPreloader.ptrWindow, SW_SHOWNOACTIVATE);
        Sleep(12);
    }
    DestroyWindow(objPreloader.ptrWindow);
    ReleaseDC(NULL, ptrScreen);
    return 0;
}

/*
 * Starts it and comes back at once. strPlace is the program's place in the registry, where a 0 called "Preloader" means
 * that the user turned it off. With blnGoesOn the halves are together from the beginning, because another program showed
 * the same a moment ago. Gives the thread, or nothing when there is no preloader.
 */
static HANDLE preloader_begin(const WCHAR *strTitle, const WCHAR *strUntil, const WCHAR *strPlace, BOOL blnGoesOn)
{
    BOOL blnMoves = TRUE;

    SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, &blnMoves, 0);
    if (!blnMoves || GetSystemMetrics(SM_REMOTESESSION) || preloader_choice(strPlace, L"Preloader", 1) == 0)
        return NULL;
    preloader_words(strPlace, L"Own-Text", objPreloader.strText, 82);
    preloader_words(strPlace, L"Own-Logo", objPreloader.strLogo, MAX_PATH);
    objPreloader.strTitle = objPreloader.strText[0] != 0 ? objPreloader.strText : strTitle;
    objPreloader.strUntil = strUntil;
    objPreloader.intFrom = blnGoesOn ? PRELOADER_MEET : 0;
    objPreloader.blnDark = preloader_choice(strPlace, L"Dark",
        !preloader_choice(L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize", L"AppsUseLightTheme", 0)) != 0;
    return CreateThread(NULL, 0, preloader_runs, NULL, 0, NULL);
}

#endif
