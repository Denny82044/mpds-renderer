cmake_minimum_required(VERSION 3.22.1)
project(mpdscore C CXX)
set(CMAKE_CXX_STANDARD 14)

add_library(mpdscore SHARED
    core.cpp render.cpp stubs.cpp jni.cpp
    desmume/armcpu.cpp
    desmume/arm_instructions.cpp
    desmume/bios.cpp
    desmume/cp15.cpp
    desmume/commandline.cpp
    desmume/common.cpp
    desmume/debug.cpp
    desmume/driver.cpp
    desmume/Database.cpp
    desmume/emufile.cpp
    desmume/encrypt.cpp
    desmume/FIFO.cpp
    desmume/firmware.cpp
    desmume/GPU.cpp
    desmume/mc.cpp
    desmume/path.cpp
    desmume/readwrite.cpp
    desmume/wifi.cpp
    desmume/MMU.cpp
    desmume/NDSSystem.cpp
    desmume/ROMReader.cpp
    desmume/render3D.cpp
    desmume/rtc.cpp
    desmume/saves.cpp
    desmume/slot1.cpp
    desmume/slot2.cpp
    desmume/SPU.cpp
    desmume/matrix.cpp
    desmume/gfx3d.cpp
    desmume/thumb_instructions.cpp
    desmume/movie.cpp
    desmume/frontend/modules/Disassembler.cpp
    desmume/utils/advanscene.cpp
    desmume/utils/datetime.cpp
    desmume/utils/guid.cpp
    desmume/utils/emufat.cpp
    desmume/utils/fsnitro.cpp
    desmume/utils/xstring.cpp
    desmume/utils/decrypt/crc.cpp
    desmume/utils/decrypt/decrypt.cpp
    desmume/utils/decrypt/header.cpp
    desmume/utils/task.cpp
    desmume/utils/vfat.cpp
    desmume/utils/dlditool.cpp
    desmume/utils/libfat/cache.cpp
    desmume/utils/libfat/directory.cpp
    desmume/utils/libfat/disc.cpp
    desmume/utils/libfat/fatdir.cpp
    desmume/utils/libfat/fatfile.cpp
    desmume/utils/libfat/filetime.cpp
    desmume/utils/libfat/file_allocation_table.cpp
    desmume/utils/libfat/libfat.cpp
    desmume/utils/libfat/libfat_public_api.cpp
    desmume/utils/libfat/lock.cpp
    desmume/utils/libfat/partition.cpp
    desmume/utils/tinyxml/tinystr.cpp
    desmume/utils/tinyxml/tinyxml.cpp
    desmume/utils/tinyxml/tinyxmlerror.cpp
    desmume/utils/tinyxml/tinyxmlparser.cpp
    desmume/utils/colorspacehandler/colorspacehandler.cpp
    desmume/addons/slot2_auto.cpp
    desmume/addons/slot2_mpcf.cpp
    desmume/addons/slot2_paddle.cpp
    desmume/addons/slot2_gbagame.cpp
    desmume/addons/slot2_none.cpp
    desmume/addons/slot2_rumblepak.cpp
    desmume/addons/slot2_guitarGrip.cpp
    desmume/addons/slot2_hcv1000.cpp
    desmume/addons/slot2_expMemory.cpp
    desmume/addons/slot2_piano.cpp
    desmume/addons/slot2_passme.cpp
    desmume/addons/slot1_none.cpp
    desmume/addons/slot1_r4.cpp
    desmume/addons/slot1_retail_nand.cpp
    desmume/addons/slot1_retail_auto.cpp
    desmume/addons/slot1_retail_mcrom.cpp
    desmume/addons/slot1_retail_mcrom_debug.cpp
    desmume/addons/slot1comp_mc.cpp
    desmume/addons/slot1comp_rom.cpp
    desmume/addons/slot1comp_protocol.cpp
    desmume/cheatSystem.cpp
    desmume/texcache.cpp
    desmume/rasterize.cpp
    desmume/metaspu/metaspu.cpp
    desmume/filter/2xsai.cpp
    desmume/filter/bilinear.cpp
    desmume/filter/deposterize.cpp
    desmume/filter/epx.cpp
    desmume/filter/hq2x.cpp
    desmume/filter/hq3x.cpp
    desmume/filter/hq4x.cpp
    desmume/filter/lq2x.cpp
    desmume/filter/scanline.cpp
    desmume/filter/videofilter.cpp
    desmume/filter/xbrz.cpp
    desmume/version.cpp
    desmume/libretro-common/compat/compat_getopt.c
    desmume/libretro-common/file/file_path.c
    desmume/libretro-common/compat/compat_strl.c
    desmume/libretro-common/features/features_cpu.c
    desmume/libretro-common/file/retro_dirent.c
    desmume/libretro-common/file/retro_stat.c
    desmume/libretro-common/rthreads/async_job.c
    desmume/libretro-common/rthreads/rsemaphore.c
    desmume/libretro-common/rthreads/rthreads.c
    desmume/libretro-common/encodings/encoding_utf.c
    desmume/mic.cpp
)
target_include_directories(mpdscore PRIVATE . shim desmume desmume/libretro-common/include desmume/frontend)
target_compile_definitions(mpdscore PRIVATE TARGET_INTERFACE)
if(CMAKE_SIZEOF_VOID_P EQUAL 8)
    target_compile_definitions(mpdscore PRIVATE HOST_64)
else()
    target_compile_definitions(mpdscore PRIVATE HOST_32)
endif()
# full speed even in Android Studio's debug builds
target_compile_options(mpdscore PRIVATE -O3 -w -Wno-c++11-narrowing)
target_link_libraries(mpdscore z log)
