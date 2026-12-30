// The core only asks glib for a settings folder; the app's working folder will do.
#pragma once
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
static inline const char* g_get_user_config_dir() { const char* h = getenv("HOME"); return h ? h : "."; }
static inline char* g_build_filename(const char* a, const char* b, const char*)
{
    char* out = (char*)malloc(strlen(a) + strlen(b) + 2);
    strcpy(out, a); strcat(out, "/"); strcat(out, b);
    return out;
}
static inline int g_mkdir_with_parents(const char* path, int mode) { return mkdir(path, mode); }
static inline void g_free(void* p) { free(p); }
