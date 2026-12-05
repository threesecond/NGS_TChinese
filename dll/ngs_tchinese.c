/*
 * NGS_TChinese runtime patch — dinput8.dll proxy for NINJA GAIDEN SIGMA (Master Collection, Steam).
 *
 * The exe imports DINPUT8.dll statically, so this DllMain runs after the exe is mapped and relocated
 * but BEFORE the exe's CRT static constructors. That is early enough to:
 *   1. Point the Japanese-mode entries of the exe's GetText tables at our Traditional Chinese strings.
 *      (Records: uint64[7] = {id, EN, JA, FR, DE, IT, ES}, 12 tables, counts at RVA 0xb7b3e8.)
 *   2. Overwrite the 2048-glyph kanji charset of font slot 36 (RVA 0xb7b610, 6144 bytes UTF-8), which the
 *      static constructor FUN_140022f00 reads when building the font. Must match the 02771.dat texture.
 * DirectInput8Create is forwarded to the system dinput8.dll.
 * The official exe quits silently if any extra module from the game folder is loaded, so we also hide this DLL
 * from the exe's K32EnumProcessModulesEx (IAT hook, see install_module_check_bypass).
 *
 * Data files (next to this DLL, in the NGS_TChinese\ folder):
 *   text.tsv          "0x000a0003<TAB>譯文" per line (the column Japanese mode shows, see kJaCol);
 *                     "0x80001@1<TAB>譯文" = an explicit record column (1 = EN .. 6 = ES);
 *                     "*0xb665d0<TAB>譯文" = the string pointer at that RVA in .data (move lists, other messages);
 *                     escapes \n \t \\ ; '#' comments
 *   charset36.txt     exactly 2048 three-byte UTF-8 chars (line breaks ignored); optional
 *   ngs_tchinese.ini  [NGS_TChinese] Enable=1 DebugMark=0 PatchCharset=1
 *   ngs_tchinese.log  written on every start
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---- exe layout ----
 * Supported builds (all RVAs below and every string the tables point to are identical in both, checked 2026-12-05):
 *   0x62eb2467 / 0x0461e000  official Steam exe (SteamStub DRM, .bind section)
 *   0x62eb23fe / 0x045eb000  DRM-free exe shipped by some mods (e.g. NGBR)
 * We only patch .data (never .text), so the encrypted SteamStub .text does not matter. */
static const struct { uint32_t timestamp, size_of_image; } kBuilds[] = {
    {0x62eb2467u, 0x0461e000u},
    {0x62eb23feu, 0x045eb000u},
};
#define MIN_SIZEOFIMAGE 0x045eb000u
#define RVA_TABLE_PTRS     0x00b9db00u /* uint64[12] -> record tables */
#define RVA_TABLE_COUNTS   0x00b7b3e8u /* uint16[12] */
#define RVA_CHARSET36      0x00b7b610u /* font 0x1000024 charset */
#define CHARSET36_BYTES    6144
#define NUM_CATS           12
#define REC_QWORDS         7
#define LANG_COL_JA        2 /* 0 = id, 1 = EN, 2 = JA ... */

/* Column shown in Japanese mode, per table. Tables 8 (missions), 10 (arcade how-to) and 11 (survival) store
 * the JA and EN pointers the other way round (JA first); Japanese mode shows column 1 there. Same layout as
 * NINJA GAIDEN Black's XBE table, where this was confirmed in-game (NGB_TChinese notes). */
static const uint8_t kJaCol[12] = {2, 2, 2, 2, 2, 2, 2, 2, 1, 2, 1, 1};

static const uint16_t kCounts[NUM_CATS] = {178, 22, 124, 18, 94, 6, 680, 5, 168, 21, 8, 170};

static HMODULE g_self;
static WCHAR g_dir[MAX_PATH];  /* ...\NGS_TChinese\ */
static HANDLE g_log = INVALID_HANDLE_VALUE;

/* ------------------------------------------------------------------ log */
static void logf_(const char *fmt, ...) {
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof buf - 2, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    if (n > (int)sizeof buf - 3) n = sizeof buf - 3;
    buf[n++] = '\r';
    buf[n++] = '\n';
    if (g_log != INVALID_HANDLE_VALUE) {
        DWORD w;
        WriteFile(g_log, buf, (DWORD)n, &w, NULL);
    }
}

static void path_of(WCHAR *out, const WCHAR *name) {
    lstrcpynW(out, g_dir, MAX_PATH);
    lstrcatW(out, name);
}

/* Reads a whole file into a NUL-terminated heap buffer (never freed: strings stay referenced by the exe). */
static char *read_file(const WCHAR *name, DWORD *size) {
    WCHAR p[MAX_PATH];
    path_of(p, name);
    HANDLE h = CreateFileW(p, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (h == INVALID_HANDLE_VALUE) return NULL;
    DWORD sz = GetFileSize(h, NULL), rd = 0;
    char *b = (sz == INVALID_FILE_SIZE) ? NULL : (char *)HeapAlloc(GetProcessHeap(), 0, sz + 1);
    if (b && (!ReadFile(h, b, sz, &rd, NULL) || rd != sz)) {
        HeapFree(GetProcessHeap(), 0, b);
        b = NULL;
    }
    CloseHandle(h);
    if (!b) return NULL;
    b[sz] = 0;
    if (size) *size = sz;
    return b;
}

/* ------------------------------------------------------------------ exe checks */
static uint8_t *g_base;
static uint32_t g_size = MIN_SIZEOFIMAGE;

static int exe_ok(void) {
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)g_base;
    IMAGE_NT_HEADERS64 *nt = (IMAGE_NT_HEADERS64 *)(g_base + dos->e_lfanew);
    uint32_t ts = nt->FileHeader.TimeDateStamp, soi = nt->OptionalHeader.SizeOfImage;
    size_t i, n = sizeof kBuilds / sizeof kBuilds[0];
    for (i = 0; i < n; i++)
        if (kBuilds[i].timestamp == ts && kBuilds[i].size_of_image == soi) break;
    if (i == n) {
        logf_("exe mismatch: TimeDateStamp=%08lx SizeOfImage=%08lx (unsupported build)",
              (unsigned long)ts, (unsigned long)soi);
        return 0;
    }
    g_size = soi;
    logf_("exe build TimeDateStamp=%08lx SizeOfImage=%08lx", (unsigned long)ts, (unsigned long)soi);
    if (memcmp(g_base + RVA_TABLE_COUNTS, kCounts, sizeof kCounts) != 0) {
        logf_("exe mismatch: GetText table counts differ");
        return 0;
    }
    return 1;
}

static int in_image(uint64_t va) {
    return va >= (uint64_t)(uintptr_t)g_base && va < (uint64_t)(uintptr_t)g_base + g_size;
}

/* ------------------------------------------------------------------ text */
/* Entry key = text id (24 bits) | record column << 24 (1 = EN, 2 = JA, ... 6 = ES). */
#define KEY(id, col) ((uint32_t)(id) | ((uint32_t)(col) << 24))
typedef struct { uint32_t id; const char *s; } Entry;

static int cmp_entry(const void *a, const void *b) {
    uint32_t x = ((const Entry *)a)->id, y = ((const Entry *)b)->id;
    return x < y ? -1 : x > y;
}

static Entry *g_slots; /* "*RVA" lines: id = RVA of a string pointer in .data */
static size_t g_nslots, g_capslots;

/* \n \t \\ escapes, in place */
static void unescape(char *s) {
    char *dst = s;
    while (*s) {
        if (*s == '\\' && s[1]) {
            char c = s[1];
            *dst++ = c == 'n' ? '\n' : c == 't' ? '\t' : c;
            s += 2;
        } else *dst++ = *s++;
    }
    *dst = 0;
}

/* Overwrites the pointer slots listed in text.tsv. A slot must lie in the exe's .data section and currently
 * point into the image (a string), so a wrong RVA cannot clobber anything else. */
static void patch_slots(void) {
    IMAGE_NT_HEADERS64 *nt = (IMAGE_NT_HEADERS64 *)(g_base + ((IMAGE_DOS_HEADER *)g_base)->e_lfanew);
    IMAGE_SECTION_HEADER *sec = IMAGE_FIRST_SECTION(nt);
    uint32_t lo = 0, hi = 0;
    for (unsigned i = 0; i < nt->FileHeader.NumberOfSections; i++)
        if (!memcmp(sec[i].Name, ".data\0\0\0", 8)) {
            lo = sec[i].VirtualAddress;
            hi = lo + sec[i].Misc.VirtualSize;
        }
    unsigned ok = 0, bad = 0;
    for (size_t i = 0; i < g_nslots; i++) {
        uint32_t rva = g_slots[i].id;
        uint64_t *slot = (uint64_t *)(g_base + rva);
        if (rva < lo || rva + 8 > hi || !in_image(*slot)) {
            if (bad++ < 20) logf_("pointer slot 0x%06x rejected (outside .data or not a string pointer)", rva);
            continue;
        }
        *slot = (uint64_t)(uintptr_t)g_slots[i].s;
        ok++;
    }
    logf_("pointers: %u/%u slots replaced", ok, (unsigned)g_nslots);
}

/* Parses text.tsv in place. Returns entries sorted by id (heap, never freed). */
static Entry *load_text(size_t *count) {
    char *buf = read_file(L"text.tsv", NULL);
    *count = 0;
    if (!buf) {
        logf_("text.tsv not found");
        return NULL;
    }
    char *p = buf;
    if ((uint8_t)p[0] == 0xEF && (uint8_t)p[1] == 0xBB && (uint8_t)p[2] == 0xBF) p += 3;

    size_t cap = 2048, n = 0, lineno = 0;
    Entry *e = (Entry *)HeapAlloc(GetProcessHeap(), 0, cap * sizeof *e);
    while (*p) {
        char *line = p, *nl = strchr(p, '\n');
        if (nl) { *nl = 0; p = nl + 1; } else p += strlen(p);
        lineno++;
        size_t L = strlen(line);
        if (L && line[L - 1] == '\r') line[--L] = 0;
        if (!L || line[0] == '#') continue;
        char *tab = strchr(line, '\t');
        char *end;
        int slot = line[0] == '*'; /* "*RVA<TAB>text": overwrite the string pointer stored at RVA */
        unsigned long id = strtoul(line + slot, &end, 16);
        if (slot) {
            if (!tab || end != tab || (id & 7) || id >= MIN_SIZEOFIMAGE) {
                logf_("text.tsv:%u: bad pointer line skipped", (unsigned)lineno);
                continue;
            }
            unescape(tab + 1);
            if (g_nslots == g_capslots) {
                g_capslots = g_capslots ? g_capslots * 2 : 512;
                g_slots = (Entry *)(g_slots ? HeapReAlloc(GetProcessHeap(), 0, g_slots, g_capslots * sizeof *g_slots)
                                            : HeapAlloc(GetProcessHeap(), 0, g_capslots * sizeof *g_slots));
            }
            g_slots[g_nslots].id = (uint32_t)id;
            g_slots[g_nslots++].s = tab + 1;
            continue;
        }
        unsigned long col = 0; /* 0 = the column Japanese mode shows (kJaCol) */
        if (*end == '@') col = strtoul(end + 1, &end, 10); /* "id@1" = record column 1 (EN), etc. */
        if (!tab || end != tab || id > 0xFFFFFF || col > 6) {
            logf_("text.tsv:%u: bad line skipped", (unsigned)lineno);
            continue;
        }
        unescape(tab + 1);
        if (n == cap) {
            cap *= 2;
            e = (Entry *)HeapReAlloc(GetProcessHeap(), 0, e, cap * sizeof *e);
        }
        e[n].id = KEY((uint32_t)id, col);
        e[n].s = tab + 1;
        n++;
    }
    qsort(e, n, sizeof *e, cmp_entry);
    /* keep the last of duplicate ids */
    size_t m = 0;
    for (size_t i = 0; i < n; i++) {
        if (m && e[m - 1].id == e[i].id) {
            logf_("text.tsv: duplicate id 0x%05x@%u, later line wins", e[i].id & 0xFFFFFF, e[i].id >> 24);
            e[m - 1] = e[i];
        } else e[m++] = e[i];
    }
    *count = m;
    return e;
}

static char *concat_heap(const char *a, const char *b) {
    size_t la = strlen(a), lb = strlen(b);
    char *r = (char *)HeapAlloc(GetProcessHeap(), 0, la + lb + 1);
    memcpy(r, a, la);
    memcpy(r + la, b, lb + 1);
    return r;
}

static void patch_text(int debug_mark) {
    size_t n;
    Entry *e = load_text(&n);
    uint64_t *tables = (uint64_t *)(g_base + RVA_TABLE_PTRS);
    unsigned replaced = 0, marked = 0, total = 0;
    uint8_t *used = n ? (uint8_t *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, n) : NULL;

    for (int c = 0; c < NUM_CATS; c++) {
        if (!in_image(tables[c])) {
            logf_("table %d pointer %llx outside image, skipped", c, (unsigned long long)tables[c]);
            continue;
        }
        uint64_t *rec = (uint64_t *)(uintptr_t)tables[c];
        for (unsigned i = 0; i < kCounts[c]; i++, rec += REC_QWORDS) {
            total++;
            unsigned ja = kJaCol[c];
            int ja_hit = 0;
            for (unsigned col = 0; col < REC_QWORDS && n; col++) {
                Entry key = {KEY(rec[0] & 0xFFFFFF, col), NULL};
                Entry *hit = (Entry *)bsearch(&key, e, n, sizeof *e, cmp_entry);
                if (!hit) continue;
                unsigned target = col ? col : ja;
                rec[target] = (uint64_t)(uintptr_t)hit->s;
                used[hit - e] = 1;
                if (target == ja) ja_hit = 1;
            }
            if (ja_hit) {
                replaced++;
            } else if (debug_mark && in_image(rec[ja])) {
                rec[ja] = (uint64_t)(uintptr_t)concat_heap("\xE2\x98\x85", (const char *)(uintptr_t)rec[ja]);
                marked++;
            }
        }
    }
    for (size_t i = 0; i < n; i++)
        if (!used[i]) logf_("text.tsv: id 0x%05x not in any GetText table (ignored)", e[i].id & 0xFFFFFF);
    logf_("text: %u/%u entries replaced, %u marked untranslated (DebugMark=%d)", replaced, total, marked, debug_mark);
    patch_slots();
}

/* ------------------------------------------------------------------ charset */
static void patch_charset(void) {
    DWORD sz;
    char *buf = read_file(L"charset36.txt", &sz);
    if (!buf) {
        logf_("charset36.txt not found, font slot 36 unchanged");
        return;
    }
    /* strip BOM and line breaks */
    uint8_t *s = (uint8_t *)buf, out[CHARSET36_BYTES];
    size_t i = 0, o = 0;
    if (sz >= 3 && s[0] == 0xEF && s[1] == 0xBB && s[2] == 0xBF) i = 3;
    for (; i < sz; i++) {
        if (s[i] == '\r' || s[i] == '\n') continue;
        if (o == CHARSET36_BYTES) { o++; break; }
        out[o++] = s[i];
    }
    if (o != CHARSET36_BYTES) {
        logf_("charset36.txt: need exactly %d bytes (2048 x 3-byte chars), got %s%u", CHARSET36_BYTES,
              o > CHARSET36_BYTES ? "more than " : "", (unsigned)(o > CHARSET36_BYTES ? CHARSET36_BYTES : o));
        return;
    }
    for (o = 0; o < CHARSET36_BYTES; o += 3) {
        if ((out[o] & 0xF0) != 0xE0 || (out[o + 1] & 0xC0) != 0x80 || (out[o + 2] & 0xC0) != 0x80) {
            logf_("charset36.txt: char %u is not a 3-byte UTF-8 char", (unsigned)(o / 3));
            return;
        }
    }
    uint8_t *dst = g_base + RVA_CHARSET36;
    if (dst[CHARSET36_BYTES] != 0 || strlen((char *)dst) != CHARSET36_BYTES) {
        logf_("charset36: original string length unexpected, not patched");
        return;
    }
    DWORD old;
    if (!VirtualProtect(dst, CHARSET36_BYTES, PAGE_READWRITE, &old)) {
        logf_("charset36: VirtualProtect failed (%lu)", GetLastError());
        return;
    }
    memcpy(dst, out, CHARSET36_BYTES);
    VirtualProtect(dst, CHARSET36_BYTES, old, &old);
    logf_("charset36: replaced (2048 glyphs)");
}

/* ------------------------------------------------------------------ module check bypass
 * The official exe checks (FUN_140571fe0, called from WinMain) that exactly 2 loaded modules live in the game
 * folder (the exe and steam_api64.dll); otherwise the game thread fails init and the game quits silently with
 * exit code 0. This DLL sits in the game folder, so we hook the exe's IAT entry for K32EnumProcessModulesEx and
 * leave ourselves out of the list. (The DRM-free NGBR exe has no such check, which is why it went unnoticed.) */
typedef BOOL(WINAPI *PFN_EnumMods)(HANDLE, HMODULE *, DWORD, LPDWORD, DWORD);
static PFN_EnumMods g_enum_real;

static BOOL WINAPI enum_mods_hook(HANDLE proc, HMODULE *mods, DWORD cb, LPDWORD needed, DWORD filter) {
    if (proc != GetCurrentProcess() && GetProcessId(proc) != GetCurrentProcessId())
        return g_enum_real(proc, mods, cb, needed, filter);
    DWORD need = 0;
    if (!g_enum_real(proc, NULL, 0, &need, filter)) return FALSE;
    HMODULE *all = NULL;
    BOOL ok = FALSE;
    for (int tries = 0; tries < 4 && !ok; tries++) {
        DWORD cap = need + 16 * sizeof(HMODULE);
        HeapFree(GetProcessHeap(), 0, all);
        all = (HMODULE *)HeapAlloc(GetProcessHeap(), 0, cap);
        if (!all) return g_enum_real(proc, mods, cb, needed, filter);
        if (!g_enum_real(proc, all, cap, &need, filter)) break;
        ok = need <= cap;
    }
    if (!ok) {
        HeapFree(GetProcessHeap(), 0, all);
        return g_enum_real(proc, mods, cb, needed, filter);
    }
    DWORD n = need / sizeof(HMODULE), k = 0;
    for (DWORD i = 0; i < n; i++)
        if (all[i] != (HMODULE)g_self) all[k++] = all[i];
    DWORD bytes = k * (DWORD)sizeof(HMODULE);
    if (mods && cb) memcpy(mods, all, cb < bytes ? cb : bytes);
    if (needed) *needed = bytes;
    HeapFree(GetProcessHeap(), 0, all);
    return TRUE;
}

/* Replaces the exe's import of `fn` (by name, any DLL). Returns the original pointer or NULL. */
static void *hook_exe_import(const char *fn, void *hook) {
    uint8_t *b = g_base;
    IMAGE_NT_HEADERS64 *nt = (IMAGE_NT_HEADERS64 *)(b + ((IMAGE_DOS_HEADER *)b)->e_lfanew);
    IMAGE_DATA_DIRECTORY d = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (!d.VirtualAddress) return NULL;
    for (IMAGE_IMPORT_DESCRIPTOR *im = (IMAGE_IMPORT_DESCRIPTOR *)(b + d.VirtualAddress); im->Name; im++) {
        if (!im->OriginalFirstThunk) continue;
        IMAGE_THUNK_DATA64 *names = (IMAGE_THUNK_DATA64 *)(b + im->OriginalFirstThunk);
        IMAGE_THUNK_DATA64 *iat = (IMAGE_THUNK_DATA64 *)(b + im->FirstThunk);
        for (; names->u1.AddressOfData; names++, iat++) {
            if (IMAGE_SNAP_BY_ORDINAL64(names->u1.Ordinal)) continue;
            IMAGE_IMPORT_BY_NAME *ibn = (IMAGE_IMPORT_BY_NAME *)(b + names->u1.AddressOfData);
            if (strcmp((const char *)ibn->Name, fn) != 0) continue;
            DWORD old;
            if (!VirtualProtect(&iat->u1.Function, sizeof(ULONGLONG), PAGE_READWRITE, &old)) return NULL;
            void *orig = (void *)iat->u1.Function;
            iat->u1.Function = (ULONGLONG)hook;
            VirtualProtect(&iat->u1.Function, sizeof(ULONGLONG), old, &old);
            return orig;
        }
    }
    return NULL;
}

/* ------------------------------------------------------------------ databin redirect (replaces NgLoader)
 * NgLoader patches the game's LoadData code from outside after the game has started; by then the font (item 2771,
 * read ~2 s after launch) is already loaded, and the official exe's .text is SteamStub-encrypted at DllMain time.
 * Instead we replace items at the file I/O level, through IAT hooks on the exe's imports:
 *   - The databin header (< DB_HEADER_END) holds item records {u64 data_offset, u32 usize, u32 csize}; reads that
 *     cover a replaced item's record get it rewritten to point past the real end of file ("virtual area").
 *   - Reads in the virtual area are served from NGS_TChinese\data\NNNNN.z = "NGSZ" | u32 usize | zlib stream.
 * Items must really be compressed: the game reads csize bytes into a buffer from its own memory pool (FUN_140078900)
 * before inflating (zlib 1.2.3); a 60 MB stored stream made that allocation fail (fread(NULL) -> fast fail).
 * The game reads databin synchronously (CRT fread / SetFilePointerEx + ReadFile; the header via OVERLAPPED). */
#define DB_DATA_BASE   0x4601Cull
#define DB_HEADER_END  0x46000ull /* every record lies below this (max record offset 0x45fe0) */
#define DB_MAX_HANDLES 16
#define NGSZ_HEADER    8

typedef struct {
    uint32_t item, usize;
    uint32_t rec_off;      /* file offset of the item's 16-byte record */
    uint64_t vstart, vlen; /* virtual file offset / length of the zlib stream */
    uint8_t rec[16];       /* replacement record */
    HANDLE fh;             /* the .z file, opened lazily */
    WCHAR path[MAX_PATH];
} VItem;

static VItem *g_vi;
static int g_nvi;
static uint64_t g_db_real, g_db_vend;
static HANDLE g_dbh[DB_MAX_HANDLES];
static CRITICAL_SECTION g_db_cs;

typedef HANDLE(WINAPI *PFN_CreateFileW)(LPCWSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
typedef BOOL(WINAPI *PFN_ReadFile)(HANDLE, LPVOID, DWORD, LPDWORD, LPOVERLAPPED);
typedef BOOL(WINAPI *PFN_GetFileSizeEx)(HANDLE, PLARGE_INTEGER);
typedef BOOL(WINAPI *PFN_CloseHandle)(HANDLE);
static PFN_CreateFileW g_CreateFileW;
static PFN_ReadFile g_ReadFile;
static PFN_GetFileSizeEx g_GetFileSizeEx;
static PFN_CloseHandle g_CloseHandle;

static int db_tracked(HANDLE h) {
    for (int i = 0; i < DB_MAX_HANDLES; i++)
        if (g_dbh[i] == h) return 1;
    return 0;
}

static int is_databin_path(LPCWSTR n) {
    if (!n) return 0;
    LPCWSTR bn = n;
    for (LPCWSTR q = n; *q; q++)
        if (*q == L'\\' || *q == L'/') bn = q + 1;
    return lstrcmpiW(bn, L"databin") == 0;
}

static int read_at(HANDLE h, uint64_t off, void *dst, DWORD n) {
    LARGE_INTEGER li;
    li.QuadPart = (LONGLONG)off;
    DWORD got = 0;
    return SetFilePointerEx(h, li, NULL, FILE_BEGIN) && ReadFile(h, dst, n, &got, NULL) && got == n;
}

/* Fills dst with virtual-area bytes [off, off+n) (off >= real file size); gaps are zero. Caller holds g_db_cs. */
static void virt_read(uint64_t off, uint8_t *dst, uint32_t n) {
    memset(dst, 0, n);
    for (int i = 0; i < g_nvi; i++) {
        VItem *v = &g_vi[i];
        uint64_t s = off > v->vstart ? off : v->vstart;
        uint64_t e = off + n < v->vstart + v->vlen ? off + n : v->vstart + v->vlen;
        if (s >= e) continue;
        if (!v->fh || v->fh == INVALID_HANDLE_VALUE)
            v->fh = CreateFileW(v->path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
        if (v->fh != INVALID_HANDLE_VALUE)
            read_at(v->fh, NGSZ_HEADER + (s - v->vstart), dst + (s - off), (DWORD)(e - s));
    }
}

static void patch_header(uint8_t *buf, uint64_t off, uint32_t n) {
    if (off >= DB_HEADER_END) return;
    for (int i = 0; i < g_nvi; i++) {
        uint64_t r = g_vi[i].rec_off;
        uint64_t s = off > r ? off : r, e = off + n < r + 16 ? off + n : r + 16;
        if (s < e) memcpy(buf + (s - off), g_vi[i].rec + (s - r), (size_t)(e - s));
    }
}

static HANDLE WINAPI db_CreateFileW(LPCWSTR n, DWORD acc, DWORD share, LPSECURITY_ATTRIBUTES sa, DWORD disp,
                                    DWORD flags, HANDLE tmpl) {
    HANDLE h = g_CreateFileW(n, acc, share, sa, disp, flags, tmpl);
    if (h != INVALID_HANDLE_VALUE && !(acc & GENERIC_WRITE) && !(flags & FILE_FLAG_OVERLAPPED) &&
        is_databin_path(n)) {
        EnterCriticalSection(&g_db_cs);
        for (int i = 0; i < DB_MAX_HANDLES; i++)
            if (!g_dbh[i]) {
                g_dbh[i] = h;
                break;
            }
        LeaveCriticalSection(&g_db_cs);
    }
    return h;
}

static BOOL WINAPI db_CloseHandle(HANDLE h) {
    EnterCriticalSection(&g_db_cs);
    for (int i = 0; i < DB_MAX_HANDLES; i++)
        if (g_dbh[i] == h) g_dbh[i] = NULL;
    LeaveCriticalSection(&g_db_cs);
    return g_CloseHandle(h);
}

static BOOL WINAPI db_GetFileSizeEx(HANDLE h, PLARGE_INTEGER sz) {
    BOOL r = g_GetFileSizeEx(h, sz);
    if (r && sz && db_tracked(h)) sz->QuadPart = (LONGLONG)g_db_vend;
    return r;
}

static BOOL WINAPI db_ReadFile(HANDLE h, LPVOID buf, DWORD n, LPDWORD rd, LPOVERLAPPED ov) {
    if (!db_tracked(h)) return g_ReadFile(h, buf, n, rd, ov);
    LARGE_INTEGER cur = {0}, zero = {0};
    uint64_t off;
    if (ov) off = (uint64_t)ov->OffsetHigh << 32 | ov->Offset;
    else if (SetFilePointerEx(h, zero, &cur, FILE_CURRENT)) off = (uint64_t)cur.QuadPart;
    else return g_ReadFile(h, buf, n, rd, ov);

    if (off + n <= g_db_real) {
        BOOL r = g_ReadFile(h, buf, n, rd, ov);
        if (r && off < DB_HEADER_END) {
            DWORD got = rd ? *rd : (ov ? (DWORD)ov->InternalHigh : n);
            patch_header((uint8_t *)buf, off, got);
        }
        return r;
    }
    EnterCriticalSection(&g_db_cs);
    DWORD real_n = off < g_db_real ? (DWORD)(g_db_real - off) : 0, got = 0;
    if (real_n) {
        g_ReadFile(h, buf, real_n, &got, ov);
        if (off < DB_HEADER_END) patch_header((uint8_t *)buf, off, got);
    }
    virt_read(off + real_n, (uint8_t *)buf + real_n, n - real_n);
    LARGE_INTEGER np;
    np.QuadPart = (LONGLONG)(off + n);
    SetFilePointerEx(h, np, NULL, FILE_BEGIN);
    LeaveCriticalSection(&g_db_cs);
    if (rd) *rd = n;
    if (ov) {
        ov->Internal = 0;
        ov->InternalHigh = n;
    }
    return TRUE;
}

static int cmp_vitem(const void *a, const void *b) {
    return (int)((const VItem *)a)->item - (int)((const VItem *)b)->item;
}

/* Scans NGS_TChinese\data\NNNNN.z and hooks the exe's file I/O imports. */
static void install_databin_redirect(void) {
    WCHAR game[MAX_PATH], p[MAX_PATH];
    lstrcpynW(game, g_dir, MAX_PATH);
    size_t gl = (size_t)lstrlenW(game);
    if (gl) game[gl - 1] = 0; /* strip trailing '\' of ...\NGS_TChinese\ */
    WCHAR *s = wcsrchr(game, L'\\');
    if (!s) return;
    s[1] = 0; /* game folder with trailing '\' */

    lstrcpynW(p, game, MAX_PATH);
    lstrcatW(p, L"databin\\databin");
    HANDLE db = CreateFileW(p, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (db == INVALID_HANDLE_VALUE) {
        logf_("databin: cannot open databin\\databin");
        return;
    }
    LARGE_INTEGER fsz;
    uint8_t head[0x30];
    uint32_t count = 0, *recs = NULL;
    if (GetFileSizeEx(db, &fsz) && read_at(db, 0, head, sizeof head)) {
        memcpy(&count, head + 0x20, 4);
        if (count && count < 0x10000) {
            recs = (uint32_t *)HeapAlloc(GetProcessHeap(), 0, count * 4u);
            if (recs && !read_at(db, 0x30, recs, count * 4u)) recs = NULL;
        }
    }
    CloseHandle(db);
    if (!recs) {
        logf_("databin: bad header");
        return;
    }
    g_db_real = (uint64_t)fsz.QuadPart;

    path_of(p, L"data\\*.z");
    WIN32_FIND_DATAW fd;
    HANDLE fh = FindFirstFileW(p, &fd);
    int cap = 0, bad = 0;
    if (fh != INVALID_HANDLE_VALUE) {
        do {
            const WCHAR *nm = fd.cFileName;
            if (lstrlenW(nm) != 7 || lstrcmpiW(nm + 5, L".z") != 0) continue;
            uint32_t item = 0;
            int ok = 1;
            for (int i = 0; i < 5; i++) {
                if (nm[i] < L'0' || nm[i] > L'9') ok = 0;
                item = item * 10 + (uint32_t)(nm[i] - L'0');
            }
            if (!ok || item + 1 >= count || fd.nFileSizeHigh || fd.nFileSizeLow <= NGSZ_HEADER + 6 ||
                (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) || recs[item + 1] + 16 > DB_HEADER_END)
                continue;
            if (g_nvi == cap) {
                cap = cap ? cap * 2 : 512;
                VItem *nv = (VItem *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(VItem) * (size_t)cap);
                if (!nv) break;
                if (g_vi) memcpy(nv, g_vi, sizeof(VItem) * (size_t)g_nvi);
                g_vi = nv;
            }
            VItem *v = &g_vi[g_nvi];
            path_of(v->path, L"data\\");
            lstrcatW(v->path, nm);
            uint8_t hdr[NGSZ_HEADER];
            HANDLE zf = CreateFileW(v->path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
            ok = zf != INVALID_HANDLE_VALUE && read_at(zf, 0, hdr, sizeof hdr) && memcmp(hdr, "NGSZ", 4) == 0;
            if (zf != INVALID_HANDLE_VALUE) CloseHandle(zf);
            if (!ok) {
                bad++;
                continue;
            }
            v->item = item;
            memcpy(&v->usize, hdr + 4, 4);
            v->vlen = fd.nFileSizeLow - NGSZ_HEADER;
            v->rec_off = recs[item + 1];
            g_nvi++;
        } while (FindNextFileW(fh, &fd));
        FindClose(fh);
    }
    if (bad) logf_("databin: %d bad .z files skipped", bad);
    if (!g_nvi) {
        logf_("databin: no data\\NNNNN.z to serve");
        return;
    }
    qsort(g_vi, (size_t)g_nvi, sizeof(VItem), cmp_vitem);
    uint64_t cur = (g_db_real + 0xfff) & ~0xfffull;
    for (int i = 0; i < g_nvi; i++) {
        VItem *v = &g_vi[i];
        v->vstart = cur;
        uint64_t doff = v->vstart - DB_DATA_BASE;
        uint32_t csize = (uint32_t)v->vlen;
        memcpy(v->rec, &doff, 8);
        memcpy(v->rec + 8, &v->usize, 4);
        memcpy(v->rec + 12, &csize, 4);
        cur = (cur + v->vlen + 0x7ff) & ~0x7ffull;
    }
    g_db_vend = cur;

    InitializeCriticalSection(&g_db_cs);
    g_CreateFileW = (PFN_CreateFileW)hook_exe_import("CreateFileW", (void *)db_CreateFileW);
    g_ReadFile = (PFN_ReadFile)hook_exe_import("ReadFile", (void *)db_ReadFile);
    g_GetFileSizeEx = (PFN_GetFileSizeEx)hook_exe_import("GetFileSizeEx", (void *)db_GetFileSizeEx);
    g_CloseHandle = (PFN_CloseHandle)hook_exe_import("CloseHandle", (void *)db_CloseHandle);
    if (!g_GetFileSizeEx) g_GetFileSizeEx = GetFileSizeEx;
    if (!g_CloseHandle) g_CloseHandle = CloseHandle;
    if (!g_CreateFileW || !g_ReadFile) {
        logf_("databin: CreateFileW/ReadFile not imported, redirect off");
        g_nvi = 0;
        return;
    }
    logf_("databin: serving %d items from data\\NNNNN.z", g_nvi);
}

static void install_module_check_bypass(void) {
    g_enum_real = (PFN_EnumMods)hook_exe_import("K32EnumProcessModulesEx", (void *)enum_mods_hook);
    logf_(g_enum_real ? "module check: hidden from K32EnumProcessModulesEx" : "module check: import not found");
}

/* ------------------------------------------------------------------ init */
static void init(void) {
    GetModuleFileNameW(g_self, g_dir, MAX_PATH);
    WCHAR *slash = wcsrchr(g_dir, L'\\');
    if (slash) slash[1] = 0;
    lstrcatW(g_dir, L"NGS_TChinese\\");

    WCHAR p[MAX_PATH];
    path_of(p, L"ngs_tchinese.log");
    g_log = CreateFileW(p, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, 0, NULL);
    logf_("NGS_TChinese patch loaded");

    path_of(p, L"ngs_tchinese.ini");
    int enable = GetPrivateProfileIntW(L"NGS_TChinese", L"Enable", 1, p);
    int debug_mark = GetPrivateProfileIntW(L"NGS_TChinese", L"DebugMark", 0, p);
    int patch_cs = GetPrivateProfileIntW(L"NGS_TChinese", L"PatchCharset", 1, p);

    g_base = (uint8_t *)GetModuleHandleW(NULL);
    install_module_check_bypass(); /* always: the game refuses to run with this DLL visible */
    int redirect = GetPrivateProfileIntW(L"NGS_TChinese", L"RedirectData", 1, p);
    if (!enable) logf_("disabled by ini");
    else {
        if (redirect) install_databin_redirect();
        else logf_("databin: redirect disabled by ini (use NgLoader)");
        if (exe_ok()) {
            patch_text(debug_mark);
            if (patch_cs) patch_charset();
            else logf_("charset36: disabled by ini");
        }
    }
    if (g_log != INVALID_HANDLE_VALUE) {
        CloseHandle(g_log);
        g_log = INVALID_HANDLE_VALUE;
    }
}

/* Offline test hook (tools/test_dll.py): runs the same patches on an exe image mapped with
 * LoadLibraryExW(DONT_RESOLVE_DLL_REFERENCES). Logs to ngs_tchinese_selftest.log. Returns 1 if patched. */
__declspec(dllexport) int NGS_TChinese_SelfTest(void *exe_base, int debug_mark) {
    WCHAR p[MAX_PATH];
    path_of(p, L"ngs_tchinese_selftest.log");
    g_log = CreateFileW(p, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, 0, NULL);
    g_base = (uint8_t *)exe_base;
    int ok = exe_ok();
    if (ok) {
        patch_text(debug_mark);
        patch_charset();
    }
    CloseHandle(g_log);
    g_log = INVALID_HANDLE_VALUE;
    return ok;
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        g_self = h;
        DisableThreadLibraryCalls(h);
        init();
    }
    return TRUE;
}

/* ------------------------------------------------------------------ dinput8 forward */
typedef HRESULT(WINAPI *PFN_DirectInput8Create)(HINSTANCE, DWORD, const void *, void **, void *);
static PFN_DirectInput8Create g_real;

__declspec(dllexport) HRESULT WINAPI DirectInput8Create(HINSTANCE inst, DWORD ver, const void *riid, void **out,
                                                        void *outer) {
    if (!g_real) {
        WCHAR p[MAX_PATH];
        UINT n = GetSystemDirectoryW(p, MAX_PATH);
        if (n && n < MAX_PATH - 16) {
            lstrcatW(p, L"\\dinput8.dll");
            HMODULE m = LoadLibraryW(p);
            if (m) g_real = (PFN_DirectInput8Create)(void *)GetProcAddress(m, "DirectInput8Create");
        }
        if (!g_real) return E_FAIL;
    }
    return g_real(inst, ver, riid, out, outer);
}
