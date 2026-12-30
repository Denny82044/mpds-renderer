// Android has no <sys/dir.h>; what the FAT code wants from it is in dirent.h
#pragma once
#include <dirent.h>
#include <sys/types.h>
#include <limits.h>
#ifndef MAXNAMLEN
#define MAXNAMLEN NAME_MAX
#endif
