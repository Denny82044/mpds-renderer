# Last step, after build_windows_dll.py. First also compile shim.cpp and zlib 1.3.1's *.c into the folder "o"
x86_64-w64-mingw32-g++-posix -shared -static -s -o desmume.dll o/*.o -LSDL2-2.30.9/x86_64-w64-mingw32/lib -lSDL2.dll -lws2_32 -lwinmm -lole32 -loleaut32 -lshlwapi -limm32 -lversion -lsetupapi -lgdi32 -luser32 -lcomdlg32 -lshell32 -luuid
