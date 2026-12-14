/* © 2026 davisod & JEtsKi
 * nbt-glhost-v2 (bridge v2, host): direct presentation into a child window of the viewer.
 *
 * MHI2_GL_WINDOW=<parent HWND, decimal> makes the renderer create a hidden, disabled child window
 * of class "NbtNativeDisplay" inside that parent. The viewer finds it, positions and shows it;
 * every frame is then drawn here with GDI instead of passing through a PPM file and Tk.
 * Disabled = keyboard focus and mouse input stay with the viewer.
 */
#include "glh.h"
#include <stdio.h>
#include <stdlib.h>

#define WM_PRESENT_CLOSE (WM_APP + 1)

static struct {
    CRITICAL_SECTION lock;     /* guards front/fw/fh against WM_PAINT */
    HANDLE thread, created;
    HWND parent, hwnd;
    uint8_t *front, *back;     /* BGRA, bottom-up like GL */
    size_t cap;
    int fw, fh, active;
} W;

static void paint(HDC dc)
{
    RECT rc;
    if (!W.front || !GetClientRect(W.hwnd, &rc)) return;
    int cw = rc.right - rc.left, ch = rc.bottom - rc.top;
    if (cw <= 0 || ch <= 0) return;
    BITMAPINFO bi;
    memset(&bi, 0, sizeof bi);
    bi.bmiHeader.biSize = sizeof bi.bmiHeader;
    bi.bmiHeader.biWidth = W.fw;
    bi.bmiHeader.biHeight = W.fh;            /* positive: bottom-up rows, as glReadPixels returns them */
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    bi.bmiHeader.biCompression = BI_RGB;
    if (cw == W.fw && ch == W.fh) {
        SetDIBitsToDevice(dc, 0, 0, (DWORD)W.fw, (DWORD)W.fh, 0, 0, 0, (UINT)W.fh, W.front, &bi, DIB_RGB_COLORS);
    } else {
        SetStretchBltMode(dc, HALFTONE);
        SetBrushOrgEx(dc, 0, 0, NULL);
        StretchDIBits(dc, 0, 0, cw, ch, 0, 0, W.fw, W.fh, W.front, &bi, DIB_RGB_COLORS, SRCCOPY);
    }
}

static LRESULT CALLBACK wndproc(HWND h, UINT m, WPARAM wp, LPARAM lp)
{
    switch (m) {
    case WM_ERASEBKGND:
        return 1;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(h, &ps);
        EnterCriticalSection(&W.lock);
        paint(dc);
        LeaveCriticalSection(&W.lock);
        EndPaint(h, &ps);
        return 0;
    }
    case WM_PRESENT_CLOSE:
        DestroyWindow(h);
        return 0;
    case WM_DESTROY:
        EnterCriticalSection(&W.lock);
        W.hwnd = NULL;
        LeaveCriticalSection(&W.lock);
        PostQuitMessage(0);
        return 0;
    default:
        return DefWindowProcW(h, m, wp, lp);
    }
}

static DWORD WINAPI window_main(LPVOID arg)
{
    (void)arg;
    WNDCLASSW wc;
    memset(&wc, 0, sizeof wc);
    wc.lpfnWndProc = wndproc;
    wc.hInstance = GetModuleHandleW(NULL);
    wc.hCursor = LoadCursor(NULL, IDC_ARROW);
    wc.lpszClassName = L"NbtNativeDisplay";
    RegisterClassW(&wc);
    RECT rc = { 0, 0, 1280, 480 };
    GetClientRect(W.parent, &rc);
    HWND h = CreateWindowExW(WS_EX_NOPARENTNOTIFY, wc.lpszClassName, L"NBT display",
                             WS_CHILD | WS_DISABLED | WS_CLIPSIBLINGS, 0, 0,
                             rc.right > 0 ? rc.right : 1280, rc.bottom > 0 ? rc.bottom : 480,
                             W.parent, NULL, wc.hInstance, NULL);
    EnterCriticalSection(&W.lock);
    W.hwnd = h;
    LeaveCriticalSection(&W.lock);
    SetEvent(W.created);
    if (!h) return 0;
    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    return 0;
}

int glh_present_init(void)
{
    const char *s = getenv("MHI2_GL_WINDOW");
    if (!s || !*s) return 0;
    HWND parent = (HWND)(uintptr_t)_strtoui64(s, NULL, 10);
    if (!parent || !IsWindow(parent)) {
        glh_log("glhost: MHI2_GL_WINDOW=%s is not a window; using the frame file only", s);
        return 0;
    }
    InitializeCriticalSection(&W.lock);
    W.parent = parent;
    W.created = CreateEventW(NULL, TRUE, FALSE, NULL);
    W.thread = W.created ? CreateThread(NULL, 0, window_main, NULL, 0, NULL) : NULL;
    if (!W.thread) return 0;
    WaitForSingleObject(W.created, 5000);
    EnterCriticalSection(&W.lock);
    W.active = W.hwnd != NULL;
    LeaveCriticalSection(&W.lock);
    glh_log("glhost: direct display window %s", W.active ? "created" : "FAILED");
    return W.active;
}

/* Called on the publication worker. 1 = this frame was drawn into the window. */
int glh_present_frame(const uint8_t *rgba, int w, int h)
{
    if (!W.active) return 0;
    size_t n = (size_t)w * (size_t)h;
    if (W.cap < n * 4) {
        uint8_t *nb = (uint8_t *)realloc(W.back, n * 4);
        if (!nb) return 0;
        W.back = nb;
        W.cap = n * 4;
    }
    /* RGBA -> BGRA; GDI ignores the fourth byte for BI_RGB */
    const uint32_t *src = (const uint32_t *)rgba;
    uint32_t *dst = (uint32_t *)W.back;
    for (size_t i = 0; i < n; i++) {
        uint32_t v = src[i];
        dst[i] = (v & 0xFF00FF00u) | ((v & 0xFFu) << 16) | ((v >> 16) & 0xFFu);
    }
    EnterCriticalSection(&W.lock);
    uint8_t *t = W.front;
    W.front = W.back;
    W.back = t;
    if (!W.back || W.fw != w || W.fh != h) {   /* the buffer handed back must have the new size */
        free(W.back);
        W.back = NULL;
        W.cap = 0;
    }
    W.fw = w;
    W.fh = h;
    int drawn = 0;
    if (W.hwnd && IsWindowVisible(W.hwnd)) {
        HDC dc = GetDC(W.hwnd);
        if (dc) {
            paint(dc);
            ReleaseDC(W.hwnd, dc);
            drawn = 1;
        }
    }
    int alive = W.hwnd != NULL;
    LeaveCriticalSection(&W.lock);
    (void)drawn;
    return alive;
}

void glh_present_shutdown(void)
{
    if (!W.thread) return;
    EnterCriticalSection(&W.lock);
    HWND h = W.hwnd;
    LeaveCriticalSection(&W.lock);
    if (h) PostMessageW(h, WM_PRESENT_CLOSE, 0, 0);
    WaitForSingleObject(W.thread, 2000);
    CloseHandle(W.thread);
    W.thread = NULL;
    W.active = 0;
}
