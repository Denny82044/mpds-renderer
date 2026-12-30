import re,os,subprocess,concurrent.futures as cf
I='/tmp/ds/dsm/desmume/src/frontend/interface'
m=open(I+'/meson.build').read()
srcs=[s for s in re.findall(r"'([^']+\.(?:cpp|c))'",m) if not re.search(r'OGL|mic_|_SSE2|gdbstub|SndOut|Timestretcher|AVX|AltiVec',s)]
srcs=list(dict.fromkeys(srcs))
S=os.path.normpath(I+'/../..')
inc=[S,S+'/libretro-common/include',S+'/frontend',I,'/tmp/win/SDL2-2.30.9/x86_64-w64-mingw32/include/SDL2','/tmp/win/stub','/tmp/win/zlib-1.3.1']
fl=['-O2','-msse2','-w','-DTARGET_INTERFACE','-DHOST_WINDOWS','-DWIN_EXPORT','-DHAVE_JIT','-DHOST_64','-DWIN32_LEAN_AND_MEAN','-DNOMINMAX','-DSDL_MAIN_HANDLED','-fpermissive']+['-I'+i for i in inc]
def one(s):
    p=os.path.normpath(os.path.join(I,s)); o='o/'+p.replace('/','_')+'.o'
    if os.path.exists(o): return None
    c=['x86_64-w64-mingw32-gcc-posix','-std=gnu11'] if s.endswith('.c') else ['x86_64-w64-mingw32-g++-posix','-std=gnu++14']
    r=subprocess.run(c+fl+['-c',p,'-o',o],capture_output=True,text=True)
    if r.returncode: return s+'\n'+'\n'.join([l for l in r.stderr.splitlines() if 'error' in l][:4])
with cf.ThreadPoolExecutor(os.cpu_count()) as ex:
    bad=[x for x in ex.map(one,srcs) if x]
print(len(srcs),'sources,',len(bad),'failed'); print('\n'.join(bad[:8]))
